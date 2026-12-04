"""The testbench of the latency lab: it plays the PHY and the PC for a core at its RGMII pins and
writes what happened, frame by frame, into lab_out.txt (never to the output, which is capped).

What it measures, and how (docs/LATENCY.md says the same for readers):
- Times are integers of femtoseconds, read from $time in the small module eb_now, whose time unit
  is 1 fs. Nothing goes through real numbers.
- Receive pins. Each byte goes in as two nibbles: the low one is set 2 ns after a falling edge of
  phy_rx_clk and taken by the next rising edge, the high one is set 2 ns after that rising edge.
  A frame's first byte in is the rising edge that takes the low nibble of its SFD; its last byte in
  is the rising edge that takes the low nibble of its last FCS byte.
- Transmit pins. The testbench takes phy_txd on the rising edge of phy_tx_clk (the low nibble) and
  on the falling edge (the high nibble). First byte out: the rising edge that took the SFD's low
  nibble; last byte out: the rising edge that took the last FCS byte's low nibble.
- Between frames the receive pins carry exactly the scheduled number of idle bytes.
- Frames come from templates (eb/scenario.py): the testbench writes the frame's id into payload
  bytes 0 to 3 and the id inverted into bytes 4 to 7, and computes the FCS as the bytes go out.

Lines of lab_out.txt:
    S <n> <flags> <id> <bytes> <t_first_in> <t_last_in>       every frame sent
    R <id> <bytes> <t_first_out> <t_last_out>                  a timed echo out (mark EB 7A), good FCS
    O <kind> <bytes> <t_first_out> <t_last_out> <fcs_ok>       any other frame out (kind: arp_reply,
                                                               arp_request, udp, other, bad)
    H <link> <t_offer> <t_take>                                a header taken on a monitored link
    P <link> <id> <t_offer> <t_first> <t_last> <stalls> <beats> a frame's payload on a monitored link
    END <frames sent> <timed sent> <timed out> <t_end>
"""
import os

from . import scenario as scn_mod

