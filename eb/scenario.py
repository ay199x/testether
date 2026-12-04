"""Scenarios of the latency lab: a traffic pattern, a clock setup and a starting state, each in a
data file of its own, latency/scenarios/<name>.json, so that a new one needs no code.

    {"name": "steady", "title": "Steady", "order": 2, "about": "...",
     "pattern": "load",                 alone | load | random | bursts | other | cold
     "sizes": [[64, 1]],                frame sizes with the FCS, each with its weight
     "load": 0.5,                       share of the line rate (load, random, other)
     "clock": {"rx_ppm": -5, "rx_phase_ns": 1.37},
     "seed": 1, "quick": 2000, "full": 10000,
     "variants": [{"key": "10", "label": "10 percent", "load": 0.1}, ...]}

A variant overrides any key of its scenario. The clock: rx_ppm is the frequency of the PHY's
receive clock (the sender's) against the board's 125 MHz, positive when the sender is faster;
rx_phase_ns is the time of its first edge.

generate() turns a scenario and a variant into the frames a run sends: templates (the bytes of
each kind of frame, without the FCS, which the testbench computes) and the schedule (for every
frame its template, the idle byte times before it, its id and its flags). A timed echo datagram
carries its id in payload bytes 0 to 3, the id inverted in bytes 4 to 7 (so that the UDP checksum
of the template holds for every id) and the mark EB 7A in bytes 8 and 9. Other frames carry EB 7B
or nothing, and are counted but not timed.

The load of a frame of S bytes (FCS included) is (S + 20) / slot, where 20 byte times are the
preamble, the SFD and the shortest gap of 12 idle bytes: at 100 percent each frame follows the one
before after exactly 12 idle bytes.
"""
import glob
import importlib.util
import json
import math
import os
import random

from . import config

SCENARIO_DIR = os.path.join(config.ROOT, "latency", "scenarios")

PC_MAC, PC_IP = "02:00:00:00:00:01", "192.168.1.100"
BOARD_MAC, BOARD_IP = "02:00:00:00:00:00", "192.168.1.128"
OTHER_MAC = "02:00:00:00:00:77"
ECHO_PORT, CLOSED_PORT, PC_PORT = 1234, 4321, 50000
MIN_GAP = 12

# flags of a frame in the schedule (the testbench reads the same bits)
F_TIMED = 1       # a timed echo datagram: its reply is matched by id
F_ALONE = 2       # wait until every reply is out and the line is quiet before sending it
F_RESET = 4       # reset the core before it (and wait for the ARP cache to clear)
F_BADFCS = 8      # send it with a wrong FCS
F_COLD = 16       # the core will ask for its sender's address: answer with template aux
F_ARPREQ = 32     # an ARP request for the core: a later frame that waits for quiet waits for its reply too

KIND_NAMES = {"echo": "echo datagram", "arp": "ARP request for the core's address",
              "closed": "datagram to a closed port", "othermac": "datagram for another MAC address",
              "badfcs": "datagram with a bad FCS", "arpreply": "ARP reply of the PC"}


