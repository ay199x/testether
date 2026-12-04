`resetall
`timescale 1ns / 1ps
`default_nettype none

/*
 * Brings up a TI DP83867 over MDIO. With HW_RESET = 1 it first holds the PHY in reset for
 * RESET_CYCLES; by default it does not, since the PHY reset itself at power-up and the board's
 * 25 MHz clock may come from a PHY (that is not documented), which a reset would stop. Then it
 * waits WAIT_CYCLES, finds the PHY's address (the one whose identifier register 2 reads 0x2000,
 * TI's), then sets, through the extended registers:
 *   CFG4 (0x31) bit 7 cleared: the KR260's RX_CTRL strap is not in mode 3 or 4, and with the
 *     bit set the PHY would enter a test mode (data sheet, strap note);
 *   RGMIICTL (0x32): RGMII on; transmit clock delay TX_DELAY (0: the FPGA shifts the clock
 *     itself, 1: the PHY adds RGMIIDCTL's delay); receive clock delay on, since the design
 *     samples the receive data with the clock as it comes;
 *   RGMIIDCTL (0x86): TX_CODE and RX_CODE, each (code + 1) x 0.25 ns;
 * restarts the PHY (register 0x1F bit 14, which keeps the registers), and reads RGMIICTL and
 * RGMIIDCTL back. ok rises if both read back as written; done rises either way.
 */
module phy_setup #(
    parameter HW_RESET = 0,
    parameter RESET_CYCLES = 1250000,   // 10 ms at 125 MHz (the PHY needs 1 us)
    parameter WAIT_CYCLES = 6250000,    // 50 ms (the PHY needs 195 us before MDIO)
    parameter TX_DELAY = 0,
    parameter [3:0] TX_CODE = 4'd7,
    parameter [3:0] RX_CODE = 4'd7,
    parameter PRESCALE = 49             // MDC at 125 MHz / (2 x 50) = 1.25 MHz
) (
    input  wire        clk,
    input  wire        rst,

    output wire        phy_reset_n,
    output wire        mdc,
    input  wire        mdio_i,
    output wire        mdio_o,
    output wire        mdio_t,

    output wire        done,
    output wire        ok,
    output wire [4:0]  phy_addr
);

// one step of the program: {kind, register, data, mask}
localparam [2:0]
    K_WRITE = 3'd0,    // write data
    K_READ = 3'd1,     // read into value
    K_MODIFY = 3'd2,   // write (value & mask) | data
    K_CHECK = 3'd3,    // ok stays only if (value & mask) == data
    K_PAUSE = 3'd4,    // wait WAIT_CYCLES
    K_END = 3'd5;

localparam [15:0] RGMIICTL_SET = 16'h0080 | (TX_DELAY ? 16'h0002 : 16'h0000) | 16'h0001;

function [39:0] step;
    input [4:0] pc;
    begin
        case (pc)
            // CFG4: clear bit 7
            5'd0:  step = {K_WRITE, 5'h0D, 16'h001F, 16'h0000};
            5'd1:  step = {K_WRITE, 5'h0E, 16'h0031, 16'h0000};
            5'd2:  step = {K_WRITE, 5'h0D, 16'h401F, 16'h0000};
            5'd3:  step = {K_READ,  5'h0E, 16'h0000, 16'h0000};
            5'd4:  step = {K_MODIFY, 5'h0E, 16'h0000, 16'hFF7F};
            // RGMIICTL: RGMII on, the two delay bits as wanted
            5'd5:  step = {K_WRITE, 5'h0D, 16'h001F, 16'h0000};
            5'd6:  step = {K_WRITE, 5'h0E, 16'h0032, 16'h0000};
            5'd7:  step = {K_WRITE, 5'h0D, 16'h401F, 16'h0000};
            5'd8:  step = {K_READ,  5'h0E, 16'h0000, 16'h0000};
            5'd9:  step = {K_MODIFY, 5'h0E, RGMIICTL_SET, 16'hFFFC};
            // RGMIIDCTL: the two delays
            5'd10: step = {K_WRITE, 5'h0D, 16'h001F, 16'h0000};
            5'd11: step = {K_WRITE, 5'h0E, 16'h0086, 16'h0000};
            5'd12: step = {K_WRITE, 5'h0D, 16'h401F, 16'h0000};
            5'd13: step = {K_WRITE, 5'h0E, {8'h00, TX_CODE, RX_CODE}, 16'h0000};
            // restart, keeping the registers, and wait
            5'd14: step = {K_WRITE, 5'h1F, 16'h4000, 16'h0000};
            5'd15: step = {K_PAUSE, 5'h00, 16'h0000, 16'h0000};
            // read both back
            5'd16: step = {K_WRITE, 5'h0D, 16'h001F, 16'h0000};
            5'd17: step = {K_WRITE, 5'h0E, 16'h0032, 16'h0000};
            5'd18: step = {K_WRITE, 5'h0D, 16'h401F, 16'h0000};
            5'd19: step = {K_READ,  5'h0E, 16'h0000, 16'h0000};
            5'd20: step = {K_CHECK, 5'h00, RGMIICTL_SET, 16'h0083};
            5'd21: step = {K_WRITE, 5'h0D, 16'h001F, 16'h0000};
            5'd22: step = {K_WRITE, 5'h0E, 16'h0086, 16'h0000};
            5'd23: step = {K_WRITE, 5'h0D, 16'h401F, 16'h0000};
            5'd24: step = {K_READ,  5'h0E, 16'h0000, 16'h0000};
            5'd25: step = {K_CHECK, 5'h00, {8'h00, TX_CODE, RX_CODE}, 16'h00FF};
            default: step = {K_END, 5'h00, 16'h0000, 16'h0000};
        endcase
    end
endfunction

localparam [2:0]
    STATE_RESET = 3'd0,
    STATE_WAIT = 3'd1,
    STATE_SCAN = 3'd2,
    STATE_STEP = 3'd3,
    STATE_DATA = 3'd4,
    STATE_DONE = 3'd5;

reg [2:0] state_reg = STATE_RESET, state_next;
reg [31:0] timer_reg = 32'd0, timer_next;
reg [4:0] pc_reg = 5'd0, pc_next;
reg [4:0] addr_reg = 5'd0, addr_next;
reg scanning_reg = 1'b0, scanning_next;
reg [15:0] value_reg = 16'd0, value_next;
reg ok_reg = 1'b0, ok_next;
reg done_reg = 1'b0, done_next;
reg reset_n_reg = !HW_RESET, reset_n_next;

reg [4:0] cmd_reg_addr;
reg [15:0] cmd_data;
reg [1:0] cmd_opcode;
reg cmd_valid;
wire cmd_ready;
wire [15:0] data_out;
wire data_out_valid;

wire [39:0] cur = step(pc_reg);
wire [2:0] cur_kind = cur[39:37];
wire [4:0] cur_reg = cur[36:32];
wire [15:0] cur_data = cur[31:16];
wire [15:0] cur_mask = cur[15:0];

assign phy_reset_n = reset_n_reg;
assign done = done_reg;
assign ok = ok_reg;
assign phy_addr = addr_reg;

mdio_master
mdio_master_inst (
    .clk(clk),
    .rst(rst),
    .cmd_phy_addr(addr_reg),
    .cmd_reg_addr(cmd_reg_addr),
    .cmd_data(cmd_data),
    .cmd_opcode(cmd_opcode),
    .cmd_valid(cmd_valid),
    .cmd_ready(cmd_ready),
    .data_out(data_out),
    .data_out_valid(data_out_valid),
    .data_out_ready(1'b1),
    .mdc_o(mdc),
    .mdio_i(mdio_i),
    .mdio_o(mdio_o),
    .mdio_t(mdio_t),
    .busy(),
    .prescale(PRESCALE[7:0])
);

always @* begin
    state_next = state_reg;
    timer_next = timer_reg;
    pc_next = pc_reg;
    addr_next = addr_reg;
    scanning_next = scanning_reg;
    value_next = value_reg;
    ok_next = ok_reg;
    done_next = done_reg;
    reset_n_next = reset_n_reg;
    cmd_reg_addr = cur_reg;
    cmd_data = cur_kind == K_MODIFY ? (value_reg & cur_mask) | cur_data : cur_data;
    cmd_opcode = 2'b01;
    cmd_valid = 1'b0;

    case (state_reg)
        STATE_RESET: begin
            reset_n_next = !HW_RESET;
            timer_next = timer_reg + 32'd1;
            if (timer_reg == RESET_CYCLES || !HW_RESET) begin
                reset_n_next = 1'b1;
                timer_next = 32'd0;
                state_next = STATE_WAIT;
            end
        end
        STATE_WAIT: begin
            timer_next = timer_reg + 32'd1;
            if (timer_reg == WAIT_CYCLES) begin
                timer_next = 32'd0;
                addr_next = 5'd0;
                state_next = STATE_SCAN;
            end
        end
        STATE_SCAN: begin
            // read register 2 at this address
            cmd_reg_addr = 5'h02;
            cmd_opcode = 2'b10;
            cmd_valid = 1'b1;
            scanning_next = 1'b1;
            if (cmd_ready) begin
                state_next = STATE_DATA;
            end
        end
        STATE_STEP: begin
            case (cur_kind)
                K_WRITE, K_MODIFY: begin
                    cmd_valid = 1'b1;
                    if (cmd_ready) begin
                        pc_next = pc_reg + 5'd1;
                    end
                end
                K_READ: begin
                    cmd_opcode = 2'b10;
                    cmd_valid = 1'b1;
                    if (cmd_ready) begin
                        state_next = STATE_DATA;
                    end
                end
                K_CHECK: begin
                    if ((value_reg & cur_mask) != cur_data) begin
                        ok_next = 1'b0;
                    end
                    pc_next = pc_reg + 5'd1;
                end
                K_PAUSE: begin
                    timer_next = timer_reg + 32'd1;
                    if (timer_reg == WAIT_CYCLES) begin
                        timer_next = 32'd0;
                        pc_next = pc_reg + 5'd1;
                    end
                end
                default: begin
                    done_next = 1'b1;
                    state_next = STATE_DONE;
                end
            endcase
        end
        STATE_DATA: begin
            if (data_out_valid) begin
                value_next = data_out;
                if (scanning_reg) begin
                    scanning_next = 1'b0;
                    if (data_out == 16'h2000) begin
                        ok_next = 1'b1;
                        pc_next = 5'd0;
                        state_next = STATE_STEP;
                    end else if (addr_reg == 5'd31) begin
                        // no PHY answered
                        done_next = 1'b1;
                        state_next = STATE_DONE;
                    end else begin
                        addr_next = addr_reg + 5'd1;
                        state_next = STATE_SCAN;
                    end
                end else begin
                    pc_next = pc_reg + 5'd1;
                    state_next = STATE_STEP;
                end
            end
        end
        default: begin
            state_next = STATE_DONE;
        end
    endcase
end

always @(posedge clk) begin
    state_reg <= state_next;
    timer_reg <= timer_next;
    pc_reg <= pc_next;
    addr_reg <= addr_next;
    scanning_reg <= scanning_next;
    value_reg <= value_next;
    ok_reg <= ok_next;
    done_reg <= done_next;
    reset_n_reg <= reset_n_next;

    if (rst) begin
        state_reg <= STATE_RESET;
        timer_reg <= 32'd0;
        pc_reg <= 5'd0;
        addr_reg <= 5'd0;
        scanning_reg <= 1'b0;
        ok_reg <= 1'b0;
        done_reg <= 1'b0;
        reset_n_reg <= !HW_RESET;
    end
end

endmodule

`resetall
