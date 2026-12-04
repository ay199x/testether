"""The Synthesize button: runs Vivado in batch mode and reads back its reports."""
import os
import re
import tempfile
import threading
import time
import uuid

from . import config, grade, sim as simmod

_jobs = {}
_lock = threading.Lock()


def start(ctx, problem, design):
    if not ctx.tools.get("vivado"):
        return None, ("Vivado was not found, so Synthesize is off. Run setup (run.bat setup, or sh run.sh setup "
                      "on Linux, with --vivado and its folder if it is in an unusual place), then start the site again.")
    job_id = uuid.uuid4().hex[:12]
    job = {"state": "running", "started": time.time(), "result": None}
    with _lock:
        for old in [k for k, v in _jobs.items() if time.time() - v["started"] > 7200]:
            _jobs.pop(old, None)
        _jobs[job_id] = job
    threading.Thread(target=_work, args=(ctx, problem, design, job), daemon=True).start()
    return job_id, None


def status(job_id):
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        return {"state": "unknown"}
    return {"state": job["state"], "elapsed": round(time.time() - job["started"], 1),
            "result": job["result"]}


def _number(text, *names):
    for name in names:
        m = re.search(r"\|\s*%s\*?\s*\|\s*(\d+(?:\.\d+)?)\s*\|" % re.escape(name), text)
        if m:
            value = float(m.group(1))
            return int(value) if value == int(value) else value
    return None


def parse_utilization(text):
    return {"luts": _number(text, "CLB LUTs", "Slice LUTs"),
            "ffs": _number(text, "CLB Registers", "Slice Registers"),
            "bram": _number(text, "Block RAM Tile"),
            "dsp": _number(text, "DSPs")}


def _wns_field(text):
    """The first value under WNS(ns) in the Design Timing Summary: a number, or NA."""
    at = text.find("WNS(ns)")
    if at < 0:
        return None
    for line in text[at:].split("\n")[1:6]:
        m = re.match(r"\s*(-?\d+\.\d+|NA)\s", line)
        if m:
            return m.group(1)
    return None


def parse_wns(text):
    field = _wns_field(text)
    return float(field) if field not in (None, "NA") else None


def no_timed_paths(text):
    """True when Vivado found nothing to time, for example no path from one flip-flop to another."""
    return _wns_field(text) == "NA"


def clock_arg(problem, default_period):
    """The <clocks> argument of synth.tcl: - or port:period pairs joined by +. vivado.bat on
    Windows splits its arguments at = and at commas, so neither may appear."""
    items = ["%s:%g" % (name, period if period else default_period) for name, period in problem.clocks]
    return "+".join(items) or "-"


def params_arg(problem):
    """The <params> argument of synth.tcl: - or name:value pairs joined by +, for the same
    reason as clock_arg."""
    return "+".join("%s:%s" % (name, value) for name, value in problem.synth_params) or "-"


def parse_clocks(out):
    """[{name, period, wns, path_ns, no_paths}] from the EB_CLOCK_SET and EB_CLOCK_PATH lines."""
    clocks = []
    for m in re.finditer(r"^EB_CLOCK_SET (\S+) (\S+)\s*$", out, re.M):
        clocks.append({"name": m.group(1), "period": float(m.group(2)), "wns": None,
                       "path_ns": None, "no_paths": False})
    for m in re.finditer(r"^EB_CLOCK_PATH (\S+) (\S*)\s*$", out, re.M):
        for c in clocks:
            if c["name"] != m.group(1):
                continue
            try:
                wns = float(m.group(2))
            except ValueError:
                c["no_paths"] = True
                continue
            c["wns"] = wns
            c["path_ns"] = round(c["period"] - wns, 3)
    return clocks


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _work(ctx, problem, design, job):
    cfg = ctx.cfg
    run_dir = simmod.make_run_dir("synth_")
    period = float(cfg.get("clock_period_ns", 8.0))
    result = {"part": cfg["part"], "board": cfg.get("board", ""), "top": problem.top,
              "period": period, "errors": [],
              "params": ["%s=%s" % (name, value) for name, value in problem.synth_params]}
    try:
        names = []
        for name, text in grade.used_files(problem) + [("design" + problem.ext, design)]:
            with open(os.path.join(run_dir, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            names.append(name)
        # Vivado reads this path as Tcl, where a backslash starts an escape
        script = os.path.join(config.TOOLS_DIR, "synth.tcl").replace("\\", "/")
        clocks = clock_arg(problem, period)
        result["clocks"] = []
        cmd = [ctx.tools["vivado"], "-mode", "batch", "-nolog", "-nojournal", "-notrace",
               "-source", script,
               "-tclargs", cfg["part"], problem.top, clocks, params_arg(problem)] + names
        res = simmod.run_cmd(cmd, run_dir, cfg.get("synth_timeout_s", 1200))
        out = res["out"]
        result["secs"] = round(res["secs"], 1)
        result["log_tail"] = "\n".join(out.rstrip("\n").split("\n")[-40:])
        if res["timed_out"]:
            result["errors"].append("Vivado ran longer than the time limit and was stopped.")
        elif "EB_SYNTH_DONE" not in out:
            found = [ln.strip() for ln in out.split("\n") if ln.startswith(("ERROR:", "CRITICAL WARNING:"))]
            result["errors"] = found[:12] or ["Vivado stopped before finishing. See the log below."]
        else:
            result.update(parse_utilization(_read(os.path.join(run_dir, "utilization.rpt"))))
            timing = _read(os.path.join(run_dir, "timing.rpt"))
            result["clocks"] = parse_clocks(out)
            result["clocked"] = bool(result["clocks"])
            # the first clock also fills the single-clock fields
            first = result["clocks"][0] if result["clocks"] else None
            result["wns"] = first["wns"] if first else None
            result["no_paths"] = bool(first and first["no_paths"])
            if first and first["path_ns"] is not None:
                result["path_ns"] = first["path_ns"]
                result["period"] = first["period"]
            if first and len(result["clocks"]) == 1 and first["wns"] is None and not first["no_paths"]:
                # fall back on the summary when the per-clock query said nothing
                wns = parse_wns(timing)
                if wns is not None:
                    first["wns"] = result["wns"] = wns
                    first["path_ns"] = result["path_ns"] = round(first["period"] - wns, 3)
                first["no_paths"] = result["no_paths"] = no_timed_paths(timing)
        job["result"] = result
        job["state"] = "error" if result["errors"] else "done"
    except Exception as exc:        # keep the server alive whatever Vivado does
        result["errors"].append("Could not run Vivado: %s" % exc)
        job["result"] = result
        job["state"] = "error"
    finally:
        simmod.remove_dir(run_dir)
