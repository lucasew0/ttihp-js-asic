# BRAAVOS

**Load two short programs, and this chip speaks a protocol it was not designed for: by itself, without a host, with edges placed to 8.3 ns.**

A protocol emulator for the Jane Street x Tiny Tapeout contest. IHP SG13CMOS5L, 8x4 tiles, 60 MHz, 19 protocol pins, about 2,050 lines of Verilog.

![One wire: a request, and the answer that the chip gives by itself 10 us later](demos/1-spec-to-wire/wave.svg)

*A bus invented after the chip's logic was finished. [One page of rules](demos/1-spec-to-wire/SPEC.md), 32 + 51 words of program, and a peer written from the same page that measures every
edge of the chip's answers in 4,000 exchanges. Run it: `python demos/1-spec-to-wire/run.py`, 35 seconds.*

## What we claim, and where to check it

Everything below ran on the Verilog of commit [`1773146`](https://github.com/lucasew0/ttihp-js-asic/tree/1773146/src), in simulation. **Nothing has run on hardware yet.**
The commands start from a clean clone ([how to install](#try-it)); the times are from a busy 4-core machine.

| Claim | Result | Evidence and command | Time |
|---|---|---|---|
| It speaks protocols it was not designed for | **45 of 45** real protocols, picked by a hash and not by us, read back without a fault by sigrok's decoders | [the list](docs/protocols.md#45-protocols-that-chance-picked), `python verify/heldout/table.py` | 3 min |
| Four of them at once | **640 of 640** made-up protocols, one on each engine, right to the edge. **583 of 640** when pulses last only 20 to 150 ns | [below](#four-protocols-at-once), `python verify/four/run.py` | 2 min |
| It also plays the well-known ones | 9 buses in 22 roles, among them a USB mouse, a CAN node and an Ethernet station. **110 of 110** tests | [example programs](examples), `cd test && make` | 20 min |
| It works with circuits that we did not write | 9 public cores: UART, I2C, SPI (two), CAN, a USB host, JTAG, SWD, PS/2 | [`verify/cores`](verify/README.md), `verify/cores/fetch.sh && cd verify && python -m pytest cores` | 2.5 min |
| A device can bring its own driver | A device's first message is the program with which the chip then speaks to it: **319 of 320** made-up devices, 288 of 320 fast ones. Without the lesson 1 and 0 | [`verify/teach`](verify/README.md), `cd verify && python teach/study.py formats --count 320 --seed readme1` | 6 min |
| A damaged message leaves no trace, a refused one goes out again, without the processor | **195 of 200** random links where every third message is damaged or refused. By program, the same chip manages 64 | [`verify/undo`](docs/architecture.md#6-byte-engine), `cd verify && python undo/link.py --seeds 200 --first c1fb5f1_` | 30 s |
| Two engines can watch each other | 608 stored bits turned over in twins: **all 79 that did harm were noticed**. In engines without a twin, none of 22 | [twins](docs/architecture.md#71-twins), `cd verify && python twin/flips.py --count 1200 --seed 20261229` | 1 min |
| The Verilog does what the model says | **50 of 50** proofs, for every state and every input | [how](verify/README.md#how-the-proofs-work), `cd verify && python -m prove` | 13 min |

## The idea

A protocol has two halves that want different machines. The **wires** need exact timing and little thought. The **messages** need thought and can wait a little.

![Four bit-engines at the pins, a processor for the messages, queues, checksums and a feeder in between](docs/img/blocks.svg)

- **Four bit-engines** own the wires. Every instruction lasts exactly the ticks that stand in the listing, so a program reads like the wave. Line codes (NRZI, Manchester, stuffed bits)
  are done on the way to the pin.
- **One byte-engine**, a small 16-bit processor, owns the messages: addresses, tables, decisions.
- **In between** sit queues, two checksum units for any polynomial up to 32 bits, and a feeder that moves words between memory and queues.

The host loads all of it over SPI, writes one register and may leave.

### A program and its wave

These four instructions send a word on the bus in the picture above. An instruction lasts one tick, here 0.25 us; `[2]` adds two more.

```asm
word:   out l0 0 [1]                ; every bit begins with 0.5 us low
        out l0 tsr crc [2]          ; the bit itself for 0.75 us, also into the checksum
        out l0 1 [1]                ; high for the rest
        jmp x-- word
```

Assemble it, or any of the [22 example programs](examples), from the command line: `cd sw && python -m braavos ../demos/1-spec-to-wire/loft.bit`.
[All instructions and registers](docs/registers.md), [how each part behaves](docs/architecture.md).

## What is new, and what is not

Five things that a PIO does not have. All are off after reset, so a simple program stays simple:

1. **Answers without a program's help.** A table of four patterns watches the bits that come in. When one fits, the next instruction drives the answer, one tick later. An I2C target acknowledges
   its address that way. A *lookup* does the same with memory: a word that arrives is an address, and the answer lies in the queue 3 clocks later.
2. **Stuffed bits that no program has to count.** The coder makes the instruction happen twice, and the bit lasts as long as the loop does. So two instructions receive low-speed USB:
   `wait fall l0 resync`, then `in l0 dec crc` over and over ([explained](docs/writeup.md#3-one-program-line-by-line)).
3. **A message counts, or it never happened.** The engine checks the checksum itself and says `keep` or `undo`. After `undo` the feeder goes back: a refused message is sent again, a damaged one
   leaves nothing in memory, and the processor sleeps through it. The principle is old: AT&T's PROVE chip did it for its own protocol
   (Krishnakumar and others, IEEE Transactions on Communications 42(8), 1994). Here it is an instruction that any protocol can use.
4. **Drivers that come over the wire.** The chip can take its next program from the device that has just been plugged in. A [proof](verify/harmless) shows that no such lesson, damaged or
   hostile, can overwrite the program that listens.
5. **Engines that watch each other.** Two can run as twins; at the first difference the pins let go within two clocks. Lockstep is an old idea too; here software chooses when to pay for it.

The [ten-minute write-up](docs/writeup.md) explains each with its numbers and what went wrong on the way.

## Four protocols at once

Reprogrammable is one thing, sharing is another. So each engine gets an invented protocol of its own, drawn at random (pulse-distance, pulse-width, Manchester with checksum, and so on),
and all four send and receive at the same moment. The host loads them, starts them and stays away. A judge that knows only the rules of each protocol reads the wires.

| Shortest pulses | Protocols right | Groups of four with all right | The same edges as when running alone |
|---|---|---|---|
| 70 to 700 ns | **640 of 640** | 160 of 160 | 640 of 640 |
| 20 to 150 ns | **583 of 640** | 112 of 160 | 625 of 625 |

**What failed in the fast row:** 24 read a wrong bit, 17 sent an edge too far off, 15 had no program that fits (32 instructions, or no setting of the clock close enough), and 1 read too few bits.
All 57 have pulses below 50 ns, three clocks of the chip: from there up, 337 of 337 are right. The last column is the point of four separate engines: none of the four ever moved an edge of another.

**The control:** we take one pulse out of one line. The judge refuses 156 of 160, and the other three lines stay right in all 160. The four that pass are pulses that a receiver may
ignore. The seed is the hash of the chip's commit, not a number that we picked. `python verify/four/run.py --fast` repeats the second row, `--spoil` the control.

## Beside a PIO

The RP2350's PIO is the yardstick for this kind of chip, and the one that will sit next to ours on the board. Where it is better, it says so here.

| | BRAAVOS | PIO in the RP2350 | Better |
|---|---|---|---|
| Exists in silicon | no, simulation and layout | yes | **PIO** |
| Clock | 60 MHz, edges on half clocks: 8.3 ns | 150 MHz: 6.7 ns | **PIO** |
| Machines | 4 | 12 in three blocks | **PIO** |
| Memory behind it | 1 KB | 520 KB, two fast processors, DMA | **PIO** |
| Word in a queue | 16 bits, 4 deep | 32 bits, 4 deep, or 8 one way | **PIO** |
| Program space | 32 instructions for each machine | 32 shared by four machines | BRAAVOS |
| Checksums | in the engine, bit by bit, any polynomial to 32 bits | by the processor or the DMA, after the bits | BRAAVOS |
| Stuffed bits, NRZI, Manchester | in hardware, one instruction for a data bit | in the program | BRAAVOS |
| Answer that depends on the last 8 bits | next tick | by the processor, or a program written for it | BRAAVOS |
| Send again after a refused message | `undo` | by the processor | BRAAVOS |
| Runs a whole protocol while the host is away | yes, with its own processor | simple ones with DMA, else a processor of the RP2350 takes part | BRAAVOS |

Sources: [RP2350 product brief](https://pip-assets.raspberrypi.com/categories/1214-rp2350/documents/RP-008374-DS-1-rp2350-product-brief.pdf),
[PIO in the MicroPython manual](https://docs.micropython.org/en/latest/rp2/tutorial/pio.html).

## Try it

On Debian or Ubuntu:

```sh
git clone -b combined-undo-twins https://github.com/lucasew0/ttihp-js-asic && cd ttihp-js-asic
sudo apt install verilator iverilog sigrok-cli                     # verilator 5 or newer
pip install -r test/requirements.txt -r demos/requirements.txt z3-solver yowasp-yosys hypothesis

python demos/1-spec-to-wire/run.py                                 # 35 s: from a page of text to 4,000 checked exchanges
(cd test && make COCOTB_TEST_MODULES=test)                         # 15 s: UART, SPI, I2C, checksums, host port
python verify/four/run.py --groups 8                               # 10 s: four invented protocols at once
```

Then change a line in `demos/1-spec-to-wire/loft.bit` and run the first one again. The peer says what no longer fits. More demos: [`demos`](demos/README.md).

## How we test it

One AI wrote the chip, its model and most tests, so agreement among those proves little. We looked for judges that we could not influence:

- **Chance picks the protocols, sigrok judges.** 45 from the list of a public decoder project, in the order of a hash. Using that list is an idea of
  [Vernier](https://github.com/conboy/vernier); the draw and the control are ours.
- **Other people's circuits** at the other end of the wire, unchanged.
- **Proofs** that the Verilog and a readable Python model agree, and that no engine can disturb another.
- **We broke the chip on purpose.** Of 47 small faults planted in the Verilog the proofs caught 46, random programs 36, the first eight tests 19. The one that got past the proofs
  showed a real hole in them, now closed.
- **Every check has a control** that must fail: a lost pulse, a moved edge, another device's lesson.

[More, with commands and times](verify/README.md).

## State of the layout

![Where the blocks lie: the four bit-engines take most of the room, their program stores the right edge, memory and byte-engine the lower left corner](docs/img/layout.png)

| | Local build | GitHub's build |
|---|---|---|
| Room | 8x4 tiles, about two thirds full, 52,000 cells and one SRAM macro | same netlist |
| Speed at the slow corner | 63.8 MHz; the chip needs 60 | [running](https://github.com/lucasew0/ttihp-js-asic/actions/workflows/gds.yaml?query=branch%3Acombined-undo-twins) |
| Setup and hold, three corners, clock high for 40 to 60 % of its period | no failure, with 20 % of the clock kept for the board | running |
| Antenna rules, layout against netlist | pass | running |
| Precheck, tests on the finished gates | not run locally | running |

The speed is close to what is needed, so small changes must be measured again. Commits `d485dad`, `c1fb5f1` and `1773146` hold the same circuit: the netlist after synthesis is the same line for line.

## Limits

- Simulation only. No analog effects, no cable, ideal pull-ups. An [FPGA version](fpga/de10_lite) exists as a project that nobody has run on a board yet.
- 32 instructions for each engine, 1 KB of memory for code and data together. A USB mouse with its tables fills 476 of the 512 words.
- 10BASE-T is received with edges up to 8 ns early or late; the standard allows 13.5 ns. As a JTAG target the chip follows 500 kHz and fails at 600, as an SWD target 700 kHz and fails at 850.
- Three of the 45 drawn protocols are not at full speed or complete: LPC runs at 3 MHz instead of 33, the DCF77 time signal 1,000 times too fast to save simulation time, and AC'97 lacks
  the codec's data line. Many were tried in one role only; the [list](docs/protocols.md) says which.
- USB and CAN need a transceiver on the board, I2C needs pull-ups.
- The programs were written by an AI that knew the chip. That somebody else could write them as easily is not shown.

## How we used AI

Claude and Codex wrote most of the Verilog, the programs, the tests and this text; the team chose the direction and the priorities. [What that means for what you can trust](docs/ai.md).

## Where things are

| | |
|---|---|
| [`docs/writeup.md`](docs/writeup.md) | the ten-minute write-up |
| [`docs/architecture.md`](docs/architecture.md), [`docs/registers.md`](docs/registers.md) | the parts in detail; every register and instruction |
| [`docs/protocols.md`](docs/protocols.md) | every protocol: role, speed, program, judge |
| [`examples`](examples), [`sw/braavos`](sw/braavos) | programs ready to load; the two assemblers |
| [`src`](src), [`test`](test), [`verify`](verify/README.md) | the Verilog; cocotb tests; everything that tries to prove us wrong |
| [`docs/info.md`](docs/info.md) | pinout and first steps for the Tiny Tapeout datasheet |

Team: Piyush, Aryan, Aanandii, Ayush, Manish, Lucas. Licence: [Apache 2.0](LICENSE).
