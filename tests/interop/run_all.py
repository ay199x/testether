#!/usr/bin/env python3
"""Runs every interop bench under tests/interop/ on every simulator found, one after another,
and prints one line per bench. Exits non-zero if any bench fails.

    python tests/interop/run_all.py [--sim iverilog|xsim|all]
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# each bench with the arguments that make up its check; a bench may appear more than once
BENCHES = [
    ("lfsr_interop.py", []),
    (os.path.join("mac", "tx_known_answer.py"), []),
    (os.path.join("mac", "tx_into_rx.py"), ["--dir", "ours_his"]),
    (os.path.join("mac", "tx_same_stream.py"), []),
    (os.path.join("mac", "one_byte_frames.py"), []),
]
# benches that need a later problem: run once the problem exists
LATER = [
    (os.path.join("mac", "tx_into_rx.py"), ["--dir", "his_ours"], "05-axis-gmii-rx"),
    (os.path.join("mac", "rx_same_stream.py"), [], "05-axis-gmii-rx"),
    (os.path.join("mac", "mac_fifo_loop.py"), [], "08-eth-mac-1g-fifo"),
    (os.path.join("mac", "rgmii_pin_to_pin.py"), [], "05-rgmii-phy-if"),
    (os.path.join("mac", "ddr_primitives.py"), [], "04-vendor-primitives"),
    (os.path.join("mac", "mdio_same_commands.py"), [], "06-mdio"),
    (os.path.join("stack", "eth_same_stream.py"), ["--module", "rx"], "01-eth-axis-rx"),
    (os.path.join("stack", "eth_same_stream.py"), ["--module", "tx"], "02-eth-axis-tx"),
    (os.path.join("stack", "eth_same_stream.py"), ["--module", "arb"], "04-eth-arb-mux"),
    (os.path.join("stack", "arp_same_stream.py"), ["--module", "rx"], "02-arp-eth-rx"),
    (os.path.join("stack", "arp_same_stream.py"), ["--module", "tx"], "03-arp-eth-tx"),
    (os.path.join("stack", "arp_same_stream.py"), ["--module", "cache"], "04-arp-cache"),
    (os.path.join("stack", "arp_same_stream.py"), ["--module", "arp"], "07-arp"),
    (os.path.join("stack", "ip_same_stream.py"), ["--module", "rx"], "04-ip-eth-rx-checks"),
    (os.path.join("stack", "ip_same_stream.py"), ["--module", "tx"], "05-ip-eth-tx"),
    (os.path.join("stack", "ip_same_stream.py"), ["--module", "ip"], "06-ip"),
    (os.path.join("stack", "arp_same_stream.py"), ["--module", "arp", "--gateway", "1"], "07-gateway"),
    (os.path.join("stack", "ip_same_stream.py"), ["--module", "complete", "--frames", "300"], "08-ip-complete"),
    (os.path.join("stack", "udp_same_stream.py"), ["--module", "rx"], "02-udp-ip-rx"),
    (os.path.join("stack", "udp_same_stream.py"), ["--module", "tx"], "03-udp-ip-tx"),
    (os.path.join("stack", "udp_same_stream.py"), ["--module", "gen"], "05-udp-checksum-gen"),
    (os.path.join("stack", "udp_stack.py"), [], "07-udp-complete"),
    (os.path.join("stack", "udp_stack.py"), ["--mode", "ours_ours"], "07-udp-complete"),
    (os.path.join("stack", "known_bad.py"), [], "07-udp-complete"),
    (os.path.join("stack", "core_echo.py"), ["--frames", "60", "--spaced", "1"], "02-fpga-core"),
    (os.path.join("stack", "core_echo.py"), ["--frames", "200", "--his-fix", "1"], "02-fpga-core"),
    (os.path.join("stack", "core_echo.py"), ["--frames", "200", "--his-fix", "1", "--core", "fast"], "07-fast-echo"),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sim", default="all", choices=["iverilog", "xsim", "all"])
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
    from eb import problems
    _, by_id = problems.load_all()
    todo = list(BENCHES)
    for script, args, needs in LATER:
        if needs in by_id and os.path.exists(os.path.join(HERE, script)):
            todo.append((script, args))
    failed = []
    for script, args in todo:
        t0 = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, script)] + args + ["--sim", a.sim],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = r.stdout + r.stderr
        name = " ".join([script.replace(os.sep, "/")] + args)
        status = "PASS" if r.returncode == 0 else "FAIL"
        print("%s  %s  (%.0f s)" % (status, name, time.time() - t0), flush=True)
        for line in out.split("\n"):
            if line.strip().startswith(("RESULT", "==", "MISMATCH")):
                print("      " + line.strip())
        if r.returncode:
            failed.append(name)
            print(out[-2000:])
    print("\n%d of %d benches passed" % (len(todo) - len(failed), len(todo)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
