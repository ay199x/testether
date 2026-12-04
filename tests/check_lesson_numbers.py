#!/usr/bin/env python3
"""The latency numbers in the lessons of stages 10 and 11, checked against runs.

Two kinds of number appear there:
1. The tables of the problems' own measurements (each datagram sent alone, both clocks exactly
   8 ns): every value is checked against a fresh run of the model testbench of the problem it
   comes from, on the solution design, read from its LAT or PROBE lines.
2. Figures from the latency lab: checked against the stored full runs in latency/runs/ (the
   stage 11 core's 506 ns, whose own model testbench times other frames, among them).

    python tests/check_lesson_numbers.py [--sim xsim|iverilog]
"""
import argparse
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="eb_lesson_numbers_")
os.environ.setdefault("ETHERBITS_WORKSPACE", os.path.join(TMP, "workspace"))
sys.path.insert(0, ROOT)

from eb import config, grade, lab, labview, problems as probmod, sim as simmod  # noqa: E402

failures = []
SIZES = (64, 512, 1024, 1500)


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label, flush=True)
    if not cond:
        failures.append(label)


def alone(prob, sim, tools, cfg):
    """{frame size: (pin to pin, in to offer, offer to out)} in ns for the first round of a model
    testbench: the datagrams sent one at a time."""
    files = grade.used_files(prob, True) + [("design.v", prob.part("solution design")), ("tb.v", prob.part("solution tb"))]
    res = simmod.simulate(files, "tb", prob.ext == ".sv", sim, tools, cfg, wave=False,
                          time_limit_ns=prob.time_limit_ns, data=prob.data)
    out = {}
    seen = set()
    for line in (res.get("log") or "").splitlines():
        f = line.split()
        if not f or f[0] not in ("LAT", "PROBE"):
            continue
        pid = int(f[1])
        if pid in seen or pid > 6:    # the six datagrams of the first round, each once
            continue
        seen.add(pid)
        size = int(f[2])
        if f[0] == "LAT":
            t_in, t_out = float(f[3]), float(f[4])
            vals = ((t_out - t_in) / 1000.0, None, None)
        else:
            t_in, t_offer, t_out = float(f[3]), float(f[4]), float(f[5])
            vals = ((t_out - t_in) / 1000.0, (t_offer - t_in) / 1000.0, (t_out - t_offer) / 1000.0)
        if size in out and out[size] != vals:
            out[size] = "differs"
        else:
            out[size] = vals
    out["_lines"] = [line.split() for line in (res.get("log") or "").splitlines() if line.startswith(("LAT", "PROBE"))]
    return out, res.get("verdict")


def rows(text):
    """{frame size: [numbers of the row]} from the lesson's table rows "| N bytes | x ns | ... |"."""
    out = {}
    for m in re.finditer(r"^\|\s*(\d+) bytes\s*\|(.*)\|\s*$", text, re.M):
        out[int(m.group(1))] = [float(x.replace(",", "")) for x in re.findall(r"([\d,]+(?:\.\d+)?) ns", m.group(2))]
    return out


def flat(text):
    return re.sub(r"\s+", " ", text)


