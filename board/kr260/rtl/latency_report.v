`resetall
`timescale 1ns / 1ps
`default_nettype none

// Answers a datagram to PORT with a latency meter's counters. Request payload: 'R' and a page
// number reads that page, 'C' clears the meters first and then reads page 0. Reply payload,
// 1040 bytes, every number big-endian: count, minimum, maximum and missed (four 32-bit words,
// from `summary`), then the 256 bins of the page, 32 bits each. Datagrams to other ports are
// taken and dropped.
module latency_report #(
    parameter PORT = 1235
) (
    input  wire         clk,
    input  wire         rst,

    input  wire         s_udp_hdr_valid,
    output wire         s_udp_hdr_ready,
    input  wire [31:0]  s_udp_ip_source_ip,
    input  wire [15:0]  s_udp_source_port,
    input  wire [15:0]  s_udp_dest_port,
    input  wire [7:0]   s_udp_payload_axis_tdata,
    input  wire         s_udp_payload_axis_tvalid,
    output wire         s_udp_payload_axis_tready,
    input  wire         s_udp_payload_axis_tlast,

    output wire         m_udp_hdr_valid,
    input  wire         m_udp_hdr_ready,
    output wire [31:0]  m_udp_ip_dest_ip,
    output wire [15:0]  m_udp_source_port,
    output wire [15:0]  m_udp_dest_port,
    output wire [15:0]  m_udp_length,
    output wire [7:0]   m_udp_payload_axis_tdata,
    output wire         m_udp_payload_axis_tvalid,
    input  wire         m_udp_payload_axis_tready,
    output wire         m_udp_payload_axis_tlast,
    output wire         m_udp_payload_axis_tuser,

    // {page, bin}: the bin's count comes back on rd_data one clock later
    output wire [15:0]  rd_addr,
    input  wire [31:0]  rd_data,
    // {count, minimum, maximum, missed} of the meter that page belongs to
    input  wire [127:0] summary,
    output wire         clear,
    input  wire         busy
);

localparam [2:0]
    STATE_IDLE = 3'd0,
    STATE_READ = 3'd1,
    STATE_CLEAR = 3'd2,
    STATE_WAIT = 3'd3,
    STATE_HEADER = 3'd4,
    STATE_SEND = 3'd5;

localparam [7:0] CMD_CLEAR = 8'h43;

reg [2:0] state_reg = STATE_IDLE, state_next;
reg [31:0] ip_reg = 32'd0, ip_next;
reg [15:0] port_reg = 16'd0, port_next;
reg match_reg = 1'b0, match_next;
reg [7:0] cmd_reg = 8'd0, cmd_next;
reg [7:0] page_reg = 8'd0, page_next;
reg [10:0] ptr_reg = 11'd0, ptr_next;
reg [7:0] bin_reg = 8'd0, bin_next;
reg [31:0] word_reg = 32'd0, word_next;
reg clear_reg = 1'b0, clear_next;

reg hdr_ready, payload_ready, hdr_valid, tvalid;
reg [7:0] tdata;
wire [1:0] lane = ptr_reg[1:0];   // byte of the word: the bins start at byte 16

assign s_udp_hdr_ready = hdr_ready;
assign s_udp_payload_axis_tready = payload_ready;
assign m_udp_hdr_valid = hdr_valid;
assign m_udp_ip_dest_ip = ip_reg;
assign m_udp_source_port = PORT;
assign m_udp_dest_port = port_reg;
assign m_udp_length = 16'd1048;
assign m_udp_payload_axis_tdata = tdata;
assign m_udp_payload_axis_tvalid = tvalid;
assign m_udp_payload_axis_tlast = ptr_reg == 11'd1039;
assign m_udp_payload_axis_tuser = 1'b0;
assign rd_addr = {page_reg, bin_reg};
assign clear = clear_reg;

always @* begin
    state_next = state_reg;
    ip_next = ip_reg;
    port_next = port_reg;
    match_next = match_reg;
    cmd_next = cmd_reg;
    page_next = page_reg;
    ptr_next = ptr_reg;
    bin_next = bin_reg;
    word_next = word_reg;
    clear_next = 1'b0;
    hdr_ready = 1'b0;
    payload_ready = 1'b0;
    hdr_valid = 1'b0;
    tvalid = 1'b0;
    tdata = ptr_reg < 11'd16 ? summary[127 - 8 * ptr_reg[3:0] -: 8] : word_reg[31 - 8 * lane -: 8];

    case (state_reg)
        STATE_IDLE: begin
            hdr_ready = 1'b1;
            if (s_udp_hdr_valid) begin
                ip_next = s_udp_ip_source_ip;
                port_next = s_udp_source_port;
                match_next = s_udp_dest_port == PORT;
                cmd_next = 8'd0;
                page_next = 8'd0;
                ptr_next = 11'd0;
                state_next = STATE_READ;
            end
        end
        STATE_READ: begin
            payload_ready = 1'b1;
            if (s_udp_payload_axis_tvalid) begin
                ptr_next = ptr_reg + 11'd1;
                if (ptr_reg == 11'd0) cmd_next = s_udp_payload_axis_tdata;
                if (ptr_reg == 11'd1) page_next = s_udp_payload_axis_tdata;
                if (s_udp_payload_axis_tlast) begin
                    if (!match_reg) begin
                        state_next = STATE_IDLE;
                    end else if (cmd_next == CMD_CLEAR) begin
                        page_next = 8'd0;
                        state_next = STATE_CLEAR;
                    end else begin
                        state_next = STATE_HEADER;
                    end
                end
            end
        end
        STATE_CLEAR: begin
            clear_next = 1'b1;
            state_next = STATE_WAIT;
        end
        STATE_WAIT: begin
            // busy rises the clock after clear and falls when every bin is zero
            if (!busy && !clear_reg) begin
                state_next = STATE_HEADER;
            end
        end
        STATE_HEADER: begin
            hdr_valid = 1'b1;
            ptr_next = 11'd0;
            bin_next = 8'd0;
            if (m_udp_hdr_ready) begin
                state_next = STATE_SEND;
            end
        end
        STATE_SEND: begin
            tvalid = 1'b1;
            if (m_udp_payload_axis_tready) begin
                ptr_next = ptr_reg + 11'd1;
                // rd_data holds bin_reg's count: take it as the next word, and ask for the bin after
                if (ptr_reg == 11'd15 || (ptr_reg >= 11'd16 && lane == 2'd3)) begin
                    word_next = rd_data;
                    bin_next = bin_reg + 8'd1;
                end
                if (ptr_reg == 11'd1039) begin
                    state_next = STATE_IDLE;
                end
            end
        end
        default: begin
            state_next = STATE_IDLE;
        end
    endcase
end

always @(posedge clk) begin
    state_reg <= state_next;
    ip_reg <= ip_next;
    port_reg <= port_next;
    match_reg <= match_next;
    cmd_reg <= cmd_next;
    page_reg <= page_next;
    ptr_reg <= ptr_next;
    bin_reg <= bin_next;
    word_reg <= word_next;
    clear_reg <= clear_next;

    if (rst) begin
        state_reg <= STATE_IDLE;
        clear_reg <= 1'b0;
    end
end

endmodule

`resetall
