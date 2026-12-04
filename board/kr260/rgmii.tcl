# RGMII timing for the KR260 build, sourced by tools/build_board.tcl after synthesis, with
#   rx_delay_ns   the PHYs' receive clock delay (RGMIIDCTL: (code + 1) x 0.25 ns)
#   phy3_used     1 when J10A is in use (the generator build)
#
# The numbers are the TI DP83867 data sheet's (SNLS504G, table 6.10, RGMII timing at 1000 Mb/s).
#
# Receive: with its delay on, the PHY's data are set up and held at least 1.2 ns around each
# clock edge at its pins (TsetupT, TholdT; the data sheet gives them for its 2.0 ns delay), 1.0 ns
# at the receiver's (TsetupR, TholdR). Another delay moves the edge within that window, which is
# how this script takes it (an extrapolation of that row): data are taken as valid from
# rx_delay_ns - 1.0 before to 3.0 - rx_delay_ns after each clock edge at the FPGA's pins
# (center-aligned DDR inputs, AMD's template). The builds use 3.0 ns (RX_CODE 11), the middle of
# the window the timing analysis finds. Each receive clock passes an MMCM whose feedback
# runs through the global buffer (rgmii_rx_clock), which brings the clock at the IDDRs back to
# about the time of the pin.
#
# Transmit: the FPGA centres the clock (clk90, or the receive clock's 90 degree copy) and the
# PHY adds no delay, so the PHY needs the data 1.0 ns before and after each clock edge at its
# pins (TsetupR, TholdR; center-aligned DDR outputs). Clock and data sent together with the PHY's
# delay on would need them within 0.5 ns of each other (TskewT), which the FPGA's output paths
# do not meet across process corners.
#
# The MMCMs are set to PHASESHIFT_MODE LATENCY (Vivado 2025.1's default, set here so that no
# release's default matters): a 90 degree clock keeps the waveform
# {0 4} and its 90 degrees appear as insertion delay. The timer's default pairing would then take
# each data edge with the next clock edge, half a cycle late, so rgmii_tx pairs them explicitly:
# data launched on a rising (falling) edge of the core's clock is taken by the rising (falling)
# edge of the forwarded clock in the same cycle (setup, requirement 0), and must hold past the
# opposite edge before it (hold, requirement -4 ns). WAVEFORM mode ({2 6}) pairs the same edges by
# itself; the two give the same delays to within about 0.02 ns and differ in one term, the clock
# pessimism on the path from the receive clock's pin to the MMCM, which the timer takes across a
# rising and a falling transition there: WAVEFORM charges it (about -0.33 ns on each check),
# LATENCY credits it (about +0.30 ns). tools/build_board.tcl therefore also reports each transmit
# port's slack with that term set aside, and a build is only taken as met if that is not
# negative either. Each MMCM's 0 and 90 degree buffers share a CLOCK_DELAY_GROUP, so that their
# trees are balanced and the 90 degrees arrive as 90.

# LATENCY on every MMCM, where the release knows the property; rgmii_tx checks the result
foreach mmcm [get_cells -quiet -hier -filter {REF_NAME == MMCME4_ADV}] {
    if {[lsearch -exact [list_property $mmcm] PHASESHIFT_MODE] >= 0} {
        set_property PHASESHIFT_MODE LATENCY $mmcm
    }
}

proc delay_group {name cells} {
    set bufs [get_cells -quiet $cells]
    if {[llength $bufs] != 2} {
        puts "clock delay group $name: buffers not found ($cells)"
        return
    }
    set nets [get_nets -of_objects [get_pins -of_objects $bufs -filter {REF_PIN_NAME == O}]]
    set_property CLOCK_DELAY_GROUP $name $nets
    puts "clock delay group $name: $nets"
}

