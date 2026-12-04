"""Interop bench: our lfsr (the solution of problems/02-crc/09-lfsr-full.ebp) against
verilog-ethernet's rtl/lfsr.v, in one simulation, with the same parameters and the same random
inputs. Every output bit must match on every vector.

    python tests/interop/lfsr_interop.py [--sim iverilog|xsim|all] [--vectors N]

Needs ref/verilog-ethernet (git clone https://github.com/alexforencich/verilog-ethernet ref/verilog-ethernet).
Both modules are called lfsr, so the reference is renamed lfsr_ref in the run folder.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from eb import config, problems, sim as simmod  # noqa: E402

PROBLEM = os.path.join(ROOT, "problems", "02-crc", "09-lfsr-full.ebp")
REF = os.path.join(ROOT, "ref", "verilog-ethernet", "rtl", "lfsr.v")

# name, LFSR_WIDTH, LFSR_POLY, LFSR_CONFIG, LFSR_FEED_FORWARD, REVERSE, DATA_WIDTH
CONFIGS = [
    ("crc32 galois rev d8",     32, "32'h4c11db7", "GALOIS",    0, 1, 8),
    ("crc32 galois rev d64",    32, "32'h4c11db7", "GALOIS",    0, 1, 64),
    ("crc32 galois fwd d8",     32, "32'h4c11db7", "GALOIS",    0, 0, 8),
    ("crc32 galois fwd d64",    32, "32'h4c11db7", "GALOIS",    0, 0, 64),
    ("crc32 fibonacci rev d8",  32, "32'h4c11db7", "FIBONACCI", 0, 1, 8),
    ("crc32 fibonacci rev d64", 32, "32'h4c11db7", "FIBONACCI", 0, 1, 64),
    ("crc32 fibonacci fwd d8",  32, "32'h4c11db7", "FIBONACCI", 0, 0, 8),
    ("crc32 fibonacci fwd d64", 32, "32'h4c11db7", "FIBONACCI", 0, 0, 64),
    ("crc32 galois ff rev d8",  32, "32'h4c11db7", "GALOIS",    1, 1, 8),
    ("crc32 fibonacci ff d8",   32, "32'h4c11db7", "FIBONACCI", 1, 0, 8),
    ("prbs31 fibonacci d8",     31, "31'h10000001", "FIBONACCI", 0, 0, 8),
    ("64b66b scrambler d64",    58, "58'h8000000001", "FIBONACCI", 0, 1, 64),
    ("64b66b descrambler d64",  58, "58'h8000000001", "FIBONACCI", 1, 1, 64),
]


def testbench(vectors):
    lines = ["`timescale 1ns / 1ps", "", "module tb;", "", "integer errors = 0;", "integer total = 0;",
             "integer seed = 2026;", "integer n, i;", ""]
    for k, (name, w, poly, conf, ff, rev, dw) in enumerate(CONFIGS):
        p = ".LFSR_WIDTH(%d), .LFSR_POLY(%s), .LFSR_CONFIG(\"%s\"), .LFSR_FEED_FORWARD(%d), .REVERSE(%d), .DATA_WIDTH(%d)" % (
            w, poly, conf, ff, rev, dw)
        lines += [
            "reg  [%d:0] d%d = 0;" % (dw - 1, k), "reg  [%d:0] s%d = 0;" % (w - 1, k),
            "wire [%d:0] do%d, ro%d;" % (dw - 1, k, k), "wire [%d:0] so%d, rs%d;" % (w - 1, k, k),
            "integer err%d = 0;" % k,
            "lfsr     #(%s) ours%d (.data_in(d%d), .state_in(s%d), .data_out(do%d), .state_out(so%d));" % (p, k, k, k, k, k),
            "lfsr_ref #(%s) ref%d  (.data_in(d%d), .state_in(s%d), .data_out(ro%d), .state_out(rs%d));" % (p, k, k, k, k, k),
            "",
        ]
    lines += ["initial begin", "    $dumpfile(\"dump.vcd\");", "    $dumpvars(0, tb);",
              "    for (n = 0; n < %d; n = n + 1) begin" % vectors]
    for k, (name, w, poly, conf, ff, rev, dw) in enumerate(CONFIGS):
        lines += [
            "        for (i = 0; i < %d; i = i + 32) s%d = (s%d << 32) | $unsigned($random(seed));" % (w, k, k),
            "        for (i = 0; i < %d; i = i + 32) d%d = (d%d << 32) | $unsigned($random(seed));" % (dw, k, k),
            "        if (n == 0) begin s%d = 0; d%d = 0; end" % (k, k),
            "        if (n == 1) begin s%d = ~0; d%d = ~0; end" % (k, k),
        ]
    lines += ["        #1;"]
    for k, (name, w, poly, conf, ff, rev, dw) in enumerate(CONFIGS):
        lines += [
            "        total = total + 1;",
            "        if (so%d !== rs%d || do%d !== ro%d) begin" % (k, k, k, k),
            "            if (err%d < 2) $display(\"MISMATCH %s: state_in %%h data_in %%h: ours %%h %%h, reference %%h %%h\", s%d, d%d, so%d, do%d, rs%d, ro%d);" % (
                k, name, k, k, k, k, k, k),
            "            err%d = err%d + 1;" % (k, k),
            "        end",
        ]
    lines += ["    end"]
    for k, (name, w, poly, conf, ff, rev, dw) in enumerate(CONFIGS):
        lines += ["    $display(\"CONFIG %-26s %%0d vectors, %%0d mismatches\", %d, err%d);" % (name, vectors, k),
                  "    errors = errors + err%d;" % k]
    lines += ["    if (errors == 0) $display(\"TEST PASSED\");",
              "    else             $display(\"TEST FAILED: %0d mismatching vectors\", errors);",
              "    $finish;", "end", "", "endmodule", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="all")
    ap.add_argument("--vectors", type=int, default=1000)
    ap.add_argument("--design", default=None, help="a file to use instead of the problem's solution")
    args = ap.parse_args()

    if not os.path.exists(REF):
        print("Not found: %s. Clone verilog-ethernet into ref/verilog-ethernet first." % REF)
        return 2
    if args.design:
        with open(args.design, encoding="utf-8") as f:
            ours = f.read()
    else:
        with open(PROBLEM, encoding="utf-8") as f:
            ours = problems.parse(f.read(), "09-lfsr-full", "02-crc").part("solution design")
    with open(REF, encoding="utf-8") as f:
        ref = f.read()
    ref, n = re.subn(r"^module lfsr\b", "module lfsr_ref", ref, flags=re.M)
    if n != 1:
        print("Could not rename the module in %s" % REF)
        return 2

    cfg = config.load()
    # thirteen settings of up to 64 bits take about 20 s on Icarus: more than a learner's run
    # is allowed, so the bench sets its own limit on the clock on the wall
    cfg["sim_timeout_s"] = dict(cfg.get("sim_timeout_s", {}), iverilog=600, xsim=600)
    tools = simmod.find_tools()
    sims = simmod.available(tools) if args.sim == "all" else [args.sim]
    if not sims:
        print("No simulator found.")
        return 2
    files = [("lfsr_ours.v", ours), ("lfsr_ref.v", ref), ("tb.v", testbench(args.vectors))]
    failed = False
    for s in sims:
        # lfsr.v uses $error in branches that never run, which Icarus accepts only in
        # SystemVerilog mode, so both files are compiled as SystemVerilog
        res = simmod.simulate(files, "tb", True, s, tools, cfg, wave=False)
        out = res.get("run_log") or res.get("log") or ""
        print("== %s: verdict %s (%.1f s)" % (s, res["verdict"], res["secs"]))
        for line in out.split("\n"):
            if line.startswith(("CONFIG", "MISMATCH", "TEST")):
                print("   " + line)
        if res["verdict"] != "pass":
            failed = True
            if not any(line.startswith("CONFIG") for line in out.split("\n")):
                print((res.get("build_log") or res.get("log") or "")[-3000:])
    print("INTEROP %s" % ("FAILED" if failed else "PASSED"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
