#!/usr/bin/env python3
"""Two complete UDP stacks talking over GMII in one simulation (stage 9).

    python tests/interop/stack/udp_stack.py                    our stack and MAC against his
    python tests/interop/stack/udp_stack.py --mode ours_ours   our stack on both ends

Each end is eth_mac_1g_fifo, eth_axis_rx, eth_axis_tx and udp_complete with its checksum
generator on: ours (02:00:00:00:00:00, 192.168.1.128) and, at the other end, his or a second copy
of ours (02:00:00:00:00:01, 192.168.1.100). The two GMII ports are wired to each other, the two
transmit clocks 100 ppm apart, each logic clock faster than the wire. Neither end knows the
other's MAC address at the start, so the first datagram each way waits for an ARP exchange. Then
--frames datagrams of random size (1 to 1472 bytes) go each way at once, each sender keeping at
most --window datagrams on their way (4 by default; 0 for no limit). Without a limit, a burst of
short datagrams behind a long one fills his udp_checksum_gen's header FIFO, and his end then sends
a datagram whose header and payload do not belong together (see problem 9-05); the window keeps
the bench to the traffic both stacks are meant for. Every datagram must
arrive once, in order, with its addresses, ports, length and payload, and with a UDP checksum
that adds up (worked out here, over the pseudo header, the header and the payload).

--ours-dir DIR takes our stage 9 modules from DIR (udp_ip_rx.v, ..., udp_complete.v,
ip_arb_mux.v) instead of the problems, while those are being written. --bug N plants bug N of
problem 9-07 in our udp_complete.
"""
import os
import sys

import common as C

