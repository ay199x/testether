`resetall
`timescale 1ns / 1ps
`default_nettype none

module arbiter #(
    parameter PORTS = 4,
    parameter ARB_TYPE_ROUND_ROBIN = 0,
    parameter ARB_LSB_HIGH_PRIORITY = 0
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire [PORTS-1:0]         request,
    input  wire [PORTS-1:0]         acknowledge,
    output wire [PORTS-1:0]         grant,
    output wire                     grant_valid,
    output wire [$clog2(PORTS)-1:0] grant_encoded
);

reg [PORTS-1:0]         grant_reg = 0,         grant_next;
reg                     grant_valid_reg = 0,   grant_valid_next;
reg [$clog2(PORTS)-1:0] grant_encoded_reg = 0, grant_encoded_next;
reg [PORTS-1:0]         mask_reg = 0,          mask_next;

assign grant = grant_reg;
assign grant_valid = grant_valid_reg;
assign grant_encoded = grant_encoded_reg;

// every request
wire                     request_valid;
wire [$clog2(PORTS)-1:0] request_index;
wire [PORTS-1:0]         request_mask;

priority_encoder #(
    .WIDTH(PORTS),
    .LSB_HIGH_PRIORITY(ARB_LSB_HIGH_PRIORITY)
)
priority_encoder_inst (
    .input_unencoded(request),
    .output_valid(request_valid),
    .output_encoded(request_index),
    .output_unencoded(request_mask)
);

// only the requests after the last winner
wire                     masked_request_valid;
wire [$clog2(PORTS)-1:0] masked_request_index;
wire [PORTS-1:0]         masked_request_mask;

priority_encoder #(
    .WIDTH(PORTS),
    .LSB_HIGH_PRIORITY(ARB_LSB_HIGH_PRIORITY)
)
priority_encoder_masked (
    .input_unencoded(request & mask_reg),
    .output_valid(masked_request_valid),
    .output_encoded(masked_request_index),
    .output_unencoded(masked_request_mask)
);

always @* begin
    grant_next = 0;
    grant_valid_next = 0;
    grant_encoded_next = 0;
    mask_next = mask_reg;

    if (ARB_TYPE_ROUND_ROBIN && masked_request_valid) begin
        // round robin: a port after the last winner is asking
        grant_valid_next = 1'b1;
        grant_next = masked_request_mask;
        grant_encoded_next = masked_request_index;
        if (ARB_LSB_HIGH_PRIORITY) begin
            mask_next = {PORTS{1'b1}} << (masked_request_index + 1);
        end else begin
            mask_next = {PORTS{1'b1}} >> (PORTS - masked_request_index);
        end
    end else if (request_valid) begin
        // fixed priority, or a new round of round robin
        grant_valid_next = 1'b1;
        grant_next = request_mask;
        grant_encoded_next = request_index;
        if (ARB_LSB_HIGH_PRIORITY) begin
            mask_next = {PORTS{1'b1}} << (request_index + 1);
        end else begin
            mask_next = {PORTS{1'b1}} >> (PORTS - request_index);
        end
    end
end

always @(posedge clk) begin
    grant_reg <= grant_next;
    grant_valid_reg <= grant_valid_next;
    grant_encoded_reg <= grant_encoded_next;
    mask_reg <= mask_next;

    if (rst) begin
        grant_reg <= 0;
        grant_valid_reg <= 0;
        grant_encoded_reg <= 0;
        mask_reg <= 0;
    end
end

endmodule

`resetall
