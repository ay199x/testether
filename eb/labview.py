"""What the latency lab's page asks the server for: the scenarios and their stored runs, one run's
table and delays, one packet's journey through the modules, and quick runs started from the page.

Stored reference runs live in latency/runs/ (part of the course); runs made on this machine (quick
runs from the page, full runs from the command line) in workspace/latency/runs/.
"""
import os
import threading
import time
import uuid

from . import config, lab, latency, scenario as scn_mod, sim as simmod

CLOCK_FS = 8_000_000
NOTICE_FS = 500_000          # a module's time beyond the median's that the page names (half a ns)
MINE_DIR = os.path.join(config.WORK_DIR, "latency", "runs")
_cache = {}


def _dirs():
    return [("reference", lab.RUNS_REPO), ("mine", MINE_DIR)]


def run_path(name, where=None):
    for kind, folder in _dirs():
        if where and kind != where:
            continue
        path = os.path.join(folder, os.path.basename(name) + ".json.gz")
        if os.path.isfile(path):
            return kind, path
    raise KeyError("no stored run called %s" % name)


def load(name, where=None):
    kind, path = run_path(name, where)
    key = (path, os.path.getmtime(path))
    if key not in _cache:
        run = lab.load_run(path)
        run["_packets"] = lab.unpack(run)
        _cache.clear() if len(_cache) > 6 else None
        _cache[key] = run
    run = _cache[key]
    run["_where"] = kind
    return run


# the runs a variant can have on one core, in the order the page offers them
CHOICES = (("reference", "", "the stored full run"), ("mine", "", "your full run"),
           ("mine", "-quick", "your quick run"), ("mine", "-quick-mine", "your quick run of your designs"))


def index():
    """Every scenario with its variants, and for each core the runs there are of it: the stored
    full run of the course first, then runs made on this machine."""
    stored = {}
    for kind, folder in _dirs():
        if not os.path.isdir(folder):
            continue
        for fn in sorted(os.listdir(folder)):
            if fn.endswith(".json.gz"):
                stored.setdefault(kind, set()).add(fn[:-8])
    out = []
    for name, scn in scn_mod.load_all().items():
        variants = []
        for v in (scn.get("variants") or [{"key": None, "label": scn.get("title")}]):
            merged = scn_mod.variant(scn, v.get("key"))
            runs = {}
            for core in lab.CORES:
                rn = lab.run_name(merged, core)
                runs[core] = [{"name": rn + suffix, "where": kind, "label": label}
                              for kind, suffix, label in CHOICES if rn + suffix in stored.get(kind, ())]
            variants.append({"key": v.get("key"), "label": v.get("label", ""), "runs": runs,
                             "quick": merged.get("quick"), "full": lab.full_count(name, v.get("key"), "baseline")})
        out.append({"name": name, "title": scn.get("title", name), "about": scn.get("about", ""),
                    "why": scn.get("why", {}), "variants": variants})
    return {"scenarios": out, "delays": lab.DELAYS, "clock_ns": 8, "own": latency.list_runs()}


def own_view(name):
    """A run of your own (LAT lines: first in to first out only), in the shape of run_view."""
    run = latency.load(name)
    pk = run.get("packets", [])
    d = [int(round((p["out_ps"] - p["in_ps"]) * 1000)) for p in pk]
    sizes = sorted({p["bytes"] for p in pk})
    tables = [{"label": "all sizes", "size": None, **_ns(lab.table(d))}]
    if len(sizes) > 1:
        for s in sizes:
            tables.append({"label": "%d bytes" % s, "size": s,
                           **_ns(lab.table([x for x, p in zip(d, pk) if p["bytes"] == s]))})
    meta = {"name": run.get("name", name), "core": "own", "source": run.get("source", ""),
            "notes": run.get("notes", ""), "when": run.get("when", ""),
            "counts": {"sent": len(pk), "answered": len(pk), "lost": 0, "duplicated": 0}}
    return {"run": meta, "where": "own", "own": True, "delay": "ff", "tables": tables, "sizes": sizes,
            "values": [round(x / 1e6, 6) for x in d], "bytes": [p["bytes"] for p in pk], "has_breakdown": False}


def _delays(pk, kind):
    return [lab.delay(p, kind) for p in pk]


