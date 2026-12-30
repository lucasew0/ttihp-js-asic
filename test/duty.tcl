# sta -exit duty.tcl with FINAL (runs/wokwi/final), PDK (…/ihp-sg13cmos5l), CORNER (slow, typ, fast)
# setup and hold of the finished layout with the clock high for 40 to 60 % of its period
set f $::env(FINAL); set p $::env(PDK_DIR); set c $::env(CORNER)
set full [dict get {slow nom_slow_1p08V_125C typ nom_typ_1p20V_25C fast nom_fast_1p32V_m40C} $c]
set cells [dict get {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m40C} $c]
set ram [dict get {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m55C} $c]
read_liberty $p/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$cells.lib
read_liberty $p/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x16_c2_bm_bist_$ram.lib
read_verilog [glob $f/nl/*.nl.v]
link_design tt_um_lucasew0_braavos
set h [open [glob $f/sdc/*.sdc]]; set sdc [read $h]; close $h
if {[llength [glob -nocomplain $f/spef/nom/*.spef]]} { read_spef [glob $f/spef/nom/*.spef] } else { puts "NO SPEF" }
proc worst {paths} { set w ""; foreach e $paths { set s [get_property $e slack]; if {$w eq "" || $s < $w} {set w $s} }; return $w }
foreach high {50 55 45 52 60 40} {
  regexp {create_clock -name clk -period ([\d.]+) } $sdc - t
  set n [regsub {(create_clock -name clk -period [\d.]+) } $sdc "\\1 -waveform {0 [expr {$t * $high / 100.0}]} " new]
  if {$n != 1} { error "no clock in the constraints" }
  set h [open duty_$c.sdc w]; puts $h $new; close $h
  read_sdc duty_$c.sdc
  set outs [find_timing_paths -path_delay max -to [all_outputs] -group_path_count 100 -endpoint_path_count 1]
  set bad 0; foreach e $outs { if {[get_property $e slack] < 0} {incr bad} }
  puts "RESULT $c corner, clock high $high%: outputs worst [worst $outs] ns, failing $bad, all paths worst [worst [find_timing_paths -path_delay max]] ns, hold [worst [find_timing_paths -path_delay min]] ns"
  if {$high in {50 55 45}} { report_checks -path_delay max -format end }
}
