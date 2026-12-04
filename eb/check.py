"""`doctor` checks the tools; `selftest` checks every problem against its own answers."""
import concurrent.futures
import datetime
import os
import platform
import tempfile

from . import config, grade, problems as probmod, sim as simmod

SMOKE_DUT = """`timescale 1ns / 1ps
module smoke_dut (input wire a, output wire y);
    assign y = ~a;
endmodule
"""
SMOKE_TB = """`timescale 1ns / 1ps
module tb;
    reg a = 1'b0;
    wire y;
    smoke_dut dut (.a(a), .y(y));
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, tb);
        #5;
        if (y !== 1'b1) $display("TEST FAILED");
        else $display("TEST PASSED");
        $finish;
    end
endmodule
"""
VERSION_ARGS = {"iverilog": ["-V"], "vvp": ["-V"], "xvlog": ["--version"],
                "xelab": ["--version"], "xsim": ["--version"], "vivado": ["-version"]}


def doctor():
    from . import machine
    cfg = config.load()
    found = simmod.locate()
    tools = simmod.find_tools()
    config.ensure_dirs()
    print("EtherBits doctor\n")
    print("System: %s, Python %s\n" % (platform.platform(), platform.python_version()))
    state, why = machine.status(machine.read())
    print("Settings of this machine (workspace/settings.json): %s" % (
        "written by setup on this machine" if state == "ok" else
        "none yet: run setup (run.bat setup, or sh run.sh setup)" if state == "missing" else
        why + "; they are not used. Run setup."))
    print("\nWhere each tool was found (in the folder the settings name, on PATH, or in the usual install places):")
    # the Vivado tools leave log files wherever they run, so give them a folder of their own
    scratch = simmod.make_run_dir("doctor_")
    try:
        for fam, names in (("iverilog", machine.ICARUS_TOOLS), ("vivado", machine.VIVADO_TOOLS)):
            info = found[fam]
            for name in names:
                path = tools.get(name)
                if not path:
                    print("  %-9s not found" % name)
                    continue
                res = simmod.run_cmd([path] + VERSION_ARGS[name], scratch, 180)
                first = next((ln.strip() for ln in res["out"].split("\n") if ln.strip()), "")
                print("  %-9s %s\n            found %s; %s" % (name, path, machine.HOW.get(info["how"], "?"), first[:90]))
    finally:
        simmod.remove_dir(scratch)
    sims = simmod.available(tools)
    if not sims:
        print("\nNo simulator was found. Run setup, which looks for Vivado and Icarus Verilog and writes where they")
        print("are; if Vivado is in an unusual place, name it: %s" % machine.setup_example())
        return 1
    failed = False
    flow = simmod.xsim_flow(cfg)
    print("\nSmoke test (compile, run, read the waveform):")
    for sim in sims:
        res = simmod.simulate([("design.v", SMOKE_DUT), ("tb.v", SMOKE_TB)], "tb", False,
                              sim, tools, cfg)
        ok = res["verdict"] == "pass" and res["wave"] and res["wave"]["signals"]
        print("  %-9s %s  (%.1f s%s)" % (sim, "ok" if ok else "FAILED", res["secs"],
                                         ", the %s flow" % flow if sim == "xsim" else ""))
        if not ok:
            failed = True
            print("    verdict=%s stage=%s waveform=%s" % (
                res["verdict"], res["stage"], "yes" if res["wave"] else "no"))
            for line in res["log"].split("\n")[-25:]:
                print("    | " + line)
            if sim == "xsim":
                other = "steps" if flow == "standalone" else "standalone"
                res2 = simmod.simulate([("design.v", SMOKE_DUT), ("tb.v", SMOKE_TB)], "tb", False,
                                       sim, tools, dict(cfg, xsim_flow=other))
                if res2["verdict"] == "pass" and res2["wave"] and res2["wave"]["signals"]:
                    print("    The %s flow works on this machine: run setup, which records it as the setting "
                          "xsim_flow in workspace/settings.json." % other)
    if "xsim" not in sims:
        # Icarus alone runs the site, but everything a learner starts is meant to run on Vivado's xsim
        failed = True
        print("\nVivado was not found, so everything runs on Icarus Verilog and Synthesize is off. Run setup with "
              "Vivado's folder: %s" % machine.setup_example())
    print("\nxsim flow (the setting xsim_flow): %s" % flow)
    print("Synthesize button: %s" % (
        "ready (vivado found), target part %s" % cfg["part"] if tools.get("vivado")
        else "off until Vivado is found (run setup)"))
    default, _, note = simmod.pick(None, "any", tools, cfg)
    print("Simulator for everything a learner starts: %s%s" % (simmod.label(default, tools), (" (%s)" % note) if note else ""))
    print("xsim runs at once on the site (xsim_jobs): %s" % cfg.get("xsim_jobs", 1))
    return 1 if failed else 0


def _tail(text, n=14):
    lines = [ln for ln in text.rstrip("\n").split("\n")]
    return lines[-n:]


