# Independent checks of the chip

The tests in `test/` were written by the same hand as the chip. This directory looks at it from other sides.

| Directory | What it does | Run (from `verify/`) | Time |
|---|---|---|---|
| `model/` | The whole chip as plain Python, block by block: a readable, executable specification | | |
| `prove/` | Proves the Verilog equal to that model, for every state and every input | `python -m prove` | 8 min |
| `store/` | Proves that the program store, which is made of latches, keeps what was written, half a clock at a time, and that the copy made of flops in `fuzz/` keeps the same rule | `python -m store` | 5 s |
| `fuzz/` | Hypothesis runs the same model beside the Verilog on random programs, configurations and traffic, and shrinks a failure to the smallest one | `python -m pytest fuzz` | 6 min |
| `cores/` | The chip talks to protocol cores that other people wrote, while sigrok decodes the wires | `cores/fetch.sh`, then `python -m pytest cores` | 3 min |
| `isolate/` | Proves that no other block can disturb a bit-engine or its pins, except through the named channels | `python -m isolate` | 20 s |
| `unseen/` | Finds pairs of situations in an engine that no test has met, lets a solver reach each one, and compares chip and model there | `python -m pytest unseen` | 1 min |
| `fetchahead/` | Proves that the byte-engine that fetches ahead runs the instruction that stands in memory, with the effect the model says, whatever the clocks do, that it never gets stuck, and that a stop or a halt ends it | `python -m fetchahead`; `python -m fetchahead.halt --old DIR`: what the repair of the halt changes | 10 s |
| `feeder/`, `lookup/`, `undo/` | The feeder at work: streams beside a busy byte-engine, register devices and memories answered from a table, links that repeat and drop messages | `python -m pytest feeder lookup undo` | 10 min |
| `twin/` | Turns over single bits while twin engines work, and counts what they notice | `python -m pytest twin` | 2 min |
| `cable/` | Two chips on four wires plugged in any order, some broken, touching or slow, or pulled while they talk: nothing may be lost. A chip that loses its power is noticed, and they go on. With fetch ahead; `CABLE_SLOW=1` without | `python -m pytest cable`, `python cable/study.py` | 4 min, 3 min |
| `partner/` | A difficult computer at the other end of the USB mouse and the PS/2 keyboard: resets while a movement or a key waits, odd lengths, stopped clocks, damaged bytes | `python -m pytest partner` | 2 min |
| `paths/` | The rules of the link in `cable/` as a small model: every path it allows, and the model walking beside the two chips | `python -m pytest paths`, `python paths/rules.py`, `python paths/speeds.py`, `python paths/study.py` | 3.5 min, 5 s, 1 s, 3 min |
| `again/` | How two chips of `cable/` find out that one of them has begun anew: every order of losses of power as a small model, and what goes wrong without each idea | `python -m pytest again`, `python again/meet.py` | 40 s, 10 s |
| `teach/` | A device that brings its own driver: its first message is the program with which the chip then speaks the device's protocol. Random made-up protocols, harmful and damaged lessons. With fetch ahead and half-clock pins | `python -m pytest teach`, `python teach/study.py formats` | 1 min, 2 min |
| `crowd/` | Many I2C devices played by one program, against a bus master that keeps and tests every time of the standard. With fetch ahead | `python -m pytest crowd`, `python crowd/study.py` | 1.5 min, 3 min |
| `harmless/` | A proof that no signal on the wires can lead the programs of `crowd/` and `teach/` out of their own places | `python -m pytest harmless` | 0.5 min |
| `radio/` | LoRa messages from an ordinary output pin, read by an independent LoRa receiver (gr-lora_sdr, see `radio/judge.py`). With fetch ahead; `RADIO_SLOW=1` without | `python -m pytest radio`, `python radio/study.py` | 3 min, 1 min |
| `four/` | Four random made-up protocols at once, one on each engine, fed from memory while the host stays away; every edge judged, and compared with the same protocol alone | `python -m pytest four`, `python four/run.py` | 10 s, 2 min |
| `late/` | The flag for a bit that lasted too long, beside a stretched bit measured on the wire | `python -m pytest late` | 1 min |
| `heldout/` | Protocols the chip was not designed for, all 45 of sigrok's list that read pins and were new to it, in the order of a hash; sigrok judges | `python -m pytest heldout`, `python heldout/table.py` | 2 min, 3 min |
| `nottoday/` | A sensor that dies while it is read and that the chip brings back; the computer beside a sensor that never fails. Main program of demo 5 | `python nottoday/campaign.py` | see [the demo](../demos/5-not-today/README.md) |
| `bet/` | Register devices whose answer begins at once, done by the byte-engine alone, to compare with `lookup/` (which uses its device) | | |
| `spec/` | Registers and instructions in one file (`sw/braavos/spec.toml`), checked against the Verilog, `regs.py` and both assemblers | `python -m pytest spec` | 5 s |
| `half/` | Half-clock pins: the pin cell, and the engine equal to the one before them while they are off | `python -m half [--old DIR]` | 10 s, 4 min with `--old` |
| `mutate/` | Breaks the chip in small ways and counts which checks notice | `python -m mutate --count 200` | 1 h or more |
| `mutate/every.py` | Tries every small change of a file, not a sample, against the proofs, and lists what none of them refuses | `python -m mutate.every braavos_crc.v` | 2 min to hours |

