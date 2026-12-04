"""Submit design, and Run my testbench, which also grades the testbench.

Run my testbench is a job of several simulations, and the page shows each result as it comes:
first the learner's testbench on the learner's design (the output, the verdict, the waveform, or
the compile errors), then, without another click, the grading of the testbench: on the reference
design (it must pass) and on every planted bug (each must fail). A testbench counts as solved
when it passes the reference design and fails every planted bug; the best count of bugs caught is
kept, as it always was.
"""
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import re
import threading
import time
import uuid

from . import compare
from . import config
from . import problems as probmod
from . import sim as simmod
from . import store


class Context:
    def __init__(self, cfg, tools):
        self.cfg = cfg
        self.tools = tools


# ---- how many simulations may run at once --------------------------------------------------
# The site starts at most xsim_jobs xsim runs at once (default 1: the free tier of Vivado 2026
# runs one at a time). selftest --jobs does not take these slots; more than one job is for a
# machine without that limit.
_slots = {}
_slots_lock = threading.Lock()


def slot_count(ctx, sim):
    if sim == "xsim":
        return max(1, int(ctx.cfg.get("xsim_jobs", 1) or 1))
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def slots(ctx, sim):
    """The semaphore that the site's runs on `sim` share."""
    n = slot_count(ctx, sim)
    with _slots_lock:
        if (sim, n) not in _slots:
            _slots[(sim, n)] = threading.BoundedSemaphore(n)
        return _slots[(sim, n)]


def used_designs(problem, refs_only=False):
    """[(used problem, code, mine)] for the problems named in `uses:`. The learner's accepted
    design is used when there is one, otherwise the reference; selftest always uses references."""
    out = []
    for used in getattr(problem, "used", []):
        mine = None if refs_only else store.load_accepted(used)
        out.append((used, mine if mine is not None else used.part("solution design"), mine is not None))
    return out


def used_name(used):
    return "uses_%s%s" % (used.id.replace("-", "_"), used.ext)


def used_files(problem, refs_only=False):
    return [(used_name(used), code) for used, code, _ in used_designs(problem, refs_only)]


def _setup_error(err):
    return {"error": err, "verdict": "fail", "log": "", "build_log": "", "run_log": "",
            "wave": None, "sim": None, "sim_label": "", "sim_note": None, "stage": "setup",
            "compiled": False, "timed_out": False, "time_limit_hit": False, "secs": 0, "errors": []}


def simulate(ctx, problem, design, tb, sim_req=None, wave=True, refs_only=False, exclusive=False,
             cancel=None):
    """exclusive: wait for a free slot among the site's runs on this simulator first."""
    sim, err, note = simmod.pick(sim_req, problem.needs, ctx.tools, ctx.cfg)
    if err:
        return _setup_error(err)
    files = used_files(problem, refs_only) + [("design" + problem.ext, design), ("tb" + problem.ext, tb)]
    lock = slots(ctx, sim) if exclusive else None
    if lock:
        lock.acquire()
    try:
        res = simmod.simulate(files, problem.tb_top, problem.sv, sim, ctx.tools, ctx.cfg,
                              uvm=problem.uvm, wave=wave, time_limit_ns=problem.time_limit_ns,
                              data=getattr(problem, "data", []),
                              wall_limit_s=getattr(problem, "wall_limit_s", None), cancel=cancel)
    finally:
        if lock:
            lock.release()
    res["error"] = None
    res["sim_label"] = simmod.label(sim, ctx.tools)
    res["sim_note"] = note
    res["errors"] = [] if res.get("compiled") else compile_errors(res.get("log", ""), problem)
    res.pop("run_out", None)
    return res


# ---- compile errors, each with the tab and line it points at --------------------------------
_XSIM_ERR = re.compile(r"^ERROR: \[[A-Z]+ [\d-]+\] (.*?)\s*\[([^\[\]]+?):(\d+)\]\s*$")
_IV_ERR = re.compile(r"^([\w.-]+\.s?v):(\d+):\s*(.*)$")