def _frames():
    spec = importlib.util.spec_from_file_location("eb_tools_frames", os.path.join(config.TOOLS_DIR, "frames.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_all(folder=None):
    """{name: scenario} for every data file, in their order."""
    out = {}
    for path in sorted(glob.glob(os.path.join(folder or SCENARIO_DIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            scn = json.load(f)
        scn.setdefault("name", os.path.splitext(os.path.basename(path))[0])
        out[scn["name"]] = scn
    return dict(sorted(out.items(), key=lambda kv: kv[1].get("order", 99)))


def variant(scn, key):
    """The scenario with one variant's keys on top. key None: the first variant."""
    vs = scn.get("variants") or [{"key": "", "label": scn.get("title", scn["name"])}]
    v = next((x for x in vs if x.get("key") == key), None) if key is not None else vs[0]
    if v is None:
        raise KeyError("scenario %s has no variant %s" % (scn["name"], key))
    merged = {k: val for k, val in scn.items() if k != "variants"}
    for k, val in v.items():
        if isinstance(val, dict) and isinstance(merged.get(k), dict):
            merged[k] = dict(merged[k], **val)
        else:
            merged[k] = val
    merged["variant"] = v.get("key", "")
    merged["variant_label"] = v.get("label", "")
    return merged


def rx_clock(clock):
    """(half period in fs, first edge in fs, period in fs) of the sender's clock."""
    ppm = float(clock.get("rx_ppm", 0.0))
    half = int(round(4_000_000 / (1.0 + ppm * 1e-6)))
    phase = int(round(float(clock.get("rx_phase_ns", 1.37)) * 1_000_000))
    return half, phase, 2 * half


class Schedule:
    def __init__(self):
        self.templates = []     # dicts: bytes (no FCS), idoff (0: none), kind, size
        self.frames = []        # tuples: (template, gap, id, flags, aux)
        self._index = {}

    def template(self, key, data, idoff, kind):
        if key not in self._index:
            self._index[key] = len(self.templates)
            self.templates.append({"bytes": bytes(data), "idoff": idoff, "kind": kind, "size": len(data) + 4})
        return self._index[key]

    def add(self, tmpl, gap, fid=0, flags=0, aux=0):
        self.frames.append((tmpl, max(MIN_GAP, int(gap)), int(fid), int(flags), int(aux)))

    def timed(self):
        return sum(1 for f in self.frames if f[3] & F_TIMED)


def _payload(size, mark):
    """The UDP payload of a frame of `size` bytes with the FCS: id slots, the mark, filler."""
    n = max(10, size - 4 - 14 - 20 - 8)
    return bytes(8) + mark + bytes((i * 37 + 11) & 0xFF for i in range(n - 10))


def echo_template(sch, F, size, src_mac=PC_MAC, src_ip=PC_IP, key_extra=""):
    data = F.udp_frame(src_mac, BOARD_MAC, src_ip, BOARD_IP, PC_PORT, ECHO_PORT,
                       bytes(4) + b"\xff\xff\xff\xff" + _payload(size, b"\xeb\x7a")[8:])
    data = F.pad(data, 60)
    return sch.template(("echo", size, src_ip, key_extra), data, 42, "echo")


def other_template(sch, F, kind, size):
    if kind == "arp":
        data = F.pad(F.arp_request(PC_MAC, PC_IP, BOARD_IP), 60)
        return sch.template(("arp",), data, 0, "arp")
    port, dst_mac = (CLOSED_PORT, BOARD_MAC) if kind == "closed" else (ECHO_PORT, OTHER_MAC if kind == "othermac" else BOARD_MAC)
    data = F.pad(F.udp_frame(PC_MAC, dst_mac, PC_IP, BOARD_IP, PC_PORT, port, _payload(size, b"\xeb\x7b")), 60)
    return sch.template((kind, size), data, 0, kind)


def _sizes(scn, rnd):
    sizes = scn.get("sizes") or [[64, 1]]
    total = sum(w for _, w in sizes)
    r = rnd.random() * total
    for s, w in sizes:
        r -= w
        if r < 0:
            return int(s)
    return int(sizes[-1][0])


def _extra(size, load):
    """Idle byte times beyond the shortest gap for a frame of `size` at `load`."""
    return (size + 20) / float(load) - size - 20


def generate(scn, count, seed=None):
    """The Schedule of `count` timed echo datagrams for a scenario (variant already merged)."""
    F = _frames()
    rnd = random.Random(scn.get("seed", 1) if seed is None else seed)
    sch = Schedule()
    pattern = scn.get("pattern", "alone")
    if pattern != "cold":
        # the PC asks for the board's address first, so that the board learns the PC's
        sch.add(other_template(sch, F, "arp", 64), 200, 0, F_ALONE | F_ARPREQ)
    n = 1
    if pattern == "alone":
        while n <= count:
            sch.add(echo_template(sch, F, _sizes(scn, rnd)), MIN_GAP, n, F_TIMED | F_ALONE)
            n += 1
    elif pattern in ("load", "random", "other"):
        load = float(scn.get("load", 1.0))
        kinds = scn.get("others", ["arp", "closed", "othermac", "badfcs"])
        p_other = float(scn.get("other_share", 0.0)) if pattern == "other" else 0.0
        while n <= count:
            size = _sizes(scn, rnd)
            extra = _extra(size, load)
            if pattern == "load":
                gap = MIN_GAP + int(round(extra))
            else:
                gap = MIN_GAP + int(round(rnd.expovariate(1.0 / extra))) if extra > 0 else MIN_GAP
            # the first one waits until the board's answer to the PC's ARP request is out
            sch.add(echo_template(sch, F, size), gap, n, F_TIMED | (F_ALONE if n == 1 else 0))
            n += 1
            if p_other and rnd.random() < p_other:
                kind = kinds[rnd.randrange(len(kinds))]
                osize = 64 if kind == "arp" else size
                t = other_template(sch, F, "badfcs" if kind == "badfcs" else kind, osize)
                gap = MIN_GAP + (int(round(rnd.expovariate(1.0 / _extra(osize, load)))) if load < 1 else 0)
                sch.add(t, gap, 0, F_BADFCS if kind == "badfcs" else F_ARPREQ if kind == "arp" else 0)
    elif pattern == "bursts":
        lo, hi = scn.get("burst", [2, 32])
        idle_lo, idle_hi = scn.get("idle_bytes", [1000, 5000])
        while n <= count:
            run = rnd.randint(int(lo), int(hi))
            for k in range(run):
                if n > count:
                    break
                gap = rnd.randint(int(idle_lo), int(idle_hi)) if k == 0 else MIN_GAP
                sch.add(echo_template(sch, F, _sizes(scn, rnd)), gap, n, F_TIMED | (F_ALONE if n == 1 else 0))
                n += 1
    elif pattern == "cold":
        group = int(scn.get("group", 250))
        first = 2
        while n <= count:
            for k in range(group):
                if n > count:
                    break
                host = first + k
                if host >= 100:
                    host += 1          # skip the PC
                if host >= 128:
                    host += 1          # and the board
                src_ip = "192.168.1.%d" % host
                src_mac = "02:00:00:00:01:%02x" % host
                size = _sizes(scn, rnd)
                t = echo_template(sch, F, size, src_mac, src_ip)
                reply = F.pad(F.arp_reply(src_mac, src_ip, BOARD_MAC, BOARD_IP), 60)
                aux = sch.template(("arpreply", src_ip), reply, 0, "arpreply")
                sch.add(t, MIN_GAP, n, F_TIMED | F_ALONE | F_COLD | (F_RESET if k == 0 else 0), aux)
                n += 1
    else:
        raise ValueError("no pattern called %s" % pattern)
    return sch


def offered_load(sch):
    """The share of the line rate the schedule offers: the frames' (size + 20) byte times over
    the time they take with their gaps (1.0 when every gap is the shortest, 12 bytes)."""
    need = sum(sch.templates[t]["size"] + 20 for t, _, _, _, _ in sch.frames)
    took = sum(sch.templates[t]["size"] + 8 + g for t, g, _, _, _ in sch.frames)
    return need / float(took) if took else 0.0
