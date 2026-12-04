`timescale 1ns / 1ps
// A device of known delay with one clock-domain crossing, for the latency lab's own check
// (tests/check_latency.py), not part of the course. fpga_core's pins: bytes come in on the PHY's
// receive clock, cross into the board's clock through a small FIFO whose write pointer crosses in
// Gray code through two flip-flops, and leave on the board's clock, which is also the transmit
// clock. The two clocks are a few ppm apart, so the crossing takes every phase in turn: the delay
// must spread over at most one clock, evenly.
//
// The delay, from the registers. T is the receive clock's period (8 ns and a few ppm), P0 the
// rising edge of phy_rx_clk that takes the low nibble of the frame's first preamble byte.
//   P0 + T        the FIFO takes the first byte, and the Gray write pointer moves
//   C1            the first rising edge of clk after P0 + T: wsync1 takes the pointer
//   C1 + 8        wsync2 has it
//   C1 + 16       the reader, idle, sees data: state 1, cnt 0
//   C1 + 16 + 8m  cnt was m - 1; at m = K - 2 (cnt = K - 3) state becomes 2: C1 + 8K
//   C1 + 8K + 8   in state 2 out_reg takes the first byte
//   C1 + 8K + 16  the testbench's rising edge takes its low nibble (set at the falling edge before)
// The SFD is the eighth byte: it comes in at P0 + 7T and goes out 7 clocks after the first byte,
// so first byte out minus first byte in = C1 + 8K + 72 - P0 - 7T = 8K + 24 + phi - 6(T - 8 ns),
// where phi = C1 - (P0 + T) lies in (0, 8 ns]. The lab must read values in that interval, spread
// evenly as phi takes every phase.
module kdelay_cdc_core #(
    parameter K = 16             // clocks of the reader's part, 3 or more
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
assign phy_tx_clk = clk;

// ---- receive clock: whole bytes into the FIFO ----
reg [3:0] lo = 4'd0, hi = 4'd0;
reg       dv_lo = 1'b0;
reg [7:0] mem [0:31];
reg [5:0] wptr = 6'd0, wgray = 6'd0;

always @(posedge phy_rx_clk) begin
    lo <= phy_rxd;
    dv_lo <= phy_rx_ctl;
end

always @(negedge phy_rx_clk) hi <= phy_rxd;

always @(posedge phy_rx_clk) begin
    if (dv_lo) begin
        mem[wptr[4:0]] <= {hi, lo};
        wptr <= wptr + 6'd1;
        wgray <= (wptr + 6'd1) ^ ((wptr + 6'd1) >> 1);
    end
end

// ---- board clock: the pointer crosses, then the bytes go out ----
reg [5:0] wsync1 = 6'd0, wsync2 = 6'd0;
reg [5:0] rptr = 6'd0;
reg [1:0] state = 2'd0;          // 0: idle, 1: wait, 2: send
integer   cnt = 0;
reg [7:0] out_reg = 8'd0;
reg       out_dv = 1'b0;

function [5:0] gray2bin(input [5:0] g);
    integer j;
    begin
        gray2bin[5] = g[5];
        for (j = 4; j >= 0; j = j - 1) gray2bin[j] = gray2bin[j + 1] ^ g[j];
    end
endfunction

always @(posedge clk) begin
    wsync1 <= wgray;
    wsync2 <= wsync1;
    case (state)
        2'd0: if (gray2bin(wsync2) != rptr) begin
            state <= 2'd1;
            cnt <= 0;
        end
        2'd1: begin
            cnt <= cnt + 1;
            if (cnt == K - 3) state <= 2'd2;
        end
        default: ;
    endcase
    if (state == 2'd2 && gray2bin(wsync2) != rptr) begin
        out_reg <= mem[rptr[4:0]];
        out_dv <= 1'b1;
        rptr <= rptr + 6'd1;
    end else if (state == 2'd2) begin
        out_dv <= 1'b0;
        state <= 2'd0;
    end else begin
        out_dv <= 1'b0;
    end
end

always @(negedge clk) begin
    phy_txd <= out_reg[3:0];
    phy_tx_ctl <= out_dv;
end

always @(posedge clk) phy_txd <= out_reg[7:4];

endmodule
