# AMD Kria KR260 (K26 SOM, xck26-sfvc784-2LV-c): pins and clocks of board/kr260/fpga.v.
#
# Pins: AMD's KR260 board files (XilinxBoardStore kr260_carrier 1.1 with kr260_som 1.1), AMD's
# KR260 TSN platform constraints (kria-vitis-platforms, pin_timing.xdc) and the KR260 example of
# the taxi repository agree on every pin below. RGMII, MDIO and the PHY resets sit in the HP
# banks 66 (J10B) and 65 (J10A), at 1.8 V.
#
# The PHYs' LED pins (E4, E3, C1 and R7, T7, L1) are also their strap pins and are left alone.

# ---- clock: 25 MHz from the carrier (HPA_CLK0_P) ----
set_property -dict {LOC C3 IOSTANDARD LVCMOS18} [get_ports clk_25mhz]
create_clock -period 40.000 -name clk_25mhz [get_ports clk_25mhz]
# C3 and J10B's receive clock (D4) share clock region X1Y3, whose MMCM serves the receive clock
# (rgmii_rx_clock); the 25 MHz clock reaches its MMCM in another region of the same column
# through its global buffer
set_property CLOCK_DEDICATED_ROUTE SAME_CMT_COLUMN [get_nets clk_25mhz_buf]

# ---- LEDs: the two user LEDs of the carrier ----
set_property -dict {LOC F8 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 8} [get_ports {led[0]}]
set_property -dict {LOC E8 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 8} [get_ports {led[1]}]
set_false_path -to [get_ports {led[*]}]
set_output_delay 0 [get_ports {led[*]}]

# ---- J10B: TI DP83867 U79 (GEM2), bank 66 ----
set_property -dict {LOC D4 IOSTANDARD LVCMOS18} [get_ports phy2_rx_clk]
set_property -dict {LOC A1 IOSTANDARD LVCMOS18} [get_ports {phy2_rxd[0]}]
set_property -dict {LOC B3 IOSTANDARD LVCMOS18} [get_ports {phy2_rxd[1]}]
set_property -dict {LOC A3 IOSTANDARD LVCMOS18} [get_ports {phy2_rxd[2]}]
set_property -dict {LOC B4 IOSTANDARD LVCMOS18} [get_ports {phy2_rxd[3]}]
set_property -dict {LOC A4 IOSTANDARD LVCMOS18} [get_ports phy2_rx_ctl]
set_property -dict {LOC A2 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports phy2_tx_clk]
set_property -dict {LOC E1 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy2_txd[0]}]
set_property -dict {LOC D1 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy2_txd[1]}]
set_property -dict {LOC F2 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy2_txd[2]}]
set_property -dict {LOC E2 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy2_txd[3]}]
set_property -dict {LOC F1 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports phy2_tx_ctl]
set_property -dict {LOC B1 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12} [get_ports phy2_reset_n]
set_property -dict {LOC G3 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12} [get_ports phy2_mdc]
set_property -dict {LOC F3 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12 PULLUP TRUE} [get_ports phy2_mdio]

# ---- J10A: TI DP83867 U80 (GEM3), bank 65 ----
set_property -dict {LOC K4 IOSTANDARD LVCMOS18} [get_ports phy3_rx_clk]
set_property -dict {LOC H1 IOSTANDARD LVCMOS18} [get_ports {phy3_rxd[0]}]
set_property -dict {LOC K2 IOSTANDARD LVCMOS18} [get_ports {phy3_rxd[1]}]
set_property -dict {LOC J2 IOSTANDARD LVCMOS18} [get_ports {phy3_rxd[2]}]
set_property -dict {LOC H4 IOSTANDARD LVCMOS18} [get_ports {phy3_rxd[3]}]
set_property -dict {LOC H3 IOSTANDARD LVCMOS18} [get_ports phy3_rx_ctl]
set_property -dict {LOC J1 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports phy3_tx_clk]
set_property -dict {LOC U9 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy3_txd[0]}]
set_property -dict {LOC V9 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy3_txd[1]}]
set_property -dict {LOC U8 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy3_txd[2]}]
set_property -dict {LOC V8 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports {phy3_txd[3]}]
set_property -dict {LOC Y8 IOSTANDARD LVCMOS18 SLEW FAST DRIVE 12} [get_ports phy3_tx_ctl]
set_property -dict {LOC K1 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12} [get_ports phy3_reset_n]
set_property -dict {LOC R8 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12} [get_ports phy3_mdc]
set_property -dict {LOC T8 IOSTANDARD LVCMOS18 SLEW SLOW DRIVE 12 PULLUP TRUE} [get_ports phy3_mdio]

# ---- slow pins: reset and MDIO are timed by the design's own pacing, not by the tools ----
set_false_path -to [get_ports {phy2_reset_n phy3_reset_n phy2_mdc phy3_mdc phy2_mdio phy3_mdio}]
set_output_delay 0 [get_ports {phy2_reset_n phy3_reset_n phy2_mdc phy3_mdc phy2_mdio phy3_mdio}]
set_false_path -from [get_ports {phy2_mdio phy3_mdio}]
set_input_delay 0 [get_ports {phy2_mdio phy3_mdio}]

# ---- RGMII receive clocks ----
create_clock -period 8.000 -name phy2_rx_clk [get_ports phy2_rx_clk]
create_clock -period 8.000 -name phy3_rx_clk [get_ports phy3_rx_clk]

# The RGMII timing (input and output delays) depends on the build: it is in rgmii.tcl, which
# tools/build_board.tcl reads after this file with the delays the build was made for.
