#!/usr/bin/env python3
"""tools/frames.py and tools/pcap.py against scapy, an outside implementation.

Builds the same frames with both (random addresses, ports, lengths, TTLs and identifiers; UDP
with and without a checksum; ARP requests and replies; INARP requests and replies, operations
8 and 9) and compares them byte for byte. Then
writes a capture with tools/pcap.py, reads it back with scapy and checks that every frame
decodes as Ethernet with ARP or IPv4 and UDP, with correct checksums. Needs scapy, which is not
part of the standard library: install it in a virtual environment and run this script with that
environment's Python.

    python tests/check_frames.py [--count N] [--bug 1|2|3]
"""
import argparse
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import frames as F  # noqa: E402
import pcap as P  # noqa: E402

# planted bugs, to show that the check can fail
BUGS = {
    1: "the UDP pseudo-header leaves out the protocol number",
    2: "the IPv4 header checksum is not complemented",
    3: "the FCS bytes go out high byte first",
}


def plant(bug):
    import struct
    import zlib
    if bug == 1:
        def udp(src_ip, dst_ip, sport, dport, payload, use_checksum=True, udp_checksum=None):
            length = 8 + len(payload)
            hdr = struct.pack(">HHHH", sport, dport, length, 0)
            pseudo = F.ip(src_ip) + F.ip(dst_ip) + struct.pack(">BBH", 0, 0, length)
            csum = (F.checksum(pseudo + hdr + bytes(payload)) or 0xFFFF) if use_checksum else 0
            return hdr[:6] + struct.pack(">H", csum) + bytes(payload)
        F.udp = udp
    elif bug == 2:
        F.checksum = lambda data: F.ones_sum(data)
    elif bug == 3:
        F.fcs = lambda frame: struct.pack(">I", zlib.crc32(frame) & 0xFFFFFFFF)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--bug", type=int, default=0, choices=[0, 1, 2, 3])
    a = ap.parse_args()
    try:
        from scapy.all import ARP, Ether, IP, UDP, Raw, rdpcap
    except ImportError:
        print("scapy is not installed: run this script with a Python that has it (see the docstring).")
        return 2
    if a.bug:
        print("planted bug %d: %s" % (a.bug, BUGS[a.bug]))
        plant(a.bug)
    rng = random.Random(42)

    def rmac():
        return "02:" + ":".join("%02x" % rng.randrange(256) for _ in range(5))

    def rip():
        return "%d.%d.%d.%d" % (rng.randrange(1, 224), rng.randrange(256), rng.randrange(256), rng.randrange(1, 255))

    mismatches, made = 0, []
    kinds = {"udp": 0, "udp-nocsum": 0, "arp-request": 0, "arp-reply": 0, "inarp-request": 0, "inarp-reply": 0}
    for n in range(a.count):
        kind = rng.choice(list(kinds))
        kinds[kind] += 1
        smac, dmac, sip, dip = rmac(), rmac(), rip(), rip()
        if kind.startswith("udp"):
            sport, dport = rng.randrange(1, 65536), rng.randrange(1, 65536)
            payload = bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 2, 17, rng.randrange(1473)])))
            ttl, ident = rng.randrange(1, 256), rng.randrange(65536)
            csum = kind == "udp"
            ours = F.udp_frame(smac, dmac, sip, dip, sport, dport, payload, ttl=ttl, ident=ident, use_checksum=csum)
            u = UDP(sport=sport, dport=dport) if csum else UDP(sport=sport, dport=dport, chksum=0)
            theirs = bytes(Ether(src=smac, dst=dmac) / IP(src=sip, dst=dip, ttl=ttl, id=ident, flags="DF") / u / Raw(payload))
        elif kind == "arp-request":
            ours = F.arp_request(smac, sip, dip)
            theirs = bytes(Ether(src=smac, dst="ff:ff:ff:ff:ff:ff") / ARP(op=1, hwsrc=smac, psrc=sip, hwdst="00:00:00:00:00:00", pdst=dip))
        elif kind == "arp-reply":
            ours = F.arp_reply(smac, sip, dmac, dip)
            theirs = bytes(Ether(src=smac, dst=dmac) / ARP(op=2, hwsrc=smac, psrc=sip, hwdst=dmac, pdst=dip))
        else:
            op = 8 if kind == "inarp-request" else 9
            tip = "0.0.0.0" if op == 8 else dip
            ours = F.eth(dmac, smac, F.ETH_TYPE_ARP, F.arp(op, smac, sip, dmac, tip))
            theirs = bytes(Ether(src=smac, dst=dmac) / ARP(op=op, hwsrc=smac, psrc=sip, hwdst=dmac, pdst=tip))
        if ours != theirs:
            mismatches += 1
            if mismatches <= 5:
                at = next(i for i in range(min(len(ours), len(theirs)) + 1) if i >= min(len(ours), len(theirs)) or ours[i] != theirs[i])
                print("MISMATCH frame %d (%s): first difference at byte %d, ours %d bytes, scapy %d bytes" % (n, kind, at, len(ours), len(theirs)))
        made.append(ours)

    # the FCS: scapy has no FCS of its own for Ether, so compare with the CRC-32 that zlib gives
    # through a different route, the residue of a good frame (2144DF1C, bit-reversed DEBB20E3)
    import zlib
    fcs_bad = 0
    for frame in made[:50]:
        w = F.wire(frame)
        if zlib.crc32(w) & 0xFFFFFFFF != 0x2144DF1C:
            fcs_bad += 1
    if fcs_bad:
        print("MISMATCH %d frames with the FCS do not leave the CRC-32 residue 2144df1c" % fcs_bad)

    # a capture written by tools/pcap.py, decoded by scapy (rdpcap) with checksums recomputed
    tmp = tempfile.mkdtemp(prefix="eb_frames_")
    path = os.path.join(tmp, "check.pcap")
    P.write_pcap(path, made)
    back = P.read_pcap(path)
    decode_bad = 0 if back == made else 1
    if decode_bad:
        print("MISMATCH tools/pcap.py does not read back what it wrote")
    for i, pkt in enumerate(rdpcap(path)):
        ok = Ether in pkt and (ARP in pkt or (IP in pkt and UDP in pkt))
        if ok and IP in pkt:
            ip_l = pkt[IP]
            want_ip = ip_l.chksum
            del ip_l.chksum
            ok = ok and Ether(bytes(pkt))[IP].chksum == want_ip
            if pkt[UDP].chksum:
                rebuilt = IP(src=ip_l.src, dst=ip_l.dst, ttl=ip_l.ttl, id=ip_l.id, flags=ip_l.flags) / UDP(sport=pkt[UDP].sport, dport=pkt[UDP].dport) / Raw(bytes(pkt[UDP].payload))
                ok = ok and IP(bytes(rebuilt))[UDP].chksum == pkt[UDP].chksum
        if not ok:
            decode_bad += 1
            if decode_bad <= 5:
                print("MISMATCH capture frame %d does not decode cleanly: %s" % (i, pkt.summary()))
    try:
        os.remove(path)
        os.rmdir(tmp)
    except OSError:
        pass
    print("RESULT frames %d (udp %d, udp without checksum %d, arp request %d, arp reply %d, inarp request %d, "
          "inarp reply %d): byte mismatches with scapy %d; FCS residue failures %d; capture frames that do not decode %d"
          % (a.count, kinds["udp"], kinds["udp-nocsum"], kinds["arp-request"], kinds["arp-reply"],
             kinds["inarp-request"], kinds["inarp-reply"], mismatches, fcs_bad, decode_bad))
    ok = mismatches == 0 and fcs_bad == 0 and decode_bad == 0
    print("CHECK frames %s" % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
