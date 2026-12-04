#!/usr/bin/env python3
"""Captures to hex files and back. Standard library only.

    python tools/pcap.py to-hex  capture.pcap frames.hex     a capture -> hex for $readmemh
    python tools/pcap.py to-pcap out_frames.hex out.pcap     a testbench's output -> a capture

The hex format is the one of tools/frames.py: one byte per line, bit 8 set on the last byte of a
frame. Captures are classic pcap files (the format Wireshark and tcpdump write by default) with
Ethernet frames, without FCS, one microsecond apart. The site uses frames_to_pcap() to offer a
testbench's out_frames.hex as a download.
"""
import os
import struct
import sys

LINKTYPE_ETHERNET = 1
MAGIC = 0xA1B2C3D4
SNAPLEN = 65535

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frames import from_hex, to_hex  # noqa: E402,F401  (tools/frames.py)


def frames_to_pcap(frames):
    """Frames (bytes each) -> the bytes of a pcap file."""
    out = [struct.pack("<IHHiIII", MAGIC, 2, 4, 0, 0, SNAPLEN, LINKTYPE_ETHERNET)]
    for i, frame in enumerate(frames):
        frame = bytes(frame)[:SNAPLEN]
        out.append(struct.pack("<IIII", 0, i, len(frame), len(frame)))
        out.append(frame)
    return b"".join(out)


def pcap_to_frames(data):
    """The bytes of a pcap file -> frames. Accepts either byte order and nanosecond captures."""
    if len(data) < 24:
        raise ValueError("not a pcap file: too short")
    magic_le = struct.unpack("<I", data[:4])[0]
    if magic_le in (0xA1B2C3D4, 0xA1B23C4D):
        end = "<"
    elif magic_le in (0xD4C3B2A1, 0x4D3CB2A1):
        end = ">"
    else:
        raise ValueError("not a pcap file (pcapng is not read; save as pcap)")
    linktype = struct.unpack(end + "I", data[20:24])[0]
    if linktype != LINKTYPE_ETHERNET:
        raise ValueError("the capture is not of Ethernet frames (link type %d)" % linktype)
    frames, pos = [], 24
    while pos + 16 <= len(data):
        _, _, incl, _ = struct.unpack(end + "IIII", data[pos:pos + 16])
        pos += 16
        frames.append(data[pos:pos + incl])
        pos += incl
    return frames


def write_pcap(path, frames):
    with open(path, "wb") as f:
        f.write(frames_to_pcap(frames))


def read_pcap(path):
    with open(path, "rb") as f:
        return pcap_to_frames(f.read())


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 3 or argv[0] not in ("to-hex", "to-pcap"):
        print(__doc__)
        return 2
    cmd, src, dst = argv
    if cmd == "to-hex":
        frames = read_pcap(src)
        with open(dst, "w", encoding="utf-8", newline="\n") as f:
            f.write(to_hex(frames))
    else:
        with open(src, encoding="utf-8") as f:
            frames = from_hex(f.read())
        write_pcap(dst, frames)
    print("%d frame(s) written to %s" % (len(frames), dst))
    return 0


if __name__ == "__main__":
    sys.exit(main())