def compile_errors(log, problem):
    """[{file, line, message, tab}] from the messages of a build that failed, in the order printed.
    tab is the editor tab that holds the file (design, tb, or use<i> for a used design)."""
    tabs = {"design" + problem.ext: "design", "tb" + problem.ext: "tb"}
    for i, used in enumerate(getattr(problem, "used", [])):
        tabs[used_name(used)] = "use%d" % i
    out = []
    for line in (log or "").split("\n"):
        line = line.strip()
        m = _XSIM_ERR.match(line)
        if m:
            fname, lineno, msg = os.path.basename(m.group(2)), int(m.group(3)), m.group(1)
        else:
            m = _IV_ERR.match(line)
            if not m or "warning" in m.group(3).lower()[:9]:
                continue
            fname, lineno, msg = m.group(1), int(m.group(2)), m.group(3)
        if fname not in tabs:
            continue
        item = {"file": fname, "line": lineno, "message": msg, "tab": tabs[fname]}
        if item not in out:
            out.append(item)
    return out[:30]


def _pcap_module():
    spec = importlib.util.spec_from_file_location("eb_tools_pcap", os.path.join(config.TOOLS_DIR, "pcap.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def capture_path(problem_id):
    return os.path.join(config.WORK_DIR, "captures", os.path.basename(problem_id) + ".pcap")


def save_capture(problem, text):
    """A run's out_frames.hex -> workspace/captures/<id>.pcap. Returns what the page shows."""
    pcap = _pcap_module()
    frames = pcap.from_hex(text)
    if not frames:
        return {"frames": 0, "url": None}
    path = capture_path(problem.id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcap.write_pcap(path, frames)
    return {"frames": len(frames), "url": "/api/capture?id=" + problem.id}


def reference_ports(ctx, problem, sim):
    """The reference design's run of the reference testbench on `sim`, reduced to the ports of
    the design's instances. Cached under workspace/cache/. Returns (data, cached)."""
    files = used_files(problem, refs_only=True) + [("design" + problem.ext, problem.part("solution design")),
                                                   ("tb" + problem.ext, problem.part("ref tb"))]
    key = compare.cache_key([sim, simmod.label(sim, ctx.tools), str(ctx.tools.get("xelab" if sim == "xsim" else "iverilog")),
                             simmod.flow(sim, ctx.cfg), problem.sv, problem.uvm, problem.tb_top, problem.time_limit_ns, files])
    data = compare.cache_load(key)
    if data is not None:
        return data, True
    res = simulate(ctx, problem, problem.part("solution design"), problem.part("ref tb"), sim,
                   refs_only=True, exclusive=True)
    if res.get("verdict") != "pass" or not res.get("wave"):
        return None, False
    ports = compare.port_directions(problem.part("solution design"), problem.top)
    names = compare.instance_names(problem.part("ref tb"), problem.top)
    data = compare.ref_ports(res["wave"], ports, names)
    compare.cache_save(key, data)
    return data, False


def submit(ctx, problem, design, sim_req=None):
    """Runs the reference testbench on the learner's design. The waveform it recorded comes
    back with the reference design's run beside it: inputs, each output as Yours and as Ref,
    and a Mismatch row."""
    store.save_code(problem, design=design)
    res = simulate(ctx, problem, design, problem.part("ref tb"), sim_req, exclusive=True)
    res.pop("out_frames", None)
    res["kind"] = "submit"
    res["solved"] = res["verdict"] == "pass"
    res["compare"] = None
    if res.get("compiled") and res.get("wave") and res.get("sim"):
        ref, cached = reference_ports(ctx, problem, res["sim"])
        if ref:
            ports = compare.port_directions(problem.part("solution design"), problem.top)
            names = compare.instance_names(problem.part("ref tb"), problem.top)
            summary = compare.merge(res["wave"], ref, ports, names)
            summary["cached"] = cached
            res["compare"] = summary
    changes = {"attempts": 1}
    if res["solved"]:
        changes["design_solved"] = True
        store.save_accepted(problem, design)
    res["progress"] = store.update(problem, **changes)
    return res


# ---- Run my testbench: the learner's run, then the grading ---------------------------------
def _row_key(ctx, problem, sim, design, tb):
    """What decides a grading row's verdict: the simulator and its version, the problem's
    settings and every file compiled. The same key gives the same verdict."""
    files = used_files(problem) + [("design" + problem.ext, design), ("tb" + problem.ext, tb)]
    h = hashlib.sha256()
    for part in [sim, simmod.label(sim, ctx.tools), simmod.flow(sim, ctx.cfg), problem.id, problem.tb_top, problem.sv, problem.uvm,
                 problem.time_limit_ns, problem.wall_limit_s, problem.needs, files, problem.data]:
        h.update(json.dumps(part, sort_keys=True, default=str).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:40]


def _row_cache(key):
    return os.path.join(config.CACHE_DIR, "rows", key + ".json")


def _row(ctx, problem, design, tb, cancel, use_cache):
    """One grading row: the learner's testbench on one design, without a waveform. A row whose
    files are unchanged since an earlier run on the same simulator is not run again (the site
    only; selftest and the checks never pass use_cache)."""
    sim, err, _ = simmod.pick(None, problem.needs, ctx.tools, ctx.cfg)
    key = _row_key(ctx, problem, sim, design, tb) if (use_cache and sim) else None
    if key:
        try:
            with open(_row_cache(key), encoding="utf-8") as f:
                kept = json.load(f)
            kept["cached"] = True
            return kept
        except (OSError, ValueError):
            pass
    res = simulate(ctx, problem, design, tb, wave=False, exclusive=True, cancel=cancel)
    row = {"verdict": res["verdict"], "compiled": bool(res.get("compiled")), "stage": res.get("stage"),
           "timed_out": bool(res.get("timed_out")), "cancelled": bool(res.get("cancelled")),
           "secs": res.get("secs", 0), "sim": res.get("sim"), "sim_label": res.get("sim_label", ""),
           "error": res.get("error"), "log": (res.get("log") or "")[-6000:], "errors": res.get("errors", []),
           "cached": False}
    if key and not row["timed_out"] and not row["cancelled"] and not row["error"]:
        try:
            os.makedirs(os.path.dirname(_row_cache(key)), exist_ok=True)
            tmp = _row_cache(key) + ".%s.tmp" % uuid.uuid4().hex[:6]
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(row, f)
            os.replace(tmp, _row_cache(key))
        except OSError:
            pass
    return row


class RunJob:
    def __init__(self, problem):
        self.id = uuid.uuid4().hex[:12]
        self.problem = problem
        self.state = "running"
        self.steps = []
        self.cancel = simmod.Cancel()
        self.started = time.time()
        self.ended = None
        self.lock = threading.Lock()

    def add(self, step):
        with self.lock:
            step["n"] = len(self.steps)
            self.steps.append(step)

    def view(self, since=0):
        with self.lock:
            return {"job": self.id, "state": self.state, "steps": self.steps[since:],
                    "count": len(self.steps), "secs": round((self.ended or time.time()) - self.started, 1)}


_jobs = {}
_jobs_lock = threading.Lock()


def _yours(ctx, problem, design, tb, cancel):
    res = simulate(ctx, problem, design, tb, exclusive=True, cancel=cancel)
    res["kind"] = "yours"
    text = res.pop("out_frames", None)
    res["capture"] = save_capture(problem, text) if text is not None else None
    # a testbench that prints LAT lines feeds the Latency lab
    from . import latency
    res["latency_run"] = latency.from_run_output(problem, res.get("run_log", ""))
    return res


def _grade(ctx, job, design, tb, yours, use_cache):
    """The grading rows. Returns the summary step."""
    problem = job.problem
    total = len(problem.mutants)
    summary = {"kind": "summary", "accepts_ref": False, "caught": 0, "total": total, "ok": False,
               "graded": False, "reason": None}
    ref = _row(ctx, problem, problem.part("solution design"), tb, job.cancel, use_cache)
    ref.update(kind="ref")
    job.add(ref)
    if ref.get("cancelled") or job.cancel.is_set():
        summary["reason"] = "stopped"
        return summary
    if ref.get("error"):
        summary["reason"] = "error"
        return summary
    if not ref["compiled"]:
        # the testbench does not compile with the reference design either: its own fault
        summary["reason"] = "tb_compile"
        return summary
    if ref["verdict"] != "pass":
        summary["reason"] = "rejects_ref"
        return summary
    summary["accepts_ref"] = True
    rows = [None] * total

    def one(i):
        row = _row(ctx, problem, problem.mutants[i][1], tb, job.cancel, use_cache)
        # a row that Stop cut short caught nothing: it never finished
        row.update(kind="bug", index=i, desc=problem.mutants[i][0],
                   caught=row["verdict"] != "pass" and not row.get("cancelled"))
        rows[i] = row
        job.add(row)
        return row

    sim = ref.get("sim") or "xsim"
    workers = slot_count(ctx, sim)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(workers, total or 1))) as pool:
        list(pool.map(one, range(total)))
    if job.cancel.is_set() or any(r is None or r.get("cancelled") for r in rows):
        summary["reason"] = "stopped"
        return summary
    summary["caught"] = sum(1 for r in rows if r["caught"])
    summary["ok"] = summary["caught"] == total
    summary["graded"] = True
    return summary


def _run_job(ctx, job, design, tb, use_cache):
    problem = job.problem
    try:
        yours = _yours(ctx, problem, design, tb, job.cancel)
        job.add(yours)
        if yours.get("error"):
            job.add({"kind": "summary", "accepts_ref": False, "caught": 0, "total": len(problem.mutants),
                     "ok": False, "graded": False, "reason": "error", "progress": store.entry(problem)})
        elif job.cancel.is_set():
            job.add({"kind": "summary", "accepts_ref": False, "caught": 0, "total": len(problem.mutants),
                     "ok": False, "graded": False, "reason": "stopped", "progress": store.entry(problem)})
        elif probmod.is_shell(tb):
            # nothing to grade: the shell never prints a verdict
            job.add({"kind": "summary", "accepts_ref": False, "caught": 0, "total": len(problem.mutants),
                     "ok": False, "graded": False, "reason": "shell", "progress": store.entry(problem)})
        else:
            summary = _grade(ctx, job, design, tb, yours, use_cache)
            if summary["graded"]:
                before = store.entry(problem)
                summary["progress"] = store.update(
                    problem,
                    tb_caught=max(before["tb_caught"], summary["caught"]),
                    tb_ok=before["tb_ok"] or summary["ok"])
            else:
                summary["progress"] = store.entry(problem)
            job.add(summary)
        with job.lock:
            job.state = "stopped" if job.cancel.is_set() else "done"
    except Exception as exc:          # reported in the page, not lost in a thread
        job.add({"kind": "summary", "accepts_ref": False, "caught": 0, "total": len(problem.mutants),
                 "ok": False, "graded": False, "reason": "error",
                 "error": "%s: %s" % (type(exc).__name__, exc), "progress": store.entry(problem)})
        with job.lock:
            job.state = "failed"
    finally:
        job.ended = time.time()


def start_run(ctx, problem, design, tb, use_cache=True):
    """Starts Run my testbench in the background. Returns the job."""
    store.save_code(problem, design, tb)
    job = RunJob(problem)
    with _jobs_lock:
        now = time.time()
        for jid in [j for j, old in _jobs.items() if old.ended and now - old.ended > 900]:
            del _jobs[jid]
        _jobs[job.id] = job
    threading.Thread(target=_run_job, args=(ctx, job, design, tb, use_cache), daemon=True).start()
    return job


def run_status(job_id, since=0):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise KeyError("no such run: %s" % job_id)
    return job.view(since)


def stop_run(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise KeyError("no such run: %s" % job_id)
    job.cancel.set()
    return {"job": job_id, "stopping": True}


def run_now(ctx, problem, design, tb, use_cache=True, timeout=7200):
    """Run my testbench to the end; for scripts and tests. Returns the job's whole view."""
    job = start_run(ctx, problem, design, tb, use_cache=use_cache)
    t0 = time.time()
    while job.ended is None and time.time() - t0 < timeout:
        time.sleep(0.05)
    return job.view(0)


def run_steps(view):
    """(yours, rows, summary) from a job's view."""
    yours = next((s for s in view["steps"] if s.get("kind") == "yours"), None)
    rows = [s for s in view["steps"] if s.get("kind") in ("ref", "bug")]
    summary = next((s for s in view["steps"] if s.get("kind") == "summary"), None)
    return yours, rows, summary
