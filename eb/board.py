"""Bitstreams for a board, and programming it: `python etherbits.py build` and `program`.

A build collects the designs the board needs: the learner's accepted design of each problem where
there is one, the reference elsewhere (as `export` does), plus the board's own files under
board/<board>/rtl/. It writes them into workspace/build/<board>-<core>[-gen]/ with a list of the
files (files.tcl) and the build's settings (params.tcl), and runs Vivado in batch mode on
tools/build_board.tcl: synthesis, placement, routing, reports and the bitstream. The result is
read back from build_status.txt.

Programming runs tools/program_board.tcl: Vivado's hardware server, the first JTAG cable, the
first device that matches the board's pattern.
"""
import json
import os
import shutil
import time

from . import config, problems as probmod, sim as simmod, store

BOARDS = {
    "kr260": {
        "part": "xck26-sfvc784-2LV-c",
        "device": "xck26*",
        "top": "fpga",
        # the designs each choice of core needs, by problem (their uses come along)
        "cores": {
            "baseline": ["02-fpga-core"],
            "fast": ["02-fpga-core", "01-latency-meter", "07-fast-echo", "08-board-latency"],
        },
        # problems whose designs the board's own files use as well
        "always": ["08-sync-signal", "09-sync-reset", "06-mdio"],
    },
}


def board_dir(board):
    return os.path.join(config.ROOT, "board", board)


def collect(board, core, gen, refs_only=False):
    """[(file name, text, info)] for the build: course designs, then the board's own files."""
    spec = BOARDS[board]
    stages, by_id = probmod.load_all()
    order = [p.id for st in stages for p in st["problems"]]
    wanted = list(spec["always"]) + list(spec["cores"]["fast" if (core == "fast" or gen) else "baseline"])
    missing = [pid for pid in wanted if pid not in by_id]
    if missing:
        raise KeyError("the course has no problem %s yet" % ", ".join(missing))
    seen = []

    def add(prob):
        for used in prob.used:
            add(used)
        if prob not in seen:
            seen.append(prob)

    for pid in wanted:
        add(by_id[pid])
    files = []
    for prob in sorted(seen, key=lambda p: order.index(p.id)):
        mine = None if refs_only else store.load_accepted(prob)
        code = mine if mine is not None else prob.part("solution design")
        files.append(("course_%s%s" % (prob.id.replace("-", "_"), prob.ext), code,
                      {"problem": prob.id, "module": prob.top, "from": "learner" if mine is not None else "reference"}))
    rtl = os.path.join(board_dir(board), "rtl")
    for name in sorted(os.listdir(rtl)):
        if name.endswith(".v"):
            with open(os.path.join(rtl, name), encoding="utf-8") as f:
                files.append((name, f.read(), {"problem": None, "module": name[:-2], "from": "board"}))
    return files


def build_name(board, core, gen):
    return "%s-%s%s" % (board, core, "-gen" if gen else "")


