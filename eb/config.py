"""Paths and settings.

Settings come from three places, each over the one before: DEFAULTS below, config.json next to
the program (committed, the same on every machine), and workspace/settings.json (this machine
only, never committed; eb/machine.py). That last file is written by `python etherbits.py setup`
and records the machine that wrote it: settings written on another machine are not used. A
machine whose Vivado licence allows more than one simulation at a time runs
`python etherbits.py setup --xsim-jobs 4`, for example.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ETHERBITS_PROBLEMS points at another problems folder (the tests use tests/fixtures/problems)
PROBLEMS_DIR = os.environ.get("ETHERBITS_PROBLEMS") or os.path.join(ROOT, "problems")
STATIC_DIR = os.path.join(ROOT, "static")
TOOLS_DIR = os.path.join(ROOT, "tools")
# ETHERBITS_WORKSPACE lets the tests use a throwaway folder
WORK_DIR = os.environ.get("ETHERBITS_WORKSPACE") or os.path.join(ROOT, "workspace")
RUNS_DIR = os.path.join(WORK_DIR, "runs")
CODE_DIR = os.path.join(WORK_DIR, "code")
CACHE_DIR = os.path.join(WORK_DIR, "cache")
MACHINE_FILE = os.path.join(WORK_DIR, "settings.json")

DEFAULTS = {
    # the name the site shows: page titles, the bar, the export and the README heading
    "name": "EtherBits",
    "port": 8000,
    # everything a learner starts runs on Vivado's xsim. "iverilog" names Icarus Verilog instead;
    # Icarus also runs when Vivado is not found, and the result then says so
    "simulator": "xsim",
    # xsim runs the site may have going at once. The free tier of Vivado 2026 allows one; a machine
    # with the Standard edition may set more in its own workspace/settings.json
    "xsim_jobs": 1,
    # how an xsim run is started: "standalone", one process (xelab --standalone ... -R), or "steps",
    # xvlog, xelab and xsim one after the other, for a Vivado that refuses the first. setup and
    # doctor try the one that is set; setup records the other one when only that one works
    "xsim_flow": "standalone",
    "board": "Kria KR260",
    "part": "xck26-sfvc784-2LV-c",
    "clock_period_ns": 8.0,
    "sim_timeout_s": {"iverilog": 20, "xsim": 240},
    "synth_timeout_s": 1200,
}


def _merge(cfg, path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        user = json.load(f)
    for key, value in user.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value


def _merge_dict(cfg, user):
    for key, value in user.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    _merge(cfg, os.path.join(ROOT, "config.json"))
    from . import machine
    _merge_dict(cfg, machine.for_config())       # this machine's own settings, never another's
    # ETHERBITS_XSIM_FLOW runs a check under one xsim flow (tests/check_xsim_flows.py says how)
    if os.environ.get("ETHERBITS_XSIM_FLOW"):
        cfg["xsim_flow"] = os.environ["ETHERBITS_XSIM_FLOW"]
    return cfg


def load_name():
    """The name the site shows."""
    try:
        return load().get("name") or DEFAULTS["name"]
    except (OSError, ValueError):
        return DEFAULTS["name"]


def ensure_dirs():
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(CODE_DIR, exist_ok=True)
