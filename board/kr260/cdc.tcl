# Clock-crossing constraints for the course's modules, sourced after synthesis. Written after
# verilog-ethernet's syn/vivado/*.tcl and lib/axis/syn/vivado/*.tcl, with the register names of
# the course's own modules. Every register that takes a signal from another clock is found by
# name, marked ASYNC_REG, and its path is either a bounded data path (pointers and handshakes:
# at most one period of the faster clock, and for Gray-coded buses a bus skew of one period)
# or a false path (the asynchronous reset of a reset synchronizer).

proc period_of {cells} {
    set clk [get_clocks -quiet -of_objects $cells]
    if {[llength $clk]} {
        return [get_property -min PERIOD $clk]
    }
    return 8.0
}

# axis_async_fifo (problems 4-07 and 1-12): Gray pointers, the frame commit, the update handshake
foreach inst [get_cells -quiet -hier -filter {ORIG_REF_NAME == axis_async_fifo || REF_NAME == axis_async_fifo}] {
    puts "clock crossing constraints: axis_async_fifo $inst"
    set wr_clk [get_clocks -quiet -of_objects [get_cells -quiet "$inst/wr_ptr_reg_reg[*]"]]
    set rd_clk [get_clocks -quiet -of_objects [get_cells -quiet "$inst/rd_ptr_reg_reg[*]"]]
    if {[llength $wr_clk] && $wr_clk eq $rd_clk} {
        # both sides on one clock (the fast core's slow path, a MAC FIFO with gtx_clk = logic_clk):
        # nothing crosses, and the paths keep their ordinary setup and hold checks
        puts "  one clock on both sides: left to the ordinary timing checks"
        continue
    }
    set wr_period [period_of [get_cells -quiet "$inst/wr_ptr_reg_reg[*]"]]
    set rd_period [period_of [get_cells -quiet "$inst/rd_ptr_reg_reg[*]"]]
    set sync [get_cells -quiet "$inst/rd_ptr_gray_sync1_reg_reg[*] $inst/rd_ptr_gray_sync2_reg_reg[*]"]
    if {[llength $sync]} {
        set_property ASYNC_REG TRUE $sync
        set from [get_cells -quiet "$inst/rd_ptr_gray_reg_reg[*]"]
        set to [get_cells "$inst/rd_ptr_gray_sync1_reg_reg[*]"]
        set_max_delay -from $from -to $to -datapath_only $rd_period
        set_bus_skew -from $from -to $to $wr_period
    }
    set sync [get_cells -quiet "$inst/wr_ptr_gray_sync1_reg_reg[*] $inst/wr_ptr_gray_sync2_reg_reg[*]"]
    if {[llength $sync]} {
        set_property ASYNC_REG TRUE $sync
        set from [get_cells -quiet "$inst/wr_ptr_gray_reg_reg[*]"]
        set to [get_cells "$inst/wr_ptr_gray_sync1_reg_reg[*]"]
        set_max_delay -from $from -to $to -datapath_only $wr_period
        set_bus_skew -from $from -to $to $rd_period
    }
    set sync [get_cells -quiet "$inst/wr_ptr_commit_sync_reg_reg[*]"]
    if {[llength $sync]} {
        set_property ASYNC_REG TRUE $sync
        set from [get_cells -quiet "$inst/wr_ptr_sync_commit_reg_reg[*]"]
        set_max_delay -from $from -to $sync -datapath_only $wr_period
        set_bus_skew -from $from -to $sync $rd_period
    }
    set sync [get_cells -quiet "$inst/wr_ptr_update_sync1_reg_reg $inst/wr_ptr_update_sync2_reg_reg $inst/wr_ptr_update_sync3_reg_reg"]
    if {[llength $sync]} {
        set_property ASYNC_REG TRUE $sync
        set_max_delay -from [get_cells "$inst/wr_ptr_update_reg_reg"] -to [get_cells "$inst/wr_ptr_update_sync1_reg_reg"] -datapath_only $wr_period
    }
    set sync [get_cells -quiet "$inst/wr_ptr_update_ack_sync1_reg_reg $inst/wr_ptr_update_ack_sync2_reg_reg"]
    if {[llength $sync]} {
        set_property ASYNC_REG TRUE $sync
        set_max_delay -from [get_cells "$inst/wr_ptr_update_sync3_reg_reg"] -to [get_cells "$inst/wr_ptr_update_ack_sync1_reg_reg"] -datapath_only $rd_period
    }
    # the memory is written on one clock and read into the output register on the other; the
    # pointers make sure an entry is read only after it was written
    set out [get_cells -quiet "$inst/m_axis_reg_reg[*]"]
    set wr_clk [get_clocks -quiet -of_objects [get_cells -quiet "$inst/wr_ptr_reg_reg[*]"]]
    if {[llength $out] && [llength $wr_clk]} {
        set rd_clk [get_clocks -quiet -of_objects $out]
        if {$rd_clk ne $wr_clk} {
            set_false_path -from $wr_clk -to $out
        }
    }
}

# sync_reset (problem 0-09): the asynchronous reset of the chain
foreach inst [get_cells -quiet -hier -filter {ORIG_REF_NAME == sync_reset || REF_NAME == sync_reset}] {
    puts "clock crossing constraints: sync_reset $inst"
    set ffs [get_cells -quiet "$inst/sync_reg_reg[*]"]
    set_property ASYNC_REG TRUE $ffs
    set_false_path -to [get_pins -of_objects $ffs -filter {IS_PRESET || IS_RESET}]
}

# sync_signal (problem 0-08): a level into another clock
foreach inst [get_cells -quiet -hier -filter {ORIG_REF_NAME == sync_signal || REF_NAME == sync_signal}] {
    puts "clock crossing constraints: sync_signal $inst"
    set ffs [get_cells -quiet "$inst/sync_reg_reg[*]"]
    set_property ASYNC_REG TRUE $ffs
    # a level that changes seldom (here the LED's activity toggle): any path into the first stage
    # is false, the second stage takes care of metastability
    set first [get_cells -quiet "$inst/sync_reg_reg[0]*"]
    set_false_path -to [get_pins -of_objects $first -filter {REF_PIN_NAME == D}]
}

# rgmii_phy_if (problem 5-05): each side's reset chain
foreach inst [get_cells -quiet -hier -filter {ORIG_REF_NAME == rgmii_phy_if || REF_NAME == rgmii_phy_if}] {
    puts "clock crossing constraints: rgmii_phy_if $inst"
    set ffs [get_cells -quiet "$inst/rx_rst_reg_reg[*] $inst/tx_rst_reg_reg[*]"]
    set_property ASYNC_REG TRUE $ffs
    set_false_path -to [get_pins -of_objects $ffs -filter {IS_PRESET || IS_RESET}]
}

# eth_mac_1g_fifo (problem 4-08): the MAC's status into the logic clock
foreach inst [get_cells -quiet -hier -filter {ORIG_REF_NAME == eth_mac_1g_fifo || REF_NAME == eth_mac_1g_fifo}] {
    puts "clock crossing constraints: eth_mac_1g_fifo $inst"
    foreach side {rx tx} {
        set ffs [get_cells -quiet "$inst/${side}_sync_reg_2_reg* $inst/${side}_sync_reg_3_reg* $inst/${side}_sync_reg_4_reg*"]
        if {[llength $ffs]} {
            set_property ASYNC_REG TRUE $ffs
            set from [get_cells -quiet "$inst/${side}_sync_reg_1_reg*"]
            set_max_delay -from $from -to [get_cells -quiet "$inst/${side}_sync_reg_2_reg*"] -datapath_only [period_of $from]
        }
    }
}
