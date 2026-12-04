`timescale 1ns / 1ps

// A stand-in for the management side of a TI DP83867, for simulation only: answers Clause 22
// frames at address ADDR (the bit timing of problem 5-06's PHY model), with the identifier
// registers, REGCR (0x0D) and ADDAR (0x0E) for the extended registers CFG4 (0x31), RGMIICTL
// (0x32), RGMIIDCTL (0x86), STRAP_STS1/2 (0x6E/0x6F), and CTRL (0x1F). Values after reset are
// the data sheet's defaults, with RGMIIDCTL as the straps leave it when none is fitted (0x77).
module dp83867_mdio_model #(
    parameter ADDR = 2
) (
    input  wire mdc,
    input  wire mdio_in,      // the line as the PHY sees it
    output reg  mdio_drive,   // 1: the PHY drives the line with mdio_bit
    output reg  mdio_bit
);

reg [15:0] ext [0:255];
reg [15:0] regcr = 16'h0000;
reg [15:0] addar = 16'h0000;
reg [15:0] ctrl = 16'h0000;
integer i;
integer restarts = 0;
integer accesses = 0;

initial begin
    for (i = 0; i < 256; i = i + 1) ext[i] = 16'h0000;
    ext[8'h31] = 16'h10B0;
    ext[8'h32] = 16'h00D3;
    ext[8'h86] = 16'h0077;
    ext[8'h6E] = ADDR;
    ext[8'h6F] = 16'h0100;
    mdio_drive = 1'b0;
    mdio_bit = 1'b1;
end

function [15:0] read_reg;
    input [4:0] r;
    begin
        case (r)
            5'h02: read_reg = 16'h2000;
            5'h03: read_reg = 16'hA231;
            5'h0D: read_reg = regcr;
            5'h0E: read_reg = regcr[15:14] == 2'b00 ? addar : ext[addar[7:0]];
            5'h1F: read_reg = ctrl;
            default: read_reg = 16'h0000;
        endcase
    end
endfunction

integer ones = 0;
integer frame_bit = -1;
reg [1:0] op = 2'b00;
reg [4:0] phy_addr = 5'd0, reg_addr = 5'd0;
reg [15:0] wdata = 16'd0, rdata = 16'd0;

always @(posedge mdc) begin
    if (frame_bit < 0) begin
        if (mdio_in === 1'b1) begin
            ones = ones + 1;
        end else begin
            if (ones >= 32) frame_bit = 1;
            ones = 0;
        end
    end else begin
        if (frame_bit == 2 || frame_bit == 3) op = {op[0], mdio_in};
        if (frame_bit >= 4 && frame_bit <= 8) phy_addr = {phy_addr[3:0], mdio_in};
        if (frame_bit >= 9 && frame_bit <= 13) reg_addr = {reg_addr[3:0], mdio_in};
        if (frame_bit == 13 && op == 2'b10 && phy_addr == ADDR) rdata = read_reg(reg_addr);
        if (frame_bit >= 16) wdata = {wdata[14:0], mdio_in};
        if (frame_bit == 31) begin
            if (phy_addr == ADDR) accesses = accesses + 1;
            if (op == 2'b01 && phy_addr == ADDR) begin
                case (reg_addr)
                    5'h0D: regcr = wdata;
                    5'h0E: if (regcr[15:14] == 2'b00) addar = wdata; else ext[addar[7:0]] = wdata;
                    5'h1F: begin
                        ctrl = wdata & 16'h3FFF;
                        if (wdata[14]) restarts = restarts + 1;   // a restart keeps the registers
                    end
                    default: ;
                endcase
            end
            frame_bit = -1;
            ones = 0;
        end else begin
            frame_bit = frame_bit + 1;
        end
    end
end

// a read's answer: just after each rising edge, the next bit; the second turnaround bit is 0
always @(posedge mdc) begin
    #10;
    if (op == 2'b10 && phy_addr == ADDR && frame_bit >= 15) begin
        mdio_drive = 1'b1;
        mdio_bit = (frame_bit == 15) ? 1'b0 : rdata[31 - frame_bit];
    end else begin
        mdio_drive = 1'b0;
    end
end

endmodule
