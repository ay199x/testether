#!/usr/bin/env python3
"""The keyboard pass: the site with the keyboard alone, using real key events so that the focus
really moves.

    python tests/browser/keyboard_pass.py [--sim iverilog]
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402

PID = "03-generate-loops"
CODES = {"Tab": 9, "Enter": 13, "Escape": 27, "s": 83, "f": 70, "ArrowLeft": 37, "ArrowRight": 39, "ArrowDown": 40}


def key(b, k, mods=0):
    p = {"key": k, "code": "Key" + k.upper() if len(k) == 1 else k, "windowsVirtualKeyCode": CODES[k],
         "nativeVirtualKeyCode": CODES[k], "modifiers": mods}
    if k == "Enter" and not mods:
        p["text"] = "\r"
    b.call("Input.dispatchKeyEvent", type="keyDown", **p)
    b.call("Input.dispatchKeyEvent", type="keyUp", **{x: y for x, y in p.items() if x != "text"})
    time.sleep(0.12)


def active(b):
    return b.js("(function(){var e=document.activeElement; if(!e) return ''; return e.tagName.toLowerCase() + '|' + "
                "(e.id||'') + '|' + (e.getAttribute('href')||'') + '|' + (e.getAttribute('role')||'') + '|' + "
                "(e.getAttribute('aria-label')||e.textContent||'').trim().slice(0,50);})()") or ""


def settle(b, test, timeout=3.0):
    """The active element once `test` holds for it, or the last one seen after `timeout`."""
    t0 = time.time()
    a = active(b)
    while not test(a) and time.time() - t0 < timeout:
        time.sleep(0.1)
        a = active(b)
    return a


def tab_until(b, test, limit=300, shift=False):
    for _ in range(limit):
        key(b, "Tab", 8 if shift else 0)
        a = active(b)
        if test(a):
            return a
    return None


def editor_value(b):
    return b.js("document.querySelector('#ed-host .CodeMirror').CodeMirror.getValue()")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="iverilog", choices=["iverilog", "xsim"])
    ap.add_argument("--port", type=int, default=8051)
    args = ap.parse_args()
    ok = H.Checks("keyboard pass")
    server = H.Server(args.port, sim=args.sim)
    b = None
    try:
        b = H.Browser(1280, 800, port=9371)
        ok.browser = b
        b.go(server.base + "?k=1#/", 1.0)
        first = tab_until(b, lambda a: True, 1)
        ok(first and "EtherBits" in first, "the first Tab lands on the site name")
        a = tab_until(b, lambda a: "Problem Set" in a, 6)
        ok(a, "Tab reaches the Problem Set menu")
        key(b, "Enter")
        ok("Browse problem sets" in settle(b, lambda a: "Browse problem sets" in a),
           "Enter opens the menu and focuses its first item")
        key(b, "Escape")
        ok("Problem Set" in settle(b, lambda a: "Problem Set" in a), "Esc closes the menu and gives the focus back")
        key(b, "Enter")
        settle(b, lambda a: "Browse problem sets" in a)
        key(b, "Enter")
        ok(b.wait_for("location.hash === '#/problems'", 5), "Enter on Browse problem sets opens the problem sets")
        time.sleep(0.5)
        a = tab_until(b, lambda a: ("#/p/" + PID) in a, 150)
        ok(a, "Tab reaches a problem link")
        key(b, "Enter")
        b.wait_for("!!document.querySelector('#ed-host .CodeMirror')", 20)
        time.sleep(0.5)
        ok(b.js("location.hash") == "#/p/" + PID, "Enter opens the problem")

        # from the top of the page, as after following a link to it
        b.go(server.base + "?k=2#/p/" + PID, 1.0)
        b.wait_for("!!document.querySelector('#ed-host .CodeMirror')", 20)
        a = tab_until(b, lambda a: "|tree-btn|" in a, 5)
        ok(a, "Tab from the top reaches the Problems button in the bar")
        key(b, "Enter")
        time.sleep(0.3)
        ok(not b.js("document.querySelector('#tree-drawer').hidden") and "#/p/" + PID in active(b),
           "Enter opens the problem tree with the focus on this problem")
        key(b, "Escape")
        time.sleep(0.2)
        ok(b.js("document.querySelector('#tree-drawer').hidden") and "|tree-btn|" in active(b),
           "Esc closes the tree and gives the focus back")

        a = tab_until(b, lambda a: "|div-v|" in a, 300)
        ok(a, "Tab reaches the divider between the panes")
        before = b.js("parseFloat(document.querySelector('#pane-read').style.flexBasis)")
        key(b, "ArrowLeft")
        key(b, "ArrowLeft")
        ok(b.js("parseFloat(document.querySelector('#pane-read').style.flexBasis)") < before,
           "the arrow keys move it")
        a = tab_until(b, lambda a: "|tab|" in a, 5)
        ok(a and "Design" in a, "Tab reaches the open tab, Design")
        key(b, "ArrowRight")
        ok("Testbench" in active(b) and b.js("document.querySelector('#tab-tb').getAttribute('aria-selected')") == "true",
           "the right arrow opens the Testbench tab")
        key(b, "ArrowLeft")
        ok("Design" in active(b) and b.js("document.querySelector('#tab-design').getAttribute('aria-selected')") == "true",
           "the left arrow goes back to Design")
        a = tab_until(b, lambda a: "Design code" in a, 10)
        ok(a, "Tab reaches the editor")
        before = editor_value(b)
        key(b, "Tab")
        after = editor_value(b)
        ok(after != before and "Design code" in active(b), "Tab inside the editor indents and keeps the focus")
        b.call("Input.insertText", text="// typed with the keyboard\n")
        key(b, "s", 2)
        time.sleep(0.8)
        saved = server.api("/api/problem?id=" + PID)["design"]
        ok("typed with the keyboard" in saved, "Ctrl+S saves")
        key(b, "f", 2 | 8)
        time.sleep(0.3)
        full = b.js("document.body.classList.contains('full-editor')") and "Design code" in active(b)
        key(b, "f", 2 | 8)
        time.sleep(0.3)
        ok(full and not b.js("document.body.classList.contains('full-editor')") and "Design code" in active(b),
           "Ctrl+Shift+F gives the editor the whole window and brings the page back, the focus kept")
        key(b, "Escape")
        key(b, "Tab")
        a = active(b)
        ok("btn-submit" in a, "Esc then Tab leaves the editor for Submit design")
        key(b, "Enter")
        done = b.wait_for("/Status: (Incorrect|Success|Compile)/.test(document.querySelector('#res').innerText)", 120)
        ok(done, "Enter on Submit design runs it")
        a = tab_until(b, lambda a: "|div-h|" in a, 10)
        ok(a, "Tab reaches the divider over the result")
        h0 = b.js("document.querySelector('#ed-host').offsetHeight")
        key(b, "ArrowDown")
        ok(b.js("document.querySelector('#ed-host').offsetHeight") > h0, "the arrow keys move it")
        a = tab_until(b, lambda a: "Design code" in a, 30, shift=True)
        ok(a, "Shift+Tab goes back to the editor")
        key(b, "Enter", 2)
        done = b.wait_for("/Run my testbench/.test(document.querySelector('#res').innerText) && /Status:/.test(document.querySelector('#res').innerText) && document.querySelector('#res').getAttribute('data-state') !== 'running' && !/Status: Running/.test(document.querySelector('#res').innerText)", 300)
        ok(done, "Ctrl+Enter in the editor runs the testbench")
        key(b, "Escape")
        a = tab_until(b, lambda a: a.startswith("button") and "Hint..." in a, 300, shift=True)
        ok(a, "Shift+Tab reaches the first hint")
        key(b, "Enter")
        time.sleep(0.8)
        ok(b.js("!document.querySelector('.hint .hint-body').hidden"), "Enter opens the hint")
        a = tab_until(b, lambda a: "Show solution" in a, 80)
        ok(a, "Tab reaches Show solution")
        key(b, "Enter")
        time.sleep(0.5)
        ok("Show the solution" in active(b), "the question is asked in the page, with the focus on its answer")
        key(b, "Enter")
        time.sleep(1)
        ok(b.js("!!document.querySelector('#sol-design .CodeMirror')"), "Enter shows the solution")
        a = tab_until(b, lambda a: "Reference design, read only" in a, 40)
        ok(a, "Tab reaches the read-only solution")
        key(b, "Tab")
        ok("Copy into the Design tab" in active(b), "Tab moves on from a read-only editor without Esc")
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
