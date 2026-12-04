`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * Everything of the KR260 design below the clock generator and the I/O buffers, so that it can
 * be simulated: the set-up of both PHYs over MDIO, the core on J10B (PHY U79, GEM2), and with
 * GEN = 1 the traffic generator and stopwatch on J10A (PHY U80, GEM3).
 *
 * CORE = "BASELINE": fpga_core of stage 10, on the board's 125 MHz clock, the transmit clock
 * shifted 90 degrees by the FPGA (clk90).
 * CORE = "FAST": latency_port (fast_udp_echo of stage 11, a latency meter and its report on
 * UDP port 1235), on the PHY's receive clock, the transmit clock shifted 90 degrees by the FPGA
 * (the receive clock's 90 degree copy). Either way the PHYs add no transmit delay: the FPGA's
 * output skew is too wide for the PHY's 0.5 ns when clock and data leave together.
 */
module fpga_logic #(
    parameter TARGET = "GENERIC",
    parameter CORE = "BASELINE",
    parameter GEN = 0,
    parameter [3:0] RX_CODE = 4'd11,
    parameter PHY_HW_RESET = 0,
    parameter RESET_CYCLES = 1250000,
    parameter WAIT_CYCLES = 6250000,
    parameter MDIO_PRESCALE = 49,
    parameter START_DELAY = 250000000,
    parameter GEN_TIMEOUT = 125000,
    parameter COUNT = 2000,
    // clocks from the pins to the meters' marks, found in simulation (tests/board/check_board.py)
    parameter METER_OFFSET = 16,
    // the same for the generator's stopwatch at J10A's pins (tests/board/check_gen.py)
    parameter GEN_OFFSET = -12
) (
    // 125 MHz from the board's 25 MHz oscillator, the same 90 degrees later, reset synchronous to it
    input  wire       clk,
    input  wire       clk90,
    input  wire       rst,

    output wire [1:0] led,

    // J10B
    input  wire       phy2_rx_clk,     // through rgmii_rx_clock's MMCM
    input  wire       phy2_rx_clk90,   // the same 90 degrees later
    input  wire       phy2_rx_locked,  // the MMCM has locked (asynchronous)
    input  wire [3:0] phy2_rxd,
    input  wire       phy2_rx_ctl,
    output wire       phy2_tx_clk,
    output wire [3:0] phy2_txd,
    output wire       phy2_tx_ctl,
    output wire       phy2_reset_n,
    output wire       phy2_mdc,
    input  wire       phy2_mdio_i,
    output wire       phy2_mdio_o,
    output wire       phy2_mdio_t,

    // J10A
    input  wire       phy3_rx_clk,     // through rgmii_rx_clock's MMCM
    input  wire       phy3_rx_clk90,
    input  wire       phy3_rx_locked,
    input  wire [3:0] phy3_rxd,
    input  wire       phy3_rx_ctl,
    output wire       phy3_tx_clk,
    output wire [3:0] phy3_txd,
    output wire       phy3_tx_ctl,
    output wire       phy3_reset_n,
    output wire       phy3_mdc,
    input  wire       phy3_mdio_i,
    output wire       phy3_mdio_o,
    output wire       phy3_mdio_t
);

localparam FAST = CORE == "FAST";

localparam [47:0] DUT_MAC = 48'h02_00_00_00_00_00;
localparam [31:0] DUT_IP = {8'd192, 8'd168, 8'd1, 8'd128};
localparam [47:0] GEN_MAC = 48'h02_00_00_00_00_03;
localparam [31:0] GEN_IP = {8'd192, 8'd168, 8'd1, 8'd129};

wire phy2_done, phy2_ok, phy3_done, phy3_ok;
wire [4:0] phy2_addr, phy3_addr;
wire [7:0] dut_led;
wire dut_active, gen_active;

// ---- the PHYs ----

phy_setup #(
    .HW_RESET(PHY_HW_RESET),
    .RESET_CYCLES(RESET_CYCLES),
    .WAIT_CYCLES(WAIT_CYCLES),
    .PRESCALE(MDIO_PRESCALE),
    .TX_DELAY(0),
    .TX_CODE(4'd7),
    .RX_CODE(RX_CODE)
)
phy2_setup_inst (
    .clk(clk),
    .rst(rst),
    .phy_reset_n(phy2_reset_n),
    .mdc(phy2_mdc),
    .mdio_i(phy2_mdio_i),
    .mdio_o(phy2_mdio_o),
    .mdio_t(phy2_mdio_t),
    .done(phy2_done),
    .ok(phy2_ok),
    .phy_addr(phy2_addr)
);

generate
if (GEN) begin : phy3_on

    phy_setup #(
        .HW_RESET(PHY_HW_RESET),
    .RESET_CYCLES(RESET_CYCLES),
        .WAIT_CYCLES(WAIT_CYCLES),
    .PRESCALE(MDIO_PRESCALE),
        .TX_DELAY(0),
        .TX_CODE(4'd7),
        .RX_CODE(RX_CODE)
    )
    phy3_setup_inst (
        .clk(clk),
        .rst(rst),
        .phy_reset_n(phy3_reset_n),
        .mdc(phy3_mdc),
        .mdio_i(phy3_mdio_i),
        .mdio_o(phy3_mdio_o),
        .mdio_t(phy3_mdio_t),
        .done(phy3_done),
        .ok(phy3_ok),
        .phy_addr(phy3_addr)
    );

end else begin : phy3_off

    // J10A unused: its PHY is left as it powered up (no reset: see phy_setup)
    assign phy3_reset_n = 1'b1;
    assign phy3_mdc = 1'b0;
    assign phy3_mdio_o = 1'b1;
    assign phy3_mdio_t = 1'b1;
    assign phy3_done = 1'b1;
    assign phy3_ok = 1'b0;
    assign phy3_addr = 5'd0;

end
endgenerate

// ---- the core on J10B ----

// each receive clock's MMCM locks only while its link is up at 1000 Mb/s. The logic on a port is
// held in reset until its MMCM has locked once, and not again when the link drops: the generator
// keeps its results while its cable is moved to the PC (docs/BRINGUP.md, step 9)
wire [1:0] rx_locked_sync;
reg [1:0] rx_seen_lock_reg = 2'b00;

sync_signal #(
    .WIDTH(2),
    .N(2)
)
rx_locked_sync_inst (
    .clk(clk),
    .in({phy3_rx_locked, phy2_rx_locked}),
    .out(rx_locked_sync)
);

always @(posedge clk) begin
    rx_seen_lock_reg <= rx_seen_lock_reg | rx_locked_sync;

    if (rst) begin
        rx_seen_lock_reg <= 2'b00;
    end
end

wire core_rst = rst || !phy2_done || !rx_seen_lock_reg[0];

generate
if (FAST) begin : dut_fast

    // reset into the receive clock's domain
    wire dut_rst;

    sync_reset #(
        .N(4)
    )
    dut_rst_inst (
        .clk(phy2_rx_clk),
        .rst(core_rst),
        .out(dut_rst)
    );

    latency_port #(
        .TARGET(TARGET),
        .LOCAL_MAC(DUT_MAC),
        .LOCAL_IP(DUT_IP),
        .GEN(0),
        .OFFSET(METER_OFFSET)
    )
    dut_inst (
        .clk(phy2_rx_clk),
        .clk90(phy2_rx_clk90),
        .rst(dut_rst),
        .led(dut_led),
        .active(dut_active),
        .phy_rx_clk(phy2_rx_clk),
        .phy_rxd(phy2_rxd),
        .phy_rx_ctl(phy2_rx_ctl),
        .phy_tx_clk(phy2_tx_clk),
        .phy_txd(phy2_txd),
        .phy_tx_ctl(phy2_tx_ctl)
    );

end else begin : dut_baseline

    fpga_core #(
        .TARGET(TARGET),
        .LOCAL_MAC(DUT_MAC),
        .LOCAL_IP(DUT_IP)
    )
    dut_inst (
        .clk(clk),
        .clk90(clk90),
        .rst(core_rst),
        .led(dut_led),
        .phy_rx_clk(phy2_rx_clk),
        .phy_rxd(phy2_rxd),
        .phy_rx_ctl(phy2_rx_ctl),
        .phy_tx_clk(phy2_tx_clk),
        .phy_txd(phy2_txd),
        .phy_tx_ctl(phy2_tx_ctl),
        .phy_reset_n()
    );

    // a reply changes the first byte on the LEDs (most of the time): show it as activity
    reg [7:0] last_led_reg = 8'd0;
    reg active_reg = 1'b0;
    assign dut_active = active_reg;

    always @(posedge clk) begin
        last_led_reg <= dut_led;
        if (dut_led != last_led_reg) begin
            active_reg <= !active_reg;
        end
    end

end
endgenerate

// ---- the generator on J10A ----

generate
if (GEN) begin : gen_on

    wire gen_rst;

    sync_reset #(
        .N(4)
    )
    gen_rst_inst (
        .clk(phy3_rx_clk),
        .rst(rst || !phy3_done || !rx_seen_lock_reg[1]),
        .out(gen_rst)
    );

    latency_port #(
        .TARGET(TARGET),
        .LOCAL_MAC(GEN_MAC),
        .LOCAL_IP(GEN_IP),
        .GEN(1),
        .TARGET_IP(DUT_IP),
        .COUNT(COUNT),
        .START_DELAY(START_DELAY),
        .TIMEOUT(GEN_TIMEOUT),
        .OFFSET(GEN_OFFSET)
    )
    gen_inst (
        .clk(phy3_rx_clk),
        .clk90(phy3_rx_clk90),
        .rst(gen_rst),
        .led(),
        .active(gen_active),
        .phy_rx_clk(phy3_rx_clk),
        .phy_rxd(phy3_rxd),
        .phy_rx_ctl(phy3_rx_ctl),
        .phy_tx_clk(phy3_tx_clk),
        .phy_txd(phy3_txd),
        .phy_tx_ctl(phy3_tx_ctl)
    );

end else begin : gen_off

    assign gen_active = 1'b0;
    assign phy3_tx_clk = 1'b0;
    assign phy3_txd = 4'd0;
    assign phy3_tx_ctl = 1'b0;

end
endgenerate

// ---- LEDs ----
// led[0]: slow blink once J10B's PHY is set up and reads back right, fast blink if not
// led[1]: lit 50 ms after each reply on J10B (each generated request with GEN)

reg [26:0] beat_reg = 27'd0;
reg [22:0] hold_reg = 23'd0;
reg act_last_reg = 1'b0;

// the activity toggles in the core's own clock: into this one through sync_signal
wire act_sync;

sync_signal #(
    .WIDTH(1),
    .N(2)
)
act_sync_inst (
    .clk(clk),
    .in(GEN ? gen_active : dut_active),
    .out(act_sync)
);

always @(posedge clk) begin
    beat_reg <= beat_reg + 27'd1;
    act_last_reg <= act_sync;
    if (act_sync != act_last_reg) begin
        hold_reg <= 23'h7FFFFF;
    end else if (hold_reg != 23'd0) begin
        hold_reg <= hold_reg - 23'd1;
    end
end

assign led[0] = !phy2_done ? 1'b0 : phy2_ok ? beat_reg[26] : beat_reg[22];
assign led[1] = hold_reg != 23'd0;

endmodule

`resetall
