#!/usr/bin/env python3
"""Checks Yours and Ref (the Submit diagram) on the real simulators.

For a few problems and every simulator found, Submit is run with a planted bug and with the
reference design. The wrong design must show mismatches, starting where the outputs first
differ; the right one none. The second Submit must take the reference run from the cache.

    python tests/check_compare.py
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_compare_")
os.environ["ETHERBITS_WORKSPACE"] = os.path.join(TMP, "workspace")
sys.path.insert(0, ROOT)

from eb import config, grade, problems as probmod, sim as simmod  # noqa: E402

# a single instance; four instances side by side; instances inside a wrapper module; the
# transmitter, three instances in checker modules that stop recording after their directed part;
# and the MAC, the dropping FIFO and the MAC with FIFOs, with several clocks and many signals.
# For each: the planted bugs to submit, and how many instances must be found.
PROBLEMS = (("01-first-testbench", (1,), 1), ("03-generate-loops", (1,), 4), ("10-async-fifo", (1,), 2),
            ("05-tx-ifg", (1, 2), 3), ("06-eth-mac-1g", (1,), 2), ("07-async-fifo-drop", (1,), 4),
            ("08-eth-mac-1g-fifo", (1,), 2))
failures = []


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label, flush=True)
    if not cond:
        failures.append(label)


def main():
    cfg = config.load()
    tools = simmod.find_tools()
    ctx = grade.Context(cfg, tools)
    sims = simmod.available(tools)
    if not sims:
        print("No simulator was found. Run setup, then `python etherbits.py doctor`.")
        return 1
    _, by_id = probmod.load_all()
    for sim in sims:
        for pid, bugs, instances in PROBLEMS:
            prob = by_id[pid]
            for bug in bugs:
                desc, wrong = prob.mutants[bug - 1]
                res = grade.submit(ctx, prob, wrong, sim)
                cmp_ = res.get("compare") or {}
                names = [s["name"] for s in (res.get("wave") or {}).get("signals", [])]
                check(not res["solved"] and cmp_.get("compared") and cmp_.get("mismatches", 0) > 0
                      and cmp_.get("first") is not None and (bug > 1 or not cmp_.get("cached")),
                      "%s %s: planted bug %d shows %s mismatch(es), first at %s (%s)" % (
                          sim, pid, bug, cmp_.get("mismatches"), cmp_.get("first"), desc[:50]))
                check(any(n.startswith("Yours.") for n in names) and any(n.startswith("Ref.") for n in names)
                      and "Mismatch" in names and res["wave"].get("start") == cmp_.get("first")
                      and len(cmp_.get("instances", [])) == instances and not res["wave"].get("truncated"),
                      "%s %s: the diagram has Inputs, Yours, Ref and Mismatch rows, all %d instance(s), opens at the "
                      "first mismatch, and is whole" % (sim, pid, instances))
            res = grade.submit(ctx, prob, prob.part("solution design"), sim)
            cmp_ = res.get("compare") or {}
            check(res["solved"] and cmp_.get("compared") and cmp_.get("mismatches") == 0
                  and cmp_.get("first") is None and cmp_.get("cached"),
                  "%s %s: the reference design shows no mismatch, and the reference run came from the cache (%d instance(s))" % (
                      sim, pid, len(cmp_.get("instances", []))))
    check(os.listdir(config.RUNS_DIR) == [], "temporary run folders are removed")
    return 0


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\n%d failed" % len(failures) if failures else "\nall checks passed")
    sys.exit(1 if failures else 0)
