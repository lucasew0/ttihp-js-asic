# SENT receiver (SAE J2716, fast channel)

SENT (Single Edge Nibble Transmission) is the one-wire, one-way output of pressure, throttle and temperature sensors in cars. The sensor sends message after message; the distance from one falling edge to the next is the value of a 4-bit nibble. The chip is the **receiver**: it only listens, sorts out damaged messages and hands the contents of the good ones to its host.

## The wire

| Name | Kind | Driven by | At rest |
|---|---|---|---|
| `SENT` | `in` | the sender (partner) | high |

The chip never drives the wire. Levels are logic levels with sharp edges.

## Pulses

A **pulse** is the time from one falling edge to the next falling edge. It starts with a low part and ends with a high part. Only the distance of the falling edges carries information.

- The unit is the sender's **tick**: nominally 3 us, but the sender's clock is up to 20 % off, so 2.4 us to 3.6 us. The receiver doesn't know the tick beforehand; it gets it from the calibration pulse of each message.
- The low part is nominally 5 ticks. It may be anything from 4 to 6 ticks, different from pulse to pulse, and means nothing.
- **Calibration pulse**: 56 ticks, so 134.4 us to 201.6 us.
- **Nibble pulse**: 12 + n ticks for the nibble n = 0 to 15, so 12 to 27 ticks.
- The tick is constant within a message. Besides, each pulse may be up to 0.1 us longer or shorter than its number of ticks.

Before the first falling edge the wire has been high for some unknown time. That time is not a pulse, since no falling edge began it.

## The message

Nine pulses, without a gap between them; the falling edge that ends one pulse begins the next.

| Pulse | Content |
|---|---|
| 1 | calibration, 56 ticks |
| 2 | status nibble |
| 3, 4, 5 | value 1 (12 bits): bits 11..8, then bits 7..4, then bits 3..0 |
| 6, 7, 8 | value 2 (12 bits), **the other way round**: bits 3..0, then bits 7..4, then bits 11..8 |
| 9 | CRC nibble |

Within a nibble, bit 3 is worth 8 and bit 0 is worth 1. There is no pause pulse: the falling edge that ends the CRC nibble is at the same time the beginning of the next calibration pulse. A message takes 152 to 272 ticks (0.36 ms to 0.98 ms).

**A message is complete with the falling edge that ends its CRC nibble.** The receiver must not wait for anything after that: a sender may stop there, and then the wire goes high after the low part and stays high. What follows does not alter a message that is complete.

### CRC

Four bits, polynomial x^4 + x^3 + x^2 + 1, start value 5 (binary 0101), over the **six data nibbles in the order in which they are sent**, each from bit 3 to bit 0, followed by **one extra nibble of zero** that isn't sent (the "recommended" form of the 2010 and later editions). The status nibble is not covered. Nothing is inverted or reversed.

Bit by bit: c = 5; for each of the 28 bits b: c = 2·c + b, and if that is 16 or more, c = c XOR 11101 (binary). The same by nibble: c = T[c] XOR nibble, for the six nibbles and the zero, with

    T = 0 13 7 10 14 3 9 4 1 12 6 11 15 2 8 5        (T[0] to T[15])

**Worked example.** Status 4, value 1 = 0x1A7, value 2 = 0x2C9. Data nibbles as sent: 1, A, 7, 9, C, 2. c goes from 5 to 2, D, 5, A, A, 4 and with the zero nibble to E. The CRC nibble is 0xE. Pulses in ticks: 56, 16, 13, 22, 19, 21, 24, 14, 26.
To check further: data nibbles 5, 3, E, 5, 3, E give 0xF; six zeros give 5.

## Which messages count

Classify each pulse by its length:

- **134.4 us to 201.6 us: a calibration pulse**, wherever it comes. It begins a new message. If it comes before the message under way has all its eight nibble pulses, that message was broken off and is dropped; the calibration pulse itself is good for the next message all the same.
- **Shorter than 122.5 us, or longer than 210 us: not a calibration pulse.** (Lengths between these borders, 122.5 to 134.4 us and 201.6 to 210 us, aren't sent: put your limits anywhere there.) If it comes as one of the eight pulses after a calibration pulse, it is a nibble, good or bad. If a calibration pulse is due, it is nothing: the receiver ignores it and everything after it, up to the next calibration pulse. Nibbles without a calibration pulse of their own are never a message, even if their CRC is right.

Such a long pulse can have any length, also many milliseconds (the sender has paused).

A message is **dropped**, that is, never reported to the host, if

1. its **CRC** nibble is wrong;
2. one of its eight **nibble pulses** (status, data or CRC) is outside 12 to 27 ticks. Measured with the tick from the message's own calibration pulse and rounded to whole ticks, the length is 11 or less, or 28 or more. Bad pulses are a whole number of ticks (± 0.1 us) like the good ones, 8 to 11, or 28 to 50 as long as that is shorter than 122.5 us, or they are pauses of more than 210 us. A bad pulse may stand in the place of a nibble, or it may be one too many, between nibbles that are right: the message is dropped in both cases. The receiver then looks for the next calibration pulse;
3. it was **broken off** by a calibration pulse, as above, or by a pause (which is a nibble pulse far too long, so rule 2 says the same);
4. its calibration pulse differs **from the calibration pulse before it** by more than 1/64 (1.5625 %) of that one, longer or shorter. Differences up to 1.40 % must be accepted, differences of 1.72 % or more must be refused; what lies between isn't sent, which leaves you room for errors of measurement (1/64 is in the middle).

For rule 4, "the calibration pulse before it" is the last pulse on the wire with a length of 134.4 to 201.6 us, **no matter whether its message was good, dropped or broken off**, and no matter what came between. So if the sender's clock jumps once and stays there, one message is lost; if a single calibration pulse is off and the next one is as before, two are lost. The first calibration pulse after the start of the chip has none before it, and passes. The sender's clock may drift by up to 1.40 % from each message to the next, and over many messages through the whole range from 2.4 to 3.6 us.

Every message that isn't dropped must be reported, exactly once, also if it has the same contents as the one before, and also the very next one after a dropped message. Any number of bad messages may come in a row.

The chip may start to listen in the middle of a message. It then reports nothing until it has seen a whole calibration pulse and the eight nibbles after it.

## Host command

| Command | Arguments | Result |
|---|---|---|
| `get_message` | none | the oldest good message that the host hasn't fetched yet, as `(status, value1, value2)`, three whole numbers (0 to 15, 0 to 4095, 0 to 4095); or `None` if there is none |

- It may be given at any time, also before the first message and while messages are arriving. It doesn't wait for a message. Fetching must not disturb the reception.
- Messages come out in the order in which they came in, each one once.
- A message must be ready at most **1 ms** after the falling edge that completes it: a `get_message` given later than that returns it (or an older one that is still waiting). Given earlier, it may return it or not.
- A command must be finished within 2 ms.
- Up to **16** good messages can be waiting at the same time; none may be lost or overwritten. The sender sees to it that there are never more than 16. The number of messages since the start has no limit.
