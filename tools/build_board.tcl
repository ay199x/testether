# Builds a bitstream for a board, non-project flow, in Vivado batch mode:
#
#     vivado -mode batch -source tools/build_board.tcl -tclargs <build folder>
#
# The build folder holds what `python etherbits.py build` wrote: params.tcl (part, top, generics,
# board folder, RGMII settings) and files.tcl (the Verilog files). Results land in the same
# folder: fpga.bit, and the reports timing.rpt, timing_summary.rpt, utilization.rpt,
# clock_interaction.rpt, check_timing.rpt and cdc.rpt, plus build_status.txt with one line per
# result for the command line to read.

set build_dir [lindex $argv 0]
cd $build_dir
source params.tcl
source files.tcl

proc status {line} {
    set f [open build_status.txt a]
    puts $f $line
    close $f
    puts "STATUS $line"
}

file delete -force build_status.txt
status "start [clock format [clock seconds] -format {%Y-%m-%d %H:%M:%S}]"

foreach f $verilog_files {
    read_verilog $f
}
read_xdc [file join $board_dir fpga.xdc]

set cmd [list synth_design -top $top -part $part -flatten_hierarchy rebuilt]
foreach g $generics {
    lappend cmd -generic $g
}
eval $cmd
status "synth done"
report_utilization -file utilization_synth.rpt
if {[info exists synth_only] && $synth_only} {
    status "synth only"
    return
}

# constraints that need the netlist: RGMII timing and the clock crossings
source [file join $board_dir rgmii.tcl]
source [file join $board_dir cdc.tcl]

opt_design
place_design
phys_opt_design
route_design
status "route done"
# the routed design, for looking at timing again without a rebuild (open_checkpoint routed.dcp)
write_checkpoint -force routed.dcp

report_timing_summary -max_paths 10 -report_unconstrained -file timing_summary.rpt
report_timing -max_paths 20 -nworst 1 -sort_by group -file timing.rpt
report_utilization -file utilization.rpt
report_clock_interaction -file clock_interaction.rpt
check_timing -verbose -file check_timing.rpt
report_cdc -details -file cdc.rpt

# the figures the command line prints
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
status "wns $wns"
status "whs $whs"
foreach clk [get_clocks] {
    set p [get_timing_paths -quiet -max_paths 1 -nworst 1 -setup -to $clk]
    if {[llength $p]} {
        status "clock $clk wns [get_property SLACK $p]"
    }
}
# paths between clocks that no constraint covers
set unc 0
foreach line [split [read [open check_timing.rpt]] "\n"] {
    if {[regexp {There (are|is) (\d+) (register/latch pins with no clock|pins? that (is|are) not constrained for maximum delay|input ports? with no input delay specified|ports? with no output delay specified|combinational latch loops|unconstrained internal endpoints)} $line -> - n]} {
        if {$n > 0} {
            status "check_timing $line"
            incr unc $n
        }
    }
}
status "unconstrained $unc"
# clock pairs whose paths are timed as if the clocks were related, though they are not
set unsafe 0
foreach line [split [report_clock_interaction -return_string] "\n"] {
    if {[regexp -nocase {timed \(unsafe\)} $line]} {
        incr unsafe
        status "clock_interaction $line"
    }
}
status "unsafe $unsafe"
# each RGMII transmit port again with the clock pessimism term set aside, since that term depends
# on how the MMCMs' phase shift is modelled (board/<board>/rgmii.tcl): both must be met
foreach clk [get_clocks -quiet *_tx_clk] {
    set port [string range $clk 0 end-7]
    set pins [get_ports -quiet [list ${port}_txd[*] ${port}_tx_ctl]]
    foreach {kind type} {setup max hold min} {
        set p [get_timing_paths -quiet -to $pins -delay_type $type -max_paths 1]
        if {[llength $p]} {
            set slack [get_property SLACK $p]
            set cpr [get_property CLOCK_PESSIMISM $p]
            status [format "tx %s %s slack %.3f pessimism %.3f without %.3f requirement %s" $port $kind $slack $cpr [expr {$slack - abs($cpr)}] [get_property REQUIREMENT $p]]
        }
    }
}
set util [report_utilization -return_string]
foreach name {"CLB LUTs" "CLB Registers" "Block RAM Tile"} {
    if {[regexp "\\|\\s*$name\\s*\\|\\s*(\[0-9.\]+)" $util -> n]} {
        status "util $name $n"
    }
}

write_bitstream -force fpga.bit
status "bitstream fpga.bit"
