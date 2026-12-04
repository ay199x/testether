#!/usr/bin/env python3
"""Every browser pass: the page pass on each simulator found at 1280 and 800 px, the keyboard
pass, the lesson view, the latency lab's view of one packet on the stored runs (lab_pass), and the
core pages (stack map, packet walk, latency lab, export) on each simulator. Needs Chrome; optional.

    python tests/browser/run_all.py [--synth] [--shots DIR]
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from cdp import find_chrome  # noqa: E402
from eb import sim as simmod  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synth", action="store_true", help="also press Synthesize (needs vivado)")
    ap.add_argument("--shots", default=None, help="folder for screenshots of the problem page")
    args = ap.parse_args()
    if not find_chrome():
        print("Chrome was not found, so the browser passes were skipped. Set CHROME to its path.")
        return 0
    sims = simmod.available(simmod.find_tools())
    if not sims:
        print("No simulator was found. Run setup, then `python etherbits.py doctor`.")
        return 1
    runs = []
    for sim in sims:
        for width in (1280, 800):
            cmd = ["page_pass.py", "--sim", sim, "--width", str(width)]
            if args.synth and width == 1280:
                cmd.append("--synth")
            if args.shots:
                cmd += ["--shots", args.shots]
            runs.append(cmd)
    runs.append(["keyboard_pass.py", "--sim", sims[0]])
    runs.append(["lesson_view.py"])
    runs.append(["lab_pass.py"])
    for sim in sims:
        cmd = ["core_pass.py", "--sim", sim]
        if args.shots:
            cmd += ["--shots", args.shots]
        runs.append(cmd)
    failed = []
    for cmd in runs:
        print("\n== " + " ".join(cmd), flush=True)
        rc = subprocess.call([sys.executable, os.path.join(HERE, cmd[0])] + cmd[1:])
        if rc:
            failed.append(" ".join(cmd))
    print("\n" + ("all browser passes clean" if not failed else "failed: " + "; ".join(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
