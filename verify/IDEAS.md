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

## Pin edges on half clocks (Dec 25 2026, second run): works, optional, not laid out

From Vernier (danieltyukov), which places edges in steps of about 0.23 ns with calibrated delay lines. This is the cheap
version with ordinary flops: a rising-edge and a falling-edge flop per lane, combined with XOR. DIV_FRAC bit 8 makes an
engine's outputs follow the fraction of its tick; bits 12:9 make single lanes half a clock late. Both are off after reset
and need no change to a program. It is a separate patch (`6-half-clock-edges.patch`) because it changes the chip.

| What | Result |
|---|---|
| Unevenness of the edges at 24.576, 22.5792 and 7.3728 MHz ticks (RTL, peak to peak) | 16.2 to 16.6 ns before, 7.8 to 8.3 ns with it |
| Switched off | the bit-engine is proved equal to the one before; 55 of 55 tests pass on the whole chip |
| The pin cell | right, and at most one change per half clock, in all 65,536 sequences of 8 clocks (`python -m half --old DIR`) |
| Cell area, synthesis only | +1.8 % (445,349 to 453,166 um2, slow library) |
| Falling-edge paths, slow corner, before wires | 3.0 ns spare to the output pins, with 3.3 ns allowed outside |

- It helps rates that 60 MHz does not divide, such as audio clocks. UART, USB, CAN and 10 Mbit Ethernet gain next to nothing.
- First attempt failed: the chip's inputs listened to the half-clock signal of its own output pins, which left 1.2 ns before
  wires at the slow corner. They now listen to a copy without the delay.
- It relies on the clock being high for half of its period; an uneven clock shifts the half-clock edges by as much.
- Not done: layout, gate-level simulation. The model and register list in `verify/` do not know the new bits.

## Model learning on the JTAG target (Dec 26 2026): keep, it found a fault in our program

