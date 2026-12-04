#!/usr/bin/env python3
"""Our IPv4 modules against verilog-ethernet's, cycle by cycle (stage 8).

    python tests/interop/stack/ip_same_stream.py --module rx     ip_eth_rx
    python tests/interop/stack/ip_same_stream.py --module tx     ip_eth_tx
    python tests/interop/stack/ip_same_stream.py --module ip     ip (its send side, with the testbench as the ARP block)
    python tests/interop/stack/ip_same_stream.py --module complete   ip_complete (ARP and IPv4 frames in, packets out)

rx: IPv4 packets behind an Ethernet header, with correct header checksums (computed in the
testbench), and broken ones: a wrong checksum, a version other than 4 or a header with options,
a frame cut short in the header or in the payload, Ethernet padding after a short packet, frames
marked bad. tx: random headers, payloads that match their length, fall short or run over.
Every output of ours is compared with his on every cycle. --bug N uses our planted bug N.
"""
import sys

import common as C

PIDS = {"rx": "04-ip-eth-rx-checks", "tx": "05-ip-eth-tx", "ip": "06-ip", "complete": "08-ip-complete"}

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
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
wire        o_hr, o_pr, o_hv, o_pv, o_pl, o_pu, o_busy;
wire        h_hr, h_pr, h_hv, h_pv, h_pl, h_pu, h_busy;
wire [3:0]  o_e, h_e;
wire [47:0] o_dm, o_sm, h_dm, h_sm;
wire [15:0] o_ty, o_len, o_id, o_cs, h_ty, h_len, h_id, h_cs;
wire [3:0]  o_ver, o_ihl, h_ver, h_ihl;
wire [5:0]  o_dscp, h_dscp;
wire [1:0]  o_ecn, h_ecn;
wire [2:0]  o_fl, h_fl;
wire [12:0] o_fo, h_fo;
wire [7:0]  o_ttl, o_pr8, o_pd, h_ttl, h_pr8, h_pd;
wire [31:0] o_sip, o_dip, h_sip, h_dip;

