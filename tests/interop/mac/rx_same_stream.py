#!/usr/bin/env python3
"""Our axis_gmii_rx and verilog-ethernet's, fed the same GMII stream: every output must be equal
on every cycle (data, valid, last, user, start_packet and both error flags).

The stream mixes good frames of 1 to 1500 bytes with the cases that must raise flags: a bad
FCS, rx_er in the middle of a frame, rx_er on an FCS byte, and a frame cut short (gmii_rx_dv
falls early, in the preamble, the data or the FCS). It also has runts with a good FCS, short
preambles, random bytes (D5 among them) on the line while gmii_rx_dv is low, rx_er while
gmii_rx_dv is low, and cfg_rx_enable switched off and on, between frames and inside them.

    python tests/interop/mac/rx_same_stream.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [7:0] rxd = 8'd0;
reg        dv = 1'b0, er = 1'b0, en = 1'b1;
wire [7:0] td_o, td_r;
wire       tv_o, tv_r, tl_o, tl_r, tu_o, tu_r, sp_o, sp_r, bf_o, bf_r, bc_o, bc_r;
axis_gmii_rx ours (.clk(clk), .rst(rst), .gmii_rxd(rxd), .gmii_rx_dv(dv), .gmii_rx_er(er),
    .m_axis_tdata(td_o), .m_axis_tvalid(tv_o), .m_axis_tlast(tl_o), .m_axis_tuser(tu_o),
    .cfg_rx_enable(en), .start_packet(sp_o), .error_bad_frame(bf_o), .error_bad_fcs(bc_o));
axis_gmii_rx_ref #(.PTP_TS_ENABLE(0)) theirs (.clk(clk), .rst(rst), .gmii_rxd(rxd), .gmii_rx_dv(dv),
    .gmii_rx_er(er), .m_axis_tdata(td_r), .m_axis_tvalid(tv_r), .m_axis_tlast(tl_r), .m_axis_tuser(tu_r),
    .ptp_ts(96'd0), .clk_enable(1'b1), .mii_select(1'b0), .cfg_rx_enable(en), .start_packet(sp_r),
    .error_bad_frame(bf_r), .error_bad_fcs(bc_r));

integer mismatches = 0, out_frames = 0, out_bad = 0, n_bad_frame = 0, n_bad_fcs = 0;
always @(posedge clk) begin
    if (!rst) begin
        if ({td_o, tv_o, tl_o, tu_o, sp_o, bf_o, bc_o} !== {td_r, tv_r, tl_r, tu_r, sp_r, bf_r, bc_r}) begin
            if (mismatches < 6)
                $display("MISMATCH t=%0d ns: ours data %h valid %b last %b user %b start %b bad_frame %b bad_fcs %b; his %h %b %b %b %b %b %b",
                         $time, td_o, tv_o, tl_o, tu_o, sp_o, bf_o, bc_o, td_r, tv_r, tl_r, tu_r, sp_r, bf_r, bc_r);
            mismatches = mismatches + 1;
        end
        if (tv_r && tl_r) begin
            out_frames = out_frames + 1;
            if (tu_r) out_bad = out_bad + 1;
        end
        if (bf_r) n_bad_frame = n_bad_frame + 1;
        if (bc_r) n_bad_fcs = n_bad_fcs + 1;
    end
end

// the reflected CRC-32 of one more byte, bit by bit
function [31:0] crc_byte;
    input [31:0] crc;
    input [7:0] data;
    integer i;
    reg [31:0] c;
    begin
        c = crc ^ {24'd0, data};
        for (i = 0; i < 8; i = i + 1) c = c[0] ? (c >> 1) ^ 32'hEDB88320 : (c >> 1);
        crc_byte = c;
    end
endfunction

reg [7:0] frame [0:1600];
integer seed = SEED, n, k, len, total, kind, pre, gap, pos, cut_at;
integer count [0:7];
reg [31:0] crc;
initial begin
    for (k = 0; k < 8; k = k + 1) count[k] = 0;
    repeat (8) @(negedge clk);
    rst = 1'b0;
    for (n = 0; n < NFRAMES; n = n + 1) begin
        // idle bytes: anything, sometimes the SFD itself, sometimes rx_er (false carrier)
        gap = 1 + $unsigned($random(seed)) % 16;
        repeat (gap) begin
            dv = 1'b0;
            k = $unsigned($random(seed)) % 8;
            rxd = (k == 0) ? 8'hD5 : (k == 1) ? 8'h55 : $random(seed);
            er = (k == 2);
            if ($unsigned($random(seed)) % 64 == 0) en = !en;
            @(negedge clk);
        end
        er = 1'b0;
        if (!en && $unsigned($random(seed)) % 2) en = 1'b1;
        // the frame: data, then the FCS least significant byte first
        k = $unsigned($random(seed)) % 8;
        len = (k == 0) ? 1 + $unsigned($random(seed)) % 1500 : (k < 3) ? 1 + $unsigned($random(seed)) % 8
              : 1 + $unsigned($random(seed)) % 100;
        crc = 32'hFFFFFFFF;
        for (k = 0; k < len; k = k + 1) begin
            frame[k] = $random(seed);
            crc = crc_byte(crc, frame[k]);
        end
        crc = ~crc;
        for (k = 0; k < 4; k = k + 1) frame[len + k] = crc[8*k +: 8];
        total = len + 4;
        // 0 good, 1 bad FCS, 2 rx_er in the data, 3 rx_er on an FCS byte, 4 cut short
        kind = $unsigned($random(seed)) % 8;
        if (kind > 4) kind = 0;
        count[kind] = count[kind] + 1;
        if (kind == 1) begin
            pos = $unsigned($random(seed)) % total;
            frame[pos] = frame[pos] ^ (8'd1 << ($unsigned($random(seed)) % 8));
        end
        pos = (kind == 2) ? $unsigned($random(seed)) % len : (kind == 3) ? len + $unsigned($random(seed)) % 4 : -1;
        // cut short: gmii_rx_dv falls anywhere from the preamble to the last FCS byte
        cut_at = (kind == 4) ? $unsigned($random(seed)) % (total + 8) : total + 8;
        pre = ($unsigned($random(seed)) % 8 == 0) ? $unsigned($random(seed)) % 8 : 7;
        if ($unsigned($random(seed)) % 32 == 0) en = !en;
        k = 0;
        // preamble and SFD
        while (k < pre + 1 && k < cut_at) begin
            dv = 1'b1;
            rxd = (k < pre) ? 8'h55 : 8'hD5;
            @(negedge clk);
            k = k + 1;
        end
        k = 0;
        while (k < total && k + 8 < cut_at) begin
            dv = 1'b1;
            rxd = frame[k];
            er = (k == pos);
            if ($unsigned($random(seed)) % 512 == 0) en = !en;
            @(negedge clk);
            k = k + 1;
        end
        er = 1'b0;
    end
    dv = 1'b0;
    en = 1'b1;
    repeat (40) @(negedge clk);
    $display("RESULT frames sent %0d: good %0d, bad FCS %0d, rx_er in data %0d, rx_er on FCS %0d, cut short %0d; frames out %0d (%0d with tuser), error_bad_frame %0d, error_bad_fcs %0d; mismatches %0d",
             NFRAMES, count[0], count[1], count[2], count[3], count[4], out_frames, out_bad, n_bad_frame, n_bad_fcs, mismatches);
    if (mismatches == 0 && out_frames > NFRAMES / 2 && n_bad_fcs > 0 && n_bad_frame > n_bad_fcs) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = common.args(__doc__, frames=2000)
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed))
    files = [("lfsr.v", common.ours("09-lfsr-full")), ("axis_gmii_rx.v", common.ours("05-axis-gmii-rx", a.bug)),
             ("lfsr_ref.v", common.theirs("lfsr", ["lfsr"])),
             ("axis_gmii_rx_ref.v", common.theirs("axis_gmii_rx", ["axis_gmii_rx", "lfsr"])),
             ("tb.v", tb)]
    return 0 if common.run(files, a.sim, "rx_same_stream") else 1


if __name__ == "__main__":
    sys.exit(main())