Needs `apt install verilator sigrok-cli` and `pip install z3-solver yowasp-yosys hypothesis pytest cocotb numpy`.
For another version of the chip: `python -m prove --src DIR` or `VERIFY_SRC=DIR python -m pytest ...`; add `--v01` or
`VERIFY_V01=1` for the chip as it was at a477263. `VERIFY_GATES=netlist.nl.v` runs `fuzz/` and the other tests that look at the
chip from outside on the gates of a finished layout, without delays (`gates/cells.v`). `python -m gates.netlist NETLIST CELLS DIR`
turns such a netlist into one that runs much faster and starts in a random state, and `VERIFY_GATES=DIR python -m gates.rounds test_chip 1 60 1` then runs new random
programs on it for an hour, several at once.

## How the proofs work

`model/` knows the inputs on half clocks, and `prove/` compares them with the Verilog like everything else. What an output pin does on
the falling edge is not in the model: `half/` tries the pin cell in every state, with every input.

The model knows the guards, the twins, the feeder's lookups and HOLD, the checksum words and the search. Fetching ahead is a matter of
time only, so it is proved apart, in `fetchahead/`.

`lib/rtl.py` lets Yosys turn a Verilog module into two functions: (inputs, state) to outputs, and (inputs, state) to next
state. `lib/sym.py` runs the Python model with symbols in place of numbers, once along every path, and Z3 must find no
state and no input for which the two differ after one clock. Together with equal reset states this covers any number of
clocks. The model is ordinary Python: the fuzzer runs the very same code with ordinary numbers.

Proved so far: every bit-engine instruction, register and pin; the FIFO; the CRC unit; the host port; every byte-engine
instruction and phase; the top-level wiring; reset; that an open-drain pin is never driven high; and that what the coder
sends (raw, NRZI, Manchester, with and without stuffed bits) the decoder of a second engine gives back, for streams of any
length. The latches of the program store are proved apart, in `store/`. Not covered: whether the model is what a protocol needs. For
that question `cores/` and sigrok are the witnesses, because nobody here wrote them.

## What is independent and what is not

