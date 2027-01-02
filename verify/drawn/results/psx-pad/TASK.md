# A digital pad on the controller port of the PlayStation

The PlayStation reads its pads over a small serial bus. It selects a port, gives the clock and sends bytes; the pad answers at the same time, bit against bit, and asks for each further byte with a short pulse on an
acknowledge line. Memory cards and the pad of the other port hang on the same clock and data wires. **The chip is a digital pad** (16 buttons, no sticks, no motors). The PlayStation is the other end. The host tells the chip
which buttons are pressed.

All times below hold at the wires. µs are microseconds.

## Wires

| Wire | Kind | At rest | Meaning |
|---|---|---|---|
| `ATT` | `in` | 1 | select: 0 during an exchange with this port |
| `CLK` | `in` | 1 | clock, from the PlayStation |
| `CMD` | `in` | any | data from the PlayStation |
| `DAT` | `od` | 1 (let go) | data to the PlayStation, open drain |
| `ACK` | `od` | 1 (let go) | acknowledge, low for a moment, open drain |

On `DAT` and `ACK` the chip only ever pulls low or lets go; a 1 is a wire that is let go. Other devices pull the same two wires low when they are spoken to. `CLK` and `CMD` also carry the traffic of the other port.

## Bits and bytes

Bytes have 8 bits, **least significant bit first**, with no start, stop or check bits. Each byte is 8 clock pulses; `CLK` goes low first and is high between bytes. Both ends put out a bit at the **falling** edge and take the
other's bit at the **rising** edge that follows. While a byte of the PlayStation comes in on `CMD`, a byte of the pad goes out on `DAT`.

What the PlayStation keeps to:

| | |
|---|---|
| each low and each high phase of `CLK` within a byte | 1.8 to 2.2 µs (about 250 kHz) |
| `CMD` has its new bit | at most 0.5 µs after the falling edge; until then it may show the old level |
| `CMD` keeps the bit | until the next falling edge; the last bit of a byte until 1 µs after the rising edge. Between bytes its level means nothing |

What the chip has to keep to, whenever it sends a byte:

| | |
|---|---|
| `DAT` has its new bit | at most 1 µs after the falling edge |
| `DAT` keeps the bit without a change | until the next falling edge; the last bit of a byte until 1 µs after the rising edge |

After that, and until the next falling edge, `DAT` may keep the last bit or be let go, as the chip likes, except where this page says that it has to be let go.

## An exchange

`ATT` falls, five bytes follow, `ATT` rises. Bytes are counted from the fall of `ATT`.

| Byte | PlayStation sends | Pad sends | `/ACK` pulse afterwards |
|---|---|---|---|
| 1 | `01h`: the address of a pad | nothing: `DAT` let go | yes |
| 2 | `42h`: "read" | `41h`: digital pad | yes |
| 3 | usually `00h` | `5Ah` | yes |
| 4 | usually `00h` | buttons, low byte (bits 0 to 7) | yes |
| 5 | usually `00h` | buttons, high byte (bits 8 to 15) | **no** |

Bytes 3, 4 and 5 from the PlayStation may have any value; the pad takes no notice of them.

**The `/ACK` pulse** tells the PlayStation that the pad is there and ready for the next byte. All times count from the last (eighth) rising edge of `CLK` in the byte:

- `ACK` falls 3 to 100 µs after that edge. Earlier the PlayStation doesn't look; later it takes the port for empty.
- `ACK` stays low for 2 to 20 µs, and is then let go.
- There is exactly one pulse after each of the bytes 1 to 4, none after byte 5, and none at any other time.

What the PlayStation keeps to:

| | |
|---|---|
| fall of `ATT` to the first falling edge of `CLK` | 10 µs or more |
| rise of `ACK` to the first falling edge of the next byte | 2 µs or more |
| last rising edge of byte 5 to the rise of `ATT` | 5 µs or more |
| `ATT` high between two exchanges | 20 µs or more |

### The buttons

