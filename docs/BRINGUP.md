# Bring-up on the AMD Kria KR260

This page takes the finished core from a simulation to the board: build a bitstream, program it,
send a first UDP echo, look at it in Wireshark, and measure the latency on the board. Every step
is written for Windows and for Linux side by side; where the two are the same, there is one line.

What has been proven before you start, and what this page is for: the core, the fast core and
the measurement logic all pass their tests in simulation, at the RGMII pins, against a model of
the PHY; the baseline and the fast bitstreams build with no timing violation at 8 ns. What simulation cannot show is the real
PHY, its strap resistors and its delays, the cable and the PC. This page is where those are
checked.

## 1. What you need

- The KR260 Robotics Starter Kit: the board, its 12 V power supply, its micro-USB cable.
- A PC with a wired Ethernet port (a USB Ethernet adapter is fine) and one Ethernet cable. A
  second short cable for the wire-to-wire measurement (step 9).
- Vivado on that PC, 2025.1 or later (see the README: 2025.2 and earlier need no licence; from
  2026.1 the free BASIC tier covers the K26). The JTAG cable driver comes with it on Windows; on
  Linux it is installed separately (step 4).
- Python 3.8 or later, and this folder.

The board's PL has two Ethernet ports, both behind TI DP83867 PHYs. This course uses:

| Port | On the board | PHY | Used for |
|---|---|---|---|
| J10B | the RJ45 marked for PL Ethernet 2 (GEM2) | U79 | the core (baseline or fast): connect the PC here |
| J10A | the RJ45 marked for PL Ethernet 3 (GEM3) | U80 | only with `--gen`: the traffic generator, cabled to J10B |

J10C and J10D belong to the processor system and are not used.

## 2. Build the bitstream

    python etherbits.py build                 # the baseline core of stage 10 on J10B
    python etherbits.py build --core fast     # the fast core of stage 11, with its latency meter
    python etherbits.py build --core fast --gen   # and J10A as generator and stopwatch

Each build takes 5 to 20 minutes, depending on the PC. It uses your accepted designs where you have them and the
reference designs elsewhere (the list is kept in `workspace/build/kr260-*/manifest.json`), and
ends by printing the timing (worst slack, which must not be negative), the use of the device and
the path of `fpga.bit`. The reports are in the same folder: `timing_summary.rpt`,
`utilization.rpt`, `clock_interaction.rpt`, `check_timing.rpt`.

## 3. Give the PC an address on the board's network

The board answers at **192.168.1.128** (MAC address 02:00:00:00:00:00), on UDP port 1234 (echo)
and 1235 (the latency meter). The PC needs a fixed address in the same network on the adapter
that goes to the board: **192.168.1.100**, mask 255.255.255.0, no gateway.

