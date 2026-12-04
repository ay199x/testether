#!/usr/bin/env python3
"""The running example of stages 6 to 9: one UDP datagram from a PC to the board, and the ARP
exchange that comes before it, worked out once with tools/frames.py.

    python tests/fixtures/running_packet.py           prints the frames
    python tests/fixtures/running_packet.py --check   checks that every run of six or more hex
                                                      bytes in the lessons of stages 6 to 9 is
                                                      part of one of these frames

PC: 02:00:00:00:00:01, 192.168.1.100. Board: 02:00:00:00:00:00, 192.168.1.128 (the addresses
of verilog-ethernet's example designs). UDP from port 1234 to port 1234, payload "hey".
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import frames as F  # noqa: E402

PC_MAC, PC_IP = "02:00:00:00:00:01", "192.168.1.100"
BOARD_MAC, BOARD_IP = "02:00:00:00:00:00", "192.168.1.128"

PACKET = F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, BOARD_IP, 1234, 1234, b"hey")
REPLY = F.udp_frame(BOARD_MAC, PC_MAC, BOARD_IP, PC_IP, 1234, 1234, b"hey")
ARP_REQUEST = F.arp_request(PC_MAC, PC_IP, BOARD_IP)
ARP_REPLY = F.arp_reply(BOARD_MAC, BOARD_IP, PC_MAC, PC_IP)
FRAMES = {"packet": PACKET, "reply": REPLY, "arp request": ARP_REQUEST, "arp reply": ARP_REPLY}
STAGES = ("06-ethernet", "07-arp", "08-ipv4", "09-udp")


def hexs(b):
    return " ".join("%02X" % x for x in b)


def check():
    known = [hexs(f) for f in FRAMES.values()] + [hexs(F.wire(f)) for f in FRAMES.values()]
    bad = 0
    seen = 0
    for stage in STAGES:
        folder = os.path.join(ROOT, "problems", stage)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".ebp"):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                text = f.read()
            lesson = text.split("@@ lesson", 1)[-1].split("\n@@ ", 1)[0]
            lesson = re.sub(r"```wave.*?```", " ", lesson, flags=re.S)   # diagram labels, not frames
            for m in re.finditer(r"\b(?:[0-9A-F]{2} ){5,}[0-9A-F]{2}\b", lesson):
                seen += 1
                if not any(m.group(0) in k for k in known):
                    bad += 1
                    print("%s/%s: %s is not part of the running frames" % (stage, name, m.group(0)))
    print("%d hex runs checked, %d not part of the running frames" % (seen, bad))
    return 1 if bad else 0


def main():
    if "--check" in sys.argv:
        return check()
    for name, frame in FRAMES.items():
        print("%-12s %3d bytes: %s" % (name, len(frame), hexs(frame)))
    print("packet on the wire (padded, FCS): %s" % hexs(F.wire(PACKET)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
