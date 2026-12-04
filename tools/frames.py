#!/usr/bin/env python3
"""Builds Ethernet, ARP, IPv4 and UDP frames with correct checksums and FCS, and writes them as
hex files for $readmemh. Standard library only.

Hex format (also written by testbenches as out_frames.hex, and read by tools/pcap.py): one byte
per line, three hex digits. The low eight bits are the byte; bit 8 is set on the last byte of a
frame (tlast). A testbench reads the file into `reg [8:0] mem [0:N-1]`; the entries that the
file does not fill stay x, which marks the end.

    python tools/frames.py udp  --src-ip 192.168.1.100 --dst-ip 192.168.1.128 --payload hello -o udp.hex
    python tools/frames.py arp-request --src-ip 192.168.1.100 --dst-ip 192.168.1.128 -o arp.hex
    python tools/frames.py arp-reply ... ; python tools/frames.py raw --type 0x88b5 --payload abc

Options common to every kind: --src-mac, --dst-mac, --fcs (append the FCS), --pad (pad to 60
bytes before the FCS, as a MAC does), --pcap FILE (also write a capture), --repeat N.
"""
import argparse
import os
import struct
import sys
import zlib

BROADCAST = "ff:ff:ff:ff:ff:ff"
ETH_TYPE_IPV4 = 0x0800
ETH_TYPE_ARP = 0x0806
IP_PROTO_UDP = 17


def mac(text):
    """'02:00:00:00:00:01' -> 6 bytes."""
    parts = text.replace("-", ":").split(":")
    if len(parts) != 6:
        raise ValueError("a MAC address has six bytes: " + text)
    return bytes(int(p, 16) for p in parts)


def ip(text):
    """'192.168.1.100' -> 4 bytes."""
    parts = text.split(".")
    if len(parts) != 4:
        raise ValueError("an IPv4 address has four bytes: " + text)
    return bytes(int(p) for p in parts)


def eth(dst, src, eth_type, payload):
    """An Ethernet frame without preamble and FCS: destination, source, type, payload."""
    return mac(dst) + mac(src) + struct.pack(">H", eth_type) + bytes(payload)


def pad(frame, length=60):
    """Pads a frame with zeros to `length` bytes (60: the minimum before the FCS)."""
    return frame + bytes(max(0, length - len(frame)))


def fcs(frame):
    """The four FCS bytes of a frame, in the order they go on the wire (CRC-32, low byte first)."""
    return struct.pack("<I", zlib.crc32(frame) & 0xFFFFFFFF)


def ones_sum(data):
    """The 16-bit one's-complement sum of `data` (a zero byte is added to an odd length)."""
    if len(data) % 2:
        data = data + b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total


def checksum(data):
    """The Internet checksum: the one's complement of the one's-complement sum."""
    return (~ones_sum(data)) & 0xFFFF


def arp(op, sha, spa, tha, tpa):
    """The 28 bytes of an ARP packet for IPv4 over Ethernet. op 1: request, 2: reply."""
    return (struct.pack(">HHBBH", 1, ETH_TYPE_IPV4, 6, 4, op) + mac(sha) + ip(spa) + mac(tha) + ip(tpa))


def ipv4(src, dst, proto, payload, ttl=64, ident=0, tos=0, flags=0x2, frag=0, hdr_checksum=None):
    """An IPv4 packet, 20-byte header (no options) and payload, with the header checksum.
    flags 0x2 is 'don't fragment'. hdr_checksum forces a value (for a known-bad packet)."""
    total = 20 + len(payload)
    hdr = struct.pack(">BBHHHBBH4s4s", 0x45, tos, total, ident, (flags << 13) | frag, ttl, proto, 0,
                      ip(src), ip(dst))
    csum = checksum(hdr) if hdr_checksum is None else hdr_checksum
    return hdr[:10] + struct.pack(">H", csum) + hdr[12:] + bytes(payload)


def udp(src_ip, dst_ip, sport, dport, payload, use_checksum=True, udp_checksum=None):
    """A UDP datagram, 8-byte header and payload. The checksum covers the pseudo-header (source and
    destination address, zero, protocol 17, UDP length), the header and the payload; a computed
    0 is sent as FFFF, and 0 means 'no checksum'."""
    length = 8 + len(payload)
    hdr = struct.pack(">HHHH", sport, dport, length, 0)
    if udp_checksum is not None:
        csum = udp_checksum
    elif use_checksum:
        pseudo = ip(src_ip) + ip(dst_ip) + struct.pack(">BBH", 0, IP_PROTO_UDP, length)
        csum = checksum(pseudo + hdr + bytes(payload)) or 0xFFFF
    else:
        csum = 0
    return hdr[:6] + struct.pack(">H", csum) + bytes(payload)


