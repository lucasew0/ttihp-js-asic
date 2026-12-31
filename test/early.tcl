# openroad -exit early.tcl with STEP (directory of a layout step), PDK_DIR (…/ihp-sg13cmos5l), CORNER (slow, fast)
# Timing before detailed routing, wires estimated from the placement: to compare trials with each other, not with a finished layout.
set p $::env(PDK_DIR)/libs.ref; set c $::env(CORNER)
set cells [dict get {slow slow_1p08V_125C fast fast_1p32V_m40C} $c]
set ram [dict get {slow slow_1p08V_125C fast fast_1p32V_m55C} $c]
read_liberty $p/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$cells.lib
read_liberty $p/sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x16_c2_bm_bist_$ram.lib
read_db [glob $::env(STEP)/*.odb]
read_sdc [glob $::env(STEP)/tt_um*.sdc]
foreach l {Metal2 Metal3 Metal4} { set_layer_rc -layer $l -resistance 0.000515 -capacitance 0.000182 }
set_layer_rc -layer Metal1 -resistance 0.00084375 -capacitance 0.00014
set_wire_rc -signal -layer Metal3; set_wire_rc -clock -layer Metal4
estimate_parasitics -placement
proc slacks {paths} { set l {}; foreach e $paths { lappend l [format %.2f [get_property $e slack]] }; return $l }
if {$c eq "fast"} {
  puts "HOLD fast: [slacks [find_timing_paths -path_delay min -group_path_count 12 -endpoint_path_count 1]]"
  exit
}
puts "INSIDE slow: [slacks [find_timing_paths -path_delay max -to [all_registers -data_pins] -group_path_count 12 -endpoint_path_count 1]]"
set l {}
foreach x [get_cells *u_x] {
  foreach q [get_pins -of_objects $x] { set at([get_property $q lib_pin_name]) $q }
  set r [get_property [lindex [find_timing_paths -path_delay max -through $at(A)] 0] slack]
  set f [get_property [lindex [find_timing_paths -path_delay max -through $at(B)] 0] slack]
  lappend l [format %.2f:%+.2f $f [expr {$r - 8.3335 - $f}]]
}
puts "OUTPUTS slow, spare time : difference of the two edges: $l"
exit