TB = r"""`timescale 1ns / 1fs

module tb;

localparam NFRAMES = @NFRAMES@;
localparam NTBYTES = @NTBYTES@;
localparam NTMPL = @NTMPL@;
localparam SETTLE = @SETTLE@;            // clocks after a reset: the ARP cache clears its entries
localparam WAIT_MAX = @WAIT_MAX@;        // ns to wait for the replies before a frame sent alone
localparam END_WAIT = @END_WAIT@;        // ns to wait for the last replies
localparam FAULT_LATE_IN = @FAULT_LATE_IN@;
localparam FAULT_RESET_EARLY = @FAULT_RESET_EARLY@;   // a planted fault: reset with replies in flight
localparam PROG_EVERY = @PROG_EVERY@;

localparam F_TIMED = 1, F_ALONE = 2, F_RESET = 4, F_BADFCS = 8, F_COLD = 16, F_ARPREQ = 32;
localparam FAULT_ARP_EARLY = @FAULT_ARP_EARLY@;     // a planted fault: no wait for the core's ARP reply

// the board's clocks: 125 MHz, and the same clock 90 degrees later
reg clk = 1'b0, clk90 = 1'b0, rst = 1'b1;
always #4 clk = ~clk;
initial begin
    #2;
    forever #4 clk90 = ~clk90;
end

// the PHY's receive clock: the sender's own oscillator
reg phy_rx_clk = 1'b0;
initial begin
    #(@RX_PHASE@);
    forever #(@RX_HALF@) phy_rx_clk = ~phy_rx_clk;
end

reg  [3:0] phy_rxd = 4'd0;
reg        phy_rx_ctl = 1'b0;
wire [3:0] phy_txd;
wire       phy_tx_clk, phy_tx_ctl, phy_reset_n;
wire [7:0] led;

@DUT@

eb_now now();

// ---- the templates and the schedule ---------------------------------------------------
reg [7:0]  tbytes  [0:NTBYTES-1];
reg [31:0] t_start [0:NTMPL-1];
reg [15:0] t_len   [0:NTMPL-1];
reg [15:0] t_idoff [0:NTMPL-1];
reg [15:0] s_tmpl  [0:NFRAMES-1];
reg [31:0] s_gap   [0:NFRAMES-1];
reg [31:0] s_id    [0:NFRAMES-1];
reg [7:0]  s_flags [0:NFRAMES-1];
reg [15:0] s_aux   [0:NFRAMES-1];

reg [31:0] crc_tab [0:255];
integer ci, cj;
reg [31:0] cr;
initial begin
    for (ci = 0; ci < 256; ci = ci + 1) begin
        cr = ci;
        for (cj = 0; cj < 8; cj = cj + 1)
            cr = cr[0] ? ((cr >> 1) ^ 32'hEDB88320) : (cr >> 1);
        crc_tab[ci] = cr;
    end
end

integer fo;

// ---- the receive pins --------------------------------------------------------------------
reg [63:0] t_edge = 64'd0;

task rgmii_byte(input [7:0] d, input dv);
    begin
        @(negedge phy_rx_clk);
        #2 phy_rxd = d[3:0];
        phy_rx_ctl = dv;
        @(posedge phy_rx_clk);
        t_edge = now.fs(1'b0);
        #2 phy_rxd = d[7:4];
        phy_rx_ctl = dv;
    end
endtask

task idle(input integer n);
    integer k;
    begin
        for (k = 0; k < n; k = k + 1) rgmii_byte(8'h00, 1'b0);
    end
endtask

integer n_sent = 0, n_timed_sent = 0, n_timed_out = 0, n_arp_sent = 0;
reg [63:0] t_fi, t_li;
reg [31:0] crc;
reg [7:0]  b;
integer k, base, len, idoff, tmpl;

// one frame from template `tmpl`, with `id` and the flags of schedule entry `n` (-1: none)
task send(input integer n, input integer tmpl_i, input [31:0] id, input [7:0] flags);
    begin
        base = t_start[tmpl_i];
        len = t_len[tmpl_i];
        idoff = t_idoff[tmpl_i];
        for (k = 0; k < 7; k = k + 1) rgmii_byte(8'h55, 1'b1);
        rgmii_byte(8'hD5, 1'b1);
        t_fi = t_edge;
        crc = 32'hFFFFFFFF;
        for (k = 0; k < len; k = k + 1) begin
            b = tbytes[base + k];
            if (idoff != 0 && k >= idoff && k < idoff + 4)
                b = id >> (8 * (3 - (k - idoff)));
            else if (idoff != 0 && k >= idoff + 4 && k < idoff + 8)
                b = ~(id >> (8 * (7 - (k - idoff))));
            crc = (crc >> 8) ^ crc_tab[(crc ^ b) & 32'hFF];
            rgmii_byte(b, 1'b1);
            if (FAULT_LATE_IN && k == 0) t_fi = t_edge;     // a planted fault: one byte late
        end
        crc = ~crc;
        if (flags & F_BADFCS) crc = crc ^ 32'h80000000;
        rgmii_byte(crc[7:0], 1'b1);
        rgmii_byte(crc[15:8], 1'b1);
        rgmii_byte(crc[23:16], 1'b1);
        rgmii_byte(crc[31:24], 1'b1);
        t_li = t_edge;
        $fwrite(fo, "S %0d %0d %0d %0d %0d %0d\n", n, flags, id, len + 4, t_fi, t_li);
        n_sent = n_sent + 1;
        if (flags & F_ARPREQ) n_arp_sent = n_arp_sent + 1;
        if (flags & F_TIMED) n_timed_sent = n_timed_sent + 1;
    end
endtask

// ---- the transmit pins -------------------------------------------------------------------
reg [3:0]  lo;
reg        en_lo = 1'b0;
reg [63:0] t_lo_edge = 64'd0, t_fo, t_lo, t_byte;
reg [7:0]  fr [0:2047];
integer    n_out = 0, tx_quiet = 1000, k2, n_arp_req = 0, n_arp_rep = 0;
reg        in_frame = 1'b0, got_sfd = 1'b0, marked = 1'b0;
reg [31:0] crc_out;
// what the sender may read of the transmit side: copies written with nonblocking assignments,
// so that the sender, waking at the same instant as an edge of the transmit clock, reads the
// same values on every simulator
reg        in_frame_q = 1'b0;
integer    n_timed_out_q = 0, n_arp_req_q = 0, n_arp_ans = 0, n_arp_rep_q = 0;

always @(posedge phy_tx_clk) begin
    lo <= phy_txd;
    en_lo <= phy_tx_ctl;
    t_lo_edge <= now.fs(1'b0);
    if (phy_tx_ctl || in_frame) tx_quiet <= 0;
    else if (tx_quiet < 1000) tx_quiet <= tx_quiet + 1;
end

always @(negedge phy_tx_clk) begin
    if (en_lo) begin
        if (!in_frame) begin
            in_frame = 1'b1;
            got_sfd = 1'b0;
            marked = 1'b0;
            n_out = 0;
        end
        // the falling edge carries TX_EN xor TX_ER: a difference from the rising edge is an error
        if (phy_tx_ctl !== en_lo) marked = 1'b1;
        if (!got_sfd) begin
            if ({phy_txd, lo} == 8'hD5) begin
                got_sfd = 1'b1;
                t_fo = t_lo_edge;
            end
        end else begin
            if (n_out < 2048) fr[n_out] = {phy_txd, lo};
            n_out = n_out + 1;
            t_lo = t_lo_edge;
        end
    end else if (in_frame) begin
        in_frame = 1'b0;
        crc_out = 32'hFFFFFFFF;
        for (k2 = 0; k2 < n_out && k2 < 2048; k2 = k2 + 1)
            crc_out = (crc_out >> 8) ^ crc_tab[(crc_out ^ fr[k2]) & 32'hFF];
        if (marked) begin
            // the transmit error (tx_ctl different on the falling edge): the PHY sends an
            // invalid symbol and the receiver drops the frame
            $fwrite(fo, "O marked %0d %0d %0d 0\n", n_out, t_fo, t_lo);
        end else if (!got_sfd || n_out < 64 || crc_out !== 32'hDEBB20E3) begin
            $fwrite(fo, "O bad %0d %0d %0d 0\n", n_out, t_fo, t_lo);
        end else if (fr[12] == 8'h08 && fr[13] == 8'h06) begin
            if (fr[21] == 8'h01) begin
                n_arp_req = n_arp_req + 1;
                $fwrite(fo, "O arp_request %0d %0d %0d 1\n", n_out, t_fo, t_lo);
            end else begin
                n_arp_rep = n_arp_rep + 1;
                $fwrite(fo, "O arp_reply %0d %0d %0d 1\n", n_out, t_fo, t_lo);
            end
        end else if (fr[12] == 8'h08 && fr[13] == 8'h00 && fr[23] == 8'd17 && fr[50] == 8'hEB && fr[51] == 8'h7A) begin
            $fwrite(fo, "R %0d %0d %0d %0d\n", {fr[42], fr[43], fr[44], fr[45]}, n_out, t_fo, t_lo);
            n_timed_out = n_timed_out + 1;
        end else if (fr[12] == 8'h08 && fr[13] == 8'h00 && fr[23] == 8'd17) begin
            $fwrite(fo, "O udp %0d %0d %0d 1\n", n_out, t_fo, t_lo);
        end else begin
            $fwrite(fo, "O other %0d %0d %0d 1\n", n_out, t_fo, t_lo);
        end
    end
    in_frame_q <= in_frame;
    n_timed_out_q <= n_timed_out;
    n_arp_req_q <= n_arp_req;
    n_arp_rep_q <= n_arp_rep;
end

@MONITOR@

@EXTRA@

// ---- the run -----------------------------------------------------------------------------
integer f, w, cur;

task do_reset;
    begin
        @(negedge dut_clk);
        rst = 1'b1;
        repeat (10) @(negedge dut_clk);
        rst = 1'b0;
        repeat (SETTLE) @(negedge dut_clk);
    end
endtask

// idle until every timed echo sent so far is out, the core has answered every ARP request the PC
// sent (its slow path may answer microseconds later than the line goes quiet), and the transmit
// pins are quiet; answer the core's ARP request for the sender of a datagram that comes from an
// address it has not seen
task wait_quiet;
    begin
        w = 0;
        while ((n_timed_out_q < n_timed_sent || (n_arp_rep_q < n_arp_sent && !FAULT_ARP_EARLY) || tx_quiet < 12 || in_frame_q)
               && w < WAIT_MAX) begin
            if (n_arp_req_q > n_arp_ans && cur >= 0 && (s_flags[cur] & F_COLD)) begin
                n_arp_ans = n_arp_ans + 1;
                idle(12);
                send(-1, s_aux[cur], 32'd0, 8'd0);
                w = w + 8 * 12;
            end else begin
                idle(1);
                w = w + 8;
            end
        end
    end
endtask

initial begin
@DUMP@
    $readmemh("lab_tbytes.mem", tbytes);
    $readmemh("lab_tstart.mem", t_start);
    $readmemh("lab_tlen.mem", t_len);
    $readmemh("lab_tidoff.mem", t_idoff);
    $readmemh("lab_stmpl.mem", s_tmpl);
    $readmemh("lab_sgap.mem", s_gap);
    $readmemh("lab_sid.mem", s_id);
    $readmemh("lab_sflags.mem", s_flags);
    $readmemh("lab_saux.mem", s_aux);
    fo = $fopen("lab_out.txt", "w");
    cur = -1;
    // count no edge at time 0: a clock's first step from x to 0 there is a falling edge to one
    // simulator and not to another
    #100;
    repeat (10) @(negedge dut_clk);
    rst = 1'b0;
    repeat (SETTLE) @(negedge dut_clk);
    for (f = 0; f < NFRAMES; f = f + 1) begin
        if (s_flags[f] & F_RESET) begin
            // every reply out (and the ARP request of the datagram before answered) first
            idle(1);
            if (!FAULT_RESET_EARLY) wait_quiet;
            do_reset;
        end
        if (s_flags[f] & F_ALONE) begin
            idle(1);
            wait_quiet;
        end
@DUMP_ON@
        cur = f;
        idle(s_gap[f]);
        send(f, s_tmpl[f], s_id[f], s_flags[f]);
        if (PROG_EVERY > 0 && (f + 1) % PROG_EVERY == 0) begin
            $display("PROG %0d %0d", f + 1, NFRAMES);
            $fflush(fo);
        end
    end
    idle(1);
    w = 0;
    while ((n_timed_out_q < n_timed_sent || (n_arp_rep_q < n_arp_sent && !FAULT_ARP_EARLY) || tx_quiet < 12 || in_frame_q)
           && w < END_WAIT) begin
        if (n_arp_req_q > n_arp_ans && cur >= 0 && (s_flags[cur] & F_COLD)) begin
            n_arp_ans = n_arp_ans + 1;
            idle(12);
            send(-1, s_aux[cur], 32'd0, 8'd0);
        end else
            idle(1);
        w = w + 8;
    end
    idle(64);
    $fwrite(fo, "END %0d %0d %0d %0d\n", n_sent, n_timed_sent, n_timed_out, now.fs(1'b0));
    $fclose(fo);
    $display("frames sent %0d, timed %0d, timed echoes out %0d", n_sent, n_timed_sent, n_timed_out);
    $display("TEST PASSED");
    $finish;
end

endmodule

`timescale 1fs / 1fs
module eb_now;
    // the time in femtoseconds, as an integer: this module's time unit is 1 fs
    function [63:0] fs;
        input dummy;
        begin
            fs = $time;
        end
    endfunction
endmodule
"""