def run_view(name, kind="ff", where=None):
    """One run: what it is, its counts, the table for every size and for all, and the delays of
    every packet in ns (None for a lost one), in the order they were sent."""
    run = load(name, where)
    pk = run["_packets"]
    d = _delays(pk, kind)
    sizes = sorted({p["bytes"] for p in pk})
    tables = [{"label": "all sizes", "size": None, **_ns(lab.table([x for x in d if x is not None]))}]
    if len(sizes) > 1:
        for s in sizes:
            tables.append({"label": "%d bytes" % s, "size": s,
                           **_ns(lab.table([x for x, p in zip(d, pk) if x is not None and p["bytes"] == s]))})
    meta = {k: v for k, v in run.items() if not k.startswith("_") and k not in ("packets", "breakdown")}
    return {"run": meta, "where": run["_where"], "delay": kind, "tables": tables, "sizes": sizes,
            "values": [round(x / 1e6, 6) if x is not None else None for x in d],
            "bytes": [p["bytes"] for p in pk], "has_breakdown": "breakdown" in run}


def _ns(t):
    """A table in fs to one in ns, with clocks beside."""
    out = {}
    for k, v in t.items():
        if k == "n" or k.endswith("_needs") or v is None:
            out[k] = v
        else:
            out[k] = round(v / 1e6, 6)
    return out


_sweeps = {}


def sweep(core, kind="ff"):
    """The Alone sweep: for each stored Alone variant of a core, its size, least and median. Kept
    while the stored files stay the same: it reads every Alone run."""
    stamp = []
    for kind_dir, folder in _dirs():
        if os.path.isdir(folder):
            stamp += [(fn, os.path.getmtime(os.path.join(folder, fn))) for fn in sorted(os.listdir(folder))
                      if fn.startswith("alone-") and fn.endswith("-%s.json.gz" % core)]
    key = (core, kind, tuple(stamp))
    if key not in _sweeps:
        _sweeps.clear() if len(_sweeps) > 8 else None
        _sweeps[key] = _sweep(core, kind)
    return _sweeps[key]


def _sweep(core, kind):
    pts = []
    for name, scn in scn_mod.load_all().items():
        if scn.get("pattern") != "alone":
            continue
        for v in scn.get("variants") or []:
            merged = scn_mod.variant(scn, v.get("key"))
            try:
                run = load(lab.run_name(merged, core))
            except KeyError:
                continue
            d = sorted(x for x in _delays(run["_packets"], kind) if x is not None)
            if not d:
                continue
            size = run["_packets"][0]["bytes"]
            pts.append({"size": size, "least": d[0] / 1e6, "median": lab.percentile(d, 50)[0] / 1e6, "n": len(d)})
    pts.sort(key=lambda p: p["size"])
    return {"core": core, "points": pts}


# ---- one packet's journey through the modules (D5) ----------------------------------------------
CAUSE_WORDS = {
    "frame": "held it until the frame's last byte was in",
    "busy": "took it later than at best: busy with what came before",
    "crossing": "waited for the next edge of the other clock",
    "other": "waited for something else",
}
# the same parts in the words of the module where they happen
MODULE_WORDS = {
    ("udp_checksum_gen", "frame"): "stored the whole payload while it summed the checksum",
    ("rx_fifo", "frame"): "held the frame until its last byte was in",
    ("tx_fifo", "frame"): "held the frame until its last byte was in",
    ("rx_fifo", "crossing"): "waited for the next edge of the logic clock",
    ("rx_fifo", "other"): "waited in the receive FIFO",
    ("udp_checksum_gen", "other"): "waited in the checksum generator behind the datagrams ahead of it",
    ("tx_fifo", "other"): "waited in the transmit FIFO",
    ("echo_fifos", "other"): "waited in the FIFOs for the transmitter",
    ("axis_gmii_tx", "busy"): "the transmitter was still sending the frame before, or keeping the gap after it",
    ("eth_arb_mux", "busy"): "another frame was going through first",
    ("ip_arb_mux", "busy"): "another packet was going through first",
    ("tx_arb", "busy"): "the slow path's frame was going through first",
}


# words that hold only in some scenarios: there the run shows them (in Cold start every datagram
# comes from an address the core has not seen, and ip waits for arp to ask on the wire)
SCENARIO_WORDS = {
    ("cold", "ip_eth_tx", "busy"): "ip waited for arp's answer: the core asked who has the sender's address",
    ("cold", "ip_eth_tx", "other"): "ip waited for arp's answer: the core asked who has the sender's address",
}


def cause_words(module, part, detail=None, scenario=None):
    if (scenario, module, part) in SCENARIO_WORDS:
        return SCENARIO_WORDS[(scenario, module, part)]
    if part == "busy" and detail and (module, part) not in MODULE_WORDS:
        return "busy: " + detail
    words = MODULE_WORDS.get((module, part)) or CAUSE_WORDS[part]
    return words + (": " + detail if detail else "")


