#!/bin/bash
# power.sh RUN TEST [MODULE]: what a laid-out chip draws while it runs one of our tests.
# RUN is a run folder of LibreLane that went at least to OpenROAD.STAMidPNR-3, PDK_ROOT the kit. Needs openroad and cocotb.
# The test runs on the netlist of the layout, every cell pin is recorded, OpenROAD works the power out from that at the
# typical corner (1.2 V, 25 degrees), with the wires estimated from the placement and the clock tree as built.
set -e
run=$(realpath "$1") root=$(realpath "$(dirname "$0")/../..") t=$(mktemp -d) name=tt_um_lucasew0_braavos
lib=$PDK_ROOT/ihp-sg13cmos5l/libs.ref
trap 'rm -rf "$t"' EXIT
cp -r "$root/test" "$root/sw" "$root/src" "$t"; cd "$t/test"; rm -rf sim_build
cp "$run/final/nl/$name.nl.v" gate_level_netlist.v
python3 - <<'P'
s = open("tb.v").read(); a = '$dumpfile("tb.fst");\n    $dumpvars(0, tb);'
assert s.count(a) == 1
open("tb.v", "w").write(s.replace(a, '$dumpfile("tb.vcd");\n    $dumpvars(2, tb.user_project);'))
P
make -s GATES=yes FST= COCOTB_TEST_FILTER="$2" COCOTB_TEST_MODULES="${3:-test}" > sim.log 2>&1 || true
grep -E "TESTS=.*PASS" sim.log
cat > p.tcl <<T
read_liberty $lib/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib
read_liberty $lib/sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x16_c2_bm_bist_typ_1p20V_25C.lib
read_db $(ls "$run"/*-openroad-repairantennas/1-*/*.odb)
read_sdc $(ls "$run"/*-openroad-stamidpnr-3/resolved.sdc)
set_propagated_clock [all_clocks]
set_layer_rc -layer Metal1 -resistance 0.00084375 -capacitance 0.00014
foreach m {2 3 4} { set_layer_rc -layer Metal\$m -resistance 0.000515 -capacitance 0.000182 }
set_wire_rc -signal -layer Metal3
set_wire_rc -clock -layer Metal3
estimate_parasitics -placement
read_vcd -scope tb/user_project tb.vcd
report_activity_annotation
report_power
exit
T
openroad -exit -threads 1 -no_splash p.tcl | tail -17
