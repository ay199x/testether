"""Export: the learner's core as a folder of its own.

    python etherbits.py export <folder>

Writes the designs the final cores are built from (fpga_core, fast_udp_echo, latency_meter and
latency_gen, and every design they use, the closure of
its `uses:` list) into <folder>/rtl/: the learner's accepted design for each, or the reference
where there is none. The course's model testbench of each goes into <folder>/tb/. A README names
where each file came from, gives the credits and says how to move the core to another board;
manifest.json lists the same in a form a script can read.
"""
import json
import os
import time

from . import config, problems as probmod, store

# the cores to export, with everything they use: stage 10's core, and stage 11's fast echo with
# the latency meter and the traffic generator of the board's test design
CORE_IDS = ("02-fpga-core", "01-latency-meter", "07-fast-echo", "08-board-latency")

README = """# {name}: an Ethernet core in Verilog

These files are the UDP echo core built in {name}, one problem at a time: a 1G Ethernet MAC with
RGMII, the Ethernet layer, ARP, IPv4 and UDP, and an echo on UDP port 1234. Exported on {when}.

- `rtl/`: the designs. `fpga_core.v` is the top of the core of stage 10, `fast_udp_echo.v` the top
  of stage 11's fast echo, and `latency_meter.v` and `latency_gen.v` the board's measurement; each
  other file is one module (or a small family of modules) that they use. {mine} of the {total} files are the learner's own
  accepted designs; the others are the course's reference designs. The table below says which.
- `tb/`: the course's model testbench for each design, the one shown with its solution. Each
  testbench is module `tb` and prints TEST PASSED or TEST FAILED.
- `manifest.json`: the same table for scripts.

| File | Module | Problem | From |
|---|---|---|---|
{rows}

## Simulating

Every file is plain Verilog-2001. With Icarus Verilog, for example:

    iverilog -g2005 -o sim.vvp tb/<module>_tb.v rtl/*.v && vvp -n sim.vvp

Some testbenches read input files (`in_frames.hex`); those are in `tb/` too when there are any.

## Another board

`fpga_core` has no board in it: it takes a 125 MHz clock, the same clock 90 degrees later, a
synchronous reset and one RGMII port (`fast_udp_echo` the same, with the PHY's receive clock as its
clock). The course's own top level for the AMD Kria KR260 is in its `board/kr260/` folder. A board needs a top level of its own around it (clocks from
the board's oscillator through an MMCM, the reset, the LEDs) and a constraints file with its pins
and I/O standards. The addresses are parameters of `fpga_core` (LOCAL_MAC, LOCAL_IP,
GATEWAY_IP, SUBNET_MASK). For an AMD device set TARGET to "XILINX" so that the DDR flip-flops of
the RGMII interface become IDDRE1 and ODDRE1 primitives (the file of {vendor} in `rtl/`
holds both kinds); other values give generic logic that simulates anywhere.

## Credits

The designs follow verilog-ethernet by Alex Forencich
(https://github.com/alexforencich/verilog-ethernet, MIT licence): the module and port names are
his wherever a module is the same thing, so that each file can be compared with the real one. The
code itself was written for teaching, with an 8-bit datapath. Frames in the testbenches come from
the course's tools/frames.py.
"""


def closure(by_id, ids=CORE_IDS):
    """The problems the cores are built from, each once, in the order of the course."""
    seen = []

    def add(prob):
        for used in prob.used:
            add(used)
        if prob not in seen:
            seen.append(prob)

    for pid in ids:
        if pid in by_id:
            add(by_id[pid])
    return seen


def export(folder, refs_only=False):
    """Writes the export; returns the manifest (a list of dicts) and the folder."""
    stages, by_id = probmod.load_all()
    order = [p.id for st in stages for p in st["problems"]]
    probs = sorted(closure(by_id), key=lambda p: order.index(p.id))
    if not probs:
        raise KeyError("the core's problem is not in this course yet")
    rtl = os.path.join(folder, "rtl")
    tbd = os.path.join(folder, "tb")
    os.makedirs(rtl, exist_ok=True)
    os.makedirs(tbd, exist_ok=True)
    manifest = []
    names = {}
    for prob in probs:
        mine = None if refs_only else store.load_accepted(prob)
        code = mine if mine is not None else prob.part("solution design")
        base = prob.top or prob.id
        if base in names:                       # two problems with one top: keep both
            base = "%s_%s" % (base, prob.id.replace("-", "_"))
        names[base] = prob.id
        fname = base + prob.ext
        with open(os.path.join(rtl, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(code)
        tb_name = base + "_tb" + prob.ext
        with open(os.path.join(tbd, tb_name), "w", encoding="utf-8", newline="\n") as f:
            f.write(prob.part("solution tb"))
        for dname, text in prob.data:
            with open(os.path.join(tbd, dname), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        manifest.append({"file": "rtl/" + fname, "testbench": "tb/" + tb_name, "module": prob.top,
                         "number": prob.number, "problem": prob.id, "title": prob.title, "stage": prob.stage_title,
                         "from": "learner" if mine is not None else "reference"})
    rows = "\n".join("| rtl/%s | %s | %d. %s | %s |" % (m["file"][4:], m["module"], m["number"], m["title"],
                                                        "yours" if m["from"] == "learner" else "reference")
                     for m in manifest)
    prim = by_id.get("04-vendor-primitives")
    vendor = "problem %d (%s)" % (prim.number, prim.title) if prim else "the vendor primitives problem"
    cfg = config.load()
    text = README.format(name=cfg.get("name", "EtherBits"), when=time.strftime("%Y-%m-%d"),
                         mine=sum(1 for m in manifest if m["from"] == "learner"), total=len(manifest),
                         rows=rows, vendor=vendor)
    with open(os.path.join(folder, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=1)
    return manifest, os.path.abspath(folder)
