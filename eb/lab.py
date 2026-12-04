"""Runs of the latency lab: a scenario (eb/scenario.py) played into a core at its pins by the
lab's testbench (eb/labtb.py), and what came of it, packet by packet.

A packet is a timed echo datagram: its four times at the pins in femtoseconds (first byte in,
last byte in, first byte out, last byte out), its size with the FCS, and whether its reply came
back once (answered), never (lost) or more than once (duplicated; the first copy counts). The
three delays:
    first in to first out    t_fo - t_fi   (the usual figure for a cut-through core)
    last in to first out     t_fo - t_li   (RFC 1242 for a store-and-forward device; negative when
                                            the reply starts before the request has ended)
    last in to last out      t_lo - t_li
"""
import json
import os
import re
import time

from . import config, grade, labtb, problems as probmod, scenario as scn_mod, sim as simmod, store

CORES = {"baseline": ("02-fpga-core", "fpga_core"), "fast": ("07-fast-echo", "fast_udp_echo")}
DEVICE_DIR = os.path.join(config.ROOT, "tests", "latency")
DEVICES = {"kdelay": ("kdelay_core", "phy_rx_clk"), "kdelay_cdc": ("kdelay_cdc_core", "clk")}
DELAYS = {"ff": "first in to first out", "lf": "last in to first out", "ll": "last in to last out"}


def core_files(core, refs_only=True, by_id=None):
    """(files, label) for a core of the course: its design and every design it uses."""
    pid, module = CORES[core]
    if by_id is None:
        _, by_id = probmod.load_all()
    prob = by_id[pid]
    mine = None if refs_only else store.load_accepted(prob)
    design = mine if mine is not None else prob.part("solution design")
    return grade.used_files(prob, refs_only) + [("design.v", design)], ("yours" if mine is not None else "reference")


def device_files(device):
    module, _ = DEVICES[device]
    with open(os.path.join(DEVICE_DIR, module + ".v"), encoding="utf-8") as f:
        return [(module + ".v", f.read())]


def simulate_lab(ctx, sch, clock, core="baseline", device=None, k=16, links=(), refs_only=True,
                 sim_req=None, dump_pins=None, fault=None, cancel=None, long_run=True, out_path=None,
                 by_id=None, on_output=None, dump_signals=(), dump_from=None, prog_every=1000):
    """Runs a Schedule. Returns (result of the run, path of lab_out.txt or None). With
    dump_signals (paths under the design), the result carries their waveform from frame
    dump_from on, as result["wave"]."""
    sim, err = simmod.choose(sim_req, "any", ctx.tools, ctx.cfg)
    if err:
        return {"error": err, "sim": None}, None
    if device:
        # a device of known delay only delays frames: it answers no ARP request, so nothing waits
        # for its reply
        sch2 = scn_mod.Schedule()
        sch2.templates = sch.templates
        sch2.frames = [(t, g, i, f & ~scn_mod.F_ARPREQ, a) for t, g, i, f, a in sch.frames]
        sch = sch2
        files = device_files(device)
        module, dclk = DEVICES[device]
        tb, data = labtb.testbench(sch, clock, dut="device", device=(module, k, dclk), links=links,
                                   dump_pins=bool(dump_pins), fault=fault)
    else:
        files, _ = core_files(core, refs_only, by_id)
        tb, data = labtb.testbench(sch, clock, dut=core, links=links, dump_pins=bool(dump_pins), fault=fault,
                                   dump_signals=dump_signals, dump_from=dump_from, prog_every=prog_every)
    out_path = out_path or os.path.join(config.WORK_DIR, "latency", "work", "lab_out_%d.txt" % os.getpid())
    keep = {"lab_out.txt": out_path}
    if dump_pins:
        keep["dump.vcd"] = dump_pins
    # the time limit: the frames on the wire, the waits, and room to spare
    wire_ns = sum(sch.templates[t]["size"] + 8 + g for t, g, _, _, _ in sch.frames) * 8
    alone = sum(1 for f in sch.frames if f[3] & scn_mod.F_ALONE)
    limit_ns = int(wire_ns * 3 + alone * 60_000 + 2_000_000)
    res = simmod.simulate(files + [("tb.v", tb)], "tb", False, sim, ctx.tools, ctx.cfg, wave=bool(dump_signals),
                          time_limit_ns=limit_ns, data=data, wall_limit_s=12 * 3600, cancel=cancel,
                          keep=keep, long_run=long_run and not dump_signals)
    res["sim_label"] = simmod.label(sim, ctx.tools)
    return res, (out_path if "lab_out.txt" in res.get("kept", {}) else None)


