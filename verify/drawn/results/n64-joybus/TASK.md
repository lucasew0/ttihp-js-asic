# A Nintendo 64 controller on its one-wire bus (Joybus)

The Nintendo 64 console and its controllers talk over one wire. The console sends a command of one byte, and the controller answers with a few bytes. The console always begins; a controller never speaks unasked. **The chip is the controller**, one without a pak in its slot. It answers the two commands that ask what it is, and the one that asks for its buttons and stick. The console is the other end.

## The wire

| Name | Kind | At rest |
|---|---|---|
| `DATA` | `od`: open drain with a pull-up. Each end pulls it low or lets go; nobody ever drives it high | high |

The chip pulls the line low only within its answers. At all other times it lets go.

## Bits

Every bit begins with a falling edge, and the length of the low part tells its value. A bit lasts from its falling edge to the falling edge of the next bit (or of the stop bit). Within a byte the **most significant bit comes first**, and bytes follow each other without a pause. A message and an answer each end with a **stop bit**: one more low pulse, after which the line stays high. The stop bits of the two ends differ.

| | Nominal | Limits |
|---|---|---|
| 1: low | 1 us, then 3 us high | 0.75 to 1.25 us low |
| 0: low | 3 us, then 1 us high | 2.75 to 3.25 us low |
| a bit, falling edge to falling edge | 4 us | 3.75 to 4.25 us |
| **console's** stop bit: low | 1 us, then high | 0.75 to 1.25 us low |
| **controller's** stop bit: low | 2 us, then high | 1.75 to 2.25 us low |

The console keeps the limits in its rows, and the chip has to keep them in its answers. The console's speed is not known beforehand: it may lie anywhere within the limits, and may change from bit to bit. Limits are for the levels on the wire.

## A message and its answer

    console:  c7 c6 c5 c4 c3 c2 c1 c0 stop
    chip:                                   (1.5 to 10 us)  byte 0, byte 1, ... stop

The first falling edge of the answer comes **1.5 to 10 us after the rising edge of the console's stop bit** (2 us is usual). The answer has exactly the bytes of this table and one controller's stop bit after the last of them:

| Command | Answer |
|---|---|
| `00h` (info) | `05 00 02`: a controller, no pak |
| `FFh` (reset and info) | `05 00 02`, the same. Nothing else happens here: the buttons and the stick stay as the host gave them last. (A real controller also makes the stick's present position its new centre) |
| `01h` (state) | four bytes: buttons 1, buttons 2, stick X, stick Y |
| any other, for instance `55h` | none: the line stays high |

The four bytes of the state:

| Byte | bit 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
|---|---|---|---|---|---|---|---|---|
| 0: buttons 1 | A | B | Z | Start | pad up | pad down | pad left | pad right |
| 1: buttons 2 | 0 | 0 | L | R | C up | C down | C left | C right |
| 2: stick X | signed, two's complement, -128 to 127 | | | | | | | |
| 3: stick Y | signed, two's complement, -128 to 127 | | | | | | | |

A pressed button is a 1. Every combination of buttons can occur, and is sent as the host gave it. In particular L, R and Start together do nothing special here. (A real controller then sends Start as 0, sets bit 7 of byte 1 and centres the stick. This chip does not.)

These messages carry **no check bits**: there is no parity and no CRC.

## Errors, and messages that get no answer

- **Incomplete message.** A message is complete when its eight bits *and* the stop bit have come: nine low pulses. The console may break off after fewer. It may send 1 to 7 bits and then a stop bit, or 1 to 8 bits and no stop bit. In each case fewer than nine low pulses come, each within the limits above, and then the line stays high. The chip gives no answer, whatever the bits were. For instance, seven 0s and a stop bit look like the eight bits of `01h`, but are not a complete message. Nothing of an incomplete message may be left over in the next one.
- **Unknown command.** The chip gives no answer. (The commands `02h` and `03h`, for the pak, are not sent in this task.)
- **Ready again.** Within a message the line is never high for more than 3.5 us. Once it has been high for 100 us, whatever came before is over, and the chip must be ready for a new message. This holds after an answer, after an unknown command and after an incomplete message alike. The console keeps the line high for at least 100.2 us before each message, often hardly longer, and sometimes much longer. This also holds for its first message after the start.
- Messages with more than eight bits and a stop bit do not occur, and the console does not pull the line low during an answer.

## Host command

| Command | Arguments | Result |
|---|---|---|
| `set_state(buttons, x, y)` | `buttons`: a number of 16 bits, byte 0 of the table above in bits 15 to 8 and byte 1 in bits 7 to 0. So A is `8000h`, Start `1000h`, L `0020h`, C right `0001h`. Bits 7 and 6 are always 0. `x`, `y`: whole numbers from -128 to 127 | none |

From then on every `01h` is answered with these values, as often as it comes, until the next `set_state`. Before the first `set_state` no button is pressed and the stick is at 0, 0, so that `01h` is answered with `00 00 00 00`. The other commands are answered from the start too, without any host command.

The host gives the command only while the line is at rest, at least 100 us after its last edge. The console's next message begins at least 20 us after the command is done. The line must stay high while the command is carried out.

## Example

`set_state(0xA001, -10, 80)`: A, Z and C right are pressed, X is -10 (`F6h`) and Y is 80 (`50h`). The console sends `01h`, and the chip answers `A0 01 F6 50`:

    console  0000 0001 stop
    chip     1010 0000  0000 0001  1111 0110  0101 0000 stop

With nominal times, and with time 0 at the first falling edge of the console:

| Time (us) | |
|---|---|
| 0, 4, ... 24 | the line falls for the seven 0s of the command; it rises 3 us later each time |
| 28 to 29 | low: the 1 |
| 32 to 33 | low: the console's stop bit |
| 35 to 36 | low: the first bit of the answer, a 1 (A), 2 us after the rising edge of the stop bit |
| 39 to 42 | low: the second bit, a 0 (B) |
| 43 to 44 | low: the third bit, a 1 (Z) |
| ... | 32 bits in all, one every 4 us |
| 163 to 165 | low: the chip's stop bit. Then the line stays high |

The answer to `00h` or `FFh` is `0000 0101 0000 0000 0000 0010` and the stop bit.
