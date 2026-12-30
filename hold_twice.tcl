# Runs one of LibreLane's timing repairs with the hold repair done in two passes.
#
# Told to allow setup violations, the hold repair puts its delay cells (0.6 ns each at the slow corner) anywhere, also
# into the middle of the slowest paths: up to 5 in one path. Told not to, it leaves the short paths alone that share a
# gate with a slow one. So the first pass keeps out of paths with less setup slack than the setup repair aims at, with
# the whole hold margin, and only what is left then is repaired wherever it takes, with the smaller *_HOLD_REST_MARGIN.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
rename repair_timing repair_timing_once
proc repair_timing {args} {
    set allow [lsearch $args "-allow_setup_violations"]
    if { "-hold" ni $args || $allow < 0 } { return [repair_timing_once {*}$args] }
    set first [lreplace $args $allow $allow]
    puts "+ first pass: repair_timing $first"
    repair_timing_once {*}$first
    set margin [expr {[lsearch $args "-hold_margin"] + 1}]
    set rest [lreplace $args $margin $margin [expr {[string match *PostCTS $::env(STEP_ID)] ? $::env(PL_HOLD_REST_MARGIN) : $::env(GRT_HOLD_REST_MARGIN)}]]
    puts "+ the rest: repair_timing $rest"
    repair_timing_once {*}$rest
}
source $::env(SCRIPTS_DIR)/openroad/rsz_timing_[string range [string tolower $::env(STEP_ID)] end-6 end].tcl
