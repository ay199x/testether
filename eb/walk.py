"""The packet walk: a trace run of the whole core (fpga_core at its RGMII pins), turned into a list
of clock cycles with the byte each link between two modules carried in that cycle.

The links come from static/data/stack.json: each names its data, valid, ready and last signals as
paths under the core's instance, the clock that samples them, and the layer of the frame it
carries. The trace run (eb/core_tb.py, walk mode) dumps only those signals. A link transfers a
byte on a rising edge of its clock where valid (and ready, when it has one) were high just before
the edge. Every byte is then named by its field (preamble, addresses, EtherType, IP header, UDP
header, payload, FCS, ...), worked out from the frame it belongs to and the link's layer.

The core is the reference unless the learner has an accepted design for it: the trace compiles
fpga_core and every design it uses the way Submit does. A link whose signals are not in the
learner's design (other instance or wire names) is reported as not found, and the rest still play.

The state registers of the modules with a state diagram (stack.json, "fsm") are dumped too, where
the module's code has a state_reg, and every cycle carries the state each of them was in just
before its edge, by the name of its localparam, so that the page can light it.
"""
import json
import os
import re

from . import config, core_tb, grade, problems as probmod, sim as simmod, store

CORE_ID = "02-fpga-core"
STACK_FILE = os.path.join(config.STATIC_DIR, "data", "stack.json")
TIME_LIMIT_NS = 400_000

FIELDS = ("preamble", "sfd", "addresses", "ethertype", "ip", "udp", "payload", "arp", "padding", "fcs")


def load_stack():
    with open(STACK_FILE, encoding="utf-8") as f:
        return json.load(f)


def core_problem(by_id=None):
    if by_id is None:
        _, by_id = probmod.load_all()
    return by_id.get(CORE_ID)


def signal_paths(stack):
    out = []
    for link in stack["links"]:
        for key in ("clock", "data", "valid", "ready", "last"):
            if link.get(key) and link[key] not in out:
                out.append(link[key])
    return out


def state_names(code, module):
    """{value: name} of the STATE_ localparams of `module` in `code`."""
    a = re.search(r"\bmodule\s+%s\b" % re.escape(module), code)
    if not a:
        return {}
    body = code[a.start():code.find("endmodule", a.start())]
    out = {}
    for m in re.finditer(r"\b(STATE_\w+)\s*=\s*(\d+'[dDbBhH][0-9a-fA-F_]+|\d+)", body):
        v = m.group(2)
        if "'" in v:
            base = {"d": 10, "b": 2, "h": 16}[v.split("'")[1][0].lower()]
            val = int(v.split("'")[1][1:].replace("_", ""), base)
        else:
            val = int(v)
        out[val] = m.group(1)
    return out


def fsm_list(stack):
    """Every state diagram of the stage 10 core: [{module (stack id), fsm (its module name),
    state (path of the register), clock}]."""
    out = []
    for m in stack["modules"]:
        for f in m.get("fsm") or []:
            out.append({"id": m["id"], "module": f["module"], "state": f["state"], "clock": fsm_clock(f["state"])})
    return out


def fsm_clock(state_path):
    """The clock of a state register: the MAC's receiver and transmitter run on their own."""
    if "axis_gmii_rx" in state_path:
        return "eth_mac_inst.rx_clk"
    if "axis_gmii_tx" in state_path:
        return "eth_mac_inst.tx_clk"
    return "clk"


def missing_instances(design, stack):
    """The instance names the links' paths start with that the design text does not contain."""
    names = sorted({path.split(".")[0] for path in signal_paths(stack)})
    return [n for n in names if not re.search(r"\b%s\b" % re.escape(n), design)]


def trace(ctx, sim_req=None, refs_only=False, by_id=None):
    """Runs the trace. Returns (result of the run, events dict or None)."""
    stack = load_stack()
    prob = core_problem(by_id)
    if prob is None:
        return {"error": "The core's problem (%s) is not in this course." % CORE_ID}, None
    sim, err = simmod.choose(sim_req, "any", ctx.tools, ctx.cfg)
    if err:
        return {"error": err}, None
    mine = None if refs_only else store.load_accepted(prob)
    design = mine if mine is not None else prob.part("solution design")
    if mine is not None:
        missing = missing_instances(design, stack)
        if missing:
            return {"error": "The walk follows the links by the reference core's instance names, and your fpga_core "
                             "has no %s. Give your instances those names, or trace the reference core." %
                             " and no ".join(missing)}, None
    frames = core_tb.walk_frames()
    used = grade.used_files(prob, refs_only) + [("design.v", design)]
    code = "\n".join(text for _, text in used)
    # the state registers there are: a module of the learner's may have none by that name
    fsms = []
    for f in fsm_list(stack):
        names = state_names(code, f["module"])
        fsms.append(dict(f, names={str(k): v for k, v in names.items()},
                         found=bool(names) and bool(re.search(r"\bstate_reg\b", _module_text(code, f["module"])))))
    dump = signal_paths(stack) + [f["state"] for f in fsms if f["found"]]
    tb, data = core_tb.testbench([f for _, f in frames], "walk", dump=dump)
    files = used + [("tb.v", tb)]
    with grade.slots(ctx, sim):
        res = simmod.simulate(files, "tb", False, sim, ctx.tools, ctx.cfg, wave=True,
                              time_limit_ns=TIME_LIMIT_NS, data=data, wall_limit_s=600)
    res["sim_label"] = simmod.label(sim, ctx.tools)
    res["core"] = "yours" if mine is not None else "reference"
    res["frames_in"] = [name for name, _ in frames]
    if not res.get("wave"):
        return res, None
    events = events_from_wave(res.pop("wave"), stack, fsms)
    res.pop("out_frames", None)
    return res, events