TB = r"""`timescale 1ns / 1fs

// one end of the link: a MAC with FIFOs, the Ethernet layer and the UDP/IPv4 stack
`define SIDE_PORTS \
    input  wire        rx_clk, tx_clk, logic_clk, rst, \
    input  wire [7:0]  gmii_rxd, \
    input  wire        gmii_rx_dv, gmii_rx_er, \
    output wire [7:0]  gmii_txd, \
    output wire        gmii_tx_en, gmii_tx_er, \
    input  wire [47:0] local_mac, \
    input  wire [31:0] local_ip, \
    input  wire        s_hv, \
    output wire        s_hr, \
    input  wire [31:0] s_dip, \
    input  wire [15:0] s_sp, s_dp, \
    input  wire [7:0]  s_pd, \
    input  wire        s_pv, s_pl, \
    output wire        s_pr, \
    output wire        m_hv, \
    output wire [31:0] m_sip, m_dip, \
    output wire [15:0] m_sp, m_dp, m_len, m_cs, \
    output wire [7:0]  m_pd, \
    output wire        m_pv, m_pl, m_pu, \
    output wire [7:0]  errs

module side_ours (`SIDE_PORTS);
wire [7:0] rx_tdata, tx_tdata, erx_pd, etx_pd;
wire rx_tvalid, rx_tready, rx_tlast, rx_tuser, tx_tvalid, tx_tready, tx_tlast, tx_tuser;
wire erx_hv, erx_hr, erx_pv, erx_pr, erx_pl, erx_pu, etx_hv, etx_hr, etx_pv, etx_pr, etx_pl, etx_pu;
wire [47:0] erx_dm, erx_sm, etx_dm, etx_sm;
wire [15:0] erx_ty, etx_ty;
eth_mac_1g_fifo mac (
    .rx_clk(rx_clk), .rx_rst(rst), .tx_clk(tx_clk), .tx_rst(rst), .logic_clk(logic_clk), .logic_rst(rst),
    .tx_axis_tdata(tx_tdata), .tx_axis_tvalid(tx_tvalid), .tx_axis_tready(tx_tready), .tx_axis_tlast(tx_tlast),
    .tx_axis_tuser(tx_tuser),
    .rx_axis_tdata(rx_tdata), .rx_axis_tvalid(rx_tvalid), .rx_axis_tready(rx_tready), .rx_axis_tlast(rx_tlast),
    .rx_axis_tuser(rx_tuser),
    .gmii_rxd(gmii_rxd), .gmii_rx_dv(gmii_rx_dv), .gmii_rx_er(gmii_rx_er),
    .gmii_txd(gmii_txd), .gmii_tx_en(gmii_tx_en), .gmii_tx_er(gmii_tx_er),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(errs[7]), .rx_error_bad_fcs(errs[6]), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1));
eth_axis_rx erx (.clk(logic_clk), .rst(rst),
    .s_axis_tdata(rx_tdata), .s_axis_tvalid(rx_tvalid), .s_axis_tready(rx_tready), .s_axis_tlast(rx_tlast), .s_axis_tuser(rx_tuser),
    .m_eth_hdr_valid(erx_hv), .m_eth_hdr_ready(erx_hr), .m_eth_dest_mac(erx_dm), .m_eth_src_mac(erx_sm), .m_eth_type(erx_ty),
    .m_eth_payload_axis_tdata(erx_pd), .m_eth_payload_axis_tvalid(erx_pv), .m_eth_payload_axis_tready(erx_pr),
    .m_eth_payload_axis_tlast(erx_pl), .m_eth_payload_axis_tuser(erx_pu),
    .busy(), .error_header_early_termination());
eth_axis_tx etx (.clk(logic_clk), .rst(rst),
    .s_eth_hdr_valid(etx_hv), .s_eth_hdr_ready(etx_hr), .s_eth_dest_mac(etx_dm), .s_eth_src_mac(etx_sm), .s_eth_type(etx_ty),
    .s_eth_payload_axis_tdata(etx_pd), .s_eth_payload_axis_tvalid(etx_pv), .s_eth_payload_axis_tready(etx_pr),
    .s_eth_payload_axis_tlast(etx_pl), .s_eth_payload_axis_tuser(etx_pu),
    .m_axis_tdata(tx_tdata), .m_axis_tvalid(tx_tvalid), .m_axis_tready(tx_tready), .m_axis_tlast(tx_tlast), .m_axis_tuser(tx_tuser),
    .busy());
`STACK(udp_complete, )
endmodule

module side_his (`SIDE_PORTS);
wire [7:0] rx_tdata, tx_tdata, erx_pd, etx_pd;
wire rx_tvalid, rx_tready, rx_tlast, rx_tuser, tx_tvalid, tx_tready, tx_tlast, tx_tuser;
wire erx_hv, erx_hr, erx_pv, erx_pr, erx_pl, erx_pu, etx_hv, etx_hr, etx_pv, etx_pr, etx_pl, etx_pu;
wire [47:0] erx_dm, erx_sm, etx_dm, etx_sm;
wire [15:0] erx_ty, etx_ty;
eth_mac_1g_fifo_ref mac (
    .rx_clk(rx_clk), .rx_rst(rst), .tx_clk(tx_clk), .tx_rst(rst), .logic_clk(logic_clk), .logic_rst(rst),
    .tx_axis_tdata(tx_tdata), .tx_axis_tkeep(1'b1), .tx_axis_tvalid(tx_tvalid), .tx_axis_tready(tx_tready),
    .tx_axis_tlast(tx_tlast), .tx_axis_tuser(tx_tuser),
    .rx_axis_tdata(rx_tdata), .rx_axis_tkeep(), .rx_axis_tvalid(rx_tvalid), .rx_axis_tready(rx_tready),
    .rx_axis_tlast(rx_tlast), .rx_axis_tuser(rx_tuser),
    .gmii_rxd(gmii_rxd), .gmii_rx_dv(gmii_rx_dv), .gmii_rx_er(gmii_rx_er),
    .gmii_txd(gmii_txd), .gmii_tx_en(gmii_tx_en), .gmii_tx_er(gmii_tx_er),
    .rx_clk_enable(1'b1), .tx_clk_enable(1'b1), .rx_mii_select(1'b0), .tx_mii_select(1'b0),
    .tx_error_underflow(), .tx_fifo_overflow(), .tx_fifo_bad_frame(), .tx_fifo_good_frame(),
    .rx_error_bad_frame(errs[7]), .rx_error_bad_fcs(errs[6]), .rx_fifo_overflow(), .rx_fifo_bad_frame(), .rx_fifo_good_frame(),
    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .cfg_rx_enable(1'b1));
eth_axis_rx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) erx (.clk(logic_clk), .rst(rst),
    .s_axis_tdata(rx_tdata), .s_axis_tkeep(1'b1), .s_axis_tvalid(rx_tvalid), .s_axis_tready(rx_tready), .s_axis_tlast(rx_tlast),
    .s_axis_tuser(rx_tuser),
    .m_eth_hdr_valid(erx_hv), .m_eth_hdr_ready(erx_hr), .m_eth_dest_mac(erx_dm), .m_eth_src_mac(erx_sm), .m_eth_type(erx_ty),
    .m_eth_payload_axis_tdata(erx_pd), .m_eth_payload_axis_tkeep(), .m_eth_payload_axis_tvalid(erx_pv),
    .m_eth_payload_axis_tready(erx_pr), .m_eth_payload_axis_tlast(erx_pl), .m_eth_payload_axis_tuser(erx_pu),
    .busy(), .error_header_early_termination());
eth_axis_tx_ref #(.DATA_WIDTH(8), .KEEP_ENABLE(0)) etx (.clk(logic_clk), .rst(rst),
    .s_eth_hdr_valid(etx_hv), .s_eth_hdr_ready(etx_hr), .s_eth_dest_mac(etx_dm), .s_eth_src_mac(etx_sm), .s_eth_type(etx_ty),
    .s_eth_payload_axis_tdata(etx_pd), .s_eth_payload_axis_tkeep(1'b1), .s_eth_payload_axis_tvalid(etx_pv),
    .s_eth_payload_axis_tready(etx_pr), .s_eth_payload_axis_tlast(etx_pl), .s_eth_payload_axis_tuser(etx_pu),
    .m_axis_tdata(tx_tdata), .m_axis_tkeep(), .m_axis_tvalid(tx_tvalid), .m_axis_tready(tx_tready), .m_axis_tlast(tx_tlast),
    .m_axis_tuser(tx_tuser), .busy());
`STACK(udp_complete_ref, )
endmodule

module tb;
localparam N = NFRAMES;
localparam WINDOW = NWINDOW;     // datagrams a sender may have on their way at once (0: no limit)
localparam [47:0] MAC_A = 48'h020000000000, MAC_B = 48'h020000000001;
localparam [31:0] IP_A = 32'hC0A80180, IP_B = 32'hC0A80164;
reg clk_a = 1'b0, clk_b = 1'b0, lclk_a = 1'b0, lclk_b = 1'b0, rst = 1'b1;
always #4      clk_a = ~clk_a;     // A's transmit clock, B's receive clock
always #4.0004 clk_b = ~clk_b;     // B's transmit clock, A's receive clock: 100 ppm slower
always #3.2    lclk_a = ~lclk_a;
always #3.5    lclk_b = ~lclk_b;

wire [7:0] txd_a, txd_b;
wire txen_a, txer_a, txen_b, txer_b;

// the two applications: prefix a_ and b_, same signals
`define APP(P) \
reg         P``_s_hv = 1'b0, P``_s_pv = 1'b0, P``_s_pl = 1'b0; \
reg  [7:0]  P``_s_pd = 8'd0; \
wire        P``_s_hr, P``_s_pr, P``_m_hv, P``_m_pv, P``_m_pl, P``_m_pu; \
wire [31:0] P``_m_sip, P``_m_dip; \
wire [15:0] P``_m_sp, P``_m_dp, P``_m_len, P``_m_cs; \
wire [7:0]  P``_m_pd;
`APP(a)
`APP(b)

`define SIDE_CONN(P, RXC, TXC, LC, RXD, RXDV, RXER, TXD, TXEN, TXER, MAC, IP, PEER) \
    .rx_clk(RXC), .tx_clk(TXC), .logic_clk(LC), .rst(rst), \
    .gmii_rxd(RXD), .gmii_rx_dv(RXDV), .gmii_rx_er(RXER), .gmii_txd(TXD), .gmii_tx_en(TXEN), .gmii_tx_er(TXER), \
    .local_mac(MAC), .local_ip(IP), \
    .s_hv(P``_s_hv), .s_hr(P``_s_hr), .s_dip(PEER), .s_sp(P``_sport), .s_dp(16'd1234), \
    .s_pd(P``_s_pd), .s_pv(P``_s_pv), .s_pl(P``_s_pl), .s_pr(P``_s_pr), \
    .m_hv(P``_m_hv), .m_sip(P``_m_sip), .m_dip(P``_m_dip), .m_sp(P``_m_sp), .m_dp(P``_m_dp), .m_len(P``_m_len), \
    .m_cs(P``_m_cs), .m_pd(P``_m_pd), .m_pv(P``_m_pv), .m_pl(P``_m_pl), .m_pu(P``_m_pu)

wire [15:0] a_sport = 16'd4000, b_sport = 16'd5000;
side_ours end_a (`SIDE_CONN(a, clk_b, clk_a, lclk_a, txd_b, txen_b, txer_b, txd_a, txen_a, txer_a, MAC_A, IP_A, IP_B));
SIDE_B end_b (`SIDE_CONN(b, clk_a, clk_b, lclk_b, txd_a, txen_a, txer_a, txd_b, txen_b, txer_b, MAC_B, IP_B, IP_A));

// the datagrams of each direction: lengths and bytes, made up front
integer    len_ab [0:N-1];
integer    len_ba [0:N-1];
integer    off_ab [0:N-1];
integer    off_ba [0:N-1];
reg [7:0]  pay_ab [0:N*1472];
reg [7:0]  pay_ba [0:N*1472];
integer    seed = SEED;
integer    i, k, tot_ab = 0, tot_ba = 0;
integer    mism = 0, sent_a = 0, sent_b = 0, got_a = 0, got_b = 0, bad_sum = 0;

`define SENDER(P, LEN, OFF, PAY, SENT, PEER_GOT) \
integer P``_k = 0, P``_state = 0; \
reg P``_htook = 1'b0, P``_ptook = 1'b0; \
always @(posedge lclk_``P) begin \
    P``_htook <= P``_s_hv && P``_s_hr; \
    P``_ptook <= P``_s_pv && P``_s_pr; \
end \
always @(negedge lclk_``P) begin \
    if (!rst) begin \
        if (P``_state == 0 && SENT < N && (WINDOW == 0 || SENT - PEER_GOT < WINDOW)) begin \
            P``_s_hv = 1'b1; P``_state = 1; P``_k = 0; \
        end else if (P``_state == 1 && P``_htook) begin \
            P``_s_hv = 1'b0; P``_state = 2; \
        end \
        if (P``_state == 2) begin \
            if (P``_s_pv && P``_ptook) begin \
                P``_k = P``_k + 1; \
                if (P``_k == LEN[SENT]) begin SENT = SENT + 1; P``_state = 0; end \
            end \
            if (P``_state == 2 && !(P``_s_pv && !P``_ptook)) begin \
                if ($unsigned($random(seed)) % 8 != 0) begin \
                    P``_s_pv = 1'b1; P``_s_pd = PAY[OFF[SENT] + P``_k]; P``_s_pl = (P``_k == LEN[SENT] - 1); \
                end else P``_s_pv = 1'b0; \
            end \
        end \
        if (P``_state != 2 && !(P``_s_pv && !P``_ptook)) P``_s_pv = 1'b0; \
    end \
end

`SENDER(a, len_ab, off_ab, pay_ab, sent_a, got_b)
`SENDER(b, len_ba, off_ba, pay_ba, sent_b, got_a)

// a receiver checks every datagram against the list of the other direction
`define RECEIVER(P, NAME, LEN, OFF, PAY, GOT, SIP, DIP, SPORT) \
integer P``_pos = 0; \
reg [31:0] P``_acc = 0; \
reg [15:0] P``_hlen = 0, P``_hcs = 0; \
reg P``_inhdr = 1'b0; \
always @(posedge lclk_``P) begin \
    if (!rst) begin \
        if (P``_m_hv) begin \
            if (GOT >= N) begin mism = mism + 1; $display("MISMATCH %s: a datagram more than was sent", NAME); end \
            else if (P``_m_sip !== SIP || P``_m_dip !== DIP || P``_m_sp !== SPORT || P``_m_dp !== 16'd1234 || \
                     P``_m_len !== 8 + LEN[GOT]) begin \
                mism = mism + 1; \
                if (mism <= 6) $display("MISMATCH %s datagram %0d: from %h:%0d to %h:%0d, length %0d (expected %0d)", \
                                        NAME, GOT, P``_m_sip, P``_m_sp, P``_m_dip, P``_m_dp, P``_m_len, 8 + LEN[GOT]); \
            end \
            P``_hlen = P``_m_len; P``_hcs = P``_m_cs; P``_pos = 0; \
            P``_acc = SIP[31:16] + SIP[15:0] + DIP[31:16] + DIP[15:0] + 16'h0011 + P``_m_len + \
                      P``_m_sp + P``_m_dp + P``_m_len + P``_m_cs; \
        end \
        if (P``_m_pv) begin \
            if (GOT < N && P``_m_pd !== PAY[OFF[GOT] + P``_pos]) begin \
                mism = mism + 1; \
                if (mism <= 6) $display("MISMATCH %s datagram %0d byte %0d: %h, expected %h", NAME, GOT, P``_pos, \
                                        P``_m_pd, PAY[OFF[GOT] + P``_pos]); \
            end \
            P``_acc = P``_acc + ((P``_pos % 2) ? P``_m_pd : {P``_m_pd, 8'h00}); \
            P``_pos = P``_pos + 1; \
            if (P``_m_pl) begin \
                if (P``_m_pu || (GOT < N && P``_pos != LEN[GOT])) begin \
                    mism = mism + 1; \
                    if (mism <= 6) $display("MISMATCH %s datagram %0d: %0d bytes, tuser %b", NAME, GOT, P``_pos, P``_m_pu); \
                end \
                while (P``_acc[31:16] != 0) P``_acc = P``_acc[15:0] + P``_acc[31:16]; \
                if (P``_acc[15:0] != 16'hFFFF && P``_hcs != 16'h0000) begin \
                    bad_sum = bad_sum + 1; \
                    if (bad_sum <= 6) $display("MISMATCH %s datagram %0d: the UDP checksum %h does not add up", NAME, GOT, P``_hcs); \
                end \
                GOT = GOT + 1; \
            end \
        end \
    end \
end

// B receives A's datagrams, A receives B's
`RECEIVER(b, "B", len_ab, off_ab, pay_ab, got_b, IP_A, IP_B, 16'd4000)
`RECEIVER(a, "A", len_ba, off_ba, pay_ba, got_a, IP_B, IP_A, 16'd5000)

initial begin
    for (i = 0; i < N; i = i + 1) begin
        len_ab[i] = 1 + $unsigned($random(seed)) % ((i % 10 == 9) ? 1472 : 300);
        len_ba[i] = 1 + $unsigned($random(seed)) % ((i % 10 == 4) ? 1472 : 300);
        off_ab[i] = tot_ab; off_ba[i] = tot_ba;
        for (k = 0; k < len_ab[i]; k = k + 1) pay_ab[tot_ab + k] = $random(seed);
        for (k = 0; k < len_ba[i]; k = k + 1) pay_ba[tot_ba + k] = $random(seed);
        tot_ab = tot_ab + len_ab[i]; tot_ba = tot_ba + len_ba[i];
    end
    repeat (20) @(posedge clk_a);
    rst = 1'b0;
    while ((got_a < N || got_b < N) && $time < 20000000) @(posedge clk_a);
    repeat (2000) @(posedge clk_a);
    $display("RESULT A (ours) to B (SIDE_NAME): %0d datagrams sent, %0d received (%0d bytes)", sent_a, got_b, tot_ab);
    $display("RESULT B (SIDE_NAME) to A (ours): %0d datagrams sent, %0d received (%0d bytes)", sent_b, got_a, tot_ba);
    $display("RESULT checksums that do not add up %0d, mismatches %0d", bad_sum, mism);
    if (mism == 0 && bad_sum == 0 && got_a == N && got_b == N) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""

STACK = r"""
`define STACK(MOD, X) \
MOD #(.ARP_REQUEST_RETRY_INTERVAL(20000), .ARP_REQUEST_TIMEOUT(60000)) stack (.clk(logic_clk), .rst(rst), \
    .s_eth_hdr_valid(erx_hv), .s_eth_hdr_ready(erx_hr), .s_eth_dest_mac(erx_dm), .s_eth_src_mac(erx_sm), .s_eth_type(erx_ty), \
    .s_eth_payload_axis_tdata(erx_pd), .s_eth_payload_axis_tvalid(erx_pv), .s_eth_payload_axis_tready(erx_pr), \
    .s_eth_payload_axis_tlast(erx_pl), .s_eth_payload_axis_tuser(erx_pu), \
    .m_eth_hdr_valid(etx_hv), .m_eth_hdr_ready(etx_hr), .m_eth_dest_mac(etx_dm), .m_eth_src_mac(etx_sm), .m_eth_type(etx_ty), \
    .m_eth_payload_axis_tdata(etx_pd), .m_eth_payload_axis_tvalid(etx_pv), .m_eth_payload_axis_tready(etx_pr), \
    .m_eth_payload_axis_tlast(etx_pl), .m_eth_payload_axis_tuser(etx_pu), \
    .s_ip_hdr_valid(1'b0), .s_ip_hdr_ready(), .s_ip_dscp(6'd0), .s_ip_ecn(2'd0), .s_ip_length(16'd0), .s_ip_ttl(8'd0), \
    .s_ip_protocol(8'd0), .s_ip_source_ip(32'd0), .s_ip_dest_ip(32'd0), .s_ip_payload_axis_tdata(8'd0), \
    .s_ip_payload_axis_tvalid(1'b0), .s_ip_payload_axis_tready(), .s_ip_payload_axis_tlast(1'b0), .s_ip_payload_axis_tuser(1'b0), \
    .m_ip_hdr_valid(), .m_ip_hdr_ready(1'b1), .m_ip_eth_dest_mac(), .m_ip_eth_src_mac(), .m_ip_eth_type(), .m_ip_version(), \
    .m_ip_ihl(), .m_ip_dscp(), .m_ip_ecn(), .m_ip_length(), .m_ip_identification(), .m_ip_flags(), .m_ip_fragment_offset(), \
    .m_ip_ttl(), .m_ip_protocol(), .m_ip_header_checksum(), .m_ip_source_ip(), .m_ip_dest_ip(), .m_ip_payload_axis_tdata(), \
    .m_ip_payload_axis_tvalid(), .m_ip_payload_axis_tready(1'b1), .m_ip_payload_axis_tlast(), .m_ip_payload_axis_tuser(), \
    .s_udp_hdr_valid(s_hv), .s_udp_hdr_ready(s_hr), .s_udp_ip_dscp(6'd0), .s_udp_ip_ecn(2'd0), .s_udp_ip_ttl(8'd64), \
    .s_udp_ip_source_ip(local_ip), .s_udp_ip_dest_ip(s_dip), .s_udp_source_port(s_sp), .s_udp_dest_port(s_dp), \
    .s_udp_length(16'd0), .s_udp_checksum(16'd0), \
    .s_udp_payload_axis_tdata(s_pd), .s_udp_payload_axis_tvalid(s_pv), .s_udp_payload_axis_tready(s_pr), \
    .s_udp_payload_axis_tlast(s_pl), .s_udp_payload_axis_tuser(1'b0), \
    .m_udp_hdr_valid(m_hv), .m_udp_hdr_ready(1'b1), .m_udp_eth_dest_mac(), .m_udp_eth_src_mac(), .m_udp_eth_type(), \
    .m_udp_ip_version(), .m_udp_ip_ihl(), .m_udp_ip_dscp(), .m_udp_ip_ecn(), .m_udp_ip_length(), .m_udp_ip_identification(), \
    .m_udp_ip_flags(), .m_udp_ip_fragment_offset(), .m_udp_ip_ttl(), .m_udp_ip_protocol(), .m_udp_ip_header_checksum(), \
    .m_udp_ip_source_ip(m_sip), .m_udp_ip_dest_ip(m_dip), .m_udp_source_port(m_sp), .m_udp_dest_port(m_dp), \
    .m_udp_length(m_len), .m_udp_checksum(m_cs), \
    .m_udp_payload_axis_tdata(m_pd), .m_udp_payload_axis_tvalid(m_pv), .m_udp_payload_axis_tready(1'b1), \
    .m_udp_payload_axis_tlast(m_pl), .m_udp_payload_axis_tuser(m_pu), \
    .ip_rx_busy(), .ip_tx_busy(), .udp_rx_busy(), .udp_tx_busy(), .ip_rx_error_header_early_termination(errs[0]), \
    .ip_rx_error_payload_early_termination(errs[1]), .ip_rx_error_invalid_header(errs[2]), .ip_rx_error_invalid_checksum(errs[3]), \
    .ip_tx_error_payload_early_termination(), .ip_tx_error_arp_failed(), .udp_rx_error_header_early_termination(errs[4]), \
    .udp_rx_error_payload_early_termination(errs[5]), .udp_tx_error_payload_early_termination(), \
    .local_mac(local_mac), .local_ip(local_ip), .gateway_ip(32'hC0A80101), .subnet_mask(32'hFFFFFF00), \
    .clear_arp_cache(1'b0));
"""

# our modules: file, problem
OURS = [("lfsr.v", "09-lfsr-full"), ("priority_encoder.v", "10-priority-encoder"), ("arbiter.v", "12-arbiter-block"),
        ("oc_add16.v", "13-ones-complement-add"), ("memory.v", "07-memories"), ("fifo_sync.v", "06-sync-fifo"),
        ("axis_fifo.v", "07-axis-fifo"),
        ("axis_gmii_rx.v", "05-axis-gmii-rx"), ("axis_gmii_tx.v", "07-axis-gmii-tx"), ("eth_mac_1g.v", "06-eth-mac-1g"),
        ("axis_async_fifo.v", "07-async-fifo-drop"), ("eth_mac_1g_fifo.v", "08-eth-mac-1g-fifo"),
        ("eth_axis_rx.v", "01-eth-axis-rx"), ("eth_axis_tx.v", "02-eth-axis-tx"), ("eth_demux2.v", "03-ethertype-demux"),
        ("eth_arb_mux.v", "04-eth-arb-mux"), ("ip_eth_rx.v", "04-ip-eth-rx-checks"), ("ip_eth_tx.v", "05-ip-eth-tx"),
        ("ip.v", "06-ip"), ("arp_eth_rx.v", "02-arp-eth-rx"), ("arp_eth_tx.v", "03-arp-eth-tx"),
        ("arp_cache.v", "04-arp-cache"), ("arp.v", "07-gateway"), ("ip_complete.v", "08-ip-complete"),
        ("udp_ip_rx.v", "02-udp-ip-rx"), ("udp_ip_tx.v", "03-udp-ip-tx"), ("udp_checksum_gen.v", "05-udp-checksum-gen"),
        ("udp.v", "06-udp"), ("udp_complete.v", "07-udp-complete")]
HIS_RTL = ["lfsr", "axis_gmii_rx", "axis_gmii_tx", "eth_mac_1g", "eth_mac_1g_fifo", "eth_axis_rx", "eth_axis_tx",
           "eth_arb_mux", "ip_arb_mux", "ip_complete", "ip", "ip_eth_rx", "ip_eth_tx", "arp", "arp_eth_rx", "arp_eth_tx",
           "arp_cache", "udp_complete", "udp", "udp_ip_rx", "udp_ip_tx", "udp_checksum_gen"]
HIS_AXIS = ["axis_async_fifo_adapter", "axis_async_fifo", "axis_adapter", "axis_fifo", "arbiter", "priority_encoder"]
RENAMES = HIS_RTL + HIS_AXIS + ["mac_ctrl_tx", "mac_ctrl_rx", "mac_pause_ctrl_tx", "mac_pause_ctrl_rx"]


def his_file(name, folder=None):
    """His file with its modules renamed. Icarus does not run an always @* block at time 0, only
    when one of its inputs changes; in udp_checksum_gen nothing the header FIFO's read block reads
    changes during reset, so under Icarus its read pointer loads an x at reset release. always_comb
    runs at time 0 (both simulators compile these files as SystemVerilog); the logic is the same."""
    text = C.theirs(name, RENAMES, folder)
    if name == "udp_checksum_gen":
        text = text.replace("always @* begin", "always_comb begin")
    return text


def main():
    a = C.args(__doc__, frames=200, extra=(("--mode", "ours_his", "ours_his or ours_ours"),
                                           ("--window", 4, "datagrams on their way at once per direction; 0: no limit"),
                                           ("--ours-dir", "", "our stage 9 modules from this folder")))
    if a.mode not in ("ours_his", "ours_ours"):
        sys.exit("--mode is ours_his or ours_ours")
    files = []
    for name, pid in OURS:
        path = os.path.join(a.ours_dir, name) if a.ours_dir else ""
        if pid == "07-udp-complete" and a.bug:
            files.append((name, C.ours(pid, a, a.bug)))
        elif path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                files.append((name, f.read()))
        else:
            files.append((name, C.problem(pid).part("solution design")))
    if a.ours_dir and os.path.exists(os.path.join(a.ours_dir, "ip_arb_mux.v")):
        with open(os.path.join(a.ours_dir, "ip_arb_mux.v"), encoding="utf-8") as f:
            files.append(("ip_arb_mux.v", f.read()))
    tb = STACK + TB
    if a.mode == "ours_his":
        for name in HIS_RTL:
            files.append((name + "_ref.v", his_file(name)))
        for name in HIS_AXIS:
            files.append((name + "_ref.v", his_file(name, C.REF_AXIS)))
        tb = tb.replace("SIDE_B", "side_his").replace("SIDE_NAME", "his")
    else:
        tb = tb.replace("SIDE_B", "side_ours").replace("SIDE_NAME", "ours")
        # side_his would need his files: leave it out
        i = tb.index("module side_his")
        j = tb.index("endmodule", i) + len("endmodule")
        tb = tb[:i] + tb[j:]
    tb = tb.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed)).replace("NWINDOW", str(a.window))
    ok = C.run(files + [("tb.v", tb)], a.sim, "udp_stack " + a.mode, time_limit_ns=30_000_000)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
