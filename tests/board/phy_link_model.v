`timescale 1ns / 1ps

// Simulation only: one direction of two PHYs and the cable between them. Bytes leave one FPGA's
// RGMII transmit pins (sampled on the clock pin delayed by TX_DELAY ns: 0 for a PHY with its
// transmit delay off, as on the KR260 builds) and come out of the other PHY's receive pins LATENCY clocks later,
// on that PHY's own receive clock, each nibble set up 2 ns before the edge that samples it (the
// PHY's receive delay on). Idle bytes are carried as idle, so the gaps between frames stay.
module phy_link_model #(
    parameter LATENCY = 24,
    parameter TX_DELAY = 0
) (
    input  wire       tx_clk,     // the sending FPGA's transmit clock pin
    input  wire [3:0] txd,
    input  wire       tx_ctl,
    input  wire       rx_clk,     // the receiving PHY's clock
    output reg  [3:0] rxd = 4'd0,
    output reg        rx_ctl = 1'b0
);

wire tx_clk_d;
assign #(TX_DELAY) tx_clk_d = tx_clk;

reg [8:0] ring [0:255];
reg [7:0] wr = 8'd0, rd = 8'd0;
reg [3:0] lo;
reg       en_lo;
integer   i;

initial for (i = 0; i < 256; i = i + 1) ring[i] = 9'd0;

always @(posedge tx_clk_d) begin
    lo <= txd;
    en_lo <= tx_ctl;
end

always @(negedge tx_clk_d) begin
    ring[wr] <= {en_lo, txd, lo};
    wr <= wr + 8'd1;
end

// the far side, LATENCY entries behind
reg started = 1'b0;
reg [8:0] cur = 9'd0;
always @(negedge rx_clk) begin
    if (!started && (wr - rd) >= LATENCY) started = 1'b1;
    if (started) begin
        cur = ring[rd];
        rd = rd + 8'd1;
    end else begin
        cur = 9'd0;
    end
    #2 rxd = cur[3:0];
    rx_ctl = cur[8];
end
always @(posedge rx_clk) begin
    #2 rxd = cur[7:4];
    rx_ctl = cur[8];
end

endmodule