A 16-bit number, **0 = pressed, 1 = not pressed**:

| Bit | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | Select | (L3) | (R3) | Start | Up | Right | Down | Left | L2 | R2 | L1 | R1 | Triangle | Circle | Cross | Square |

A digital pad has no L3 and R3, but that is the host's affair: the chip sends all 16 bits just as the host gave them.

### Worked example

Start (bit 3) and Cross (bit 14) are pressed: FFFFh − 0008h − 4000h = **BFF7h**. Low byte `F7h`, high byte `BFh`. The bits in the order in which they are on the wires, first bit on the left (`z`: let go, which reads as 1):

| Byte | `CMD` | | `DAT` | | |
|---|---|---|---|---|---|
| 1 | `01h` | `1 0 0 0 0 0 0 0` | - | `z z z z z z z z` | `/ACK` |
| 2 | `42h` | `0 1 0 0 0 0 1 0` | `41h` | `1 0 0 0 0 0 1 0` | `/ACK` |
| 3 | `00h` | `0 0 0 0 0 0 0 0` | `5Ah` | `0 1 0 1 1 0 1 0` | `/ACK` |
| 4 | `00h` | `0 0 0 0 0 0 0 0` | `F7h` | `1 1 1 0 1 1 1 1` | `/ACK` |
| 5 | `00h` | `0 0 0 0 0 0 0 0` | `BFh` | `1 1 1 1 1 1 0 1` | none |

The protocol has no check bits.

## When the pad has to keep still

- **Before it knows that it is meant.** From the fall of `ATT` until the first falling edge of byte 2, `DAT` stays let go.
- **Another address.** If the first byte is anything but `01h` (`81h` calls the memory card, for instance), the chip pulls neither `DAT` nor `ACK` until `ATT` has gone high and low again. Any number of bytes may follow
  in the same exchange (reading a memory card takes 140 in all). They may have any values, also `01h` and `42h`, and somebody else may answer them on `DAT` and `ACK`.
- **An unknown second byte.** If the first byte is `01h` and the second isn't `42h`, the pad has sent `41h` during that second byte as always, for it couldn't know yet. But there is no `/ACK` pulse after it, and 10 µs after its
  last rising edge at the latest `DAT` is let go. Both stay let go until `ATT` has gone high and low again, whatever bytes may follow.
- **`ATT` is high.** The chip takes no notice of `CLK` and `CMD`. There may be whole exchanges with the other port at such times, with a `01h` and a `42h` and with the other pad's answers, also ones that stop in the middle of
  a byte.

In the last three cases nobody need acknowledge a byte: bytes, or the rise of `ATT`, then come 5 µs or more after the last rising edge, or 2 µs or more after the rise of somebody else's `ACK`.

**`ATT` rises.** This ends the exchange wherever it is. The PlayStation may raise `ATT` early: before the first byte, between two bytes, before, during or after an `/ACK` pulse, and in the middle of a byte. `CLK` is high then,
and has been for at least 1 µs. At most 10 µs after the rise the chip has let go of `DAT` and `ACK`, and it doesn't pull them again before the next exchange calls for it. The next fall of `ATT` begins a new exchange with
byte 1, bit 0. It may come 20 µs after the rise, and is to be answered in full. No edge of `CLK` comes in the first 20 µs after a rise of `ATT`, nor in the last 10 µs before a fall.

## The host

There is one command.

| Command | Argument | Result |
|---|---|---|
| `set_buttons(value)` | a number from 0 to FFFFh, the buttons as in the table above | none |

- It may be given at any time, also during an exchange.
- An exchange that begins (`ATT` falls) after the command is done sends the new value. An exchange during which the command is being carried out sends either the old value or the new one, but **both bytes from the same value**.
- The value holds until the next command. Every exchange sends it again, however many there are and however closely they follow each other. If several commands come between two exchanges, the last one counts.
- Before the first command, no button is pressed: the chip sends `FFFFh`. It answers the PlayStation from the start, also without any command.
