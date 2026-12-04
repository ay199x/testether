# Synthesizes one design for the Synthesize button.
# vivado -mode batch -source synth.tcl -tclargs <part> <top> <clocks> <params> <file>...
# <clocks> is - for none, or port:period pairs joined by +: clk:8 or s_clk:8+m_clk:10. (On Windows
# vivado.bat splits its arguments at = and at commas, so neither may appear.)
# <params> is - for none, or name:value pairs joined by +, given to the top module: TARGET:XILINX.
# Several clocks are declared asynchronous to each other, and the longest path is reported for
# each clock on its own.

set part   [lindex $argv 0]
set top    [lindex $argv 1]
set clocks [lindex $argv 2]
set params [lindex $argv 3]
set files  [lrange $argv 4 end]

foreach f $files {
    if {[string match *.sv $f]} {
        read_verilog -sv $f
    } else {
        read_verilog $f
    }
}

# out_of_context keeps Vivado from adding I/O buffers, so the numbers are for the logic alone
set generics {}
if {$params ne "-"} {
    foreach item [split $params "+"] {
        set pair [split $item ":"]
        set name [lindex $pair 0]
        set value [lindex $pair 1]
        # a number goes as it is; anything else is a Verilog string
        if {[string is integer -strict $value]} {
            lappend generics -generic "$name=$value"
        } else {
            lappend generics -generic "$name=\"$value\""
        }
        puts "EB_PARAM $name $value"
    }
}
synth_design -top $top -part $part -mode out_of_context {*}$generics

set made {}
if {$clocks ne "-"} {
    foreach item [split $clocks "+"] {
        set pair [split $item ":"]
        set name [lindex $pair 0]
        set period [lindex $pair 1]
        if {[llength [get_ports -quiet $name]] > 0} {
            create_clock -name $name -period $period [get_ports $name]
            lappend made $name
            puts "EB_CLOCK_SET $name $period"
        }
    }
}
if {[llength $made] > 1} {
    set groups {}
    foreach name $made {
        lappend groups -group [get_clocks $name]
    }
    set_clock_groups -asynchronous {*}$groups
}

report_utilization -file utilization.rpt
report_timing_summary -file timing.rpt -max_paths 1
foreach name $made {
    set paths [get_timing_paths -quiet -setup -max_paths 1 -from [get_clocks $name] -to [get_clocks $name]]
    if {[llength $paths] > 0} {
        puts "EB_CLOCK_PATH $name [get_property SLACK [lindex $paths 0]]"
    } else {
        puts "EB_CLOCK_PATH $name NA"
    }
}
puts "EB_SYNTH_DONE"