DUT_BASELINE = """wire dut_clk = clk;
fpga_core dut (
    .clk(clk), .clk90(clk90), .rst(rst), .led(led),
    .phy_rx_clk(phy_rx_clk), .phy_rxd(phy_rxd), .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk), .phy_txd(phy_txd), .phy_tx_ctl(phy_tx_ctl), .phy_reset_n(phy_reset_n)
);"""

# the fast core of the course runs on the PHY's receive clock; its transmit clock pin is that
# clock 2 ns later, as the board's 90 degree copy makes it
DUT_FAST = """wire dut_clk = phy_rx_clk;
reg phy_rx_clk90 = 1'b0;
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

# the devices of known delay of tests/latency/: the core's pins, nothing else
DUT_DEVICE = """wire dut_clk = @CLK@;
@MODULE@ #(.K(@K@)) dut (
    .clk(clk), .clk90(clk90), .rst(rst), .led(led),
    .phy_rx_clk(phy_rx_clk), .phy_rxd(phy_rxd), .phy_rx_ctl(phy_rx_ctl),
    .phy_tx_clk(phy_tx_clk), .phy_txd(phy_txd), .phy_tx_ctl(phy_tx_ctl), .phy_reset_n(phy_reset_n)
);"""

PIN_DUMP = """    $dumpfile("dump.vcd");
    $dumpvars(1, tb.phy_rx_clk, tb.phy_rxd, tb.phy_rx_ctl, tb.phy_tx_clk, tb.phy_txd, tb.phy_tx_ctl);"""

# where the id of a timed echo starts in a frame as each layer carries it
ID_OFFSET = {"gmii": 43, "frame": 42, "eth": 28, "ip": 8, "udp": 0}


def monitor_text(links, late=False):
    """Verilog that watches each link (a dict of stack.json) by hierarchical reference and writes
    H and P lines. Nothing in the design under test is touched. late (a planted fault for the
    lab's own check): every time on a link is taken one clock late."""
    text = _monitor_text(links)
    return text.replace("now.fs(1'b0)", "(now.fs(1'b0) + 64'd8000000)") if late else text


def _monitor_text(links):
    out = ["// ---- the links between the modules, watched from outside the design ----"]
    for i, link in enumerate(links):
        p = lambda key: "dut." + link[key]  # noqa: E731
        clk, data, valid = p("clock"), p("data"), p("valid")
        ready = p("ready") if link.get("ready") else "1'b1"
        last = p("last") if link.get("last") else None
        gmii = link["layer"] == "gmii"
        off = ID_OFFSET[link["layer"]]
        v = "m%d" % i
        out.append("// link %d: %s (%s to %s)" % (i, link["id"], link["from"], link["to"]))
        out.append("reg %s_v = 1'b0, %s_f = 1'b0, %s_h = 1'b0, %s_s = 1'b0;" % (v, v, v, v))
        out.append("reg [63:0] %s_tv = 0, %s_tf = 0, %s_tl = 0, %s_th = 0;" % (v, v, v, v))
        out.append("reg [31:0] %s_id = 0;" % v)
        out.append("reg [15:0] %s_mk = 0;" % v)
        out.append("integer %s_p = 0, %s_st = 0;" % (v, v))
        out.append("always @(posedge %s) begin" % clk)
        if link.get("hdr_valid") or link.get("hdr_valid_n"):
            # a header beside the payload; hdr_valid_n names a signal that is low while one waits
            hv = p("hdr_valid") if link.get("hdr_valid") else "!" + p("hdr_valid_n")
            hr = p("hdr_ready") if link.get("hdr_ready") else "1'b1"
            out.append("    if (%s && !%s_h) begin %s_h = 1'b1; %s_th = now.fs(1'b0); end" % (hv, v, v, v))
            out.append('    if (%s && %s) begin $fwrite(fo, "H %d %%0d %%0d\\n", %s_th, now.fs(1\'b0)); %s_h = 1\'b0; end'
                       % (hv, hr, i, v, v))
        out.append("    if (%s) begin" % valid)
        out.append("        if (!%s_f && !%s_v) begin %s_v = 1'b1; %s_tv = now.fs(1'b0); end" % (v, v, v, v))
        out.append("        if (%s) begin" % ready)
        out.append("            if (!%s_f) begin %s_f = 1'b1; %s_tf = now.fs(1'b0); %s_p = 0; %s_st = 0; %s_id = 0; %s_mk = 0; %s_s = 1'b0; end"
                   % (v, v, v, v, v, v, v, v))
        if gmii:
            # a GMII link carries the preamble: the frame's first byte is its SFD, as at the pins
            out.append("            if (!%s_s) begin" % v)
            out.append("                if (%s == 8'hD5) begin %s_s = 1'b1; %s_tf = now.fs(1'b0); %s_tv = %s_tf; %s_p = 0; end"
                       % (data, v, v, v, v, v))
            out.append("            end else begin")
            out.append("                %s_p = %s_p + 1;" % (v, v))
            out.append("            end")
            out.append("            if (%s_s && %s_p >= %d && %s_p < %d) %s_id = {%s_id[23:0], %s};" % (v, v, off, v, off + 4, v, v, data))
            out.append("            if (%s_s && (%s_p == %d || %s_p == %d)) %s_mk = {%s_mk[7:0], %s};" % (v, v, off + 8, v, off + 9, v, v, data))
            out.append("            if (%s_s) %s_tl = now.fs(1'b0);" % (v, v))
        else:
            out.append("            if (%s_p >= %d && %s_p < %d) %s_id = {%s_id[23:0], %s};" % (v, off, v, off + 4, v, v, data))
            out.append("            if (%s_p == %d || %s_p == %d) %s_mk = {%s_mk[7:0], %s};" % (v, off + 8, v, off + 9, v, v, data))
            out.append("            %s_tl = now.fs(1'b0);" % v)
            out.append("            %s_p = %s_p + 1;" % (v, v))
        if last:
            out.append("            if (%s) begin" % last)
            out.append('                if (%s_mk == 16\'hEB7A) $fwrite(fo, "P %d %%0d %%0d %%0d %%0d %%0d %%0d\\n", %s_id, %s_tv, %s_tf, %s_tl, %s_st, %s_p);'
                       % (v, i, v, v, v, v, v, v))
            out.append('                else $fwrite(fo, "P %d -1 %%0d %%0d %%0d %%0d %%0d\\n", %s_tv, %s_tf, %s_tl, %s_st, %s_p);'
                       % (i, v, v, v, v, v))
            out.append("                %s_f = 1'b0; %s_v = 1'b0;" % (v, v))
            out.append("            end")
        out.append("        end else if (%s_f) %s_st = %s_st + 1;" % (v, v, v))
        out.append("    end")
        if not last:
            out.append("    if (!%s && %s_f) begin" % (valid, v))
            out.append('        if (%s_mk == 16\'hEB7A) $fwrite(fo, "P %d %%0d %%0d %%0d %%0d %%0d %%0d\\n", %s_id, %s_tv, %s_tf, %s_tl, %s_st, %s_p + 1);'
                       % (v, i, v, v, v, v, v, v))
            out.append('        else $fwrite(fo, "P %d -1 %%0d %%0d %%0d %%0d %%0d\\n", %s_tv, %s_tf, %s_tl, %s_st, %s_p + 1);'
                       % (i, v, v, v, v, v))
            out.append("        %s_f = 1'b0; %s_v = 1'b0;" % (v, v))
            out.append("    end")
        out.append("end")
    return "\n".join(out)


def data_files(sch):
    """The memory files the testbench reads, for a Schedule."""
    tbytes, starts, lens, idoffs = [], [], [], []
    for t in sch.templates:
        starts.append(len(tbytes))
        lens.append(len(t["bytes"]))
        idoffs.append(t["idoff"])
        tbytes.extend(t["bytes"])
    cols = list(zip(*sch.frames)) if sch.frames else [[], [], [], [], []]
    files = [("lab_tbytes.mem", tbytes), ("lab_tstart.mem", starts), ("lab_tlen.mem", lens),
             ("lab_tidoff.mem", idoffs), ("lab_stmpl.mem", cols[0]), ("lab_sgap.mem", cols[1]),
             ("lab_sid.mem", cols[2]), ("lab_sflags.mem", cols[3]), ("lab_saux.mem", cols[4])]
    return [(name, "".join("%x\n" % v for v in values) or "0\n") for name, values in files]


def fsm_text(fsms):
    """Verilog that writes a line "T <index> <from> <to>" the first time each state machine of
    `fsms` ([(clock path, state register path)] under the design) makes each transition; a state
    that holds for a clock counts as a transition to itself."""
    out = ["// ---- the state machines' transitions, watched from outside the design ----"]
    for i, (clk, reg) in enumerate(fsms):
        v = "fs%d" % i
        out.append("reg [7:0] %s_prev = 8'hFF;" % v)
        out.append("reg %s_seen [0:65535];" % v)
        out.append("integer %s_k; initial for (%s_k = 0; %s_k < 65536; %s_k = %s_k + 1) %s_seen[%s_k] = 1'b0;" % ((v,) * 7))
        out.append("always @(posedge dut.%s) begin" % clk)
        out.append("    if (%s_prev != 8'hFF && !%s_seen[{%s_prev, 8'd0} | dut.%s]) begin" % (v, v, v, reg))
        out.append("        %s_seen[{%s_prev, 8'd0} | dut.%s] = 1'b1;" % (v, v, reg))
        out.append('        $fwrite(fo, "T %d %%0d %%0d\\n", %s_prev, dut.%s);' % (i, v, reg))
        out.append("    end")
        out.append("    %s_prev = dut.%s;" % (v, reg))
        out.append("end")
    return "\n".join(out)


def dump_text(signals, from_frame=None):
    """$dumpvars for signals under the design; from_frame: dump only from that frame on."""
    lines = ['    $dumpfile("dump.vcd");']
    lines += ["    $dumpvars(0, %s);" % ", ".join("tb.dut." + x for x in signals[i:i + 4]) for i in range(0, len(signals), 4)]
    if from_frame is not None:
        lines.append("    $dumpoff;")
    return "\n".join(lines)


def testbench(sch, clock, dut="baseline", links=(), dump_pins=False, fault=None, settle=1000,
              wait_max_ns=200000, end_wait_ns=400000, prog_every=1000, device=None, extra="",
              dump_signals=(), dump_from=None):
    """(tb text, data files) for a Schedule. clock: the scenario's clock dict. dut: "baseline",
    "fast" or "device" (then device = (module, K, clock of the device: "phy_rx_clk" or "clk")).
    dump_signals: paths under the design written to dump.vcd, from frame dump_from on if given."""
    half, phase, _ = scn_mod.rx_clock(clock)
    if dut == "fast":
        dut_text = DUT_FAST
    elif dut == "device":
        module, k, dclk = device
        dut_text = DUT_DEVICE.replace("@MODULE@", module).replace("@K@", str(int(k))).replace("@CLK@", dclk)
    else:
        dut_text = DUT_BASELINE
    ntb = sum(len(t["bytes"]) for t in sch.templates)
    text = (TB.replace("@NFRAMES@", str(max(1, len(sch.frames)))).replace("@NTBYTES@", str(max(1, ntb)))
            .replace("@NTMPL@", str(max(1, len(sch.templates)))).replace("@SETTLE@", str(int(settle)))
            .replace("@WAIT_MAX@", str(int(wait_max_ns))).replace("@END_WAIT@", str(int(end_wait_ns)))
            .replace("@FAULT_LATE_IN@", "1" if fault == "late_in" else "0")
            .replace("@FAULT_RESET_EARLY@", "1" if fault == "reset_early" else "0")
            .replace("@FAULT_ARP_EARLY@", "1" if fault == "arp_early" else "0")
            .replace("@PROG_EVERY@", str(int(prog_every)))
            .replace("@RX_HALF@", "%d.%06d" % divmod(half, 1_000_000))
            .replace("@RX_PHASE@", "%d.%06d" % divmod(phase, 1_000_000))
            .replace("@DUT@", dut_text)
            .replace("@MONITOR@", monitor_text(links, late=(fault == "late_link")) if links else "// no link is watched")
            .replace("@DUMP@", PIN_DUMP if dump_pins else dump_text(list(dump_signals), dump_from) if dump_signals
                     else "    // nothing is dumped")
            .replace("@DUMP_ON@", "        if (f == %d) $dumpon;" % int(dump_from) if dump_signals and dump_from is not None
                     else "        // the dump runs throughout")
            .replace("@EXTRA@", extra or "// nothing else is watched"))
    return text, data_files(sch)
