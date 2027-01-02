# From a page of rules to a program

How to teach the chip a protocol that it has never heard of, in six steps. The finished program is in [`examples/first`](../examples/first); it runs in a second:

    python examples/first/run.py

You need a simulator (`sudo apt install verilator`, version 5) and Python. No knowledge of Verilog.

## 1. The rules

Say that a device wants this:

> One wire, high at rest. A bit begins when the wire falls and lasts 3 us. In a 1 the wire is low for 1 us, in a 0 for 2 us. A word has 8 bits, lowest first.

## 2. Find the tick

Every instruction lasts one tick, so choose a time that divides all others. Here the pieces are 1, 1 and 1 us. The loop also needs one instruction to jump back, so take half of that:
0.5 us, which is **30 clocks** of 60 MHz. (Fractions of 1/256 clock are possible too.)

## 3. Write the sender

```asm
.wrap_target
        pull block              ; wait for a word from the queue
        ld x 7                  ; 8 bits: the loop runs x + 1 times
bit:    out l0 0 [1]            ; 1 us low
        out l0 tsr [1]          ; 1 us with the level of the bit: a 1 is high already
        out l0 1                ; and high for the last 1 us, which is this line ...
        jmp x-- bit             ; ... and this one
.wrap
```

`l0` is lane 0 of the engine; which pin that is comes later. `tsr` is the word being sent. `[1]` makes a line last one tick more, up to `[7]`. After `.wrap` the
program goes on at `.wrap_target` without losing a tick. Count along: 2 + 2 + 1 + 1 = 6 ticks, 3 us.

## 4. Write the receiver

```asm
.wrap_target
        wait fall l0 resync     ; the bit begins here, and so does the clock of this engine
        nop [1]
        in l0                   ; 1.5 us later, in the middle: high is a 1
.wrap
```

`wait` stops until something happens. For `fall` and `rise` only an edge counts that comes while it waits, so the program has to be back in time. `resync` starts the tick anew at that moment:
the first instruction after it runs one tick after the edge, the second two ticks, and so on. So a sender that is a little fast or slow is followed bit by bit.

## 5. Choose the settings

The program says *when*. The settings say *how fast, which pin and which bit first*. In Python, with the helpers of [`regs.py`](../sw/braavos/regs.py):

```python
b.setup_engine(0, program("send.bit"), div=30,                   # a tick is 30 clocks
               shift=R.shift_cfg(tx_bits=8, tx_lsb=True, autopull=False),   # 8 bits to a word, lowest first; PULL fetches it
               lanecfg=R.lane_cfg({0: {"oe"}}))                  # lane 0 drives its pin high and low
b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))            # pin uo[0] shows engine 0, lane 0
b.setup_engine(1, program("receive.bit"), div=30,
               shift=R.shift_cfg(rx_bits=8, rx_lsb=True, autopush=True),    # a full word goes to the queue by itself
               lanein0=R.lane_in(R.uo(0)))                       # lane 0 listens to uo[0], inside the chip
b.write(R.glob(R.G_CTRL), 0b0011)                                # start engines 0 and 1 on the same clock
```

Each line is one or two SPI writes, the same on a real chip. What you may need for other protocols:

