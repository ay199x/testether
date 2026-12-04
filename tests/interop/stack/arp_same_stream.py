#!/usr/bin/env python3
"""Our ARP modules against verilog-ethernet's, cycle by cycle (stage 7).

    python tests/interop/stack/arp_same_stream.py --module rx      arp_eth_rx
    python tests/interop/stack/arp_same_stream.py --module tx      arp_eth_tx
    python tests/interop/stack/arp_same_stream.py --module cache   arp_cache (CACHE_ADDR_WIDTH 4)
    python tests/interop/stack/arp_same_stream.py --module arp     arp (CACHE_ADDR_WIDTH 4, short timers)

Both modules get the same stimulus and every output of ours is compared with his on every cycle.
rx: ARP packets (requests, replies, padded or not), packets cut short, packets with other
lengths, frames marked bad. tx: random packets. cache: random queries and writes over a small
set of addresses, so that entries hit, miss and collide, and clear_cache now and then. arp:
incoming requests for us and for others, replies, INARP requests, broken packets, and lookups
that hit, miss, are answered, time out or are broadcasts. His arp runs with subnet_mask 0 (every
address on the subnet) until ours has the gateway (problem 8-07), then with a real one.
--bug N uses our planted bug N instead of the solution, which must make the bench fail.
"""
import sys

import common as C

PIDS = {"rx": "02-arp-eth-rx", "tx": "03-arp-eth-tx", "cache": "04-arp-cache", "arp": "07-arp"}

CHECK = r"""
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
"""

TB_RX = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg         hv = 1'b0;
reg  [47:0] dm = 48'd0, sm = 48'd0;
reg  [15:0] ty = 16'h0806;
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         f_ready = 1'b0;
wire        o_hr, o_pr, o_fv, o_busy, o_e1, o_e2, h_hr, h_pr, h_fv, h_busy, h_e1, h_e2;
wire [47:0] o_dm, o_sm, o_sha, o_tha, h_dm, h_sm, h_sha, h_tha;
wire [15:0] o_ty, o_ht, o_pt, o_op, h_ty, h_ht, h_pt, h_op;
wire [7:0]  o_hl, o_pl, h_hl, h_pl;
wire [31:0] o_spa, o_tpa, h_spa, h_tpa;

