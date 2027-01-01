# BRAAVOS

**Load two short programs, and this chip speaks a protocol it was not designed for: by itself, without a host, with edges placed to 8.3 ns.**

A protocol emulator for the Jane Street x Tiny Tapeout contest. IHP SG13CMOS5L, 8x4 tiles, 60 MHz, 19 protocol pins, about 2,050 lines of Verilog.

**[Try it in your browser](https://lucasew0.github.io/ttihp-js-asic/try/)** · [ten-minute write-up](docs/writeup.md) · [write your own protocol](docs/first-program.md) · [six demos](#see-it-work) · [every test](verify/README.md)

![One wire: a request, and the answer that the chip gives by itself 10 us later](demos/1-spec-to-wire/wave.svg)

*A bus invented after the chip's logic was finished. [One page of rules](demos/1-spec-to-wire/SPEC.md) became 29 + 51 words of program. A peer written from the same page asks 4,000 times and
measures every answer. Run it: `python demos/1-spec-to-wire/run.py`, 35 seconds.*

## What we claim, and where to check it

Everything here ran on the Verilog of commit [`1773146`](https://github.com/lucasew0/ttihp-js-asic/tree/1773146/src), in simulation. **Nothing has run on hardware yet.**
The chip on this branch differs from that commit in one repair: starting the byte-engine again on the exact clock on which it halted left it
stopped (a plain start: dead, though the run bit read 1; a start with a reset, one clock earlier: lost). `python -m fetchahead.halt` proves
that the byte-engine is otherwise the same on every clock.
The commands start from a clean clone ([how to install](#try-it)). Times are for a computer with 4 cores.

| Claim | Result | Look closer | Command | Time |
|---|---|---|---|---|
| It speaks protocols that it was not designed for | **45 of 45** real protocols: every decoder of sigrok, an open logic analyser, that reads pins and was new to the chip (two of them read the same bus). sigrok judges. In 16 one chip plays both ends, in 17 a second chip hears the first, 12 are only sent | [the list](docs/protocols.md#45-protocols-that-we-did-not-choose) | `python verify/heldout/table.py` | 3 min |
| Four of them at once | **640 of 640** invented protocols, four at a time, all four on the wires together. With pulses near the chip's own clock, 20 to 150 ns: **589 of 640** | [below](#four-protocols-at-once) | `python verify/four/run.py` | 1 min |
| It works with circuits that we did not write | 9 public cores, among them a USB host, a CAN controller and a debug port: **14 of 14** tests | [`verify/cores`](verify/README.md) | `verify/cores/fetch.sh && cd verify && python -m pytest cores/test_cores.py` | 2 min |
| The Verilog does what its readable model says | **50 of 50** proofs, for every state and every input of all blocks but the program store, which random programs test | [how](verify/README.md#how-the-proofs-work) | `cd verify && python -m prove` | 8 min |

All results are with their failures. What else we measured: [the write-up](docs/writeup.md) and [every test](verify/README.md).

## See it work

| Demo | What happens | Result |
|---|---|---|
| [The chip in your browser](demos/6-in-your-browser/README.md) | One page that runs the chip's Verilog. Invent a protocol, change the program, cut a cable. **[Open it](https://lucasew0.github.io/ttihp-js-asic/try/)**, or download [`index.html`](demos/6-in-your-browser/index.html) | every edge as in the native simulation |
| [From a page of text to the wire](demos/1-spec-to-wire/README.md) | The bus above | 4,000 of 4,000 exchanges, 14 of 14 planted mistakes noticed |
| [Four different buses at once](demos/2-four-at-once/README.md) | The sensor from above, a UART, LEDs and SPI both ways | 40 of 40 rounds, 0 of 497,873 edges moved |
| [A device that brings its own driver](demos/3-own-driver/README.md) | An unknown device sends the program for its own protocol, and the chip speaks it | 96 of 96; 318 of 320 in a larger run |
| [Any cable will do](demos/4-any-cable/README.md) | Two chips talk while wires are swapped, cut and shorted; on 10 of the cables one chip also loses its power and comes back | 40 of 40 cables: nothing lost, except the few words under way when the power fails |
| [Not today](demos/5-not-today/README.md) | A sensor dies while it is read. The chip revives it and the program never notices | 0 of 84 failures noticed; without the chip 84 |

A second judge for the first demo was written by another session of the same AI, which had seen only the page of rules. It found a mistake in our program: 471 of 480 requests right. After a message for somebody else the chip was
deaf for 3 us. Our own judge had always waited longer, so it never saw that. After the repair: 6,000 of 6,000. [The whole story](demos/1-spec-to-wire/README.md#the-second-judge).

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

**[From a page of rules to a program, in six steps](docs/first-program.md)** shows how to write your own; its example runs in a second. We gave these pages and a checker, without the Verilog,
to a new AI session that knew nothing of the chip. It made the chip a sensor on the bus above [at the first try](examples/unseen/README.md), 4,000 of 4,000 exchanges right. It also named ten unclear places, which we then repaired. There are
[22 more programs](examples) for UART, SPI, I2C, USB, Ethernet, CAN, JTAG, SWD and PS/2, all taken out of our tests. [All instructions and registers](docs/registers.md),
[how each part behaves](docs/architecture.md).

## What is new, and what is not

Many chips have small programmable machines at their pins; the best known is the PIO of the Raspberry Pi RP2350. Such a machine moves bits. A processor does the rest: checksums, acknowledges, repeats.
Five things let this chip do the rest itself:

1. **It answers one tick after the question.** Each engine compares the bits that come in with four patterns. If one fits, the next instruction sends the prepared answer. An I2C device acknowledges its
   address that way. A *lookup* does the same with memory: the word that has arrived is an address, and 3 clocks later the answer is ready to be sent.
2. **Programs never see stuffed bits.** USB and CAN insert an extra bit after a row of equal ones. Here the circuit that codes the line inserts and removes them, with the right length. So two instructions
   receive low-speed USB ([explained](docs/writeup.md#3-one-program-line-by-line)).
3. **A message counts, or it never happened.** The engine checks the checksum and says `keep` or `undo`. After `undo` a refused message is sent again and a damaged one leaves nothing in memory. The
   processor does nothing. Random links that receive and send at once: **195 of 200** without a fault. Receiving alone: 200 of 200, and 64 of the same 200 with a program instead. The principle is old: AT&T's PROVE chip did it for its own protocol
   (Krishnakumar and others, IEEE Transactions on Communications 42(8), 1994). Here any protocol can use it.
4. **A driver can come over the wire.** A device's first message can be the program for its own protocol. **319 of 320** invented devices were understood that way, and 1 of 320 when the chip had
   been taught another device's program. A [proof](verify/harmless) shows that no such message, damaged or hostile, can overwrite the program that listens.
5. **Two engines can run the same program and watch each other.** When they differ, both let go of their pins within two clocks. We flipped 608 stored bits: **all 78 that changed what an engine did were noticed.** Flips in the parts
   that the two share are not: 46 of 288 spoiled the messages there, unseen. Lockstep is an old idea; here software chooses when to pay for it.

The [ten-minute write-up](docs/writeup.md) explains each with its numbers and what went wrong on the way.

## Four protocols at once

Each engine gets an invented protocol of its own, drawn at random: pulse lengths, Manchester code, clock and data, question and answer, and so on. The host loads them, starts them and stays away.
At one moment all four messages are on the wires. A judge that knows only the rules of each protocol reads them.

| Shortest pulses | Protocols right | Groups of four with all right | Groups with all four on the wires together | Same edges as when running alone |
|---|---|---|---|---|
| 70 to 700 ns | **640 of 640** | 160 of 160 | 160 of 160 | 640 of 640 |
| 20 to 150 ns | **589 of 640** | 114 of 160 | 146 of 160 | 627 of 627 |

**What failed in the fast row:** 18 sent an edge too far off, 20 read wrong or missing bits, and 13 had no program that fits in 32 instructions or finds a clock setting close enough. All 51 have pulses below
50 ns, three clocks of the chip; from there up, 355 of 355 are right. In all 1,267 that ran, no engine ever moved an edge of another. On the gates of the finished layout the first row gives the same: 640 of 640.

**The control:** we take one pulse out of one line. The judge refuses 157 of 160, and the other three lines stay right in all 160. In the three that pass, the program did not need that pulse. The protocols are
drawn from the hash of the chip's commit, not from a number that we picked. `--fast` repeats the second row, `--spoil` the control.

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

Three other families come close in other ways. We compared documents, not measurements:

- **TI's PRU** is a pair of small processors with exact timing at the pins and a [CRC unit beside them](https://software-dl.ti.com/mcu-plus-sdk/esd/AM263X/latest/exports/docs/api_guide_am263x/COMPONENT_PRU_GUIDE_INTRO.html).
  It has much more room for programs. One program does both the bits and the message; here they are apart, so a decision never moves an edge.
- **XMOS** writes whole interfaces [in software](https://xmos.com/io), on many threads, with [ports](https://www.xmos.com/documentation/XM-015272-AN/html/doc/rst/an03007.html) that serialise, buffer and wait for a value. It is the
  closest in spirit and far larger.
- **NXP's FlexIO** is [shifters and timers](https://community.nxp.com/t5/Kinetis-Microcontrollers/Understanding-FlexIO/ta-p/1115419) that registers connect. There is no program at the pins; a processor feeds it and decides.

## Try it

On Debian or Ubuntu:

```sh
git clone -b combined-undo-twins https://github.com/lucasew0/ttihp-js-asic && cd ttihp-js-asic
sudo apt install verilator iverilog sigrok-cli                     # verilator 5 or newer
pip install -r test/requirements.txt -r demos/requirements.txt z3-solver yowasp-yosys hypothesis

python demos/1-spec-to-wire/run.py                                 # 35 s: from a page of text to 4,000 checked exchanges
(cd test && make COCOTB_TEST_MODULES=test)                         # 15 s: UART, SPI, I2C, checksums, host port
python examples/first/run.py                                       # 1 s: your first program
```

Then change a line in `examples/first/send.bit` and run the last one again, or one in `demos/1-spec-to-wire/loft.bit` and run its `run.py --show`, half a second for 20 exchanges. The judge says what no longer fits.

## How we test it

One AI wrote the chip, its model and most tests, so agreement among those proves little. We looked for judges that we could not influence:

- **sigrok chooses the protocols and judges them.** We took all 45 decoders that read pins and were new to us, in the order of a hash, so that no early success was picked. The idea to use that list comes
  from another project, [Vernier](https://github.com/conboy/vernier).
- **Other people's circuits** at the other end of the wire, unchanged.
- **Proofs** that the Verilog and a readable Python model agree, and that no engine can disturb another.
- **We broke the chip on purpose.** Of 47 small faults planted in the Verilog the proofs caught 45, random programs 36, the first eight tests 19. One of the two that got past the proofs
  showed a real hole in them, now closed.
- **Controls that must fail**: a lost pulse, a moved edge, another device's program. Of the 45 recordings with one lost pulse sigrok refused 42; [why not the other three](docs/protocols.md#45-protocols-that-we-did-not-choose).

[More, with commands and times](verify/README.md).

## State of the layout

![Where the blocks lie: the four bit-engines take most of the room, their program stores the right edge, memory and byte-engine the lower left corner](docs/img/layout.png)

| | |
|---|---|
| GitHub's build: layout, Tiny Tapeout's precheck, antenna rules, layout against netlist | [passed](https://github.com/lucasew0/ttihp-js-asic/actions/runs/52465921585), for commit `1773146` |
| Highest clock at the slow corner | 61.8 MHz; the chip needs 60 |
| Clock high for 40 to 60 % of its period, 20 % of the clock kept for the board | no failure in three corners (local build) |
| Room | 8x4 tiles, about two thirds full, 52,000 cells and one SRAM macro |
| Tests on the finished gates, without delays | **26 of 26** in GitHub's build; the 640 protocols from above, four at once: **640 of 640** (local build) |

The speed is close to what is needed, so every change must be measured again. [Reports, and what is not perfect](docs/layout/README.md).

## Limits

- Simulation only. No analog effects, no cable, ideal pull-ups. An [FPGA version](fpga/de10_lite) with two demos and a guide passes in simulation; nobody has run it on a board yet.
- 32 instructions for each engine, 1 KB of memory for code and data together. A USB mouse with its tables fills 477 of the 512 words.
- **A known fault:** if the host starts the byte-engine again on exactly the clock at which its program halts, the byte-engine says that it runs and does nothing; one clock earlier, a start with a reset is lost.
  Stopping and starting it again helps. [Repaired in the next version](https://github.com/lucasew0/ttihp-js-asic/commit/e091730), which is not the one described here.
- 10BASE-T is received with edges up to 8 ns early or late; the standard allows 13.5 ns. As a JTAG target the chip follows 500 kHz and fails at 600, as an SWD target 700 kHz and fails at 850.
- Three of the 45 drawn protocols are not at full speed or complete: LPC runs at 3 MHz instead of 33, the DCF77 time signal 1,000 times too fast to save simulation time, and AC'97 lacks
  the codec's data line. 12 are only sent; the [list](docs/protocols.md) says which.
- USB and CAN need a transceiver on the board, I2C needs pull-ups.
- An AI that knew the chip wrote the programs. An AI that did not know it wrote [one more](examples/unseen/README.md) from the documentation. No person outside the team has tried yet.

## How we used AI

Claude and Codex wrote most of the Verilog, the programs, the tests and this text; the team chose the direction and the priorities. [What that means for what you can trust](docs/ai.md).

## Where things are

| | |
|---|---|
| [`docs/first-program.md`](docs/first-program.md) | from a page of rules to a running program |
| [`docs/writeup.md`](docs/writeup.md) | the ten-minute write-up |
| [`docs/architecture.md`](docs/architecture.md), [`docs/registers.md`](docs/registers.md) | the parts in detail; every register and instruction |
| [`docs/protocols.md`](docs/protocols.md) | every protocol: role, speed, program, judge |
| [`examples`](examples), [`sw/braavos`](sw/braavos) | programs ready to load; the two assemblers |
| [`src`](src), [`test`](test), [`verify`](verify/README.md) | the Verilog; cocotb tests; everything that tries to prove us wrong |
| [`docs/info.md`](docs/info.md) | pinout and first steps for the Tiny Tapeout datasheet |

Team: Piyush, Aryan, Aanandii, Ayush, Manish, Lucas. Licence: [Apache 2.0](LICENSE).
