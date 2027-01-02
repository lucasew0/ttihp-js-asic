# Controller for a Sensirion SHT1x humidity sensor

The SHT1x (SHT10, SHT11, SHT15) measures humidity and temperature. It talks over two wires with a protocol of its own. It looks like I2C but is not: the start sequence is different and there is no device address on a bus.
Your chip is the **controller**: on a command of the host it has the sensor measure relative humidity once, reads the result, checks it, and gives it to the host. The sensor is at the other end of the wires.

## Wires

| Wire | Kind | Who drives it | At rest |
|---|---|---|---|
| `SCK` | `out` | the chip only | **low** |
| `DATA` | `od`, open drain with pull-up | chip and sensor: each pulls it low or lets go, never drives it high | high (both let go) |

Both wires are at rest from the moment the chip is loaded, and whenever no exchange is under way. At rest nothing moves. The sensor has been powered for long enough: a command may come at any time.

## The exchange

"1" on DATA always means that nobody pulls it low. All bytes go most significant bit first. A byte takes nine clocks on SCK: eight bits, then the acknowledge.

1. **Transmission start.** From rest: SCK rises; DATA falls while SCK is high; SCK falls; SCK rises, DATA still low; DATA rises while SCK is high; SCK falls. Now SCK is low and DATA high.

       DATA  ------\_____________/------
       SCK   __/-------\_____/-------\__

2. **Command byte** `00000101` (address `000`, command `00101`: measure relative humidity). The chip puts out the bits, and the sensor reads each while SCK is high.
3. **Acknowledge of the sensor.** In the ninth clock the chip leaves DATA alone. If the sensor has understood, it pulls DATA low after the falling edge of the eighth clock and lets go after the falling edge of the ninth. So DATA low while the
   ninth clock is high means acknowledged, DATA high means no acknowledge: see "No acknowledge" below.
4. **Measurement.** SCK stays low and the chip leaves DATA alone. DATA goes high when the sensor ends its acknowledge, and stays high while it measures. When the result is ready, the sensor pulls DATA low: **56 to 80 ms** after the falling edge of the
   ninth clock. It always comes; you need no time limit for it. The chip must not move SCK before that, and has to begin with step 5 at most 2 ms after it.
5. **Three bytes from the sensor**: first byte, second byte, checksum byte. The sensor puts out the bits and the chip reads them. The low level that said "ready" is at the same time the first bit of the first byte (always 0); it stays until the falling
   edge of the first clock. In the ninth clock of the **first and the second** byte the chip acknowledges: it pulls DATA low. In the ninth clock of the **checksum byte** it leaves DATA high; this ends the transmission.
6. After these 27 clocks the wires are at rest. There are no further clocks.

The first two bytes are a 16-bit number, most significant byte first. The upper four bits are always 0, the lower twelve are the **value**, 0 to 4095.

Apart from its acknowledges, the chip never pulls DATA low during step 3, 4 or 5. Apart from what is described here, there are no clocks: in particular none before the transmission start.

## Checksum

CRC-8 with the polynomial x^8 + x^5 + x^4 + 1 (`0x31`), start value `0x00`, over three bytes in this order: the **command byte** `0x05`, the first byte, the second byte, each most significant bit first. For each bit: compare it with the top bit
of the register; shift the register left by one, putting in 0; if the two bits were different, XOR the register with `0x31`. Nothing is inverted at the end, but the sensor sends the register **with its bits in reverse order**: bit 0 of the register is the first bit on the wire
(as the most significant bit of the checksum byte), bit 7 the last.

Worked example: value 2353 = `0x931`.

| after byte | register |
|---|---|
| `0x05` | `0xF5` |
| `0x09` | `0xFF` |
| `0x31` | `0x58` = `01011000` |

Reversed: `00011010` = `0x1A`. After the command byte `00000101` and its acknowledge, the sensor sends `00001001`, `00110001`, `00011010`. A second one to test with: value `0xA5C`, bytes `0x0A` `0x5C`, register `0x82`, checksum byte `0x41`.

If the checksum byte is not the right one for the two bytes that arrived, the value is not to be used and the result is `"crc wrong"`. On the wires nothing is different: all 27 clocks, the same acknowledges, no repetition and no reset.

## No acknowledge: connection reset

If DATA is high in the ninth clock of the command, there is no measurement. The chip then sends the connection reset and reports the failure:

- at least **9** and at most **64** clocks on SCK while DATA stays high. The ninth clock of the command does not count, and neither do the two high times of the transmission start that follows;
- then one transmission start as in step 1. After it the wires are at rest.

No command byte follows, and the chip does not try again by itself. The next exchange, whenever the host wants it, begins with its own transmission start as always.

## Timing

What the chip has to keep:

| | |
|---|---|
| SCK high, everywhere | at least 700 ns |
| SCK low, everywhere | at least 700 ns |
| SCK high in the clocks of bytes and of the connection reset | at most 1800 ns |
| SCK period (rising edge to rising edge) within the nine clocks of a byte, and from clock to clock of the connection reset | 2000 ns nominal (500 kHz), **1800 to 2500 ns** |
| DATA: a change by the chip, before the next rising edge of SCK | at least 100 ns |
| DATA: a change by the chip, after the last falling edge of SCK | at least 10 ns, so not at the same moment |
| In the transmission start: from an edge of SCK to the edge of DATA that follows, and from an edge of DATA to the edge of SCK that follows, while SCK is high | at least 250 ns each |
| Within an exchange, except the measurement: from each edge of SCK to the next, so between transmission start and first bit, from byte to byte, before and after the clocks of a connection reset; inside a transmission start from each edge of SCK or DATA to the next | at most 2 ms |

Outside the transmission start, the chip changes DATA (pulls low or lets go) only while SCK is low. This is also true of its acknowledge: it pulls DATA low between the falling edge of the eighth clock and the rising edge of the ninth, and lets go between the falling edge
of the ninth and the next rising edge.

What the sensor keeps:

| | |
|---|---|
| DATA, every change by the sensor: bits, acknowledge, the end of its acknowledge, letting go after the eighth bit | 0 to 500 ns after the falling edge of SCK. From then on DATA is valid until the next falling edge |
| Ready | 56 to 80 ms after the falling edge of the command's ninth clock |

So after the command's ninth clock, DATA may stay low for up to 500 ns because of the acknowledge. That is not yet "ready".

Edges on the wires are steep; the slow rise of a real pull-up is contained in the 500 ns.

## Host command

| Command | Arguments | Result |
|---|---|---|
| `measure` | none | the value, a whole number from 0 to 4095, if it arrived with the right checksum; the text `"crc wrong"` if the checksum was wrong; the text `"no acknowledge"` if the sensor did not acknowledge the command |

- Each `measure` makes exactly one exchange on the wires, begun after the command was given, and its result belongs to that exchange.
- The host may give it at any time, also at once after the result of the one before, or before that one is finished; then it is carried out after it. It may be given any number of times, after every kind of result.
- The first edge of SCK comes at most 5 ms after the command (or after the result of the command before, if that was later). The result comes at most 5 ms after the last edge of SCK, and not before the exchange is over.
