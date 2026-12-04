#!/usr/bin/env python3
"""Known answer: our axis_gmii_tx (problem 3-07) sends three fixed frames, among them the running
frame of stages 3 and 4. What it puts on GMII must be the preamble, the SFD, the frame, its
padding and the FCS that Python's zlib.crc32 gives, byte for byte.

    python tests/interop/mac/tx_known_answer.py [--sim iverilog|xsim|all] [--bug N]
"""
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

FRAMES = [
    bytes.fromhex("02000000000202000000000188B5") + b"Hi",       # the running frame
    b"123456789",                                                 # the CRC check string
    bytes(range(100)),                                            # long enough for no padding
]


def wire(frame):
    padded = frame + bytes(max(0, 60 - len(frame)))
    fcs = (zlib.crc32(padded) & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes([0x55] * 7 + [0xD5]) + padded + fcs


def testbench():
    sent = b"".join(FRAMES)
    want = b"".join(wire(f) for f in FRAMES)
    lines = ["`timescale 1ns / 1ps", "module tb;",
             "reg clk = 1'b0, rst = 1'b1;", "always #4 clk = ~clk;",
             "reg [7:0] tdata = 0; reg tvalid = 0, tlast = 0;",
             "wire tready, en, er; wire [7:0] txd;",
             "axis_gmii_tx dut (.clk(clk), .rst(rst), .s_axis_tdata(tdata), .s_axis_tvalid(tvalid), .s_axis_tready(tready),",
             "    .s_axis_tlast(tlast), .s_axis_tuser(1'b0), .gmii_txd(txd), .gmii_tx_en(en), .gmii_tx_er(er),",
             "    .cfg_ifg(8'd12), .cfg_tx_enable(1'b1), .start_packet(), .error_underflow());",
             "reg [7:0] src [0:%d];" % (len(sent) - 1),
             "reg [7:0] want [0:%d];" % (len(want) - 1),
             "integer lens [0:%d];" % (len(FRAMES) - 1),
             "integer n_got = 0, errors = 0, f, k, at;",
             "initial begin"]
    lines += ["    src[%d] = 8'h%02x;" % (i, b) for i, b in enumerate(sent)]
    lines += ["    want[%d] = 8'h%02x;" % (i, b) for i, b in enumerate(want)]
    lines += ["    lens[%d] = %d;" % (i, len(fr)) for i, fr in enumerate(FRAMES)]
    lines += ["end",
              "always @(posedge clk) if (en) begin",
              "    if (n_got < %d && txd !== want[n_got]) begin" % len(want),
              "        if (errors < 6) $display(\"MISMATCH wire byte %0d: %h, expected %h\", n_got, txd, want[n_got]);",
              "        errors = errors + 1;",
              "    end",
              "    if (er !== 1'b0) errors = errors + 1;",
              "    n_got = n_got + 1;",
              "end",
              "initial begin",
              "    repeat (3) @(negedge clk); rst = 1'b0;",
              "    at = 0;",
              "    for (f = 0; f < %d; f = f + 1) begin" % len(FRAMES),
              "        k = 0;",
              "        while (k < lens[f]) begin",
              "            tdata = src[at + k]; tvalid = 1'b1; tlast = (k == lens[f] - 1);",
              "            @(posedge clk); if (tready) k = k + 1;",
              "            @(negedge clk);",
              "        end",
              "        tvalid = 1'b0; tlast = 1'b0;",
              "        at = at + lens[f];",
              "    end",
              "    repeat (300) @(negedge clk);",
              "    if (n_got != %d) begin errors = errors + 1; $display(\"MISMATCH %%0d bytes on the wire, expected %d\", n_got); end" % (len(want), len(want)),
              "    $display(\"RESULT frames %d, wire bytes %%0d of %d, mismatches %%0d\", n_got, errors);" % (len(FRAMES), len(want)),
              "    if (errors == 0) $display(\"TEST PASSED\"); else $display(\"TEST FAILED\");",
              "    $finish;",
              "end",
              "endmodule"]
    return "\n".join(lines) + "\n"


def main():
    a = common.args(__doc__)
    files = [("lfsr.v", common.ours("09-lfsr-full")), ("axis_gmii_tx.v", common.ours("07-axis-gmii-tx", a.bug)),
             ("tb.v", testbench())]
    print("running frame on the wire: %s" % wire(FRAMES[0]).hex(" ").upper())
    return 0 if common.run(files, a.sim, "tx_known_answer", time_limit_ns=10_000_000) else 1


if __name__ == "__main__":
    sys.exit(main())
