# An invented bus, from a page of text to an exchange on the wire

Nobody designed the chip for the Loft bus: it did not exist when the chip's logic was finished. Its rules are [one page](SPEC.md). Two short
programs make the chip a sensor on that bus. Another controller, written from the same page, asks it 4,000 times and checks every edge.

![A request that writes 0x42 into register 3, and the answer that the chip gives by itself](wave.svg)

    python demos/1-spec-to-wire/run.py             # 35 s, from a clean checkout

**Result: 4,000 of 4,000 exchanges are as the page wants them, and 14 of 14 planted mistakes are noticed.** Every exchange that was started is counted.
A [second judge](#the-second-judge), whose author had seen nothing but the page, first found a mistake in our program: 471 of 480. Now it finds none in 6,000 requests.

| | |
|---|---|
| Who does what | The host loads 29 + 51 words of program and the settings, then never touches the chip again. The chip hears the request, checks it, keeps the registers and answers |
| Exchanges | 2,490 requests that need an answer, some after a message that broke off; 1,510 that need silence: one or two flipped bits, another address, cut short |
| Judge | [`peer.v`](peer.v): its own clock, up to 2.9 % off, edges shaken by up to 0.09 us, its own arithmetic for the check bits, its own copy of the registers. It measures every edge of an answer |
| Planted mistakes | The same program with one thing wrong each: bit order, check bits, bit time, too early, too late, deaf to the address, and so on. The peer says what is wrong |
| Ran on | Simulation of the chip's Verilog. Not on hardware |

## The program

[`loft.bit`](loft.bit) is the wire: 29 instructions on one of the four bit-engines. This is the part that sends a word:

```asm
word:   out l0 0 [1]                ; every bit begins with 0.5 us low
        out l0 tsr crc [2]          ; the bit itself for 0.75 us
        out l0 1 [1]                ; and high for the rest
        jmp x-- word
```

An instruction lasts one tick, here 0.25 us, and `[1]` adds another one. So the lines can be read as the wave above. `crc` lets the CRC unit
see the bit as it passes, and the seven check bits are ready when the word is out.

[`loft.byte`](loft.byte) is the sensor: 51 words on the byte-engine, 8 of them the registers. It compares the address, counts the writes and decides when to say nothing.

## The second judge

[`second-peer/judge.v`](second-peer/README.md) was written from `SPEC.md` by another AI session, which had not opened our peer, the program or this page. It is stricter: it
asks again as early as the page allows, plays a second sensor on the same wire, sends messages without a mark, and measures an answer in two ways.

| Program | Requests | Right |
|---|---|---|
| as it was when the judge first met it ([record](second-peer/first-run.txt)) | 480 | 471 |
| now ([record](second-peer/full-run.txt)) | 6,000 | 6,000 |

(An attempt in Verilator before that does not count: its random numbers repeat there.) The nine were all one mistake. After a message for somebody else the chip was deaf for about 3 us, and the page lets the controller ask again sooner. Our own peer always waited longer,
so it never saw this. The repair was to listen while the byte-engine thinks, which also made the program 3 words shorter. The judge was not changed.

    python demos/1-spec-to-wire/run.py --second    # 480 requests, 2 min, needs iverilog

## Look closer

    python demos/1-spec-to-wire/run.py --show      # 20 exchanges, one line each
    python demos/1-spec-to-wire/run.py --picture   # draw the picture again

Change a line of `loft.bit` and run it again: the peer says what no longer fits.

## What this does not show

- The page, the programs and the first peer were written by the same AI, in this order. The second judge comes from another session of the same model: a second
  reading of the page, not a second team's.
- The bus was invented for this demo, by somebody who knows the chip. For protocols that chance picked see
  [`verify/heldout`](../../verify/heldout/README.md) and [`verify/teach`](../../verify/README.md).
- One wire, 500 kbit/s, an ideal pull-up. No analog effects.
