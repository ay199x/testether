#!/usr/bin/env python3
"""The one place where our transmitter differs from verilog-ethernet's on purpose: a frame of one
byte. Each transmitter is sent the same two cases on its own:

  case 1: a one-byte frame A5, then at once (no gap) a frame of 20 bytes
  case 2: a one-byte frame A5, then five idle cycles, then a frame of 20 bytes

and the frames on its wire are printed: length after the SFD, the first bytes, and whether
gmii_tx_er was raised and error_underflow pulsed. Ours must send each frame correctly (60 bytes
of data and padding plus 4 of FCS, no error); the bench records what his does.

    python tests/interop/mac/one_byte_frames.py [--sim iverilog|xsim|all]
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
reg        tvalid = 0, tlast = 0;
wire       tready_o, tready_r;
wire [7:0] txd_o, txd_r;
wire       en_o, en_r, er_o, er_r, uf_o, uf_r;
reg        use_ours = 1'b1;     // which transmitter the source serves
wire       tready = use_ours ? tready_o : tready_r;
axis_gmii_tx ours (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid && use_ours), .s_axis_tready(tready_o),
    .s_axis_tlast(tlast), .s_axis_tuser(1'b0), .gmii_txd(txd_o), .gmii_tx_en(en_o), .gmii_tx_er(er_o),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(), .error_underflow(uf_o));
axis_gmii_tx_ref #(.PTP_TS_ENABLE(0)) theirs (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid && !use_ours),
    .s_axis_tready(tready_r), .s_axis_tlast(tlast), .s_axis_tuser(1'b0), .gmii_txd(txd_r), .gmii_tx_en(en_r),
    .gmii_tx_er(er_r), .ptp_ts(96'd0), .m_axis_ptp_ts(), .m_axis_ptp_ts_tag(), .m_axis_ptp_ts_valid(),
    .clk_enable(1'b1), .mii_select(1'b0), .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(), .error_underflow(uf_r));
wire [7:0] txd = use_ours ? txd_o : txd_r;
wire       en = use_ours ? en_o : en_r;
wire       er = use_ours ? er_o : er_r;
wire       uf = use_ours ? uf_o : uf_r;
integer n = 0, ers = 0, ufs = 0, bad_ours = 0, frames = 0;
reg [7:0] b8, b9;
reg en_d = 1'b0;
always @(posedge clk) begin
    if (en) begin
        if (n == 8) b8 = txd;
        if (n == 9) b9 = txd;
        if (er) ers = ers + 1;
        n = n + 1;
    end else if (en_d) begin
        $display("RESULT %0s: a frame of %0d bytes after the SFD, starting %h %h, tx_er on %0d bytes, underflow pulses %0d",
                 use_ours ? "ours" : "his ", n - 8, b8, b9, ers, ufs);
        if (use_ours && (n - 8 != 64 || ers != 0 || ufs != 0)) bad_ours = bad_ours + 1;
        frames = frames + 1;
        n = 0; ers = 0; ufs = 0;
    end
    if (uf) ufs = ufs + 1;
    en_d = en;
end
task send;
    input integer len;
    integer k;
    begin
        k = 0;
        while (k < len) begin
            tdata = (len == 1) ? 8'hA5 : 8'h10 + k;
            tvalid = 1'b1;
            tlast = (k == len - 1);
            @(posedge clk);
            if (tready) k = k + 1;
            @(negedge clk);
        end
        tvalid = 1'b0;
        tlast = 1'b0;
    end
endtask
integer side, gap;
initial begin
    repeat (4) @(negedge clk);
    rst = 1'b0;
    for (side = 0; side < 2; side = side + 1) begin
        use_ours = (side == 0);
        for (gap = 0; gap <= 5; gap = gap + 5) begin
            $display("RESULT %0s, case %0d: one byte, then %0d idle cycles, then 20 bytes", use_ours ? "ours" : "his ", gap ? 2 : 1, gap);
            send(1);
            repeat (gap) @(negedge clk);
            send(20);
            repeat (300) @(negedge clk);
        end
    end
    if (bad_ours == 0 && frames >= 4) $display("TEST PASSED"); else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = common.args(__doc__)
    files = [("lfsr.v", common.ours("09-lfsr-full")), ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx", a.bug)),
             ("lfsr_ref.v", common.theirs("lfsr", ["lfsr"])),
             ("axis_gmii_tx_ref.v", common.theirs("axis_gmii_tx", ["axis_gmii_tx", "lfsr"])),
             ("tb.v", TB)]
    return 0 if common.run(files, a.sim, "one_byte_frames", time_limit_ns=50_000_000) else 1


if __name__ == "__main__":
    sys.exit(main())
