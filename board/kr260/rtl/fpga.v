`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * Top level for the AMD Kria KR260: the 25 MHz clock into an MMCM for 125 MHz and the same
 * 90 degrees later, each PHY's receive clock into an MMCM of its own (rgmii_rx_clock: the clock
 * at the input flip-flops lined up with the pin, and a 90 degree copy), MDIO's tristate, and
 * fpga_logic, which holds the rest (and is what the simulation runs).
 *
 * CORE: "BASELINE" (stage 10's fpga_core) or "FAST" (stage 11's fast_udp_echo with a latency
 * meter), on J10B. GEN: 1 makes J10A the traffic generator and stopwatch for J10B, through a
 * short cable between the two. RX_CODE: the PHYs' receive clock delay, (code + 1) x 0.25 ns.
 * PHY_HW_RESET: 1 pulses each PHY's reset pin before setting it up (see phy_setup).
 */
module fpga #(
    parameter CORE = "BASELINE",
    parameter GEN = 0,
    parameter [3:0] RX_CODE = 4'd11,
    parameter PHY_HW_RESET = 0,
    parameter METER_OFFSET = 16,
    parameter GEN_OFFSET = -12
) (
    input  wire       clk_25mhz,

    output wire [1:0] led,

    input  wire       phy2_rx_clk,
    input  wire [3:0] phy2_rxd,
    input  wire       phy2_rx_ctl,
    output wire       phy2_tx_clk,
    output wire [3:0] phy2_txd,
    output wire       phy2_tx_ctl,
    output wire       phy2_reset_n,
    output wire       phy2_mdc,
    inout  wire       phy2_mdio,

    input  wire       phy3_rx_clk,
    input  wire [3:0] phy3_rxd,
    input  wire       phy3_rx_ctl,
    output wire       phy3_tx_clk,
    output wire [3:0] phy3_txd,
    output wire       phy3_tx_ctl,
    output wire       phy3_reset_n,
    output wire       phy3_mdc,
    inout  wire       phy3_mdio
);

// 25 MHz x 40 = 1000 MHz in the MMCM, / 8 = 125 MHz, once at 0 and once at 90 degrees. The pin
// reaches the MMCM through a global buffer, so that the MMCM may sit in any clock region: the
// one next to the pin serves J10B's receive clock. board/kr260/rgmii.tcl says how timing
// analysis takes the 90 degrees.
wire clk_25mhz_buf, mmcm_fb, mmcm_clk0, mmcm_clk1, mmcm_locked;
wire clk, clk90, rst;

BUFG clk_25mhz_bufg_inst (.I(clk_25mhz), .O(clk_25mhz_buf));

MMCME4_ADV #(
    .BANDWIDTH("OPTIMIZED"),
    .COMPENSATION("AUTO"),
    .STARTUP_WAIT("FALSE"),
    .CLKIN1_PERIOD(40.0),
    .DIVCLK_DIVIDE(1),
    .CLKFBOUT_MULT_F(40.0),
    .CLKFBOUT_PHASE(0.0),
    .CLKOUT0_DIVIDE_F(8.0),
    .CLKOUT0_PHASE(0.0),
    .CLKOUT0_DUTY_CYCLE(0.5),
    .CLKOUT1_DIVIDE(8),
    .CLKOUT1_PHASE(90.0),
    .CLKOUT1_DUTY_CYCLE(0.5)
)
mmcm_inst (
    .CLKIN1(clk_25mhz_buf),
    .CLKIN2(1'b0),
    .CLKINSEL(1'b1),
    .CLKFBIN(mmcm_fb),
    .CLKFBOUT(mmcm_fb),
    .CLKFBOUTB(),
    .CLKOUT0(mmcm_clk0),
    .CLKOUT0B(),
    .CLKOUT1(mmcm_clk1),
    .CLKOUT1B(),
    .CLKOUT2(),
    .CLKOUT2B(),
    .CLKOUT3(),
    .CLKOUT3B(),
    .CLKOUT4(),
    .CLKOUT5(),
    .CLKOUT6(),
    .LOCKED(mmcm_locked),
    .PWRDWN(1'b0),
    .RST(1'b0),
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

BUFG clk_bufg_inst (.I(mmcm_clk0), .O(clk));
BUFG clk90_bufg_inst (.I(mmcm_clk1), .O(clk90));

sync_reset #(
    .N(4)
)
sync_reset_inst (
    .clk(clk),
    .rst(!mmcm_locked),
    .out(rst)
);

// the receive clocks, each through an MMCM of its own
wire phy2_rx_clk_int, phy2_rx_clk90, phy2_rx_locked;
wire phy3_rx_clk_int, phy3_rx_clk90, phy3_rx_locked;

rgmii_rx_clock
phy2_rx_clock_inst (
    .clk_in(phy2_rx_clk),
    .sys_clk(clk),
    .sys_rst(rst),
    .clk(phy2_rx_clk_int),
    .clk90(phy2_rx_clk90),
    .locked(phy2_rx_locked)
);

generate
if (GEN) begin : phy3_rx_on

    rgmii_rx_clock
    phy3_rx_clock_inst (
        .clk_in(phy3_rx_clk),
        .sys_clk(clk),
        .sys_rst(rst),
        .clk(phy3_rx_clk_int),
        .clk90(phy3_rx_clk90),
        .locked(phy3_rx_locked)
    );

end else begin : phy3_rx_off

    assign phy3_rx_clk_int = 1'b0;
    assign phy3_rx_clk90 = 1'b0;
    assign phy3_rx_locked = 1'b0;

end
endgenerate

// MDIO: open drain from the master's side, released when mdio_t is high
wire phy2_mdio_o, phy2_mdio_t, phy3_mdio_o, phy3_mdio_t;

assign phy2_mdio = phy2_mdio_t ? 1'bz : phy2_mdio_o;
assign phy3_mdio = phy3_mdio_t ? 1'bz : phy3_mdio_o;

fpga_logic #(
    .TARGET("XILINX"),
    .CORE(CORE),
    .GEN(GEN),
    .RX_CODE(RX_CODE),
    .PHY_HW_RESET(PHY_HW_RESET),
    .METER_OFFSET(METER_OFFSET),
    .GEN_OFFSET(GEN_OFFSET)
)
logic_inst (
    .clk(clk),
    .clk90(clk90),
    .rst(rst),
    .led(led),
    .phy2_rx_clk(phy2_rx_clk_int),
    .phy2_rx_clk90(phy2_rx_clk90),
    .phy2_rx_locked(phy2_rx_locked),
    .phy2_rxd(phy2_rxd),
    .phy2_rx_ctl(phy2_rx_ctl),
    .phy2_tx_clk(phy2_tx_clk),
    .phy2_txd(phy2_txd),
    .phy2_tx_ctl(phy2_tx_ctl),
    .phy2_reset_n(phy2_reset_n),
    .phy2_mdc(phy2_mdc),
    .phy2_mdio_i(phy2_mdio),
    .phy2_mdio_o(phy2_mdio_o),
    .phy2_mdio_t(phy2_mdio_t),
    .phy3_rx_clk(phy3_rx_clk_int),
    .phy3_rx_clk90(phy3_rx_clk90),
    .phy3_rx_locked(phy3_rx_locked),
    .phy3_rxd(phy3_rxd),
    .phy3_rx_ctl(phy3_rx_ctl),
    .phy3_tx_clk(phy3_tx_clk),
    .phy3_txd(phy3_txd),
    .phy3_tx_ctl(phy3_tx_ctl),
    .phy3_reset_n(phy3_reset_n),
    .phy3_mdc(phy3_mdc),
    .phy3_mdio_i(phy3_mdio),
    .phy3_mdio_o(phy3_mdio_o),
    .phy3_mdio_t(phy3_mdio_t)
);

endmodule

`resetall
