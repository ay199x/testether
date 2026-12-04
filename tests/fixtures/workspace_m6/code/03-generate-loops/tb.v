`timescale 1ns / 1ps

module tb;

reg  [11:0] in12;
wire [11:0] out12;
reg  [7:0]  in8;
wire [7:0]  out8;
reg  [4:0]  in5;
wire [4:0]  out5;
reg  [0:0]  in1;
wire [0:0]  out1;

integer errors = 0;
integer i;

bit_reverse #(.WIDTH(12)) dut12 (.in(in12), .out(out12));
bit_reverse #(.WIDTH(8))  dut8  (.in(in8),  .out(out8));
bit_reverse #(.WIDTH(5))  dut5  (.in(in5),  .out(out5));
bit_reverse #(.WIDTH(1))  dut1  (.in(in1),  .out(out1));

// reverses the low w bits of v
function [11:0] rev;
    input [11:0] v;
    input integer w;
    integer k;
    begin
        rev = 12'd0;
        for (k = 0; k < w; k = k + 1)
            rev[k] = v[w - 1 - k];
    end
endfunction

task wrong;
    input integer w;
    input [11:0]  got;
    input [11:0]  want;
    input [11:0]  from;
    begin
        if (errors < 6)
            $display("WIDTH=%0d: in = %b, out = %b, expected %b", w, from, got, want);
        errors = errors + 1;
    end
endtask

initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);

    for (i = 0; i < 4096; i = i + 1) begin
        in12 = i;
        in8  = i;
        in5  = i;
        in1  = i;
        #1;
        if (out12 !== rev(in12, 12))
            wrong(12, out12, rev(in12, 12), in12);
        if ({4'd0, out8} !== rev({4'd0, in8}, 8))
            wrong(8, {4'd0, out8}, rev({4'd0, in8}, 8), {4'd0, in8});
        if ({7'd0, out5} !== rev({7'd0, in5}, 5))
            wrong(5, {7'd0, out5}, rev({7'd0, in5}, 5), {7'd0, in5});
        if ({11'd0, out1} !== rev({11'd0, in1}, 1))
            wrong(1, {11'd0, out1}, rev({11'd0, in1}, 1), {11'd0, in1});
    end

    if (errors == 0) $display("TEST PASSED");
    else             $display("TEST FAILED: %0d mismatches", errors);
    $finish;
end

endmodule