proc rgmii_rx {port} {
    global rx_delay_ns
    set dv_b [expr {$rx_delay_ns - 1.0}]
    set dv_a [expr {3.0 - $rx_delay_ns}]
    set clk ${port}_rx_clk
    set pins [get_ports [list ${port}_rxd[*] ${port}_rx_ctl]]
    set_input_delay -clock $clk -max [expr {4.0 - $dv_b}] $pins
    set_input_delay -clock $clk -min $dv_a $pins
    set_input_delay -clock $clk -max [expr {4.0 - $dv_b}] $pins -clock_fall -add_delay
    set_input_delay -clock $clk -min $dv_a $pins -clock_fall -add_delay
}

# the cell that drives a port's output buffer: for the transmit clock, the ODDRE1 that makes it
# (on UltraScale+ placed as an OSERDESE3, whose clock pin is CLK)
proc driver_cell {port} {
    set obuf [get_cells -of_objects [get_pins -leaf -of_objects [get_nets -of_objects [get_ports $port]] -filter {DIRECTION == OUT}]]
    set in_net [get_nets -of_objects [get_pins -of_objects $obuf -filter {DIRECTION == IN}]]
    return [get_cells -of_objects [get_pins -leaf -of_objects $in_net -filter {DIRECTION == OUT}]]
}

proc rgmii_tx {port} {
    set oddr [driver_cell ${port}_tx_clk]
    set src [get_pins -of_objects $oddr -filter {REF_PIN_NAME == CLK || REF_PIN_NAME == C}]
    puts "RGMII $port: transmit clock forwarded from $src"
    create_generated_clock -name ${port}_tx_clk -source $src -multiply_by 1 [get_ports ${port}_tx_clk]
    # the pairing below is right only while the forwarded clock's 90 degrees are latency
    set wave [get_property WAVEFORM [get_clocks ${port}_tx_clk]]
    if {[expr {[lindex $wave 0] != 0.0 || [lindex $wave 1] != 4.0}]} {
        error "RGMII $port: the forwarded clock's waveform is {$wave}, not {0 4}: the MMCMs' phase shift is not modelled as latency, so the transmit constraints do not apply"
    }
    set pins [get_ports [list ${port}_txd[*] ${port}_tx_ctl]]
    # center aligned: 1.0 ns of setup and of hold at the PHY
    set_output_delay -clock ${port}_tx_clk -max 1.0 $pins
    set_output_delay -clock ${port}_tx_clk -min -1.0 $pins
    set_output_delay -clock ${port}_tx_clk -max 1.0 $pins -clock_fall -add_delay
    set_output_delay -clock ${port}_tx_clk -min -1.0 $pins -clock_fall -add_delay
    # the edges, paired as in hardware (the 90 degrees are latency, see above)
    set data_clk [get_clocks -of_objects [get_pins -of_objects [driver_cell ${port}_txd[0]] -filter {REF_PIN_NAME == CLK || REF_PIN_NAME == C}]]
    set fwd [get_clocks ${port}_tx_clk]
    puts "RGMII $port: data on $data_clk, forwarded clock $fwd"
    set_multicycle_path 0 -setup -end -rise_from $data_clk -rise_to $fwd
    set_multicycle_path 0 -setup -end -fall_from $data_clk -fall_to $fwd
    set_false_path -setup -rise_from $data_clk -fall_to $fwd
    set_false_path -setup -fall_from $data_clk -rise_to $fwd
    set_false_path -hold -rise_from $data_clk -rise_to $fwd
    set_false_path -hold -fall_from $data_clk -fall_to $fwd
}

delay_group sys_clocks {clk_bufg_inst clk90_bufg_inst}
delay_group phy2_rx_clocks {phy2_rx_clock_inst/clk_bufg_inst phy2_rx_clock_inst/clk90_bufg_inst}
rgmii_rx phy2
rgmii_tx phy2
if {$phy3_used} {
    delay_group phy3_rx_clocks {phy3_rx_on.phy3_rx_clock_inst/clk_bufg_inst phy3_rx_on.phy3_rx_clock_inst/clk90_bufg_inst}
    rgmii_rx phy3
    rgmii_tx phy3
}
