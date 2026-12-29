# Moves long Metal2 wires that fail the antenna check up to Metal4 and routes again (see LiftAntennaWires in
# librelane_plugin_sram_pdn.py).
#
# The repair before this puts a diode beside the gate. The way sideways to the diode is on Metal3, so while Metal2 is
# made the diode is not connected yet and the wire still charges the gate; more diodes end the same way. On Metal4 the
# long part is made after Metal3, when the gate is already connected to its diode or to its driver.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb
source $::env(SCRIPTS_DIR)/openroad/common/set_routing_layers.tcl
source $::env(SCRIPTS_DIR)/openroad/common/drt.tcl
drt_ndr

# {net layer} of every gate that fails
proc failing {report} {
    check_antennas -report_file $report
    set found {}
    set f [open $report]
    while {[gets $f line] >= 0} {
        if {[regexp {^\s*Net:\s+(\S+)} $line -> net]} continue
        if {[regexp {^\s*Layer:\s+(\S+)} $line -> layer]} continue
        if {[string match "*VIOLATED*" $line]} { lappend found [list $net $layer] }
    }
    close $f
    return [lsort -unique $found]
}

proc lift {net} {
    set tech [ord::get_db_tech]
    foreach n {1 2 3 4} { set metal($n) [$tech findLayer Metal$n] }
    set step [[$::block getGCellGrid] getGridY]
    set step [expr {[lindex $step 1] - [lindex $step 0]}]
    set long {}
    set rest {}
    foreach g [$net getGuides] {
        set b [$g getBox]
        set e [list [[$g getLayer] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax]]
        if {[lindex $e 0] eq "Metal2" && [$b yMax] - [$b yMin] > 2 * $step} { lappend long $e } else { lappend rest $e }
    }
    if {![llength $long]} { return 0 }
    set new $rest
    foreach l $long {
        lassign $l - x0 y0 x1 y1
        lappend new [list Metal4 $x0 $y0 $x1 $y1]
        # Where something else meets the long part: a way up from there, and only there
        foreach r $rest {
            lassign $r layer a0 b0 a1 b1
            set box [list [expr {max($x0, $a0)}] [expr {max($y0, $b0)}] [expr {min($x1, $a1)}] [expr {min($y1, $b1)}]]
            if {[lindex $box 0] >= [lindex $box 2] || [lindex $box 1] >= [lindex $box 3]} continue
            lappend new [list Metal3 {*}$box]
            if {$layer eq "Metal1"} { lappend new [list Metal2 {*}$box] }
        }
    }
    $net clearGuides
    foreach e [lsort -unique $new] {
        lassign $e layer x0 y0 x1 y1
        set m $metal([string index $layer end])
        odb::dbGuide_create $net $m $m [odb::Rect r $x0 $y0 $x1 $y1] 0
    }
    if {[$net getWire] ne "NULL"} { odb::dbWire_destroy [$net getWire] }
    return 1
}

for {set i 0} {$i < $::env(ANTENNA_LIFT_ROUNDS)} {incr i} {
    set bad [failing $::env(STEP_DIR)/before-$i.rpt]
    puts "\[INFO\] Antenna round $i: [llength $bad] failing: $bad"
    if {![llength $bad]} break
    if {[lsearch -not -index 1 $bad Metal2] >= 0} {
        log_cmd repair_antennas [lindex [split $::env(DIODE_CELL) "/"] 0] -ratio_margin $::env(DRT_ANTENNA_REPAIR_MARGIN) -allow_congestion
    }
    set lifted 0
    foreach b $bad {
        lassign $b name layer
        if {$layer eq "Metal2"} { incr lifted [lift [$::block findNet $name]] }
    }
    puts "\[INFO\] Moved $lifted wires up"
    drt_run $i -droute_end_iter $::env(DRT_OPT_ITERS) -or_seed 42 -verbose 1
}
write_views
