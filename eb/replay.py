"""Open in the packet walk: one packet of a stored run of the latency lab, played again byte by byte.

The replay starts at the last packet before it that came into an empty core: every reply of the
packets before that one was out before its first byte came in. From an empty core the same
frames give the same delays, provided the sender's clock meets the board's at the same phase, so
the receive clock's first edge is moved until the first replayed frame starts at the same instant
modulo 8 ns as in the stored run. The replay must then give the packet the same delay as the run;
the page says whether it did. Where the core was not empty in the MAX_BEFORE packets before, the
replay starts that far back anyway and says that its queue is shorter than in the run.

The replay dumps the links of the stack map and the state registers from the frame before the
packet on, and eb/walk.py turns the dump into the walk's cycles.
"""
import os
import time

from . import config, lab, labview, scenario as scn_mod, sim as simmod, walk

MAX_BEFORE = 300
CLOCK_FS = 8_000_000


def start_packet(pk, idx):
    """(index of the first packet to replay, exact): the last packet at or before idx that came
    into an empty core, or idx - MAX_BEFORE if there is none that close."""
    gone = []                      # when each packet had left the core: its reply's end, or its own end if lost
    for p in pk:
        gone.append(p["lo"] if p["lo"] is not None else p["li"])
    latest = -1
    best = 0
    for j in range(idx + 1):
        if j == 0 or latest < pk[j]["fi"]:
            best = j
        latest = max(latest, gone[j])
    if idx - best <= MAX_BEFORE:
        return best, True
    return idx - MAX_BEFORE, False


def sub_schedule(sch, first_id, last_id):
    """A Schedule of the frames from timed packet first_id to timed packet last_id, the other
    frames between them included, after the PC's ARP request (so that the core knows the PC);
    the first replayed frame waits for a quiet core. Returns (schedule, index of the frame of the
    packet before last_id, or of last_id itself)."""
    out = scn_mod.Schedule()
    out.templates = sch.templates
    pos = {f[2]: k for k, f in enumerate(sch.frames) if f[3] & scn_mod.F_TIMED}
    a, b = pos[first_id], pos[last_id]
    if not sch.frames[0][3] & scn_mod.F_TIMED and not sch.frames[0][3] & scn_mod.F_COLD:
        out.frames.append(sch.frames[0])
    for k in range(a, b + 1):
        t, gap, fid, flags, aux = sch.frames[k]
        if k == a:
            flags |= scn_mod.F_ALONE
        out.frames.append((t, gap, fid, flags, aux))
    before = pos.get(last_id - 1)
    dump_from = len(out.frames) - 1 - (b - before if before is not None and before >= a else 0)
    return out, dump_from


def fsm_list(section):
    out = []
    for m in section.get("modules", []):
        for f in m.get("fsm") or []:
            out.append({"id": m["id"], "module": f["module"], "state": f["state"], "clock": walk.fsm_clock(f["state"])})
    return out


def replay(ctx, run_name, number, cancel=None, log=lambda *_: None):
    """Returns (result dict for the page, events or None)."""
    run = labview.load(run_name)
    pk = run["_packets"]
    idx = int(number) - 1
    if not 0 <= idx < len(pk):
        return {"error": "run %s has no packet %d" % (run_name, idx + 1)}, None
    p = pk[idx]
    if p["fo"] is None:
        return {"error": "packet %d was lost: there is no reply to follow" % (idx + 1)}, None
    first, exact = start_packet(pk, idx)
    scns = scn_mod.load_all()
    if run["scenario"] not in scns:
        return {"error": "no scenario called %s any more" % run["scenario"]}, None
    scn = scn_mod.variant(scns[run["scenario"]], run.get("variant") or None)
    scn["seed"] = run["seed"]
    sch = scn_mod.generate(scn, run["count"])
    sub, dump_from = sub_schedule(sch, pk[first]["id"], p["id"])
    core = run["core"]
    stack = walk.load_stack()
    section = stack if core == "baseline" else stack.get("fast", {})
    files, _ = lab.core_files(core, run.get("design") != "yours")
    code = "\n".join(text for _, text in files)
    fsms = []
    for f in fsm_list(section):
        names = walk.state_names(code, f["module"])
        fsms.append(dict(f, names={str(k): v for k, v in names.items()}, found=bool(names)))
    signals = walk.signal_paths(section) + [f["state"] for f in fsms if f["found"]]
    clock = dict(run["clock"])
    clock.pop("half_fs", None)
    clock.pop("period_fs", None)
    phase = clock.pop("phase_fs", int(round(float(clock.get("rx_phase_ns", 1.37)) * 1e6)))
    _, _, period = scn_mod.rx_clock(clock)
    t0 = time.time()
    got = None
    for attempt in range(4):
        clock["rx_phase_ns"] = (phase % period) / 1e6
        out_path = os.path.join(config.WORK_DIR, "latency", "work", "replay_%d.txt" % os.getpid())
        res, path = lab.simulate_lab(ctx, sub, clock, core=core, refs_only=run.get("design") != "yours",
                                     cancel=cancel, long_run=False, out_path=out_path,
                                     on_output=None, **({"dump_signals": signals, "dump_from": dump_from}
                                                        if attempt else {}))
        if not path:
            return {"error": "the replay wrote no results: %s" % (res.get("error") or (res.get("log") or "")[-800:])}, None
        mine = {q["id"]: q for q in lab.packets(lab.read_out(path))}
        try:
            os.remove(path)
        except OSError:
            pass
        q0 = mine.get(pk[first]["id"])
        if q0 is None:
            return {"error": "the replay did not send packet %d" % pk[first]["id"]}, None
        shift = (pk[first]["fi"] - q0["fi"]) % CLOCK_FS
        log("replay attempt %d: first packet off by %d fs modulo 8 ns" % (attempt, shift))
        if attempt and shift == 0:
            got = (res, mine.get(p["id"]))
            break
        phase += shift if shift else 0
    if got is None:
        return {"error": "the replay could not meet the run's clock phase"}, None
    res, q = got
    if q is None or q["fo"] is None:
        return {"error": "packet %d got no reply in the replay" % p["id"]}, None
    if not res.get("wave"):
        return {"error": "the replay made no waveform"}, None
    events = walk.events_from_wave(res.pop("wave"), section, fsms)
    events["core"] = core
    # the picked packet's frames on each link, found by its number in the payload
    from .labtb import ID_OFFSET
    picked = {}
    for li, link in enumerate(section.get("links", [])):
        off = ID_OFFSET.get(link["layer"])
        for fno, fr in enumerate(events["frames"][li]):
            data = fr["bytes"]
            if link["layer"] == "gmii":
                k = 0
                while k < len(data) and data[k] == 0x55:
                    k += 1
                data = data[k:]
            if off is not None and len(data) >= off + 4 and int.from_bytes(bytes(b & 0xFF for b in data[off:off + 4]), "big") == p["id"]:
                picked.setdefault(li, []).append(fno)
    events["picked"] = picked
    d_run = lab.delay(p, "ff")
    d_rep = lab.delay(q, "ff")
    info = {"run": run_name, "number": idx + 1, "core": core, "first": first + 1, "exact": exact,
            "frames": len(sub.frames), "delay_run_ns": d_run / 1e6, "delay_replay_ns": d_rep / 1e6,
            "same": d_run == d_rep and lab.delay(p, "ll") == lab.delay(q, "ll"),
            "sim": res.get("sim"), "sim_label": res.get("sim_label", ""), "secs": round(time.time() - t0, 1)}
    return info, events
