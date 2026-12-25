#!/bin/bash
# Proofs of the lab blocks (yosys, yosys-smtbmc, yices or z3). See docs/lab.md for what each one claims.
#   ./run.sh            all proofs; ./run.sh mutants   the same proofs on broken copies, which must fail
S=$(command -v yices-smt2 > /dev/null && echo yices || echo z3)
cd "$(dirname "$0")"; O=${OUT:-/tmp/braavos-formal}; mkdir -p "$O"
prove() { # name depth mode srcdir
  yosys -q -p "read_verilog -formal -sv $4/braavos_fifo.v $4/braavos_lab_trace.v $4/braavos_lab_seq.v $4/braavos_lab_fault.v $1.v; \
     prep -flatten -top $1; memory_map; opt -full; async2sync; dffunmap; write_smt2 -wires $O/$5.smt2" > "$O/$5.log" 2>&1 || { echo "$5 BUILD FAILED"; tail -3 "$O/$5.log"; return; }
  if [ "$3" = induct ]; then
    yosys-smtbmc -s $S -t "$2" "$O/$5.smt2" >> "$O/$5.log" 2>&1 && yosys-smtbmc -s $S -i -t "$2" "$O/$5.smt2" >> "$O/$5.log" 2>&1
  else yosys-smtbmc -s $S -t "$2" "$O/$5.smt2" >> "$O/$5.log" 2>&1; fi
  [ $? = 0 ] && echo "$5 proved ($3, $2 clocks)" || echo "$5 FAILED"
}
if [ "$1" = mutants ]; then
  mut() { rm -rf "$O/m$1"; cp -r ../src "$O/m$1"; sed -i "$3" "$O/m$1/$2"; cmp -s "../src/$2" "$O/m$1/$2" && echo "mutant $1 changes nothing"; prove $4 $5 bmc "$O/m$1" "mutant$1_$4"; }
  mut 1 braavos_lab_trace.v "s/span  = recording \& ~put \& (lo == DMAX)/span  = recording \& ~put \& (lo == DMAX - 1)/" fv_roundtrip 36 &
  mut 2 braavos_lab_trace.v "s/(credit != 3'd4) | pop/(credit != 3'd3)/" fv_roundtrip 36 &
  mut 3 braavos_lab_trace.v "s/step  = put ? hi_v : h_new/step  = h_new/" fv_roundtrip 36 &
  wait
  mut 4 braavos_lab_fault.v "s/o \& ~in_od\[g\]/o/" fv_pins 4 &
  mut 5 braavos_lab_seq.v "s/n == 16'd0/n <= 16'd1/" fv_seq 16 &
  mut 6 braavos_lab_seq.v "s/ \& ~restart)/)/" fv_seq 16 &
  wait
else
  prove fv_roundtrip 36 bmc ../src fv_roundtrip & prove fv_pins 4 induct ../src fv_pins & prove fv_seq 16 bmc ../src fv_seq &
  wait
fi
