# Reports of the layout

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

On the netlist of the local build, without delays, the 640 protocols of `verify/four` ran four at once: 640 of 640 right ([results](../../verify/four/results/gates.jsonl), command at the top of
[`run.py`](../../verify/four/run.py)).

The [picture of the layout](../img/layout.png) shows the local build.