def _module_text(code, module):
    a = re.search(r"\bmodule\s+%s\b" % re.escape(module), code)
    return code[a.start():code.find("endmodule", a.start())] if a else ""


# ---- from the waveform to cycles ----------------------------------------------------------
def _signals_by_path(wave):
    """{path under the dut: change list}, aliases resolved."""
    sigs = wave["signals"]
    out = {}
    for s in sigs:
        ch = s["ch"] if "alias" not in s else sigs[s["alias"]].get("ch", [])
        name = s["name"]
        at = name.find(".dut.")
        if at >= 0:
            out[name[at + 5:]] = ch
        elif name.startswith("dut."):
            out[name[4:]] = ch
    return out


def _value_before(ch, i, t):
    """Advances index i through change list ch to the last change strictly before t."""
    while i + 1 < len(ch) and ch[i + 1][0] < t:
        i += 1
    return i


def _as_int(v):
    """A VCD value ('1', 'b0101', '0101') as an int, or None if it has x or z."""
    s = v[1:] if v[:1] == "b" else v
    if not s or any(c in "xz" for c in s):
        return None
    return int(s, 2)


def link_events(sigs, link):
    """[(time, byte, last)] for one link, or None if one of its signals was not dumped."""
    need = [link["clock"], link["data"], link["valid"]] + [link[k] for k in ("ready", "last") if link.get(k)]
    if any(p not in sigs for p in need):
        return None
    clk = sigs[link["clock"]]
    data, valid = sigs[link["data"]], sigs[link["valid"]]
    ready = sigs.get(link.get("ready")) if link.get("ready") else None
    last = sigs.get(link.get("last")) if link.get("last") else None
    idx = {"d": -1, "v": -1, "r": -1, "l": -1}
    out = []
    prev = "0"
    for t, v in clk:
        rising = v == "1" and prev == "0"
        prev = v
        if not rising:
            continue
        idx["v"] = _value_before(valid, idx["v"], t)
        if idx["v"] < 0 or _as_int(valid[idx["v"]][1]) != 1:
            continue
        if ready is not None:
            idx["r"] = _value_before(ready, idx["r"], t)
            if idx["r"] < 0 or _as_int(ready[idx["r"]][1]) != 1:
                continue
        idx["d"] = _value_before(data, idx["d"], t)
        byte = _as_int(data[idx["d"]][1]) if idx["d"] >= 0 else None
        is_last = None
        if last is not None:
            idx["l"] = _value_before(last, idx["l"], t)
            is_last = idx["l"] >= 0 and _as_int(last[idx["l"]][1]) == 1
        out.append([t, byte if byte is not None else -1, is_last])
    if last is None:
        # no tlast (GMII): a frame ends where valid drops; consecutive edges are one frame
        for k, ev in enumerate(out):
            nxt = out[k + 1][0] if k + 1 < len(out) else None
            ev[2] = nxt is None or nxt - ev[0] > _period(clk) * 1.5
    return out


def _period(clk):
    rises = [t for (t, v), (_, p) in zip(clk[1:], clk[:-1]) if v == "1" and p == "0"][:3]
    return (rises[1] - rises[0]) if len(rises) >= 2 else 8000


def frames_of(events):
    """Splits a link's events into frames: [[event indexes]]."""
    frames, cur = [], []
    for k, ev in enumerate(events):
        cur.append(k)
        if ev[2]:
            frames.append(cur)
            cur = []
    if cur:
        frames.append(cur)
    return frames


