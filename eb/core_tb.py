"""A testbench that plays the PHY and the PC for fpga_core at its RGMII pins. The packet walk's
trace run, the board checks (tests/board/) and the interop bench of the whole core
(tests/interop/stack/core_echo.py) use it. The latency lab has a testbench of its own
(eb/labtb.py).

The PHY side: frames from in_frames.hex (whole frames with their FCS, in the hex format of
tools/frames.py) go into the receive pins with preamble and SFD, each nibble set up a quarter of a
period before the edge that samples it (an RGMII PHY with its receive delay on). The transmit pins
are read back on both edges of phy_tx_clk. Every frame that comes out is checked against its FCS.

Three modes:
- "walk": one frame at a time; after each, wait for the board's answer (or 40 us). The signals of
  the links named in static/data/stack.json are dumped to dump.vcd.
- "latency": every frame after its gap (gaps.mem, idle byte times before each frame), as fast as
  the gaps allow; for every UDP reply the testbench prints one line
      LAT <id> <bytes> <in_ps> <out_ps>
  where id is the first four payload bytes of the datagram (big endian), bytes the frame's length
  with its FCS, and the times those of the clock edges that sample the first nibble of the SFD at
  the receive and the transmit pins. The receive clock may run a few ppm off the board's clock.

- "burst": every frame after its gap, as in latency mode, but without LAT lines.

Frames out are also written to out_frames.hex (without preamble and FCS) for a capture.

The device under test is fpga_core of problem 10-02, or fast_udp_echo of problem 11-07, which runs
on the PHY's receive clock (latency and burst modes only: the walk follows fpga_core's names).
"""
import importlib.util
import os
import random

from . import config

PC_MAC, PC_IP = "02:00:00:00:00:01", "192.168.1.100"
BOARD_MAC, BOARD_IP = "02:00:00:00:00:00", "192.168.1.128"

