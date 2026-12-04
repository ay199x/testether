#!/usr/bin/env python3
"""Checks the server end to end against stand-in simulators.

No real simulator is needed: two small scripts play the parts of iverilog and vvp. The stand-in
"passes" a run only when the design text is one of the reference solutions, which is enough to
exercise Run my testbench (with its grading), Submit, time limits, saving and the waveform path.
A stand-in for Vivado's xelab plays the one-process xsim run. Runs on Linux, macOS and Windows.

    python tests/test_server.py
"""
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_test_")
os.environ["ETHERBITS_WORKSPACE"] = os.path.join(TMP, "workspace")
os.environ["EB_FAKE_SOLUTIONS"] = os.path.join(TMP, "solutions.json")
sys.path.insert(0, ROOT)

from eb import config, grade, problems as probmod, sim as simmod, web  # noqa: E402

FAKE_IVERILOG = r'''import json, sys
args = sys.argv[1:]
out = args[args.index("-o") + 1]
files = {}
for a in args:
    if a.endswith((".v", ".sv")):
        with open(a, encoding="utf-8") as f:
            files[a] = f.read()
for name, text in files.items():
    if "SYNTAX_ERROR" in text:
        print("%s:3: syntax error" % name)
        sys.exit(2)
with open(out, "w", encoding="utf-8") as f:
    json.dump(files, f)
'''

FAKE_VVP = r'''import hashlib, json, os, re, sys, time
with open(sys.argv[-1], encoding="utf-8") as f:
    files = json.load(f)
design = next(v for k, v in files.items() if k.startswith("design"))
tb = next(v for k, v in files.items() if k.startswith("tb"))
dog = next((v for k, v in files.items() if k.startswith("eb_watchdog")), "")
if "FAKE_HANG" in tb:
    time.sleep(600)
if "FAKE_SLOW" in tb:
    t_start = time.time()
    time.sleep(1.5)
    if os.environ.get("EB_FAKE_LOG"):
        # one file per run: on Windows two processes appending to one file at the same instant
        # can lose a line (an append there is a seek to the end, then a write)
        name = "%d_%.6f.txt" % (os.getpid(), t_start)
        with open(os.path.join(os.environ["EB_FAKE_LOG"], name), "w", encoding="utf-8") as f:
            f.write("%.3f %.3f\n" % (t_start, time.time()))
if "FAKE_LONG" in tb:
    time.sleep(30)
if "FAKE_LAT" in tb:
    for n, ns in ((1, 900), (2, 950), (3, 1000), (4, 1100)):
        print("LAT %d %d %d %d" % (n, 64 if n < 3 else 1500, 1000000 * n, 1000000 * n + ns * 1000))
if "FAKE_FLOOD" in tb:
    while True:
        sys.stdout.write("spam " * 2000 + "\n")
for name in sorted(os.listdir(".")):
    if name.endswith(".hex") and name != "out_frames.hex":
        print("DATA %s %s" % (name, open(name, encoding="utf-8").read().split()[0]))
if "FAKE_FRAMES" in tb:
    with open("out_frames.hex", "w", encoding="utf-8") as f:
        f.write("0a5\n0b6\n1c7\n0d8\n1e9\n")
with open(os.environ["EB_FAKE_SOLUTIONS"], encoding="utf-8") as f:
    good = set(json.load(f))
right = hashlib.sha1(design.encode("utf-8")).hexdigest() in good
# the ports of reg_en (the first problem) inside the dut scope; q is a5 from a right design
# and 5a from a wrong one, so that Submit's Yours and Ref rows differ
open("dump.vcd", "w", encoding="utf-8").write("""$timescale 1ps $end
$scope module tb $end
$var reg 1 ! clk $end
$var wire 8 # q [7:0] $end
$scope module dut $end
$var wire 1 ! clk $end
$var wire 1 $ rst $end
$var wire 1 ( en $end
$var wire 8 & d [7:0] $end
$var wire 8 # q [7:0] $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
0$
1(
b0 &
bx #
#4000
1!
#8000
0!
QVALUE #
#12000
1!
""".replace("QVALUE", "b10100101" if right else "b1011010"))
# report what was compiled: the designs named in uses:, and the watchdog's limit
for name in sorted(files):
    if name.startswith("uses_"):
        print("USES %s %s" % (name, hashlib.sha1(files[name].encode("utf-8")).hexdigest()))
limit = re.search(r"#\(64'd(\d+)\)", dog)
print("LIMIT %s" % (limit.group(1) if limit else "none"))
if "FAKE_SIMHANG" in tb:
    # a testbench that never calls $finish: the watchdog module ends the run
    print("printed before the hang")
    if dog:
        print("EB_WATCHDOG_STOP")
        print("eb_watchdog.v:5: $finish called at 1000000000 (1ps)")
    sys.exit(0)
if "FAKE_PASSALL" in tb:
    right = True
if "FAKE_FAILALL" in tb:
    right = False
if right:
    print("TEST PASSED")
else:
    print("t=12 ns: q = xx, expected 00")
    print("TEST FAILED: 1 errors")
'''

# Vivado's xelab in the one-process form the site uses (--standalone -prj eb.prj ... -R): it
# reads the files named on the project file's line, stops on an error the way xelab reports one,
# and otherwise runs the files as the vvp stand-in does, after xelab's marker line.
FAKE_XELAB = r'''import json, os, subprocess, sys
args = sys.argv[1:]
print("Vivado Simulator v2099.1")
if "--version" in args:
    sys.exit(0)
prj = args[args.index("-prj") + 1]
names = open(prj, encoding="utf-8").read().split()[2:]
files = {}
for n in names:
    with open(n, encoding="utf-8") as f:
        files[n] = f.read()
for n, t in files.items():
    if "SYNTAX_ERROR" in t:
        print("ERROR: [VRFC 10-4982] syntax error near 'SYNTAX_ERROR' [%s:3]" % os.path.abspath(n))
        sys.exit(1)
with open("sim.vvp", "w", encoding="utf-8") as f:
    json.dump(files, f)
print("Built simulation snapshot ebsim")
sys.stdout.flush()
sys.exit(subprocess.call([sys.executable, os.environ["EB_FAKE_VVP"], "sim.vvp"]))
'''

# The three-step xsim flow (xsim_flow "steps"): xvlog reads the files into the work library, xelab
# makes the snapshot, xsim runs it as the vvp stand-in does. This xelab refuses the one-process run,
# as a Vivado whose licence does not allow it would.
FAKE_XVLOG = r'''import json, os, sys
files = {}
for a in sys.argv[1:]:
    if a.endswith((".v", ".sv")):
        with open(a, encoding="utf-8") as f:
            files[a] = f.read()
for n, t in files.items():
    if "SYNTAX_ERROR" in t:
        print("ERROR: [VRFC 10-4982] syntax error near 'SYNTAX_ERROR' [%s:3]" % os.path.abspath(n))
        sys.exit(1)
os.makedirs("xsim.dir", exist_ok=True)
with open(os.path.join("xsim.dir", "work.json"), "w", encoding="utf-8") as f:
    json.dump(files, f)
'''

FAKE_XELAB_STEPS = r'''import os, shutil, sys
args = sys.argv[1:]
print("Vivado Simulator v2099.1")
if "--version" in args:
    sys.exit(0)
if "--standalone" in args:
    print("ERROR: [XSIM 43-3999] standalone simulation is not allowed with this licence")
    sys.exit(1)
shutil.copyfile(os.path.join("xsim.dir", "work.json"), os.path.join("xsim.dir", "ebsim.json"))
print("Built simulation snapshot ebsim")
'''