| The rules say | Setting or instruction |
|---|---|
| A shared wire with a pull-up; nobody drives it high | `lane_cfg({0: {"od"}})`. Writing 1 lets go |
| A wire that is upside down | `"inv_out"`, `"inv_in"` in the same place |
| Several wires | lanes 0 to 3, `lane_in(lane 0, lane 1)` in `lanein0`, lanes 2 and 3 in `lanein1`, one PINSEL for each output |
| A clock beside the data | `side 0`, `side 1` on any instruction, for the lane in `sscfg` |
| NRZI, Manchester, stuffed bits | `code=R.code_cfg(tx="nrzi", rx="nrzi", stuff_n=6, ones_only=True, ...)`, then `in l0 dec` |
| A checksum | unit 0 or 1: width, polynomial, start value ([below](#when-a-message-has-check-bits)); `out l0 tsr crc` feeds it, `out l0 sum` sends it, `in l0 sum` and `jmp badsum` check it |
| Answer at once if the last bits are X | a reflex slot: `R.reflex(count, mask, match, value)`, then `out l0 reflex` |
| Highest bit first | `tx_lsb=False`, `rx_lsb=False` |
| Bits closer than about 4 clocks | half-clock pins, `R.FRAC_HALF_IN`, and one `in` in a loop of its own as in [`examples/usb-mouse`](../examples/usb-mouse) |

## 6. Run it and look

```
$ python examples/first/run.py
one character is 0.5 us, the first byte:
  __----____--__----____--____--__----____--__----
  1     0     1     0     0     1     0     1
sent    ['0xa5', '0x0', '0xff', '0x3c']
heard   ['0xa5', '0x0', '0xff', '0x3c']
PASS
```

The script measures each pulse against the rules, not against the program. Change `[1]` to `[2]` in one line of `send.bit` and run it again: it says FAIL and how many pulses are wrong.

## When a message needs thought

As long as a host fills and empties the queues, you are done. To work without one, the byte-engine reads and writes the same queues:

```asm
E0_TXFIFO = 0x0C                        ; engine 0's queue for sending
E1_RXFIFO = 0x2D                        ; engine 1's queue of received words
loop:   waitev 0x02                     ; sleep until engine 1 has a word
        in   r1, E1_RXFIFO
        addi r1, r1, 1
        out  r1, E0_TXFIFO              ; send it back, plus one
        b    loop
```

Assemble it with `braavos.byteasm.assemble`, write the words to address 0 and add `0x100` to the start command. [`demos/1-spec-to-wire`](../demos/1-spec-to-wire/README.md)
is a whole sensor made that way, with addresses, registers and check bits.

Good to know: `in` and `ld` set the zero flag like a calculation, so `in r2, CRC0` and then `bne bad` needs no comparison. `cmpi` and `andi` take 0 to 255. The bits of `waitev` stand
at the end of [registers.md](registers.md). An event stays until its cause is gone: a queue has to be read, and the flag that `irq` sets is cleared with `out r7, E0_FLAGS` and bit 3 in r7.

## When a message has check bits

A checksum unit watches the bits of one engine. This one follows what engine 1 receives, 7 bits, x^7 + x^3 + 1, starting at 1111111:

```python
b.write(R.glob(R.CRC0), [R.crc_cfg(7, engine=1, rx=True),        # width, whose bits, received ones
                         0x09, 0,                                # x^3 + 1, low and high half; the highest power is left out
                         0x7F, 0])                               # the start value, low and high half
```

In the program `crcinit rx` loads the start value, and `in l0 crc` takes a bit into the word and into the checksum. Let the check bits go through `in l0 crc` too. Then the unit's VALUE (`CRC0 = 0x95` for the byte-engine) is
0 if the message is good. To send, use the other unit with `rx=False`: `crcinit tx`, `out l0 tsr crc` for the data, `out l0 sum` for the check bits.

## When a new message may break off an old one

`undo rx` empties the queue of received words and forgets the bits of a word that has begun; it leaves the queue for sending alone. `crcinit rx` starts the checksum again. That is all it takes.

If the bit itself tells whether it is data or the start of something new, look at the wire twice with `jmp pin l0` and store the bit afterwards. Point a second lane at the same pin
with `"inv_in"`: while the wire is high, `in l0` stores a 1 and `in l1` a 0. [This receiver](../examples/unseen/mine.bit) does both.

## When you need the exact delays, or a wire that changes direction

A reader who had only these pages had to find out the following by experiment.

- **From an edge at a pin to an edge at another pin**, in clocks of 16.7 ns, with a tick of one clock: `wait` and then `out` 3 to 4, `wait ... side 0` (or 1) 2 to 3, a guard 1.5 to 2.5. The side-set of a `wait` acts when the wait
  ends, not when it begins. The rest of a clock is chance: the edge comes at any moment between two clocks.
- **Letting go of a pin.** An open-drain lane (`"od"`) lets go when it writes 1. A push-pull lane (`"oe"`) always drives, and no instruction lets go of it; `out l0 reflex` without a hit writes 1 there. For a push-pull wire that
  both ends drive there are three ways. If it has a pull-up, use `"od"`. Let the byte-engine or the host write LANECFG or PINSEL, if there are some microseconds for it. Or use a **guard**:
  `b.write(R.glob(R.GUARD) + e, pin | level << 5 | 1 << 6 | lanes << 12)` takes the lanes in the mask `lanes` of engine `e` off their pins as long as the input `pin` has that level, whatever the program does.
- **Two reasons to let go.** A guard watches one pin. Let another engine make a signal out of both reasons, on a `uo` pin that nothing else uses, and let the guard watch that pin. Inputs 8 to 13 are the `uo` pins, heard inside the chip, one clock late.
  A `uo` pin can't let go: while a guard holds its lane it shows 1. A guard with bit 8 also starts its engine again at the moment when the level comes, once, not as long as it lasts.
- **Carry after `cmpi`, `sub`:** set means that the first number was smaller, so `bcs` branches if r < n and `bcc` if r >= n.
- **Autopull** fetches the next word when an `out` needs it, not ahead. `inv_out` has no effect on an `"od"` lane; write the opposite level.
- **A lookup** (an answer from memory 3 clocks after the question, without the byte-engine) needs a channel of the feeder. This one takes each word that engine 1 receives as a place in the 256 words from 0x100 on and sends the word there, and
  the 7 after it, by engine 2: `b.write(0x80C1, [0x100, 8])`, then `b.write(0x80C0, 1 | 7 << 4 | 1 << 7 | 1 << 10 | 2 << 11)`: engine, size of the ring (`log2(words) - 1`), RUN, LOOK, engine that sends. Channel 1 sends the words
  behind the first by itself and needs no settings. A word before the ring's end is followed by the ring's first one.

## Does this page work?

We gave it, with the examples and without the Verilog, to an AI session that knew nothing of the chip, together with [a bus that it had never seen](../demos/1-spec-to-wire/SPEC.md). Its program was right at the first try.
[What it wrote, and what it found missing here](../examples/unseen/README.md).

## What usually goes wrong

- **One tick too many.** `ld`, `pull` and `jmp` take a tick as well. Assemble with `cd sw && python -m braavos FILE.bit` to see every word.
- **Autopull or PULL, not both.** With `autopull` the `out` fetches the next word itself; then leave `pull` away.
- **The pin does nothing.** It needs three things: `"oe"` or `"od"` for the lane, a PINSEL, and a start in G_CTRL.
- **Garbage at the start.** Write settings first and start last. A change of PINSEL or LANECFG reaches the pin two clocks after the write.
- **More than 32 instructions.** Use `x` and `y` for two loops, `side` for a second wire, or another engine for the other direction.
- **Two engines on one pin** do not work. For a shared wire give each its own pin and join them on the board.

Every instruction and register: [registers.md](registers.md). How each part behaves: [architecture.md](architecture.md). 22 more programs: [`examples`](../examples).
