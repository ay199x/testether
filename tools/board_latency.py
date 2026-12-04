#!/usr/bin/env python3
"""Latency measured on the KR260, stored as a run of the Latency lab. Standard library only.

The board keeps a histogram of latencies, one bin per 8 ns clock, in a meter that its design
reads at the RGMII pins (the time from a request's start of frame to its echo's), and answers
UDP port 1235 with it. This tool asks for it and turns every counted packet into one line of the
lab's format (LAT <id> <bytes> <in_ps> <out_ps>), so board runs and simulation runs share a chart.

Two ways to measure (docs/BRINGUP.md, steps 8 and 9):

    python tools/board_latency.py echo [--host 192.168.1.128] [--count 2000] [--sizes 64,1500] [--name NAME]

        The fast build (CORE=FAST): the PC sends `count` datagrams of each frame size, one at a
        time, to port 1234; the board's meter times each echo at the board's own pins. Before each
        size the meter is cleared; after it, read and stored as a run.

    python tools/board_latency.py fetch-gen [--host 192.168.1.129] [--name NAME]

        The generator build (GEN=1): J10A sent 2000 datagrams of 64 and 2000 of 1500 bytes to
        J10B through a short cable and timed each echo, wire to wire (both PHYs included). Move
        the cable from J10B to the PC, then fetch both runs from J10A.

    python tools/board_latency.py show [--host ...] [--page 0]       the raw counters of one page

A run is refused when the meter missed a pair or counted a different number of packets than
were sent, since then a start and a stop belong to different packets.
"""
import argparse
import os
import socket
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

REPORT_PORT = 1235
CLOCK_NS = 8.0
BINS_PER_PAGE = 256
PAGES = 32                   # 8192 bins of one clock: up to 65.5 us


def encode_read(page):
    """The request for one page of 256 bins."""
    return b"R" + bytes([page & 0xFF]) + b"\x00\x00"


def encode_clear():
    return b"C\x00\x00\x00"


def decode(payload):
    """A reply's payload (1040 bytes) -> dict(count, min, max, missed, bins[256])."""
    if len(payload) < 16 + 4 * BINS_PER_PAGE:
        raise ValueError("a report of %d bytes, not 1040" % len(payload))
    words = [int.from_bytes(payload[i:i + 4], "big") for i in range(0, 16 + 4 * BINS_PER_PAGE, 4)]
    return {"count": words[0], "min": words[1], "max": words[2], "missed": words[3], "bins": words[4:]}


def to_packets(bins_by_clock, frame_bytes, first_id=1):
    """Histogram {clocks: count} -> packets in the lab's form (one per counted packet). The board
    does not keep each packet's own time, only its latency, so the packets are laid end to end,
    one every 100 us, in the order of their latencies."""
    packets, n = [], first_id
    for clocks in sorted(bins_by_clock):
        for _ in range(bins_by_clock[clocks]):
            t_in = n * 100_000_000                       # ps
            t_out = t_in + int(round(clocks * CLOCK_NS * 1000))
            packets.append({"id": n, "bytes": frame_bytes, "in_ps": t_in, "out_ps": t_out,
                            "ns": clocks * CLOCK_NS})
            n += 1
    return packets


def lat_lines(packets):
    return "\n".join("LAT %d %d %d %d" % (p["id"], p["bytes"], p["in_ps"], p["out_ps"]) for p in packets) + "\n"


