`resetall
`timescale 1ns / 1ps
`default_nettype none

module priority_encoder #(
    parameter WIDTH = 4,
    parameter LSB_HIGH_PRIORITY = 0
) (
    input  wire [WIDTH-1:0]         input_unencoded,
    output wire                     output_valid,
    output wire [$clog2(WIDTH)-1:0] output_encoded,
    output wire [WIDTH-1:0]         output_unencoded
);

reg                     valid;
reg [$clog2(WIDTH)-1:0] index;

integer i;

always @* begin
    valid = 1'b0;
    index = 0;
    if (LSB_HIGH_PRIORITY) begin
        // walk down: the last set bit seen is the lowest
        for (i = WIDTH-1; i >= 0; i = i - 1) begin
            if (input_unencoded[i]) begin
                valid = 1'b1;
                index = i;
            end
        end
    end else begin
        // walk up: the last set bit seen is the highest
        for (i = 0; i < WIDTH; i = i + 1) begin
            if (input_unencoded[i]) begin
                valid = 1'b1;
                index = i;
            end
        end
    end
end

assign output_valid = valid;
assign output_encoded = index;
assign output_unencoded = {{WIDTH-1{1'b0}}, 1'b1} << index;

endmodule

`resetall