def fields(data, layer):
    """The field of every byte of one frame as it appears on a link of this layer."""
    out = []
    n = len(data)
    start = 0
    if layer == "gmii":
        pre = 0
        while pre < n and data[pre] == 0x55:
            pre += 1
        out += ["preamble"] * pre
        if pre < n and data[pre] == 0xD5:
            out.append("sfd")
            pre += 1
        body = data[pre:]
        body_fields = fields(body[:-4], "frame") if len(body) > 4 else ["fcs"] * len(body)
        out += body_fields + (["fcs"] * 4 if len(body) > 4 else [])
        return out[:n]
    if layer == "frame":
        out += ["addresses"] * min(12, n) + ["ethertype"] * max(0, min(2, n - 12))
        etype = (data[12] << 8 | data[13]) if n >= 14 else None
        rest = data[14:]
        kind = "eth-ip" if etype == 0x0800 else "eth-arp" if etype == 0x0806 else "raw"
        out += _payload_fields(rest, kind)
        return out[:n]
    if layer == "eth":
        kind = "eth-ip" if n and (data[0] >> 4) == 4 else "eth-arp" if n >= 2 and data[0] == 0 and data[1] == 1 else "raw"
        return _payload_fields(data, kind)[:n]
    if layer == "ip":
        out = ["udp"] * min(8, n) + ["payload"] * max(0, n - 8)
        return out
    return ["payload"] * n


def _payload_fields(data, kind):
    n = len(data)
    if kind == "eth-ip" and n >= 20:
        ihl = (data[0] & 0x0F) * 4
        total = data[2] << 8 | data[3]
        proto = data[9]
        out = ["ip"] * min(ihl, n)
        body_end = min(total, n)
        if proto == 17:
            out += ["udp"] * max(0, min(8, body_end - ihl))
            out += ["payload"] * max(0, body_end - ihl - 8)
        else:
            out += ["payload"] * max(0, body_end - ihl)
        out += ["padding"] * (n - len(out))
        return out
    if kind == "eth-arp":
        return ["arp"] * min(28, n) + ["padding"] * max(0, n - 28)
    return ["payload"] * n


def events_from_wave(wave, stack, fsms=()):
    """What the page plays: the links (found or not), and the cycles with transfers in them;
    with fsms, the state of each state machine in every one of those cycles."""
    sigs = _signals_by_path(wave)
    scale = simmod_unit_ps(wave.get("timescale", "1ns"))
    links = []
    per_link = []
    for link in stack["links"]:
        evs = link_events(sigs, link)
        links.append({"id": link["id"], "label": link.get("label", link["id"]), "layer": link["layer"],
                      "from": link["from"], "to": link["to"], "found": evs is not None})
        per_link.append(evs or [])
    # every transfer, named: [time in ps, link, byte, field, frame number, index in frame, last]
    flat = []
    frames_out = []
    for li, evs in enumerate(per_link):
        link_frames = []
        for fno, idxs in enumerate(frames_of(evs)):
            data = [evs[k][1] for k in idxs]
            names = fields(data, links[li]["layer"])
            link_frames.append({"bytes": data, "fields": names})
            for pos, k in enumerate(idxs):
                t, byte, last = evs[k]
                flat.append([t * scale, li, byte, names[pos] if pos < len(names) else "payload",
                             fno, pos, bool(last)])
        frames_out.append(link_frames)
    flat.sort(key=lambda e: (e[0], e[1]))
    cycles = []
    if flat:
        t0 = flat[0][0]
        for e in flat:
            c = int((e[0] - t0) // 8000)
            if not cycles or cycles[-1]["c"] != c:
                cycles.append({"c": c, "t_ns": round(e[0] / 1000.0, 3), "ev": []})
            cycles[-1]["ev"].append(e[1:])
    # the state machines: the state each was in just before the edge of every busy cycle (the
    # state that decides what the module does at that edge), by name
    fsm_out = []
    for k, f in enumerate(fsms):
        ch = sigs.get(f["state"]) if f.get("found") else None
        fsm_out.append({"id": f["id"], "module": f["module"], "found": bool(ch)})
        if not ch:
            continue
        i = -1
        for cyc in cycles:
            i = _value_before(ch, i, cyc["t_ns"] * 1000.0 / scale)
            val = _as_int(ch[i][1]) if i >= 0 else None
            cyc.setdefault("st", []).append([k, f["names"].get(str(val), "") if val is not None else ""])
    return {"links": links, "frames": frames_out, "cycles": cycles, "fields": list(FIELDS),
            "clock_ns": 8, "fsms": fsm_out}


def simmod_unit_ps(timescale):
    """Picoseconds per VCD time unit."""
    units = {"s": 1e12, "ms": 1e9, "us": 1e6, "ns": 1e3, "ps": 1.0, "fs": 1e-3}
    num = "".join(c for c in timescale if c.isdigit()) or "1"
    unit = timescale[len(num):].strip() or "ns"
    return int(num) * units.get(unit, 1e3)
