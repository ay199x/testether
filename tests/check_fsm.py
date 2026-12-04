#!/usr/bin/env python3
"""The state diagrams of the stack map, checked against the code (docs: stack.json, "fsm").

For every module with a diagram:
1. its states are exactly the STATE_ localparams of the module in the problem's solution;
2. every transition the state register makes in the trace runs is an arrow of the diagram (a
   state that holds for a clock needs its loop drawn);
3. every state that loops says what it waits for and is marked as waiting for the wire or on
   our own logic, and a state that is never left in place has no such mark.
The trace runs: the lab's testbench around each core with the Other traffic scenario (ARP
requests, datagrams to a closed port and to another MAC, bad FCS) and the Cold start scenario
(the core asks ARP), each a few hundred frames, with a watcher on every state register.

    python tests/check_fsm.py [--sim xsim|iverilog]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_fsm_check_")
os.environ.setdefault("ETHERBITS_WORKSPACE", os.path.join(TMP, "workspace"))
sys.path.insert(0, ROOT)

from eb import config, grade, lab, labtb, problems as probmod, scenario as S, sim as simmod  # noqa: E402
from eb.walk import fsm_clock as clock_of, state_names as localparams  # noqa: E402

failures = []


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label, flush=True)
    if not cond:
        failures.append(label)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="xsim", choices=["xsim", "iverilog"])
    args = ap.parse_args()
    cfg = config.load()
    tools = simmod.find_tools()
    ctx = grade.Context(cfg, tools)
    _, by_id = probmod.load_all()
    with open(os.path.join(config.STATIC_DIR, "data", "stack.json"), encoding="utf-8") as f:
        stack = json.load(f)
    designs = {"baseline": [m for m in stack["modules"] if m.get("fsm")],
               "fast": [m for m in stack.get("fast", {}).get("modules", []) if m.get("fsm")]}
    for core, mods in designs.items():
        fsms = [(mod, f) for mod in mods for f in mod["fsm"]]
        if not fsms:
            continue
        # 1 and 3: the diagram against the localparams, and its marks
        for mod, f in fsms:
            code = by_id[f["problem"]].part("solution design")
            values = localparams(code, f["module"])
            names = set(values.values())
            drawn = {s["name"] for s in f["states"]}
            check(names and names == drawn, "[%s] %s: the diagram's states are the code's localparams (%s)" % (
                core, f["module"], ", ".join(sorted(names - drawn) or sorted(drawn - names) or ["same"])))
            loops = {e["from"] for e in f["edges"] if e["from"] == e["to"]}
            bad = [s["name"] for s in f["states"] if (s["name"] in loops) != bool(s.get("wait"))]
            bad += [s["name"] for s in f["states"] if s.get("wait") not in (None, "wire", "logic")]
            bad += [s["name"] for s in f["states"] if s.get("wait") and not s.get("waits_for")]
            check(not bad, "[%s] %s: every looping state says what it waits for and of which kind; no other state does%s" % (
                core, f["module"], "" if not bad else ": " + ", ".join(bad)))
        # 2: the transitions in the trace runs
        watch = [(clock_of(f["state"]), f["state"]) for _, f in fsms]
        seen = {i: set() for i in range(len(fsms))}
        for name, count in (("other", 300), ("cold", 260)):
            scn = S.variant(S.load_all()[name], None)
            sch = S.generate(scn, count)
            out_path = os.path.join(TMP, "%s_%s.txt" % (core, name))
            files, _ = lab.core_files(core, True, by_id)
            tb, data = labtb.testbench(sch, scn["clock"], dut=core, extra=labtb.fsm_text(watch))
            res = simmod.simulate(files + [("tb.v", tb)], "tb", False, args.sim, tools, cfg, wave=False,
                                  time_limit_ns=50_000_000, data=data, wall_limit_s=3600, keep={"lab_out.txt": out_path},
                                  long_run=True)
            ok = os.path.isfile(out_path)
            check(ok and res["verdict"] == "pass", "[%s] the %s trace ran (%s, %.0f s)" % (core, name, res["verdict"], res["secs"]))
            if not ok:
                print((res.get("log") or "")[-2000:])
                continue
            with open(out_path, encoding="utf-8") as f:
                for line in f:
                    p = line.split()
                    if p and p[0] == "T":
                        seen[int(p[1])].add((int(p[2]), int(p[3])))
        for i, (mod, f) in enumerate(fsms):
            values = localparams(by_id[f["problem"]].part("solution design"), f["module"])
            arrows = {(e["from"], e["to"]) for e in f["edges"]}
            named = {(values.get(a, a), values.get(b, b)) for a, b in seen[i]}
            missing = sorted(named - arrows)
            check(seen[i] and not missing, "[%s] %s: every transition of the trace runs is drawn (%d seen)%s" % (
                core, f["module"], len(named), "" if not missing else "; not drawn: %s" % missing))
    shutil.rmtree(TMP, ignore_errors=True)
    print("\n%d failed" % len(failures) if failures else "\nall state diagrams match the code")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
