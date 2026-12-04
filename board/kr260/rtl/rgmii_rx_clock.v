`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * A PHY's 125 MHz receive clock through an MMCM: clk at 0 degrees, through the global buffer
 * that is also the MMCM's feedback, so that the clock reaches the input flip-flops (the IDDRs of
 * rgmii_phy_if) at about the time it reaches the pin, and clk90, the same 90 degrees later, for a
 * core whose transmitter runs on the receive clock (USE_CLK90 = "TRUE": the FPGA centres the
 * transmit clock, the PHY adds no transmit delay).
 *
 * The receive clock only runs at 125 MHz while the link is up at 1000 Mb/s. locked is low
 * while it does not; a watchdog on the board's own clock resets the MMCM as soon as it loses
 * lock and again every 17 ms until it locks, so that it locks again once the link comes back.
 */
module rgmii_rx_clock (
    input  wire clk_in,       // the receive clock pin, from its input buffer

    input  wire sys_clk,      // the board's own clock, for the watchdog
    input  wire sys_rst,

    output wire clk,
    output wire clk90,
    output wire locked        // asynchronous: synchronise before use
);

wire mmcm_fb_out, mmcm_clk90;
reg mmcm_rst_reg = 1'b1;

// 125 MHz x 8 = 1000 MHz in the MMCM, / 8 = 125 MHz (board/kr260/rgmii.tcl says how timing analysis
// takes the 90 degrees)
MMCME4_ADV #(
    .BANDWIDTH("OPTIMIZED"),
    .COMPENSATION("AUTO"),
    .STARTUP_WAIT("FALSE"),
    .CLKIN1_PERIOD(8.0),
    .DIVCLK_DIVIDE(1),
    .CLKFBOUT_MULT_F(8.0),
    .CLKFBOUT_PHASE(0.0),
    .CLKOUT0_DIVIDE_F(8.0),
    .CLKOUT0_PHASE(90.0),
    .CLKOUT0_DUTY_CYCLE(0.5)
)
mmcm_inst (
    .CLKIN1(clk_in),
    .CLKIN2(1'b0),
    .CLKINSEL(1'b1),
    .CLKFBIN(clk),
    .CLKFBOUT(mmcm_fb_out),
    .CLKFBOUTB(),
    .CLKOUT0(mmcm_clk90),
    .CLKOUT0B(),
    .CLKOUT1(),
    .CLKOUT1B(),
    .CLKOUT2(),
    .CLKOUT2B(),
    .CLKOUT3(),
    .CLKOUT3B(),
    .CLKOUT4(),
    .CLKOUT5(),
    .CLKOUT6(),
    .LOCKED(locked),
    .PWRDWN(1'b0),
    .RST(mmcm_rst_reg),
    .DADDR(7'd0),
    .DCLK(1'b0),
    .DEN(1'b0),
    .DI(16'd0),
    .DWE(1'b0),
    .DO(),
    .DRDY(),
    .PSCLK(1'b0),
    .PSEN(1'b0),
    .PSINCDEC(1'b0),
    .PSDONE(),
    .CDDCREQ(1'b0),
    .CDDCDONE(),
    .CLKFBSTOPPED(),
    .CLKINSTOPPED()
);

BUFG clk_bufg_inst (.I(mmcm_fb_out), .O(clk));
BUFG clk90_bufg_inst (.I(mmcm_clk90), .O(clk90));

// the watchdog: LOCKED into the board's clock; without lock, a reset pulse of 16 cycles at once
// and of 32 cycles every 2^21 cycles
(* ASYNC_REG = "TRUE" *)
reg [1:0] locked_sync_reg = 2'b00;
reg [20:0] wait_reg = 21'd0;

always @(posedge sys_clk) begin
    locked_sync_reg <= {locked_sync_reg[0], locked};
    if (locked_sync_reg[1]) begin
        wait_reg <= 21'd0;
        mmcm_rst_reg <= 1'b0;
    end else begin
        wait_reg <= wait_reg + 21'd1;
        mmcm_rst_reg <= wait_reg[20:4] == 17'h1FFFF || wait_reg < 21'd16;
    end

    if (sys_rst) begin
        locked_sync_reg <= 2'b00;
        wait_reg <= 21'd0;
        mmcm_rst_reg <= 1'b1;
    end
end

endmodule

`resetall
