# Reports of the layout

**The chip on this branch, commit `26efc2d`** ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52809931057)): layout, precheck, antenna, layout against netlist, and 27 of 27 tests on the gates passed.
Its Verilog is that of `e091730`. The layout differs in two repairs and in two settings of the placement. GitHub's layouts at 60 MHz, what is left in ns:

| | `1773146` | `e091730`, faults of the restart repaired | `4cc7978`, layout repaired too | `26efc2d`, wires less crowded |
|---|---|---|---|---|
| inside the chip, slow corner | 0.50 | 0.23 | 0.77 | **1.53** |
| outputs, slow corner, clock high for 45 / 50 / 55 / 60 % | 2.56 / 1.72 / 0.89 / 0.06 | 2.53 / 1.69 / 0.86 / 0.03 | 2.90 / 2.07 / 1.23 / 0.40 | **2.80 / 1.96 / 1.13 / 0.30** |
| hold, fast corner | 0.06 | 0.20 | 0.16 | **0.20** |
| the two clock edges at a pin, apart at worst | 0.62 | 0.88 | 0.12 | **0.08** |
| highest clock, slow corner | 61.8 MHz | 60.8 MHz | 62.9 MHz | **66.1 MHz** |

- With the real delays of the layout 81 of 81 tests passed ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52848555450): slow at 55 and 45 %, fast at 55 %), also for `4cc7978` ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52830937049)). `e091730` passed 80 ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52695389793)).
- [`hold_twice.tcl`](../../hold_twice.tcl): the tool slows signals that arrive too early with delay cells of 0.6 ns. It had put them into the slowest paths as well, up to five in one. Now it leaves those paths alone.
- [`odb_pin_buffers.py`](../../odb_pin_buffers.py) moves all flops of a pin's cell next to the pin, not two of three.
- The cells stand at a density of 65 %, not 60 %, and the placer's wire length coefficient is 0.2, not 0.25. With the old settings the build hit GitHub's limit of six hours with one short left.
  The fourteen settings that we tried are on the branch `combined-undo-twins-margin-trials`.

On its netlist, without delays, the 640 protocols of `verify/four` ran four at once: 640 of 640 right ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/53064082312), [results](../../verify/four/results/gates.jsonl), command at the top of
[`run.py`](../../verify/four/run.py)).

Its highest clock in the other corners is 152.0 MHz (fast) and 102.9 MHz (typical). When the clock is high for 40 to 60 % of its period, with 20 % of it kept for the board, nothing fails in any corner:
[the numbers](clock-high-40-to-60-26efc2d.txt).

The rest of this page is about the commit before both repairs.

**GitHub's build of commit `1773146`** ([run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52465921585)): the numbers are near the end of the log of its job "gds". Layout, precheck and viewer passed.
Commits `d485dad` and `c1fb5f1` hold the same circuit: after synthesis their netlist is the same, line for line.

| Corner | Highest clock |
|---|---|
| fast, 1.32 V, -40 C | 143.8 MHz |
| typical, 1.20 V, 25 C | 96.6 MHz |
| slow, 1.08 V, 125 C | **61.8 MHz**; at 60 MHz 0.50 ns are left |

- Antenna and layout against netlist (LVS) passed. The flow does not run the design rule check (DRC) itself; Tiny Tapeout's precheck does.
- The tests on the gates (job "gl_test") failed in the builds of `d485dad` and `c1fb5f1`, because of unknown values: a real program memory wakes up with random contents, the test's memory with unknown ones. Since
  [`1773146`](https://github.com/lucasew0/ttihp-js-asic/commit/1773146) the test gives it random contents. It passed there, 26 of 26.
- 155 edges in the slow corner are slower than the 1.0 ns that we asked for; the cell library allows 2.5. Five nets drive 9 inputs where we asked for 8.

**Local build** of the same netlist, placed separately by the same tools, 63.7 MHz in the slow corner:

| File | What |
|---|---|
| [timing-summary.txt](timing-summary.txt), [frequencies.txt](frequencies.txt) | setup, hold and highest clock in three corners |
| [clock-high-40-to-60.txt](clock-high-40-to-60.txt) | what is left when the clock is high for 40 to 60 % of its period, with 20 % of it kept for the board |
| [antenna.txt](antenna.txt), [lvs-end.txt](lvs-end.txt) | antenna rules (an empty table: no violation), layout against netlist |

The 640 protocols of `verify/four` ran four at once on this netlist as well, without delays: 640 of 640 right.

The [picture of the layout](../img/layout.png) shows the local build.
