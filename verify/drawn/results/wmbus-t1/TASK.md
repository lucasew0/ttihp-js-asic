# Wireless M-Bus mode T1: a meter that sends telegrams

Water, heat, gas and electricity meters in Europe report their readings by short radio telegrams (EN 13757-4, mode T1). The chip is the controller in such a meter. It gives a radio transmitter the stream of **chips** (the
smallest units on the air; several chips make up the bits) of each telegram. The radio itself is not part of this task. T1 is one-way: nothing comes back, there are no answers, no acknowledgements and no repeats.

## The wire

| Name | Kind | At rest | |
|---|---|---|---|
| `CHIP` | `out`: the chip drives it, the other end only listens | 1 | the chip stream, no clock beside it |

A chip with the value 1 is a high level, 0 is low. There are no gaps and no marks between chips: two equal chips one after the other give no edge.
`CHIP` rests at 1 whenever no telegram is on its way, also before the first command.

## Timing

A telegram begins with its first edge and ends with its last one.

- Nominally a chip lasts 10 us (100 000 chips per second). Call `T` the average length of a chip in a telegram: the time from its first edge to its last edge, divided by the number of chips between them.
  `T` has to be **9.09 to 11.11 us** (110 000 to 90 000 chips per second).
- The rate has to be steady within a telegram: any two edges with `k` chips between them are `k * T` apart, **give or take 1 % and another 0.5 us**. So a single chip may be at most about 0.6 us too long or too short, and no pause is allowed
  anywhere between the first and the last chip.
- A telegram begins **at most 5 ms** after its command was given or, if an earlier telegram was still on its way then, at most 5 ms after the end of that one.
- Between two telegrams `CHIP` rests at 1 for **at least 300 us**, counted from the last edge of the one to the first edge of the next.

## A telegram

In this order, without gaps:

1. **Preamble**: 19 to 40 pairs of chips `01` (0 first).
2. **Sync**: the ten chips `0000111101`, left one first.
3. **The bytes** of the blocks below, each as 12 chips.
4. **Closing chips**: one to four pairs `01` (2 to 8 chips, 0 first). Then `CHIP` stays at 1, which is rest. So the last 1 of the closing chips and the rest run into each other, and the last edge of a telegram is the rising one at the
   beginning of its last chip.

Preamble, sync and closing chips are sent as they stand here, not coded.

### Code: 3 out of 6

Each byte goes as two words of 6 chips, first the word for its high four bits, then the word for its low four bits. The left chip of a word goes first.

| | | | | | | | |
|---|---|---|---|---|---|---|---|
| 0 `010110` | 1 `001101` | 2 `001110` | 3 `001011` | 4 `011100` | 5 `011001` | 6 `011010` | 7 `010011` |
| 8 `101100` | 9 `100101` | A `100110` | B `100011` | C `110100` | D `110001` | E `110010` | F `101001` |

### Blocks (frame format A)

The first block has 12 bytes:

| Byte | Contents |
|---|---|
| 1 | length L: the number of bytes that follow in the whole telegram **without any CRC bytes** and without L itself. That is 9 + the number of data bytes |
| 2 | C field, always 44h ("send, no reply") |
| 3, 4 | maker, low byte first: three letters A to Z, each as a number of 5 bits (A = 1, B = 2, ... Z = 26). Maker = first letter * 1024 + second letter * 32 + third letter; bit 15 is 0 |
| 5 to 8 | serial number: 8 decimal digits, two in each byte (BCD), the **last** two digits first. 12345678 goes as 78h 56h 34h 12h |
| 9 | version |
| 10 | type of the meter (7 is water, for example) |
| 11, 12 | CRC of bytes 1 to 10 |

Then come the data bytes in blocks of 16, in their order. The last block has what is left, 1 to 16 bytes. Each block is followed by the two bytes of its own CRC. If the data fill their last block completely, nothing more follows: there is no
empty block.

### CRC

16 bits, polynomial x^16 + x^13 + x^12 + x^11 + x^10 + x^8 + x^6 + x^5 + x^2 + 1 (3D65h), start value 0 for every block. The bytes go in as they come in the telegram, the highest bit of each first. At the end all 16 bits are inverted. The
CRC is sent **high byte first**. It covers the bytes of its block, not their chips. Check: the CRC of the nine ASCII characters `123456789` is C2B7h.

### Worked example

Maker `CEN`, serial number 12345678, version 1, type 7, data 78 0B 13 43 65 87 (hexadecimal, 6 bytes). C, E, N are 3, 5, 14, so the maker is 0CAEh.

    0F 44 AE 0C 78 56 34 12 01 07 44 47    78 0B 13 43 65 87 1E 6D
    |  |  |     |           |  |  CRC      data              CRC
    L  C  maker serial no.  |  type
                            version

The chips, after a preamble of at least 19 times `01` and the sync `0000111101`:

    0F 010110 101001    44 011100 011100    AE 100110 110010    0C 010110 110100
    78 010011 101100    56 011001 011010    34 001011 011100    12 001101 001110
    01 010110 001101    07 010110 010011    44 011100 011100    47 011100 010011
    78 010011 101100    0B 010110 100011    13 001101 001011    43 011100 001011
    65 011010 011001    87 101100 010011    1E 001101 110010    6D 011010 110001

and then, for instance, `0101`.

## The host command

`send(maker, number, version, type, data)` sends one telegram, once.

| Argument | |
|---|---|
| `maker` | a string of three capital letters, `"AAA"` to `"ZZZ"` |
| `number` | the serial number, a whole number from 0 to 99 999 999. Shorter numbers get leading zeros |
| `version`, `type` | whole numbers from 0 to 255 |
| `data` | `bytes`, 1 to 48 of them with any values |

Result: none (`None`). The command may be done as soon as the chip has taken the telegram, or only when it has been sent, but at most 5 ms after the end of its telegram.

It may be given at any time, also while the telegram of the command before is still on the wire. That telegram then goes on undisturbed, and the new one follows after it. At most one command waits like this: a third is given only when the
first telegram is over. Telegrams go out in the order of their commands, each with exactly the contents of its own command. Without a command `CHIP` doesn't move.

Arguments outside these ranges are never given, so there are no errors to report.
