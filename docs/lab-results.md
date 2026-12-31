# The lab: test and layout results

Measured on Dec 25 2026 on the version in this branch, which is `v0.1-baseline` (a477263) plus the lab.
The layout was made locally with LibreLane. [lab.md](lab.md) explains the registers and formats.

## How much a recording holds (1024 words, random data)

| Signal | Time | Data |
|---|---|---|
| UART 115200 | 8.4 ms | 97 bytes |
| CAN 500 kbit/s | 3.4 ms | 15 frames |
| USB low-speed | 1.3 ms | 19 packets of 8 bytes |
| I2C 400 kHz | 1.0 ms | 46 bytes |
| 10BASE-T | 68 us | 84 bytes |
| SPI 10 MHz, 2 lines | 51 us | 64 bytes |

Plain sampling at 60 MHz would fill the same memory in 34 us.

## Checks

| Check | Result |
|---|---|
| New tests (RTL) | 16 of 16 pass |
| Older chip and protocol tests with the lab added | same results as before: 8 chip tests, and 52 cases for CAN, Ethernet, JTAG, SWD, PS/2 and USB (those test files are in the branch `v0.1-merged`; 4 of the tests record known v0.1 limits) |
| Lab unused, against v0.1-baseline | 1.4 million clocks of random traffic, 9 seeds, no difference on the pins |
| Proofs (short cases, see Limits) | no recorded edge is lost or moved, open-drain pins are never driven high, faults land where the count says; 6 deliberately broken versions all fail |
| Layout (LibreLane, local) | 0 wiring violations, 0 antenna violations, layout matches the netlist, power connected |
| Area | 69 % of the core used (baseline 53 %) |
| Slow corner at 60 MHz | 2.13 ns spare, about 68.8 MHz (baseline, built the same way: 2.74 ns) |
| Hold | no violations; the tightest is 0.017 ns, on a memory input at the fast corner, after the flow's 0.25 ns safety allowance |
| Gate level, on the final netlist | 24 of 24 pass (8 old, 16 new) |

The first gate-level run of the USB fault test failed. D+ and D- switch one after the other at the same simulated
instant in a netlist, and the test took that for a level. The test now looks only at levels that last, and the chip is unchanged.

Not clean: the tool warns of slow edges at the slow corner (1031 pins, limit 1 ns set by us) and of 8 nets over their
load limit, five of them outputs of the new memory (up to 0.097 pF, limit 0.064). Timing beyond that limit is extrapolated, so these nets want shorter wires or buffers next to the memory before a submission. The two power connectivity messages in the log
come before the power stripes are extended over the memories; the later check on both nets passes.

`src/pnr.sdc` is new: it asks placement for 0.2 ns more hold at the memories. Without it the layout had 30 hold violations of up to 0.1 ns.

## Limits

- Recorder and player share one memory port, so the chip cannot record while it plays.
- A fault starts 5 clocks (83 ns) after the edge that triggers it. It cannot corrupt that same edge.
- `low` on a line that someone else drives push-pull is a short circuit. The chip cannot tell.
- The host should read a trace after the recording ends. The byte-engine can read at any time.
- The proofs cover short cases: 9 clocks of any two-wire activity, counts and delays up to 5. The long cases are simulations.
- No FPGA run, no sign-off DRC, no GitHub build.
