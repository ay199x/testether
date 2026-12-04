# Curriculum

102 problems in 12 stages. A problem marked **S** is on the spine: its design is in the final
Ethernet core. The others are warm-ups, stepping stones and testbench drills.

Starting point for the learner: `assign`, `always`, `if`, and a simple state machine.
File ids are `<nn>-<name>.ebp` inside the stage folder. "Real file" names are in
`ref/verilog-ethernet/rtl/` unless a path is given. The repository has no KR260 example.

## Stage 0. Verilog toolbox (`00-toolbox`)

Real files: `sync_reset.v`, `priority_encoder.v` and `arbiter.v` in `lib/axis/rtl/`;
`sync_signal.v` in `example/Arty/fpga/rtl/` (and other example folders).
Testbench skills: clock and reset, falling-edge driving, `!==`, tasks, the verdict line, loops,
two instances, corner cases then random, round trips and properties, two clocks.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | first-testbench | what a testbench is, races, `!==`, tasks | `reg_en` | |
| 2 | parameters | `parameter`, `$clog2`, `localparam`, override at the instance | `counter` | |
| 3 | generate-loops | `genvar`, `generate for`, `generate if` | `bit_reverse` | |
| 4 | loops-in-always | `for` in `always @*`, blocking assignment, defaults | `popcount` | |
| 5 | functions | functions, tasks versus functions, constant functions | `gray_conv` | S |
| 6 | fsm-reg-next | `state_reg` / `state_next`, `localparam` states, reset at the end, `` `default_nettype none `` | `sfd_detect` (finds 55 ... 55 D5 in a byte stream) | |
| 7 | memories | `reg` arrays, RAM inference, read during write | `ram_sdp` (simple dual-port RAM) | S |
| 8 | sync-signal | two clocks, metastability, two-flop synchronizer | `sync_signal` | S |
| 9 | sync-reset | async assert, synchronous release | `sync_reset` | S |
| 10 | priority-encoder | `casez`, priority by loop | `priority_encoder` (as lib/axis) | S |
| 11 | arbiter | round robin with a mask | `arbiter` (round robin and fixed priority) | S |
| 12 | arbiter-block | holding a grant until the request drops or an acknowledge | `arbiter` (with `ARB_BLOCK`, `ARB_BLOCK_ACK`) | S |
| 13 | ones-complement-add | widths, carries, end-around carry | `oc_add16` | S |

## Stage 1. AXI-Stream and FIFOs (`01-streams`)

Real files, all in `lib/axis/rtl/`: `axis_register.v`, `axis_fifo.v`, `axis_async_fifo.v`, `axis_arb_mux.v`.
Testbench skills: a driver task and a monitor, random gaps on `tvalid`, random backpressure on
`tready`, frames held in arrays, a scoreboard with read and write pointers, clocks of different speeds.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | valid-ready | a transfer happens when both are high; valid never waits for ready | `axis_counter` (counts bytes and frames) | |
| 2 | axis-source | holding data until it is taken | `axis_pattern_gen` | |
| 3 | axis-register | why a plain flop on `tready` breaks; bubbles | `axis_register` (simple) | |
| 4 | skid-buffer | registering both directions | `axis_skid` | S |
| 5 | tlast-tuser | frames, bad-frame flag | `axis_frame_len` | |
| 6 | sync-fifo | pointers one bit wider, full and empty | `fifo_sync` (uses `ram_sdp`) | |
| 7 | axis-fifo | FIFO with stream ports | `axis_fifo` | S |
| 8 | frame-fifo | store and forward, commit or roll back a frame, drop bad frames | `axis_frame_fifo` | S |
| 9 | gray-counter | why pointers cross clocks in Gray code | `gray_counter` | |
| 10 | async-fifo | synchronized pointers, full and empty per side | `fifo_async` | |
| 11 | axis-async-fifo | stream ports across clocks; what the crossing costs in latency and depth | `axis_async_fifo` (normal mode, on `fifo_async`) | |
| 12 | async-frame-fifo | frame mode across clocks: the commit pointer crosses by a handshake; the real register names and attributes | `axis_async_fifo` (with `FRAME_FIFO`, flat) | S |
| 13 | arb-mux | whole frames from two sources onto one stream | `axis_arb_mux` (uses `arbiter`) | S |

## Stage 2. Frames, GMII and CRC-32 (`02-crc`)

Real files: `lfsr.v`, `axis_gmii_rx.v`, `axis_gmii_tx.v`.
Testbench skills: a GMII frame task, known-answer tests, comparing against a second implementation.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | frame-anatomy | preamble, SFD, addresses, EtherType, payload, FCS, 64-byte minimum, 12-byte gap | `frame_field` (names the field of byte N) | |
| 2 | gmii | `rxd`, `rx_dv`, `rx_er`, `txd`, `tx_en`, `tx_er`, one byte per 8 ns | `gmii_frame_monitor` | |
| 3 | sfd-align | finding the first real byte | `gmii_sfd_strip` | |
| 4 | xor-division | CRC as long division, worked by hand | `crc3_comb` | |
| 5 | lfsr-serial | the shift register that divides, traced in a table | `crc3_serial` | |
| 6 | crc32-serial | Ethernet polynomial, all-ones start, LSB first, final invert | `crc32_serial` (check value CBF43926) | |
| 7 | crc32-byte | unrolling eight steps into XOR equations | `crc32_byte` | |
| 8 | lfsr-mask | which inputs feed each output, worked out at build time | `lfsr` (Galois, reversed, any `DATA_WIDTH`) | S |
| 9 | lfsr-full | every parameter of the real module | `lfsr` complete; interop with `ref/.../lfsr.v` | S |
| 10 | fcs-gen | four bytes after the payload, in the right order | `fcs_append` | |
| 11 | fcs-check | the residue 2144DF1C | `fcs_check` | |

## Stage 3. MAC transmit (`03-mac-tx`)

Real file: `axis_gmii_tx.v`. One state of the machine per problem.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | tx-skeleton | IDLE, PREAMBLE, PAYLOAD | preamble, SFD, then bytes | S |
| 2 | tx-handshake | a registered `tready`: each byte taken a cycle before it is sent | `s_tdata_reg`, LAST, the one-byte frame | S |
| 3 | tx-pad | padding to 60 bytes | PAD state, `ENABLE_PADDING`, `MIN_FRAME_LENGTH` | S |
| 4 | tx-fcs | appending the FCS: four bytes from `lfsr`, least significant byte first | FCS state | S |
| 5 | tx-ifg | the 12-byte gap, back-to-back frames | IFG state | S |
| 6 | tx-errors | `tuser`, underflow, `tx_er` | `frame_error_reg`, `error_underflow`, draining the rest of a frame with `frame_reg` (the real file has no WAIT_END state) | S |
| 7 | axis-gmii-tx | the whole module with the real port names | `axis_gmii_tx`; interop: his receiver accepts our frames | S |
| 8 | tb-sv-queues | first SystemVerilog testbench: `logic`, queues, a scoreboard | testbench only (`design: given`), `lang: sv`, both simulators | |

## Stage 4. MAC receive and FIFOs (`04-mac-rx`)

Real files: `axis_gmii_rx.v`, `eth_mac_1g.v`, `eth_mac_1g_fifo.v`, `lib/axis/rtl/axis_async_fifo.v`.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | rx-skeleton | SFD to `tvalid`; one cycle of delay so that `tlast` can be set when `rx_dv` falls | IDLE, PAYLOAD | S |
| 2 | rx-fcs-strip | a five-stage delay line so the FCS never leaves; valid bits cleared when the line goes quiet | delay line | S |
| 3 | rx-fcs-check | the CRC of the data, run at the far end of the delay line, compared with the FCS still in it; `tuser` on a bad frame | `error_bad_fcs`, `error_bad_frame` | S |
| 4 | rx-errors | `rx_er` on a data byte, an FCS byte and the SFD; frames cut short; runts are not checked | WAIT_LAST, the `rx_er` chain | S |
| 5 | axis-gmii-rx | the whole module | `cfg_rx_enable`, `start_packet`; interop: his transmitter into ours, both receivers on one stream | S |
| 6 | eth-mac-1g | transmit plus receive, two clocks, loopback | `eth_mac_1g` | S |
| 7 | async-fifo-drop | a FIFO behind a receiver that cannot wait: drop a frame when full or too long; status pulses | `axis_async_fifo` with `DROP_WHEN_FULL`, `DROP_OVERSIZE_FRAME`, `s_status_*` | S |
| 8 | eth-mac-1g-fifo | three clocks, frame FIFOs, toggle synchronizers for status pulses | `eth_mac_1g_fifo` | S |
| 9 | tb-uvm-mac | a UVM environment: two agents and a scoreboard | testbench only, `sim: xsim`, `uvm: yes`, optional (a free-tier Vivado licence may refuse UVM) | |

Problem 7 was split off problem 8 in M3: the receive FIFO must drop frames rather than wait,
because the receiver has no `tready`, and the FIFO of stage 1 could only wait.

## Stage 5. RGMII: reaching the PHY (`05-rgmii`)

Real files: `rgmii_phy_if.v`, `ssio_ddr_in.v`, `iddr.v`, `oddr.v`, `eth_mac_1g_rgmii_fifo.v`;
`mdio_master.v` in `example/VCU118/fpga_1g/rtl/`.
The KR260's two PL Ethernet ports use TI DP83867 PHYs over RGMII.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | ddr-basics | data on both clock edges | `iddr`, `oddr` (generic bodies) | |
| 2 | rgmii-rx | nibbles, `rx_ctl` carries `dv` then `dv ^ er` | `rgmii_rx_if` (a stepping stone to 5) | |
| 3 | rgmii-tx | `tx_ctl`, the 90 degree clock | `rgmii_tx_if` (a stepping stone to 5) | |
| 4 | vendor-primitives | `IDDRE1`, `ODDRE1`, `generate if` on a `TARGET` parameter | `iddr`, `oddr` with generic and Xilinx bodies | S |
| 5 | rgmii-phy-if | the full interface at 1G, four clocks, loopback at the pins | `rgmii_phy_if`, `eth_mac_1g_rgmii_fifo` (around `eth_mac_1g_fifo`) | S |
| 6 | mdio | reading a PHY register | `mdio_master` | |

## Stage 6. Ethernet frame layer (`06-ethernet`)

Real files: `eth_axis_rx.v`, `eth_axis_tx.v`, `eth_arb_mux.v`.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | eth-axis-rx | peeling the 14-byte header into fields | `eth_axis_rx` | S |
| 2 | eth-axis-tx | putting it back | `eth_axis_tx` | S |
| 3 | ethertype-demux | 0800 to IPv4, 0806 to ARP, every other type taken and dropped; a remembered choice for the payload (the classifier of `ip_complete.v`, which filters no address) | `eth_demux2` | S |
| 4 | eth-arb-mux | header plus payload, frame by frame | `eth_arb_mux` (2 inputs) | S |
| 5 | tb-pcap | real packets in (`$readmemh`), a capture file out (`$fopen`, `$fwrite`), open it in Wireshark | testbench only for `eth_swap` (given), uses `tools/frames.py` and `tools/pcap.py` | |

## Stage 7. ARP (`07-arp`)

Real files: `arp_eth_rx.v`, `arp_eth_tx.v`, `arp_cache.v`, `arp.v`.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | arp-packet | the 28 bytes of an ARP packet | `arp_parse` | |
| 2 | arp-eth-rx | receiver with error flags | `arp_eth_rx` | S |
| 3 | arp-eth-tx | transmitter | `arp_eth_tx` | S |
| 4 | arp-cache | a hashed table with query and write: the low bits of a CRC-32 (`lfsr`) pick the entry | `arp_cache` | S |
| 5 | arp-reply | answering "who has" for our address; learning every sender | `arp`: the half that handles incoming packets | S |
| 6 | arp-request | ask, wait (by polling the cache), retry, give up | `arp`: the waiting branch of a lookup (no gateway yet: 8-07) | S |
| 7 | arp | INARP, and the whole module tested with captured frames between `eth_axis_rx` and `eth_axis_tx` | `arp` | S |

## Stage 8. IPv4 (`08-ipv4`)

Real files: `ip_eth_rx.v`, `ip_eth_tx.v`, `ip.v`, `ip_complete.v`.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | ipv4-header | the 20-byte header | `ip_hdr_parse` | |
| 2 | ip-checksum | one's-complement sum over a stream | `ip_checksum16` (uses `oc_add16`) | S |
| 3 | ip-eth-rx-fields | header fields out, payload stream out; store flags | `ip_eth_rx` part 1 (no checks, no length) | S |
| 4 | ip-eth-rx-checks | version, length, checksum, drop on error | `ip_eth_rx` | S |
| 5 | ip-eth-tx | header built on the fly | `ip_eth_tx` | S |
| 6 | ip | asking ARP for the address before sending | `ip` | S |
| 7 | gateway | subnet mask and gateway; the cache query and the request both name the gateway | `arp` with `gateway_ip` and `subnet_mask` | S |
| 8 | ip-complete | IP plus ARP plus mux (classifier `eth_demux2` of 6-03, arbiter `eth_arb_mux` of 6-04); interop with his `ip_complete` | `ip_complete` | S |

## Stage 9. UDP (`09-udp`)

Real files: `udp_ip_rx.v`, `udp_ip_tx.v`, `udp_checksum_gen.v`, `udp.v`, `udp_complete.v`.

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | udp-header | 8 bytes | `udp_hdr_parse` | |
| 2 | udp-ip-rx | receiver | `udp_ip_rx` | S |
| 3 | udp-ip-tx | transmitter | `udp_ip_tx` | S |
| 4 | udp-checksum | pseudo-header plus payload; the length counted as the payload arrives; a 32-bit sum folded twice | `udp_checksum` (the sum of `udp_checksum_gen`) | |
| 5 | udp-checksum-gen | why the payload must be buffered first | `udp_checksum_gen` | S |
| 6 | udp | receive, transmit, checksum; `generate if` on `CHECKSUM_GEN_ENABLE` | `udp` | S |
| 7 | udp-complete | the full stack: classifier by protocol, `ip_arb_mux` (given); our stack talks to his in one simulation | `udp_complete` | S |

## Stage 10. UDP echo and the packet walk (`10-echo`)

Real file: `example/KC705/fpga_rgmii/rtl/fpga_core.v` (`example/ML605/fpga_rgmii` is the other
RGMII example).

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | udp-echo | turning a datagram around on port 1234 | `udp_echo` | S |
| 2 | fpga-core | wiring the whole core, address 192.168.1.128 | `fpga_core` | S |
| 3 | full-stack-sim | a PC that answers: UDP in first, the board's ARP request, the PC's reply, the echo; edge sizes and frames to ignore; open the capture in Wireshark | testbench only | |
| 4 | tb-uvm-stack | sequences for ARP, UDP, bad FCS, runts, another port, and a random mix, from a pool built by `tools/frames.py` | testbench only, `sim: xsim`, `uvm: yes`, optional | |
| 5 | timing | reading Vivado's reports, fixing a slow path with a pipeline stage (3 ns clock) | `hdr_checksum`, pipelined | |
| 6 | latency-sim | timestamps at the pins, first in to first out; percentiles and how many samples each needs | testbench only, feeds the Latency lab | |
| 7 | link-probe | hierarchical names; a probe on one AXI-Stream link (offered against taken) cuts the delay in two; why the parts add up and what makes them believable (added in M7) | testbench only: the probe on `rx_axis` | |

## Stage 11. Latency: measure it, then cut it (`11-fast`)

Problems 2 to 4 take the baseline core's three store-and-forward waits out one at a time; 5 to 7 build
the fast echo, a dedicated path from the MAC's receiver to its transmitter on one clock beside the
unchanged stack; 8 is the KR260 test design's traffic generator. No file of verilog-ethernet does
this; module and port names follow it wherever a module is the same thing (`eth_mac_1g_rgmii`).

| # | id | Lesson teaches | You build | |
|---|---|---|---|---|
| 1 | latency-meter | first in, first out against last in, first out (RFC 1242), wire to wire; a clock counter, a FIFO of start times, a histogram of one bin per clock | `latency_meter` | S |
| 2 | tx-cut-through | what the transmit frame FIFO costs, and the underflow risk without it | `fpga_core` with the transmit FIFO in normal mode | |
| 3 | rx-cut-through | forwarding before the FCS is known: what a bad frame becomes | `fpga_core` with both FIFOs in normal mode | |
| 4 | checksum-shortcut | an echo's checksum equals the request's; where that breaks | `fpga_core` and `udp_echo` without the checksum generator | |
| 5 | one-clock | transmitting on the receive clock, no FIFO; the 90 degree clock must come from the receive clock | `eth_mac_1g_rgmii` | |
| 6 | header-on-the-fly | deciding at the UDP header's last byte while the request still arrives | `fast_echo_rx` | |
| 7 | fast-echo | the complete cut-through echo, measured against the baseline | `fast_udp_echo` (with `fast_echo_tx`) | S |
| 8 | board-latency | the second PL port as traffic generator and stopwatch | `latency_gen` (in the KR260 test design) | S |

## Site features that later problems need

| Feature | Needed from | Milestone |
|---|---|---|
| `uses:` in the meta block: compile the learner's accepted design of an earlier problem (or the reference if not solved) alongside, shown as read-only tabs of the editor | stage 1 | M1 |
| ```` ```wave ```` blocks in lessons, drawn as timing diagrams | stage 1 | M1 |
| `tools/pcap.py`: pcap to hex for `$readmemh`, simulation output back to pcap, download link in the result area | stage 6 | M4 |
| Stack map and packet walk (replays a simulation trace through the modules) | stage 10 | M5 |
| Latency lab: histogram and min, p50, p90, p99, p99.9, max from a run; saved runs to compare | stage 10 | M5 |
| Export: collect the learner's accepted spine designs into `rtl/` and `tb/` with a README | stage 10 | M5 |
| Board flow: constraints, bitstream build, programming, results from the board into the Latency lab | stage 11 | M6 |