def _checks(prob):
    """(label, design, testbench, wanted) for one problem on one simulator.

    'fails' means compiled and ran, and did not pass: a design that does not even compile next
    to the reference testbench proves nothing about the testbench. The starter testbench is the
    bare shell, which never instantiates the design, so the starter design is compiled and run
    against the reference testbench instead."""
    part = prob.part
    checks = [
        ("solution passes the reference testbench", part("solution design"), part("ref tb"), "pass"),
        ("solution passes the model testbench", part("solution design"), part("solution tb"), "pass"),
        ("starter design and starter testbench compile", part("starter design"), part("starter tb"), "compile"),
    ]
    if not prob.design_given:
        checks.insert(2, ("starter design compiles and fails the reference testbench", part("starter design"),
                          part("ref tb"), "fails"))
    if prob.uvm:
        # a UVM skeleton is more than the shell; it must at least compile against the reference
        checks.append(("starter testbench compiles with the reference design", part("solution design"),
                       part("starter tb"), "compile"))
    for desc, code in prob.mutants:
        checks.append(("reference testbench catches: " + desc, code, part("ref tb"), "fails"))
        checks.append(("model testbench catches: " + desc, code, part("solution tb"), "fails"))
    return checks


def static_problems(prob):
    """Checks that need no simulator."""
    out = []
    if not prob.uvm and not probmod.is_shell(prob.part("starter tb")):
        out.append("starter testbench is not the bare shell (module tb;, one comment line, endmodule)")
    if prob.design_given and prob.part("starter design") != prob.part("solution design"):
        out.append("design: given, but the starter design is not the solution design")
    return out


def _judge(prob, results):
    """One problem's verdict from its (simulator, check, result) runs: (clean, report lines)."""
    problems = list(prob.errors) + static_problems(prob)
    notes = []
    ran = []
    for sim, (label, design, tb, want), res in results:
        if sim not in ran:
            ran.append(sim)
        if want == "pass":
            ok = res["verdict"] == "pass"
        elif want == "fails":
            ok = bool(res.get("compiled")) and res["verdict"] != "pass"
        else:
            ok = bool(res.get("compiled"))
        if res.get("retried"):
            notes.append("   note: [%s] %s: stopped by the wall-clock limit beside other jobs; run again alone: %s" % (
                sim, label, "stopped by the limit again" if res.get("wall_clock")
                else "verdict=%s in %.1f s" % (res["verdict"], res.get("secs", 0.0))))
        if not ok:
            problems.append("[%s] %s  (verdict=%s, stage=%s%s)" % (
                sim, label, res["verdict"], res.get("stage"),
                ", timed out" if res.get("timed_out") else ""))
            problems.extend("      | " + ln for ln in _tail(res["log"]))
    note = "  (%s)" % ", ".join(ran) if ran else ""
    name = "%3d %s" % (prob.number, prob.id)
    if problems:
        return False, ["[FAIL] %s%s" % (name, note)] + ["   " + p for p in problems] + notes
    return True, ["[ ok ] %s%s" % (name, note)] + notes


def selftest(sim_choice="auto", only=None, jobs=1, report=None):
    cfg = config.load()
    tools = simmod.find_tools()
    ctx = grade.Context(cfg, tools)
    stages, by_id = probmod.load_all()
    sims = simmod.available(tools)
    if not sims:
        print("No simulator was found. Run setup, then `python etherbits.py doctor`.")
        return 1
    if sim_choice == "all":
        use = sims
    elif sim_choice == "auto":
        use = [simmod.choose(None, "any", tools, cfg)[0]]
    elif sim_choice in sims:
        use = [sim_choice]
    else:
        print("%s was not found (doctor shows where the tools are looked for)." % sim_choice)
        return 1

    lines = ["EtherBits selftest  %s  simulators: %s" % (
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), ", ".join(use))]
    chosen = [p for stage in stages for p in stage["problems"] if not only or only in p.id]
    clean = 0
    # every simulation is independent, so they can run side by side; the results are still
    # printed problem by problem, in order, so the output does not depend on the job count
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(jobs)))
    planned = []
    deferred = []
    try:
        for prob in chosen:
            work = []
            for sim in use:
                if prob.needs == "xsim" and sim != "xsim":
                    continue
                for check in _checks(prob):
                    label, design, tb, want = check
                    work.append((sim, check, pool.submit(grade.simulate, ctx, prob, design, tb, sim,
                                                         wave=False, refs_only=True)))
            planned.append((prob, work))
        for prob, work in planned:
            results = [(sim, check, future.result()) for sim, check, future in work]
            if int(jobs) > 1 and any(res.get("wall_clock") for _, _, res in results):
                # Beside other jobs a long run can pass a wall-clock limit that it meets on its
                # own. Judge this problem once the other jobs are done, after running each such
                # run again alone, under the same limit.
                deferred.append((len(lines), prob, results))
                lines.append("")
                print("[wait] %3d %s  (a run was stopped by the wall-clock limit beside other jobs; "
                      "it runs again alone at the end)" % (prob.number, prob.id), flush=True)
                continue
            ok, out = _judge(prob, results)
            clean += ok
            lines.append("\n".join(out))
            print(lines[-1], flush=True)
    finally:
        # after Ctrl+C, drop the runs that have not started (cancel_futures needs Python 3.9)
        for _, work in planned:
            for item in work:
                item[2].cancel()
        pool.shutdown(wait=True)
    for index, prob, results in deferred:
        again = []
        for sim, check, res in results:
            if res.get("wall_clock"):
                label, design, tb, want = check
                res = grade.simulate(ctx, prob, design, tb, sim, wave=False, refs_only=True)
                res["retried"] = True
            again.append((sim, check, res))
        ok, out = _judge(prob, again)
        clean += ok
        lines[index] = "\n".join(out)
        print(lines[index], flush=True)
    total = len(chosen)
    lines.append("SUMMARY: %d of %d problems clean" % (clean, total))
    print(lines[-1])
    report = report or os.path.join(config.ROOT, "selftest_report.txt")
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("Report written to %s" % report)
    return 0 if clean == total else 1