TB = r"""`timescale 1ns / 1fs

module tb;

localparam NWORDS = @NWORDS@;
localparam NFRAMES = @NFRAMES@;
localparam LATENCY = @LATENCY@;       // frames after their gaps, LAT lines
localparam BURST = @BURST@;           // frames after their gaps, frames out written
localparam SETTLE = @SETTLE@;

// the board's clocks: 125 MHz, and the same clock 90 degrees later
reg clk = 1'b0, clk90 = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
initial begin
    #2;
    forever #4 clk90 = ~clk90;
end

// the PHY's receive clock comes from its own oscillator
reg phy_rx_clk = 1'b0;
initial begin
    #1.37;
    forever #(@RX_HALF@) phy_rx_clk = ~phy_rx_clk;
end

reg  [3:0] phy_rxd = 4'd0;
reg        phy_rx_ctl = 1'b0;
wire [3:0] phy_txd;
wire       phy_tx_clk, phy_tx_ctl, phy_reset_n;
wire [7:0] led;

@DUT@

reg [8:0] mem [0:NWORDS-1];
reg [31:0] gaps [0:NFRAMES-1];
integer errors = 0;

// ---- the receive pins ------------------------------------------------------------------
// low nibble and dv for the rising edge, high nibble and dv (no error) for the falling edge
task rgmii_byte(input [7:0] d, input dv);
    begin
        @(negedge phy_rx_clk);
        #2 phy_rxd = d[3:0];
        phy_rx_ctl = dv;
        @(posedge phy_rx_clk);
        #2 phy_rxd = d[7:4];
        phy_rx_ctl = dv;
    end
endtask

real t_in [0:NFRAMES-1];
integer len_in [0:NFRAMES-1];
integer pos = 0, sent = 0;

task send_frame;
    integer k, n;
    begin
        for (k = 0; k < 7; k = k + 1) rgmii_byte(8'h55, 1'b1);
        // the SFD: its first nibble is sampled by the next rising edge
        @(negedge phy_rx_clk);
        #2 phy_rxd = 4'h5;
        phy_rx_ctl = 1'b1;
        @(posedge phy_rx_clk);
        t_in[sent] = $realtime;
        #2 phy_rxd = 4'hD;
        n = 0;
        while (!mem[pos][8]) begin
            rgmii_byte(mem[pos][7:0], 1'b1);
            pos = pos + 1;
            n = n + 1;
        end
        rgmii_byte(mem[pos][7:0], 1'b1);
        pos = pos + 1;
        len_in[sent] = n + 1;
        rgmii_byte(8'h00, 1'b0);
        sent = sent + 1;
    end
endtask

// ---- the transmit pins -----------------------------------------------------------------
reg [3:0] lo;
reg       en_lo;
real      t_lo, t_sfd;
reg [7:0] fr [0:2047];
integer   n_out = 0, n_udp = 0, n_arp = 0, n_bad = 0, k2, fout;
reg       in_frame = 1'b0, got_sfd = 1'b0;
reg [31:0] crc;

function [31:0] crc_byte(input [31:0] c, input [7:0] d);
    integer b;
    begin
        crc_byte = c;
        for (b = 0; b < 8; b = b + 1)
            crc_byte = (crc_byte[0] ^ d[b]) ? (crc_byte >> 1) ^ 32'hEDB88320 : (crc_byte >> 1);
    end
endfunction

always @(posedge phy_tx_clk) begin
    lo <= phy_txd;
    en_lo <= phy_tx_ctl;
    t_lo <= $realtime;
end

always @(negedge phy_tx_clk) begin
    if (en_lo) begin
        if (!in_frame) begin
            in_frame = 1'b1;
            got_sfd = 1'b0;
            n_out = 0;
        end
        if (!got_sfd) begin
            if ({phy_txd, lo} == 8'hD5) begin
                got_sfd = 1'b1;
                t_sfd = t_lo;
            end
        end else begin
            if (n_out < 2048) fr[n_out] = {phy_txd, lo};
            n_out = n_out + 1;
        end
    end else if (in_frame) begin
        in_frame = 1'b0;
        crc = 32'hFFFFFFFF;
        for (k2 = 0; k2 < n_out; k2 = k2 + 1) crc = crc_byte(crc, fr[k2]);
        if (!got_sfd || n_out < 64 || crc !== 32'hDEBB20E3) begin
            $display("t=%0t: a frame of %0d bytes with a bad FCS or no SFD came out", $realtime, n_out);
            n_bad = n_bad + 1;
            errors = errors + 1;
        end else begin
            if (!LATENCY)
                for (k2 = 0; k2 < n_out - 4; k2 = k2 + 1)
                    $fwrite(fout, "%03x\n", fr[k2] | ((k2 == n_out - 5) ? 9'h100 : 9'h000));
            if (fr[12] == 8'h08 && fr[13] == 8'h06) n_arp = n_arp + 1;
            if (fr[12] == 8'h08 && fr[13] == 8'h00 && fr[23] == 8'd17) begin
                n_udp = n_udp + 1;
                // times in ps; printed as reals, since they pass 2**31 ps after 2 ms
                if (LATENCY)
                    $display("LAT %0d %0d %0.0f %0.0f", {fr[42], fr[43], fr[44], fr[45]}, n_out,
                             t_in[{fr[42], fr[43], fr[44], fr[45]}] * 1000.0, t_sfd * 1000.0);
            end
        end
    end
end

// ---- the run ---------------------------------------------------------------------------
integer f, replies, wait_ns;

initial begin
@DUMP@
    $readmemh("in_frames.hex", mem);
    if (LATENCY || BURST) $readmemh("gaps.mem", gaps);
    fout = $fopen("out_frames.hex", "w");
    repeat (10) @(posedge clk);
    rst = 1'b0;
    repeat (SETTLE) @(posedge clk);
    for (f = 0; f < NFRAMES; f = f + 1) begin
        if (LATENCY || BURST) begin
            repeat (gaps[f]) rgmii_byte(8'h00, 1'b0);
            send_frame;
        end else begin
            replies = n_udp + n_arp;
            send_frame;
            wait_ns = 0;
            while (n_udp + n_arp == replies && wait_ns < 40000) begin
                #100;
                wait_ns = wait_ns + 100;
            end
            #2000;
        end
    end
    // what is still on its way
    wait_ns = 0;
    while ((LATENCY || BURST) && n_udp + n_arp < NFRAMES && wait_ns < 200000) begin
        #1000;
        wait_ns = wait_ns + 1000;
    end
    #5000;
    $fclose(fout);
    $display("frames in %0d, out: %0d UDP, %0d ARP, %0d bad", sent, n_udp, n_arp, n_bad);
    if (errors == 0) $display("TEST PASSED");
    else             $display("TEST FAILED: %0d errors", errors);
    $finish;
end

endmodule
"""


DUT_BASELINE = """fpga_core dut (
    .clk(clk), .clk90(clk90), .rst(rst), .led(led),
    .phy_rx_clk(phy_rx_clk), .phy_rxd(phy_rxd), .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk), .phy_txd(phy_txd), .phy_tx_ctl(phy_tx_ctl), .phy_reset_n(phy_reset_n)
);"""

