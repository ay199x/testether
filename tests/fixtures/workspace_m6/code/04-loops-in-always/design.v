`timescale 1ns / 1ps

module popcount #(
    parameter WIDTH  = 8,
    parameter CWIDTH = $clog2(WIDTH + 1)
) (
    input  wire [WIDTH-1:0]  in,
    output reg  [CWIDTH-1:0] count
);

integer i;

always @* begin
    count = 0;
    for (i = 0; i < WIDTH; i = i + 1)
        count = count + in[i];
end

endmodule
