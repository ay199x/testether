#!/usr/bin/env python3
"""Writes docs/journey.svg: the journey of one datagram through the stage 10 core, as on the stack
map page, looping by itself with plain SVG and CSS (no script), so that it also plays in the
README. Made from the same data as the page: static/data/journey.json and static/data/stack.json.

    python tools/make_journey_svg.py [--check]

--check compares the file with what the data give and fails when they differ (the gate's test
server runs it), so that the README never shows an older journey than the site."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "journey.svg")
STEP_S = 6.0           # seconds a step stays; the frame moves during the first 1.2 s of it
MOVE_S = 1.2
OFFSET, BOX = 260, (250, 40)
# the site's colours (docs/SITE_STYLE.md), written out: an SVG on its own has no stylesheet
COL = {"ink": "#222222", "box": "#999999", "grey": "#f9f9f9", "hint": "#f4f8ff", "here": "#b3e5fc",
       "bar": "#01579b", "wait": "#ffb300", "muted": "#555555", "fpga": "#fcfcfc",
       "f-preamble": "#e8e8e8", "f-sfd": "#c8c8c8", "f-addresses": "#ffe0b2", "f-ethertype": "#ffcc80",
       "f-ip": "#c5e1a5", "f-udp": "#b3e5fc", "f-payload": "#ffffff", "f-padding": "#f5f5f5", "f-fcs": "#ffcdd2"}
LABELS = {"preamble": "Pre", "sfd": "SFD", "addresses": "Eth", "ethertype": "T", "ip": "IP", "udp": "UDP",
          "payload": "hello world", "fcs": "FCS", "padding": "Pad"}
WIDTHS = {"preamble": 30, "sfd": 22, "addresses": 34, "ethertype": 14, "ip": 30, "udp": 36, "payload": 84, "fcs": 32, "padding": 28}


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def blocks(parts):
    out = []
    for p in parts:
        out += ["preamble", "sfd"] if p == "preamble" else ["addresses", "ethertype"] if p == "addresses" else [p]
    return out


def make():
    journey = json.load(open(os.path.join(ROOT, "static", "data", "journey.json"), encoding="utf-8"))
    stack = json.load(open(os.path.join(ROOT, "static", "data", "stack.json"), encoding="utf-8"))
    core = journey["cores"]["baseline"]
    steps = core["steps"]
    places = {m["id"]: (m["x"] + OFFSET, m["y"], BOX[0], BOX[1], m["title"], m.get("side", "")) for m in stack["modules"]}
    places["pc"] = (12, 300, 150, 120, "Your PC", "")
    places["cable"] = (172, 640, 120, 40, "Cable", "")
    places["phy_chip"] = (172, 700, 120, 26, "PHY chip", "")
    waits = {s["at"] for s in steps if s.get("wait")}
    total = STEP_S * len(steps)
    w, h = OFFSET + 910, 860

    def pct(t):
        return "%.3f%%" % (100.0 * t / total)

    def spot(s, width):
        x, y, bw, bh = places[s["at"]][:4]
        px = x + bw / 2 - width / 2
        py = y + 40 if s["at"] == "pc" else y - 22
        if s["at"] == "cable":
            py = y + 6 if s.get("side") == "tx" else y - 26
        return max(4, px), max(4, py)

    css = [".a{animation-duration:%.1fs;animation-iteration-count:infinite;animation-timing-function:linear;"
           "animation-fill-mode:both}" % total,
           "text{font-family:Roboto,'Segoe UI',Arial,sans-serif}.m{font-family:'Roboto Mono',Consolas,monospace}",
           ".still{opacity:0}@media (prefers-reduced-motion:reduce){.a{animation:none!important;opacity:0}.still{opacity:1}}"]
    body = []
    body.append('<rect x="%d" y="4" width="920" height="742" rx="6" fill="%s" stroke="%s"/>' % (OFFSET - 8, COL["fpga"], COL["box"]))
    body.append('<text x="%d" y="22" font-size="13" font-weight="700" fill="%s">FPGA: %s (the stage 10 core)</text>'
                % (OFFSET + 4, COL["muted"], esc(core["top"])))
    for pid, (x, y, bw, bh, title, side) in places.items():
        fill = COL["hint"] if side == "both" else "#ffffff" if pid == "pc" else COL["grey"]
        stroke = COL["bar"] if pid == "pc" else COL["box"]
        dash = ' stroke-dasharray="5 3" stroke-width="2"' if pid in waits else ""
        if pid in waits:
            stroke = COL["wait"]
        body.append('<rect x="%d" y="%d" width="%d" height="%d" rx="3" fill="%s" stroke="%s"%s/>' % (x, y, bw, bh, fill, stroke, dash))
        body.append('<text x="%d" y="%d" font-size="13" text-anchor="middle" fill="%s">%s</text>'
                    % (x + bw / 2, y + (22 if pid == "pc" else bh / 2 + 5), COL["ink"], esc(title)))
        if pid in waits:
            body.append('<text x="%d" y="%d" font-size="10" text-anchor="end" fill="#8a5a00">holds a whole frame</text>' % (x + bw - 6, y + 13))
    body.append('<path d="M162 400 L232 400 L232 640" stroke="#888888" stroke-width="3" fill="none"/>')
    px = places.get("phy", (OFFSET + 325, 0))[0]
    body.append('<path d="M292 713 L%d 713" stroke="#888888" stroke-width="3" fill="none"/>' % px)
    prev = None
    for i, s in enumerate(steps):
        t0, t1 = STEP_S * i, STEP_S * (i + 1)
        parts = blocks(s["parts"])
        width = sum(WIDTHS.get(p, 30) + 2 for p in parts)
        x1, y1 = spot(s, width)
        x0, y0 = prev if prev else (x1, y1)
        prev = (x1, y1)
        # the place of this step lights up while the step lasts
        x, y, bw, bh = places[s["at"]][:4]
        css.append("@keyframes h%d{0%%,%s{opacity:0}%s,%s{opacity:1}%s,100%%{opacity:0}}.h%d{animation-name:h%d}" % (
            i, pct(max(0, t0 - 0.01)), pct(t0), pct(t1 - 0.05), pct(t1), i, i))
        body.append('<rect class="a h%d" x="%d" y="%d" width="%d" height="%d" rx="3" fill="none" stroke="%s" stroke-width="3"/>'
                    % (i, x - 2, y - 2, bw + 4, bh + 4, COL["bar"]))
        # the frame of this step: it moves from the last step's place to this one, then stays
        css.append("@keyframes f%d{0%%,%s{opacity:0;transform:translate(%.1fpx,%.1fpx)}%s{opacity:1;transform:translate(%.1fpx,%.1fpx)}"
                   "%s,%s{opacity:1;transform:translate(%.1fpx,%.1fpx)}%s,100%%{opacity:0;transform:translate(%.1fpx,%.1fpx)}}.f%d{animation-name:f%d}"
                   % (i, pct(max(0, t0 - 0.01)), x0, y0, pct(t0), x0, y0, pct(t0 + MOVE_S), pct(t1 - 0.05), x1, y1, pct(t1), x1, y1, i, i))
        g = ['<g class="a f%d">' % i]
        bx = 0
        for p in parts:
            pw = WIDTHS.get(p, 30)
            g.append('<rect x="%d" y="0" width="%d" height="18" rx="2" fill="%s" stroke="#777777"/>' % (bx, pw, COL["f-" + p]))
            g.append('<text class="m" x="%.1f" y="13" font-size="11" text-anchor="middle" fill="%s">%s</text>'
                     % (bx + pw / 2, COL["ink"], esc(LABELS.get(p, p))))
            bx += pw + 2
        g.append("</g>")
        body.append("".join(g))
        # the caption of this step
        css.append("@keyframes c%d{0%%,%s{opacity:0}%s,%s{opacity:1}%s,100%%{opacity:0}}.c%d{animation-name:c%d}" % (
            i, pct(max(0, t0 - 0.01)), pct(t0), pct(t1 - 0.05), pct(t1), i, i))
        count = "Step %d of %d%s" % (i + 1, len(steps), ": the frame waits here until its last byte is in" if s.get("wait") else "")
        if s.get("mark"):
            mx = x - 4 if s["mark"] == "t1" else x + bw + 4
            body.append('<text class="a c%d" x="%d" y="%d" font-size="13" font-weight="700" fill="%s" text-anchor="%s">%s</text>'
                        % (i, mx, y + bh + 16, COL["bar"], "start" if s["mark"] == "t1" else "end", s["mark"].upper()))
        body.append('<g class="a c%d"><text x="12" y="776" font-size="12.8" fill="%s">%s</text>'
                    '<text x="12" y="800" font-size="15" fill="%s">%s</text><text x="12" y="822" font-size="15" fill="%s">%s</text></g>'
                    % (i, COL["muted"], esc(count), COL["ink"], esc(s["caption"][0]), COL["ink"], esc(s["caption"][1] if len(s["caption"]) > 1 else "")))
    # with reduced motion: the whole path at once, the frame at its first place in the FPGA
    body.append('<g class="still"><text x="12" y="800" font-size="15" fill="%s">The datagram climbs the receive modules on the left, '
                'is turned round by udp_echo at the top, and comes down the transmit modules on the right.</text></g>' % COL["ink"])
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-labelledby="t d">\n'
           '<title id="t">One datagram through the stage 10 core, there and back</title>\n'
           '<desc id="d">Animation, %d steps, looping every %d seconds. A PC sends hello world in a UDP datagram; it crosses the cable and '
           'the PHY into the FPGA, climbs the receive modules of fpga_core, each taking its header off, is turned round by udp_echo, '
           'goes down the transmit modules, each putting its header on, and returns to the PC. Three modules hold the whole frame '
           'before passing it on.</desc>\n<style>%s</style>\n<rect width="100%%" height="100%%" fill="#ffffff"/>\n%s\n</svg>\n'
           % (w, h, w, h, len(steps), int(total), "".join(css), "\n".join(body)))
    return svg


def main():
    svg = make()
    if "--check" in sys.argv:
        old = open(OUT, encoding="utf-8").read() if os.path.isfile(OUT) else ""
        if old != svg:
            print("docs/journey.svg is not what static/data/journey.json and stack.json give: run python tools/make_journey_svg.py")
            return 1
        print("docs/journey.svg matches its data")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg)
    print("wrote %s (%d bytes)" % (OUT, len(svg)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