ip_eth_rx ours (.clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(o_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(o_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_ip_hdr_valid(o_hv), .m_ip_hdr_ready(hdr_ready), .m_eth_dest_mac(o_dm), .m_eth_src_mac(o_sm), .m_eth_type(o_ty),
    .m_ip_version(o_ver), .m_ip_ihl(o_ihl), .m_ip_dscp(o_dscp), .m_ip_ecn(o_ecn), .m_ip_length(o_len),
    .m_ip_identification(o_id), .m_ip_flags(o_fl), .m_ip_fragment_offset(o_fo), .m_ip_ttl(o_ttl),
    .m_ip_protocol(o_pr8), .m_ip_header_checksum(o_cs), .m_ip_source_ip(o_sip), .m_ip_dest_ip(o_dip),
    .m_ip_payload_axis_tdata(o_pd), .m_ip_payload_axis_tvalid(o_pv), .m_ip_payload_axis_tready(pay_ready),
    .m_ip_payload_axis_tlast(o_pl), .m_ip_payload_axis_tuser(o_pu),
    .busy(o_busy), .error_header_early_termination(o_e[0]), .error_payload_early_termination(o_e[1]),
    .error_invalid_header(o_e[2]), .error_invalid_checksum(o_e[3]));
ip_eth_rx_ref his (.clk(clk), .rst(rst),
    .s_eth_hdr_valid(hv), .s_eth_hdr_ready(h_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800),
    .s_eth_payload_axis_tdata(pd), .s_eth_payload_axis_tvalid(pv), .s_eth_payload_axis_tready(h_pr),
    .s_eth_payload_axis_tlast(pl), .s_eth_payload_axis_tuser(pu),
    .m_ip_hdr_valid(h_hv), .m_ip_hdr_ready(hdr_ready), .m_eth_dest_mac(h_dm), .m_eth_src_mac(h_sm), .m_eth_type(h_ty),
    .m_ip_version(h_ver), .m_ip_ihl(h_ihl), .m_ip_dscp(h_dscp), .m_ip_ecn(h_ecn), .m_ip_length(h_len),
    .m_ip_identification(h_id), .m_ip_flags(h_fl), .m_ip_fragment_offset(h_fo), .m_ip_ttl(h_ttl),
    .m_ip_protocol(h_pr8), .m_ip_header_checksum(h_cs), .m_ip_source_ip(h_sip), .m_ip_dest_ip(h_dip),
    .m_ip_payload_axis_tdata(h_pd), .m_ip_payload_axis_tvalid(h_pv), .m_ip_payload_axis_tready(pay_ready),
    .m_ip_payload_axis_tlast(h_pl), .m_ip_payload_axis_tuser(h_pu),
    .busy(h_busy), .error_header_early_termination(h_e[0]), .error_payload_early_termination(h_e[1]),
    .error_invalid_header(h_e[2]), .error_invalid_checksum(h_e[3]));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, headers = 0, bytes_out = 0, errs = 0;
integer len = 0, pos = 0, k, state = 0, plen;
reg [7:0]  frame [0:255];
reg [15:0] w, total;
reg [31:0] sum;
reg        bad = 1'b0;
reg        h_took = 1'b0, p_took = 1'b0;
CHECK
always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    if (h_hv && hdr_ready) headers = headers + 1;
    if (h_pv && pay_ready) bytes_out = bytes_out + 1;
    if (h_e != 4'd0) errs = errs + 1;
end

task new_frame;    // an IPv4 packet, its checksum right unless broken on purpose
    begin
        plen = (($unsigned($random(seed)) % 6) == 0) ? 0 : 1 + $unsigned($random(seed)) % 80;
        total = 20 + plen;
        frame[0] = 8'h45; frame[1] = $random(seed); frame[2] = total[15:8]; frame[3] = total[7:0];
        frame[4] = $random(seed); frame[5] = $random(seed); frame[6] = 8'h40; frame[7] = 8'h00;
        frame[8] = $random(seed); frame[9] = 8'd17; frame[10] = 8'd0; frame[11] = 8'd0;
        for (k = 12; k < 20; k = k + 1) frame[k] = $random(seed);
        sum = 0;
        for (k = 0; k < 20; k = k + 2) sum = sum + {frame[k], frame[k + 1]};
        sum = (sum & 32'hFFFF) + (sum >> 16);
        sum = (sum & 32'hFFFF) + (sum >> 16);
        w = ~sum[15:0];
        frame[10] = w[15:8]; frame[11] = w[7:0];
        for (k = 20; k < 20 + plen; k = k + 1) frame[k] = $random(seed);
        len = 20 + plen;
        if (len < 46) begin                         // Ethernet padding
            for (k = len; k < 46; k = k + 1) frame[k] = 8'h00;
            len = 46;
        end
        k = $unsigned($random(seed)) % 12;
        if (k == 0) frame[11] = frame[11] ^ 8'h01;                       // wrong checksum
        else if (k == 1) frame[0] = 8'h46;                               // options
        else if (k == 2) frame[0] = 8'h65;                               // version 6
        else if (k == 3) len = 1 + $unsigned($random(seed)) % 19;        // cut in the header
        else if (k == 4 && plen > 2) len = 20 + $unsigned($random(seed)) % (plen - 1);   // cut in the payload
        bad = ($unsigned($random(seed)) % 10) == 0;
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
        check("m_ip_hdr_valid", o_hv === h_hv);
        if (h_hv) check("header fields", {o_dm, o_sm, o_ty, o_ver, o_ihl, o_dscp, o_ecn, o_len, o_id, o_fl, o_fo, o_ttl, o_pr8, o_cs, o_sip, o_dip} ===
                                         {h_dm, h_sm, h_ty, h_ver, h_ihl, h_dscp, h_ecn, h_len, h_id, h_fl, h_fo, h_ttl, h_pr8, h_cs, h_sip, h_dip});
        check("payload tvalid", o_pv === h_pv);
        if (h_pv) check("payload tdata/tlast/tuser", {o_pd, o_pl, o_pu} === {h_pd, h_pl, h_pu});
        check("busy", o_busy === h_busy);
        check("error flags", o_e === h_e);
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
                if ($unsigned($random(seed)) % 6 != 0) begin
                    pv = 1'b1;
                    pd = frame[pos];
                    pl = (pos == len - 1);
                    pu = bad && (pos == len - 1);
                end else begin
                    pv = 1'b0;
                end
            end
        end
        if (state != 2 && !(pv && !p_took)) pv = 1'b0;
        hdr_ready = ($unsigned($random(seed)) % 4) != 0;
        pay_ready = ($unsigned($random(seed)) % 4) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (200) @(posedge clk);
    $display("RESULT frames %0d: headers out %0d, payload bytes out %0d, error pulses %0d, cycles %0d, mismatches %0d",
             frames, headers, bytes_out, errs, cycles, mism);
    if (mism == 0 && headers > 0 && errs > 0) $display("TEST PASSED");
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
reg         hv = 1'b0;
reg  [47:0] dm = 0, sm = 0;
reg  [5:0]  dscp = 0;
reg  [1:0]  ecn = 0;
reg  [15:0] length = 0, ident = 0;
reg  [2:0]  flags = 0;
reg  [12:0] frag = 0;
reg  [7:0]  ttl = 0, proto = 0;
reg  [31:0] sip = 0, dip = 0;
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         m_hready = 1'b0, m_pready = 1'b0;
wire        o_hr, o_pr, o_mhv, o_mpv, o_mpl, o_mpu, o_busy, o_err;
wire        h_hr, h_pr, h_mhv, h_mpv, h_mpl, h_mpu, h_busy, h_err;
wire [47:0] o_mdm, o_msm, h_mdm, h_msm;
wire [15:0] o_mty, h_mty;
wire [7:0]  o_mpd, h_mpd;

ip_eth_tx ours (.clk(clk), .rst(rst),
    .s_ip_hdr_valid(hv), .s_ip_hdr_ready(o_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800),
    .s_ip_dscp(dscp), .s_ip_ecn(ecn), .s_ip_length(length), .s_ip_identification(ident), .s_ip_flags(flags),
    .s_ip_fragment_offset(frag), .s_ip_ttl(ttl), .s_ip_protocol(proto), .s_ip_source_ip(sip), .s_ip_dest_ip(dip),
    .s_ip_payload_axis_tdata(pd), .s_ip_payload_axis_tvalid(pv), .s_ip_payload_axis_tready(o_pr),
    .s_ip_payload_axis_tlast(pl), .s_ip_payload_axis_tuser(pu),
    .m_eth_hdr_valid(o_mhv), .m_eth_hdr_ready(m_hready), .m_eth_dest_mac(o_mdm), .m_eth_src_mac(o_msm), .m_eth_type(o_mty),
    .m_eth_payload_axis_tdata(o_mpd), .m_eth_payload_axis_tvalid(o_mpv), .m_eth_payload_axis_tready(m_pready),
    .m_eth_payload_axis_tlast(o_mpl), .m_eth_payload_axis_tuser(o_mpu),
    .busy(o_busy), .error_payload_early_termination(o_err));
ip_eth_tx_ref his (.clk(clk), .rst(rst),
    .s_ip_hdr_valid(hv), .s_ip_hdr_ready(h_hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800),
    .s_ip_dscp(dscp), .s_ip_ecn(ecn), .s_ip_length(length), .s_ip_identification(ident), .s_ip_flags(flags),
    .s_ip_fragment_offset(frag), .s_ip_ttl(ttl), .s_ip_protocol(proto), .s_ip_source_ip(sip), .s_ip_dest_ip(dip),
    .s_ip_payload_axis_tdata(pd), .s_ip_payload_axis_tvalid(pv), .s_ip_payload_axis_tready(h_pr),
    .s_ip_payload_axis_tlast(pl), .s_ip_payload_axis_tuser(pu),
    .m_eth_hdr_valid(h_mhv), .m_eth_hdr_ready(m_hready), .m_eth_dest_mac(h_mdm), .m_eth_src_mac(h_msm), .m_eth_type(h_mty),
    .m_eth_payload_axis_tdata(h_mpd), .m_eth_payload_axis_tvalid(h_mpv), .m_eth_payload_axis_tready(m_pready),
    .m_eth_payload_axis_tlast(h_mpl), .m_eth_payload_axis_tuser(h_mpu),
    .busy(h_busy), .error_payload_early_termination(h_err));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, headers = 0, frames_out = 0, errs = 0;
integer plen = 0, pos = 0, k;
reg     h_took = 1'b0, p_took = 1'b0, sending = 1'b0, fbad = 1'b0;
CHECK
always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    if (h_mpv && m_pready && h_mpl) frames_out = frames_out + 1;
    if (h_err) errs = errs + 1;
end

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_ip_hdr_ready", o_hr === h_hr);
        check("s_ip_payload_axis_tready", o_pr === h_pr);
        check("m_eth_hdr_valid", o_mhv === h_mhv);
        if (h_mhv) check("Ethernet header", {o_mdm, o_msm, o_mty} === {h_mdm, h_msm, h_mty});
        check("payload tvalid", o_mpv === h_mpv);
        if (h_mpv) check("payload tdata/tlast/tuser", {o_mpd, o_mpl, o_mpu} === {h_mpd, h_mpl, h_mpu});
        check("busy", o_busy === h_busy);
        check("error_payload_early_termination", o_err === h_err);
        // one header per packet; the payload of packet n once header n was taken
        if (hv && h_took) begin
            hv = 1'b0;
            headers = headers + 1;
        end
        if (!hv && headers < FRAMES && headers == frames && ($unsigned($random(seed)) % 3 == 0)) begin
            hv = 1'b1;
            dm = {$random(seed), $random(seed)}; sm = {$random(seed), $random(seed)};
            dscp = $random(seed); ecn = $random(seed); ident = $random(seed); flags = $random(seed);
            frag = $random(seed); ttl = $random(seed); proto = $random(seed); sip = $random(seed); dip = $random(seed);
            plen = 1 + $unsigned($random(seed)) % 60;
            k = $unsigned($random(seed)) % 8;
            length = 20 + ((k == 0) ? plen + 3 : (k == 1) ? plen - 1 : plen);   // too long, too short, right
            fbad = ($unsigned($random(seed)) % 10) == 0;
        end
        if (pv && p_took) begin
            pos = pos + 1;
            if (pos == plen) begin
                frames = frames + 1;
                sending = 1'b0;
            end
        end
        if (!(pv && !p_took)) begin
            if (!sending && frames < headers) begin
                pos = 0;
                sending = 1'b1;
            end
            if (sending && ($unsigned($random(seed)) % 5 != 0)) begin
                pv = 1'b1;
                pd = $random(seed);
                pl = (pos == plen - 1);
                pu = fbad && (pos == plen - 1);
            end else begin
                pv = 1'b0;
            end
        end
        m_hready = ($unsigned($random(seed)) % 3) != 0;
        m_pready = ($unsigned($random(seed)) % 3) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (300) @(posedge clk);
    $display("RESULT packets %0d, frames out %0d, length errors %0d, cycles %0d, mismatches %0d",
             frames, frames_out, errs, cycles, mism);
    if (mism == 0 && frames_out == FRAMES && errs > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_IP = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
// the receive side gets nothing here (ip_eth_rx has its own bench); the send side is the subject
reg         hv = 1'b0;
reg  [5:0]  dscp = 0;
reg  [1:0]  ecn = 0;
reg  [15:0] length = 0;
reg  [7:0]  ttl = 0, proto = 0;
reg  [31:0] sip = 0, dip = 0;
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         m_hready = 1'b0, m_pready = 1'b0;
reg         arp_rq_ready = 1'b0, arp_rs_valid = 1'b0, arp_rs_error = 1'b0;
reg  [47:0] arp_rs_mac = 48'd0;
wire        o_hr, o_pr, o_mhv, o_mpv, o_mpl, o_mpu, o_rqv, o_rsr, o_tb, o_te, o_ta;
wire        h_hr, h_pr, h_mhv, h_mpv, h_mpl, h_mpu, h_rqv, h_rsr, h_tb, h_te, h_ta;
wire [47:0] o_mdm, o_msm, h_mdm, h_msm;
wire [15:0] o_mty, h_mty;
wire [7:0]  o_mpd, h_mpd;
wire [31:0] o_rqip, h_rqip;

`define IP_PORTS(rq_v, rq_ip, rs_r, hr, pr, mhv, mdm, msm, mty, mpd, mpv, mpl, mpu, tb_, te_, ta_) \
    .clk(clk), .rst(rst), \
    .s_eth_hdr_valid(1'b0), .s_eth_hdr_ready(), .s_eth_dest_mac(48'd0), .s_eth_src_mac(48'd0), .s_eth_type(16'h0800), \
    .s_eth_payload_axis_tdata(8'd0), .s_eth_payload_axis_tvalid(1'b0), .s_eth_payload_axis_tready(), \
    .s_eth_payload_axis_tlast(1'b0), .s_eth_payload_axis_tuser(1'b0), \
    .m_eth_hdr_valid(mhv), .m_eth_hdr_ready(m_hready), .m_eth_dest_mac(mdm), .m_eth_src_mac(msm), .m_eth_type(mty), \
    .m_eth_payload_axis_tdata(mpd), .m_eth_payload_axis_tvalid(mpv), .m_eth_payload_axis_tready(m_pready), \
    .m_eth_payload_axis_tlast(mpl), .m_eth_payload_axis_tuser(mpu), \
    .arp_request_valid(rq_v), .arp_request_ready(arp_rq_ready), .arp_request_ip(rq_ip), \
    .arp_response_valid(arp_rs_valid), .arp_response_ready(rs_r), .arp_response_error(arp_rs_error), .arp_response_mac(arp_rs_mac), \
    .s_ip_hdr_valid(hv), .s_ip_hdr_ready(hr), .s_ip_dscp(dscp), .s_ip_ecn(ecn), .s_ip_length(length), .s_ip_ttl(ttl), \
    .s_ip_protocol(proto), .s_ip_source_ip(sip), .s_ip_dest_ip(dip), \
    .s_ip_payload_axis_tdata(pd), .s_ip_payload_axis_tvalid(pv), .s_ip_payload_axis_tready(pr), \
    .s_ip_payload_axis_tlast(pl), .s_ip_payload_axis_tuser(pu), \
    .m_ip_hdr_valid(), .m_ip_hdr_ready(1'b1), .m_ip_eth_dest_mac(), .m_ip_eth_src_mac(), .m_ip_eth_type(), \
    .m_ip_version(), .m_ip_ihl(), .m_ip_dscp(), .m_ip_ecn(), .m_ip_length(), .m_ip_identification(), .m_ip_flags(), \
    .m_ip_fragment_offset(), .m_ip_ttl(), .m_ip_protocol(), .m_ip_header_checksum(), .m_ip_source_ip(), .m_ip_dest_ip(), \
    .m_ip_payload_axis_tdata(), .m_ip_payload_axis_tvalid(), .m_ip_payload_axis_tready(1'b1), .m_ip_payload_axis_tlast(), \
    .m_ip_payload_axis_tuser(), \
    .rx_busy(), .tx_busy(tb_), .rx_error_header_early_termination(), .rx_error_payload_early_termination(), \
    .rx_error_invalid_header(), .rx_error_invalid_checksum(), .tx_error_payload_early_termination(te_), \
    .tx_error_arp_failed(ta_), .local_mac(48'h020000000000), .local_ip(32'hC0A80180)

ip ours (`IP_PORTS(o_rqv, o_rqip, o_rsr, o_hr, o_pr, o_mhv, o_mdm, o_msm, o_mty, o_mpd, o_mpv, o_mpl, o_mpu, o_tb, o_te, o_ta));
ip_ref his (`IP_PORTS(h_rqv, h_rqip, h_rsr, h_hr, h_pr, h_mhv, h_mdm, h_msm, h_mty, h_mpd, h_mpv, h_mpl, h_mpu, h_tb, h_te, h_ta));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, headers = 0, frames_out = 0, dropped = 0;
integer plen = 0, pos = 0, delay = -1;
reg     h_took = 1'b0, p_took = 1'b0, sending = 1'b0, drop_this = 1'b0;
CHECK
always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    if (h_mpv && m_pready && h_mpl) frames_out = frames_out + 1;
end

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_ip_hdr_ready", o_hr === h_hr);
        check("s_ip_payload_axis_tready", o_pr === h_pr);
        check("arp_request_valid", o_rqv === h_rqv);
        if (h_rqv) check("arp_request_ip", o_rqip === h_rqip);
        check("arp_response_ready", o_rsr === h_rsr);
        check("m_eth_hdr_valid", o_mhv === h_mhv);
        if (h_mhv) check("Ethernet header", {o_mdm, o_msm, o_mty} === {h_mdm, h_msm, h_mty});
        check("payload tvalid", o_mpv === h_mpv);
        if (h_mpv) check("payload tdata/tlast/tuser", {o_mpd, o_mpl, o_mpu} === {h_mpd, h_mpl, h_mpu});
        check("tx_busy and errors", {o_tb, o_te, o_ta} === {h_tb, h_te, h_ta});
        // the ARP block played by the testbench: takes the request, answers after a while
        arp_rq_ready = ($unsigned($random(seed)) % 3) != 0;
        if (arp_rs_valid && h_rsr) arp_rs_valid = 1'b0;
        if (h_rqv && arp_rq_ready && delay < 0) delay = $unsigned($random(seed)) % 12;
        if (delay == 0) begin
            arp_rs_valid = 1'b1;
            arp_rs_error = ($unsigned($random(seed)) % 8) == 0;
            arp_rs_mac = {$random(seed), $random(seed)};
            delay = -1;
        end else if (delay > 0) delay = delay - 1;
        // the packet source
        if (hv && h_took) begin
            hv = 1'b0;
            headers = headers + 1;
        end
        if (!hv && headers < FRAMES && headers == frames && ($unsigned($random(seed)) % 3 == 0)) begin
            hv = 1'b1;
            dscp = $random(seed); ecn = $random(seed); ttl = $random(seed); proto = $random(seed);
            sip = $random(seed); dip = $random(seed);
            plen = 1 + $unsigned($random(seed)) % 40;
            length = 20 + plen;
        end
        if (pv && p_took) begin
            pos = pos + 1;
            if (pos == plen) begin
                frames = frames + 1;
                sending = 1'b0;
            end
        end
        if (!(pv && !p_took)) begin
            if (!sending && frames < headers) begin
                pos = 0;
                sending = 1'b1;
            end
            if (sending && ($unsigned($random(seed)) % 5 != 0)) begin
                pv = 1'b1;
                pd = $random(seed);
                pl = (pos == plen - 1);
                pu = 1'b0;
            end else begin
                pv = 1'b0;
            end
        end
        m_hready = ($unsigned($random(seed)) % 3) != 0;
        m_pready = ($unsigned($random(seed)) % 3) != 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames < FRAMES) @(posedge clk);
    repeat (300) @(posedge clk);
    $display("RESULT packets %0d, frames out %0d (the rest dropped after an ARP error), cycles %0d, mismatches %0d",
             frames, frames_out, cycles, mism);
    if (mism == 0 && frames_out > 0 && frames_out < FRAMES) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_COMPLETE = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
localparam [47:0] LOCAL_MAC = 48'h020000000000;
localparam [31:0] LOCAL_IP  = 32'hC0A80180;
// frames in from the MAC side
reg         ehv = 1'b0;
reg  [47:0] edm = 48'd0, esm = 48'd0;
reg  [15:0] ety = 16'd0;
reg  [7:0]  epd = 8'd0;
reg         epv = 1'b0, epl = 1'b0, epu = 1'b0;
// packets in from the UDP side
reg         ihv = 1'b0;
reg  [5:0]  dscp = 0;
reg  [1:0]  ecn = 0;
reg  [15:0] length = 0;
reg  [7:0]  ttl = 0, proto = 0;
reg  [31:0] dip = 0;
reg  [7:0]  ipd = 8'd0;
reg         ipv = 1'b0, ipl = 1'b0, ipu = 1'b0;
// the two sinks
reg         eh_ready = 1'b0, ep_ready = 1'b0, ih_ready = 1'b0, ip_ready = 1'b0;
reg         clr = 1'b0;

wire        o_ehr, o_epr, o_mhv, o_mpv, o_mpl, o_mpu, o_ihr, o_ipr, o_ohv, o_opv, o_opl, o_opu;
wire        h_ehr, h_epr, h_mhv, h_mpv, h_mpl, h_mpu, h_ihr, h_ipr, h_ohv, h_opv, h_opl, h_opu;
wire [47:0] o_mdm, o_msm, h_mdm, h_msm, o_oed, o_oes, h_oed, h_oes;
wire [15:0] o_mty, h_mty, o_oet, h_oet;
wire [7:0]  o_mpd, h_mpd, o_opd, h_opd;
wire [127:0] o_ofields, h_ofields;
wire [9:0]  o_stat, h_stat;

`define COMPLETE_PORTS(ehr, epr, mhv, mdm, msm, mty, mpd, mpv, mpl, mpu, ihr, ipr, ohv, oed, oes, oet, of, opd, opv, opl, opu, st) \
    .clk(clk), .rst(rst), \
    .s_eth_hdr_valid(ehv), .s_eth_hdr_ready(ehr), .s_eth_dest_mac(edm), .s_eth_src_mac(esm), .s_eth_type(ety), \
    .s_eth_payload_axis_tdata(epd), .s_eth_payload_axis_tvalid(epv), .s_eth_payload_axis_tready(epr), \
    .s_eth_payload_axis_tlast(epl), .s_eth_payload_axis_tuser(epu), \
    .m_eth_hdr_valid(mhv), .m_eth_hdr_ready(eh_ready), .m_eth_dest_mac(mdm), .m_eth_src_mac(msm), .m_eth_type(mty), \
    .m_eth_payload_axis_tdata(mpd), .m_eth_payload_axis_tvalid(mpv), .m_eth_payload_axis_tready(ep_ready), \
    .m_eth_payload_axis_tlast(mpl), .m_eth_payload_axis_tuser(mpu), \
    .s_ip_hdr_valid(ihv), .s_ip_hdr_ready(ihr), .s_ip_dscp(dscp), .s_ip_ecn(ecn), .s_ip_length(length), .s_ip_ttl(ttl), \
    .s_ip_protocol(proto), .s_ip_source_ip(LOCAL_IP), .s_ip_dest_ip(dip), \
    .s_ip_payload_axis_tdata(ipd), .s_ip_payload_axis_tvalid(ipv), .s_ip_payload_axis_tready(ipr), \
    .s_ip_payload_axis_tlast(ipl), .s_ip_payload_axis_tuser(ipu), \
    .m_ip_hdr_valid(ohv), .m_ip_hdr_ready(ih_ready), .m_ip_eth_dest_mac(oed), .m_ip_eth_src_mac(oes), .m_ip_eth_type(oet), \
    .m_ip_version(of[127:124]), .m_ip_ihl(of[123:120]), .m_ip_dscp(of[119:114]), .m_ip_ecn(of[113:112]), \
    .m_ip_length(of[111:96]), .m_ip_identification(of[95:80]), .m_ip_flags(of[79:77]), .m_ip_fragment_offset(of[76:64]), \
    .m_ip_ttl(of[63:56]), .m_ip_protocol(of[55:48]), .m_ip_header_checksum(of[47:32]), .m_ip_source_ip(of[31:0]), \
    .m_ip_dest_ip(), \
    .m_ip_payload_axis_tdata(opd), .m_ip_payload_axis_tvalid(opv), .m_ip_payload_axis_tready(ip_ready), \
    .m_ip_payload_axis_tlast(opl), .m_ip_payload_axis_tuser(opu), \
    .rx_busy(st[0]), .tx_busy(st[1]), .rx_error_header_early_termination(st[2]), \
    .rx_error_payload_early_termination(st[3]), .rx_error_invalid_header(st[4]), .rx_error_invalid_checksum(st[5]), \
    .tx_error_payload_early_termination(st[6]), .tx_error_arp_failed(st[7]), \
    .local_mac(LOCAL_MAC), .local_ip(LOCAL_IP), .gateway_ip(32'hC0A80101), .subnet_mask(32'hFFFFFF00), \
    .clear_arp_cache(clr)

assign o_stat[9:8] = 2'b00;
assign h_stat[9:8] = 2'b00;
wire [31:0] o_odip, h_odip;

ip_complete #(.ARP_CACHE_ADDR_WIDTH(4), .ARP_REQUEST_RETRY_COUNT(3), .ARP_REQUEST_RETRY_INTERVAL(300), .ARP_REQUEST_TIMEOUT(900)) ours (
    `COMPLETE_PORTS(o_ehr, o_epr, o_mhv, o_mdm, o_msm, o_mty, o_mpd, o_mpv, o_mpl, o_mpu, o_ihr, o_ipr,
                    o_ohv, o_oed, o_oes, o_oet, o_ofields, o_opd, o_opv, o_opl, o_opu, o_stat));
ip_complete_ref #(.ARP_CACHE_ADDR_WIDTH(4), .ARP_REQUEST_RETRY_COUNT(3), .ARP_REQUEST_RETRY_INTERVAL(300), .ARP_REQUEST_TIMEOUT(900)) his (
    `COMPLETE_PORTS(h_ehr, h_epr, h_mhv, h_mdm, h_msm, h_mty, h_mpd, h_mpv, h_mpl, h_mpu, h_ihr, h_ipr,
                    h_ohv, h_oed, h_oes, h_oet, h_ofields, h_opd, h_opv, h_opl, h_opu, h_stat));
assign o_odip = ours.m_ip_dest_ip;
assign h_odip = his.m_ip_dest_ip;

integer seed = SEED;
integer mism = 0, cycles = 0;
integer frames_in = 0, packets_out_ip = 0, frames_out = 0, packets_sent = 0, ip_up = 0;
integer elen = 0, epos = 0, estate = 0, ilen = 0, ipos = 0, istate = 0, k, kind;
reg [7:0]  frame [0:127];
reg [15:0] oper;
reg [31:0] spa, tpa, acc;
reg [47:0] sha, tha;
reg        ebad = 1'b0;
reg        eh_took = 1'b0, ep_took = 1'b0, ih_took = 1'b0, ip_took = 1'b0;
reg        in_out_frame = 1'b0, in_up_frame = 1'b0;
CHECK
function [31:0] host;      // stations on the subnet, the gateway, elsewhere, broadcasts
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
    eh_took <= ehv && o_ehr;
    ep_took <= epv && o_epr;
    ih_took <= ihv && o_ihr;
    ip_took <= ipv && o_ipr;
    if (h_mhv && eh_ready) in_out_frame <= 1'b1;
    if (h_mpv && ep_ready && h_mpl) begin
        in_out_frame <= 1'b0;
        frames_out = frames_out + 1;
    end
    if (h_ohv && ih_ready) begin
        in_up_frame <= 1'b1;
        ip_up = ip_up + 1;
    end
    if (h_opv && ip_ready && h_opl) in_up_frame <= 1'b0;
end

// one frame in: IPv4 for us or not (good, a wrong checksum, cut short, padded), ARP, or another type
task new_frame;
    begin
        kind = $unsigned($random(seed)) % 10;
        esm = {16'h0200, host($unsigned($random(seed)))};
        edm = ($unsigned($random(seed)) % 3) ? LOCAL_MAC : 48'hffffffffffff;
        ebad = ($unsigned($random(seed)) % 20) == 0;
        if (kind < 5) begin
            ety = 16'h0800;
            k = 1 + $unsigned($random(seed)) % 40;
            frame[0] = 8'h45; frame[1] = $random(seed);
            frame[2] = (20 + k) >> 8; frame[3] = 20 + k;
            frame[4] = $random(seed); frame[5] = $random(seed); frame[6] = 8'h40; frame[7] = 8'h00;
            frame[8] = $random(seed); frame[9] = 8'h11;
            spa = host($unsigned($random(seed)));
            tpa = ($unsigned($random(seed)) % 4) ? LOCAL_IP : host($unsigned($random(seed)));
            {frame[12], frame[13], frame[14], frame[15]} = spa;
            {frame[16], frame[17], frame[18], frame[19]} = tpa;
            frame[10] = 8'h00; frame[11] = 8'h00;
            acc = 0;
            for (elen = 0; elen < 20; elen = elen + 2) acc = acc + {frame[elen], frame[elen + 1]};
            while (acc[31:16] != 0) acc = acc[15:0] + acc[31:16];
            frame[10] = ~acc[15:8]; frame[11] = ~acc[7:0];
            if (kind == 4) frame[11] = frame[11] ^ 8'h01;
            elen = 20 + k;
            if ($unsigned($random(seed)) % 6 == 0) elen = 1 + $unsigned($random(seed)) % (20 + k);
            else if (elen < 46 && ($unsigned($random(seed)) % 2)) elen = 46;
            for (epos = 20; epos < elen; epos = epos + 1) frame[epos] = $random(seed);
        end else if (kind < 9) begin
            ety = 16'h0806;
            sha = esm;
            spa = host($unsigned($random(seed)));
            tha = 48'h000000000000;
            tpa = (kind < 7) ? LOCAL_IP : host($unsigned($random(seed)));
            oper = (kind == 8) ? 16'h0002 : 16'h0001;
            {frame[0], frame[1], frame[2], frame[3], frame[4], frame[5], frame[6], frame[7]} = {16'h0001, 16'h0800, 8'd6, 8'd4, oper};
            {frame[8], frame[9], frame[10], frame[11], frame[12], frame[13]} = sha;
            {frame[14], frame[15], frame[16], frame[17]} = spa;
            {frame[18], frame[19], frame[20], frame[21], frame[22], frame[23]} = tha;
            {frame[24], frame[25], frame[26], frame[27]} = tpa;
            elen = ($unsigned($random(seed)) % 2) ? 28 : 46;
            for (epos = 28; epos < elen; epos = epos + 1) frame[epos] = 8'h00;
        end else begin
            ety = 16'h86DD;
            elen = 1 + $unsigned($random(seed)) % 60;
            for (epos = 0; epos < elen; epos = epos + 1) frame[epos] = $random(seed);
        end
        epos = 0;
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_eth_hdr_ready", o_ehr === h_ehr);
        check("s_eth_payload_axis_tready", o_epr === h_epr);
        check("m_eth_hdr_valid", o_mhv === h_mhv);
        if (h_mhv) check("outgoing Ethernet header", {o_mdm, o_msm, o_mty} === {h_mdm, h_msm, h_mty});
        check("outgoing payload tvalid", o_mpv === h_mpv);
        if (h_mpv) check("outgoing payload", {o_mpd, o_mpl, o_mpu} === {h_mpd, h_mpl, h_mpu});
        check("s_ip_hdr_ready", o_ihr === h_ihr);
        check("s_ip_payload_axis_tready", o_ipr === h_ipr);
        check("m_ip_hdr_valid", o_ohv === h_ohv);
        if (h_ohv) check("IPv4 header up", {o_oed, o_oes, o_oet, o_ofields, o_odip} === {h_oed, h_oes, h_oet, h_ofields, h_odip});
        check("IPv4 payload tvalid", o_opv === h_opv);
        if (h_opv) check("IPv4 payload", {o_opd, o_opl, o_opu} === {h_opd, h_opl, h_opu});
        check("busy and errors", o_stat === h_stat);
        // frames in, one after another
        if (estate == 0 && frames_in < FRAMES && ($unsigned($random(seed)) % 8 == 0)) begin
            new_frame;
            ehv = 1'b1;
            estate = 1;
        end else if (estate == 1 && eh_took) begin
            ehv = 1'b0;
            estate = 2;
        end
        if (estate == 2) begin
            if (epv && ep_took) begin
                epos = epos + 1;
                if (epos == elen) begin
                    frames_in = frames_in + 1;
                    estate = 0;
                end
            end
            if (estate == 2 && !(epv && !ep_took)) begin
                epv = 1'b1;
                epd = frame[epos];
                epl = (epos == elen - 1);
                epu = ebad && (epos == elen - 1);
            end
        end
        if (estate != 2) epv = 1'b0;
        // packets to send
        if (istate == 0 && packets_sent < FRAMES && ($unsigned($random(seed)) % 12 == 0)) begin
            dscp = $random(seed); ecn = $random(seed); ttl = $random(seed); proto = $random(seed);
            dip = host($unsigned($random(seed)));
            ilen = 1 + $unsigned($random(seed)) % 40;
            length = ($unsigned($random(seed)) % 8 == 0) ? 20 + 1 + $unsigned($random(seed)) % 40 : 20 + ilen;
            ihv = 1'b1;
            istate = 1;
        end else if (istate == 1 && ih_took) begin
            ihv = 1'b0;
            istate = 2;
            ipos = 0;
        end
        if (istate == 2) begin
            if (ipv && ip_took) begin
                ipos = ipos + 1;
                if (ipos == ilen) begin
                    packets_sent = packets_sent + 1;
                    istate = 0;
                end
            end
            if (istate == 2 && !(ipv && !ip_took)) begin
                if ($unsigned($random(seed)) % 5 != 0) begin
                    ipv = 1'b1;
                    ipd = $random(seed);
                    ipl = (ipos == ilen - 1);
                    ipu = 1'b0;
                end else begin
                    ipv = 1'b0;
                end
            end
        end
        if (istate != 2) ipv = 1'b0;
        // the sinks: eth_axis_tx takes a header between frames and a payload after its header
        eh_ready = !in_out_frame && (($unsigned($random(seed)) % 3) != 0);
        ep_ready = in_out_frame && (($unsigned($random(seed)) % 3) != 0);
        ih_ready = !in_up_frame && (($unsigned($random(seed)) % 3) != 0);
        ip_ready = (($unsigned($random(seed)) % 3) != 0);
        clr = ($unsigned($random(seed)) % 30000) == 0;
    end
end

initial begin
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (frames_in < FRAMES || packets_sent < FRAMES) @(posedge clk);
    repeat (3000) @(posedge clk);
    $display("RESULT frames in %0d (%0d IPv4 headers up), packets sent %0d, frames out %0d, cycles %0d, mismatches %0d",
             frames_in, ip_up, packets_sent, frames_out, cycles, mism);
    if (mism == 0 && ip_up > 0 && frames_out > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = C.args(__doc__, frames=1000, extra=(("--module", "rx", "rx, tx, ip or complete"),
                                             ("--rx", "", "ip_eth_rx from this file (while the problems are written)"),
                                             ("--tx", "", "ip_eth_tx from this file")))
    if a.module not in PIDS:
        sys.exit("--module is rx, tx, ip or complete")
    pid = PIDS[a.module]
    oc = ("oc_add16.v", C.problem("13-ones-complement-add").part("solution design"))
    if a.module == "rx":
        tb = TB_RX
        files = [oc, ("ip_eth_rx.v", C.ours(pid, a, a.bug)),
                 ("ip_eth_rx_ref.v", C.theirs("ip_eth_rx", ["ip_eth_rx"]))]
    elif a.module == "tx":
        tb = TB_TX
        files = [oc, ("ip_eth_tx.v", C.ours(pid, a, a.bug)),
                 ("ip_eth_tx_ref.v", C.theirs("ip_eth_tx", ["ip_eth_tx"]))]
    elif a.module == "complete":
        tb = TB_COMPLETE
        P = lambda pid_: C.problem(pid_).part("solution design")
        files = [oc, ("lfsr.v", P("09-lfsr-full")), ("priority_encoder.v", P("10-priority-encoder")),
                 ("arbiter.v", P("12-arbiter-block")), ("eth_demux2.v", P("03-ethertype-demux")),
                 ("eth_arb_mux.v", P("04-eth-arb-mux")), ("ip_eth_rx.v", P("04-ip-eth-rx-checks")),
                 ("ip_eth_tx.v", P("05-ip-eth-tx")), ("ip.v", P("06-ip")),
                 ("arp_eth_rx.v", P("02-arp-eth-rx")), ("arp_eth_tx.v", P("03-arp-eth-tx")),
                 ("arp_cache.v", P("04-arp-cache")), ("arp.v", P("07-gateway")),
                 ("ip_complete.v", C.ours(pid, a, a.bug)),
                 ("lfsr_ref.v", C.theirs("lfsr", ["lfsr"])),
                 ("priority_encoder_ref.v", C.theirs("priority_encoder", ["priority_encoder"], C.REF_AXIS)),
                 ("arbiter_ref.v", C.theirs("arbiter", ["arbiter", "priority_encoder"], C.REF_AXIS)),
                 ("eth_arb_mux_ref.v", C.theirs("eth_arb_mux", ["eth_arb_mux", "arbiter"])),
                 ("ip_eth_rx_ref.v", C.theirs("ip_eth_rx", ["ip_eth_rx"])),
                 ("ip_eth_tx_ref.v", C.theirs("ip_eth_tx", ["ip_eth_tx"])),
                 ("ip_ref.v", C.theirs("ip", ["ip", "ip_eth_rx", "ip_eth_tx"])),
                 ("arp_eth_rx_ref.v", C.theirs("arp_eth_rx", ["arp_eth_rx"])),
                 ("arp_eth_tx_ref.v", C.theirs("arp_eth_tx", ["arp_eth_tx"])),
                 ("arp_cache_ref.v", C.theirs("arp_cache", ["arp_cache", "lfsr"])),
                 ("arp_ref.v", C.theirs("arp", ["arp", "arp_eth_rx", "arp_eth_tx", "arp_cache"])),
                 ("ip_complete_ref.v", C.theirs("ip_complete", ["ip_complete", "ip", "arp", "eth_arb_mux"]))]
    else:
        tb = TB_IP
        rx = C.problem("04-ip-eth-rx-checks").part("solution design") if not a.rx else open(a.rx, encoding="utf-8").read()
        tx = C.problem("05-ip-eth-tx").part("solution design") if not a.tx else open(a.tx, encoding="utf-8").read()
        files = [oc, ("ip_eth_rx.v", rx), ("ip_eth_tx.v", tx), ("ip.v", C.ours(pid, a, a.bug)),
                 ("ip_eth_rx_ref.v", C.theirs("ip_eth_rx", ["ip_eth_rx"])),
                 ("ip_eth_tx_ref.v", C.theirs("ip_eth_tx", ["ip_eth_tx"])),
                 ("ip_ref.v", C.theirs("ip", ["ip", "ip_eth_rx", "ip_eth_tx"]))]
    tb = tb.replace("CHECK", CHECK_TEXT).replace("SEED", str(a.seed)).replace("FRAMES", str(a.frames))
    ok = C.run(files + [("tb.v", tb)], a.sim, "ip_same_stream " + a.module, time_limit_ns=2_000_000_000)
    return 0 if ok else 1


CHECK_TEXT = CHECK

if __name__ == "__main__":
    sys.exit(main())