FAKE_XSIM = r'''import os, shutil, subprocess, sys
shutil.copyfile(os.path.join("xsim.dir", sys.argv[1] + ".json"), "sim.vvp")
sys.exit(subprocess.call([sys.executable, os.environ["EB_FAKE_VVP"], "sim.vvp"]))
'''

failures = []
# talk to the local server directly, whatever proxy the machine is set up with
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label)
    if not cond:
        failures.append(label)


def make_tool(bin_dir, name, text):
    """Writes a stand-in tool and returns the path it is started by.

    The tool itself is a Python script. A two-line launcher starts it with this same Python:
    a batch file on Windows (the form Vivado's own tools take there), a shell script elsewhere.
    """
    script = os.path.join(bin_dir, name + "_standin.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name == "nt":
        path = os.path.join(bin_dir, name + ".bat")
        with open(path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write('@echo off\n"%s" "%s" %%*\n' % (sys.executable, script))
    else:
        path = os.path.join(bin_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, script))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


def main():
    bin_dir = os.path.join(TMP, "bin")
    os.makedirs(bin_dir)
    tools = {name: None for name in ("iverilog", "vvp", "xvlog", "xelab", "xsim", "vivado")}
    for name, text in (("iverilog", FAKE_IVERILOG), ("vvp", FAKE_VVP)):
        tools[name] = make_tool(bin_dir, name, text)
    os.environ["EB_FAKE_VVP"] = os.path.join(bin_dir, "vvp_standin.py")
    # Vivado's tools: only xelab runs; xvlog and xsim must be there for xsim to count as found
    xsim_tools = {"xelab": make_tool(bin_dir, "xelab", FAKE_XELAB),
                  "xvlog": make_tool(bin_dir, "xvlog", "print('xvlog')\n"),
                  "xsim": make_tool(bin_dir, "xsim", "print('xsim')\n")}

    server, app, port = web.make_server(0)
    port = server.server_address[1]
    app.tools.clear()
    app.tools.update(tools)
    with open(os.environ["EB_FAKE_SOLUTIONS"], "w") as f:
        json.dump([hashlib.sha1(p.part("solution design").encode("utf-8")).hexdigest()
                   for p in app.by_id.values()], f)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port

    def get(path):
        return json.load(OPENER.open(base + path))

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.load(OPENER.open(req))

    def run_tb(body):
        """Run my testbench to its end: (the learner's run, the grading rows, the summary)."""
        view = post("/api/run", dict(body, wait=True))
        return grade.run_steps(view)

    def status_of(path, headers=None):
        try:
            OPENER.open(urllib.request.Request(base + path, headers=headers or {}))
            return 200
        except urllib.error.HTTPError as exc:
            return exc.code

    def status_of_post(path, body):
        try:
            OPENER.open(urllib.request.Request(base + path, data=json.dumps(body).encode("utf-8"),
                                               headers={"Content-Type": "application/json"}))
            return 200
        except urllib.error.HTTPError as exc:
            return exc.code

    def refusal_of_post(path, body):
        """(status, error text) of a POST the server is expected to refuse."""
        try:
            return 200, json.load(OPENER.open(urllib.request.Request(
                base + path, data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}))).get("error", "")
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8")).get("error", "")
            except ValueError:
                return exc.code, ""

    state = get("/api/state")
    check(state["sims"] == ["iverilog"] and not state["vivado"], "state reports the tools")
    check(sum(len(s["problems"]) for s in state["stages"]) == len(app.by_id), "state lists every problem")
    # the displayed name: one setting, "name" in config.json, used by the page, the welcome text,
    # the export and the README heading
    from eb import naming
    check(state["name"] == naming.current() and "{name}" not in state["welcome"] and naming.current() in state["welcome"],
          "the page's name and the welcome text come from the setting (%s)" % state["name"])
    check(naming.readme_heading() == naming.current(), "the README heading is the name in config.json (%s / %s)" % (
        naming.readme_heading(), naming.current()))
    with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as f:
        index_html = f.read()
    with open(os.path.join(ROOT, "static", "js", "app.js"), encoding="utf-8") as f:
        app_js = f.read()
    check("$('#brand').textContent = st.name" in app_js and "document.title = title ? title + ' - ' + S.state.name" in app_js and
          'id="foot-name"' in index_html, "the bar, the title and the footer take the name from the state")
    # the README's journey is generated from the site's data, and must be current
    import subprocess
    jr = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_journey_svg.py"), "--check"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    check(jr.returncode == 0, "docs/journey.svg is what journey.json and stack.json give (%s)" % jr.stdout.strip()[-120:])

    for pid, prob in app.by_id.items():
        check(not prob.errors, "%s has every required section" % pid)

    pid = app.order[0]
    prob = app.by_id[pid]
    view = get("/api/problem?id=" + pid)
    check(view["design"] == prob.part("starter design") and view["hints"] == [], "a new problem opens with the starter code")

    res, rows, summ = run_tb({"id": pid, "design": view["design"], "tb": view["tb"]})
    check(res["verdict"] == "fail" and res["compiled"], "Run: the starter design fails")
    check(res["sim"] == "iverilog" and "Vivado" in (res.get("sim_note") or "") and res["sim_label"].startswith("Icarus Verilog"),
          "without Vivado the run goes to Icarus, and the result says so first")
    check(summ["reason"] == "shell" and rows == [], "Run on the bare shell grades nothing")
    res, rows, summ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_PASSALL"})
    check(res["verdict"] == "pass" and res["compiled"], "Run: the learner's testbench on the learner's design comes first")
    check(res["wave"] and len(res["wave"]["signals"]) == 7 and res["wave"]["end"] == 12000, "Run: the waveform is parsed")
    check([s.get("alias") for s in res["wave"]["signals"]] == [None, None, 0, None, None, None, 1]
          and "ch" not in res["wave"]["signals"][6], "a net seen from two scopes is sent once")
    check(res.get("compare") is None and "default" not in res["wave"], "Run keeps the plain diagram of the learner's run")

    res = post("/api/submit", {"id": pid, "design": prob.part("solution design")})
    check(res["solved"] and res["progress"]["design_solved"], "Submit: the reference design is accepted")
    check(res["wave"] and len(res["wave"]["signals"]) > 7, "Submit: the reference testbench's waveform comes back")
    check("LIMIT 1000000" in res["log"], "the watchdog limit defaults to 1 ms")
    cmp_ = res["compare"] or {}
    check(cmp_.get("compared") and cmp_.get("mismatches") == 0 and cmp_.get("first") is None and not cmp_.get("cached"),
          "Submit: a right design matches the reference run, which is simulated the first time")
    check(len([n for n in os.listdir(os.path.join(config.WORK_DIR, "cache")) if n != "rows"]) == 1,
          "the reference run is kept in workspace/cache")
    res = post("/api/submit", {"id": pid, "design": prob.mutants[0][1]})
    check(not res["solved"] and res["progress"]["design_solved"], "Submit: a wrong design is rejected and earlier success is kept")
    cmp_ = res["compare"] or {}
    names = [s["name"] for s in res["wave"]["signals"]]
    check(cmp_.get("cached") and cmp_.get("mismatches") == 1 and cmp_.get("first") == 8000 and res["wave"]["start"] == 8000,
          "Submit: a wrong design shows a mismatch where q differs, and the reference run comes from the cache")
    check(["Inputs.clk", "Inputs.rst", "Inputs.en", "Inputs.d", "Yours.q", "Ref.q", "Mismatch"] == res["wave"]["default"]
          and all(n in names for n in res["wave"]["default"]) and "tb.dut.q" in names,
          "Submit: the diagram shows inputs, Yours, Ref and Mismatch, and keeps every other signal for the chooser")
    yours = res["wave"]["signals"][names.index("Yours.q")]
    ref = res["wave"]["signals"][names.index("Ref.q")]
    check(yours.get("alias") == 1 and ref["ch"][-1] == [8000, "10100101"], "Yours points at the learner's q; Ref carries the reference q")

    # Run my testbench grades the testbench too: the reference design, then every planted bug
    check(summ["graded"] and summ["accepts_ref"] and summ["caught"] == 0 and not summ["progress"]["tb_ok"],
          "Run: a testbench that passes everything accepts the reference and catches nothing")
    check([r["kind"] for r in rows] == ["ref"] + ["bug"] * len(prob.mutants) and all(not r["caught"] for r in rows[1:])
          and all(r.get("desc") for r in rows[1:]), "Run: one row for the reference design and one per planted bug, with its description")
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": prob.part("solution tb")})
    check(res["verdict"] == "pass" and summ["graded"] and summ["ok"] and summ["caught"] == len(prob.mutants)
          and summ["progress"]["tb_ok"] and summ["progress"]["tb_caught"] == len(prob.mutants),
          "Run: the model testbench passes the design and catches every planted bug; the mark turns green")
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": "// FAKE_PASSALL"})
    check(summ["graded"] and summ["caught"] == 0 and summ["progress"]["tb_ok"] and summ["progress"]["tb_caught"] == len(prob.mutants),
          "a weaker testbench later keeps the earlier mark and the best count, as before")
    check(any(r.get("cached") for r in rows), "a row whose files did not change is not run again")
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": "// FAKE_FAILALL"})
    check(res["verdict"] == "fail" and summ["reason"] == "rejects_ref" and len(rows) == 1 and not summ["graded"],
          "a testbench that rejects the reference design is not graded further")
    # a design that does not compile does not block the grading; a testbench that does not compile ends it
    res, rows, summ = run_tb({"id": pid, "design": "SYNTAX_ERROR", "tb": prob.part("solution tb")})
    check(not res["compiled"] and summ["graded"] and summ["ok"], "a design that does not compile does not block the grading")
    check(res["errors"] and res["errors"][0]["tab"] == "design" and res["errors"][0]["line"] == 3,
          "a compile error names its file, its line and the tab that holds it")
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": "SYNTAX_ERROR"})
    check(not res["compiled"] and summ["reason"] == "tb_compile" and len(rows) == 1 and rows[0]["errors"][0]["tab"] == "tb",
          "a testbench that does not compile ends the run after its errors")
    # Stop: the page's control ends whatever is still running
    t0 = time.time()
    job = post("/api/run", {"id": pid, "design": prob.part("solution design"), "tb": "// FAKE_LONG"})["job"]
    time.sleep(1.0)
    post("/api/stop", {"job": job})
    st = get("/api/run?job=" + job)
    while st["state"] == "running" and time.time() - t0 < 20:
        time.sleep(0.2)
        st = get("/api/run?job=" + job)
    steps = st["steps"]
    check(st["state"] == "stopped" and time.time() - t0 < 15 and steps[0].get("cancelled")
          and steps[-1]["kind"] == "summary" and steps[-1]["reason"] == "stopped",
          "Stop ends a run at once and nothing more is run after it")
    check(os.listdir(config.RUNS_DIR) == [], "a stopped run leaves no run folder behind")
    part = get("/api/run?job=%s&since=%d" % (job, len(steps) - 1))
    check(part["count"] == len(steps) and len(part["steps"]) == 1, "the page can ask for the steps it has not seen yet")
    check(all(p.uvm or probmod.is_shell(p.part("starter tb")) for p in app.by_id.values()),
          "every starter testbench is the bare shell (a UVM problem gives a skeleton)")

    res, _, _ = run_tb({"id": pid, "design": "SYNTAX_ERROR", "tb": view["tb"]})
    check(not res["compiled"] and res["stage"] == "compile" and "syntax error" in res["log"], "a compile error is reported")

    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_SIMHANG"})
    check(res["timed_out"] and res["time_limit_hit"] and res["verdict"] == "fail",
          "the watchdog stops a testbench that never calls $finish")
    check("printed before the hang" in res["log"] and "1 ms of simulated time" in res["log"],
          "after the watchdog, the output is kept and the limit is named")
    check("EB_WATCHDOG" not in res["log"] and "eb_watchdog" not in res["log"], "the watchdog's own lines are hidden")
    check(res["wave"] and res["wave"]["signals"], "after the watchdog, the waveform is still there")

    app.cfg["sim_timeout_s"]["iverilog"] = 2
    t0 = time.time()
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_HANG"})
    check(res["timed_out"] and time.time() - t0 < 10 and not res["time_limit_hit"],
          "a simulation that never lets time move on is stopped by the clock on the wall")
    # wall_limit: a problem whose runs are slow for a good reason gets a longer real-time limit
    app.cfg["sim_timeout_s"]["iverilog"] = 1
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_SLOW"})
    check(res["timed_out"] and res["wall_clock"], "a run of 1.5 s passes a 1 s wall-clock limit and is stopped")
    app.by_id[pid].meta["wall_limit"] = "4s"
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_SLOW"})
    check(not res["timed_out"] and app.by_id[pid].wall_limit_s == 4.0, "wall_limit: 4s lets the same run finish")
    app.cfg["sim_timeout_s"]["iverilog"] = 4
    app.by_id[pid].meta["wall_limit"] = "500ms"
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_SLOW"})
    check(not res["timed_out"], "wall_limit never lowers the limit in config.json (500ms against 4 s)")
    del app.by_id[pid].meta["wall_limit"]
    bad = probmod.parse("@@ meta\ntitle: x\ntop: x\nwall_limit: long\n", "09-x", "s")
    check(any("wall_limit" in e for e in bad.errors), "a bad wall_limit is reported")
    app.cfg["sim_timeout_s"]["iverilog"] = 20
    t0 = time.time()
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_FLOOD"})
    check(res["timed_out"] and time.time() - t0 < 15 and "too much output" in res["log"], "a flood of output is stopped")

    # @@ data files reach the run folder; out_frames.hex comes back as a capture to download
    app.by_id[pid].data = [("in_frames.hex", "0a5\n1ff\n")]
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_FRAMES"})
    app.by_id[pid].data = []
    check("DATA in_frames.hex 0a5" in res["log"], "an @@ data file is written next to the sources of a run")
    cap = res.get("capture") or {}
    check(cap.get("frames") == 2 and cap.get("url") == "/api/capture?id=" + pid,
          "a run that writes out_frames.hex offers its frames as a capture")
    raw = OPENER.open(base + cap.get("url", "/api/capture?id=" + pid)).read()
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import pcap as pcapmod
    check(raw[:4] == bytes.fromhex("d4c3b2a1") and pcapmod.pcap_to_frames(raw) == [bytes.fromhex("a5b6c7"), bytes.fromhex("d8e9")],
          "the capture is a pcap file with the frames the testbench wrote")
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": view["tb"]})
    check(res.get("capture") is None, "a run without out_frames.hex offers no capture")
    check(status_of("/api/capture?id=" + app.order[1]) == 404, "a problem with no capture yet answers 404")

    post("/api/hint", {"id": pid})
    res = post("/api/hint", {"id": pid})
    check(len(res["hints"]) == 2, "hints are revealed one at a time")
    res = post("/api/solution", {"id": pid})
    check(res["design"] == prob.part("solution design"), "the solution is returned")

    crlf = prob.part("solution design").replace("\n", "\r\n")
    res, _, _ = run_tb({"id": pid, "design": crlf, "tb": "// FAKE_PASSALL"})
    check(res["compiled"] and res["verdict"] in ("pass", "fail"), "code with Windows line endings runs")

    second_id = app.order[1]
    post("/api/save", {"id": second_id, "design": "x", "tb": probmod.SHELL_TB})
    my_tb = "module tb; // mine\nendmodule\n"
    post("/api/save", {"id": pid, "design": "x", "tb": my_tb})
    mine = get("/api/mytbs?id=" + app.order[2])
    check([i["id"] for i in mine["items"]] == [pid], "Copy my testbench lists earlier problems with a testbench of the learner's own")
    check(get("/api/mytb?id=" + pid)["tb"] == my_tb and status_of("/api/mytb?id=" + second_id) == 404,
          "a saved testbench is handed over; the shell is not")
    check(get("/api/mytbs?id=" + pid)["items"] == [], "nothing is offered from later problems")
    post("/api/save", {"id": pid, "design": "// mine", "tb": "// mine too"})
    check(get("/api/problem?id=" + pid)["design"] == "// mine", "code is saved and loaded again")
    res = post("/api/reset", {"id": pid, "which": "design"})
    check(res["design"] == prob.part("starter design") and res["tb"] == "// mine too", "Reset restores one file only")

    res = post("/api/synth", {"id": pid, "design": "x"})
    check(res["job"] is None and "Vivado" in res["error"], "Synthesize says when Vivado is missing")
    from eb import synth as synthmod
    p2 = probmod.parse("@@ meta\ntitle: t\ntop: m\nsynth_params: TARGET=XILINX WIDTH=4\n", "x")
    check(synthmod.params_arg(p2) == "TARGET:XILINX+WIDTH:4" and synthmod.params_arg(prob) == "-",
          "synth_params reach Vivado as name:value pairs, without = or commas")

    check(status_of("/api/problem?id=nope") == 404, "an unknown problem gives 404")
    check(status_of("/static/../etherbits.py") == 404, "files outside static/ are not served")
    check(status_of("/api/state", {"Host": "example.com"}) == 403, "requests for another host name are refused")
    check(status_of("/") == 200 and status_of("/static/js/app.js") == 200, "the page and its scripts are served")
    # Chrome asks for the page's eleven files in the same millisecond; with the standard backlog of
    # 5, Windows refused some of them in about one start in ten and the page stayed blank.
    check(server.request_queue_size >= 32, "the server's listen backlog has room for a page's files at once")
    check(os.listdir(config.RUNS_DIR) == [], "temporary run folders are removed")

    # ---- the pages that show the whole core (M5): stack map, packet walk, latency lab, export ----
    from eb import latency as latmod, walk as walkmod, core_tb as core_tb_mod, lab as labmod, labview as labviewmod, labtb as labtbmod, scenario as scenariomod
    stack = get("/static/data/stack.json")
    mods = {m["id"] for m in stack["modules"]}
    check(len(stack["modules"]) >= 15 and all(l["from"] in mods and l["to"] in mods for l in stack["links"]) and
          all(0 <= m["x"] <= 900 - stack["box"][0] and 0 <= m["y"] <= 730 - stack["box"][1] for m in stack["modules"]),
          "stack.json: every link joins two modules, every box lies inside the drawing")
    check(all(l.get("clock") and l.get("data") and l.get("valid") and l["layer"] in stack["layers"] for l in stack["links"]),
          "stack.json: every link names its clock, data, valid and layer")
    # the fields of the running frames, as the walk names them
    sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))
    import running_packet as rp  # noqa: E402
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import frames as fr  # noqa: E402
    wired = [0x55] * 7 + [0xD5] + list(fr.wire(rp.PACKET))
    names = walkmod.fields(wired, "gmii")
    want = (["preamble"] * 7 + ["sfd"] + ["addresses"] * 12 + ["ethertype"] * 2 + ["ip"] * 20 + ["udp"] * 8 +
            ["payload"] * 3 + ["padding"] * 15 + ["fcs"] * 4)
    check(names == want, "packet walk: every byte of the running datagram on GMII gets its field")
    check(walkmod.fields(list(rp.ARP_REQUEST), "frame") == ["addresses"] * 12 + ["ethertype"] * 2 + ["arp"] * 28 and
          walkmod.fields(list(rp.PACKET[14:]), "eth")[:21] == ["ip"] * 20 + ["udp"] and
          walkmod.fields(list(rp.PACKET[34:]), "ip") == ["udp"] * 8 + ["payload"] * 3,
          "packet walk: the same frames on the frame, Ethernet and IPv4 links")
    # a waveform with one link: three bytes, the middle one held up by ready
    wave = {"timescale": "1ps", "signals": [
        {"name": "tb.dut.clk", "ch": [[t * 4000, "1" if t % 2 else "0"] for t in range(0, 30)]},
        {"name": "tb.dut.rx_axis_tvalid", "ch": [[0, "0"], [4000, "1"], [44000, "0"]]},
        {"name": "tb.dut.rx_axis_tready", "ch": [[0, "1"], [12000, "0"], [28000, "1"]]},
        {"name": "tb.dut.rx_axis_tdata", "ch": [[0, "b0"], [4000, "b1010101"], [12000, "b11010101"], [36000, "b1"]]},
        {"name": "tb.dut.rx_axis_tlast", "ch": [[0, "0"], [36000, "1"], [44000, "0"]]}]}
    one = {"links": [{"id": "rx_axis", "from": "a", "to": "b", "label": "x", "layer": "udp", "clock": "clk",
                      "data": "rx_axis_tdata", "valid": "rx_axis_tvalid", "ready": "rx_axis_tready", "last": "rx_axis_tlast"},
                     {"id": "gone", "from": "a", "to": "b", "label": "y", "layer": "udp", "clock": "clk",
                      "data": "nowhere_tdata", "valid": "nowhere_tvalid"}]}
    ev = walkmod.events_from_wave(wave, one)
    bytes_seen = [e[1] for c in ev["cycles"] for e in c["ev"]]
    check(ev["links"][0]["found"] and not ev["links"][1]["found"] and ev["frames"][0][0]["bytes"] == bytes_seen,
          "packet walk: a link's transfers come from valid and ready at its clock; a link not in the design is reported")
    check(bytes_seen[0] == 0x55 and bytes_seen[-1] == 1 and len(ev["frames"][0]) == 1 and
          ev["cycles"][-1]["ev"][-1][5] is True, "packet walk: the bytes come in order and the frame ends at tlast")
    res = post("/api/walk", {"core": "reference"})
    for _ in range(100):
        st = get("/api/walk?job=" + res["job"])
        if st["state"] != "running":
            break
        time.sleep(0.2)
    check(st["state"] in ("done", "failed") and (st["state"] == "failed" or "links" in st["events"]),
          "packet walk: the trace route runs a job and reports it (%s)" % st["state"])
    # latency runs
    text = chr(10).join(["noise", "LAT 1 64 1000000 1900000", "LAT 2 64 2000000 2950000",
                         "LAT 3 1500 3000000 4000000", "LAT 4 1500 4000000 5100000", ""])
    check([p["ns"] for p in latmod.parse(text)] == [900.0, 950.0, 1000.0, 1100.0], "latency: LAT lines are read, ps to ns")
    # the lab's statistics: nearest rank, and a percentile only with 10 samples beyond it
    t1000 = labmod.table(list(range(1, 1001)))
    check(t1000["least"] == 1 and t1000["p50"] == 500 and t1000["p90"] == 900 and t1000["p99"] == 990 and
          t1000["greatest"] == 1000 and t1000["p99.9"] is None and t1000["p99.9_needs"] == 10000,
          "lab: percentiles by nearest rank; with 1000 packets p99.9 is not given and says it needs 10000")
    t2000 = labmod.table(list(range(1, 2001)))
    check(t2000["p99"] == 1980 and t2000["p99.9"] is None and labmod.table([1] * 9 + [5])["p90"] is None and
          labmod.percentile(list(range(1, 2001)), 99.9) == (1998, 2) and
          [labmod.needed(x) for x in (50, 90, 99, 99.9, 99.99)] == [20, 100, 1000, 10000, 100000],
          "lab: p99.9 of 2000 packets would be the 1998th, with 2 beyond it, so it is not given (no floating point rounding)")
    saved = post("/api/latency/save", {"name": "Board Run!", "text": text})
    runs = get("/api/latency/runs")["runs"]
    run = get("/api/latency/run?name=" + saved["name"])
    rows = {r["label"]: r for r in run["tables"]}
    check(saved["name"] == "board-run" and saved["count"] == 4 and [r["name"] for r in runs] == ["board-run"] and
          run["own"] and rows["64 bytes"]["n"] == 2 and rows["1500 bytes"]["greatest"] == 1100.0 and
          rows["all sizes"]["p50"] is None and rows["all sizes"]["p50_needs"] == 20 and run["values"] == [900.0, 950.0, 1000.0, 1100.0],
          "latency: a run of your own is kept, listed, and summed up by frame size with the lab's rule for percentiles")
    check(status_of("/api/latency/run?name=nothing") == 404 and
          refusal_of_post("/api/latency/save", {"text": "no lines here"})[0] == 400 and
          refusal_of_post("/api/latency/save", {"text": "no lines here"})[1].startswith("No LAT line"),
          "latency: an unknown run gives 404, text without LAT lines is refused")
    res, _, _ = run_tb({"id": pid, "design": view["design"], "tb": "// FAKE_LAT"})
    check(res.get("latency_run") and get("/api/latency/run?name=" + res["latency_run"])["tables"][0]["n"] == 4,
          "latency: a Run whose testbench prints LAT lines is kept as a run for the lab")
    check(post("/api/latency/delete", {"name": "board-run"})["deleted"] and
          "board-run" not in [r["name"] for r in get("/api/latency/runs")["runs"]], "latency: a run can be deleted")
    check(status_of("/api/latency/bench") == 404 and status_of_post("/api/latency/bench", {}) == 404,
          "latency: the old benchmark route is gone (quick runs of the lab replace it)")
    tb_fast, _ = core_tb_mod.testbench([bytes(64)], "latency", dut="fast")
    check("fast_udp_echo dut" in tb_fast and "fpga_core dut" not in tb_fast,
          "latency: the board checks' testbench instantiates fast_udp_echo on the receive clock")
    tb_fast2, _ = labtbmod.testbench(scenariomod.generate({"name": "t", "pattern": "alone", "sizes": [[64, 1]]}, 3),
                                     {"rx_ppm": 0, "rx_phase_ns": 1.37}, dut="fast")
    check("fast_udp_echo dut" in tb_fast2 and "wire dut_clk = phy_rx_clk;" in tb_fast2,
          "lab: the lab's testbench instantiates fast_udp_echo on the receive clock")
    # the lab's stored runs: a small run made by hand, as lab.pack keeps one
    pk = [{"id": k + 1, "bytes": 64 if k % 3 else 1518, "fi": 1000000000 * (k + 1), "li": 1000000000 * (k + 1) + 504000000,
           "fo": 1000000000 * (k + 1) + (1850000000 + 1000000 * k), "lo": 1000000000 * (k + 1) + 2354000000 + 1000000 * k,
           "status": "answered", "copies": 1} for k in range(30)]
    pk[7].update(fo=None, lo=None, status="lost", copies=0)
    links = [{"id": "a", "from": "m1", "to": "m2", "layer": "frame"}]
    bd = {"route": [0], "problems": [], "routes": 1, "rows": []}
    for p in pk:
        if p["fo"] is None:
            continue
        cut = p["fo"] - p["fi"] - 400000000
        bd["rows"].append({"id": p["id"], "bytes": p["bytes"], "ff": p["fo"] - p["fi"], "shares": [
            ["m1", 400000000, {"working": 400000000, "frame": 0, "busy": 0, "crossing": 0, "other": 0, "in": None, "out": 0}],
            ["m2", cut, {"working": 1450000000, "frame": 0, "busy": 0, "crossing": 0, "other": cut - 1450000000, "in": 0, "out": None,
                          "detail": "behind 1 frame of 1518 bytes" if cut > 1460000000 else None}]]})
    check(not labmod.check_breakdown(bd, pk, links), "lab: a breakdown whose shares add up passes its check")
    bd_bad = json.loads(json.dumps(bd))
    bd_bad["rows"][3]["shares"][1][1] -= 8000000
    check(any("add up" in x for x in labmod.check_breakdown(bd_bad, pk, links)),
          "lab: shares that do not add up to the pin-to-pin time fail the check")
    meta = {"name": "steady-100-baseline-quick", "scenario": "steady", "variant": "100", "core": "baseline", "sim": "xsim",
            "sim_label": "Vivado xsim (stand-in)", "seed": 1, "count": 30, "full": False, "design": "reference",
            "clock": {"rx_ppm": -5, "rx_phase_ns": 1.37, "half_fs": 4000020, "phase_fs": 1370000, "period_fs": 8000040},
            "offered_load": 1.0, "wall_s": 1.0, "end_fs": 40000000000,
            "counts": {"sent": 30, "answered": 29, "lost": 1, "duplicated": 0}}
    labmod.save_run(os.path.join(labviewmod.MINE_DIR, meta["name"] + ".json.gz"), labmod.pack(meta, pk, bd, links))
    ix = get("/api/lab/index")
    steady = [sc for sc in ix["scenarios"] if sc["name"] == "steady"][0]
    v100 = [v for v in steady["variants"] if v["key"] == "100"][0]
    # the course's stored full run comes first when it is there, then the runs made on this machine
    want = ([("steady-100-baseline", "reference")]
            if os.path.exists(os.path.join(labmod.RUNS_REPO, "steady-100-baseline.json.gz")) else [])
    want.append(("steady-100-baseline-quick", "mine"))
    check([(r["name"], r["where"]) for r in v100["runs"]["baseline"]] == want and len(ix["scenarios"]) == 8,
          "lab: the index lists the eight scenarios, the stored full run first, and finds a quick run made on this machine")
    rv = get("/api/lab/run?name=steady-100-baseline-quick&delay=ff")
    check(rv["tables"][0]["n"] == 29 and rv["values"][7] is None and rv["values"][0] == 1850.0 and rv["has_breakdown"] and
          [t["label"] for t in rv["tables"]] == ["all sizes", "64 bytes", "1518 bytes"],
          "lab: a stored run gives its table by size and every delay, None for the lost packet")
    rv_lf = get("/api/lab/run?name=steady-100-baseline-quick&delay=lf")
    check(rv_lf["values"][0] == 1346.0, "lab: last in to first out is first out minus last in")
    pv = get("/api/lab/packet?name=steady-100-baseline-quick&pick=slowest&delay=ff")
    check(pv["number"] == 30 and pv["rows"][1]["module"] == "m2" and "took" in pv["sentence"] and len(pv["slowest"]) == 20,
          "lab: the slowest packet is picked, with its modules and the 20 slowest")
    pv_size = get("/api/lab/packet?name=steady-100-baseline-quick&pick=slowest&delay=ff&size=1518")
    check(pv_size["bytes"] == 1518 and all(s["bytes"] == 1518 for s in pv_size["slowest"]) and
          pv_size["tail"].startswith("Too few packets of any one size"),
          "lab: a pick within one frame size ranks only those frames; with 10 of a size there is no p99 to speak of")
    med = [r["vs"]["median"] for r in pv["rows"]]
    check(pv["against"] == "median" and pv["alone"] is None and "other modules" in (pv["no_alone"] or "") and
          all(r["vs"]["alone"] is None for r in pv["rows"]) and
          all(sum(x["fs"] for x in v["parts"]) == v["extra_fs"] for v in med) and "other modules" in pv["sentence"],
          "lab: a run whose modules are not the stored Alone run's compares with its own median only, and says why: %s"
          % pv["no_alone"])
    pv8 = status_of("/api/lab/packet?name=steady-100-baseline-quick&number=8")
    check(pv8 == 404, "lab: a lost packet has no journey (404 with words)")
    check(status_of("/api/lab/run?name=nothing") == 404, "lab: an unknown stored run gives 404")
    st = post("/api/lab/quick", {"scenario": "alone", "variant": "64", "core": "baseline"})
    for _ in range(150):
        q = get("/api/lab/quick?job=" + st["job"])
        if q["state"] != "running":
            break
        time.sleep(0.2)
    check(q["state"] in ("done", "failed") and "message" in q, "lab: a quick run is a job that ends and says how (%s)" % q["state"])
    check(post("/api/lab/stop", {"job": "nothing"})["stopping"] is False, "lab: stopping an unknown quick run is harmless")
    # the wiring view: stored hierarchies, and the gate's check of stack.json against them
    from eb import wiring as wiringmod
    for design in ("baseline", "fast"):
        problems = wiringmod.check_current(design, app.by_id) if "02-fpga-core" in app.by_id else []
        check(not problems, "wiring: stack.json against the stored hierarchy of the %s core%s" % (
            design, "" if not problems else ": " + "; ".join(problems[:3])))
    if os.path.isfile(os.path.join(wiringmod.WIRING_DIR, "baseline.json")):
        wv = get("/api/wiring?design=baseline")
        check(wv["top"] == "fpga_core" and wv["instances"] and status_of("/api/wiring?design=nothing") == 404,
              "wiring: the route serves a stored hierarchy and refuses an unknown design")
    with open(os.path.join(config.STATIC_DIR, "data", "stack.json"), encoding="utf-8") as f:
        broken = json.load(f)
    broken["modules"][1]["inst"] = "no_such_inst"
    broken["links"][2]["valid"] = "no_such_net"
    problems = wiringmod.check_current("baseline", app.by_id, stack=broken)
    check(any("no_such_inst" in x for x in problems) and any("no_such_net" in x for x in problems),
          "wiring: a stack.json that names a module or a net the code does not have fails the check")
    # the walk on a learner's core whose instance names differ: a plain sentence, no failed run
    stack = walkmod.load_stack()
    renamed = app.by_id[walkmod.CORE_ID].part("solution design").replace("udp_complete_inst", "my_stack")         if walkmod.CORE_ID in app.by_id else ""
    check(not renamed or walkmod.missing_instances(renamed, stack) == ["udp_complete_inst"],
          "packet walk: instance names the links need and a learner's core lacks are found")
    # the board build: the status file read back, and plain messages without Vivado
    from eb import board as boardmod
    bdir = tempfile.mkdtemp(prefix="eb_build_")
    with open(os.path.join(bdir, "build_status.txt"), "w", encoding="utf-8") as f:
        f.write("start x\nsynth done\nroute done\nwns 0.512\nwhs 0.031\nclock clk_25mhz wns 30.1\n"
                "unconstrained 0\nutil CLB LUTs 4321\nbitstream fpga.bit\n")
    bst = boardmod.read_status(bdir)
    check(bst["met"] and bst["wns"] == 0.512 and bst["clocks"]["clk_25mhz"] == 30.1 and
          bst["util"]["CLB LUTs"] == "4321" and bst["bitstream"].endswith("fpga.bit"),
          "board: a build's status is read back (slack, clocks, use, bitstream)")
    with open(os.path.join(bdir, "build_status.txt"), "a", encoding="utf-8") as f:
        f.write("wns -0.100\n")
    check(not boardmod.read_status(bdir)["met"], "board: a negative slack is not timing met")
    with open(os.path.join(bdir, "build_status.txt"), "w", encoding="utf-8") as f:
        f.write("wns 0.400\nwhs 0.300\nunconstrained 0\nunsafe 0\n"
                "tx phy2 setup slack 0.654 pessimism 0.295 without 0.359 requirement 0.000\n"
                "tx phy2 hold slack 0.250 pessimism -0.295 without -0.045 requirement -4.000\n")
    tx_st = boardmod.read_status(bdir)
    check(not tx_st["met"] and len(tx_st["tx"]) == 2 and any("tx phy2 hold" in n for n in tx_st["notes"]),
          "board: a transmit port that passes only with the clock pessimism credit is not timing met")
    no_viv = dict(app.ctx.tools, vivado=None)
    st_b, msg_b = boardmod.build(tools=no_viv)
    ok_p, msg_p = boardmod.program(os.path.join(bdir, "fpga.bit"), tools=no_viv)
    check(st_b is None and "Vivado was not found" in msg_b and not ok_p and "Vivado was not found" in msg_p,
          "board: build and program say plainly that Vivado is missing")
    shutil.rmtree(bdir, ignore_errors=True)
    # export (before stage 10 exists there is no core to export, and the route says so)
    if "02-fpga-core" not in app.by_id:
        check(status_of_post("/api/export", {}) == 404, "export: without the core's problem, a plain 404")
    res = post("/api/export", {}) if "02-fpga-core" in app.by_id else {"folder": "", "files": 0}
    folder = res.get("folder", "")
    man = json.load(open(os.path.join(folder, "manifest.json"), encoding="utf-8")) if folder else []
    check("02-fpga-core" not in app.by_id or res.get("files", 0) >= 30 and len(man) == res["files"] and
          os.path.isfile(os.path.join(folder, "rtl", "fpga_core.v")) and
          all(os.path.isfile(os.path.join(folder, m["file"])) and os.path.isfile(os.path.join(folder, m["testbench"]))
              for m in man) and "Credits" in open(os.path.join(folder, "README.md"), encoding="utf-8").read(),
          "export: fpga_core and every design it uses, with testbenches, a manifest and a README (%d files)" % res.get("files", 0))
    check(all(m["from"] == "reference" for m in man), "export: with nothing accepted, every design is the reference")
    check(os.listdir(config.RUNS_DIR) == [], "temporary run folders are removed")

    # ---- problem numbers and references ---------------------------------------------------
    state = get("/api/state")
    numbers = [p["number"] for st in state["stages"] for p in st["problems"]]
    check(numbers == list(range(1, len(app.order) + 1)), "every problem has a number, 1 to N in the course's order")
    core = get("/api/problem?id=02-fpga-core")
    check(core["number"] == app.by_id["02-fpga-core"].number and "[[" not in core["lesson"] + core["task"] + core["source"]
          and "](#/p/" in core["lesson"], "a lesson's references come out as links with the number of the day")
    check(all("[[" not in probmod.expand_refs(p.part("lesson") + p.part("task"), app.by_id) for p in app.by_id.values()),
          "every reference in every lesson and task names a problem that exists")
    check(probmod.expand_refs("see [[nope]]", app.by_id) == "see [[nope?]]", "a reference to no problem stays visible")
    stack2 = get("/api/stack")
    first_mod = stack2["modules"][0]["problems"][0]
    check(first_mod["id"] in app.by_id and first_mod["number"] == app.by_id[first_mod["id"]].number,
          "the stack map's modules name their problems with numbers")
    check(all("[[" not in m["does"] for m in stack2["modules"]), "the stack map's texts have their references written out")

    # ---- settings for one machine only: workspace/settings.json ---------------------------
    from eb import machine
    machine.write(machine.stamp({"xsim_jobs": 3}))
    check(config.load()["xsim_jobs"] == 3 and json.load(open(os.path.join(ROOT, "config.json")))["xsim_jobs"] == 1,
          "workspace/settings.json sets xsim_jobs for this machine; the committed default stays 1")
    other = machine.stamp({"xsim_jobs": 4, "xsim_flow": "steps"})
    other["machine"]["name"] = other["machine"]["name"] + "-elsewhere"
    machine.write(other)
    check(config.load()["xsim_jobs"] == 1 and config.load()["xsim_flow"] == "standalone" and
          machine.status(machine.read())[0] == "foreign",
          "settings written on another machine are not used: every setting of the machine is at its default")
    with open(config.MACHINE_FILE, "w", encoding="utf-8") as f:
        json.dump({"xsim_jobs": 4}, f)
    check(config.load()["xsim_jobs"] == 1 and machine.status(machine.read())[0] == "unrecorded",
          "settings that do not say which machine wrote them are not used either")
    gone = machine.stamp({"xsim_jobs": 2, "vivado_dir": os.path.join(TMP, "no-such-folder")})
    machine.write(gone)
    check(machine.status(machine.read())[0] == "stale" and config.load()["xsim_jobs"] == 2,
          "settings that name a folder that is not here are this machine's, and the launcher runs setup again")
    os.remove(config.MACHINE_FILE)
    check(config.load()["xsim_jobs"] == 1 and config.load()["simulator"] == "xsim", "by default: xsim, one run at a time")

    # ---- with Vivado found, everything runs on xsim ----------------------------------------
    app.tools.update(xsim_tools)
    simmod._versions.clear()
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": prob.part("solution tb")})
    check(res["sim"] == "xsim" and res["sim_label"] == "Vivado xsim 2099.1" and not res.get("sim_note"),
          "with Vivado found, Run goes to xsim, and the result names it and its version")
    check(res["verdict"] == "pass" and summ["ok"] and all(r["sim"] == "xsim" for r in rows if not r.get("cached")),
          "the grading runs on xsim too")
    check(get("/api/state")["sim_label"] == "Vivado xsim 2099.1", "the site says which simulator runs")
    res, _, _ = run_tb({"id": pid, "design": "SYNTAX_ERROR", "tb": prob.part("solution tb")})
    check(not res["compiled"] and res["errors"] and res["errors"][0]["file"] == "design.v" and res["errors"][0]["line"] == 3,
          "an xsim compile error names its file and line")
    sub = post("/api/submit", {"id": pid, "design": prob.part("solution design")})
    check(sub["sim"] == "xsim" and sub["solved"], "Submit runs on xsim")
    app.cfg["xsim_jobs"] = 2
    os.environ["EB_FAKE_LOG"] = os.path.join(TMP, "spans")
    os.makedirs(os.environ["EB_FAKE_LOG"])
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": "// FAKE_SLOW FAKE_PASSALL"})
    span_dir = os.environ.pop("EB_FAKE_LOG")
    spans = []
    for name in os.listdir(span_dir):
        with open(os.path.join(span_dir, name), encoding="utf-8") as f:
            spans.append(tuple(map(float, f.read().split())))
    most = max(sum(1 for a0, a1 in spans if a0 <= t < a1) for t, _ in spans)
    check(grade.slot_count(app.ctx, "xsim") == 2 and summ["graded"] and len(spans) == 2 + len(prob.mutants) and most == 2,
          "with xsim_jobs 2 the planted bugs run two at a time, never more (%d runs, at most %d at once)" % (len(spans), most))
    app.cfg["xsim_jobs"] = 1

    # ---- the three-step xsim flow (the setting xsim_flow "steps"), and the choice of flow ------------
    steps_tools = {"xvlog": make_tool(bin_dir, "xvlog3", FAKE_XVLOG), "xelab": make_tool(bin_dir, "xelab3", FAKE_XELAB_STEPS),
                   "xsim": make_tool(bin_dir, "xsim3", FAKE_XSIM)}
    key_one = grade._row_key(app.ctx, prob, "xsim", prob.part("solution design"), prob.part("solution tb"))
    app.tools.update(steps_tools)
    app.cfg["xsim_flow"] = "steps"
    res, rows, summ = run_tb({"id": pid, "design": prob.part("solution design"), "tb": prob.part("solution tb")})
    check(res["sim"] == "xsim" and res["verdict"] == "pass" and summ["ok"] and
          [s["step"] for s in res["steps"]] == ["xvlog3", "xelab3", "xsim3"],
          "with xsim_flow steps a run goes through xvlog, xelab and xsim one after the other, and the grading too "
          "(%s)" % [s["step"] for s in res["steps"]])
    res, _, _ = run_tb({"id": pid, "design": "SYNTAX_ERROR", "tb": prob.part("solution tb")})
    check(not res["compiled"] and res["errors"] and res["errors"][0]["file"] == "design.v" and
          [s["step"] for s in res["steps"]] == ["xvlog3"], "with xsim_flow steps a compile error stops the run at xvlog and names its file")
    key_steps = grade._row_key(app.ctx, prob, "xsim", prob.part("solution design"), prob.part("solution tb"))
    check(key_one != key_steps, "a grading row kept from one xsim flow is not taken for the other")
    from eb import check as checkmod_smoke
    with open(os.environ["EB_FAKE_SOLUTIONS"], encoding="utf-8") as f:
        good = json.load(f)
    with open(os.environ["EB_FAKE_SOLUTIONS"], "w", encoding="utf-8") as f:
        json.dump(good + [hashlib.sha1(checkmod_smoke.SMOKE_DUT.encode("utf-8")).hexdigest()], f)
    no_icarus = {"dir": None, "how": None, "tools": {"iverilog": None, "vvp": None}}
    refusing = {"vivado": {"dir": None, "how": "PATH", "tools": dict(steps_tools, vivado=None)}, "iverilog": no_icarus}
    flow, works, words = machine.choose_flow(refusing, dict(app.cfg, xsim_flow="standalone"), "standalone")
    check(flow == "steps" and works and "uses the steps flow" in " ".join(words),
          "where xelab refuses the one-process run, setup's smoke test chooses the steps flow and says so: %s" % " ".join(words)[:120])
    willing = {"vivado": {"dir": None, "how": "PATH", "tools": dict(xsim_tools, vivado=None)}, "iverilog": no_icarus}
    flow, works, words = machine.choose_flow(willing, dict(app.cfg), "standalone")
    check(flow == "standalone" and works, "where the one-process run works, setup keeps it")
    app.cfg["xsim_flow"] = "standalone"
    for name in xsim_tools:
        app.tools[name] = None
    simmod._versions.clear()

    # ---- a workspace saved before problem numbers and the one Run button ------------------
    import subprocess
    out = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "check_workspace_m6.py")],
                         capture_output=True, text=True, cwd=ROOT)
    check(out.returncode == 0 and "all marks kept" in out.stdout,
          "a workspace saved before the change keeps every mark: " + (out.stdout + out.stderr).strip().split("\n")[-1])

    # ---- the fixture problems: uses:, time_limit, a stage with no problems ----------------
    config.PROBLEMS_DIR = os.path.join(ROOT, "tests", "fixtures", "problems")
    state = get("/api/state")
    check([len(s["problems"]) for s in state["stages"]] == [2, 0], "a problems folder can be swapped for the fixtures")
    first, second = app.by_id["01-inverter"], app.by_id["02-inverter-register"]
    check(not first.errors and not second.errors and second.time_limit_ns == 5000000,
          "the fixtures load, with time_limit 5ms")
    ref_inv = first.part("solution design")
    mine_inv = ref_inv + "// my own version\n"
    sha = lambda text: hashlib.sha1(text.encode("utf-8")).hexdigest()  # noqa: E731
    with open(os.environ["EB_FAKE_SOLUTIONS"], "w") as f:
        json.dump([sha(p.part("solution design")) for p in app.by_id.values()] + [sha(mine_inv)], f)

    view2 = get("/api/problem?id=02-inverter-register")
    check(len(view2["uses"]) == 1 and view2["uses"][0]["code"] == ref_inv and not view2["uses"][0]["mine"],
          "uses: shows the reference design before the learner's is accepted")
    res, _, _ = run_tb({"id": second.id, "design": second.part("solution design"), "tb": second.part("starter tb")})
    check("USES uses_01_inverter.v %s" % sha(ref_inv) in res["log"], "uses: compiles the reference design next to the learner's")
    check("LIMIT 5000000" in res["log"], "time_limit reaches the watchdog")

    res = post("/api/submit", {"id": first.id, "design": mine_inv})
    check(res["solved"], "Submit accepts the learner's own version of the used design")
    post("/api/save", {"id": first.id, "design": "// changed after it was accepted", "tb": ""})
    view2 = get("/api/problem?id=02-inverter-register")
    check(view2["uses"][0]["mine"] and view2["uses"][0]["code"] == mine_inv,
          "uses: shows the accepted design, not what the editor holds now")
    res, _, _ = run_tb({"id": second.id, "design": second.part("solution design"), "tb": second.part("starter tb")})
    check("USES uses_01_inverter.v %s" % sha(mine_inv) in res["log"], "uses: compiles the accepted design")
    res, rows, summ = run_tb({"id": second.id, "design": second.part("solution design"), "tb": second.part("solution tb")})
    check(summ["ok"], "the grading works on a problem that uses another one")
    files = grade.used_files(second, refs_only=True)
    check(files == [("uses_01_inverter.v", ref_inv)], "selftest uses the reference design whatever was accepted")

    bad = probmod.parse("@@ meta\ntitle: x\ntop: x\nuses: nope\ntime_limit: soon\n", "09-x", "s")
    probmod.resolve_uses(bad, {"09-x": bad}, ["09-x"])
    check(any("no problem called nope" in e for e in bad.errors) and any("time_limit" in e for e in bad.errors),
          "an unknown uses: id and a bad time_limit are reported")
    check(simmod.parse_time("5ms") == 5000000 and simmod.parse_time("200 us") == 200000 and
          simmod.parse_time("soon") is None, "time_limit values are read")

    stale = os.path.join(config.RUNS_DIR, "run_stale")
    fresh = os.path.join(config.RUNS_DIR, "run_fresh")
    os.makedirs(stale)
    os.makedirs(fresh)
    os.utime(stale, (time.time() - 7200, time.time() - 7200))
    simmod.clean_runs()
    check(not os.path.exists(stale) and os.path.exists(fresh), "old run folders are cleared, new ones are left alone")
    simmod.remove_dir(fresh)

    # selftest: a run stopped by the wall clock beside other jobs runs again alone, under the
    # same limit, once the other jobs are done; a run that is too slow alone still fails
    from eb import check as checkmod
    pid = first.id
    real_simulate, real_find = grade.simulate, simmod.find_tools
    lock = threading.Lock()
    slow = {"left": 0, "calls": 0}

    def fake_simulate(ctx, p, design, tb, sim, **kw):
        res = {"verdict": "pass" if design == p.part("solution design") else "fail", "compiled": True,
               "timed_out": False, "wall_clock": False, "time_limit_hit": False, "stage": "run",
               "log": "", "secs": 0.1}
        with lock:
            if design == p.part("solution design") and tb == p.part("ref tb"):
                slow["calls"] += 1
                if slow["left"] > 0:
                    slow["left"] -= 1
                    res.update(verdict="fail", timed_out=True, wall_clock=True, secs=20.0,
                               log="Stopped: the run took longer than 20 seconds of real time.")
        return res

    grade.simulate = fake_simulate
    simmod.find_tools = lambda: dict(tools)
    report = os.path.join(TMP, "selftest_report.txt")
    try:
        slow.update(left=1, calls=0)
        rc = checkmod.selftest("iverilog", only=pid, jobs=2, report=report)
        text = open(report, encoding="utf-8").read()
        check(rc == 0 and slow["calls"] == 2 and ("[ ok ] %3d %s" % (first.number, pid)) in text and "alone: verdict=pass" in text,
              "selftest runs a wall-clock timeout again alone and says so")
        slow.update(left=2, calls=0)
        rc = checkmod.selftest("iverilog", only=pid, jobs=2, report=report)
        text = open(report, encoding="utf-8").read()
        check(rc == 1 and slow["calls"] == 2 and ("[FAIL] %3d %s" % (first.number, pid)) in text and "stopped by the limit again" in text,
              "selftest fails a run that the wall-clock limit stops alone too")
        slow.update(left=1, calls=0)
        rc = checkmod.selftest("iverilog", only=pid, jobs=1, report=report)
        check(rc == 1 and slow["calls"] == 1, "with one job there is nothing to blame, so no second run")
    finally:
        grade.simulate, simmod.find_tools = real_simulate, real_find

    server.shutdown()
    server.server_close()


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\n%d failed" % len(failures) if failures else "\nall checks passed")
    sys.exit(1 if failures else 0)
