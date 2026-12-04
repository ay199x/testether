#!/usr/bin/env python3
"""The KR260 design's logic in simulation: board/kr260/rtl/fpga_logic.v with the fast core on J10B,
both PHYs' management played by dp83867_mdio_model.v, J10B's pins played by eb/core_tb.py.

    python tests/board/check_board.py [--sim iverilog|xsim|all] [--count 20]

Checks, in one run:
- the PHY set-up: it finds the PHY at its address, clears CFG4 bit 7, writes RGMIICTL (RGMII on,
  receive clock delay on, transmit clock delay off) and RGMIIDCTL, restarts the PHY, and reads
  them back;
- the core answers the PC's ARP request and echoes every datagram (64- and 1500-byte frames);
- the latency meter, read over UDP port 1235 with tools/board_latency.py's own request and decoder,
  counted every echo, missed none, and each packet's latency in its bins equals the time from the
  SFD at the receive pins to the SFD at the transmit pins, in whole 8 ns clocks.

The FPGA centres the transmit clock (the receive clock's 90 degree copy, made here by a 2 ns
delay as the board's MMCM makes it), so the testbench samples the transmit pins on the clock pin
itself, as a PHY with its transmit delay off does. Needs the stage 11 problems.
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from eb import board, config, core_tb, latency, sim as simmod  # noqa: E402


def board_latency_tool():
    spec = importlib.util.spec_from_file_location("eb_board_latency", os.path.join(ROOT, "tools", "board_latency.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRAPPER = """`resetall
`timescale 1ns / 1ps
`default_nettype none
module fpga_core #(parameter TARGET = "GENERIC") (
    input  wire clk, input wire clk90, input wire rst,
    output wire [7:0] led,
    input  wire phy_rx_clk, input wire [3:0] phy_rxd, input wire phy_rx_ctl,
    output wire phy_tx_clk, output wire [3:0] phy_txd, output wire phy_tx_ctl,
    output wire phy_reset_n
);
wire mdc2, mdio2_o, mdio2_t, mdc3, mdio3_o, mdio3_t;
wire phy2_drive, phy2_bit, phy3_drive, phy3_bit;
wire mdio2 = mdio2_t ? (phy2_drive ? phy2_bit : 1'b1) : mdio2_o;
wire mdio3 = mdio3_t ? (phy3_drive ? phy3_bit : 1'b1) : mdio3_o;
wire [1:0] leds;
wire phy3_tx_clk, phy3_tx_ctl, phy3_reset_n;
wire [3:0] phy3_txd;
assign led = {6'd0, leds};
// the receive clock's 90 degree copy, as the board's MMCM (rgmii_rx_clock) makes it
reg phy_rx_clk90 = 1'b0;
always @(phy_rx_clk) phy_rx_clk90 <= #2 phy_rx_clk;
fpga_logic #(.TARGET(TARGET), .CORE("FAST"), .GEN(0), .RESET_CYCLES(100), .WAIT_CYCLES(400),
             .MDIO_PRESCALE(3)@OFFSET@) logic_inst (
    .clk(clk), .clk90(clk90), .rst(rst), .led(leds),
    .phy2_rx_clk(phy_rx_clk), .phy2_rx_clk90(phy_rx_clk90), .phy2_rx_locked(1'b1),
    .phy2_rxd(phy_rxd), .phy2_rx_ctl(phy_rx_ctl),
    .phy2_tx_clk(phy_tx_clk), .phy2_txd(phy_txd), .phy2_tx_ctl(phy_tx_ctl), .phy2_reset_n(phy_reset_n),
    .phy2_mdc(mdc2), .phy2_mdio_i(mdio2), .phy2_mdio_o(mdio2_o), .phy2_mdio_t(mdio2_t),
    .phy3_rx_clk(1'b0), .phy3_rx_clk90(1'b0), .phy3_rx_locked(1'b0), .phy3_rxd(4'd0), .phy3_rx_ctl(1'b0),
    .phy3_tx_clk(phy3_tx_clk), .phy3_txd(phy3_txd), .phy3_tx_ctl(phy3_tx_ctl), .phy3_reset_n(phy3_reset_n),
    .phy3_mdc(mdc3), .phy3_mdio_i(mdio3), .phy3_mdio_o(mdio3_o), .phy3_mdio_t(mdio3_t)
);
dp83867_mdio_model #(.ADDR(2)) phy2_model (.mdc(mdc2), .mdio_in(mdio2), .mdio_drive(phy2_drive), .mdio_bit(phy2_bit));
dp83867_mdio_model #(.ADDR(3)) phy3_model (.mdc(mdc3), .mdio_in(mdio3), .mdio_drive(phy3_drive), .mdio_bit(phy3_bit));
initial begin
    wait (logic_inst.phy2_done);
    $display("PHY2 done=%0d ok=%0d addr=%0d CFG4=%h RGMIICTL=%h RGMIIDCTL=%h restarts=%0d",
             logic_inst.phy2_done, logic_inst.phy2_ok, logic_inst.phy2_addr, phy2_model.ext[8'h31],
             phy2_model.ext[8'h32], phy2_model.ext[8'h86], phy2_model.restarts);
end
endmodule
`resetall
"""


def files(offset):
    # the board's own top level and its receive clocks are left out (their clock generators are
    # primitives), and so is the baseline fpga_core, whose module name the testbench's wrapper takes
    out = [(name, text) for name, text, _ in board.collect("kr260", "fast", False, refs_only=True)
           if name not in ("fpga.v", "rgmii_rx_clock.v", "course_02_fpga_core.v")]
    with open(os.path.join(HERE, "dp83867_mdio_model.v"), encoding="utf-8") as f:
        out.append(("dp83867_mdio_model.v", f.read()))
    # the board's own default unless a value is given, so that the test checks what a build ships
    out.append(("wrapper.v", WRAPPER.replace("@OFFSET@", "" if offset is None else ", .METER_OFFSET(%d)" % offset)))
    return out


def run(sim, count, offset):
    tool = board_latency_tool()
    F = core_tb._frames_tool()
    frames, gaps = core_tb.latency_frames(count, seed=3, sizes=[64, 1500])
    request = F.udp_frame(core_tb.PC_MAC, core_tb.BOARD_MAC, core_tb.PC_IP, core_tb.BOARD_IP,
                          50001, tool.REPORT_PORT, tool.encode_read(0), ident=0x7777)
    frames.append(F.wire(request))
    gaps.append(4000)
    # the meter clears its 8192 bins for 65 us after the PHY set-up: the first frame waits 208 us
    tb, data = core_tb.testbench(frames, "latency", rx_ppm=0.0, settle=26000)
    tb = tb.replace("if (!LATENCY)\n", "if (1)\n")
    data.append(core_tb.gaps_file(gaps))
    limit = int(sum(len(f) + 20 + g for f, g in zip(frames, gaps)) * 8 * 3 + 600_000)
    res = simmod.simulate(files(offset) + [("tb.v", tb)], "tb", False, sim, simmod.find_tools(), config.load(),
                          wave=False, time_limit_ns=limit, data=data, wall_limit_s=3600)
    log = res.get("log") or ""
    problems = []
    setup = [ln for ln in log.splitlines() if ln.startswith("PHY2")]
    want = "PHY2 done=1 ok=1 addr=2 CFG4=1030 RGMIICTL=00d1 RGMIIDCTL=007b restarts=1"
    if not setup or setup[0] != want:
        problems.append("PHY set-up: %s (expected %s)" % (setup[0] if setup else "never done", want))
    if res["verdict"] != "pass":
        problems.append("the testbench at the pins failed: " + "; ".join(
            ln for ln in log.splitlines() if ln.startswith(("t=", "frames in")))[:400])
    # one LAT line per echo; the report's reply, which comes last, prints one too: keep the first
    packets, seen = [], set()
    for p in latency.parse(log):
        if p["id"] <= count and p["id"] not in seen:
            seen.add(p["id"])
            packets.append(p)
    out = F.from_hex(res.get("out_frames") or "")
    reports = [f for f in out if len(f) > 42 and f[34:36] == tool.REPORT_PORT.to_bytes(2, "big")]
    if len(packets) != count:
        problems.append("%d of %d echoes came out" % (len(packets), count))
    if not reports:
        problems.append("no answer from UDP port %d" % tool.REPORT_PORT)
        return problems, None
    rep = tool.decode(reports[-1][42:])
    pins = sorted(int(round((p["out_ps"] - p["in_ps"] - 2000) / 8000.0)) for p in packets)
    meter = sorted(b for b, n in enumerate(rep["bins"]) for _ in range(n))
    if rep["count"] != count or rep["missed"]:
        problems.append("the meter counted %d and missed %d, for %d echoes" % (rep["count"], rep["missed"], count))
    if meter != pins:
        problems.append("the meter's latencies %s differ from the pins' %s (in clocks)" % (
            sorted(set(meter)), sorted(set(pins))))
    summary = "meter: %d packets, %d to %d clocks (%.0f to %.0f ns), missed %d; pins agree" % (
        rep["count"], rep["min"], rep["max"], rep["min"] * 8.0, rep["max"] * 8.0, rep["missed"])
    return problems, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="all")
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--offset", type=int, default=None, help="METER_OFFSET to try instead of the board's default")
    a = ap.parse_args()
    sims = simmod.available(simmod.find_tools()) if a.sim == "all" else [a.sim]
    bad = 0
    for sim in sims:
        problems, summary = run(sim, a.count, a.offset)
        if problems:
            bad += 1
            print("FAIL [%s] %s" % (sim, "; ".join(problems)))
        else:
            print("ok   [%s] PHY set up as written; %d echoes; %s" % (sim, a.count, summary))
    print("board logic: all checks passed" if not bad else "board logic: %d simulator(s) failed" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
