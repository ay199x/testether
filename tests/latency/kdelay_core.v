`timescale 1ns / 1ps
// A device of known delay, for the latency lab's own check (tests/check_latency.py), not part
// of the course. It has fpga_core's pins and one clock for everything, the PHY's receive clock,
// which it also sends back as the transmit clock. Every byte leaves exactly K clocks after it came
// in, so the lab must read K x 8 ns for every frame, first byte or last.
//
// Why K clocks, from the registers (P0 is the rising edge that takes a byte's low nibble):
//   P0          lo, dv_lo take the low nibble;  P0 + 4 ns: hi takes the high nibble
//   P0 + 8      line[0] takes the whole byte (the right-hand side still sees this byte's lo and hi)
//   P0 + 8j     line[j-1] holds it, until P0 + 8(j+1)
//   so line[K-2] holds it from P0 + 8(K-1) to P0 + 8K
//   P0 + 8K - 4 (falling edge) phy_txd takes its low nibble, phy_tx_ctl its dv
//   P0 + 8K     the testbench's rising edge takes that low nibble: the byte is out, K clocks on
//               (at the same edge phy_txd takes the high nibble, from the same line[K-2])
//
// mid_rxd and mid_rx_dv show the byte in line[J], as a GMII link inside the device, for the check
// of the lab's link monitor. line[J] holds the byte from P0 + 8(J+1) to P0 + 8(J+2), so the rising
// edge that takes it from there is P0 + 8(J+2): the part before the link is 8(J+2) ns and the part
// after it 8(K-J-2) ns, for every frame.
module kdelay_core #(
    parameter K = 16,            // clocks from in to out, 2 or more
    parameter J = (K - 2) / 2    // the stage the inner link shows, 0 to K-2
) (
    input  wire       clk,
    input  wire       clk90,
    input  wire       rst,
    output wire [7:0] led,
    input  wire       phy_rx_clk,
    input  wire [3:0] phy_rxd,
    input  wire       phy_rx_ctl,
    output wire       phy_tx_clk,
    output reg  [3:0] phy_txd = 4'd0,
    output reg        phy_tx_ctl = 1'b0,
    output wire       phy_reset_n
);

assign led = 8'd0;
assign phy_reset_n = 1'b1;
assign phy_tx_clk = phy_rx_clk;

reg [3:0] lo = 4'd0, hi = 4'd0;
reg       dv_lo = 1'b0;
reg [8:0] line [0:K-2];
integer i;

initial for (i = 0; i <= K - 2; i = i + 1) line[i] = 9'd0;

always @(posedge phy_rx_clk) begin
    lo <= phy_rxd;
    dv_lo <= phy_rx_ctl;
end

always @(negedge phy_rx_clk) hi <= phy_rxd;

always @(posedge phy_rx_clk) begin
    line[0] <= {dv_lo, hi, lo};
    for (i = 1; i <= K - 2; i = i + 1) line[i] <= line[i - 1];
end

always @(negedge phy_rx_clk) begin
    phy_txd <= line[K - 2][3:0];
    phy_tx_ctl <= line[K - 2][8];
end

always @(posedge phy_rx_clk) phy_txd <= line[K - 2][7:4];

wire [7:0] mid_rxd = line[J][7:0];
wire       mid_rx_dv = line[J][8];

endmodule
