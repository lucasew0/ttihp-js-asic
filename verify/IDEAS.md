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

## Protocols the chip was never designed for, drawn at random (Dec 26 2026): keep

The idea is conboy's: [Vernier](https://github.com/conboy/vernier) freezes its chip and then writes firmware for the 45 sigrok
protocols it was not designed with (45 of 45, also on an FPGA). We take the same list, but a hash of our frozen commit
puts it in order, so nobody picks the easy ones, and each round does the next twelve (`verify/heldout/`). sigrok must read exactly
what was sent. Chip: v0.1-merged (baf694d), unchanged. RTL simulation.

| Protocol | What runs | Instructions |
|---|---|---|
| IEEE-488 (both kinds) and GPIB | eight data lines, ATN, EOI and the three-wire handshake; then Commodore's serial kind | 48, 34 |
| HDMI CEC | a sender and a player that recognises its address and acknowledges | 48 |
| DALI | a lamp controller and a lamp that answers queries | 46 |
| TLC5620 | four digital-to-analogue converters | 12 |
| MCS-48 | program memory bus, 100 fetches, address and data on the same lines | 38 |
| TDM audio | eight channels of 16 bits at 48 kHz, from the chip's own memory | 14 |
| SWIM | STM8 programmer and target: entry sequence, write, read, reset | 58 |
| Wiegand | card reader, 26 bits with parity | 11 |
| Z80 | instruction fetch, memory and I/O reads and writes | 21 |
| On-off keying | an Oregon v3 style sensor message | 2 |
| Commodore serial | a talker and a listener, with end-of-message signalling | 32 |

| Runs | Result |
|---|---|
| Merged v0.1, fresh random data, normal host | 96 of 96 |
| Merged v0.1, a host that pauses up to 400 us before every word | 28 of 28 |
| The outside-clock version (patch 8) | 28 of 28 |
| Control: one random pulse removed from the recording | 73 of 80 noticed |

- Five of the twelve worked at the first run. The rest had mistakes in the test bench or the firmware, none in the chip. The one worth
  remembering: an OUT with a side-set repeats the side-set while it waits for data, so on the Z80 bus the strobe fell before the data
  came. A `wait txavail` in front cures it.
- The lost pulses that nobody noticed were checked for five runs: handshake lines that the decoder ignores, or moments when it does not look.
- Limits: the author of the firmware also worked on the chip. The host supplies parity bits. The SWIM target and the MCS-48 memory follow a
  script. The Z80 has no address lines and one cycle length. Not run on the gates or on an FPGA.
- Next: round 2 is below.

## Made-up protocols on the outside-clock version (Dec 26 2026)

The stricter judge, fresh seeds, same programs on both chips, plus the outside clock for receiving with a clock line.

| Set | merged v0.1 | with the outside clock |
|---|---|---|
| fastpc, 128 protocols | 104 | 106 |
| evalpc, 240 protocols at ordinary speeds | 236 | 236, the same ones |

The two it gains are clocked receives with 20 to 22 ns pulses. Too few to change the advice to leave it out.

## Half-clock edges: a very short reset (Dec 26 2026)

Codex pointed out that `braavos_halfedge` can come out of reset inverted if reset is high at one rising edge and gone before the next
falling edge. True for the block alone (reproduced). It cannot happen in the chip: its reset comes from a flop, so it always lasts over
a falling edge. 191,189 half-clock checks with one-clock resets from a flop: none wrong. Anyone who reuses the block must keep that.

### Round 2 (Dec 26 2026): twelve more, 24 of 45 done

| Protocol | What runs | Instructions |
|---|---|---|
| Qi | what a phone tells the charger, 2 kbit/s, four kinds of packet with checksum | 6 |
| DSI | light levels and a dimmer that receives them | 18 |
| Gray code | rotary encoder with four tracks, both ways round | 6 |
| AUD | trace port at 3.5 MHz: only the digits of an address that changed | 9 |
| DMX512 | start code and 479 lamps at 250 kbit/s, from the chip's memory | 14 |
| ST7735 | display commands and pixels, 10 MHz | 11 |
| Morse | words of letters and digits | 19 |
| Modified Miller | ISO 14443 A reader to card, 106 kbit/s | 22 |
| EM4100 | RFID tag with row and column parity | 2 |
| Seven segments | eight lines from two engines | 16 |
| Stepper motor | step and direction, each step with its own delay | 13 |
| RC-6 | infrared remote, mode 0, without the carrier | 27 |

| Runs | Result |
|---|---|
| Merged v0.1, fresh random data, normal host | 72 of 72 |
| Merged v0.1, a host that pauses up to 400 us before every word | 22 of 22 |
| The outside-clock version (patch 8) | 12 of 12 |
| Control: one random pulse removed from the recording | 54 of 54 noticed |

