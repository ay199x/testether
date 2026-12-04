#!/usr/bin/env python3
"""The latency lab's view of one packet, in the browser, on the stored runs (nothing is simulated):

- the p99.9 packet of both Mixed sizes runs on the stage 10 core: the sentence gives both
  comparisons, and the journey marks where the packet lost time, each module with its cause;
- the "Compare with" control: the same size sent alone by default, the median packet of the run
  when chosen; the table's heading, its causes and the journey's marks follow it;
- the "Sent alone" column: the median packet of the stored Alone run of that size;
- the words of a shorter row (the slowest 64-byte packet of Mixed sizes at 100 percent against
  its median: udp_ip_tx and the transmit FIFO took less, and say what the median packet waited for);
- the lab's journey for the stage 11 core, and the journey under "How this is measured" for both
  cores (step, play, pause).

    python tests/browser/lab_pass.py
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402


def text(b, sel):
    return b.js("(document.querySelector(%s) || {innerText: ''}).innerText" % json.dumps(sel)) or ""


def main():
    ok = H.Checks("the latency lab's view of one packet")
    server = H.Server(8262, sim="xsim")
    b = None
    try:
        b = H.Browser(width=1400, height=1000, port=9392)
        ok.browser = b
        b.go(server.base + "#/latency", wait=2.0)
        ok(b.wait_for("document.querySelectorAll('#lab-scn option').length === 8", 30), "the lab lists the eight scenarios")

        def choose(variant, core, size="64"):
            b.js("var s=document.querySelector('#lab-scn'); s.value='mixed'; s.dispatchEvent(new Event('change'))")
            time.sleep(0.5)
            b.js("var c=document.querySelector('#lab-core'); c.value='%s'; c.dispatchEvent(new Event('change'))" % core)
            time.sleep(0.5)
            b.js("var s=document.querySelector('#lab-var'); s.value='%s'; s.dispatchEvent(new Event('change'))" % variant)
            name = "mixed-%s-%s" % (variant, core)
            ok(b.wait_for("/%s: /.test(document.querySelector('#lab-runline').innerText)" % name, 180),
               "%s loads: %s" % (name, text(b, "#lab-runline")[:110]))
            time.sleep(1.0)
            b.js("var s=document.querySelector('#lab-size'); s.value='%s'; s.dispatchEvent(new Event('change'))" % size)
            ok(b.wait_for("/median %s-byte packet of this run/.test(document.querySelector('#lab-sentence').innerText)" % size, 90),
               "%s: the %s-byte frames are chosen" % (name, size))
            time.sleep(1.0)
            return name

        def pick(what):
            before = text(b, "#lab-sentence")
            b.js("document.querySelector('[data-pick=\"%s\"]').click()" % what)
            b.wait_for("document.querySelector('#lab-sentence').innerText !== %s" % json.dumps(before), 60)
            time.sleep(1.0)

        # the p99.9 packet of both Mixed runs on the stage 10 core
        for variant in ("50", "100"):
            name = choose(variant, "baseline")
            pick("p99.9")
            sentence = text(b, "#lab-sentence")
            slow = b.js("document.querySelectorAll('#lab-journey .jr-slow').length")
            causes = b.js("Array.prototype.map.call(document.querySelectorAll('#lab-journey .jr-cause'), "
                          "function(e){return e.textContent}).filter(function(t){return t.trim()})")
            notes = b.js("(document.querySelector('#lab-journey').innerText.match(/Where packet[^\\n]*/) || [''])[0]")
            print("      sentence: " + sentence)
            ok("more than the median 64-byte packet of this run" in sentence and "than a 64-byte packet sent alone" in sentence,
               "%s, p99.9 of the 64-byte frames: the sentence gives both comparisons" % name)
            ok(slow >= 1 and len(causes) >= 1 and "lost time against when sent alone" in notes,
               "%s: the journey marks %d module(s) where it lost time against the same size sent alone, each with its "
               "cause (%s)" % (name, slow, "; ".join(causes)[:200]))

        # the control and the column, on the slowest 64-byte packet of Mixed sizes at 100 percent
        b.js("document.querySelector('#lab-num').value='81933'; document.querySelector('#lab-num-go').click()")
        ok(b.wait_for("/Packet 81933 /.test(document.querySelector('#lab-sentence').innerText)", 60),
           "packet 81933 is picked by its number: %s" % text(b, "#lab-sentence")[:200])
        head = text(b, "#lab-modules tr")
        ok(b.js("document.querySelector('#lab-against').value") == "alone" and "against the same size sent alone" in head and
           "Sent alone" in head and "alone-64-baseline" in head,
           "by default the causes compare with the same size sent alone, and the table has the column Sent alone "
           "(%s)" % " | ".join(head.split("\n"))[:200])
        row = b.js("Array.prototype.map.call(document.querySelectorAll('#lab-modules tr'), function(t){return t.innerText})"
                   ".filter(function(t){return /^udp_ip_tx/.test(t)})[0] || ''")
        ok("8.0 ns" in row and "4784.0 ns more" in row,
           "udp_ip_tx against the same size sent alone: 8.0 ns alone, 4784.0 ns more (%s)" % " ".join(row.split())[:200])
        b.js("var a=document.querySelector('#lab-against'); a.value='median'; a.dispatchEvent(new Event('change'))")
        time.sleep(1.0)
        head = text(b, "#lab-modules tr")
        rows = b.js("Array.prototype.map.call(document.querySelectorAll('#lab-modules tr.lab-less'), function(t){return t.innerText})")
        less = " ".join((rows or [""])[0].split()) if rows else ""
        notes = b.js("(document.querySelector('#lab-journey').innerText.match(/Where packet[^\\n]*/) || [''])[0]")
        ok("against the median packet of this run" in head and len(rows) >= 2 and "6896.0 ns less" in " ".join(rows) and
           "the median packet waited while the frame before it, of 1518 bytes, was still going through" in " ".join(rows),
           "against the median packet, the shorter rows say by how much and what the median packet waited for (%s)" % less[:220])
        ok("against the median packet" in notes, "the journey's marks follow the control: %s" % notes[:160])
        csum = b.js("Array.prototype.map.call(document.querySelectorAll('#lab-modules tr'), function(t){return t.innerText})"
                    ".filter(function(t){return /^udp_checksum_gen/.test(t)})[0] || ''")
        ok("11048.0 ns more" in csum and "+7904.0 ns" in csum and "+3144.0 ns" in csum,
           "a row with two parts names both, and they add up (%s)" % " ".join(csum.split())[:200])
        tail = text(b, "#lab-tail")
        ok("Against the same size sent alone, the median packet loses" in tail,
           "the line about the run has its second line against the same sizes sent alone: %s" % tail.split("\n")[-1][:160])

        # the stage 11 core on the lab's compact journey: its modules, T1 and T2, and stepping
        name = choose("50", "fast")
        pick("p99.9")
        has = b.js("document.querySelector('#lab-journey').textContent.indexOf('fast_echo_rx') >= 0")
        marks = b.js("Array.prototype.map.call(document.querySelectorAll('#lab-journey .jr-mark'), function(e){return e.textContent})")
        cap0 = b.js("document.querySelector('#lab-journey .jr-cap1').textContent")
        b.js("document.querySelector('#lab-journey [data-j=step]').click()")
        time.sleep(1.5)
        cap1 = b.js("document.querySelector('#lab-journey .jr-cap1').textContent")
        ok(has and len(marks) >= 2 and cap1 != cap0,
           "the lab's journey switches to the stage 11 core (fast_echo_rx, marks %s) and steps on" % marks)
        sentence = text(b, "#lab-sentence")
        ok("the same as the median 64-byte packet of this run" in sentence and "sent alone" in sentence,
           "%s, p99.9: %s" % (name, sentence[:200]))

        # the journey under "How this is measured", both cores, play and pause
        b.js("var d=document.querySelector('#lab-how-journey'); var p=d.closest('details'); if (p) p.open=true; d.scrollIntoView()")
        time.sleep(1.0)
        for core, module in (("baseline", "udp_checksum_gen"), ("fast", "fast_echo_tx")):
            b.js("var c=document.querySelector('#lab-how-journey .jr-core'); c.value='%s'; c.dispatchEvent(new Event('change'))" % core)
            time.sleep(1.0)
            has = b.js("document.querySelector('#lab-how-journey').textContent.indexOf('%s') >= 0" % module)
            cap0 = b.js("document.querySelector('#lab-how-journey .jr-cap1').textContent")
            b.js("document.querySelector('#lab-how-journey [data-j=step]').click()")
            time.sleep(1.5)
            cap1 = b.js("document.querySelector('#lab-how-journey .jr-cap1').textContent")
            b.js("document.querySelector('#lab-how-journey [data-j=play]').click()")
            time.sleep(0.5)
            playing = b.js("document.querySelector('#lab-how-journey [data-j=play]').textContent")
            b.js("document.querySelector('#lab-how-journey [data-j=play]').click()")
            time.sleep(0.5)
            paused = b.js("document.querySelector('#lab-how-journey [data-j=play]').textContent")
            ok(has and cap1 != cap0 and playing == "Pause" and paused == "Play",
               "How this is measured: the journey of the %s core (%s) steps on, plays and pauses" % (core, module))
        errors = b.console_errors()
        ok(not errors, "no console errors" + ("" if not errors else ": " + errors[0]))
        ok(not server.runs_left(), "no run folders left behind")
    finally:
        if b:
            b.close()
        server.stop()
    return ok.done()


if __name__ == "__main__":
    sys.exit(main())
