# OpenTherm master

OpenTherm/Plus links a room thermostat (the master) with a boiler (the slave), point to point. The master sends a request of one frame, the boiler answers with one frame. The chip is the **master**: it reads the
boiler's status and water temperature and writes the temperature that the boiler should aim at. The other end is a boiler. Everything here follows the OpenTherm Protocol Specification V2.2; where that leaves something open, this page decides.

## Wires

| Wire | Kind | | At rest |
|---|---|---|---|
| `MOUT` | `out` | driven by the chip: the master's signal to the boiler | low |
| `SOUT` | `in` | driven by the boiler: its signal to the master | low |

Both are the logic side of a transceiver: high is the line's active state, low its idle state. The chip has to **drive MOUT low** whenever it isn't sending, from the start on (a wire that nobody drives is high). SOUT is at rest while
the chip sends, and until the answer begins.

## Bits

The code is Manchester (Bi-phase-L), nominally 1000 bit/s. Each bit has two halves and always an edge in its middle:

- **1**: first half high, second half low (falls in the middle)
- **0**: first half low, second half high (rises in the middle)

Between two equal bits there is one more edge, at their border; between two different bits there is none. So neighbouring edges are half a bit or a whole bit apart.

| | min | nominal | max |
|---|---|---|---|
| half a bit: middle of a bit to its border, or border to middle | 450 us | 500 us | 575 us |
| middle of a bit to the middle of the next | 900 us | 1000 us | 1150 us |

The chip has to keep these limits in every bit that it sends, and the boiler keeps them in its answers. The boiler's halves may be anywhere in this range and may change from one half to the next; high and low halves may differ.
The limits hold from one edge to the next, so that a whole frame may take from 30.6 to 39.1 ms.

## Frames

34 bits in both directions, without gaps: a start bit (1), 32 bits, a stop bit (1). The line is low before the start bit, so a frame begins with a rise; it falls in the middle of the stop bit and then stays low. The 32 bits, in the order
in which they are sent, each field with its highest bit first:

