`timescale 1ns / 1ps

module tb;

reg        clk         = 1'b0;
reg        rst         = 1'b0;
reg  [3:0] request     = 4'b0000;
reg  [3:0] acknowledge = 4'b0000;
wire [3:0] grant_ack, grant_req;
wire       valid_ack, valid_req;
wire [1:0] enc_ack, enc_req;

integer errors = 0;

// both blocking modes, round robin, highest index first
arbiter #(.PORTS(4), .ARB_TYPE_ROUND_ROBIN(1), .ARB_BLOCK(1), .ARB_BLOCK_ACK(1)) dut_ack (
    .clk(clk), .rst(rst), .request(request), .acknowledge(acknowledge),
    .grant(grant_ack), .grant_valid(valid_ack), .grant_encoded(enc_ack));
arbiter #(.PORTS(4), .ARB_TYPE_ROUND_ROBIN(1), .ARB_BLOCK(1), .ARB_BLOCK_ACK(0)) dut_req (
    .clk(clk), .rst(rst), .request(request), .acknowledge(acknowledge),
    .grant(grant_req), .grant_valid(valid_req), .grant_encoded(enc_req));

always #4 clk = ~clk;

task expect_ack;
    input [3:0] expected;
    begin
        @(negedge clk);
        if (grant_ack !== expected) begin
            $display("t=%0d ns: acknowledge mode: grant = %b, expected %b", $time, grant_ack, expected);
            errors = errors + 1;
        end
    end
endtask

task expect_req;
    input [3:0] expected;
    begin
        @(negedge clk);
        if (grant_req !== expected) begin
            $display("t=%0d ns: request mode: grant = %b, expected %b", $time, grant_req, expected);
            errors = errors + 1;
        end
    end
endtask

initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);
    @(negedge clk);
    rst = 1'b1;
    @(negedge clk);
    rst = 1'b0;

    // acknowledge mode: the grant stays with port 3 while it has not acknowledged,
    // which catches an arbiter that ignores ARB_BLOCK
    request = 4'b1100;
    expect_ack(4'b1000);
    expect_ack(4'b1000);
    // another port's acknowledge must not release it
    acknowledge = 4'b0100;
    expect_ack(4'b1000);
    acknowledge = 4'b0000;
    // port 3 dropping its request without acknowledging must not release it either
    request = 4'b0100;
    expect_ack(4'b1000);
    expect_ack(4'b1000);
    // port 3 acknowledges: on that edge the grant moves to port 2
    acknowledge = 4'b1000;
    expect_ack(4'b0100);
    acknowledge = 4'b0000;
    expect_ack(4'b0100);

    // request mode: port 3 holds while it requests; when it drops, port 2 must get the
    // grant even though port 2 is still asking (an arbiter that holds on any request does not move)
    rst = 1'b1;
    @(negedge clk);
    rst = 1'b0;
    request = 4'b1100;
    expect_req(4'b1000);
    expect_req(4'b1000);
    request = 4'b0100;
    expect_req(4'b0100);

    if (errors == 0) $display("TEST PASSED");
    else             $display("TEST FAILED: %0d errors", errors);
    $finish;
end

endmodule
