#!/usr/bin/env python3
"""Our eth_mac_1g_rgmii_fifo and verilog-ethernet's, wired pin to pin over RGMII, with the generic
DDR bodies on both.

Each side sends its RGMII clock from its own gtx_clk90, so each receiver gets the other side's
clock with its edges in the middle of the data, as on a board. The two gtx_clk are 100 ppm apart
(8.0000 and 8.0008 ns; 1 fs precision, and the RESULT line counts the edges), and each side has a
logic clock of its own (6.4 and 7 ns), both faster than the wire. Frames go both ways at once, with random gaps: 1 to 1500
bytes from ours to his, 2 to 1500 from his to ours (his transmitter mishandles a one-byte frame).
One in eight is marked bad and must be dropped by the sender's transmit FIFO. Every good frame
must come out of the other side, padded to 60 bytes, in order, with tuser low.

    python tests/interop/mac/rgmii_pin_to_pin.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TB = r"""`timescale 1ns / 1fs
module tb;
reg clk_o = 1'b0, clk90_o = 1'b0, clk_h = 1'b0, clk90_h = 1'b0, lclk_o = 1'b0, lclk_h = 1'b0, rst = 1'b1;
always #4 clk_o = ~clk_o;
initial begin #2; forever #4 clk90_o = ~clk90_o; end
always #4.0004 clk_h = ~clk_h;                      // 100 ppm slower
initial begin #2.0002; forever #4.0004 clk90_h = ~clk90_h; end
always #3.2 lclk_o = ~lclk_o;
always #3.5 lclk_h = ~lclk_h;                      // both sinks faster than the wire

wire       o_txc, o_txctl, h_txc, h_txctl;
wire [3:0] o_txd, h_txd;

reg  [7:0] o_tdata = 0;
reg        o_tvalid = 0, o_tlast = 0, o_tuser = 0;
wire       o_tready;
wire [7:0] o_rdata;
wire       o_rvalid, o_rlast, o_ruser;
eth_mac_1g_rgmii_fifo ours (
    .gtx_clk(clk_o), .gtx_clk90(clk90_o), .gtx_rst(rst), .logic_clk(lclk_o), .logic_rst(rst),
    .tx_axis_tdata(o_tdata), .tx_axis_tvalid(o_tvalid), .tx_axis_tready(o_tready), .tx_axis_tlast(o_tlast),
    .tx_axis_tuser(o_tuser),
    .rx_axis_tdata(o_rdata), .rx_axis_tvalid(o_rvalid), .rx_axis_tready(1'b1), .rx_axis_tlast(o_rlast),
    .rx_axis_tuser(o_ruser),
    .rgmii_rx_clk(h_txc), .rgmii_rxd(h_txd), .rgmii_rx_ctl(h_txctl),
    .rgmii_tx_clk(o_txc), .rgmii_txd(o_txd), .rgmii_tx_ctl(o_txctl),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(), .rx_error_bad_fcs(), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .speed(), .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1)
);

reg  [7:0] h_tdata = 0;
reg        h_tvalid = 0, h_tlast = 0, h_tuser = 0;
wire       h_tready;
wire [7:0] h_rdata;
wire       h_rvalid, h_rlast, h_ruser;
wire [1:0] h_speed;
eth_mac_1g_rgmii_fifo_ref theirs (
    .gtx_clk(clk_h), .gtx_clk90(clk90_h), .gtx_rst(rst), .logic_clk(lclk_h), .logic_rst(rst),
    .tx_axis_tdata(h_tdata), .tx_axis_tkeep(1'b1), .tx_axis_tvalid(h_tvalid), .tx_axis_tready(h_tready),
    .tx_axis_tlast(h_tlast), .tx_axis_tuser(h_tuser),
    .rx_axis_tdata(h_rdata), .rx_axis_tkeep(), .rx_axis_tvalid(h_rvalid), .rx_axis_tready(1'b1),
    .rx_axis_tlast(h_rlast), .rx_axis_tuser(h_ruser),
    .rgmii_rx_clk(o_txc), .rgmii_rxd(o_txd), .rgmii_rx_ctl(o_txctl),
    .rgmii_tx_clk(h_txc), .rgmii_txd(h_txd), .rgmii_tx_ctl(h_txctl),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(), .rx_error_bad_fcs(), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .speed(h_speed), .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1)
);

integer len_d [0:1][0:4095];
reg     bad_d [0:1][0:4095];
function [7:0] fbyte;
    input integer d, i, k;
    begin
        fbyte = (k == 0) ? i[7:0] : (k == 1) ? i[15:8] : (i * 37 + k * 11 + d * 101);
    end
endfunction

integer seed = SEED, seed_g0 = SEED + 1, seed_g1 = SEED + 2, i, d;
integer sent [0:1], got [0:1], mism [0:1];
initial begin
    for (d = 0; d < 2; d = d + 1) begin
        sent[d] = 0; got[d] = 0; mism[d] = 0;
        for (i = 0; i < NFRAMES; i = i + 1) begin
            len_d[d][i] = (2 - (d == 0)) + $unsigned($random(seed)) % ((i % 4 == 0) ? 1499 : 99);
            if (i % 50 == 3) len_d[d][i] = 59 + (i / 50) % 4;
            if (d == 0 && i % 50 == 7) len_d[d][i] = 1;
            bad_d[d][i] = ($unsigned($random(seed)) % 8 == 0);
        end
    end
end

task automatic send_side;
    input integer dd;
    integer n, k, gap;
    begin
        for (n = 0; n < NFRAMES; n = n + 1) begin
            k = 0;
            while (k < len_d[dd][n]) begin
                if (dd == 0) begin
                    o_tdata = fbyte(dd, n, k); o_tvalid = 1'b1; o_tlast = (k == len_d[dd][n] - 1);
                    o_tuser = bad_d[dd][n] && (k == len_d[dd][n] - 1);
                    @(posedge lclk_o);
                    if (o_tready) k = k + 1;
                    @(negedge lclk_o);
                end else begin
                    h_tdata = fbyte(dd, n, k); h_tvalid = 1'b1; h_tlast = (k == len_d[dd][n] - 1);
                    h_tuser = bad_d[dd][n] && (k == len_d[dd][n] - 1);
                    @(posedge lclk_h);
                    if (h_tready) k = k + 1;
                    @(negedge lclk_h);
                end
            end
            if (dd == 0) begin o_tvalid = 1'b0; o_tlast = 1'b0; o_tuser = 1'b0; end
            else begin h_tvalid = 1'b0; h_tlast = 1'b0; h_tuser = 1'b0; end
            if (dd == 0) gap = $unsigned($random(seed_g0)) % 40;
            else gap = $unsigned($random(seed_g1)) % 40;
            repeat (gap) begin
                if (dd == 0) @(negedge lclk_o); else @(negedge lclk_h);
            end
            sent[dd] = sent[dd] + 1;
        end
    end
endtask

integer pos [0:1], cur [0:1];
initial begin pos[0] = 0; pos[1] = 0; cur[0] = 0; cur[1] = 0; end
task automatic check_byte;
    input integer dd;
    input [7:0] data;
    input last, user;
    integer wl;
    begin
        while (cur[dd] < NFRAMES && bad_d[dd][cur[dd]]) cur[dd] = cur[dd] + 1;
        wl = (len_d[dd][cur[dd]] < 60) ? 60 : len_d[dd][cur[dd]];
        if (cur[dd] >= NFRAMES || data !== ((pos[dd] < len_d[dd][cur[dd]]) ? fbyte(dd, cur[dd], pos[dd]) : 8'h00) ||
            last !== (pos[dd] == wl - 1) || (last && user)) begin
            if (mism[dd] < 6) $display("MISMATCH direction %0d frame %0d byte %0d: got %h last %b user %b", dd, cur[dd],
                                      pos[dd], data, last, user);
            mism[dd] = mism[dd] + 1;
        end
        pos[dd] = pos[dd] + 1;
        if (last) begin
            got[dd] = got[dd] + 1;
            cur[dd] = cur[dd] + 1;
            pos[dd] = 0;
        end
    end
endtask
always @(posedge lclk_h) if (h_rvalid) check_byte(0, h_rdata, h_rlast, h_ruser);
always @(posedge lclk_o) if (o_rvalid) check_byte(1, o_rdata, o_rlast, o_ruser);

integer good0, good1, edges_o = 0, edges_h = 0;
always @(posedge clk_o) edges_o = edges_o + 1;
always @(posedge clk_h) edges_h = edges_h + 1;
initial begin
    repeat (20) @(negedge lclk_h);
    rst = 1'b0;
    repeat (200) @(negedge lclk_h);      // both sides out of reset, his speed detector settled
    fork
        send_side(0);
        send_side(1);
    join
    repeat (40000) @(negedge clk_o);
    good0 = 0; good1 = 0;
    for (i = 0; i < NFRAMES; i = i + 1) begin
        if (!bad_d[0][i]) good0 = good0 + 1;
        if (!bad_d[1][i]) good1 = good1 + 1;
    end
    $display("RESULT ours to his: %0d frames sent (%0d marked bad), %0d received, mismatches %0d", sent[0],
             sent[0] - good0, got[0], mism[0]);
    $display("RESULT his to ours: %0d frames sent (%0d marked bad), %0d received, mismatches %0d", sent[1],
             sent[1] - good1, got[1], mism[1]);
    $display("RESULT clocks: %0d edges of our gtx_clk, %0d of his, %0d apart; his speed %b", edges_o, edges_h,
             edges_o - edges_h, h_speed);
    if (mism[0] == 0 && mism[1] == 0 && got[0] == good0 && got[1] == good1 && h_speed == 2'b10) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

HIS = ("eth_mac_1g_rgmii_fifo", "eth_mac_1g_rgmii", "rgmii_phy_if", "ssio_ddr_in", "iddr", "oddr", "eth_mac_1g",
       "axis_gmii_rx", "axis_gmii_tx", "lfsr", "axis_async_fifo_adapter", "axis_async_fifo", "axis_adapter",
       "mac_ctrl_tx", "mac_ctrl_rx", "mac_pause_ctrl_tx", "mac_pause_ctrl_rx")


def main():
    a = common.args(__doc__, frames=300)
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed))
    files = [("lfsr.v", common.ours("09-lfsr-full")),
             ("axis_gmii_rx.v", common.ours("05-axis-gmii-rx")),
             ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx")),
             ("eth_mac_1g.v", common.ours("06-eth-mac-1g")),
             ("axis_async_fifo.v", common.ours("07-async-fifo-drop")),
             ("eth_mac_1g_fifo.v", common.ours("08-eth-mac-1g-fifo")),
             ("ddr.v", common.ours("04-vendor-primitives")),
             ("rgmii.v", common.ours("05-rgmii-phy-if", a.bug))]
    for name in ("lfsr", "axis_gmii_rx", "axis_gmii_tx", "eth_mac_1g", "rgmii_phy_if", "ssio_ddr_in", "iddr", "oddr",
                 "eth_mac_1g_rgmii", "eth_mac_1g_rgmii_fifo"):
        files.append((name + "_ref.v", common.theirs(name, HIS)))
    for name in ("axis_async_fifo_adapter", "axis_async_fifo", "axis_adapter"):
        files.append((name + "_ref.v", common.theirs(name, HIS, folder=common.REF_AXIS)))
    files.append(("tb.v", tb))
    return 0 if common.run(files, a.sim, "rgmii_pin_to_pin") else 1


if __name__ == "__main__":
    sys.exit(main())
