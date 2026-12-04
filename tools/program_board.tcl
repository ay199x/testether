# Programs a bitstream into the board over JTAG, in Vivado batch mode:
#
#     vivado -mode batch -source tools/program_board.tcl -tclargs <fpga.bit> [<device name pattern>]
#
# Starts the local hardware server, opens the first JTAG target, picks the FPGA whose name matches
# the pattern (xck26* for the Kria K26) and programs it. Prints "PROGRAM ok" or "PROGRAM failed: ...".

set bit [lindex $argv 0]
set pattern [expr {[llength $argv] > 1 ? [lindex $argv 1] : "xck26*"}]

if {![file exists $bit]} {
    puts "PROGRAM failed: no bitstream at $bit"
    exit 1
}

open_hw_manager
if {[catch {connect_hw_server -allow_non_jtag} err]} {
    puts "PROGRAM failed: could not start or reach the hardware server: $err"
    exit 1
}
set targets [get_hw_targets -quiet]
if {![llength $targets]} {
    puts "PROGRAM failed: no JTAG cable found (is the board's USB cable connected, and the cable driver installed?)"
    exit 1
}
open_hw_target [lindex $targets 0]
set devices [get_hw_devices -quiet $pattern]
if {![llength $devices]} {
    puts "PROGRAM failed: no device matching $pattern on [lindex $targets 0]; found: [get_hw_devices -quiet]"
    exit 1
}
set dev [lindex $devices 0]
current_hw_device $dev
refresh_hw_device -update_hw_probes false $dev
set_property PROBES.FILE {} $dev
set_property PROGRAM.FILE $bit $dev
if {[catch {program_hw_devices $dev} err]} {
    puts "PROGRAM failed: $err"
    exit 1
}
refresh_hw_device -update_hw_probes false $dev
puts "PROGRAM ok: $bit into $dev"
close_hw_target
disconnect_hw_server
close_hw_manager
