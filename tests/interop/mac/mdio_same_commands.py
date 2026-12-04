#!/usr/bin/env python3
"""Our mdio_master and verilog-ethernet's (example/VCU118/fpga_1g/rtl/mdio_master.v), given the
same commands: every output must be equal on every cycle (cmd_ready, data_out, data_out_valid,
mdc_o, mdio_o, mdio_t, busy).

Each master has a PHY model of its own at address 1, which answers reads. The commands are
random writes and reads, to PHY 1 and to absent PHYs, with prescale between 1 and 6 changed
between commands and data_out_ready going low now and then.

    python tests/interop/mac/mdio_same_commands.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TB = r"""`timescale 1ns / 1ps
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [4:0]  pa = 0, ra = 0;
reg  [15:0] cd = 0;
reg  [1:0]  op = 0;
reg         cv = 1'b0, dor = 1'b1;
reg  [7:0]  prescale = 8'd3;
wire        cr_o, cr_h, dov_o, dov_h, mdc_o, mdc_h, mo_o, mo_h, mt_o, mt_h, busy_o, busy_h, mi_o, mi_h;
wire [15:0] do_o, do_h;

mdio_master ours (.clk(clk), .rst(rst), .cmd_phy_addr(pa), .cmd_reg_addr(ra), .cmd_data(cd), .cmd_opcode(op),
    .cmd_valid(cv), .cmd_ready(cr_o), .data_out(do_o), .data_out_valid(dov_o), .data_out_ready(dor),
    .mdc_o(mdc_o), .mdio_i(mi_o), .mdio_o(mo_o), .mdio_t(mt_o), .busy(busy_o), .prescale(prescale));
mdio_master_ref theirs (.clk(clk), .rst(rst), .cmd_phy_addr(pa), .cmd_reg_addr(ra), .cmd_data(cd), .cmd_opcode(op),
    .cmd_valid(cv), .cmd_ready(cr_h), .data_out(do_h), .data_out_valid(dov_h), .data_out_ready(dor),
    .mdc_o(mdc_h), .mdio_i(mi_h), .mdio_o(mo_h), .mdio_t(mt_h), .busy(busy_h), .prescale(prescale));
tb_phy phy_o (.mdc(mdc_o), .mdio_o(mo_o), .mdio_t(mt_o), .mdio_i(mi_o));
tb_phy phy_h (.mdc(mdc_h), .mdio_o(mo_h), .mdio_t(mt_h), .mdio_i(mi_h));

integer mismatches = 0, cycles = 0, reads = 0, writes = 0, answered = 0;
always @(posedge clk) begin
    if (!rst) begin
        cycles = cycles + 1;
        if ({cr_o, do_o, dov_o, mdc_o, mo_o, mt_o, busy_o} !== {cr_h, do_h, dov_h, mdc_h, mo_h, mt_h, busy_h}) begin
            if (mismatches < 6)
                $display("MISMATCH t=%0d ns: ours ready %b data %h valid %b mdc %b mdio %b/%b busy %b; his %b %h %b %b %b/%b %b",
                         $time, cr_o, do_o, dov_o, mdc_o, mo_o, mt_o, busy_o, cr_h, do_h, dov_h, mdc_h, mo_h, mt_h, busy_h);
            mismatches = mismatches + 1;
        end
        if (dov_o && dor) answered = answered + 1;
    end
end

integer seed = SEED, n, k, t;
initial begin
    repeat (4) @(negedge clk);
    rst = 1'b0;
    for (n = 0; n < NFRAMES; n = n + 1) begin
        // a new prescale only while both are idle
        if ($unsigned($random(seed)) % 4 == 0) prescale = 1 + $unsigned($random(seed)) % 6;
        k = $unsigned($random(seed)) % 8;
        op = (k < 4) ? 2'b01 : (k < 7) ? 2'b10 : 2'b11;
        pa = ($unsigned($random(seed)) % 4 == 0) ? $unsigned($random(seed)) % 32 : 5'd1;
        ra = $random(seed);
        cd = $random(seed);
        if (op == 2'b01) writes = writes + 1; else reads = reads + 1;
        @(negedge clk);
        cv = 1'b1;
        @(posedge clk);
        t = 0;
        while (!cr_o && t < 1000) begin
            @(posedge clk);
            t = t + 1;
        end
        @(negedge clk);
        cv = 1'b0;
        // data_out_ready low for a while now and then, while the frame runs
        t = 0;
        while ((busy_o || busy_h || dov_o) && t < 20000) begin
            @(negedge clk);
            dor = ($unsigned($random(seed)) % 4 != 0);
            t = t + 1;
        end
        dor = 1'b1;
        repeat ($unsigned($random(seed)) % 20) @(negedge clk);
    end
    repeat (50) @(negedge clk);
    $display("RESULT commands %0d (%0d writes, %0d reads, %0d read results taken), cycles compared %0d, mismatches %0d",
             NFRAMES, writes, reads, answered, cycles, mismatches);
    if (mismatches == 0 && answered > 0) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule

// a PHY at address 1: decodes each frame on the rising edge of MDC, answers reads just after it
module tb_phy (
    input  wire mdc,
    input  wire mdio_o,
    input  wire mdio_t,
    output wire mdio_i
);
reg phy_drive = 1'b0, phy_bit = 1'b1;
assign mdio_i = mdio_t ? (phy_drive ? phy_bit : 1'b1) : mdio_o;
reg [15:0] regs [0:31];
integer i, frame_bit = -1;
reg [1:0] op = 0;
reg [4:0] pa = 0, ra = 0;
reg [15:0] wdata = 0;
initial for (i = 0; i < 32; i = i + 1) regs[i] = 16'h1000 + i * 16'h0101;
always @(posedge mdc) begin
    if (frame_bit < 0) begin
        if (mdio_i == 1'b0) frame_bit = 1;
    end else begin
        if (frame_bit == 2 || frame_bit == 3) op = {op[0], mdio_i};
        if (frame_bit >= 4 && frame_bit <= 8) pa = {pa[3:0], mdio_i};
        if (frame_bit >= 9 && frame_bit <= 13) ra = {ra[3:0], mdio_i};
        if (frame_bit >= 16) wdata = {wdata[14:0], mdio_i};
        if (frame_bit == 31) begin
            if (op == 2'b01 && pa == 5'd1) regs[ra] = wdata;
            frame_bit = -1;
        end else begin
            frame_bit = frame_bit + 1;
        end
    end
end
always @(posedge mdc) begin
    #4;
    if (op[1] && pa == 5'd1 && frame_bit >= 15) begin
        phy_drive = 1'b1;
        phy_bit = (frame_bit == 15) ? 1'b0 : regs[ra][31 - frame_bit];
    end else begin
        phy_drive = 1'b0;
    end
end
endmodule
"""

VCU118 = os.path.join(common.ROOT, "ref", "verilog-ethernet", "example", "VCU118", "fpga_1g", "rtl")


def main():
    a = common.args(__doc__, frames=200)
    tb = TB.replace("NFRAMES", str(a.frames)).replace("SEED", str(a.seed))
    files = [("mdio_master.v", common.ours("06-mdio", a.bug)),
             ("mdio_master_ref.v", common.theirs("mdio_master", ["mdio_master"], folder=VCU118)),
             ("tb.v", tb)]
    return 0 if common.run(files, a.sim, "mdio_same_commands", time_limit_ns=500_000_000) else 1


if __name__ == "__main__":
    sys.exit(main())
