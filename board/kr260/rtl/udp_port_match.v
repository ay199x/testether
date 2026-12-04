`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * Watches a frame stream and pulses match for one clock, one clock after the last byte of a
 * UDP port field has passed, when the frame is IPv4 without options, carries UDP, and that port
 * equals `port`. OFFSET 34 watches the source port, 36 the destination port. Because the pulse
 * comes a fixed number of bytes after the frame's first byte, and a frame's bytes pass one per
 * clock, it marks the frame's start as well as its first byte would, once that fixed distance
 * is taken off.
 */
module udp_port_match #(
    parameter OFFSET = 36
) (
    input  wire        clk,
    input  wire        rst,

    input  wire [15:0] port,

    input  wire [7:0]  tdata,
    input  wire        tvalid,
    input  wire        tlast,

    output wire        match
);

reg [5:0] ptr_reg = 6'd0, ptr_next;
reg ok_reg = 1'b0, ok_next;
reg [7:0] hi_reg = 8'd0, hi_next;
reg match_reg = 1'b0, match_next;

assign match = match_reg;

always @* begin
    ptr_next = ptr_reg;
    ok_next = ok_reg;
    hi_next = hi_reg;
    match_next = 1'b0;

    if (tvalid) begin
        if (ptr_reg != 6'd63) begin
            ptr_next = ptr_reg + 6'd1;
        end
        if (ptr_reg == 6'd0) ok_next = 1'b1;
        if (ptr_reg == 6'd12 && tdata != 8'h08) ok_next = 1'b0;
        if (ptr_reg == 6'd13 && tdata != 8'h00) ok_next = 1'b0;
        if (ptr_reg == 6'd14 && tdata != 8'h45) ok_next = 1'b0;
        if (ptr_reg == 6'd23 && tdata != 8'd17) ok_next = 1'b0;
        if (ptr_reg == OFFSET) hi_next = tdata;
        if (ptr_reg == OFFSET + 1) match_next = ok_reg && {hi_reg, tdata} == port && !tlast;
        if (tlast) begin
            ptr_next = 6'd0;
        end
    end
end

always @(posedge clk) begin
    ptr_reg <= ptr_next;
    ok_reg <= ok_next;
    hi_reg <= hi_next;
    match_reg <= match_next;

    if (rst) begin
        ptr_reg <= 6'd0;
        match_reg <= 1'b0;
    end
end

endmodule

`resetall
