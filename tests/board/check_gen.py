#!/usr/bin/env python3
"""The KR260 design's generator build in simulation: board/kr260/rtl/fpga_logic.v with the fast core
on J10B and J10A as traffic generator and stopwatch, the two ports cabled together through
phy_link_model.v (two PHYs and a cable), both PHYs' management played by dp83867_mdio_model.v.

    python tests/board/check_gen.py [--sim iverilog|xsim|all] [--count 8]

After J10A has run its warm-up and both runs (`count` datagrams with 64-byte frames, then `count`
with 1500-byte frames), the testbench moves the cable: it plays a PC on J10A, sends an ARP request
and the two report requests of tools/board_latency.py (pages 0 and 32), and decodes the answers
with that tool's own decoder. Checks: both meters counted `count` and missed none, and each
packet's latency in the bins equals the time from the SFD of the generator's datagram at J10A's
transmit pins to the SFD of its echo at J10A's receive pins, in whole 8 ns clocks.
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from eb import board, config, core_tb, sim as simmod  # noqa: E402

GEN_IP = "192.168.1.129"
GEN_MAC = "02:00:00:00:00:03"


def board_latency_tool():
    spec = importlib.util.spec_from_file_location("eb_board_latency", os.path.join(ROOT, "tools", "board_latency.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, clk90 = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
initial begin #2; forever #4 clk90 = ~clk90; end
reg rx2_clk = 1'b0, rx3_clk = 1'b0;
initial begin #1.3; forever #4 rx2_clk = ~rx2_clk; end
initial begin #2.9; forever #4 rx3_clk = ~rx3_clk; end
// each receive clock's 90 degree copy, as the board's MMCMs (rgmii_rx_clock) make them
reg rx2_clk90 = 1'b0, rx3_clk90 = 1'b0;
always @(rx2_clk) rx2_clk90 <= #2 rx2_clk;
always @(rx3_clk) rx3_clk90 <= #2 rx3_clk;

wire mdc2, mdio2_o, mdio2_t, mdc3, mdio3_o, mdio3_t, d2, b2, d3, b3;
wire mdio2 = mdio2_t ? (d2 ? b2 : 1'b1) : mdio2_o;
wire mdio3 = mdio3_t ? (d3 ? b3 : 1'b1) : mdio3_o;
wire [1:0] led;
wire [3:0] txd2, txd3, rxd2, link_rxd3;
wire tx2_clk, tx2_ctl, tx3_clk, tx3_ctl, rx2_ctl, link_rx3_ctl, rst2_n, rst3_n;
reg pc = 1'b0;                 // 0: J10A cabled to J10B; 1: the PC on J10A
reg [3:0] pc_rxd = 4'd0;
reg pc_rx_ctl = 1'b0;

fpga_logic #(.TARGET("GENERIC"), .CORE("FAST"), .GEN(1), .RESET_CYCLES(100), .WAIT_CYCLES(400),
             .MDIO_PRESCALE(3), .START_DELAY(2000), .COUNT(@COUNT@), .GEN_TIMEOUT(20000)@OFFSETS@) logic_inst (
    .clk(clk), .clk90(clk90), .rst(rst), .led(led),
    .phy2_rx_clk(rx2_clk), .phy2_rx_clk90(rx2_clk90), .phy2_rx_locked(1'b1), .phy2_rxd(rxd2), .phy2_rx_ctl(rx2_ctl),
    .phy2_tx_clk(tx2_clk), .phy2_txd(txd2), .phy2_tx_ctl(tx2_ctl), .phy2_reset_n(rst2_n),
    .phy2_mdc(mdc2), .phy2_mdio_i(mdio2), .phy2_mdio_o(mdio2_o), .phy2_mdio_t(mdio2_t),
    .phy3_rx_clk(rx3_clk), .phy3_rx_clk90(rx3_clk90), .phy3_rx_locked(1'b1), .phy3_rxd(pc ? pc_rxd : link_rxd3), .phy3_rx_ctl(pc ? pc_rx_ctl : link_rx3_ctl),
    .phy3_tx_clk(tx3_clk), .phy3_txd(txd3), .phy3_tx_ctl(tx3_ctl), .phy3_reset_n(rst3_n),
    .phy3_mdc(mdc3), .phy3_mdio_i(mdio3), .phy3_mdio_o(mdio3_o), .phy3_mdio_t(mdio3_t)
);
dp83867_mdio_model #(.ADDR(2)) m2 (.mdc(mdc2), .mdio_in(mdio2), .mdio_drive(d2), .mdio_bit(b2));
dp83867_mdio_model #(.ADDR(3)) m3 (.mdc(mdc3), .mdio_in(mdio3), .mdio_drive(d3), .mdio_bit(b3));
// the cable, both ways: J10A sends into J10B, J10B into J10A
phy_link_model #(.LATENCY(24)) a_to_b (.tx_clk(tx3_clk), .txd(txd3), .tx_ctl(tx3_ctl & !pc), .rx_clk(rx2_clk),
                                      .rxd(rxd2), .rx_ctl(rx2_ctl));
phy_link_model #(.LATENCY(24)) b_to_a (.tx_clk(tx2_clk), .txd(txd2), .tx_ctl(tx2_ctl), .rx_clk(rx3_clk),
                                      .rxd(link_rxd3), .rx_ctl(link_rx3_ctl));

// ---- J10A's pins: its datagrams out, their echoes in (SFD times, as the PHYs see them) ----
integer k;
// the PHYs add no transmit delay: J10A's transmit pins are read on the clock pin itself
wire tx3_clk_d;
assign tx3_clk_d = tx3_clk;
reg [3:0] lo3; reg en3; realtime t3_lo, t3_sfd; reg in3 = 0, sfd3 = 0; integer n3 = 0;
reg [7:0] f3 [0:63];
always @(posedge tx3_clk_d) begin lo3 <= txd3; en3 <= tx3_ctl; t3_lo <= $realtime; end
always @(negedge tx3_clk_d) begin
    if (en3) begin
        if (!in3) begin in3 = 1; sfd3 = 0; n3 = 0; end
        if (!sfd3) begin if ({txd3, lo3} == 8'hD5) begin sfd3 = 1; t3_sfd = t3_lo; end end
        else begin if (n3 < 64) f3[n3] = {txd3, lo3}; n3 = n3 + 1; end
    end else if (in3) begin
        in3 = 0;
        if (!pc && f3[12] == 8'h08 && f3[23] == 8'd17 && {f3[34], f3[35]} == 16'd5001)
            $display("GEN_OUT %0d %0.0f", n3, t3_sfd * 1000.0);
    end
end
reg [3:0] lo_in; reg en_in; realtime t_in_lo, t_in_sfd; reg inr = 0, sfdr = 0; integer nr = 0;
reg [7:0] fr [0:63];
always @(posedge rx3_clk) begin lo_in <= link_rxd3; en_in <= link_rx3_ctl; t_in_lo <= $realtime; end
always @(negedge rx3_clk) begin
    if (!pc && en_in) begin
        if (!inr) begin inr = 1; sfdr = 0; nr = 0; end
        if (!sfdr) begin if ({link_rxd3, lo_in} == 8'hD5) begin sfdr = 1; t_in_sfd = t_in_lo; end end
        else begin if (nr < 64) fr[nr] = {link_rxd3, lo_in}; nr = nr + 1; end
    end else if (inr) begin
        inr = 0;
        if (fr[12] == 8'h08 && fr[23] == 8'd17 && {fr[36], fr[37]} == 16'd5001)
            $display("ECHO_IN %0d %0.0f", nr, t_in_sfd * 1000.0);
    end
end

// ---- the PC on J10A, after the runs ----
reg [8:0] mem [0:4095];
integer pos = 0, fout;
task pc_byte(input [7:0] d, input dv);
    begin
        @(negedge rx3_clk); #2 pc_rxd = d[3:0]; pc_rx_ctl = dv;
        @(posedge rx3_clk); #2 pc_rxd = d[7:4]; pc_rx_ctl = dv;
    end
endtask
task pc_frame;
    begin
        repeat (7) pc_byte(8'h55, 1);
        pc_byte(8'hD5, 1);
        while (!mem[pos][8]) begin pc_byte(mem[pos][7:0], 1); pos = pos + 1; end
        pc_byte(mem[pos][7:0], 1); pos = pos + 1;
        repeat (12) pc_byte(8'h00, 0);
    end
endtask
// replies to the PC, written for the decoder
reg [7:0] fo [0:2047]; integer no = 0; reg ino = 0, sfdo = 0;
always @(negedge tx3_clk_d) begin
    if (pc) begin
        if (en3) begin
            if (!ino) begin ino = 1; sfdo = 0; no = 0; end
            if (!sfdo) sfdo = ({txd3, lo3} == 8'hD5);
            else begin if (no < 2048) fo[no] = {txd3, lo3}; no = no + 1; end
        end else if (ino) begin
            ino = 0;
            for (k = 0; k < no - 4; k = k + 1) $fwrite(fout, "%03x\n", {(k == no - 5), fo[k]});
        end
    end
end

initial begin
    $readmemh("pc_in.hex", mem);
    fout = $fopen("out_frames.hex", "w");
    repeat (10) @(posedge clk);
    rst = 1'b0;
    wait (logic_inst.gen_on.gen_inst.phase_reg == 3'd5);
    $display("RUNS_DONE %0.0f", $realtime * 1000.0);
    #20000;
    pc = 1'b1;
    #2000;
    pc_frame;          // the PC's ARP request for J10A
    #20000;
    pc_frame;          // page 0: the 64-byte run
    #40000;
    pc_frame;          // page 32: the 1500-byte run
    #40000;
    $fclose(fout);
    $display("TEST PASSED");
    $finish;
end
endmodule
"""


