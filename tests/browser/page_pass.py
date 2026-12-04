#!/usr/bin/env python3
"""The page pass: every page, and the problem page end to end, in a headless Chrome.

    python tests/browser/page_pass.py --sim iverilog --width 1280 [--synth] [--shots DIR]

Starts its own site server on a throwaway workspace. Needs Chrome (see cdp.py) and the simulator
named by --sim (found as the site finds it: the machine's settings, PATH, the usual install places)."""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402
from eb import problems as probmod  # noqa: E402

PID = "11-arbiter"            # clocked, with a uses: tab
NEXT = "12-arbiter-block"     # extends it: Copy my testbench from...
MANY = "07-udp-complete"      # the most used designs: 21 read-only tabs
# room the editor must give at rest (milestone M5): lines and columns at each window size
ROOM = {(1280, 800): (30, 90), (1920, 1080): (45, 110)}


def check_room(ok, b, server, label):
    """The editor's room at rest, on the Design and the Testbench tab, at the window's size."""
    want = ROOM[(b.w, b.h)]
    for which in ("design", "tb"):
        H.tab(b, which)
        r = H.editor_room(b)
        ok(r["lines"] >= want[0] and r["cols"] >= want[1],
           "%s at %dx%d, %s tab: %d lines and %d columns at rest (at least %d and %d)" % (
               label, b.w, b.h, which, r["lines"], r["cols"], want[0], want[1]))
    H.tab(b, "design")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="iverilog", choices=["iverilog", "xsim"])
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--port", type=int, default=8031)
    ap.add_argument("--synth", action="store_true")
    ap.add_argument("--shots", default=None)
    args = ap.parse_args()
    _, by_id = probmod.load_all()
    prob = by_id[PID]
    ok = H.Checks("page pass, %s at %d px" % (args.sim, args.width))
    server = H.Server(args.port + (1 if args.sim == "xsim" else 0) + (10 if args.width < 1000 else 0), sim=args.sim)
    label = server.api("/api/state")["sim_label"]
    b = None
    split = args.width >= 1000

    def shot(name):
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            b.shot(os.path.join(args.shots, "page-%dx%d-%s-%s.png" % (b.w, b.h, args.sim, name)))

    try:
        b = H.Browser(width=args.width, height=800, port=9350 + args.port % 100)
        ok.browser = b
        b.go(server.base + "#/", wait=0.6)
        b.wait_for("document.readyState === 'complete' && /Getting started/.test(document.body.innerText)", 20)
        ok(label.startswith({"iverilog": "Icarus Verilog ", "xsim": "Vivado xsim "}[args.sim]) and any(c.isdigit() for c in label),
           "the site runs on %s, and knows its version" % label)
        ok(label in b.js("document.body.innerText") and not b.js("!!document.querySelector('#sim-menu')"),
           "the home page names the simulator, and there is no simulator menu")
        for route, words in (("#/", "Getting started"), ("#/problems", "Problem sets"),
                             ("#/keys", "Keyboard"), ("#/search/fifo", "Search results")):
            b.go(server.base + route, wait=0.5)
            ok(words in (b.js("document.body.innerText") or ""), "page %s draws" % route)
        ok(b.js("document.querySelector('#tree-btn').hidden"), "the Problems button is hidden off the problem page")
        state = server.api("/api/state")
        num = {p["id"]: p["number"] for st in state["stages"] for p in st["problems"]}
        title = {p["id"]: p["title"] for st in state["stages"] for p in st["problems"]}
        b.go(server.base + "#/problems", wait=0.5)
        ok(("%d. %s" % (num[PID], title[PID])) in b.js("document.body.innerText"),
           "the problem sets name each problem with its number (%d. %s)" % (num[PID], title[PID]))

        # ---- the problem page ---------------------------------------------------------------
        # positions kept by the old layout are dropped once, so that everyone gets the new defaults
        b.js("localStorage.setItem('eb-split', '0.6'); localStorage.setItem('eb-editor', '0.8')")
        H.open_problem(b, server, PID)
        b.js("location.reload()")
        time.sleep(1.0)
        b.wait_for("!!document.querySelector('#ed-host .CodeMirror')", 20)
        time.sleep(0.4)
        ok(b.js("localStorage.getItem('eb-split') === null && localStorage.getItem('eb-editor') === null"),
           "divider positions from the old layout are dropped")
        head = "%d. %s" % (num[PID], title[PID])
        ok(b.js("document.querySelector('h1.title').innerText").startswith(head) and b.js("document.title").startswith(head),
           "the heading and the browser tab carry the number: %s" % b.js("document.title"))
        strip = b.js("document.querySelector('.strip').innerText")
        ok(("%d. " % (num[PID] - 1)) in strip and ("%d. %s" % (num[NEXT], title[NEXT])) in strip,
           "previous and next carry their numbers")
        read = b.js("JSON.stringify(document.querySelector('#pane-read').getBoundingClientRect())")
        code = b.js("JSON.stringify(document.querySelector('#pane-code').getBoundingClientRect())")
        import json
        read, code = json.loads(read), json.loads(code)
        if split:
            ok(read["right"] <= code["left"] and abs(read["top"] - code["top"]) < 2 and read["height"] > 500,
               "split view: reading on the left, code on the right, full height")
            ok(b.js("document.querySelector('#btn-row').getBoundingClientRect().height < 60"),
               "the four buttons sit on one row")
            ok(b.js("getComputedStyle(document.querySelector('#div-v')).display !== 'none'"), "the divider between the panes shows")
            ok(read["width"] <= 0.40 * args.width + 1 and code["width"] > read["width"],
               "by default the reading pane takes at most 40%% of the width (%d px) and the code pane more (%d px)" % (
                   read["width"], code["width"]))
            room = H.editor_room(b)
            ok(room["area"] is None and b.js("document.querySelector('#div-h').hidden"),
               "at rest the result takes no room and its divider is hidden")
            ok(room["host"]["bottom"] > room["code"]["bottom"] - 70,
               "at rest the editor runs down to the buttons at the bottom of the pane")
            ok(room["size"] == "12px" and room["line"] == "18px", "the editor's code is 12px on 18px lines (%s / %s)" % (
                room["size"], room["line"]))
            ok(b.js("getComputedStyle(document.querySelector('.doc pre')).fontSize") == "15px",
               "code in the lesson keeps its size")
            if args.width == 1280:
                for w, hgt in ((1280, 800), (1920, 1080)):
                    b.size(w, hgt)
                    time.sleep(0.5)
                    check_room(ok, b, server, PID)
                    shot("1-rest")
                for w, hgt in ((1280, 800), (1920, 1080)):
                    b.size(w, hgt)
                    H.open_problem(b, server, MANY)
                    check_room(ok, b, server, MANY + " (21 read-only tabs)")
                    ok(b.js("document.querySelector('.tabbar').getBoundingClientRect().height < 45"),
                       "%s at %dx%d: the tab row stays one row high and scrolls sideways" % (MANY, w, hgt))
                b.size(1280, 800)
                H.open_problem(b, server, PID)
        else:
            ok(code["top"] >= read["bottom"] - 1, "stacked below 1000 px: reading first, then the code")
            ok(b.js("getComputedStyle(document.querySelector('#div-v')).display === 'none'"), "no dividers when stacked")
        shot("1-reading")
        ok(b.js("getComputedStyle(document.querySelector('#ed-host .CodeMirror')).fontFamily.indexOf('Roboto Mono') === 1"),
           "the editor uses Roboto Mono")
        b.js("document.querySelector('#code-box').scrollIntoView({block: 'start'})")
        time.sleep(0.2)
        shot("1b-design-tab")
        tabs = b.js("Array.prototype.map.call(document.querySelectorAll('.tabbar [role=tab]'), function(t){return t.innerText})")
        ok(len(tabs) == 3 and tabs[0].startswith("Design") and tabs[1].startswith("Testbench") and "read only" in tabs[2],
           "tabs: Design, Testbench and one read-only tab for the used design (%s)" % " | ".join(tabs))
        ok(H.editor_get(b) == prob.part("starter design"), "the Design tab holds the starter design")
        H.tab(b, "tb")
        ok(probmod.is_shell(H.editor_get(b)), "the Testbench tab holds the bare shell")
        ok("TEST PASSED" in b.js("document.querySelector('#tab-note').innerText") and
           not b.js("document.querySelector('#copy-tb').hidden"), "the contract line and Copy my testbench show on the Testbench tab")
        b.js("document.querySelector('#code-box').scrollIntoView({block: 'start'})")
        time.sleep(0.2)
        shot("2-testbench-tab")
        H.tab(b, "use0")
        ok(b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.getOption('readOnly')") and
           b.js("document.querySelector('#reset-tab').hidden"), "the used design is read only, with no Reset")
        H.tab(b, "tb")

        ok(not b.js("!!document.querySelector('#btn-grade')") and
           b.js("Array.prototype.map.call(document.querySelectorAll('#btn-row button.go'), function(x){return x.innerText}).join('|')")
           == "Submit design|Synthesize|Run my testbench", "three buttons: Submit design, Synthesize, Run my testbench")
        ok(H.click_wait(b, "#btn-run") and H.status(b) == "Simulation Error", "Run on the shell stops at the time limit")
        lines = H.verdict_lines(b)
        ok("bare shell" in lines[1], "and the line under it says there is nothing to grade yet: %s" % lines[1])

        # a testbench that does not compile: its errors, each a link to its line
        H.editor_set(b, "module tb;\nreg a;\ninitial a = ;\nendmodule\n")
        ok(H.click_wait(b, "#btn-run") and H.status(b) == "Compile Error", "a testbench that does not compile: Compile Error")
        ok("does not compile" in H.verdict_lines(b)[1], "and it is not graded")
        ok(b.js("!!document.querySelector('#res .err-link')"), "the errors are listed with their file and line")
        H.tab(b, "design")
        b.js("document.querySelector('#res .err-link').click()")
        time.sleep(0.4)
        want = b.js("Number(document.querySelector('#res .err-link').getAttribute('data-err-line'))")
        got = b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.getCursor().line + 1")
        ok(b.js("document.querySelector('#tab-tb').getAttribute('aria-selected')") == "true" and got == want,
           "a click on an error opens the Testbench tab with the cursor on line %s (%s)" % (want, got))

        # Stop ends a run that would go on for a long time
        H.editor_set(b, "module tb;\ninitial begin\n    while (1) begin end\nend\nendmodule\n")
        b.js("document.querySelector('#btn-run').click()")
        b.wait_for("!document.querySelector('#btn-stop').hidden", 20)
        time.sleep(1.5)
        b.js("document.querySelector('#btn-stop').click()")
        ok(b.wait_for("document.querySelector('#res').getAttribute('data-state') === 'stopped'", 30) and
           b.js("document.querySelector('#btn-stop').hidden") and not b.js("document.querySelector('#btn-run').disabled"),
           "Stop ends a run that would not finish on its own, and the buttons come back")
        ok(H.status(b) == "Stopped", "the result says it was stopped (%s)" % H.status(b))
        time.sleep(1.0)
        ok(not server.runs_left(), "a stopped run leaves no run folder behind")
        H.editor_set(b, prob.part("starter tb"))

        H.tab(b, "design")
        H.editor_set(b, "module arbiter (;\nendmodule\n")
        ok(H.click_wait(b, "#btn-submit") and H.status(b) == "Compile Error", "a compile error is reported")
        H.editor_set(b, prob.mutants[1][1])
        ok(H.click_wait(b, "#btn-submit") and H.status(b) == "Incorrect", "Submit: a planted bug is Incorrect")
        groups = b.js("Array.prototype.map.call(document.querySelectorAll('#res .wv-group span'), function(e){return e.textContent}).join(' ')")
        names = b.js("Array.prototype.map.call(document.querySelectorAll('#res .wv-name'), function(e){return e.textContent})")
        ok(groups == "Inputs Yours Ref" and names and names[-1] == "Mismatch", "the diagram shows Inputs, Yours, Ref and Mismatch")
        ok("first mismatch" in b.js("document.querySelector('#res').innerText"), "it says where the first mismatch is")
        loaded = b.js("Array.prototype.filter.call(Array.from(document.fonts), function(f){return f.status === 'loaded';})"
                      ".map(function(f){return f.family.replace(/\"/g, '');})")
        ok(all(f in loaded for f in ("Roboto", "Open Sans", "Roboto Mono", "Raleway")),
           "the four bundled fonts are in use: %s" % ", ".join(sorted(set(loaded))))
        if split:
            r = H.editor_room(b)
            share = r["area"]["height"] / r["code"]["height"] if r["area"] else 1
            ok(r["area"] is not None and share <= 0.40 + 0.005 and r["host"]["bottom"] <= r["area"]["top"],
               "with a result, the result opens at no more than 40%% of the pane (%.0f%%) and the editor keeps the rest" % (share * 100))
            shot("3-result")
            if args.width == 1280:
                b.size(1920, 1080)
                time.sleep(0.6)
                shot("3-result")
                b.size(1280, 800)
                time.sleep(0.6)
            b.js("document.querySelector('#res-close').click()")
            time.sleep(0.3)
            r2 = H.editor_room(b)
            ok(r2["area"] is None and r2["host"]["height"] > r["host"]["height"] + 100 and
               not b.js("document.querySelector('#res-show').hidden"),
               "Close the result gives the editor its room back (%d to %d px), and Show the result is offered" % (
                   r["host"]["height"], r2["host"]["height"]))
            b.js("document.querySelector('#res-show').click()")
            time.sleep(0.3)
            ok(H.editor_room(b)["area"] is not None, "Show the result opens it again")

            # Full window: the button, and Ctrl + Shift + F from inside the editor and outside it
            b.js("document.querySelector('#full-btn').click()")
            time.sleep(0.4)
            f = H.editor_room(b)
            ok(b.js("document.body.classList.contains('full-editor')") and f["code"]["top"] <= 1 and
               f["code"]["left"] <= 1 and f["code"]["width"] >= args.width - 1 and f["host"]["height"] > r["host"]["height"],
               "Full window gives the editor the whole window")
            shot("4-full")
            if args.width == 1280:
                b.size(1920, 1080)
                time.sleep(0.6)
                shot("4-full")
                b.size(1280, 800)
                time.sleep(0.6)
            b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.focus()")
            H.chord(b, "f", 2 | 8)
            ok(not b.js("document.body.classList.contains('full-editor')") and
               b.js("document.querySelector('#pane-read').getBoundingClientRect().width") > 100,
               "Ctrl + Shift + F in the editor brings the page back")
            b.js("document.activeElement.blur(); document.body.focus()")
            H.chord(b, "f", 2 | 8)
            on = b.js("document.body.classList.contains('full-editor')")
            H.chord(b, "f", 2 | 8)
            ok(on and not b.js("document.body.classList.contains('full-editor')"),
               "Ctrl + Shift + F outside the editor works both ways too")

            # A- and A+: remembered, never under 12 px
            ok(b.js("document.querySelector('#font-dn').disabled"), "A- is off at 12 px")
            b.js("document.querySelector('#font-up').click()")
            time.sleep(0.2)
            ok(H.editor_room(b)["size"] == "13px", "A+ makes the code larger")
            b.js("location.reload()")
            time.sleep(1.0)
            b.wait_for("!!document.querySelector('#ed-host .CodeMirror')", 20)
            time.sleep(0.4)
            ok(H.editor_room(b)["size"] == "13px", "the size is remembered across a reload")
            b.js("document.querySelector('#font-dn').click()")
            time.sleep(0.2)
            ok(H.editor_room(b)["size"] == "12px", "A- brings it back to 12 px")
            H.tab(b, "design")
            ok(H.click_wait(b, "#btn-submit") and H.status(b) == "Incorrect", "Submit again after the reload")
        b.js("document.querySelector('#res .timingbox').scrollIntoView({block: 'start'})")
        time.sleep(0.3)
        shot("3b-wrong-submit")

        # the solution, copied into the tabs
        b.js("document.querySelector('[data-act=solution]').click()")
        b.wait_for("!document.querySelector('#ask-solution').hidden", 10)
        b.js("document.querySelector('#ask-solution [data-ask=yes]').click()")
        ok(b.wait_for("!!document.querySelector('#sol-design .CodeMirror')", 10), "the solution opens, read only")
        for which in ("design", "tb"):
            b.js("document.querySelector('[data-act=copy][data-which=%s]').click()" % which)
            b.wait_for("!document.querySelector('#ask-solution').hidden", 10)
            b.js("document.querySelector('#ask-solution [data-ask=yes]').click()")
            time.sleep(0.3)
            want = prob.part("solution design" if which == "design" else "solution tb")
            ok(H.editor_get(b) == want and b.js("document.querySelector('#tab-%s').getAttribute('aria-selected')" % which) == "true",
               "Copy into the %s tab fills it and shows it" % ("Design" if which == "design" else "Testbench"))
        time.sleep(1.5)       # autosave
        saved = server.api("/api/problem?id=" + PID)
        ok(saved["design"] == prob.part("solution design") and saved["tb"] == prob.part("solution tb"),
           "both copies were saved, the one made while its tab was closed too")
        H.tab(b, "design")
        ran_on = " on %s in " % label
        ok(H.click_wait(b, "#btn-submit") and H.status(b) == "Success!", "Submit: the solution is accepted")
        ok("no mismatch" in b.js("document.querySelector('#res').innerText"), "and the diagram has no mismatch")
        ok(ran_on in b.js("document.querySelector('#res').innerText"), "Submit names the simulator and its version")
        # Run my testbench: the result first, the grading under it; on xsim each row takes seconds,
        # so the page shows the learner's result while the grading still runs
        b.js("window.__eb_early = false; window.__eb_watch = setInterval(function(){ var r = document.querySelector('#res');"
             " var y = document.querySelector('#run-yours'); if (r && r.getAttribute('data-state') === 'running' && y &&"
             " y.innerText.trim().length > 0) window.__eb_early = true; }, 20)")
        ok(H.click_wait(b, "#btn-run") and H.status(b) == "TEST PASSED", "Run: the model testbench passes the design")
        b.js("clearInterval(window.__eb_watch)")
        if args.sim == "xsim":
            ok(b.js("window.__eb_early"), "the first result is on the page before the grading has finished")
        lines = H.verdict_lines(b)
        n = len(prob.mutants)
        ok("accepts the reference design: yes" in lines[1] and ("catches %d of %d" % (n, n)) in lines[1],
           "the verdict's second line: %s" % lines[1])
        caught = b.js("document.querySelectorAll('#run-grade li b').length")
        ok(caught == n + 1 and "Caught" in b.js("document.querySelector('#run-grade').innerText"),
           "one row for the reference design and one per planted bug (%d)" % caught)
        ok(ran_on in b.js("document.querySelector('#res').innerText"), "Run names the simulator and its version")
        item = [p for st in server.api("/api/state")["stages"] for p in st["problems"] if p["id"] == PID][0]
        ok(item["tb_ok"], "the testbench mark turns green")
        b.js("document.querySelector('.hint [data-act=hint]').click()")
        ok(b.wait_for("!document.querySelector('.hint .hint-body').hidden", 10), "the first hint opens")

        if split:
            before = b.js("document.querySelector('#pane-read').style.flexBasis")
            b.js("document.querySelector('#div-v').focus()")
            b.key("ArrowRight", "ArrowRight")
            after = b.js("document.querySelector('#pane-read').style.flexBasis")
            ok(float(after.rstrip("%")) > float(before.rstrip("%")), "the divider moves with the arrow keys (%s to %s)" % (before, after))
            h0 = b.js("document.querySelector('#ed-host').offsetHeight")
            b.js("document.querySelector('#div-h').focus()")
            b.key("ArrowDown", "ArrowDown")
            h1 = b.js("document.querySelector('#ed-host').offsetHeight")
            ok(h1 > h0, "the divider over the result moves with the arrow keys: the editor grows (%d to %d px)" % (h0, h1))
            b.js("document.querySelector('#div-h').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")
            ok(abs(b.js("document.querySelector('#ed-host').offsetHeight") - h0) <= 2,
               "a double click puts the divider over the result back")
            b.key("ArrowDown", "ArrowDown")
            kept_res = b.js("localStorage.getItem('eb-result-share')")
            b.js("document.querySelector('#div-v').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")
            ok(abs(float(b.js("document.querySelector('#pane-read').style.flexBasis").rstrip("%")) - 38) < 0.01,
               "a double click puts the divider between the panes back (38%)")
            b.js("document.querySelector('#div-v').focus()")
            b.key("ArrowRight", "ArrowRight")
            kept_read = b.js("document.querySelector('#pane-read').style.flexBasis")
            b.js("location.reload()")
            time.sleep(1.5)
            b.wait_for("!!document.querySelector('#ed-host .CodeMirror')", 20)
            time.sleep(0.4)
            ok(b.js("document.querySelector('#pane-read').style.flexBasis") == kept_read and
               b.js("localStorage.getItem('eb-result-share')") == kept_res and
               b.js("document.querySelector('#result-area').hidden"),
               "positions are remembered across a reload (%s, result share %s), and the result starts closed" % (kept_read, kept_res))
            b.js("document.querySelector('#div-v').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")

        b.js("document.querySelector('#tree-btn').click()")
        time.sleep(0.3)
        ok(not b.js("document.querySelector('#tree-drawer').hidden") and
           b.js("!!document.querySelector('#tree-drawer .prob.current')"), "the Problems button opens the tree at this problem")
        b.key("Escape")
        time.sleep(0.2)
        ok(b.js("document.querySelector('#tree-drawer').hidden"), "Esc closes the tree")

        # ---- the next problem: Copy my testbench from... -----------------------------------
        H.open_problem(b, server, NEXT)
        H.tab(b, "tb")
        b.js("document.querySelector('#copy-tb').click()")
        ok(b.wait_for("!document.querySelector('#pick-tb').hidden && !!document.querySelector('#pick-tb [data-from]')", 10),
           "Copy my testbench from... lists the earlier problem")
        b.js("document.querySelector('#pick-tb [data-from]').click()")
        b.wait_for("!document.querySelector('#ask-code').hidden", 10)
        b.js("document.querySelector('#ask-code [data-ask=yes]').click()")
        ok(b.wait_for("document.querySelector('#ed-host .CodeMirror').CodeMirror.getValue().indexOf('dut_rr') >= 0", 10),
           "the learner's own testbench is copied in")
        b.js("document.querySelector('#reset-tab').click()")
        b.wait_for("!document.querySelector('#ask-code').hidden", 10)
        b.js("document.querySelector('#ask-code [data-ask=yes]').click()")
        ok(b.wait_for("document.querySelector('#ed-host .CodeMirror').CodeMirror.getValue().indexOf('module tb;') === 0", 10),
           "Reset acts on the open tab: the testbench is the shell again")
        H.tab(b, "design")
        ok(H.editor_get(b) == by_id[NEXT].part("starter design"), "and the Design tab was left alone")

        if args.synth:
            H.open_problem(b, server, PID)
            ok(H.click_wait(b, "#btn-synth", timeout=900) and H.status(b) == "Synthesized", "Synthesize reports")
            shot("4-synth")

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
