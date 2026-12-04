#!/usr/bin/env python3
"""Known-bad frames into our stack and his, side by side (stage 9).

    python tests/interop/stack/known_bad.py

The same frames arrive at the GMII receive pins of two ends: our eth_mac_1g_fifo, eth_axis_rx,
eth_axis_tx and udp_complete, and his. Each frame is built with tools/frames.py and then broken
in one way: a wrong IPv4 header checksum, a wrong UDP checksum, a destination address that is not
the board's (IPv4, then MAC), an IPv4 packet longer than the frame, a UDP length longer than the
packet, a wrong FCS, a type that is not IPv4, an ICMP packet. A good datagram before and after shows that both
ends still work. For every frame the bench counts, at each end, the UDP headers and bytes that
come up, the bytes marked with tuser, and the pulses of each receive error; both ends must give
the same counts. --bug N plants bug N of problem 9-07 in our udp_complete.
"""
import os
import sys

import common as C
import udp_stack as S

ROOT = C.ROOT
sys.path.insert(0, os.path.join(ROOT, "tools"))
import frames as F  # noqa: E402

PC_MAC, BOARD_MAC = "02:00:00:00:00:01", "02:00:00:00:00:00"
PC_IP, BOARD_IP = "192.168.1.100", "192.168.1.128"


def cases():
    """[(name, wire bytes)]: each a frame as it travels after the SFD, FCS included."""
    good = F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, BOARD_IP, 1234, 1234, b"hello, board")
    out = [("good datagram", F.wire(good))]
    b = bytearray(good)
    b[14 + 11] ^= 0x01
    out.append(("wrong IPv4 header checksum", F.wire(bytes(b))))
    b = bytearray(good)
    b[14 + 20 + 7] ^= 0x01
    out.append(("wrong UDP checksum", F.wire(bytes(b))))
    out.append(("IPv4 destination not the board's",
                F.wire(F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, "192.168.1.50", 1234, 1234, b"hello, board"))))
    out.append(("MAC destination not the board's",
                F.wire(F.udp_frame(PC_MAC, "02:00:00:00:00:99", PC_IP, BOARD_IP, 1234, 1234, b"hello, board"))))
    long_dg = F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, BOARD_IP, 1234, 1234, bytes(range(40)))
    out.append(("IPv4 packet longer than the frame", F.wire(long_dg[:14 + 20 + 8 + 30])))
    pkt = F.ipv4(PC_IP, BOARD_IP, 17, F.udp(PC_IP, BOARD_IP, 1234, 1234, b"hello, board")[:8 + 6])
    pkt = bytearray(pkt)
    pkt[20 + 4:20 + 6] = (8 + 12).to_bytes(2, "big")      # the UDP length still says 12 bytes of payload
    out.append(("UDP length longer than the packet", F.wire(F.eth(BOARD_MAC, PC_MAC, 0x0800, bytes(pkt)))))
    w = bytearray(F.wire(good))
    w[-1] ^= 0x01
    out.append(("wrong FCS", bytes(w)))
    out.append(("type 86DD, not IPv4", F.wire(F.eth(BOARD_MAC, PC_MAC, 0x86DD, bytes(range(60))))))
    icmp = F.ipv4(PC_IP, BOARD_IP, 1, bytes([8, 0, 0xF7, 0xFF, 0, 0, 0, 0]))
    out.append(("ICMP echo request (not UDP)", F.wire(F.eth(BOARD_MAC, PC_MAC, 0x0800, icmp))))
    out.append(("good datagram again", F.wire(good)))
    return out


