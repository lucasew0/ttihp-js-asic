# The host side of an EPP parallel port (IEEE 1284)

EPP, the Enhanced Parallel Port of IEEE 1284, is the fast two-way mode of a PC's printer port. A **host** (the PC) moves single bytes to and from a **peripheral** (scanner, drive, instrument) over eight shared
lines. There are two kinds of bytes, *address* and *data*, and each goes either way, so there are four cycles: address write, address read, data write, data read. Every edge waits for the other side's edge.

**The chip is the host.** It makes all cycles; the peripheral at the other end only answers. A peripheral usually keeps the last address written as the number of a register, and data cycles then go to or come from that register. What it does
with addresses and data is its own affair: the chip passes bytes, and every byte read has to come from the wires.

## Wires

| Wire | Kind | Driven by | At rest | Meaning |
|---|---|---|---|---|
| `AD0` to `AD7` | io | both, one after the other | nobody drives (pulled high) | the byte; `AD0` is bit 0, the lowest |
| `nWRITE` | out | chip | high | low: write cycle (chip to peripheral), high: read cycle |
| `nDATASTB` | out | chip | high | data strobe, active low |
| `nADDRSTB` | out | chip | high | address strobe, active low |
| `nRESET` | out | chip | high | low would reset the peripheral. The chip drives it high all the time |
| `nWAIT` | in | peripheral | low | low: a cycle may begin; high: the cycle may end |
| `nINTR` | in | peripheral | high | the peripheral's interrupt. It may move at any time and has no meaning here: ignore it |

"At rest" holds from the start until the first command, and again whenever a command has given its result: then the four outputs are driven high, the chip drives none of `AD0` to `AD7`, and nothing moves until the next command. All signals have
clean edges. There is no clock, and no start, parity or check bit: the eight lines carry the plain byte.

## A write cycle

1. The chip waits until `nWAIT` is low.
2. It drives `nWRITE` low and the byte on `AD0` to `AD7` (all eight lines driven, ones too), then the strobe low: `nADDRSTB` for an address, `nDATASTB` for data. At the falling edge of the strobe, `nWRITE` and the byte must be there; the same moment is
   early enough (setup at least 0 ns).
3. The peripheral takes the byte and raises `nWAIT`.
4. Only after that, the chip raises the strobe.
5. The peripheral lowers `nWAIT`. The cycle is over.

`nWRITE` and the chip's byte stay unchanged **from the fall of the strobe until `nWAIT` is low again** (step 5), not only until the strobe rises. Once `nWAIT` is low, and until
the next strobe of the same command falls, they may change or stay, as the chip likes.

## A read cycle

1. The chip waits until `nWAIT` is low.
2. It has let go of all of `AD0` to `AD7` and drives `nWRITE` high, both no later than the moment the strobe falls. Then it drives the strobe low.
3. The peripheral drives the lines. They may carry anything at first. The byte is valid at least 50 ns before the peripheral raises `nWAIT`, and stays valid until the chip raises the strobe.
4. After `nWAIT` is high, the chip takes the byte and then raises the strobe. The byte may be gone at the very moment the strobe rises (hold 0 ns).
5. The peripheral lets go of the lines and after that lowers `nWAIT`. The cycle is over.

`nWRITE` stays high and the chip drives none of the lines from the fall of the strobe until `nWAIT` is low again.

In both kinds of cycle the other strobe stays high. The two strobes are never low together.

## Timing

| | From | To | Min | Max |
|---|---|---|---|---|
| chip | `nWRITE`, byte (write) or lines free (read) | strobe falls | 0 | |
| peripheral | strobe falls | `nWAIT` rises | 20 ns | 9.5 µs |
| peripheral | read data valid | `nWAIT` rises | 50 ns | |
| chip | `nWAIT` rises | strobe rises | 0 | 10 µs |
| peripheral | strobe rises | `nWAIT` falls | 20 ns | 9.5 µs |
| chip | `nWAIT` falls | strobe of the next cycle **of the same command** falls | 0 | 10 µs |
| chip | strobe falls, `nWAIT` stays low | strobe rises (timeout) | 10 µs | 12 µs |

