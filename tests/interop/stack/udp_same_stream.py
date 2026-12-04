#!/usr/bin/env python3
"""Our UDP modules against verilog-ethernet's, cycle by cycle (stage 9).

    python tests/interop/stack/udp_same_stream.py --module rx     udp_ip_rx
    python tests/interop/stack/udp_same_stream.py --module tx     udp_ip_tx
    python tests/interop/stack/udp_same_stream.py --module gen    udp_checksum_gen (datagram by datagram)

rx: IPv4 packets whose payload is a UDP datagram: the length field right, too long or too short,
cut short in the header, marked bad. tx: random headers, payloads that match the UDP length, fall
short or run over. Every output of ours is compared with his on every cycle. --bug N uses our
planted bug N.
"""
import sys

import common as C

PIDS = {"rx": "02-udp-ip-rx", "tx": "03-udp-ip-tx", "gen": "05-udp-checksum-gen"}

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
reg  [127:0] ipf = 128'd0;     // the IPv4 fields, random per packet
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         hdr_ready = 1'b0, pay_ready = 1'b0;
wire        o_hr, o_pr, o_hv, o_pv, o_pl, o_pu, o_busy, h_hr, h_pr, h_hv, h_pv, h_pl, h_pu, h_busy;
wire [1:0]  o_e, h_e;
wire [7:0]  o_pd, h_pd;
wire [367:0] o_f, h_f;