def build(board="kr260", core="baseline", gen=False, rx_code=11, phy_reset=False, refs_only=False,
          tools=None, cfg=None, timeout_s=4 * 3600):
    """Runs the build. Returns (result dict, message)."""
    tools = tools or simmod.find_tools()
    cfg = cfg or config.load()
    if not tools.get("vivado"):
        return None, "Vivado was not found. Run setup, then `python etherbits.py doctor`."
    spec = BOARDS[board]
    name = build_name(board, core, gen)
    out = os.path.join(config.WORK_DIR, "build", name)
    if os.path.isdir(out):
        shutil.rmtree(out)
    src = os.path.join(out, "src")
    os.makedirs(src)
    files = collect(board, core, gen, refs_only)
    manifest = []
    for fname, text, info in files:
        with open(os.path.join(src, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        manifest.append(dict(info, file="src/" + fname))
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=1)
    fwd = lambda p: p.replace(os.sep, "/")  # noqa: E731
    with open(os.path.join(out, "files.tcl"), "w", encoding="utf-8", newline="\n") as f:
        f.write("set verilog_files [list %s]\n" % " ".join("{%s}" % fwd(os.path.join("src", n)) for n, _, _ in files))
    fast = core == "fast"
    with open(os.path.join(out, "params.tcl"), "w", encoding="utf-8", newline="\n") as f:
        f.write("set part %s\n" % spec["part"])
        f.write("set top %s\n" % spec["top"])
        f.write("set board_dir {%s}\n" % fwd(board_dir(board)))
        f.write('set generics [list {CORE="%s"} GEN=%d RX_CODE=%d PHY_HW_RESET=%d]\n' % (
            "FAST" if fast else "BASELINE", 1 if gen else 0, rx_code, 1 if phy_reset else 0))
        f.write("set rx_delay_ns %.2f\n" % ((rx_code + 1) * 0.25))
        f.write("set phy3_used %d\n" % (1 if gen else 0))
    cmd = [tools["vivado"], "-mode", "batch", "-nojournal", "-nolog", "-notrace",
           "-source", fwd(os.path.join(config.TOOLS_DIR, "build_board.tcl")), "-tclargs", fwd(out)]
    t0 = time.time()
    res = simmod.run_cmd(cmd, out, timeout_s)
    with open(os.path.join(out, "vivado.log"), "w", encoding="utf-8") as f:
        f.write(res["out"])
    status = read_status(out)
    status["secs"] = round(time.time() - t0)
    status["folder"] = out
    status["manifest"] = manifest
    if res.get("timed_out"):
        return status, "Vivado did not finish within %d minutes." % (timeout_s // 60)
    if not status.get("bitstream"):
        tail = "\n".join(res["out"].splitlines()[-30:])
        return status, "The build stopped before the bitstream. Last lines of Vivado:\n" + tail
    return status, None


def read_status(out):
    """build_status.txt -> dict: wns, whs, per-clock slack, unconstrained count, the transmit ports'
    slack without the clock pessimism term, utilization."""
    st = {"clocks": {}, "util": {}, "notes": []}
    path = os.path.join(out, "build_status.txt")
    if not os.path.isfile(path):
        return st
    with open(path, encoding="utf-8") as f:
        for line in f:
            w = line.split()
            if not w:
                continue
            if w[0] in ("wns", "whs", "unconstrained", "unsafe"):
                try:
                    st[w[0]] = float(w[1])
                except ValueError:
                    st[w[0]] = None
            elif w[0] == "clock" and len(w) >= 4:
                st["clocks"][w[1]] = float(w[3])
            elif w[0] == "util":
                st["util"][" ".join(w[1:-1])] = w[-1]
            elif w[0] == "bitstream":
                st["bitstream"] = os.path.join(out, w[1])
            elif w[0] in ("check_timing", "clock_interaction"):
                st["notes"].append(line.strip())
            elif w[0] == "tx" and len(w) >= 9:
                # tx <port> setup|hold slack S pessimism P without W requirement R
                try:
                    st.setdefault("tx", []).append((w[1], w[2], float(w[4]), float(w[8])))
                except ValueError:
                    pass
                st["notes"].append(line.strip())
    tx_ok = all(without >= 0 for _, _, _, without in st.get("tx", []))
    st["met"] = (st.get("wns") is not None and st["wns"] >= 0 and st.get("whs") is not None and st["whs"] >= 0
                 and not st.get("unconstrained") and not st.get("unsafe") and tx_ok)
    return st


def program(bit, board="kr260", tools=None, timeout_s=600):
    tools = tools or simmod.find_tools()
    if not tools.get("vivado"):
        return False, "Vivado was not found. Run setup, then `python etherbits.py doctor`."
    if not os.path.isfile(bit):
        return False, "No bitstream at %s. Run `python etherbits.py build` first." % bit
    fwd = lambda p: p.replace(os.sep, "/")  # noqa: E731
    cmd = [tools["vivado"], "-mode", "batch", "-nojournal", "-nolog", "-notrace",
           "-source", fwd(os.path.join(config.TOOLS_DIR, "program_board.tcl")), "-tclargs", fwd(os.path.abspath(bit)),
           BOARDS[board]["device"]]
    res = simmod.run_cmd(cmd, os.path.dirname(os.path.abspath(bit)), timeout_s)
    lines = [ln for ln in res["out"].splitlines() if ln.startswith("PROGRAM")]
    if lines and lines[-1].startswith("PROGRAM ok"):
        return True, lines[-1][len("PROGRAM "):]
    return False, (lines[-1] if lines else "\n".join(res["out"].splitlines()[-20:]))


def latest_bit(board="kr260"):
    root = os.path.join(config.WORK_DIR, "build")
    best = None
    if os.path.isdir(root):
        for name in os.listdir(root):
            bit = os.path.join(root, name, "fpga.bit")
            if name.startswith(board) and os.path.isfile(bit):
                if best is None or os.path.getmtime(bit) > os.path.getmtime(best):
                    best = bit
    return best
