# BRAAVOS in ten minutes

A chip that becomes a protocol when you load one. This is the story: what the problem is, how the chip answers it, what is new in it, how we tried to prove ourselves wrong, and what does
not work. The numbers are from commit [`26efc2d`](https://github.com/lucasew0/ttihp-js-asic/tree/26efc2d/src), all in simulation. Nothing has run on hardware.

Contents: [the problem](#1-the-problem) · [the chip](#2-the-chip) · [one program, line by line](#3-one-program-line-by-line) · [five techniques](#4-five-techniques) ·
[how we tested](#5-how-we-tested) · [what went wrong](#6-what-went-wrong) · [what it cannot do](#7-what-it-cannot-do)

## 1. The problem

Software on a processor can speak any protocol, but not on time. A fixed circuit is always on time, but speaks one protocol. Programmable I/O blocks sit in between: a tiny program sets
pins at exact moments. They usually stop at the bits. The checksum, the acknowledge, the address and the retry go back to a processor, and the wires have to wait for it.

Those are the parts where protocols differ most. In I2C the answer is due half a bit after the address. In USB a device has a few microseconds to check a message and
answer. In CAN a sender must notice within one bit that another node has won.

So our question was: **which small circuits must sit next to a programmable pin, so that a whole protocol, and one that nobody told us about, runs without help from outside?**

## 2. The chip

![Four bit-engines at the pins, a processor for the messages, queues, checksums and a feeder in between](img/blocks.svg)

**The bit-engines** (four of them) own the wires. Each has 32 instructions of its own, two counters, four lanes that can go to any of the 19 pins, and a clock divider with fractions.
Every instruction takes one tick, or up to seven more if the listing says so. There are only seven kinds: jump, wait, out, in, set, load a counter, and control.

**The byte-engine** owns the messages. It is a plain 16-bit processor with eight registers that runs from 1 KB of memory. It sleeps until something happens.

**Between them** are the parts that need no program: queues, two checksum units for any polynomial up to 32 bits, and a feeder that carries words between memory and queues.

The host loads everything over SPI and can then stop. [Details](architecture.md), [every register and instruction](registers.md).

## 3. One program, line by line

This receives low-speed USB, 1.5 Mbit/s:

```asm
        wait fall l0 resync     ; the first edge of a packet sets the clock
.wrap_target
        in l0 dec crc           ; one data bit, over and over
.wrap
```

Two instructions. The second does this on every bit: it samples in the middle, turns the NRZI code back into a bit, drops a stuffed bit, feeds the checksum, shifts the bit
in, hands over a full byte, and moves its own clock when an edge comes early or late. The settings for it are ten words, listed at the top of
[the file](../examples/usb-mouse/engine0.bit). With 13 instructions that watch for the end of a packet, 8 that send, and 235 words for the byte-engine it is a
[mouse](../examples/usb-mouse) that a USB host written by somebody else finds, asks for its descriptors and recognises.

For a bus from a page of text to a checked wave, see [the first demo](../demos/1-spec-to-wire/README.md); to write your own, [six steps](first-program.md). [All 22 programs](../examples).

## 4. Five techniques

Each one is there because a protocol failed without it, or needed a trick that would not carry over to the next protocol. All are off after reset.

### A stuffed bit repeats the instruction

USB and CAN insert an extra bit after a row of equal ones. A program that counts data bits would have to notice each of them, in the middle of a loop with exact timing.
Here a small circuit between the program and the pin inserts it: it holds the `out` instruction for one bit longer, or on the way in repeats the `in` and throws the extra bit away. The program counts data bits
and never learns about the stuffed ones.

The hard part was the time. A loop for one bit is an `out` and a jump. Only the `out` is repeated, so the extra bit would be too short by the jump. So the engine measures how many ticks pass from one bit to the next
and makes the extra bit last as long. That works for loops of 2 to 32 ticks, sending and receiving.

### Answers that are ready before the question is over

Each engine compares the last eight bits with four patterns on every bit that comes in. If one fits, the next instruction can drive the answer. That is one tick.
An I2C target acknowledges its own address and no other with this, and the processor only wrote the address into the table once.

A *lookup* does the same with memory: the word that has just arrived is an address, and the word at that place is in the sending queue three clocks later.
We used it to play a flash memory. A RISC-V processor (PicoRV32 with its own flash controller, unchanged) starts from it and fetches every instruction over SPI.

### A message counts, or it never happened

A message with a wrong checksum has already filled a buffer when the error shows. A message that was refused has to be found and sent again. Normally a processor cleans up, while the next message
is already coming.

Here the engine checks the checksum bit by bit and then says one of two things. `keep`: the message counts. `undo`: the feeder goes back to where the last good message ended, and
the queue is emptied. A damaged message leaves nothing in memory, and a refused one goes out again, without the processor.

The principle is old. AT&T's PROVE chip kept a channel's new state apart until its packet had proved valid (Krishnakumar and others, IEEE Transactions on Communications 42(8), 1994). There it served one protocol.
Here it is an instruction for any.

**Test:** 200 random links, each with its own speed (4 to 24 clocks to a bit), message length, checksum and moment for the answer. The chip receives on one link and sends on another at the same time, and every third
message is damaged or refused. **195 of 200** came out right: nothing lost, nothing doubled, every answer in its bit. The five failures are long messages at 6 to 10 clocks to a bit, where rounding to whole clocks moved a late
bit too far. For a comparison without `undo` we let a program on the byte-engine decide, and only receive: **200 of 200** with `undo`, and 31 and 64 of 200 for two such programs. They
come too late, because the answer is due before the program knows whether the message was good. A refused message is on the wire again after
267 ns (median). `cd verify && python undo/link.py --seeds 200 --first c1fb5f1_`; add `--roles in` for receiving alone, `--by after` or
`--by during` for the two programs.

### A device that brings its own driver

If a protocol is only 32 instructions and ten settings, it fits in a message. So a device can introduce itself: the first thing it sends is a lesson with a checksum, on one wire,
in a fixed slow format. The chip loads what it hears into a free engine, and from then on speaks the device's protocol.

This would be a bad idea if a broken or hostile lesson could take over the chip. A lesson can only choose from a table of pins, and [a proof](../verify/harmless) covers every signal on
the wire: none leads the listening program out of its own memory.

**Test:** 640 made-up devices, each with its own protocol, three messages each. With pulses of 40 ns to 4 us, **319 of 320** were understood; with 20 to 150 ns, 288 of 320. When the host loads the same programs over SPI, without any lesson, it is 319
and 287. So learning over the wire loses nothing. As a control we taught the chip another device's lesson: it understood 1 of 320 and 0 of 320. `cd verify && python teach/study.py formats --count 320 --seed readme1`

### Engines that watch each other

Two engines can run the same program on the same pins. On every clock the chip compares what leaves them. At the first difference the pins let go within two clocks and the processor wakes up.
Lockstep is an old idea from safety chips. What is ours is the choice: four jobs, or two that watch themselves, decided by one register.

**Test:** We turned over one random stored bit at a random moment, 1,200 times. In a pair, 608 times: 78 of them changed what an engine did, and **all 78 were noticed**: 5 one clock after a wrong level had reached a pin, the others before that or without any wrong level. In engines without a copy, 304 times: 22 did harm and
nobody noticed. In the rest of the chip, 288 times: 45 did harm and nobody noticed, because twins do not cover what they share, such as the memory and the bus. `cd verify && python twin/flips.py --seed 20261229 --count 1200`

## 5. How we tested

One AI wrote the Verilog, the model and most of the tests. If it misunderstood something, all three would agree on the mistake. So the question for each test was: who is the judge, and could we have influenced it?

| Question | Judge | Result |
|---|---|---|
| Can it speak protocols that we did not choose? | sigrok's list, all that were new to us; sigrok reads them | [45 of 45](protocols.md#45-protocols-that-we-did-not-choose) |
| Can it hear them too? | a second chip gets the recording of the first at three speeds; it must say what sigrok said | 17 of 17 that were only sent before; 12 are still only sent |
| Can it speak four at once? | random protocols; a judge that knows only the rules | [640 of 640, fast ones 589 of 640](../README.md#four-protocols-at-once) |
| Does it work with other people's circuits? | nine public cores, unchanged | all 9 work; [14 tests](../verify/cores/test_cores.py) |
| Does the Verilog do what the model says? | a solver, for every state and input | 55 of 55 proofs; the program store is left to random programs |
| Can one engine disturb another? | a solver | proved: only through named channels |
| Do the tests notice a broken chip? | 47 faults planted at random | proofs 45, random programs 36, the first eight tests 19 |

**Controls.** The tests that carry our claims have a version that must fail. We take one pulse out of a recording and the judge has to refuse it; we teach the chip another device's lesson and nothing may be understood.
A test that cannot fail proves nothing.

**Failures.** We count what failed and print it. Of the fast invented protocols, 51 of 640 failed, all with pulses under three clocks of the chip.

**Seeds.** The four-at-once test draws its protocols from the hash of the chip's commit (its first version had all four messages on the wires together in only 87 of 160 groups;
[those results](../verify/four/results/first-version) are kept), and the order of the 45 real ones came from the hash of an earlier commit, not from us.

[Everything, with commands and times](../verify/README.md).

**Gates.** The chip that is made is not the Verilog but the gates that the tools made of it. On the netlist of a finished layout of the version before the last repair the 640 invented protocols, four at once, came out as before: 640 of 640. That run has no
delays; the delays are checked by timing analysis, which leaves [1.5 ns in the slowest corner](layout/README.md).

## 6. What went wrong

- **Stuffed bits were too short.** In the first version the extra bit lasted only as long as its instruction, without the jump of the loop. Our own USB program had no jump, so it passed. A second program with
  a jump showed it. ([`83c3a85`](https://github.com/lucasew0/ttihp-js-asic/commit/83c3a85) and what followed)
- **Our program for the first demo was wrong, and our own judge did not see it.** After a message for another device the chip was deaf for 3 us. The judge that we had written always waited longer before the
  next question. A second judge, written by an AI session that had seen only the page of rules, asked sooner: 471 of 480. After the repair 6,000 of 6,000.
- **An event could get lost** when it came on the very clock on which software cleared the flags. Running the model beside the Verilog showed it.
- **A proof had a hole.** All proofs passed on a chip with a planted fault: the half-clock input on an inverted line. Model and proofs had simply left those pins out. The chip was right, by luck.
  Now they are in, and there is a test.
- **The layout had an antenna fault** on one long wire, and ten rounds of adding diodes did not cure it: a diode is reached on a higher metal layer, too late for a long wire on a low one. Moving
  the wire to a higher layer did. The build was green all the time; only a line near the end of its log said so.
- **A start could get lost.** If the host started the byte-engine on the very clock on which its program halted, or one clock earlier with a reset, the byte-engine stayed still. A test that looks for an order that explains
  what host and engines saw found it. It is repaired, and `cd verify && python -m fetchahead.halt --old DIR` proves, against the old Verilog in DIR, that the repair changed nothing else.
- **Edges reached the pins too late** for a board with a slow clock edge. The choice of the engine stood behind the last flop. Now each pin has flops of its own, right beside it.
- **Ideas that we dropped.** A counter that loads itself from the queue and a lane that passes a pin straight through gained too little for their area. Many others turned out to need no new circuit, only a program.

## 7. What it cannot do

- **Nothing has run on hardware.** No cable, no analog effects. There is an [FPGA project](../fpga/de10_lite) that nobody has loaded on a board yet.
- **Fast wires.** A bit needs about three clocks, 50 ns, to be safe; below that some protocols work and some do not. An engine sets several data wires one after the other, so a wide fast bus such as LPC at
  33 MHz is out of reach (it ran at 3).
- **Big programs.** 32 instructions for each engine, 1 KB for the processor and its data. The mouse with its tables fills 477 of 512 words.
- **Slow answers from the processor.** As a JTAG target the chip follows 500 kHz, as an SWD target 700 kHz. Everything that a table or a lookup can answer is faster.
- **Ethernet at the edge of the standard.** 10BASE-T is received with edges up to 8 ns early or late. The standard allows 13.5.
- **Ease.** An AI session that knew nothing of the chip programmed the bus of the [first demo](../demos/1-spec-to-wire/README.md) from [our guide](first-program.md), without the Verilog, and was right [at the first
  try](../examples/unseen/README.md): 4,000 of 4,000 exchanges. That is one bus and one try, by the same AI model that helped us. No person outside the team has tried yet.