The peripheral's times differ from cycle to cycle over the whole range. They are shorter than any timeout, so a peripheral that keeps to them must never be reported as one. Times of the chip are taken at the wires. A usual PC makes a cycle in about 1 µs; the chip may be slower, as far as the table allows.

## Timeouts

The chip never waits for `nWAIT` without end. There are three cases:

- **No answer.** The strobe is low, and `nWAIT` does not go high. The chip raises the strobe 10 to 12 µs after it fell. Until the strobe rises, `nWRITE` and, in a write cycle, the
  byte stay unchanged; in a read cycle the lines stay free.
- **No end.** The strobe has risen, and `nWAIT` does not go low. The chip waits at least 10 µs from the rise of the strobe and then gives up (12 µs are enough). Until it gives up, `nWRITE` and the lines stay as the cycle demands. This is a timeout also
  in the last or only cycle of a command, and also if the byte itself has passed.
- **No beginning.** `nWAIT` is high when a command begins. The chip waits for it for at least 10 µs and then gives up (12 µs are enough), without having lowered a strobe. All that time the wires stay at rest: `nWRITE` high and the lines free, also if
  a write cycle was to come.

After a timeout the command ends: no further cycle follows, the wires go to rest, and the result is `"timeout"`, whatever bytes have passed before. The next command is carried out as usual and knows nothing of it.

When a command begins, `nWAIT` is either low, or high for the whole command (a peripheral that is stuck). After a timeout `nWAIT` keeps its level at least until the command's result.

## Host commands

| Command | What the chip does | Result |
|---|---|---|
| `write_address(address)` | one address write cycle; `address` is 0 to 255 | `"ok"` |
| `read_address()` | one address read cycle | the byte, a number 0 to 255 |
| `write_data(values)` | one data write cycle for each number (0 to 255) in the list `values`, in the order of the list; 1 to 16 numbers | `"ok"` |
| `read_data(count)` | `count` data read cycles; 1 to 16 | a list of `count` numbers, the first byte read first |

Each gives the string `"timeout"` instead if a timeout occurred. A command makes exactly the cycles in the table and no others. The result comes when the last cycle is over (`nWAIT` low again, or given up), and at most 5 ms after the command was given.
Commands come one after another, each after the result of the one before, at any time, also at once. They may come in any order. To write a block of 16 bytes to a register and read it back, for instance, the host gives `write_address(a)`, `write_data([...16 numbers])`,
`write_address(a)`, `read_data(16)`.

## Worked example

`write_address(0x2C)`, then `read_data(1)` with a peripheral that gives 0x3E. 0x2C is 0010 1100, 0x3E is 0011 1110. Times in ns from the fall of each strobe; this chip answers after 100 ns, and the peripheral's times are examples.

| ns | `AD7`...`AD0` | `nWRITE` | `nADDRSTB` | `nDATASTB` | `nWAIT` | |
|---|---|---|---|---|---|---|
| before | released (11111111) | 1 | 1 | 1 | 0 | at rest |
| 0 | 00101100 | 0 | 0 | 1 | 0 | chip: byte, `nWRITE` and strobe |
| 600 | 00101100 | 0 | 0 | 1 | 1 | peripheral has taken the byte |
| 700 | 00101100 | 0 | 1 | 1 | 1 | chip ends the strobe and holds the byte |
| 1300 | 00101100 | 0 | 1 | 1 | 0 | peripheral is ready; from now on the chip may change `nWRITE` and the lines |
| after | released (11111111) | 1 | 1 | 1 | 0 | at rest; the result is `"ok"` |
| 0 | released (11111111) | 1 | 1 | 0 | 0 | chip: data strobe, `nWRITE` is high |
| 1 | 00100011 | 1 | 1 | 0 | 0 | peripheral begins to drive, not valid yet |
| 734 | 00111110 | 1 | 1 | 0 | 0 | the byte is valid |
| 900 | 00111110 | 1 | 1 | 0 | 1 | peripheral says so |
| 1000 | 00111110 | 1 | 1 | 1 | 1 | chip has taken 0x3E and ends the strobe |
| 1319 | released (11111111) | 1 | 1 | 1 | 1 | peripheral lets go |
| 1600 | released (11111111) | 1 | 1 | 1 | 0 | ready; the result is `[62]` |
