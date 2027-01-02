# ADAT Lightpipe sender, 48 kHz

ADAT Lightpipe (Alesis, US patent 5,297,181) carries eight channels of 24-bit audio over one optical fibre, between mixers, preamps and sound cards. It goes one way: a sender sends frame after frame without a break, one frame for each sample period, and the receiver gets its clock from the changes of the signal. There is no answer, no acknowledgement and no other wire.

**The chip is the sender.** The host gives it four user bits and a small table of samples. After the command `start` the chip sends the table over and over.

## 1. Numbers in short

| | |
|---|---|
| Frame | 256 bits: eight samples of 24 bits, four user bits, a sync, and fixed 1 bits |
| Frames per second | 48 000 |
| Bit rate | 256 x 48 000 = 12.288 Mbit/s |
| Bit cell | T = 81.380 ns (exactly 1 / 12.288 MHz) |
| Code | NRZI: a 1 is a change of level, a 0 is none |

## 2. The wire

| Name | Kind | Driven by | At rest |
|---|---|---|---|
| `OPT` | `out` | the chip, always, high or low | **low** (the light is off) |

`OPT` is the logic side of the optical transmitter: 1 is light, 0 is dark. The chip drives it low from the time it has been loaded until the stream begins, also while the host gives the commands `set_user` and `set_table`. (A wire that nobody drives reads as high, so letting go of it is not enough.)

## 3. Bits and timing

Time is divided into bit cells of equal length, one for each bit, with nothing between them, neither between bits nor between frames.

- **Bit 1**: `OPT` changes its level at the beginning of the cell, from low to high or from high to low.
- **Bit 0**: `OPT` does not change in this cell.

So the absolute level says nothing. It is never set back: each frame goes on from the level at which the one before has ended.

The limits for the chip, for the whole stream from its first edge on:

- **Rate.** The cells have a constant length between 81.299 ns and 81.462 ns, which is T with a tolerance of +-0.1 % (1000 ppm).
- **Place of the edges.** There is one even grid of cells of such a length, from the first edge to the last one that is looked at, so that each edge lies at most **12 ns** before or after the beginning of its cell. Errors must not add up: a cell that is a little too long has to be made good within the next few, and not only once in a frame.
- There are no other edges: no spikes, and no change in the cell of a 0.

With the frame below, two neighbouring edges are always 1 to 11 cells apart.

## 4. The frame

256 bits, sent in this order. Bit 0 is the first.

| Bits | Contents |
|---|---|
| 0 to 9 | sync: ten 0 bits |
| 10 | 1 |
| 11 to 14 | the user bits U3, U2, U1, U0, **U3 first** |
| 15 | 1 |
| 16 to 45 | the sample of channel 1 |
| 46 to 75 | the sample of channel 2 |
| ... | channels 3 to 7, 30 bits each |
| 226 to 255 | the sample of channel 8 |

The 30 bits of a sample are its 24 bits, **most significant bit first**, with a 1 after every four of them: bits 23 22 21 20, a **1**, bits 19 18 17 16, a **1**, ... bits 3 2 1 0, a **1**. So bit 255 of the frame is a 1, and the next frame begins right after it with its ten 0 bits. Thanks to the fixed 1 bits there are ten 0 bits in a row nowhere but in the sync.

There is no CRC, parity or other check field. The sync and the fixed 1 bits are all that a receiver can check.

### Worked example

User bits = 0x2, which means U3 = 0, U2 = 0, U1 = 1, U0 = 0. Samples of channels 1 to 8: 0x123456, 0xFFFFFF, 0x000000, 0x800001, 0xABCDEF, 0x7FFFFF, 0x000010, 0xC0FFEE. The bits, in the order of transmission:

```
sync, 1, user bits, 1    0000000000 1 0010 1
channel 1  123456        00011 00101 00111 01001 01011 01101
channel 2  FFFFFF        11111 11111 11111 11111 11111 11111
channel 3  000000        00001 00001 00001 00001 00001 00001
channel 4  800001        10001 00001 00001 00001 00001 00011
channel 5  ABCDEF        10101 10111 11001 11011 11101 11111
channel 6  7FFFFF        01111 11111 11111 11111 11111 11111
channel 7  000010        00001 00001 00001 00001 00011 00001
channel 8  C0FFEE        11001 00001 11111 11111 11101 11101
```

The whole frame as a number of 256 bits, the first bit on the left:
`0025194e95b7fffffff084210862108423adf3befdfffffff0842118721fffbd`

If `OPT` is low before this frame, its level in the cells 0 to 15 is `0000000000111001`, and in the cells 16 to 45 (channel 1) it is `111011100111010011100110110110`. The edges stand at the beginning of the cells 10, 13, 15, 19, 20, 23, 25, 28, 29, 30, ... 252, 253, 255. The frame has 143 bits that are 1, an odd number, so `OPT` is high at its end, and if the same frame follows, that one has all levels the other way round.

## 5. Host commands

| Command | Arguments | Result | When |
|---|---|---|---|
| `set_user(bits)` | a number from 0 to 15: U0 is its bit 0 (value 1), U1 its bit 1 (value 2), U2 its bit 2 (value 4), U3 its bit 3 (value 8) | none | before `start`, as often as the host likes |
| `set_table(rows)` | a list of 1 to 4 rows; each row is a list of eight numbers from 0 to 0xFFFFFF, the samples of channels 1 to 8 in this order | none | before `start`, as often as the host likes |
| `start()` | none | none | once, after at least one `set_user` and one `set_table` |

- A sample is a pattern of 24 bits and goes out as it is. (In audio it is a number in two's complement, but this makes no difference here.)
- `set_user` and `set_table` come in any order, one after another, with or without pauses. Each replaces everything that the same command has given before: a new table may have more or fewer rows than the old one. What was given last before `start` is what is sent.
- After `start` there are no more commands: the contents stay the same for the rest of the stream.
- Each command is done within 5 ms.

**The stream after `start`:**

- Its first edge comes after the command `start` has been given, and at most 200 us after the command is done (it may come before the command is done).
- It begins with a whole frame. As `OPT` is low and the sync has only 0 bits, the first edge that can be seen, from low to high, is the 1 in bit 10 of the first frame.
- The first frame carries row 0 of the table, the next one row 1, and so on; after the last row comes row 0 again. All eight samples of a frame are from the same row. A table of one row gives the same samples in every frame.
- Every frame carries the same user bits.
- It goes on without a break, without an additional or a missing bit, also where the table begins anew, and never ends.

## 6. Errors and messages for others

The line goes one way, so the sender learns nothing of a receiver and has nothing to react to. There are no addresses. The host gives only commands and values as above; what the chip does with others is left open.
