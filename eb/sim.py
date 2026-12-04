"""Runs a design and a testbench on Vivado's simulator (xsim) or on Icarus Verilog.

Both are driven from the command line:
    Vivado:  xvlog, xelab, xsim   (and vivado itself for the Synthesize button)
    Icarus:  iverilog, vvp
They are found where the machine's settings say (`python etherbits.py setup` writes them), else
on PATH, else in the usual install places (eb/machine.py), and every process started here gets
the environment its tool needs.

Everything a learner starts runs on xsim (see pick). An xsim run is one call of xelab:
`xelab --standalone -prj eb.prj ... -R` reads the sources, elaborates them and runs the result in a
single process, which starts in about a third of the time that xvlog, xelab and xsim take one
after the other. The simulation's output follows the line "Built simulation snapshot". The
setting xsim_flow "steps" runs xvlog, xelab and xsim one after the other instead, for a Vivado
that refuses the one-process run.
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from . import config, machine, vcd

OUTPUT_CAP = 400_000          # characters of simulator output kept
OUTPUT_KILL = 8_000_000       # bytes of output after which a runaway run is stopped
PASS_TOKEN = "TEST PASSED"
FAIL_TOKEN = "TEST FAILED"

# Banner lines the Vivado tools print around every run. The first group is safe to drop
# anywhere; the second is only dropped from the compile and elaborate steps, where
# nothing the learner wrote can appear.
_XSIM_BANNER = ("****** x", "**** SW Build", "**** IP Build", "**** SharedData Build",
                "**** Tool Version", "**** Start of session", "** Copyright",
                "source xsim.dir", "# xsim {", "## run -all", "## exit", "## quit",
                "INFO: [Common 17-206]", "Vivado Simulator v", "Time resolution is",
                "run: Time (s):")
_XSIM_BUILD = _XSIM_BANNER + (
    "INFO: [VRFC", "INFO: [XSIM", "INFO: [USF", "Time Resolution for", "Copyright",
    "Running: ", "Using ", "Multi-threading is", "Determining compilation order",
    "Starting static elaboration", "Completed static elaboration",
    "Starting simulation data flow analysis", "Completed simulation data flow analysis",
    "Compiling module", "Compiling package", "Compiling architecture",
    "Built simulation snapshot", "Pass Through NonSizing")
_XSIM_EXACT = ("run -all", "exit", "quit")


_which = machine.which
_found = None
_found_lock = threading.Lock()


def locate():
    """Where the tools are and how each was found (eb/machine.py), looked up once per program run."""
    global _found
    with _found_lock:
        if _found is None:
            _found = machine.locate()
        return _found


def find_tools():
    """{name: path or None} for iverilog, vvp, xvlog, xelab, xsim and vivado."""
    return machine.tool_paths(locate())


def tool_env():
    """The environment every process started here gets: this program's environment as it is now,
    with the tools' folders first on PATH and XILINX_VIVADO, for that process only (the program's
    own environment is not changed)."""
    return machine.process_env(locate())


def available(tools):
    sims = []
    if tools.get("iverilog") and tools.get("vvp"):
        sims.append("iverilog")
    if tools.get("xvlog") and tools.get("xelab") and tools.get("xsim"):
        sims.append("xsim")
    return sims


NO_SIMULATOR = ("No simulator was found: neither Vivado's xsim nor Icarus Verilog. Run setup (run.bat setup, "
                "or sh run.sh setup on Linux, with --vivado and the Vivado folder if it is in an unusual place), "
                "then start the site again. `python etherbits.py doctor` shows what is found and where.")


def pick(requested, needs, tools, cfg):
    """(simulator, error, note) for one run.

    Everything a learner starts runs on xsim whenever Vivado is found. Icarus Verilog runs only
    when a caller names it (selftest --sim, the checks of the gate), when the settings name it
    ("simulator": "iverilog"), or when Vivado is not found; in that last case `note` is the
    sentence the result opens with."""
    sims = available(tools)
    if not sims:
        return None, NO_SIMULATOR, None
    if needs == "xsim":
        if "xsim" in sims:
            return "xsim", None, None
        return None, ("This problem's testbench needs Vivado's simulator (xsim), which was not found. "
                      "Run setup with Vivado's folder, then start the site again."), None
    want = requested or cfg.get("simulator") or "xsim"
    if want not in ("iverilog", "xsim"):
        want = "xsim"            # "auto" and anything else: xsim first
    if want in sims:
        return want, None, None
    if want == "xsim":
        return "iverilog", None, ("Vivado's simulator (xsim) was not found, so this ran on Icarus Verilog "
                                  "instead.")
    return "xsim", None, "Icarus Verilog was not found, so this ran on Vivado's xsim instead."


def choose(requested, needs, tools, cfg):
    """Returns (simulator, error_message); see pick."""
    sim, err, _ = pick(requested, needs, tools, cfg)
    return sim, err


SIM_NAMES = {"iverilog": "Icarus Verilog", "xsim": "Vivado xsim"}


def xsim_flow(cfg):
    """The xsim flow of this machine: "standalone" (the default) or "steps"."""
    flow_name = (cfg or {}).get("xsim_flow") or "standalone"
    return flow_name if flow_name in machine.FLOWS else "standalone"


def flow(sim, cfg):
    """How a run of `sim` is started, for keys that must change when that changes."""
    if sim == "xsim":
        return "xelab-standalone-1" if xsim_flow(cfg) == "standalone" else "xvlog-xelab-xsim-1"
    return "iverilog-vvp-1"
_versions = {}
_versions_lock = threading.Lock()


def version(sim, tools):
    """The simulator's version as it prints it ('2025.1.1', '12.0'), or '' if it cannot be read.
    Asked once per program run; an xsim run also reports it on its first line (note_version)."""
    with _versions_lock:
        if sim in _versions:
            return _versions[sim]
    found = ""
    scratch = None
    try:
        # the Vivado tools leave log files where they run: give them a folder of their own
        scratch = make_run_dir("ver_")
        if sim == "xsim" and tools.get("xelab"):
            res = run_cmd([tools["xelab"], "--version"], scratch, 120)
            m = re.search(r"Vivado Simulator v?(\S+)", res["out"])
            found = m.group(1) if m else ""
        elif sim == "iverilog" and tools.get("iverilog"):
            res = run_cmd([tools["iverilog"], "-V"], scratch, 60)
            m = re.search(r"Icarus Verilog version (\S+)", res["out"])
            found = m.group(1) if m else ""
    except Exception:
        found = ""
    finally:
        if scratch:
            remove_dir(scratch)
    with _versions_lock:
        _versions[sim] = found
    return found


def note_version(sim, text):
    m = re.search(r"Vivado Simulator v?(\S+)", text or "") if sim == "xsim" else None
    if m:
        with _versions_lock:
            _versions[sim] = m.group(1)


def label(sim, tools):
    """'Vivado xsim 2025.1.1': what every result names in its header."""
    if not sim:
        return ""
    ver = version(sim, tools)
    return SIM_NAMES.get(sim, sim) + (" " + ver if ver else "")


def _kill_tree(proc):
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def remove_dir(path):
    """Deletes a run folder. Windows keeps files locked for a moment after a tool exits."""
    for _ in range(10):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            with _live_lock:
                _dirs.discard(path)
            return True
        time.sleep(0.2)
    return False


# Everything this program has running, so that it can stop it all when it is told to stop or its
# window is closed (shutdown): the processes run_cmd started and the run folders still in use.
_live = set()
_dirs = set()
_live_lock = threading.Lock()


def make_run_dir(prefix="run_"):
    """A new folder under workspace/runs for one run, removed by remove_dir (or by shutdown). Its
    name carries the id of this program's process, so that a later start can remove the folders of
    a program that was ended before it could (clean_runs)."""
    config.ensure_dirs()
    path = tempfile.mkdtemp(prefix="%sp%d_" % (prefix, os.getpid()), dir=config.RUNS_DIR)
    with _live_lock:
        _dirs.add(path)
    return path


def pid_alive(pid):
    """Whether a process with this id is running. (On Windows os.kill(pid, 0) would end it.)"""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(0x1000, False, int(pid))       # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(handle, ctypes.byref(code))
        k32.CloseHandle(handle)
        return bool(ok) and code.value == 259                   # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def shutdown(wait_s=3.0):
    """Stops every process this program started, with its whole tree, and removes the run folders
    still in use. Called when the site stops (Ctrl+C, its window closed, the terminal gone)."""
    with _live_lock:
        procs = list(_live)
    for proc in procs:
        # the whole tree first (taskkill /T needs the parent alive to find its children), then the
        # handle this program holds, in case the tree kill could not start while a window closes
        # (its own processes, attached to that window, end with it then)
        _kill_tree(proc)
        try:
            proc.kill()
        except Exception:
            pass
    deadline = time.time() + wait_s
    for proc in procs:
        try:
            proc.wait(timeout=max(0.1, deadline - time.time()))
        except Exception:
            pass
    with _live_lock:
        dirs = list(_dirs)
    for path in dirs:
        remove_dir(path)
    return len(procs), len(dirs)


def clean_runs(max_age_s=3600):
    """Removes run folders left behind by a crash or by a file that stayed locked: those of a
    program that is no longer running (the id in the name, see make_run_dir), and any older than
    max_age_s."""
    try:
        names = os.listdir(config.RUNS_DIR)
    except OSError:
        return
    now = time.time()
    for name in names:
        path = os.path.join(config.RUNS_DIR, name)
        m = re.match(r"^[a-z]+_p(\d+)_", name)
        try:
            if not os.path.isdir(path):
                continue
            gone = bool(m) and int(m.group(1)) != os.getpid() and not pid_alive(int(m.group(1)))
            old = now - os.path.getmtime(path) > max_age_s
        except OSError:
            continue
        if gone or old:
            shutil.rmtree(path, ignore_errors=True)


class Cancel:
    """Lets another thread stop the runs of one job (the page's Stop): set() kills whatever is
    running now, with its whole process tree, and every later run_cmd given it returns at once."""

    def __init__(self):
        self.event = threading.Event()
        self._procs = set()
        self._lock = threading.Lock()

    def set(self):
        self.event.set()
        with self._lock:
            procs = list(self._procs)
        for proc in procs:
            _kill_tree(proc)

    def is_set(self):
        return self.event.is_set()

    def _add(self, proc):
        with self._lock:
            self._procs.add(proc)
        if self.event.is_set():
            _kill_tree(proc)

    def _drop(self, proc):
        with self._lock:
            self._procs.discard(proc)


def run_cmd(cmd, cwd, timeout, marker=None, after_marker=None, cancel=None, env=None):
    """Runs one command. Returns dict(rc, out, timed_out, flooded, cancelled, marker_at, secs).

    timeout: seconds of real time for the whole command. When `marker` (text) appears in the
    output, the time left becomes `after_marker` seconds from that moment: a build followed by a
    run in one process gets a limit for each. `cancel` (a Cancel) stops it from another thread.
    env: the environment of the process (default: tool_env(), what the tools need)."""
    t0 = time.time()
    kwargs = dict(cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                  stdin=subprocess.DEVNULL, env=env if env is not None else tool_env())
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    if cancel is not None and cancel.is_set():
        return {"rc": -1, "out": "", "timed_out": False, "flooded": False, "cancelled": True,
                "marker_at": None, "secs": 0.0}
    try:
        proc = subprocess.Popen(cmd, **kwargs)
    except OSError as exc:
        return {"rc": -1, "out": "could not start %s: %s\n" % (cmd[0], exc),
                "timed_out": False, "flooded": False, "cancelled": False, "marker_at": None, "secs": 0.0}
    with _live_lock:
        _live.add(proc)
    if cancel is not None:
        cancel._add(proc)

    chunks = []
    mark = marker.encode("utf-8") if marker else None
    state = {"size": 0, "flooded": False, "marker_at": None, "tail": b""}

    def reader():
        while True:
            chunk = proc.stdout.read1(65536)
            if not chunk:
                break
            if state["size"] < OUTPUT_CAP * 4:
                chunks.append(chunk)
            if cancel is not None and getattr(cancel, "on_output", None):
                cancel.on_output(chunk)
            state["size"] += len(chunk)
            if mark and state["marker_at"] is None:
                seen = state["tail"] + chunk
                if mark in seen:
                    state["marker_at"] = time.time()
                state["tail"] = seen[-len(mark):]
            if state["size"] > OUTPUT_KILL and not state["flooded"]:
                state["flooded"] = True
                _kill_tree(proc)

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    timed_out = False
    while True:
        try:
            proc.wait(timeout=0.1)
            break
        except subprocess.TimeoutExpired:
            pass
        now = time.time()
        deadline = t0 + timeout
        if state["marker_at"] is not None and after_marker is not None:
            deadline = state["marker_at"] + after_marker
        if now > deadline or (cancel is not None and cancel.is_set()):
            timed_out = now > deadline
            _kill_tree(proc)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:      # the tree kill did not take; stop the parent
                proc.kill()
                proc.wait()
            break
    if cancel is not None:
        cancel._drop(proc)
    with _live_lock:
        _live.discard(proc)
    thread.join(5)
    text = b"".join(chunks).decode("utf-8", "replace").replace("\r\n", "\n")
    if len(text) > OUTPUT_CAP:
        text = text[:OUTPUT_CAP] + "\n... output cut here ...\n"
    cancelled = bool(cancel is not None and cancel.is_set() and not timed_out)
    return {"rc": proc.returncode, "out": text, "timed_out": timed_out and not cancelled,
            "flooded": state["flooded"], "cancelled": cancelled,
            "marker_at": (state["marker_at"] - t0) if state["marker_at"] else None,
            "secs": time.time() - t0}


def _quiet_xsim(text, running):
    noise = _XSIM_BANNER if running else _XSIM_BUILD
    lines = text.split("\n")
    if running:
        # xsim echoes "run -all" just before the simulation starts; all above it is banner
        for i, line in enumerate(lines):
            if line.strip() in ("run -all", "## run -all"):
                lines = lines[i + 1:]
                break
    keep = []
    for line in lines:
        stripped = line.strip()
        if stripped in _XSIM_EXACT or stripped.startswith(noise):
            continue
        keep.append(line)
    cleaned = "\n".join(keep).strip("\n")
    return cleaned + "\n" if cleaned else ""


def _local_names(text, run_dir):
    """xsim names files by their full path; show only the name the learner knows (tb.v:12)."""
    flags = re.IGNORECASE if os.name == "nt" else 0
    for form in {run_dir, run_dir.replace("\\", "/")}:
        text = re.sub(re.escape(form.rstrip("\\/")) + r"[\\/]", "", text, flags=flags)
    return text


def verdict_of(compiled, timed_out, run_out):
    if not compiled or timed_out or FAIL_TOKEN in run_out:
        return "fail"
    if PASS_TOKEN in run_out:
        return "pass"
    return "none"


WATCHDOG_TOP = "eb_watchdog"
WATCHDOG_FILE = "eb_watchdog.v"
WATCHDOG_MARK = "EB_WATCHDOG_STOP"
DEFAULT_TIME_LIMIT_NS = 1000000      # 1 ms of simulated time
PRELUDE = "`resetall\n`timescale 1ns / 1ps\n"


def watchdog_source(limit_ns):
    """A second top-level module that ends a run that never calls $finish. It ends the run
    from inside the simulator, so everything printed so far and the waveform are kept."""
    return ("`timescale 1ns / 1ps\n"
            "module %s;\n"
            "    initial begin\n"
            "        #(64'd%d);\n"
            "        $display(\"%s\");\n"
            "        $finish;\n"
            "    end\n"
            "endmodule\n") % (WATCHDOG_TOP, int(limit_ns), WATCHDOG_MARK)


def parse_time(text):
    """'5ms', '200 us', '1000ns' -> nanoseconds (int), or None."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(ps|ns|us|ms|s)\s*$", str(text or ""))
    if not m:
        return None
    scale = {"ps": 1e-3, "ns": 1, "us": 1e3, "ms": 1e6, "s": 1e9}[m.group(2)]
    value = int(round(float(m.group(1)) * scale))
    return value if value > 0 else None