def _shares(run, idx):
    """[(module, total fs, {part: fs})] of packet number idx (0-based), or None."""
    bd = run.get("breakdown")
    if not bd or idx >= len(bd["rows"]) or bd["rows"][idx] is None:
        return None
    pid, row = bd["rows"][idx]
    size = run["_packets"][pid - 1]["bytes"]
    out = []
    for k, parts in enumerate(row):
        work = bd["working"].get("%d:%d" % (k, size), 0)
        d = dict(zip(bd["parts"], parts))
        d["working"] = work
        detail = (bd.get("details") or {}).get("%d:%d" % (idx, k))
        if detail:
            d["detail"] = detail if bd.get("detail_sizes") == "frame" else _frame_sizes(run, k, detail)
        out.append((bd["modules"][k], work + sum(v for kk, v in d.items() if kk in bd["parts"]), d))
    return out


def _frame_sizes(run, k, detail):
    """A detail of a run stored before the details named frame sizes: its sizes were the bytes on
    the module's input link; they become the frames' sizes on the wire."""
    import re
    links = {link["id"]: link for link in lab.stack_links(run.get("core", "baseline"))}
    ids = run["breakdown"].get("links", [])
    layer = links.get(ids[k - 1], {}).get("layer") if 0 < k <= len(ids) else None
    if layer in (None, "frame", "gmii"):
        return detail

    def fix(m):
        return re.sub(r"\d+", lambda n: str(lab.frame_bytes(int(n.group(0)), layer)), m.group(0))
    return re.sub(r"of [\d, .]+ bytes", fix, detail)


RANK = {"median": 50, "p90": 90, "p99": 99, "p99.9": 99.9, "p99.99": 99.99}
PICKS = ("median", "p90", "p99", "p99.9", "p99.99", "slowest")


def answered_of(run, kind="ff", size=None):
    """The answered packets (of `size` bytes, if given) sorted by the delay `kind`: [(delay, index)].
    Kept with the loaded run."""
    kept = run.setdefault("_sorted", {})
    key = (kind, int(size) if size else None)
    if key not in kept:
        kept[key] = sorted((lab.delay(p, kind), k) for k, p in enumerate(run["_packets"])
                           if p["fo"] is not None and (not size or p["bytes"] == int(size)))
    return kept[key]


def pick_index(answered, pick):
    """The index of the packet a pick names among `answered` (as answered_of gives it)."""
    if pick == "slowest":
        return answered[-1][1]
    target, _ = lab.percentile([d for d, _ in answered], RANK.get(pick or "median", 50))
    return next(k for d, k in answered if d == target)