| Bits | Field | |
|---|---|---|
| 1 | parity | such that the number of ones in the 32 bits, this one included, is even (polynomial x + 1, start value 0; start and stop bit don't count) |
| 3 | type | see below |
| 4 | spare | the chip sends 0000. In an answer they may have any value: the chip ignores them, but they count for the parity |
| 8 | data ID | |
| 16 | data value | |

| Type | From the master | Type | From the boiler |
|---|---|---|---|
| 000 | READ-DATA | 100 | READ-ACK |
| 001 | WRITE-DATA | 101 | WRITE-ACK |
| 010 | INVALID-DATA (not used here) | 110 | DATA-INVALID: knows the ID, but has no valid data |
| 011 | reserved | 111 | UNKNOWN-DATAID: doesn't know the ID |

**Example.** Set the water temperature to 58.25 degrees: WRITE-DATA, ID 1, value 58.25 x 256 = 0x3A40. Without parity the 32 bits are 0x10013A40, with 7 ones, so the parity bit is 1 and the 32 bits are **0x90013A40**:

    bits   1 | 1 001 0000 00000001 0011101001000000 | 1
    MOUT   -_-__-_--__-_-_-_-_-_-_-_-_-_-_--__-_--_-_-__--__-_--__-_-_-_-_-_--_      (- high, _ low, one character for half a bit)

The boiler's answer, if it takes the value: WRITE-ACK, ID 1, 0x3A40, which is 0x50013A40. Two more: READ-DATA for ID 25 is 0x80190000; the answer READ-ACK with 53.5 degrees (0x3580) is 0xC0193580.

## Requests

| Data ID | Request | Value in the request | Good answer | Value in the answer |
|---|---|---|---|---|
| 0, status | READ-DATA | high byte: the master's flags; low byte: 0 | READ-ACK | high byte: the master's flags again; low byte: the boiler's flags |
| 1, control setpoint | WRITE-DATA | the temperature | WRITE-ACK | the temperature that the boiler has taken; it may be another one than it was asked for |
| 25, boiler water temperature | READ-DATA | 0x0000 | READ-ACK | the temperature |

Temperatures are 16 bits in two's complement, in 1/256 of a degree Celsius ("f8.8"): 0x1580 is 21.5, 0xFB40 is -4.75.

Instead of the good answer the boiler may send DATA-INVALID or UNKNOWN-DATAID with the same ID and any value (it does so for the IDs 1 and 25, never for ID 0). The standard is stricter with
boilers: they have to answer WRITE-ACK for ID 1, and READ-ACK or DATA-INVALID for ID 25. This boiler doesn't always keep to that, and the chip has to report whichever of the two types comes.

## Times between frames

The **end of a frame** is, in both directions, 500 us after the last fall of the wire (for a whole frame, the fall in the middle of the stop bit).

- The boiler begins its answer 20 to 100 ms after the end of the request, or doesn't answer. It never begins later. (The standard allows 800 ms; here it is 100 ms.)
- After an answer, good or broken, the chip begins the next request **at least 100 ms after the end of the answer**. It counts from the last fall of SOUT, also if it found a fault long before.
- It begins that request at most 150 ms after the start (the first rise) of the last answer, or at most 10 ms after the host has given the command, whichever is later.
- The first request of all, and a request after a missing answer, has no such pause to keep: it begins at most 10 ms after the host has given the command.
- The chip sends one request for each command and nothing else: it doesn't repeat a request by itself, and MOUT stays low in between. (The standard wants a request at least every second. That is up to the host.)

## Faults

An answer is **broken** if any of this is so:

- line code: a bit has no edge in its middle (both its halves are high, or both are low), or the answer stops before its 34 bits are over and SOUT stays low
- the stop bit is not 1
- the number of ones in the 32 bits is odd
- the type does not fit the request: after READ-DATA anything but READ-ACK, DATA-INVALID and UNKNOWN-DATAID; after WRITE-DATA anything but WRITE-ACK, DATA-INVALID and UNKNOWN-DATAID
- the data ID is not that of the request, whatever the type

Everything that arrives in a broken answer is thrown away. The start bit is always right, and no answer has more than 34 bits. Apart from such a fault, a broken answer keeps the limits of the bits. An edge that is only a little outside the limits doesn't occur, and the chip need not find it. The next
request and its answer work as ever.

## Host commands

The host gives a command only when the one before has its result, but perhaps at once then, and the chip has to keep the pause. The first may come as soon as the chip is loaded.

| Command | Argument | Sends |
|---|---|---|
| `status(flags)` | 0 to 31, the master's flags: bit 0 heating on, 1 hot water on, 2 cooling on, 3 outside temperature compensation on, 4 second circuit on | READ-DATA, ID 0, value `flags` x 256 |
| `control_setpoint(value)` | 0 to 25600 (0 to 100 degrees), the 16 bits of the temperature as a number | WRITE-DATA, ID 1, `value` |
| `boiler_temperature()` | | READ-DATA, ID 25, value 0 |

Each has as its result a pair (a tuple or a list) of a text and a value:

| Result | When |
|---|---|
| `("ACK", value)` | the good answer has come. `value`: its whole 16-bit data value as a number from 0 to 65535, for all three commands (so a temperature below 0 is a number above 32767, and a status has both bytes) |
| `("DATA-INVALID", None)` | the boiler has answered DATA-INVALID |
| `("UNKNOWN-DATAID", None)` | the boiler has answered UNKNOWN-DATAID |
| `("BAD-ANSWER", None)` | the answer was broken |
| `("NO-ANSWER", None)` | no answer has begun within 100 ms after the end of the request |

The result has to be there

- at most **50 ms after the start** (the first rise) of an answer, broken or not. So a command doesn't wait for the pause that follows the answer
- without an answer: not before 100 ms and at most **130 ms after the end of the request**
