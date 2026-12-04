#!/usr/bin/env python3
"""The pages that show the whole core, in a headless Chrome: the stack map, the packet walk (a real
trace of the reference core), the latency lab and the export button.

    python tests/browser/core_pass.py --sim iverilog [--shots DIR]

Starts its own site server on a throwaway workspace. Needs Chrome and the simulator named by --sim."""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

LAT = "\n".join("LAT %d %d %d %d" % (n, 64 if n % 2 else 1500, n * 100000000, n * 100000000 + (900 + n) * 1000)
                for n in range(1, 41))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="iverilog", choices=["iverilog", "xsim"])
    ap.add_argument("--port", type=int, default=8071)
    ap.add_argument("--shots", default=None)
    args = ap.parse_args()
    ok = H.Checks("core pages, %s" % args.sim)
    server = H.Server(args.port + (1 if args.sim == "xsim" else 0), sim=args.sim)
    b = None

    def shot(name, w=1280):
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            b.shot(os.path.join(args.shots, "core-%d-%s.png" % (w, name)), full=True)

    try:
        b = H.Browser(1280, 900, port=9360 + (1 if args.sim == "xsim" else 0))
        ok.browser = b
        b.go(server.base + "#/stack", wait=1.0)
        b.js("location.reload()")
        time.sleep(1.2)
        ok(b.wait_for("document.querySelectorAll('#stack-map .map-mod').length >= 15", 20),
           "the stack map draws every module")
        links = b.js("document.querySelectorAll('#stack-map .map-link').length")
        stack = server.api("/static/data/stack.json")
        ok(links == len(stack["links"]), "and every link (%d)" % links)
        ok(not b.js("document.querySelector('#tree-btn').hidden"), "the Problems button is there on the core's pages")
        b.js("document.querySelector('#tree-btn').click()")
        time.sleep(0.3)
        ok(b.js("!!document.querySelector('#tree-drawer a[href=\"#/latency\"]')") and
           b.js("!!document.querySelector('#tree-drawer .prob.current a[href=\"#/stack\"]')"),
           "the problem tree lists the core's pages, this one marked")
        b.key("Escape")
        b.js("document.querySelector('[data-mod=\"arp\"]').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        time.sleep(0.3)
        info = b.js("document.querySelector('#map-info').innerText")
        ok("rtl/arp.v" in info and "Ports" in info and "Built in" in info and
           b.js("document.querySelectorAll('#map-info a[href^=\"#/p/\"]').length") >= 5,
           "clicking a module shows what it does, its ports, its problems (as links) and the real file")
        b.js("document.querySelector('[data-mod=\"udp_echo\"]').focus()")
        b.key("Enter", "Enter")
        time.sleep(0.3)
        ok("udp_echo" in b.js("document.querySelector('#map-info h3').innerText"), "Enter on a focused module opens it")
        shot("1-map")

        # the journey at the top: real modules, starts paused on step 1, steps on, switches core
        ok(b.wait_for("document.querySelectorAll('#stack-journey .jr-box').length >= 18", 10),
           "the journey draws the stage 10 core's modules, the PC, the cable and the PHY chip")
        ok("Step 1 of" in b.js("document.querySelector('#stack-journey .jr-count').innerText"), "it starts paused on step 1")
        b.js("document.querySelector('#stack-journey [data-j=step]').click()")
        time.sleep(0.3)
        ok("Step 2 of" in b.js("document.querySelector('#stack-journey .jr-count').innerText") and
           b.js("document.querySelector('#stack-journey .jr-cap1').innerText").strip() != "",
           "one step on moves the frame and changes the caption")
        waits = b.js("document.querySelectorAll('#stack-journey .jr-box.jr-wait').length")
        ok(waits == 3, "the three places where the stage 10 core holds a whole frame are marked (%d)" % waits)
        b.js("var c=document.querySelector('#stack-journey .jr-core'); c.value='fast'; c.dispatchEvent(new Event('change'))")
        time.sleep(0.3)
        ok(b.js("document.querySelectorAll('#stack-journey .jr-box.jr-wait').length") == 0 and
           b.js("!!document.querySelector('#stack-journey .jr-box[data-at=fast_echo_tx]')"),
           "the switch shows the stage 11 core, with no wait for a whole frame")

        # the state diagrams: drawn from stack.json, every wait marked
        b.js("document.querySelector('[data-mod=\"axis_gmii_tx\"]').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        time.sleep(0.3)
        ok(b.js("document.querySelectorAll('#fsm-box .fsm-state').length") == 7 and
           b.js("document.querySelectorAll('#fsm-box .fsm-kind-wire').length") >= 5,
           "axis_gmii_tx shows its state diagram: 7 states, each loop marked by what it waits for")
        shot("1b-fsm")
        b.js("var c=document.querySelector('#map-core'); c.value='fast'; c.dispatchEvent(new Event('change'))")
        time.sleep(0.3)
        ok(b.js("document.querySelectorAll('#stack-map .map-mod').length") == len(stack["fast"]["modules"]),
           "the stage 11 core's map draws its modules")
        b.js("document.querySelector('[data-mod=\"fast_echo_tx\"]').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        time.sleep(0.3)
        ok(b.js("document.querySelectorAll('#fsm-box .fsm-state').length") == 3, "and fast_echo_tx's state diagram")
        b.js("var c=document.querySelector('#map-core'); c.value='baseline'; c.dispatchEvent(new Event('change'))")
        time.sleep(0.3)

        # the Wiring view: generated from the code
        b.js("document.querySelector('[data-view=wiring]').click()")
        ok(b.wait_for("document.querySelectorAll('#wr-tree .wr-inst').length >= 40", 15),
           "the Wiring view draws the stage 10 core's instances (%s)" % b.js("document.querySelectorAll('#wr-tree .wr-inst').length"))
        checks = b.js("document.querySelector('#wr-checks').innerText")
        ok("Every module the stack map names is an instance here" in checks and "finds the same" in checks,
           "it says the stack map matches the hierarchy, and Vivado matches a plain reading")
        b.js("var x=document.querySelector('[data-path=\"udp_complete_inst\"]'); x.click()")
        time.sleep(0.3)
        ok("udp_complete" in b.js("document.querySelector('#wr-info').innerText") and
           "Ports" in b.js("document.querySelector('#wr-info').innerText"), "a click on a box shows its module and ports")
        shot("1c-wiring")
        b.js("var s=document.querySelector('#wr-design'); s.value='reference'; s.dispatchEvent(new Event('change'))")
        ref_boxes = b.wait_for("document.querySelectorAll('#wr-tree .wr-inst').length >= 40 || /No wiring/.test(document.querySelector('#wr-tree').innerText)", 15)
        ok(ref_boxes, "the switch shows the reference's example (or says it is not there)")
        b.js("document.querySelector('[data-view=map]').click()")
        time.sleep(0.3)

        # the packet walk: a real trace of the reference core
        b.js("document.querySelector('#walk-core').value = 'reference'")
        b.js("document.querySelector('#walk-run').click()")
        done = b.wait_for("!document.querySelector('#walk-ctl').hidden || /failed|did not|Error|error/.test(document.querySelector('#walk-busy').innerText)", 900, 1)
        note = b.js("document.querySelector('#walk-note').innerText + ' ' + document.querySelector('#walk-busy').innerText")
        ok(done and not b.js("document.querySelector('#walk-ctl').hidden"), "the trace runs and the walk is ready: %s" % note.strip()[:160])
        ok("Every link of the map was found" in note, "every link of the map was found in the reference core")
        n0 = b.js("Number(document.querySelector('#walk-pos').max)")
        for _ in range(40):
            b.js("document.querySelector('[data-w=step]').click()")
        time.sleep(0.2)
        busy = b.js("document.querySelectorAll('#stack-map .map-link.busy').length")
        strips = b.js("document.querySelectorAll('#walk-strips .byte').length")
        ok(n0 > 100 and busy >= 1 and strips > 10, "stepping lights the links and fills the strips (%d busy cycles)" % n0)
        b.js("document.querySelector('[data-mod=\"axis_gmii_rx\"]').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        time.sleep(0.3)
        b.js("var r=document.querySelector('#walk-pos'); r.value=Math.floor(r.max*0.2); r.dispatchEvent(new Event('input'))")
        time.sleep(0.3)
        lit = b.js("Array.prototype.map.call(document.querySelectorAll('#fsm-box .fsm-now'), function(g){return g.getAttribute('data-state')})")
        ok(len(lit) == 1, "the walk lights the state axis_gmii_rx is in (%s)" % lit)
        b.js("document.querySelector('#walk-speed').value = '50'")
        b.js("document.querySelector('#walk-play').click()")
        t0 = b.js("Number(document.querySelector('#walk-pos').value)")
        time.sleep(1.5)
        t1 = b.js("Number(document.querySelector('#walk-pos').value)")
        b.js("document.querySelector('#walk-play').click()")
        ok(t1 > t0 + 20, "Play moves on by itself (%d to %d) and Pause stops it" % (t0, t1))
        b.js("document.querySelector('#walk-pos').value = document.querySelector('#walk-pos').max; "
             "document.querySelector('#walk-pos').dispatchEvent(new Event('input'))")
        time.sleep(0.3)
        fields = b.js("Array.from(new Set(Array.from(document.querySelectorAll('#walk-strips .byte')).map(function(e){return e.className;})))")
        names = sorted(set(f.replace("byte ", "").replace(" now", "") for f in fields))
        ok(all(("f-" + n) in names for n in ("preamble", "sfd", "addresses", "ethertype", "ip", "udp", "payload", "arp", "fcs")),
           "at the end every link shows its last frame, its bytes coloured by field: %s" % ", ".join(names))
        shot("2-walk")

        # the latency lab: a stored run, its table and plots, a picked packet, a run of your own
        b.go(server.base + "#/latency", wait=1.0)
        ok(b.wait_for("document.querySelectorAll('#lab-scn option').length === 8", 15), "the latency lab lists the eight scenarios")
        b.js("var s=document.querySelector('#lab-scn'); s.value='alone'; s.dispatchEvent(new Event('change'))")
        time.sleep(0.5)
        b.js("var s=document.querySelector('#lab-var'); s.value='64'; s.dispatchEvent(new Event('change'))")
        ok(b.wait_for("/datagrams sent/.test(document.querySelector('#lab-runline').innerText)", 60),
           "the stored Alone run of 64 bytes loads: %s" % b.js("document.querySelector('#lab-runline').innerText")[:160])
        line = b.js("document.querySelector('#lab-runline').innerText")
        ok("100000 datagrams sent, 100000 answered, 0 lost" in line and "Vivado xsim" in line and "seed 1" in line,
           "it names its counts, simulator and seed")
        row = b.js("document.querySelector('#lab-table tr:nth-child(2)').innerText")
        ok("1850.0" in row and "1858.0" in row, "its table gives the least and the greatest: %s" % row.replace("\t", " | ")[:200])
        def coloured(sel):
            return b.js("(function(){var c=document.querySelector('%s'); var d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; var n=0; for (var i=0;i<d.length;i+=4) if (d[i+3]>0 && !(d[i]>240&&d[i+1]>240&&d[i+2]>240)) n++; return n;})()" % sel)
        # the size sweep reads every stored Alone run: it comes a few seconds after the rest
        ok(b.wait_for("/ns per byte/.test(document.querySelector('#lab-sweep-note').innerText)", 60), "the sweep states its slope: %s" % (
            b.js("document.querySelector('#lab-sweep-note').innerText")[:120]))
        ok(min(coloured("#lab-hist"), coloured("#lab-pct"), coloured("#lab-time"), coloured("#lab-sweep")) > 500,
           "the histogram, the percentile curve, delay against packet number and the size sweep are drawn")
        b.js("document.querySelector('[data-pick=slowest]').click()")
        ok(b.wait_for("/took 1858[.]0 ns/.test(document.querySelector('#lab-sentence').innerText)", 30),
           "picking the slowest packet gives its sentence: %s" % b.js("document.querySelector('#lab-sentence').innerText")[:140])
        ok(b.wait_for("document.querySelectorAll('#lab-journey .jr-time').length >= 15 && "
                      "document.querySelectorAll('#lab-modules tr').length >= 17", 30),
           "the journey carries every module's time, and the table beside it")
        shot("3-latency")
        b.js("var s=document.querySelector('#lab-over'); s.value='other'; s.dispatchEvent(new Event('change'))")
        ok(b.wait_for("document.querySelectorAll('#lab-table tr').length >= 3", 30), "the other core lays over the first")
        b.js("var s=document.querySelector('#lab-delay'); s.value='lf'; s.dispatchEvent(new Event('change'))")
        lf_least = "%.1f" % server.api("/api/lab/run?name=alone-64-baseline&delay=lf")["tables"][0]["least"]
        ok(b.wait_for("document.querySelector('#lab-table').innerText.indexOf(%s) >= 0" % json.dumps(lf_least), 30),
           "last in to first out is one control away: the least becomes %s ns (first in to first out less the frame's 64 byte times)" % lf_least)
        b.js("var s=document.querySelector('#lab-delay'); s.value='ff'; s.dispatchEvent(new Event('change'))")
        time.sleep(1.0)
        b.js("document.querySelector('#lat-name').value = 'pasted'")
        b.js("document.querySelector('#lat-text').value = %s" % json.dumps(LAT))
        b.js("document.querySelector('#lat-save').click()")
        ok(b.wait_for("/Kept 40 packets/.test(document.querySelector('#lat-saved').innerText)", 10), "pasted LAT lines are kept as a run of your own")
        ok(b.wait_for("document.querySelectorAll('#lat-runs tbody tr').length === 1", 10), "and listed")
        b.js("var s=document.querySelector('#lab-over'); s.value='own:pasted'; s.dispatchEvent(new Event('change'))")
        ok(b.wait_for("/your run pasted/.test(document.querySelector('#lab-table').innerText)", 30), "a run of your own lays over a stored run")
        # Open in the packet walk: the picked packet played again, with the same delay
        b.js("var s=document.querySelector('#lab-over'); s.value=''; s.dispatchEvent(new Event('change'))")
        time.sleep(1.0)
        b.js("document.querySelector('[data-pick=slowest]').click()")
        b.wait_for("/took 1858[.]0 ns/.test(document.querySelector('#lab-sentence').innerText) && !document.querySelector('#lab-walk').hidden", 30)
        b.js("document.querySelector('#lab-walk').click()")
        ok(b.wait_for("/to the femtosecond/.test(document.querySelector('#walk-note') ? document.querySelector('#walk-note').innerText : '')", 900, 1),
           "Open in the packet walk plays the packet again and finds the same delay: %s" % (
               b.js("(document.querySelector('#walk-note')||{}).innerText || (document.querySelector('#walk-busy')||{}).innerText || ''")[:200]))
        b.js("var r=document.querySelector('#walk-pos'); r.value=r.max; r.dispatchEvent(new Event('input'))")
        time.sleep(0.5)
        ok(b.js("document.querySelectorAll('.strip-picked').length") >= 1, "the strips mark the picked packet's frames")
        shot("4-replay")

        # export
        b.go(server.base + "#/stack", wait=1.0)
        b.wait_for("!!document.querySelector('#export-btn')", 10)
        b.js("document.querySelector('#export-btn').click()")
        ok(b.wait_for("/Wrote \\d+ designs/.test(document.querySelector('#export-note').innerText)", 30),
           "Export my core writes the designs: %s" % b.js("document.querySelector('#export-note').innerText")[:120])
        errors = b.console_errors()
        ok(not errors, "no console errors" + ("" if not errors else ": " + errors[0]))
    finally:
        if b:
            b.close()
        left = server.runs_left()
        server.stop()
    ok(not left, "no run folders left behind")
    return ok.done()


if __name__ == "__main__":
    sys.exit(main())
