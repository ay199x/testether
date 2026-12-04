#!/usr/bin/env python3
"""Our Ethernet frame layer against verilog-ethernet's, cycle by cycle (stage 6).

    python tests/interop/stack/eth_same_stream.py --module rx     eth_axis_rx
    python tests/interop/stack/eth_same_stream.py --module tx     eth_axis_tx
    python tests/interop/stack/eth_same_stream.py --module arb    eth_arb_mux with two inputs

Both modules get the same stimulus: random frames (1 to 100 bytes, short ones on purpose, one in
eight marked bad with tuser), random gaps, and random ready signals on every output. Every output
of ours is compared with his on every cycle (his at DATA_WIDTH 8 without tkeep). --bug N uses
our planted bug N instead of the solution, which must make the bench fail.
"""
import sys

import common as C

PIDS = {"rx": "01-eth-axis-rx", "tx": "02-eth-axis-tx", "arb": "04-eth-arb-mux"}

TB_RX = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [7:0]  s_tdata = 8'd0;
reg         s_tvalid = 1'b0, s_tlast = 1'b0, s_tuser = 1'b0;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
wire        o_tready, o_hv, o_pv, o_pl, o_pu, o_busy, o_err;
wire [47:0] o_dm, o_sm;
wire [15:0] o_ty;
wire [7:0]  o_pd;
wire        h_tready, h_hv, h_pv, h_pl, h_pu, h_busy, h_err;
wire [47:0] h_dm, h_sm;
wire [15:0] h_ty;
wire [7:0]  h_pd;
wire        h_keep;

