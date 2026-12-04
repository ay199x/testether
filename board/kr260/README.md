# board/kr260: the AMD Kria KR260

The files that turn the course's core into a bitstream for the KR260 (K26 SOM,
`xck26-sfvc784-2LV-c`). `python etherbits.py build` uses them; `docs/BRINGUP.md` says how to put the
result on the board.

| File | What it is |
|---|---|
| `rtl/fpga.v` | top level: the 25 MHz clock into an MMCM (125 MHz and 125 MHz at 90 degrees), each receive clock into `rgmii_rx_clock`, MDIO's tristate, and `fpga_logic` |
| `rtl/rgmii_rx_clock.v` | a PHY's receive clock through an MMCM: the clock at the input flip-flops lined up with the pin, a 90 degree copy for a core that transmits on the receive clock, and a watchdog that resets the MMCM until it locks |
| `rtl/fpga_logic.v` | everything else, and what the simulation runs: both PHYs' set-up, the core on J10B (`CORE`), the generator on J10A (`GEN`), the LEDs |
| `rtl/phy_setup.v` | the TI DP83867's set-up over MDIO with `mdio_master` (problem 5-06): finds the PHY by its identifier, clears CFG4 bit 7, sets the RGMII delays (receive delay on, transmit delay off: the FPGA centres the transmit clock), restarts it, reads the delays back |
| `rtl/latency_port.v` | a port running `fast_udp_echo` with latency meters and their report on UDP port 1235; with `GEN = 1` also `latency_gen` |
| `rtl/latency_report.v` | the answer on port 1235: count, minimum, maximum, missed, and 256 bins per page |
| `rtl/udp_port_match.v` | the meters' time marks: a UDP port seen a fixed number of bytes into a frame |
| `fpga.xdc` | pins, I/O standards, clocks |
| `rgmii.tcl` | RGMII input and output timing from the DP83867 data sheet, for the delays a build chooses, and the MMCMs' timing settings (read after synthesis) |
| `cdc.tcl` | clock-crossing constraints for the course's modules, by register name (read after synthesis) |

The course's own modules (`fpga_core`, `fast_udp_echo`, `latency_meter`, `latency_gen` and everything
they use) are not copied here: a build takes each from the problems, the learner's accepted design
where there is one and the reference elsewhere, and lists which in its `manifest.json`.

## Another board

A new folder `board/<name>/` with the same files, adapted: the pins and I/O standards in `fpga.xdc`,
the clock generator in `rtl/fpga.v` for the board's oscillator, and the PHY set-up in
`rtl/phy_setup.v` if the PHY is not a DP83867. Then an entry for it in `BOARDS` in `eb/board.py`
(the part, the JTAG device's name, which problems its cores need), and
`python etherbits.py build --board <name>`.
