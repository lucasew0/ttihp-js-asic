# A trial, not the chip

The repaired second combined chip (branch `combined-undo-twins-margin`) whose registers get no clock while nothing changes.
It is laid out here to measure timing, wiring and power. Nobody has decided to use it.

- Every register keeps its value unless its enable is 1, and is written with the reset inside the enable. Synthesis then puts
  one clock gate in front of each group of four or more registers (`SYNTH_CLOCKGATE_*` in `src/config.json`). Clock gating is
  as old as low-power chips; the program stores of this chip already used the same cell.
- It does the same as the chip of `combined-undo-twins-margin`: 5,565 next values of registers and pins were compared by a
  solver, for any content of all registers and any input, and none differs. With one reason to wake up left out, it finds the fault.
- The job that puts a build on the project's page is left out on this branch.
