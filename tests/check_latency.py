#!/usr/bin/env python3
"""The latency lab's instrument, checked against what is known before it is used.

1. A device of known delay, one clock for everything (tests/latency/kdelay_core.v): every frame
   comes out exactly K clocks after it went in. For K = 3, 16 and 100 and frames of 64 and 1518
   bytes the lab must read, for every packet, first in to first out = last in to last out =
   K x 8 ns and last in to first out = (K - L) x 8 ns (L: the frame's bytes with the FCS), to the
   femtosecond.
2. The same with one clock-domain crossing (tests/latency/kdelay_cdc_core.v), the receive clock
   20 ppm fast: every delay in the interval its registers give (8K + 24 ns plus the phase, which
   lies in (0, 8 ns]), the spread at most one clock, spread evenly (8 bins of 1 ns, each within a
   quarter of the mean).
3. A second opinion: 500 datagrams through the stage 10 core with the six pins dumped to a VCD.
   tests/latency/pins.py reads the frames and their times off the pins' clock edges, without the
   testbench's monitor; all four times of every packet must equal the lab's, and every gap the
   scheduled one.
4. The same scenario and seed on Icarus and on xsim give identical lines, to the femtosecond, and
   on xsim the run elaborated for speed gives the same lines as the one elaborated with --O0.
5. Another seed sends the sizes in another order and finds the same floor (within one clock).
6. The link monitor of the breakdown on the device of 1, with a link inside it after stage J: for
   every packet the lab must give 8(J+2) ns before the link and 8(K-J-2) ns after it.
7. The two cores with the link monitor: the lines are the same with it on and off; for every
   packet the shares of the modules add up to the pin-to-pin time, every link of the route is
   seen and no share is negative; and the RGMII receive (pins to the first link) and transmit
   (last link to the pins) take the same time for every packet, the time their registers give.
8. Cold start in groups, the core reset before each group: no datagram is lost to a reset. And the
   start of every scenario: the core's reply to the PC's ARP request has left before the first
   timed datagram comes in (at 100 percent load, on the stage 11 core, all 200 echoes take 506 ns).
   And the frames that are not timed are counted as what they are: one ARP reply for every ARP
   request, the stage 11 core's error-marked echoes of requests with a bad FCS as marked.
9. A learner's core whose names differ: a link whose wire is not there is left out and named, and
   the share that takes its time equals the two shares of the reference core's run, packet by packet.
10. The stored runs of the course (latency/runs): every planned run is there, made on xsim with the
    link monitor, with at least 10,000 answered datagrams (100,000 for Alone at 64 bytes and both
    Mixed runs), and for every answered packet the modules' times add up exactly to its delay.
11. The lab page's view of one packet, module by module (from M8), on every packet it can pick by
    rank in every stored run, against the median packet of its size and against the same size sent
    alone: every row's difference is cut into named parts that add up to it, in fs and as shown.

    python tests/check_latency.py [--sim all|xsim|iverilog] [--plant late_in|late_link|reset_early|arp_early|old_causes] [--only 6,7]

--plant late_in takes each first-in time one byte late, --plant late_link every time on a link
one clock late, --plant reset_early resets the core with replies still in flight, --plant
arp_early sends the first datagram before the core's ARP reply is out, --plant old_causes gives
the per-module view M7's words (only the part that grew most); the checks must then fail.
"""
import argparse
import collections
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_lat_check_")
os.environ.setdefault("ETHERBITS_WORKSPACE", os.path.join(TMP, "workspace"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests", "latency"))

from eb import config, grade, lab, scenario as S, sim as simmod  # noqa: E402
import pins  # noqa: E402

CLK = 8_000_000            # one clock of the board, in fs
failures = []

# The RGMII parts of both cores, from their registers (docs/LATENCY.md, "The parts at the pins"):
# receive, pins to the first link: the edge that takes the SFD's low nibble into the input
# register, then one edge into the GMII register, then the edge at which axis_gmii_rx takes it:
# two periods of the receive clock (16 ns, and a little more when the sender's clock is slow).
# Transmit, last link to the pins: the edge at which the output register takes the SFD from
# gmii_txd drives the low nibble at once, and the PHY takes it on its transmit clock, which lags
# by a quarter period: 2 ns.
def ends(clock):
    _, _, period = S.rx_clock(clock)
    return 2 * period, 2 * 10 ** 6


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label, flush=True)
    if not cond:
        failures.append(label)


def schedule(pattern, sizes, count, seed=1, load=None):
    scn = {"name": "check", "pattern": pattern, "sizes": sizes, "seed": seed}
    if load is not None:
        scn["load"] = load
    return S.generate(scn, count)


def check_views(labview, rn, r, stats, bad):
    """Section 11 on one stored run: every rank pick of every frame size, against both references."""
    import re
    stats["runs"] += 1
    sizes = sorted({p["bytes"] for p in r["_packets"] if p["fo"] is not None})
    for size in sizes:
        if labview.alone_reference(r.get("core", "baseline"), size) is None:
            stats["no_alone"] += 1
    seen = set()
    # the page ranks the frames of one size, or of all sizes (the Frames control), by each delay
    for kind in ("ff", "lf", "ll"):
        for frames in [None] + sizes:
            answered = labview.answered_of(r, kind, frames)
            for pick in labview.PICKS:
                idx = labview.pick_index(answered, pick)
                if (idx, kind) in seen:
                    continue
                seen.add((idx, kind))
                check_view(labview, rn, r, idx, kind, pick, frames, stats, bad)
    line = labview.alone_line(r)
    if line.startswith("Against the same size sent alone") and "no stored Alone run" not in line and \
            "other modules" not in line:
        stats["lines"] += 1
    else:
        bad.append("%s: the line against the same sizes sent alone: %s" % (rn, line))


def check_view(labview, rn, r, idx, kind, pick, frames, stats, bad):
    """Section 11 on one packet, picked by `pick` among `frames` (a size, or all) by the delay `kind`."""
    import re
    view = labview.compare_packet(r, idx, kind)
    size = view["bytes"]
    stats["picks"] += 1
    where = "%s packet %d (%s of %s, by %s)" % (rn, idx + 1, pick, "%d bytes" % frames if frames else "all sizes", kind)
    sentence = view["sentence"]
    if view["alone"] and not (("than the median %d-byte packet of this run" % size in sentence or
                               "the same as the median %d-byte packet of this run" % size in sentence) and
                              "sent alone" in sentence):
        bad.append("%s: the sentence does not give both comparisons: %s" % (where, sentence))
    for row in view["rows"]:
        for against in ("median", "alone"):
            v = row["vs"].get(against)
            if v is None:
                if against == "median" or view["alone"]:
                    bad.append("%s, %s: no comparison with %s" % (where, row["module"], against))
                continue
            stats[against] += 1
            label = "%s, %s against %s" % (where, row["module"], against)
            fs_sum = sum(p["fs"] for p in v["parts"])
            if fs_sum != v["extra_fs"]:
                bad.append("%s: the parts add up to %d fs, the difference is %d fs" % (label, fs_sum, v["extra_fs"]))
            if sum(p["steps"] for p in v["parts"]) != v["diff_steps"] or \
                    v["diff_steps"] != labview.shown(row["ns_fs"]) - labview.shown(v["ref_fs"]):
                bad.append("%s: the parts as shown (%s) do not add up to the difference as shown (%s)" % (
                    label, " ".join(p["ns"] for p in v["parts"]), v["diff"]))
            for p in v["parts"]:
                if not p["words"]:
                    bad.append("%s: the part %s (%d fs) has no words" % (label, p["part"], p["fs"]))
                elif p["steps"] and ("%s ns %s" % (p["ns"], p["words"])) not in v["cause"]:
                    bad.append("%s: the part %s ns %s is not in the row's words: %s" % (label, p["ns"], p["part"], v["cause"]))
                if p["part"] == "edge" and abs(p["fs"]) >= CLK:
                    bad.append("%s: a wait named as the next clock edge is %d fs, a clock or more" % (label, p["fs"]))
            if len([p for p in v["parts"] if p["steps"]]) > 1:
                stats["several"] += 1
            extra = v["extra_fs"]
            if abs(extra) <= labview.NOTICE_FS:
                if not v["cause"].startswith("about as long as"):
                    bad.append("%s: within half a nanosecond but says %s" % (label, v["cause"]))
            else:
                word = "more" if extra > 0 else "less"
                if not re.match(r"^%s ns %s: " % (re.escape(labview.show_text(abs(v["diff_steps"]))), word), v["cause"]):
                    bad.append("%s: %.1f ns %s, but the words are: %s" % (label, extra / 1e6, word, v["cause"]))
            if extra < -labview.NOTICE_FS:
                stats["shorter"] += 1
                ref = labview.REF_NAME[against]
                named = [p for p in v["parts"] if p["fs"] < 0 and p["part"] in ("other", "busy")]
                if named and not all(ref in p["words"] or "came while" in p["words"] for p in named):
                    bad.append("%s: a shorter row that does not say what %s waited for: %s" % (label, ref, v["cause"]))


def plant_old_causes(labview):
    """--plant old_causes: the words of M7, which named only the part that grew the most and called
    every shorter row about as long as the median packet. Section 11 must fail with them."""
    def old_parts(mod, this, ref, against, info):
        extra = sum(this.get(k, 0) - ref.get(k, 0) for k in ("working", "frame", "busy", "crossing", "other"))
        if extra <= labview.NOTICE_FS:
            return []
        v, k = max((this.get(x, 0) - ref.get(x, 0), x) for x in ("frame", "busy", "crossing", "other"))
        return [(k, v, labview.cause_words(mod, k, this.get("detail"), info.get("scenario")))]
    labview.module_parts = old_parts


def run(ctx, sch, clock, sim, **kw):
    out_path = os.path.join(TMP, "out_%s_%d.txt" % (sim, len(os.listdir(TMP))))
    res, path = lab.simulate_lab(ctx, sch, clock, sim_req=sim, out_path=out_path, **kw)
    if not path:
        print("      the run made no lab_out.txt: %s" % (res.get("error") or (res.get("log") or "")[-1500:]))
        return None, None, res
    out = lab.read_out(path)
    return lab.packets(out), out, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="all", choices=["all", "xsim", "iverilog"])
    ap.add_argument("--plant", default=None, choices=["late_in", "late_link", "reset_early", "arp_early", "old_causes"])
    ap.add_argument("--only", default=None, help="run only these sections, e.g. 6,7")
    args = ap.parse_args()
    cfg = config.load()
    tools = simmod.find_tools()
    ctx = grade.Context(cfg, tools)
    sims = simmod.available(tools) if args.sim == "all" else [args.sim]
    fault = args.plant
    only = set(args.only.split(",")) if args.only else None

    def on(n):
        return only is None or str(n) in only

    still = {"rx_ppm": 0, "rx_phase_ns": 1.37}
    load_clock = {"rx_ppm": -5, "rx_phase_ns": 1.37}
    sch_core = schedule("random", [[64, 7], [594, 4], [1518, 1]], 500, load=0.7)

    # 1. one clock, K clocks of delay
    for sim in (sims if on(1) else []):
        for k in (3, 16, 100):
            for size in (64, 1518):
                sch = schedule("alone", [[size, 1]], 12)
                pk, out, res = run(ctx, sch, still, sim, device="kdelay", k=k, fault=fault)
                if pk is None:
                    check(False, "[%s] device K=%d, %d bytes: the run finished" % (sim, k, size))
                    continue
                want = (k * CLK, (k - size) * CLK, k * CLK)
                bad = [p for p in pk if p["status"] != "answered" or
                       (lab.delay(p, "ff"), lab.delay(p, "lf"), lab.delay(p, "ll")) != want]
                check(len(pk) == 12 and not bad,
                      "[%s] device K=%d, %d bytes: every packet %d / %d / %d ns (first-first, last-first, last-last)%s" % (
                          sim, k, size, want[0] // 10 ** 6, want[1] // 10 ** 6, want[2] // 10 ** 6,
                          "" if not bad else "; first wrong: %s" % {kk: bad[0][kk] for kk in ("id", "fi", "li", "fo", "lo", "status")}))

    # 2. one clock-domain crossing, the receive clock 20 ppm fast
    if on(2):
        k = 16
        ppm_clock = {"rx_ppm": 20, "rx_phase_ns": 1.37}
        half, _, period = S.rx_clock(ppm_clock)
        lo_fs = 8 * k * 10 ** 6 + 24 * 10 ** 6 - 6 * (period - CLK)
        cdc_lines = {}
        for sim in sims:
            sch = schedule("alone", [[64, 1]], 3000)
            pk, out, res = run(ctx, sch, ppm_clock, sim, device="kdelay_cdc", k=k, fault=fault)
            if pk is None:
                check(False, "[%s] crossing device: the run finished" % sim)
                continue
            cdc_lines[sim] = lab.lat_lines(pk)
            d = [lab.delay(p, "ff") for p in pk if p["status"] == "answered"]
            inside = [x for x in d if lo_fs < x <= lo_fs + CLK]
            spread = max(d) - min(d) if d else None
            bins = collections.Counter(min(7, (x - lo_fs - 1) * 8 // CLK) for x in inside)
            mean = len(inside) / 8.0
            even = len(bins) == 8 and all(abs(bins[b] - mean) <= 0.25 * mean for b in range(8))
            check(len(d) == 3000 and len(inside) == len(d),
                  "[%s] crossing device: all %d delays in (%.6f, %.6f] ns, as its registers say" % (
                      sim, len(d), lo_fs / 1e6, (lo_fs + CLK) / 1e6))
            check(spread is not None and spread <= CLK,
                  "[%s] crossing device: spread %.6f ns, at most one clock" % (sim, (spread or 0) / 1e6))
            check(even, "[%s] crossing device: spread evenly, 1 ns bins %s (mean %.0f)" % (
                sim, [bins[b] for b in range(8)], mean))
        if len(cdc_lines) == 2:
            a, b = cdc_lines.get("iverilog"), cdc_lines.get("xsim")
            first = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), None)
            check(a == b, "crossing device: Icarus and xsim give identical lines (%d packets)%s" % (
                len(a), "" if first is None else "; first difference: %s / %s" % (a[first], b[first])))

    # 3 and 4. the stage 10 core: the pins against the lab, the simulators against each other
    lines = {}
    for sim in (sims if (on(3) or on(4)) else []):
        vcd = os.path.join(TMP, "pins_%s.vcd" % sim)
        pk, out, res = run(ctx, sch_core, load_clock, sim, core="baseline", dump_pins=vcd, fault=fault)
        if pk is None or not os.path.isfile(vcd):
            check(False, "[%s] stage 10 core, 500 datagrams: the run finished with its VCD" % sim)
            continue
        lines[sim] = lab.lat_lines(pk)
        seen = pins.read(vcd)
        unit = seen["unit_fs"]
        rx = pins.timed(seen["rx"])
        tx = pins.timed(seen["tx"])
        wrong = []
        for p in pk:
            a = rx.get(p["id"], [])
            b = tx.get(p["id"], [])
            mine = (p["fi"], p["li"], p["fo"], p["lo"])
            theirs = (a[0]["t_first"] * unit if a else None, a[0]["t_last"] * unit if a else None,
                      b[0]["t_first"] * unit if b else None, b[0]["t_last"] * unit if b else None)
            if mine != theirs:
                wrong.append((p["id"], mine, theirs))
        answered = sum(1 for p in pk if p["status"] == "answered")
        check(len(pk) == 500 and answered == 500 and not wrong,
              "[%s] the pins' VCD gives the same four times for all %d packets (%d answered)%s" % (
                  sim, len(pk), answered, "" if not wrong else "; first difference: %s" % (wrong[0],)))
        gaps = [g for (_, g, _, f, _) in sch_core.frames]
        flags = [f for (_, _, _, f, _) in sch_core.frames]
        frames_rx = seen["rx"]
        gap_bad = [i for i in range(1, min(len(frames_rx), len(gaps)))
                   if not flags[i] & (S.F_ALONE | S.F_RESET) and frames_rx[i]["gap"] != gaps[i]]
        check(len(frames_rx) == len(gaps) and not gap_bad,
              "[%s] every gap on the receive pins is the scheduled one (%d frames)%s" % (
                  sim, len(frames_rx), "" if not gap_bad else "; frame %d: %d idle bytes, not %d" % (
                      gap_bad[0], frames_rx[gap_bad[0]]["gap"], gaps[gap_bad[0]])))
        if sim == "xsim":
            pk0, _, _ = run(ctx, sch_core, load_clock, sim, core="baseline", fault=fault, long_run=False)
            check(pk0 is not None and lab.lat_lines(pk0) == lines[sim],
                  "[xsim] elaborated with --O0 and without it, the same lines")
    if len(lines) == 2:
        a, b = lines.get("iverilog"), lines.get("xsim")
        first = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), None)
        check(a == b, "Icarus and xsim give identical lines, to the femtosecond (%d packets)%s" % (
            len(a), "" if first is None else "; first difference: %s / %s" % (a[first], b[first])))

    # 5. another seed: another order, the same floor
    if on(5):
        sim = "xsim" if "xsim" in sims else (sims[0] if sims else None)
        floors = []
        orders = []
        for seed in (1, 2):
            sch = schedule("alone", [[64, 1], [1518, 1]], 200, seed=seed)
            orders.append([sch.templates[t]["size"] for t, _, _, f, _ in sch.frames if f & S.F_TIMED])
            pk, _, _ = run(ctx, sch, load_clock, sim, core="baseline", fault=fault)
            floors.append({s: min(lab.delay(p, "ff") for p in pk if p["bytes"] == s and p["status"] == "answered")
                           for s in (64, 1518)} if pk else {})
        check(orders[0] != orders[1] and floors[0] and floors[1] and
              all(abs(floors[0][s] - floors[1][s]) < CLK for s in (64, 1518)),
              "[%s] seeds 1 and 2: another order, the same floor within a clock: %s / %s ns" % (
                  sim, {s: floors[0].get(s, 0) / 1e6 for s in (64, 1518)}, {s: floors[1].get(s, 0) / 1e6 for s in (64, 1518)}))

    # 6. the link monitor on a device of known delay: a GMII link inside it, after stage J
    mid = [{"id": "mid", "from": "first_half", "to": "second_half", "layer": "gmii",
            "clock": "phy_rx_clk", "data": "mid_rxd", "valid": "mid_rx_dv"}]
    for sim in (sims if on(6) else []):
        for k in (3, 16, 100):
            j = (k - 2) // 2
            sch = schedule("alone", [[64, 1], [1518, 1]], 12)
            pk, out, res = run(ctx, sch, still, sim, device="kdelay", k=k, links=mid, fault=fault)
            if pk is None:
                check(False, "[%s] device K=%d with an inner link: the run finished" % (sim, k))
                continue
            bd = lab.breakdown(out, pk, mid)
            problems = lab.check_breakdown(bd, pk, mid)
            want = [("first_half", 8 * (j + 2) * 10 ** 6), ("second_half", 8 * (k - j - 2) * 10 ** 6)]
            bad = [r for r in bd["rows"] if [(m, fs) for m, fs, _ in r["shares"]] != want]
            check(len(bd["rows"]) == 12 and not bad and not problems,
                  "[%s] device K=%d, link after stage %d: every packet %d ns before the link and %d ns after it, as its registers say%s" % (
                      sim, k, j, want[0][1] // 10 ** 6, want[1][1] // 10 ** 6,
                      "" if not (bad or problems) else "; %s" % (
                          problems[:1] or [(m, fs) for m, fs, _ in bad[0]["shares"]])))

    # 7. the cores with the link monitor
    sim = "xsim" if "xsim" in sims else (sims[0] if sims else None)
    for core in (("baseline", "fast") if on(7) else ()):
        links = lab.stack_links(core)
        pk_off, _, _ = run(ctx, sch_core, load_clock, sim, core=core, fault=fault)
        pk_on, out_on, res_on = run(ctx, sch_core, load_clock, sim, core=core, links=links, fault=fault)
        if pk_off is None or pk_on is None:
            check(False, "[%s] %s core with the link monitor: the runs finished" % (sim, core))
            continue
        check(lab.lat_lines(pk_on) == lab.lat_lines(pk_off),
              "[%s] %s core: the same lines with the link monitor on and off (%d packets)" % (sim, core, len(pk_on)))
        bd = lab.breakdown(out_on, pk_on, links)
        problems = lab.check_breakdown(bd, pk_on, links)
        answered = sum(1 for p in pk_on if p["status"] != "lost")
        check(len(bd["rows"]) == answered and not problems,
              "[%s] %s core: for all %d packets the shares of the %d modules add up to the pin-to-pin time, "
              "every link of the route seen, nothing negative%s" % (
                  sim, core, len(bd["rows"]), len(bd["route"]) + 1, "" if not problems else "; %s" % problems[0]))
        firsts = collections.Counter(r["shares"][0][1] for r in bd["rows"])
        lasts = collections.Counter(r["shares"][-1][1] for r in bd["rows"])
        want = ends(load_clock)
        check(set(firsts) == {want[0]} and set(lasts) == {want[1]},
              "[%s] %s core: pins to the first link %s ns and the last link to the pins %s ns for every packet "
              "(want %.6f, two receive clocks, and %.6f)" % (
                  sim, core, sorted(x / 1e6 for x in firsts), sorted(x / 1e6 for x in lasts),
                  want[0] / 1e6, want[1] / 1e6))

    # 8. resets between groups lose nothing: Cold start in groups of 10, every datagram answered
    #    (the core is reset only once every reply is out and every ARP request answered)
    sim = "xsim" if "xsim" in sims else (sims[0] if sims else None)
    for core in (("baseline", "fast") if on(8) else ()):
        scn = {"name": "check", "pattern": "cold", "sizes": [[64, 1]], "seed": 1, "group": 10}
        sch = S.generate(scn, 30)
        pk, out, res = run(ctx, sch, load_clock, sim, core=core, fault=fault)
        answered = sum(1 for p in pk if p["status"] == "answered") if pk else 0
        check(pk is not None and len(pk) == 30 and answered == 30,
              "[%s] %s core: Cold start in 3 groups of 10, the core reset before each: all 30 answered (%d)" % (
                  sim, core, answered))

    # 8b. the start of a scenario: the first timed datagram waits for the core's reply to the PC's
    #     ARP request, which the stage 11 core's slow path sends microseconds after the line goes
    #     quiet; at 100 percent load a reply that lands among the echoes delays every one after it
    sim = "xsim" if "xsim" in sims else (sims[0] if sims else None)
    for core in (("baseline", "fast") if on(8) else ()):
        sch = S.generate({"name": "check", "pattern": "load", "load": 1.0, "sizes": [[64, 7], [594, 4], [1518, 1]],
                          "seed": 1}, 200)
        pk, out, res = run(ctx, sch, load_clock, sim, core=core, fault=fault)
        arp = [o for o in (out or {}).get("others", []) if o[0] == "arp_reply"]
        first_in = pk[0]["fi"] if pk else None
        ok_start = bool(pk) and len(arp) == 1 and arp[0][3] < first_in
        if core == "fast":
            spread = sorted({round(lab.delay(p, "ff") / 1e6) for p in pk if p["fo"] is not None}) if pk else []
            ok_start = ok_start and spread == [506]
            what = "and every one of the 200 echoes at 100 percent load takes 506 ns (%s)" % spread
        else:
            what = "(the queue then builds from the datagrams alone)"
        check(ok_start, "[%s] %s core: the core's ARP reply has left before the first timed datagram comes in, %s" % (
            sim, core, what))

    # 8c. the frames that are not timed are counted as what they are: every ARP request of the PC
    #     gets its reply counted (the end of a run waits for the last one too), and an echo that
    #     leaves with the transmit error mark (the stage 11 core's answer to a request whose FCS
    #     was bad) is counted as marked, not as a good frame
    for core in (("baseline", "fast") if on(8) else ()):
        counts = {}
        for kind in ("arp", "badfcs"):
            scn = {"name": "check", "pattern": "other", "load": 0.5, "sizes": [[64, 1]], "seed": 1,
                   "others": [kind], "other_share": 1.0}
            sch = S.generate(scn, 40)
            sent = sum(1 for f in sch.frames if not f[3] & S.F_TIMED and sch.templates[f[0]]["kind"] == kind)
            pk, out, res = run(ctx, sch, load_clock, sim, core=core, fault=fault)
            got = {}
            for o in (out or {}).get("others", []):
                got[o[0]] = got.get(o[0], 0) + 1
            counts[kind] = (sent, got, sum(1 for p in (pk or []) if p["status"] == "answered"))
        arp_sent, arp_got, arp_ans = counts["arp"]
        bad_sent, bad_got, bad_ans = counts["badfcs"]
        want_marked = bad_sent if core == "fast" else 0
        # (the PC's first ARP request, before the timed datagrams, is one of the arp frames counted)
        check(arp_got.get("arp_reply") == arp_sent and arp_ans == 40 and bad_ans == 40 and
              bad_got.get("marked", 0) == want_marked and bad_got.get("udp", 0) == 0,
              "[%s] %s core: %d ARP requests, %s replies counted; %d datagrams with a bad FCS, %d echoes counted as marked "
              "(want %d), none as good" % (sim, core, arp_sent, arp_got.get("arp_reply"), bad_sent,
                                           bad_got.get("marked", 0), want_marked))

    # 9. a learner's core with other names: the link whose wire is renamed is left out and named,
    #    and the share that takes its time is exactly the two shares of the reference core's run
    if on(9):
        from eb import problems as probmod, store
        _, by_id = probmod.load_all()
        prob = by_id[lab.CORES["baseline"][0]]
        design = prob.part("solution design")
        # the wire, not the port of the MAC it is connected to (".rx_axis_tvalid(")
        renamed = __import__("re").sub(r"(?<!\.)\brx_axis_tvalid\b", "my_rx_valid", design)
        sch = schedule("random", [[64, 7], [594, 4], [1518, 1]], 60, load=0.7)
        scn = {"name": "check", "pattern": "random", "sizes": [[64, 7], [594, 4], [1518, 1]], "seed": 1, "load": 0.7,
               "clock": load_clock}
        links = lab.stack_links("baseline")
        pk_ref, out_ref, _ = run(ctx, sch, load_clock, sim, core="baseline", links=links)
        store.save_accepted(prob, renamed)
        try:
            S_load_all = S.load_all
            S.load_all = lambda: {"check": dict(scn)}
            run_mine, msg = lab.run_scenario(ctx, "check", None, "baseline", count=60, refs_only=False, sim_req=sim, by_id=by_id)
        finally:
            S.load_all = S_load_all
            os.remove(store._accepted_path(prob))
        ok = run_mine is not None and run_mine.get("missing_links") == ["rx_axis"] and run_mine.get("design") == "yours"
        same = False
        if ok and pk_ref:
            bd_ref = lab.breakdown(out_ref, pk_ref, links)
            ref_rows = {r["id"]: r for r in bd_ref["rows"]}
            mods = run_mine["breakdown"]["modules"]
            merged_at = mods.index("rx_fifo + eth_axis_rx")
            same = True
            for row in run_mine["breakdown"]["rows"]:
                if row is None:
                    continue
                pid, parts = row
                size = pk_ref[pid - 1]["bytes"]
                mine_fs = run_mine["breakdown"]["working"]["%d:%d" % (merged_at, size)] + sum(parts[merged_at])
                ref = ref_rows[pid]["shares"]
                k = [m for m, _, _ in ref].index("rx_fifo")
                if mine_fs != ref[k][1] + ref[k + 1][1]:
                    same = False
                    break
        check(ok and same, "[%s] your core with the wire of rx_axis renamed: that link is left out and named (%s), "
              "and its time is counted with the next module: rx_fifo + eth_axis_rx equal to the reference run's two shares "
              "for every packet" % (sim, (run_mine or {}).get("missing_links") if run_mine else msg))

    # 10. the stored runs of the course: every planned run is there, made on xsim with the link
    #     monitor, with enough answered datagrams, and for every answered packet the times of the
    #     modules add up exactly to its first-in to first-out delay
    # 11. The per-module view of the lab page, on every packet it can pick by rank (the median, p90,
    #     p99, p99.9, p99.99 and the slowest of each frame size) in every stored run, against both
    #     references: the median packet of its size in the run and the median packet of the stored
    #     Alone run of its size on the same core. Every row's difference is cut into parts that add up
    #     to it exactly (in fs, and as shown to 0.1 ns), every part has words, a row is called about
    #     as long only within half a nanosecond, and a shorter row says what the reference waited
    #     for that this packet did not.
    if on(10) or on(11):
        from eb import labview
        if fault == "old_causes":
            plant_old_causes(labview)
        planned = lab.planned_runs()
        missing, bad = [], []
        total = 0
        view_stats = collections.Counter()
        view_bad = []
        for name, variant, core in planned:
            merged = S.variant(S.load_all()[name], variant)
            rn = lab.run_name(merged, core)
            try:
                r = labview.load(rn, "reference")
            except KeyError:
                missing.append(rn)
                continue
            if on(11) and "breakdown" in r:
                check_views(labview, rn, r, view_stats, view_bad)
            if not on(10):
                continue
            need = 100000 if (name, variant) in (("alone", "64"), ("mixed", "50"), ("mixed", "100")) else 10000
            c = r["counts"]
            if r.get("sim") != "xsim" or not r.get("monitor") or r.get("checks") or c["answered"] < need or not r.get("full"):
                bad.append("%s: sim %s, monitor %s, checks %s, %d answered (needs %d), full %s" % (
                    rn, r.get("sim"), r.get("monitor"), r.get("checks"), c["answered"], need, r.get("full")))
                continue
            bd = r["breakdown"]
            for p in r["_packets"]:
                if p["fo"] is None:
                    continue
                row = bd["rows"][p["id"] - 1]
                if row is None:
                    bad.append("%s: packet %d has no breakdown" % (rn, p["id"]))
                    break
                fs = sum(bd["working"]["%d:%d" % (k, p["bytes"])] + sum(parts) for k, parts in enumerate(row[1]))
                if fs != p["fo"] - p["fi"]:
                    bad.append("%s: packet %d's modules add up to %d fs, not %d" % (rn, p["id"], fs, p["fo"] - p["fi"]))
                    break
                total += 1
        if on(10):
            check(not missing and not bad,
                  "all %d planned stored runs are there, made on xsim with the monitor and enough answered datagrams, and "
                  "for all %d answered packets the modules' times add up exactly to the delay%s" % (
                      len(planned), total, "" if not (missing or bad) else "; missing %s; %s" % (missing[:4], bad[:2])))
        if on(11):
            for line in view_bad[:8]:
                print("      " + line)
            check(not view_bad and not missing and view_stats["picks"] > 0,
                  "the per-module view of %d rank picks in %d runs (of every frame size and of all sizes, by each of the "
                  "three delays; %d rows against the median packet of their size, %d against the same size sent alone; "
                  "%d shorter rows, %d with more than one part): every difference is cut into named parts that add up to "
                  "it, in fs and as shown; within half a nanosecond it says about as long, a shorter row says what the "
                  "reference waited for, and a wait named as the next clock edge is under one clock%s" % (
                      view_stats["picks"], view_stats["runs"], view_stats["median"], view_stats["alone"],
                      view_stats["shorter"], view_stats["several"],
                      "" if not view_bad else "; %d faults" % len(view_bad)))
            check(view_stats["no_alone"] == 0 and view_stats["lines"] == view_stats["runs"],
                  "every size of every stored run has a stored Alone run to compare with (sizes without one: %d), and the "
                  "line about each whole run against the same sizes sent alone is given (%d of %d runs)" % (
                      view_stats["no_alone"], view_stats["lines"], view_stats["runs"]))

    left = os.listdir(config.RUNS_DIR) if os.path.isdir(config.RUNS_DIR) else []
    check(not left, "no run folder left behind")
    shutil.rmtree(TMP, ignore_errors=True)
    if fault:
        print("\n(planted fault %s: every check above ran on a testbench with it)" % fault)
    print("\n%d failed" % len(failures) if failures else "\nall latency checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
