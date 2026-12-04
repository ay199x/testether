#!/usr/bin/env python3
"""Both ways of running xsim give the same results: the one-process run (xsim_flow "standalone",
the default) and the three steps xvlog, xelab and xsim (xsim_flow "steps", for a Vivado that
refuses the first). For one problem of every stage it runs, on xsim through both flows: the
solution against the reference testbench, the solution against the model testbench and the first
planted bug against the reference testbench. Each pair must give the same verdict and the same
printed lines. Not part of the gate; run it after changing eb/sim.py, and on a new Vivado.

    python tests/check_xsim_flows.py [--jobs 4]

Any other check runs under one flow with ETHERBITS_XSIM_FLOW, for example
    ETHERBITS_XSIM_FLOW=steps python tests/check_watchdog.py
"""
import concurrent.futures
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_flows_")
os.environ["ETHERBITS_WORKSPACE"] = os.path.join(TMP, "workspace")
sys.path.insert(0, ROOT)

from eb import config, grade, problems as probmod, sim as simmod  # noqa: E402

# one per stage: what each covers beside its stage's designs
SAMPLE = (
    ("00-toolbox", "03-generate-loops", "the model lesson"),
    ("01-streams", "07-axis-fifo", "uses: of earlier designs"),
    ("02-crc", "07-crc32-byte", ""),
    ("03-mac-tx", "08-tb-sv-queues", "a SystemVerilog testbench (lang: sv)"),
    ("04-mac-rx", "09-tb-uvm-mac", "UVM (-L uvm and the timescale override)"),
    ("05-rgmii", "05-rgmii-phy-if", ""),
    ("06-ethernet", "05-tb-pcap", "data files in, a capture out"),
    ("07-arp", "07-arp", ""),
    ("08-ipv4", "08-ip-complete", ""),
    ("09-udp", "07-udp-complete", ""),
    ("10-echo", "02-fpga-core", "the whole stage 10 core"),
    ("11-fast", "07-fast-echo", "the stage 11 core"),
)


def main():
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 1
    tools = simmod.find_tools()
    if "xsim" not in simmod.available(tools):
        print("Vivado's xsim was not found: nothing to compare")
        return 1
    stages, by_id = probmod.load_all()
    base = config.load()
    work = []
    for stage, pid, why in SAMPLE:
        prob = by_id.get(pid)
        if prob is None:
            print("FAIL  no problem %s (stage %s)" % (pid, stage))
            return 1
        cases = [("solution, reference testbench", prob.part("solution design"), prob.part("ref tb")),
                 ("solution, model testbench", prob.part("solution design"), prob.part("solution tb"))]
        if prob.mutants:
            cases.append(("planted bug 1, reference testbench", prob.mutants[0][1], prob.part("ref tb")))
        for label, design, tb in cases:
            for flow in ("standalone", "steps"):
                work.append((prob, why, label, flow, design, tb))
    t0 = time.time()

    def one(item):
        prob, why, label, flow, design, tb = item
        ctx = grade.Context(dict(base, xsim_flow=flow), tools)
        res = grade.simulate(ctx, prob, design, tb, "xsim", wave=False, refs_only=True)
        return item, res

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        done = list(pool.map(one, work))
    results = {}
    for (prob, why, label, flow, design, tb), res in done:
        results[(prob.id, label, flow)] = (prob, why, res)
    failures = 0
    seen = set()
    for (pid, label, flow) in sorted(results):
        if (pid, label) in seen:
            continue
        seen.add((pid, label))
        prob, why, a = results[(pid, label, "standalone")]
        _, _, b = results[(pid, label, "steps")]
        same = a["verdict"] == b["verdict"] and a.get("run_log", "") == b.get("run_log", "")
        steps_b = [s["step"] for s in b.get("steps", [])]
        lines = len([ln for ln in a.get("run_log", "").splitlines() if ln.strip()])
        failures += not same
        print("%s %3d %-24s %-36s verdict %s / %s, %d printed lines %s; steps %s (%.1f s / %.1f s)%s" % (
            "ok   " if same else "FAIL ", prob.number, pid, label, a["verdict"], b["verdict"], lines,
            "the same" if a.get("run_log") == b.get("run_log") else "DIFFER", "+".join(steps_b),
            a.get("secs", 0), b.get("secs", 0), "  [%s]" % why if why and label.startswith("solution, ref") else ""))
        if not same:
            al, bl = a.get("run_log", "").splitlines(), b.get("run_log", "").splitlines()
            for k in range(max(len(al), len(bl))):
                x = al[k] if k < len(al) else "<none>"
                y = bl[k] if k < len(bl) else "<none>"
                if x != y:
                    print("        first difference at line %d:\n          standalone: %s\n          steps:      %s" % (
                        k + 1, x[:150], y[:150]))
                    break
    left = os.listdir(config.RUNS_DIR) if os.path.isdir(config.RUNS_DIR) else []
    print("\n%d of %d pairs give the same verdict and the same printed lines on both xsim flows (%.0f s)%s" % (
        len(seen) - failures, len(seen), time.time() - t0, "; run folders left: %s" % left if left else ""))
    return 1 if failures or left else 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(rc)
