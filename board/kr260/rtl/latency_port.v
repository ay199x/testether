`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * One RGMII port running fast_udp_echo with a latency meter and its report on UDP port 1235.
 *
 * GEN = 0: the meter times this port's own echoes: from the fast path's decision that a frame is
 * an echo request (at the frame's byte 41) to its echo (source port UDP_PORT, on the transmit
 * side). A datagram the core will not answer never starts a measurement.
 *
 * GEN = 1: the port is a traffic generator and stopwatch for another board or port, reached
 * through a cable. After reset it waits START_DELAY clocks, then sends datagrams of SMALL bytes
 * until one comes back (the first waits for ARP on both sides; the link may still be coming up),
 * clears the meters, and sends COUNT datagrams with SMALL payload bytes and COUNT with LARGE, one
 * at a time, to TARGET_IP:UDP_PORT, timing each from its own transmit side (source port
 * GEN_PORT) to the echo on its receive side (destination port GEN_PORT). The small and large runs
 * go to two meters: pages 0 to 31 and 32 to 63 of the report.
 *
 * Both taps are taken a fixed number of bytes after the start of a frame (udp_port_match), so
 * the difference of the two is the time from start of frame to start of frame, less a constant
 * that OFFSET adds back (in clocks, found in simulation against the pins).
 */
module latency_port #(
    parameter TARGET = "GENERIC",
    parameter [47:0] LOCAL_MAC = 48'h02_00_00_00_00_00,
    parameter [31:0] LOCAL_IP = {8'd192, 8'd168, 8'd1, 8'd128},
    parameter UDP_PORT = 1234,
    parameter REPORT_PORT = 1235,
    parameter GEN = 0,
    parameter GEN_PORT = 5001,
    parameter [31:0] TARGET_IP = {8'd192, 8'd168, 8'd1, 8'd128},
    parameter COUNT = 2000,
    parameter SMALL = 18,
    parameter LARGE = 1454,
    parameter START_DELAY = 250000000,
    parameter TIMEOUT = 125000,
    parameter OFFSET = 0
) (
    input  wire        clk,
    input  wire        clk90,      // clk 90 degrees later: the transmit clock pin
    input  wire        rst,

    output wire [7:0]  led,
    output wire        active,

    input  wire        phy_rx_clk,
    input  wire [3:0]  phy_rxd,
    input  wire        phy_rx_ctl,
    output wire        phy_tx_clk,
    output wire [3:0]  phy_txd,
    output wire        phy_tx_ctl
);

localparam [15:0] GEN_PORT16 = GEN_PORT;
localparam [15:0] UDP_PORT16 = UDP_PORT;
localparam [15:0] COUNT16 = COUNT;
localparam [15:0] SMALL16 = SMALL;
localparam [15:0] LARGE16 = LARGE;

wire m_udp_hdr_valid, m_udp_hdr_ready;
wire [31:0] m_udp_ip_source_ip;
wire [15:0] m_udp_source_port, m_udp_dest_port, m_udp_length;
wire [7:0] m_udp_payload_axis_tdata;
wire m_udp_payload_axis_tvalid, m_udp_payload_axis_tready, m_udp_payload_axis_tlast, m_udp_payload_axis_tuser;

wire s_udp_hdr_valid, s_udp_hdr_ready;
wire [31:0] s_udp_ip_dest_ip;
wire [15:0] s_udp_source_port, s_udp_dest_port, s_udp_length;
wire [7:0] s_udp_payload_axis_tdata;
wire s_udp_payload_axis_tvalid, s_udp_payload_axis_tready, s_udp_payload_axis_tlast, s_udp_payload_axis_tuser;

wire [7:0] tap_rx_tdata, tap_tx_tdata;
wire tap_rx_tvalid, tap_rx_tlast, tap_tx_tvalid, tap_tx_tlast, tap_echo_request;

fast_udp_echo #(
    .TARGET(TARGET),
    .USE_CLK90("TRUE"),
    .LOCAL_MAC(LOCAL_MAC),
    .LOCAL_IP(LOCAL_IP),
    .UDP_PORT(UDP_PORT)
)
core_inst (
    .clk(clk),
    .clk90(clk90),
    .rst(rst),
    .led(led),
    .phy_rx_clk(phy_rx_clk),
    .phy_rxd(phy_rxd),
    .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk),
    .phy_txd(phy_txd),
    .phy_tx_ctl(phy_tx_ctl),
    .phy_reset_n(),
    .m_udp_hdr_valid(m_udp_hdr_valid),
    .m_udp_hdr_ready(m_udp_hdr_ready),
    .m_udp_ip_source_ip(m_udp_ip_source_ip),
    .m_udp_source_port(m_udp_source_port),
    .m_udp_dest_port(m_udp_dest_port),
    .m_udp_length(m_udp_length),
    .m_udp_payload_axis_tdata(m_udp_payload_axis_tdata),
    .m_udp_payload_axis_tvalid(m_udp_payload_axis_tvalid),
    .m_udp_payload_axis_tready(m_udp_payload_axis_tready),
    .m_udp_payload_axis_tlast(m_udp_payload_axis_tlast),
    .m_udp_payload_axis_tuser(m_udp_payload_axis_tuser),
    .s_udp_hdr_valid(s_udp_hdr_valid),
    .s_udp_hdr_ready(s_udp_hdr_ready),
    .s_udp_ip_dest_ip(s_udp_ip_dest_ip),
    .s_udp_source_port(s_udp_source_port),
    .s_udp_dest_port(s_udp_dest_port),
    .s_udp_length(s_udp_length),
    .s_udp_payload_axis_tdata(s_udp_payload_axis_tdata),
    .s_udp_payload_axis_tvalid(s_udp_payload_axis_tvalid),
    .s_udp_payload_axis_tready(s_udp_payload_axis_tready),
    .s_udp_payload_axis_tlast(s_udp_payload_axis_tlast),
    .s_udp_payload_axis_tuser(s_udp_payload_axis_tuser),
    .tap_rx_tdata(tap_rx_tdata),
    .tap_rx_tvalid(tap_rx_tvalid),
    .tap_rx_tlast(tap_rx_tlast),
    .tap_tx_tdata(tap_tx_tdata),
    .tap_tx_tvalid(tap_tx_tvalid),
    .tap_tx_tlast(tap_tx_tlast),
    .tap_echo_request(tap_echo_request)
);

// the meters are busy while they clear their bins
wire a_busy, b_busy;

// the two time marks
wire mark_start, mark_stop, gen_mark;

udp_port_match #(
    .OFFSET(34)
)
start_match_inst (
    .clk(clk),
    .rst(rst),
    .port(GEN_PORT16),
    .tdata(tap_tx_tdata),
    .tvalid(tap_tx_tvalid),
    .tlast(tap_tx_tlast),
    .match(gen_mark)
);

assign mark_start = GEN ? gen_mark : tap_echo_request;

udp_port_match #(
    .OFFSET(GEN ? 36 : 34)
)
stop_match_inst (
    .clk(clk),
    .rst(rst),
    .port(GEN ? GEN_PORT16 : UDP_PORT16),
    .tdata(GEN ? tap_rx_tdata : tap_tx_tdata),
    .tvalid(GEN ? tap_rx_tvalid : tap_tx_tvalid),
    .tlast(GEN ? tap_rx_tlast : tap_tx_tlast),
    .match(mark_stop)
);

// the generator and its two runs
wire gen_busy, gen_flush;
wire [15:0] gen_sent, gen_lost;
reg run_reg = 1'b0;          // 0: the small run, 1: the large one
reg gen_start_reg = 1'b0;
reg [2:0] phase_reg = 3'd0;  // 0 waiting, 1 warming up, 2 clearing, 3 small run, 4 large run, 5 done
reg [15:0] gen_count_reg = 16'd1;
reg warm_clear_reg = 1'b0;
reg [31:0] delay_reg = 32'd0;
reg [15:0] lost_a_reg = 16'd0, lost_b_reg = 16'd0;

// toggles once per echo (or per request sent by the generator), for an LED in another clock
reg active_reg = 1'b0;
assign active = active_reg;

always @(posedge clk) begin
    if (GEN ? gen_start_reg || (gen_busy && mark_start) : mark_stop) begin
        active_reg <= !active_reg;
    end
end

always @(posedge clk) begin
    gen_start_reg <= 1'b0;
    warm_clear_reg <= 1'b0;
    if (GEN) begin
        case (phase_reg)
            3'd0: begin
                delay_reg <= delay_reg + 32'd1;
                if (delay_reg == START_DELAY) begin
                    run_reg <= 1'b0;
                    gen_count_reg <= 16'd1;
                    gen_start_reg <= 1'b1;
                    phase_reg <= 3'd1;
                end
            end
            3'd1: begin
                // one datagram at a time until one comes back
                if (!gen_busy && !gen_start_reg) begin
                    if (gen_lost == 16'd0) begin
                        warm_clear_reg <= 1'b1;
                        phase_reg <= 3'd2;
                    end else begin
                        gen_start_reg <= 1'b1;
                    end
                end
            end
            3'd2: begin
                if (!warm_clear_reg && !a_busy && !b_busy) begin
                    gen_count_reg <= COUNT16;
                    gen_start_reg <= 1'b1;
                    phase_reg <= 3'd3;
                end
            end
            3'd3: begin
                if (!gen_busy && !gen_start_reg) begin
                    lost_a_reg <= gen_lost;
                    run_reg <= 1'b1;
                    gen_start_reg <= 1'b1;
                    phase_reg <= 3'd4;
                end
            end
            3'd4: begin
                if (!gen_busy && !gen_start_reg) begin
                    lost_b_reg <= gen_lost;
                    phase_reg <= 3'd5;
                end
            end
            default: ;
        endcase
    end

    if (rst) begin
        run_reg <= 1'b0;
        gen_start_reg <= 1'b0;
        warm_clear_reg <= 1'b0;
        phase_reg <= 3'd0;
        gen_count_reg <= 16'd1;
        delay_reg <= 32'd0;
        lost_a_reg <= 16'd0;
        lost_b_reg <= 16'd0;
    end
end

// the meters: A for this port's echoes or the small run, B for the large run
wire [15:0] rep_rd_addr;
wire rep_clear;
wire [31:0] a_rd_data, b_rd_data, a_count, b_count, a_missed, b_missed;
wire [15:0] a_min, a_max, b_min, b_max;
wire use_b = GEN && rep_rd_addr[13];

latency_meter #(
    .TIME_WIDTH(16),
    .BIN_ADDR_WIDTH(13),
    .BIN_WIDTH(32),
    .STAMP_ADDR_WIDTH(4),
    .OFFSET(OFFSET)
)
meter_a_inst (
    .clk(clk),
    .rst(rst),
    .start(mark_start && !(GEN && run_reg)),
    .stop(mark_stop && !(GEN && run_reg)),
    .flush(gen_flush && !run_reg),
    .clear(rep_clear || warm_clear_reg),
    .busy(a_busy),
    .rd_addr(rep_rd_addr[12:0]),
    .rd_data(a_rd_data),
    .count(a_count),
    .min(a_min),
    .max(a_max),
    .missed(a_missed)
);

generate
if (GEN) begin : gen_side

    latency_meter #(
        .TIME_WIDTH(16),
        .BIN_ADDR_WIDTH(13),
        .BIN_WIDTH(32),
        .STAMP_ADDR_WIDTH(4),
        .OFFSET(OFFSET)
    )
    meter_b_inst (
        .clk(clk),
        .rst(rst),
        .start(mark_start && run_reg),
        .stop(mark_stop && run_reg),
        .flush(gen_flush && run_reg),
        .clear(rep_clear || warm_clear_reg),
        .busy(b_busy),
        .rd_addr(rep_rd_addr[12:0]),
        .rd_data(b_rd_data),
        .count(b_count),
        .min(b_min),
        .max(b_max),
        .missed(b_missed)
    );

end else begin : no_gen_side

    assign b_busy = 1'b0;
    assign b_rd_data = 32'd0;
    assign b_count = 32'd0;
    assign b_min = 16'd0;
    assign b_max = 16'd0;
    assign b_missed = 32'd0;

end
endgenerate

// reports and generator share the stack's transmit side; the generator only runs when asked
wire gen_hdr_valid, rep_hdr_valid;
wire [31:0] gen_ip, rep_ip;
wire [15:0] gen_sport, gen_dport, gen_len, rep_sport, rep_dport, rep_len;
wire [7:0] gen_tdata, rep_tdata;
wire gen_tvalid, gen_tlast, gen_tuser, rep_tvalid, rep_tlast, rep_tuser;
wire gen_owns = GEN && gen_busy;

latency_report #(
    .PORT(REPORT_PORT)
)
report_inst (
    .clk(clk),
    .rst(rst),
    .s_udp_hdr_valid(m_udp_hdr_valid),
    .s_udp_hdr_ready(m_udp_hdr_ready),
    .s_udp_ip_source_ip(m_udp_ip_source_ip),
    .s_udp_source_port(m_udp_source_port),
    .s_udp_dest_port(m_udp_dest_port),
    .s_udp_payload_axis_tdata(m_udp_payload_axis_tdata),
    .s_udp_payload_axis_tvalid(m_udp_payload_axis_tvalid),
    .s_udp_payload_axis_tready(m_udp_payload_axis_tready),
    .s_udp_payload_axis_tlast(m_udp_payload_axis_tlast),
    .m_udp_hdr_valid(rep_hdr_valid),
    .m_udp_hdr_ready(s_udp_hdr_ready && !gen_owns),
    .m_udp_ip_dest_ip(rep_ip),
    .m_udp_source_port(rep_sport),
    .m_udp_dest_port(rep_dport),
    .m_udp_length(rep_len),
    .m_udp_payload_axis_tdata(rep_tdata),
    .m_udp_payload_axis_tvalid(rep_tvalid),
    .m_udp_payload_axis_tready(s_udp_payload_axis_tready && !gen_owns),
    .m_udp_payload_axis_tlast(rep_tlast),
    .m_udp_payload_axis_tuser(rep_tuser),
    .rd_addr(rep_rd_addr),
    .rd_data(use_b ? b_rd_data : a_rd_data),
    .summary(use_b ? {b_count, 16'd0, b_min, 16'd0, b_max, b_missed + lost_b_reg}
                   : {a_count, 16'd0, a_min, 16'd0, a_max, a_missed + (GEN ? lost_a_reg : 16'd0)}),
    .clear(rep_clear),
    .busy(a_busy || b_busy)
);

generate
if (GEN) begin : gen_inst_side

    latency_gen #(
        .SRC_PORT(GEN_PORT),
        .DEST_PORT(UDP_PORT),
        .TIMEOUT(TIMEOUT)
    )
    gen_inst (
        .clk(clk),
        .rst(rst),
        .start(gen_start_reg),
        .count(gen_count_reg),
        .length(run_reg ? LARGE16 : SMALL16),
        .dest_ip(TARGET_IP),
        .echo(mark_stop),
        .busy(gen_busy),
        .sent(gen_sent),
        .lost(gen_lost),
        .flush(gen_flush),
        .m_udp_hdr_valid(gen_hdr_valid),
        .m_udp_hdr_ready(s_udp_hdr_ready && gen_owns),
        .m_udp_ip_dest_ip(gen_ip),
        .m_udp_source_port(gen_sport),
        .m_udp_dest_port(gen_dport),
        .m_udp_length(gen_len),
        .m_udp_payload_axis_tdata(gen_tdata),
        .m_udp_payload_axis_tvalid(gen_tvalid),
        .m_udp_payload_axis_tready(s_udp_payload_axis_tready && gen_owns),
        .m_udp_payload_axis_tlast(gen_tlast),
        .m_udp_payload_axis_tuser(gen_tuser)
    );

end else begin : no_gen_inst_side

    assign gen_busy = 1'b0;
    assign gen_flush = 1'b0;
    assign gen_sent = 16'd0;
    assign gen_lost = 16'd0;
    assign gen_hdr_valid = 1'b0;
    assign gen_ip = 32'd0;
    assign gen_sport = 16'd0;
    assign gen_dport = 16'd0;
    assign gen_len = 16'd0;
    assign gen_tdata = 8'd0;
    assign gen_tvalid = 1'b0;
    assign gen_tlast = 1'b0;
    assign gen_tuser = 1'b0;

end
endgenerate

assign s_udp_hdr_valid = gen_owns ? gen_hdr_valid : rep_hdr_valid;
assign s_udp_ip_dest_ip = gen_owns ? gen_ip : rep_ip;
assign s_udp_source_port = gen_owns ? gen_sport : rep_sport;
assign s_udp_dest_port = gen_owns ? gen_dport : rep_dport;
assign s_udp_length = gen_owns ? gen_len : rep_len;
assign s_udp_payload_axis_tdata = gen_owns ? gen_tdata : rep_tdata;
assign s_udp_payload_axis_tvalid = gen_owns ? gen_tvalid : rep_tvalid;
assign s_udp_payload_axis_tlast = gen_owns ? gen_tlast : rep_tlast;
assign s_udp_payload_axis_tuser = gen_owns ? gen_tuser : rep_tuser;

endmodule

`resetall