def unbound_links(log, tb_text, links):
    """The links whose signals the design does not have: those of the monitor's blocks in tb.v
    that the compiler's errors point at (a learner's core with other instance or wire names)."""
    starts = []
    for n, line in enumerate(tb_text.split("\n"), 1):
        m = re.match(r"// link (\d+): ", line)
        if m:
            starts.append((n, int(m.group(1))))
    if not starts:
        return []
    bad = set()
    for m in re.finditer(r"tb\.v[:\]\s]*?(\d+)|tb\.v:(\d+)", log or ""):
        line = int(m.group(1) or m.group(2))
        owner = [i for n, i in starts if n <= line]
        if owner and line < starts[-1][0] + 60:
            bad.add(owner[-1])
    return sorted(bad)


# ---- reading lab_out.txt --------------------------------------------------------------------
def read_out(path):
    """{sent, replies, others, headers, payloads, end} from a lab_out.txt."""
    sent, replies, others, end = [], [], [], None
    headers, payloads = {}, {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            tag = p[0]
            if tag == "S":
                sent.append((int(p[1]), int(p[2]), int(p[3]), int(p[4]), int(p[5]), int(p[6])))
            elif tag == "R":
                replies.append((int(p[1]), int(p[2]), int(p[3]), int(p[4])))
            elif tag == "O":
                others.append((p[1], int(p[2]), int(p[3]), int(p[4]), int(p[5])))
            elif tag == "H":
                headers.setdefault(int(p[1]), []).append((int(p[2]), int(p[3])))
            elif tag == "P":
                payloads.setdefault(int(p[1]), []).append(tuple(int(x) for x in p[2:]))
            elif tag == "END":
                end = tuple(int(x) for x in p[1:])
    return {"sent": sent, "replies": replies, "others": others, "headers": headers,
            "payloads": payloads, "end": end}


def packets(out):
    """The timed echo datagrams of a run: [{id, bytes, fi, li, fo, lo, status, copies}] in the
    order they were sent; fo and lo are None for a lost one."""
    got = {}
    for rid, nbytes, fo, lo in out["replies"]:
        got.setdefault(rid, []).append((nbytes, fo, lo))
    pk = []
    for n, flags, fid, nbytes, fi, li in out["sent"]:
        if not flags & scn_mod.F_TIMED:
            continue
        copies = got.get(fid, [])
        first = copies[0] if copies else None
        pk.append({"id": fid, "bytes": nbytes, "fi": fi, "li": li,
                   "fo": first[1] if first else None, "lo": first[2] if first else None,
                   "status": "lost" if not copies else "answered" if len(copies) == 1 else "duplicated",
                   "copies": len(copies), "out_bytes": first[0] if first else None})
    return pk


def delay(p, kind):
    if p["fo"] is None:
        return None
    return {"ff": p["fo"] - p["fi"], "lf": p["fo"] - p["li"], "ll": p["lo"] - p["li"]}[kind]


def lat_lines(pk):
    """One text line per packet, every time in femtoseconds: what two runs must agree on."""
    return ["LAT %d %d %d %d %s %s %s" % (p["id"], p["bytes"], p["fi"], p["li"],
                                           p["fo"] if p["fo"] is not None else "-",
                                           p["lo"] if p["lo"] is not None else "-", p["status"])
            for p in pk]


def counts(out, pk):
    sent = len(pk)
    return {"sent": sent, "answered": sum(1 for p in pk if p["status"] != "lost"),
            "lost": sum(1 for p in pk if p["status"] == "lost"),
            "duplicated": sum(1 for p in pk if p["status"] == "duplicated"),
            "frames_sent": len(out["sent"]),
            "others_out": {k: sum(1 for o in out["others"] if o[0] == k) for k in sorted({o[0] for o in out["others"]})}}


# ---- where the time goes: the links between the modules (D5) ---------------------------------
def link_records(out, links):
    """{link index: [record]} in the order the frames passed. A record: id (-1 when the frame is
    not a timed echo), offer (first cycle valid was high, the header's included), first (first beat
    taken, the header's included), last, stalls, beats. A link that carries a header beside its
    payload has its k-th header paired with its k-th payload frame; problems are returned in words."""
    recs, problems = {}, []
    for i, link in enumerate(links):
        pays = out["payloads"].get(i, [])
        hdrs = out["headers"].get(i, [])
        has_hdr = bool(link.get("hdr_valid") or link.get("hdr_valid_n"))
        if has_hdr and len(hdrs) < len(pays):
            problems.append("link %s: %d payloads but only %d headers" % (link["id"], len(pays), len(hdrs)))
        rows = []
        for k, (fid, tv, tf, tl, stalls, beats) in enumerate(pays):
            offer, first = tv, tf
            if has_hdr and k < len(hdrs):
                # a packet is on offer when its header is: the next module takes the header
                # first, and a payload that shows up early (out of a FIFO) waits for it
                offer, first = hdrs[k][0], min(first, hdrs[k][1])
            rows.append({"id": fid, "offer": offer, "first": first, "last": tl, "stalls": stalls, "beats": beats})
        recs[i] = rows
    return recs, problems


def paths(pk, recs, links):
    """For every answered packet, the links it passed in the order it passed them:
    {id: [(link index, record)]}."""
    by = {}
    for i, rows in recs.items():
        for r in rows:
            if r["id"] >= 0:
                by.setdefault(r["id"], []).append((i, r))
    for fid in by:
        by[fid].sort(key=lambda item: (item[1]["first"], item[0]))
    return by


def attribute(p, route, links):
    """The packet's pin-to-pin time cut at the links it passed: [(module, link in, link out, fs)].
    A module's share runs from the instant its input offered the packet to the instant its own
    output offered it, so a wait for the next module to take a byte belongs to that next module.
    The first share starts at the first byte in, the last ends at the first byte out."""
    shares = []
    t = p["fi"]
    prev = None
    for i, r in route:
        mod = links[i]["from"]
        if prev is not None and links[prev]["to"] != mod:
            # the link between them was not watched: the time of both is in this share
            mod = links[prev]["to"] + " + " + mod
        shares.append((mod, prev, i, r["offer"] - t))
        t = r["offer"]
        prev = i
    last_mod = links[route[-1][0]]["to"] if route else "core"
    shares.append((last_mod, prev, None, p["fo"] - t))
    return shares


# ---- statistics (D4) --------------------------------------------------------------------------
from fractions import Fraction as _F  # noqa: E402
import math as _math  # noqa: E402

PERCENTILES = (50, 90, 99, 99.9, 99.99)


def needed(p):
    """The fewest samples for which at least 10 lie beyond the p-th percentile."""
    n = 10
    while n - _math.ceil(_F(str(p)) * n / 100) < 10:
        n += 1
    return n


def percentile(sorted_values, p):
    """Nearest rank: the smallest value with at least p percent of the values at or below it, and
    the number of values beyond it."""
    n = len(sorted_values)
    rank = max(1, int(_math.ceil(_F(str(p)) * n / 100)))
    return sorted_values[min(rank, n) - 1], n - min(rank, n)


def table(values):
    """The lab's table for a list of delays in fs: count, least, mean, standard deviation, the
    percentiles, greatest and spread. A percentile with fewer than 10 samples beyond it is not
    given: its entry says how many samples it needs."""
    v = sorted(values)
    n = len(v)
    out = {"n": n}
    if not n:
        return out
    mean = sum(v) / float(n)
    out.update(least=v[0], greatest=v[-1], spread=v[-1] - v[0], mean=mean,
               std=_math.sqrt(sum((x - mean) ** 2 for x in v) / n))
    for p in PERCENTILES:
        value, beyond = percentile(v, p)
        out["p%s" % p] = value if beyond >= 10 else None
        out["p%s_needs" % p] = needed(p) if beyond < 10 else None
    return out


# ---- causes: why a module took the time it took (D5) ----------------------------------------
# A module's share runs from the instant its input offered the packet to the instant its output
# offered it. It is cut into:
#   working   the fixed time the module takes for a packet of this size: its least time over the
#             run, store-and-forward wait left out (this includes taking the packet: a transmitter
#             sending its preamble takes the first byte seven clocks after it is offered)
#   frame     it held the packet until the frame's last byte was in (store and forward)
#   busy      it took the packet later than it does at best: busy with what came before
#   crossing  up to one clock more, in a module that crosses from one clock to another
#   other     the rest: waiting for something else (a FIFO with frames ahead, an ARP answer)
CROSSING = {"rx_fifo"}
PARTS = ("frame", "busy", "crossing", "other")


def breakdown(out, pk, links):
    """{"rows": per answered packet {id, bytes, ff, shares: [[module, fs, parts]]},
        "route": the most common route, "problems": [...]}; parts is a dict of the cut."""
    recs, problems = link_records(out, links)
    by = paths(pk, recs, links)
    rows = []
    routes = {}
    for p in pk:
        if p["status"] == "lost":
            continue
        route = by.get(p["id"], [])
        if not route:
            problems.append("packet %d crossed no watched link" % p["id"])
            continue
        key = tuple(i for i, _ in route)
        routes[key] = routes.get(key, 0) + 1
        shares = attribute(p, route, links)
        rec = dict(route)
        cut = []
        for mod, lin, lout, fs in shares:
            rin = rec.get(lin) if lin is not None else None
            rout = rec.get(lout) if lout is not None else None
            start = rin["first"] if rin else p["fi"]
            end = rout["offer"] if rout else p["fo"]
            taking = (rin["first"] - rin["offer"]) if rin else 0
            frame = (rin["last"] - rin["first"]) if (rin and rout and rout["offer"] >= rin["last"]) else 0
            cut.append([mod, fs, {"taking": taking, "frame": frame, "rest": end - start - frame,
                                  "in": lin, "out": lout}])
        rows.append({"id": p["id"], "bytes": p["bytes"], "ff": p["fo"] - p["fi"], "shares": cut})
    main = max(routes, key=routes.get) if routes else ()
    # the fixed time of each module for each size, and its least time to take a packet
    least, least_take = {}, {}
    for r in rows:
        for k, (mod, fs, parts) in enumerate(r["shares"]):
            key = (k, mod, r["bytes"])
            own = parts["taking"] + parts["rest"]
            least[key] = min(least.get(key, own), own)
            least_take[key] = min(least_take.get(key, parts["taking"]), parts["taking"])
    for r in rows:
        for k, (mod, fs, parts) in enumerate(r["shares"]):
            key = (k, mod, r["bytes"])
            busy = parts["taking"] - least_take[key]
            extra = parts["taking"] + parts["rest"] - least[key] - busy
            if extra < 0:
                # the least time and the least taking came from different packets
                busy, extra = busy + extra, 0
            parts["working"] = least[key]
            parts["busy"] = busy
            parts["crossing"] = min(extra, CLOCK_FS) if mod in CROSSING else 0
            parts["other"] = extra - parts["crossing"]
            del parts["rest"], parts["taking"]
    _details(rows, recs, links)
    return {"rows": rows, "route": list(main), "problems": problems, "routes": len(routes)}


def _details(rows, recs, links):
    """Words for the frames a packet waited behind: in a FIFO, the frames that left it while the
    packet was inside; at a busy module, the frame that went through its input just before."""
    import bisect
    starts = {i: [r["first"] for r in recs[i]] for i in recs}
    index = {i: {r["id"]: r for r in recs[i] if r["id"] >= 0} for i in recs}

    def size(rec, link):
        return frame_bytes(rec["beats"], links[link]["layer"])

    for r in rows:
        for k, (mod, fs, parts) in enumerate(r["shares"]):
            lin, lout = parts["in"], parts["out"]
            words = None
            if parts["other"] > CLOCK_FS and lin is not None and lout is not None:
                rin, rout = index[lin].get(r["id"]), index[lout].get(r["id"])
                if rin and rout:
                    # the frames that were still leaving, or left, while this one was inside
                    b = bisect.bisect_left(starts[lout], rout["first"])
                    a = b
                    while a > 0 and recs[lout][a - 1]["last"] >= rin["first"]:
                        a -= 1
                    ahead = [x for x in recs[lout][a:b] if x["id"] != r["id"]]
                    if ahead:
                        sizes = [size(x, lout) for x in ahead]
                        words = "behind %d frame%s of %s bytes" % (
                            len(ahead), "" if len(ahead) == 1 else "s",
                            ", ".join(str(x) for x in sizes[:6]) + (", ..." if len(sizes) > 6 else ""))
            elif parts["busy"] > CLOCK_FS and lin is not None:
                rin = index[lin].get(r["id"])
                if rin:
                    b = bisect.bisect_left(starts[lin], rin["first"])
                    if b > 0:
                        words = "the frame before it, of %d bytes, was still going through" % size(recs[lin][b - 1], lin)
            if words:
                parts["detail"] = words


CLOCK_FS = 8_000_000
# the bytes a frame has on the wire, with its FCS, around the bytes a link of each layer carries
LAYER_EXTRA = {"frame": 4, "eth": 18, "ip": 38, "udp": 46}


def frame_bytes(beats, layer):
    """The size of the frame on the wire, with its FCS and any padding, of a record of `beats`
    bytes on a link of `layer`."""
    if layer not in LAYER_EXTRA:
        return beats
    return max(64, beats + LAYER_EXTRA[layer])


def check_breakdown(bd, pk, links):
    """The checks that make the breakdown trustworthy: for every answered packet the shares add
    up exactly to its first-in-to-first-out time, none is negative, every part is not negative,
    and it crossed every link of the common route. Returns a list of problems (empty: good)."""
    bad = list(bd["problems"])
    route = set(bd["route"])
    for r in bd["rows"]:
        total = sum(fs for _, fs, _ in r["shares"])
        if total != r["ff"]:
            bad.append("packet %d: shares add up to %d fs, not %d" % (r["id"], total, r["ff"]))
        for mod, fs, parts in r["shares"]:
            if fs < 0 or any(parts[k] < 0 for k in ("frame", "busy", "working", "crossing", "other")):
                bad.append("packet %d: %s has a negative share or part (%d fs, %s)" % (r["id"], mod, fs, parts))
        seen = {parts["out"] for _, _, parts in r["shares"]} - {None}
        if route - seen:
            bad.append("packet %d did not cross links %s" % (r["id"], sorted(links[i]["id"] for i in route - seen)))
        if len(bad) > 20:
            break
    return bad


# ---- stored runs -------------------------------------------------------------------------------
# A run is kept as gzipped JSON: what it is (scenario, variant, core, simulator and version, seed,
# clock, counts, wall time) and its packets in columns. Times are integers of femtoseconds:
# fi as the step from the packet before, li, fo and lo from fi (fo -1: lost). The breakdown keeps,
# for every packet and every module of the common route, the parts of its share except the
# working time, which is one number per module and size.
import gzip  # noqa: E402

RUNS_REPO = os.path.join(config.ROOT, "latency", "runs")


def pack(meta, pk, bd=None, links=None):
    run = dict(meta)
    prev = 0
    cols = {"bytes": [], "fi": [], "li": [], "fo": [], "lo": [], "copies": []}
    for p in pk:
        cols["bytes"].append(p["bytes"])
        cols["fi"].append(p["fi"] - prev)
        prev = p["fi"]
        cols["li"].append(p["li"] - p["fi"])
        cols["fo"].append(p["fo"] - p["fi"] if p["fo"] is not None else -1)
        cols["lo"].append(p["lo"] - p["fo"] if p["lo"] is not None else -1)
        cols["copies"].append(p["copies"])
    run["packets"] = cols
    if bd is not None and bd["rows"]:
        route = bd["route"]
        # one name per share, as attribute() names them: two modules where the link between
        # them was not watched
        names = [links[route[0]]["from"]]
        for a, b in zip(route, route[1:]):
            names.append(links[a]["to"] if links[a]["to"] == links[b]["from"] else links[a]["to"] + " + " + links[b]["from"])
        names.append(links[route[-1]]["to"])
        work = {}
        per = [None] * len(pk)        # by packet: the n-th packet (id n) at n - 1
        details = {}
        for r in bd["rows"]:
            if len(r["shares"]) != len(names) or not 1 <= r["id"] <= len(pk):
                continue
            row = []
            for k, (mod, fs, parts) in enumerate(r["shares"]):
                work.setdefault("%d:%d" % (k, r["bytes"]), parts["working"])
                row.append([parts[x] for x in PARTS])
                if parts.get("detail"):
                    details["%d:%d" % (r["id"] - 1, k)] = parts["detail"]
            per[r["id"] - 1] = [r["id"], row]
        run["breakdown"] = {"detail_sizes": "frame", "modules": names, "links": [links[i]["id"] for i in route],
                            "working": work, "parts": PARTS, "rows": per, "details": details}
    return run


def save_run(path, run):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(run, f, separators=(",", ":"))
    os.replace(tmp, path)


def load_run(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def unpack(run):
    """The packets of a stored run, as packets() gives them."""
    c = run["packets"]
    pk = []
    t = 0
    for k in range(len(c["bytes"])):
        t += c["fi"][k]
        fo = t + c["fo"][k] if c["fo"][k] >= 0 else None
        lo = fo + c["lo"][k] if fo is not None and c["lo"][k] >= 0 else None
        pk.append({"id": k + 1, "bytes": c["bytes"][k], "fi": t, "li": t + c["li"][k], "fo": fo, "lo": lo,
                   "copies": c["copies"][k],
                   "status": "lost" if fo is None else "answered" if c["copies"][k] == 1 else "duplicated"})
    return pk


# ---- one run of a scenario ---------------------------------------------------------------------
def stack_links(core):
    """The links the monitor watches for a core: stack.json's for the stage 10 core, its "fast"
    section's for the stage 11 core."""
    with open(os.path.join(config.STATIC_DIR, "data", "stack.json"), encoding="utf-8") as f:
        stack = json.load(f)
    return stack["links"] if core == "baseline" else stack.get("fast", {}).get("links", [])


def run_name(scn, core):
    return "%s-%s-%s" % (scn["name"], scn.get("variant") or "all", core)


def run_scenario(ctx, name, variant=None, core="baseline", count=None, full=False, seed=None, sim_req=None,
                 refs_only=True, monitor=True, cancel=None, keep_dir=None, by_id=None, prog_every=1000):
    """Runs one scenario variant on one core and returns (run dict or None, message). The run
    dict is what pack() keeps, with its checks; nothing is written here."""
    scns = scn_mod.load_all()
    if name not in scns:
        return None, "no scenario called %s" % name
    scn = scn_mod.variant(scns[name], variant)
    n = int(count or (scn.get("full") if full else scn.get("quick")) or 1000)
    if seed is not None:
        scn["seed"] = int(seed)
    sch = scn_mod.generate(scn, n)
    links = stack_links(core) if monitor else ()
    sim, err = simmod.choose(sim_req, "any", ctx.tools, ctx.cfg)
    if err:
        return None, err
    keep_dir = keep_dir or os.path.join(config.WORK_DIR, "latency", "work")
    os.makedirs(keep_dir, exist_ok=True)
    out_path = os.path.join(keep_dir, "%s-%s.txt" % (run_name(scn, core), os.getpid()))
    t0 = time.time()
    res, path = simulate_lab(ctx, sch, scn["clock"], core=core, links=links, refs_only=refs_only, sim_req=sim,
                             cancel=cancel, long_run=True, out_path=out_path, by_id=by_id, prog_every=prog_every)
    missing = []
    if not path and links and not refs_only and not (cancel is not None and cancel.is_set()):
        # a learner's core may lack some of the links' signals: leave those links out and say so
        tb_text, _ = labtb.testbench(sch, scn["clock"], dut=core, links=links)
        drop = unbound_links(res.get("log", ""), tb_text, links)
        if drop:
            missing = [links[i]["id"] for i in drop]
            links = [link for i, link in enumerate(links) if i not in drop]
            res, path = simulate_lab(ctx, sch, scn["clock"], core=core, links=links, refs_only=refs_only, sim_req=sim,
                                     cancel=cancel, long_run=True, out_path=out_path, by_id=by_id, prog_every=prog_every)
    wall = time.time() - t0
    if not path:
        return None, "the run wrote no results: %s" % (res.get("error") or (res.get("log") or "")[-800:])
    out = read_out(path)
    pk = packets(out)
    bd = breakdown(out, pk, links) if links else None
    problems = check_breakdown(bd, pk, links) if bd else []
    half, phase, period = scn_mod.rx_clock(scn["clock"])
    _, design = core_files(core, refs_only, by_id)
    meta = {"name": run_name(scn, core), "scenario": scn["name"], "variant": scn.get("variant", ""),
            "variant_label": scn.get("variant_label", ""), "title": scn.get("title", name), "core": core,
            "module": CORES[core][1], "design": design, "sim": sim, "sim_label": res.get("sim_label", ""),
            "seed": scn.get("seed", 1), "count": n, "full": bool(full),
            "clock": dict(scn["clock"], half_fs=half, phase_fs=phase, period_fs=period),
            "offered_load": round(scn_mod.offered_load(sch), 4), "when": time.strftime("%Y-%m-%d %H:%M"),
            "wall_s": round(wall, 1), "end_fs": (out["end"] or [0, 0, 0, 0])[-1],
            "counts": counts(out, pk), "checks": problems[:20], "monitor": bool(links), "missing_links": missing}
    run = pack(meta, pk, bd, links)
    try:
        os.remove(path)
    except OSError:
        pass
    msg = "%s: %d sent, %d answered, %d lost, in %.0f s on %s%s" % (
        meta["name"], meta["counts"]["sent"], meta["counts"]["answered"], meta["counts"]["lost"], wall,
        meta["sim_label"], "" if not problems else "; breakdown problems: %s" % problems[0])
    return run, msg


def planned_runs(names=None, cores=("baseline", "fast")):
    """(scenario, variant key, core) for every stored run the lab should have."""
    out = []
    for name, scn in scn_mod.load_all().items():
        if names and name not in names:
            continue
        for v in (scn.get("variants") or [{"key": None}]):
            for core in cores:
                out.append((name, v.get("key"), core))
    return out


def full_count(name, variant, core):
    scn = scn_mod.variant(scn_mod.load_all()[name], variant)
    return int((scn.get("full_by_core") or {}).get(core) or scn.get("full") or 10000)


def run_cost(name, variant, core, count=None):
    """A rough measure of how long a run takes: byte times on the wire, a frame's echo counted
    again for a scenario that waits for it."""
    scn = scn_mod.variant(scn_mod.load_all()[name], variant)
    n = count or scn.get("quick") or 1000
    sizes = scn.get("sizes") or [[64, 1]]
    mean = sum(s * w for s, w in sizes) / float(sum(w for _, w in sizes)) + 20
    load = scn.get("load") or 1.0
    if scn.get("pattern") in ("alone", "cold"):
        return n * (3 * mean + 200)
    return n * mean / load


def run_all(ctx, names=None, cores=("baseline", "fast"), jobs=1, out_dir=None, force=False, log=print, cancel=None):
    """Full runs of every planned (scenario, variant, core) not yet stored in out_dir, `jobs` at
    a time; each run is saved as soon as it ends, so a stopped batch picks up where it left off."""
    import concurrent.futures
    out_dir = out_dir or RUNS_REPO
    todo = []
    for name, variant, core in planned_runs(names, cores):
        scn = scn_mod.variant(scn_mod.load_all()[name], variant)
        path = os.path.join(out_dir, run_name(scn, core) + ".json.gz")
        if force or not os.path.isfile(path):
            todo.append((name, variant, core, path))
    log("%d runs to make, %d at a time" % (len(todo), jobs))
    # the longest first, so that the batch ends sooner
    todo.sort(key=lambda t: -full_count(t[0], t[1], t[2]) * max(1, scn_mod.variant(scn_mod.load_all()[t[0]], t[1]).get("sizes", [[64, 1]])[0][0]))
    _, by_id = probmod.load_all()

    def one(item):
        name, variant, core, path = item
        if cancel is not None and cancel.is_set():
            return "stopped: %s" % path
        run, msg = run_scenario(ctx, name, variant, core, count=full_count(name, variant, core), full=True,
                                cancel=cancel, by_id=by_id)
        if run is not None:
            save_run(path, run)
        log(msg)
        return msg

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        return list(pool.map(one, todo))