def median_index(answered):
    """The median packet of a list of answered packets (the lower one of an even count)."""
    return answered[(len(answered) - 1) // 2][1]


def packet_view(name, number=None, pick=None, kind="ff", size=None):
    """The breakdown of one packet of a stored run: picked by its number, or as the median, p90,
    p99, p99.9, p99.99 or slowest packet of the delay `kind` (among the frames of `size` bytes,
    if given). Each module's time is compared with two references (compare_packet), with the
    sentence for the top of the page, the 20 slowest packets and the lines about the whole run."""
    run = load(name)
    if "breakdown" not in run:
        raise KeyError("run %s has no breakdown: it was made without the link monitor" % name)
    answered = answered_of(run, kind, size)
    if not answered:
        raise KeyError("run %s has no answered packet of %s bytes" % (name, size))
    idx = int(number) - 1 if number is not None else pick_index(answered, pick)
    if not 0 <= idx < len(run["_packets"]):
        raise KeyError("run %s has no packet %d" % (name, idx + 1))
    out = compare_packet(run, idx, kind)
    pk = run["_packets"]
    out["run"] = name
    out["slowest"] = [{"number": k + 1, "ns": d / 1e6, "bytes": pk[k]["bytes"]} for d, k in answered[-20:][::-1]]
    out["tail"] = tail_line(run, kind)
    out["tail_alone"] = alone_line(run, kind, size)
    return out


# ---- one packet against two references (M8) ----------------------------------------------------
# A module's time is compared with the same module's time for a reference packet of the same size:
# the median packet of this run (why was this packet slower than usual?) or the median packet of
# the stored Alone run of that size on the same core (where does this traffic cost time at all?).
# The difference is cut into named parts that add up to it exactly, in femtoseconds and as shown.
SHOW_FS = 100_000            # one shown step: 0.1 ns
QUEUE_WORDS = {"rx_fifo": "waiting in the receive FIFO", "tx_fifo": "waiting in the transmit FIFO",
               "udp_checksum_gen": "waiting in the checksum generator",
               "echo_fifos": "waiting in the FIFOs for the transmitter"}
TAKER = {"udp_checksum_gen": "the checksum generator", "rx_fifo": "the receive FIFO", "tx_fifo": "the transmit FIFO"}
BUSY_WORDS = {"eth_arb_mux": "another frame was going through first",
              "ip_arb_mux": "another packet was going through first",
              "tx_arb": "the slow path's frame was going through first"}
REF_NAME = {"median": "the median packet", "alone": "the packet sent alone"}


def shown(fs):
    """fs in shown steps of 0.1 ns, rounded half away from zero."""
    q, r = divmod(abs(int(fs)), SHOW_FS)
    q += 1 if 2 * r >= SHOW_FS else 0
    return q if fs >= 0 else -q


def show_text(steps, sign=False):
    text = "%d.%d" % divmod(abs(steps), 10)
    return ("+" if steps >= 0 else "-") + text if sign else ("-" + text if steps < 0 else text)


def ns_text(fs):
    return show_text(shown(fs))


def split_shown(target, values):
    """The values (fs) in shown steps, rounded so that they add up to `target` steps: each is
    rounded down, and the steps still missing go to those with the largest rest (or come off
    those with the smallest, when the rounding of the two ends overshoots)."""
    from fractions import Fraction
    import math
    exact = [Fraction(int(v), SHOW_FS) for v in values]
    steps = [math.floor(x) for x in exact]
    rest = target - sum(steps)
    if not values:
        return steps
    order = sorted(range(len(values)), key=lambda i: exact[i] - steps[i], reverse=True)
    k = 0
    while rest > 0:
        steps[order[k % len(order)]] += 1
        rest -= 1
        k += 1
    k = 0
    while rest < 0:
        steps[order[-1 - (k % len(order))]] -= 1
        rest += 1
        k += 1
    return steps


def _ppm(v):
    return "0 ppm" if not v else "%+g ppm" % v


def _detail_of(parts, part):
    """The stored words about what a packet waited behind belong to its "other" part when that is
    over a clock, else to its "busy" part when that is (lab._details)."""
    if not parts.get("detail"):
        return None
    owner = "other" if parts.get("other", 0) > CLOCK_FS else ("busy" if parts.get("busy", 0) > CLOCK_FS else None)
    return parts["detail"] if owner == part else None


def _frame_size(detail):
    import re
    m = re.search(r"of (\d+) bytes", detail or "")
    return int(m.group(1)) if m else None


def part_words(mod, key, v, this, ref, against, info):
    """The words for one part of a module's difference from its reference, written to follow its
    signed amount ("+7904.0 ns waiting in the checksum generator behind ..."). None: no words."""
    who = REF_NAME[against]
    scenario = info.get("scenario")
    clock_moved = info.get("ppm") is not None and info.get("ref_ppm") is not None and info["ppm"] != info["ref_ppm"]
    if key == "other":
        q = QUEUE_WORDS.get(mod, "waiting in " + mod)
        mine, theirs = _detail_of(this, "other"), _detail_of(ref, "other")
        if v > 0:
            text = q + " " + (mine or "behind what came before it")
            if ref.get("other", 0) > 0:
                text += " (%s waited there too%s)" % (who, ", " + theirs if theirs else "")
            return text
        return "%s: %s waited there %s, this one %s" % (
            q, who, theirs or "behind what came before it",
            (mine or "less") if this.get("other", 0) > 0 else "did not wait there")
    if key == "busy":
        if (scenario, mod, "busy") in SCENARIO_WORDS:
            return SCENARIO_WORDS[(scenario, mod, "busy")]
        mine, theirs = _detail_of(this, "busy"), _detail_of(ref, "busy")
        if mod == "axis_gmii_tx":
            size = _frame_size(mine if v > 0 else theirs)
            wire = ("while the transmitter finished sending the frame before it%s and kept the 12-byte gap the "
                    "standard demands after every frame: a wait for the wire, not for our logic"
                    % (" (%d bytes)" % size if size else ""))
            if v > 0:
                return wire
            return "%s (%s came while the transmitter was still busy, this one %s)" % (
                wire, who, "when it was free" if this.get("busy", 0) == 0 else "later in that wait")
        taker = TAKER.get(mod, mod)
        if v > 0:
            return "before %s could take it: %s" % (taker, BUSY_WORDS.get(mod) or mine or "busy with what came before")
        return "before %s could take it: %s waited while %s, this one %s" % (
            taker, who, theirs or BUSY_WORDS.get(mod) or "it was busy with what came before",
            ("while " + mine) if mine else ("waited less" if this.get("busy", 0) else "did not wait"))
    if key == "edge":
        return "for the next edge of the logic clock"
    if key == "frame":
        if clock_moved:
            return "while the frame came in: the sender's clock runs at %s here and at %s in the Alone run" % (
                _ppm(info["ppm"]), _ppm(info["ref_ppm"]))
        return "while the frame came in: its bytes came in %s than %s's" % ("slower" if v > 0 else "faster", who)
    if key == "working":
        if scenario == "cold" and mod == "ip_eth_tx":
            return ("for arp's answer: every datagram of Cold start comes from an address the core has not seen, "
                    "and the core asks who has it before ip can send the reply")
        if clock_moved and abs(v) < 1_000_000:
            return ("the sender's clock runs at %s here and at %s in the Alone run, and this module counts its clocks"
                    % (_ppm(info["ppm"]), _ppm(info["ref_ppm"])))
        if v > 0:
            return ("even the quickest %d-byte packet of this run took that much longer here than %s"
                    % (info.get("size", 0), who))
        return "the quickest %d-byte packet of this run took that much less here than %s" % (info.get("size", 0), who)
    return None


def module_parts(mod, this, ref, against, info):
    """[(part, fs, words)] whose fs add up exactly to this module's time minus the reference's.

    In a module that crosses from the receive clock to the board's, a wait's first nanoseconds (up
    to one clock) are cut off as "crossing", and the least time of a run ("working") moves with the
    phase the run's frames meet the board's clock at. Against another run, or where a packet also
    waited behind frames, those two are not a clock edge of their own: they go with the wait in
    the FIFO ("other") when either packet waited there, and otherwise are the edge alone."""
    d = {k: this.get(k, 0) - ref.get(k, 0) for k in ("working", "frame", "busy", "crossing", "other")}
    if mod in lab.CROSSING:
        edge = d.pop("crossing") + d.pop("working")
        if this.get("other", 0) > 0 or ref.get("other", 0) > 0:
            d["other"] += edge
        else:
            d["edge"] = edge
    elif d.get("crossing"):
        d["edge"] = d.pop("crossing")
    out = []
    for key in ("other", "busy", "edge", "frame", "working"):
        v = d.get(key, 0)
        if v:
            out.append((key, v, part_words(mod, key, v, this, ref, against, info)))
    return out


def compare_rows(shares, ref_shares, against, info):
    """One row per module: this packet's time, the reference's, the difference and its parts. Rows
    are matched by module name (the n-th row of a name to the n-th of the same name), so a run
    whose modules differ from the reference's leaves those rows without a comparison (None)."""
    pool = {}
    for mod, fs, parts in ref_shares or []:
        pool.setdefault(mod, []).append((fs, parts))
    seen = {}
    rows = []
    for mod, fs, parts in shares:
        n = seen.get(mod, 0)
        seen[mod] = n + 1
        if n >= len(pool.get(mod, [])):
            rows.append(None)
            continue
        rfs, rparts = pool[mod][n]
        extra = fs - rfs
        parts_list = module_parts(mod, parts, rparts, against, info)
        target = shown(fs) - shown(rfs)
        steps = split_shown(target, [v for _, v, _ in parts_list])
        named = [{"part": k, "fs": v, "ns": show_text(s, sign=True), "steps": s, "words": w}
                 for (k, v, w), s in zip(parts_list, steps)]
        rows.append({"ref_fs": rfs, "ref_ns": ns_text(rfs), "extra_fs": extra, "extra_ns": extra / 1e6,
                     "diff": show_text(target, sign=True), "diff_steps": target, "parts": named,
                     "cause": cause_text(extra, target, named, against)})
    return rows


def cause_text(extra, target, named, against):
    """A row's words: about as long as the reference, or by how much longer or shorter, with every
    part of the difference that shows, largest first, each with its signed amount."""
    listed = sorted((p for p in named if p["steps"]), key=lambda p: -abs(p["steps"]))
    parts = "; ".join("%s ns %s" % (p["ns"], p["words"] or "(no words for the part %s)" % p["part"]) for p in listed)
    if abs(extra) <= NOTICE_FS:
        head = "about as long as the median packet" if against == "median" else "about as long as when sent alone"
        return head + (": " + parts if parts else "")
    return "%s ns %s: %s" % (show_text(abs(target)), "more" if extra > 0 else "less", parts)


_alone_refs = {}


def alone_reference(core, size, kind="ff"):
    """The median packet of the stored Alone run of `size` bytes on `core`, as (run name, index,
    shares, run), or None when there is no such run."""
    name = "alone-%d-%s" % (int(size), core)
    try:
        kind_dir, path = run_path(name, "reference")
    except KeyError:
        return None
    key = (path, os.path.getmtime(path), kind)
    if key not in _alone_refs:
        run = load(name, "reference")
        answered = answered_of(run, kind, size)
        if not answered or "breakdown" not in run:
            _alone_refs[key] = None
        else:
            idx = median_index(answered)
            _alone_refs[key] = (name, idx, _shares(run, idx), run)
    return _alone_refs[key]


def compare_packet(run, idx, kind="ff"):
    """One packet of a run, module by module, against the median packet of its size in the run and
    against the median packet of the stored Alone run of its size on the same core."""
    pk = run["_packets"]
    p = pk[idx]
    if p["fo"] is None:
        raise KeyError("packet %d was lost: it has no journey to show" % (idx + 1))
    shares = _shares(run, idx)
    if shares is None:
        raise KeyError("packet %d took a route of its own; it has no breakdown" % (idx + 1))
    size = p["bytes"]
    same = answered_of(run, kind, size)
    mid_idx = median_index(same)
    median = _shares(run, mid_idx) or shares
    core = run.get("core", "baseline")
    ppm = (run.get("clock") or {}).get("rx_ppm")
    info = {"scenario": run.get("scenario"), "size": size, "ppm": ppm, "ref_ppm": ppm}
    vs_median = compare_rows(shares, median, "median", info)
    alone = alone_reference(core, size, kind)
    vs_alone = None
    alone_info = None
    no_alone = "There is no stored Alone run of %d bytes on this core." % size
    if alone is not None:
        no_alone = ("The stored Alone run of %d bytes has other modules than this run, so the two cannot be "
                    "compared module by module." % size)
        a_name, a_idx, a_shares, a_run = alone
        info_a = dict(info, ref_ppm=(a_run.get("clock") or {}).get("rx_ppm"))
        vs_alone = compare_rows(shares, a_shares, "alone", info_a)
        if all(r is None for r in vs_alone):
            vs_alone = None
        else:
            a_ff = lab.delay(a_run["_packets"][a_idx], "ff")
            alone_info = {"run": a_name, "number": a_idx + 1, "delay_ns": a_ff / 1e6, "delay_fs": a_ff,
                          "delay_text": ns_text(a_ff)}
    rows = []
    for k, (mod, fs, parts) in enumerate(shares):
        vs = {"median": vs_median[k], "alone": vs_alone[k] if vs_alone else None}
        row = {"module": mod, "ns": fs / 1e6, "ns_fs": fs, "ns_text": ns_text(fs), "clocks": fs / CLOCK_FS,
               "median_ns": median[k][1] / 1e6 if k < len(median) else None,
               "median_text": vs["median"]["ref_ns"] if vs["median"] else "",
               "alone_ns": vs["alone"]["ref_fs"] / 1e6 if vs["alone"] else None,
               "alone_text": vs["alone"]["ref_ns"] if vs["alone"] else "",
               "parts": {kk: v / 1e6 for kk, v in parts.items() if kk != "detail"}, "vs": vs}
        default = vs["alone"] if vs_alone else vs["median"]
        row["extra_ns"] = default["extra_ns"] if default else 0.0
        row["cause"] = default["cause"] if default else ""
        rows.append(row)
    ff = lab.delay(p, "ff")
    mid_ff = lab.delay(pk[mid_idx], "ff")
    took = "took %s ns" % ns_text(ff) if kind == "ff" else \
        "took %s ns first in to first out, the time the modules share (%s: %s ns)" % (
            ns_text(ff), lab.DELAYS[kind], ns_text(lab.delay(p, kind)))

    def against_words(delta, what):
        if abs(delta) < 50_000:
            return "the same as %s" % what
        return "%s ns %s than %s" % (ns_text(abs(delta)), "more" if delta > 0 else "less", what)
    first = against_words(ff - mid_ff, "the median %d-byte packet of this run" % size)
    if alone_info:
        second = against_words(ff - alone_info["delay_fs"], "a %d-byte packet sent alone" % size)
        sentence = "This packet %s: %s, and %s." % (took, first, second)
    else:
        sentence = "This packet %s: %s. %s" % (took, first, no_alone)
    leads = {"median": lead_line(rows, "median", "the median %d-byte packet of this run (packet %d)" % (size, mid_idx + 1)),
             "alone": lead_line(rows, "alone", "a %d-byte packet sent alone (packet %d of %s)" % (
                 size, alone_info["number"], alone_info["run"])) if alone_info else ""}
    return {"number": idx + 1, "bytes": size, "delay_ns": ff / 1e6, "delay_fs": ff, "delay_text": ns_text(ff),
            "times": {"fi": p["fi"], "li": p["li"], "fo": p["fo"], "lo": p["lo"]},
            "median_number": mid_idx + 1, "alone": alone_info,
            "against": "alone" if alone_info else "median",
            "no_alone": None if alone_info else no_alone,
            "rows": rows, "sentence": sentence, "leads": leads}


def lead_line(rows, against, what):
    """The sentence after the first one: where, against this reference, the packet lost (or gained)
    the most, the largest three by size, each with its amount."""
    items = [(r["module"], r["vs"][against]) for r in rows if r["vs"].get(against)]
    big = sorted((x for x in items if abs(x[1]["extra_fs"]) > NOTICE_FS), key=lambda x: -abs(x[1]["extra_fs"]))[:3]
    if not big:
        return "Against %s, no module took longer or shorter by more than half a nanosecond." % what
    return "Against %s, the largest differences: %s." % (
        what, ", ".join("%s %s ns" % (m, v["diff"]) for m, v in big))


def alone_line(run, kind="ff", size=None):
    """The second line about the whole run: against the same sizes sent alone, how much the median
    packet of each size loses, and the three modules where it loses most, each with its cause.
    Kept with the loaded run (a new version of the file is a new run)."""
    lines = run.setdefault("_lines", {})
    key = ("alone", kind, int(size) if size else None)
    if key in lines:
        return lines[key]
    sizes = sorted({p["bytes"] for p in run["_packets"] if p["fo"] is not None and (not size or p["bytes"] == int(size))})
    parts = []
    missing = []
    for s in sizes:
        answered = answered_of(run, kind, s)
        if not answered:
            continue
        view = compare_packet(run, median_index(answered), kind)
        if not view["alone"]:
            missing.append(view["no_alone"])
            continue
        loss = view["delay_fs"] - view["alone"]["delay_fs"]
        items = [(r["module"], r["vs"]["alone"]) for r in view["rows"] if r["vs"].get("alone")]
        top = sorted((x for x in items if x[1]["extra_fs"] > NOTICE_FS), key=lambda x: -x[1]["extra_fs"])[:3]
        where = ", ".join("%s (%s ns: %s)" % (m, show_text(v["diff_steps"]), _first_part(v)) for m, v in top)
        if shown(loss) == 0:
            parts.append("takes the same time at %d bytes" % s)
        elif loss < 0:
            parts.append("takes %s ns less at %d bytes" % (ns_text(-loss), s))
        else:
            parts.append("loses %s ns at %d bytes%s" % (ns_text(loss), s, ", most in " + where if where else ""))
    text = ""
    if parts:
        text = "Against the same size sent alone, the median packet " + "; ".join(parts) + "."
    if missing:
        # why there is no comparison for those sizes: no stored Alone run, or one with other modules
        text += (" " if text else "") + " ".join(sorted(set(missing), key=missing.index))
    lines[key] = text
    return text


def _first_part(v):
    listed = sorted((p for p in v["parts"] if p["steps"]), key=lambda p: -abs(p["steps"]))
    return listed[0]["words"] if listed and listed[0]["words"] else "its parts"


def _cause(module, parts, mparts, extra, scenario=None):
    """The words for a module's time beyond the median packet's: the part that grew the most (M7;
    kept so that the check of the parts can show that it would fail with these words)."""
    if extra <= NOTICE_FS:
        return "about as long as the median packet"
    v, k = max((parts.get(x, 0) - mparts.get(x, 0), x) for x in ("frame", "busy", "crossing", "other"))
    return "%s (%.1f ns more)" % (cause_words(module, k, parts.get("detail"), scenario), v / 1e6)


def tail_line(run, kind="ff"):
    """For the run as a whole, one line: of the packets above the p99 of their own frame size,
    how many lost their time in which module, and to which cause. (Across sizes, the packets
    above p99 would only be the largest frames at their usual time.) Kept with the loaded run."""
    lines = run.setdefault("_lines", {})
    if ("tail", kind) not in lines:
        lines[("tail", kind)] = _tail_line(run, kind)
    return lines[("tail", kind)]


def _tail_line(run, kind):
    pk = run["_packets"]
    by_size = {}
    for p in pk:
        if p["fo"] is not None:
            by_size.setdefault(p["bytes"], []).append(lab.delay(p, kind))
    p99s = {}
    for size, vals in by_size.items():
        if len(vals) >= lab.needed(99):
            p99s[size] = lab.percentile(sorted(vals), 99)[0]
    if not p99s:
        return "Too few packets of any one size for a p99 (it needs %d)." % lab.needed(99)
    counts = {}
    medians = {}
    over = 0
    scenario = run.get("scenario")
    for k, p in enumerate(pk):
        if p["fo"] is None or p["bytes"] not in p99s or lab.delay(p, kind) <= p99s[p["bytes"]]:
            continue
        over += 1
        shares = _shares(run, k)
        if shares is None:
            continue
        if p["bytes"] not in medians:
            medians[p["bytes"]] = _shares(run, median_index(answered_of(run, kind, p["bytes"])))
        # the module where it lost the most against the median packet, and there the part that
        # grew the most, cut as the rows of the page cut it (module_parts)
        worst = max(((fs - m[1], mod, parts, m[2]) for (mod, fs, parts), m in zip(shares, medians[p["bytes"]])),
                    key=lambda t: t[0])
        cut = module_parts(worst[1], worst[2], worst[3], "median", {"scenario": scenario, "size": p["bytes"]})
        grew = max(cut, key=lambda c: c[1]) if cut else None
        key = (worst[1], grew[0] if grew and grew[1] > 0 else "none")
        counts[key] = counts.get(key, 0) + 1
    sizes = ", ".join("%.1f ns at %d bytes" % (v / 1e6, s) for s, v in sorted(p99s.items()))
    if not over:
        return "No packet took longer than the p99 of its size (%s): this run has no tail." % sizes
    parts = ["%d in %s (%s)" % (n, mod, kind_words(mod, c, scenario)) for (mod, c), n in
             sorted(counts.items(), key=lambda kv: -kv[1])[:4]]
    return "Of the %d packets above the p99 of their size (%s), %s." % (over, sizes, ", ".join(parts) or "none had a breakdown")


def kind_words(mod, key, scenario=None):
    """Words for one kind of part in one module, without a packet's own details (the line about the
    whole run counts packets by module and kind)."""
    if key == "other":
        return QUEUE_WORDS.get(mod, "waiting in " + mod) + " behind the frames ahead of it"
    if key == "busy":
        if (scenario, mod, "busy") in SCENARIO_WORDS:
            return SCENARIO_WORDS[(scenario, mod, "busy")]
        if mod == "axis_gmii_tx":
            return "while the transmitter finished the frame before it and kept the gap the standard demands after it"
        return "before %s could take it: %s" % (TAKER.get(mod, mod), BUSY_WORDS.get(mod, "busy with what came before"))
    if key == "edge":
        return "for the next edge of the logic clock"
    if key == "frame":
        return "while the frame came in"
    if key == "working":
        return "its least time in this run"
    return "no part grew"


# ---- quick runs from the page --------------------------------------------------------------------
_jobs = {}
_lock = threading.Lock()


def start_quick(ctx, name, variant, core, refs_only):
    job = uuid.uuid4().hex[:12]
    cancel = simmod.Cancel()
    with _lock:
        _jobs[job] = {"state": "running", "started": time.time(), "message": "", "name": None, "cancel": cancel}

    def progress(chunk):
        # PROG <frames sent> <frames in all>, every twentieth of the run
        for line in chunk.decode("utf-8", "replace").splitlines():
            f = line.split()
            if len(f) == 3 and f[0] == "PROG" and f[1].isdigit() and f[2].isdigit():
                with _lock:
                    _jobs[job].update(done=int(f[1]), total=int(f[2]))
    cancel.on_output = progress
    scn = scn_mod.variant(scn_mod.load_all().get(name, {"name": name}), variant) if name in scn_mod.load_all() else {}
    n = int(scn.get("quick") or 1000)

    def work():
        try:
            run, msg = lab.run_scenario(ctx, name, variant, core, full=False, refs_only=refs_only, cancel=cancel,
                                        prog_every=max(20, n // 20))
            if run is not None:
                run["name"] = run["name"] + "-quick" + ("-mine" if not refs_only and run.get("design") == "yours" else "")
                lab.save_run(os.path.join(MINE_DIR, run["name"] + ".json.gz"), run)
            state = "stopped" if cancel.is_set() else ("done" if run is not None else "failed")
            with _lock:
                _jobs[job].update(state=state, message=msg, name=run["name"] if run else None)
        except Exception as exc:
            with _lock:
                _jobs[job].update(state="failed", message="%s: %s" % (type(exc).__name__, exc))

    threading.Thread(target=work, daemon=True).start()
    return job


def quick_status(job):
    with _lock:
        st = dict(_jobs.get(job) or {"state": "unknown"})
    st.pop("cancel", None)
    if st.get("started"):
        st["elapsed"] = round(time.time() - st["started"], 1)
    return st


def stop_quick(job):
    with _lock:
        st = _jobs.get(job)
    if st:
        st["cancel"].set()
    return {"job": job, "stopping": bool(st)}