# the fast core of problem 11-07 runs on the PHY's receive clock; its transmit clock pin is that
# clock 2 ns later, as the board's 90 degree clock would make it
DUT_FAST = """reg phy_rx_clk90 = 1'b0;
always @(phy_rx_clk) phy_rx_clk90 <= #2 phy_rx_clk;

fast_udp_echo dut (
    .clk(phy_rx_clk), .clk90(phy_rx_clk90), .rst(rst), .led(led),
    .phy_rx_clk(phy_rx_clk), .phy_rxd(phy_rxd), .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk), .phy_txd(phy_txd), .phy_tx_ctl(phy_tx_ctl), .phy_reset_n(phy_reset_n),
    .m_udp_hdr_valid(), .m_udp_hdr_ready(1'b1), .m_udp_ip_source_ip(), .m_udp_source_port(),
    .m_udp_dest_port(), .m_udp_length(), .m_udp_payload_axis_tdata(), .m_udp_payload_axis_tvalid(),
    .m_udp_payload_axis_tready(1'b1), .m_udp_payload_axis_tlast(), .m_udp_payload_axis_tuser(),
    .s_udp_hdr_valid(1'b0), .s_udp_hdr_ready(), .s_udp_ip_dest_ip(32'd0), .s_udp_source_port(16'd0),
    .s_udp_dest_port(16'd0), .s_udp_length(16'd0), .s_udp_payload_axis_tdata(8'd0),
    .s_udp_payload_axis_tvalid(1'b0), .s_udp_payload_axis_tready(), .s_udp_payload_axis_tlast(1'b0),
    .s_udp_payload_axis_tuser(1'b0),
    .tap_rx_tdata(), .tap_rx_tvalid(), .tap_rx_tlast(), .tap_tx_tdata(), .tap_tx_tvalid(), .tap_tx_tlast()
);"""


def _frames_tool():
    spec = importlib.util.spec_from_file_location("eb_tools_frames", os.path.join(config.TOOLS_DIR, "frames.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def walk_frames():
    """The packet walk: the PC asks who has the board's address, then sends the running datagram
    ("hey", port 1234 to port 1234). Returns (name, frame on the wire with padding and FCS)."""
    F = _frames_tool()
    req = F.arp_request(PC_MAC, PC_IP, BOARD_IP)
    udp = F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, BOARD_IP, 1234, 1234, b"hey")
    return [("ARP request", F.wire(req)), ("UDP datagram", F.wire(udp))]


def latency_frames(count, seed=1, sizes=None):
    """Frames for latency mode (the board checks): an ARP request, then `count` datagrams to port 1234. Frame sizes (with the
    FCS): three in ten exactly 64 bytes, three in ten exactly 1500, the rest anything from 65 to
    1518 (or drawn from `sizes`). Each comes after a random gap of 12 idle bytes up to one and a
    half times its own length, so the link is a little over half busy and a queue builds only now
    and then. A datagram's payload starts with its number (1, 2, ...). Returns (frames, gaps)."""
    F = _frames_tool()
    rnd = random.Random(seed)
    frames = [F.wire(F.arp_request(PC_MAC, PC_IP, BOARD_IP))]
    gaps = [12]
    for n in range(1, count + 1):
        if sizes:
            size = rnd.choice(sizes)
        else:
            r = rnd.random()
            size = 64 if r < 0.3 else 1500 if r < 0.6 else rnd.randint(65, 1518)
        payload_len = max(4, size - 4 - 14 - 20 - 8)
        payload = n.to_bytes(4, "big") + bytes(rnd.randrange(256) for _ in range(payload_len - 4))
        frames.append(F.wire(F.udp_frame(PC_MAC, BOARD_MAC, PC_IP, BOARD_IP, 50000, 1234, payload, ident=n & 0xFFFF)))
        gaps.append(rnd.randint(12, max(12, size * 3 // 2)))
    return frames, gaps


def testbench(frames, mode, rx_ppm=0.0, dump=(), settle=1000, dut="baseline"):
    """(tb text, data files) for `frames` (bytes with FCS). `dump` lists the signals to record,
    as paths under the dut (walk mode). `settle`: clocks after reset before the first frame; the
    ARP cache clears its 512 entries after reset, one per clock, and learns nothing meanwhile.
    `dut`: "baseline" (fpga_core of problem 10-02) or "fast" (fast_udp_echo of problem 11-07).
    rx_ppm: the PHY's receive clock against the board's, positive when it is faster."""
    F = _frames_tool()
    words = sum(len(f) for f in frames)
    # rx_ppm > 0: the sender's clock is faster than the board's, as in the latency lab
    half = 4.0 / (1.0 + rx_ppm * 1e-6)
    if dump:
        lines = ['    $dumpfile("dump.vcd");']
        lines += ["    $dumpvars(0, %s);" % ", ".join("tb.dut." + s for s in dump[i:i + 4])
                  for i in range(0, len(dump), 4)]
        dump_text = "\n".join(lines)
    else:
        dump_text = "    // nothing is dumped"
    tb = (TB.replace("@NWORDS@", str(words)).replace("@NFRAMES@", str(len(frames)))
          .replace("@LATENCY@", "1" if mode == "latency" else "0")
          .replace("@BURST@", "1" if mode == "burst" else "0").replace("@SETTLE@", str(int(settle)))
          .replace("@RX_HALF@", "%.6f" % half).replace("@DUMP@", dump_text)
          .replace("@DUT@", DUT_FAST if dut == "fast" else DUT_BASELINE))
    data = [("in_frames.hex", F.to_hex(frames))]
    return tb, data


def gaps_file(gaps):
    return ("gaps.mem", "".join("%x\n" % g for g in gaps))
