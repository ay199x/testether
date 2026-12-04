# The latency lab: what it measures, and why the numbers can be believed

The latency lab (`#/latency` on the site) times the course's two cores, the stage 10 core
(`fpga_core`, store and forward) and the stage 11 core (`fast_udp_echo`, cut-through), in
simulation, at the pins of the FPGA. This page says what is timed, how, and how the instrument
itself was checked before any number from it was used.

## What is timed

A packet is one UDP datagram to port 1234 that the core sends back. For every packet the lab
keeps four instants at the RGMII pins:

| Instant | Where | Which clock edge |
|---|---|---|
| first byte in | receive pins | the rising edge of `phy_rx_clk` that takes the low nibble of the frame's SFD |
| last byte in | receive pins | the rising edge of `phy_rx_clk` that takes the low nibble of the frame's last FCS byte |
| first byte out | transmit pins | the rising edge of `phy_tx_clk` that takes the low nibble of the reply's SFD |
| last byte out | transmit pins | the rising edge of `phy_tx_clk` that takes the low nibble of the reply's last FCS byte |

From them, three delays, and the page says which one it shows:

- **first in to first out**: the usual figure for a cut-through core;
- **last in to first out**: the usual figure for a store-and-forward core (RFC 1242 defines the
  latency of such a device this way; the "actionable latency" of trading benchmarks is the same
  idea). It is negative for a core that starts its reply before the request has ended, and the
  lab shows it negative;
- **last in to last out**.

Every stored run keeps all four instants, so changing the view needs no new run.

### The units

Every instant is an integer number of femtoseconds. The testbench reads them from `$time` in a
small module of its own, `eb_now`, whose time unit is 1 fs; nothing passes through a real
number. The tables show nanoseconds, with the number of 8 ns clocks beside them.

### The pins

The testbench plays the PHY. A byte goes into the receive pins as two nibbles: the low one is set
2 ns after a falling edge of `phy_rx_clk` and taken by the next rising edge, the high one is set
2 ns after that rising edge. The transmit pins are read the same way: the low nibble on the rising
edge of `phy_tx_clk`, the high nibble on the falling edge. Between two frames the receive pins
carry exactly the number of idle bytes the scenario asked for; the shortest gap, 12 idle bytes,
is what "100 percent load" means.

### Matching a reply to its request

Each timed datagram carries its number in payload bytes 0 to 3, the number inverted in bytes 4 to 7
(so that one UDP checksum fits every number) and the mark `EB 7A` in bytes 8 and 9. An echo
carries the same payload, and the lab pairs it with its request by that number:

- a reply that comes once: **answered**;
- a reply that never comes, or comes after the testbench stopped waiting (a few hundred
  microseconds after the last frame): **lost**. A lost packet is counted beside the numbers and
  never left out in silence;
- a reply that comes twice: **duplicated**; the first copy is timed, and the count says so.