The model was written with the Verilog in view, and both by the same AI, so model and chip could share a
misunderstanding. The cores (Alex Forencich's UART and I2C, Jan Schiefer's SPI, WangXuan95's CAN, nand2mario's
USB host, the OpenCores JTAG TAP and PS/2 interface, Luke Wren's OpenDAP) and sigrok's decoders could not.

They have faults too, which the tests go around:

- nandland's SPI_Slave moves MISO at the edge on which the controller reads it, so it is not used.
- verilog-i2c's target lets go of SCL and moves SDA on the same clock after stretching; when SDA rises it takes that for a
  STOP and drops out.
- The OpenCores TAP forgets its place in the ID code when a scan pauses.

## How good the checks are

`mutate/` breaks the Verilog in one small random place at a time (a wrong number, a swapped condition, a missing
assignment) and runs every check on the broken chip. On the chip with all v0.1 fixes, before the parts above were added, 60 random breaks out of 1256 possible:

| Checks | Caught | Score |
|---|---|---|
| The chip's first 8 tests | 29 of 59 | 49 % |
| Fuzzing against the golden model | 46 of 59 | 78 % |
| Cores written by others | 18 of 30 | 60 % |
| Proofs | 58 of 58 | 100 % |

One break was proved to change nothing and is left out. The proofs did not cover the program store then, where one break fell;
fuzzing and the first tests caught it. No test ever refused a chip that the proofs had accepted. The cores were tried on
the first 30 only, because they are slow. With 58 of 58, the true rate of the proofs is about 95 % or better, with 95 % confidence.

Read the 100 % with care. The proofs compare every register with the model, so they also refuse a changed reset value that
nobody could see from outside; at least five of the 13 breaks that fuzzing missed are of that kind. Others it missed are real, such as a
wrong subtraction in the byte-engine or a counter that steps by two. And a mistake that is in the model as well is
invisible to both. The fuzz test was strengthened twice during this work after breaks that it missed, and the missed ones
were then tried again, which flatters its score a little.

On this chip, with feeder, twins, guards and the rest (`--seed 47 --limit 48`; proofs are the layers `proofs` and `long`): 48 were drawn, one only changed a wire that pleases the linter, and two change nothing. That leaves 45.
Only a failed comparison counts. A test that hangs or crashes on the broken chip does not.

| Checks | Caught | Score |
|---|---|---|
| The chip's first 8 tests | 17 of 45, three more hang | 38 % |
| Fuzzing against the golden model | 35 of 45 | 78 % |
| Every pair of situations in an engine | 13 of 45 | 29 % |
| `undo/` | 26 of 45 | 58 % |
| `lookup/`, `twin/`, `feeder/` | 17, 16 and 17 of 45 | 38, 36 and 38 % |
| Proofs | 43 of 45 | 96 % |

- **None got past everything.** One of the two that the proofs let pass is in the program store, which they did not cover then. In the other the byte-engine waits for an event and never goes on. Fuzzing, `undo/` and `feeder/` refuse it.
  The proofs asked only with fetching ahead on whether an instruction runs at last. They now ask it with fetching ahead off too, and refuse this break as well; the table counts as it was before.
  The program store has its own proof now, `store/`, and that one refuses its break too.
- The two that change nothing: the carry of an OR, which nobody reads, and the value after reset of a bus that is written before it is used.
- **An earlier round on the version before found a real gap:** the half-clock input on an inverted line. No test had an inverted line there, and
  model and proofs had left the half-clock pins out. The chip was right. `test/test_half_in.py` now tries it, and the model and the proofs
  now cover the half-clock inputs, from the pins to the engine. Of 60 further breaks in and around the half-clock logic they and `half/` refuse all;
  the two half-clock test files alone let 27 pass.

**Every small change, not a sample** (`mutate/every.py`, and the same by hand for the byte-engine, the program store and the pin cell). Of the kinds of changes that the tool knows,
all 1,967 that the Verilog allows were tried against the proofs; changes that only please the linter are not counted.

| Block | Changes | Refused by a proof | Not refused |
|---|---|---|---|
| Bit-engine | 721 | 707 | 14 |
| Top level | 404 | 390 | 12, and 2 that do not build |
| Byte-engine | 296 | 274 | 22 |
| Feeder | 252 | 246 | 6 |
| CRC unit | 124 | 124 | 0 |
| Host port | 110 | 110 | 0 |
| FIFO | 40 | 40 | 0 |
| Program store | 11 | 11 | 0 |
| Pin cell | 9 | 9 | 0 |

We read the 54 that no proof refused. 53 change nothing that anyone can see: a value that is always replaced before it is used, a carry that nobody reads, the memory's self-test, which is off.
One lets the byte-engine run an instruction a clock later after the host has used the memory, with fetching ahead off. **The search found five gaps in the proofs, and no fault in the chip.** They did not ask whether a stop
or a halt ends the byte-engine, which program counter a register shows, which pins change half a clock late, and what a guard's register reads after a reset; and the program store had no proof.
Tests covered some of it. Now proofs ask all five, and the table counts with them.


## Using this for another chip

`lib/` knows nothing about BRAAVOS. `Rtl(files, top)` gives a module as functions, `check_paths` compares it with a Python
model, `Sim(files, top)` runs it as a Python object (about 700,000 clocks per second). `lib/board.py` and `cores/bench.v` fit any
chip with BRAAVOS's pins and host port. For mutation testing write a small file like `mutate/braavos.toml`, which names
the Verilog files and the commands that check them.
