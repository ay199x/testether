#!/usr/bin/env python3
"""The lesson view: every lesson in the browser at 1280 and 800 px. Every timing diagram must be
drawn with no bus label dropped for lack of room, and the page must give no console error.

    python tests/browser/lesson_view.py                 every problem
    python tests/browser/lesson_view.py crc             problems whose id contains "crc"
    python tests/browser/lesson_view.py --shots DIR     also save a picture of every diagram
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H  # noqa: E402
from eb import problems as probmod  # noqa: E402

sys.path.insert(0, os.path.join(H.ROOT, "tests"))
import lint_problems as lint  # noqa: E402

# what the site's parser (static/js/wave.js) makes of each wave block on the page
PARSED_JS = ("Array.prototype.map.call(document.querySelectorAll('.lesson-wave'), function(e){"
             "var p = window.EBWaveText.parse(e.getAttribute('data-src'));"
             "return [p.errors.length, Math.round(p.wave.end / p.wave.cycleUnits), p.wave.signals.length];})")


def parsed_py(lesson):
    """The same three numbers from the lint's parser (tests/lint_problems.py)."""
    out = []
    for block in lint.wave_blocks(lesson):
        sigs, columns, errs = lint.parse_wave(block)
        out.append([len(errs), max(1, columns), len(sigs)])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="?", default=None)
    ap.add_argument("--port", type=int, default=8061)
    ap.add_argument("--shots", default=None)
    args = ap.parse_args()
    stages, _ = probmod.load_all()
    ids = [p.id for st in stages for p in st["problems"] if not args.only or args.only in p.id]
    waves_in = {p.id: p.part("lesson").count("```wave") for st in stages for p in st["problems"]}
    lessons = {p.id: p.part("lesson") for st in stages for p in st["problems"]}
    ok = H.Checks("lesson view")
    server = H.Server(args.port)
    try:
        for width in (1280, 800):
            b = H.Browser(width, 900, port=9381 + (1 if width == 800 else 0))
            ok.browser = b
            ok.shown = 0
            try:
                for pid in ids:
                    opened = H.open_problem(b, server, pid)
                    n = b.js("document.querySelectorAll('.lesson-wave').length")
                    drawn = b.js("Array.prototype.filter.call(document.querySelectorAll('.lesson-wave canvas'), function(c){return c.width > 0;}).length")
                    dropped = b.js("Array.prototype.reduce.call(document.querySelectorAll('.lesson-wave'), function(s, e){return s + Number(e.getAttribute('data-dropped')||0);}, 0)")
                    bad = b.js("document.querySelectorAll('.wave-error').length")
                    # a box never wider than its column; in a narrow column the plot keeps the
                    # width its labels need and the box scrolls sideways
                    wide = b.js("Array.prototype.filter.call(document.querySelectorAll('.lesson-wave'), function(e){"
                                "return e.getBoundingClientRect().width > e.parentElement.getBoundingClientRect().width + 0.5;}).length")
                    scrolls = b.js("Array.prototype.filter.call(document.querySelectorAll('.lesson-wave'), function(e){"
                                   "return e.scrollWidth > e.clientWidth + 1;}).length")
                    ok(opened and n == waves_in[pid] and drawn == n and not dropped and not bad and not wide,
                       "%s at %d px: %d of %d diagram(s) drawn, %d label(s) dropped, %d wider than the column%s" % (
                           pid, width, drawn, waves_in[pid], dropped, wide,
                           ", %d scroll(s) sideways" % scrolls if scrolls else ""))
                    if n and width == 1280:
                        js, py = b.js(PARSED_JS), parsed_py(lessons[pid])
                        ok(js == py, "%s: the lint parses its diagrams as the site does (errors, cycles, signals: %s)" % (
                            pid, js if js == py else "site %s, lint %s" % (js, py)))
                    if args.shots:
                        os.makedirs(args.shots, exist_ok=True)
                        for i in range(n):
                            b.js("document.querySelectorAll('.lesson-wave')[%d].scrollIntoView({block:'center'})" % i)
                            time.sleep(0.2)
                            b.shot(os.path.join(args.shots, "%s-wave%d-%d.png" % (pid, i + 1, width)))
                errors = b.console_errors()
                ok(not errors, "no console errors at %d px" % width + ("" if not errors else ": " + errors[0]))
            finally:
                b.close()
    finally:
        server.stop()
    return ok.done()


if __name__ == "__main__":
    sys.exit(main())