class Board:
    def __init__(self, host, port=REPORT_PORT, timeout=1.0, bind=""):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((bind, 0))
        self.sock.settimeout(timeout)

    def ask(self, request, tries=5):
        for _ in range(tries):
            self.sock.sendto(request, self.addr)
            try:
                while True:
                    reply, src = self.sock.recvfrom(2048)
                    if src == self.addr:
                        return decode(reply)
            except socket.timeout:
                continue
        raise TimeoutError("no answer from %s:%d" % self.addr)

    def histogram(self, meter=0):
        """All pages of one meter (0: J10B's own or the 64-byte run, 1: the 1500-byte run)."""
        first = self.ask(encode_read(meter * PAGES))
        last_page = min(PAGES - 1, first["max"] // BINS_PER_PAGE) if first["count"] else 0
        bins = {}
        for page in range(last_page + 1):
            rep = first if page == 0 else self.ask(encode_read(meter * PAGES + page))
            for i, n in enumerate(rep["bins"]):
                if n:
                    bins[page * BINS_PER_PAGE + i] = n
        return first, bins


def check(summary, sent):
    if summary["missed"]:
        return "the meter missed %d pairs (or the generator lost that many echoes)" % summary["missed"]
    if sent is not None and summary["count"] != sent:
        return "the meter counted %d packets, %d were sent" % (summary["count"], sent)
    return None


def store(name, packets, source, notes):
    from eb import latency        # the lab's own store, under workspace/latency
    saved = latency.save(name, packets, source, notes=notes)
    print("run kept as %s (%d packets); open the Latency lab to see it" % (saved, len(packets)))
    with open(os.path.join(ROOT, "workspace", "latency", saved + ".txt"), "w", encoding="utf-8") as f:
        f.write(lat_lines(packets))


def cmd_echo(a):
    board = Board(a.host)
    echo = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    echo.bind(("", 0))
    echo.settimeout(1.0)
    for size in [int(s) for s in a.sizes.split(",")]:
        payload_len = max(4, size - 4 - 14 - 20 - 8)
        board.ask(encode_clear())
        sent = back = 0
        for n in range(1, a.count + 1):
            data = n.to_bytes(4, "big") + bytes(k & 0xFF for k in range(4, payload_len))
            echo.sendto(data, (a.host, 1234))
            sent += 1
            try:
                while True:
                    reply, src = echo.recvfrom(2048)
                    if src == (a.host, 1234) and reply[:4] == data[:4]:
                        back += 1
                        break
            except socket.timeout:
                pass
        time.sleep(0.05)
        summary, bins = board.histogram(0)
        print("%d-byte frames: %d sent, %d echoes, meter: count %d, min %.0f ns, max %.0f ns, missed %d" % (
            size, sent, back, summary["count"], summary["min"] * CLOCK_NS, summary["max"] * CLOCK_NS, summary["missed"]))
        problem = check(summary, back)
        if problem:
            print("run not kept: " + problem)
            continue
        name = a.name or "board-fast-%d" % size
        if a.name and "," in a.sizes:
            name = "%s-%d" % (a.name, size)
        store(name, to_packets(bins, size), "KR260, fast core, meter at J10B's pins",
              "%d datagrams of %d-byte frames from the PC, one at a time" % (sent, size))


def cmd_fetch_gen(a):
    board = Board(a.host)
    for meter, size in ((0, 64), (1, 1500)):
        summary, bins = board.histogram(meter)
        print("%d-byte frames: meter: count %d, min %.0f ns, max %.0f ns, missed or lost %d" % (
            size, summary["count"], summary["min"] * CLOCK_NS, summary["max"] * CLOCK_NS, summary["missed"]))
        problem = check(summary, a.count)
        if problem:
            print("run not kept: " + problem)
            continue
        name = "%s-%d" % (a.name or "board-wire", size)
        store(name, to_packets(bins, size), "KR260, J10A timing J10B through a cable, wire to wire",
              "%d datagrams of %d-byte frames from the generator, one at a time" % (summary["count"], size))


def cmd_show(a):
    rep = Board(a.host).ask(encode_read(a.page))
    print("count %d, min %d, max %d clocks, missed %d" % (rep["count"], rep["min"], rep["max"], rep["missed"]))
    for i, n in enumerate(rep["bins"]):
        if n:
            print("  %6.0f ns: %d" % ((a.page * BINS_PER_PAGE + i) * CLOCK_NS, n))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("echo")
    p.add_argument("--host", default="192.168.1.128")
    p.add_argument("--count", type=int, default=2000)
    p.add_argument("--sizes", default="64,1500")
    p.add_argument("--name", default=None)
    p = sub.add_parser("fetch-gen")
    p.add_argument("--host", default="192.168.1.129")
    p.add_argument("--count", type=int, default=2000)
    p.add_argument("--name", default=None)
    p = sub.add_parser("show")
    p.add_argument("--host", default="192.168.1.128")
    p.add_argument("--page", type=int, default=0)
    a = ap.parse_args()
    try:
        {"echo": cmd_echo, "fetch-gen": cmd_fetch_gen, "show": cmd_show}[a.cmd](a)
    except (TimeoutError, OSError) as exc:
        print(exc)
        print("Is the PC's address on 192.168.1.x and the board's port linked? See docs/BRINGUP.md.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