def files():
    # the board's own top level and its receive clocks are left out (MMCM primitives)
    out = [(name, text) for name, text, _ in board.collect("kr260", "fast", True, refs_only=True)
           if name not in ("fpga.v", "rgmii_rx_clock.v")]
    for name in ("dp83867_mdio_model.v", "phy_link_model.v"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            out.append((name, f.read()))
    return out


def run(sim, count, offset):
    tool = board_latency_tool()
    F = core_tb._frames_tool()
    pc = [F.wire(F.arp_request(core_tb.PC_MAC, core_tb.PC_IP, GEN_IP))]
    for page in (0, 32):
        pc.append(F.wire(F.udp_frame(core_tb.PC_MAC, GEN_MAC, core_tb.PC_IP, GEN_IP, 50002 + page, tool.REPORT_PORT,
                                     tool.encode_read(page), ident=0x700 + page)))
    tb = TB.replace("@COUNT@", str(count)).replace("@OFFSETS@", "" if offset is None else ", .GEN_OFFSET(%d)" % offset)
    data = [("pc_in.hex", F.to_hex(pc))]
    res = simmod.simulate(files() + [("tb.v", tb)], "tb", False, sim, simmod.find_tools(), config.load(), wave=False,
                          time_limit_ns=20_000_000, data=data, wall_limit_s=3600)
    log = res.get("log") or ""
    outs = [(int(l.split()[1]), float(l.split()[2])) for l in log.splitlines() if l.startswith("GEN_OUT")]
    ins = [(int(l.split()[1]), float(l.split()[2])) for l in log.splitlines() if l.startswith("ECHO_IN")]
    problems = []
    if "RUNS_DONE" not in log:
        return ["the generator never finished its runs: " + log[-600:]], None
    # the warm-up datagrams come first; the two runs are the last 2 * count pairs
    pairs = list(zip(outs, ins))[-2 * count:]
    pins = [round((t_in - t_out) / 8000.0) for (_, t_out), (_, t_in) in pairs]
    reps = [f for f in F.from_hex(res.get("out_frames") or "") if len(f) > 42 and f[34:36] == tool.REPORT_PORT.to_bytes(2, "big")]
    if len(reps) < 2:
        return problems + ["%d answers from UDP port %d, expected 2" % (len(reps), tool.REPORT_PORT)], None
    summary = []
    for k, (rep_frame, label) in enumerate(zip(reps[:2], ("64-byte", "1500-byte"))):
        rep = tool.decode(rep_frame[42:])
        meter = sorted(b for b, n in enumerate(rep["bins"]) for _ in range(n))
        want = sorted(pins[k * count:(k + 1) * count])
        if rep["count"] != count or rep["missed"]:
            problems.append("%s run: the meter counted %d and missed %d, for %d datagrams" % (label, rep["count"], rep["missed"], count))
        if meter != want:
            problems.append("%s run: the meter's latencies %s differ from the pins' %s (clocks)" % (label, sorted(set(meter)), sorted(set(want))))
        summary.append("%s: %d packets, %d to %d clocks" % (label, rep["count"], rep["min"], rep["max"]))
    return problems, "; ".join(summary) + " (wire to wire at J10A's pins, through the modelled PHYs and cable)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", default="all")
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--offset", type=int, default=None, help="GEN_OFFSET to try instead of the board's default")
    a = ap.parse_args()
    sims = simmod.available(simmod.find_tools()) if a.sim == "all" else [a.sim]
    bad = 0
    for sim in sims:
        problems, summary = run(sim, a.count, a.offset)
        if problems:
            bad += 1
            print("FAIL [%s] %s" % (sim, "; ".join(problems)))
        else:
            print("ok   [%s] %s" % (sim, summary))
    print("generator build: all checks passed" if not bad else "generator build: %d simulator(s) failed" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