arp_eth_rx ours (.clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(o_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(o_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_frame_valid(o_fv), .m_frame_ready(f_ready), .m_eth_dest_mac(o_dm), .m_eth_src_mac(o_sm), .m_eth_type(o_ty),
    .m_arp_htype(o_ht), .m_arp_ptype(o_pt), .m_arp_hlen(o_hl), .m_arp_plen(o_pl), .m_arp_oper(o_op),
    .m_arp_sha(o_sha), .m_arp_spa(o_spa), .m_arp_tha(o_tha), .m_arp_tpa(o_tpa),
    .busy(o_busy), .error_header_early_termination(o_e1), .error_invalid_header(o_e2));
arp_eth_rx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) his (.clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(h_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tkeep(1'b1), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(h_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_frame_valid(h_fv), .m_frame_ready(f_ready), .m_eth_dest_mac(h_dm), .m_eth_src_mac(h_sm), .m_eth_type(h_ty),
    .m_arp_htype(h_ht), .m_arp_ptype(h_pt), .m_arp_hlen(h_hl), .m_arp_plen(h_pl), .m_arp_oper(h_op),
    .m_arp_sha(h_sha), .m_arp_spa(h_spa), .m_arp_tha(h_tha), .m_arp_tpa(h_tpa),
    .busy(h_busy), .error_header_early_termination(h_e1), .error_invalid_header(h_e2));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, packets = 0, early = 0, invalid = 0;
integer len = 0, pos = 0, k, state = 0;
reg [7:0] frame [0:63];
reg       bad = 1'b0;
reg       h_took = 1'b0, p_took = 1'b0;
CHECK
always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    if (h_fv && f_ready) packets = packets + 1;
    if (h_e1) early = early + 1;
    if (h_e2) invalid = invalid + 1;
end

task new_frame;
    begin
        k = $unsigned($random(seed)) % 10;
        len = (k == 0) ? 1 + $unsigned($random(seed)) % 27 : (k < 4) ? 28 : 29 + $unsigned($random(seed)) % 30;
        for (k = 0; k < len; k = k + 1) frame[k] = $random(seed);
        frame[0] = 8'h00; frame[1] = 8'h01; frame[2] = 8'h08; frame[3] = 8'h00;
        frame[4] = ($unsigned($random(seed)) % 8 == 0) ? 8'h08 : 8'h06;
        frame[5] = ($unsigned($random(seed)) % 8 == 0) ? 8'h10 : 8'h04;
        bad = ($unsigned($random(seed)) % 8) == 0;
        dm = {$random(seed), $random(seed)};
        sm = {$random(seed), $random(seed)};
        pos = 0;
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_eth_hdr_ready", o_hr === h_hr);
        check("s_eth_payload_axis_tready", o_pr === h_pr);
        check("m_frame_valid", o_fv === h_fv);
        if (h_fv) check("the packet fields", {o_dm, o_sm, o_ty, o_ht, o_pt, o_hl, o_pl, o_op, o_sha, o_spa, o_tha, o_tpa} ===
                                             {h_dm, h_sm, h_ty, h_ht, h_pt, h_hl, h_pl, h_op, h_sha, h_spa, h_tha, h_tpa});
        check("busy", o_busy === h_busy);
        check("error flags", {o_e1, o_e2} === {h_e1, h_e2});
        // a header, then its payload; the next header once the payload is in
        if (state == 0 && frames < FRAMES) begin
            new_frame;
            hv = 1'b1;
            state = 1;
        end else if (state == 1 && h_took) begin
            hv = 1'b0;
            state = 2;
        end
        if (state == 2) begin
            if (pv && p_took) begin
                pos = pos + 1;
                if (pos == len) begin
                    frames = frames + 1;
                    state = 0;
                end
            end
            if (state == 2 && !(pv && !p_took)) begin
                if ($unsigned($random(seed)) % 5 != 0) begin
                    pv = 1'b1;
                    pd = frame[pos];
                    pl = (pos == len - 1);
                    pu = bad && (pos == len - 1);
                end else begin
                    pv = 1'b0;
                end
            end
        end else begin
            pv = 1'b0;
        end
        f_ready = ($unsigned($random(seed)) % 3) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (100) @(posedge clk);
    $display("RESULT frames %0d: packets out %0d, cut short %0d, wrong lengths %0d, cycles %0d, mismatches %0d",
             frames, packets, early, invalid, cycles, mism);
    if (mism == 0 && packets > 0) $display("TEST PASSED");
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
reg         fv = 1'b0;
reg  [47:0] dm = 0, sm = 0, sha = 0, tha = 0;
reg  [15:0] ty = 0, ht = 0, pt = 0, op = 0;
reg  [31:0] spa = 0, tpa = 0;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
wire        o_fr, o_hv, o_pv, o_pl, o_pu, o_busy, h_fr, h_hv, h_pv, h_pl, h_pu, h_busy, h_keep;
wire [47:0] o_dm, o_sm, h_dm, h_sm;
wire [15:0] o_ty, h_ty;
wire [7:0]  o_pd, h_pd;

arp_eth_tx ours (.clk(clk), .rst(rst),
    .s_frame_valid(fv), .s_frame_ready(o_fr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_arp_htype(ht), .s_arp_ptype(pt), .s_arp_oper(op), .s_arp_sha(sha), .s_arp_spa(spa), .s_arp_tha(tha), .s_arp_tpa(tpa),
    .m_eth_hdr_valid(o_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(o_dm), .m_eth_src_mac(o_sm), .m_eth_type(o_ty),
    .m_eth_payload_axis_tdata(o_pd), .m_eth_payload_axis_tvalid(o_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(o_pl), .m_eth_payload_axis_tuser(o_pu), .busy(o_busy));
arp_eth_tx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) his (.clk(clk), .rst(rst),
    .s_frame_valid(fv), .s_frame_ready(h_fr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(ty),
    .s_arp_htype(ht), .s_arp_ptype(pt), .s_arp_oper(op), .s_arp_sha(sha), .s_arp_spa(spa), .s_arp_tha(tha), .s_arp_tpa(tpa),
    .m_eth_hdr_valid(h_hv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(h_dm), .m_eth_src_mac(h_sm), .m_eth_type(h_ty),
    .m_eth_payload_axis_tdata(h_pd), .m_eth_payload_axis_tkeep(h_keep), .m_eth_payload_axis_tvalid(h_pv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(h_pl), .m_eth_payload_axis_tuser(h_pu), .busy(h_busy));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, frames_out = 0, bytes_out = 0;
reg     took = 1'b0;
CHECK
always @(posedge clk) begin
    took <= fv && o_fr;
    if (h_pv && pay_ready) begin
        bytes_out = bytes_out + 1;
        if (h_pl) frames_out = frames_out + 1;
    end
end

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_frame_ready", o_fr === h_fr);
        check("m_eth_hdr_valid", o_hv === h_hv);
        if (h_hv) check("header fields", {o_dm, o_sm, o_ty} === {h_dm, h_sm, h_ty});
        check("payload tvalid", o_pv === h_pv);
        if (h_pv) check("payload tdata/tlast/tuser", {o_pd, o_pl, o_pu} === {h_pd, h_pl, h_pu});
        check("busy", o_busy === h_busy);
        if (fv && took) begin
            fv = 1'b0;
            frames = frames + 1;
        end
        if (!fv && frames < FRAMES && ($unsigned($random(seed)) % 3 != 0)) begin
            fv = 1'b1;
            dm = {$random(seed), $random(seed)}; sm = {$random(seed), $random(seed)}; ty = $random(seed);
            ht = $random(seed); pt = $random(seed); op = $random(seed);
            sha = {$random(seed), $random(seed)}; spa = $random(seed);
            tha = {$random(seed), $random(seed)}; tpa = $random(seed);
        end
        hdr_ready = ($unsigned($random(seed)) % 3) != 0;
        pay_ready = ($unsigned($random(seed)) % 3) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (200) @(posedge clk);
    $display("RESULT packets %0d, frames out %0d, bytes out %0d, cycles %0d, mismatches %0d",
             frames, frames_out, bytes_out, cycles, mism);
    if (mism == 0 && frames_out == FRAMES) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_CACHE = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg         qv = 1'b0, qr = 1'b1, wv = 1'b0, clr = 1'b0;
reg  [31:0] qip = 32'd0, wip = 32'd0;
reg  [47:0] wmac = 48'd0;
wire        o_qrdy, o_rv, o_re, o_wrdy, h_qrdy, h_rv, h_re, h_wrdy;
wire [47:0] o_mac, h_mac;

arp_cache #(.CACHE_ADDR_WIDTH(4)) ours (.clk(clk), .rst(rst),
    .query_request_valid(qv), .query_request_ready(o_qrdy), .query_request_ip(qip),
    .query_response_valid(o_rv), .query_response_ready(qr), .query_response_error(o_re), .query_response_mac(o_mac),
    .write_request_valid(wv), .write_request_ready(o_wrdy), .write_request_ip(wip), .write_request_mac(wmac),
    .clear_cache(clr));
arp_cache_ref #(.CACHE_ADDR_WIDTH(4)) his (.clk(clk), .rst(rst),
    .query_request_valid(qv), .query_request_ready(h_qrdy), .query_request_ip(qip),
    .query_response_valid(h_rv), .query_response_ready(qr), .query_response_error(h_re), .query_response_mac(h_mac),
    .write_request_valid(wv), .write_request_ready(h_wrdy), .write_request_ip(wip), .write_request_mac(wmac),
    .clear_cache(clr));

integer seed = SEED;
integer mism = 0, cycles = 0, queries = 0, writes = 0, hits = 0, misses = 0, clears = 0;
reg     q_took = 1'b0, w_took = 1'b0;
CHECK
function [31:0] addr;      // one of 40 addresses: enough to collide in 16 entries
    input integer n;
    begin
        addr = 32'hC0A80100 + (n % 40) * 7;
    end
endfunction

always @(posedge clk) begin
    q_took <= qv && o_qrdy;
    w_took <= wv && o_wrdy;
    if (h_rv && qr) begin
        if (h_re) misses = misses + 1;
        else hits = hits + 1;
    end
end

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("query_request_ready", o_qrdy === h_qrdy);
        check("query_response_valid", o_rv === h_rv);
        if (h_rv) check("the response", {o_re, o_mac} === {h_re, h_mac});
        check("write_request_ready", o_wrdy === h_wrdy);
        if (qv && q_took) begin qv = 1'b0; queries = queries + 1; end
        if (wv && w_took) begin wv = 1'b0; writes = writes + 1; end
        if (!qv && queries < FRAMES && ($unsigned($random(seed)) % 3 == 0)) begin
            qv = 1'b1;
            qip = addr($unsigned($random(seed)));
        end
        if (!wv && ($unsigned($random(seed)) % 5 == 0)) begin
            wv = 1'b1;
            wip = addr($unsigned($random(seed)));
            wmac = {16'h0200, wip};
        end
        clr = ($unsigned($random(seed)) % 2000) == 0;
        if (clr) clears = clears + 1;
        qr = ($unsigned($random(seed)) % 4) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (queries < FRAMES) @(posedge clk);
    repeat (100) @(posedge clk);
    $display("RESULT queries %0d (%0d hits, %0d misses), writes %0d, clears %0d, cycles %0d, mismatches %0d",
             queries, hits, misses, writes, clears, cycles, mism);
    if (mism == 0 && hits > 0 && misses > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_ARP = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
localparam [47:0] LOCAL_MAC = 48'h020000000000;
localparam [31:0] LOCAL_IP  = 32'hC0A80180;
reg         hv = 1'b0;
reg  [47:0] dm = 48'd0, sm = 48'd0;
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
reg         rq_v = 1'b0, rs_ready = 1'b1, clr = 1'b0;
reg  [31:0] rq_ip = 32'd0;
wire        o_hr, o_pr, o_mhv, o_mpv, o_mpl, o_mpu, o_rq_r, o_rs_v, o_rs_e;
wire        h_hr, h_pr, h_mhv, h_mpv, h_mpl, h_mpu, h_rq_r, h_rs_v, h_rs_e, h_keep;
wire [47:0] o_mdm, o_msm, o_rs_mac, h_mdm, h_msm, h_rs_mac;
wire [15:0] o_mty, h_mty;
wire [7:0]  o_mpd, h_mpd;

arp #(.CACHE_ADDR_WIDTH(4), .REQUEST_RETRY_COUNT(3), .REQUEST_RETRY_INTERVAL(300), .REQUEST_TIMEOUT(900)) ours (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(o_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0806),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(o_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_eth_hdr_valid(o_mhv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(o_mdm), .m_eth_src_mac(o_msm), .m_eth_type(o_mty),
    .m_eth_payload_axis_tdata(o_mpd), .m_eth_payload_axis_tvalid(o_mpv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(o_mpl), .m_eth_payload_axis_tuser(o_mpu),
    .arp_request_valid(rq_v), .arp_request_ready(o_rq_r), .arp_request_ip(rq_ip),
    .arp_response_valid(o_rs_v), .arp_response_ready(rs_ready), .arp_response_error(o_rs_e), .arp_response_mac(o_rs_mac),
    .local_mac(LOCAL_MAC), .local_ip(LOCAL_IP),OUR_ROUTING
    .clear_cache(clr));
arp_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0), .CACHE_ADDR_WIDTH(4), .REQUEST_RETRY_COUNT(3), .REQUEST_RETRY_INTERVAL(300), .REQUEST_TIMEOUT(900)) his (
    .clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(h_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0806),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tkeep(1'b1), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(h_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_eth_hdr_valid(h_mhv), .m_eth_hdr_ready(hdr_ready), .m_eth_dest_mac(h_mdm), .m_eth_src_mac(h_msm), .m_eth_type(h_mty),
    .m_eth_payload_axis_tdata(h_mpd), .m_eth_payload_axis_tkeep(h_keep), .m_eth_payload_axis_tvalid(h_mpv), .m_eth_payload_axis_tready(pay_ready),
    .m_eth_payload_axis_tlast(h_mpl), .m_eth_payload_axis_tuser(h_mpu),
    .arp_request_valid(rq_v), .arp_request_ready(h_rq_r), .arp_request_ip(rq_ip),
    .arp_response_valid(h_rs_v), .arp_response_ready(rs_ready), .arp_response_error(h_rs_e), .arp_response_mac(h_rs_mac),
    .local_mac(LOCAL_MAC), .local_ip(LOCAL_IP), .gateway_ip(GATEWAY), .subnet_mask(SUBNET),
    .clear_cache(clr));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, replies_out = 0, lookups = 0, answered = 0, failed = 0;
integer len = 0, pos = 0, k, state = 0;
reg [7:0]  frame [0:63];
reg [15:0] oper;
reg [31:0] spa, tpa;
reg [47:0] sha, tha;
reg        bad = 1'b0;
reg        h_took = 1'b0, p_took = 1'b0, rq_took = 1'b0;
CHECK
function [31:0] host;      // a few hosts, some on the subnet and some elsewhere
    input integer n;
    begin
        case (n % 8)
            0: host = 32'hC0A80164;
            1: host = 32'hC0A80101;
            2: host = 32'hC0A80122;
            3: host = 32'hC0A80133;
            4: host = 32'h08080808;
            5: host = 32'hC0A801FF;
            6: host = 32'hFFFFFFFF;
            default: host = 32'hC0A80144;
        endcase
    end
endfunction

always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    rq_took <= rq_v && o_rq_r;
    if (h_mpv && pay_ready && h_mpl) replies_out = replies_out + 1;
    if (h_rs_v && rs_ready) begin
        if (h_rs_e) failed = failed + 1;
        else answered = answered + 1;
    end
end

task new_frame;    // an ARP packet: a request for us, for someone else, a reply, INARP, or broken
    begin
        k = $unsigned($random(seed)) % 10;
        sha = {16'h0200, host($unsigned($random(seed)))};
        spa = host($unsigned($random(seed)));
        tha = (k == 7) ? LOCAL_MAC : 48'h000000000000;
        tpa = (k < 3) ? LOCAL_IP : host($unsigned($random(seed)));
        oper = (k < 5) ? 16'h0001 : (k < 7) ? 16'h0002 : (k == 7) ? 16'h0008 : $random(seed);
        frame[0] = 8'h00; frame[1] = (k == 9) ? 8'h06 : 8'h01; frame[2] = 8'h08; frame[3] = 8'h00;
        frame[4] = 8'h06; frame[5] = 8'h04; frame[6] = oper[15:8]; frame[7] = oper[7:0];
        for (k = 0; k < 6; k = k + 1) frame[8 + k] = sha[47 - 8 * k -: 8];
        for (k = 0; k < 4; k = k + 1) frame[14 + k] = spa[31 - 8 * k -: 8];
        for (k = 0; k < 6; k = k + 1) frame[18 + k] = tha[47 - 8 * k -: 8];
        for (k = 0; k < 4; k = k + 1) frame[24 + k] = tpa[31 - 8 * k -: 8];
        len = ($unsigned($random(seed)) % 2) ? 28 : 46;
        for (k = 28; k < len; k = k + 1) frame[k] = 8'h00;
        bad = ($unsigned($random(seed)) % 16) == 0;
        dm = ($unsigned($random(seed)) % 2) ? 48'hffffffffffff : LOCAL_MAC;
        sm = sha;
        pos = 0;
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_eth_hdr_ready", o_hr === h_hr);
        check("s_eth_payload_axis_tready", o_pr === h_pr);
        check("m_eth_hdr_valid", o_mhv === h_mhv);
        if (h_mhv) check("outgoing header", {o_mdm, o_msm, o_mty} === {h_mdm, h_msm, h_mty});
        check("outgoing payload tvalid", o_mpv === h_mpv);
        if (h_mpv) check("outgoing payload", {o_mpd, o_mpl, o_mpu} === {h_mpd, h_mpl, h_mpu});
        check("arp_request_ready", o_rq_r === h_rq_r);
        check("arp_response_valid", o_rs_v === h_rs_v);
        if (h_rs_v) check("arp response", {o_rs_e, o_rs_mac} === {h_rs_e, h_rs_mac});
        // incoming frames, one after another with gaps
        if (state == 0 && frames < FRAMES && ($unsigned($random(seed)) % 20 == 0)) begin
            new_frame;
            hv = 1'b1;
            state = 1;
        end else if (state == 1 && h_took) begin
            hv = 1'b0;
            state = 2;
        end
        if (state == 2) begin
            if (pv && p_took) begin
                pos = pos + 1;
                if (pos == len) begin
                    frames = frames + 1;
                    state = 0;
                end
            end
            if (state == 2 && !(pv && !p_took)) begin
                pv = 1'b1;
                pd = frame[pos];
                pl = (pos == len - 1);
                pu = bad && (pos == len - 1);
            end
        end
        if (state != 2) pv = 1'b0;
        // lookups
        if (rq_v && rq_took) begin
            rq_v = 1'b0;
            lookups = lookups + 1;
        end
        if (!rq_v && ($unsigned($random(seed)) % 40 == 0)) begin
            rq_v = 1'b1;
            rq_ip = host($unsigned($random(seed)));
        end
        rs_ready = ($unsigned($random(seed)) % 4) != 0;
        hdr_ready = ($unsigned($random(seed)) % 3) != 0;
        pay_ready = ($unsigned($random(seed)) % 3) != 0;
        clr = ($unsigned($random(seed)) % 20000) == 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (3000) @(posedge clk);
    $display("RESULT incoming frames %0d, frames sent %0d, lookups %0d (%0d answered, %0d failed), cycles %0d, mismatches %0d",
             frames, replies_out, lookups, answered, failed, cycles, mism);
    if (mism == 0 && replies_out > 0 && answered > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = C.args(__doc__, frames=1000, extra=(("--module", "rx", "rx, tx, cache or arp"),
                                             ("--gateway", 0, "1: our arp has gateway_ip and subnet_mask (problem 8-07)")))
    if a.module not in PIDS:
        sys.exit("--module is rx, tx, cache or arp")
    pid = PIDS[a.module]
    lfsr = ("lfsr.v", C.problem("09-lfsr-full").part("solution design"))
    lfsr_ref = ("lfsr_ref.v", C.theirs("lfsr", ["lfsr"]))
    if a.module == "rx":
        tb = TB_RX
        files = [("arp_eth_rx.v", C.ours(pid, a, a.bug)),
                 ("arp_eth_rx_ref.v", C.theirs("arp_eth_rx", ["arp_eth_rx"]))]
    elif a.module == "tx":
        tb = TB_TX
        files = [("arp_eth_tx.v", C.ours(pid, a, a.bug)),
                 ("arp_eth_tx_ref.v", C.theirs("arp_eth_tx", ["arp_eth_tx"]))]
    elif a.module == "cache":
        tb = TB_CACHE
        files = [lfsr, ("arp_cache.v", C.ours(pid, a, a.bug)), lfsr_ref,
                 ("arp_cache_ref.v", C.theirs("arp_cache", ["arp_cache", "lfsr"]))]
    else:
        tb = TB_ARP
        if a.gateway:
            pid = "07-gateway"
            tb = tb.replace("OUR_ROUTING", " .gateway_ip(GATEWAY), .subnet_mask(SUBNET),")
            tb = tb.replace("GATEWAY", "32'hC0A80101").replace("SUBNET", "32'hFFFFFF00")
        else:
            tb = tb.replace("OUR_ROUTING", "")
            tb = tb.replace("GATEWAY", "32'h00000000").replace("SUBNET", "32'h00000000")
        files = [lfsr,
                 ("arp_eth_rx.v", C.problem("02-arp-eth-rx").part("solution design")),
                 ("arp_eth_tx.v", C.problem("03-arp-eth-tx").part("solution design")),
                 ("arp_cache.v", C.problem("04-arp-cache").part("solution design")),
                 ("arp.v", C.ours(pid, a, a.bug)),
                 lfsr_ref,
                 ("arp_eth_rx_ref.v", C.theirs("arp_eth_rx", ["arp_eth_rx"])),
                 ("arp_eth_tx_ref.v", C.theirs("arp_eth_tx", ["arp_eth_tx"])),
                 ("arp_cache_ref.v", C.theirs("arp_cache", ["arp_cache", "lfsr"])),
                 ("arp_ref.v", C.theirs("arp", ["arp", "arp_eth_rx", "arp_eth_tx", "arp_cache"]))]
    tb = tb.replace("CHECK", C_CHECK).replace("SEED", str(a.seed)).replace("FRAMES", str(a.frames))
    ok = C.run(files + [("tb.v", tb)], a.sim, "arp_same_stream " + a.module, time_limit_ns=2_000_000_000)
    return 0 if ok else 1


C_CHECK = CHECK

if __name__ == "__main__":
    sys.exit(main())
