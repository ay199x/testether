#!/usr/bin/env python3
"""Our eth_mac_1g_fifo and verilog-ethernet's, wire to wire, on five clocks.

Each transmitter's clock is the other receiver's clock, as a PHY would recover it, and the two
are 100 ppm apart (8.0000 and 8.0008 ns; the testbench runs at 1 fs precision so that the
difference is real, and the RESULT line counts the edges of both). Each MAC has a logic clock of
its own (6.4 and 7 ns), both faster than the wire, so that no receive FIFO ever has to drop. Frames go both ways at once, with random gaps: 1 to 1500 bytes from ours
to his, 2 to 1500 from his to ours (his transmitter mishandles a one-byte frame, see
one_byte_frames.py). One in eight is marked bad with tuser and must be dropped by the sender's
transmit FIFO. Every good frame must come out of the other MAC's receive FIFO, padded to 60
bytes, in order, with tuser low.

    python tests/interop/mac/mac_fifo_loop.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TB = r"""`timescale 1ns / 1fs
module tb;
reg clk_a = 1'b0, clk_b = 1'b0, lclk_o = 1'b0, lclk_h = 1'b0, rst = 1'b1;
always #4      clk_a = ~clk_a;     // our tx_clk, his rx_clk
always #4.0004 clk_b = ~clk_b;     // his tx_clk, our rx_clk: 100 ppm slower
always #3.2    lclk_o = ~lclk_o;   // our logic_clk
always #3.5    lclk_h = ~lclk_h;   // his logic_clk: both sinks read faster than the wire delivers

wire [7:0] txd_o, txd_h;
wire       txen_o, txer_o, txen_h, txer_h;

// ours: its stream ports, prefix o_
reg  [7:0] o_tdata = 0;
reg        o_tvalid = 0, o_tlast = 0, o_tuser = 0;
wire       o_tready;
wire [7:0] o_rdata;
wire       o_rvalid, o_rlast, o_ruser;
eth_mac_1g_fifo ours (
    .rx_clk(clk_b), .rx_rst(rst), .tx_clk(clk_a), .tx_rst(rst), .logic_clk(lclk_o), .logic_rst(rst),
    .tx_axis_tdata(o_tdata), .tx_axis_tvalid(o_tvalid), .tx_axis_tready(o_tready), .tx_axis_tlast(o_tlast),
    .tx_axis_tuser(o_tuser),
    .rx_axis_tdata(o_rdata), .rx_axis_tvalid(o_rvalid), .rx_axis_tready(1'b1), .rx_axis_tlast(o_rlast),
    .rx_axis_tuser(o_ruser),
    .gmii_rxd(txd_h), .gmii_rx_dv(txen_h), .gmii_rx_er(txer_h),
    .gmii_txd(txd_o), .gmii_tx_en(txen_o), .gmii_tx_er(txer_o),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(), .rx_error_bad_fcs(), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1)
);

// his: prefix h_
reg  [7:0] h_tdata = 0;
reg        h_tvalid = 0, h_tlast = 0, h_tuser = 0;
wire       h_tready;
wire [7:0] h_rdata;
wire       h_rvalid, h_rlast, h_ruser;
eth_mac_1g_fifo_ref theirs (
    .rx_clk(clk_a), .rx_rst(rst), .tx_clk(clk_b), .tx_rst(rst), .logic_clk(lclk_h), .logic_rst(rst),
    .tx_axis_tdata(h_tdata), .tx_axis_tkeep(1'b1), .tx_axis_tvalid(h_tvalid), .tx_axis_tready(h_tready),
    .tx_axis_tlast(h_tlast), .tx_axis_tuser(h_tuser),
    .rx_axis_tdata(h_rdata), .rx_axis_tkeep(), .rx_axis_tvalid(h_rvalid), .rx_axis_tready(1'b1),
    .rx_axis_tlast(h_rlast), .rx_axis_tuser(h_ruser),
    .gmii_rxd(txd_o), .gmii_rx_dv(txen_o), .gmii_rx_er(txer_o),
    .gmii_txd(txd_h), .gmii_tx_en(txen_h), .gmii_tx_er(txer_h),
    .rx_clk_enable(1'b1), .tx_clk_enable(1'b1), .rx_mii_select(1'b0), .tx_mii_select(1'b0),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(), .rx_error_bad_fcs(), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1)
);

// frame i of direction d (0: ours to his, 1: his to ours): its length, whether it is bad, and
// byte k = (i*37 + k*11 + d*101); bytes 0 and 1 carry i
integer len_d [0:1][0:4095];
reg     bad_d [0:1][0:4095];
function [7:0] fbyte;
    input integer d, i, k;
    begin
        fbyte = (k == 0) ? i[7:0] : (k == 1) ? i[15:8] : (i * 37 + k * 11 + d * 101);
    end
endfunction

integer seed = SEED, seed_g0 = SEED + 1, seed_g1 = SEED + 2, i, d;   // the gaps: one seed per sender
integer sent [0:1], got [0:1], mism [0:1], gaps;
initial begin
    for (d = 0; d < 2; d = d + 1) begin
        sent[d] = 0; got[d] = 0; mism[d] = 0;
        for (i = 0; i < NFRAMES; i = i + 1) begin
            len_d[d][i] = (2 - (d == 0)) + $unsigned($random(seed)) % ((i % 4 == 0) ? 1499 : 99);
            if (d == 0 && i % 50 == 7) len_d[d][i] = 1;
            if (i % 50 == 3) len_d[d][i] = 59 + (i / 50) % 4;     // around the padding
            bad_d[d][i] = ($unsigned($random(seed)) % 8 == 0);
        end
    end
end

// a sender per side, on its own logic clock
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

// a checker per side: direction 0 comes out of his MAC, direction 1 out of ours
integer pos [0:1], cur [0:1];
initial begin pos[0] = 0; pos[1] = 0; cur[0] = 0; cur[1] = 0; end
task automatic check_byte;
    input integer dd;
    input [7:0] data;
    input last, user;
    integer wl;
    begin
        while (cur[dd] < NFRAMES && bad_d[dd][cur[dd]]) cur[dd] = cur[dd] + 1;     // dropped by the sender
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

integer good0, good1, edges_a = 0, edges_b = 0;
always @(posedge clk_a) edges_a = edges_a + 1;
always @(posedge clk_b) edges_b = edges_b + 1;
initial begin
    repeat (20) @(negedge lclk_h);
    rst = 1'b0;
    repeat (40) @(negedge lclk_h);
    fork
        send_side(0);
        send_side(1);
    join
    repeat (40000) @(negedge clk_a);
    good0 = 0; good1 = 0;
    for (i = 0; i < NFRAMES; i = i + 1) begin
        if (!bad_d[0][i]) good0 = good0 + 1;
        if (!bad_d[1][i]) good1 = good1 + 1;
    end
    $display("RESULT ours to his: %0d frames sent (%0d marked bad), %0d received, mismatches %0d", sent[0],
             sent[0] - good0, got[0], mism[0]);
    $display("RESULT his to ours: %0d frames sent (%0d marked bad), %0d received, mismatches %0d", sent[1],
             sent[1] - good1, got[1], mism[1]);
    $display("RESULT clocks: %0d edges of our tx_clk, %0d of his, %0d apart", edges_a, edges_b, edges_a - edges_b);
    if (mism[0] == 0 && mism[1] == 0 && got[0] == good0 && got[1] == good1) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

HIS = ("eth_mac_1g_fifo", "eth_mac_1g", "axis_gmii_rx", "axis_gmii_tx", "lfsr", "axis_async_fifo_adapter",
       "axis_async_fifo", "axis_adapter", "mac_ctrl_tx", "mac_ctrl_rx", "mac_pause_ctrl_tx", "mac_pause_ctrl_rx")


def main():
    a = common.args(__doc__, frames=500)
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed))
    files = [("lfsr.v", common.ours("09-lfsr-full"))]
    if a.bug:
        # the wrapper's own planted bugs are in its FIFO settings and status crossings, which a
        # loopback at full rate does not reach; --bug takes a broken MAC of the UVM problem,
        # which holds eth_mac_1g, axis_gmii_rx and axis_gmii_tx in one file
        files.append(("eth_mac_1g.v", common.ours("06-eth-mac-1g", a.bug, src="09-tb-uvm-mac")))
    else:
        files += [("axis_gmii_rx.v", common.ours("05-axis-gmii-rx")),
                  ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx")),
                  ("eth_mac_1g.v", common.ours("06-eth-mac-1g"))]
    files += [("axis_async_fifo.v", common.ours("07-async-fifo-drop")),
              ("eth_mac_1g_fifo.v", common.ours("08-eth-mac-1g-fifo"))]
    for name in ("lfsr", "axis_gmii_rx", "axis_gmii_tx", "eth_mac_1g", "eth_mac_1g_fifo"):
        files.append((name + "_ref.v", common.theirs(name, HIS)))
    for name in ("axis_async_fifo_adapter", "axis_async_fifo", "axis_adapter"):
        files.append((name + "_ref.v", common.theirs(name, HIS, folder=common.REF_AXIS)))
    files.append(("tb.v", tb))
    return 0 if common.run(files, a.sim, "mac_fifo_loop") else 1


if __name__ == "__main__":
    sys.exit(main())