eth_axis_rx ours (
    .clk(clk), .rst(rst),
    .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid), .s_axis_tready(o_tready), .s_axis_tlast(s_tlast), .s_axis_tuser(s_tuser),
    .m_eth_hdr_valid(o_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(o_dm), .m_eth_src_mac(o_sm), .m_eth_type(o_ty),
    .m_eth_payload_axis_tdata(o_pd), .m_eth_payload_axis_tvalid(o_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(o_pl), .m_eth_payload_axis_tuser(o_pu),
    .busy(o_busy), .error_header_early_termination(o_err)
);
eth_axis_rx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) his (
    .clk(clk), .rst(rst),
    .s_axis_tdata(s_tdata), .s_axis_tkeep(1'b1), .s_axis_tvalid(s_tvalid), .s_axis_tready(h_tready), .s_axis_tlast(s_tlast), .s_axis_tuser(s_tuser),
    .m_eth_hdr_valid(h_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(h_dm), .m_eth_src_mac(h_sm), .m_eth_type(h_ty),
    .m_eth_payload_axis_tdata(h_pd), .m_eth_payload_axis_tkeep(h_keep), .m_eth_payload_axis_tvalid(h_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(h_pl), .m_eth_payload_axis_tuser(h_pu),
    .busy(h_busy), .error_header_early_termination(h_err)
);

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, headers = 0, bytes_out = 0, early = 0, bad = 0;
integer len = 0, pos = 0, gap = 0, k;
reg [7:0] frame [0:127];
reg       frame_bad = 1'b0;
reg       took = 1'b0;
reg       sending = 1'b0;

always @(posedge clk) begin
    took <= s_tvalid && o_tready;
    if (h_hv && hdr_ready) headers = headers + 1;
    if (h_pv && pay_ready) bytes_out = bytes_out + 1;
    if (h_err) early = early + 1;
end

task new_frame;
    begin
        k = $unsigned($random(seed)) % 10;
        if (k == 0)      len = 1 + $unsigned($random(seed)) % 13;   // ends inside the header
        else if (k == 1) len = 14 + $unsigned($random(seed)) % 2;   // the header and at most one byte
        else             len = 15 + $unsigned($random(seed)) % 86;
        for (k = 0; k < len; k = k + 1) frame[k] = $random(seed);
        frame_bad = ($unsigned($random(seed)) % 8) == 0;
        pos = 0;
    end
endtask

task check;
    input [255:0] what;
    input ok;
    begin
        if (!ok) begin
            mism = mism + 1;
            if (mism <= 6) $display("MISMATCH t=%0d ns: %0s differs (ours vs his)", $time, what);
        end
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_axis_tready", o_tready === h_tready);
        check("m_eth_hdr_valid", o_hv === h_hv);
        if (h_hv) check("header fields", {o_dm, o_sm, o_ty} === {h_dm, h_sm, h_ty});
        check("payload tvalid", o_pv === h_pv);
        if (h_pv) check("payload tdata/tlast/tuser", {o_pd, o_pl, o_pu} === {h_pd, h_pl, h_pu});
        check("busy", o_busy === h_busy);
        check("error_header_early_termination", o_err === h_err);
        // the source: a byte stays until it is taken; then the next, a gap, or a new frame
        if (s_tvalid && took) begin
            pos = pos + 1;
            if (pos == len) begin
                frames = frames + 1;
                if (frame_bad) bad = bad + 1;
                sending = 1'b0;
                gap = ($unsigned($random(seed)) % 3 == 0) ? $unsigned($random(seed)) % 5 : 0;
            end
        end
        if (!(s_tvalid && !took)) begin
            if (!sending && gap == 0 && frames < FRAMES) begin
                new_frame;
                sending = 1'b1;
            end
            if (gap > 0) gap = gap - 1;
            if (sending && ($unsigned($random(seed)) % 5 != 0)) begin
                s_tvalid = 1'b1;
                s_tdata = frame[pos];
                s_tlast = (pos == len - 1);
                s_tuser = (pos == len - 1) && frame_bad;
            end else begin
                s_tvalid = 1'b0;
            end
        end
        hdr_ready = ($unsigned($random(seed)) % 4) != 0;
        pay_ready = ($unsigned($random(seed)) % 4) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    wait (frames == FRAMES);
    repeat (200) @(posedge clk);
    $display("RESULT frames %0d (%0d marked bad), headers out %0d, payload bytes out %0d, early ends %0d, cycles %0d, mismatches %0d",
             frames, bad, headers, bytes_out, early, cycles, mism);
    if (mism == 0 && frames == FRAMES && headers > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_TX = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg         hdr_valid = 1'b0;
reg  [47:0] dm = 48'd0, sm = 48'd0;
reg  [15:0] ty = 16'd0;
reg  [7:0]  p_tdata = 8'd0;
reg         p_tvalid = 1'b0, p_tlast = 1'b0, p_tuser = 1'b0;
reg         m_ready = 1'b0;
wire        o_hready, o_pready, o_tv, o_tl, o_tu, o_busy;
wire [7:0]  o_td;
wire        h_hready, h_pready, h_tv, h_tl, h_tu, h_busy, h_keep;
wire [7:0]  h_td;

eth_axis_tx ours (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hdr_valid), .s_eth_hdr_ready(o_hready), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(p_tdata), .s_eth_payload_axis_tvalid(p_tvalid), .s_eth_payload_axis_tready(o_pready),
    .s_eth_payload_axis_tlast(p_tlast), .s_eth_payload_axis_tuser(p_tuser),
    .m_axis_tdata(o_td), .m_axis_tvalid(o_tv), .m_axis_tready(m_ready), .m_axis_tlast(o_tl), .m_axis_tuser(o_tu),
    .busy(o_busy)
);
eth_axis_tx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) his (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hdr_valid), .s_eth_hdr_ready(h_hready), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(p_tdata), .s_eth_payload_axis_tkeep(1'b1), .s_eth_payload_axis_tvalid(p_tvalid), .s_eth_payload_axis_tready(h_pready),
    .s_eth_payload_axis_tlast(p_tlast), .s_eth_payload_axis_tuser(p_tuser),
    .m_axis_tdata(h_td), .m_axis_tkeep(h_keep), .m_axis_tvalid(h_tv), .m_axis_tready(m_ready), .m_axis_tlast(h_tl), .m_axis_tuser(h_tu),
    .busy(h_busy)
);

integer seed = SEED;
integer mism = 0, cycles = 0, headers = 0, frames = 0, bytes_out = 0, frames_out = 0, bad = 0;
integer len = 0, pos = 0, k;
reg [7:0] frame [0:127];
reg       frame_bad = 1'b0;
reg       h_took = 1'b0, p_took = 1'b0;
reg       sending = 1'b0;

always @(posedge clk) begin
    h_took <= hdr_valid && o_hready;
    p_took <= p_tvalid && o_pready;
    if (h_tv && m_ready) begin
        bytes_out = bytes_out + 1;
        if (h_tl) frames_out = frames_out + 1;
    end
end

task check;
    input [255:0] what;
    input ok;
    begin
        if (!ok) begin
            mism = mism + 1;
            if (mism <= 6) $display("MISMATCH t=%0d ns: %0s differs (ours vs his)", $time, what);
        end
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_eth_hdr_ready", o_hready === h_hready);
        check("s_eth_payload_axis_tready", o_pready === h_pready);
        check("m_axis_tvalid", o_tv === h_tv);
        if (h_tv) check("m_axis_tdata/tlast/tuser", {o_td, o_tl, o_tu} === {h_td, h_tl, h_tu});
        check("busy", o_busy === h_busy);
        // the header source: one header per frame, held until it is taken
        if (hdr_valid && h_took) begin
            hdr_valid = 1'b0;
            headers = headers + 1;
        end
        if (!hdr_valid && headers < FRAMES && headers <= frames && ($unsigned($random(seed)) % 3 != 0)) begin
            hdr_valid = 1'b1;
            dm = {$random(seed), $random(seed)};
            sm = {$random(seed), $random(seed)};
            ty = $random(seed);
        end
        // the payload source: frame after frame, a byte held until it is taken
        if (p_tvalid && p_took) begin
            pos = pos + 1;
            if (pos == len) begin
                frames = frames + 1;
                if (frame_bad) bad = bad + 1;
                sending = 1'b0;
            end
        end
        if (!(p_tvalid && !p_took)) begin
            if (!sending && frames < FRAMES) begin
                k = $unsigned($random(seed)) % 8;
                len = (k == 0) ? 1 : (k == 1) ? 2 : 3 + $unsigned($random(seed)) % 98;
                for (k = 0; k < len; k = k + 1) frame[k] = $random(seed);
                frame_bad = ($unsigned($random(seed)) % 8) == 0;
                pos = 0;
                sending = 1'b1;
            end
            if (sending && ($unsigned($random(seed)) % 5 != 0)) begin
                p_tvalid = 1'b1;
                p_tdata = frame[pos];
                p_tlast = (pos == len - 1);
                p_tuser = (pos == len - 1) && frame_bad;
            end else begin
                p_tvalid = 1'b0;
            end
        end
        m_ready = ($unsigned($random(seed)) % 4) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    wait (frames == FRAMES);
    repeat (200) @(posedge clk);
    $display("RESULT frames %0d (%0d marked bad), headers taken %0d, frames out %0d, bytes out %0d, cycles %0d, mismatches %0d",
             frames, bad, headers, frames_out, bytes_out, cycles, mism);
    if (mism == 0 && frames == FRAMES && frames_out == FRAMES) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_ARB = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [1:0]  hv = 2'b00;
reg  [95:0] dm = 96'd0, sm = 96'd0;
reg  [31:0] ty = 32'd0;
reg  [15:0] pd = 16'd0;
reg  [1:0]  pv = 2'b00, pl = 2'b00, pu = 2'b00;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
wire [1:0]  o_hr, o_pr, h_hr, h_pr;
wire        o_hv, o_pv, o_pl, o_pu, h_hv, h_pv, h_pl, h_pu, h_keep;
wire [47:0] o_dm, o_sm, h_dm, h_sm;
wire [15:0] o_ty, h_ty;
wire [7:0]  o_pd, h_pd;
wire [7:0]  h_id, h_dest;

eth_arb_mux #(.S_COUNT(2)) ours (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(o_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(o_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_eth_hdr_valid(o_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(o_dm), .m_eth_src_mac(o_sm), .m_eth_type(o_ty),
    .m_eth_payload_axis_tdata(o_pd), .m_eth_payload_axis_tvalid(o_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(o_pl), .m_eth_payload_axis_tuser(o_pu)
);
eth_arb_mux_ref #(.S_COUNT(2), .DATA_WIDTH(8), .KEEP_ENABLE(0), .USER_ENABLE(1), .USER_WIDTH(1)) his (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(h_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tkeep(2'b11), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(h_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tid(16'd0), .s_eth_payload_axis_tdest(16'd0), .s_eth_payload_axis_tuser(pu),
    .m_eth_hdr_valid(h_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(h_dm), .m_eth_src_mac(h_sm), .m_eth_type(h_ty),
    .m_eth_payload_axis_tdata(h_pd), .m_eth_payload_axis_tkeep(h_keep), .m_eth_payload_axis_tvalid(h_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(h_pl), .m_eth_payload_axis_tid(h_id), .m_eth_payload_axis_tdest(h_dest), .m_eth_payload_axis_tuser(h_pu)
);

integer seed = SEED;
integer mism = 0, cycles = 0, frames_out = 0, headers_out = 0, bytes_out = 0, i, k;
integer headers [0:1];
integer frames [0:1];
integer len [0:1];
integer pos [0:1];
reg [1:0] h_took = 2'b00, p_took = 2'b00, sending = 2'b00, fbad = 2'b00;

always @(posedge clk) begin
    h_took <= hv & o_hr;
    p_took <= pv & o_pr;
    if (h_hv && hdr_ready) headers_out = headers_out + 1;
    if (h_pv && pay_ready) begin
        bytes_out = bytes_out + 1;
        if (h_pl) frames_out = frames_out + 1;
    end
end

task check;
    input [255:0] what;
    input ok;
    begin
        if (!ok) begin
            mism = mism + 1;
            if (mism <= 6) $display("MISMATCH t=%0d ns: %0s differs (ours vs his)", $time, what);
        end
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_eth_hdr_ready", o_hr === h_hr);
        check("s_eth_payload_axis_tready", o_pr === h_pr);
        check("m_eth_hdr_valid", o_hv === h_hv);
        if (h_hv) check("header fields", {o_dm, o_sm, o_ty} === {h_dm, h_sm, h_ty});
        check("payload tvalid", o_pv === h_pv);
        if (h_pv) check("payload tdata/tlast/tuser", {o_pd, o_pl, o_pu} === {h_pd, h_pl, h_pu});
        for (i = 0; i < 2; i = i + 1) begin
            // header source i: one header per frame, held until taken
            if (hv[i] && h_took[i]) begin
                hv[i] = 1'b0;
                headers[i] = headers[i] + 1;
            end
            if (!hv[i] && headers[i] < FRAMES && headers[i] == frames[i] && ($unsigned($random(seed)) % 4 == 0)) begin
                hv[i] = 1'b1;
                dm[i*48 +: 48] = {$random(seed), $random(seed)};
                sm[i*48 +: 48] = {$random(seed), $random(seed)};
                ty[i*16 +: 16] = $random(seed);
            end
            // payload source i
            if (pv[i] && p_took[i]) begin
                pos[i] = pos[i] + 1;
                if (pos[i] == len[i]) begin
                    frames[i] = frames[i] + 1;
                    sending[i] = 1'b0;
                end
            end
            if (!(pv[i] && !p_took[i])) begin
                if (!sending[i] && frames[i] < headers[i]) begin   // a frame's payload follows its header
                    k = $unsigned($random(seed)) % 6;
                    len[i] = (k == 0) ? 1 : 2 + $unsigned($random(seed)) % 60;
                    fbad[i] = ($unsigned($random(seed)) % 8) == 0;
                    pos[i] = 0;
                    sending[i] = 1'b1;
                end
                if (sending[i] && ($unsigned($random(seed)) % 5 != 0)) begin
                    pv[i] = 1'b1;
                    pd[i*8 +: 8] = $random(seed);
                    pl[i] = (pos[i] == len[i] - 1);
                    pu[i] = (pos[i] == len[i] - 1) && fbad[i];
                end else begin
                    pv[i] = 1'b0;
                end
            end
        end
        hdr_ready = ($unsigned($random(seed)) % 4) != 0;
        pay_ready = ($unsigned($random(seed)) % 4) != 0;
    end
end

initial begin
    headers[0] = 0; headers[1] = 0; frames[0] = 0; frames[1] = 0;
    len[0] = 0; len[1] = 0; pos[0] = 0; pos[1] = 0;
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (!(frames[0] == FRAMES && frames[1] == FRAMES)) @(posedge clk);
    repeat (200) @(posedge clk);
    $display("RESULT frames in %0d and %0d, headers out %0d, frames out %0d, bytes out %0d, cycles %0d, mismatches %0d",
             frames[0], frames[1], headers_out, frames_out, bytes_out, cycles, mism);
    if (mism == 0 && frames_out == 2 * FRAMES && headers_out == 2 * FRAMES) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = C.args(__doc__, frames=2000, extra=(("--module", "rx", "rx, tx or arb"),))
    if a.module not in PIDS:
        sys.exit("--module is rx, tx or arb")
    pid = PIDS[a.module]
    if a.module == "rx":
        tb = TB_RX
        files = [("eth_axis_rx.v", C.ours(pid, a, a.bug)),
                 ("eth_axis_rx_ref.v", C.theirs("eth_axis_rx", ["eth_axis_rx"]))]
    elif a.module == "tx":
        tb = TB_TX
        files = [("eth_axis_tx.v", C.ours(pid, a, a.bug)),
                 ("eth_axis_tx_ref.v", C.theirs("eth_axis_tx", ["eth_axis_tx"]))]
    else:
        tb = TB_ARB
        files = [("priority_encoder.v", C.problem("10-priority-encoder").part("solution design")),
                 ("arbiter.v", C.problem("12-arbiter-block").part("solution design")),
                 ("eth_arb_mux.v", C.ours(pid, a, a.bug)),
                 ("priority_encoder_ref.v", C.theirs("priority_encoder", ["priority_encoder"], C.REF_AXIS)),
                 ("arbiter_ref.v", C.theirs("arbiter", ["arbiter", "priority_encoder"], C.REF_AXIS)),
                 ("eth_arb_mux_ref.v", C.theirs("eth_arb_mux", ["eth_arb_mux", "arbiter"]))]
    tb = tb.replace("SEED", str(a.seed)).replace("FRAMES", str(a.frames))
    ok = C.run(files + [("tb.v", tb)], a.sim, "eth_same_stream " + a.module, time_limit_ns=500_000_000)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
