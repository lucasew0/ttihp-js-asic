# the slowest paths of the finished layout, and from the clock to each output pin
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
read_sdc [glob $f/sdc/*.sdc]
foreach e [find_timing_paths -path_delay max -group_path_count 400 -endpoint_path_count 1] {
  puts "PATH [get_property $e slack] [get_full_name [get_property $e startpoint]] -> [get_full_name [get_property $e endpoint]]"
}
report_checks -path_delay max -group_path_count 6 -endpoint_path_count 1 -format full_clock_expanded -fields {slew cap fanout net}
puts "=== outputs"
foreach o [all_outputs] {
  foreach d {rise fall} { foreach t {rise fall} {
    foreach e [find_timing_paths -path_delay max -${d}_from [get_clocks clk] -${t}_to $o] { puts "OUT [get_full_name $o] clk_$d out_$t [get_property $e slack] [get_full_name [get_property $e startpoint]]" }
  } }
}
