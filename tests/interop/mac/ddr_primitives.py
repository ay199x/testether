#!/usr/bin/env python3
"""The Xilinx bodies of our iddr and oddr (IDDRE1 and ODDRE1, simulated with Vivado's own models
from the unisims_ver library) against the generic bodies, side by side on the same wires: q1,
q2 and q must agree on every cycle. This is what lets the course simulate with TARGET "GENERIC"
and build the board with "XILINX".

Runs on xsim only (Icarus has no model of the primitives).

    python tests/interop/mac/ddr_primitives.py [--bug N]
"""
import argparse
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from eb import config, sim as simmod  # noqa: E402

TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0;
always #4 clk = ~clk;
reg  [4:0] d = 5'd0;
wire [4:0] q1_x, q2_x, q1_g, q2_g;
iddr #(.TARGET("XILINX"),  .WIDTH(5)) ix (.clk(clk), .d(d), .q1(q1_x), .q2(q2_x));
iddr #(.TARGET("GENERIC"), .WIDTH(5)) ig (.clk(clk), .d(d), .q1(q1_g), .q2(q2_g));
reg  [4:0] d1 = 5'd0, d2 = 5'd0;
wire [4:0] q_x, q_g;
oddr #(.TARGET("XILINX"),  .WIDTH(5)) ox (.clk(clk), .d1(d1), .d2(d2), .q(q_x));
oddr #(.TARGET("GENERIC"), .WIDTH(5)) og (.clk(clk), .d1(d1), .d2(d2), .q(q_g));
integer i, bad_in = 0, bad_out = 0, seed = 3;
initial begin
    #200;                              // the primitives' global reset (glbl.GSR) lasts 100 ns
    // iddr: a value 2 ns before each edge, outputs compared 2 ns after each falling edge
    @(negedge clk);
    #2;
    for (i = 0; i < 1000; i = i + 1) begin
        d = $random(seed);
        #4 d = $random(seed);
        #4;
        if (q1_x !== q1_g || q2_x !== q2_g) begin
            if (bad_in < 5) $display("MISMATCH t=%0t iddr: xilinx %h %h, generic %h %h", $time, q1_x, q2_x, q1_g, q2_g);
            bad_in = bad_in + 1;
        end
    end
    // oddr: a pair 1 ns after each rising edge, q compared in the middle of both halves
    @(posedge clk);
    #1;
    for (i = 0; i < 1000; i = i + 1) begin
        d1 = $random(seed);
        d2 = $random(seed);
        #1;
        if (q_x !== q_g) bad_out = bad_out + 1;
        #4;
        if (q_x !== q_g) bad_out = bad_out + 1;
        #3;
    end
    $display("RESULT iddr: 1000 cycles, mismatches %0d; oddr: 2000 half cycles, mismatches %0d", bad_in, bad_out);
    if (bad_in == 0 && bad_out == 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

# a planted bug that only the primitives can show: an IDDRE1 set to present its two bits on
# opposite edges instead of together
BUGS = {1: ('.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")', '.DDR_CLK_EDGE("SAME_EDGE")'),
        2: ('.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")', '.DDR_CLK_EDGE("OPPOSITE_EDGE")')}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sim", default="xsim", choices=["iverilog", "xsim", "all"])
    ap.add_argument("--bug", type=int, default=0)
    a = ap.parse_args()
    tools = simmod.find_tools()
    if not tools.get("xsim") or a.sim == "iverilog":
        print("ddr_primitives needs xsim and its unisims_ver library; skipped")
        print("INTEROP ddr_primitives SKIPPED")
        return 0
    design = common.ours("04-vendor-primitives")
    if a.bug:
        old, new = BUGS[a.bug]
        print("planted bug %d: %s instead of %s" % (a.bug, new, old))
        design = design.replace(old, new)
    vivado_dir = os.environ.get("XILINX_VIVADO") or os.path.dirname(os.path.dirname(tools["xsim"]))
    glbl = os.path.join(vivado_dir, "data", "verilog", "src", "glbl.v")
    if not os.path.exists(glbl):
        print("glbl.v not found under %s" % vivado_dir)
        return 1
    config.ensure_dirs()
    work = tempfile.mkdtemp(prefix="run_", dir=config.RUNS_DIR)
    try:
        for name, text in (("ddr.v", design), ("tb.v", TB)):
            with open(os.path.join(work, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        shutil.copyfile(glbl, os.path.join(work, "glbl.v"))   # contents only: the original is read-only
        out = ""
        for cmd, limit in (([tools["xvlog"], "ddr.v", "tb.v", "glbl.v"], 300),
                           ([tools["xelab"], "-debug", "typical", "-L", "unisims_ver", "-s", "ddrsim", "tb", "glbl"], 600),
                           ([tools["xsim"], "ddrsim", "-R"], 600)):
            res = simmod.run_cmd(cmd, work, limit)
            out += res["out"]
            if res["rc"] != 0 or res["timed_out"]:
                break
        lines = [ln for ln in out.split("\n") if ln.startswith(("RESULT", "MISMATCH", "TEST"))]
        ok = any(ln.startswith("TEST PASSED") for ln in lines)
        print("== ddr_primitives xsim: verdict %s" % ("pass" if ok else "fail"))
        for ln in lines[:8]:
            print("   " + ln)
        if not lines:
            print(out[-3000:])
        print("INTEROP ddr_primitives %s" % ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1
    finally:
        simmod.remove_dir(work)


if __name__ == "__main__":
    sys.exit(main())
