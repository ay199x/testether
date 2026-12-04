"""Runs of your own for the Latency lab: LAT lines from a testbench, from the board's latency tool
(tools/board_latency.py), or pasted into the page.

Each line reads

    LAT <id> <bytes> <in_ps> <out_ps>

id is the packet's number, bytes the length of its frame with the FCS, and the two times, in
picoseconds, those of the start-of-frame byte at the receive pins and at the transmit pins: first
in to first out, the only one of the lab's three delays such a line carries. A run is stored as
workspace/latency/<name>.json; the lab's page draws it beside a stored run (eb/labview.py), with
the same table and the same rule for percentiles (eb/lab.py).

The lab's own runs, with all four times of every packet and the breakdown by module, are made by
eb/lab.py from a scenario; this file only keeps lines that come from elsewhere.
"""
import json
import os
import re
import time

from . import config

LAT_RE = re.compile(r"^\s*LAT\s+(\d+)\s+(\d+)\s+(\d+(?:\.\d*)?)\s+(\d+(?:\.\d*)?)\s*$", re.M)
NAME_OK = re.compile(r"[^a-z0-9_-]+")


def runs_dir():
    return os.path.join(config.WORK_DIR, "latency")


def parse(text):
    """Packets from the LAT lines in a testbench's output, in the order they came."""
    out = []
    for m in LAT_RE.finditer(text or ""):
        pid, size, t_in, t_out = int(m.group(1)), int(m.group(2)), float(m.group(3)), float(m.group(4))
        out.append({"id": pid, "bytes": size, "in_ps": t_in, "out_ps": t_out,
                    "ns": round((t_out - t_in) / 1000.0, 3)})
    return out


def clean_name(text):
    name = NAME_OK.sub("-", (text or "").lower()).strip("-")[:60]
    return name or "run"


def save(name, packets, source, notes=""):
    """Stores a run; a name already taken gets a number. Returns the name used."""
    os.makedirs(runs_dir(), exist_ok=True)
    base = clean_name(name)
    final, n = base, 2
    while os.path.exists(os.path.join(runs_dir(), final + ".json")):
        final = "%s-%d" % (base, n)
        n += 1
    run = {"name": final, "source": source, "notes": notes, "when": time.strftime("%Y-%m-%d %H:%M"),
           "packets": packets}
    with open(os.path.join(runs_dir(), final + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(run, f)
    return final


def list_runs():
    try:
        names = sorted(n for n in os.listdir(runs_dir()) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for n in names:
        try:
            with open(os.path.join(runs_dir(), n), encoding="utf-8") as f:
                run = json.load(f)
        except (OSError, ValueError):
            continue
        out.append({"name": run.get("name", n[:-5]), "source": run.get("source", ""),
                    "when": run.get("when", ""), "count": len(run.get("packets", [])),
                    "notes": run.get("notes", "")})
    out.sort(key=lambda r: r["when"], reverse=True)
    return out


def load(name):
    path = os.path.join(runs_dir(), clean_name(name) + ".json")
    if not os.path.isfile(path):
        raise KeyError("no latency run called %s" % name)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def delete(name):
    path = os.path.join(runs_dir(), clean_name(name) + ".json")
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def from_run_output(problem, text):
    """A Run whose testbench printed LAT lines is stored as a latency run. Returns its name."""
    packets = parse(text)
    if not packets:
        return None
    return save("%s-%s" % (problem.id, time.strftime("%H%M%S")), packets,
                "Run my testbench, problem %s" % problem.id)