TB = r"""
module tb;
reg clk = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
reg  [7:0] rxd = 8'd0;
reg        rxdv = 1'b0;
wire [7:0] o_txd, h_txd;
wire       o_txen, o_txer, h_txen, h_txer;
wire       o_hv, o_pv, o_pl, o_pu, h_hv, h_pv, h_pl, h_pu;
wire [7:0] o_errs, h_errs;

`define KB_CONN(P) \
    .rx_clk(clk), .tx_clk(clk), .logic_clk(clk), .rst(rst), \
    .gmii_rxd(rxd), .gmii_rx_dv(rxdv), .gmii_rx_er(1'b0), .gmii_txd(P``_txd), .gmii_tx_en(P``_txen), .gmii_tx_er(P``_txer), \
    .local_mac(48'h020000000000), .local_ip(32'hC0A80180), \
    .s_hv(1'b0), .s_hr(), .s_dip(32'd0), .s_sp(16'd0), .s_dp(16'd0), .s_pd(8'd0), .s_pv(1'b0), .s_pl(1'b0), .s_pr(), \
    .m_hv(P``_hv), .m_sip(), .m_dip(), .m_sp(), .m_dp(), .m_len(), .m_cs(), \
    .m_pd(), .m_pv(P``_pv), .m_pl(P``_pl), .m_pu(P``_pu), .errs(P``_errs)

side_ours ours (`KB_CONN(o));
side_his his (`KB_CONN(h));

// per end: UDP headers up, bytes up, bytes with tuser, pulses of each of the 8 errors
integer o_cnt [0:10];
integer h_cnt [0:10];
integer o_old [0:10];
integer h_old [0:10];
integer i, j, k, mism = 0;
always @(posedge clk) begin
    if (!rst) begin
        if (o_hv) o_cnt[0] = o_cnt[0] + 1;
        if (o_pv) o_cnt[1] = o_cnt[1] + 1;
        if (o_pv && o_pu) o_cnt[2] = o_cnt[2] + 1;
        if (h_hv) h_cnt[0] = h_cnt[0] + 1;
        if (h_pv) h_cnt[1] = h_cnt[1] + 1;
        if (h_pv && h_pu) h_cnt[2] = h_cnt[2] + 1;
        for (k = 0; k < 8; k = k + 1) begin
            if (o_errs[k]) o_cnt[3 + k] = o_cnt[3 + k] + 1;
            if (h_errs[k]) h_cnt[3 + k] = h_cnt[3 + k] + 1;
        end
    end
end

reg [7:0] wire_bytes [0:WIRE_BYTES];
integer   frame_start [0:NFRAMES];

task show;
    input integer f;
    reg [8*48-1:0] name;
    begin
        name = 0;
CASE_NAMES
        $display("RESULT %-40s ours: up %0d/%0d tuser %0d errors %0d%0d%0d%0d%0d%0d fcs %0d bad %0d | his: up %0d/%0d tuser %0d errors %0d%0d%0d%0d%0d%0d fcs %0d bad %0d",
                 name,
                 o_cnt[0] - o_old[0], o_cnt[1] - o_old[1], o_cnt[2] - o_old[2], o_cnt[3] - o_old[3], o_cnt[4] - o_old[4],
                 o_cnt[5] - o_old[5], o_cnt[6] - o_old[6], o_cnt[7] - o_old[7], o_cnt[8] - o_old[8], o_cnt[9] - o_old[9],
                 o_cnt[10] - o_old[10],
                 h_cnt[0] - h_old[0], h_cnt[1] - h_old[1], h_cnt[2] - h_old[2], h_cnt[3] - h_old[3], h_cnt[4] - h_old[4],
                 h_cnt[5] - h_old[5], h_cnt[6] - h_old[6], h_cnt[7] - h_old[7], h_cnt[8] - h_old[8], h_cnt[9] - h_old[9],
                 h_cnt[10] - h_old[10]);
        for (k = 0; k < 11; k = k + 1) begin
            if (o_cnt[k] - o_old[k] != h_cnt[k] - h_old[k]) mism = mism + 1;
            o_old[k] = o_cnt[k];
            h_old[k] = h_cnt[k];
        end
    end
endtask

initial begin
    for (k = 0; k < 11; k = k + 1) begin o_cnt[k] = 0; h_cnt[k] = 0; o_old[k] = 0; h_old[k] = 0; end
FRAME_DATA
    repeat (20) @(posedge clk);
    @(negedge clk) rst = 1'b0;
    repeat (200) @(posedge clk);
    for (i = 0; i < NFRAMES; i = i + 1) begin
        // preamble, SFD, the frame and its FCS, then a long gap
        for (j = 0; j < 7; j = j + 1) begin @(negedge clk); rxdv = 1'b1; rxd = 8'h55; end
        @(negedge clk); rxd = 8'hD5;
        for (j = frame_start[i]; j < frame_start[i + 1]; j = j + 1) begin @(negedge clk); rxd = wire_bytes[j]; end
        @(negedge clk); rxdv = 1'b0; rxd = 8'h00;
        repeat (400) @(posedge clk);
        show(i);
    end
    $display("RESULT %0d frames, counts that differ between ours and his: %0d", NFRAMES, mism);
    if (mism == 0 && o_cnt[0] >= 2) $display("TEST PASSED");
    else $display("TEST FAILED");
    $finish;
end
endmodule
"""


def main():
    a = C.args(__doc__, frames=0, extra=(("--ours-dir", "", "our stage 9 modules from this folder"),))
    cs = cases()
    data, starts, pos = [], [], 0
    for _, w in cs:
        starts.append(pos)
        data.append(w)
        pos += len(w)
    starts.append(pos)
    lines = []
    for i, s in enumerate(starts):
        lines.append("    frame_start[%d] = %d;" % (i, s))
    flat = b"".join(data)
    for i, byte in enumerate(flat):
        lines.append("    wire_bytes[%d] = 8'h%02X;" % (i, byte))
    names = ["        if (f == %d) name = \"%s\";" % (i, n) for i, (n, _) in enumerate(cs)]
    tb = (TB.replace("FRAME_DATA", "\n".join(lines)).replace("CASE_NAMES", "\n".join(names))
          .replace("WIRE_BYTES", str(len(flat))).replace("NFRAMES", str(len(cs))))
    # the two end modules and the stack macro of udp_stack.py
    side = S.STACK + S.TB[:S.TB.index("module tb;")]
    side = "`timescale 1ns / 1ps\n" + side.replace("`timescale 1ns / 1fs\n", "")
    files = []
    for name, pid in S.OURS:
        path = os.path.join(a.ours_dir, name) if a.ours_dir else ""
        if pid == "07-udp-complete" and a.bug:
            files.append((name, C.ours(pid, a, a.bug)))
        elif path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                files.append((name, f.read()))
        else:
            files.append((name, C.problem(pid).part("solution design")))
    if a.ours_dir and os.path.exists(os.path.join(a.ours_dir, "ip_arb_mux.v")):
        with open(os.path.join(a.ours_dir, "ip_arb_mux.v"), encoding="utf-8") as f:
            files.append(("ip_arb_mux.v", f.read()))
    for name in S.HIS_RTL:
        files.append((name + "_ref.v", S.his_file(name)))
    for name in S.HIS_AXIS:
        files.append((name + "_ref.v", S.his_file(name, C.REF_AXIS)))
    ok = C.run(files + [("tb.v", side + tb)], a.sim, "known_bad", time_limit_ns=10_000_000)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
