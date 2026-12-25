# Ideas tried from outside

Each entry: where the idea came from, what was tried, what came out. Ideas are borrowed, code is not.

## Uncertain input timing (Dec 25 2026): keep

Prompted by a Google paper on crossing- and glitch-aware RTL simulation (only its listing was read); the technique is
well known in industry. An ordinary simulation samples every pin perfectly; a real
synchroniser sees a late change one clock later, at random. `make UNSURE=<ps>` in `test/` does that to every input pin
on its own. All values are in RTL simulation at 60 MHz, on the chip with the v0.1 fixes.

| Tests | Window of doubt before each clock edge | Result |
|---|---|---|
| basic, USB, CAN, JTAG, SWD, PS/2 (47 tests) | a whole clock, 16.7 ns, one seed | all pass |
| Ethernet, 850-byte frames, 200 ppm off, 3 ns of jitter on top | 8 and 10 ns, seeds 2 to 5 | all pass |
| the same | 12 ns, seed 1 | both fail |
| Ethernet, all 8 tests | 16.7 ns, seed 1 | 3 fail |

So 10 Mbit Ethernet has about 10 ns to spare on its input edges, and the slower protocols do not care. The window is far
wider than a real flop's; it stands in for pad and board delays too. Not run on the gate-level netlist.

## No block can disturb a bit-engine (Dec 25 2026): keep

From hardware security, where information-flow proofs show that a secret cannot reach an output. `python -m isolate`
takes two chips that agree only on engine E, its program and the input pins, lets everything else differ, and proves
that engine E and its pins still agree a clock later, so for ever. It holds for all four engines. The only ways in are
the ones by design: a bus access to the engine's registers, program or pin selection, start and stop, and listening to
an output-only pin from inside. The proof fails when a way in is left out of the assumptions, and it caught three
leaks planted on purpose. It says nothing about engines that share a wire outside the chip.

Other entries state something similar (Sameerakhatoon proves it for a slot arbiter, Edoouuard for data-dependent
timing), so do not claim to be the first.

## A sender with a shaky clock, in firmware (Dec 25 2026): keep as a demo

From bit-error testers; harjag-21's entry has jitter scans in hardware and Vernier moves edges in fractions of a clock.
Here the unchanged chip does it: the byte-engine rewrites a bit-engine's divider from an LFSR (`margin/shaky.py`).
Against verilog-uart, a UART receiver by someone else, at 115.4 kbaud: clean at +-5.0 %, wrong at +-6.2 %, where
sampling in the middle of a bit predicts a limit of 5.3 %. With ticks that vary at random by up to 25 %, 34 of 240 bytes
arrive wrong where 23 were expected; up to 12 %, none. The gap is unexplained (perhaps the LFSR's values are not independent
enough). Steps are one 16.7 ns clock, so this suits slow buses only.
