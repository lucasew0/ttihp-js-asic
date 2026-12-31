# Independent checks of the chip

The tests in `test/` were written by the same hand as the chip. This directory looks at it from other sides.

| Directory | What it does | Run (from `verify/`) | Time |
|---|---|---|---|
| `model/` | The whole chip as plain Python, block by block: a readable, executable specification | | |
| `prove/` | Proves the Verilog equal to that model, for every state and every input | `python -m prove` | 2 min |
| `fuzz/` | Hypothesis runs the same model beside the Verilog on random programs, configurations and traffic, and shrinks a failure to the smallest one | `python -m pytest fuzz` | 2.5 min |
| `cores/` | The chip talks to protocol cores that other people wrote, while sigrok decodes the wires | `cores/fetch.sh`, then `python -m pytest cores` | 1 min |
| `isolate/` | Proves that no other block can disturb a bit-engine or its pins, except through the named channels | `python -m isolate` | 20 s |
| `margin/` | The chip as a UART sender with a bad clock, to see how much the other side accepts. `make UNSURE=8000` in `test/` samples the chip's own inputs late at random | `cores/fetch.sh`, then `python margin/shaky.py` | 1 min |
| `spec/` | Registers and instructions in one file (`sw/braavos/spec.toml`), checked against the Verilog, `regs.py` and both assemblers | `python -m pytest spec` | 5 s |
| `mutate/` | Breaks the chip in small ways and counts which checks notice | `python -m mutate --count 200` | 1 h or more |
| `gates/` | Turns the netlist of a layout into something Verilator runs fast; `VERIFY_GATES=DIR` then fuzzes the finished gates, with a random power-up state | `python -m gates.netlist NETLIST CELLS DIR` | 1 min |
| `night/` | All of the random tests in batches with new seeds, for hours or days, beside planted bugs; every batch can be repeated | `python -m night --seconds 3600 --log DIR` | as long as you like |

Needs `apt install verilator sigrok-cli` and `pip install z3-solver yowasp-yosys hypothesis pytest cocotb`.
For another version of the chip: `python -m prove --src DIR` or `VERIFY_SRC=DIR python -m pytest ...`; add `--v01` or
`VERIFY_V01=1` for the chip as it was at a477263.

## How the proofs work

`lib/rtl.py` lets Yosys turn a Verilog module into two functions: (inputs, state) to outputs, and (inputs, state) to next
state. `lib/sym.py` runs the Python model with symbols in place of numbers, once along every path, and Z3 must find no
state and no input for which the two differ after one clock. Together with equal reset states this covers any number of
clocks. The model is ordinary Python: the fuzzer runs the very same code with ordinary numbers.

Proved so far: every bit-engine instruction, register and pin; the FIFO; the CRC unit; the host port; every byte-engine
instruction and phase; the top-level wiring; reset; that an open-drain pin is never driven high; and that what the coder
sends (raw, NRZI, Manchester, with and without stuffed bits) the decoder of a second engine gives back, for streams of any
length. Not covered: the latches of the program store (fuzzed instead), and whether the model is what a protocol needs. For
that last question `cores/` and sigrok are the witnesses, because nobody here wrote them.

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
assignment) and runs every check on the broken chip. All 1,316 possible breaks of the merged v0.1:

| Checks | Caught | Not finished |
|---|---|---|
| The chip's first 8 tests | 493 | 118 |
| Random tests against the golden model | 934 | 1 |
| Proofs | 1,235 | 30 |

A break counts as caught only when a check says what is wrong. A proof that fails prints FAILED with values that show a
difference, or UNDECIDED when the solver gave up or the proof itself is not sound there; only FAILED counts, and all 1,235 have such values.
A check that crashes or does not end in time proves nothing, so
those are listed apart. Before each series the unchanged chip goes through exactly the same steps and has to pass.

41 breaks were caught by nothing. Each was looked at by hand, and none makes a difference on the real chip (a default that is always
overwritten, a carry bit nobody reads). Four more had at first only made the proofs crash: engines that can't be stopped, a byte-engine
that can't be restarted, and one that doesn't report its halt. No random test did any of that. `test_start_stop` now does, and notices all four.

Read the score of the proofs with care. They compare every register with the model, so they also refuse a changed reset value that
nobody could see from outside. Others that random tests missed in the first series were real, such as a
wrong subtraction in the byte-engine or a counter that steps by two. And a mistake that is in the model as well is
invisible to both. The random tests were strengthened several times during this work after breaks that they missed, and the missed ones
were then tried again, which flatters its score a little.

## Using this for another chip

`lib/` knows nothing about BRAAVOS. `Rtl(files, top)` gives a module as functions, `check_paths` compares it with a Python
model, `Sim(files, top)` runs it as a Python object (about 700,000 clocks per second). `lib/board.py` and `cores/bench.v` fit any
chip with BRAAVOS's pins and host port. For mutation testing write a small file like `mutate/braavos.toml`, which names
the Verilog files and the commands that check them.