- Two real lessons. The Miller program takes an empty queue as the end of a frame, so a pausing host broke every frame (0 of 3); fed from
  the chip's memory by the byte-engine it does not care. And clock recovery's half mode cannot run ticks slower than 0.73 ms (DSI needs 0.83),
  so the dimmer uses twice the tick rate instead.
- No fault in the chip. Several expectations about sigrok's habits were wrong at first and were corrected (idle level, small letters,
  RC-6 header said twice).
- Limits: Qi's bits are handed over with start, parity, stop and inverted. The seven segments change over a few clocks, not in the same
  one. DMX has 479 lamps and not 512, because one word holds one slot. EM4100 is fed 64 bits with the parity worked out by the host.

### Every bad line there is, not some of them (Dec 26 2026), 12-opponent.patch

- Idea: proofs of the biphase mark protocol (Vaandrager and de Groot; Brown and Pike) treat the wire as an opponent. Here the receiver is
  a program for our chip. The opponent picks every bit and moves every edge up to a limit; a search visits every state that program and
  line can reach together, so frames may be of any length. The engine is the Python model that is proved equal to the Verilog.

| Receive program from `test/` | Every edge may be off by | One step more | All cells too long or short, no jitter |
|---|---|---|---|
| Ethernet, 10 Mbit/s | 8.3 ns | 10.4 ns: lost | 17 % holds, 21 % lost |
| USB low speed, 1.5 Mbit/s | 150 ns | 167 ns: lost | 5 % holds, 7.5 % lost |
| UART, 1 Mbaud | 233 ns | 250 ns: lost | 5 % holds, 6.7 % lost |

- Control: the opponent's shortest win, played to the Verilog of the engine, is misread there too, in all three.
- Why it is worth having: one step beyond the limit, random lines of 200 bits were still read in 139 (Ethernet), 160 (USB) and 192 (UART)
  of 200 tries. A random test can easily call that good. At the limit 200 of 200 passed in all three.
- It agrees with what we had: Ethernet passed at 8 ns and lost frames at 10 ns in the random tests; UART's 5 % agrees with theory (5.3 %).
- As a tuning tool: 288 variants of the Ethernet receiver (divider, delay, half mode, bits skipped), none stands more than the one we have.
- Limits: the end of a frame is not part of it (idle pulse, SE0). A signal caught by the input flip-flops just as it changes may be
  seen a clock later; that is not added, so take a clock off for real pins. USB and UART edges move in whole clocks. Not claimed as
  a first: the method is old, we have only not seen it used on the programs of a protocol chip (two web searches).

### Round 3 of the random real protocols (Dec 27 2026): twelve more, 36 of 45 done, 13-heldout-round3.patch

| Protocol | What runs | Instructions |
|---|---|---|
| DCF77 | the German time signal: two whole minutes with date and parity, a thousand times faster than real time | 12 |
| Microwire | reads and writes of a serial EEPROM, both ends | 13 |
| Parallel bus | eight data lines and a clock from three engines, 2 to 3 MHz | 15 |
| EM4305 | a reader writes an RFID tag by switching its 125 kHz field | 21 |
| USB Power Delivery | source capabilities, request, accept, vendor message, 300 kbit/s biphase mark with 4b5b and CRC-32 | 11 |
| Signature analysis | test points for an HP 5004A, 256 clocks each | 13 |
| SD card | start-up commands and the card's answers on the same wire, 400 kHz | 22 |
| AVR PDI | programmer and ATxmega on the same wire, seven kinds of instruction | 11 |
| PT2262 | radio remote with three kinds of digit | 12 |
| NEC infrared | address, command and their inverses, without the carrier | 20 |
| MDIO | a controller reads and writes a PHY's registers, both ends, 2.5 MHz | 18 |
| Maple bus | Dreamcast frames, two lines that take turns as the clock, about 2 Mbit/s | 23 |

| Runs | Result |
|---|---|
| Merged v0.1, fresh random data | 97 of 97 |
| Merged v0.1, a host that pauses up to 400 us before every word | 20 of 20 |
| The outside-clock version (patch 8) | 12 of 12 |
| Control: one random pulse removed from the recording | 60 of 68 noticed |

- The eight that went unnoticed were looked at: a clock pulse while nothing is being sent (SD card, PDI), an edge in the preamble (USB
  Power Delivery, 3) and, for EM4305, most likely one of the many cycles of the field. A real receiver would not mind those either.
- No fault in the chip. Nine programs were right the first time; the other corrections were in the test (bit order, a name in sigrok's
  list, words collected too late, and a data pattern that sigrok takes for the end of an EM4305 command).
- Limits: DCF77 runs the program for real time with its divider set 1,000 times lower, and sigrok is told that time passes 1,000 times
  slower. USB PD symbols, checksums and parities are worked out by the host. PDI's and Microwire's far ends are a second engine whose
  answers the host hands over; for PDI also when to answer.