From automata learning (Angluin; Vaandrager's work on bank cards and TLS). Proteus (MikeKovetsky) learns the devices on
its bus in a related way; here the thing being questioned is our own chip. `python -m pytest learn`, see `learn/README.md`.

| What | Result |
|---|---|
| Learner on the standard's model, TDI held at one level, 4 seeds each | all 136 states with TDI 0 every time; with TDI 1 all 160 for 2 seeds, 157 for the other 2 |
| Chip, 2,238 complete tests made from those machines | failed: TDO kept its last level outside SHIFT, where IEEE 1149.1 wants it released |
| After three added lines in the program (`a_exit` in `test/test_jtag.py`), no change to the chip | all pass; on an open-drain pin TDO is pulled low only in SHIFT |
| Larger machines that also reach the writable register (2,273 and 2,828 states) | all 106,134 tests pass |
| OpenCores TAP | differs, as expected, in its ID code and the value captured in IR |

All 480 wrong turns in the program's state table, one at a time:

| Test | Noticed |
|---|---|
| The old random walk, 300 clocks, scans compared | 458 |
| The same walk, every TDO compared | 459 |
| Random walk of 30,000 clocks, every TDO compared | 474 |
| Complete tests | 474 |

- By reasoning, not by proof, the other 6 cannot be seen on TDO. Five change nothing; one (UPDATE-DR staying in UPDATE-DR) repeats a word
  in the mailbox, which only the host sees.
- The old test missed the TDO fault because it looked at TDO only while shifting. Comparing every TDO would have been enough.
  A long random walk caught as many wrong turns as the complete tests; what those add is the guarantee, for boxes of up to
  that many states.
- The first list of questions, tried on 331 wrong turns, missed 10, 5 of them real: with TDI held, the writable register could never be selected.
- One TCK rate (375 kHz) and one phase; RTL simulation only. TDI changes only inside the scan that selects the register.

## The outside clock sets the pace (Dec 26 2026, daily run): works, optional, laid out

From the BIO coprocessor of the Baochip-1x (Andrew "bunnie" Huang), whose cores can wait for a "quantum" that comes from a
pin. Here the edges of a lane replace the divider's ticks (SSCFG bits 5:4), so a bit-engine does one instruction per edge of
someone else's clock; `in l1` alone is a receiver. Off after reset. A separate patch (`8-pace.patch`), as it changes the chip.
Externally clocked SPI targets are common in other entries; we did not check how each of them makes its ticks.

SPI target, mode 0, both directions at once, one engine, frames of four bytes. Fastest tested SCK at which every frame
was right (`pace/race.py`, RTL simulation, 5 ns allowed for the board):

| | with WAIT | paced |
|---|---|---|
| Receiving, perfect clock (300 frames) | 15 MHz | 29.9 MHz |
| Receiving, every edge up to 2 ns off (100 frames) | 13 MHz | 24 MHz |
| Receiving, every edge up to 4 ns off (100 frames) | 12 MHz | 20 MHz |
| Replying, perfect clock (300 frames) | 6.8 MHz | 9 MHz |

| Check | Result |
|---|---|
| Switched off | the engine is proved equal to the one before (`python -m pace --old DIR`), and the control fails as it should |
| Switched on | the Verilog is proved equal to the Python model, extended for it |
| Older tests | 72 of 72 protocol tests, fuzzing, register list and the outside cores for UART, SPI, I2C, CAN, USB, JTAG, SWD and PS/2 all pass |
| An SPI controller by someone else (nandland) | right in both directions |
| Wrong edge chosen | all frames wrong, as they should be |
| Cell area, synthesis of one engine | 58,649 to 58,574 um2: no difference that synthesis can show |
| Slowest path of one engine alone, slow corner | 0.2 ns less to spare (6.7 to 6.5 ns) |

- Replies gain little: most of the delay is the two flops that every input passes through.
- An OUT that finds the FIFO empty uses up its tick. The first version of the program lost its first bit that way.

Local layout of the whole chip (librelane 3.1.0rc1, same settings as the merged version):

| | merged v0.1 | with pace |
|---|---|---|
| Slow corner, spare at 60 MHz | 3.10 ns (73.7 MHz) | 2.79 ns (72.1 MHz) |
| Smallest hold slack | 0.15 ns | 0.12 ns |
| Cells, utilisation | 41,513, 55.6 % | 40,755, 55.2 % |

- No setup or hold violations in any corner, no routing or antenna violations, LVS clean. Placement luck is worth about
  0.9 ns, so the two timings are the same as far as one run can tell.
- On the routed gates (no wire delays, random power-up state) 30 of 30 tests pass: the 8 basic ones, 17 on stuffed bits,
  2 on JTAG and the 3 of `test/test_pace.py` (both ways at 1 and 7 MHz, receiving at 22 MHz with edges 1 ns off).
- In RTL with uncertain input timing (`make UNSURE=...`), those three pass with 1 and 3 ns of doubt; with 6 and 16 ns
  receiving at 22 MHz fails and 1 and 7 MHz still pass.
- Not done: sign-off DRC, the Tiny Tapeout precheck, a GitHub build, the rest of the protocol tests on the gates.

Awkward cases, prompted by a review by Codex, all in RTL simulation (`verify/pace/test_frames.py`):

| Case | Result |
|---|---|
| First SCK rise soon after the select falls | needs 40 ns to receive and 80 ns to reply; the WAIT program needs the same |
| Nobody empties the receive FIFO | the fifth word is lost and ERROR is raised |
| 400 words in one frame, byte-engine storing them | 16-bit words arrive right up to 29.9 MHz (24 MHz with edges 2 ns off), 8-bit words up to 16 MHz |
| 300 words both ways in one frame, byte-engine storing and feeding | right at 5, 8 and 9 MHz |
| Whole frames in a row, no restart | right |
| Clocks for another chip while not selected, or a frame cut inside a byte | the bare program loses its place for good, like the WAIT program. With engine 1 watching the select and the byte-engine starting engine 0 again it recovers, if the select stays high for 1.5 us |

- "Switched off" in the proof means SSCFG bits 5:4 are 0. The old chip ignored those bits, so software that wrote ones there
  would notice a difference; none of ours does.
