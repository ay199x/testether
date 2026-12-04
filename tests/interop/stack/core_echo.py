#!/usr/bin/env python3
"""The whole core against verilog-ethernet's (stage 10): our fpga_core and the fpga_core of his
KC705 RGMII example, each driven at its RGMII pins by the same PHY model (eb/core_tb.py, burst
mode) with the same frames, and the frames that come out compared byte for byte.

    python tests/interop/stack/core_echo.py [--sim iverilog|xsim|all] [--frames N] [--bug N]
                                            [--spaced 1] [--his-fix 1] [--core fast]

The frames: the PC's ARP request for 192.168.1.128, then --frames datagrams of 1 to 1472 bytes,
nine in ten to port 1234 (echoed) and one in ten to port 80 (dropped), with an ICMP echo request
now and then (dropped: neither core answers ping), each after a gap of 12 to 40 idle bytes. Both
cores must send the same frames: the ARP reply and one echo per datagram to port 1234, in order,
each a valid frame (FCS checked by the PHY model). --gap-max raises the gaps, --bug N plants bug N
of problem 10-01 in our udp_echo.

His fpga_core takes a request's header when the Ethernet transmitter is ready (tx_eth_hdr_ready)
instead of when the stack takes the reply, in all 33 example designs. Back to back, that loses
echoes: in the first 100 datagrams of seed 1 his core sends 81 of the 84 echoes due, the fourth to
the wrong port. So the bench runs his core in one of two ways that keep it to traffic it handles:
--spaced 1 sends each datagram after the echo before it has left (gaps of 4600 to 5000 idle bytes,
longer than the slowest echo), with his core as it is; --his-fix 1 keeps the traffic back to back
and gives his core the reply's own ready (tx_udp_hdr_ready), one line, as ours has. With neither,
the bench shows his losses and fails.

--core fast puts stage 11's fast echo (fast_udp_echo of problem 11-07, on the PHY's receive clock)
in the place of our fpga_core: it must send the very same frames as his core and ours, byte for
byte, only sooner. --bug N then plants bug N of problem 11-07.

His core runs in its own simulation, his files under their own names, with a wrapper that gives his
fpga_core the ports of ours (his buttons, switches and UART tied off). Like the stage 9 bench, his
udp_checksum_gen is compiled with always_comb for Icarus (see udp_stack.his_file).
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402

sys.path.insert(0, C.ROOT)
from eb import config, core_tb, sim as simmod  # noqa: E402

HIS_RTL = ["lfsr", "axis_gmii_rx", "axis_gmii_tx", "eth_mac_1g", "eth_mac_1g_rgmii", "eth_mac_1g_rgmii_fifo",
           "rgmii_phy_if", "ssio_ddr_in", "iddr", "oddr", "mac_ctrl_tx", "mac_ctrl_rx", "mac_pause_ctrl_tx",
           "mac_pause_ctrl_rx", "eth_axis_rx", "eth_axis_tx", "eth_arb_mux", "ip_arb_mux", "ip_complete", "ip",
           "ip_eth_rx", "ip_eth_tx", "arp", "arp_eth_rx", "arp_eth_tx", "arp_cache", "udp_complete", "udp",
           "udp_ip_rx", "udp_ip_tx", "udp_checksum_gen"]
HIS_AXIS = ["axis_async_fifo_adapter", "axis_async_fifo", "axis_adapter", "axis_fifo", "arbiter", "priority_encoder"]
HIS_CORE = os.path.join(C.ROOT, "ref", "verilog-ethernet", "example", "KC705", "fpga_rgmii", "rtl", "fpga_core.v")

WRAPPER = r"""`timescale 1ns / 1ps
// his fpga_core with the ports of ours
module fpga_core (
    input  wire clk, input wire clk90, input wire rst, output wire [7:0] led,
    input  wire phy_rx_clk, input wire [3:0] phy_rxd, input wire phy_rx_ctl,
    output wire phy_tx_clk, output wire [3:0] phy_txd, output wire phy_tx_ctl, output wire phy_reset_n);
fpga_core_his #(.TARGET("GENERIC")) his (
    .clk(clk), .clk90(clk90), .rst(rst),
    .btnu(1'b0), .btnl(1'b0), .btnd(1'b0), .btnr(1'b0), .btnc(1'b0), .sw(8'd0), .led(led),
    .phy_rx_clk(phy_rx_clk), .phy_rxd(phy_rxd), .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk), .phy_txd(phy_txd), .phy_tx_ctl(phy_tx_ctl),
    .phy_reset_n(phy_reset_n), .phy_int_n(1'b1),
    .uart_rxd(1'b1), .uart_txd(), .uart_rts(), .uart_cts(1'b1));
endmodule
"""


def frames_and_gaps(count, seed, gap_max, spaced=False):
    F = core_tb._frames_tool()
    rnd = random.Random(seed)
    pc, board = (core_tb.PC_MAC, core_tb.PC_IP), (core_tb.BOARD_MAC, core_tb.BOARD_IP)
    frames = [F.wire(F.arp_request(pc[0], pc[1], board[1]))]
    gaps = [12]
    expect = 1                                  # the ARP reply
    for n in range(count):
        kind = rnd.random()
        if kind < 0.05:
            icmp = bytes([8, 0, 0, 0, 0, 1, 0, n & 0xFF]) + bytes(rnd.randrange(256) for _ in range(rnd.randint(0, 40)))
            frames.append(F.wire(F.eth(board[0], pc[0], 0x0800, F.ipv4(pc[1], board[1], 1, icmp, ident=n))))
        else:
            dport = 1234 if kind < 0.9 else 80
            size = rnd.choice([1, 2, 17, 18, 19, 1472]) if rnd.random() < 0.2 else rnd.randint(1, 600)
            payload = bytes(rnd.randrange(256) for _ in range(size))
            frames.append(F.wire(F.udp_frame(pc[0], board[0], pc[1], board[1], rnd.randint(1024, 65535), dport,
                                             payload, ident=n)))
            expect += 1 if dport == 1234 else 0
        gaps.append(rnd.randint(4600, 5000) if spaced else rnd.randint(12, gap_max))
    return frames, gaps, expect


def our_files(bug=None):
    """fpga_core and everything it uses: from the problems once stage 10 is in, else the drafts."""
    from eb import problems as probmod, export
    _, by_id = probmod.load_all()
    if "02-fpga-core" in by_id:
        probs = export.closure(by_id)
        files = []
        for p in probs:
            code = p.part("solution design")
            if p.id == "01-udp-echo" and bug:
                code = p.mutants[bug - 1][1]
            files.append(("ours_%s.v" % p.id.replace("-", "_"), code))
        return files
    draft = os.path.join(C.ROOT, "reports", "m5_build", "stage10")
    files = []
    for pid in ("09-lfsr-full", "10-priority-encoder", "12-arbiter-block", "13-ones-complement-add", "07-memories",
                "06-sync-fifo", "07-axis-fifo", "03-ethertype-demux", "04-eth-arb-mux", "04-ip-eth-rx-checks",
                "05-ip-eth-tx", "06-ip", "02-arp-eth-rx", "03-arp-eth-tx", "04-arp-cache", "07-gateway",
                "08-ip-complete", "02-udp-ip-rx", "03-udp-ip-tx", "05-udp-checksum-gen", "06-udp", "07-udp-complete",
                "01-eth-axis-rx", "02-eth-axis-tx", "04-vendor-primitives", "05-axis-gmii-rx", "07-axis-gmii-tx",
                "06-eth-mac-1g", "07-async-fifo-drop", "08-eth-mac-1g-fifo", "05-rgmii-phy-if"):
        files.append(("ours_%s.v" % pid.replace("-", "_"), by_id[pid].part("solution design")))
    for name in ("udp_echo.v", "fpga_core.v"):
        with open(os.path.join(draft, name), encoding="utf-8") as f:
            files.append((name, f.read()))
    return files


HIS_READY = "assign rx_udp_hdr_ready = (tx_eth_hdr_ready && match_cond) || no_match;"


def his_files(fix=False):
    files = []
    for name in HIS_RTL:
        with open(os.path.join(C.REF, name + ".v"), encoding="utf-8") as f:
            text = f.read()
        if name == "udp_checksum_gen":
            text = text.replace("always @* begin", "always_comb begin")
        files.append(("his_" + name + ".v", text))
    for name in HIS_AXIS:
        with open(os.path.join(C.REF_AXIS, name + ".v"), encoding="utf-8") as f:
            files.append(("his_" + name + ".v", f.read()))
    with open(HIS_CORE, encoding="utf-8") as f:
        core = f.read().replace("module fpga_core", "module fpga_core_his", 1)
    if fix:
        assert core.count(HIS_READY) == 1
        core = core.replace(HIS_READY, "assign rx_udp_hdr_ready = (tx_udp_hdr_ready && match_cond) || no_match;")
    files.append(("his_fpga_core.v", core))
    files.append(("wrapper.v", WRAPPER))
    return files


def fast_files(bug=None):
    """fast_udp_echo of problem 11-07 and everything it uses."""
    from eb import problems as probmod, export
    _, by_id = probmod.load_all()
    files = []
    for p in export.closure(by_id, ("07-fast-echo",)):
        code = p.part("solution design")
        if p.id == "07-fast-echo" and bug:
            code = p.mutants[bug - 1][1]
        files.append(("ours_%s.v" % p.id.replace("-", "_"), code))
    return files


def run(files, sim, frames, gaps, sv, settle, dut="baseline"):
    # the sender 50 ppm slow, so that the clock crossing moves between frames
    tb, data = core_tb.testbench(frames, "burst", rx_ppm=-50.0, settle=settle, dut=dut)
    data.append(core_tb.gaps_file(gaps))
    cfg = config.load()
    tools = simmod.find_tools()
    limit = int(sum(len(f) + 20 + g for f, g in zip(frames, gaps)) * 8 * 3 + 600_000)
    res = simmod.simulate(files + [("tb.v", tb)], "tb", sv, sim, tools, cfg, wave=False, time_limit_ns=limit,
                          data=data, wall_limit_s=7200)
    out = core_tb._frames_tool().from_hex(res.get("out_frames") or "")
    return res, out


def main():
    a = C.args(__doc__, frames=300, extra=(("--gap-max", 40, "largest gap between frames, in idle bytes"),
                                           ("--spaced", 0, "1: each datagram after the echo before it has left"),
                                           ("--his-fix", 0, "1: his core with the reply's own header ready"),
                                           ("--core", "baseline", "fast: stage 11's fast echo in the place of ours")))
    sims = simmod.available(simmod.find_tools()) if a.sim == "all" else [a.sim]
    frames, gaps, expect = frames_and_gaps(a.frames, a.seed, a.gap_max, bool(a.spaced))
    ok_all = True
    for sim in sims:
        if a.core == "fast":
            ours_res, ours = run(fast_files(a.bug), sim, frames, gaps, False, 2500, dut="fast")
        else:
            ours_res, ours = run(our_files(a.bug), sim, frames, gaps, False, 2500)
        his_res, his = run(his_files(bool(a.his_fix)), sim, frames, gaps, True, 2500)
        line = lambda r: [ln for ln in (r.get("log") or "").splitlines() if ln.startswith("frames in")]  # noqa: E731
        print("RESULT [%s] ours: %s (%d frames out) | his: %s (%d frames out) | expected %d" % (
            sim, (line(ours_res) or ["no summary"])[0], len(ours), (line(his_res) or ["no summary"])[0], len(his), expect))
        first = next((k for k in range(min(len(ours), len(his))) if ours[k] != his[k]), None)
        same = ours == his and len(ours) == expect and ours_res["verdict"] == "pass" and his_res["verdict"] == "pass"
        if first is not None:
            print("    first difference at output frame %d:\n      ours %s\n      his  %s" % (
                first, ours[first][:64].hex(), his[first][:64].hex()))
        elif len(ours) != len(his):
            print("    ours sent %d frames, his %d" % (len(ours), len(his)))
        for name, res in (("ours", ours_res), ("his", his_res)):
            if res["verdict"] != "pass":
                print("    %s: %s" % (name, (res.get("log") or "")[-1200:]))
        print("RESULT [%s] %s" % (sim, "PASS: the same %d frames out of both cores" % len(ours) if same else "FAIL"))
        ok_all = ok_all and same
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