| Windows | Linux |
|---|---|
| Settings, Network and internet, Ethernet (the adapter cabled to the board), IP assignment: Edit, Manual, IPv4 on. IP address 192.168.1.100, subnet mask 255.255.255.0, gateway empty. Save. (Or Control Panel, Network Connections, the adapter's Properties, Internet Protocol Version 4.) | Find the adapter's name with `ip link` (for example `enp3s0`). With NetworkManager: `nmcli con add type ethernet ifname enp3s0 con-name kr260 ipv4.method manual ipv4.addresses 192.168.1.100/24`, then `nmcli con up kr260`. Without it, for this session only: `sudo ip addr add 192.168.1.100/24 dev enp3s0` and `sudo ip link set enp3s0 up`. |
| Windows may ask whether the network is public or private: private is fine. Its firewall lets the echoes back in, since the PC sent first. | No firewall rule is needed for replies to datagrams the PC sent. |

Changing an adapter's address needs administrator rights on both systems; it changes nothing
else on the PC.

## 4. Connect and program

1. Connect the micro-USB cable to the board's USB-JTAG port and to the PC.
2. Connect the PC's Ethernet adapter to **J10B**.
3. Power the board. (Whether programming the PL over JTAG needs the SD card's operating system
   running is not known yet: it should not, and the first board run settles it. If `program`
   reports that the device is not ready, boot the SD card's image first and try again.)
4. Program:

       python etherbits.py program                       # the last bitstream built
       python etherbits.py program workspace/build/kr260-fast/fpga.bit

| Windows | Linux |
|---|---|
| The JTAG driver was installed with Vivado. If the board is not found, run Vivado's installer again and tick the cable drivers, or run `<Vivado>\data\xicom\cable_drivers\nt64\install_drivers_wrapper.bat` as administrator. | Install the cable drivers once: `cd <Vivado>/data/xicom/cable_drivers/lin64/install_script/install_drivers` and `sudo ./install_drivers`, then unplug and plug the USB cable again. |

`program` starts Vivado's hardware server, finds the K26 on the JTAG chain and loads the
bitstream. Within a second of programming, **LED 0** (the carrier's user LED on ball F8; which of the
carrier's markings that is was not found in AMD's documents) blinks slowly: the design found the
PHY on its management bus, set its delays, and read them back as written. A fast blink means the PHY answered but read back something else; no blink
means no PHY answered (see "If something does not work").

The port's own link light shows that the PHY and the PC agreed on a speed. The core needs
1000 Mb/s: it runs on (or takes its frames with) the PHY's 125 MHz receive clock, through a clock
generator that locks only at that rate, and it starts once it has locked. An adapter that settles
at 100 Mb/s gets no answer.

## 5. A first echo

    python tools/udp_send.py

sends five numbered datagrams to 192.168.1.128:1234 and checks the five echoes:

      1: 18 bytes back from 192.168.1.128:1234 in 0.412 ms
      ...
    5 of 5 echoes came back unchanged

The round trip printed is the PC's, and almost all of it is the PC's own network stack; the board
answers in microseconds. `--text hello` sends a word instead; `--size 1472` the largest datagram;
`--count 100 --interval 0.01` a hundred in a row. **LED 1** lights after each echo.

On Linux, `nc -u 192.168.1.128 1234` and typing a line works too, and `arping -I enp3s0
192.168.1.128` shows the board's ARP replies. `ping` gets **no answer**, on either system: the
core answers ARP and UDP, and has no ICMP.

## 6. Look at it in Wireshark

Wireshark on the PC's adapter, with the filter `ip.addr == 192.168.1.128 || arp`, shows the
PC's ARP request, the board's reply, and each datagram and its echo, ports swapped. Every frame
should decode without a warning. If Wireshark is not installed, a browser-based viewer built on
its dissectors works on a saved capture (`.pcapng` from `dumpcap`, or the `.pcap` that
Run my testbench offers in the course).

## 7. Which build is on the board

`python tools/board_latency.py show` answers only with the fast build (the baseline has no
meter): count 0 right after programming.

## 8. Latency at the board's pins (fast build)

    python tools/board_latency.py echo --count 2000 --sizes 64,1500

For each frame size, the tool clears the meter, sends 2000 datagrams to port 1234 one at a time,
and reads the meter back. The meter in the design takes a time mark when a request's UDP header
passes J10B's receiver and another when the echo's passes the transmitter; both marks sit a fixed
number of bytes after the start of their frames, so their difference is the time from start of
frame to start of frame at the pins, to the nearest 8 ns clock. Each run is stored for the
Latency lab (`board-fast-64` and `board-fast-1500` in `workspace/latency/`), as runs of your
own. The lab already holds stored simulation runs of the same core: open it, choose the scenario
Alone, 64 bytes, the stage 11 core, and lay `board-fast-64` over it (Lay over, at the top; the
delay must be first in to first out, the only one a meter's lines carry). A quick run of the same
scenario from a terminal makes a fresh one:

    python etherbits.py latency --scenario alone --variant 64 --which fast --core reference

The two should match to a clock or two: the meter sits inside the FPGA, a fixed number of bytes
into each frame, and sees what the pins see.

A run is refused if the meter counted a different number of packets than came back, or missed a
pair: then a start and a stop belong to different packets.

## 9. Wire to wire (generator build)

This measures the board the way a trading firm quotes a switch: from the first bit of the
request on the cable to the first bit of the reply on the cable, both PHYs included.

1. Build and program with `--gen` (the core on J10B is the baseline unless `--core fast`).
2. Connect J10A to J10B with a short cable. Nothing else.
3. Two seconds after programming, J10A sends datagrams until the first comes back (ARP on both
   sides), clears its meters, then sends 2000 datagrams with 64-byte frames and 2000 with 1500-byte
   frames to J10B, one at a time, and times each echo. LED 1 lights while it runs. Give it a few
   seconds.
4. Move the cable's end from J10B to the PC (J10A stays connected; it keeps its results). J10A
   answers at **192.168.1.129**.
5. `python tools/board_latency.py fetch-gen` stores `board-wire-64` and `board-wire-1500`.

These numbers are more than J10B's own wire-to-wire latency: they hold J10A's PHY sending, the
cable, J10B's PHY receiving, the core, J10B's PHY sending, the cable and J10A's PHY receiving. With
the fast core on J10B, step 8's run gives the core's part at J10B's pins; half of what J10A measures
beyond it is one PHY pair and one cable run, and J10B's wire-to-wire latency is its pin number plus
that half. (In the simulation, `tests/board/check_gen.py`, with a model of 24 clocks for each PHY
pair and cable, J10A measures 113 clocks and J10B's own meter 63.)

## 10. The board's figure and the simulated one

The latency lab's figures are the core alone, pin to pin: from the SFD at the FPGA's receive pins
to the reply's SFD at its transmit pins (`docs/LATENCY.md`). Each measurement on the board takes in
more, and it helps to know how much of what you see is the core:

| Part of the trip | What it adds | Fixed or varying |
|---|---|---|
| The PC's program and network stack, sending | microseconds, more under load | varies a lot: scheduling, interrupts, other work |
| The PC's network card | its own queues and DMA | varies |
| The cable | about 5 ns a metre | fixed for a given cable |
| The PHY chip, receiving | its receive latency, in its data sheet | almost fixed (it recovers the clock and decodes the line code) |
| **The core, pin to pin** | **what the lab measures** | **fixed for an idle core; grows with the load** |
| The PHY chip, sending | its transmit latency, in its data sheet | almost fixed |
| The cable back, the PC's card and stack, receiving | as on the way out | varies |

- **Step 8 (the meter in the FPGA)** sees what the pins see, so its figure is the lab's first-in
  to first-out figure, to a clock: compare it with the stored run of the same core and scenario.
- **Step 9 (the generator on J10A)** adds two PHY crossings each way and two cable runs: subtract
  step 8's figure and halve the rest to get one PHY pair and one cable run.
- **A round trip timed on the PC** (a ping, `tools/udp_send.py` with a stopwatch) measures the PC
  far more than the core. A program that sends a datagram and waits for its echo sees the
  operating system's send path, the card, the wire, the core, the wire, the card's interrupt or
  polling interval and the receive path, and the core's part (half a microsecond for the stage 11
  core) drowns in the rest, which is tens of microseconds and varies from one packet to the next.
  That is why the course measures inside the FPGA and on the cable between its two ports, never on
  the PC's clock.

## If something does not work

| What you see | Windows | Linux |
|---|---|---|
| `program` finds no board | Is the micro-USB cable in the JTAG port? Device Manager should list a USB Serial Converter (FTDI). Reinstall the cable drivers (step 4). | `lsusb` should list Future Technology Devices (FTDI). Run `install_drivers` (step 4) and replug. |
| LED 0 does not blink | The design found no PHY on J10B's management bus. Program again; if it persists, build with `--phy-reset` (the design then pulses the PHY's reset before talking to it). | same |
| LED 0 blinks fast | The PHY answered but read back other delays than written. Note it in an issue with `show` output. | same |
| No link light on J10B | Is the cable in J10B, and is the PC's adapter set to automatic speed? | `ethtool enp3s0` should say 1000Mb/s. |
| Link light, but no echo and no ARP reply | Is the link at 1000 Mb/s? Settings, Network and internet, Ethernet, the adapter's properties show the link speed. A 100 Mb/s adapter or cable does not work with this core. | `ethtool enp3s0` should say 1000Mb/s. |
| `udp_send.py`: no echo | Is the adapter's address 192.168.1.100 (step 3)? `arp -a` should list 192.168.1.128 at 02-00-00-00-00-00 after a try. | `ip neigh` should list 192.168.1.128 at 02:00:00:00:00:00. |
| Echoes with wrong bytes, or none for large datagrams only | The receive timing is off: build with another `--rx-code` (the PHY's receive clock delay, (code + 1) x 0.25 ns; the default 11, 3.0 ns, is the middle of the window the build's timing analysis finds; try 10 and 12 first; the build prints its timing). | same |
