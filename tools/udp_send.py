#!/usr/bin/env python3
"""Sends UDP datagrams to the board and checks the echoes. Standard library only; the same
command works on Windows and on Linux.

    python tools/udp_send.py [--host 192.168.1.128] [--port 1234] [--count 5] [--size 18]
                             [--text hello] [--timeout 1.0] [--interval 0.2] [--bind ADDR]

Each datagram carries its number in its first four bytes, then a counting pattern (or --text).
For each one the tool waits up to --timeout seconds for the echo, checks that it came from the
board's port and carries the same bytes, and prints the round trip as the PC sees it. That time
includes the PC's own network stack, which is far slower than the board: it shows that the echo
works, not how fast the board is (tools/board_latency.py reads the board's own meter).

Exit status 0 when every echo came back unchanged.
"""
import argparse
import socket
import sys
import time


def payload_for(n, size, text):
    if text is not None:
        return text.encode("utf-8")
    body = n.to_bytes(4, "big") + bytes(k & 0xFF for k in range(4, max(4, size)))
    return body[:max(4, size)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="192.168.1.128", help="the board's address")
    ap.add_argument("--port", type=int, default=1234, help="the board's echo port")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--size", type=int, default=18, help="payload bytes (18 makes a 64-byte frame)")
    ap.add_argument("--text", default=None, help="send this text instead of numbered datagrams")
    ap.add_argument("--timeout", type=float, default=1.0)
    ap.add_argument("--interval", type=float, default=0.2, help="seconds between datagrams")
    ap.add_argument("--bind", default="", help="the PC's address on the board's network (optional)")
    a = ap.parse_args()

    if not 1 <= a.size <= 1472:
        print("--size must be 1 to 1472 (a datagram that fits in one frame)")
        return 2
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((a.bind, 0))
    sock.settimeout(a.timeout)
    good = 0
    for n in range(1, a.count + 1):
        data = payload_for(n, a.size, a.text)
        t0 = time.perf_counter()
        sock.sendto(data, (a.host, a.port))
        try:
            while True:
                reply, src = sock.recvfrom(2048)
                if src == (a.host, a.port):
                    break
            ms = (time.perf_counter() - t0) * 1000.0
            same = reply == data
            good += same
            print("%3d: %d bytes back from %s:%d in %.3f ms%s" % (
                n, len(reply), src[0], src[1], ms, "" if same else ", but the bytes differ"))
        except socket.timeout:
            print("%3d: no echo within %.1f s" % (n, a.timeout))
        except OSError as exc:
            print("%3d: %s" % (n, exc))
        if n < a.count:
            time.sleep(a.interval)
    print("%d of %d echoes came back unchanged" % (good, a.count))
    if good == 0:
        print("If none came back: is the PC's address on 192.168.1.x (docs/BRINGUP.md, step 3), "
              "is the board programmed, and does the link LED of the board's port light?")
    return 0 if good == a.count else 1


if __name__ == "__main__":
    sys.exit(main())
