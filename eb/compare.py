"""Yours and Ref: compares the learner's run of the reference testbench with the reference
design's run of the same testbench, on the ports of every instance of the design.

The reference run is kept under workspace/cache/, keyed by a hash of everything that went into
it, so it costs one simulation per problem and simulator.
"""
import hashlib
import json
import os
import re
import threading

from . import config

CACHE_VERSION = "1"
_cache_lock = threading.Lock()


# ---- reading Verilog ------------------------------------------------------------------------
def _strip(text):
    text = re.sub(r"/\*.*?\*/", " ", text or "", flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)


def _close(text, at):
    """Index just past the parenthesis that closes the one at text[at]."""
    depth = 0
    for i in range(at, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    return len(text)


def port_directions(design, top):
    """{port: 'input' | 'output' | 'inout'} from the ANSI header of module `top`."""
    text = _strip(design)
    m = re.search(r"\bmodule\s+%s\b" % re.escape(top), text)
    if not m:
        return {}
    at = m.end()
    rest = text[at:].lstrip()
    at = len(text) - len(rest)
    if rest.startswith("#"):
        at = _close(text, text.index("(", at))
    start = text.find("(", at)
    if start < 0:
        return {}
    body = text[start + 1:_close(text, start) - 1]
    ports, direction, depth, item = {}, None, 0, ""
    for ch in body + ",":
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            words = re.findall(r"[A-Za-z_]\w*", re.sub(r"\[[^\]]*\]", " ", item))
            if words and words[0] in ("input", "output", "inout"):
                direction = words[0]
            if words and direction and words[-1] not in ("input", "output", "inout"):
                ports[words[-1]] = direction
            item = ""
        else:
            item += ch
    return ports


def instance_names(tb, top):
    """Names of the instances of `top` anywhere in the testbench text."""
    text = _strip(tb)
    names = []
    for m in re.finditer(r"\b%s\b" % re.escape(top), text):
        rest_at = m.end()
        rest = text[rest_at:].lstrip()
        rest_at = len(text) - len(rest)
        if rest.startswith("#"):
            open_at = text.find("(", rest_at)
            if open_at < 0:
                continue
            rest_at = _close(text, open_at)
            rest = text[rest_at:].lstrip()
        n = re.match(r"([A-Za-z_]\w*)\s*\(", rest)
        if n and n.group(1) not in names:
            names.append(n.group(1))
    return names


# ---- waveforms ------------------------------------------------------------------------------
def _changes(wave, sig):
    if "ch" in sig:
        return sig["ch"]
    return wave["signals"][sig["alias"]].get("ch", [])


def instance_scopes(wave, ports, names):
    """Scopes in the waveform that are instances of the design: the last part of the name is
    one of `names` and every port of the design is a signal in it."""
    by_scope = {}
    for i, sig in enumerate(wave.get("signals", [])):
        by_scope.setdefault(sig["scope"], {})[sig["short"]] = i
    out = []
    for scope, sigs in by_scope.items():
        if scope.split(".")[-1] in names and all(p in sigs for p in ports):
            out.append(scope)
    return sorted(out, key=lambda s: (s.count("."), s))


def _norm(value, width):
    """VCD drops leading zeros of a vector; put them back so values compare."""
    if width <= 1 or len(value) >= width:
        return value[-width:] if width > 1 else value
    fill = value[0] if value[0] in "xz" else "0"
    return fill * (width - len(value)) + value


def _value_at(ch, i_ref, t):
    """Advances an index into a change list to time t; returns (index, value or None)."""
    i = i_ref
    while i + 1 < len(ch) and ch[i + 1][0] <= t:
        i += 1
    if i < len(ch) and ch[i][0] <= t:
        return i, ch[i][1]
    return i, None


def _diff_times(a, b, width, end):
    """[(time, differs)] at every change of either list up to `end`."""
    times = sorted(set([t for t, _ in a] + [t for t, _ in b]))
    out, ia, ib = [], 0, 0
    for t in times:
        if t > end:
            break
        ia, va = _value_at(a, ia, t)
        ib, vb = _value_at(b, ib, t)
        va = _norm(va, width) if va is not None else None
        vb = _norm(vb, width) if vb is not None else None
        out.append((t, va != vb))
    return out


def ref_ports(ref_wave, ports, names):
    """The part of the reference run worth keeping: the port signals of each instance."""
    keep = []
    for scope in instance_scopes(ref_wave, ports, names):
        for sig in ref_wave["signals"]:
            if sig["scope"] == scope and sig["short"] in ports:
                keep.append({"scope": scope, "short": sig["short"], "width": sig["width"],
                             "ch": _changes(ref_wave, sig)})
    return {"timescale": ref_wave.get("timescale", "1ns"), "end": ref_wave.get("end", 0),
            "signals": keep}


def merge(wave, ref, ports, names, max_rows=24):
    """Adds Inputs, Yours, Ref and Mismatch rows to the learner's waveform `wave` (changed in
    place) and returns a summary. `ref` is what ref_ports() kept of the reference run."""
    summary = {"compared": False, "mismatches": 0, "first": None, "first_scope": None,
               "inputs_differ": False, "inputs_differ_at": None, "instances": []}
    if not wave or not wave.get("signals") or not ref or not ref.get("signals"):
        return summary
    mine = {}
    for i, sig in enumerate(wave["signals"]):
        mine[(sig["scope"], sig["short"])] = i
    ref_by = {(s["scope"], s["short"]): s for s in ref["signals"]}
    scopes = [s for s in instance_scopes(wave, ports, names)
              if all((s, p) in ref_by for p in ports)]
    if not scopes:
        return summary
    end = min(wave.get("end", 0), ref.get("end", 0))
    summary["compared"] = True
    summary["instances"] = scopes
    last = [s.split(".")[-1] for s in scopes]
    same_last = len(set(last)) == 1

    def label(scope, port):
        if len(scopes) == 1:
            return port
        rel = scope.split(".")[1:] if scope.count(".") else [scope]
        if same_last and len(rel) > 1:
            rel = rel[:-1]
        return ".".join(rel + [port])

    inputs = [p for p, d in ports.items() if d != "output"]
    outputs = [p for p, d in ports.items() if d == "output"]
    in_rows, your_rows, ref_rows, state = [], [], [], {}
    first_scope_t = {}
    for scope in scopes:
        for port in inputs:
            i = mine[(scope, port)]
            sig = wave["signals"][i]
            in_rows.append({"scope": "Inputs", "short": label(scope, port), "width": sig["width"],
                            "alias": sig.get("alias", i), "_inst": scope})
            diffs = _diff_times(_changes(wave, sig), ref_by[(scope, port)]["ch"], sig["width"], end)
            bad = [t for t, d in diffs if d]
            if bad and (summary["inputs_differ_at"] is None or bad[0] < summary["inputs_differ_at"]):
                summary["inputs_differ"] = True
                summary["inputs_differ_at"] = bad[0]
        for port in outputs:
            i = mine[(scope, port)]
            sig = wave["signals"][i]
            rsig = ref_by[(scope, port)]
            your_rows.append({"scope": "Yours", "short": label(scope, port), "width": sig["width"],
                              "alias": sig.get("alias", i), "_inst": scope})
            ref_rows.append({"scope": "Ref", "short": label(scope, port), "width": rsig["width"],
                             "ch": rsig["ch"], "_inst": scope})
            diffs = _diff_times(_changes(wave, sig), rsig["ch"], sig["width"], end)
            state[(scope, port)] = diffs
            bad = [t for t, d in diffs if d]
            if bad and (scope not in first_scope_t or bad[0] < first_scope_t[scope]):
                first_scope_t[scope] = bad[0]
    # the Mismatch row: high wherever any output differs
    ch, level, count = [], None, 0
    times = sorted(set(t for lst in state.values() for t, _ in lst))
    idx = {k: -1 for k in state}
    for t in times:
        any_bad = False
        for k, lst in state.items():
            while idx[k] + 1 < len(lst) and lst[idx[k] + 1][0] <= t:
                idx[k] += 1
            if idx[k] >= 0 and lst[idx[k]][1]:
                any_bad = True
        v = "1" if any_bad else "0"
        if v != level:
            ch.append([t, v])
            if v == "1":
                count += 1
            level = v
    if ch and ch[0][0] > 0:
        ch.insert(0, [0, "0"])
    if not ch:
        ch = [[0, "0"]]
    summary["mismatches"] = count
    first = next((t for t, v in ch if v == "1"), None)
    summary["first"] = first
    if first is not None:
        summary["first_scope"] = min(first_scope_t, key=lambda s: first_scope_t[s])
    # all inputs, then all of Yours, then all of Ref, as the reference site groups them
    rows = in_rows + your_rows + ref_rows
    # show every instance when they fit, otherwise the one with the first mismatch
    show = scopes
    if len(rows) + 1 > max_rows:
        show = [summary["first_scope"] or scopes[0]]
    base = len(wave["signals"])
    chosen = []
    for row in rows:
        inst = row.pop("_inst")
        row["name"] = "%s.%s" % (row["scope"], row["short"])
        row["depth"] = 0
        wave["signals"].append(row)
        if inst in show:
            chosen.append(row["name"])
    wave["signals"].append({"name": "Mismatch", "scope": "Mismatch", "short": "Mismatch",
                            "width": 1, "depth": 0, "ch": ch, "mismatch": True})
    chosen.append("Mismatch")
    wave["default"] = chosen
    wave["start"] = first
    wave["compare_from"] = base
    summary["shown"] = show
    return summary


# ---- the cache ------------------------------------------------------------------------------
def cache_dir():
    return os.path.join(config.WORK_DIR, "cache")


def cache_key(parts):
    h = hashlib.sha256()
    h.update(CACHE_VERSION.encode())
    for part in parts:
        data = part if isinstance(part, str) else json.dumps(part, sort_keys=True)
        h.update(b"\0" + data.encode("utf-8"))
    return h.hexdigest()[:40]


def cache_load(key):
    path = os.path.join(cache_dir(), "ref_%s.json" % key)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def cache_save(key, data):
    folder = cache_dir()
    with _cache_lock:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "ref_%s.json" % key)
        tmp = path + ".%d.tmp" % threading.get_ident()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        for _ in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                import time
                time.sleep(0.05)
        try:
            os.remove(tmp)
        except OSError:
            pass
