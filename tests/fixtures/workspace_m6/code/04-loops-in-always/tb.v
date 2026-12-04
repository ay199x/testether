`timescale 1ns / 1ps
module tb;
    reg [7:0] in = 8'h01;
    wire [3:0] count;
    popcount dut (.in(in), .count(count));
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, tb);
        #5;
        if (count !== 4'd1) $display("TEST FAILED: count of 01");
        else $display("TEST PASSED");
        $finish;
    end
endmodule