`define RX_PORTS(hr, pr, hv_, f, pd_, pv_, pl_, pu_, busy_, e) \
    .clk(clk), .rst(rst), \
    .s_ip_hdr_valid(hv), .s_ip_hdr_ready(hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800), \
    .s_ip_version(ipf[127:124]), .s_ip_ihl(ipf[123:120]), .s_ip_dscp(ipf[119:114]), .s_ip_ecn(ipf[113:112]), \
    .s_ip_length(ipf[111:96]), .s_ip_identification(ipf[95:80]), .s_ip_flags(ipf[79:77]), \
    .s_ip_fragment_offset(ipf[76:64]), .s_ip_ttl(ipf[63:56]), .s_ip_protocol(8'h11), \
    .s_ip_header_checksum(ipf[55:40]), .s_ip_source_ip(ipf[39:8]), .s_ip_dest_ip({ipf[7:0], 24'hA80180}), \
    .s_ip_payload_axis_tdata(pd), .s_ip_payload_axis_tvalid(pv), .s_ip_payload_axis_tready(pr), \
    .s_ip_payload_axis_tlast(pl), .s_ip_payload_axis_tuser(pu), \
    .m_udp_hdr_valid(hv_), .m_udp_hdr_ready(hdr_ready), \
    .m_eth_dest_mac(f[367:320]), .m_eth_src_mac(f[319:272]), .m_eth_type(f[271:256]), \
    .m_ip_version(f[255:252]), .m_ip_ihl(f[251:248]), .m_ip_dscp(f[247:242]), .m_ip_ecn(f[241:240]), \
    .m_ip_length(f[239:224]), .m_ip_identification(f[223:208]), .m_ip_flags(f[207:205]), \
    .m_ip_fragment_offset(f[204:192]), .m_ip_ttl(f[191:184]), .m_ip_protocol(f[183:176]), \
    .m_ip_header_checksum(f[175:160]), .m_ip_source_ip(f[159:128]), .m_ip_dest_ip(f[127:96]), \
    .m_udp_source_port(f[95:80]), .m_udp_dest_port(f[79:64]), .m_udp_length(f[63:48]), .m_udp_checksum(f[47:32]), \
    .m_udp_payload_axis_tdata(pd_), .m_udp_payload_axis_tvalid(pv_), .m_udp_payload_axis_tready(pay_ready), \
    .m_udp_payload_axis_tlast(pl_), .m_udp_payload_axis_tuser(pu_), \
    .busy(busy_), .error_header_early_termination(e[0]), .error_payload_early_termination(e[1])

assign o_f[31:0] = 32'd0;
assign h_f[31:0] = 32'd0;
udp_ip_rx ours (`RX_PORTS(o_hr, o_pr, o_hv, o_f, o_pd, o_pv, o_pl, o_pu, o_busy, o_e));
udp_ip_rx_ref his (`RX_PORTS(h_hr, h_pr, h_hv, h_f, h_pd, h_pv, h_pl, h_pu, h_busy, h_e));

integer seed = SEED;
integer mism = 0, cycles = 0, frames = 0, headers = 0, bytes_out = 0, errs = 0;
integer len = 0, pos = 0, k, state = 0, plen;
reg [7:0]  frame [0:255];
reg [15:0] ulen;
reg        bad = 1'b0;
reg        h_took = 1'b0, p_took = 1'b0;
CHECK
always @(posedge clk) begin
    h_took <= hv && o_hr;
    p_took <= pv && o_pr;
    if (h_hv && hdr_ready) headers = headers + 1;
    if (h_pv && pay_ready) bytes_out = bytes_out + 1;
    if (h_e != 2'd0) errs = errs + 1;
end

task new_frame;    // a UDP datagram as the payload of an IPv4 packet
    begin
        plen = (($unsigned($random(seed)) % 8) == 0) ? 0 : 1 + $unsigned($random(seed)) % 80;
        ulen = 8 + plen;
        k = $unsigned($random(seed)) % 10;
        if (k == 0) ulen = ulen + 1 + $unsigned($random(seed)) % 5;            // claims more than it has
        else if (k == 1 && plen > 1) ulen = ulen - 1 - $unsigned($random(seed)) % (plen - 1);  // claims less
        else if (k == 2) ulen = $unsigned($random(seed)) % 8;                  // shorter than its header
        frame[0] = $random(seed); frame[1] = $random(seed); frame[2] = $random(seed); frame[3] = $random(seed);
        frame[4] = ulen[15:8]; frame[5] = ulen[7:0]; frame[6] = $random(seed); frame[7] = $random(seed);
        for (k = 8; k < 8 + plen; k = k + 1) frame[k] = $random(seed);
        len = 8 + plen;
        if (($unsigned($random(seed)) % 12) == 0) len = 1 + $unsigned($random(seed)) % len;    // cut short
        ipf = {$random(seed), $random(seed), $random(seed), $random(seed)};
        ipf[111:96] = 20 + len;
        bad = ($unsigned($random(seed)) % 10) == 0;
        dm = {$random(seed), $random(seed)};
        sm = {$random(seed), $random(seed)};
        pos = 0;
    end
endtask

always @(negedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        check("s_ip_hdr_ready", o_hr === h_hr);
        check("s_ip_payload_axis_tready", o_pr === h_pr);
        check("m_udp_hdr_valid", o_hv === h_hv);
        if (h_hv) check("header fields", o_f === h_f);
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
    $display("RESULT datagrams %0d: headers out %0d, payload bytes out %0d, error pulses %0d, cycles %0d, mismatches %0d",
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
reg  [127:0] ipf = 128'd0;
reg  [15:0] sport = 0, dport = 0, ulen = 0, ucs = 0;
reg  [7:0]  pd = 8'd0;
reg         pv = 1'b0, pl = 1'b0, pu = 1'b0;
reg         m_hready = 1'b0, m_pready = 1'b0;
wire        o_hr, o_pr, o_mhv, o_mpv, o_mpl, o_mpu, o_busy, o_err;
wire        h_hr, h_pr, h_mhv, h_mpv, h_mpl, h_mpu, h_busy, h_err;
wire [271:0] o_f, h_f;
wire [7:0]  o_mpd, h_mpd;

`define TX_PORTS(hr, pr, mhv, f, mpd, mpv, mpl, mpu, busy_, err) \
    .clk(clk), .rst(rst), \
    .s_udp_hdr_valid(hv), .s_udp_hdr_ready(hr), .s_eth_dest_mac(dm), .s_eth_src_mac(sm), .s_eth_type(16'h0800), \
    .s_ip_version(4'd4), .s_ip_ihl(4'd5), .s_ip_dscp(ipf[119:114]), .s_ip_ecn(ipf[113:112]), \
    .s_ip_identification(ipf[95:80]), .s_ip_flags(ipf[79:77]), .s_ip_fragment_offset(ipf[76:64]), \
    .s_ip_ttl(ipf[63:56]), .s_ip_protocol(8'h11), .s_ip_header_checksum(ipf[55:40]), \
    .s_ip_source_ip(ipf[127:96]), .s_ip_dest_ip(ipf[39:8]), \
    .s_udp_source_port(sport), .s_udp_dest_port(dport), .s_udp_length(ulen), .s_udp_checksum(ucs), \
    .s_udp_payload_axis_tdata(pd), .s_udp_payload_axis_tvalid(pv), .s_udp_payload_axis_tready(pr), \
    .s_udp_payload_axis_tlast(pl), .s_udp_payload_axis_tuser(pu), \
    .m_ip_hdr_valid(mhv), .m_ip_hdr_ready(m_hready), \
    .m_eth_dest_mac(f[271:224]), .m_eth_src_mac(f[223:176]), .m_eth_type(f[175:160]), \
    .m_ip_version(f[159:156]), .m_ip_ihl(f[155:152]), .m_ip_dscp(f[151:146]), .m_ip_ecn(f[145:144]), \
    .m_ip_length(f[143:128]), .m_ip_identification(f[127:112]), .m_ip_flags(f[111:109]), \
    .m_ip_fragment_offset(f[108:96]), .m_ip_ttl(f[95:88]), .m_ip_protocol(f[87:80]), \
    .m_ip_header_checksum(f[79:64]), .m_ip_source_ip(f[63:32]), .m_ip_dest_ip(f[31:0]), \
    .m_ip_payload_axis_tdata(mpd), .m_ip_payload_axis_tvalid(mpv), .m_ip_payload_axis_tready(m_pready), \
    .m_ip_payload_axis_tlast(mpl), .m_ip_payload_axis_tuser(mpu), \
    .busy(busy_), .error_payload_early_termination(err)

udp_ip_tx ours (`TX_PORTS(o_hr, o_pr, o_mhv, o_f, o_mpd, o_mpv, o_mpl, o_mpu, o_busy, o_err));
udp_ip_tx_ref his (`TX_PORTS(h_hr, h_pr, h_mhv, h_f, h_mpd, h_mpv, h_mpl, h_mpu, h_busy, h_err));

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
        check("s_udp_hdr_ready", o_hr === h_hr);
        check("s_udp_payload_axis_tready", o_pr === h_pr);
        check("m_ip_hdr_valid", o_mhv === h_mhv);
        if (h_mhv) check("IPv4 header fields", o_f === h_f);
        check("payload tvalid", o_mpv === h_mpv);
        if (h_mpv) check("payload tdata/tlast/tuser", {o_mpd, o_mpl, o_mpu} === {h_mpd, h_mpl, h_mpu});
        check("busy", o_busy === h_busy);
        check("error_payload_early_termination", o_err === h_err);
        if (hv && h_took) begin
            hv = 1'b0;
            headers = headers + 1;
        end
        if (!hv && headers < FRAMES && headers == frames && ($unsigned($random(seed)) % 3 == 0)) begin
            hv = 1'b1;
            dm = {$random(seed), $random(seed)}; sm = {$random(seed), $random(seed)};
            ipf = {$random(seed), $random(seed), $random(seed), $random(seed)};
            sport = $random(seed); dport = $random(seed); ucs = $random(seed);
            plen = 1 + $unsigned($random(seed)) % 60;
            k = $unsigned($random(seed)) % 8;
            ulen = 8 + ((k == 0) ? plen + 3 : (k == 1) ? plen - 1 : plen);   // too long, too short, right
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
    $display("RESULT datagrams %0d, packets out %0d, length errors %0d, cycles %0d, mismatches %0d",
             frames, frames_out, errs, cycles, mism);
    if (mism == 0 && frames_out == FRAMES && errs > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

TB_GEN = r"""
`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
localparam N = FRAMES;

// the datagrams, made up front: header words and payload, the same for both designs
reg [31:0] g_sip [0:N-1];
reg [31:0] g_dip [0:N-1];
reg [15:0] g_sp [0:N-1];
reg [15:0] g_dp [0:N-1];
reg [47:0] g_mac [0:N-1];
integer    g_len [0:N-1];
integer    g_off [0:N-1];
reg [7:0]  g_pay [0:N*80];
reg        g_bad [0:N-1];
reg [15:0] g_sum [0:N-1];       // the checksum worked out here

// one source and one sink per design
`define SIDE(P) \
reg         P``_hv = 1'b0; \
reg  [47:0] P``_mac = 0; \
reg  [31:0] P``_sip = 0, P``_dip = 0; \
reg  [15:0] P``_sp = 0, P``_dp = 0; \
reg  [7:0]  P``_pd = 0; \
reg         P``_pv = 1'b0, P``_pl = 1'b0, P``_pu = 1'b0; \
reg         P``_hready = 1'b0, P``_pready = 1'b0; \
wire        P``_hr, P``_pr, P``_mhv, P``_mpv, P``_mpl, P``_mpu, P``_busy; \
wire [7:0]  P``_mpd; \
wire [47:0] P``_mdm; \
wire [31:0] P``_msip, P``_mdip; \
wire [15:0] P``_msp, P``_mdp, P``_mlen, P``_mcs, P``_miplen;

`SIDE(o)
`SIDE(h)

`define GEN_PORTS(P) \
    .clk(clk), .rst(rst), \
    .s_udp_hdr_valid(P``_hv), .s_udp_hdr_ready(P``_hr), .s_eth_dest_mac(P``_mac), .s_eth_src_mac(48'h020000000000), \
    .s_eth_type(16'h0800), .s_ip_version(4'd4), .s_ip_ihl(4'd5), .s_ip_dscp(6'd0), .s_ip_ecn(2'd0), \
    .s_ip_identification(16'd0), .s_ip_flags(3'b010), .s_ip_fragment_offset(13'd0), .s_ip_ttl(8'd64), \
    .s_ip_header_checksum(16'd0), .s_ip_source_ip(P``_sip), .s_ip_dest_ip(P``_dip), \
    .s_udp_source_port(P``_sp), .s_udp_dest_port(P``_dp), \
    .s_udp_payload_axis_tdata(P``_pd), .s_udp_payload_axis_tvalid(P``_pv), .s_udp_payload_axis_tready(P``_pr), \
    .s_udp_payload_axis_tlast(P``_pl), .s_udp_payload_axis_tuser(P``_pu), \
    .m_udp_hdr_valid(P``_mhv), .m_udp_hdr_ready(P``_hready), .m_eth_dest_mac(P``_mdm), .m_eth_src_mac(), \
    .m_eth_type(), .m_ip_version(), .m_ip_ihl(), .m_ip_dscp(), .m_ip_ecn(), .m_ip_length(P``_miplen), \
    .m_ip_identification(), .m_ip_flags(), .m_ip_fragment_offset(), .m_ip_ttl(), .m_ip_protocol(), \
    .m_ip_header_checksum(), .m_ip_source_ip(P``_msip), .m_ip_dest_ip(P``_mdip), \
    .m_udp_source_port(P``_msp), .m_udp_dest_port(P``_mdp), .m_udp_length(P``_mlen), .m_udp_checksum(P``_mcs), \
    .m_udp_payload_axis_tdata(P``_mpd), .m_udp_payload_axis_tvalid(P``_mpv), .m_udp_payload_axis_tready(P``_pready), \
    .m_udp_payload_axis_tlast(P``_mpl), .m_udp_payload_axis_tuser(P``_mpu), .busy(P``_busy)

udp_checksum_gen #(.PAYLOAD_FIFO_DEPTH(128), .HEADER_FIFO_DEPTH(4)) ours (`GEN_PORTS(o));
udp_checksum_gen_ref #(.PAYLOAD_FIFO_DEPTH(128), .HEADER_FIFO_DEPTH(4)) his (`GEN_PORTS(h));

integer seed = SEED;
integer i, k, total = 0, mism = 0, wrong_sum = 0;
reg [31:0] acc;
reg [15:0] w;

// what each design sent: headers and payload bytes, in order
reg [127:0] o_hdrs [0:N-1];
reg [127:0] h_hdrs [0:N-1];
reg [9:0]   o_bytes [0:N*80];
reg [9:0]   h_bytes [0:N*80];
integer     o_nh = 0, h_nh = 0, o_nb = 0, h_nb = 0;

`define SINK(P) \
always @(posedge clk) begin \
    if (!rst) begin \
        if (P``_mhv && P``_hready) begin \
            P``_hdrs[P``_nh] = {P``_mdm[31:0], P``_msip, P``_mdip, P``_mlen, P``_mcs}; \
            if (P``_miplen !== P``_mlen + 16'd20) mism = mism + 1; \
            P``_nh = P``_nh + 1; \
        end \
        if (P``_mpv && P``_pready) begin \
            P``_bytes[P``_nb] = {P``_mpu, P``_mpl, P``_mpd}; \
            P``_nb = P``_nb + 1; \
        end \
    end \
end \
always @(negedge clk) begin \
    P``_hready = ($unsigned($random(seed)) % 3) != 0; \
    P``_pready = ($unsigned($random(seed)) % 3) != 0; \
end

`SINK(o)
`SINK(h)

// the source: datagram j's header, then its payload, with gaps
`define SOURCE(P) \
integer P``_j = 0, P``_k = 0, P``_state = 0; \
reg P``_htook = 1'b0, P``_ptook = 1'b0; \
always @(posedge clk) begin \
    P``_htook <= P``_hv && P``_hr; \
    P``_ptook <= P``_pv && P``_pr; \
end \
always @(negedge clk) begin \
    if (!rst) begin \
        if (P``_state == 0 && P``_j < N) begin \
            P``_hv = 1'b1; P``_mac = g_mac[P``_j]; P``_sip = g_sip[P``_j]; P``_dip = g_dip[P``_j]; \
            P``_sp = g_sp[P``_j]; P``_dp = g_dp[P``_j]; P``_state = 1; P``_k = 0; \
        end else if (P``_state == 1 && P``_htook) begin \
            P``_hv = 1'b0; P``_state = 2; \
        end \
        if (P``_state == 2) begin \
            if (P``_pv && P``_ptook) begin \
                P``_k = P``_k + 1; \
                if (P``_k == g_len[P``_j]) begin P``_j = P``_j + 1; P``_state = 0; end \
            end \
            if (P``_state == 2 && !(P``_pv && !P``_ptook)) begin \
                if ($unsigned($random(seed)) % 5 != 0) begin \
                    P``_pv = 1'b1; P``_pd = g_pay[g_off[P``_j] + P``_k]; \
                    P``_pl = (P``_k == g_len[P``_j] - 1); P``_pu = g_bad[P``_j] && (P``_k == g_len[P``_j] - 1); \
                end else P``_pv = 1'b0; \
            end \
        end \
        if (P``_state != 2 && !(P``_pv && !P``_ptook)) P``_pv = 1'b0; \
    end \
end

`SOURCE(o)
`SOURCE(h)

initial begin
    // the datagrams, and their checksums the RFC 768 way: pseudo header, header, payload
    for (i = 0; i < N; i = i + 1) begin
        g_sip[i] = $random(seed); g_dip[i] = $random(seed); g_sp[i] = $random(seed); g_dp[i] = $random(seed);
        g_mac[i] = {$random(seed), $random(seed)};
        g_len[i] = 1 + $unsigned($random(seed)) % 80;
        g_off[i] = total;
        g_bad[i] = ($unsigned($random(seed)) % 10) == 0;
        for (k = 0; k < g_len[i]; k = k + 1) g_pay[total + k] = $random(seed);
        acc = g_sip[i][31:16] + g_sip[i][15:0] + g_dip[i][31:16] + g_dip[i][15:0] + 16'h0011 + 2 * (8 + g_len[i]) +
              g_sp[i] + g_dp[i];
        for (k = 0; k < g_len[i]; k = k + 1) acc = acc + ((k % 2) ? g_pay[total + k] : {g_pay[total + k], 8'h00});
        while (acc[31:16] != 0) acc = acc[15:0] + acc[31:16];
        w = ~acc[15:0];
        g_sum[i] = w;
        total = total + g_len[i];
    end
    repeat (4) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    while (o_nh < N || h_nh < N || o_nb < total || h_nb < total) @(posedge clk);
    repeat (50) @(posedge clk);
    for (i = 0; i < N; i = i + 1) begin
        if (o_hdrs[i] !== h_hdrs[i]) begin
            mism = mism + 1;
            if (mism <= 6) $display("MISMATCH header %0d: ours %h, his %h", i, o_hdrs[i], h_hdrs[i]);
        end
        if (o_hdrs[i][15:0] !== g_sum[i] || o_hdrs[i][31:16] !== 8 + g_len[i]) begin
            wrong_sum = wrong_sum + 1;
            if (wrong_sum <= 6) $display("MISMATCH header %0d: checksum %h length %0d, expected %h and %0d",
                                         i, o_hdrs[i][15:0], o_hdrs[i][31:16], g_sum[i], 8 + g_len[i]);
        end
    end
    for (i = 0; i < total; i = i + 1)
        if (o_bytes[i] !== h_bytes[i]) begin
            mism = mism + 1;
            if (mism <= 6) $display("MISMATCH payload byte %0d: ours %h, his %h", i, o_bytes[i], h_bytes[i]);
        end
    $display("RESULT datagrams %0d, payload bytes %0d, checksums worked out here and wrong %0d, mismatches ours vs his %0d",
             N, total, wrong_sum, mism);
    if (mism == 0 && wrong_sum == 0 && o_nh == N && h_nh == N) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = C.args(__doc__, frames=1000, extra=(("--module", "rx", "rx, tx or gen"),))
    if a.module not in PIDS:
        sys.exit("--module is rx, tx or gen")
    pid = PIDS[a.module]
    if a.module == "rx":
        tb = TB_RX
        files = [("udp_ip_rx.v", C.ours(pid, a, a.bug)), ("udp_ip_rx_ref.v", C.theirs("udp_ip_rx", ["udp_ip_rx"]))]
    elif a.module == "tx":
        tb = TB_TX
        files = [("udp_ip_tx.v", C.ours(pid, a, a.bug)), ("udp_ip_tx_ref.v", C.theirs("udp_ip_tx", ["udp_ip_tx"]))]
    else:
        # ours on the learner's axis_fifo; his on verilog-axis's: compared datagram by datagram
        tb = TB_GEN
        files = [("memory.v", C.problem("07-memories").part("solution design")),
                 ("fifo_sync.v", C.problem("06-sync-fifo").part("solution design")),
                 ("axis_fifo.v", C.problem("07-axis-fifo").part("solution design")),
                 ("udp_checksum_gen.v", C.ours(pid, a, a.bug)),
                 ("axis_fifo_ref.v", C.theirs("axis_fifo", ["axis_fifo"], C.REF_AXIS)),
                 ("udp_checksum_gen_ref.v", C.theirs("udp_checksum_gen", ["udp_checksum_gen", "axis_fifo"])
                  .replace("always @* begin", "always_comb begin"))]   # see udp_stack.his_file
    tb = tb.replace("CHECK", CHECK).replace("SEED", str(a.seed)).replace("FRAMES", str(a.frames))
    ok = C.run(files + [("tb.v", tb)], a.sim, "udp_same_stream " + a.module, time_limit_ns=2_000_000_000)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