def format_time(ns):
    for unit, scale in (("s", 1e9), ("ms", 1e6), ("us", 1e3)):
        if ns >= scale:
            return ("%g " % (ns / scale)) + unit
    return "%d ns" % ns


def _hide_internal(text):
    """Drops lines about the files the learner never wrote: the watchdog and the preludes.
    After a syntax error Icarus can also complain about the next prelude; the learner's own
    error is the line before."""
    keep = [ln for ln in text.split("\n")
            if WATCHDOG_MARK not in ln and WATCHDOG_FILE not in ln and "eb_prelude_" not in ln]
    return "\n".join(keep)


OUT_FRAMES = "out_frames.hex"      # a testbench that writes this file offers a capture
OUT_FRAMES_MAX = 4_000_000


XSIM_MARKER = "Built simulation snapshot"     # what xelab prints just before the run starts


def simulate(files, tb_top, sv, sim, tools, cfg, uvm=False, wave=True,
             time_limit_ns=DEFAULT_TIME_LIMIT_NS, data=None, wall_limit_s=None,
             cancel=None, keep=None, long_run=False, env=None):
    """files is a list of (file name, text). Returns a result dict.

    The run stops after the seconds of real time in config.json (sim_timeout_s), or after
    wall_limit_s when a problem sets a longer one.

    data is a list of (file name, text) written next to the sources and not compiled: input for
    $readmemh. If the run writes out_frames.hex, its text is returned as result["out_frames"].
    keep maps the names of other files the run may write to paths they are copied to before the
    run folder goes (a long run writes its results to files rather than to the output, which is
    capped). cancel (a Cancel) stops the run from another thread.

    long_run: a run of minutes or hours that records no waveform is elaborated with xelab's usual
    optimisations, which simulate about a tenth faster. Every other xsim run is elaborated with
    --O0 (the three-step flow: -debug typical): it starts sooner, and its waveform keeps every signal.

    cfg["xsim_flow"] chooses how an xsim run is started (see the top of this file). env: the
    environment of the tools' processes (default: tool_env()).

    Unless time_limit_ns is None, a watchdog module is compiled next to the testbench and stops
    the run after that much simulated time. Its file goes first, so its `timescale also covers
    learner files that have none. Compiled last it fails on both simulators: Icarus runs a
    testbench without `timescale in seconds and stops it at once, and xelab refuses a design
    where only some modules have a timescale."""
    run_dir = make_run_dir("run_")
    limits = dict(cfg.get("sim_timeout_s", {}))
    default_run = {"iverilog": 20, "xsim": 240}.get(sim, 240)
    if wall_limit_s:
        limits[sim] = max(limits.get(sim, default_run), wall_limit_s)
    run_limit = limits.get(sim, default_run)
    result = {"sim": sim, "stage": "compile", "compiled": False, "timed_out": False,
              "log": "", "build_log": "", "run_log": "", "run_out": "", "secs": 0.0, "wave": None,
              "time_limit_hit": False, "wall_clock": False, "out_frames": None, "cancelled": False,
              "steps": [], "kept": {}}
    # Every file starts from the same directives: a two-line prelude is compiled before each.
    # Without it, a design that ends with `resetall (as every file in verilog-ethernet does)
    # leaves a testbench without `timescale in seconds on Icarus and unelaborated on xsim, and
    # a design that leaves `default_nettype none set breaks a testbench with an implicit net.
    spaced = []
    for i, item in enumerate(files):
        spaced.append(("eb_prelude_%d.v" % (i + 1), PRELUDE))
        spaced.append(item)
    files = spaced
    tops = [tb_top]
    if time_limit_ns:
        files = [(WATCHDOG_FILE, watchdog_source(time_limit_ns))] + files
        tops.append(WATCHDOG_TOP)
    t0 = time.time()
    try:
        names = []
        for name, text in files:
            with open(os.path.join(run_dir, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            names.append(name)
        for name, text in data or []:
            with open(os.path.join(run_dir, os.path.basename(name)), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

        if sim == "iverilog":
            top_args = []
            for top in tops:
                top_args += ["-s", top]
            steps = [
                ("compile", [tools["iverilog"], "-g2012" if sv else "-g2005", "-Wall",
                             "-Wno-timescale"] + top_args + ["-o", "sim.vvp"] + names, 60, None),
                ("run", [tools["vvp"], "-n", "sim.vvp"], run_limit, None),
            ]
        else:
            lib = ["-L", "uvm"] if uvm else []
            # the precompiled UVM library has no `timescale, and xelab refuses to mix it with
            # modules that have one (XSIM 43-4100); every file of ours is 1ns/1ps already
            ts = ["--timescale", "1ns/1ps", "--override_timeunit", "--override_timeprecision"] if uvm else []
            if xsim_flow(cfg) == "steps":
                # three processes: xvlog reads every file in one call (so that each prelude's
                # directives reach the file after it), xelab elaborates, xsim runs
                debug = [] if (long_run and not wave) else ["-debug", "typical"]
                steps = [("compile", [tools["xvlog"]] + (["-sv"] if sv else []) + lib + names, 180, None),
                         ("elaborate", [tools["xelab"]] + debug + lib + ts + ["-s", "ebsim"] + tops, 300, None),
                         ("run", [tools["xsim"], "ebsim", "-R"], run_limit, None)]
            else:
                # one process: read the sources in order, elaborate, run. All files go on one line
                # of the project file, so that they are read as one unit, as by one call of xvlog:
                # each prelude's directives then reach the file after it (on lines of their own,
                # they do not)
                with open(os.path.join(run_dir, "eb.prj"), "w", encoding="utf-8", newline="\n") as f:
                    f.write("%s work %s\n" % ("sv" if sv else "verilog", " ".join(names)))
                opt = [] if (long_run and not wave) else ["--O0"]
                steps = [("build", [tools["xelab"], "--standalone", "--nolog"] + opt + lib + ts +
                          ["-prj", "eb.prj", "-s", "ebsim"] + tops + ["-R"], 480, run_limit)]

        log = []
        build = []
        ok = True
        for stage, cmd, limit, after in steps:
            result["stage"] = stage if stage != "build" else "compile"
            res = run_cmd(cmd, run_dir, limit, marker=XSIM_MARKER if after else None,
                          after_marker=after, cancel=cancel, env=env)
            raw = _local_names(res["out"], run_dir)
            step = {"step": os.path.basename(cmd[0]).split(".")[0], "secs": round(res["secs"], 2)}
            if sim == "xsim":
                note_version(sim, raw)
            if after:
                # the build's messages, then (after the marker line) what the simulation printed
                at = raw.find(XSIM_MARKER)
                if at >= 0:
                    nl = raw.find("\n", at)
                    parts = [("compile", raw[:at]), ("run", raw[nl + 1:] if nl >= 0 else "")]
                    if res["marker_at"] is not None:
                        step["build"] = round(res["marker_at"], 2)
                        step["run"] = round(res["secs"] - res["marker_at"], 2)
                else:
                    parts = [("compile", raw)]
            else:
                parts = [(stage, raw)]
            result["steps"].append(step)
            for part, out in parts:
                result["stage"] = part
                out = _quiet_xsim(out, part == "run") if sim == "xsim" else out
                hit = WATCHDOG_MARK in out
                out = _hide_internal(out)
                if part == "run":
                    result["run_out"] = out
                    if out.strip():
                        log.append(out)
                    if hit and not res["timed_out"]:
                        result["timed_out"] = True
                        result["time_limit_hit"] = True
                        log.append("Stopped: the simulation reached its limit of %s of simulated time. "
                                   "Does the testbench call $finish?\n" % format_time(time_limit_ns))
                elif out.strip():
                    log.append("-- %s --\n%s" % (part, out))
                    build.append(log[-1])
            if res.get("cancelled"):
                result["cancelled"] = True
                result["timed_out"] = True
                log.append("Stopped: the run was stopped from the page.\n")
                ok = False
                break
            if res["timed_out"]:
                result["timed_out"] = True
                result["wall_clock"] = True
                if result["stage"] == "run":
                    log.append("Stopped: the run took longer than %d seconds of real time. Is there a "
                               "loop that never lets simulated time move on, such as an always block "
                               "with no @ or # in it?\n" % run_limit)
                else:
                    log.append("Stopped: the %s step ran longer than %d seconds.\n" % (
                        "build" if after else result["stage"], limit))
                ok = False
                break
            if res["flooded"]:
                result["timed_out"] = True
                log.append("Stopped: the simulation printed too much output. "
                           "Is a $display inside a loop that never ends?\n")
                ok = False
                break
            if after is None and stage != "run" and (res["rc"] != 0 or (sim == "xsim" and "ERROR:" in raw)):
                # a compile or elaborate step failed: nothing to run
                ok = False
                break
            if after is not None and result["stage"] != "run":
                # the one-process xsim run stopped before its run: the sources did not compile or elaborate
                ok = False
                break
        # "compiled" means the design and testbench got as far as running
        result["compiled"] = ok or result["stage"] == "run"
        if wave and result["stage"] == "run":
            result["wave"] = vcd.load(os.path.join(run_dir, "dump.vcd"))
        out_frames = os.path.join(run_dir, OUT_FRAMES)
        if result["stage"] == "run" and os.path.isfile(out_frames) and os.path.getsize(out_frames) <= OUT_FRAMES_MAX:
            with open(out_frames, encoding="utf-8", errors="replace") as f:
                result["out_frames"] = f.read()
        for name, dest in (keep or {}).items():
            src = os.path.join(run_dir, name)
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
                shutil.copyfile(src, dest)
                result["kept"][name] = dest
        result["log"] = "\n".join(part.rstrip("\n") for part in log) + ("\n" if log else "")
        # the same text in two parts: what the tools said while building, and the rest
        result["build_log"] = "\n".join(part.rstrip("\n") for part in build) + ("\n" if build else "")
        result["run_log"] = result["log"][len(result["build_log"]):].lstrip("\n")
    finally:
        remove_dir(run_dir)
    result["secs"] = round(time.time() - t0, 2)
    result["verdict"] = verdict_of(result["compiled"], result["timed_out"], result["run_out"])
    return result
