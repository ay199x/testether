`timescale 1ns / 1ps

module counter #(
    parameter MAX   = 9,
    parameter WIDTH = $clog2(MAX + 1)
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    output reg  [WIDTH-1:0] count,
    output wire             wrap
);

assign wrap = en && (count == MAX + 1);

always @(posedge clk) begin
    if (rst)
        count <= 0;
    else if (en) begin
        if (count == MAX + 1)
            count <= 0;
        else
            count <= count + 1;
    end
end

endmodule
