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
an output-only pin from inside or to a pad (this one was named only on Dec 31, idea 98). The proof fails when a way in is left out of the assumptions, and it caught three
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
| The pin cell | right, and at most one change per half clock, in all 65,536 sequences of 8 clocks (`half/` in 6-half-clock-edges.patch) |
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

A review pointed out that `braavos_halfedge` can come out of reset inverted if reset is high at one rising edge and gone before the next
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

## A second message on wires already in use (Dec 27 2026): keep as a demo, no chip change

An SPI or I2C device looks at the data on a clock edge and does not care how long the clock then stays high, within limits. So each
clock cycle can carry one more bit: a short or a long high time. `verify/under` does it with programs only: the sender puts the hidden
bit on the clock line itself, the receiver reads the data line and, a little later, the clock line.

| Bus | Ordinary device | Hidden message |
|---|---|---|
| SPI, 1.7, 7.5 and 8.6 MHz | verilog_spi (other people's core) and sigrok read the data right in 100 of 100 random frames each | right in 500 of 500 frames each, receiver's clock up to 100 ppm off, any phase, looks up to 5 ns early or late |
| SPI, 10 and 12 MHz | same | fails in more than half |
| SPI, 15 MHz | the core loses data (it needs two of its clocks of low time between bytes), sigrok does not | not usable |
| I2C, 357 kbit/s | verilog-i2c's target acknowledges and stores the bytes, sigrok agrees; SCL at least 700 ns high and 1,633 ns low (fast mode asks for 600 and 1,300) | right, read by a second engine of the same chip |

Controls: a changed data bit is seen by the ordinary devices, a changed hidden bit is not. A use: check bits in the hidden message
repair a wrong data bit (29 of 29 single disturbances on the data wire); an ordinary SPI device has no check at all.

It is not faster: an ordinary program clocks SPI at more than twice 8.6 MHz. The gain is only that old devices stay on the bus.
It is not new: Qualcomm's US 9,710,423 (filed 2014) sends extra bits on I2C this way among others, its US 10,872,055 (filed 2016) puts one or two bits into the length of every clock pulse
of a bus that carries data on both edges (not our case: we change the high time only, and ordinary devices sample one edge), and TACAN (2019) hides sender checks in
the timing of CAN messages. RTL simulation with ideal wires; edges that rise more slowly than they fall eat into the margin of one clock.

## The published faults of other makers' chips, tried on ours (Dec 27 2026): keep, tests and firmware only

Makers of protocol hardware list the faults that reached their customers in errata sheets. That is a free catalogue of what goes
wrong in blocks like ours and gets past everybody's tests. Sheets read: ST STM32F405 and STM32L433, NXP i.MX RT1050, Microchip PIC32CK,
Nordic nRF52840 (one entry), Espressif ESP32-H2. Of TI's MSPM0 only the list of titles could be read. The faults that could exist here too became
14 tests in `verify/errata`, each with the number of the fault it comes from.

**The chip has none of those we tried, except one gap: there is no command to empty a queue.** A host that stops a transfer finds the words
that were waiting at the start of the next one (nRF52840, 214, is the same symptom). A six-instruction program throws them away.

**Four of our own sample programs or set-ups had such a fault, and all earlier tests had passed:**

| Published fault | Ours | Repair |
|---|---|---|
| Glitch in the second half of a UART stop bit spoils the next character (STM32L433, 2.17.3) | same, for a glitch of 33 ns, when the sender is 2 % slow | the start bit must stay low for half a bit, `programs.py` |
| I2C set-up time too short when the clock line is slow or held (STM32F405, 2.10.4) | the STOP did not wait for the clock line. If the target holds it after its last ACK there is no STOP at all | one more `wait`, `programs.py` |
| A clock edge nobody asked for when SPI becomes controller (STM32F405, 2.12.2) | one, with chip select active, if the clock pin is handed over first | set the idle levels first, or hand over chip select first |
| Requests around the end of a CAN frame go wrong (i.MX RT1050, ERR005829, ERR006032) | our node answered 1.4 bits after a frame, the standard asks for 3. WangXuan95's CAN core refused 7 of 8 answers, and each went out twice | `test/test_can.py`: clear the sender's own interrupt (found later, see the last section; at first only a longer wait) |

The CAN one is the most useful: our own model of a CAN node never checked the pause, and the earlier test against the outside core asked only once,
where the answer happens to be late enough. After the repair the core takes 8 of 8, and all 14 CAN tests pass, two of them new.

No fault found: a word written at every clock around a frame's end, start and restart at every clock around a halt, stop at any moment (pins hold, nothing of the
broken byte comes back), registers read back at once (99 registers, host and byte-engine), CRC with even polynomials (300 random ones), UART with 4 to 12.4 clocks to a bit.

Controls: the four old programs fail. Four faults planted in the Verilog (CRC, queue, restart, pins on stop) are each caught by the test meant for it. Two of them
were missed at first and showed that a "sweep over every clock" did not reach every clock; the tests were corrected. All 14 also pass on merged v0.1 (baf694d) without any optional change.

Known elsewhere: RemembERR (ETH Zurich, 2022) sorted 2,563 errata entries of Intel and AMD processors and proposes to use them for testing. No README of the 380 saved contest entries
mentions other makers' errata (keyword search). RTL simulation only; faults of pads and supplies, such as RP2350-E9, cannot be tried this way.

## Answering before the question is complete (Dec 27 2026): keep, firmware only

Many real parts with registers answer over SPI at once: the first data bit is due half a clock after the last address bit. A program that waits
for the whole address must look it up in that half clock. In `verify/bet` the byte-engine starts one or two address bits early, hands over the
answers of all registers that are still possible, bit by bit in turn, and the bit engine throws away the wrong ones as the last address
bits come in. 21 of 32 program words, two engines, no chip change.

30 made-up devices (0 to 4 leading bits, 5 to 8 address bits, 8 or 16 data bits, all four SPI modes, random contents), shortest clock period at
which 40 of 40 random reads are right, any phase of the clock, answer stable 6 ns before the edge that takes it:

| | merged v0.1 | with the fetch-ahead option (patch 14) |
|---|---|---|
| usual: wait for the whole address | 550 ns (1.8 MHz) | 325 ns (3.1 MHz) |
| one bit early, 2 answers | 280 ns (3.6 MHz) | 170 to 180 ns |
| two bits early, 4 answers | 200 to 210 ns (4.8 to 5 MHz) | 160 ns (6.3 MHz) |

Three bits early does not fit the program store, and the loop that skips seven wrong bits would be too slow anyway.
All registers of four devices are also read at 210 ns in random order, and sigrok reads the same bytes from the wires. Control: the usual program is wrong at that speed.

Limits: single reads only, no writes and no run of registers yet; at least 0.6 us between transactions; the table takes 2^address x data bits of
the SRAM, and a register that changes means rewriting one word for every 4 data bits (2 to 4 words). RTL simulation with ideal wires.

Not new: serial memory chips do it inside, sensing all candidates and halving them with each address bit (Atmel, US 6,038,185, long expired according to Google). None of the
380 saved contest READMEs mentions it (keyword search).

## One mistake at a time in every protocol program (Dec 27 2026): keep, tests and firmware only

`mutate/` breaks the chip to see whether the checks notice. `verify/firmware/breakit.py` does the same with the programs: one instruction is
left out, waits for the other level, jumps one place wrong, uses the other lane or a number that is one off, and the tests with other
people's cores run again. A program that is wrong and still passes is a hole in the tests, since the programs are what a user copies.

The first count showed large holes. The tests sent a few bytes over a perfect line with everything ready in time, so whatever a program does about noise,
a late host, the lines at rest or a second speaker on the bus was never needed. `demand.py` adds one demanding test for each of seven programs: glitches, a break
and 3 % speed error for the UART; rules for when a line may move, how many clock edges there are and how the lines rest for SPI, JTAG and SWD; the times of
the I2C specification and a target that holds the clock; for CAN two requests in a row, a rival that takes the bus from the answer, and a frame with a broken bit.

| Program (mistakes tried) | noticed by the tests with other people's cores | now |
|---|---|---|
| UART (37) | 31 | 36 |
| SPI controller (24) | 19 | 23 |
| SPI target (16) | 10 | 11 |
| I2C controller (44) | 36 | 40 |
| JTAG probe, bit engine (15) | 9 | 12 |
| JTAG probe, byte-engine (45) | 32 | 32 |
| SWD probe, bit engine (12) | 6 | 7 |
| SWD probe, byte-engine (45) | 29 | 29 |
| CAN node, four bit engines (82) | 38 | 49 |
| CAN node, byte-engine (288) | 153 | 206 |
| all (608) | 363 | 445 |

What is still not noticed was read through for the bit engines: nearly all of it changes nothing (a jump back that lands one place later in the same wait, a wait for an edge where
only an edge can follow, a halt before empty memory). In the byte-engine it is mostly paths for long, remote and extended CAN frames, which the core never sends; `test/test_can.py` does.
USB and PS/2 have no demanding test yet; there the first tests
notice 39 of 57 and 36 of 60 mistakes in the bit engines and 41 of 60 and 20 of 60, drawn at random, in the byte-engine. The newer UART receiver of `errata/` was not in the first tests; now 28 of its 36 mistakes are noticed, the other 8 are such jumps.

**Two faults in our CAN node, both in the program, none in the chip:**

- When another node won the bus from its answer, ours did not listen to that frame: no acknowledge and nothing in the log. CAN asks the loser to become a
  receiver. With only two nodes on the bus the winner would not have been acknowledged by anyone. Now the receiver runs beside the sender.
- After its own answer the node took the sender's interrupt for the end of the frame. From the second request on it therefore started its next answer 6 bits
  early. This is the real cause of the short pause in the errata section above; the repair there (waiting a number of ticks) only covered it for an answer of one
  length. That wait is gone, the interrupt is cleared, and every answer now starts 6.7 bits after the pause begins instead of 9 the first time and 3 later.

The 14 CAN tests pass at 500 kbit/s and 1 Mbit/s with the loser's acknowledge as the only one on the bus; the old program fails that. An answer begins about 2 to 17 bits later than
the rules allow at the earliest, depending on its length, so a node that always has something to send goes first.

Not new: the contest entries of Hem810, atlasmountainz and harshitha-venkatesh-2204 say in their READMEs that they break their firmware on purpose, and
testing by planted faults is from the 1970s (DeMillo, Lipton and Sayward 1978). RTL simulation only.

## A complete sensor at its full speed (Dec 27 2026): keep, firmware only

The section before showed how an answer can start half a clock after the address, but only for single reads. `verify/sensor` is a whole device with 64 registers of a byte: single reads,
runs of registers, writes, read-only registers, and transactions that are cut short at any bit. That is how the ADXL345 accelerometer (Analog Devices) and many
other sensors work. No chip change; two engines, 28 and 27 of their 32 program words, 287 words of the SRAM.

How: for the first byte the four registers still possible are handed over in turn, as before. For the rest of a run there is time to look up two registers at
once. A write has to change four words, since each register is stored in both forms. Chip select is looked at on every clock level, and after each transaction the byte-engine restarts the
answering engine twice: the first start runs four `pull`s, which empty the queue, the second one empties the shift register. This also answers the
question from the errata section how to empty a queue quickly: about 10 clocks instead of a bit at a time.

| | merged v0.1 | with the fetch-ahead option (patch 14) |
|---|---|---|
| shortest clock period, all four SPI modes | 195 ns; ADXL345 data sheet: 200 ns (5 MHz) | 170 ns |
| rest between transactions after a read, enough at every speed tried | 1 us; data sheet: 0.15 us | 0.5 us (0.2 us at 5 MHz) |
| rest after writing one register | 8 us | 2 us |
| longest run of writes at 5 MHz | 4 with 20 us of rest; any length from 600 ns a bit up | 14 (longest tried) |

Checked with made-up register contents, writable registers and traffic in all modes, clock duty 40 to 60 % and any phase; the answer has to stand 6 ns before the edge that takes it and a third of a bit
after. Then as an ADXL345: another person's SPI controller (nandland) at exactly 5 MHz takes the steps of Analog Devices' quick start guide, reads ten samples of
x, y and z in runs of six while the host puts in new ones, and sigrok reads the same bytes. All 7 tests also pass on the merged v0.1 chip.

Controls: 180 ns is too fast and the test says so; a controller that comes back after 0.1 to 0.5 us gets wrong answers and the next one is right again; of 383 planted mistakes in the
three programs the tests notice 316, and most of the 67 others change nothing (a jump that lands one step later in the same loop, for example).

Limits: the data sheet's 0.15 us of rest is not met, and MISO settles later than the sensor's own 40 ns after the clock edge, though in time for the next one. MISO does not let go when chip select is high, so on a shared bus it needs
one of the pins that can (not tried). New measurements must be put in between two transactions, or a run can mix old and new. Interrupt pins, the FIFO and tap detection of the real part are not there.
RTL simulation with ideal wires.

Not new: starkgit91 (edgecommit-asic) replays ADXL346-like and BMI160-like transactions, with dummy clocks before the data as far as its README says. Fetching from a partly received address was suggested in
comp.arch.embedded for a design with even less time, and serial memories do it inside (see above).

## A difficult computer at the other end (Dec 27 2026): keep, tests and firmware only

**Question.** Our USB mouse and PS/2 keyboard programs pass their tests, but the other end in those tests is polite. Do they survive a computer
that resets the bus, asks for more than there is, stops the keyboard in the middle of a key, gives up, or sends damaged bytes? The start was a
forum case (Arduino, thread 585205): a home-made keyboard lost 2 to 5 % of its keys because it did not look at the clock line.

**Answer: no.** The old USB program failed 7 of 14 situations and the old PS/2 program 9 of 11. The chip is fine; both programs are rewritten
(`test/test_usb_ls.py`, `test/test_ps2.py`) and pass all of them, on merged v0.1 too.

USB low-speed mouse, what was wrong:
- It answered a request only if the length was exactly the expected one. Linux asks for 64 bytes first and Windows for 64 and 255, and both got STALL. (Tried with a real Linux later: it falls back to 8 bytes there, but then gives up at the 9-byte request, see the last section. Windows was not tried.)
- It ignored a bus reset, so it kept its old address.
- It went on offering data after the computer had ended the transfer.
- GET_STATUS, GET_CONFIGURATION and the HID report descriptor were missing, and endpoint 1 never answered: a mouse that cannot move. `send_report()` now leaves a
  report in the SRAM and the chip delivers it, again if the acknowledge is lost.
- Answers start 4.0 to 5.2 bit times after the question (limit 6.5), also when the computer's clock is 1.5 % off with 50 ns of jitter. The image grew to 476 of 512 words.

PS/2 keyboard, what was wrong:
- It started a byte 5 to 50 us after the clock was let go; the rule is at least 50 us. Now 60 us or more.
- Asked to repeat after its own "again" (0xFE), it repeated the 0xFE instead of the last real byte, so both sides could go round for ever.
- An answer that was overtaken by the next command still came out. Now it is thrown away, and a key that was waiting comes after the answer.
- Commands that do not exist were accepted, "which code set?" got no number, "stop scanning" did not stop the keys, and a new command in place of a second byte was taken for the value.

Limits: a key is lost if the computer stops the clock in the last 4 to 5 us before the last clock pulse (seen once in 21 places x 3 stops); the chip cannot tell that edge from its own.
A USB descriptor can be read only in the lengths that are listed (others get the next shorter one, or STALL). Endpoint 1 answers before the device is configured, and halting an endpoint is not supported.
The two computers are our models after the documents and known habits of Linux and Windows, not the real systems. RTL simulation.

Planted mistakes (`firmware/breakit.py -n60 usb ps2`), one instruction at a time, noticed by the tests:

| | mistakes | noticed by the old tests | now |
|---|---|---|---|
| USB, bit engine | 60 | 35 | 44 |
| USB, byte-engine | 60 | 29 | 48 |
| PS/2, bit engine | 60 | 35 | 54 |
| PS/2, byte-engine | 60 | 18 | 53 |

The programs are new, so the rows compare the tests and not the same mistakes. What is left over mostly changes nothing (a constant that is loaded twice, a jump one step further in a waiting loop).

Not new: by their READMEs, shaikhmubin02 (protocol-emulator-asic) and Het-Bhavsar (tessera) connect their simulated chip to a real Linux kernel through USB/IP and it accepts a keyboard and a mouse,
which is a stronger proof than ours; Sarkar22, prasadp4009 and dhruvauppaluri also have devices that a host sets up. Relwire and harshitha-venkatesh-2204 test the computer stopping a PS/2 keyboard.
We did the same later that day, see the last section.

## Mending a damaged message with its own checksum (Dec 27 2026): keep, programs only

**Idea.** A checksum is used to throw a damaged message away. But a CRC of 16 bits differs for every single place at which a short pulse can hit, so it also says where
the damage is. Receivers for aircraft radio (dump1090, S. Sanfilippo) mend messages like this with a table; the method is Meggitt's decoder of 1961. Here the CRC unit checks the message while it
comes in, and if it is wrong the byte-engine walks back from the end until the difference fits the place it is at, turns the bit (or two neighbours) back, and leaves a status word:
undamaged, mended at bit n, or beyond repair. Works for any format whose polynomial, up to 16 bits, is given. No chip change (`verify/mend/`, patch 31).

**Made-up formats** (`mend/race.py mendB 200`: random length, polynomial, start value, line code, speed 0.5 to 3.2 us a bit; 60 messages each with 1.2 pulses on average; programs frozen before this seed):

| Checksum | messages | right before | right now | wrong before | wrong now |
|---|---|---|---|---|---|
| 14 to 16 bits | 7,440 | 4,753 (64 %) | 6,544 (88 %) | 2 | 16 (0.2 %) |
| 8 to 12 bits | 4,560 | 2,993 (66 %) | 3,842 (84 %) | 2 | 303 (6.6 %) |

So it is for 14 bits and more. With a short checksum too many wrong guesses fit; there it should stay off.

**USB low speed**, 40 packets, damaged at three sets of places, read correctly of 120:

| One pulse per packet | as before | receiver without clock recovery, and a patient end-of-packet program | the same, mended | mended wrongly |
|---|---|---|---|---|
| both wires, 0.3 bit | 48 | 76 | 113 | 0 |
| both wires, half a bit | 67 | 60 | 110 | 0 |
| both wires, a whole bit | 1 | 0 | 104 | 0 |
| both wires, 0.3 bit, twice | 24 | 58 | 99 | 0 |
| one wire, half a bit | 48 | 91 | 114 | 0 |
| one wire, 1.5 bits | 14 | 40 | 58 | **16** |

The clock recovery is a weakness here: it follows the edges of the pulse, a bit is lost or doubled, and no flip explains that (with it only 80, 85 and 98 are read after mending in the first three rows).
Without it the sender's clock must be within about half a percent for a packet of this length, which is tighter than the 1.5 % that USB allows.

**A trap: twins.** The 16 wrong ones are no accident. For the polynomial of USB (0x8005) a pulse over two bits changes the checksum exactly as a pulse over one bit 15 places away does, in 81 % of all
places of an 8-byte packet. `twins()` finds this for any format. With pulses of up to three bits there is none for CAN (CRC-15), Modbus, HDLC and AIS (0x1021), Bluetooth LE, Mode S and Ethernet;
1-Wire and SMBus (8 bits) have some. So USB should not be mended unless the pulses are known to be short, and USB repeats a bad packet anyway.

**Time.** 8 us for an undamaged message (one step of our measurement), then about 0.6 us per bit walked back: at most 58 us for 80 bits and 140 us for 200 when one bit was flipped, 103 and 237 us when two were (corrected 19:15 UTC). Too slow to acknowledge a mended message in time, so this is for
listening, and for senders that do not repeat: sensors, remote controls, loggers. While the walk runs, the queue holds the next 64 bits.

**Tests** (9, also on merged v0.1): a pulse in every place of two formats, with the place reported; three far apart pulses are refused; undamaged messages are untouched.
Control: a mender with another polynomial mends none of 30.

Limits: one damaged place per message, one or two bits long; the mended message has spent part of the checksum's protection, so the status word tells the host which ones were mended.
Stuffing can break a repair (seen in USB, not separated out). CAN was only checked on paper for twins. RTL simulation.

Not new as a method, and not a first in this contest: Loom (thomasgilbert481) mends bursts in RDS radio data and one bit per codeword in a space-command format, whose codes were made for it (corrected 18:40 UTC; the first keyword search missed this). No saved README was found that does it with ordinary checksums that were only meant to detect.

## A real Linux takes the chip for a mouse (Dec 27 2026): keep, test and firmware only

**Test** (`verify/linux/`, patch 32). An unchanged Ubuntu kernel (6.8) boots in QEMU. Its USB-over-a-network driver sends every transfer to a small bridge, whose host controller plays it packet by
packet on the wires of the simulated chip and sends back what the chip answered. No part of the kernel knows that the mouse is a simulation.

**Result.** The kernel says `USB HID v1.11 Mouse`, and a program inside it reads the movements: 200 random reports with three buttons, both directions and the wheel arrive once each and in order,
also when the computer's clock is 1.5 % off with 50 ns of jitter, and also on merged v0.1.

**Was the mouse of this morning really broken?** Yes. The program from before patch 30 is refused by the same kernel: it gives up after 20 requests with `can't read configurations, error -32`. The reason is the
9-byte request for the configuration. The 64-byte request alone, which we had blamed too, would not have been fatal: Linux falls back to 8 bytes after ten refusals.

**What Linux still grumbled about**, now repaired in `test/test_usb_ls.py`: the descriptors promised a maker's and a product name that the chip did not have, and the power to wake up the computer.
The mouse also carried the maker number of a real company; it now uses 1209:0001, which is set aside for tests.

Control: without the 9-byte answer the test fails, as it should.

Limits: the kernel's network driver keeps the bus reset and SET_ADDRESS to itself, so our bridge does those two in Linux's order. Simulated time runs only while there is traffic. RTL simulation.
Linux only; Windows has not been tried.

Not a first: by their READMEs shaikhmubin02 (a keyboard with its lamp) and Het-Bhavsar (tessera, a mouse) did the same before us. It is a good picture for a demo all the same.

## The checksum unit looks for the flipped bit itself (Dec 27 2026): works, optional, small, no layout

**The change** (`src/braavos_crc.v`, patch 33, on top of mending by program). The second checksum unit gets one more mode (CFG bit 11, off after reset). Software writes what the damage did to the checksum and what a flip of
the last bit does; the unit then steps with zeros, one place per clock, until both agree, and the count that is left is the place of the flipped bit. A program needs 37 clocks for the same step. Works for any
checksum of up to 32 bits, in either bit order by the same mathematics (only most-significant-first was tried), and the first unit stays free for the next message.

**Time** from the middle of the last bit to the finished message, worst of the places tried (first bit, first two, last), 0.8 us a bit:

| message with checksum | by program | with the search |
|---|---|---|
| 24 bits | 34.5 us | 7.0 us |
| 80 bits | 103 us | 7.9 us |
| 200 bits | 237 us | 12.7 us |
| 240 bits, 32-bit checksum | not possible | 14.5 us |

An undamaged message takes 3.4 us either way. Of the 7.9 us only 1.4 are the search itself (one place of 60 MHz each), the rest is the byte-engine storing words. So a mended message can be acknowledged when the protocol
allows about 10 bits at 1.25 Mbit/s. Not for CAN (1 bit) or USB (6.5 bits at 1.5 Mbit/s, and its checksum has twins).

**Fresh made-up formats** (`mend/race.py mendC 120 search`, 7,200 messages with one or more random pulses, on the changed chip):

| checksum | messages | right without | right with | wrong with |
|---|---|---|---|---|
| 14 or 15 bits | 1,980 | 1,356 | 1,769 | 23 |
| 16 or 21 bits | 2,040 | 1,352 | 1,836 | 1 |
| 24 bits | 1,620 | 1,021 | 1,440 | 0 |
| 32 bits | 1,560 | 1,070 | 1,440 | 0 |

Together 67 % to 90 % right, 0.3 % wrong. "Wrong" means accepted with the wrong content; without mending there were none.

**Nothing else changes.** Proved: a unit with the search switched off equals the old one from any state on every clock; the first unit, built without it, too; the search equals its model (64 proofs pass in all).
Random programs on the whole chip agree with the model clock by clock, now with searches among them. 120 new made-up protocols (seeds mendE, fastMendE) give the same results as merged v0.1, 60 of 60 and 48 of 60.
75 of 75 chip tests, 80 tests with other people's cores and difficult partners. Control: a count that goes down by two fails the proof.

**Cost.** +0.8 % of the chip's cells (443,721 to 447,162 um2, synthesis); 1.5 % if both units had it. Estimated longest path unchanged. No layout.

A mistake found on the way: with the search the program first flipped the wrong bits, though it named the right place; the every-place test showed it at once. And a write of a new start value now ends an old search.

**Not new.** US 7,634,713 (error location in a chip's configuration memory) describes the same circuit: shift zeros, count down, stop at the match. The method is Meggitt's, 1961. What we can say is only that the format is free: any
checksum to 32 bits, any length to 16,383 bits, set by registers. No saved README was found that does this in hardware (keyword search).

Advice: no reason to reopen a finished chip. If it is reopened anyway and the listening story is wanted, it is cheap.

## An ordinary debugger looks into the chip (Dec 27 2026): keep, firmware and tests only

**Idea.** The program with which people debug real chips, OpenOCD, meets our simulated chip: first as it is, then with a new program that makes the chip a debug target *for itself*.

**Our old targets.** OpenOCD (unchanged, xPack build of October 2025) moves the pins through its own remote_bitbang driver. It accepts the SWD and the JTAG target of `test/` as they are: IDs, power-up, AP list, scans.

**New: a debug port onto the chip** (`verify/openocd/port.py`, patch 34, 431 of the 512 SRAM words, three bit-engines). Over two wires a debugger reads and writes everything the SPI host can: memory, all registers, bit programs,
32 or 16 bits at a time (byte address = 2 x the chip's word address, so the chip ID is at 0x10102). Engine 3 stays free for the program to be debugged. In the test OpenOCD loads a serial transmitter into engine 3, starts it, sends
"BRAAVOS" through its queue and reads that it runs. Any $5 SWD adapter would do instead of our host board, as long as the host has loaded the port once.

| question | answer |
|---|---|
| fastest clock tried that works | 800 kHz (900 fails: the answer must start one clock after the request) |
| transfers of all 16 kinds cut short after 1 to 46 clocks, then a line reset of 100 ones | 736 of 736 recover and still work |
| the same with only 50 ones | 392 of 736, exactly where the model of the standard does; the target's own bits shorten the run |
| one wrong bit anywhere in a write and a read-back by OpenOCD | 1,174 clocks: 920 reported by the debugger, 254 right all the same, 0 silently wrong |
| on merged v0.1 | the same 10 tests pass |

**Found on the way.** The first version checked for "damaged data" before each answer; that made the answers after a damaged write too late at 600 kHz. The cut-short test showed it. Now a second table of requests does it at no cost, and the port
became faster as well (600 to 800 kHz). The old target in `test/test_swd.py` ignores a damaged write without raising WDATAERR, which the standard wants; a debugger would not notice the loss. Control: with the flag taken out of the new port,
9 of 235 tried clocks are silently wrong (the write is lost, or another address is read) and OpenOCD says nothing.

Limits: 8-bit accesses are refused ("Size 1 not supported"). Bit programs can only be read back while their engine stands still. Registers whose reading has an effect (queues) have it here too, and whoever overwrites the port's own memory
or engines 0 to 2 loses the port. No WAIT answers, no multi-drop. The maker number is left empty. Tested with one debugger, RTL simulation.

Not a first: by their READMEs AKLN0401 (Nuntius), NotCleo, Sameerakhatoon and shaikhmubin02 run OpenOCD against their chips, and parthDOOM played in its recorded requests. A memory access port is ordinary in every Arm chip. We found no
entry that lets a debugger look into the emulator itself (keyword search in 380 READMEs).

### Rules between two runs, no right answer needed (Dec 27 2026), 36-relations.patch

**Idea.** Nobody has to know what a random program does to know that it must do the same in another engine. Such rules between two runs ("metamorphic relations", Chen 1998) test a chip without a model and without a written
expectation. That is worth something here because our golden model was written with the Verilog in view: a misunderstanding in both would pass every proof.

**Built.** `verify/relations/`, 16 rules on the plain Verilog through its pins, with random programs, settings and wires:
- the same signals in any engine, on any pins, on any lanes, at any address of the store, at any time, beside any neighbour;
- k times slower ticks stretch the signal k times, to the clock; last bit first with words written backwards changes nothing; every wire inverted gives the picture upside down;
- what one engine codes another decodes, whatever code, stuffing, word length, speed and shape of loop; a receiver that follows the edges reads a sender with another clock;
- a CRC is linear, the same in both units and from either end, 0 over a message with its own CRC, and the same in passing as byte by byte;
- byte-engine: registers renamed, program moved, pauses put in; twelve numbers worked out by two ways; every question and its opposite; settings written by the host or by the byte-engine.

**Results.**

| question | answer |
|---|---|
| merged v0.1, and the newest version (branch openocd) | all 16 hold |
| the first version of the chip (a477263) | the sender-and-receiver rule fails on two faults that were found and mended in December in another way: the length of a stuffed bit in a loop of two instructions, and the second wire of a pair with Manchester code. (The own-clock rule fails too, but only because that version lacks the setting it uses) |
| 55 random small breaks in merged v0.1; the proofs say that 2 of the 7 nobody noticed change nothing, so 53 count | |
| - noticed by the rules alone | 35 (66 %) |
| - by the random comparison with the golden model | 42 (79 %) |
| - by either | 47 (89 %); 5 only by the rules, among them a byte-engine that adds when it should subtract |
| - by the chip's first 8 tests | 31 (58 %) |

The other 5 that nothing noticed are all refused by the proofs. What the rules cannot see: a fault that treats both runs alike (an error flag that is never raised, a register that reads back wrong for everybody).

**Found on the way.**
- Stuffing after every single bit of either level (STUFF_N = 0 without ONES_ONLY) never gets to the data: the stuffed bit itself asks for the next one. Model and chip agree on it, and no protocol wants it, but the register table did not say so. Now it does. No chip change.
- Our simulation library started three threads for every simulated chip and never ended them, so long random runs died after some thousand chips. Fixed (`verify/fuzz/harness.cpp`).

**USB mouse: time to spare, measured again.** The rewritten program of patch 30 had not been measured. Same as before: every request may lose 1 clock, not 2, and one clock in 8 breaks nothing. New: the 28 difficult-computer tests, mouse
reports included, still pass when a clock is taken after every 5 and fail at 3 (`verify/steal/partners.py`). A real host takes one in 64 at most. The PS/2 keyboard may lose 231 clocks on every request.

**Not a first.** For processors: Riese, Herdt, Grosse, Drechsler, VLSI-SoC 2021 (95 rules on a RISC-V instruction simulator, all 390 planted faults noticed); for amplifier models Hassan, Grosse, Drechsler, ASP-DAC 2021. Among the contest entries
[RelWire](https://github.com/lblommesteyn/relwire) has six such runs (cores, wires and roles renamed, on its I2C set-up, also on the netlist). We found no other in 380 READMEs (keyword search). Ours differs by random programs and by counting what the rules notice.

Limits: RTL simulation; 55 breaks are a small sample (one more or less is 2 %); the rules were written before the breaks were drawn and not changed afterwards.

### Is this very chip good? (Dec 27 2026), 37-silicon-check.patch

**Idea.** All our proofs are about the design. A chip that comes back from the factory can still have a broken gate, and at 60 MHz nobody sees its pins without a logic analyser. Two bit-engines that have nothing to do can watch
them: each looks at four pins, one per clock, and passes what it sees to a CRC unit, which makes one number of it. The byte-engine stops everything on a clock that it counts itself. So the number has to be the one that the simulation
gives, whenever the host asks. **The chip as submitted can do this; it is firmware only.**

**Built** (`verify/silicon/`): `selfcheck.py` has six kinds of checks: `registers` (write and read everything), `inputs` (every pin into every engine), `random` (two random bit programs and a random byte program, two engines watching),
`busy` (all queues, mailbox, timer, CRC units, calls), `listen` (receive queues filled to the last word, reflex slots that fit and that miss by a bit), `slow` (every bit of the dividers). `checks.py` writes them with the right answers to a
file that any SPI host can play. 96 checks take 4.4 million clocks, 73 ms, if the host is as fast as ours in simulation.

**Do they find broken chips?** `faults.py` turns the synthesised netlist of merged v0.1 (29,966 cells) into a program that runs 512 chips at once, each with one cell output stuck at 0 or 1. The whole chip among them agrees with the Verilog on
every clock of every check.

| checks, on 4,088 faults drawn at random from 53,846 | noticed |
|---|---|
| the chip's first 8 tests, every pin watched on every clock | 1,289 (32 %) |
| `registers` alone, over SPI | 1,711 (42 %) |
| all 96 checks, over SPI | **3,786 (92.6 %)** |
| the same with every pin watched on every clock | 3,792 |

The faults and the random checks in this table were drawn after the kinds of checks had been settled, but for `inputs`, which was added when a planted break in an input went unnoticed. On the faults used for tuning `registers` and 60 random
checks found 77 %; without the numbers of the pins 71 %. In the final mix those numbers add only 48 faults (1.2 %), because the other kinds bring most of it to where the host can read it.

**A good chip must always pass.** A host with a random clock and random pauses reads the same answers (test); a random content of all memories at power-up changes nothing (netlist, 6 runs). Control: if the host stops the engines instead of the
byte-engine, the numbers change from run to run. The checks also run on the half-clock chip and the newest version.

**A mistake on the way.** The first version read empty receive queues, which show whatever was in them before. A good chip would have been called broken. Now every check first washes the queues, and the host reads only as many words as wait.

**What is left (302 faults).** Mostly the upper bits of the dividers, some bits of the receive queues and the reflex slots. We don't know how many of them can never matter.

**Not a first in industry.** It is called software-based self-test; Grosso, Rinaudo, Casalino and Sonza Reorda (VLSI-SoC 2019) reach 75 % of the stuck-at faults of a serial port that way, and scan chains, which our chip has not, 97 %.
In the 380 saved READMEs of contest entries we found no word about stuck gates or tests after manufacture (keyword search).

Limits: only stuck cell outputs, no shorts, no slow gates, no inputs of single cells, no faults inside the SRAM macro or on the clock; netlist before layout; never played on a real board. The board has to hold the free pins still during a check.

**Also today: skip list, dropped without building.** The Propeller 2 can leave out instructions by a mask, so one program serves many variants. In more than 5,000 runs of made-up protocols none failed for lack of program space, so it solves no problem of ours.

### Noise on the wires (Dec 28 2026), 39-spike-filter.patch

**Idea.** The I2C rules (NXP UM10204) ask a fast-mode device to ignore pulses of up to 50 ns, and people who mend I2C boards blame such pulses often (i2c-bus.org, "Obscure problems"). A pin of our chip goes through two flip-flops and nothing
else, so a program sees every pulse of a clock or longer. How bad is it, and does it need a chip change?

**Tried** (`verify/spikes/`): one pulse of 1 to 3 clocks (17 to 50 ns), at every clock of an I2C message, on either line, seen by the chip only. The other end uses the shortest times of fast mode (400 kHz).

| 50 ns pulse on | clock line | data line |
|---|---|---|
| our I2C target (program of patch 20), as it is | 1,773 of 2,319 moments spoil the message (76 %) | 580 of 2,319 (25 %) |
| our I2C controller, as it is | 0 of 3,600 | 54 of 3,600 (1.5 %), wrong data without any notice |
| either, behind the filter below | **0** | **0** |

**Cure without a chip change.** One spare bit-engine copies the two lines to two free output pins, and passes a change on only if it is still there 3 clocks later. The engine that speaks I2C reads the copies inside the chip instead of the
lines; its program stays as it is. 32 of 32 instructions, two output pins, no host. Counted: 105,120 messages, each with one pulse (every moment, both lines, 1 to 3 clocks; for the target with the data changing at 0, 20, 60, 300, 900 and 1,200 ns
after the clock falls): none bad. Our own answer comes at most 333 ns after the clock falls instead of 133; fast mode allows 900. It also works on merged v0.1.

**Two mistakes on the way.** The filter must also keep the order of the two lines, or "clock falls, then data changes" becomes a START. The first version still failed when a pulse hit just after the clock
fell and the data changed at the same moment (3 of 332 moments tried); looking twice cured it. Many pulses in one message then showed that data which changes 100 ns before the clock rises could be overtaken by it (12 of 2,319 moments with one pulse); that is why the
filter looks at the data before it lets the clock rise.

**Controls.** Without the filter the same test fails as in the table. Pulses of 4 clocks (67 ns) get through the filter at 315 and 83 of 2,318 moments: it does what the rule asks and no more. A target that is not addressed stays silent.

**Not a first.** Other contest entries have spike filters in hardware for I2C (soundgod10-droid) or for all inputs (markstanners1-arch, shadow30812, pratyush-n, Sandeep271958), and letterpress tests spikes on 10BASE-T, USB and CAN. A filter
that is a program in one of the protocol engines we did not see (keyword search of 380 READMEs).

Limits: RTL simulation, clean edges, pulses made of whole clocks; with a pulse every 130 to 270 ns some messages still fail when the data changes in the last 100 ns before the clock (1 of 40 at 100 ns, 4 of 40 at 50 ns). Fast mode only, not 1 MHz. SPI, UART,
PS/2 and SWD programs not tried. A pulse shorter than a clock is seen as one clock or not at all.

**Advice.** For the write-up: "a spare engine is the spike filter". If the chip is reopened, a small filter per pin in hardware would give the engine and the two pins back; other entries have one.
### Protocols that strangers worked out (Dec 28 2026) kept, firmware and tests only: 41-forum-protocols.patch (after 37)

The contest asks for protocols the chip was not designed for. sigrok's list (`heldout/`) has names and standards; these ten have neither a data sheet nor a name. People took devices apart and
wrote in forums and READMEs what they saw: a Sparta e-bike, Bosch and Siemens washing machines, LG and two Midea air conditioners, a Canon printer's buttons, a Greenworks tool battery, a car's seat fan,
a treadmill, and one that is not named. `verify/forum/README.md` has the table, `recordings.py` the messages as posted and where they come from.

- **The recordings are checked first.** 66 recorded messages of five devices have a checksum, and one formula per device fits all of them. That settled four things the texts leave open or get wrong:
  the e-bike's CRC is not named in its README (found by trying all: exactly one of 8 bits fits 31 of 31 messages), a second site describes the washing machine's CRC wrongly, two sums were not fully defined.
- **All ten work, firmware only.** 2,343 of 2,343 checks in 55 fresh runs with a device clock up to 1.5 % off and edges up to 3 % of a bit off (seeds 2 to 6; 1 was for practice). On merged v0.1 and on the half-clock chip one run of each (seed 2): 484 of 484 on both.
- **The chip answers as the devices did.** As the e-bike's display and as its motor it gives all 13 recorded answers byte for byte. The data in them (serial number, buttons, motor values) is laid ready by the host;
  header, command, length and checksum are the chip's own. As a washing machine's board it gives the 14 recorded acknowledgements, and repeats up to three times what nobody acknowledges.
- **Control:** one or two wrong bits in every message: 0 of 656 checks pass.
- **Size:** 11 to 22 instructions in one or two engines, 81 to 179 words for the byte-engine.
- **A fault in my first program, not in the chip:** it answered in the middle of the asker's stop bit, because the usual serial receiver hands over a byte after its last data bit. Any firmware that answers on the same wire has to wait one bit.
- **Limits:** RTL simulation, ideal wires. No levels (some are 12 or 24 V). Nobody here owns such a device, so none has accepted the chip. LG's 104 bits a second are played 20 times too fast.
  Fan and treadmill have no complete recorded message, so theirs are made up. The texts were read through a summary tool; for the 66 messages the checksums show that nothing was misread.
- **Known elsewhere:** Conboy's Vernier and Chameleon run held-out lists of named protocols. Learning a device from its recordings is an old research subject (Conware, ASIACCS 2021, seen by title). Searching for an unknown CRC is what CRC RevEng does.
  No saved contest README uses recordings from forums (keyword search of 380).
- **For the write-up:** "a stranger's e-bike": a protocol that has no standard, taken from a README, answered byte for byte.
- Also seen, not tried: Fujitsu's wire (posters disagree about the parity), HDQ, Makita, Hayward pool heater, BMS of a scooter; OpenCores I2C issue 41 (false arbitration loss while the target stretches).
### What have all our tests in common? (Dec 27 2026, 11:30 PM Phoenix) kept, tests only: 43-unseen-pairs.patch (after 37)

**The question.** We have a hundred tests, millions of random clocks and proofs. Which *combinations* did none of them ever see? Faults like to sit where two rare things meet: a stuffed bit is held back in the very clock in which the host fills the queue.

**How** (`verify/unseen/`). 94 yes-or-no questions describe what a bit-engine is doing ("the receive queue is full", "a stuffed bit is due", "the clock recovery moves the tick"). Two of them, or one and the opposite of another, make a pair: 17,672.
A copy of the chip that answers all 94 on every clock was put through our tests. Then a solver worked on the rest, from the Verilog alone: it either finds the shortest way from the reset to a pair (settings, program, wires, bus) or proves that no way exists.

| | pairs that can happen, never seen |
|---|---|
| the chip's first 8 tests | 7,697 (44 %) |
| all 75 tests of the chip together | 2,675 (15 %) |
| 1,500 random engine programs | 1,123 (6 %) |
| both together | **545** |
| 202 runs written by the solver | **0** |

- **Nothing is left open.** 17,301 pairs happen within 37 clocks of the start; the other 371 are proved impossible, whatever the program and however long it runs. The 371 are all of the plain kind ("jumps and pushes in one clock"): no surprise in the chip.
- **No fault found.** The solver's runs were played on the Verilog and the golden model side by side. The two agree in all of them (3,565 tried), and every pair really shows up in the Verilog.
- **What had been missed** is mostly a stuffed Manchester bit held back while something else happens, a receive counter at its end, and full queues.
- **202 short runs are kept**, 18,871 clocks, under 2 seconds: every possible pair at least three times. 69 would do for once each, but a visit can hide a fault, because the damaged bit is overwritten before it shows.

**Do they find faults that random tests miss?** The random test runs 58,600 clocks, three times as many.

| planted faults | 202 runs | random test as it was | random test, mended |
|---|---|---|---|
| 300 small breaks anywhere in the bit-engine (seed 43), of which 294 change anything | **261** | 200 | 224 |
| 300 that act only while one pair of situations holds (seed 44) | **290** | | 242 |
| 200 of that kind, in pairs that no test had seen (seed 44) | **158** | | 22 |

The older proofs were asked only about the 39 that neither test caught: six change nothing, the other 33 they notice. So the proofs stay the strongest check of the engine; the runs are the quick one, and look only at its ports.
Of the 33 that the runs miss, 20 are in the reset values, mostly of registers that a start sets again anyway.
Fairness: the runs were changed three times after looking at faults (every pair three times, all registers read at the end, something random before the reset). The faults with seed 44 were drawn after the first two changes, which are the ones that matter for them.

**What we mended on the way.** The random engine test read only 7 of the engine's 32 register addresses and wrote only 5 while it ran. It now uses all of them; that is the third column. The mutation kit could crash when two workers saved at the same moment; it has a lock now.

**Not new, and what is.** University of Florida (Koo and Mishra, GLSVLSI 2006) let a model checker write tests for processor units that act at the same time; University of Illinois' GoldMine guesses rules from runs and proves them; Rapita and Oxford (2015) close gaps in
software tests with a bounded model checker; Google (ARGUS, arXiv 2611.26815, November 2026) lets a language model sort coverage holes into impossible and reachable, on OpenTitan. Testing all pairs of settings is NIST's subject. In 380 saved READMEs of contest entries, 50 speak of coverage; those we looked at mean lines,
instructions or a list of features; none of pairs, and none proves what is left impossible (keyword search). Ours is closed on both sides: every pair either happens in a test that you can run or is proved impossible.

**Limits.** The 94 questions are our choice; a fault that needs three things at once, or a long history, can still hide. Only the bit-engine, one at a time, at its own ports. "Agrees" means with our golden model, not with a protocol. Faults in the lowest bit of the receive register are missed most.
### Who is speaking? The chip knows the nodes of a CAN bus by their clocks (Dec 28 2026, 12:30 AM Phoenix) works, firmware only: 44-clockprint.patch (after 37)

**The question.** A CAN message does not say who sent it. Whoever gets onto a car's bus can pose as the brakes. Can the chip notice, without a key and without a change to the other nodes?

**How** (`verify/clockprint/`). Every node counts out its bits with its own crystal, and no two crystals are alike. The chip as it is times the falling edges in the middle of each frame, where one node alone drives the wire. What is left over beyond whole bits
is the difference between the two clocks. One frame shows far too little (one clock of ours in 100 bits is 80 millionths), so the byte-engine adds up 16,384 bits, about 71 frames, for each kind of frame. That sum is the sender's voice. If it changes, the byte-engine
puts an alarm into the mailbox and names the kind of frame whose voice fits best. Two engines listen, 194 words of byte-engine program, up to 14 kinds of frame; two engines stay free. No pin is driven: it only listens.

**Clocks as in real cars.** Cho and Shin (University of Michigan, 2016) measured the clocks of the nodes in three cars: 24 to 460 millionths from their own. I gave those clocks to simulated nodes and let every node pose as every other one, with right contents and checksum:

| | noticed | after | false alarms |
|---|---|---|---|
| Honda Accord 2013, Toyota Camry 2010, Dodge Ram 2010, all 66 pairs | **64** | half within 0.6 s, the slowest 10 s | 0 |
| 300 made-up buses of six very good crystals (20 millionths apart, one standard deviation) | 149 | typically 10 s | 0 |
| control: 80 buses, the impostor has the very same clock | 0 | | 0 |

(100 frames a second of each kind.) The two that slip through in the cars are the same pair in the Camry, 11 millionths apart.

| difference between the two clocks, made-up buses | noticed |
|---|---|
| under 15 millionths | 1 of 131 |
| 15 to 20 | 20 of 32 |
| 20 to 30 | 51 of 59 |
| over 30 | 77 of 78 |

- **It also says who.** In the cars the first alarm names the right node in 41 of 64 cases, the second in 62, the third in all 64: the first sum is still a mixture of old and new sender.
- **Honest buses stay quiet**, although all clocks wander, one frame in five collides with another at the start and edges shake by 5 ns. A node whose clock moves by 20 millionths in 10 seconds raised no alarm either (4 buses). That is the price of the blind spot: slow changes are taken for temperature.
- **How it was counted.** Most buses ran on a copy of the firmware in plain Python (`paper.py`). It agrees with the simulated chip in every sum, voice and alarm if the bus rests for 12 bits between frames; on a crowded bus the chip skips an edge now and then (up to 8 % of the bits at 3 bits of rest).
  Eight takeovers (six made-up buses, two cars) also ran on the simulated chip: the same six noticed and the same two missed as on paper, no false alarm; the alarm comes up to 1.5 s later, partly because the study reads the mailbox only every eighth round and frames follow closely there.
- The thresholds were set on other seeds before these runs. The naming was mended once after looking at 60 buses (it named the victim); the runs above use fresh ones. The tests pass on merged v0.1 and on the half-clock chip.

**Not new as a principle.** Michigan's CIDS (USENIX Security 2016, US 11,044,260) hears the clock in *when* periodic messages come; it can't name the sender of irregular ones, and Washington and others (arXiv 1710.02692) fooled it by sending at adjusted times.
Patel (Virginia Tech, 2019) uses the edges inside a frame, as we do, with a special timing circuit, about 95 % in simulation; Ohira and others (Nara, 2020) use edge delays and call the clock error too small to matter in one frame; US 10,970,381 mentions the oscillator's frequency in its text.
What we add is doing it with ordinary 16.7 ns clocks, by adding up many frames, in firmware on a protocol chip, for periodic and irregular messages alike. In 380 saved READMEs of contest entries we found nothing on impostors (keyword search).

**Limits.** Simulation only, with idealised clocks; no real car. An impostor with a close clock is not noticed, nor one who builds a transmitter with an adjustable clock. It takes about 71 frames, so a single false message gets through. Classic CAN at 500 kbit/s only.
Learning must happen while the bus is honest. The three cars' numbers come from message times, not from bit lengths; we assume both come from the same crystal. Michigan's and our numbers are for one temperature. An alarm is a hint, not a proof.

### How much have our tests not seen? (Dec 28 2026, 1:10 AM Phoenix) kept, tests only: 45-census.patch (after 43)

**The question.** Random tests run until nothing new shows up. How much is still out there? Ecologists have a sum for that: from the species they met only once or twice they estimate how many they never met (Good and Turing 1953, Chao 1984).
Böhme (National University of Singapore, 2018) brought it to software testing. Whether it tells the truth is hard to check, because for real programs nobody knows the truth. For our bit-engine we do: the solver of idea 43 decided every pair of situations, 17,301 possible, 371 impossible.

**How** (`verify/census/`). A species is a pair of situations. 22 campaigns of 10,000 independent random programs, one of them carried on to 300,000; at each milestone the estimate is compared with the truth and with what the next programs really brought.

| random programs | pairs seen | really missing | Chao's estimate of what is missing | jackknife | Chao's "95 % sure" range holds the truth |
|---|---|---|---|---|---|
| 100 | 16,133 | 1,168 | 506 | 945 | 0 of 22 |
| 300 | 16,747 | 554 | 275 | 504 | 3 of 22 |
| 1,000 | 17,081 | 220 | 103 | 179 | 4 of 22 |
| 3,000 | 17,195 | 106 | 32 | 64 | 0 of 22 |
| 10,000 | 17,249 | 52 | 17 | 33 | 5 of 22 |
| 300,000 (one campaign) | 17,286 | 15 | **0** | 2 | no |

- **The estimate is a lower bound and nothing more** (its author says so): it finds a half to a third of what is missing, and the longer one tests the less. The range is far too narrow, because the situations of one program come in droves and are not independent.
- **After 300,000 programs it says "nothing left".** Fifteen pairs are left, all of one kind: the engine is started or stopped from outside in the same clock in which the host reads or writes one of its registers. The recipe hardly ever does that; the solver needs a few clocks.
- **It is good at the near future.** What the next two or three times as many programs will bring is foretold within a factor of two (from 1,000 to 3,000: 96 foretold, 114 came). So it can say whether going on is worth it, not whether one is done.
- **A control:** where all species are equally common, estimate and range are right (tests).

**Planted faults.** The 300 of idea 43, with 2,000 random programs each. After 300 programs 256 are noticed, and Chao expects 9 more; after 2,000 it is 268, and he expects none. At least two more show at the pins, for the solver's runs notice them; another 24 are different by proof, mostly wrong reset values that a start puts right.

**Three at once.** Of 20,000 combinations of three situations, drawn at random, 1,198 hold a pair that is impossible. The solver found a way to every one of the other 18,802, within 45 clocks, and the Verilog and the golden model agree on all those ways: no fault.
In this sample, what can happen two by two can happen three by three. 10,000 random programs miss 284 of them, and the estimate says 112.

**Not new, and what is.** The method is Böhme's (arXiv 1803.02130). Liyanage, Gopinath and others (University of Sydney, arXiv 2507.17093, and a plan for a study at the NDSS fuzzing workshop 2026) want to test the estimators and propose artificial programs for it, because the truth must be known; both papers are plans without results.
We found no other test of them on a real design whose reachable set is proved, and nobody who uses them for chips (one search each). 380 saved READMEs of contest entries: none has it (keyword search).

**Limits.** One bit-engine, one recipe, our choice of 94 questions; other recipes may behave better or worse. Twelve estimators exist, three are in `count.py`.
### Who checks the judges? (Dec 28 2026), 46-judges.patch

**Idea.** For USB, CAN, Ethernet, JTAG, SWD and PS/2 our tests ask Python models in `test/protocols` whether the chip is right. If such a judge has a check that cannot fail, the chip can be wrong and every test is green. A good chip never shows that.
So plant small mistakes in the *judges*, one at a time, and see whether anything notices. The idea comes from the write-up of another contest entry, TEMPO (elementalcollision), which plants 101 faults in its models; none of its code is used.

**Built** (`verify/judges/`). `slips.py` makes every small wrong change of a Python file: another comparison, a number off by one, plus for minus, `and` for `or`, a condition that always or never holds, a statement left out.
`python -m judges` plants them all in the seven files and runs the judges' own tests (`test/test_models.py`, which include sigrok and published examples).

| judge | slips | not noticed before | slips now | not noticed now |
|---|---|---|---|---|
| CAN | 427 | 90 | 427 | 28 |
| Ethernet | 222 | 72 | 230 | 10 |
| JTAG | 175 | 48 | 175 | 1 |
| waveform helpers | 94 | 11 | 94 | 1 |
| PS/2 | 172 | 60 | 191 | 6 |
| SWD | 428 | 97 | 428 | 26 |
| USB | 484 | 129 | 484 | 34 |
| all | 2,002 | **507 (25 %)** | 2,029 | **106 (5 %)** |

Of the 1,495 noticed at first, 475 only made the program stop with an error of its own, and 47 made it run for ever. TEMPO does not count those as caught. Without them the judges' tests noticed 973 of 2,002, about half.

**What was wrong.**
- **Checks never seen to fail:** the length of the PS/2 clock and of its halves, a wrong start bit, a frame cut short; in CAN the delimiters, the end of frame, stuffing errors and resynchronising; in Ethernet the frame's size, the idle pulse and a missing edge;
  most of what the USB judge says about jitter, packet ends and packet types; in SWD parity and wrong requests. They all turned out to work.
- **Two checks that were missing:** the Ethernet judge did not count the preamble, so a chip that sends 6 octets of it instead of 7 would have passed. The PS/2 judge did not look at how long the last of the eleven clocks is low. Both are added.
- **Shared numbers:** sender and judge take the preamble, CAN's 7 bits of end of frame and the 96 bits between Ethernet frames from the same constant. If it is wrong, both are wrong and agree. The numbers are now written down a second time in a test, with the standard they come from.

**And the chip?** It passes the stricter judges: Ethernet 8 of 8 tests, PS/2 4 of 4. No chip fault. Would the chip's own tests have found the holes? From the 507 slips we drew 24 at random (not from the helpers) and ran the chip's tests of that protocol with each: 6 were noticed, 18 were not. That is no surprise: a good chip gives a deaf judge nothing to miss.

**The rule that stays** (`judges/test_judges.py`, 30 s): leave out any one of the judges' 33 complaints and a test must fail. A new complaint without a test breaks it.

**What is left (106).** Read one by one: nearly all change nothing that can be seen (`>` for `>=` where the two never meet, a start value that is overwritten, repeated levels already removed), or a time by a billionth. A few are about recordings that break off or how the USB judge goes on
after a broken packet; those are open.

**Not new, and what is.** Mutating the *design* to grade a test bench is an industry method (US 8,359,559 rates checkers by faults put into the design; Brownell, Analog Devices, DVCon, asks who watches the watchmen in the same way), and many contest entries do it. Mutating the models is rarer: TEMPO does it, and in 380 saved READMEs a keyword search found no other. No first is claimed.

Limits: one slip at a time; `sigrok.py`, the glue to the outside decoder, is left out; the tests were written with the list of unnoticed slips in view; a judge that misreads a standard in the same way as its test stays wrong.
### The translator that nobody wrote (Dec 28 2026) keep, firmware only: 47-bridge.patch (after 37)

**Idea.** Two devices are to be connected. One gives bytes, one takes them, each has its own habits (questions first, numbered messages, sessions, "busy", polling), and nobody has a description. A program asks each of them questions until it has its
state machine, works out by itself what a go-between has to say to whom and when, and the chip then sits between the two and does it. If no go-between can be safe, it says so, and which device is to blame.
From Rajagopal and Miller, *Synthesizing a Protocol Converter from Executable Protocol Traces* (IEEE Trans. Computers, 1991), which builds a converter from two machines that are given.

**Built** (`verify/bridge/`).
1. **Ask** (`ask.py`, with the learner of idea 7, AALpy). Given: the names of the messages and which of them carry a byte. Found out: what they mean and when they are allowed. 500 to 10,000 messages for the devices we made up, up to 320,000 for the drawn ones.
2. **Work it out** (`solve.py`). The chip sends one message to one side and gets an answer, or nothing whole. It cannot know whether its message or the answer was lost, so the program keeps the set of all situations that are possible. A plan is safe if in every
   one of them each byte is taken once and in order, no byte is reported as arrived before it has, and a way on is always left. The search is a game against the line and covers all plans: "none" is a proof, for the machines as learned.
3. **Rehearse** (`refine.py`). The plan is tried with both devices. An answer that was not foreseen goes back to step 1. So the machines have to be right only where the plan goes.
4. **Walk** (`walker.py`). The plan (4 to 22 states for the devices we made up) becomes a table in the chip's memory; a program of 89 words walks it. One engine is an SPI controller (any mode), two are a serial line; codes, speeds, bit order and polarity are drawn at random.
   An answer that the device never gave while it was asked stops the chip and tells the host; nothing wrong is handed on.

**What it finds out by itself.** A door that takes one byte per permission: the chip sends the byte, the answer is lost, it sends the byte again and hears NO. The plan reads this as "it has it already", because a door that had not taken the byte would still be open.
A store that holds one byte per session: the chip sends the byte again and reads NO as "full, so it is in".
Nobody told it either trick.

**Results** (RTL simulation; each run also passed `check.py`, a second program that uses the devices themselves, not what was learned, and walks through every loss at every moment).

| | clean line | every tenth message damaged |
|---|---|---|
| 8 talkers x 9 listeners that we made up, both ways round | 144 of 144 right on the chip | 28 of 72 pairs can be connected: 56 of 56 right on the chip. For 44 there is no safe plan |
| 20 x 20 devices drawn at random, other ones than those used while building | 400 of 400 right on the chip | 265 safe plans found: 239 right on the chip, 26 too big for its memory. 94 have none, 41 undecided (search cut off) |
| Control: the clean plan that says the same again when nothing whole comes | | fails for 27 of the 28 pairs |

- **Who is to blame.** A talker without numbers can't tell a lost YES from none, and a listener that takes everything can't tell a repeat from a new byte. If one of these is in the pair, nothing in the middle can help. That is the old reason for the alternating bit; here it is found by the search.
- **A mistake it caught.** While we built it, 2 of 30 drawn talkers were learned wrongly (the questions had missed a rare path) and the checker found it. Hence step 3; in the runs above it was needed for 20 and 14 pairs, and no finished plan was wrong.
- **Planted mistakes:** of 100 changed plans 87 could be tried. The checker called 19 right, and all 19 were right on the chip; it called 68 wrong, and 62 of them went wrong on the chip within the bytes that were sent, 6 did not show it in that time.
- **Cost:** 5.3 exchanges a byte on a clean line, 7.5 on the bad one (devices we made up); the largest plans do not fit into the 512 words that program and table share.

**Not new, and what is.** Converters from given machines: Rajagopal and Miller 1991, Okumura, Lam; as a game: Passerone, de Alfaro, Henzinger, Sangiovanni-Vincentelli (ICCAD 2002, on-chip handshakes). Learning first and then making the go-between was the plan of the
EU project CONNECT (around 2010) for web services and chat programs. We have not found one that works with a line that loses messages without telling which way, says which device makes it impossible, and runs on the wires in a small chip. No first is claimed;
in 380 saved READMEs of contest entries a keyword search found no generated bridge.

Limits: made-up devices in simulation, no real one; they speak only when spoken to (the chip is the controller on both sides), so no device that starts by itself; messages of a code and at most one byte with a check that finds every damage;
the names of the messages must be known; a device must be put back to its start for each question; "none" means none with a chip that asks and waits, and rests on the machines as learned.
### A whole bus of devices in one program (Dec 28 2026) keep, firmware only: 48-crowd.patch (after 37)

**Idea.** Whoever tests a board controller wants the bus around it: the clock chip, the sensors, the port expanders, all at once. Can one chip play them all?
The question is time. After the last bit of an I2C address the device has one low phase of the clock to say "that's me", 0.5 us at 1 MHz, and a program first has to find out who "me" is.
From PROVE (Krishnakumar, Fischer, Sabnani, AT&T, IEEE Trans. Communications 1994): it loads the state of the addressed channel while the rest of the packet is still coming in. The I2C address has seven bits and then one for reading or writing. So: start with the seventh bit,
load the device and its register while the eighth is on its way, and only let the answer go when it has come.

**Built** (`verify/crowd/`). One engine listens (START and STOP at any bit after the address), one answers, the byte-engine keeps the devices: 74 words of program for all of them. A device is **one word** (where its current register is, and its size) plus one word for each register (value, and which bits
the bus may write). Every device has its own pointer that moves on and wraps. Room for all 112 addresses that I2C allows and 256 registers. The clock line is never held. Two engines stay free, and the host can change registers while the bus runs.

**Results** (RTL simulation at 60 MHz; the controller uses the shortest times of the standard and every shape of the clock that it allows, data moves at any allowed moment).

| bus speed, 20 random buses each | loaded while the address arrives | the same program, started with the eighth bit |
|---|---|---|
| 400 to 600 kHz | 20 of 20 | 20 of 20 |
| 700 kHz to 1 MHz | 20 of 20 | **0 of 20** |
| 1.1 MHz | 200 of 200 | 0 of 20 |
| 1.2 MHz | 188 of 200 | 0 of 20 |
| 1.3 MHz | 0 of 20 | 0 of 20 |

- **Random buses:** 600 of 600 right, half at 400 kHz and half at 1 MHz, 100 transactions each.
  In them: 1 to 112 devices, writes, reads and both in turn, scans, bytes broken off by a STOP or START, other real devices on the same bus, the chip joining while others talk, and the host changing a register during every transaction. At the end all registers and pointers are compared.
- **Second opinion:** sigrok reads the same bytes at 1 MHz, and its decoder for the RTC-8564 clock chip takes one of 51 devices for that part and reads "31.12.26 23:59:30".
- **Faults that harder traffic found** in our first versions, all fixed and with a test of their own. A controller that gives up in the middle of a read and begins anew was talked over; the first cure missed the case where that happens in the last bit of a byte (4 of 600 buses showed it).
  A byte that breaks off in its last bit got an acknowledge too many.
- **And one that only real wires showed** (idea 51): a controller may send a STOP or START in the acknowledge's own clock. The first version then disturbed the next message; repaired, and part of the random buses since.
- **And one in our own judge:** the first controller held the clock low for 740 ns at 1 MHz, the standard allows 500. The first program needed 550 ns to acknowledge a written byte, too long for that. Now the engine that answers does it alone, 117 ns after the clock falls.
- **On a chip with fetch-ahead** (optional change 14, in the combined chip) it is right up to 1.4 MHz instead of 1.1 (100 of 100 buses each, run by another thread with its own seeds).
- **Every instruction left out once:** 129 of 137 noticed (128 since the repair of idea 51). Of the other 8, one loads a value that is there already, and the rest do what a neighbour also does.

**Not new, and what is.** Answering several addresses is common in microcontrollers: a second address register or a mask (STM32), a list in CircuitPython's I2CTarget; those that do it in software hold the clock meanwhile (CircuitPython says so; NXP's AN15087 plays three targets, one on each of three buses, and holds the clock too).
Loading early is PROVE's. We have not found one that plays every address of a bus at 1 MHz without holding the clock, but the search was short and no first is claimed. In 380 saved READMEs of contest entries a keyword search found none.

Limits: simulation, no real board; devices with registers of 8 bits and at most 32 of them; the whole bus shares 256 registers; no 10-bit addresses, no general call; a START inside the address is not noticed.

### Are our test partners too kind? (Dec 28 2026) keep, 49-kind-partners.patch (after 48)

**Idea.** The idea before this one (48) had a test controller that never used the shortest clock that I2C allows, and so it hid a fault. Are there more like it? A standard gives the *other end* of the wire limits too: how early, how late, how short, how skewed. A test that never goes there
says nothing about it. So for each limit: what does the standard allow the other end, how far did our tests ever go, and how far can the chip go?

**Built** (`verify/kind/`). 21 limits of the other end for Ethernet, USB, CAN, PS/2 and I2C. For each one a run on the chip in which one value goes from kind to unkind and everything else stays, 20 runs a value (`python kind/kind.py`, 5 min).

| the other end | allowed | worst in our tests | the chip |
|---|---|---|---|
| **Ethernet: edges early or late** | 13.5 ns | 3 ns | **right up to 8 ns**, 19 of 20 at 9, 6 of 20 at 13.5 |
| **USB: both wires low while they change places** | 210 ns | 0 | **wrong from 60 ns on; now right up to 300** |
| USB: both wires low at the end of a packet | 670 ns are enough | 1333 ns | right from 500 ns on |
| Ethernet: rest between two frames | 4.7 us | 350 us | right down to 2 us |
| Ethernet and USB: clock off by | 200 ppm, 1.5 % | the same | 2 % and 4 % |
| USB: rest between two packets | 2 bits | 3 bits | right with 1 bit |
| CAN: rest between two frames | 2 bits | 3 bits | right with 2 |
| PS/2: clock low and high for | 30 to 50 us | 31 us | 5 to 80 us |
| I2C sample: clock low, high for | 1300, 600 ns | 1333, 1000 ns | 300, 60 ns |

- **The USB fault, repaired.** A low-speed driver changes slowly, and USB 2.0 lets both wires be low for up to 210 ns meanwhile; a receiver must not take that for the end of the packet. Our program (`USB_EOP` in `test/test_usb_ls.py`) looked once. From 60 ns on the USB mouse was dead: no answer to the first
  request in 5 of 5 tries. Now it looks again after 250 ns. The mouse works with 210 ns, the answers still come within 6.5 bits, and `test/` has the new cases. The chip is not to blame and not changed. On a real board this would probably have looked like a chip that doesn't do USB.
- **The Ethernet limit stays.** With 60 MHz half a bit is three clocks. We simulated receivers that average the clock over many edges, in place of starting again at each one (Python; the same simulation of our present receiver fails where the chip does). They help with clocks that are off, but none was right in all of 60
  runs at 11 or 13.5 ns, not even with two samples a clock. So: Ethernet receive needs a line with edges within 8 ns (7 is what we tried with the clocks 200 ppm apart). `test_kind.py` holds this figure.
- **Control.** The old USB program put back is noticed at 100 ns and not at 0 or 30, as the old tests were.

**Not new, and what is.** That tests must go to the limits is common knowledge; interoperability labs do it to finished devices (our Ethernet figure is from the test suite of the University of New Hampshire), and commercial memory models count which timings a test bench has used (Synopsys). What we have not seen in other
entries, by keyword search only, is the table that puts the three figures side by side and measures the tests, not the chip.

Limits: our reading of the standards, one value at a time (Ethernet has one run with three together); SWD, JTAG and SPI are not in it, because they give the other end few limits of its own; UART has its own test with random senders.

### Feeling what hangs on the wire (Dec 28 2026) works, firmware only: 50-touch.patch (after 49)

**Idea.** Messages say what a device *claims* to be. The wire says more: how long after the clock's fall a chip pulls the data line for its acknowledge is a matter of its silicon, and how slowly the line comes back up grows with everything that hangs on it. A chip that times wires all day should be able to
notice, just by listening to a bus in use, that a device was swapped for another one, or that somebody has clipped something to the wires. It is the counterpart of clockprint (44): devices on I2C have no clock of their own to be known by, but they have these two marks.

**First, are the marks real?** Measured in recordings of real buses that the sigrok project collects. One clock chip (Epson RTC-8564) acknowledges after 388 to 401 ns in 16 recordings; other parts take from 83 ns (a USB thermometer) to 475 ns (DS3231). An EEPROM board was recorded with two instruments: with the second the
line rose 220 to 240 ns later, and the acknowledge came at the same time.

**Built** (`verify/touch/`), no chip change, neither wire is ever driven. One engine reads along, one counts from the clock's fall to the data line's move, and 86 words of byte-engine add up 32 counts for each address. A count is 33 ns, the mean of 32 much finer, because the bus has its own clock. The first mean is
learned, every later one compared; a new address gets its record by itself, up to 62, and the controller has one too.

| | result |
|---|---|
| Real recordings, same bus (17 of them, 5,569 means, counted in Python) | none is off by more than 39 ns; the alarm is at 42 |
| The EEPROM board, first instrument, then the second (played into the chip) | alarm: the wire. No alarm: the device |
| 300 made-up buses, nothing changes | no alarm |
| Another device at the same address, 60 to 100 ns slower | 600 of 600 noticed, always as this device; 50 ns: 187 of 200 (155 as this device), 30 ns: 0 |
| 60 to 100 ns faster | 600 of 600 noticed, 559 as this device. The other 41 answer at most 30 ns after the clock (15 of them even before it, which only our draw allows), too soon for the count, and are reported as a change of the wire. The fastest part in the recordings needs 83 ns |
| Something hung on a wire with a pull-up of 4.7k | 20 pF: 100 of 100, 10 pF: 57 |
| the same with 2.2k, with 1k | 30 pF: 100 of 100, and 196 of 200 fresh ones, 20 pF: 20; 50 pF: 82 of 100 |

The chip gives the same means as the plain Python count on 36 of 36 random buses, and the same news in the tests. With every instruction left out once (131), four short buses notice 110; most of the rest do what a neighbour also does, or guard against what these four buses don't do. One of them was wrong: the table took one device too many. It has its own test now.

**Not new, and what is.** Sandia patented watching the capacitance of a bus between chips, I2C among them, to find a probe (US 9,722,796, from 2012), with a sensing circuit on the bus. A paper of 2025 (Spinnler et al., ARES) recognises an I2C assembly by its voltage curve, with an ADC and in a circuit simulation. We have not
found one that does it with the ordinary digital inputs of a chip while the bus is in use, or that times the acknowledge to know the device; no first is claimed.

Limits: the two instruments differ in load *and* in where they see a high level, so that recording shows that the wire looks different, not why. The made-up buses are our own model (a resistor, a capacitor, one threshold). One more chip (about 10 pF) is too little for 2.2k. Two chips of the same type are
probably not told apart. An impostor with an adjustable delay beats it, and so does one who changes things slowly, because the known value follows by 1 ns with every mean (temperature needs that). Up to 400 kHz. It learns what it finds first, right or wrong.

### Real wires instead of our own models (Dec 28 2026) keep, tests and two repaired programs: 51-real-wires.patch (after 50)

**Idea.** Whatever our receive programs have listened to so far was drawn by us, or by cores that other people wrote for simulation. Real devices are missing. The sigrok project collects recordings of them: a thumb-sized thermometer, a boat's CAN bus, a debugger at work, a keyboard, a chip's first
moments after power-up, and some made on purpose to be nasty. So: put the recordings on the chip's pins, and compare what the programs read with what sigrok's own decoders read in the same recording.

**Built** (`verify/real/`). A player that puts a recording on the pins with its own times (long pauses shortened), a ring in the chip's memory that the host empties when the wires are quiet, and the programs of `test/` and `verify/touch/` unchanged; only SPI had no listener and got one. The newest sigrok
decoders (October 2024) read the same samples. Control: one pulse of one line is lost on the way to the chip.

| recorded lines | how many | items | the same as sigrok |
|---|---|---|---|
| serial, 1,200 to 125,000 baud, five formats | 291 | 15,649 bytes | 285 |
| I2C | 135 | 16,187 bytes and STARTs | 135, six of them only after the repair below |
| SPI, all modes, up to 7 MHz (8 faster ones left out) | 99 | 5,895 bytes | 99 |
| SWD, JTAG | 28, 17 | 1,101 transfers, 608 scans | all, except for sigrok's fault below |
| CAN | 8 | 375 frames | 6 |
| PS/2, low-speed USB | 2, 3 | 36 bytes, 317 packets | all, but for what was on the wires while the USB plug went in |

"The same" leaves out the last item where a recording stops in the middle of it, and what neither can read before a line is in step.

**What it found**
- **A fault in two of our programs.** Some real controllers end a read by acknowledging the last byte and sending the STOP *in that same clock*, or send a START in the clock in which nobody acknowledged (a USB thermometer; whoever talks to an ST M24C02 and a Siemens SLA24C02). The standard wants no acknowledge
  there, our test partners never did it, and our notes listed it as a limit without knowing that it happens. The listener of idea 50 then took the next address for data, in six recordings. The bus of devices of idea 48 was worse: it went on sending into the next message, which then failed (120 of 120 tries).
  Both are repaired and still fit, and the random controller of idea 48 now does this too: 200 of 200 buses right at 400 kHz and 1 MHz, 200 of 200 at 1.1 MHz, 91 of 100 at 1.2.
- **Spikes on a serial line.** Of 16 recordings with a spike the plain receiver reads 14 right, sigrok 12. With three looks at every bit (four more instructions, `real/spikes.py`) it is 16 of 16.
- **A fault in sigrok's JTAG decoder**, still there in its newest version: each pause in a scan adds a bit that was never sent (19 scans in these recordings). The PS/2 decoder that Debian ships loses keys when the computer doesn't stop the clock in between; the newest one is mended. And a note in the collection is
  wrong: the NFC recordings run at 115,200 baud, not 106,000.
- **CAN with two samples per bit** (a boat's bus recorded too slowly): the program finds 62 frames with a right checksum among 65; sigrok shows 71 frames, 38 of them the same as ours.
- The other two that differ are a serial line with broken stop bits, and one whose recording begins in the middle of a byte. Our receiver doesn't look at stop bits, so sigrok is back in step sooner.

**Control.** With one pulse of one line lost, 557 of the 583 readings no longer agree. The other 26 lost something that a list of bytes doesn't show, as far as we looked (25 of them): a spike, the pulse of a STOP, a moment without chip select between two whole bytes.

**Not new, and what is.** Turning recordings into test signals is old (SynaptiCAD sells it), and sigrok tests its decoders with this collection. We have not found another chip entry that listens to it; no first is claimed.

Limits: a recording knows only high and low at its sampling moments (0.1 to 100 MHz), no voltages. Only the first 4,000 changes of each recording are played, 300 to 1,000 on slow serial lines. The programs were told speed and format. They only listen: a recording can't answer, so sending is not tested here. The recordings are not in this repo.

### Two chips that never speak the same protocol twice (Dec 28 2026) works, firmware only: 52-never-twice.patch (after 51)

**Idea.** Everything this chip has spoken so far is written down somewhere, by a standard or by us an hour earlier. But a chip whose protocols are programs can also make one up, use it for a single message, and forget it. If both ends draw it from a shared key, somebody who clips on to the wires can still
see everything, but he can't join in: he would have to know the *next* format, and nobody has seen that yet.

**Built** (`verify/never/`), no chip change. Two chips, three wires, time cut into slots of 239 us that belong to them in turn. For every slot the byte-engine runs a small cipher (SPECK32/64, 1,300 clocks a block), draws a format from it, and writes the programs of two bit-engines. There are always two messages on
the wires at once, one on a single wire and one on a pair; one is real, the other noise, and the key says which. A silent chip sends too, so nobody sees when there is something to say. The formats: serial with a start bit, pulse width, data with clock, a pulse on one wire for a one and on the other for a zero;
any wires, any polarity, either order of the bits, eight speeds from 0.8 to 3.75 Mbit/s: 960 of them. A message holds a header, 16 bits of data (both encrypted) and a tag of 16 bits; what got lost is sent again. The slave follows the master's clock, and if it has heard nothing for 64 slots, it picks a slot in
the future and waits there. All of it is 512 of the 512 words, and 55 more in the stores of the two idle engines.

| | result |
|---|---|
| 150 links, random keys, crystals up to 200 ppm apart | every word arrived once and in order, both ways |
| the same 12,473 slots for a strict reader written from the description, not from the firmware | 24,946 of 24,946 messages, real and false, to the clock (the slave's to one clock, it has its own crystal); all 960 formats came up |
| wires disturbed for up to 20 us in every third slot | 100 of 100 links right |
| both wires open for 10 to 1,000 slots | 40 of 40 go on, nothing lost or doubled: 2 to 3 slots after a short cut, 23 to 30 (7 ms) when the slave had gone to wait |
| one bit of the slave's key turned round | 40 of 40: nothing arrives |

**Somebody in the middle who knows everything but the key** (2,000 tries each; "arrived": the chip has read exactly the bits he wanted):

| | arrived | believed | the same with one format for ever | and without a look at the tag |
|---|---|---|---|---|
| a message from up to 64 slots ago, played again | 17 | 0 | 2,000 arrive | 2,000 believed |
| three words in a format of his own | 7 | 0 | 2,000 arrive | 2,000 believed |
| the same words in two formats at once, the two that most listeners accept | 51 | 0 | | |
| one bit of the real message turned round on its way | 2,000 | 0 | | 2,000 believed |

So the format alone keeps out 97 to 99 % of what somebody sends in, without a single bit more on the wires. It is less than 960 formats suggest, because a receiver forgives: a clocked line may be slower than it thinks. It comes on top of the tag.

**A gap in the first version, found by a second look with new keys.** 1 of another 1,000 "informed" messages was believed: the slave had misread it, and the 16 bits it took for the tag happened to be right. That is what a tag of 16 bits allows, one in 65,536 of those that arrive in any shape. But the header's upper
13 bits, which are always 0, were not looked at. Now a message with one of them set is refused, for three instructions and nothing more on the wires: a lucky hit is 8,192 times rarer. The same message is refused now, and the table and the links above were run again with it.

**What it does not do.** It is no replacement for encryption and a tag, which is why it has both. Whoever records all three wires can work out format and bits of every message afterwards (500 of 500 slots), and what he gets then is encrypted. And whoever sits *in* the wires can learn the format from the first bits of a
message and turn later ones round: that arrives every time, and only the tag stops it.

**Were the tests strict enough?** Not at first. With every word of the program left out once (414), three kinds of mistake went unnoticed: a chip that didn't encrypt, a false message of nothing but zeros (which gives away the real one), and a slave that never followed the master's clock, because the runs were too short for
the crystals to drift apart. The reader now checks both contents, and there are long runs with crystals 200 ppm apart. Now 380 of 414 are noticed; the other 34 don't matter (the start value of a timer that nobody is waiting for yet, a check that the tag repeats) or only make a lost slave come back a little later.

**Not new, and what is.** Changing a protocol by a shared key is known for network packets ("protocol dialects": MPD, George Washington University 2021, bytes shuffled and packets split in software for FTP and MQTT), and Sandia patented changing the *addresses* on a serial bus (US 11,133,927). Another entry of this contest
changes between known protocols at random while a second board finds out which one it is, without a key; that is a different aim. We have not found one where the wire format itself, timing, wires and code, is drawn anew for every message between two chips; it is what programmable pins make cheap. No first is claimed.

Limits: simulation only. Slow, 33 kbit/s each way, because almost all the time goes into the cipher. SPECK32/64 and a tag of 16 bits are small, and the way they are put together (counter mode, then CBC-MAC with a second key) is textbook but reviewed by nobody. Slot numbers must never be used twice with the same key: they
last 71 hours, and after a restart the host has to give a later number. Whoever jams the wires wins. Two chips only.

### Does a program find its way back? (Dec 28 2026) kept, one more program repaired: 53-finds-its-way-back.patch (after 52)

**Idea.** Every test starts a chip from reset, plays it something and compares. A real one gets a kick now and then: a lost pulse, a plug that goes in halfway through a message, a flipped bit. What it reads in that moment is lost, but does it ever read right again? Dijkstra called a system *self-stabilizing* (1974)
if it gets back to its proper work from any state whatever, by itself. Nobody has to know which accidents are possible: if every inner state leads back, no accident can do lasting harm.

**Built** (`verify/home/`). A copy of the chip with a door, through which one bit-engine can be put into any state between two clocks: any instruction, any counters, any number of bits already collected. The other end goes on talking as if nothing had happened. After how many messages is everything right again, and stays right?
And from outside: a lost pulse, a spike, a plug that goes in halfway, a sender that stops halfway. 84,320 trials.

| messages until right again, at most | from any state (6,000 each; SPI and one of USB's two engines: all) | after an accident on the wires (4 kinds, 1,000 each) |
|---|---|---|
| SPI | 2 | 1 |
| CAN | 2 | 2 |
| USB | 3 | 3 |
| I2C listener | 16 | 2 |
| I2C device | 15 | 2 |
| serial | **never**, 5,812 of 6,000 | 2 |
| serial, one instruction more | 10 | 2 |
| PS/2 as it was | **never**, 5,753 of 6,000 | **25** |
| PS/2 repaired | 2 | 1 |

(A 16 means that a counter stands at 255 where 8 is the most it should be. Rare, but it runs out.)

**What it found.**

- **Our PS/2 program had a real fault.** It counts eleven falling edges and knows no time. After one lost clock pulse it reads every later byte shifted, until a shifted start bit happens to fit: in 318 of 1,000 cases that cost more than one byte, up to 25; when the plug went in halfway, in 641 of 1,000. Now a clock that rests for more
than 66 us ends the byte, and at most one is lost. It still takes the slowest clock that is allowed (50 us high, 50 us low; tried to 60), and the recordings of real keyboards read the same as before.
- **The serial program never puts its bit count right.** No accident on the wires can upset that count, only a flipped bit in the chip, so this is a remark and not a fault. `clr rx` in front of the first instruction cures it and costs nothing that we could measure (a sender 4.9 % too fast is read, 5.8 % is not, with and without).
- The rule for everybody who writes a program for this chip: `clr rx` where a message starts, and never wait for an edge without a time limit in the middle of one.

**Not new.** NASA (Malekpour, 2006 to 2008) and the FATAL clocks for chips prove this for clock synchronization, and Schmaltz proved a FlexRay receiver without assuming anything about its registers at the start (arXiv 1103.2246). They prove one fixed circuit. Here it is a test for any program somebody loads, and it is cheap.
It is sampling, not a proof: "never" means not within 60 messages, and only one engine is disturbed, not the byte-engine, the queues or the settings (for those see "flips" and "queues repair themselves").

### Any cable will do (Dec 28 2026) works, firmware only: 54-any-cable.patch (after 53)

**Idea.** Every protocol says which wire goes where, how fast it runs and what a good wire is. Between two chips whose protocols are programs nobody has to say that. Plug up to four wires in, in any order. One may be broken, one may lie on ground, two may touch, one may be long and slow. The chips find out by themselves,
run each wire as fast as that wire can take, and when somebody pulls one in the middle of a message, nothing is lost.

**Built** (`verify/cable/`), no chip change, 511 of 512 words. (Later, idea 92: this first version did not notice when one of the chips lost its power and came back. The repaired one in the same place does, with half as many messages under way and a fifth less speed than in the table below.) Every pin has a bit-engine of its own, and every wire is a small link by itself: one end asks, the other replies, so it does not matter which pin meets which, and one wire is enough for both directions. A frame is 64 bits: header, two words, CRC-16. A wire
starts at 0.23 Mbit/s and doubles its speed after eight good answers, up to 7.5; if it loses more than about one in nine it goes back. The byte-engine deals the host's messages out to the wires that answer, takes a message back from a wire that doesn't and gives it to another, and puts everything in order at the other end. A
dead wire is asked again about every 2 to 3 ms, and only if it is quiet and high, so a pin that touches a busy one stays silent.

| 300 random cables, two crystals up to 200 ppm apart, one good wire of the four at least | right (every word once, whole, in order, both ways) |
|---|---|
| any order, up to three wires bad (open, ground, supply, touching), each with its own speed, half of them with spikes | 100 of 100, 44,052 words; first words 1.7 to 3.4 ms after the start |
| the cable is changed six times while both talk, sometimes all wires are out | 100 of 100, 17,720 words |
| four good wires, one to three are cut for good in the middle | 100 of 100, 20,076 words |

| what gets through, each way (the chips make up the messages) | Mbit/s |
|---|---|
| four good wires, three, two, one | 0.75, 0.76, 0.67, 0.35 |
| four slow wires (time constant 1.4 us) | 0.23 |

Beyond two wires the byte-engine is the limit, not the wires. A cut makes a pause of 0.4 to 2.5 ms (8 tries).

**Controls**, the same program without one of its ideas: without giving a lost message to another wire 0 of 12 cut cables are right, without the check 3 of 12, without the rule that only one of two touching pins answers 9 of 12. Without "ask only a quiet wire" all 12 are still right, so that rule only spares the pins.

**What the tests found on the way.** One of the first 300 cables failed: three pins on one wire with spikes. The three asked in the same rhythm for ever, and a spike was taken for a start bit, which blocks a slow wire for 0.3 ms. Now each wire has its own rhythm and a start bit is looked at twice. Before that, both ends
could miss each other for 20 ms because they tried in step. And the cable model had been too kind: a pin won against the supply.

**Not new, and what is.** Links that try out their lanes, their order and their speed are how PCI Express starts, with circuits made for it, and it can drop to fewer lanes. JTAGulator and two entries of this contest find the pins of a debug port by trying. We have not found one between two chips on plain wires by program alone,
with every wire at its own speed and changes while it runs; the search was short, and no first is claimed.

Limits: simulation with a simple model of a wire (it creeps towards its level; no reflections, no crosstalk). A pin on the supply pulls against it for 3 to 7 % of the time, and outputs can meet for a moment while somebody plugs, so put a resistor of a few hundred ohms into each wire. The other end must run the same program.
A CRC of 16 bits lets one in 65,536 damaged frames through. The two chips need a common ground.

**Repaired on the same day** (55): a wire whose "slower" got lost went faster instead of slower, in the end to speed 0. No word was lost by it.

### Every path at once (Dec 28 2026) kept, verification, and a program fault repaired: 55-every-path.patch (after 54)

**Idea.** "Any cable" passed 300 random cables. But luck decides which message gets lost there, and when. So write the rules of the link down once more, as a small model in which anything may get lost and anybody may give up at any time, and let the computer walk every path. Then put the model beside the real chips:
whenever a byte-engine has seen to a wire, its memory is read, and the model must have a step that leads exactly there. The first step without a rule stops the run, with the clock, the pin and the rule.

**Built** (`verify/paths/`). `rules.py`: who has which message. The messages are counted without end and kept relative to the next one for the host, so a finite number of states covers an endless talk. `speeds.py`: how a wire finds its speed. `watch.v` and `follow.py`: a window into both chips and the comparison, at
the program's full size (four pins, eight messages under way, 32 numbers).

| every path of the message rules | states | |
|---|---|---|
| two pins at each end, two messages under way | 7,281 and 115,849 (one for each direction) | nothing lost, doubled, out of order or stuck |
| the same, three messages under way | 23,142 and 504,156 | the same |
| 7 numbers instead of 8 for two messages | | wrong after 11 steps: the program's 32 for 8 are exactly enough, because it takes the upper half for old ones |
| somebody gives up while something is still on the way | | wrong after 35 steps: an old message is taken for a new one. The time-outs must be longer than a question and its answer, and they are |
| a lost message is not given to another wire | | stuck |
| the number of the arrived message is not compared | | wrong only where two answering pins hear the same question. That is why no cable test notices when this comparison is left out |

**The fault.** The speed rules have 690 states, and one path ends at speed 0. If a wire loses too much, the asking end says "slower" and puts the ceiling above the present speed. If that very question gets lost, the ceiling stays there, and since the program only asked whether the two are equal, it says "faster" after
eight good answers, and again, until 1 becomes 0. Two other threads of ours came to the end of this path first: one by reading the program, the other with noisy cables (0 in 3 of 24 runs). The first repair refuses the 0; the model shows that the wrong turn would still be there: the wire gets faster exactly when it should get slower. One word changed
(`beq` to `bcc`) and no path is wrong any more. The chip was steered down the same path by losing just those frames: the published program goes from 2 to 1 to 0, the repaired one stays at 2. No word was lost by it, the wire only runs too fast and starts again from the slowest speed.

**The model beside the chips**, with the repaired program: 250 fresh runs (50 each: random cables, cables changed while they talk, wires cut for good, hosts that stop reading, heavy spikes) and 50 on the path to the fault. 300 of 300 right, 311,274 steps in 2.2 million visits to a wire, a rule for every one.
Of 43 kinds of steps in the model the chips met 40. The other three need an answering end that gives up while the next question is still on its way; its time-out, four times as long as the asker's, rules that out.

**Control: one instruction left out, all 407 in turn**, each on the same cable with three changes:

| | the model objects | it does not |
|---|---|---|
| the hosts get wrong words | 34 | 12, all at the mailbox, which is not in the model |
| the hosts wait for ever | 88 | 121 |
| the hosts notice nothing | 22 | 130 |

So 22 faults are seen that no host would have noticed in this run. The model says nothing when a chip simply stands still, so it replaces no test. The 130 were not looked at one by one.

**Not new.** Tasiran, Yu and Batson did this for the Alpha 21364 processor (DAC 2003): simulation followed by a model, holes in the coverage found, and simulation steered there. Microsoft (CCF, NSDI 2025) and OmniLink (arXiv 2601.11836) do it for software. We found nobody who does it for a program on a protocol chip; the search was short.

Limits: every path is walked only for two pins and two or three messages, not for four and eight; at full size there are the runs and 200,000 random steps each way. Such random steps find 20 numbers instead of 32 wrong, but not 31, which is why the small size with every path is worth more. One direction at a time, which is allowed because no rule of one looks at the other. The model was written by the author of the program, so a wrong idea can be in both.
The window reads the chip's memory, so this is for simulation, not for a chip on a table.




### LoRa without a radio (Dec 28 2026) works, firmware only: 56-lora-from-a-pin.patch (after 55)

**Idea.** LoRa is the radio that sends a few bytes over kilometres. It needs a radio chip, or so one thinks. A pin that switches on the edges of a 60 MHz clock repeats its spectrum every 60 MHz: if it swings at 3.9 MHz, there is a weak copy at 15 x 60 + 3.9 = 903.9 MHz, in the middle of the band where LoRa lives in
America. Move the 3.9 MHz up and down as LoRa does, 125 kHz in a millisecond, and the copy is a LoRa message. The chip has one digital output pin for that and nothing else.

**Built** (`verify/radio/`), no chip change. One bit-engine switches the pin, with two instructions; its divider counts in 1/256 of a clock. The byte-engine does the rest in 374 words: it makes the message (whitening, checksum, header, Hamming code, interleaving, Gray code) and then works the chirps out while they are sent, a new divider about every 3 us.
The host only gives it up to 54 bytes. Three bit-engines stay free; the byte-engine is busy while a message goes out.

**Judge**: gr-lora_sdr from EPFL, an open receiver that is used with real LoRa chips. It gets the pin's signal and nothing of ours. Beside it a perfect sender in Python with the same messages, the same strength, the same start and the same noise. Another thread of ours wrote a second receiver from the published format and read 160 of 160 messages of the first version with it.

| SF7, noise | chip | perfect sender |
|---|---|---|
| +20 dB | 655 of 656 | 656 |
| -4 dB | 596 of 656 | 590 |
| -5 dB | 521 of 656 | 513 |
| -6 dB | 348 of 656 | 359 |

| SF9, noise | chip | perfect sender |
|---|---|---|
| +20 dB | 512 of 512 | 512 |
| -9 dB | 507 of 512 | 505 |
| -10 dB | 476 of 512 | 478 |
| -11 dB | 414 of 512 | 374 |

Random messages at 903.9, 904.1, 907.9, 908.1, 914.9 and 433.92 MHz (for the last the 7th copy), crystals up to 8 kHz apart, eight noises for each message; so the numbers of one row hang together in groups of eight, and differences of some 5 % say nothing. SF8, SF10 and SF11: one message at each of four frequencies, all received. SF12: EPFL's receiver reads it neither from the chip nor from the perfect sender, so it is only calculated: 95 to 97 % of a perfect chirp's strength at 904.1 and 908.1 MHz, 77 % at 903.9, 68 % at 433.92.

**At the radio frequency itself.** The spectrum calculated straight from the times of the edges, without the thought of a copy, with 0.3 ns between the delays of rising and falling edges and 50 ps of jitter: received right at 903.9 and 914.9 MHz, 6 of 6 each at -3 dB, and 5 of 6 at 433.92.
**The choice of channel matters** (found by our thread for the combined chips, repeated here): the copy is stronger the further the pin's own frequency is from zero. Beside the pin's swing it is 55 dB down at 903.9 MHz, 45 dB down at 914.9 and 35 dB down at 433.92; with 0.5 ns between the edges 68, 58 and 37 dB. The mirrored copy at 896.1 MHz is not received, as it should be.

**What it took.** (1) The first version set the divider whenever it came round. At the end of a chirp the frequency jumps by 125 kHz, and 2 us late means a quarter of a turn too much: the receiver found every message and read letters wrong in all 16. Now every jump gets a moment of its own, worked out before and waited for.
(2) A divider that moves in a straight line bends the frequency by up to 690 Hz. SF7 does not mind, SF9 lost up to 2 dB (found by the second receiver's author). Now each fifteenth of the chirp has its own small correction, 15 words. (3) At 433.92 MHz a step of the rounding is 100 Hz, and rising and falling chirps came out 300 Hz apart:
3 % of the messages were lost at certain differences between the two clocks, now about 2 in 1,000 (2 of 1,000 at 903.9 MHz; the perfect sender lost none of 240 there, and a few in the combined chips' runs).
Control: with the jump noticed too late 45 of 96 arrive with hardly any noise.

**Not new, and what is.** CNLohr's LoLRa (2024) sends LoRa from microcontrollers this way, up to 2.6 km in its list. Most of its versions play recorded tables of samples, the one for the ESP32-S2, which holds the record, tunes that chip's analog PLL. NoLoRa (Heriot-Watt, EuCAP 2026) plays recorded samples from an nRF52, 110 m.
LoLRa's page says the wave should be possible with timers on the fly and that this is not done yet. Here it is done, with an ordinary digital divider and 512 words of memory in all. TinyWhisper (JKU Linz) is a chip made for another weak-signal radio, WSPR, with digital outputs too. None of the READMEs of 380 contest entries has this; some entries make
the bits for an outside radio chip. No first is claimed. Nobody's code was used or read.

**On the two combined chips** (other thread): 6 of 6 tests. With fetch ahead the divider can be set every microsecond, which adds 920.1 MHz; 914.9 stays the best channel, and at 925.1 too much is lost in noise. Pins that switch on half clocks do harm: the copies then lie 120 MHz apart.

Limits: simulation; no wire has radiated anything. The strength on a table depends on how steep the pin's edges are, which our files do not say. The chip's clock must be right to about 30 ppm. **The pin also sends at 3.9 MHz and at many other frequencies where that is not allowed: on a table only through a cable and an attenuator, or with a filter.**
It only sends; hearing LoRa needs a radio. A whole number of clocks must not lie within the sweep, so not every channel is possible.

### One stored bit turns over (Dec 28 2026) kept, verification, and two programs repaired: 57-one-bit.patch (after 56b)

**Idea.** A chip remembers in 13,205 places: its memory, the bit-engines' programs, and 2,965 bits of registers. Any of them can turn over by itself: a particle, a dip of the supply, a weak cell. What does a *running program* do then, not a block of the chip but the whole thing with its other side talking to it? Does it get well again, does it fall silent, or does it go on and tell lies?
And if somebody beside the chip quietly writes everything again that never changes, over and over, is that enough?

**Built** (`verify/bruise/`). `flip.py`: a copy of the Verilog with a needle that turns any single stored bit over between two clocks; the names come out of the Verilog itself, and a test compares them with the registers that the synthesis tool makes. `cable_run.py` and `crowd_run.py`: "any cable" (two chips, four wires, both hosts talking) and the bus with 12 I2C devices (a computer that talks to them at 1 MHz and
does after a mistake what a driver does). `nurse.py`: the computer beside the chip writes program, tables and settings again, a round in 6 to 8 ms, while everything goes on. After each round it asks a few questions: is every speed one that the program knows, does the byte-engine move, is every device where it belongs? It stops nothing. The chip has all that is needed:
any setting and any program word can be written while it is in use, with no effect if it is the same.

| One bit, any place, any moment; well again (not noticed or healed) | old program | repaired | repaired, with nurse |
|---|---|---|---|
| any cable, 1,200 flips | 969 (217 silent, 14 wrong) | 986 (200 silent, 14 wrong) | 1,156 (44 silent, 0 wrong) |
| ... of these the 627 in registers | 587 | 607 | **627** |
| bus with 12 devices, 900 flips | 822 (56 silent, 22 wrong) | 824 (54 silent, 22 wrong) | **900** |

"Silent" means that nothing comes any more. The other side notices that, and one can begin anew. "Wrong" means that mistakes went on until the end of the run (at least 25 ms, 60 messages on the bus).

**What it showed.**
(1) *One stuck engine stopped all four wires.* "Any cable" promises that one good wire is enough. But while an engine was sending, nobody looked at the clock: if it never finished, because its settings or its counter had been hit, its message was never given to another wire, and eight messages later everything stood still. No cable test could show it, since no cable makes an engine stop. The time limit now also runs while sending: one word (512 of 512).
(2) A wrong wire number in r6 ran through the whole memory, because the loop asked "equal to the end?" and not "less than the end?". Costs nothing.
(3) *Three constants kept the whole bus alive.* CROWD loaded r5, r6 and r7 once, at the start. One bit of r6, and the 12 devices were gone for good. Now the idle loop begins with loading them: the same words in another place, no cost.
(4) The byte-engine can fall asleep for ever: `waitev` with a damaged mask waits for nothing. No program can help there, the nurse's question does; a byte-engine that keeps everything in the memory can simply be started again in the middle.
(5) An engine that was stopped while it held the data line blocks the whole I2C bus. The nurse looks for that too.
(6) Three of the first 1,200 bus trials with the nurse stayed wrong: which bits of a device's register the computer may change stands in the same word as the register's value, so it can't blindly be written again. A question was added, and the 900 in the table are new ones, drawn after it.

The 44 silent ones with the nurse are all in the memory of "any cable", where the state of the conversation itself is hit. The repairs alone help little, since most flips hit the program in the memory, and only somebody beside the chip can bring that back.

The rule for programs: what is loaded once is a hostage. Load constants where a message starts, put a time limit on everything that waits, also on one's own engines, and compare with "less", not with "equal".

The repaired programs pass all their old tests, and new random ones: 300 of 300 cables, 400 of 400 buses.

**Not new.** Blind scrubbing is what satellites do with their FPGAs (US 8,332,722; Sandia's self scrubber). Fault injection into every register is a field of its own, and a processor that gets well by itself from any state is Dolev and Haviv's (IEEE Trans. Computers, 2006; US 7,971,104). Idea 53 asked the same of single receive programs, 21 of the chip without any program. What we have not seen elsewhere is the question put to
protocol programs at work, with the other side as the judge; the search was short.

Limits: a sample, no proof; one flip at a time; one cable and one set of 12 devices. Flip-flops only, no short pulses in the logic. A value that a host has written and nobody writes again (a register of a device) can't be brought back by anybody but its owner. Simulation only.

### A device that brings its own driver (Dec 28 2026) works, firmware only: 58-own-driver.patch (after 57)

**Idea.** Every protocol emulator is loaded by somebody who knows what will be plugged in. Turn that round: the device knows best how it speaks, so let the device say it. The first message on the wire is a *lesson*, the program for one bit-engine and its settings. The chip takes it from the wire, runs it, and from then on the two speak a protocol that
nobody else has ever seen. The device needs no more for it than a constant of about 40 bytes and one pin.
It fits this chip well, since a whole protocol is some 10 to 20 words, and since a bit-engine can do no harm: it has its own store, its own queues, and no way to the memory.

**Built** (`verify/teach/`, 211 words of firmware). Engine 0 listens for lessons all the time: 1.67 Mbit/s, a 0 is a short pulse and a 1 a long one, a CRC-32 runs along in hardware. Engine 1 plays what was learned. A lesson has seven settings, two words that say which wire each lane sees and which it drives, 1 to 32 words of program and the checksum; 14 to 29
words, 0.15 to 0.3 ms, and 25 us to take it in. Then words go from the wire to the host and back, and another lesson may come at any time. *Safe by its form:* wires are looked up in a table with nothing else in it, so no number means a strange pin, and the wire of the lessons can't be driven at all.

**Test.** Random made-up protocols (`made_up.py`: eight families, random timing, size, polarity, the device talks, listens, or both; the chip's host knows nothing), three messages each, all must be right:

| New random protocols, 320 each | taught over the wire | same program loaded by a host that knows | not taught (it knows another one) |
|---|---|---|---|
| shortest pulse 40 to 4,000 ns | 319 | 319 | 0 |
| shortest pulse 20 to 150 ns | 238 | 238 | 0 |

The same protocols fail both ways: that is the chip's speed, not the teaching.

**Corrected, Dec 30 2026** (83b-two-wires.patch). In these runs a device always began at the same fraction of the chip's clock, which a real one does not. Now it begins at any moment. Two new seeds, 160 protocols each: 318 of 320 right with pulses from 40 ns, 253 of 320 with 20 to 150 ns; loaded by the host 317 and 252. The old bench gave 317 and 254 on the same protocols, so the numbers above stand. But it hid something about devices with a clock and two data wires, see the next line.
The second data wire was looked at two to three clocks after the clock's edge, too late for a device with pulses below about 55 ns. Now both wires are taken early, right after the edge that changes them. That is proved (`hear/`) for 288 of 288 random devices of 40 to 200 ns that change their data on the first edge of a clock pulse. A device that has its first bits out before the first edge can't be heard that way: from 58 ns on 163 of 163 are proved, below that 109 of 149 are refused.

**What can go wrong** (new random ones each time):

| | |
|---|---|
| 300 chips, each with four lessons of random words and a right checksum | nothing outside engine 1 and its wires changed, no strange pin driven, a good device works afterwards: 300 of 300 |
| control: the firmware does not look at the length of a lesson | noticed in 17 of 37 |
| 250 lessons with 1, 2, 3, 8 or 40 bits turned over | all refused, all understood when said again |
| 200 chips, five times each a device pulled in the middle of a lesson or just after it, then another one | 200 right |
| a device whose clock is off while it gives the lesson, 5 % shaky | right from 10 % fast to 15 % slow, so a cheap oscillator will do |

**What it showed on the way.** After its last bit the wire has to stay low for a moment: a device that rests high looked at once like the mark of the next lesson. A program that listens must count its bits and begin anew by itself, or the end of one message spoils the next (our old test looked at one message only). A message that is longer than the queue may only be started
when its last word is there too.

**Run again by another thread** with its own seeds and lessons made to do harm (floods of words, flags at every clock, checksum commands in a loop): 281 of 320 protocols right, the same ones taught and loaded; nothing outside engine 1 changed, and 108 of 108 good devices were understood while the bad program still ran. A host must not read the mailbox until it is empty: under a flood it never is.

**Not new:** drivers stored in the device (US 6,009,480, 6,754,725, 7,613,862; option ROMs of PCI cards), data sheets in a sensor (IEEE 1451), active networks (MIT 1996: packets that bring their program), code packets among the data for a protocol processor (US 7,328,270). In all we read, the bits on the wire themselves keep one fixed format. We found nobody who teaches the
*wire format*, but the search was short, so no first is claimed. No contest entry that we found has it.

Limits: simulation; the device is a program in Python, not a second chip. Whoever can touch the wire can teach: a checksum is no signature (idea 52 has one). A lesson can still drive its own three wires against somebody else, so resistors belong there. One engine per device; protocols that need the byte-engine (addresses, tables) don't fit into a lesson. A chip with fetch ahead would
do the fast ones better, as with a host.

### No message can break the program (Dec 28 2026) kept, verification, a real program fault found and repaired: 59-harmless.patch (after 58)

**Idea.** Fuzzing says: these million messages did no harm. The question for a chip that anybody can plug something into is another: is there *any* message, of any length, at any moment, with any spikes, that leads its program astray? For big software nobody can answer that. A program of this chip has 77 to 511 words, and the machine that runs it is already proved to be equal to the Verilog.
So here it can be answered, for the words in the memory themselves and not for some source text.

**How** (`verify/harmless/`). `walk.py` runs the program in our golden model of the byte-engine, with a symbol for everything that comes from outside: any read of a port gives any value, so all wires, all engines and all hosts are covered. A program never ends, so it is cut at the heads of its loops. At each head stands a statement; the walk starts there with *any* state for
which it is true, takes every path to the next head, and Z3 must show that the statement there holds again. On the way every store, port and jump is checked against what the program may touch. `words.py` finds every word that a listening bit-engine can ever hand over, by visiting every state it can be in, with any level on the wires at every clock.

| | bus of up to 112 I2C devices (48) | a device brings its own driver (58) |
|---|---|---|
| proved for | every signal on the two wires, every set of devices | every signal on the wires, everything the host may send |
| never | writes outside; reaches the registers of one device through another; changes a bit that may not be written | writes outside its variables, the lesson's place and the program of engine 1; gives a pin to anybody but engine 1; lets it see a strange wire |
| | jumps anywhere strange, stops, loops without looking at the wires | the same |
| size | 77 words, 35,775 states of the listener | 211 words, 585 paths |
| time | 2 s | 13 s |

**It could not prove CROWD, and rightly.** A device's address is told from other words by three ones in front of it, and the listener took these from the clock wire, which is high at that moment. If a spike makes the clock low for 17 to 50 ns some 100 ns after a START, one of them becomes a 0, and the address points into the program instead of the table of devices. The message that follows
is then written *over the program*. In simulation (`spike.py`): 116 addresses without a device, 65 acknowledged, in 46 cases the program was overwritten, and in 10 no device answered any more, for ever. I2C's own rules (UM10204) tell a device to ignore spikes up to 50 ns. The listener now takes the ones from an input that does not exist, turned round: no word and no clock more. Afterwards 0, 0 and 0 of
116, 400 of 400 new random buses, and the proof goes through. More than 1,000 random buses and 900 flipped bits (57) had not found it, since none of them put a spike there.

**Controls.** The program before the repair is refused, and the example that Z3 gives is just that word. The lesson program without its look at the length is refused with a header of 72 words. Of the 77 instructions of CROWD left out one at a time, 22 are refused; of the 206 of the lesson program 42. The others can make a message wrong, but do no harm beyond it. Every instruction of both programs is reached by the walk.

**For free: a time limit.** The longest path of the lesson program from one look at the wire to the next is 310 clocks, and a word takes 576 to arrive, so none is lost while no lesson is being taken in.

**Not new in parts:** symbolic execution of firmware (FIE, USENIX Security 2013; Inception 2018), proofs with loop statements (Floyd 1967), AWS's boot code checked with CBMC (2018), and a pipeline from a proof assistant to microcontrollers (arXiv 2606.02651), which proves the source and trusts the part that receives from the wire. We have not seen a contest entry that proves its *programs*. No first is claimed.

Limits: harmless is not correct; a wrong answer to a message is the business of the other tests. The statements at the loop heads were written by hand. A flipped bit in the program (57) is outside. The step from the model to the Verilog is the proof of `prove/`, the bit-engines' program store is not part of that. "Any cable" and "never twice" are not done yet.

### Chips that load and heal each other (Dec 28 2026) works, firmware only: 60-kin.patch (after 59)

**Idea.** Every chip of this kind is helpless without a computer beside it: the memories are empty after power-up, and a bit that turns over stays wrong. But the port through which the computer loads a chip is plain SPI, and speaking plain SPI is what the chip is for. So one BRAAVOS can load another one. If what it loads is *itself*, the next one can do the same again.

**What it does** (`verify/kin/`). A computer writes one block of SRAM into one chip. That chip looks for another one on four of its pins, finds it blank, writes the same block into it and starts it; the new chip looks for the next. Closed into a ring, no chip has a computer any more, and each writes the program of the one behind it again and again, about every 1.8 ms.
Being born and being healed is one and the same thing: a neighbour that shows no sign of life is stopped, written and started, and one that is alive is only written. Nothing says "copy": a blank chip put into the ring at any time becomes one of them. All the while every chip does some work of its own, here a device that hears messages in one made-up protocol and answers in another.

| | |
|---|---|
| wires between two chips | four, uio4 to uio7 to the host port; no change to the chip |
| the image | 384 to 416 words: about 240 of code, the rest the programs and settings of three engines, the answers, and one sum for every 32 words |
| a blank chip works after | about 2 ms if the one before it has just begun and its memory happens to be all zeros, 4 ms with the random bits of a real chip (corrected Dec 31, idea 102); 3 to 7 ms when put into a running ring; two of three at once 8 to 12 ms (67 of 67, the third made no mistake meanwhile) |
| engines | one is the hand that reaches for the neighbour, two do the work, one is free |

**The rule that makes it safe: nobody hands on what he has not checked.** A chip adds up 32 words before it writes them into the next chip, and if the sum is wrong it leaves them out; somebody has to heal it first. Without the rule a ring can be worse than no ring, because the mistake is copied as faithfully as the program. `walk.py` follows one word through every order of events, for 2 to 7 chips: with the rule, damage always ends as long as one chip still has the right word, and that last right copy can't be lost.
Without it damage can go round for ever from three chips on, and the last right copy can be lost. The simulated chips do just that (below).

**Any stored bit turned over**, each of 13,205 as likely as any other, at a random moment, while all chips of a ring of three work (`heal.py`, seeds d):

| | flips | nothing noticed | well again | never |
|---|---|---|---|---|
| ring | 400 | 220 | 180 | 0 (but see the correction, 60b: some bits can) |
| ring without the rule | 200 | 107 | 85 | 8 |
| one chip alone | 200 | 98 | 5 | 97 (31 with wrong answers, 66 with damage that waits) |

"Well again" means that all three answer right and all three programs are right again to the last bit. 81 wrong or missing answers in all 400 trials together, at most five messages until all was well.

**Made-up protocols.** A ring of three, the first loaded by a computer, the second by the first, the third by the second; each hears a random protocol and answers in another one, four messages for each chip, while they go on writing each other's programs. 160 pairs with pulses of 40 to 1,000 ns: 156 right on all three chips; 160 pairs of 40 to 150 ns: 146. The others are at the limit of our bit-engine programs or of the strict judge and fail on the first chip just as often: of 1,280 messages each the first chip
got 1,231 right, its copy 1,235, and the copy of the copy 1,230. With a clock of its own for each chip (0, 0.2 and 0.4 % slower, far more than crystals) 34 of 40 pairs, 158, 157 and 153 of 160 messages; copying was never disturbed, but the slowest chip's own speed uses up some of the judge's tolerance.

**It did not work at once.** Of the first 263 flips six never healed, and each showed a weakness: a chip in an endless loop that still counted its heartbeat, so its neighbour thought it well (the sign of life now comes from the round itself); a counter of missing words beyond its range; a listener one bit out of step for good; the hand left two bits out of step by one damaged message (it now starts afresh for each); and the worst, a damaged chip whose loop never ended and which
poured rubbish into its neighbour for ever (it now works out from the address itself where a copy ends, and never writes anywhere but from a place in the program to the same place). All five are tests now.

**Rules for programs, from this round:** a heartbeat must come from the work that matters to others, not from the loop that is easiest to count; a loop's end must follow from where it is, not from a counter beside it; who writes into others needs bounds more than anybody else.

**Not new in parts:** machines that copy themselves (von Neumann 1966; Embryonics, a hardware tissue whose cells copy their program, Mange and others), boot loaders that copy themselves into the next AVR, a device that restores the firmware of a peer (US 7,761,735, title only), FPGAs that repair their configuration memory by writing it again ("scrubbing"), self-stabilization (Dijkstra 1974). We have not seen a contest entry in which the chips need a computer only once. No first is claimed.

Limits: simulation only, and in one computer: no real wires, no power-up noise. One flip at a time; two chips swapped for blank ones at once are fine, but if the same 32 words are wrong in every chip nobody can help. Within the ring every chip has the same program, and a new version loaded into one chip is healed away again, so all have to be stopped first. A chip that is started anew forgets what its work had in memory. The sum finds any single flipped bit, but not every
combination. Four pins and one engine go into it. The ring heals from damage, not from an attacker: whoever reaches the wires can rewrite everything. The first chip still needs a computer once.

### Correction to "Chips that load and heal each other" (Dec 28 2026): the check could be switched off, 60b-two-checks.patch (after 60)

**What was wrong.** The rule "nobody hands on what he has not checked" stood in one place of the program, and the check is a part of the program too. If the bit that turns over switches off just that check (one bit makes of "if the sum is wrong, leave it out" a "never leave it out"), the damaged chip hands on its damage, and the next chip has no check either. The mistake lives on like a mutation, in a ring that seems well. Our random flips had missed it
(400 of 400 healed); another round of tests that turned over every bit of the checking code found four such bits. `walk.py` could not see it, because it takes the rule for granted.

**Looking for all of them.** `mutant.py` is a quick model of three chips that runs the very words of the program, with all engine-0 traffic, and turns over *every* bit of the image, each with the chips at different points of their rounds. It showed more than we knew:

* the check, or a loop's end, switched off (what the tests had found);
* a word that changes between the look and the sending: it goes out unchecked, and if the three chips are at just the right places it runs once round the ring ahead of every check, until all three have it and nobody may hand on the right one;
* a copying loop that copies nothing: 32 zeros had the sum 0, and that was a right sum;
* the sum of the last part was in that part itself, so if the highest bit of that sum turned over, both sides of the comparison changed by the same.

One the model did not show, and the Verilog did: a flipped bit in an address sets a flag of the engine that nothing ever clears; the program looked at that flag by mistake, took it for a word left over, and began anew for ever, long after its words were healed, with a sign of life all the time (5 of 6 moments in one ring). The program looks only at the queues now, and the model counts needless new beginnings as ill (74 of 100 with the fault, 0 without).

**The repair.** A part is copied first, and only the copy is sent. Two checks, in two places, that share nothing: one while copying, one just before each eight words go out, taken from where they are really sent from, and both must agree. The sum weighs every place differently and is not 0 for zeros. No part has its own sum in it. Nothing is written to a neighbour but parts of the program and the one switch that stops and starts it.

| every bit of the image, five moments each (quick model) | flips | never well again |
|---|---|---|
| before | 30,720 | 248 (one bit at 5 of 5 moments) |
| now | 35,840 | 22, all but two in the loop that does the sending |

What is left is a matter of the moment, not of the bit: when a word of the sending loop itself turns over in the middle of sending, rubbish reaches the neighbour before anybody can look, and sometimes that neighbour then spoils the third. About 1 flip in 1,600 in the program. **So "never" is not 0, as this file said before; it is rare.**

On the Verilog, with new seeds: any stored bit of the chip, 400 flips with the program before its last change of one word and 400 with the final one: 800 of 800 rings well again (at most ten messages until all was well). The bits that the model called worst: in the old program 10 of 18 trials never healed in one ring, and none of 69 in another ring whose chips stood differently to each other; with the new program every one of the 528 bits in the code that sends, once each: 2 not well within 14 messages, and one of these two gets well later. (Swaps and made-up protocols below: before the last change of one word.)

| | before | now |
|---|---|---|
| image | 384 to 416 words | 416 to 448 words, and 43 for the copy and the variables: at most 491 of 512 |
| a round | 1.8 ms | 2.6 ms |
| two of three chips swapped for blank ones | 8 to 12 ms | 13 to 20 ms (64 of 64, the third made no mistake meanwhile) |
| made-up protocols, 160 pairs of 40 to 1,000 ns | 156 right | 154 right (624, 626 and 620 of 640 messages: first chip, copy, copy of the copy) |
| 160 pairs of 40 to 150 ns | 146 right | 150 right (615, 614, 613 of 640) |
| a clock of its own for each chip, 40 pairs | 34 right | 35 right (152, 150, 147 of 160 messages) |

**Rules, from this round:** a check that protects the program has to protect itself, so there must be two that share nothing; check the copy that you send, not the original; no sum inside what it sums up; zeros must not be right. And for tests: random flips say how often something happens, only turning over every bit says whether it can.

Limits: the quick model leaves out the chips' own work and the shape of the wires, and tries five moments for each bit, not all. Several flips at once, or noise on the wires between the chips, are not covered: with ten spikes on those wires in a row 3 of 80 rings of the old program never healed. A second run by another session, with its own seeds: eight flips at once 0 of 90 never healed (7 before), 200 words overwritten 0 of 45, ten spikes 0 of 40, but 8 ms of spikes on all link wires 16 of 40, about as before. Of 2,816 bits of the program, each turned over once at a random moment, 3 never healed, about 1 in 900.
What happens in those three (270:0, 270:2, 272:10): the chip with the flip sends rubbish and wrecks the third one, and the first, whose program is right, stands still, so nobody is left to heal. A program can't get out of that by itself; it would take a watchdog in the chip that starts the byte-engine again.

### Does a listener hear every message? (Dec 28 2026) kept, tests: 61-hear.patch (after 60b)

**Idea.** The same question that a contest entry asks about sending (MarcosAsh/protocol-emulator starts no program whose deadlines it cannot prove; see also idea 18), but about *listening*. Whether a chip that emulates protocols hears a device depends on things that nobody can choose: where in a clock an edge falls, how far the device's own clock is off, how much its edges shake. Our made-up protocol tests draw these at random and send some messages. Here nothing is drawn.

**What it does** (`verify/hear/`). The device may send any bits, begin at any moment, also between two clocks, shift every single edge by up to 5 % of the shortest pulse, and be off by up to 1.5 % in speed (3 % where the length of a pulse is the bit), at nine speeds in that range. The check follows our listener's program clock by clock through *all* of this. All times are counted from now on, so a situation that comes back is recognised, and what holds for one message holds for any number of them.
The answer is either "proved", or a message that is heard wrongly, bit by bit and edge by edge. Seven kinds of protocol: asynchronous, start bit and data, Manchester, pulse width, pulse distance, data with a clock, and two data wires with a clock. Most answers take less than a second.

**The strict made-up protocol test had been too kind.** 350 listeners made by our own recipe for new random protocols with pulses of 40 to 150 ns:

| | listeners | proved | refused | of these, 20 random messages all right | another setting proved |
|---|---|---|---|---|---|
| asynchronous | 50 | 30 | 20 | 18 | 3 |
| start bit and data | 50 | 36 | 14 | 9 | 4 |
| Manchester | 50 | 41 | 9 | 8 | 4 |
| pulse width | 50 | 47 | 3 | 2 | 0 |
| pulse distance | 50 | 47 | 3 | 3 | 3 |
| clock and data | 50 | 50 | 0 | | |
| clock and two data wires | 50 | 31 | 19 | 14 | 0 |
| **all** | **350** | **282** | **68** | **54** | **14** |

So 54 of 68 weak listeners would have passed as good. Slower ones, 40 to 1,000 ns: 46 of 51 proved, 3 refused, 2 with too many situations to finish.

**How fast BRAAVOS can listen for certain** (shortest pulse, from this table): six clocks (100 ns) or more: 123 of 126, and the other three with another setting; five to six: 35 of 36; four to five: 46 of 51; three to four: 44 of 70; below three: 34 of 67. With a clock wire beside one data wire every one of 50 was proved, down to 40 ns. Two data wires need four clocks, since the second is looked at one clock later. (Repaired since for the devices that change their data on the first edge of a clock pulse: those are proved down to 40 ns, see the correction at `teach/`.)

**Is the answer right?** The search has its own fast copy of the bit-engine. On 315 ways through it, 233,000 clocks, the golden model was in the same state at every step. 20 refused messages were played into the Verilog chip: it heard the same wrong bit all 20 times. And 26 changed programs that the check calls harmless were right on the chip in all of 520 random messages. Every other change we made to a listener (no fresh start of the clock at the first edge, one tick too long, the wrong edge, 8 % too fast) is refused.
**A real weakness of ours, repaired.** In idea 60 a listener for a slow pulse-distance protocol had missed messages now and then, and we did not know when. The check gave the answer in seconds: if the device is up to 3 % fast, the next mark is over before the program is back to wait for it. On the chip, that listener heard 40 of 40 messages of such a device wrongly, and 0 of 40 after looking a little earlier (a tick of 11.0 instead of 12.1 clocks). Of 56 other slow listeners of this kind, 5 missed messages of a 3 % fast device, and none with the new setting. The recipe in `teach/` is not changed yet; `hear.settings` has the better one.

**A setting that is proved.** `certain(protocol)` tries settings near the one of our recipe until one is proved, so a device's lesson (idea 58) can be chosen by proof and not by trying. For 14 of the 68 there was one, for example 5.754 clocks instead of 5.738. A listener that follows every edge also inside an asynchronous word did not help: at three clocks a bit, one clock of doubt about every edge is the limit itself.

**Not new in parts:** proving that a serial receiver hears its sender: Moore (Manchester code, 1993), Brown and Pike (8N1 and biphase mark, with invariants written by hand), Vaandrager and others (biphase mark with a timed model checker), Schmaltz (FlexRay). Among the contest entries MarcosAsh/protocol-emulator proves the bits of two receivers, USB at any sampling phase and 10BASE-T with jitter and drift, each with a proof of its own. What we have not seen is one check that does it without any help for whatever program and protocol it is given. No first is claimed.

Limits: a model of the sender, not a real one: no spikes, no slow edges, no doubt in the input flip-flops. Nine speeds, not every one between. The device leaves three bit times of rest between messages, and a listener that has to be started anew is assumed to be ready by then. Only listening (sending: idea 18), only one engine, only the instructions that our listeners use. Slow protocols with long messages take too long for some kinds.

### The chip tells your phone what it hears (Dec 29 2026) works, firmware only: 62-sing.patch (after 61)

**Idea.** A chip that listens to an unknown device still needs a computer beside it to say what the device said. Now a small speaker on one pin is enough: the chip sings what it has heard, and a phone lying beside it shows it as text. The phone needs nothing from us. It runs a free app that exists already (Waver, also a web page), which understands ggwave, an open format for data over sound by Georgi Gerganov. No radio, no cable, no driver, no pairing.

**How** (`verify/sing/`). Engine 1 listens to the device, in a made-up protocol or any other. The byte-engine turns the words into text (four hexadecimal digits each), works out ggwave's Reed-Solomon code, and adds up 6 tones for the data, or 16 for the beginning and the end, 37,500 times a second, from a table of 64 sine values. Engine 0 shifts the sum out as a pulse whose length is the loudness. Between two samples the byte-engine looks whether the device has said more, and what it hears while it sings comes in the next song. 485 to 498 of 512 words, engines 2 and 3 are free (498 to 512 words and engine 3 since idea 86). A song for one to eight words takes 1.5 to 3.8 seconds at the slowest of ggwave's three audible speeds, the one we recommend, and 0.9 to 1.7 at the fastest.

**The judge** is ggwave 0.4.3 itself, unchanged. It reads the pin's level as a sound card would take it up, also after a small speaker (little below 500 Hz and above 6 kHz).

| made-up protocols where the device talks, 40 to 4,000 ns, seven kinds | |
|---|---|
| Verilog, until the text and its redundancy are ready | 160 of 160 right |
| Verilog, from the device's wires to the text that ggwave prints, fastest speed | 27 of 28 right |
| the same at the slowest speed | 8 of 8 right |
| the device goes on talking while the chip sings, fastest speed | 7 of 8 right |

**As good as a perfect sender.** The sound worked out in numbers is the same as the Verilog's pin, clock by clock over whole songs, so it can be tried in quantity. 100 new messages at each noise level (white noise over 24 kHz, against the sound's own loudness), the fastest speed / the slowest:

| noise louder than the sound by | the pin | after a small speaker | a perfect sender in floating point |
|---|---|---|---|
| 3 dB | 98 / 99 | 99 / 99 | 99 / 98 |
| 5 dB | 95 / 82 | 100 / 95 | 96 / 83 |
| 7 dB | 64 / 37 | 77 / 55 | 65 / 29 |
| 9 dB | 12 / 2 | 23 / 4 | 17 / 2 |

(After the speaker it looks better only because the noise is measured against what is left of the sound.) The phone's clock may be 0.1 % off, 0.3 % costs a quarter of the messages; real ones are off by less than 0.01 %.

**Two faults found on the way,** both with fast listeners that have to be started anew after each message (start bit and data): what such a listener takes for a message in the silence went into the song as an extra word, first one, and after the first repair still with pulses of 46 ns. Now the chip empties the whole queue before it starts the listener again.
**What was not needed:** handing what is lost in rounding on to the next sample. With it and without it 40 of 40 and 29 of 40 messages at two noise levels, so it is gone.

**Controls:** a tone too high by one step, or no redundancy: 0 of 10 messages read. One wrong byte of redundancy: 10 of 10, as it should be. A wrong root in the chip's Reed-Solomon code, or the old handling of the queue: noticed.

**ggwave's own weakness, and why the slowest speed is the default:** at its two faster speeds about 1 message in 100 comes out as rubbish even without noise, from a perfect sender (18 of 2,300) as from the chip (28 of 3,800). The decoder tries many beginnings and all speeds, the slowest first, and takes the first that its short check allows. In both whole runs that failed the chip's text and its sound were right, and the same text at the two slower speeds was read every time. Rubbish was never hexadecimal digits only in 400 messages where we looked, so a person sees it. At the slowest speed: 1 of 1,900 from the chip, 0 of 1,150 from the perfect sender.

**Not new in parts, no first claimed:** ggwave runs on small processors with a library (ggwave-arduino). Sound from one pin is old. Among the contest entries, thomasgilbert481/tt_um_loom sends telephone tones, slow-scan pictures and packet radio as sound from a pin. We found none of about 380 entries that mentions ggwave or data over sound to a phone, and no chip that listens to an unknown protocol and says by sound what it heard.

Limits: simulation only, no real speaker, room or phone: how far it carries depends on the speaker. Echoes only as calculated by a second session (12 messages a case, so a trend): at the slowest speed 12 of 12 with echoes that last 0.6 s and 10 of 12 with 1.2 s; at the fastest 11 of 12 with 0.6 s, and 3 of 12 when the echoes are 6 dB louder than the direct sound. A perfect sender does no better in the same echoes. One direction, the phone cannot answer. At most 16 words wait while the chip sings, more overwrite the oldest. The text is hexadecimal words, not their meaning.

### An exam whose questions nobody could know (Dec 29 2026) kept, tests: 63-exam-plan.patch and 63b-exam-results.patch (after 62)

**Why.** We draw our made-up protocols ourselves, and nobody can check that we didn't pick those that work. So we did what clinical trials do. First we published programs, judges, rules and a prediction for each of ten subjects (`verify/exam/PLAN.md`). The questions then came from something that did not exist yet: the weather reports of large airports nearly two hours later. One try, all results published.

**Result: all ten numbers lie where we said they would**, 1,498 of 1,550 questions right (`verify/exam/RESULTS.md`, with every wrong answer). Among them two subjects that had to fail in part: protocols too fast for the chip (257 of 320 right, 214 to 262 predicted) and chips with a planted mistake in their Verilog (20 of 24 noticed, 14 to 24 predicted).

**It found something, too.** Two slow protocols were counted wrong although the chip was right: our judge stopped watching too early when a message's last edge comes early. And one question about a listener was put wrongly. They stay wrong in the table.

**What did not go as planned:** the weather service was hours late, so the reports of the second window counted, and nine airports instead of twelve. When to begin was decided before anybody had seen a text; it stands beside the results.

**Not new:** the idea is from the contest entry MarcosAsh/protocol-emulator, which drew protocols by a public beacon, and from the registration of trials in medicine. Ours are the published predictions, the subjects that must fail in part, and the weather.

Limits: simulation, against judges that we wrote ourselves; the kinds of questions are our choice.

### Your phone answers (Dec 29 2026) works, firmware only: 64-phone.patch (after 63)

**Idea.** The other half of idea 62. There the chip told a phone by sound what a device had said. Here somebody types on the phone, the phone sings, and the chip says it to the device, in whatever protocol the device speaks. Again nothing of ours runs on the phone: the free app Waver can do it (settings: fixed length, protocol "[MT]").

**One bit is enough.** The chip has no analog input. A small microphone with a comparator only tells it whether the air is pressed or not. Engine 0 looks at that pin 24,000 times a second. The byte-engine compares every look with 32 square waves, the 16 tones of ggwave's one-tone kind (1125 to 1828 Hz) and the same a quarter of a turn later, and adds up over a window; the tone that fits best is half a byte. There is no mark for the beginning of a message. So after every window, up to 47 times a second, the chip asks whether the last tones, every third one, are a word of the Reed-Solomon code. If they are, that was the message. One wrong byte is repaired, and only hexadecimal digits count. Engine 1 then says the words to the device. 344 to 444 of 512 words, engines 2 and 3 are free. Files: `verify/phone/`.

**The phone is ggwave 0.4.3 itself,** unchanged: it sings, and its own decoder, which gets the full sound and not one bit, is the yardstick. 40 new messages of 4 to 16 characters in each case, slowest speed / fastest speed:

| | the chip, from one bit | ggwave's own decoder |
|---|---|---|
| noise up to 15 dB louder than the phone | 40 / 40 | 40 / 40 |
| noise 18 dB louder | 40 / 7 | 40 / 38 |
| a room whose echoes last 0.3 s, as loud as the direct sound | 40 / 34 | 40 / 38 |
| the same, 0.6 s | 38 / 28 | 38 / 31 |
| 0.6 s and 6 dB louder than the direct sound | 39 / 8 | 38 / 9 |
| 1.2 s, as loud | 33 / 21 | 36 / 26 |

(White noise over 24 kHz; a resistor and a capacitor in front of the comparator, 4 kHz. Without them the chip stands about 3 dB less noise.) So the slowest speed is the one to use: 3.1 seconds for one word of 16 bits, 8.4 for four.

**From the phone to a made-up device, on the Verilog,** seven kinds of protocol, pulses of 40 to 4,000 ns, judged by the strict judge:

| | |
|---|---|
| phone, noise as loud as the phone, chip, device; fastest speed | 21 of 21 right |
| the same at the slowest speed with noise 12 dB louder than the phone | 4 of 4 right |
| only from the received bytes on | 158 of 160 right; the other two are 42 and 48 ns, too fast also when a host loads and feeds the same program |

**A fault found on the way:** a message of five words lost its last one, because the queue holds four and the engine was started only after all of them. Now it begins when the queue is full.

**Controls:** noise, melodies among the chip's own tones, and random half bytes at the right speed: no message heard in 18 minutes of such sound, for each of three lengths. Two wrong bytes are refused. A letter's value or a step of the repair off by one: noticed. The chip's tones are the same as those worked out in numbers, window by window.

**Not new in parts, no first claimed:** ggwave's authors receive on ESP32, RP2040 and Arduino boards, with a microphone module and an analog-to-digital converter, and offer these one-tone kinds for small processors. Listening to tones through one bit is old (telephone tone decoders do it). What we have not seen: that a protocol chip without any analog part takes its orders this way for a device whose protocol it was told a moment ago.

Limits: simulation only, no real microphone, loudspeaker or room, and the echoes are only decaying noise. What one types are the words that the engine sends, in hexadecimal, and their number is fixed when the program is loaded. The answer of the device can't be sung by the same program, 62 and 64 don't fit together. In Waver the fixed length has to be switched off again to read the songs of 62.

### Can any sound or message break the two phone programs? (Dec 29 2026) kept, one program repaired: 65-unbreakable.patch (after 64)

**Idea.** The proof of idea 59 for two more programs: every path through the byte-engine's program, with any value at all from outside, walked in the golden model with a solver. The question is not whether a message is understood but whether anything that a microphone or an unknown device can produce leads the program to write over itself, touch a port it has no business with, or run out of its own code.

**Result:** proved for 62 (the chip sings to a phone) and 64 (a phone answers), for every length of message, all three speeds and both kinds of listener. 0.7 seconds a program for 64, about 1.5 for 62. Files: `verify/harmless/song_rules.py`, `phone_rules.py`.

**Control:** each instruction left out in turn. The proof notices 120 of 300 in 62 and 58 of 248 in 64. Most of the others only make a message wrong, and that is what the other tests are for: while rearranging the memory of 62 I put two tables in the wrong places, and the proof was content while the sound was wrong. Its own tests noticed at once.

**A real weakness of 62, found while writing down what holds at every loop.** Between two looks at the listening engine's queue, which holds four words, the program could spend more than a millisecond on the Reed-Solomon code. A device that said 16 words in one go lost some of them every time: 0 of 100 such bursts were whole. While the chip was singing, 36 of 50. Now it looks inside the inner loops, and a pointer less makes up for the instructions, so the program is as long as before (485 to 498 words). Bursts: 195 of 200, all five others are fast listeners that must be started again after each message and had only 20 us for it, at 60 us 100 of 100; while singing 50 of 50. The way from new made-up devices to the phone's text: 7 of 7, and 3 of 3 while the device goes on talking. Tests for 62: all 33 pass.

**And the weak recipe that idea 61 had found** is repaired in `verify/teach/lesson.py`: slow listeners for pulse-distance protocols take a tick of 1/5.5 of the time to the look instead of 1/5. Without that they were not always back in time when the device was 3 % fast. By proof (100 protocols, 3 % off speed) 14 were refused before and 2 are now; on the Verilog with devices 3 % fast 56 of 60 were right before and 60 are now.

Limits: harmless is not correct; the statements at the loops are written by hand (a wrong one is refused, not believed); nothing is said about how long a loop can take.

### The chip knows how long its cable is, and at which metre it was cut (Dec 29 2026) works, firmware only: 66-span.patch (after 65)

**Idea.** A wire answers. What goes in at one end comes back from the open other end, 10 ns later for every metre. Cable testers send a special pulse and look at the echo with a fast analog input. A chip that speaks a protocol sends edges all day, and one bit is enough to see the echo if the resistor in front of the wire is larger than the wire's own: with 200 ohm in front of a 100 ohm cable the near end first rises to only a third of the voltage, and it crosses the middle at the moment when the echo arrives. So one resistor and one more pin on the cable's side of it are all the hardware there is.

**How.** Engine 1 speaks, whatever protocol it was given. Engine 0 waits until the wire has been quiet for three microseconds and all old echoes are gone; when the next message begins it looks at the second pin at every clock. The byte-engine (71 words) finds the first look at which that pin had followed: the length in clocks, 1.7 m each, up to 105 m. If two messages in a row say that the cable has become shorter, the host gets one word with the new length: cut, and where. If it has become longer (repaired) it takes up to 16 messages. Nothing is sent that wouldn't be sent anyway, and the device at the other end notices nothing. Two engines and most of the memory stay free. Files: `verify/span/`.

**The rule that made it work:** an echo can come late but never early. If a pulse is shorter than the way there and back, its echo alone is too weak for the pin (at most half the voltage, whatever the resistor) and the chip may only see it together with a later pulse. So the least of all answers counts, not the most frequent one.

**Results on the Verilog,** the wire a model with its echoes in both directions, 180 new made-up protocols in seven kinds, pulses of 100 to 4,000 ns, cables of 2 to 100 m, cut at a random place while in use:

| | |
|---|---|
| messages at the far end of the cable, judged as strictly as ever | all right for 180 of 180 devices |
| pulses longer than the way there and back: length, and place of the cut, to 2.5 m | 102 of 102 |
| shorter pulses: length / place of the cut | 36 / 56 of 78; never a length that is too short |
| the same cable, 25 messages for each of 8 devices, noise of 5 % of the voltage at every look | no false alarm, all 8 cuts found; at 8 % there are false alarms (19 in 200 messages) |
| the pin's threshold anywhere from 36 to 64 % of the voltage, 10 % lost on every pass, 150 to 300 ohm | all right |
| a short at the end | no echo, and the chip says so |

**Controls:** a program that counts 15 looks instead of 16 a word and one with a wrong comparison are noticed. The proof of idea 59 holds: nothing that comes back from a wire leads the program out of its own four words.

**A fault of our own test host found:** it filled a queue that was still full when a slow device had a message of five words, so the last word was lost. That was in the host that we use for comparison in idea 58, not in the chip; repaired in `verify/teach/plug.py`.

**Not new in parts:** reflectometry is as old as cable testers; an FPGA does it with digital pins alone to 5 cm, with special pulses and many repetitions (arXiv 2105.02822); testing aircraft wiring while it is in use is known (US 7,069,163), and GM locates faults on a car's CAN bus from the shape of a requested answer (US 8,935,040). Among the contest entries whose READMEs we have (380), none speaks of it. What we have not seen is a protocol chip that does it beside any protocol, with one resistor and its ordinary messages. No first claimed.

Limits: simulation with an ideal wire: no rounding of the edges, one wire without branches, a receiver that takes no current. A cable that ends in its own resistance has no echo. Steps of 1.7 m, and a change of less than two steps is not reported; a chip with half-clock pins could halve that. The echo needs a rest of three microseconds before a message.

### Can anything on the wires break two chips that talk to each other? (Dec 29 2026) kept, nothing found: 67-two-chips.patch (after 66)

**Idea.** The proof of idea 59 for the two programs whose whole purpose is a line that can't be trusted: 54 (any cable: four wires in any order, broken, touching, pulled) and 52 (never twice: a new wire format for every message, with an opponent on the wires). Both fill the 512 words completely, so a single store in the wrong place would hit something.

**Result:** proved for both, 1.6 seconds each, all 418 instructions of either program, every path. Whatever the wires, the other end and the host do, and for 52 whatever the two keys are:

- 54 writes only its own variables, messages and wires, never the word that says which engine a wire has, and reaches only the settings of the four engines. A wire's message is always one of the eight.
- 52 never writes its keys or who it is, puts programs only into engines 0 and 1 and only within their 32 words, gives the three wires only to these, and never touches the byte-engine's own switch. So a stranger who sends anything at all, right tag or not, can't change the keys.

The walk had to learn one thing: a pointer that leads to an engine's registers (`Rules.far` in `verify/harmless/walk.py`). Files: `cable_rules.py`, `never_rules.py`.

**Control:** each instruction left out in turn. The proof notices 51 of 417 in 54 and 92 of 418 in 52; most of the others only make a message wrong or late. A message number that isn't cut to the eight places is refused. Cutting it to 32 places is not: that would write over other messages, which this proof counts as the program's own.

No fault was found this time, which is a result too: the two programs had been walked by every other test before.

Limits: as for 59 and 65. Harmless is not correct, nothing is said about time, and the statements at the loops are written by hand (a wrong one is refused). A bit that turns over by itself is another matter (57). The ring of chips (60) is left out on purpose: there the neighbour is allowed to rewrite the program.

### A device brings its own driver, and the chip only believes the maker it knows (Dec 29 2026) works, firmware only: 68-signed.patch (after 67)

**Idea.** In idea 58 a device's first message is the program with which the chip then speaks its protocol. Its weak side: whoever can touch the wire can teach the chip. Now a lesson carries a signature of 32 bits that only somebody with the key can work out (SPECK32/64 as a chained checksum over the whole lesson, whose first word says how long it is). The byte-engine works it out before anything of the lesson is used. 291 of 512 words, 80 more than without; two engines are still free. Files: `verify/signed/`.

**Trying them all takes years.** After a wrong signature the chip takes no lesson at all for 0.097 seconds. At that rate a forger needs 6.6 years on average. The device that is already plugged in works on meanwhile.

**Results on the Verilog:**

| | |
|---|---|
| 160 new made-up protocols, 40 to 4,000 ns, lesson with the right signature, three messages each | 159 right, exactly as many as without signatures |
| the same lessons signed with a key that is wrong in one bit of each word | 0 taken, no wire moved |
| 240 signed lessons changed by somebody without the key: a bit, words more or less, two words swapped, another lesson's signature, none | 238 refused; the other two were no change at all |
| the right lesson after four forged ones | 60 of 60 understood |

**Checks:** the cipher gives the example in its paper. The proof of idea 59 holds for this program too: whatever comes over the wire, signed or not, it writes over neither itself nor the key (260 of 260 instructions). A version that doesn't look at the result is noticed.

**Not new in parts:** signed drivers and signed firmware are everywhere, and so are chips that prove who made them. What we have not seen is a protocol chip that takes the program for an unknown device from the device's own wire and only from a maker it trusts. No first claimed.

Limits: simulation. One key for maker and chip, so whoever reads it out of the chip through the host port can sign. The signature says who wrote a driver, not who sends it: a recorded lesson can be played again, and then the chip gets that same driver. A stranger on the wire can keep the chip deaf to new lessons. The cipher is small (32 bits a block) because the program has to fit beside everything else.

### One accident in the chip must not open the lock (Dec 29 2026) works, tests and firmware: 69-lock.patch (after 68)

**Question.** The chip of idea 68 only takes a driver from a maker it knows. All tests of it change what comes over the wire. But what if something happens inside the chip while a stranger is teaching it: a bit of the program turns over, or a dip in the supply makes the chip leave out one instruction? Makers of secure chips and boot programs test this; the usual picture is one instruction left out.

**Method** (`verify/lock/`). A quick model of the byte-engine (C++) is taught a right lesson and then forged ones, with exactly one accident a run, and every accident gets its turn: every bit of the program and its data, every instruction left out, every bit of every instruction wrong once, every bit of every register turned over, each at every moment from the first word of the forged lesson on (the bits of the memory once, before the lesson). A stranger has four tries: any signature, none, one recorded from a right lesson, and one after which the last word is zero.

**The simple lock opens.** One left out instruction is enough (the jump to the refusal; behind it stands the installing of the lesson), and so are five bits of the program, a few more depending on the lesson. All of these were tried on the Verilog, and there too the chip took the stranger's driver and spoke his protocol.

**The stronger lock** (28 words more, 319 of 512) asks for two things that don't share an instruction:

- The comparison, as before, but whoever comes past it by accident runs into the refusal.
- What arrives from the wire is kept under a veil, a secret word of the key. The word that lifts it comes only out of the right signature. Without it the forged lesson is rubbish, wherever in the program the chip ends up.

| one accident; the stranger's 4 tries each time | simple lock (2 devices): let in | stronger lock (4 devices): let in |
|---|---|---|
| a bit of the memory turned over | 56 of 37,248 | 0 of 81,664 |
| an instruction left out | 8 of 71,008 | 0 of 142,016 |
| a bit of one instruction wrong once | 4,446 of 1,136,128 | 0 of 2,272,256 |
| a bit of a register | 8 of 8,165,920 | 0 of 16,331,840 |
| two instructions left out, at random | 36 of 160,000 | 0 of 320,000 |

**It did not work at once.** The first version of the veil could still be opened: a wrong jump out of the waiting loop into the end of the checksum found zeros in the registers, and a signature of zeros fitted. Since then the checksum begins with secret words, and the veil is never loaded on that way. The order of the program matters too: a wrong jump by one bit should land before the last check, not behind it.

**Otherwise as before:** 60 of 60 made-up devices with the right key, 0 of 60 with a wrong one, 159 of 159 forged lessons refused; the proof of idea 59 holds (286 of 287 instructions, the last one is reached only by an accident).

**Not new in parts:** double checks against left out instructions are in [MCUboot and Trusted Firmware-M](https://trustedfirmware-m.readthedocs.io/en/latest/design_docs/tfm_physical_attack_mitigation.html) (the idea came from there), and hiding a program until a check gives its key is known too. No first claimed.

Limits: the accidents are tried in a model of the byte-engine alone, only the ones that opened the simple lock and 500 random bits also on the Verilog. "Not let in" does not mean nothing happens: about one bit in 280 leaves something wrong in the engine or at its pins, though never the stranger's program. Two accidents at chosen moments were not searched. Somebody who can choose the accident and knows the program may do more than somebody who can't. The lesson before the forged one was a right one.

### Both ways at once over a single wire (Dec 29 2026) works in simulation, firmware only and three resistors at each end: 70-both-ways.patch (after 69)

**Idea.** Two chips have one wire between them. One sends a made-up protocol from left to right, the other one another protocol from right to left, at the very same moment, and both arrive. No taking turns, no common clock, no change to either protocol. Files: `verify/both/`.

The idea is from the chiplet world: [Eliyan](https://semiengineering.com/simultaneous-bi-directional-signaling-a-breakthrough-alternative-for-multi-die-assemblies) sends both ways at once over each wire between two dies, with an analog circuit that takes a transmitter's own part away from what it hears. Our chip is digital. But an engine can put out the opposite of its signal on the pin beside it (a setting that has been in the chip from the start, for USB), and then resistors can do the subtraction:

```
SEND --- 100 ohm ---+---------- the wire ----------+--- 100 ohm --- SEND
                    1k                             1k
HEAR ---------------+                              +--------------- HEAR
                   2.2k                           2.2k
NOT SEND -----------+                              +----------- NOT SEND
```

A wire that both ends drive through a resistor of its own size carries half the sum of both. NOT SEND adds the opposite of what this end sends, so that its own part goes away, and at HEAR only the other end is left: a third of the supply for a 0, two thirds for a 1. The 100 ohm at both ends also swallow every echo, so the cable may be long. Engine 1 sends, engine 2 hears; two engines and the byte-engine are free.

**Results** (two chips on the Verilog with clocks up to 100 ppm apart, wire and resistors a model in steps of 4 ns). Each time two new made-up protocols of one wire, 40 to 4,000 ns, about equally fast, three messages each way that lie over each other in part. Resistors 1 % off, 20 to 60 ohm in the pins, cables of 0.2 to 100 m with 90 to 110 ohm, inputs that change their mind anywhere between 45 and 55 % of the supply, noise of 1 %:

| | messages right |
|---|---|
| 120 pairs on one wire | 720 of 720 |
| the same with a wire each way | 720 of 720 |
| 25 pairs at 40 to 120 ns, one wire / two wires | 149 / 150 of 150 |
| control: 25 pairs without the resistor from NOT SEND | 13 of 150 |

**What limits it** (25 other pairs each, 150 messages):

| | right | with the chip's own search for the middle, see below |
|---|---|---|
| inputs change their mind at exactly 50 % | 150 | |
| at 42 % at one end, 58 % at the other | 138 | 144 |
| at 38 % and 62 % | 78 | 120 |
| every pass through the cable loses 20 % | 143 | 138 |
| noise of 2 % (one sigma, new at every clock) | 150 | |
| noise of 3 % | 135 | 108 |
| cable of 75 ohm; resistors 9 % off | 150; 150 | |

**The chip looks for the middle itself.** Nobody knows exactly where an input changes its mind. So there is a small program for the byte-engine (90 words, before the first message): two more pins with 3.3k and 10k at HEAR shift the level in nine steps; both ends send a slow square wave at the same time, each notes at which steps it sees the other one, takes the middle and goes on sending for a while so that the other one gets there too. That takes about 2.3 ms. It helps where the input is far off. Its two resistors also make the swing smaller, so with a good input, or with noise, it is better left out.

**Not new in parts:** sending both ways at once over one wire is as old as the telephone's hybrid, and there are many circuits and patents for chips. We have not seen it done with ordinary digital pins of a programmable protocol chip, for any protocol. No first claimed.

Limits: simulation, the wire is a model, and a third of the supply is a small swing: it stands or falls with the real pins' input level, which has to be measured on the chip. Both ends must be ours (or have the same resistors), a bought device can't do it. Protocols with one wire only; two chips with four wires could do four of them, that wasn't tried.

### One accident must not let a stranger in: the two chips of "never twice" (Dec 29 2026) kept, tests and a repaired program: 71-twice.patch (after 70)

**Question.** Idea 69 asked of the signed drivers (68) whether one flipped bit or one left-out instruction opens the lock. The same question for idea 52, two chips with a shared key that draw a new wire format for every message: is one accident in the slave's program enough for it to believe a stranger? Files: `verify/never/accident.py`, repaired `verify/never/never.py`.

**Test.** On the Verilog, each time from the same moment in a running conversation: one bit of the 512 words of the byte-engine's memory turned over, or one word replaced by an instruction that does nothing, 17 cases a word, 8,704 in all. Then a stranger on the wires who has guessed the format: he turns round one bit of the word in the master's message (twice), and he keeps the master's header and sends one number as word and as tag (twice). The stranger is in if his word comes out at the host.

| | as in 52 | repaired |
|---|---|---|
| **the stranger's word reaches the host** | **14** | **0** |
| the slave goes on as before | 4,975 | 4,958 |
| it no longer understands anybody | 3,603 | 3,625 |
| a wrong word reaches the host, which nobody chose | 112 | 121 |

Control: a slave that doesn't look at the tag gives the stranger's word to its host with no accident at all.

**Where the 14 were.** Thirteen in two instructions, the call that works out the tag and the comparison with it. The last one was a different kind: one bit in the call "make the next message" turned it into a jump into the middle of "open a message", just behind the checks, where the stranger's refused word was still lying.

**Repair.** Right before the word goes to the host the tag is worked out and compared once more, and the word goes through the result of that: without the right tag it does not come out, whoever jumps there. The program was full, so five words had to be saved elsewhere; it still has exactly 512. The second calculation takes time that the slot did not have: two healthy chips lost messages until the slot became 26 us longer (265 instead of 239 us, a tenth less data).

**Healthy chips.** All 31 tests of `never/` pass, two of them new. The older attacks with new keys, 400 each: replayed, guessed, informed and turned messages, none believed. The proof of 59 (nothing on the wires can break the program) holds for the new program.

Limits: accidents that stay, not those that last for one moment, and only the slave's program; two accidents at once were not tried. The stranger knows a lot but does not choose his message for a certain accident. The 121 wrong words: most come from the mask of the word, which the tag does not cover, so an accident there garbles a true word unnoticed. A tag over the word itself would show it; not done. The test program itself had two faults that made it hang on chips that chatter without end, repaired.

### Any phone screen programs the chip, seen by two ordinary LEDs (Dec 29 2026) works in simulation, firmware only and two LEDs: 72-lamp.patch (after 71)

**Idea.** You have a device that speaks a protocol nobody has built into anything, and a phone. Open a web page, hold the chip against the screen, two squares flash for 11 to 22 seconds, and the chip speaks the device's protocol. No cable, no radio, no app. On the board: two ordinary light-emitting diodes, the wrong way round, each from the supply to a pin. Files: `verify/lamp/`, the page is `lamp.html`.

**How.**

- *The eye.* A diode also makes a tiny current when light falls on it. One bit-engine (15 words) pulls both pins low, lets go, waits 17 ms and looks: in the light the current has filled the pin's own capacitance and the pin is high, in the dark it is still low. That is all the analog there is. How long it waits is how sensitive it is, one number that the host can change.
- *The code.* Every bit changes exactly one of the two squares, and afterwards the first square is the bit. So the chip needs no clock from the page: a screen with 60 or 120 pictures a second, pictures that are left out, a browser that stops for a moment, nothing of that matters. Half a second without a change is the mark before a lesson.
- *The rest* is idea 58, not a word changed: a second engine (20 words) reads the squares and hands the bits to the program that takes lessons, looks at the checksum and loads the third engine. The fourth is free.
- *The page* repeats the lesson in three shades of white, for diodes that are blinded by full light.

**Results** (Verilog; light, diodes and pins are a model in which everything that is not known is drawn anew each time: current 8 to 80 nA, the second diode up to 40 % weaker, 25 to 60 pF, leakage up to 1 nA, input level 42 to 58 %, slow and fast screens, screens that flicker, 1 % of the pictures missing). New made-up devices, settings fixed before:

| | |
|---|---|
| drivers that arrived | 317 of 320, 305 of them at the first showing |
| messages then right | 949 of 960 (loaded by a computer: 958 of 960) |
| with the strong lock of 69, the right maker | 39 of 40 |
| the same, page of somebody else | 0 of 5 taken |
| control: no light | 0 |
| at the speed of a real screen, 800 million clocks each | 3 of 3 (the others run 1,000 times faster, eye and ear too) |
| the page itself, played in Chromium and recorded | 2 of 2 |

**What limits it** (40 devices each):

| | drivers that arrived |
|---|---|
| the diode makes 5 / 8 / 20 / 100 / 300 / 1,000 nA over white | 15 / 33 / 40 / 40 / 40 / 29 |
| 5 nA, but the chip looks twice as long and the page takes twice the time | 39 |
| 20 nA, and the lamp in the room makes 2 / 5 nA | 36 / 1 |
| the same with 5 nA, the chip looks half as long | 36 |
| 30 % of the pictures missing | 40 |
| a third faster (33 ms for a bit) | 34 |
| a very slow screen (12 ms) | 34 |
| second diode 60 % weaker; 15 % of the light from the other square | 36; 35 |

**What is not measured.** The current of a real diode over a real phone. Told by others: a common red one gives 0.1 uA towards an overcast sky and over 20 uA in the sun; a phone is 5 to 10 times darker than that sky, so about 10 to 20 nA. Our first guess was ten times higher, and the first version was not sensitive enough. The leakage of the chip's pins is not known either; with many nA it would not work. Both can be tried in an evening with any FPGA board and two LEDs.

**Not new in parts.** An LED at a digital pin as a light sensor: Dietz, Yerazunis and Leigh (MERL, 2003, US 7,072,587). Programming a badge by a flashing screen: mitxela's [lightcomm](https://mitxela.com/projects/lightcomm), with an amplifier; older ones on Hackaday. What we have not seen is a protocol chip that gets a driver for an unknown device this way. No first claimed.

Limits: the chip's own program has to be loaded once after power-up, as always (the demo board does that). **Quickly flashing light can bring on seizures in some people**: the squares are small, the page says so before it starts, and anybody who shows this should say it too. The page needs the finished lesson as numbers; it does not make one.

### Does the lock whisper its secret while it stays shut? (Dec 29 2026) kept, tests and a repaired program: 73-whisper.patch (after 72)

**Question.** The signed-driver lock (68, 69) refuses a forged lesson and then takes no lesson at all for a tenth of a second, so that nobody can try all four thousand million signatures. But if the chip needs a little longer to refuse when one half of the 32-bit signature happens to be right, a stranger on the wire can find the right first half (65,536 tries), then the right second half (another 65,536), instead of all 32 bits at once. That is the classic timing side channel of a signature check. Files: `verify/whisper/`.

**Test.** On the Verilog, from the same moment in a running link, the same forged lesson with four kinds of signature: wholly wrong, the right first half only, the right second half only, and the true one. Each time the clock at which the chip marks itself deaf is read from inside, to the clock. A lock that is constant-time reaches that point at the same clock for every wrong signature; one that is not gives the halves away.

| clocks to the refusal | wrong | first half right | second half right |
|---|---|---|---|
| idea 68 (one comparison) | 13,049 | 13,049 | 13,049 |
| **idea 69 as it was** | 13,273 | 13,273 | **13,989** |
| idea 69 repaired | 13,291 | 13,291 | 13,291 |

**What leaked.** Idea 69 kept half of the signature under a veil and compared the two halves in two different places: the first half decided a branch, the second was checked only after the lesson was unveiled. So a lesson with the right second half ran 716 clocks further before it was refused. That is enough to read off the wire. Idea 68 compares the whole signature in one `or`, so it was already constant.

**Repair.** Both halves are brought together into one `or` before the single branch, so the refusal takes the same 13,291 clocks whatever is right (322 words, three more; still 512 in all). All twelve tests of 69 still pass, the strong lock still lets no single accident in (idea 69's whole sweep again, 0), and a new test pins the three clock counts.

**The two chips that never repeat a protocol (52, 71) do not have this.** They have no deaf period to watch, the slave's next message is timed by the slot clock and set before the tag is ever looked at, and the one branch inside the check that depends on the data is only reached by a message whose 16-bit tag is already right, which needs the key. Measured: a wholly forged message and one whose tag is made to match (with the key, which a stranger has not) leave the slave in the same state at the same slot.

Limits: this reads the clock from inside; a full reconstruction from the wire alone was not run (it is the same measurement seen later and much slower to simulate). Only this one channel, the length of the refusal; power and electromagnetic leaks are not in a logic simulation. One shared key still, as in 68.

### One chip teaches another, over a single wire (Dec 29 2026) works in simulation, firmware only: 74-pass.patch (after 73)

**Idea.** A chip has learned an unknown device's driver the way idea 58 does: the device's first message was the program, and the chip took it off the wire and now speaks the device. Idea 74 does the opposite as well. Touch one wire from this chip to a second chip that has never seen the device, press a pin, and the first chip puts the whole lesson back out on the wire as the very waveform a device would send. The second chip learns it and speaks the device. A whole shelf of blank chips can be set up this way, each teaching the next, with no computer anywhere (tried with rows of five chips: the fifth speaks the device, 6 of 6). Files: `verify/pass/`.

**How it works.** The pass pin (uio4) is watched by the free bit-engine (engine 3); a rise on it tells the byte-engine to hand the lesson on. The byte-engine first builds the complete waveform, cell by cell, in the spare SRAM above its own program: in units of one clock-tick, six lows, then the four-high mark, then two lows, and for every bit of the held lesson a high, the bit, and a low, then trailing lows. Engine 1 — the same engine that plays the device — is then turned into a plain one-instruction streamer (`out l0 tsr`) on uio5, one tick per cell, and the built words are fed to it as fast as its queue will take them. The rule the byte-engine follows is written out and proved equal to idea 58's own `lesson.pulses` in `reference.py`.

**Why it is built first and streamed second.** The byte-engine takes several clocks for each instruction, so it cannot compute a cell and hand it over every twelve clocks while the streamer drains one cell every twelve: on the fly, the stream underran and a single-tick high was held for fifty ticks, wrecking the lesson. Building the whole waveform first, where no clock is being raced, and then feeding a four-deep queue with a six-instruction loop, leaves the byte-engine far ahead and the stream exact.

**Test.** For each made-up device, chip A learns it, its pass pin is raised, and the waveform it drives on uio5 is read tick by tick and compared, cell for cell, with the lesson idea 58 would have put on the wire. Then a second, blank chip is given only that waveform on one wire and asked to speak the device; a control chip is given nothing.

| | result |
|---|---|
| A's emitted waveform equals idea 58's lesson, cell for cell | 40 of 40 drivers |
| a blank chip fed A's waveform then speaks the device, three messages each | 30 of 30 drivers |
| control: a chip handed no wire | learns nothing and speaks nothing, 30 of 30 |

**Limits.** Engine 1 is borrowed to stream, so while a chip is teaching it cannot also be playing to its own device. If the learned driver keeps the byte-engine busy (a device the chip mostly talks to), the pass begins only when the main loop next comes round to the top, so it can start a little later; the waveform is the same once it starts. The built lesson must fit the free SRAM above the firmware, 124 words of cells, which is a lesson of 40 words (the receiver itself takes up to 44; 41 to 44 were not tried); a longer one would have to be built and streamed in pieces. This is a logic simulation with one ideal wire. The receiver is idea 58 unchanged, so its own limit carries over (about 319 of 320). The emitted waveform is proved identical to idea 58's lesson, so a blank chip learns from it exactly as it would from the device itself.

**Not new in parts.** Chips that load the next chip, and daisy-chained firmware programming, are everywhere (JTAG scan chains, bootloaders that reflash a neighbour). What we have not seen is a protocol emulator that re-emits a driver it learned for an unknown device, as the same self-clocking lesson, so that the next chip learns the device with no host. No first claimed.

### Does the chip find its way back after an accident on the wire while it learns its driver? (Dec 29 2026) kept, tests: 75-wayback.patch (after 74)

**Question.** Idea 53 asked, for the ordinary receive programs, whether the chip returns to a clean state after a lost or extra pulse on the wire (and found the PS/2 fault). The lesson receiver of idea 58 has never been put to that question. There the first message a device sends *is* the program the chip then runs, read bit by bit by engine 0 and sealed with a CRC-32. A pulse on that wire can be lost or doubled. Two things must hold: the chip must find its way back (a clean lesson sent after the accident is still learned), and a damaged lesson must never be taken for a *different* driver (it is either refused, because the CRC no longer matches, or, if the damage was harmless, it gives the very same program). Files: `verify/wayback/`.

**Test.** For thirty made-up drivers, eight randomly chosen edges of each lesson are dropped, and a spurious pulse is added just before the same edges; each time the chip is given the damaged lesson and then a clean one. A lone glitch on an idle wire, and two lost pulses at once, are tried too. The control is a chip whose EAR looks for the opening mark only once: it learns a clean lesson, but can't start a fresh frame after a damaged one.

| | result |
|---|---|
| finds its way back after one lost or added pulse | 480 of 480 |
| finds its way back after two lost pulses at once | 20 of 20 |
| a lone glitch on an idle wire, then learns the next lesson | 20 of 20 |
| a damaged lesson taken for a *different* driver | 0 (205 of 480 were accepted, all with an added pulse at a moment when the receiver does not look, and all gave the identical program store and engine settings; the rest were refused) |
| control (an EAR that looks for the mark only once) learns a clean lesson, then finds its way back after a lost pulse | 6 of 6, 0 of 24 |

**What it shows.** The chip recovered every time, because every lesson begins with a mark (four units high) and the EAR's `jmp !pin l0 top` clears the receiver on it, so a fresh frame starts whatever state the last one left. And in every case tried the CRC-32 kept the driver right: a damaged lesson was either refused or harmless, never learned as a wrong driver (nor was it after two accidents). The control, which does not look for a second mark, learns a clean lesson but never finds its way back after a damaged one (0 of 24).

**Corrected Dec 29 2026.** The first control was worthless: its receiver could not learn even a clean lesson (0 of 6), so failing after an accident proved nothing. It is replaced by the one above. The first text also said that every edge was tried (it was eight for each driver), and it compared 24 of the 32 program words; the sweep was run again with all of them and the engine's settings.

Limits: these are made-up drivers in simulation, with single-edge and double-edge accidents and a sampling of the injection points, not a proof over every path (idea 55's method would give that). Only the lesson receiver (engine 0); the byte-engine that copies the learned program is covered by idea 59.

## A clock-edge accident on the SWD port, and the single parity bit (Dec 29 2026): keep, tests only, 76-glitch.patch

**Idea.** Idea 53's question (does a receiver find its way back after a wire accident?) for the SWD debug port, but for an accident of the clock, not the data. The debugger's clock glitches: the target misses one SWCLK rising edge, or sees one too many. From that edge on, the whole bit-framing is shifted until a line reset. Patch 34 cut transfers short and flipped single bits; it did not lose or double a clock edge, where the frame slides rather than ends.

**Built** (`verify/openocd/glitch.py`, `test_glitch.py`): a probe that drives the SWD target (`chip.py`) one SWCLK period at a time, so a lost or doubled edge can be put at any of the 46 positions of a read. The same accident is driven into the golden `swd.Target` model in step, to compare clock for clock. 186 tests, 80 s, no OpenOCD needed (pure simulation on the bench).

| question | answer |
|---|---|
| a lost or doubled edge at any position (46 each way, 92 in all): does a line reset bring it back? | 92 of 92 recover; the next read is right |
| the chip's wire beside the golden model's, clock for clock, through the accident | identical in all 92 |
| control: the same accidents with a line reset of 40 ones (under the detector's 50) | 0 of 23 recover, against 23 of 23 with the proper 56 |
| a shifted read that still passes SWD's one parity bit and would be taken as good | 18 of 46 (lost), 14 of 46 (doubled) — **the same values on chip and on the golden model** |

**What it shows.** The port always finds its way back from a single clock-edge accident: one proper line reset re-syncs the detector and the next transfer is correct. The control makes the mechanism plain — a reset too short for the detector recovers nothing. And the chip is the golden model clock for clock even while the frame is shifted, so it invents and hides nothing the rules do not.

The honest catch is the last row, and it is the protocol's, not the chip's. A one-edge shift of a read turns a fixed register into a different value, and SWD carries only one parity bit, so about a third of the shifts of a fixed value (here the DPIDR) pass it and a debugger would take the wrong value as good. The golden model does the identical thing, value for value, so this is SWD's single-parity framing, not this silicon. On a read it is the probe that checks the parity, so the target can't notice; only a line reset and a second read by the probe would show it. (Corrected Dec 29 2026: this first named the DP's sticky error as the guard, but that covers writes.) Patch 34 already showed the port raises WDATAERR and is never silently wrong under a single wrong *bit*; this adds that a clock-edge *shift* can still slip past the one parity bit. Measured on our port and our model only.

Limits: the `test/` SWD target model in simulation, single lost/doubled edges at sampled points of one read, cycle-exact to the golden model but not a proof over every path (idea 55's method would). JTAG, whose reset is five TMS-high clocks, is the next step. Not run on the richer `port.py` firmware or over OpenOCD; the parity-shift escape comes from the framing, so we expect it there too.

**Credit.** Our own idea 53 (recovery of receive programs) and patch 34 (the debug port). The fault is a lost or doubled clock edge; the single-parity limit of SWD is the ARM ADI standard's, long known. No code borrowed.

## 8b/10b SerDes by program alone (Dec 29 2026): works in simulation, firmware only, 77-serdes.patch

**Idea.** A real DC-balanced self-clocking SerDes line code, 8b/10b (Widmer & Franaszek, IBM 1983; the code of PCIe, SATA and Gigabit Ethernet), run by the chip's own program on an ordinary pin. The byte-engine encodes a byte stream to 10-bit symbols with running disparity, from the small sub-block tables in its SRAM; a bit-engine streams the symbols, framed by a K28.5 comma, onto uio5. Inspired by the Tiny Tapeout 26 entry "PCS Lite: Asynchronous 8b10b SerDes" (credit; no code taken). This is the SENDER; the receiver is idea 79.

**Built** (`verify/serdes/`): `codec.py`, an 8b/10b codec in Python written from the published tables (a public standard, transcribed, no code borrowed), which also supplies the chip's tables; `serdes.py`, the byte-engine encoder (both sub-block columns in SRAM, selected by the running disparity, with the D.x.A7 alternate) and a bit-engine streamer; `test_serdes.py`, 7 tests.

| question | answer |
|---|---|
| the Python codec: round-trip of a stream with every byte three times; run length; digital sum | all right; runs <= 5; sum stays in a window of 6 (DC-balanced) |
| chip byte-engine symbols vs the Python codec, every byte value at least once | identical, also for each of the 256 bytes from both disparities (512 cases) |
| our codec and the chip's line vs somebody else's codec (encdec8b10b 1.0 by Ola Groettvik, PyPI, MIT; read first, not copied here) | 512 of 512 symbols and the comma the same; it reads the chip's line back to the bytes sent, 512 of 512 cases |
| control: two entries of our table swapped | chip and our codec still agree, the outside codec does not (480 of 512) |
| chip streamed out of uio5 vs what the Python codec would send | identical, bit for bit, over two random streams of 40 bytes; begins with the comma |
| the wire's digital sum, and its longest run | window of 6; longest run 5 (the 8b/10b (0,4) guarantee) |
| control, on the chip: the same program with the disparity bits left out of its tables | wrong line, digital sum runs away (window > 20): the balance is the disparity logic, not luck |

**What it shows.** The chip emits a genuine SerDes physical-coding-sublayer stream, self-clocking and DC-balanced, with no dedicated hardware: ordinary bit- and byte-engines and a few tables. The wire equals the Python codec bit for bit. The control (disparity ignored) is badly unbalanced, so the running-disparity logic is doing the work.

**Corrected Dec 29 2026.** The first text called the codec independent and said the chip would work with real 8b/10b silicon. Neither was shown: the chip's tables come from that codec, so an error in the transcribed tables would not show as a difference. Since then an outside codec has confirmed the tables and read the chip's line (Dec 30); no real 8b/10b hardware has. The first control was worked out in Python and never ran on the chip.

**Corrected Dec 31 2026 (idea 100).** The program kept its variables on its own first four instructions, because it set a pointer in register 0. It did no harm in 256 messages in a row, by luck. They have words of their own now.

Limits: RTL simulation; 7.5 Mbit/s on an ordinary pin, far below PCIe, SATA or Gigabit Ethernet, so it is their code and not their link; one comma at the start and no other control symbols; build-then-stream (the symbols are built in SRAM then streamed, so a bounded block per run, not yet an endless live stream); the device-player engine is borrowed as the streamer while sending; the receiver (10b->8b, comma word-alignment, disparity check and recovery after a bit slip) is idea 79. No first claimed: 8b/10b is a 1983 standard and SerDes PCS blocks are everywhere; what is ours is doing it in this emulator's firmware.

**Credit.** 8b/10b: Widmer & Franaszek, IBM 1983 (the tables are the ANSI/IEEE standard's). Tiny Tapeout 26 "PCS Lite: Asynchronous 8b10b SerDes" for the nudge. No code borrowed.

## One wrong clock edge on the JTAG port (Dec 30 2026): keep, tests only, no chip fault, 78-tapglitch.patch

**Question.** Idea 76 lost or doubled one clock edge on the SWD port. The same for our JTAG target (`test/test_jtag.py`): does it find its way back, does it follow the standard meanwhile, and what is left in a register that was being written? Files: `verify/openocd/tapglitch.py`, `test_tapglitch.py` (10 tests, 20 s, no OpenOCD).

| on the Verilog | result |
|---|---|
| an edge lost or doubled at each of the 21 steps of a register write: TDO beside the Python model of the standard | the same at every clock, 42 of 42 |
| then five ones on TMS and a read of the ID | right, 42 of 42 |
| five ones from each of the 16 states | 16 of 16 |
| control: four ones | 10 of 16; the other six are CAPTURE, SHIFT and PAUSE |
| the reset itself loses an edge, in the middle of a shift | five ones 0 of 5, six ones 6 of 6 |
| a write broken off after 0 to 15 bits, then the usual reset | a broken value in the register, 15 of 16 |
| a second clock pulse of 3 clocks (50 ns) or more | a full edge |
| a second pulse of 1 or 2 clocks | an edge too, but sometimes with TMS and TDI of the next step |

**The reset writes.** The way from SHIFT-DR to RESET leads through UPDATE-DR, and there is no other way out. So five ones in the middle of a write don't throw the half-shifted value away, they put it into the register. That is IEEE 1149.1, and the model does the same; a chip with a TRST pin can avoid it. After any accident a probe should therefore write its registers again.

**What the probe can notice.** JTAG has no check of its own. On the model, with 500 random pairs of values (21,000 accidents), 14,186 left a wrong value. In 1,212 of those (8.5 %) the bits that came back during the write looked right, so only reading the register again would show it. The chip leaves the same value and the same answer as the model in the 42 cases above.

**Dropped.** Sending the value twice in the same scan, so that the second one pushes out a damaged first one: just as many wrong values, because an accident then hits the second one.

**Very short pulses.** The chip needs TMS and TDI to stay for about three clocks after the rising edge. With a pulse of one clock and the levels changing right after it, 7 of 21 edges took a level of the next step. That is a hold time of 50 ns, which a probe that changes its lines at the falling edge keeps easily.

**A slip of our own.** The first version of the judge said the probe always notices. It compared with the wrong old value; a run without any accident showed it, and is now a test.

Limits: simulation, one accident at a time, one register of 16 bits, 200 kHz, the target of `test/` and not the port of idea 34. The 8.5 % depends on the values and the length.

**Credit.** The state machine is IEEE 1149.1's; that a reset by TMS passes UPDATE is a consequence of it, not our discovery. No code borrowed.

## The chip receives 8b/10b by program alone (Dec 30 2026): works in simulation, firmware only, 79-listen.patch

**Idea.** The other half of idea 77. One wire carries 8b/10b, with no clock beside it and nothing that says where a symbol begins. The chip follows the line's own edges, finds the comma, cuts the line into symbols and decodes them, without end and without a computer. Real receivers do this in special circuits. Files: `verify/serdes/listen.py`, `test_listen.py`.

**How.** Two engines sample the line, and every edge restarts their tick (half mode, two ticks a bit), so a sample always falls a quarter or three quarters into a bit, whatever phase they began with. One looks for the comma at every bit: the reflex table compares at a fixed count of received bits, and as this engine never hands a word over, its count stays at 31, so the table compares every time. It raises uo1; the other engine sees that and begins a new word where the comma's symbol ends. The byte-engine needs two look-ups for a symbol, 6 bits to 5 and 4 bits to 3; each entry also names the next table, so the running disparity, control symbols and wrong symbols cost nothing extra. A third engine sends the result out on two pins: byte, control, wrong. 21 words of byte-engine program and 288 of tables, 20 words in the three engines, one engine free.

**Judge.** A strict listener in Python that knows only the encoder, and a model of the whole receiver, garbage included. The chip must send exactly the model's words (for a symbol marked wrong the byte doesn't count). encdec8b10b from PyPI agrees about all twelve control symbols too.

| 5 Mbit/s, on the Verilog, 60 symbols a run | the chip sends exactly what the model does |
|---|---|
| a clean line from any phase | 60 of 60 |
| the sender's clock 2 or 3 % slower or faster | 240 of 240 |
| 4 % slower, 4 % faster | 60 of 60, 20 of 60 |
| every edge moved by up to 1 clock (17 ns), up to 1.5 clocks | 60 of 60, 8 of 60 |
| a bit lost, a bit added | 150 of 150, 150 of 150 |
| five bits turned over | 300 of 300 |
| the sender of idea 77 on another chip, its very levels | all 60 bytes |
| control: a chip that looks for the comma only once | a clean line right, wrong after one lost bit |

**What a lost bit costs.** With a comma every 16 symbols, 2,000 accidents on the model: up to the next comma 6,445 symbols are marked wrong and 10,311 are wrong without a mark. 8b/10b is a line code and not a checksum, so a message needs its own. After the comma nothing is wrong without a mark, but 1,206 right symbols are marked: the comma was spent on finding the place, so its disparity is missing from the count.

**Found on the way.** The first program for cutting overlooked a second comma five bits after the first, 2 of 150 damaged streams. Only damage can make that; repaired, with a test. The line that says "comma" must rest low, or the cutter clears itself for ever.

Limits: simulation; 5 Mbit/s, because the byte-engine needs about 114 clocks for a symbol (the sender does 7.5); K28.7 is not used, as it can look like a comma in the wrong place; one good comma is believed at once, a real receiver waits for several; no real 8b/10b hardware tried.

**Credit.** Widmer & Franaszek, IBM 1983; Tiny Tapeout 26 "PCS Lite: Asynchronous 8b10b SerDes" for the nudge; Ola Groettvik's encdec8b10b as outside judge. No code borrowed.

## Three at one register at once: is there an order that makes sense? (Dec 30 2026): kept, tests, and a chip fault found, 80-order.patch

**Idea.** The host, the byte-engine and the bit-engines share queues, flags and run bits. Databases have the same trouble with many users at once, and are tested with one question: is there *some* order, one operation after the other, that explains every answer? (Linearizability, Herlihy and Wing 1990; Jepsen asks it of real databases.) The nudge was Google's paper on hangs that only show when two state machines meet at an unlucky moment. Files: `verify/order/`.

**How.** The host and a random byte-engine program do 15 kinds of operations on shared things (give and take words, read levels, clear flags, ring the doorbell, start and stop engines, halt), while two bit-engines pass words on. The byte-engine writes down the chip's own timer before each operation, so nothing is read from inside the chip and the method would work on silicon. The rules say only what one operation does alone. A search then looks for an order. One of the host's operations can also be slid through consecutive clocks, so that it meets on the same clock whatever is near.

**The fault.** If the host starts the byte-engine on the very clock on which its HALT is reported, the start wins in the run bit, but the byte-engine's own flip-flop `hlt` never sees the run bit fall and stays set. The chip then says that it runs and does nothing; further starts do not wake it, only a stop or a reset. Neither "halt, then start" nor "start, then halt" ends like that. One clock out of 500 positions tried, and the same in every version tried: merged v0.1, half-clock, the three combined chips, paired VLIW. The proofs "Verilog equals golden model" could not see it, because the model has the same rule.

**A second fault beside it, found the same evening by another thread of the project with this one in hand:** a start *with reset* (0x500), written one clock earlier, on the clock on which HALT executes, is lost: the reset comes together with the report of the halt, which then takes the run bit away. The chip stands still, and at least says so. Seen on one clock of 400 on merged v0.1, half-clock and the combined chip. The rules here could not see it, because they never draw a reset.

**Way around both, no chip change:** write a stop (0x200) and then the start (0x100). At 110 positions around the halt none goes dead. As far as I have read them, none of our programs starts a byte-engine that may be halting at that moment.

**Repair.** The flip-flop `hlt` is not needed: `halted`, there for one clock, covers the one clock that counts. Five lines, one flip-flop fewer; and one line in `project.v` for the second fault, so that a halt does not take the run bit away on the clock of a reset (`REPAIR` in `order.py`; not put into the chip). Proved with z3 for all states, for the first repair: old and repaired byte-engine are the same for ever unless a start meets the halt; the old one stays dead for ever; the repaired one always goes on. 120 fresh made-up protocols: the same results as merged v0.1 on every one (111 right both), and again with both repairs on 100 others. The suites crowd, never, serdes and openocd pass on it. On the combined chip the same change cures the sweep; the proof was made for v0.1 only.

**Nothing else found by the rules.** On the chip as it is, 1,200 random runs and 1,296 slid ones have an order. None of these random runs met the halt fault, it takes a sweep aimed at the halt, so random runs alone say little about one-clock faults.

**Controls.** Four planted faults, all found: a word lost when another leaves the queue on the same clock (2 of 100 positions), an IRQ wiped out by a write to another flag (1 of 160), reading ahead that empties a queue, a byte-engine that ignores that the host has the bus.

**Mistakes on the way.** At first the rules let an engine sleep as long as it liked. That excused the lost word ("the queue must have been full") and two of the four planted faults were missed. Now they know how fast an engine is. And an event lost on the very clock on which somebody clears it can not be found this way, and is no fault by this measure: "event, then clear" explains it.

**Limits.** Simulation; two of the four bit-engines, three small programs; not the checksum units, reflex table or timer.

## Two chips agree on the exact moment, whatever the cable (Dec 30 2026): works in simulation, firmware only, 81-moment.patch

**Idea.** Two chips sit at the two ends of a cable. Their crystals differ, and nobody has measured the cable. Still both are to do something at the same moment. Each chip beats: a pulse about every 170 µs, with 16 bits of data behind it, one wire each way. Each counts how many clocks after its own beat the other's arrives. If the slave is late, it hears the master too early and the master hears the slave too late; the cable adds the same to both counts. So the counts are equal exactly when the beats are. The chips tell each other their counts in the data, and the slave makes its rounds a little longer or shorter until they are. The cable's length comes out as well. Files: `verify/moment/`.

**Not new:** two-way time transfer is old, and IEEE 1588, White Rabbit (CERN) and DTP (SIGCOMM 2016) do it with special circuits, to well under a nanosecond in White Rabbit's case. Here it is a program on ordinary pins with a 16.7 ns clock. No first claimed, no code borrowed.

**How.** One engine is the metronome; the fraction of its divider makes a round longer in steps of half a clock. One looks at the other wire on each of 64 clocks after the beat, one reads the data, one is a bell that strikes on a numbered beat. The byte-engine counts, steers and learns what the crystal does wrong; 221 of 512 words. All four engines are used.

**Results,** final program, seeds it had never seen; each pair with crystals off by up to 100 ppm each and up to 100 m of cable each way (5 ns a metre). Distance between the two beats, from 20 to 40 ms after the start:

| | pairs | worst, middle pair | worst of all | average |
|---|---|---|---|---|
| clean | 24 | 20 ns | 29 ns | 0 to 2 ns |
| edges jitter by 10 ns (sigma) | 10 | 30 ns | 36 ns | -2 to 1 ns |
| a stray spike of 50 to 300 ns every ms on each wire | 24 | 24 ns | 114 ns | -2 to 1 ns |

The bell struck on the same beat at both ends in 24, 10 and 23 of them. Cable felt: within 3 m. Pulled for 20 ms: the slave goes on alone and is 14 to 691 ns away by then, and under 30 ns again after it is put back, 12 of 12. Another master at another moment put in its place: found again 40 of 40.

**Control.** A slave that wants the other beat at a fixed count and does not ask how far it came: 9 of 10 settle with an error of the cable's delay less 509 ns, so each nanosecond of cable is a nanosecond of error; the tenth had not settled.

**The limit of the method.** If the way back is longer than the way there, half of the difference stays (100 ns there and 300 back: 99 ns). No program at the ends can know that.

**Mistakes on the way,** all in the program, each found by a harder test: words from the beat before were taken for new ones; the two ends could agree half a round apart, each taking a data bit of the other for its beat, and then for two of 40 phases again, because the other's word came just when old words are thrown away; one spike could make the slave begin again or change its beat's number. Now whoever has the beat believes nothing wild that it hears only once.

**Limits.** Simulation; steady delays on the wires, no real cable, no temperature. The bell's number counts to 32 beats (5.5 ms). No engine is left for another protocol at the same time, and made-up protocols have no place in this one.

## Two things at once must do what they do one after the other (Dec 30 2026): kept, a proof; it finds both halt faults by itself, 82-atonce.patch

**Idea.** Hardware written in Bluespec obeys one rule by construction: whatever happens on one clock could also have happened one thing at a time (Hoe and Arvind; also Kôika, PLDI 2020). Verilog promises nothing of the kind, and the two halt faults of idea 80 broke just this rule. So the rule is now asked of our Verilog: let anybody write, read, start or stop on the very clock on which an instruction does its work. In every register alike, the result must be that of "first this, then that" or of "first that, then this". No expected values are written down and no model is used; the chip is compared with itself, by z3, for every state. The golden model could not have helped: it had the same two faults. Files: `verify/atonce/`. No code borrowed, no first claimed.

**The bit-engine with its queues, and the checksum units:** one clock, any registers, any instruction, any pins, any register written or read, a start or stop, and five pairs of these with the instruction. Always explained by an order. So a flag raised while another is cleared, a word that comes while one goes, a new polynomial in the middle of a byte are proved, not sampled.

**The byte-engine** needs several clocks for an instruction. It is run for 16 clocks from any registers with any instruction, and the host writes a start, stop or reset (all seven mixes) on each of the first 11. "One after the other" here means with a long pause between. 1,232 questions, 25 s on four cores. Two are left: HALT with 0x100 on clock 4, and HALT with 0x500 on clock 3. These are the two faults of idea 80, one of which that idea had missed; nothing pointed to them here. With the repair of 80b nothing is left.

**A small new thing.** A program that writes its OWN start bit (bit 8 of G_CTRL, useless, since it runs) can undo a stop from the host, because a stopped byte-engine still finishes its instruction. Seen in the proof and on the running simulation. In the same way its own stop bit can take away a restart. The programs in this repository that write G_CTRL leave both bits alone, as far as a text search shows. Rule for programs: end with `halt`, never write bits 8 and 9.

**Controls.** Eight planted faults, each wrong on a single clock of a single meeting: all found. With one of the two orders alone allowed, whichever it is, the good chip fails, so the rule is not empty.

**Other versions.** Merged v0.1, half-clock and paired VLIW: the same two and nothing else (there for HALT, loads and stores only). The three combined chips: bit-engines and checksum units clean; their faster byte-engine works differently and has not been asked yet.

**Limits.** One engine, one unit or the byte-engine at a time. The timer stands still in the proof, and a program that reads whether it runs is left out: both can tell which came first. Two writes on neighbouring clocks may count in either order, since only two different writers can make them and neither can know of the other. On the half-clock chip the last half clock of the pin is not compared. That the rule holds says nothing about whether each thing alone is right; that is what the other proofs are for.

## Hold a phone to the chip and it says what the device said (Dec 30 2026): works in simulation, firmware only, 83-nfc.patch

**Idea.** The chip listens to a device whose protocol it was taught, and at the same time plays an NFC tag. In the tag lies a web address, and behind its # the last message of the device. Phones read such tags by themselves: iPhones from the XS on, by Apple's page, and Android phones with NFC. No app, no computer, no display. A small page (`said.html`) shows the words; a browser does not send the part behind the # to any server. Files: `verify/nfc/`.

**Not new:** an ATtiny84 has played such a tag in software with 4 resistors, 3 capacitors, a diode and a coil, and a Lumia phone read it ([SimpleNFC](https://github.com/Nonannet/simple-nfc), [Hackaday 2013](https://hackaday.com/2013/11/14/a-diy-nfc-tag)). That is also how it would be wired here. New to us is that the same chip listens to an unknown device meanwhile. No first claimed, no code borrowed.

**How.** One pin sees the reader's field through the diode, one loads the coil. One engine looks at the field four times a bit and starts its clock again at every edge; the byte-engine turns the pauses into bytes. Another engine answers, 16 cells a bit. The first cell must come at a fixed moment after the reader's last pause, which depends on the last bit; the engine waits for that moment itself (15 words), so the byte-engine may be late and nothing shifts. Number of 7 bytes, choosing in two steps, checksum, sleep and wake, READ. 465 to 503 of 512 words (485 to 512 since the repairs of ideas 84, 86 and 88), 3 engines, and the last one since idea 86.

**Results.** The other side is a strict reader written from the standard, with its own crystal (up to 100 ppm off), edges that shake by 20 ns, the shortest pause it may make between questions, and a detector that takes half of the chip's own load for pauses.
- Made-up protocols: the phone is told the last message, 215 of 215, each device beginning at a random moment within the chip's clock. Five more were refused beforehand, all with pulses of 45 to 81 ns: the proof of `hear/` says that a message of theirs could be misheard. (Corrected Dec 30, 83b-two-wires.patch: we first wrote 60 of 60. Another thread ran it with seeds of its own and got 58 of 60, with one wrong bit in two fast devices with two data wires. The listener is repaired, both are right now, and nothing is played any more that the proof refuses.)
- A device that speaks about once a millisecond without end while the phone comes and goes: 12 of 12, 47 different messages seen, never one that is half old and half new.
- Answers begin 94 to 249 ns after their moment, and always at the earliest one that the standard has (91 µs after the question). We take 0 to 400 ns as allowed, from memory of the standard; its text could not be checked for that number.
- The field's pauses may look 1.4 to 4.6 µs long to the pin (2.1 to 3.0 on the air), and it may hear none, half or all of its own load. 400 random pauses before the phone comes: 4 of 4 read.
- Silent where a tag must be: wrong checksum, wrong parity, unknown command, page that is not there, not chosen, another card chosen, asleep.
- The same tests pass on merged v0.1.

**Controls.** An answer that ignores the last bit, one that comes two ticks early, one two ticks late: refused. A tag that takes a new message at once, also between two questions: the phone gets a mixture. sigrok's Miller decoder reads the model reader's signal, so that half has an outside judge. The answer's half has none, only our reading of the standard.

**Mistakes on the way.** At first answers came -16 to 104 ns from their moment, and 7 of 56 were too early for the strict reader; moved to the middle. The tag answered a first call while it was already chosen, which a real one does not.

**Limits.** No coil, no phone, no field: only the digital side is simulated. The delay of a real detector must be measured and taken off (`x 143` in the answer's program and the delay beside it). The chip needs its own power. Two tags on one phone are not sorted out: it does not answer the question with part of a number that a reader asks then. At most six words of a message (eight before idea 86). The phone must be able to open the page; without network it shows only the address, which holds the message too.

## Can a phone, the field or the device break the tag? (Dec 30 2026): one fault found and repaired, the rest proved, 84-tag-rules.patch

**Question.** Idea 83 plays an NFC tag while it listens to an unknown device. Everything that comes in there comes from strangers: a reader, a noisy field, a device. The proof of idea 59 is asked for it: whatever comes, does the program ever write, read or jump where it must not? And beside it: what if people behave like people?

**A fault, found while writing down what the program waits for.** The answer must begin at a fixed moment after the end of the reader's last pause. If the phone is pulled away in the 80 µs between its question and the answer, that end never comes. The answering engine waited for it, and the byte-engine waited for the engine: deaf to the device until the next phone, which was then told an old message. Tried with 38 random devices, pulled 1 to 95 µs after a question: right 12 times, an old message 26 times.

**Repair** (7 words, 510 of 512 at most). While it waits, the byte-engine looks at the field: eight looks in a row without one, about 19 µs, mean that the reader is gone. Then it starts the answering engine anew at a place where that throws the answer away. The same 38: all right, and 38 more, pulled at any moment of the reading: all right. A device that never stops: 4 of 4.

**The proof** (`harmless/tag_rules.py`, 2 s for each length of message). The program is cut at its ten loops, with a statement at each, and every path between them is followed for any value from outside (any field, any question, any word of a device, at any time). Proved for messages of 1 to 8 words (since idea 86 the tag takes at most 6, proved again), with and without starting the listener again:
- it writes only to its variables, to the place for the question, to the place for the device's words and into the figures of the web address, and there only figures from its table. The tag's number, its header and its program can't be changed from outside;
- what it says is one of the five things a tag says, or 16 bytes from a page that exists, with their checksum;
- it gives the engines only values that belong there, and jumps nowhere else.

**Controls.** Every instruction of the program left out once: 98 of 359 are refused; the others make the tag wrong but not harmful, which is not this proof's question. A question that is too long for its place, a page behind the last one, a figure that is not cut to four bits: all refused, each with an example.

**Rubbish first** (`nfc/rubbish.py`). Noise, a field that flickers or goes, commands that are cut, too long, with wrong bits, or talked into the answer, 12 ms or more of it, then a proper phone: 59 of 59 random devices, it is told the last message. The usual test on new devices: 48 of 48, 2 refused beforehand. All tests pass on merged v0.1 too.

**Not new:** loop statements are Floyd's and Hoare's, and pulling a card away early ("tearing") is a standard test for smart cards. No first claimed.

**Limits.** The proof says nothing about how long the program waits: that the two waiting loops end is shown by trying, not proved. A field that flickers for ever, never quiet for 85 µs and never gone for 19, keeps the answer waiting as long as it lasts. No coil and no phone.

## Eight devices on one wire that can't hear each other, and every message arrives (Dec 30 2026): works in simulation, firmware only, 85-shout.patch

**Idea.** Sensors that share a wire need an address and somebody who asks, or they must listen before they talk. Here nobody asks and nobody listens: every sender has one output pin and shouts whenever it likes. Clocks differ, nobody knows when the others began, packets collide all the time. Still every message is certain to arrive, and that is proved, not hoped for.

**How.** Every message is shouted eight times. Each sender pauses for a time of its own between two shouts, and the times are chosen so that any two senders spoil at most one of each other's eight shouts. Seven others spoil at most seven, so one is left. For clocks up to 0.1 % off, a small search (`verify/shout/periods.py`) finds rounds of 2.4 to 4.0 ms, so a message is there 32 ms after its first shout at the latest. Fewer devices are faster: four need 5.4 ms, two 0.9 ms.

**Not new:** that this can be done has been known for radio since Massey and Mathys, "The collision channel without feedback" (1985), and many since have looked for good patterns. New to us is doing it on a plain wire, behind unknown devices. No first claimed.

**On the chip** (`verify/shout/`). A sender hears its own device in whatever protocol it was taught (`teach/`), makes a packet (number of the chip, number of the message, four words, checksum) and shouts it at 1.5 Mbit/s on an open-drain pin: two engines and the byte-engine, and a third engine since idea 86. A bit begins with the wire going down, so a listener needs no clock. The collector is a ninth chip: one engine turns every silence of two bits into a mark of sixteen ones, and the byte-engine takes only what is exactly one packet between two marks, with a right checksum and not yet known.

**The guarantee** is checked in whole numbers for every pair, every distance between two shouts, and clocks that wander within the limit. 60,000 random pairs of senders agree. Rounds that differ too little are refused, and there trying does find two spoilt shouts.

**Results** (simulation, new seeds):
- *The meanest moments.* Seven others begin so that each spoils another shout: 28 of 28 messages arrive, each time by exactly one shout of eight.
- *Controls.* The same with seven shouts: 0 of 28. Eight shouts and equal pauses: 0 of 28.
- *Everything on the Verilog*, eight chips with eight made-up devices and a ninth that listens: 64 of 64 messages, none wrong, none twice. On merged v0.1: 48 of 48.
- A device that talks faster than the wire can carry: messages in between are left out, never mixed, and the last one always arrives.

**Mistakes on the way.** The collector first looked at a bit too early for a slowly rising wire; then, set by a sweep with whole clocks, too late for a fast one. Now its engine runs at full speed and any edge up to 80 ns is right. `cmpi r, -1` compares with 255, not with 65,535. And one message in the first 144 came with a wrong bit, which our count called missing: the simulated device put two almost simultaneous edges in the wrong order. The chip had heard it right; that bench is repaired, wrong contents are counted, and the numbers above are from after that.

**Limits.** No real wire. A sender that breaks and holds the wire down silences all, as on any open-drain bus. At most 17 % of the wire's time is used, that is the price. The guarantee begins where a sender has understood its device (`hear/` says for which that is certain). It is for up to eight senders that keep their rounds; a ninth, or a clock off by more, ends it. A checksum of 16 bits can be wrong by chance.

## A device pulled out in the middle of a word (Dec 30 2026): two weaknesses in our programs found and repaired, 86-broken-off.patch

**Question.** Idea 84 taught us to write down what a program waits for and to ask what happens if it never comes. Every program of ours that listens to an unknown device waits for the rest of a message. So: a device begins to speak, its plug is pulled (or it starts anew), and 3 ms later it is back and speaks properly. Is it understood?

**No.** The listeners count bits and words, and nobody ever looked whether a message was finished. After one accident the rest was taken from the next message, and from then on everything was shifted, for ever. Of 30 fresh devices 16 were never understood again by the NFC tag (83) and the shouting sender (85), and 13 by the singing chip (62). The chip itself is fine, and all our earlier tests were passed: none of them pulled a plug.

**Repair** (`teach/silence.py`). A spare engine watches one of the device's wires and puts a lane up when it has been at rest for 137 µs, longer than any pause within a message. The byte-engine looks when nothing new has come: if there are bits or words of an unfinished message *and* it is silent, it throws them away and starts the listener anew.

**The order of the two questions matters.** Our first version asked for silence first and for something unfinished second. If a good message begins just in between, its first bit looks like the rest of an old one, and it is thrown away: 17 of 840 good messages (NFC) and 49 of 840 (shout). Asked the other way round: 0 of 840. The wrong order is kept as a control.

**A second weakness, found by fresh devices.** Two slow pulse-distance devices were still lost. Pulled out just before the very last pulse, *nothing* is unfinished: all bits are there. But the listener waited for the end of that last pulse, took it from the next message, and was one behind from then on. Now it waits by the clock instead, long enough for the longest last pulse and short enough for the next message (`teach/lesson.py`, so ideas 58 to 85 all have it). The proof of idea 61 refused our first two versions, which waited too long or not long enough, and accepts this one. About one slow device of twenty has no such moment, because its next message may begin before its longest pause is over; there the old way stays, and with it the weakness.

**Results** (Verilog, devices of all kinds with pulses from 40 ns to 4 µs, broken off at any edge, back after 3 ms, then five messages):

| | NFC tag (83) | shout (85) | sing (62) |
|---|---|---|---|
| before: right from the first message on | 13 of 30 | 13 of 30 | 16 of 30 |
| before: never again | 16 | 16 | 13 |
| repaired, other fresh devices | 60 of 60 | 60 of 60 | 60 of 60 |
| slow pulse-distance devices, pulled out just before the last pulse | 86 of 86 | 86 of 86 | 86 of 86 |
| nobody pulls a plug, pauses of any length, 840 messages | none wrong | none wrong | none wrong |
| merged v0.1, repaired | 20 of 20 | 20 of 20 | 20 of 20 |

The proofs of ideas 59 and 65 hold again for the changed programs, and so do the tests of all twelve directories that use the changed listener. The prover on slow pulse-distance devices, old listener and new: 36 proved with both, 21 undecided with both in the time given, none that only the old one could hear; the four refused ones that we met are refused with both.

**What it cost.** 10 to 20 words of program. The NFC tag and the singing chip are full now (up to 512 of 512). The NFC tag takes messages of at most six words, not eight, and has no engine free any more; the other two have one. The singing chip had no time for the question between two samples: with it every sound was 25 clocks too long, which its clock-by-clock test found at once. So while it sings it asks only when its queue of sound is full, for then there is time.

**Corrected Dec 30, 86b-while-it-sings.patch.** At first the singing chip asked only between two tones, up to a third of a second apart, and we had tried the accident only before its first song. Another thread ran it with seeds of its own, let the device come back after 3 ms in the middle of a song, and 6 of 12 devices were wrong in all five messages that followed. Repeated here: 6 of 14 right. Now 28 of 28, 0.1 s into the song, and 14 of 14 at 0.4 s. The sound of a quiet device is still exact, clock by clock, and ggwave reads the songs.

**Limits.**
- A device that is back sooner than 137 µs may be misunderstood until it pauses for that long.
- A device with several words a message that speaks without any pause (12,000 messages a second) makes the song about 3 % slower; it did so before.
- On the way we heard whole songs again while the device goes on talking, at the fastest speed: ggwave took the first of two songs for something else in 2 of 4 cases, byte for byte the same with the programs from before idea 86. In idea 62 it was 1 of 8, so our advice for the slowest speed there stands.
- The words of the broken-off message that were already complete are still in the singing chip's text.
- After a real accident there are about ten clocks between the question and the new start; a message that begins just then is lost.
- Not repaired: idea 58 and those that build on it (68, 72, 74). They should be safe if the device teaches them again when it is plugged in, as it is meant to; one that is only cut off and comes back without its lesson is misread there.

**Not new:** forgetting a half message after silence is as old as Modbus RTU, which calls it a frame timeout. No first claimed. New here is only that we had not asked.

## Any old monitor shows what an unknown device says (Dec 30 2026): works in simulation, firmware only, 87-screen.patch

**Idea.** The chip listens to a device whose protocol it was taught and draws what it hears on a monitor with a VGA socket: the last seven messages, the newest one inverted at the bottom, 60 pictures a second. No computer, no display controller, no picture memory: a picture has 38 KB, the program and its data have 1 KB together. After sound (62) and a phone (83) this is the third way to see what the chip hears, and the only one that shows it live. Files: `verify/screen/`.

![A picture as the strict monitor takes it from the pins](screen/picture.png)

**How.** A picture of 640 x 480 points is 525 lines of 31.78 µs. One engine makes the two pulses that keep the monitor in step and wants one word for every 15 lines. One waits for the picture's beginning and shifts out the points of the letters. The byte-engine draws while the beam runs: as each strip of the letters goes out four times, it works out the next one from the device's words and a table of the 16 figures. The other two engines listen to the device and notice when it is silent (idea 86). 370 to 468 of 512 words, all four engines. The pins are those of the usual VGA board for Tiny Tapeout chips (Tiny VGA Pmod, on uio), the device is at ui0 to ui2.

**Never half a message.** A message gets a place of its own while it comes in, and between two pictures the places are swapped. If more than one message comes within a picture (17 ms), only the last one is shown; nobody could read the others.

**The monitor** (`screen/monitor.py`) is strict. It gets nothing but the changes of the pins: every line within 0.5 % of the standard and all of them alike, both pulses as long as they must be and on the same edge, exactly 525 lines, black outside the picture. Then it looks at the colours 25.175 million times a second by its own count. A reader compares every point of every letter with the drawn figures; one wrong point is a complaint.

**Results** (Verilog, made-up devices of all seven kinds with pulses of 40 ns to 4 µs, about 8 pictures each, every picture read):

| | |
|---|---|
| devices with pauses of 0.1 to 30 ms: every picture shows the last messages in order, the newest at most a picture late | 28 of 28 |
| devices that never stop (20 to 60 µs between messages): whatever is shown was said, whole and in order | 28 of 28 |
| broken off in the middle now and then, back after 3 ms | 28 of 28 |
| noise on the device's wires: the picture stays in step | 28 of 28 |
| messages of six words without a pause (longer than any made-up one) | 3 of 3 |
| merged v0.1, all four | 28 of 28 (7 devices) |

**Controls.** Lines 0.8 % too long, 510 lines instead of 525, a message written into the place that is being drawn, one wrong bit in the choice of a figure: all noticed.

**Mistakes on the way.** The first version drew 256 points in every line. A device that never stopped cost so much time that single lines came late and points were missing, a few in a picture. Now the points are as wide as the messages allow, so short messages have large letters and less to draw, and words are handed over in pairs. The monitor also complained about our own drawing of the figures, where two looked alike.

**Not new:** small terminals that show a serial line on a VGA monitor are common ([ASCII Video Terminal](https://geoffg.net/terminal.html), [chibiterm](https://hackaday.com/2016/05/13/chibiterm-is-a-tiny-low-cost-vga-terminal)), and many Tiny Tapeout chips draw on VGA with hardware made for it. New to us is that a protocol chip without any picture hardware does it by program beside listening to a protocol that it was taught. No first claimed, no code borrowed.

**Limits.** Simulation, no real monitor. The timing is from the usual tables, not from the standard's text. The chip's pins need the resistors of such a board. Seven or eight words a message only with pauses between them; without any, the picture breaks up. A listener that counts time (NRZ, Manchester, asynchronous) takes the rest of a broken-off message for bits, so such a message may appear once with a wrong end. A stored bit that turns over can shift the picture until the chip is loaded again. Lessons come from a host here, not from the device.

## How soon may a device speak again? Worked out from the machine code (Dec 30 2026): two faults found and repaired, 88-soon.patch

**Idea.** The proofs of ideas 59 and 84 say that a program never does anything wrong, for every message at every moment. They say nothing about time, and the last faults we found (86, 87) were all about time. Aircraft makers have the longest time that a program can need worked out from its machine code, and don't trust a stopwatch ([worst-case execution time](https://en.wikipedia.org/wiki/Worst-case_execution_time), tools such as aiT). On a processor with caches that is hard. Our byte-engine has none: every instruction takes 5 clocks, a store 6, a load 8. (Until idea 98 we had written 4 and 6 here, and had forgotten the clocks that a talking host takes. The numbers under "now" are corrected, those under "before" are still about a third too small.) So the number can be had exactly, and `verify/soon/soon.py` is a small file.

**The question.** A device has said something. How long must it pause before it may speak again, whatever the chip is doing at that moment? The words of a message wait in the listening engine's queue. The program may just have looked and seen nothing, or be deep in some other work. `soon.py` first collects every state in which the program can be, then takes the longest way from each of them until all words are taken and the listener is started again.

| | before | now |
|---|---|---|
| chip that sings to a phone (62), 1 to 4 words a message | 87 to 240 µs | 38 to 44 µs |
| NFC tag (83) | 174 to 392 µs (at most) | 69 to 87 µs |
| shouting chip (85) | the same program | 15 to 53 µs |
| monitor (87) | the same program | 16 to 41 µs |

**Two faults.** Our own tests had used pauses of 20 µs. They passed, because the bad moments are rare and nobody had aimed at them. So `pause.py` keeps the whole state of the simulated chip every few µs while it is at its busiest, and lets a device say two messages from each of these states on:

- *The singing chip* works out its song's checksum and tones for up to 100 µs without looking at the device.
- *The tag* waits up to 90 µs for the moment of its answer, with its queue full, and does not look at the device either.

A listener that must be started again after each message then misses the beginning of the next one, and with it understands everything wrong until the device pauses for 137 µs (idea 86). Five fresh made-up devices with such listeners, 20 µs of pause, wrong of all moments:

| device | singing, before | now | tag, before | now |
|---|---|---|---|---|
| 15 | 8 of 105 | 1 | 4 of 75 | 1 |
| 22 | 130 of 228 | 0 | 70 of 75 | 1 |
| 50 | 8 of 146 | 0 | 2 of 72 | 0 |
| 57 | 9 of 225 | 0 | 1 of 76 | 0 |
| 92 | 14 of 126 | 2 | 7 of 73 | 1 |

With the pause that `soon.py` works out: **0 wrong of 1,203 moments**. The few that are still wrong at 20 µs are what the number says: 20 µs is less than it.

**Repair, without a word more.** Both programs look at the device inside the places where they used to wait or work, and take everything that waits at once. The singing chip got the instructions back by multiplying by 2 and 3 with a shift, the tag by leaving out comparisons with zero after a load, which sets the flags anyway: 508 to 511 words, and 485 to 512. Both proofs (59 and 84) were done again and hold. The song is the same, only the pause before its last tones is about 40 µs long instead of 30, once.

**A hole in the calculation itself.** The first version let the program start only from states in which no word had ever come, so everything that it does just after a message was missing. A test with an example worked out by hand showed it. The numbers above are from the repaired version; it changed them by at most 22 clocks, and now every single instruction of all four programs is among the states.

**Controls.** Without the look in one of the two repaired places 20 µs are not enough. A loop that never ends, and one of which nobody said how often it can run, are refused.

**A mistake in our bench:** a message that ends in zeros has its last edge long before its end. "20 µs after the last edge" could be in the middle of it. `pause.py` counts from the end.

**Tests of idea 86.** All pass again except one control, which needed other devices: with the wrong order of its two questions the tag still spoils good messages (28 of 1,500), but by chance none of the five devices in that test any more. It now takes the first of ten that shows it.

**Limits.** How often a loop runs without a look must be written down by hand (`programs()`), for 10 loops in four programs. Every branch may go both ways, so the number can be larger than the truth. The number is for messages that fit into the queue of four words, as all our made-up ones do. Not asked yet: the lamp (72), the phone (64), the cable (54) and the others. The merged v0.1 has the same byte-engine; tried there with two devices and the four programs, every moment right.

**Not new:** worst-case execution time is a field of its own since the 1980s. New to us; no first claimed.

## The chip sees the shape of the signal (Dec 30 2026): works in simulation, firmware and four cheap parts, 89-scope.patch and 89b-scope.patch

**Idea.** A protocol chip sees zeros and ones. When a device doesn't answer, the reason is often in between: a pull-up resistor that is too weak, a device that runs on 1.8 V, two outputs that fight for a wire. People then fetch an oscilloscope. Here the chip is one. Files: `verify/scope/`.

![Four wires as the chip sees them](scope/picture.png)

**How.** An input pin only tells whether the voltage is above some level. So the level is moved. One pin gives fast pulses, a resistor and a capacitor make a steady voltage of them, and two more resistors mix it with the wire's voltage at a second input pin. The higher the steady voltage, the lower the wire's voltage at which that pin changes. For each of 47 steps the chip waits for the wire's edge, then looks 64 times, up to 60 million times a second, and lays 16 such curves on top of each other. A point that was seen sometimes but not always is where different bits differ, as in an eye diagram (the green area in the picture). The picture takes 376 words of the memory, the program 86, two of the four engines work. One picture takes about 10 ms.

**It measures itself first.** At which voltage a pin changes is different for every chip, and so are the parts. Once for a board the chip holds the wire low, then high, then switches it to and fro, and so finds its own level, its hysteresis and how slowly the mixture follows.

**The diagnosis** (`doctor.py`) is worked out on a computer from the pictures: how high, how low, how slowly it rises, and a word: fine, flat, high too low, low too high, rises slowly, rises too slowly.

**The wire** (`copper.c`) is a model of the physics, run clock by clock beside the chip's Verilog: resistors 1 to 5 % off, capacitors 20 to 30 %, pin levels between 42 and 58 % of the supply, hysteresis up to 6 %, noise, 30 to 250 pF on the wire. The program knows none of these numbers.

**Results.** Fresh made-up devices with made-up protocols (pulses of 1.5 to 12 µs) on made-up wiring, a new chip and board for every seven. The programs were frozen before this last round, and the bench is the repaired one (with the first one it had been 140 of 140, which does not count):

| | right word |
|---|---|
| 140 devices: good pull-up, good driver, pull-up too weak, nobody there, device of a lower voltage, somebody holds the wire down, somebody holds it up | 138 of 140 |
| the same on the merged v0.1 | 27 of 28 |
| control: pin levels not measured but taken for half the supply | 28 of 28, and voltages up to 0.21 of the supply off |
| control: the slow voltage gets no time to settle | 13 of 28 |

Where the device drives both levels, half of the voltages are within 0.01 to 0.02 of the supply and the worst one is 0.07 off.

The three misses are the same one: a pull-up so weak (or a wire so long) that the voltage never gets to where an ordinary pin sees a 1. No edge starts a picture then, and the answer is "high too low". That is true for what the pin sees, but it is not the reason.

**Near the line** (asked for by another reader of these results): 60 pull-ups with which the wire takes 0.3 to 1.0 of the shortest pulse to rise. What is measured can be 40 % off, so one word for each side was a guess there. Now everything between 0.45 and 0.75 is called "rises slowly". Of the 43 wires that really take 0.45 or more, 41 were called slow, one "fine" (at 0.55) and one "high too low". Of the 17 faster ones 10 were called fine, 6 "rises slowly" and one "high too low". "Rises too slowly" was never said below 0.49. 55 of 59 measurements are within -30 and +40 %, the worst is 73 % too long.

**A mistake of our bench.** The first version of these notes warned that an engine which is stopped and started takes an old edge for a new one. That is wrong: the chip always compares a pin with the clock before. The true cause of one odd point in most pictures was the bench: while the host talked to the chip, the chip's clock went on for some 500 ticks and the simulated wire's did not. 41 of 54 pictures had such a point, 0 of 54 have it since the wire goes on, and the program is simple again.

**Not new:** a comparator with a moving level and many repeated looks is how sampling oscilloscopes work, and FPGA hobbyists have built scopes from input pins and a pulsed output before; the big chips have it as "eye scan" in their fast receivers. New to us is that a chip that speaks any protocol can also say why the wire doesn't. We found nothing like it in the descriptions of the other contest entries (not all of their files were read). No first claimed, no code borrowed.

**Limits.**
- Simulation. No real board tried; the Tiny Tapeout input pins' own capacitance and hysteresis are guesses.
- The four parts pull at the wire like a resistor of about 100 kΩ. A weak pull-up of 20 kΩ or more therefore looks a bit weaker than it is.
- The chip sees an edge only from half way up, because an ordinary pin starts the picture. A wire that never gets that far has only its highest and lowest voltage measured.
- Edges faster than about 0.2 µs all look alike, so ringing on fast lines is not seen.
- A bit that is hardly ever 0 may be seen at one step only; then the picture shows it at the height of that step.
- The device has to go on talking for about a tenth of a second for all pictures.

## Does the world stand still while the host talks? (Dec 30 2026): a mistake of one bench, now looked for in all, 90-still.patch

**The occasion.** In the oscilloscope above, most pictures had one odd point. Putting `wait low`, `wait high` in the place of `wait rise` seemed to repair it, and we wrote down a reason: an engine that is stopped and started takes an old edge for a new one. The reason was wrong. The chip compares a pin with the clock before (`lane_d` in `braavos_bit_engine.v`), whether the engine runs or not, and a trace of all 752 moments at which `wait rise` went on showed 752 real edges.

The true cause was the bench. It has two hands: one moves the wires, the other is the host on SPI. While the host asked "are you ready?" the chip's clock went on for some 500 ticks and the wire's did not. The program had been "repaired" until it was right for 140 of 140 devices on a bench that was wrong. **A repair that works does not prove the reason for it.**

**Now every bench is asked** (`verify/still/`, 3 tests, 2 s). A plugin for pytest watches our tests from outside and lists each place where the host talks and
- *blind*: a pin of the chip changed meanwhile, and the bench has nothing that looks at every clock, or
- *frozen*: a wire of the device moved shortly before and shortly after, but never meanwhile.

Neither is a mistake by itself. The watcher finds two toy benches with the mistake and leaves a good one alone.

**Result.** 51 test files, 293,000 times the host talked, 56 places listed and read by hand. None has the mistake of the oscilloscope: the host talks before the test begins, after it is over, or in a pause that the bench chose, and the benches in which it talks in the middle let the world go on. (Correction, found by a teammate's AI: the last part was believed, not checked. The watcher trusts every bench that has a hook for each clock, a recorder or a clock of its own, whatever the hook does. So the result holds only for benches without one. A stricter version, run over 39 test files, listed 44 more places. All were read: no second mistake.)

**The other question: does an answer hang on how fast the host is?** `HOST=23` makes it almost five times slower. 23 test files were run that way. Tests failed in five of them:

| idea | why | what we did |
|---|---|---|
| 70, two protocols on one wire | **a real fault of the program**, see below | repaired |
| 79, receiver for 8b/10b | after some lengths of silence the symbol right behind the first comma is marked wrong too (never taken for another one). Nobody had written that down | written down, and tested for a whole symbol of starting moments |
| 48, crowd | the bus master of the bench hurried after the host's pause and broke the bus's own timing rules | bench repaired |
| 64, phone | the test counted how often an engine had looked before the sound began | both parts are started at once |
| 31, mend | the test measures a time in which the host reads twice, and a read takes 37 µs now | nothing, that is right |

**The fault in 70.** Before two chips share a wire, each looks for the level at which it sees the other one best. A chip that was switched on alone, some milliseconds before the other, took noise and the rest of its own signal for the other one in 10 of 40 cases. It stopped looking, and the other one then never found it: 2 of 24 pairs with a fast host, 3 of 24 with a slow one. Our bench had always started both within 0.4 ms. Now only one clean edge in a word counts, and only while the chip's own signal stands still. That signal moves by chance, so that the two don't stay side by side, and the level comes from six looks. A chip alone waits (40 of 40, twice as long as before), and 36 of 36 pairs find each other when one comes up to 5 ms after the other, 12 of these on the merged v0.1. At ordinary input levels the chosen level is as good as before: 46 of 48 messages arrive in the first 24 pairs, 40 of 44 with the old program. At very uneven ones (0.36 and 0.64) only about half do, as before (44 of 96, old 47 of 96); one test asked for a little more than that from four pairs, which was luck, and now asks whether looking helps. 124 words instead of 90. The chip itself is fine.

**Not asked:** tests in cocotb (one clock for everything, so this can't happen there), benches that don't use our `Board` (the two-chip ones run in one Verilog model), and whether the pauses that a bench chose are the ones a real host would choose.

## An oscilloscope on any old monitor, without a computer (Dec 30 2026): works in simulation, firmware and four cheap parts, 91-beam.patch

**Corrected Dec 31 2026 (idea 102).** The first program worked only if the memory behind it was full of zeros, as in a simulator. On a real chip the picture would have been wrong. Repaired.

**Idea.** The chip can see voltages with ordinary pins (89) and it can draw on a monitor while the beam runs (87). Together that is an oscilloscope: touch a wire with the probe and see its shape, live, on a VGA screen that nobody wants any more. Files: `verify/beam/`.

![What the monitor shows with four kinds of wiring](beam/picture.png)

**How.** The four parts are those of 89 (three resistors, a capacitor), the monitor is wired as on the usual VGA board for Tiny Tapeout chips. One engine keeps the monitor in step, one shifts out the points, one waits for the wire's edge and looks 64 times, one makes the steady voltage that moves the level. For each of 47 levels 16 curves lie on top of each other. A point is lit if the wire was above this level at least once, but not always above the next higher one. That is the curve itself. Steep edges are drawn through, and the inside of areas in which the wire is only sometimes is drawn thin. The byte-engine does all of this between two visits to the picture's queue. The picture takes 192 words, the program 314, so 506 of 512 words are used. After the program is loaded no host is needed.

**Three things a person can do.** MARK: hold the probe at the chip's own test pin and this button for a fifth of a second, and two dashed lines appear where 0 V and the supply are. The picture also moves to the middle of the screen. That is how it learns at which voltage its own pin changes, so no number of the board has to be known. If what it sees can't be the supply, or a part is cut off, it draws no lines instead of wrong ones. (A device that runs on 2.5 V is refused, one of 2.8 V would be taken for the supply.) BASE: 1, 3, 16 or 64 µs across the screen, one to four short strokes at the bottom say which. And reading: each row is 0.1 V at 3.3 V, the top of the curve is counted down from the upper line and the bottom up from the lower one, because a pin changes a little higher on the way up than on the way down.

**The judge** (`eye.py`) sees nothing but the screen. The strict monitor of 87 complains about every pulse and point that is not where the standard has it. The reader finds the lit points, demands that they lie in the grid, reads voltages and times as the manual says and names what is wrong with the wire. It knows nothing of the chip's memory.

**Results.** Fresh made-up devices with made-up protocols and wiring on the physical model of 89, a new chip and board for every seven, all with the final program:

| | named right from the screen |
|---|---|
| good pull-up, good driver, pull-up too weak, nobody there, device of a lower voltage, somebody holds the wire down, somebody holds it up | 56 of 56 |
| the same on the merged v0.1 | 14 of 14 |
| control: the slow voltage gets no time | 9 of 14 |

Voltages read from the screen are at most 0.03 of the supply off (110 of them, without the highest voltage of pull-ups that are too weak: it is never reached there). A new picture comes every 0.02 to 0.14 s.

**The picture is never late.** If a word of the picture came too late, a line would tear. The longest time between two visits, worked out from the machine code as in 88 and corrected with idea 98, is 957 clocks. A word is needed after 1,408.

**Two mistakes of the program, found by the judge.** Strokes of an old time base stayed on the screen. And on one of four boards the time base changed by itself: centring the picture asked for more than the pulses can do, the number ran over into the instruction beside it, and the engine misread the buttons. Now the centring stops at the last possible place, and a test uses pins at the limits.

**Limits.** No real board and no real monitor were tried. A picture needs about 750 rising edges, so a wire with one message every millisecond gives one or two pictures a second, and a wire without any edge is shown as a line after 8 ms at a time. What happens once is not seen, and neither is ringing or anything faster than about 0.2 µs, because of the resistors at the pin. If the pin changes far from half the supply (at 0.35 or 0.65), no dashed lines appear and other resistors are needed.

**What is known already.** Oscilloscopes with a VGA picture are a favourite project for FPGA boards, with a converter chip and a picture memory. Measuring with an input pin and a moving level is old too. A protocol chip that does both by program alone is new to us, but we don't claim to be the first.

## One of two chips loses its power and comes back (Dec 30 2026): a real fault in ANY CABLE found and repaired, 92-again.patch

**Question.** Five of our programs need two chips that work together. 90 found by luck that one of them never got going if the second chip was switched on later. So now for all of them: one end loses its power in the middle, comes back after 10 µs to 20 ms and is loaded again by its host. The other end still remembers the old conversation.

| program | what happens |
|---|---|
| 81, the same moment | both beat together again and count the same beat, 10 of 10 (at most 24 ns apart) |
| 70, two protocols on one wire | the one that comes back waits quietly, 8 of 8, whether the other one talks or not. Both hosts must begin the search for the middle again, then both find it |
| 52, never twice | always comes back by itself. Of what each end says one word at most is missing: the first after the start, or the one that was on its way. The program fills the memory, so this becomes a rule for the host: the first word after a start should be one that it can do without |
| 74, one chip teaches another | not tried: a lesson is said once and as a whole, the learner has to hear it again |
| 54, any cable | **broken, 16 of 16.** One direction stays silent for ever, or messages are missing |

**Why.** ANY CABLE counts its messages. The chip that comes back begins at 0, the other one goes on at, say, 11, and takes 0 for an old message that it already has. The chip itself is fine. As published with 54, it said "nothing may be lost" and tested every way of pulling wires, but never a chip without power.

**The repair**, in the same 512 words. A chip that has just begun says so in the header instead of a message's number. Who hears that begins to count anew too and raises HOST_IRQ, so its host knows that the last words may be missing. Room came from giving each direction four messages under way instead of eight, and from shorter code.

**The price** is speed: 0.63 Mbit/s each way with four good wires instead of 0.78. The first words also come 5 to 8 ms after the start instead of 2 to 3, because both ends must first hear each other.

**It took three versions.** The first one said "I am new" until it was heard, and the second one simplified that. The model of these rules (`meet.py`: every loss, every order, a chip that loses its power at any moment, as often as it likes) and random cables refused them in turn: with a single slow wire the two never found each other, because the answer always came too late; and a chip that had heard the other one, but was not heard itself, already took messages from its host and lost them. Now a chip talks only when it knows that it was heard, and then waits until nothing old can still be on a wire.

**Results.**

- `meet.py`: all 43,559 states are right, with one wire that works they always find each other, and nobody begins anew for nothing. The program waits as long as five steps of the model's clock; with four it is wrong. Without any one of its three other ideas, or if a chip could be loaded at once, it is wrong too. The longest life of a frame was measured in the two chips and fits.
- Random cables as in 54, one to three losses of power each: 160 of 160. On the merged v0.1 30 of 30. Control, a program that does not listen to "I am new": 0 of 4. What the one that comes back says arrives completely. Of what the other one says at most what the chips held is missing, and never anything said after HOST_IRQ.
- The tests of 54 with fresh cables: 120 of 120 (wrong wires and spikes, pulled and plugged elsewhere, cut for good).
- The proof of 59 (nothing on the wires can make the program write where it must not) and the rules of 55 beside the two chips hold for the new program, also at the start, which 55 had left out.

**A mistake of my own bench, found on the way.** The first "loss of power" only stopped the byte-engine. It then went on in the middle of the program instead of at its beginning, and a good repair looked broken. Now the bench resets the chip.

**Also repaired: the reader of 91.** Another run with fresh devices found a sound 2.2 V device that was called slow. Below 0.7 of the supply there is hardly any rise to measure, so the reader no longer names a rise time there. The chip and its program are unchanged.

**Checked again by another thread of ours** with its own seeds and judge: 0 of 16 before, 64 of 64 after. It also found that the program feeds the checksum unit too fast if the chip fetches its instructions ahead (idea 14): 1 of 16 cables wrong. A chip with that idea needs a small wait there.

**Limits.** Simulation only. A real chip without power also pulls its wires down through its protection diodes; here it lets go of them. Its host must load it again before it can say anything.

## The chip as a USB keyboard that types what an unknown device says (Dec 30 2026), firmware only, 93-typist.patch

**Idea.** Plug the chip into any computer, open any editor, and every message of a device with a protocol that nobody has heard of appears as a line of text: `096d`, Enter. No driver, no app, no serial program, also on a computer where one may not install anything. Bar code scanners do it like this ("keyboard wedge"). Joins 58 (the device's lesson makes the listener) and our low-speed USB mouse.

**Built** (`verify/typist/`), no chip change, 512 words. All four engines: USB receiver, end-of-packet detector, USB sender, and the listener. It asks for a USB transceiver, as the mouse does.

**The USB program is new, because the old one left no room.** Our mouse keeps every packet ready to send, already stuffed and with its checksum: 439 words for the smallest keyboard, without any listener. Now the descriptors are plain bytes. The engine stuffs by itself, and the checksum unit that checks what comes in makes the checksum of what goes out, while the receiver rests. USB, listener, queue and typing together need about 470 words, and the rest is a queue for 44 messages of one word or 11 of four. It also answers requests of any length as the standard says; the old program refused short ones.

**Results in simulation**, with a computer that checks every packet and bit time and asks as Linux does:

| | right |
|---|---|
| the device begins at any moment of the computer's questions (17 fresh devices, two messages 20 µs apart) | 4,667 of 4,667 moments |
| pauses: every message is a line, in order | 14 of 14 devices, 164 lines |
| it never stops: whole messages are left out, no line is wrong | 14 of 14, 363 lines |
| pulled out in the middle of a message, back 2.5 ms later | 14 of 14 |
| 3 ms of noise on its wires, then messages | 14 of 14 |
| the first two on the merged v0.1 | 1,372 of 1,372 moments, 14 of 14 devices |
| 28 situations with difficult computers (resets, lost and damaged packets, a clock 1.5 % off) | 28 of 28 |
| **a real Linux kernel** (unchanged Ubuntu 6.8 in QEMU, its USB transfers carried out on the simulated wires): the lines that a program reads from its text console | 5 of 5 devices, 44 lines |

Controls: without the part that notices a broken-off message, without letting go of a key before the same one comes again, and with a look at the device when an answer is due, the tests fail.

**Speed.** One key each time the computer asks, about every 8 ms: a word of the device takes 32 to 64 ms, and 8 ms more for Enter. That is for messages now and then, not for a stream.

**About a dozen mistakes of the program, nearly all of one kind.** The first version typed the first devices correctly and passed all 28 difficult computers. Then the device was made to begin at every moment of the computer's questions, one after the other (`moment.py`, the chip's state is kept and restored). USB wants an answer within 6.5 bit times and the receiver ready again within two, and a fast device brings four words in 2 µs. Each look at the device takes up to 4 µs, so the program now knows at each place whether there is time for one. The slowest answer is now 4.5 bit times.

**A mistake of the bench.** The pause between two messages was counted from the last edge. A message that ends like the wire at rest is longer than that (88 had said so already).

**Repaired after a check by another thread of ours (93b-frame.patch).** In a real frame the question for keys follows the keep-alive at once, and `moment.py` had never asked like that. When a fast device talked just then, the question got no answer: 15 of 108 moments, no text lost, but a computer counts that as an error. Four mistakes, all in the program, none in the chip:

- The keep-alive was seen up to 4 µs late, and then the receiver was started again although the next packet had begun, so it read the question two bits shifted. The receiver now waits for D+ to rise, which a keep-alive does not do, and is left alone after one.
- The look between the first two bytes of a packet was also taken when the first byte had been there for some time.
- 20 µs of rest was a hair too little for a listener that is started again after each message (22 of 150 moments in the worst place): one more look in a data packet.
- While a computer wakes the bus (20 ms of K) the program read ones and never looked at the device: 14 of 32 messages lost. Now it looks after each byte of ones.

The sweep now also asks right behind the keep-alive. With the repaired program, all on fresh devices: 7,858 of 7,858 moments on 12 devices, 659 of 659 on two more with the merged v0.1, five stories (the fifth: the computer sleeps and wakes up while the device talks) 50 of 50 with 635 lines, the 28 difficult computers, and three devices more with the real Linux kernel, 24 lines. The slowest answer is still 4.5 bit times, the program still 512 words, and the queue holds 40 instead of 44 messages of one word (10 instead of 11 of four). Controls with the first and the last mistake put back fail.

**The lesson.** The device was moved over every moment, but the computer always spoke in the same rhythm. If two sides are independent, both have to be moved.

**Limits.** Simulation only, no real computer, no real transceiver. Hexadecimal digits come out right on American and German keyboards, not on French ones, where digits need Shift. It types into whatever window is open. After its messages the device must rest 20 µs, and a message that was broken off is noticed after 1 to 2 ms, by the computer's keep-alive. A host has to load program and lesson first.

**What is known already.** Keyboard wedges are old, and so are small boards that turn a serial line into keys. Two other entries of this contest had a simulated USB device accepted by a Linux kernel before (we had the mouse). A protocol chip that types what a device with an unknown protocol says is new to us, but we don't claim to be the first.

## What was the program busy with when something happened outside? (Dec 30 2026), verification, 94-arrivals.patch

**Why.** The mistake of 93b hid in a sweep that looked complete: the device was moved over every moment, but the computer's keep-alive never came near. Line and branch coverage say nothing about that. So a watcher now notes, each time a wire begins to move after a rest and each time our host has read or written something, two things: **where the byte-engine's program counter stands, and which of the program's first 32 words, its variables, are 0**. What never came together is a list of tests that nobody has thought of.

**Built** (`verify/arrivals/watch.py`), a plugin for all benches: `PYTHONPATH=. python -m pytest -p arrivals.watch DIRECTORY`. It reads counter and SRAM in the memory of the running simulation, so the chip doesn't lose a clock and no program has to be changed. It finds both by itself (it halts the engine at five places and looks which number follows).

**Does it see blind spots that we know?** Yes: in the old sweep of 93 the keep-alive came once, at one place of 275. In the new one it comes 174 times.

**Two mistakes in programs of our own test suite, the chip is fine.** Both are there since the first versions, and both programs had passed every test, the mouse even a real Linux kernel:

- **USB mouse** (`test/test_usb_ls.py`). The list said: no reset ever came while a movement waited, or while the toggle was 1. In that case the waiting packet still has the number of before, and the computer takes it and the next one for repetitions and throws both away: a click or its release is lost. Repaired: a new configuration drops what waits, and the host's `send_report` looks at the toggle once more after it has handed a report over.
- **PS/2 keyboard** (`test/test_ps2.py`). The list did not show this one; the same question asked by hand did. "A is up" are two bytes, F0 and the key. If the computer reset the keyboard while both waited, the first was dropped and the second sent after the reset, which means "A is down", for ever. Repaired: a reset empties the queue. What remains: a host that writes the first byte just before that moment and the second just behind it, some ten microseconds in each reset.

**Then at any moment.** The list also said that our host touches the mouse only while the bus rests, with the program at one place of 237. In `moves.py` the host's transfers run beside the bus clock by clock, while the computer polls, loses acknowledgements, reads descriptors and configures anew: 12 runs of 60 movements, none twice, none in a wrong order, none missing without a reason. The old program had movements thrown away in 3 of 4 such runs, 15 in all. `keys.py` does it for the keyboard with resets: 10 runs right, the old program let a key go down that nobody had pressed in 1 of 2.

**The other ideas.** The plugin ran over the tests of eleven more: 7, 41, 48, 52, 60, 69, 70, 72, 81, 91 and 92 (208 tests). Its lines were read, and those that looked strange were followed into the programs: a start signal that only comes when the engine is already halted (70), a bus master that starts at 20 places where chance would give 53 (48), noise wires that move together only a few dozen times (52). None leads to a mistake that we could find. The remaining ideas followed with 95: none there either.

**Limits.** A list of places to look at, not of mistakes: many of its lines are impossible or harmless, and a word that is 0 or not is a coarse picture of a program's state. It sees only the first 32 words, only one byte-engine, and nothing in benches in which a Verilog model moves the wires (54).

**What is known already.** Regehr tested interrupt-driven programs by firing interrupts at random moments (EMSOFT 2005), and Lai, Cheung and Chan defined test coverage over the ways in which interrupts and tasks of sensor nodes can interleave (FSE 2008); we read only the page of the first and the title of the second. Hardware people know the cross of events and states as functional coverage, written by hand for each design. Reading it off a running simulation for any firmware, without a line written for it, is how we use it here; we don't claim to be the first.

## An adapter for any protocol (Dec 30 2026), design, firmware only, 95-adapter.patch

**Idea.** A USB adapter from a shop speaks the protocols that were built into it. This one speaks none until the computer sends it one. The computer sends a driver of about 25 words over the USB cable (the lesson of idea 58), and from then on messages go both ways between the computer and a device whose protocol nobody has heard of. For the computer it is a device with plain 8-byte reports ("vendor-defined HID"): no driver to install. A program opens `/dev/hidraw0` on Linux, and a web page can do the same in Chrome (WebHID).

**How** (`verify/adapter/adapter.py`, 511 of 512 words, all four engines, the small USB program of 93):

- *Out:* a report is address, value, address, value. The byte-engine writes both, anywhere in the chip. So a driver is a list of writes, a message is a list of writes, and the chip needs no commands. The computer even fills four numbers into the chip's own program (how many words a message has and so on), which saved the last words.
- *"Not yet":* one of these numbers says which bits of the engine's status must be 0 before the next words are taken. Until then the chip answers NAK, and the computer's USB hardware asks again by itself.
- *A way in that never waits.* The same report as a "feature report" is taken at once. Drivers go that way, so one that hangs can always be replaced.
- *In:* up to three words of a message, and a fourth with the number of the message and of the part. If the queue of six parts overflows, the numbers say what is missing.
- *The last bit.* USB wants a stuffed bit after six ones, also at the very end of a packet, and our sender can't put one there. The keyboard of 93 got round that with fixed contents. Here any contents may come, so the highest bit of the fourth word belongs to the chip: if the checksum would end in six ones, the chip turns this bit over, and then it ends in a 0.
- *Peek:* a feature report reads 8 bytes from a place in the SRAM that the computer has chosen.

**Results, all in simulation, every device fresh.**

- **128 devices in a row** on one adapter that was plugged in once, every tenth acknowledgement lost: 384 of 384 messages. (With the version before the last repair 160 more: 468 of 480. Nine of the other 12 belong to four of the fastest devices, whose driver makes the same mistakes when a host loads it without USB, and three to a device whose messages have five words, which is too long.)
- **Hard cases:** 30 devices that get message after message without a pause, 30 with noise and broken-off messages before the right one, 30 that are swapped for another in the middle of a message, 14 that never stop talking (then messages are missing, but the numbers say which, and every one that comes is right): 104 of 104.
- **Every moment:** the device begins at any moment while the computer writes, asks right behind its keep-alive, or reads a descriptor: 17 devices, 10,508 of 10,508 moments, five of them the fastest that send four words. Before that the sweep had found three places where the chip looked away from the device for too long.
- **A hang, found by fresh devices and repaired:** if a device was pulled out in the middle of a message, the chip, which waits for the rest and then starts the listener anew, did that in the middle of the next driver, and from then on said "not yet" for ever. Now drivers never wait, and everything old goes first, in an order in which no moment is bad.
- **A message that nobody has said, found by the real Linux and repaired:** two settings that belong together came in two reports. Our computer model sends them within a millisecond; Linux takes longer, and in between the chip "repaired" one of them by itself and handed over an empty message. They now come in one report, the numbers of a new driver's messages begin far ahead of the old ones (so a late report of the old device is known as old), and the test has a slow computer and a control that fails.
- **An answer 10 clocks too late, found by fresh devices and repaired:** in 3 of 198 moments with one device, three words waited just while the computer ended a transfer. The place where the chip looked at the device twice between two bytes is gone. This is the kind of mistake that only a sweep over every moment shows.
- **An unchanged Linux kernel** (in QEMU) as the computer, with a small program that uses `/dev/hidraw0`: 16 of 16 devices of all eight kinds, with an answer read back ("peek").
- **The web page** `page.html` in a real Chromium, with the simulated chip behind it: 16 of 16. `navigator.hid` itself is ours there, for the machine has no USB port.
- **Merged v0.1** (the version before our later changes) with the same program: 48 devices 144 of 144 messages, 4 devices at 1,283 moments, 22 hard cases, all right.
- Controls: without the turned bit the computer sees a damaged packet; without the rule for repeated words 5 of 6 devices hear wrong messages when acknowledgements get lost; without "not yet" 2 of 6; without two of the looks at the device 5 of 122 moments of one device fail, and none of another: the sweep has to include fast ones.

**Limits.** No real board, no real computer. It needs a USB transceiver or two resistors and a pull-up like the mouse, and a host that loads the first 512 words. Low-speed USB: at best about three words for each question of the computer, which comes every 8 ms on many systems, so about 750 bytes a second towards the computer. Messages to the device have at most four words, because the queue must not run dry (2 of 400 made-up protocols need five). A device must rest 20 µs after a message, 30 µs after one of four words. The computer may write anywhere, so a wrong driver can stop the chip until it is loaded again. Another session of this project found two more, both gone when the computer asks again: a bus reset right behind a packet that breaks off in the middle is missed in about one of ten places (a second reset always worked), and a short question sometimes gets no answer while the device begins to talk (274 of 2,577 moments, never more than two in a row; a computer gives up after three; idea 97 removes this one with a second byte-engine). SET_IDLE is refused, which the standard allows for such a device.

**What is known already.** Adapters that get their protocol from the computer exist: [Glasgow](https://www.crowdsupply.com/1bitsquared/glasgow) sends a design for an FPGA, the [Bus Pirate](https://en.wikipedia.org/wiki/Bus_Pirate) and boards with programmable pins do it with a processor. Bridges that need no driver because they are HID devices are sold for I2C and UART. New for us is that both fit into this chip: the USB device in three engines, 512 words and no USB hardware, and the unknown protocol in the fourth. We don't claim to be the first.

**Also in this patch.** The mouse test of 94 now shows the host's half of that repair too: with a computer that configures anew in a third of its rounds the old `send_report` fails, the new one doesn't (found by another session of this project). The plugin of 94 has now run over the tests of all other ideas as well (nfc, openocd, phone, screen, sensor, scope, shout, signed, sing, soon, teach, touch, typist, whisper): its lists were read, no further mistake.

## What does a program always do, and how close was it? (Dec 31 2026), verification, 96-habits.patch

**Idea.** Our tests say right or wrong. A right run knows more than that: which instructions ran, which jumps were taken, how long the program stayed away from each place, and how long it had to wait for what comes next. DIDUCE (Hangal and Lam, 2002) learned such habits of ordinary software and reported the first time that one was broken. We do the same with the byte-engine, without changing the chip or the program: a small observer sits beside the simulated chip and sees every instruction (`verify/habits/watch.py`, `observer.cpp`). It answers three questions.

1. **What does a wrong run do for the first time?** The right runs teach what is usual, then everything new in a wrong one is listed in the order of time.
2. **What does a fresh device make the program do that no test did before?** The same list, for runs that are still right.
3. **How close was it?** At each `waitev`, how many clocks the program had to wait. 0 means that it came later than what it waited for, also if nothing went wrong this time.

**Results, all in simulation.**

- **Four real mistakes of ours, before their repair** (the keyboard of 93, the late answer of 95, the mouse and the PS/2 keyboard of 94): the first new thing in the list belongs to the right routine each time. For the keyboard it says that the look at the device stayed away for up to 1,166 clocks, at most 1,055 in right runs: new in 57 of 133 wrong runs and in none of 267 right ones. For the late answer the list has two or three lines, but 3 of 5 wrong runs show nothing new at all.
- **The third question is the useful one.** The adapter of 95 answered too late in rare moments. We ran it as it was before that repair on 16 fresh devices, 100 moments each. On four devices some runs were wrong (2, 2, 2 and 4 of 100), and on all four the *right* runs had already shown 0 clocks to spare in the place where the mistake was. Of the 12 others, one also came down to 0 and one to 3, the rest kept 15 to 113. After the repair no device has less than 36. So a run that is still right can show that a wrong one is near.
- **It does not see everything.** The keyboard's old mistake gave no such warning (its waits kept 90 clocks or more), for it was not late, it listened at the wrong time.
- **Fresh worlds:** the adapter and the keyboard with new devices, the NFC tag, the screen, the signed driver, the cable meter, the shout, the singing chip, the program that mends itself, the ring of chips and the agreed moment: short lists, all runs right, no new mistake.
- **Mistakes planted at random, no better than what everybody does.** One instruction of the adapter was changed; 18 changes were useful (some runs right, some wrong). Reading from the top of our list one meets the changed place within ten instructions 7 times of 18; with the usual method that only counts which places the wrong runs went through (Ochiai) 6 times. The median is worse, 48 instructions against 28; by pure chance it is 48.
- **Dropped:** a test that steers itself towards the runs with the fewest clocks to spare. On 38 devices with the old program it found a wrong run no sooner than blind choice, and often later.

**Controls.** A program of six instructions gives exactly the counts, values and jumps worked out by hand; the wires are the same clock for clock with the observer and without; before the repair the warning is there, after it it is gone.

**Limits.** Only the byte-engine and only `waitev`: a program that asks in a loop shows its habits but not its spare time. Two benches with a clock loop of their own (`beam/`, `scope/`) can't be watched. Rare and harmless looks the same as rare and wrong; somebody has to read the list.

**What is known already.** Learning habits from right runs and reporting the first broken one is [DIDUCE](https://people.eecs.berkeley.edu/~fox/summaries/dependable/lam1.html) (Hangal and Lam 2002; we read a summary). The counting method was compared by [Abreu, Zoeteweij and van Gemund](https://research.tudelft.nl/en/publications/on-the-accuracy-of-spectrum-based-fault-localization/) (2007). Searching for the runs that come closest to a missed deadline is known from real-time software ([Di Alesio and others](https://pure.ul.ie/en/publications/stress-testing-of-task-deadlines-a-constraint-programming-approac/), 2013; title only). No code is borrowed.

**Use.** `python habits/run.py FILE.json SCRIPT ARGUMENTS` runs any of our benches and prints the waits, the smallest first; `python habits/watch.py OLD.json NEW.json` lists what is new.

## A second byte-engine that can't disturb the first one (Dec 31 2026), design, chip change, 97-aside.patch

**Idea.** The byte-engine uses the memory on about one clock in three. A second copy of it, in the same memory, gets only the clocks on which neither the host nor the first one wants the bus. So a second program runs beside a finished one, and the finished one doesn't notice, not even by a clock. This is the promise of [FlexPRET](https://ptolemy.berkeley.edu/projects/chess/pubs/1048.html) (Zimmer, Broman, Shaver and Lee: hard real-time threads that nothing disturbs, soft ones that take the spare cycles), and like XMOS's many small processors on one memory it lets every program do one thing. We read the abstract; no code is borrowed.

**What it is.** About 25 lines: the same `braavos_byte_engine.v` once more (with a new input, the address where it begins), the bus gives way in the order host, first, second, and one register, SECOND at 0xB4: writing `0x8000 | address` starts it there from its reset state, writing 0 stops it, reading says where it is. Host and first program can both do that. If nobody does, the chip is the old one, clock for clock (proved).

**The proof** (`verify/aside/apart.py`, 100 s). Two copies of the whole chip that may differ in everything that belongs to the second program (its registers, its words of the memory, one bit-engine with its store and pins) take one step: everything else is the same afterwards, for each of the four bit-engines. It needs six rules, and without any one of them the proof fails: the second program writes only its own words and touches only its own engine; host and first program don't read those; the first one's `waitev` doesn't ask for that engine, for "space in any queue" or for "any interrupt"; no other engine listens to the pins of that one from inside; none listens to a pad on which that one or its device has any influence; no checksum unit listens to it. The rule about the pads was missing at first: another session of this project let the pads differ between the two copies and found it. Two things follow for a user. The register G_CTRL shows all running engines, so whoever waits there for the first byte-engine to stop should ask BE_STAT bit 9 instead. And a host that reads a burst right up to the second one's words has the first of them fetched ahead, which is harmless but not covered. A chip in which the second goes first fails too.

**What it is good for, all in simulation.**

1. **A new device beside finished programs that nobody has touched** (`beside.py`). USB mouse, PS/2 keyboard, Ethernet listener and I2C bus of our contest tests run in their own benches; on the fourth bit-engine a device that nobody has heard of talks, and 18 words for the second engine write down what it says. Every bench ran twice, with and without the second engine: 64 of 64 pairs of runs (16 fresh devices, four programs, 5,422 messages) show the same wires, clock for clock, a contented bench and every message right. With the second engine first in line the wires of mouse and I2C change (control). CAN is left out because it needs all four bit-engines, SWD because its bench uses the same pins.
2. **The USB adapter of 95 in two halves** (`split.py`). One engine speaks USB, the other looks after the device. The ten places where the USB program had to look at the device in time are gone; the length is about the same (384 words instead of 386). 32 of 32 fresh devices in both directions, 3,153 of 3,153 moments on eight more. Another session of this project had found that 95 sometimes leaves a short question of the computer without an answer while the device begins to talk (a real computer asks again): on 12 fresh devices 411 of 2,880 moments with one engine, none with two.

**Random programs.** 512 random words, both engines begin somewhere in them, the host reads, writes, stops and starts: our reference model with the same addition (`chip2.py`) and the chip agree on all pins, all reads and the whole memory at the end, 24 of 24 memories, both engines running in 996 of 1,353 of the samples. The model without the addition fails.

**Price.** 6.8 % more logic (453,665 instead of 424,903 µm² of cells, without the memory). A rough layout with our flow's settings, up to the clock tree and before the wires are drawn, fills 59 % instead of 55 % and keeps 3.35 ns of 16.7 ns to spare in the slow corner, where the chip as it is keeps 3.72 ns after the same steps.

**Found on the way.** The first 18 words of the listener heard some messages twice: a driver of the kind that is started again after each message has to be started before another word's time is over (43 clocks for ten bits at 72 ns), and an engine that waits for the bus was a little too late. Now it does that first and stores afterwards. So the promise holds in one direction only: the first program is never disturbed, the second one is slower beside a busy first one and needs clocks to spare. The other session measured how many: with 42 clocks or less for a word, 6 of 8 such drivers are misheard even beside a sleeping program, with 54 and 57 clocks two are right beside a sleeping program and wrong beside one that never rests, from 60 clocks on all were right. We saw one wrong at 52 clocks. So `beside.py` now leaves out such drivers with less than 60 clocks (one of our 16 devices, at 43 clocks, was right by luck).

**Not done.** Not in our chip and not routed. An interrupt for the one byte-engine would be cheaper. We didn't build it: a look at the device takes longer than USB allows for an answer, so it would have to be locked out in the same places in which the program doesn't look today, and the proof above would be gone.

**Use.** `verify/aside/second-engine.patch` fits on this branch and, without its part for docs/, on v0.1-merged. It doesn't fit on combined-undo-twins, whose byte-engine fetches ahead and so leaves fewer clocks free. The tests build the changed chip themselves: `python -m pytest aside`.

## What do our proofs take for granted, and is it true when the chip runs? (Dec 31 2026), verification, no chip fault, our calculations and one proof corrected, 98-granted.patch

**Idea.** A proof is only as good as what it assumes. Our proofs about programs (59, 65, 67, 84) walk every path in a world described by rules: what a port can hand over, what the memory holds, what is true at the head of each loop. Nobody had ever asked the running chip whether it lives in that world. Makers of big chips do it as a matter of course: whatever a proof assumes about a block's inputs is switched on as a check in the simulations.

**Built** (`verify/granted/`), nothing in the chip changes.

- `along.py` is a pytest plugin. It plays the rules of a proof along, with real numbers, on every instruction that the simulated chip executes in any of our benches.
- `world.py` proves, for the whole chip and every state, what the rules say about the registers: a queue holds 0 to 4 words, a load is on its way only while the program waits for it, an engine that waits asks for nothing, and so on. Eight claims, 5 s; a false ninth one is refused.
- `test_granted.py` measures the clocks of every kind of instruction on the Verilog and on the golden model.

**What held.** Every rule about data, in every run of eight programs (crowd, own driver, phone, song, NFC tag, signed, lock, span): 22.6 million instructions, 2.6 million values from ports, 2.3 million loop heads, not one outside its rule.

**What did not: time.**

| | we had written | measured |
|---|---|---|
| most instructions | 4 clocks | 5 |
| a store | 4 | 6 |
| a load | 6 | 8 |
| the chip's description | "2 to 3 clocks, about 24 MIPS" | at most 12 MIPS |
| a host that talks | not counted at all | takes one clock in 64 at most, and one more at the start of a read |

The chip and its golden model always agreed with each other. Only our own calculations and one sentence in `docs/architecture.md` were wrong, from idea 59 on. The first runs with the plugin found 6,810 of 9,231 loops of idea 48's program slower than the proof said. With the right clocks some runs were still late by exactly one clock: the host had taken the bus. The numbers now stand in one place (`lib/cost.py`), and a test compares them with the Verilog.

**What follows.** The pause that a device must make before it speaks again (idea 88) is about a third longer than we had promised:

| | promised | right |
|---|---|---|
| chip that sings to a phone (62) | 30 to 33 µs | 38 to 44 µs |
| NFC tag (83) | 54 to 66 µs | 69 to 87 µs |
| shouting chip (85) | 12 to 39 µs | 15 to 53 µs |
| monitor (87) | 12 to 30 µs | 16 to 41 µs |

The oscilloscope's picture (91) is still never late: 957 clocks of the 1,408 it has, not 716. The proofs of what the programs do stand, and the one statement about time among them (the learner of idea 58 is back before the next word can be there) was repeated with the right clocks and holds.

**Was a device ever misheard because of it?** Not at the old pause, as far as we know. 32 fresh made-up devices, eight for each program, spoke again from 3,686 moments of the busiest time, after the right pause, after the old one and after half of it: none was misheard. Another session of this project looked at faster devices and did find some for the singing chip: three with four words a message are misheard at 1 to 4 of about 129 moments after half of the old pause, two of them still after 0.6 of it, none from 0.65 on. With the old and the new pause it found none (40 devices, 468 moments, a silent host and one that reads without a break). So the promise was wrong, but no device we know was hurt by it, and there is no factor of two to spare.

**One clock was still missing** in our first correction, and the same session found it: at the start of a read the host port fetches two words half as far apart as later ones. The test of the host's share now measures it on the Verilog, with reads that begin at any moment, instead of assuming the distance.

**A proof that took too much for granted.** The proof that no block can disturb a bit-engine (Dec 25) let the two copies of the chip differ in everything except the pads, without saying so. But what another engine sends comes back in through its pads. Now all pads may differ, and "the engine listens to that pad" is a fourth named way in; all four engines are proved again, and without the new rule the proof fails. (Idea 97 had the same gap.) In idea 82 the assumption "no word is on its way to the host" turned out to be unnecessary and is gone.

**A bench that did something else than we thought.** In idea 74's bench a second program was written over the first while that still ran. It did no harm there; the bench now stops the engine first.

**Controls.** With the old clocks, with a false rule ("there is never a word"), with a word of the memory or of the program changed by the host, the plugin reports exactly that. It does not see benches that build two chips without our common board class (54, 52).

**Rule for us:** a number that a proof or a calculation rests on needs a test of its own.

**Not new:** checking assumptions in simulation is common practice (assume-guarantee). New to us; no first claimed.

## A wait that lands at the right place and brings the word along (Dec 31 2026), design, chip change, 99-landing.patch

**Idea.** The byte-engine often waits for one of several things: a word from this device, a word from that one, something from the host. Until now `waitev` only says that something is there. The program then asks each queue in turn (18 clocks for each question) and fetches the word (8 more). XMOS chips let a thread wait for several events at once and go on at the place that belongs to the one that came. We took that thought, and let the wait also fetch the word.

```
        waitev 0x25, r1, jump       ; engine 0, engine 2, or the host's mailbox
        b      from_engine_0        ; r1 has the word already
        b      from_engine_2
        ...                         ; from the host: the last one needs no branch
```

The instruction had four unused bits. Three name the register, one says "jump": the program skips one word for each lower event in its mask, so there are no gaps for events that nobody waits for. If two things are there at once, the lower one goes first.

**What it costs.** 0.26 % more logic (425,989 instead of 424,903 µm²), not one flip-flop more. A rough layout before routing, of the version before the correction below (0.14 %), had 3.64 ns to spare in the slow corner instead of 3.72.

**What it brings.**

| | without | with |
|---|---|---|
| from the event to the right routine, word in hand; two things to wait for (first, second) | 31, 31 clocks | 13, 8 |
| the same with three things | 31, 49, 49 | 13, 13, 8 |
| two made-up devices at once, 24 pairs: shortest bit at which nothing is lost, wrong or late | 8.5 to 17.5 clocks | 5.1 to 10.5 |

In the last line one device asks and has to be answered from a table before its next question is over, the other one talks without a pause and every word is worked into a sum that goes out again. For the program without the new wait we took the better of two, with either device looked at first. The new one is 1.5 to 1.76 times as fast, on every one of the 24 pairs.

**Finished programs, shortened by a machine.** `shorter.py` looks for a `waitev` with the read of that same word right behind it and makes one instruction of the two. 20 programs of `crowd`, `mend`, `touch`, `real` and `openocd` got 47 instructions shorter, and all their tests pass on the changed chip. In `sensor`, `typist`, `teach` and `adapter` there is no such place: they do something else between the event and its word.

**Corrected the same day: stopped, it still took a word.** Another session of this project looked at a case that we had not: the host stops the byte-engine (`G_CTRL` 0x200) while it sleeps in a wait that brings the word along. The next word was taken out of the queue all the same, and a host that reads the queue itself then missed it, 20 of 20 times. Our proof could not see it, because the golden model did the same: it was the wish that was wrong, not the wiring. Now a stopped engine stays asleep and leaves the word where it is. A rule of its own says so in `proofs.py`, a test has the host stop it, and both refuse the first version.

**A mistake on the way, in our test.** At one speed all three programs failed at once, and only there. The test had rounded 9.999 clocks down to 9. A failure that hits the right and the wrong program alike points at the test.

**Checks** (`verify/landing/`).

- *Old programs notice nothing* (`proofs.py`, 10 s): from every state of the whole chip, whatever comes in, the changed chip does the same clock as ours, as long as the program holds no `waitev` with the new bits. Without that assumption the proof fails, as it must.
- *The new wait does what is written*: the golden model got the new instruction, and the Verilog is proved to do the same in every state of the byte-engine.
- *Random programs* full of new waits, with random bit-engine programs and a host that talks at random: Verilog and model side by side, 24 of 24 the same; the model without the change is noticed. Such a run holds between 0 and 21 new waits that really woke up, so a few of the 24 say nothing about them.
- *Controls* for the two devices: a program that takes the word but doesn't jump gets the first word wrong.

**Limits.** Simulation. The order is fixed: if the lower event never stops, the higher one waits for ever; put the urgent one on the lower engine. It shortens the wait, not the work behind it. On a chip that fetches ahead (idea 14) an instruction costs less, so there is less to win; not tried yet; there a jump would also have to throw away the words that were fetched too early. The layout was only a rough one, without routing.

**Not new:** XMOS has had events with a place to go to for each since 2008, and interrupt tables are older than microprocessors. The word that comes along is our addition; we make no claim to be first with it.

## Does every instruction do something? (Dec 31 2026), verification, 100-needless.patch

**Question.** Nobody writes an instruction that does nothing. If a finished program has one, somebody wanted something else. Xie and Engler looked for such places in the Linux kernel in 2002 ("Using redundancies to find errors") and found that they are a good sign of mistakes. We ask it of all programs of the byte-engine, from the machine code, for every input, without running a test.

**How** (`verify/needless/flow.py`). Forwards: which values can each register and flag have in front of each instruction? A few exact ones, or the bits that are sure; whatever comes from a pin, a queue or the memory can be anything. A return address is a value like any other, so calls need no special treatment. Backwards: what does any later instruction still ask for? It lists

- instructions whose result nobody uses, and those that no way leads to,
- branches that always or never go,
- registers set to the value that they have already,
- ways that run into a table or past the end,
- stores that land on the program's own instructions.

It takes about 15 ms for a program. As a plugin it asks every program that a test bench assembles: `python -m pytest -p needless.look crowd`.

**Is the check itself right?** 40,000 random programs ran on the golden model with random numbers from outside. Every register had a value that the check allows, at every step, and with a `nop` in place of each useless instruction the outside saw the same. Four versions of the check with a planted mistake are caught.

**What it found.** 220 programs, 69,000 words.

- *A slip in idea 77, the 8b/10b sender.* It sets a pointer in register 0, which is always 0. So its four variables landed on its own first four instructions. All tests had passed. We sent 256 messages one after the other without loading the program again: all right, but only because the words that it wrote there happen to be instructions that harm nothing at that place. Repaired: the variables have words of their own, and the bench now looks whether the program is still what it was.
- *Two useless instructions in the oscilloscope of idea 91*, left over from an earlier version, taken out. One more in the lock of 69, left as it is: it costs 5 clocks and the lock's time is proved.
- Nothing in the others. What it lists there is known: second halves of a two-word constant that is small, a variable set to 0 once more, a branch that a fixed word length decides.
- Of our benches' own programs with a mistake put in on purpose, it lists 14 without being told which they are.

**How many mistakes does it notice?** 2,100 single mistakes in seven finished programs (an instruction left out or swapped with its neighbour, a wrong register, number, condition or target): 859 leave a trace, 41 %. Wrong registers 225 of 391, swapped 346 of 571, left out 205 of 599, wrong numbers 22 of 339.

*Does it see what our tests miss?* 225 such mistakes in five programs, each through that program's own tests:

| | tests notice | tests miss |
|---|---|---|
| the check notices | 67 | 13 |
| the check notices nothing | 114 | 31 |

So the tests alone find 181, both together 194. (For the USB mouse only one of its test sets ran.)

*And the mistakes that we really made?* We took the programs as they were before nine of our repairs (the CAN node, the NFC tag, the singing chip, the lock, four wires, the keyboard and others). Not one of the nine had left a trace: they were mistakes of moment and order (a device pulled out, a second message too soon), and every instruction had its use. So this check finds slips of the pen, and is no substitute for the others.

**What it can't do.** A wrong number is seldom useless. It does not know time, wires or protocols. It takes for granted that a jump to an address out of the memory goes to a label or behind a call.

**Corrected the same day: a HALT is not the end.** Another session of this project showed that the host can start the byte-engine again without a reset. Then it goes on behind the HALT, with the registers as they were. The first version took the HALT for the end, and so could call an instruction useless that was needed; our comparison with the model could not show it, because it stopped there too. Now both go on, a test does it on the chip, and the old assumption is a fourth planted mistake that is caught. The 220 programs, looked at again, give the same list, and so do the planted mistakes.

**Rule for us:** a program is finished only when this check has nothing to say, or we can say why it does.

**Credit.** Xie and Engler 2002 for the thought; the means (known bits, live variables) are those of every compiler. New for us, no first claimed.

## An engine that lets go of the line by itself when it has lost (Dec 31 2026), design, chip change, 101-yielding.patch

**Idea.** On CAN, I2C and SMBus several devices may begin to speak at once. Everybody sends the number of its message and listens: who sends a 1 and hears a 0 has lost and must be silent before the next bit. Our bit-engine needs three instructions for each such bit (send, read back, jump if they differ), and the round trip through the pins has to fit into the bit as well. That is why our chip needs about 6 clocks for a bit. In CAN controllers the hardware does this by itself. Our `out` had spare bits, so it can too:

```
    out l0 tsr yield            ; each bit of the number ...
    in  l0                      ; ... and a look at the wire, at a moment that the program chooses
    out l0 tsr yield            ; the rest of the message
    jmp coll lost               ; at the end: how did it go?
```

`yield`: who has lost leaves the line alone and goes through the rest of its word in silence. That somebody has lost is noticed by the ordinary `in`, as before; what is new is that no jump has to follow in time. A second word, `look`, saves the `in` as well: `out l0 tsr look yield` looks at the bit before while the next one goes out. That is the shortest way, but it looks at the very end of the bit, so it is only right if no other sender is early (see the correction below). The rest of the message gets only `yield`, because a damaged bit there is no lost race.

**What it costs.** 0.21 % more logic (425,801 instead of 424,903 µm²), no new flip-flop, no new register. In a rough layout, before routing, the slow corner has 3.74 ns to spare; it was 3.72.

**What it brings.** `race.py`: up to three engines of the chip and a perfect sender begin at once on one wire, with random numbers and values, some of the values damaged by force. A strict judge looks at every clock in the middle of each bit, and at who thinks to have lost.

| shortest bit at which 40 rounds are right | without | `yield` and `in` | `look yield` |
|---|---|---|---|
| no delay on the cable | 5 clocks | 4 | 3 |
| one clock of cable | 6 | 5 | 4 |
| the perfect sender begins two clocks before our engines | 10 | 10 | never right |

A bit of the number takes two instructions, or one, instead of three. That also saves room in the engine's 32 words.

**Checks** (`verify/yielding/`).

- *Old programs notice nothing* (`proofs.py`, 2 min): whatever state the engine is in and whatever comes in, the changed engine does the same clock as ours, as long as the instruction has none of the two new bits. Without that assumption the proof fails, as it must.
- *The new `out` does what is written*: the golden model got the two words, and the Verilog is proved to do the same in every state. Proved as well: an engine that has lost never pulls the line with a plain `out ... yield`, and an engine whose last bit was a 0 never thinks that it has lost.
- *Random programs* on all four engines, pins pulled low at random, a host that starts and stops: Verilog and model the same. Two wrong models (lets go one bit too late; looks at the first bit although there was none before) are noticed.
- *Controls* for the race: without `look`, without `yield`, or with `look` on the whole message, the race goes wrong at once.
- *Stopped by the host after a loss* and started again, the engine still knows that it lost and stays silent. So a program begins with `clr coll`, or the host clears the flag; both ways are tested.

**Correction (Dec 31), found by another thread of this project.** The first version of this text recommended `look yield` for every bit under 9 clocks. That is wrong. `look` sees the line at the very end of the bit. If another sender is two clocks ahead, it has already begun the next bit: our engine then gives up a race that it had won, or misses that it has lost and breaks the winner's message, at every length of bit. My own bench could not show it, because there everybody began on the same clock. With an `in` in the middle of the bit all is well. In that thread's test in the manner of CAN (bus driver, stuffed bits, two words) `yield` and `in` had 3,600 of 3,600 races right with delays up to a quarter of a bit; `look yield` lost some. So: `look` only among senders that share a clock, for example engines of one chip; otherwise `yield` and `in`.

**Limits.** Simulation. Only for bits without a line code (not NRZI, not Manchester). The loser's checksum goes on with its own bits, so it is of no use to hear the winner's message with; a second engine listens. `yield` holds back only this lane and only in `out ... tsr`: a side-set or a `set` in another instruction still pulls the line, and with a differential pair the second wire stays low after a loss. A real CAN bus is far slower than this; the change is for faster made-up buses and for shorter programs.

**Not new:** every CAN controller does this. New for us is only that it costs two bits of an instruction in a small programmable engine.

## Does a program rest on memory that nobody wrote? (Dec 31 2026), verification, 102-powerup.patch

**Question.** A fresh memory in our simulator is full of zeros. In a real chip it holds random bits. A program that forgets to set a variable to 0, or an engine that is started before its program has come, works on the desk and fails on the board. Our gate-level tests start with random bits, but the made-up devices and demonstrations of `verify/` never had. Valgrind and MemorySanitizer ask this of ordinary programs, bit by bit; here a word is enough.

**How** (`verify/powerup/`).

- `POWERUP=1` (or 2, 3 ...) in the environment: every simulation of `verify/` starts with random bits in all memories, each number with other ones. Without it everything is as before.
- `python -m pytest -p powerup.watch DIRECTORY`: a watcher sits beside the chip, remembers which words of the memory, of the four program stores and of the queues have been written since the power came on, and lists who used one that had not, at which instruction and in which test. It adds nothing to the chip's own files.

**What it found.** All 60 groups of tests, 1,286 tests, with random bits:

- *The USB adapter (idea 95) started an engine without a program.* It started all four bit-engines at the beginning, but the fourth one gets its program with the first driver. Until then it carried out random bits: in a real chip it can fill its queue and leave its registers anywhere. In our tests that went wrong once: the first message after the driver had come was misread. Repaired: it is started with the driver. The 38 tests are right with random bits, too.
- *Chips that load each other (idea 60) wake up more slowly than we had written.* A chip looks twice whether the one behind it counts. A blank chip whose memory is all zeros was taken for blank at the first look, one with random bits a round later. So a row of blank chips needs about 4 ms for each, not 2. Nothing goes wrong. The table there is corrected.
- *The oscilloscope on a monitor (idea 91) would not have worked on a real chip.* One engine makes the voltage that moves the level and reads the buttons. As long as no button was pressed it jumped behind the end of its program. A word full of zeros there happens to be a jump back to the start, so all tests were right. Random bits there are random instructions: all four pictures tried were wrong. Repaired, and right with zeros and with random bits.
- *The same slip elsewhere?* `python verify/powerup/ends.py` looks at the text of every engine program in `verify/` and `test/`: none of 196 jumps behind its end or runs over it any more. It names the old one of 91.
- *Four of our benches* had relied on zeros themselves (inputs that nobody set or connected, the word that an empty queue gives). Repaired.
- Benches that put the golden model beside the chip also compare the word of an empty queue, and the model starts with zeros. They go on starting with zeros.
- In all other programs no word is used that nobody has written, apart from queues that are emptied on purpose. One more, harmless: the oscilloscope of 91 draws its first picture while the first sweep is still filling its memory, so a real monitor shows random lines for a moment.

**Would it notice?** We left out one `st` at a time, 42 in five programs, and ran their tests:

| | |
|---|---|
| their own tests notice | 36 |
| nobody notices, but the watcher names a word | 3 |
| nobody notices | 3 |

The three in the middle are in idea 74, one chip that teaches another: a length that is not stored, and two words of an engine's program that never arrive. The tests go on passing, with zeros *and* with random bits. So random bits alone are not enough; the list is what helps. The last three do no harm: the computer has written a 0 there already.

**What we learned.** A synchronous reset needs a clock. Between power-on and the first clock with reset held the pins of a real chip can be anything; a circuit around the chip must bear that (hold reset while the supply rises, and pull-ups on wires that must not twitch).

**Limits.** Words, not single bits. The registers of the engines are all reset in our chip, so they are not watched. Simulation.

**Rule for us:** a new program runs once with `POWERUP=1` and the watcher before it is finished, `ends.py` has nothing to say, and `G_CTRL` starts only engines that have a program.

## Engines that keep appointments (Dec 31 2026), a chip change, 103-ontime.patch

**Corrected Dec 31 2026.** Another session of this project ran this again and found that our tests and random programs set the timer at a wrong address (0x8038, not 0x80B8), so they never set it. The chip change is right: with the right address the tests pass and fresh random programs agree with the golden model. The tests now begin at 40,000, where a timer that was not set would show. A moment 32,768 clocks ahead is the last that is waited for.

**The gap.** Our bit-engines are exact to the clock inside a message. Between messages somebody has to say when to begin, and that is the byte-engine, which comes a little sooner or later depending on what else it is doing. Whoever wants something done "at this moment", on several wires, or an answer a chosen time after an edge, had to measure and correct in the program.

**Borrowed, with thanks.** ARTIQ, the system that runs many quantum physics experiments (Sébastien Bourdeauducq and others), does all its input and output with times: an event to send carries its moment, an event that came in gets one (RTIO). Intel's network chips send a packet at a launch time. The idea is theirs; for a small protocol engine it takes two new kinds of `wait`:

```
    wait time side ~            ; until the moment that is the next word of the queue; change the wire in that clock
    wait rise l0 stamp          ; until the edge, and its moment goes into the receive queue
```

All engines look at the timer that the chip has already. A moment may be 32,767 clocks (0.5 ms) ahead. One that has gone by is taken at once and sets the error flag, so a program learns that it was late.

**What it is good for.** `wait time side ~` alone is a player for any list of edges, up to one on every clock; the other one is a recorder with a step of 16.7 ns. Several engines act on the same clock. Pulse-distance codes, time slots, clocks that are shared over a wire, "answer 40 us after the end of the question" become additions in the byte-engine.

**Public bench: an echo** (`verify/ontime/echo.py`). Every edge on one wire has to come again on two others a chosen number of clocks later, while the byte-engine is busy with something else.

| | the echo is off by |
|---|---|
| with the change, up to four edges on their way | 0 clocks, on both wires, at every delay tried |
| the best program for the chip as it is, one edge at a time | up to 53 clocks, the more the busier the byte-engine is |

**Checks.** From every state, whatever comes in, a program that doesn't use the new waits does exactly the same on the changed chip and on ours (z3, no bound on time). In every state the Verilog does what the golden model says, and an engine that waits goes on in the clock of its moment, not before and not after. Random programs full of the new waits beside the golden model, pins compared on every clock, with a host that stops and starts engines and sets the timer; two models with a planted mistake are caught. If the host stops an engine that waits, the moment stays in the queue and is kept after a new start.

**Cost.** 1.1 % more logic, no new flip-flop. In a rough local layout the slow corner has 3.46 ns to spare at 60 MHz (3.72 without the change).

**Not new to us either.** An early flexible version of our engine (v0.2, not chosen) had a counter of its own in each engine for the time since its last event. Here all engines share one clock, and the moments wait in the queue.

**Limits.** Simulation, not in our submitted chip. Times and data share the queues, four words each. A program that sets the timer moves all appointments.

## Another protocol in one engine while the others go on (Dec 31 2026): works, a rule for hosts, 104-washing.patch

**Question.** Our chip speaks four protocols at once. What if one of them is to be exchanged for another? The reset pin stops all four. A host that only stops the engine and loads the next program leaves behind what the old one did: words in both queues, levels of the wires, counters, the last bit seen, flags, the reflex table. Some of that the host can't reach at all. Does the next program notice? None of our tests had ever asked: each begins with a reset.

**The washing.** `verify/washing/wash.py` brings one engine back to "as new" over the host's port: it lets go of the wires, lets a program of 16 words run through the engine (from idea 21, which brought a chip with flipped bits back with it, and also one engine beside three others that go on) and writes the settings back. 200 µs with a host clock of 6 MHz.

**Proved** (`proofs.py`, 117 jobs, 40 s): from every state, reachable or not, with anything on its wires, an engine that was washed can't be told from one after a reset, by anybody and for ever. One difference is allowed: a stopped engine can still be asked where its last program ended. The proof has a control for each step: without it there is a state that isn't repaired. That made the washing shorter, six settings were written for nothing. For merged v0.1 the same is proved from every state in which the two pointers of a queue agree.

**Exchanged live** (`swap.py`): random programs in all four engines, one of them washed and exchanged while the wires change at random. Compared on every clock with a chip where the newcomer is the first in its engine.

| 100 exchanges | neighbours the same on every clock | newcomer the same on every clock |
|---|---|---|
| washed | 100 | 100 |
| only stopped (control) | 100 | 3 |

**And our real programs?** `earlier.py` gives every chip in the benches an earlier life and then no reset. The earlier life is what the host of some other bench said (20 of them recorded), or random programs with random settings.

| tests that go wrong | after another program of ours | after a random one |
|---|---|---|
| only stopped | 5 of 176 (I2C, CAN, own driver) | 34 of 74 |
| washed | 0 of 176 | 0 of 100 |

**Who did it in those five?** Trying one part of the washing at a time: for I2C and CAN the old program had left its lane low, so the chip held the shared wire down for ever. For the own driver of idea 58 an old program was still connected to one of the pins. So this is the least that a host should do before it loads another program without a reset: `PINSEL` of the old pins to 0, and 15 into the engine's register 0x0F, which lets go of all four lanes. Two writes.

**For the combined chip too** (added the same day). Another session of this project tried the second combined chip: two more flags there, "too late" and "a checksum bit was wrong", survived the washing, and 2 of 60 newcomers noticed. With one more word in the program and one more bit in the last write it is 60 of 60, and the proof holds as long as the feeder leaves that engine alone. The washing here is that version; on our own chip it does the same as before.

**Limits.** An instruction must not be written over while it is half done, so stop the engine first, as the washing does. The byte-engine is shared: if its program serves the others too, it has to know by itself that one of its engines is new. The memory and the program stores keep their words, and since idea 102 no program of ours rests on those. A checksum unit belongs to no engine: the new program's host sets it up again. The earlier lives were tried on 11 groups of tests (recorded) and 8 (random), not on all 60.

## A fence and a watchdog (Dec 31 2026), a chip change, 105-guard.patch

**The gap.** The byte-engine's program and its variables share one memory. A mistake in a program, a message that nobody thought of or a bit that turns over can write over the program, and then the chip is gone until a computer loads it again. Idea 59 proved for a few programs, one by one, that no message can do that. Idea 60 noted that only a watchdog in the chip would help a program that has stopped or goes in circles.

**Known since long ago, nothing here is new.** Memory protection (the MPU of small ARM chips, RISC-V's PMP) and watchdog timers are in nearly every microcontroller. The question was what the smallest useful form costs in a chip like this one, and what can be proved about it. No code was taken.

**What it is.** Two registers that only the host can change.

- The fence: the lowest LOW and the highest HIGH words of the memory can't be written by the byte-engine, nor, with one more bit, the bit-engines' programs. A refused write does nothing but set a flag for the host. Two ends, because our programs keep their variables sometimes below their code and sometimes above it.
- The watchdog: if the byte-engine halts, or the chip's timer turns over twice (1.1 to 2.2 ms) without a sign of life, it starts again at word 0. Sleeping in a `waitev` is a sign of life, or, if the host says so, only waking up; so is `out r0, 0xB6`. It uses the timer that the chip has already. A write to the timer counts as a turn, or a lost program that keeps setting the timer could hold the watchdog off.

**Proved, for every program and every message, from every state** (`verify/guard/proofs.py`, z3, no bound on time; each promise fails in a control where its condition is missing):

- nothing that the byte-engine does writes a word behind the fence, and it can't move the fence or switch the watchdog off;
- after at most 131,072 clocks it has given a sign of life or starts again;
- if the host never touches the two registers, the chip does exactly what our chip does, on every clock and pin;
- the Verilog of the top level is the golden model.

**What it does** (`accidents.py`, `spiked.py`; no computer beside the chip helps):

| | our chip | with fence and watchdog |
|---|---|---|
| a clock spike and a message for a device that isn't there, the program of 48 as it was before 59 repaired it, 116 addresses: program overwritten | 46 | 0 |
| ... no device answers any more | 10 | 0 |
| one bit of the byte-engine turns over while it plays 12 I2C devices (48), 200 times: dead for ever | 5 | 0 |
| ... while it talks over four wires in any order (54), 200 times: dead for ever | 10 | 3 |

So one general fence does for a program with an unknown mistake what the proof and the repair of 59 did for a known one.

**What it doesn't do.** A program that has lost its way and still gives signs of life is not started again. In at least two of the three that stayed dead, a constant that lies between the variables was overwritten: the fence can't stand there, and that program doesn't write the constant again when it starts. The rule for programs that want to live through this: constants behind the fence, everything else set up again at the start, and the sign of life where work gets done, not at the top of the loop. In the first bus, 2 of 200 accidents left a wrong value in a device's register, with the guard and without: the memory of a device is allowed to be written, nobody can tell a wrong value from a right one there. Bits of the memory itself that turn over are 57's and 60's subject, not this one's.

**Cost.** 0.9 % more logic. In a rough local layout the slow corner has 2.82 ns to spare at 60 MHz (3.72 without the change); the slowest path is one inside a bit-engine, the fence isn't on it. Random programs beside the golden model agree on every clock, three wrong models are noticed.

**Limits.** Simulation, not in our submitted chip. The registers are at 0xB6 and 0xB7, so that it can go together with the second byte-engine of 97 (0xB4); that mix was not built.

**Added the same day (105b-guard-parity.patch): the fence's own bits.** Another thread of ours asked what happens when a bit of LOW or HIGH itself turns over. The fence then stands in the middle of the program's variables, and starting again doesn't help: of 72 tries (every bit at three moments, the chip as 12 I2C devices) 3 stayed dead and 7 were wrong to the end. Two parity bits cure it. If they don't fit, there is no fence and no watchdog until the host writes both registers again, and bit 13 of 0xB6 says so; 78 of 78 tries are right (`fence_bits.py`). The proofs above hold with the parity fitting; it always does unless a bit turns over by itself, and every single one of the 23 bits is noticed (proved). The size stays within 0.9 %.

## Is every sentence of our own manual true? (Dec 31 2026): six corrections, one test per sentence, 106-manual.patch

**Question.** A chip is used by people who have only its manual. Our tests compare the chip with a model, with standards and with other people's programs, but nobody had ever compared it with `docs/architecture.md`, sentence by sentence. The registers were checked (`verify/spec`), the prose was not.

**How.** `verify/manual/`: each test quotes the sentence it is about, and the numbers of that sentence are in braces. The test does not know them: it gets them from the text as it stands now, and works with them. So the encoding table is used to build the instructions bit by bit, "480 clocks per byte" is worked out from the frequency in the same sentence, and a test of the open-drain rule plays the value that the sentence names. A sentence that no test quotes makes the run fail; where there is nothing to test (titles, old size estimates, parts outside the chip) the reason is written down. 49 tests, half a minute.

**What was wrong or missing:**

1. The byte-engine's branch table listed the conditions as `eq ne cs cc mi pl always`. The codes from 0 are `always eq ne cs cc mi pl`. Whoever writes an assembler from that table gets every branch wrong. (`registers.md` and our assembler were right.)
2. "Every instruction takes exactly 1 + dly ticks" is not true for JMP and LD, which have no dly, nor for OUT and IN in Manchester mode, which take that long for each half bit.
3. Nothing said which byte-engine instructions change the flags, that LD and IN do, or that the carry is a borrow after SUB and CMPI.
4. The fields of the shift instruction, of HALT and of the events were missing.
5. A reflected checksum needs its polynomial reflected too.
6. The section on verification was a plan of early December, with tools that we never used.

**Does a test notice a wrong number?** `by_one.py` changes each of the 335 numbers in the text by one, one at a time, and runs the tests of that sentence. At the first try 295 of 328 were noticed; the rest showed about 15 places where a test proved less than it said, and they were sharpened. Now 317 of 335. The rest are 13 numbers of the old size estimate and numbers that may be one more without the sentence becoming wrong.

**And what does the manual not say?** The other way round: 203 small faults in the Verilog, one at a time (`python -m mutate --layers manual`). A fault that no sentence notices is something that the manual keeps silent about, or something that nobody can see. 166 were noticed. The other 37 led to things that were true and written nowhere: what a start does with an engine in the middle of something, that a divider of 0 counts as 1, that the unused branch codes never branch, where a program goes on after a HALT, what `clr rx` forgets. They are in the manual now, each with its test. Of the 32 faults that are still not noticed, 8 are proved to change nothing, and by reading, the others are nearly all values at reset that are written over before anybody can read them.

**The combined chip** (branch `combined-undo-twins-margin-calm`): all sentences of our manual are true there too, as long as its additions are off. Its own manual still has mistakes 1 and 2.

**Limits.** A test shows that a sentence is true in the cases it plays; the proofs in `verify/prove` cover the rest. Whether a sentence can be misunderstood, no test can tell. The meaning column of `registers.md` is not covered yet.

**Credit.** Python's doctest (examples in a manual that run) and machine-readable specifications of processors (A. Reid's work on Arm's); known from memory, no code taken.

**Added the same day, found by another thread of this project on the combined chip:** two OUTs in a row to a checksum unit's FEED are 6 clocks apart, but a byte takes 8. The checksum is then wrong and nothing says so. One instruction between them is enough. The manual now says it, with a test for both units (50 tests); none of our programs does it.

## Clocks only where something changes (Dec 31 2026): a chip change that changes nothing except the power, 107-asleep.patch

**Question.** What does the chip do with its electricity? We ran our own tests on the netlist of a rough layout, recorded every pin of every cell and let OpenROAD work out the power. Answer: **15.3 mW, whatever the chip does**, and 99 % of it is the clock. 2,972 registers get 60 million edges a second to be told to stay as they are.

**Known.** Clock gating is as old as low-power chips, and nothing here is claimed as new. Our program stores already used the cell for it. Yosys has a pass that puts such gates in front of registers with a common enable, and LibreLane has a setting for it (`SYNTH_CLOCKGATE_MIN_WIDTH`), off by default.

**The setting alone.** 5.8 % smaller (a gate for a group replaces a multiplexer for each register) and 9.7 mW. More than half of the registers stayed awake: Yosys can't gate a register whose reset stands outside its enable, and that is how nearly all of ours were written (`if (rst) ... else if (write) ...`). That is so in Yosys 0.71, which the build uses; a second check of ours found that 0.72 can, and there the setting alone puts 2,451 of 2,974 registers to sleep.

**With the source rewritten.** The reset moved inside the enable (`if (rst || write) ...`), and the big blocks got one line that names every reason to wake up: an instruction, a tick, a write, a start or stop. 90 % of the registers now sleep behind 353 gates.

| | our chip | setting alone | setting and rewritten source |
|---|---|---|---|
| cell area of the rough layout | 670,524 um2 | 631,693 (-5.8 %) | 624,820 (**-6.8 %**) |
| registers behind a gate | 0 of 2,972 | 1,312 | 2,671 |
| cells added to hold data long enough | 5,590 | 3,320 | 2,927 |
| to spare in the slow corner | 3.72 ns | 3.55 ns | 3.35 ns |
| UART there and back through the byte-engine | 15.3 mW | 9.7 mW | **3.9 mW** |
| loading programs; UART; SPI; I2C | 15.3 mW each | | 3.8; 4.0; 3.9; 3.9 mW |
| 10 Mbit/s Ethernet, received | 15.4 mW | | 4.1 mW |

**Is it still our chip?** One forgotten reason to wake up is a fault that shows once in a million clocks. So no test decides this but a proof (`samechip/chip.py`): the netlist of the finished rough layout, clock tree, gates, repairs and all, against our **unchanged** source. The clock is treated as a value, 1 on a clock with an edge: buffers pass it on, a gate is an AND, a register behind a sleeping gate keeps its value. Registers are paired by name, and a solver then compares what each register and each pin will be next, for every possible content of all registers and every input. **5,050 next values, none differs**, 40 to 110 s. Six registers that synthesis had kept twice were found and proved to be copies.

**Would it notice?** 30 mistakes planted in the netlist of the layout (a gate of another kind, a register on the clock of another group, a group that never sleeps although its enable was needed): 30 of 30. Seven reasons to wake up left out of the source, one at a time: 7 of 7.

**The same tool works for any layout of this chip**, also without this change: `python samechip/chip.py ../src NETLIST.nl.v`. Such comparisons are routine in companies (Formality, Conformal); this one is 200 lines and needs only Yosys and a SAT solver.

**Made-up protocols.** A chip that is proved the same on every clock can't answer differently; 50 fresh jobs of ten kinds were run on both anyway: every line of the 50 reports is the same.

**Limits.** Rough layouts, stopped before the wires were drawn: the power uses estimated wires, 1.2 V and 25 degrees, and leaves out the pads. Not built on GitHub. The proof assumes that a gate's enable is settled before the clock's edge, which timing analysis has to show, and that the memory macro answers only from what it is asked (its inputs are compared). It says "the same as our source", not "right". `python-sat` is a new dependency of the tests.

**Also tried, and dropped: a seal on every received word.** The checksum unit would mark each received word if a message ending there were a good one, as Zilog's SCC hands the checksum's state along with every character. The receiver would never have to know the length in advance. It cost 2.35 % of area, and a program gets nearly the same today: it feeds each byte to the checksum unit (6 clocks) and compares at the end (about 30).

## Is the chip that was laid out the chip we wrote? (Dec 31 2026), 108-samechip.patch

**Question.** Everything we prove, we prove about our Verilog. What is made is what the layout tools turn it into: other gates, thousands of buffers and delay cells, registers kept twice, a clock tree. In between stood only simulation of the netlist, 17 to 81 tests. Does a finished layout do the same as its source, always?

**Known.** Every chip company does this (equivalence checking: Formality, Conformal; in open source EQY, which LibreLane can run). We claim nothing new. We had never done it.

**How** (`verify/samechip/`). Both are brought to gates and registers with Yosys. Registers have the same names on both sides. A solver then gets every register and every pin as a free unknown and is asked whether any register or pin could next become something different, on a rising or a falling edge. Clock gates, clock tree and the latches of the program stores are part of it (see 107). If synthesis kept a register twice, the copy is guessed from random numbers and then proved like the rest.

**Result, the builds of GitHub**, each against the source of its own commit (`.github/workflows/same-chip.yaml`, on GitHub):

| build | next values compared | different |
|---|---|---|
| v0.1-baseline (a477263) | 5,003 | 0 |
| v0.1-merged (f67400c) | 5,111 | 0 |
| v0.1-half-clock (0bc2113) | 5,222 | 0 |
| combined-undo-twins (1773146) | 5,573 | 0 |
| combined-undo-twins-margin (26efc2d) | 5,572 | 0 |

and three layouts made on our own computer: merged v0.1 5,111, half-clock chip 5,222, second combined chip 5,573, none different. The build's own check of the drawing against its netlist (LVS) closes the last step from netlist to drawing.

**Would it notice?**
- 25 mistakes planted in the finished netlist of merged v0.1, five kinds (`plant.py`: a gate of the other kind, swapped inputs, two registers with each other's input, an input upside down, a wrong bit of the program store): 25 of 25 found, and the answer names the registers that go wrong.
- The build of the repaired combined chip against the source **before** the repair, a few changed lines that matter only when a start comes on the very clock of a halt: 224 next values differ. (An easy one: the older source has one register that the newer chip lacks.)

**Limits.** "The same as our source", not "right": for that there are the model and the tests. The cells do what the kit's tables say. Speed is the business of timing analysis, and so is that a clock gate's enable is settled in time. The memory macro is only asked the same questions. Registers start from any content, so nothing is said about power-up that a reset would not repair anyway. For another chip the few lines at the top of `chip.py` have to change.

**Corrected the same day (108b-shared.patch).** A review, reading `same.py`, found a hole: if two registers of the source share one in the netlist, both were taken to hold the same value and only their steps were compared, never how they begin. Two registers that hold different values for ever would have slipped through, as a circuit of two registers shows (`test_same.py`). Now such pairs must be equal after a reset, pins that only one side has count as a difference, two more pins of the memory are compared, and the control asks for "it differs" and doesn't take a crash for it. Found and repaired in another thread of ours; the five builds were compared again with it, 17 pins of the memory more in each (5,020 to 5,590 values): none different, no pair of registers in one.

**Added the same day (108c-lost.patch).** With sleeping registers (idea 107) synthesis drops the names of the 112 bits of r1 to r7, and the comparison reported 45 differences that were none. `lost.py` gives each nameless
register the name of the source's register that takes the same values when a load writes it. That is only a guess, which the solver then checks like everything else. Written in another thread of ours for the combined chip,
where 5,581 values then agree and an older source still shows 218 differences; made to know the registers of this chip, too. Tests: without these names the netlist is still our chip, and two exchanged bits of r3 are found.

## The chip starts by itself (Dec 31 2026): a program out of an ordinary flash, no computer, 109-alone.patch

**Question.** Our chip is empty when the power comes on, and somebody has to load it. Many of our ideas say "no computer" and mean "after a computer has loaded it". What does it take to leave it out altogether?

**Idea.** The chip plays its own host. If two pins of the host's port say so when the reset ends (SCK high and CS_n low, which no computer in SPI mode 0 does), it reads an ordinary SPI flash and hands the bits to the host port, which can't tell the difference. So an image in the flash is simply what a computer would have sent, cut into blocks of 32 bytes with a checksum each. The flash's pins are those of Tiny Tapeout's QSPI Pmod. Seven switches and that Pmod are all that is needed: two say "start by yourself", five say which of 32 programs.

**And a program can call the next one.** It writes a number to the new register BOOT, and the chip reads that image over the running one. BOOT reaches 256 images; the chip holds one.

**Shown: who is there?** (`alone/finder.py`) A flash holds a program that listens to an unknown device and compares its shortest high and shortest low with a table, and one driver for each device of a library of 16 made-up protocols (those of idea 58). The chip has power, a flash and a wire, nothing else. It names the device, reads that driver over itself, and from then on an ordinary serial line says what the device says. **32 of 32 devices** in two libraries were recognised, with four messages in a row right. A stranger is not guessed: the chip goes on listening. Control: another device's driver understands nothing. Limits: the devices of a library must differ in their shortest pulses (the tool refuses others), pulses of 1.7 us or longer, and the device must repeat itself within a millisecond.

**Is it still our chip?** Proved: as long as nobody asks for it, every register and every pin does on every clock what it does in our chip. Also proved: only the two pins at the end of a reset or a write to BOOT begin it, and while the flash is read the host's pins do nothing, and then until CS_n has been high. Five controls fail as they must.

**Our own programs from the flash.** A plugin (`-p alone.along`) takes what a bench sends first over the host's port, puts it into a flash instead, and lets the chip start from there. The benches of 22 of our programs, unchanged: 506 tests pass, the chip started 889 times from a flash, the largest program in 2 ms. The chip's own 72 tests pass that way too (some of them only after the recorders in the bench began with the program instead of with the loading, and the image maker learned that a restart is a start). The USB adapter's bench showed that the flash's pins could twitch for a clock before the first reset; repaired. Not possible: benches that simulate two chips in one model or generate their own source (`cable`, `kin`).

**What if the flash is bad?**
- Every single bit of an image wrong once (768 bits, one at a time): never does a damaged program start, and at the second try the right one does. **The first version failed here**: three bits made a program start before its block was checked. Now a start waits until everything has arrived whole and the pins are free, unless two bits say otherwise. Control: with checksums that fit the damaged words, damaged programs do start.
- Nobody there, an empty flash, zeros, noise: nothing is written, the chip tries again, and a computer that comes later finds it as after a reset. A flash that wakes up late is waited for.
- From SCK at our pin to the answer at our pin there are 67 ns. One clock more and it doesn't start (control).

**Corrected the same day (109b-repair.patch).** A second check by another thread of ours, against the data sheet of a W25Q128JV, found three weak spots and repaired them.
- The chip held uio4 high while it read, and the program that recognises devices has the device on uio4: 3.4 ms of the two against each other. That wire is WP, which doesn't matter for reading. The chip leaves it alone now.
- A flash that another project on the same chip has left in continuous quad reading, as TinyQV wants it, missed the first command, and for 225 clocks chip and flash drove the same wire. The second try worked, but a program that asked through BOOT has only one. Eight ones before the command now wake it up.
- "No damaged program starts" was right, but not all: 8 of 1,024 single wrong bits sent a block to a wrong register, and the good second try left it there. A try that fails after the reset now resets the chip. The byte-engine's memory and the program stores keep what they got.

With it: 38 tests, the proofs repeated, 1.21 % more logic instead of 0.95 %, 0.99 % more cell area in the rough layout, 2.60 ns to spare. 50 fresh made-up jobs: 34 right by computer, 34 from the flash, the same verdict in every one. Three of the 22 programs were started from the flash again (crowd, scope, teach); the other 19 and the chip's own 72 tests were not. A computer that talks in mode 3, where SCK rests high, must hold CS_n high until the reset ends, or the chip looks for a flash.

**Made-up protocols.** 50 fresh jobs of ten kinds, on merged v0.1 loaded by a computer and on the changed chip loaded from a flash: 34 and 35 right, the same verdict in 49. The one that differs is 14 ns too late from the computer and just in time from the flash, because it meets the chip's clock at another moment.

**Price.** 0.95 % more logic. Rough layout: 0.70 % more cell area, 2.80 ns to spare in the slow corner (3.72 before). The slowest path lies in a bit-engine and touches nothing new; such a difference is what another placement gives.

**Limits.** Simulation with a model of the flash that we wrote after the common data sheets (command, clock, times, WP and HOLD, nobody else on its wires); no real flash was tried. A start is made through uio0 to uio3, so whatever else hangs on them sees that traffic, and a device there must not drive uio2 meanwhile. A program that is called over another one finds the registers as they are; an image can wash them first (idea 104), 1.5 ms. Bits that are wrong in the same place at every try are found, not repaired.

**Not new.** FPGAs have done this for decades: Lattice's iCE40 reads its configuration from an SPI flash or takes it from a computer over the same port, and can go to another image while it runs. The start-up program of the RP2040 checks what it reads from its flash with a checksum. Tiny Tapeout's TinyQV runs its programs out of the same Pmod. No code borrowed.

## Can a real computer talk to the chip, and how fast? (Dec 31 2026), verification, no chip fault, the manual corrected, 110-computer.patch

**Question.** Every test of ours loads and reads the chip over its SPI port with a computer that lives in the simulator: its clock is the chip's clock, its wires take no time, and it never breaks off. On the board the computer is an RP2350 with a clock of its own, and the way in and out through pads and multiplexer takes up to 20 ns there and back (tinytapeout.com/specs/gpio). Our manual said "SCK at most clk/8". Is that so? If not, the first evening with the real chip starts with a riddle.

**How** (`verify/computer/`).
- `window.py` walks through every order of events in steps of 1/12 of a clock: the computer moves SCK, CS_n and MOSI whenever they have rested long enough, a wire that moves within 2 steps before the chip's clock edge is read as old or as new, each wire for itself, and the chip must take every bit once and see the end of every message. Messages and pauses of any length, 3.8 million situations.
- `talk.py` plays a computer with its own clock over wires with delays into the Verilog, at 12 phases of the two clocks, and one that keeps to the limits and to nothing else ("ragged"), while it talks to another chip on the same SCK between the messages.
- `hosts.py` has the ways an RP2350 talks: its SPI block (PL022) and programs for its PIO, run instruction by instruction in Nathan Young's emulator of the PIO.

**Writing is easy.** All shortest times are one clock and the uncertainty of a wire (2.8 ns here): 19.4 ns for SCK low, SCK high, MOSI kept after the rise, CS_n kept after the last rise, CS_n high between messages. One step less of any and the search shows the story in which it goes wrong. On the Verilog writing is right even at clk/3.

**Reading is not.** MISO changes 2 to 3 clocks after SCK fell, plus the way through the pads: up to 70 ns. At clk/8 SCK rises after 67 ns. Reading right, of 12 phases, with 20 ns in the pads:

| MISO taken | clk/4 | clk/5 | clk/6 | clk/8 | clk/10 | clk/12 |
|---|---|---|---|---|---|---|
| when SCK rises, as everybody does | 0 | 0 | 0 | **9** | 12 | 12 |
| when SCK falls again | 9 | 12 | 12 | 12 | 12 | 12 |
| PIO, `in` at the rise (it sees its inputs two of its clocks late) | 0 | 0 | 0 | **0** | 6 | 12 |
| PIO, `in` as the last instruction of the bit | 0 | 0 | 12 | 12 | 12 | 12 |

So at the speed of our own manual the usual PIO program writes perfectly and never reads right on such a board, and a computer that takes MISO at the rise reads right or wrong depending on how the two clocks happen to stand. Without delays all of it is right, which is why no test has shown it. The way out costs one instruction of the PIO at clk/8 (120 MHz in the RP2350, 60 MHz in the chip, 8 bits, autopull):

```
.side_set 1
    out pins, 1   side 0 [7]
    nop           side 1 [6]
    in  pins, 1   side 1
```

**A trap.** The RP2350's own SPI block lifts CS_n after every byte in mode 0 if it drives that pin itself. The chip then takes every byte for a new message: nothing is written, everything reads 0. Mode 3 keeps CS_n low and works as well as mode 0, which the manual didn't say either. Or a program drives CS_n.

**A computer that breaks off.** `forgets.py` proves by induction, for messages of any length, that after one clock with CS_n high two host ports that were in any two states ask the bus the same and answer the same for ever: nothing is left of a message. Broken off after each of its edges, a write has written its whole words and nothing else. Pins that fall to 0 while the computer starts again do no harm. But a read that breaks off after the address has taken its word out of a queue, and nobody has it.

**A second check** by another thread of ours moved the delay of the pads: taken at the rise, clk/8 is right at all phases up to 16 ns, clk/10 up to 28 ns, clk/12 up to 50 ns. As the 20 ns come from one die at room temperature, the manual now recommends clk/12 for the usual way. It also found that the corrected manual page had left three of our chip changes (97, 99 and 109) without a place to go in: their patches no longer fitted, so their tests could not begin. All fit again, and a test in `manual/` tries every one of them.

**In the manual now** (architecture.md, section 7, and info.md): the shortest times, when MISO is right, the three speeds, mode 3 and the trap, and what happens to a transaction that breaks off, each with a test in `manual/`.

**Limits.** 20 ns was measured by Tiny Tapeout on its earlier chips in another process; ours are not made yet. The delay inside our own chip up to its edge (a few ns) and the computer's own setup time are not in the table: at clk/6 with the last instruction 5 ns are left for both, at clk/8 38 ns, so clk/8 is what the manual names. The PL022 is modelled from ARM's description. No real computer was tried. Which pins of the board's RP2350 reach the chip's SPI port, and so whether its SPI block can be used at all, was not looked up; the PIO reaches any.

**Known.** Limits of this kind stand in the data sheet of every SPI chip, and many computers have a setting that takes MISO half a clock later for this reason. Sources: Tiny Tapeout's GPIO page, ARM's PL022 description, the PyPI packages rp2040-pio-emulator and adafruit-circuitpython-pioasm (run, no code taken).

## A second read command, for computers that are fast (Dec 31 2026), a chip change, 111-early.patch

**Why.** Idea 110: with 20 ns in the pads the usual way of reading, MISO taken when SCK rises, is right only up to clk/10 (6 MHz), and with the usual PIO program of a Raspberry Pi chip up to clk/12 (5 MHz). The chip answers 2 to 3 clocks after SCK fell, and the computer looks half a period after that. Writing is right at clk/3.

**Idea.** The chip knows the next bit long before SCK falls. If it puts it on MISO after the rise with which the computer took the one before, the computer has a whole period instead of half of one.

**First version, dropped.** Always after the rise: 0.15 % less logic, because nothing hangs on SCK's fall any more. But who takes MISO when SCK falls again, as our corrected manual advises at clk/8, then reads the next bit instead, at every slow speed.

**Second version.** A new command 0x0B beside 0x03, as flash chips have a "fast read" with the same number. The computer chooses, and everything that works today stays as it is. A chip without it answers 0 to 0x0B, so a computer can find out by reading the ID. 12 changed lines in `src/braavos_host_spi.v`.

**Reading right at all 12 phases of the two clocks**, slowest divider that is needed (steps tried: 3, 3.5, 4, 4.5, 5, 6, 7, 8, 10, 12):

| way of reading | pads | 0x03 | 0x0B |
|---|---|---|---|
| at SCK's rise | 0 ns | clk/6 | clk/3 |
| at SCK's rise | 20 ns | clk/10 | clk/4.5 |
| at SCK's rise | 30 ns | clk/10 | clk/5 |
| at SCK's rise | 40 ns | clk/12 | clk/6 |
| usual PIO program (120 MHz) | 20 ns | clk/12 | clk/6 |
| the same without the PIO's input registers | 20 ns | clk/10 | clk/5 |
| the RP2350's SPI block in mode 3 | 20 ns | clk/10 | clk/5 |

So twice as fast, with a program that everybody has already.

**Proved** (`early/proofs.py`), for messages of any length and from every state:
- As long as no message begins with 0x0B, every register and pin of the port does what it does today.
- Two ports side by side, one asked with 0x03 and the other with 0x0B on the same edges: both ask the bus for the same words, the first for real and the others ahead, and whenever SCK is low MISO is the same. This holds for a memory that doesn't change meanwhile; 0x0B looks ahead half a period of SCK earlier.
- A message leaves nothing behind for the next one, also not that it was a fast one (the proof of 110, for both commands).
Each promise fails when its condition is left out.

**With every read done by 0x0B:** the chip's own 78 tests pass, and so do the 65 tests of three programs (crowd, scope, teach) with SCK at clk/4 (`-p early.along`). A fourth bench, typist with its Linux, was stopped after 270 seconds and is not counted.

**Made-up protocols.** 50 fresh jobs of ten kinds, reading by 0x0B, against merged v0.1: 30 right on both, the same verdicts and the same reasons in all 50.

**Price.** 0.07 % more logic. Rough layout: 0.42 % more cell area, mostly other buffers, and 3.77 ns to spare in the slow corner (3.72 before).

**Limits.** Simulation with the delays of 110, no real board. The delay inside the chip up to its edge, a few ns, is not in the table. Who uses 0x0B must take MISO when SCK rises, not later. Not in our chip.

**Known.** SPI peripherals that send early for the sake of speed are nothing new, and the number 0x0B is borrowed from the common flash chips. We claim nothing.

### Does everything run that we tell others to run? (Dec 31 2026) keep, 112-stranger.patch

**Question.** One of our own scripts stopped with an error when it was typed as its first line says, although all its tests passed: only pytest found a
file that it needs. Which others are like that, and what does somebody see who has nothing but this repository?

**How.** `stranger/stranger.py` collects every command from our README files, from this file and from the top of our scripts (about 300 different ones),
puts something in for the capitals (SEED, FROM TO, FILE), and types each one in a fresh copy of what git knows, without a repository around it (as from a
zip file) and without other people's programs, which our `fetch.sh` scripts get. A command may do its work, or still be at it after a minute, or say in
one line what it needs. It may not break down, and it may not end well without having done anything.

| Found, all repaired | |
|---|---|
| Stopped with a page of Python because somebody else's program was not there, and nothing said which one or how to get it | 18 commands |
| The same inside tests, which failed instead of being skipped (`events/`, `arrivals/`) | 2 tests |
| **Ended as if all were well without having checked anything**: `steal/partners.py` (32 of 32 tests skipped, five times), `real/wires.py`, `real/spikes.py` ("of 0") | 3 scripts |
| **Tested our chip instead of the changed one when called by hand**, because only pytest made the changed one: `aside/beside.py`, `chaos.py` and `split.py` said "0 devices right" and ended well, `apart.py` stopped | 4 scripts |
| Listed what is new between two files, and said nothing when the files were not there: `habits/watch.py` | 1 script |
| Needed git, so not from a zip file: `powerup/ends.py` | 1 script |
| Wrote a file and didn't say so | 2 scripts |
| Named a mode that the script didn't have: `phone/air.py nothing`, which plays sound that is no message. Written now: 40 minutes each of hiss, whistling and the phone's own tones in a random order, no message heard | 1 script |
| Not in the table of README.md: `firmware/`, `margin/`, `fastspi/`, `flips/` | 4 folders |

What needs somebody else's program now says so in one line (`lib/needs.py`). The numbers in this file didn't come from the four scripts in that state:
the tests of `aside/` give them the changed chip, and by hand they now find it, too.

**Every test directory by itself in the fresh copy**: 82 directories, 1 test failed (the one in `arrivals/`), 177 skipped, each with its reason.

**Controls.** With the mistake that began this put back, `early/proofs.py` is reported as broken; with the old `apart.py` its test fails. The judge
itself is tried on nine endings.

**Limits.** One round of each command and at most a minute: about 120 were still at work then, and what comes after that is not seen. Whether an answer is
good news a reader has to see from the last line, which is shown: "0 devices right" was found that way. Tried on one kind of computer (Linux, Python 3.13)
that has Verilator, sigrok and the Python packages of README.md; what somebody sees without those is not tried.

`python -m pytest stranger` (1 min) checks that every command names something that exists, that every folder is in the table, that whatever is missing is
said in one line, and that a script for a changed chip makes that chip. `python stranger/stranger.py run` types everything (50 min).

### The chip says how full its queues are while the host is still asking (Dec 31 2026) keep, 113-greet.patch, CHIP CHANGE

**Idea.** While a computer sends a command, the address and the dummy byte, the chip has nothing to say: 32 bits of silence in every message. Before it
fetches a word it asks how many there are (48 bits), and then fetches each word with a message of its own (48 bits for 16). Now these 32 bits tell how full
all ten queues are, and two new commands, 0x12 and 0x13, fill or empty a queue with one message. Radio chips such as Nordic's nRF24L01 send a status byte
in this place, and its payload commands work on a queue, too; nothing is claimed.

A word leaves the queue when the host takes its first bit. With 0x03 it is gone as soon as the address is there, also if the message breaks off then.

| No word lost, one engine, nobody else busy | SCK 7.5 MHz: before | now | SCK 5 MHz: before | now |
|---|---|---|---|---|
| Fetching what an engine hears | 1.94 Mbit/s | 4.62 Mbit/s | 1.28 Mbit/s | 3.16 Mbit/s |
| Feeding what an engine says | 2.07 Mbit/s | 4.62 Mbit/s | 1.36 Mbit/s | 3.16 Mbit/s |

Before: as fast as one can with the usual commands, STATUS first and then every word. With no time at all between two messages; a real computer needs some,
and the new way has fewer of them.

**Proved** (`verify/greet/proofs.py`), for any state and messages of any length. As long as no message begins with 0x12 or 0x13, the host port does the same
on the bus at every clock as ours, and sends the same from the first word on. With 0x13 the host gets the words in the order of the queue, none missing, none
twice, and a word leaves with its first bit. A message leaves nothing behind. Each promise fails when its condition is left out.

**Also tried.** The greeting against the registers, all ten queues filled to random heights, in four kinds of messages. The chip's own 78 tests and the 78
of crowd, scope, teach and touch, with every single word of a queue read and written by the new commands (`-p greet.along`). 50 fresh made-up jobs,
merged v0.1 against the same chip with the patch and these commands: 38 right on both, the same verdict and the same reason in all 50.

**Costs** 0.38 % more logic (426,526 against 424,903 µm²). Rough layout, slow corner: 674,933 µm² against 670,524 (+0.66 %),
3.66 ns to spare instead of 3.72.

**Limits.** Simulation. The queues hold four words, so the computer has to be back in time. Bytes 0 to 3 of MISO are no longer 0, which a host ignores
that follows the manual. Not tried together with 109 and 111, nor in the combined chip. The bench has no delay in the pads; MISO moves at the same clocks as
with 0x03, so what idea 110 found about reading holds here, too.

`python -m pytest greet` (10 s), `python greet/stream.py` (1 min), `python greet/proofs.py` (3 s).

**Added the same day (113b-pause.patch).** Byte 0 is fixed when CS_n falls. If that happens less than 3 clocks after SCK's last rise in a write to a queue, which the shortest times of the manual allow, it doesn't count the new word yet and promises one place too many. Found in another thread of ours, which also fitted the patch to the combined chip (all tests there pass, no layout). The manual of the patch now asks for 3 clocks, and a test shows that 3 are enough and 2.5 are not.

**Repaired the same day (113c-look.patch). Use the patch only from this version on.** Byte 3 of the greeting, for engines 2 and 3, is taken half a period of SCK after the end of the address, but the first look into the queue came at that end already. A word that arrived in between was promised, and the host got an old one in its place. Now the chip looks after it has counted. Found by the bench of the next change, which let words arrive at every clock of a message; our own had not asked this, and the proof had not either. Both do now, and the first version fails there. The chip's own 78 tests, the 78 of crowd, scope, teach and touch and 50 fresh made-up jobs were run again with the repaired chip: all right, and 35 of the 50 jobs on both chips, the same verdicts and reasons. The rates in the table are the same. 0.48 % more logic instead of 0.38, the layout was not made again.

### One gate is broken. What can this chip still do? (Dec 31 2026) keep, 114-hurt.patch

**Idea.** `silicon/` (idea 37) says whether a chip that came back from the factory is whole. If it is not, it was a chip for the bin so far, although one broken gate can hardly hurt all of it. Makers of large processors sell chips
with a broken core switched off. Can our chip say which of its parts are broken, through its SPI port alone, and do our programs then really run on the rest? **Firmware and host only, nothing in the chip changes.**

**How** (`verify/hurt/parts.py`). The engines test each other: one does something random, another one watches its pins, a CRC unit makes a number of what it sees, for all twelve pairs. Every answer knows which parts it depends on: the four
engines, the byte-engine, the two CRC units, mailbox and timer, every pin. What all wrong answers have in common is under suspicion; if they have nothing in common, everything that they need is. Every check comes to rest by itself,
so the answers don't depend on the speed of the host. 1,625 answers in 171 checks, 3.6 million clocks. That units test each other and the pattern of verdicts names the broken one is from Preparata, Metze and Chien, 1967; for a chip like ours we know of no such thing, but we have not searched for long.

**Then move the program.** `move.py` renames the engines in what the host sends: bit programs, registers, starts, pins, CRC units, and ports and events of the byte program. The 45 protocols of `heldout/`, each on one of four arrangements of the engines: all 45 right.

**Is the verdict right?** One cell output stuck at 0 or 1 in the synthesised chip, one fault for each chip, drawn at random. Then 17 programs of ours (14 of `heldout/`, USB, Ethernet and I2C of `kind/`) in the same broken chips: every pin
that the program needs on every clock, and every bit that its host reads.

| | first 2,044 broken chips | 2,044 others, after two more questions |
|---|---|---|
| nobody noticed the fault | 299 | 224 |
| noticed, and at least three engines and everything else but pins are good | 1,266 | 1,346 |
| noticed, and nothing is left | 52 | 54 |
| a program was promised to run on a chip known as broken, and ran | 13,409 of 13,409 | 13,915 of 13,915 |
| the fault was not noticed, and at least one of the 17 programs failed | 41 chips | 11 chips |

**What it taught.** Every program that failed without a warning failed on a chip whose fault nobody had noticed. The first set showed what had not been asked: a transmit queue filled to the brim, and long loops. Two more questions brought 41 such chips down to 11, on other faults
than those that had shown it. The checks of `silicon/` find 8 of these 11, and 66 of all 224, so ask both. In 1,532 of the 1,820 noticed chips of the second set the verdict names exactly one part.

**Limits.** Simulation of a netlist before layout; one stuck cell output at a time, no shorts, no slow gates, nothing inside the memory, nothing on the clock. The verdict is careful: of 17,025 programs refused on a broken chip 13,064 would have run. A fault that nobody notices is promised nothing by it: run the checks of `silicon/` as well,
and if they find a fault that these questions don't, trust no part. A program that starts engines from its byte program has to be renamed by hand. Never played on a real chip.

`python -m pytest hurt` (2 min), `python hurt/ask.py FILE` writes the questions with their answers for any host, `python hurt/breaks.py NETLIST CELLS WORK` and `python hurt/programs.py NETLIST CELLS WORK TAPES` make the table (AVX-512, half an hour),
`TAPES=folder PYTHONPATH=. python -m pytest -p hurt.tape kind` makes the tapes, `PLACE=2310 PYTHONPATH=. python -m pytest -p hurt.move heldout` moves the programs.

### Both together: a fast computer empties the queues (Dec 31 2026) keep, 115-swift.patch, CHIP CHANGE

**Idea.** Ideas 111 and 113 change the same file and help in different ways: with 111 every bit of the answer is there half a period of SCK earlier, with 113 one message says how full the queues are and empties them. Each was made against our chip alone. Joined, they
should give what neither gives: an ordinary SPI host on a real board, which takes MISO when SCK rises, fetching several Mbit/s without a lost word.

**What joining took.** Commands 0x0A, 0x0B, 0x1A and 0x1B are 0x02, 0x03, 0x12 and 0x13 with bit 3 set: early. The chip knows the command only when its last bit has come, and by then byte 0 of the greeting has gone out at the usual times, too late for a fast host. So for early writes
byte 2, which speaks of the other direction, repeats byte 0. This was also where a fault in 113 showed (113c).

| 100 words, none lost; MISO taken at SCK's rise, 20 ns in the pads, 200 ns between messages and to think | SCK | fetches |
|---|---|---|
| An SPI block, usual commands (STATUS, then each word) | 6 MHz, wrong at 10 | 1.54 Mbit/s |
| the same with 113 | 6 MHz, wrong at 10 | 3.75 Mbit/s |
| **with 115** | 10 MHz | **6.00 Mbit/s** |
| | 12 MHz | **6.67 Mbit/s** |
| The usual PIO program of a Raspberry Pi Pico 2, usual commands | 5 MHz, wrong at 6 | 1.28 Mbit/s |
| the same with 113 | 5 MHz, wrong at 6 | 3.00 Mbit/s |
| **with 115** | 10 MHz, wrong at 12 | **5.45 Mbit/s** |

**Proved** (`verify/swift/proofs.py`), for any state and messages of any length. As long as no early command comes, every register and pin does what it does with 113. 0x0A and 0x1A do the same on the bus, clock for clock, as 0x02 and 0x12. 0x0B asks for the same words as 0x03, and the host finds the same bits.
With 0x1B the words come in the order of the queue, none missing, none twice, a word leaves with its first bit, and what the greeting has promised is there. A message leaves nothing behind. Each promise fails when its condition is left out, and four mistakes planted in the port are all found.

**Also tried.** The chip's own 78 tests with every message in its early form; the 78 of crowd, scope, teach and touch (`-p swift.along`, SCK at clk/6). 50 fresh made-up jobs, merged v0.1 against the same chip with the patch and these commands: 35 right on both, the same verdict and the same reason in all 50.

**Costs** 0.25 % more logic (425,968 against 424,903 µm²; less than 113 alone, which is the synthesis tool's mood). Rough layout, slow corner: 674,879 µm² against 670,524 (+0.65 %), 3.31 ns to spare instead of 3.72.

**Limits.** Simulation; no real board. Who takes MISO when SCK falls must not use the early commands. With 0x0B the first word is taken out of a queue at the end of the address, as with 0x03. The Raspberry Pi's program runs in an emulator, and what its processor does between messages is only the 200 ns. Not tried in the combined chip, nor with 109.

`python -m pytest swift` (15 s), `python swift/rate.py` (10 min), `python swift/proofs.py` (3 s).

### A USB device at full speed, five clocks a bit (Dec 31 2026) keep, 117-full.patch, program only

**Idea.** Our USB programs were all slow ones (1.5 Mbit/s): mouse, keyboard, adapter. Full speed is eight times as fast. At 60 MHz a bit then lasts five clocks, one instruction of the byte-engine, and an answer has to begin 6.5 bits after the question, 32 clocks. Raspberry Pi's PIO does this
with a program at 120 MHz (Pico-PIO-USB by sekigon-gonnoc; known by its description, nothing taken). We have half of that, no change of the chip, and 512 words.

**What it is** (`verify/full/`): a USB-to-serial adapter that needs no driver. Two engines are the USB port, two the serial line (115,200 baud), the byte-engine does all the rest in 436 words.

**How a program can be faster than its own answer.**
- The receiver finds the end of a packet by itself, and the checksum stands still from then on.
- The sender, once armed, starts the first eight bits of the answer (SYNC) by itself, and even the ACK behind it. Meanwhile the byte-engine reads the checksum. If it is wrong, it breaks the answer off after 9 to 12 of its 16 bits. For a computer that is as good as none.
- Everything slow (requests, characters, the next packet) is a task that lets go every few instructions, so no packet is ever missed.

| Checked by a computer model that knows the standard | |
|---|---|
| 580 random conversations, 2 to 30 bits between packets, damaged, repeated, lost and other devices' packets between them | 158,000 answers, none wrong, 4.8 to 6.4 bit times after the question (2 to 6.5 allowed) |
| Every single bit of 11 packets wrong, at random moments | no ACK, but for one bit that harms nobody (below) |
| All 127 addresses; a bus reset at any moment; packets that are too long | right |
| The computer's crystal ±2,000 ppm off (allowed: ±500); edges that shake by ±12 ns at 600 ppm | right; at ±2,500 ppm it fails |
| **An unchanged Linux kernel** in an emulator, its driver cdc-acm, a program that writes into /dev/ttyACM0 | "new full-speed USB device", 24 of 24 lines of 1 to 119 bytes came back from the device at the serial line |

**What the tests found, all repaired.** One packet in 64 ends with a stuffed bit; the engine then takes one bit too many, and the sum is another one. Packets at round distances (2, 3, 5 bits) were all right, at any distance one answer in 5,000 came up to half a bit too late: now an answer to IN waits for the same event in any
case, so it always comes at the same time. An ACK between the computer and another device is so short that it could fall between two looks of the program. After a broken answer a word stayed in a queue, and the next packet was misunderstood.

**Limits.** Simulation; no cable. Without the delay of real pads, which may add a quarter of a bit: the latest answers would then come 6.6 bits after the question, a little later than allowed, though a computer waits for at least 16. When one bit of a packet's checksum (always the first one) is damaged and the packet ends with a stuffed bit,
it may be taken all the same; its text is right. A disturbance just before a packet can cost that packet, the computer then asks again. If the computer does not ask for 0.4 ms, characters are lost (drivers ask all the time). Packets of 8 bytes, one baud rate, the
program store is full. A device needs 1.5 kΩ from D+ to 3.3 V, and something that can stand 12 Mbit/s on the board.

`python -m pytest full` (3 min; with `linux/fetch.sh` also the kernel), `python full/kernel.py`, `python full/full.py`.

### The checksum as a pin (Dec 31 2026) keep, 118-sum.patch, CHIP CHANGE

**Idea.** Idea 117 showed where our chip is slow: an answer that may only come if the checksum was right. The bit-engines are quick but know nothing of the sum, the byte-engine knows it but takes its time. So let an engine see it, as one more wire that a lane can choose. Serial chips have had a "checksum right" bit since Zilog's SCC
in the 1980s, for their processor to read. Here it goes to a program that is standing at the pins.

**Change.** Lane inputs 14 and 15 were free. 14 is high while CRC0 holds the value that it holds after every message with a right sum, 15 the same for CRC1. That value goes into the high half of INIT, which sums of up to 16 bits don't use, so no register is added but one bit a unit. An engine sees it three clocks after the clock that sampled a bit.

| Made-up protocols, a checksum of 5 to 16 bits each (`sum/reply.py`), 40 of them, 320 right messages and 160 damaged | the answer comes | engines busy with it |
|---|---|---|
| usual: the receiver calls the byte-engine, which compares the sum and rings back | 37 clocks after the message, 617 ns | receiver, byte-engine |
| **with the pin** | **6 clocks, 100 ns** | receiver alone |

No damaged message was answered, no right one missed, either way. The byte-engine can do something else meanwhile, 37 clocks only hold when it has nothing else to do.

**The full-speed USB device of 117 with it** (`sum/usbsum.py`):

| | 117 | with the pin |
|---|---|---|
| a damaged data packet | the answer begins and breaks off after 9 to 12 bits | silence, as the standard says |
| one wrong bit that got through (a stuffed bit at the end) | in some packets | none |
| answers after | 4.8 to 6.4 bit times | 4.8 to 6.2 (6.5 allowed) |
| words of program | 436, none left | 415, 21 left |

The sender looks three clocks after both lines went low. If a stuffed bit was the last one, the receiver takes one bit more two clocks later, and the sum is wrong again: too late to matter. All tests of 117 that make sense here pass, the unchanged Linux kernel too, and 150 more random conversations with all kinds of trouble (39,430 answers).

**Also good for** an address of 16 bits, or any pattern: with the polynomial 1 the unit simply holds the bits, and the engine itself knows whether it is meant (the reflex table compares 8).

**Proved** (`sum/proofs.py`), in every state of the chip: as long as no lane chooses 14 or 15, every register and every wire between the blocks is what it is without the patch.
The chip's own 78 tests: 78 of 78 pass. 50 fresh made-up jobs, merged v0.1 against the same chip with the patch: 33 right on both, the same verdict and the same reason in all 50.

**Costs** 0.47 % more logic (426,900 against 424,903 µm²). Rough layout, slow corner: 675,019 µm² against 670,524 (+0.67 %), 3.41 ns to spare instead of 3.72.

**Limits.** Simulation. Up to 16 bits: Ethernet's and FlexRay's sums are longer. The pin is also high by accident now and then in the middle of a message (one bit in 65,536 with 16 bits), so a program must look at the end only. IN tokens with a wrong sum still get a broken answer in the USB device: their five bits are compared by the byte-engine. Measured later on the combined chip with the pads of a real board in both directions, crystal off by 600 ppm, edges off by 20 ns in all: 118 answers at 6.48 bit times at the latest (0 over 6.5), 117 at 6.49; at 30 ns 118 is late about one answer in ten. So 20 ns is the edge, not a reserve; a device with its own fixed cable may take 7.5. After a SYNC that breaks off the computer now and then has to ask a third time (9 of 11,340), never a fourth. Two sentences were missing in the patch's manual, found in a review (118b): a verdict is one clock old if the end of a message shows only one clock after its last bit; and the second unit's SEARCH compares all of INIT, so it needs 0 in the high half.

`python -m pytest sum` (2 min), `python sum/reply.py` (10 s), `python sum/proofs.py` (10 s), `python sum/usbsum.py`.

### One gate is only slow. Do our checks notice? (Dec 31 2026) keep, 116-slow.patch

**Idea.** Ideas 37 and 114 break a gate for good. A chip from the factory can also be right and late: a thin wire, a weak transistor. Then every answer is right with a slow clock and some are wrong at 60 MHz, and programs that ask "does the gate still work" need not see it.
The worst case is easy to simulate: one output becomes 1 (or 0) a whole clock too late, every time. The literature calls it a transition fault, and testing for it with a processor's own programs is known too (among others by groups in Turin and Montpellier). We asked it of our own checks.

**Built.** `silicon/faults.py --slow` and `hurt/breaks.py --slow`. A second simulator, one chip at a time and written another way, agrees on 120 chips to the clock.

| 2,044 late outputs, drawn at random | |
|---|---|
| noticed by the factory checks of `silicon/`, 12 rounds of them (24 rounds notice 93 % of the stuck ones) | 1,015 |
| noticed by the questions of `hurt/` | 1,078 |
| spoil at least one of 17 real programs on every one of its pins and clocks | 369 |
| of these unnoticed by `silicon/` / by both | 49 / 15 |

**So a late gate hides much better than a broken one.** Half of them are harmless in everything we tried: the output has settled long before anybody looks. Of those that spoil a program, one in eight passes the factory checks. Most lie on the way from an engine's program counter to the next instruction: our random programs were 12 instructions long,
so the upper address bits hardly ever changed on the clock on which it counts.

**A new kind of question,** `wide`: random programs that jump about in all 31 words of an engine's store, and a byte program with six times as many branches. 12 rounds of it notice 39 late gates that nothing noticed before; 12 more rounds of the old random programs only 27. Unnoticed spoilers: 41 instead of 49, 10 with both. `silicon/checks.py` asks it now, a good chip passes at any pace of its host,
and a test plants one: bit 4 of an engine's address rises a clock late, `wide` sees it, the older kinds don't.

**The promise of idea 114 holds.** On chips that `hurt/` knows to be late somewhere, a program that needs only parts called good ran in 8,524 of 8,524 cases. What is left are the 28 late chips that `hurt/` itself doesn't notice and that fail a program all the same: run the factory checks as well, then it is 15. A review then drew the 2,044 late gates in a FINISHED LAYOUT rather than the netlist used here (seed 1161): `hurt/` noticed 1,182, `silicon/` 1,118, one of the two 1,292, and all 9,427 promised runs on chips known broken were right. But 26 harmful late gates went unnoticed by anything (against 10 here), and 6 of those are hold cells, which exist only after layout. So in a finished layout more harmful late gates stay unnoticed than in the netlist before it.

**What is good about it:** the same questions, asked with a faster and faster clock, tell how much room a real chip has, and `hurt/` tells which part gives up first. The board's clock can do that. Not tried, there is no chip yet.

**Also repaired: 114b.** One question of `hurt/` was meant to fill a transmit queue to the last place, but the engine was running and emptied it faster than SPI can fill it. Found in a review by another session, which also wrote the test that counts the words. Now the engine rests while the queue fills. The table of idea 114 on 2,044 new broken chips:

| | |
|---|---|
| nobody noticed the fault | 196 |
| noticed, and at least three engines and everything else but pins are good | 1,386 |
| noticed, and nothing is left | 60 |
| a program was promised to run on a chip known as broken, and ran | 14,067 of 14,067 |
| the fault was not noticed, and at least one of the 17 programs failed | 11 chips |

**Limits.** A whole clock late is the worst case; a real late gate is late by less, and is then noticed by less. One gate at a time, netlist before layout, nothing on the clock or inside the memory. That a late gate is harmless is shown for these programs only.

`python silicon/faults.py NETLIST CELLS WORK VECTORS --slow`, `python hurt/breaks.py NETLIST CELLS WORK --slow`, `python hurt/programs.py NETLIST CELLS WORK TAPES --slow` (AVX-512, half an hour), `python -m pytest silicon hurt`.

### Is there a shorter way? A search instead of a clever head (Jan 1 2027) keep, 119-shorter.patch, tool

**Idea.** Our byte-engine programs are written by hand and often full to the last word of 512. Massalin's superoptimizer (1987) tried all short programs for the 68000 until one did the same as a given one, and found ways that no one had thought of. Our byte-engine has only 16-bit words and few instructions: 12,000 that calculate.
So for up to three instructions ALL shorter ways can be tried in a fraction of a second.

**How** (`verify/shorter/`). `needless/` (idea 100) already says which values a register can have at a place, and which registers and flags are still needed behind it. Every one to four instructions of a program that only calculate are a question: does anything shorter do the same? `search.cpp` tries every way with none, one or two instructions
on 64 examples, and with three from the registers and numbers at hand. The result may end up in another register if the instruction that puts it out can take it from there. What passes the examples goes to a solver (Z3), which proves it for every value or finds the one where it is wrong.

| Our programs | |
|---|---|
| looked at, one of each kind | 83, 23,969 words |
| with at least one shorter way | 81 |
| instructions less (with `--code-is-not-data`) | 405 (1.7 %) |
| most in one program | 13 of 343 |

**So by hand we were within 1.7 % of what this search can see**, mostly habits: `ldi r2, 16; add r2, r1` is `addi r2, r1, 16`. But some ways nobody here would have written:

| before | after | why |
|---|---|---|
| `shri r7, 2; andi r7, 0x7F; ldi r4, 0x80; or r7, r4` | `shri r7, 1; lui r7, 1; shri r7, 1` | put the 1 in while the number is one place too high |
| `ldi r1, 0xA9; sub r1, r5` | `cmpi r5, 0xA9` | only "equal?" is asked, so the order is free |
| `mov r6, r1; shri r6, 8; andi r6, 1; cmpi r6, 0` | `lui r7, 1; and r1, r7` | r7 had a low byte of 0, and nobody needs r1 any more |
| `mov r1, r7; xor r1, r6; and r1, r2` | `xor r6, r7; and r2, r6` | the USB device of 117, our tightest program: one word of 436 |

**Checked.** Random programs run in the golden model before and after, every access in the same order with the same numbers. `-p shorter.along` puts the shorter ways into every program that a bench loads, with a `nop` for each instruction saved, so that nothing moves and no clock changes: 326 tests of 17 benches are right that way, 333 instructions less in 94 programs (the benches run under `--code-is-not-data`), a real Linux kernel as the other end among them. Controls: a way that is wrong for one value in 65,536 passes examples and is refused by the solver; if more is needed behind,
or less is known before, nothing gets shorter.

**A bug, found by a review and repaired (`119b`, use only with it).** The store of proved answers was keyed on the values of only the registers the OLD instructions touch. A shorter way can read ANOTHER register, so an answer proved where (say) r6 held 0x180 could be reused where r6 held something else. On 219 real programs 49 of about 1,250 uses were wrong this way. The key now holds every register, so each answer is proved for its own place: 0 of 31,175 runs then differ. A test that fails before the fix and passes after guards it. A plain run from a program's start reaches these places almost never, so the check starts right before the place with registers drawn from the analysis of idea 100.

**A second gap, repaired (`119c`).** A program may read its own instructions as data with an `ld` from code, so shortening an instruction could change what a later `ld` reads: in `ldi r1, 0xAB; ld r2, [r0+0]` the first word is of no use and would become a `nop`, but the `ld` reads it. The tool now leaves any word an `ld` may read unchanged (the memory repeats every 512 words, so every copy is covered). Most programs have an `ld` whose address the analysis cannot pin down, and then nothing there is changed; with `--code-is-not-data` the author promises such reads never meet an instruction, and known addresses are still checked (`kin/`, which hands on and adds up its own code, must not promise it). The 405 and 333 above are with that promise; without it the tool changes far less. 7 more tests, one failing before the fix.

**Limits.** Only instructions that calculate, in a row, without a jump into them: loads, ports and branches stay where they are. Three-instruction answers are not searched completely. It says nothing about a better plan for the whole program. Programs where pauses matter must be tested again when words really go; we have not rewritten any, the contest's firmware is unchanged.

`python -m pytest shorter` (2.5 min), `PYTHONPATH=. python -m pytest -p shorter.along full` lists them for any bench.

### A clock of 17 ns, a pin in steps of 0.4 (Jan 1 2027) works, simulation: 120-fine.patch (after 119)

**Idea.** Everything in our chip happens once a clock, 16.7 ns. Much of what a wire tells is finer. Another contest entry, Vernier (danieltyukov), places its output edges with calibrated delay lines; FPGAs have such a delay in every input pin, and memory controllers use them to look at fast data at the right moment. What does our chip gain from one, and how cheap can it be?

**The chip change** (`verify/fine/fine.patch`): a chain of 63 delay cells in six parts, 1, 2, 4, 8, 16 and 32, each with a way around it, and one register, LATE. Lane input 21 is then any two-way pin as it was 0 to 63 cells ago, a cell is 0.25 to 0.6 ns. Nothing measures or stores anything: a signal that repeats is looked at again and again with other settings, as a sampling oscilloscope does.
**The chip knows its own cells:** one more bit and the delay listens to itself, inverted. It then swings, an engine counts 512 swings, and the crystal says how long they were. So heat, voltage and the factory don't matter.

| | |
|---|---|
| more logic | 0.39 % |
| rough layout | fits the same tiles, 3.91 ns to spare in the slowest corner (3.72 before) |
| for who doesn't use it | proved: every register and wire as before; the chip's own tests 78 of 78; 50 new made-up jobs as the chip without it |
| all 64 delays as the chip works them out, 2,000 simulated chips from -40 to 125 degrees | half of the chips to 0.33 ns or better, the worst 0.75 |

**First use: a cable to a hand's breadth** (`ruler.py`). Idea 66 finds the length of a cable from the echoes of ordinary messages, in steps of 1.7 m, one clock. With 64 messages and 64 settings, and the same for the moment when the edge leaves our own pin, 24 cables of 0.5 to 40 m, any protocol, any chip between the corners, a receiver that switches anywhere between 40 and 60 % of the voltage, edges that take 3 ns and more:

| error | half of them | worst |
|---|---|---|
| straight away | 4 cm | 18 cm |
| after measuring one cable of known length | 1.1 cm | 4 cm |

**Second use: 60 Mbit/s, a bit on every clock** (`double.py`). A device that answers on both edges of a 30 MHz clock, as fast memories do, its answer 4 to 50 ns late and 4 to 9 ns of every 16.7 unsteady. The chip lets it send words that it knows, tries the settings and stays in the middle of the good ones. Then 300 words in a row, without a pause, into the byte-engine's memory
(ten words in exactly 160 clocks): 78 of 78 frames right, from 26 devices. Without the delay 57 of 78: whoever looks once a clock has no choice when.

**Checked.** The simulator of our benches knows no time between two clocks, so there the delay lies outside the chip. iverilog with cells that take their time says the same for all 64 settings in three corners (`cells.py`). Without the knowledge that a swing of less than two clocks looks slower than it is, cold chips would be wrong by nanoseconds: the cold corner is in the tests.

**Limits.** Simulation. The cable is ideal but for loss and rounding; real pads add noise, and how evenly real cells are made is a guess (3 %). The pin must not change while a setting is changed. The layout needs one more line that tells the timing tools to leave this path alone (`fine.sdc`); without it they try to repair a delay that is meant. Nothing claimed as new: time measurement by delay lines and read levelling are common.

`python -m pytest fine` (5 min), `python fine/ruler.py 3`, `python fine/double.py 0 1`, `python fine/proofs.py`.

### Is every row of the register manual true? (Jan 1 2027) works, nothing wrong found: 122-fields.patch

**Idea.** Idea 106 asked whether every sentence of `docs/architecture.md` is true and found six slips. It left out the table of `docs/registers.md`, the one page a user of the chip reads most: 33 registers, 141 addresses, each with a reset value and an access kind (rw reads back, ro is read only, rc the chip changes, w1c a write of 1 clears, wo only acts, fifo pushes and pops). This test reads that table and holds the chip to it.

**How** (`verify/fields/`). `parse.py` reads the table back into registers and fields, with the numbers as they stand, so a wrong address, reset or access makes a test fail. `check.py` drives each register over the host port:

| what is asked of the chip | how many | result |
|---|---|---|
| a reset value, all bits readable: reads that after a reset | 121 addresses | all right |
| every field rw: reads back whatever is written | 99 addresses | all right |
| the identity is its constant and a write does not change it | 1 | right |

and one hand-written check for each of the other kinds, so that rc, w1c, wo and fifo are tried too, not only read from the table: the timer counts clocks (rc); a program raises the IRQ flag and a write of 1 clears it (w1c); GCTRL starts an engine on a write and shows it running, STOP stops it (rc and wo); a word written to a transmit queue raises its level and its count (fifo). All right.

**Nothing wrong was found:** the table and the chip agree everywhere. `registers.md` is generated from `sw/braavos/spec.toml`, so this also says the generator and the chip still march together.

**Controls** (the test can fail). A copy of the manual whose identity reset is changed to 0xC400 is caught by the reset check; a copy that calls the read-only identity rw is caught by the read-back check, because a write to it does not stick.

**What is left to the other suites, and why** (named in `check.py`, so a new register cannot slip through untested): the registers that mirror the engine's live state (STATUS, PC, Y, BYTE_STATUS, the queue levels) are read by the suites that make those states; a unit's FEED and the queues themselves act on a write or a read and are driven by the CRC and receive suites; CFG has a bit that reads 0 in the first unit and a live BUSY bit, so its rw bits are exercised by the mend and sum suites.

**Limits.** Simulation, the golden Verilog. Reads and writes over the host port only; it does not prove a register right in every state, only that its access and reset are as the manual says. The descriptions in words (the "Meaning" column) are not checked here.

`python -m pytest fields`, `python fields/parse.py`, `python fields/check.py`.

### A lane that does not jump at a spike (Jan 1 2027) keep, 123-steady.patch, chip change

**Idea.** Real buses are noisy. An I2C or SMBus front-end must ignore a spike of up to 50 ns on the
line (the bus spec calls for it), and parts like the STM32 give every input a short digital noise
filter. Our lanes took the synchronised pin straight, so a single-clock glitch on a wire was read as
data. Idea 123 gives each lane an optional filter: the level the engine sees changes only after the
pin has held the new level for a set number of clocks, so a shorter pulse is ignored.

**How** (`verify/steady/`). A new per-engine register FILTER at +0x1A: bits 3:0 switch the filter on
per lane, bits 6:4 give a length of 0 to 7. For a lane that is on, a small counter watches the raw
synchronised input; the filtered value is adopted only once the input has differed for length+1
clocks, so a pulse of up to `length` clocks never reaches the engine and a change that lasts longer
arrives length+1 clocks late. A lane that is off tracks the pin exactly, so switching the filter on
later is glitch-free and, with every lane off (the state after reset), the engine sees the pin just as
before. The filtered value feeds everything that reads the lane: the edge and clock-recovery logic,
`jmp pin`, `wait`, and the receivers.

| what | result |
|---|---|
| a pulse of 1 to `length` clocks, over lengths 1-7 and both idle levels | never reaches the engine |
| a change held longer than `length` | reaches the engine, length+1 clocks late |
| a 400-clock random stream against the model | the same on every clock (the two sync flops aside) |

**Checked.** The filtered input is brought out of a copy of the chip and watched clock by clock, then
compared with `model.py`: equal everywhere. With the filter off the whole fuzz suite passes, and 50
fresh made-up jobs on the combined chip give the same result as merged v0.1 (the chip's own name
aside), so nothing changes for who does not use it. Control: with the filter off a one-clock pulse does
reach the engine, so the suppression above is the filter's doing and not the bench's. 20 tests, a few
seconds.

**Cost.** About 2.05 % more logic (424,903 to 433,634 um2 in a rough Yosys mapping): four lanes on each
of four engines, a held bit and a three-bit counter each. Off by default. No layout yet; it is a small,
optional add, not put forward for the submission chip on its own.

**Limits.** Simulation. The filter delays a filtered lane by length+1 clocks, so it is for slow noisy
buses (I2C, SMBus, 1-Wire, an open-collector interrupt), not for a fast line where a clock matters; a
receiver's own timing must allow for the delay. One length per engine, shared by its four lanes. On the combined chip there is also a half-clock-early sample of the pin (for half-clock mode) that goes around the filter and its guards watch the raw pin, so a plain port has a hole; the port that filters that path too is `steady-on-combined.patch`. The
50 ns figure is the I2C spec's; at 60 MHz that is a length of about 3. Credit: the I2C-bus
specification's spike suppression and the STM32 digital noise filter (the idea, not their code).

### Is every row's meaning true, not only its access? (Jan 1 2027) 17 behaviours checked, the rest named: 124-meaning.patch

**Idea.** Idea 122 held the chip to each register's address, reset value and access kind, the columns a table can be read back from. It left the one column a person actually reads: the "Meaning", the words that say what a field does. A field can read and write back correctly and still not do what the manual claims. This test turns those words into behaviour on the chip.

**How** (`verify/meaning/`). Each entry of `CHECKS` names a `(register, field)` whose description is exercised over the host port and proved, seventeen of them:

| the field | the meaning, made to happen |
|---|---|
| `CTRL.RUN` / `CTRL.RESTART` | a write of 1 starts a halted engine and 0 stops it; a restart jumps it back to `START` while it runs |
| `PC.PC` | reads the current instruction, but a write to its low four bits sets the four lane levels instead (the slip idea 106 found), and `LANES` then shows them |
| `FLAGS.RING` / `UNRING` + `STATUS.DOORBELL` | ringing raises the doorbell the host sees, unringing lowers it |
| `TXFIFO.DATA` + `STATUS.TX_LEVEL` | a word put in the send queue raises the level and the count |
| `STATUS.TX_FULL` | filled word by word, the queue sets full when it can take no more and refuses a further word |
| `FEED.BYTE` + `CFG.WIDTH` | a byte fed through the CRC comes out as a width-16 textbook CRC (an independent model), so a wrong polynomial would show |
| `LANECFG` four bits, `PINSEL`, `LANEIN`, `GCTRL`, `HOST_IRQ` | open-drain, invert-in, invert-out and output-enable each change what a routed pin shows; the rest drive or read their named effect |

**Controls** (the test can fail). A claim that the opposite of `CTRL.RUN` holds (that a write of 0 starts an engine) is false on the chip and is caught; the CRC check compares against a golden model, so a wrong width or polynomial parts from it.

**Nothing is silently skipped.** Every field of `docs/registers.md` is accounted for: 17 checked here, 14 exercised by a sibling check in the same file, 9 whose meaning is only the access or reset that idea 122 already proves, and 52 named in a `TODO` list, each with the reason it is hard. The hard ones all need a running program and lane stimulus that a host-register poke cannot give — the reflex slot, the send and receive framing (`SHIFT`, `CODE`), side-set, the mailbox, the live `STATUS` mirrors of engine events, the read-only counters, the CRC's tap and flipped-bit search. The protocol suites (`kind/`, `serdes/`, `events/`) drive those today; `kind/kind.py`'s I2C target is the end-to-end witness that the reflex's match, mask, count and value drive a target's acknowledgement.

**Limits.** Simulation, the golden Verilog. Host-port reads and writes only, so the fields that move solely during live reception are named for a later fire rather than turned into their own minimal meaning check. Extends idea 122, which did access and reset for all fields.

`python -m pytest meaning`, `python meaning/check.py`.

**Strengthened by a review (Jan 1 2027).** A sibling review turned the whole TODO list into real checks: `verify/meaning/more.py` shows every field that needed a running engine on the chip — a short bit- or byte-engine program, levels driven at the pins, the result read back — so nothing is left merely named. It also tested the tests, planting 69 faults in the Verilog, about one per field: the first seventeen checks caught fifteen, the new ones sixty, together all sixty-nine. Three of the first checks passed too easily and are now backed by a check that watches the wire, not only a count: a damaged transmit word (the level count was right but the bits were not), a chip clocked twice as slow (two dividers were only compared with each other), and the CRC width (it had been fixed at 16). One line of the manual was too broad and is corrected with no chip change: `SSCFG.DIFF` drives the neighbour lane only for `OUT TSR`; `OUT 0`, `OUT 1` and `REFLEX` leave it alone. (Two notes from the review, not about this idea: `meaning/` and `fields/` both hold a `check.py`, so run one folder per `pytest` call; and on the branch `manual/` already fails one of 67, `fine.patch` from idea 120 touching `info.yaml`, which is idea 120's to settle.)

## The chip drives a strobed parallel bus by itself (Jan 1 2027): an HD44780 LCD in 4-bit mode, 125-panel.patch

**Idea.** Everything the chip had emulated was a *serial* line — one bit at a time on one or two wires. A whole family of devices is *parallel and strobed*: several data lines that are read on the edge of a separate enable. The commonest is the Hitachi HD44780 character LCD, which in 4-bit mode takes RS (command or data), an enable E, and four data lines D4–D7, a byte as two nibbles latched on E's falling edge (credit the HD44780 datasheet). This asks whether the chip can speak that by program alone, with no new hardware.

**How** (`verify/lcd/`). Two bit-engines run in lockstep — started on the same clock and stepped at the same divider, so in simulation they stay aligned cycle for cycle. Engine 0 holds the data nibble on D4–D7 (pins 0–3); engine 1 drives RS (pin 4) and pulses E (pin 5). Each nibble is three equal steps, E low, E high, E low, and engine 0 re-drives its nibble across all three so the lines are steady through the pulse. The program is immediate `set` instructions, no FIFO, so it is fully deterministic. It clocks out a minimal bring-up sequence: three 8-bit kicks, engage 4-bit, a function set, then the character `H`.

An independent golden model (`hd44780.py`) watches *only the pins*, the way a real panel would: it arms on the idle-low line, finds each falling edge of E, latches D4–D7 and RS, pairs the nibbles into bytes once the 4-bit interface is engaged, and times the E high pulse against the datasheet minimum. It reads back exactly the bytes the controller would — `0x30 0x30 0x30 0x20 0x28` then data `0x48`.

**Controls** (the test can fail). A run with one fewer strobe leaves the high nibble of `H` unpaired, so the character never reaches the panel and the bytes fall one short. A run with a short divider drives the same bytes but an E pulse under the datasheet's 450 ns, which the timing check rejects.

**Limits.** Simulation. A bit-engine store holds 32 instructions, so the immediate-instruction program covers the bring-up and one character; a longer message would stream its nibbles from the send FIFO in a short loop, which is left for later. No real panel; RW is tied low (write only). Program only, no chip change — it runs on merged v0.1.

`python -m pytest lcd`.

**Corrected and completed by a review (Jan 1 2027).** The first program above drove the lines in the right order but gave the display none of the data sheet's pauses (40 ms at power-up, 4.1 ms, 0.1 ms, then about 53 µs a byte) and never switched it on (`0x0C`), so a real panel would have stayed blank — "faithful" was too strong, and a strict model shows the glass stays dark. The full version is `display.py` (147 instructions): the byte-engine alone drives the six wires, writing the four lane levels to a bit-engine's register `0x0F`, keeps every pause by the timer, switches the display on and lays out 16×2 with line wrap — and at the same time it listens to a device on a serial line (8N1) and shows what it says as text, no computer. Judged by `strict.py` (an HD44780 by its data sheet, with busy times and Fig. 24), 120 of 120 random texts at 9,600–115,200 baud come out right, and 20 of 20 mistakes planted in the program are caught. `test_display.py` runs all of it (33 tests) and also proves the first program leaves the glass blank. Limits: simulation, no real panel; printable ASCII 32–125; a run of very short lines at full speed eventually fills the 256-word buffer, since ending a line can take up to 1 ms. Credit the HD44780U data sheet.

### Does the byte-engine always go on? A proof that it never silently stalls (Jan 1 2027), verification, 126-onward.patch

Our block proofs (`prove/`, and `atonce/` for two things on one clock) show what each instruction *does*: one clock from any state, the Verilog agrees with the model. They say nothing about *progress* — that a running engine keeps retiring instructions instead of sitting forever in a transient state. Those proofs do pin down the phase — the full model-equivalence proof, `prove --only byte`, refutes a wrong next-phase, the planted stalls below among them — but none states *progress* as a property in its own right: that a running engine keeps retiring instructions, and within how many clocks. Progress is what only fuzzing had ever reached, never a proof.

This proves progress directly, on the byte-engine block alone, with z3. The byte-engine is a six-state machine (fetch, fetch-wait, execute, memory, memory-wait, wait-for-event). The only states it may sit in on purpose are: a halted fetch (the HALT instruction asked it to stop); a fetch or memory step blocked on a bus the arbiter has not granted yet (bounded by the arbiter, not the engine); and wait-for-event while its awaited event is genuinely absent. One-step lemmas prove every other edge: execute always leaves in one clock (it can never loop on itself), wait-for-event wakes the clock after its event arrives and rests only while it is absent, a running non-halted fetch always raises a bus request (it never idles with the bus free), and each bus-blocked state leaves the moment its grant or read comes back. A further lemma proves the state register never leaves its six legal codes, so the theorem may assume a reachable state. The headline, `no_silent_stall`, puts it in one claim: given a responsive bus and no legitimate event-wait, a running non-halted engine always moves in a single clock — its state changes, its program counter advances, or it raises a fresh bus request. By the same argument the instruction proofs use (one clock from an arbitrary state covers all time), this holds for any number of clocks: the engine can only ever rest in one of the three intended ways, never in a silent stall.

Two controls show the proof bites. Freeze execute so an arithmetic instruction loops on itself, and `exec_advances` and `no_silent_stall` fail. Break the wake so an engine waiting on event bit zero can never leave, and `waitev_wakes` and `no_silent_stall` fail. Neither fault changes what an instruction computes; each simply stops the engine going on. Eleven lemmas, about 2.5 seconds, nothing wrong found on the base chip.

Strengthened by a review: `no_silent_stall` is handed a grant and a read answer every clock, so a fault that waits for a read it never asked for still looks alive — three such faults (an add that waits, a store that waits, a load that never asks) pass all eleven lemmas yet stop a real chip dead. `within.py` closes the engine with the real arbiter (the host wins the bus; a read answer comes two clocks after a grant and only then) and proves the true statement: a running engine retires an instruction at least every nine clocks, and nine is the smallest true bound; the host port is proved never to ask twice inside fourteen clocks, so it can delay the engine but not starve it; a restart with a read in flight does no harm. Six such stalls are all caught, and on the clock-gated low-power variant each of the six lines of the wake condition, left out, is caught too. (The arbiter's rules are themselves proved against project.v — the top level with every block cut, as prove/top.py does — and three planted wiring faults are caught.) A proof, no chip change. verify/onward/

## The chip reads a quadrature encoder by itself (Jan 1 2027): signed position from two phased wires, 127-spin.patch

Everything the chip has emulated so far is a data protocol. A quadrature encoder is different: it is how motion is measured -- a rotary knob, a motor shaft, a caliper -- two square waves A and B a quarter-cycle apart, turning one way or the other. This reads one by program alone, the job an LS7366R counter chip or an STM32 timer in encoder mode does. No chip change.

Three ways, all on merged v0.1. The simple counter: a single bit-engine runs the x4 Gray cycle (00, 01, 11, 10) as a wait-based state machine and clicks on every forward edge, so its received-count register is the position -- exact for 1, 4, 8, 20 and 31 forward steps. A first decoder: a bit-engine samples the code (A, B) every tick and the byte-engine decodes direction with the textbook identity dir = (oldA xor newB) - (newA xor oldB), keeping a signed position it publishes to the host mailbox; a review showed this is right only when the host reads every new position (the mailbox keeps just the oldest four if the host is away) and when the wheel starts at rest at (0, 0) (one standing at 01 or 10 is miscounted by one). The real interface (turn.py): the bit-engine keeps the count itself, following the four codes and counting one eight-bit register down on each forward step and another on each backward step, both readable while it runs; the byte-engine only widens their difference to a signed sixteen-bit position in memory, so nothing hangs on the host reading in time. It is right at four clocks a step (fifteen million a second), both ways, with nobody reading, from any starting code, past a full turn of sixteen bits, and through one-to-six-clock spikes on a wire, matched against an independent golden model over twenty random turns. Real wires that settle between two clocks can cost a clock, so promise five clocks a step.

Controls that fail on purpose: a wheel turned at two clocks a step is lost (the honest over-speed bound; the simple counter likewise misses steps faster than it samples, about three in four at one clock a step), and four planted mistakes in the bit-engine program are each noticed. The host gets speed from two positions and a time; an index wire is only worth it if its exact moment is caught, which a byte-engine looking every seventy clocks cannot do at full speed, so the A/B decoder is the whole of it. Simulation, program only; all tests pass on the combined chip too. Credit: x4 quadrature decoding, the LS7366R, the STM32 timer's encoder mode, and the Raspberry Pi Pico pico-examples quadrature_encoder, which likewise keeps the count in the small engine. verify/spin/

## Does the bit-engine always keep stepping? A proof that it never silently stalls (Jan 1 2027), verification, 128-astir.patch

Idea 126 proved this for the byte-engine. The four bit-engines are a different machine -- a cycle-exact wire sequencer with its own clock divider, per-instruction delay slots, line coding and a blocking WAIT -- and no proof had ever stated that one keeps stepping. The block proofs in prove/ show what each instruction does one clock at a time; what they do not state on its own is progress: that a running engine keeps retiring instructions instead of freezing in a transient, and that the only rests it may take are the ones the program or the host asked for.

The engine issues an instruction when it is running, no delay slot is draining, and either the divider has reached a tick or the instruction is a WAIT. So it can fail to issue only because a delay is counting down or it is waiting for the next tick -- and both are bounded and monotone, which is the liveness core: the divider strictly counts down whenever the engine is not issuing, so a tick is never more than a divider-load of clocks away (it can never freeze), and a pending delay strictly decreases on every tick, so it always ends. The delay counts ticks, not clocks: with the clock recovery off the engine issues again within max(1, divider) + delay * (DIV_INT, and one more if there is a fraction) clocks, which finishes.py proves. Issuing means that the engine looks at its instruction; a WAIT, PULL or PUSH may still hold there.

Once it issues, the legitimate rests are these and no others: a WAIT may hold on its condition; a blocking PULL on an empty transmit queue or a blocking PUSH on a full receive queue may hold (the queue's empty and full are adversarial free inputs here, cut away, so this holds for any host behaviour); HALT stops the engine; and a JMP goes where the program points it. The unconditional ops cannot stall -- SET and LD always advance to the next instruction -- and on every single clock the next program counter is proved to be one of exactly three places: a hold, the sequential successor, or the branch target in the instruction word, so the sequencer can never wander into a transient or illegal address. That last lemma covers OUT and IN too, whose own fine-grained rests (a Manchester second phase, a stuffed bit, an autopull or autopush queue stall) are proved cycle-exact against the model by prove/ and are not re-proved here.

Eight one-step lemmas (astir.py), about ten seconds, loaded with the two queues cut so their levels are adversarial; seven planted stalls each make their matching lemma fail. But a review showed these eight are necessary, not sufficient: they say the next program counter stays or steps legally and that the divider and delay run down, yet an engine that stays for ever fits them too -- of fifteen planted stops (an OUT that never goes on, a first Manchester half that repeats for ever, an endless stuffed bit, an untaken JMP that holds, an IRQ that clears run, and so on) thirteen pass all eight.

finishes.py (from the review, adopted) closes the gap with a ranking argument: every clock of a running engine is either *done* (the instruction is carried out and the engine goes to the next one or where a JMP leads), a named *rest* (a WAIT whose condition is false, a blocking PULL or an OUT with nothing to send, a blocking PUSH on a full queue, or an edge that restarts the clock recovery), or *closer* -- the triple (passes left, delay, divider), read as a three-digit number, strictly decreases. So every instruction finishes within at most four passes of at most thirty-two ticks each, plus its rests, and all fifteen stops are caught (the eight astir claims catch two). prove/ refuses all fifteen as well, in a minute or two, by comparing each instruction with the model -- but that does not state that the model itself goes on. Twenty-eight more lemmas, about twenty seconds; it holds on the combined chip (26efc2d) and on 46aee77 too.

Three rests are by the manual, and the proof finds the numbers itself: bit stuffing after a run of one equal bit of either level never ends; with clock recovery on, edges coming faster than the tick hold it up for as long as they last (a WAIT needs no tick); and a DIV_INT above 43690 -- 32766 where the chip reads its pins on half clocks -- overflows the tick-and-a-half counter. Cutting the queues is sound: a rest is allowed only while empty/full says so, and a real queue does less than a free input. A proof, no chip change. verify/astir/

## The chip drives a DShot drone-ESC frame (Jan 1 2027): a modern digital motor protocol by program alone, 129-esc.patch

127 read a quadrature encoder -- motion coming in. DShot is the other end: how a flight controller commands a brushless motor. It is the protocol Betaflight and BLHeli speak to a drone's four ESCs, wholly digital: a frame of sixteen bits -- an eleven-bit throttle, a telemetry-request bit, and a four-bit CRC -- sent most significant first, each bit a pulse whose high time tells a 0 (about three eighths of the period) from a 1 (about three quarters), so the wire carries its own clock. This drives one by program alone, the job an RP2350's PIO or an STM32 timer does.

It drives all four motors of a quadcopter at once (quad.py): one bit-engine and one wire each, all on the same clock, while the byte-engine makes the frames, reads the answers and goes round without end (an ESC wants a frame every round, not one and a stop). A bit needs no branch on the cycle-exact bit-engine -- eight ticks, three held at the active level, three that send the bit itself, two at rest -- so it runs at any DShot speed, 150 to 1200 kbit/s (3,300 to 10,000 frames a second). The byte-engine works out each twelve-bit value and its CRC (the xor of the three nibbles) and hands the frame to the engine.

Bidirectional DShot, where the ESC answers back on the same wire, is built too. The wire is turned over -- it rests high, a pulse is low, and the CRC is inverted with it -- and about thirty microseconds after the frame the ESC sends twenty-one bits, its electrical-turn time GCR line-coded; a bit-engine's NRZI decoder and clock recovery follow it (every level change re-aligns the sampling clock, so it tracks ESCs that answer at 5/4 of the speed by the book or 4/3 as others have measured) and the byte-engine looks the five-bit codes up and checks the sum. A silent or garbled ESC is marked LOST or BROKEN and never holds up the other three.

The judge is an independent ESC model (motor.py) written from the public description alone: it takes a frame only if every pulse is right to six percent of a bit for the speed it was made for -- no measuring of what happens to arrive -- and it counts the clocks in which chip and ESC drive the wire at once (none). Four motors at 150/300/600/1200 send and hear correctly over random throttles; every kind of answer (all nibbles, every exponent, a motor standing still) reads back; a broken answer is refused (a few slip through the four-bit CRC, as everywhere); and seven planted mistakes -- a 1 as short as a 0, a tick too many in a bit, the wire not turned over, the CRC not turned over, the wrong sampling clock, a self-clocking sender, the answer's first bit miscounted -- are each noticed.

A first byte-engine sender (esc.py) is kept only as a control: a review showed its bit is 488 clocks, no DShot speed, and the strict judge refuses it -- which is exactly why a receiver must hold the data-sheet's fixed windows and not measure the period it is handed. Limits: simulation, no real ESC; the wire needs a pull-up; arming (a zero throttle for as long as the ESC wants) is the host's job. Small microcontrollers' programmable-IO blocks do bidirectional DShot too, so the novelty is the chip doing four at once with no hardware of its own, not the protocol. Credit: the DShot protocol as used by Betaflight and BLHeli, and the 4/3 answer rate noted by symonb.github.io. verify/dshot/

## The engine queue keeps every word, in order (Jan 1 2027): a proof that the FIFO is a faithful queue, 130-intact.patch

The bit-engines and the byte-engine hand words to one another and to the host through one small part: a four-deep queue with first-word-fall-through (braavos_fifo). The model-equivalence proof (python -m prove --only FIFO) has checked this queue against a plain list all along, and refuses all nine faults below; idea 128, which cut the queue away as a free input, leaned on exactly that. So this is not a new result -- it says the same thing a second way, written independently and meant to be read, with the faults planted to show it bites.

The queue's contents are the words it holds, at mem[rp], mem[rp+1], ... counted round. whole.py makes one claim, checked by an SMT solver on the chip's own Verilog: on every clock the queue becomes exactly what a plain list would become -- reset and a push together, an idle clock, a push and a pop at once while empty or while full, all included -- and the flags, the level and the read word tell the truth (empty when the count is zero, full at four, the read word the head). From any state of at most four words, in one clock, so for ever. It refuses all nine planted faults: an overflow, an underflow, a read pointer that jumps by two, a write one slot off, a wrong head, a wrong level, and -- the ones a case-by-case proof misses -- a word lost or changed or the head moved on an idle clock, and a word lost or overwritten when a push and a pop land together on an empty or a full queue. (intact.py takes each case on its own and names it; seven of the nine slipped through it, on the four kinds of clock it never named, which is why the single claim is the one to trust.) A proof, no chip change. verify/intact/

## The chip is a 1-Wire master, reading a DS18B20 temperature sensor (Jan 1 2027): our first open-drain, single-wire, half-duplex bus, 131-onewire.patch

1-Wire, the Maxim/Dallas bus that a DS18B20 thermometer and a thousand little sensors speak, is unlike every line we have emulated. One wire carries both ways, idle high through a pull-up; the master and the slave take turns pulling it low; and a bit is a time slot the master opens, the slave sometimes answering by holding the wire down. There is a reset low, a presence pulse the slave gives back, and read and write slots a few microseconds wide. The chip does it all with one bit-engine, by program alone.

Two versions, both program-only with no chip change. The simple one (wire.py) is a single bit-engine: lane 0 is the wire, open drain -- pull it low to send a 0 or to start a slot, release it to the pull-up otherwise, read the same lane to sense the slave. It resets the bus, samples the presence pulse, shifts out the command byte the host hands it, and reads the 64-bit ROM back, matching a golden DS18B20 with a correct Maxim CRC-8. But a review built a strict model where every sensor picks its own timing inside the data-sheet limits on a slowly-rising wire, and found wire.py works only with a typical sensor: it opens its first slot about 200 us after the reset where the data sheet asks 480 (tRSTH), and it wants the presence pulse low at every one of eight samples where an early sensor has already let go by 75 us. So wire.py is the simple, typical-sensor demonstration.

The faithful version (thermometer.py) does the whole thing with no computer and passes the strict model. Engine 0 makes the slots (a read slot is a slot that sends a 1, so one program does both) and rings a doorbell when the byte-engine wants a reset; engine 1 is a 115,200-baud serial line for the text; the byte-engine does the thinking -- the full 1-Wire search (two bits back from all sensors at once, one bit out, whoever disagrees drops off) to find up to eight sensors, CONVERT T on all at once, a wait for the slowest, then MATCH ROM and READ SCRATCHPAD for each with its CRC checked (three tries), and it writes each reading as Linux does, 28-0000055ABCDE +23.4375. That firmware is 416 of the byte-engine's 512 words. An independent model answers microsecond by microsecond on the shared wire, and a judge holds every data-sheet limit the master must keep -- the reset and presence windows, the slot lengths, the recovery between slots, and that a wire held low is not read as 0 degrees (all zeros carries a valid CRC). Controls that fail on purpose: sixteen planted mistakes, ten in the slot timing (too little time after the reset, a 0 of the wrong length, looking too early or too late) and six in the thinking (a search that never backtracks, an unchecked CRC, a forgotten sign, not waiting for the measurement) -- each is caught, and a wrong CRC or a held wire gives a 28-...? rather than a false temperature. Fifty tests, about five minutes; twenty-three also run on the combined chip 26efc2d. Simulation, no real part, no parasite power. The novelty is the chip finding and reading a whole bus of thermometers with nothing but its lanes and its two engines. Credit: the 1-Wire bus and the DS18B20 data sheet (Analog/Maxim), and the AN126 software-timing note. verify/onewire/

## The checksum unit is a faithful CRC for every input (Jan 1 2027): a proof of the CRC/LFSR hardware, 132-tally.patch

The chip has one small hardware CRC/LFSR unit in the mid-plane, configurable -- any width from 1 to 32 bits, any polynomial, normal or reflected -- fed either one bit per strobe from an engine tap, which it registers so the checksum follows the engine by one clock, or one bit per clock for the eight clocks after a FEED byte, a busy flag high meanwhile. Idea 124 only checked it on a handful of values, and the model-equivalence proof `python -m prove --only "CRC unit"` has compared the whole unit against a model on every clock all along, refusing the faults below. This states the faithfulness a second way, written to be read, and -- the point of it -- says what a CRC is without writing the step formula out again, so it is not a restatement. A proof, no chip change.

remainder.py, checked by an SMT solver on the chip's own Verilog, one clock from any state. Five claims. EVERY CLOCK: whatever the inputs, the four registers, the two counters, the feed byte, the registered tap and the read port each become what they should -- a start strobe wins, then a tap bit, then a feed bit, which waits its turn and is never lost -- with a check that every register is accounted for, so nothing is silently skipped. THE REMAINDER OF A DIVISION: taking in a bit makes the register the remainder of (register times x, plus bit times x^w) divided by x^w + POLY over GF(2); said without a formula, the new value has at most w bits and differs from the dividend by nothing or by exactly one copy of the divisor, which only the remainder does. THE SAME BACKWARDS: reflected mode is that division read backwards within the width (which needs the register inside the width, as it is after every start and every bit -- only a too-wide write to VALUE breaks it). A SUM OF MESSAGES: the register of the sum of two messages is the sum of their registers, so a flipped bit's damage does not depend on the message, which is what idea 33's error search rests on. THE SEARCH: while nothing feeds or taps, the unit stands still when VALUE equals INIT or no places are left, otherwise it takes in a 0 and drops one place, so by induction the count left is the position of the flipped bit, and 0 is none.

tally.py is kept as the first version: its four claims are true, but a review showed the step claim is close to writing the formula again, and fifteen of eighteen planted faults -- a tap on the wrong engine, a feed bit lost to a tap, a seven-bit FEED, a shifted read-back, and everything about the search -- pass all four. remainder.py notices all of them. Controls: twenty-one planted faults, each breaking the matching claim, and the search put to work over the unit's own port on six real messages, the flipped bit found each time. About twenty-five seconds; it holds on the combined chip (26efc2d) and on 46aee77 too. verify/tally/

## The chip is an infrared remote control (Jan 2 2027): a real 38 kHz carrier gated over one pin at 60 MHz, the NEC protocol, 133-wink.patch

Every line we have driven so far is a baseband one -- a level or an edge on the wire is the bit. An infrared remote is not: the bit rides a carrier. The LED is switched on and off 38,000 times a second, and a "mark" is a burst of that carrier while a "space" is the carrier off; the receiver module in the television has a band-pass front end that only hears near 38 kHz, so what matters is how long the carrier is present, not the wire's level. The chip does this with nothing but its lanes and its two kinds of engine, by program alone, no chip change.

The NEC protocol (behind a vast number of cheap remotes) is a 9 ms leading mark, a 4.5 ms space, then 32 bits -- an address, its complement, a command, its complement, least significant bit first -- each a 562.5 us burst followed by a space that is 562.5 us for a 0 and 1687.5 us for a 1, a closing burst, and, while a button is held, NEC's short repeat (a leader and one burst) every 108 ms. handset.py drives four buttons, plain and extended NEC, at the chip's own 60 MHz clock. The carrier is made the honest way: a bit-engine turns one bit of a queue word into one period of the carrier (a 16-bit word is 16 periods, 421 us) -- a flash of a third of the period for a 1, dark for a 0 -- using the fractional clock divider so the period is a true 38.000 kHz, and the pin is driven at every moment (low in the pauses, not released). The byte-engine (146 words) writes the message as such bits, 38 to the millisecond, so it keeps no tight timing of its own: the queue holds 1.7 ms of slack. A second bit-engine reads the four buttons, and the firmware debounces them (a press counts only if it is still down 4 ms later) and sends the repeat while a button is held.

A first sketch (remote.py) is kept for the mechanics only -- a free-running carrier lane that the byte-engine routes onto the pin per mark and space. But it worked out its timescale from the carrier (seven clocks to a half period), which is only true if a chip clock were about 1.88 us, a 532 kHz part; at the real 60 MHz its carrier would be about 4.3 MHz, so it was never a 38 kHz signal -- the same trap as idea 129's first sender, and one of the planted faults below is exactly "the clock taken for 532 kHz".

Two independent judges, written from the published NEC code and from receiver-module data sheets (Vishay TSOP38x), both in nanoseconds and neither knowing how the remote is built: flaws() inspects every flash on the pin (the carrier period within 1 %, the light a quarter to a third of it, the bursts and pauses within 5 %, the pin always driven), and Television models what a receiver module and its decoder make of the light, with the repeats. Sixteen messages transmit and decode exactly; the judges also pass four hand-laid waveforms and refuse nine bad ones, and the chip is exercised with a held button, a chattering contact, a bad contact the debounce catches, a second button, and another pin. Thirteen planted mistakes -- the 532 kHz clock, a 36 kHz carrier, half-lit bits, an unturned complement, ones as short as zeros, fifteen bits, a lost return address, no closing burst, not waiting for the queue, a full message where a repeat belongs, a 95 ms turn, one debounce look instead of two, the button not asked twice -- are each caught by one of the judges. Thirty-eight chip tests, about a minute; it also holds on the combined chip 26efc2d. Simulation only: no LED, no transistor, no real receiver module, and a real LED at the usual 100 mA would need a transistor off the pin. The novelty is a carrier-modulated line -- our first -- built entirely from the chip's ordinary lanes and queue. Credit: the NEC infrared remote protocol and the Vishay TSOP receiver-module data sheets. verify/wink/

## The program store keeps every word (Jan 2 2027): the latch memory is proved equal to a flop memory, 134-keeper.patch

Each bit-engine holds its program in a little 32-word, 16-bit-wide memory, braavos_store. To save area on the die it is not built from flip-flops: it is 32 words of latch, each opened by its own clock gate, behind one registered write port. The cost of that trick is a subtlety the source itself flags -- a write is readable one clock later than a plain flop RAM would give it, and the data has to be held stable while a word's gate is open, even for back-to-back writes. A latch memory with per-word clock gating is exactly the kind of thing that quietly drops or corrupts a word, and nobody had shown the latches do what the flop description on which everything else is built (../samechip/store.v) does.

A latch is level-sensitive, not edge-triggered, so the functional SMT backend will not take it as it stands ("$dlatch ... not supported"). But yosys `clk2fflogic` rewrites the latches into ordinary logic with the clock as an input, and then it proves. always.py does that and shows, for every moment -- the clock may hold, rise or fall, with the other inputs moving at the same time or between two edges -- that the latch store equals the flop store: the two read ports agree at every address, a word's gate opens only on a rising edge and one at a time, and the data behind an open gate stands still; and from any power-up state -- whatever words were there -- once the clock is low the write discipline has settled, it holds so from the first rising edge, and every word becomes and stays equal to the flop store's once it is written. Six claims, about two seconds (the proof assumes nothing about the two stores already holding the same words). Fourteen planted faults are each refused -- the six a memory is obviously prone to plus eight a latch brings (a data latch left open while the clock is high, registers on the falling edge, a gate without its hold, one word that refuses a single value, two gates open for one pair of writes, a read that corrupts while its own word is written) -- and a harmless edit is not refused.

keeper.py is a simulation cross-check beside it: the real store in Verilator against an independent flop reference with the documented one-clock latency, over directed hazards and long random traffic. It is useful but not the guarantee, and not complete -- its bench holds the inputs still for a whole clock and reads only while nobody writes, so five of those fourteen faults pass every sequence it runs; the proof is why that gap is closed. Thirty-five tests together, about a minute and a half; both hold on the combined chip 26efc2d, where the store is byte-for-byte the same. No delays are in any of this: that a gate's latch is faster than its clock is a matter for the layout's timing analysis, not the logic. No chip change. verify/store/

## The chip speaks S/PDIF from a microphone, no computer (Jan 2 2027): I2S in, optical audio out, 135-chime.patch

S/PDIF -- the optical or coax socket that carries digital audio between a player and an amplifier -- is a self-clocking line: its bits are biphase-mark coded (a flip at every half-cell boundary, and a 1 flips once more in the middle, so a receiver recovers the clock from the edges), and three preambles break that rule with a run of three equal half-cells to mark where a subframe and a 192-frame block begin. A subframe is 32 slots: a preamble, a 24-bit sample, then validity, user, channel-status and an even-parity bit; two subframes (left then right) make a frame. We had driven a width-coded line (DShot, idea 129) and a DC-balanced SerDes code (8b/10b, idea 77); this is our first self-clocking transition code with deliberate code violations for framing, and our first digital-audio line.

The first version (chime.py) plays a buffer of four frames in a loop. That is right biphase code, but not yet a whole S/PDIF signal: a block start has to come once in 192 frames, and the 192 channel-status bits between two of them have to say what is on the line.

sound.py does that, and with sound that comes in: a digital microphone or an I2S converter at one end, the optical cable at the other, no computer, on the chip's own 60 MHz. One bit-engine is the I2S master (bit clock, word select, 16 bits a side), a second is the S/PDIF line, both from the same divider -- one exactly twice the other -- so what comes in and what goes out cannot drift apart. The byte-engine turns each sample into line code as it comes: a table of 256 words holds the sixteen half-cells of every byte, written for a line that was low before, and turned over if it was high. Nobody counts the parity -- a subframe has an even number of ones, so the line ends low, and cutting the last half-cell to 0 is the parity bit. The channel status says consumer, PCM, copying allowed, left or right, the sampling rate, 16 bits. (So the earlier claim that the byte-engine cannot weave biphase in real time was wrong; with the 256-word table it keeps up at 48 kHz.)

receiver.py is a strict receiver that is told nothing by the sender: one steady rate within 1000 ppm of 32, 44.1 or 48 kHz over the whole recording, every edge within a tenth of a half-cell of it, the pin always driven, the preambles in order, a block start every 192nd frame and nowhere else, parity, and a channel status that agrees with the line. It refuses 15 kinds of wrong line, a pin nobody drives, and the first version's looping buffer; 13 planted mistakes in the byte-engine's program and 3 in the microphone's are all noticed. Results: 32, 44.1 and 48 kHz, every sample right, over 19,199 frames (0.4 s) at 48 kHz; a frame starts 35 us after the microphone began its left sample, always the same. 44 tests, half a minute, also on 26efc2d (the 18 tests of the first version still pass too). Limits: simulation with an ideal pin, no optical part, transformer or real receiver; 44.1 kHz comes out 335 ppm slow (1000 allowed); the divider moves edges up to a clock (0.05 of a half-cell at 48 kHz, the transmitter limit IEC 60958-3 gives, well inside the 0.2 a receiver must stand); uses 2 of 4 bit-engines and the whole byte-engine. Credit: IEC 60958, EBU Tech 3250, the I2S bus specification. verify/spdif/


## The clock divider keeps the exact beat (Jan 2 2027): the bit-engine's fractional divider, its rate and jitter proved in one claim, 136-cadence.patch

Every line the chip has learned to drive at a chosen frequency -- a 38 kHz infrared carrier (idea 133), a 48 kHz S/PDIF half-cell (idea 135), a 60 Mbit/s fine-delay pin (120), an encoder or ESC pulse (127, 129) -- leans on one small piece of the bit-engine: a fractional clock divider that decides when each tick falls. Its two registers are already compared with the golden model on every clock by prove/; what had not been pinned down is what those numbers mean -- that the n-th tick lands, on average, n*(div + frac/256) clocks after the start, with no drift over time and the edge never more than one clock off the ideal grid.

The divider is a textbook phase accumulator: a counter reloads to `div` clocks each tick, and an 8-bit fraction accumulator adds `frac` every tick and, whenever it overflows, steals one extra clock for that interval. So each tick is `div` or `div+1` clocks, and over any 256 ticks exactly `frac` of them are long -- which means 256 ticks span exactly 256*div + frac clocks, the rate div + frac/256 with no error at all. beat.py (from a review) proves this in one claim. Count in 256ths of a clock and call `left` = 256*div_cnt + frac_acc what is left until the next tick; on every clock of a running engine `left` becomes left - 256, plus 256*div + frac if there was a tick, and nothing else ever happens to it. So nothing is ever lost: tick n comes at most 255/256 of a clock before its ideal time and never after it -- for every setting, for ever, and also if the host changes the setting or writes other registers on the way. After a start the fraction is 0 and the first tick comes on the next clock. WAIT with resync and the clock recovery (DPLL) are left out, because they begin the tick anew on purpose. One setting breaks it, div 65535 with a fraction, where the counter wraps -- far above the manual's limit.

cadence.py is the readable model of that recurrence (written two ways, a closed form and the literal registers stepped clock by clock, which agree) and a cross-check against the Verilog in simulation: a bit-engine program flips a pin on every tick, so the gaps between pin edges are the ticks, and for the 48/44.1/32 kHz half-cells and the divider's extremes every interval is div or div+1, any 256 of them sum to the exact ideal, the edge never drifts a whole clock, and the run is the accumulator's own pattern. But these checks are a cross-check, not the guarantee -- they try a handful of settings, skip the first ticks and never write a running engine, so 7 of the 12 planted mistakes in the proof's tests slip past them; beat.py refuses all 12 and pins the start.

The rate table ties to the audio idea for two of its rates: 48 kHz and 32 kHz come out at 0 ppm. 44.1 kHz is 33 ppm at the best divider (2721/256), but idea 135's sound.py uses 2722/256 (two engines, one at half the tick), so its 44.1 kHz line is 335 ppm slow. beat.py: 15 tests about 5 seconds, also on 26efc2d (whose bit-engine differs but whose divider behaves identically); cadence.py 106 more. No chip change. Credit: the phase-accumulator / NCO fractional divider, as in the RP2040 PIO clock divider and DDS synthesis, and the review that wrote beat.py. verify/cadence/


## The chip drives a NeoPixel LED strip from a computer (Jan 2 2027): WS2812 by program alone, one wire, no clock, 137-glow.patch

WS2812B / SK6812 -- the "NeoPixel" -- is the most common addressable RGB LED: one data wire, a chain of LEDs, each taking its own 24 bits (green, red, blue, MSB first) and passing the rest down the line. There is no clock. Every bit is 1.25 us and carries its value in how long the wire stays high: a 0 is a short high then low, a 1 a long high then low, and a low of tens of microseconds latches the colours and starts the next frame. We have driven a width-coded line before (DShot, idea 129), but never an addressable LED, and this one cascades down a chain and latches.

ambient.py makes it a screen's backlight. A computer sends colours over an ordinary serial line in Adalight, the format of Adafruit's LEDstream that Hyperion, Prismatik and WLED speak; the chip reads the line on one engine, and a second engine turns each data bit straight into the wire's waveform -- high for four ticks, then the bit for four, then low for seven, so a 0 is 333 ns high and a 1 is 667 ns, both inside the data sheets of WS2812B, WS2812B-V5 and SK6812 at the same time (an empty queue leaves the wire low, so there is no buffer of thirds). The byte-engine fills memory as the colours arrive and starts the strip once a whole picture is in and the strip has rested 300 us; the next picture can arrive while the last is still going out without overtaking it, because at 1 Mbaud the strip keeps pace with the line. Up to about 200 LEDs, live, with no computer but the one sending colours.

strip.py is the receiver, told nothing by the sender: it reads the wire's edges in nanoseconds and checks every high, low and rest against all three data sheets at once, groups the bits anew after each rest (as the chain does -- the first LED keeps the first 24 bits), keeps an LED's old colour when nothing new comes, and refuses a loose pin, a part of an LED, a pause inside a picture and a cut line. test_ambient.py has 277 tests: a picture at five baud rates with the line running fast or slow and random gaps, the longest strip, one picture after another as fast as the line goes (always a whole picture that was sent, in order, the last one always shown), a rested strip showing every picture, noise and wrong headers skipped, eight planted mistakes in the program and nine wrong times all refused, and 200 lines cut at a random moment all refused.

glow.py is the first, simple version, kept: it shows four fixed colours once, and its 417/833 ns bits suit the older WS2812B only (neopixel.py is its lenient judge). 288 tests in all, also on 26efc2d. Sim only: no LED and no 5 V level-shifter (the pin gives 3.3 V); with 200 LEDs and no pause between pictures the serial line may run about 1 % fast before a picture tears (1 of 27 at 1.5 %), and a serial byte's stop bit is not checked. Credit: the WS2812B / WS2812B-V5 / SK6812 data sheets (Worldsemi, Opsco), Adafruit's Adalight / LEDstream, and cpldcpu's WS2812 timing analysis. verify/neopix/

## The assembler refuses an immediate that does not fit its field (Jan 2 2027): a silent-truncation guard, 138-fits.patch

A byte-engine instruction carries its immediate in a field narrower than the 16-bit word, and the assembler used to AND the value to that width with no check, so a value that did not fit quietly became a different, legal instruction: `addi r7,r7,-128` turned into `addi r7,r7,0`, `st r3,[r0+40]` into a store to `[r0-24]` (the offset field is sign-extended), `waitev 256` into `waitev 0`. Only branches were checked. A review partner found the class; this adds the guard and proves it against the whole suite.

Each field now has the range the byte-engine gives it, and a value outside it is refused with an error instead of silently wrapping: addi and the ld/st offset are signed, -32 to 31 (the field is sign-extended); ldi, lui, cmpi, andi and waitev are 0 to 255; a shift is 0 to 15; a jump target 0 to 511; li and a data word a whole 16-bit value. in and out name a register in the chip's 0x8000-0x80FF space, so they take either the bare low byte or the full address (both reach the same port), and anything else is refused. A value inside its range assembles to exactly the word it did before, so no existing program changes; a program that truly wants the wrap asks for it with wrap=True.

test_fits.py has 71 checks: each field at just-below, the low end, the high end and just-above, reached as a literal, a named constant and a label; that an in-range value gives the same word as before; the in/out low-byte-or-full-address rule; and a control that without the guard `addi r7,r7,-128` really does collide with `addi r7,r7,0`. The guard then ran over every byte-engine program the whole verification suite assembles (99 folders): only one trip, in beam (idea 91) -- and it was a real bug the guard caught that 17 tests had passed: its page-0 variable block runs past offset 31, so `st r0,[r0+32]` sign-extended to a store at 0xFFE0, where there is no memory, while the program reads those words through a pointer at their true addresses, so the four were never cleared and a clipped picture showed leftover points from the last one. Fixed by clearing them through a base register (one more instruction); a test with a control guards it. One over-wide literal (a timing sample in manual) was tightened. Everything else already fit. Tooling only, no chip change. Credit: the review partner who flagged the truncation class. verify/fits/

## The chip as the box between a lighting program and its lamps (Jan 2 2027): 512 DMX channels live, 139-dmx.patch

**Idea.** DMX512 is the line of theatre and club lights: 250 kbit/s, a long low (the break), a mark, a start code, then up to 512 channels of one byte. Lighting programs on a computer reach it through a small interface, and most of them know the messages of Enttec's "DMX USB Pro". The chip is that interface: serial line in, DMX512 out, and it answers when the program asks for its parameters and its serial number. Any adapter from USB to serial is enough on the computer's side. Files: `verify/dmx/console.py`, judge `line.py`, tests `test_console.py`.

**How.** Engine 0 reads the serial line, engine 2 sends the answers. Engine 1 sends words of eleven levels, 4 us each, and looks whether there is a word before it begins: a late byte-engine makes a mark longer and never bends a slot. The byte-engine keeps the 513 bytes two in a word and never clears the other half while it writes one. A frame is a break of 176 us, a mark of 44 us and the slots without a pause: 43.9 frames a second with all 512 channels, close to the most the standard allows. Small universes get a longer mark, so that two breaks are never closer than 1204 us (ANSI E1.11).

**What the first version missed.** It sent nine slots every 512 us; E1.11 asks for at least 1204 us from break to break (or 24 slots). Its judge didn't look at that, nor at the sender's own limits (break 92 us, mark 12 us; it took the receiver's 88 and 8), it read bits only in their middle, so a clock 4 % off passed, and the helper turned an undriven pin into a low before the judge saw it.

**Test.** The judge takes the edges of the wire in nanoseconds: each edge of a slot on its place for 3.92 to 4.08 us a bit, two stop bits, break, mark, breaks 1204 us to one second apart, at most 512 channels, never undriven. It has its own tests (12 wrong lines refused, 7 allowed ones taken, 300 recordings cut at random moments). The chip: universes of 1 to 512 channels, five serial speeds 2 % off with random pauses, moving lights with messages back to back (each channel old or new, never anything else), universes that change their size, questions while light goes out, 13 kinds of messages that are not for it. 89 tests, also on 26efc2d.

**Limits.** Simulation only; the pin gives 3.3 V logic, a real line wants an RS-485 driver. All channels are in memory once: a message that comes in during a frame shows in that frame from some channel on, so the two halves of a 16-bit channel may be one frame apart. The message format has no check, so a byte changed on the serial line is shown. Changing break and rate (label 4), receiving DMX and RDM are left out. No lighting program was tried, only its messages.

Credit: ANSI E1.11; Enttec's DMX USB Pro API.

