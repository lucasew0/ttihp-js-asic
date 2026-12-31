# sta -exit power.tcl with FINAL and PDK_DIR: power of the finished layout from the recording test/tb.vcd, typical corner
set f $::env(FINAL); set p $::env(PDK_DIR)
read_liberty $p/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib
read_liberty $p/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x16_c2_bm_bist_typ_1p20V_25C.lib
read_verilog [glob $f/nl/*.nl.v]
link_design tt_um_lucasew0_braavos
read_spef [glob $f/spef/nom/*.spef]
read_sdc [glob $f/sdc/*.sdc]
read_vcd -scope tb/user_project test/tb.vcd
report_activity_annotation
report_power
