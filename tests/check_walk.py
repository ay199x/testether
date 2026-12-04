#!/usr/bin/env python3
"""The packet walk on the real simulators: the reference core's trace (the PC's ARP request, then
the running datagram "hey") and, on every link of static/data/stack.json, the frames it carried,
compared with the frames of tests/fixtures/running_packet.py at that link's layer.

    python tests/check_walk.py [--sim iverilog|xsim|all]

What each link must carry follows from what the modules strip and add: on GMII the preamble, the
SFD and the frame with padding and FCS; after the MAC the frame with its padding but no FCS; after
eth_axis_rx the payload of the frame (the padding still there); after ip_eth_rx the datagram,
trimmed to the IPv4 length; after udp_ip_rx the three bytes; and on the way down the same in
reverse, without padding until the MAC adds it.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))

from eb import config, grade, sim as simmod, walk  # noqa: E402
import frames as F  # noqa: E402
import running_packet as rp  # noqa: E402


def expected():
    pre = b"\x55" * 7 + b"\xd5"
    req, pkt = F.pad(rp.ARP_REQUEST), F.pad(rp.PACKET)
    arep, rep = rp.ARP_REPLY, rp.REPLY
    return {
        "gmii_rx": [pre + F.wire(rp.ARP_REQUEST), pre + F.wire(rp.PACKET)],
        "mac_rx": [req, pkt], "rx_axis": [req, pkt],
        "rx_eth": [req[14:], pkt[14:]], "arp_rx_eth": [req[14:]], "ip_rx_eth": [pkt[14:]],
        "rx_ip": [rp.PACKET[34:]], "rx_udp": [b"hey"], "tx_udp": [b"hey"], "gen_udp": [b"hey"],
        "tx_ip": [rep[34:]], "arb_ip": [rep[34:]], "ip_tx_eth": [rep[14:]], "arp_tx_eth": [arep[14:]],
        "tx_eth": [arep[14:], rep[14:]], "tx_axis": [arep, rep], "mac_tx": [arep, rep],
        "gmii_tx": [pre + F.wire(arep), pre + F.wire(rep)],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="all", choices=["iverilog", "xsim", "all"])
    args = ap.parse_args()
    tools = simmod.find_tools()
    sims = simmod.available(tools) if args.sim == "all" else [args.sim]
    ctx = grade.Context(config.load(), tools)
    want = expected()
    failed = 0
    for sim in sims:
        res, ev = walk.trace(ctx, sim, refs_only=True)
        if ev is None:
            print("[%s] FAIL: no trace: %s" % (sim, res.get("error") or (res.get("log") or "")[-1500:]))
            failed += 1
            continue
        print("[%s] trace: %s in %s s, %d busy cycles" % (sim, res.get("verdict"), res.get("secs"), len(ev["cycles"])))
        for li, link in enumerate(ev["links"]):
            got = [bytes(b & 0xFF for b in fr["bytes"]) for fr in ev["frames"][li]]
            exp = want.get(link["id"])
            ok = link["found"] and exp is not None and got == exp
            fields = sorted(set(f for fr in ev["frames"][li] for f in fr["fields"]))
            print("  %-4s %-11s %-24s frames %d, bytes %s; fields %s" % (
                "ok" if ok else "FAIL", link["id"], link["label"], len(got), "+".join(str(len(g)) for g in got),
                ", ".join(fields)))
            if not ok:
                failed += 1
                for k in range(max(len(got), len(exp or []))):
                    g = got[k].hex() if k < len(got) else "-"
                    e = exp[k].hex() if exp and k < len(exp) else "-"
                    if g != e:
                        print("       frame %d got  %s\n               want %s" % (k, g[:120], e[:120]))
    print("\n%s" % ("every link carried the fixture's bytes on every simulator" if not failed
                    else "%d link(s) differ" % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
