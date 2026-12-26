# Matched cell-plus-pin-capacitance comparison. Neither design has SPEF or SAIF here.
set libs /home/runner/pdk/ihp-sg13cmos5l/libs.ref
foreach kind {stdcell sram} {
    foreach file [glob $libs/sg13cmos5l_${kind}/lib/*typ_1p20V_25C.lib] {
        read_liberty $file
    }
}
read_verilog $::env(NETLIST)
link_design $::env(TOP)
create_clock -name sys -period 25 [get_ports clk]
set_power_activity -input -activity 0.1 -duty 0.5
report_power
