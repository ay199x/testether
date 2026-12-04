`timescale 1ns / 1ps

module tb;

reg        clk = 1'b0;
reg        rst = 1'b0;
reg        en  = 1'b0;
reg  [7:0] d   = 8'd0;
wire [7:0] q;

integer errors = 0;

reg_en dut (
    .clk(clk),
    .rst(rst),
    .en(en),
    .d(d),
    .q(q)
);

always #4 clk = ~clk;

task check;
    input [7:0] expected;
    begin
        if (q !== expected) begin
            $display("t=%0d ns: q = %h, expected %h", $time, q, expected);
            errors = errors + 1;
        end
    end
endtask

initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);

    // reset and enable together: reset must win
    @(negedge clk);
    rst = 1'b1;
    en  = 1'b1;
    d   = 8'hff;
    @(negedge clk);
    check(8'h00);

    // enable low: q holds 0 although d is a5
    rst = 1'b0;
    en  = 1'b0;
    d   = 8'ha5;
    @(negedge clk);
    check(8'h00);

    // enable high: q loads a5
    en = 1'b1;
    @(negedge clk);
    check(8'ha5);

    // a second value
    d = 8'h3c;
    @(negedge clk);
    check(8'h3c);

    // enable low again: q holds 3c while d moves on
    en = 1'b0;
    d  = 8'h77;
    @(negedge clk);
    check(8'h3c);
    @(negedge clk);
    check(8'h3c);

    // reset with enable low
    rst = 1'b1;
    @(negedge clk);
    check(8'h00);
    rst = 1'b0;

    if (errors == 0) $display("TEST PASSED");
    else             $display("TEST FAILED: %0d errors", errors);
    $finish;
end

endmodule
