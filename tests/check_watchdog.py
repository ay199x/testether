#!/usr/bin/env python3
"""Runs testbenches that never call $finish on every simulator found, and checks that the
watchdog stops them with their output and waveform intact. Needs a real simulator.

    python tests/check_watchdog.py
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# a throwaway workspace, so that another run (a selftest, the site) cannot disturb the check
TMP = tempfile.mkdtemp(prefix="eb_watchdog_")
os.environ["ETHERBITS_WORKSPACE"] = os.path.join(TMP, "workspace")
sys.path.insert(0, ROOT)

from eb import config, sim  # noqa: E402

DUT = """`timescale 1ns / 1ps
module inv (input wire a, output wire y);
    assign y = ~a;
endmodule
"""

# a free-running clock and no $finish: simulated time grows until the watchdog stops it
HUNG = """`timescale 1ns / 1ps
module tb;
    reg clk = 1'b0;
    reg a = 1'b0;
    wire y;
    inv dut (.a(a), .y(y));
    always #4 clk = ~clk;
    always @(negedge clk) a <= ~a;
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, tb);
        $display("started, now waiting for a $finish that never comes");
    end
endmodule
"""

# no `timescale at all: the watchdog file, compiled first, gives it nanoseconds on both simulators
NO_TIMESCALE = """module tb;
    reg a = 1'b0;
    wire y;
    inv dut (.a(a), .y(y));
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, tb);
        #5 a = 1'b1;
        #5;
        if (y !== 1'b0) $display("TEST FAILED");
        else $display("TEST PASSED");
        $finish;
    end
endmodule
"""

failures = []


def check(cond, label):
    print(("ok    " if cond else "FAIL  ") + label)
    if not cond:
        failures.append(label)


def main():
    cfg = config.load()
    tools = sim.find_tools()
    sims = sim.available(tools)
    if not sims:
        print("No simulator was found (run setup); nothing to check.")
        return 1
    for name in sims:
        res = sim.simulate([("design.v", DUT), ("tb.v", HUNG)], "tb", False, name, tools, cfg,
                           time_limit_ns=20000)
        check(res["timed_out"] and res["time_limit_hit"] and res["verdict"] == "fail",
              "%s: a hung testbench is stopped at the time limit (%.1f s)" % (name, res["secs"]))
        check("waiting for a $finish" in res["log"] and "20 us of simulated time" in res["log"],
              "%s: what it printed is kept, and the limit is named" % name)
        wave = res["wave"] or {}
        clk = [s for s in wave.get("signals", []) if s["name"] == "tb.clk"]
        check(bool(clk) and len(clk[0]["ch"]) > 4000,
              "%s: the waveform covers the whole run (%d clock changes)" % (name, len(clk[0]["ch"]) if clk else 0))
        check("eb_watchdog" not in res["log"] and sim.WATCHDOG_MARK not in res["log"],
              "%s: the watchdog's own lines are hidden" % name)
        res = sim.simulate([("design.v", DUT), ("tb.v", NO_TIMESCALE)], "tb", False, name, tools, cfg)
        check(res["verdict"] == "pass" and not res["timed_out"],
              "%s: a testbench without `timescale runs in nanoseconds and passes" % name)
    leftovers = os.listdir(config.RUNS_DIR) if os.path.isdir(config.RUNS_DIR) else []
    check(not [d for d in leftovers if d.startswith("run_")], "no run folder is left behind")
    print("\n%d failed" % len(failures) if failures else "\nall checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        rc = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(rc)