def two_comparisons(by_id):
    """The paragraph on the lab's two comparisons (from M8), in the lesson of 06-latency-sim and in
    docs/LATENCY.md: every figure from the stored runs mixed-100-baseline and alone-64-baseline, as
    the lab page computes it (eb/labview.py)."""
    try:
        run = labview.load("mixed-100-baseline", "reference")
    except KeyError:
        check(False, "the stored run mixed-100-baseline is there")
        return
    view = labview.compare_packet(run, labview.median_index(labview.answered_of(run, "ff", 64)))
    alone = view["alone"]
    rows = [(r["module"], r["vs"]["alone"]) for r in view["rows"]]
    top = sorted((x for x in rows if x[1]["extra_fs"] > 0), key=lambda x: -x[1]["extra_fs"])[:3]
    loss = labview.ns_text(view["delay_fs"] - alone["delay_fs"])
    lesson = flat(by_id["06-latency-sim"].part("lesson"))
    claim = ("In Mixed sizes at 100 percent the median 64-byte packet takes %s ns, against %s ns sent alone, and loses "
             "most in %s, %s and %s." % (view["delay_text"], alone["delay_text"], top[0][0], top[1][0], top[2][0]))
    check(claim in lesson, "06-latency-sim: the lesson's paragraph on the two comparisons gives what the runs give: \"%s\"" % claim)
    with open(os.path.join(ROOT, "docs", "LATENCY.md"), encoding="utf-8") as f:
        doc = flat(f.read())
    claim1 = "the median 64-byte packet takes %s ns, against %s ns for a 64-byte packet sent alone" % (
        view["delay_text"], alone["delay_text"])
    claim2 = "of the %s ns it loses against the lone packet, most is in %s" % (
        loss, ", ".join("%s (%s ns)" % (m, labview.show_text(v["diff_steps"])) for m, v in top[:2]) +
        " and %s (%s ns)" % (top[2][0], labview.show_text(top[2][1]["diff_steps"])))
    gmii = next(v for m, v in rows if m == "axis_gmii_tx")
    claim3 = "takes a packet %s ns later than when it is sent alone" % labview.show_text(gmii["diff_steps"])
    states = re.search(r"LAST once, FCS four times, IFG twelve times", doc)
    slowest = labview.compare_packet(run, labview.pick_index(labview.answered_of(run, "ff", 64), "slowest"))
    csum = next(r["vs"]["median"]["cause"] for r in slowest["rows"] if r["module"] == "udp_checksum_gen")
    quoted = re.search(r'"(\d+\.\d ns more: \+[^"]*?take it)"', doc)
    check(claim1 in doc and claim2 in doc and claim3 in doc and states and gmii["diff_steps"] == 1360 and
          quoted and csum.startswith(quoted.group(1)),
          "docs/LATENCY.md: the paragraph on the two comparisons gives what the runs give (\"%s\"; \"%s\"; axis_gmii_tx "
          "%s ns = 17 clocks, LAST 1 + FCS 4 + IFG 12), and its example row is the slowest 64-byte packet's" % (
              claim1, claim2, labview.show_text(gmii["diff_steps"])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="xsim", choices=["xsim", "iverilog"])
    args = ap.parse_args()
    cfg = config.load()
    tools = simmod.find_tools()
    _, by_id = probmod.load_all()
    runs = {}
    for pid in ("06-latency-sim", "07-link-probe", "02-tx-cut-through", "03-rx-cut-through", "04-checksum-shortcut"):
        got, verdict = alone(by_id[pid], args.sim, tools, cfg)
        runs[pid] = got
        check(verdict == "pass" and all(s in got and got[s] != "differs" for s in SIZES),
              "[%s] %s: the model testbench passes and times the datagrams of %s bytes alone (%s)" % (
                  args.sim, pid, ", ".join(map(str, SIZES)), {s: got.get(s, (None,))[0] for s in SIZES}))

    def ff(pid, s):
        v = runs.get(pid, {}).get(s)
        return v[0] if isinstance(v, tuple) else None

    want = {
        "06-latency-sim": lambda s: [ff("06-latency-sim", s), 24.0 * s, ff("06-latency-sim", s) - 24.0 * s],
        "07-link-probe": lambda s: [runs["07-link-probe"][s][1], runs["07-link-probe"][s][2], runs["07-link-probe"][s][0]],
        "02-tx-cut-through": lambda s: [ff("06-latency-sim", s), ff("02-tx-cut-through", s),
                                        ff("06-latency-sim", s) - ff("02-tx-cut-through", s)],
        "03-rx-cut-through": lambda s: [ff("06-latency-sim", s), ff("02-tx-cut-through", s), ff("03-rx-cut-through", s),
                                        ff("02-tx-cut-through", s) - ff("03-rx-cut-through", s)],
        "04-checksum-shortcut": lambda s: [ff("06-latency-sim", s), ff("03-rx-cut-through", s), ff("04-checksum-shortcut", s)],
        # the fast echo's own column is checked against the stored runs below
        "07-fast-echo": lambda s: [ff("06-latency-sim", s), ff("04-checksum-shortcut", s), 506.0],
    }
    for pid, fn in want.items():
        table = rows(by_id[pid].part("lesson"))
        bad = []
        for s in SIZES:
            try:
                exp = [round(x) for x in fn(s)]
            except (TypeError, KeyError):
                exp = None
            if exp is None or table.get(s) != exp:
                bad.append((s, table.get(s), exp))
        check(not bad, "%s: every number of the lesson's table is the runs' %s" % (
            pid, "" if not bad else "; first difference (size, lesson, runs): %s" % (bad[0],)))

    # 10-07's back-to-back figure: the second round's datagram 3 (512 bytes), in to offer
    probe = [f for f in runs.get("07-link-probe", {}).get("_lines", []) if f[0] == "PROBE" and f[1] == "3"]
    b2b = round((float(probe[1][4]) - float(probe[1][3])) / 1000.0) if len(probe) >= 2 else None
    text = by_id["07-link-probe"].part("lesson")
    check(b2b is not None and ("offered on `rx_axis` %d ns after it came in" % b2b) in text,
          "07-link-probe: the back-to-back figure of the lesson is the run's (%s ns)" % b2b)

    # the latency lab's stored runs quoted in the lessons
    def stored(name):
        try:
            return labview.load(name, "reference")
        except KeyError:
            return None
    r = stored("alone-64-baseline")
    if r is None:
        check(False, "06-latency-sim: the stored run alone-64-baseline is there")
    else:
        d = sorted(lab.delay(p, "ff") for p in r["_packets"] if p["fo"] is not None)
        text = by_id["06-latency-sim"].part("lesson")
        claim = "its %s datagrams of 64 bytes took %.1f to %.1f ns" % ("{:,}".format(len(d)), d[0] / 1e6, d[-1] / 1e6)
        check(len(d) == 100000 and claim in text, "06-latency-sim: the lesson says what the stored Alone run gives: \"%s\"" % claim)
    # the lesson's table: echo requests alone at every size, and back to back (Steady and Mixed at 100
    # percent); Other traffic, where ARP replies share the transmitter, is not what it speaks of
    fast = [n for n in sorted(os.listdir(lab.RUNS_REPO)) if n.endswith("-fast.json.gz") and
            n.startswith(("alone-", "steady-100-", "mixed-100-"))] if os.path.isdir(lab.RUNS_REPO) else []
    spread = set()
    for n in fast:
        r = stored(n[:-8])
        spread |= {round(lab.delay(p, "ff") / 1e6) for p in r["_packets"] if p["fo"] is not None}
    sizes = set()
    for n in fast:
        sizes |= {p["bytes"] for p in stored(n[:-8])["_packets"]}
    check(fast and spread == {506} and "506 ns" in by_id["07-fast-echo"].part("lesson") and min(sizes) <= 64 and max(sizes) >= 1500,
          "07-fast-echo: the 506 ns of the lesson's table is what every packet of the stage 11 core's %d stored runs alone and "
          "back to back took, to the ns, frames of %d to %d bytes (%s)" % (len(fast), min(sizes or {0}), max(sizes or {0}), sorted(spread)))
    two_comparisons(by_id)
    left = os.listdir(config.RUNS_DIR) if os.path.isdir(config.RUNS_DIR) else []
    check(not left, "no run folder left behind")
    shutil.rmtree(TMP, ignore_errors=True)
    print("\n%d failed" % len(failures) if failures else "\nevery latency number of the lessons matches its runs")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
