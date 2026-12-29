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

`wait` stops until something happens. `resync` starts the tick anew at that moment, so a sender that is a little fast or slow is followed bit by bit.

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
| A checksum | unit 0 or 1: width, polynomial, start value ([registers](registers.md)); `out l0 tsr crc` feeds it, `out l0 sum` sends it, `in l0 sum` and `jmp badsum` check it |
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
does this for a bus with addresses, registers and check bits.

## What usually goes wrong

- **One tick too many.** `ld`, `pull` and `jmp` take a tick as well. Assemble with `cd sw && python -m braavos FILE.bit` to see every word.
- **Autopull or PULL, not both.** With `autopull` the `out` fetches the next word itself; then leave `pull` away.
- **The pin does nothing.** It needs three things: `"oe"` or `"od"` for the lane, a PINSEL, and a start in G_CTRL.
- **Garbage at the start.** Write settings first and start last. A change of PINSEL or LANECFG reaches the pin two clocks after the write.
- **More than 32 instructions.** Use `x` and `y` for two loops, `side` for a second wire, or another engine for the other direction.
- **Two engines on one pin** do not work. For a shared wire give each its own pin and join them on the board.

Every instruction and register: [registers.md](registers.md). How each part behaves: [architecture.md](architecture.md). 22 more programs: [`examples`](../examples).
