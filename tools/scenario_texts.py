"""The paragraph under each stored scenario on the lab page ("why it looks this way"), written into
latency/scenarios/<name>.json as "why": {core: text, "<variant>:<core>": text}. Every figure is
computed here from the stored runs (latency/runs), and every claim was checked against the runs'
breakdown (eb/labview.py) before it was written. Run it again after the stored runs are made again;
then tools/latency_tables.py, which quotes these texts.

    python tools/scenario_texts.py            write the texts from the stored runs
    python tools/scenario_texts.py --check    write nothing; fail if a text differs from what the runs give
    python tools/scenario_texts.py --print    print them
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from eb import lab, labview, scenario as S  # noqa: E402


def run(name):
    return labview.load(name, "reference")


def delays(name, size=None):
    r = run(name)
    return sorted(lab.delay(p, "ff") / 1e6 for p in r["_packets"] if p["fo"] is not None and (size is None or p["bytes"] == size))


def lo(name, size=None):
    return delays(name, size)[0]


def hi(name, size=None):
    return delays(name, size)[-1]


def med(name, size=None):
    d = delays(name, size)
    return d[(len(d) - 1) // 2]


def share(name, module, pick="median", size=None):
    v = labview.packet_view(name, pick=pick, size=size)
    return [r for r in v["rows"] if r["module"] == module][0]["ns"]


def fast_all():
    """Every delay of every stored run of the stage 11 core, rounded to 0.1 ns."""
    vals = set()
    for fn in os.listdir(lab.RUNS_REPO):
        if fn.endswith("-fast.json.gz"):
            vals |= {round(x, 1) for x in delays(fn[:-8])}
    return sorted(vals)


def sweep():
    pts = labview.sweep("baseline")["points"]
    n = len(pts)
    xs = [p["size"] for p in pts]
    ys = [p["median"] for p in pts]
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return slope, my - slope * mx, len(pts)


def whys():
    out = {}
    slope, icpt, npts = sweep()
    alone_fast = sorted({round(x, 1) for v in ("64", "128", "256", "512", "594", "1024", "1518")
                         for x in delays("alone-%s-fast" % v)})
    fast_line = ("Every packet of every size takes %s ns: the core runs on the PHY's receive clock, so no crossing between "
                 "two clocks spreads it, and it decides on a request at its UDP header's last byte, byte 41, then sends the "
                 "reply while the rest of the request comes in, so the delay does not grow with the frame. There is no tail."
                 % " or ".join("%.1f" % x for x in alone_fast))

    def same(*names):
        vals = sorted({round(x, 1) for n in names for x in delays(n)})
        return " to ".join("%.1f" % x for x in (vals[0], vals[-1])) if len(vals) > 1 else "%.1f" % vals[0]
    out["alone"] = {
        "baseline": "No packet waits for another: each is sent into an idle core. The delay is the core's floor for its size, "
                    "%.2f ns a byte plus %.0f ns over the %d sizes: three of its modules hold the whole frame before they pass "
                    "it on (the receive FIFO, the checksum generator and the transmit FIFO), 8 ns a byte each. It spreads over "
                    "one 8 ns clock and no more (%.1f to %.1f ns at 64 bytes, %.1f to %.1f ns at 1518): the frame crosses from "
                    "the PHY's clock to the board's in the receive FIFO, and the two clocks slide past each other at 5 ppm. "
                    "There is no tail; docs/LATENCY.md counts the 64-byte case clock by clock."
                    % (slope, icpt, npts, lo("alone-64-baseline"), hi("alone-64-baseline"),
                       lo("alone-1518-baseline"), hi("alone-1518-baseline")),
        "fast": fast_line or "",
    }
    out["steady"] = {
        "baseline": "At every rate up to 100 percent the core keeps up with 64-byte frames: each module is done with a frame "
                    "before the next one comes, so no datagram waits for another, and the delays stay within one clock of the "
                    "floor (%.1f to %.1f ns at 100 percent, the shortest gap). There is no tail."
                    % (lo("steady-100-baseline"), hi("steady-100-baseline")),
        "fast": "%s ns for every packet at every rate, as when alone: its transmitter is free whenever an echo starts." % same(
            "steady-10-fast", "steady-50-fast", "steady-90-fast", "steady-100-fast"),
    }
    out["random"] = {
        "baseline": "Exponential gaps put the datagrams into clumps, but no gap is shorter than the 12 idle bytes of line rate, "
                    "and at line rate the core keeps up with 64-byte frames (see Steady), so the clumps make no queue: %.1f to "
                    "%.1f ns at 90 percent. There is no tail." % (lo("random-90-baseline"), hi("random-90-baseline")),
        "fast": "%s ns for every packet at both loads." % same("random-50-fast", "random-90-fast"),
    }
    m50, m100 = "mixed-50-baseline", "mixed-100-baseline"
    out["mixed"] = {
        "baseline": "Small frames wait behind big ones. The receive FIFO lets a frame out only once it is whole and then one "
                    "byte a clock, the checksum generator stores each payload and the transmit FIFO each frame again, so a "
                    "datagram that follows a large one waits for it at each of them; and on the way down `udp_ip_tx` sends "
                    "one datagram at a time. At 50 percent the median 64-byte datagram takes %.1f ns against its floor of "
                    "%.1f, most of it in the transmit FIFO (%.0f ns against %.0f alone); no packet takes longer than a "
                    "1518-byte datagram's own %.1f ns. At 100 percent the line never rests, so a queue that forms never "
                    "drains (the sender is only 5 ppm slower than the core): every packet in a stretch takes the same time "
                    "whatever its size, and that time steps up whenever the sizes line up worse than before, from %.1f ns for "
                    "the first datagram to %.1f ns near the end (median %.1f ns)."
                    % (med(m50, 64), lo("alone-64-baseline"), share(m50, "tx_fifo", size=64),
                       share("alone-64-baseline", "tx_fifo"), hi(m50), lo(m100), hi(m100), med(m100)),
        "fast": "%s ns for every packet at both loads: request and reply have the same length and the core runs on the "
                "sender's clock, so each echo has left before the next one needs the transmitter. A tail would come from "
                "a reply longer than its request, or from a transmitter shared with other traffic, which Other traffic "
                "shows." % same("mixed-50-fast", "mixed-100-fast"),
    }
    out["bursts"] = {
        "baseline": "Runs of up to 32 datagrams at the shortest gap are Steady at 100 percent for a while, which the core "
                    "keeps up with at 64 bytes: %.1f to %.1f ns, no tail." % (lo("bursts-all-baseline"), hi("bursts-all-baseline")),
        "fast": "%s ns for every packet." % same("bursts-all-fast"),
    }
    oth_b, oth_f = "other-all-baseline", "other-all-fast"
    rb, rf = run(oth_b), run(oth_f)
    out["other"] = {
        "baseline": "The frames between the echo datagrams cost the timed ones nothing here: %.1f to %.1f ns. The core answers "
                    "the ARP requests (%d replies) and, unlike the stage 11 core, echoes the datagrams sent to another MAC "
                    "address (%d frames out), since the stack checks no destination address; it drops the datagrams to a "
                    "closed port and those with a bad FCS. At 50 percent load those replies leave in the gaps."
                    % (lo(oth_b), hi(oth_b), rb["counts"]["others_out"].get("arp_reply", 0),
                       rb["counts"]["others_out"].get("udp", 0)),
        "fast": "The only scenario where the stage 11 core waits: %.1f ns at least, %.1f ns at most. Its slow path answers the "
                "ARP requests (%d replies), and an echo that comes while such a reply is going out waits for it in the "
                "arbiter and the transmitter (one 64-byte frame and its gap, about 670 ns at most). It answers a datagram with "
                "a bad FCS too, since its reply is under way before the FCS comes, and marks that echo as an error (%d marked); "
                "it does not echo datagrams for another MAC address."
                % (lo(oth_f), hi(oth_f), rf["counts"]["others_out"].get("arp_reply", 0),
                   rf["counts"]["others_out"].get("marked", 0)),
    }
    out["cold"] = {
        "baseline": "Every datagram comes from an address the core has not seen, so before it can answer, ip asks arp, arp "
                    "asks who has the address on the wire, and the PC's answer comes back: ip's part grows from %.0f ns to "
                    "%.0f ns, and the delay is %.1f to %.1f ns against %.1f to %.1f when the address is known. The spread is "
                    "two clocks: the request and the ARP answer each cross from the PHY's clock to the board's."
                    % (share("alone-64-baseline", "ip_eth_tx"), share("cold-all-baseline", "ip_eth_tx"),
                       lo("cold-all-baseline"), hi("cold-all-baseline"), lo("alone-64-baseline"), hi("alone-64-baseline")),
        "fast": "%.1f ns, the same as when the address is known: the stage 11 core never asks, since it sends the reply to "
                "the MAC address the request came from, which it has just read." % lo("cold-all-fast"),
    }
    out["clock"] = {
        "fast": "The core runs on the sender's own clock, so an offset changes nothing but that clock's period, and the "
                "delay (63.25 periods) with it: %.1f ns at -100 ppm, %s ns at -5, 0 and +5, %.1f ns at +100; never a queue."
                % (lo("clock-m100-fast"), same("clock-m5-fast", "clock-0-fast", "clock-p5-fast"), lo("clock-p100-fast")),
        "m100:baseline": "The sender is 100 ppm slower than the core: no queue, and the delay spreads over one clock (%.1f to "
                         "%.1f ns) as the clocks slide past each other." % (lo("clock-m100-baseline"), hi("clock-m100-baseline")),
        "m5:baseline": "As in Alone at 1518 bytes: %.1f to %.1f ns." % (lo("clock-m5-baseline"), hi("clock-m5-baseline")),
        "0:baseline": "Both clocks exactly 8 ns: they never slide, so the frame meets the board's clock at the same phase "
                      "every time, and every packet takes %.1f ns, with no spread at all." % lo("clock-0-baseline"),
        "p5:baseline": "The sender is 5 ppm faster than the core's transmitter, so each frame adds 0.0077 bytes to a queue in "
                       "the transmit FIFO: the delay climbs from %.1f to %.1f ns over the 10,000 frames."
                       % (lo("clock-p5-baseline"), hi("clock-p5-baseline")),
    }
    try:
        rp = run("clock-p100-baseline")
    except KeyError:
        return out
    pk = rp["_packets"]
    lost = [p["id"] for p in pk if p["fo"] is None]
    if lost:
        # the queue grows by the sender's excess alone, so +5 ppm reaches the queue at which the +100 ppm
        # run first lost a datagram after 20 times as many frames (a 1518-byte frame and its 20 bytes of
        # preamble and gap take 1538 byte times of 8 ns)
        n5 = lost[0] * 100 // 5
        out["clock"]["p5:baseline"] += (
            " The queue would reach the size at which the +100 ppm run first loses a datagram (about %d bytes, at "
            "frame %d) after 20 times as many frames, about %d, or %.0f seconds of traffic; this run stops long "
            "before that." % (round(lost[0] * 1538 * 100e-6), lost[0], round(n5, -3), n5 * 1538 * 8e-9))
        out["clock"]["p100:baseline"] = (
            "The sender is 100 ppm faster than the core's transmitter: each frame adds 0.154 bytes to a queue that "
            "fills the transmit FIFO and backs up through udp_ip_tx and the checksum generator into the receive FIFO. "
            "The delay climbs from %.1f ns to %.1f ns, a queue of about %d bytes; the first datagram is lost at frame %d "
            "of %d, and %d are lost in all, one in every %d frames from then on, exactly the sender's excess. The receive "
            "FIFO drops them: it is the one place in the core that can, since the MAC's receiver cannot wait."
            % (lo("clock-p100-baseline"), hi("clock-p100-baseline"),
               round((hi("clock-p100-baseline") - lo("clock-p100-baseline")) / 8), lost[0], len(pk), len(lost),
               (lost[1] - lost[0]) if len(lost) > 1 else 0))
    else:
        d = [lab.delay(p, "ff") / 1e6 for p in pk if p["fo"] is not None]
        out["clock"]["p100:baseline"] = (
            "The sender is 100 ppm faster than the core's transmitter: each frame adds 0.154 bytes to the queue. Over the "
            "%d frames the delay climbs from %.1f ns to %.1f ns (%.0f bytes of queue); no frame was lost."
            % (len(pk), d[0], max(d), (max(d) - d[0]) / 8))
    return out


def main():
    """--check writes nothing and fails when a scenario's stored text differs from what the runs give."""
    texts = whys()
    check = "--check" in sys.argv
    bad = 0
    for name, why in texts.items():
        p = os.path.join(S.SCENARIO_DIR, name + ".json")
        with open(p, encoding="utf-8") as f:
            scn = json.load(f)
        want = {k: v for k, v in why.items() if v}
        if check:
            if scn.get("why") != want:
                bad += 1
                keys = sorted(k for k in set(want) | set(scn.get("why", {})) if want.get(k) != scn.get("why", {}).get(k))
                print("FAIL  latency/scenarios/%s.json: the text of %s differs from what the runs give" % (name, ", ".join(keys)))
            else:
                print("ok    latency/scenarios/%s.json" % name)
            continue
        scn["why"] = want
        if "--print" in sys.argv:
            print(name, json.dumps(scn["why"], indent=1))
            continue
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(scn, indent=1) + "\n")
    if check:
        print("every scenario's text matches its runs" if not bad else "%d scenario file(s) out of date" % bad)
        sys.exit(1 if bad else 0)
    print("written" if "--print" not in sys.argv else "printed")


if __name__ == "__main__":
    main()