Other frames (ARP requests, datagrams to a closed port, frames for another MAC address, frames
with a bad FCS) carry no mark or another one. They are counted, by kind, and not timed: the
replies to them (ARP replies, the stage 10 core's echoes of datagrams for another MAC address)
are counted too, and a run ends only once every ARP request has its reply. A frame that leaves
with the transmit error mark (on RGMII, `tx_ctl` different on the falling edge of a byte) is
counted as marked: the stage 11 core answers a request whose FCS turns out bad that way, since its
reply is under way before the FCS comes, and the PHY turns the mark into an invalid symbol that
the receiver drops.

### The clocks

The board's clock is 125 MHz, a period of exactly 8 ns, and the core's logic and transmitter run
on it (the stage 11 core runs on the receive clock instead). The PHY's receive clock is the
sender's own oscillator: the scenario gives its frequency against the board's in ppm, positive when
the sender is faster, and the time of its first edge (1.37 ns unless a scenario says otherwise).
Its half period is worked out to the femtosecond, and each stored run records it. Unless a
scenario is about the clocks, the sender runs 5 ppm slow, so that the crossing between the two
clocks takes every phase in turn and no queue grows; the Clock offset scenario sweeps the sender
from 100 ppm slow to 100 ppm fast.

### Percentiles

A percentile is computed by nearest rank: the p-th percentile is the smallest delay with at least
p percent of the packets at or below it. A percentile is shown only when at least 10 packets lie
beyond it; otherwise its cell says how many packets it needs (p50: 20, p90: 100, p99: 1,000,
p99.9: 10,000, p99.99: 100,000). With 2,000 packets the 99.9th percentile is only the second
slowest packet, which is why the lab does not give it there.

### What the simulated figure leaves out

The figure is the core alone, pin to pin. On a board each frame also crosses the PHY chip on the
way in and on the way out, and the cable; and a round trip timed on a computer adds the computer's
network stack and its interrupt and scheduling delays, which are far larger and far less steady
than the core. `docs/BRINGUP.md` says how the board's figure relates to this one.

## How the instrument was checked

A measurement is believed only after the instrument has measured something whose answer is
known. `python tests/check_latency.py` does that, on both simulators, and is part of the gate.
Each check below can fail: it was run once with a fault planted in the testbench, and it failed.

1. **A device of known delay, one clock** (`tests/latency/kdelay_core.v`). It has the core's pins
   and nothing inside but a line of K registers on the receive clock, which it also sends back
   as the transmit clock, so every byte leaves exactly K clocks after it came in. For K = 3, 16
   and 100 and frames of 64 and 1518 bytes, the lab reads, for every packet, first in to first out
   = last in to last out = K x 8 ns and last in to first out = (K - L) x 8 ns, where L is the
   frame's length with its FCS. Not one femtosecond off, on Icarus and on xsim.
2. **A device with one clock-domain crossing** (`tests/latency/kdelay_cdc_core.v`), the sender's
   clock 20 ppm fast, 3000 frames. Its registers give each delay as 8K + 24 ns plus the phase
   between the two clocks, which lies in (0, 8 ns]. The lab finds all 3000 delays inside that
   interval, a spread of 7.999 ns (at most one clock), and spread evenly over it: eight bins of
   1 ns hold 373 to 378 packets each, the mean being 375.
3. **A second opinion from the pins.** 500 datagrams through the stage 10 core with the six RGMII
   pin signals written to a VCD. `tests/latency/pins.py` reads the frames and their times off the
   clock edges in the VCD, without the testbench's own monitor. All four times of every packet
   are the same as the lab's, and every gap on the receive pins is the scheduled one.
4. **Two simulators.** The same scenario and seed on Icarus and on xsim give identical lines, to
   the femtosecond, for the crossing device and for the 500 datagrams through the core. (Getting
   there found one thing: a clock's first step at time 0, from x to 0, is a falling edge to one
   simulator and not to the other. The testbench now counts no edge at time 0.) On xsim, the run
   built for speed gives the same lines as the one built with `--O0`.
5. **Another seed** sends the sizes in another order and finds the same floor, within a clock.
6. **The link monitor on a device of known delay.** The device of check 1 shows the byte in its
   J-th register as a GMII link inside it. The breakdown of check 7 below must give 8(J+2) ns
   before that link and 8(K-J-2) ns after it, for every packet; it does, for K = 3, 16 and 100,
   on both simulators.
7. **The link monitor on the two cores.** With the monitor on, the lines are the same as with it
   off. For every packet the shares of the modules add up to its pin-to-pin delay, every link of
   the route is seen, and no share is negative. The two parts at the pins take the same time for
   every packet, the time their registers give: two periods of the receive clock from the pins to
   the first link (the input register and the GMII register), and 2 ns from the last link to the
   pins (the output register drives the nibble at once, and the PHY's transmit clock lags the
   board's by a quarter period).
8. **Resets lose nothing, and a scenario starts clean.** Cold start in three groups of ten, the
   core reset before each group: all 30 datagrams answered, on both cores. And at the start of a
   scenario the core's reply to the PC's ARP request has left before the first timed datagram
   comes in: at 100 percent load on the stage 11 core all 200 echoes take 506 ns. (The stage 11
   core's slow path answers ARP microseconds after the line goes quiet; a testbench that waited
   only for a quiet line let that reply land among the echoes, and every later echo then took one
   84-byte slot, 672 ns, longer.)
9. **A learner's core with other names.** The stage 10 core with the wire of one link renamed:
   the run goes on without that link, names it as missing, and the share that takes its time is
   exactly the sum of the two shares of the reference core's run, packet by packet.
10. **The stored runs.** Every planned run is there, made on xsim with the link monitor, with at
    least 10,000 answered datagrams (100,000 for Alone at 64 bytes and both Mixed runs), and for
    every answered packet of every run the modules' times add up exactly to its delay.
11. **The page's view of one packet.** For every packet the page can pick by rank (the median,
    p90, p99, p99.9, p99.99 and the slowest, of every frame size and of all sizes, by each of the
    three delays) in every stored run, against the median packet of its size and against the same
    size sent alone: every row's difference is cut into parts that add up to it, in femtoseconds and
    as shown to a tenth of a nanosecond; every part has words; a row within half a nanosecond says
    about as long, a longer or shorter one says by how much, and a shorter one says what the
    reference waited for; a wait named as the next clock edge is under one clock; and every size
    of every stored run has a stored Alone run to compare with (see "The parts of a share").

The planted faults: `--plant late_in` (each first-in time taken one byte late) fails checks 1, 2
and 3 (18 failures); `--plant late_link` (every time on a link taken one clock late) fails checks
6 and 7 (10 failures); `--plant reset_early` (the reset of the old testbench, with replies still in
flight) fails check 8 on both cores; `--plant arp_early` (the first datagram before the ARP reply
is out) fails its second part; `--plant old_causes` (the words of M7, which named only the part
that grew the most) fails check 11.

### What the old measurement got wrong

Before this version, the lab had one delay (first in to first out) and one scenario. Checking it
against the devices above found four faults, all fixed:

- the sign of the clock offset was the wrong way round: "+5 ppm" made the sender's clock slower,
  not faster;
- every gap between frames was one idle byte longer than the scenario said;
- the first datagram was sent while the board was still answering the PC's ARP request, so it
  waited behind that reply (this was the stage 11 core's 754 ns maximum);
- times passed through real numbers on the way to picoseconds (an error under 1 ps).

The first-in to first-out values of the old runs were otherwise right.

### Why the stage 10 core takes 1850.0 to 1858.0 ns at 64 bytes

The stored run `alone-64-baseline` (Alone, 64 bytes, the stage 10 core, Vivado xsim 2025.1.1,
seed 1, 100,000 datagrams, the sender's clock 5 ppm slow: a period of 8.00004 ns) gives a least
of 1850.0028 ns and a greatest of 1858.0025 ns. Its breakdown says where each nanosecond is, and
every module but one takes exactly the same time for all 100,000 packets:

| Module | Time | Clocks | Why |
|---|---|---|---|
| rgmii_phy_if (in) | 16.00008 ns | 2 of the receive clock | the input register takes the nibbles, then the GMII register |
| axis_gmii_rx | 56.00028 ns | 7 of the receive clock | the first byte comes a clock after the SFD, then five registers (`gmii_rxd_d0` to `d4`) hold every byte back, so that at the end the four of the FCS are still inside and stay off the stream |
| receive FIFO | 512.0025 to 520.0022 ns | 59 + 5 of the receive clock, and the crossing | it takes the frame's 60 bytes (the FCS is gone) in 59 clocks and offers nothing before the last (store and forward); its write and handover take five more; the crossing to the board's clock takes 0 to 8 ns |
| eth_axis_rx | 112 ns | 14 | the 14-byte Ethernet header: the header is offered once its last byte is in |
| eth_demux2 | 0 ns | 0 | it passes the header on in the same clock |
| ip_eth_rx | 176 ns | 22 | the 20-byte IPv4 header, and two clocks more |
| udp_ip_rx | 80 ns | 10 | the 8-byte UDP header, and two clocks more |
| udp_echo | 0 ns | 0 | it turns the header round in the same clock |
| udp_checksum_gen | 200 ns | 25 | it stores the payload (21 clocks from the header to the last payload byte) before it offers the header with the sum |
| udp_ip_tx, ip_arb_mux, ip_eth_tx, eth_arb_mux, eth_axis_tx | 8, 16, 56, 16, 16 ns | 1, 2, 7, 2, 2 | registers and arbiters on the way down |
| transmit FIFO | 520 ns | 59 + 6 | it takes the 60-byte frame in 59 clocks and offers it six clocks after the last (store and forward) |
| axis_gmii_tx | 64 ns | 8 | the preamble's seven bytes and the SFD |
| rgmii_phy_if (out) | 2 ns | | the PHY takes the nibble on its transmit clock, a quarter period after the board's |

So the least is 584.0028 ns on the receive side (73 periods of the receive clock, the last of
them ending on an edge of the board's), 158 clocks of the board's (1264 ns) and the 2 ns at the
transmit pins: 1850.0028 ns. The only part that differs from packet to packet is
the receive FIFO's crossing: a frame that is complete just after an edge of the board's clock
waits almost a whole period for the next one, and one complete just before it hardly waits. At
5 ppm the two clocks slide past each other by 13 ps from one packet to the next (the packets are
2.6 us apart), so the 100,000 packets take every phase about 165 times over, and the delays fill
the 8 ns between 1850.0 and 1858.0 ns evenly: the spread is 7.9997 ns, and no packet waits more
than one clock there.

That is why every percentile of a run of this core sent alone lies within one 8 ns clock: it
has no queue, and its only varying part is one clock crossing. The scenarios with load have a
tail; this one has none, and the page says so.

## Scenarios

A scenario is a traffic pattern, a clock setup and a starting state, written as a data file in
`latency/scenarios/`; a new one needs no code. `eb/scenario.py` turns it into the frames the
testbench sends, from a seed: the same seed gives identical lines, another seed another order
and the same floor.

| Scenario | What it sends | Variants |
|---|---|---|
| Alone | one datagram at a time, each only once the core is idle and every reply is out | 64, 128, 256, 512, 594, 1024 and 1518 bytes |
| Steady | 64-byte datagrams at a fixed rate | 10, 50, 90 and 100 percent of line rate |
| Random gaps | 64-byte datagrams, gaps from a seeded exponential distribution | mean loads of 50 and 90 percent |
| Mixed sizes | 64, 594 and 1518 bytes in the ratio 7 to 4 to 1, in random order | 50 percent (exponential gaps) and 100 percent (shortest gap) |
| Bursts | runs of 2 to 32 datagrams of 64 bytes at the shortest gap, 1000 to 5000 idle bytes between runs | |
| Other traffic | 64-byte datagrams at 50 percent with other frames between them: ARP requests for the core, datagrams to a closed port, datagrams for another MAC address, frames with a bad FCS | |
| Cold start | every datagram from an address the core has not seen; the core resets before each group of 250, the only way to empty its ARP cache, and the PC model answers each ARP request 12 idle bytes after it | |
| Clock offset | 1518-byte datagrams at 100 percent, the sender's clock -100, -5, 0, +5 and +100 ppm against the board's | five, one per offset |

Load is (frame + 20) byte times over the time from one frame's start to the next: the shortest
gap, 12 idle bytes, is 100 percent. Every scenario but Clock offset has the sender 5 ppm slow.
Every scenario but Cold start begins with the PC's ARP request and the core's reply, so that the
core knows the PC; the first timed datagram waits until that reply is out.

Each scenario is stored for both cores, made with `python etherbits.py latency --scenario all
--which both --full --core reference --reference-runs` on xsim, as `latency/runs/<scenario>-
<variant>-<core>.json.gz`. A stored run names its scenario, variant, core, simulator and version,
seed, number of packets, clock (period and first edge), and the wall time it took; it keeps all
four instants of every packet and the breakdown by module. Every full run has at least 10,000
answered datagrams, and Alone at 64 bytes and both Mixed runs 100,000, so that p99.9 (and there
p99.99) are real figures. The Clock offset run at +100 ppm on the stage 10 core is 140,000
datagrams long. That length came from a first estimate that added up every FIFO's depth (about
18,400 bytes, full after some 120,000 frames at 0.154 bytes a frame); the run shows the buffers
full much sooner. The first datagram is lost at frame 48,297, when the queue in front of the
transmitter has reached 59 us, about 7,400 bytes, held in the transmit FIFO, the checksum
generator, `udp_ip_tx` and the receive FIFO; from then on the receive FIFO drops one frame in every
10,000, exactly the excess of a sender 100 ppm fast.

A quick run from the page or the command line has the scenario's quick length (a few thousand
datagrams, a couple of minutes) and leaves out the percentiles it has too few packets for.

### What the stored runs show

**Alone.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `alone-64-baseline` | 100000 | 100000 | 0 | 1850.0 | 1854.0 | 1857.9 | 1858.0 | 1858.0 |
| `alone-64-fast` | 100000 | 100000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-128-baseline` | 10000 | 10000 | 0 | 3386.0 | 3390.0 | 3393.9 | 3394.0 | 3394.0 |
| `alone-128-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-256-baseline` | 10000 | 10000 | 0 | 6458.0 | 6462.0 | 6465.9 | 6466.0 | 6466.0 |
| `alone-256-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-512-baseline` | 10000 | 10000 | 0 | 12602.0 | 12606.0 | 12609.9 | 12610.0 | 12610.0 |
| `alone-512-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-594-baseline` | 10000 | 10000 | 0 | 14570.0 | 14574.0 | 14577.9 | 14578.0 | 14578.0 |
| `alone-594-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-1024-baseline` | 10000 | 10000 | 0 | 24890.0 | 24894.0 | 24898.0 | 24898.0 | 24898.0 |
| `alone-1024-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `alone-1518-baseline` | 10000 | 10000 | 0 | 36746.1 | 36750.1 | 36754.0 | 36754.1 | 36754.1 |
| `alone-1518-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* No packet waits for another: each is sent into an idle core. The delay is the core's floor for its size, 24.00 ns a byte plus 318 ns over the 7 sizes: three of its modules hold the whole frame before they pass it on (the receive FIFO, the checksum generator and the transmit FIFO), 8 ns a byte each. It spreads over one 8 ns clock and no more (1850.0 to 1858.0 ns at 64 bytes, 36746.1 to 36754.1 ns at 1518): the frame crosses from the PHY's clock to the board's in the receive FIFO, and the two clocks slide past each other at 5 ppm. There is no tail; docs/LATENCY.md counts the 64-byte case clock by clock.

*Stage 11 core.* Every packet of every size takes 506.0 ns: the core runs on the PHY's receive clock, so no crossing between two clocks spreads it, and it decides on a request at its UDP header's last byte, byte 41, then sends the reply while the rest of the request comes in, so the delay does not grow with the frame. There is no tail.

**Steady.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `steady-10-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.0 | 1857.9 | 1858.0 | 1858.0 |
| `steady-10-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `steady-50-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.1 | 1857.9 | 1858.0 | 1858.0 |
| `steady-50-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `steady-90-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.0 | 1857.9 | 1858.0 | 1858.0 |
| `steady-90-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `steady-100-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.2 | 1857.9 | 1858.0 | 1858.0 |
| `steady-100-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* At every rate up to 100 percent the core keeps up with 64-byte frames: each module is done with a frame before the next one comes, so no datagram waits for another, and the delays stay within one clock of the floor (1850.0 to 1858.0 ns at 100 percent, the shortest gap). There is no tail.

*Stage 11 core.* 506.0 ns for every packet at every rate, as when alone: its transmitter is free whenever an echo starts.

**Random gaps.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `random-50-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.1 | 1857.9 | 1858.0 | 1858.0 |
| `random-50-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `random-90-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.0 | 1857.9 | 1858.0 | 1858.0 |
| `random-90-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* Exponential gaps put the datagrams into clumps, but no gap is shorter than the 12 idle bytes of line rate, and at line rate the core keeps up with 64-byte frames (see Steady), so the clumps make no queue: 1850.0 to 1858.0 ns at 90 percent. There is no tail.

*Stage 11 core.* 506.0 ns for every packet at both loads.

**Mixed sizes.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `mixed-50-baseline` | 100000 | 100000 | 0 | 1853.8 | 21985.1 | 36753.1 | 36754.0 | 36754.1 |
| `mixed-50-fast` | 100000 | 100000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `mixed-100-baseline` | 100000 | 100000 | 0 | 1856.6 | 43142.9 | 46427.8 | 46441.9 | 46443.3 |
| `mixed-100-fast` | 100000 | 100000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* Small frames wait behind big ones. The receive FIFO lets a frame out only once it is whole and then one byte a clock, the checksum generator stores each payload and the transmit FIFO each frame again, so a datagram that follows a large one waits for it at each of them; and on the way down `udp_ip_tx` sends one datagram at a time. At 50 percent the median 64-byte datagram takes 21499.1 ns against its floor of 1850.0, most of it in the transmit FIFO (12976 ns against 520 alone); no packet takes longer than a 1518-byte datagram's own 36754.1 ns. At 100 percent the line never rests, so a queue that forms never drains (the sender is only 5 ppm slower than the core): every packet in a stretch takes the same time whatever its size, and that time steps up whenever the sizes line up worse than before, from 1856.6 ns for the first datagram to 46443.3 ns near the end (median 43142.9 ns).

*Stage 11 core.* 506.0 ns for every packet at both loads: request and reply have the same length and the core runs on the sender's clock, so each echo has left before the next one needs the transmitter. A tail would come from a reply longer than its request, or from a transmitter shared with other traffic, which Other traffic shows.

**Bursts.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `bursts-all-baseline` | 10000 | 10000 | 0 | 1850.0 | 1853.8 | 1857.9 | 1858.0 | 1858.0 |
| `bursts-all-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* Runs of up to 32 datagrams at the shortest gap are Steady at 100 percent for a while, which the core keeps up with at 64 bytes: 1850.0 to 1858.0 ns, no tail.

*Stage 11 core.* 506.0 ns for every packet.

**Other traffic.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `other-all-baseline` | 10000 | 10000 | 0 | 1850.0 | 1854.0 | 1857.9 | 1858.0 | 1858.0 |
| `other-all-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 1114.0 | 1170.0 | 1178.0 |

*Stage 10 core.* The frames between the echo datagrams cost the timed ones nothing here: 1850.0 to 1858.0 ns. The core answers the ARP requests (1258 replies) and, unlike the stage 11 core, echoes the datagrams sent to another MAC address (1270 frames out), since the stack checks no destination address; it drops the datagrams to a closed port and those with a bad FCS. At 50 percent load those replies leave in the gaps.

*Stage 11 core.* The only scenario where the stage 11 core waits: 506.0 ns at least, 1178.0 ns at most. Its slow path answers the ARP requests (1258 replies), and an echo that comes while such a reply is going out waits for it in the arbiter and the transmitter (one 64-byte frame and its gap, about 670 ns at most). It answers a datagram with a bad FCS too, since its reply is under way before the FCS comes, and marks that echo as an error (1239 marked); it does not echo datagrams for another MAC address.

**Cold start.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `cold-all-baseline` | 10000 | 10000 | 0 | 4138.0 | 4142.0 | 4153.9 | 4154.0 | 4154.0 |
| `cold-all-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |

*Stage 10 core.* Every datagram comes from an address the core has not seen, so before it can answer, ip asks arp, arp asks who has the address on the wire, and the PC's answer comes back: ip's part grows from 56 ns to 2344 ns, and the delay is 4138.0 to 4154.0 ns against 1850.0 to 1858.0 when the address is known. The spread is two clocks: the request and the ARP answer each cross from the PHY's clock to the board's.

*Stage 11 core.* 506.0 ns, the same as when the address is known: the stage 11 core never asks, since it sends the reply to the MAC address the request came from, which it has just read.

**Clock offset.**

| Run | Sent | Answered | Lost | Least | p50 | p99 | p99.9 | Greatest |
|---|---|---|---|---|---|---|---|---|
| `clock-m100-baseline` | 10000 | 10000 | 0 | 36747.2 | 36751.2 | 36755.1 | 36755.2 | 36755.2 |
| `clock-m100-fast` | 10000 | 10000 | 0 | 506.1 | 506.1 | 506.1 | 506.1 | 506.1 |
| `clock-m5-baseline` | 10000 | 10000 | 0 | 36746.1 | 36750.1 | 36754.0 | 36754.1 | 36754.1 |
| `clock-m5-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `clock-0-baseline` | 10000 | 10000 | 0 | 36752.6 | 36752.6 | 36752.6 | 36752.6 | 36752.6 |
| `clock-0-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `clock-p5-baseline` | 10000 | 10000 | 0 | 36752.7 | 37060.2 | 37361.7 | 37367.2 | 37367.8 |
| `clock-p5-fast` | 10000 | 10000 | 0 | 506.0 | 506.0 | 506.0 | 506.0 | 506.0 |
| `clock-p100-baseline` | 140000 | 139990 | 10 | 36745.8 | 87556.4 | 95997.0 | 96152.0 | 96168.0 |
| `clock-p100-fast` | 10000 | 10000 | 0 | 505.9 | 505.9 | 505.9 | 505.9 | 505.9 |

*Stage 11 core.* The core runs on the sender's own clock, so an offset changes nothing but that clock's period, and the delay (63.25 periods) with it: 506.1 ns at -100 ppm, 506.0 ns at -5, 0 and +5, 505.9 ns at +100; never a queue.

*m100, stage 10 core.* The sender is 100 ppm slower than the core: no queue, and the delay spreads over one clock (36747.2 to 36755.2 ns) as the clocks slide past each other.

*m5, stage 10 core.* As in Alone at 1518 bytes: 36746.1 to 36754.1 ns.

*0, stage 10 core.* Both clocks exactly 8 ns: they never slide, so the frame meets the board's clock at the same phase every time, and every packet takes 36752.6 ns, with no spread at all.

*p5, stage 10 core.* The sender is 5 ppm faster than the core's transmitter, so each frame adds 0.0077 bytes to a queue in the transmit FIFO: the delay climbs from 36752.7 to 37367.8 ns over the 10,000 frames. The queue would reach the size at which the +100 ppm run first loses a datagram (about 7428 bytes, at frame 48297) after 20 times as many frames, about 966000, or 12 seconds of traffic; this run stops long before that.

*p100, stage 10 core.* The sender is 100 ppm faster than the core's transmitter: each frame adds 0.154 bytes to a queue that fills the transmit FIFO and backs up through udp_ip_tx and the checksum generator into the receive FIFO. The delay climbs from 36745.8 ns to 96168.0 ns, a queue of about 7428 bytes; the first datagram is lost at frame 48297 of 140000, and 10 are lost in all, one in every 10000 frames from then on, exactly the sender's excess. The receive FIFO drops them: it is the one place in the core that can, since the MAC's receiver cannot wait.


## Where the time goes

The lab answers one question per packet: this packet was slow, so where did it lose the time?
Percentiles belong to the whole core, pin to pin, and nowhere else: there is no percentile table
per module.

### The links

During a run, a monitor in the testbench watches every link of `static/data/stack.json` (the
list the packet walk uses) by hierarchical reference; nothing in the design is touched. For each
packet and each link it keeps three instants: the first clock edge at which the link offered the
packet (valid high), the first edge at which a byte of it was taken (valid and ready), and the
last. A link that carries a header beside its payload (`hdr_valid`, `hdr_ready`) offers the packet
when it offers the header: the next module takes the header first. A GMII link is timed at its
SFD, as the pins are.

### A module's share

A module's share of a packet's delay runs from the instant its input link offered the packet to
the instant its output link offered it. A wait for the next module to take a byte (valid high,
ready low) therefore belongs to the next module. The first share starts at the first byte in, the
last ends at the first byte out, so the shares of every packet add up to its first-in to
first-out delay. That sum is exact by construction; what makes the figures trustworthy is that
every link of the route was seen, in order, with no share negative, and that the instruments
behind them passed checks 6 and 7 above. A run whose breakdown fails these checks says so.

Where a learner's core lacks a link's signals, the run leaves that link out and names it, and the
share that takes its time is named after both modules ("rx_fifo + eth_axis_rx").

### The parts of a share

Each share is cut into parts, read off the link times:

| Part | What it is |
|---|---|
| working | the module's fixed time for a packet of this size: its least time over the run, the wait for the end of the frame left out |
| frame | it held the packet until the frame's last byte was in (store and forward) |
| busy | it took the packet later than it does at best: busy with what came before |
| crossing | up to one clock more, in the module that crosses from the receive clock to the board's (the receive FIFO of the stage 10 core) |
| other | the rest: waiting in a FIFO behind other frames, waiting for an ARP answer |

The page compares the picked packet, module by module, with one of two references, chosen above
its table. The median packet of the same size in the same run answers "why was this packet slower
than usual?". The same size sent alone (the median packet of the stored Alone run of that size on
the same core) answers "where does this traffic cost time at all?", the question to ask before
changing the design, and is the default wherever such a run exists. In Mixed sizes at 100 percent
on the stage 10 core, the median 64-byte packet takes 43143.8 ns, against 1854.0 ns for a 64-byte
packet sent alone: against its own run it took about as long as usual in every module, but of the
41289.8 ns it loses against the lone packet, most is in tx_fifo (18008.0 ns), udp_ip_tx (11680.0
ns) and rx_fifo (11465.8 ns).

Each row's difference is cut into the parts above, and every part is named, with a signed amount,
so that the parts add up to the difference: "11048.0 ns more: +7904.0 ns waiting in the checksum
generator behind 3 frames of 1518, 594, 594 bytes; +3144.0 ns before the checksum generator could
take it". A row that took less than its reference says what the reference waited for there that
this packet did not. Against another run, "working" and "crossing" are not what they are within
one run (each is cut against the run's own least time), so in the receive FIFO they go with the
wait behind frames when either packet waited there, and are otherwise the wait for the clock edge;
a difference in "working" elsewhere is named for what it is: the sender's clock running at another
rate, Cold start's ARP exchange, or the least time any packet of that size took in the run. Under
load, `axis_gmii_tx` takes a packet 136.0 ns later than when it is sent alone: it is still sending
the frame before (its last byte and its FCS) and then keeps the 12-byte gap the standard demands
after every frame, a wait for the wire and not for our logic (a replay counts its states: LAST
once, FCS four times, IFG twelve times). Check 11 holds all of this for every packet the page can
pick by rank in every stored run, against both references. For the run as a whole the page gives
two lines: of the packets above the p99 of their size, how many lost their time in which module,
and to which cause; and, against the same sizes sent alone, how much the median packet of each
size loses, and in which three modules it loses most.

### Seeing it in a waveform

"Open in the packet walk" on the lab page plays the picked packet byte by byte through the
modules, from the last instant before it at which the core was empty.
