# The hierarchy of a design as Vivado elaborates it: every instance of a module, its instance
# name and its parent, after the generate branches are decided; and, for a list of nets, the
# instances whose pins each net reaches. Batch mode only (no GUI):
#
#   vivado -mode batch -nojournal -nolog -source tools/hierarchy.tcl -tclargs <args file>
#
# The arguments file holds lines "key value": top, part, out (the JSON file to write), file (one
# per source, read in order), generic (name=value, for the top), net (a hierarchical net name
# whose connections to report: the pins on every segment of it). Paths use forward slashes.

set args_file [lindex $argv 0]
set top ""
set part ""
set out ""
set files {}
set generics {}
set nets {}
set fh [open $args_file r]
while {[gets $fh line] >= 0} {
    set line [string trim $line]
    if {$line eq "" || [string index $line 0] eq "#"} { continue }
    set key [lindex $line 0]
    set value [string range $line [expr {[string length $key] + 1}] end]
    switch -- $key {
        top { set top $value }
        part { set part $value }
        out { set out $value }
        file { lappend files $value }
        generic { lappend generics $value }
        net { lappend nets $value }
    }
}
close $fh

foreach f $files { read_verilog $f }
set opts [list -rtl -top $top -part $part]
foreach g $generics { lappend opts -generic $g }
if {[catch {synth_design {*}$opts} err]} {
    puts "EB_ERROR elaboration failed: $err"
    exit 1
}

proc json_str {s} {
    set s [string map [list "\\" "\\\\" "\"" "\\\""] $s]
    return "\"$s\""
}

set o [open $out w]
puts $o "\{"
puts $o "  \"top\": [json_str $top],"
puts $o "  \"cells\": \["
set first 1
foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE == 0}] {
    set name [get_property NAME $c]
    set ref [get_property REF_NAME $c]
    set orig [get_property ORIG_REF_NAME $c]
    if {$orig eq ""} { set orig $ref }
    set parent [get_property PARENT $c]
    if {!$first} { puts $o "," }
    set first 0
    puts -nonewline $o "    \{\"name\": [json_str $name], \"ref\": [json_str $ref], \"module\": [json_str $orig], \"parent\": [json_str $parent]\}"
}
puts $o ""
puts $o "  \],"
# logic written directly in a module, not in an instance below it: the primitives whose parent it is
set counts [dict create]
foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE == 1}] {
    dict incr counts [get_property PARENT $c]
}
puts $o "  \"logic\": \{"
set first 1
dict for {parent n} $counts {
    if {!$first} { puts $o "," }
    set first 0
    puts -nonewline $o "    [json_str $parent]: $n"
}
puts $o ""
puts $o "  \},"
puts $o "  \"nets\": \{"
set first 1
foreach n $nets {
    set obj [get_nets -quiet $n]
    set pins {}
    if {[llength $obj] > 0} {
        # every segment of the net, at every level of the hierarchy, and the pins on them
        foreach p [get_pins -quiet -of_objects [get_nets -quiet -segments [lindex $obj 0]]] {
            lappend pins [json_str [get_property NAME $p]]
        }
        set found 1
    } else {
        set found 0
    }
    if {!$first} { puts $o "," }
    set first 0
    puts -nonewline $o "    [json_str $n]: \{\"found\": $found, \"pins\": \[[join $pins {, }]\]\}"
}
puts $o ""
puts $o "  \}"
puts $o "\}"
close $o
puts "EB_DONE [llength [get_cells -hierarchical -filter {IS_PRIMITIVE == 0}]] instances"
exit 0
