#!/usr/bin/env python3
"""A transmitter into a receiver across GMII, one of them ours and the other verilog-ethernet's:

    python tests/interop/mac/tx_into_rx.py --dir ours_his     our axis_gmii_tx into his axis_gmii_rx
    python tests/interop/mac/tx_into_rx.py --dir his_ours     his axis_gmii_tx into our axis_gmii_rx

Frames of random length (1 to 1500 bytes) with random gaps, back to back included. Every frame
must come out of the receiver with the bytes sent, padded with zeros to 60, and with no error
flag (tuser, error_bad_frame, error_bad_fcs). His transmitter sends a one-byte frame wrongly (it
takes the first byte of the frame behind it, or flags an underflow), so frames into our receiver
from his transmitter are at least two bytes long.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

OURS_TX = """axis_gmii_tx tx (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid), .s_axis_tready(tready),
    .s_axis_tlast(tlast), .s_axis_tuser(1'b0), .gmii_txd(txd), .gmii_tx_en(txen), .gmii_tx_er(txer),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(), .error_underflow());"""
HIS_TX = """axis_gmii_tx_ref #(.PTP_TS_ENABLE(0)) tx (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid),
    .s_axis_tready(tready), .s_axis_tlast(tlast), .s_axis_tuser(1'b0), .gmii_txd(txd), .gmii_tx_en(txen),
    .gmii_tx_er(txer), .ptp_ts(96'd0), .m_axis_ptp_ts(), .m_axis_ptp_ts_tag(), .m_axis_ptp_ts_valid(),
    .clk_enable(1'b1), .mii_select(1'b0), .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(), .error_underflow());"""
OURS_RX = """axis_gmii_rx rx (.clk(clk), .rst(rst), .gmii_rxd(txd), .gmii_rx_dv(txen), .gmii_rx_er(txer),
    .m_axis_tdata(rdata), .m_axis_tvalid(rvalid), .m_axis_tlast(rlast), .m_axis_tuser(ruser),
    .cfg_rx_enable(1'b1), .start_packet(), .error_bad_frame(bad_frame), .error_bad_fcs(bad_fcs));"""
HIS_RX = """axis_gmii_rx_ref #(.PTP_TS_ENABLE(0)) rx (.clk(clk), .rst(rst), .gmii_rxd(txd), .gmii_rx_dv(txen), .gmii_rx_er(txer),
    .m_axis_tdata(rdata), .m_axis_tvalid(rvalid), .m_axis_tlast(rlast), .m_axis_tuser(ruser), .ptp_ts(96'd0),
    .clk_enable(1'b1), .mii_select(1'b0), .cfg_rx_enable(1'b1), .start_packet(), .error_bad_frame(bad_frame),
    .error_bad_fcs(bad_fcs));"""

TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [7:0] tdata = 0;
reg        tvalid = 0, tlast = 0;
wire       tready;
wire [7:0] txd, rdata;
wire       txen, txer, rvalid, rlast, ruser, bad_frame, bad_fcs;
TXINST
RXINST
// every byte the receiver must deliver, frame after frame: the bytes sent, padded to 60
reg [7:0] sent [0:1048575];
integer n_sent = 0, n_got = 0, frames_sent = 0, frames_got = 0, errors = 0, flags = 0;
integer seed = SEED, n, len, gap, k, shortest = 0;
always @(posedge clk) begin
    if (rvalid) begin
        if (rdata !== sent[n_got]) begin
            if (errors < 6) $display("MISMATCH byte %0d of the stream: got %h, expected %h", n_got, rdata, sent[n_got]);
            errors = errors + 1;
        end
        n_got = n_got + 1;
        if (rlast) begin
            frames_got = frames_got + 1;
            if (ruser) flags = flags + 1;
        end
    end
    if (bad_frame || bad_fcs) flags = flags + 1;
end
initial begin
    repeat (4) @(negedge clk);
    rst = 1'b0;
    for (n = 0; n < NFRAMES; n = n + 1) begin
        // one frame in four up to 1500 bytes, the rest up to 100; a few of the shortest kind
        len = MINLEN + ($unsigned($random(seed)) % ((n % 4 == 0) ? 1501 - MINLEN : 101 - MINLEN));
        gap = ($unsigned($random(seed)) % 3 == 0) ? 0 : $unsigned($random(seed)) % 40;
        // every 25th frame is of the shortest kind, and the frame after it follows at once
        if (n % 25 == 7) begin len = MINLEN; shortest = shortest + 1; end
        if (n % 25 == 8) gap = 0;
        repeat (gap) @(negedge clk);
        k = 0;
        while (k < len) begin
            tdata = $random(seed);
            tvalid = 1'b1;
            tlast = (k == len - 1);
            @(posedge clk);
            if (tready) begin
                sent[n_sent] = tdata;
                n_sent = n_sent + 1;
                k = k + 1;
            end
            @(negedge clk);
        end
        tvalid = 1'b0;
        tlast = 1'b0;
        while (k < 60) begin sent[n_sent] = 8'h00; n_sent = n_sent + 1; k = k + 1; end
        frames_sent = frames_sent + 1;
    end
    repeat (3000) @(negedge clk);
    if (frames_got != frames_sent || n_got != n_sent) errors = errors + 1;
    $display("RESULT frames sent %0d (%0d of %0d bytes, each followed at once by the next), received %0d; bytes %0d of %0d; error flags %0d; mismatches %0d",
             frames_sent, shortest, MINLEN, frames_got, n_got, n_sent, flags, errors);
    if (errors == 0 && flags == 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default="ours_his", choices=["ours_his", "his_ours"])
    ap.add_argument("--sim", default="all", choices=["iverilog", "xsim", "all"])
    ap.add_argument("--frames", type=int, default=500)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--bug", type=int, default=0)
    a = ap.parse_args()
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed))
    if a.dir == "ours_his":
        tb = tb.replace("TXINST", OURS_TX).replace("RXINST", HIS_RX).replace("MINLEN", "1")
        files = [("lfsr.v", common.ours("09-lfsr-full")), ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx", a.bug))]
    else:
        tb = tb.replace("TXINST", HIS_TX).replace("RXINST", OURS_RX).replace("MINLEN", "2")
        # the receiver's own planted bugs are in cfg_rx_enable and start_packet, which this bench
        # does not use; its --bug takes the broken MACs of the UVM problem (bug 1 and 3 are in the
        # receiver)
        files = [("lfsr.v", common.ours("09-lfsr-full")),
                 ("axis_gmii_rx.v", common.ours("05-axis-gmii-rx", a.bug, src="09-tb-uvm-mac"))]
    files += [("lfsr_ref.v", common.theirs("lfsr", ["lfsr"])),
              ("axis_gmii_tx_ref.v", common.theirs("axis_gmii_tx", ["axis_gmii_tx", "lfsr"])),
              ("axis_gmii_rx_ref.v", common.theirs("axis_gmii_rx", ["axis_gmii_rx", "lfsr"])),
              ("tb.v", tb)]
    return 0 if common.run(files, a.sim, "tx_into_rx " + a.dir) else 1


if __name__ == "__main__":
    sys.exit(main())
