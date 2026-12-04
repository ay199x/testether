#!/usr/bin/env python3
"""Our axis_gmii_tx (problem 3-07) and verilog-ethernet's, fed the same stream: the GMII outputs
(txd, tx_en, tx_er), tready, start_packet and error_underflow must be equal on every cycle, gaps
included. Frames of random length from 2 to 1500 bytes with random gaps, back to back included,
some marked bad with tuser and some cut by an underflow.

Frames of one byte are left out: his transmitter takes the first byte of the next frame into
such a frame, or flags it as an underflow; ours sends it correctly. That is the one difference
on purpose, and tx_into_rx.py sends one-byte frames from ours into his receiver.

    python tests/interop/mac/tx_same_stream.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [7:0] tdata = 0;
reg        tvalid = 0, tlast = 0, tuser = 0;
wire       tready_o, tready_r;
wire [7:0] txd_o, txd_r;
wire       en_o, en_r, er_o, er_r, sp_o, sp_r, uf_o, uf_r;
axis_gmii_tx ours (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid), .s_axis_tready(tready_o),
    .s_axis_tlast(tlast), .s_axis_tuser(tuser), .gmii_txd(txd_o), .gmii_tx_en(en_o), .gmii_tx_er(er_o),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(sp_o), .error_underflow(uf_o));
axis_gmii_tx_ref #(.DATA_WIDTH(8), .ENABLE_PADDING(1), .MIN_FRAME_LENGTH(64), .PTP_TS_ENABLE(0)) theirs (
    .clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid), .s_axis_tready(tready_r),
    .s_axis_tlast(tlast), .s_axis_tuser(tuser), .gmii_txd(txd_r), .gmii_tx_en(en_r), .gmii_tx_er(er_r),
    .ptp_ts(96'd0), .m_axis_ptp_ts(), .m_axis_ptp_ts_tag(), .m_axis_ptp_ts_valid(),
    .clk_enable(1'b1), .mii_select(1'b0), .cfg_ifg(8'd12), .cfg_tx_enable(1'b1),
    .start_packet(sp_r), .error_underflow(uf_r));
integer seed = SEED, frames = 0, errors = 0, cycles = 0, bad = 0, underflows = 0, ones = 0, n, len, gap, k, held;
always @(posedge clk) begin
    cycles = cycles + 1;
    if ({txd_o, en_o, er_o, tready_o, sp_o, uf_o} !== {txd_r, en_r, er_r, tready_r, sp_r, uf_r}) begin
        if (errors < 6) $display("MISMATCH t=%0d ns: ours txd %h en %b er %b ready %b sp %b uf %b, his %h %b %b %b %b %b", $time,
                                 txd_o, en_o, er_o, tready_o, sp_o, uf_o, txd_r, en_r, er_r, tready_r, sp_r, uf_r);
        errors = errors + 1;
    end
end
initial begin
    repeat (4) @(negedge clk);
    rst = 1'b0;
    for (n = 0; n < NFRAMES; n = n + 1) begin
        len = MINLEN + ($unsigned($random(seed)) % ((n % 4 == 0) ? 1501 - MINLEN : 101 - MINLEN));
        if (len == 1 && ones < 3) $display("RESULT a frame of one byte is offered at t=%0d ns", $time);
        if (len == 1) ones = ones + 1;
        gap = ($unsigned($random(seed)) % 3 == 0) ? 0 : $unsigned($random(seed)) % 30;
        repeat (gap) @(negedge clk);
        k = 0;
        held = 0;
        while (k < len) begin
            tdata = $random(seed);
            tvalid = 1'b1;
            if (n % 7 == 3 && k == len / 2 && held < 3) begin
                tvalid = 1'b0;          // the source runs dry for three cycles
                held = held + 1;
                if (held == 1) underflows = underflows + 1;
            end
            tlast = (k == len - 1);
            tuser = tlast && (n % 9 == 5);
            @(posedge clk);
            if (tvalid && tready_o) k = k + 1;
            @(negedge clk);
        end
        if (n % 9 == 5) bad = bad + 1;
        tvalid = 1'b0; tlast = 1'b0; tuser = 0;
        frames = frames + 1;
    end
    repeat (2000) @(negedge clk);
    $display("RESULT frames %0d (bad %0d, underflows %0d), cycles compared %0d, mismatches %0d", frames, bad, underflows, cycles, errors);
    if (errors == 0) $display("TEST PASSED"); else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = common.args(__doc__, extra=[("--min-len", 2, "shortest frame; 1 shows where his transmitter differs")])
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed + 6)).replace("MINLEN", str(a.min_len))
    files = [("lfsr.v", common.ours("09-lfsr-full")), ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx", a.bug)),
             ("lfsr_ref.v", common.theirs("lfsr", ["lfsr"])),
             ("axis_gmii_tx_ref.v", common.theirs("axis_gmii_tx", ["axis_gmii_tx", "lfsr"])),
             ("tb.v", tb)]
    return 0 if common.run(files, a.sim, "tx_same_stream") else 1


if __name__ == "__main__":
    sys.exit(main())