def udp_frame(src_mac, dst_mac, src_ip, dst_ip, sport, dport, payload, ttl=64, ident=0, use_checksum=True):
    """A whole Ethernet frame carrying one UDP datagram."""
    dgram = udp(src_ip, dst_ip, sport, dport, payload, use_checksum)
    return eth(dst_mac, src_mac, ETH_TYPE_IPV4, ipv4(src_ip, dst_ip, IP_PROTO_UDP, dgram, ttl=ttl, ident=ident))


def arp_request(src_mac, src_ip, dst_ip):
    """'Who has dst_ip? Tell src_ip', sent to the broadcast address."""
    return eth(BROADCAST, src_mac, ETH_TYPE_ARP, arp(1, src_mac, src_ip, "00:00:00:00:00:00", dst_ip))


def arp_reply(src_mac, src_ip, dst_mac, dst_ip):
    """'src_ip is at src_mac', sent to the one who asked."""
    return eth(dst_mac, src_mac, ETH_TYPE_ARP, arp(2, src_mac, src_ip, dst_mac, dst_ip))


def wire(frame, with_pad=True):
    """What a MAC sends for `frame`: padding to 60 bytes and the FCS (no preamble)."""
    body = pad(frame) if with_pad else frame
    return body + fcs(body)


def to_hex(frames):
    """Frames -> the text of a hex file (see the top of this file)."""
    lines = []
    for frame in frames:
        for i, b in enumerate(frame):
            lines.append("%03x" % (b | (0x100 if i == len(frame) - 1 else 0)))
    return "\n".join(lines) + ("\n" if lines else "")


def from_hex(text):
    """The text of a hex file -> frames. Comments (//) and blank lines are skipped; bytes after
    the last tlast form a frame of their own."""
    frames, cur = [], []
    for line in text.splitlines():
        line = line.split("//")[0].strip()
        if not line or line.startswith("@"):
            continue
        if any(c in "xXzZ" for c in line):
            break
        v = int(line, 16)
        cur.append(v & 0xFF)
        if v & 0x100:
            frames.append(bytes(cur))
            cur = []
    if cur:
        frames.append(bytes(cur))
    return frames


def write_hex(path, frames):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(to_hex(frames))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", choices=["udp", "arp-request", "arp-reply", "raw"])
    ap.add_argument("--src-mac", default="02:00:00:00:00:01")
    ap.add_argument("--dst-mac", default="02:00:00:00:00:02")
    ap.add_argument("--src-ip", default="192.168.1.100")
    ap.add_argument("--dst-ip", default="192.168.1.128")
    ap.add_argument("--src-port", type=int, default=1234)
    ap.add_argument("--dst-port", type=int, default=5678)
    ap.add_argument("--type", default="0x88b5", help="Ethertype for raw frames")
    ap.add_argument("--payload", default="", help="text, or hex bytes after 0x")
    ap.add_argument("--no-udp-checksum", action="store_true")
    ap.add_argument("--fcs", action="store_true", help="append the FCS")
    ap.add_argument("--pad", action="store_true", help="pad to 60 bytes (before any FCS)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("-o", "--output", default="-", help="hex file to write (- for the screen)")
    ap.add_argument("--pcap", default=None, help="also write the frames as a capture")
    a = ap.parse_args(argv)
    if a.payload.startswith("0x"):
        payload = bytes.fromhex(a.payload[2:])
    else:
        payload = a.payload.encode("ascii")
    if a.kind == "udp":
        frame = udp_frame(a.src_mac, a.dst_mac, a.src_ip, a.dst_ip, a.src_port, a.dst_port, payload,
                          use_checksum=not a.no_udp_checksum)
    elif a.kind == "arp-request":
        frame = arp_request(a.src_mac, a.src_ip, a.dst_ip)
    elif a.kind == "arp-reply":
        frame = arp_reply(a.src_mac, a.src_ip, a.dst_mac, a.dst_ip)
    else:
        frame = eth(a.dst_mac, a.src_mac, int(a.type, 0), payload)
    if a.pad:
        frame = pad(frame)
    if a.fcs:
        frame = frame + fcs(frame)
    frames = [frame] * a.repeat
    text = to_hex(frames)
    if a.output == "-":
        sys.stdout.write(text)
    else:
        write_hex(a.output, frames)
    if a.pcap:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import pcap  # noqa: E402  (tools/pcap.py)
        pcap.write_pcap(a.pcap, [f[:-4] if a.fcs else f for f in frames])
    return 0


if __name__ == "__main__":
    sys.exit(main())
