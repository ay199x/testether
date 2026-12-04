#!/usr/bin/env python3
"""The running example of stages 3 and 4: one small Ethernet frame, worked out once.

    python tests/fixtures/running_frame.py           prints the frame as it goes on the wire
    python tests/fixtures/running_frame.py --check   checks that every lesson of stages 3 and 4
                                                     that shows the frame shows these bytes

The FCS comes from Python's zlib.crc32, the published CRC-32 of Ethernet, not from our RTL.
"""
import os
import re
import sys
import zlib

DST = bytes([0x02, 0x00, 0x00, 0x00, 0x00, 0x02])    # a locally administered unicast address
SRC = bytes([0x02, 0x00, 0x00, 0x00, 0x00, 0x01])
ETHERTYPE = bytes([0x88, 0xB5])                       # IEEE 802 local experimental EtherType 1
PAYLOAD = b"Hi"

DATA = DST + SRC + ETHERTYPE + PAYLOAD                # the 16 bytes a transmitter is handed
PADDED = DATA + bytes(max(0, 60 - len(DATA)))         # 44 bytes of padding make 60
FCS = (zlib.crc32(PADDED) & 0xFFFFFFFF).to_bytes(4, "little")   # least significant byte first
WIRE = bytes([0x55] * 7 + [0xD5]) + PADDED + FCS      # 72 bytes with tx_en high, then 12 idle


def hexs(b):
    return " ".join("%02X" % x for x in b)


def check():
    """Every byte sequence a lesson of stages 3 and 4 shows in a paragraph about the running frame
    must come from it, or be one of the two wrong FCS a lesson warns about."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    register = (zlib.crc32(PADDED) & 0xFFFFFFFF) ^ 0xFFFFFFFF
    allowed = [hexs(WIRE), hexs(FCS[::-1]),              # the FCS sent the wrong way round
               hexs(register.to_bytes(4, "little"))]      # the register, not inverted
    bad = shown = 0
    for stage in ("03-mac-tx", "04-mac-rx"):
        folder = os.path.join(root, "problems", stage)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                lesson = f.read().split("@@ task")[0]
            for para in lesson.split("\n\n"):
                if "running frame" not in para:
                    continue
                for m in re.finditer(r"(?<![0-9A-Fa-f])((?:[0-9A-F]{2} ){1,}[0-9A-F]{2})(?![0-9A-Fa-f])", para):
                    shown += 1
                    if not any(m.group(1) in a for a in allowed):
                        print("%s: shows %s with the running frame, which is not in it" % (name, m.group(1)))
                        bad += 1
    print("running frame: %d byte sequences shown, %s" % (shown, "all agree" if not bad else "%d disagree" % bad))
    return 1 if bad else 0


def main():
    if "--check" in sys.argv:
        return check()
    print("data     (%2d bytes) %s" % (len(DATA), hexs(DATA)))
    print("padding  (%2d bytes) %s" % (len(PADDED) - len(DATA), "00 x %d" % (len(PADDED) - len(DATA))))
    print("FCS      ( 4 bytes) %s   (CRC-32 %08X)" % (hexs(FCS), zlib.crc32(PADDED) & 0xFFFFFFFF))
    print("on the wire: %d bytes with tx_en high, then at least 12 idle" % len(WIRE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
