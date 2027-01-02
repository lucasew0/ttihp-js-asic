# Modbus RTU: a server with 16 holding registers

Modbus is a fieldbus. One **controller** (client) asks, and the **server** with the address in the request answers. Several servers hang on the same pair of wires, and each hears everything: the requests to all of them and the answers of all of them. Nobody speaks unasked. In the RTU variant the bytes travel as characters of a serial line, a message (**frame**) ends with a CRC, and silence separates the frames.

The chip is **one server**. It holds 16 registers of 16 bits, numbered 0 to 15, which the controller reads with function 03 and writes with function 06. The other end of the wire plays the controller and the other servers.

## The wire

| Wire | Kind | At rest |
|---|---|---|
| `BUS` | `io`: both sides drive it, push-pull, one after the other; pull-up | high |

`BUS` is the logic side of an RS-485 pair.

- The chip drives `BUS` only for an answer: not before the moment when the answer may begin (see *Times*), and it has let go of the wire at most **0.5 ms** after the end of the last stop bit of the answer. At all other times it doesn't drive the wire at all, not even high.
- Within its answer it may drive the ones, or leave them to the pull-up; only the level counts.
- The other end drives the wire from the start of its frame to its end, also in pauses inside the frame, and lets go at most 0.1 ms after its last stop bit.

## Characters

19 200 bit/s: one bit lasts 52.083 us. Each byte is one character of 11 bits, 572.9 us:

| Bit | 0 | 1 to 8 | 9 | 10 |
|---|---|---|---|---|
| | start, low | data, **least significant bit first** | parity | stop, high |

The parity is **even**: data and parity bit together hold an even number of ones. Example: 11h is, in the order of time, `0 1000 1000 0 1`; 07h is `0 1110 0000 1 1`.

## Times

"End of a frame" means the end of the stop bit of its last character (11 bits after the start of that character), "silence" the time from the end of a stop bit to the next start bit.

What the other end keeps:

- Its bit lasts 52.083 us ± 2 %. It is constant within a frame, but each station on the bus has a clock of its own, so it may differ from frame to frame.
- Silence between two characters **inside a frame**: 0 to 0.86 ms (1.5 characters).
- Silence **between two frames**, whoever sent them: at least 2.05 ms (3.5 characters are 2.005 ms). Silences between 0.86 ms and 2.05 ms don't occur.
- The next frame may follow any frame after this 2.05 ms: an answer of the chip, a frame for somebody else, or a damaged one. Only after a broadcast, and after an undamaged request that the chip has to answer, the other end waits: after a broadcast for at least 10 ms.
- Its frames are 3 to 64 bytes long, CRC included; undamaged ones have at least 4 bytes.

What the chip has to keep:

- Its answer begins **at least 3.5 characters, 2.005 ms**, after the end of the request. (For tolerances of the clocks, 1.97 ms is still accepted; anything sooner is wrong.)
- Its answer begins **at most 10 ms** after the end of the request.
- Its bit rate is right within 1 %: every edge inside a character, k bits after the falling edge of its start bit, comes at k × 52.083 us, within 1 % of that time plus 0.5 us. The stop bit is a whole bit: the next start bit comes at least 11 bits after the one before, with the same tolerance.
- The silence between two characters of its answer is at most 1.5 characters, 0.859 ms (with the same 1 %).

## Frames

| Address | Function | Data | CRC, low byte | CRC, high byte |
|---|---|---|---|---|
| 1 byte | 1 byte | 0 or more bytes | 1 byte | 1 byte |

A frame is everything between two silences of 3.5 characters. Only the silence tells where it ends; the contents don't. A frame for the chip may follow directly after a long frame between others, and the data of such a frame may hold bytes that look like a request to the chip, even with a pause of up to 1.5 characters before and after them. They are no request.

Numbers of 16 bits in the data (register numbers, counts, register contents) go **high byte first**. Only the CRC goes low byte first.

**CRC-16**: polynomial 8005h, in the reflected form A001h; start value FFFFh; no inversion at the end. It is computed over all bytes from the address to the last data byte, without start, parity and stop bits. For each byte: XOR it into the low 8 bits of the CRC; then eight times: shift the CRC right by one, and if the bit that fell out was 1, XOR the CRC with A001h.

*Worked example.* The controller asks server 11h for 3 registers from register 2. The bytes are `11 03 00 02 00 03`. After each byte the CRC is 4C7Fh, E14Dh, 3521h, D974h, 27D9h, 9BA6h. So the frame is

    11 03 00 02 00 03 A6 9B

and if the registers 2, 3 and 4 hold 022Bh, 0000h and 0064h, the answer is

    11 03 06 02 2B 00 00 00 64 C8 BA

(For a check of a CRC routine: the nine ASCII characters `123456789` give 4B37h, sent as `37 4B`.)

## What the chip does with a frame

It **stays silent and changes nothing** if

- a character of the frame has a wrong parity bit, whatever the CRC says;
- the CRC is wrong. This includes frames that were cut short or have a byte too many;
- the address is neither its own nor 0. Answers of other servers are such frames too; some of them look just like a request.

After such a frame it is ready for the next one, as after any other.

**Its own address**: it carries out the request and answers. The answer begins with its own address and ends with the CRC.

**Function 03, read holding registers**

| | |
|---|---|
| Request | address, `03`, first register (2 bytes), count (2 bytes), CRC |
| Answer | address, `03`, number of data bytes = 2 × count (1 byte), the registers in rising order (2 bytes each), CRC |

**Function 06, write one register**

| | |
|---|---|
| Request | address, `06`, register (2 bytes), new contents (2 bytes), CRC |
| Answer | the same bytes as the request. The register has its new contents when the answer begins |

**Exceptions**: if the chip can't carry out a request to its own address, it changes nothing and answers

| | |
|---|---|
| Answer | address, function + 80h, exception code (1 byte), CRC |

| Code | When |
|---|---|
| 01 | the function is neither 03 nor 06, whatever the data and the length of the frame |
| 03 | function 03, and the count is 0 or greater than 125 (7Dh) |
| 02 | function 03 with a right count, and first register + count is greater than 16 (the sum is not cut to 16 bits: register FFFFh with count 2 is wrong as well) |
| 02 | function 06, and the register is greater than 15 |

If several fit, the one further up in the table counts: a count of 0 from register 300 gives 03. A count from 17 to 125 is never possible here, and gives 02. All 16 bits of register number and count matter.
Examples: `11 03 00 0F 00 02 F6 98` is answered with `11 83 02 C1 34`. Server 11h answers a function it doesn't know, 04, with `11 84 01 83 05`.

**Address 0, broadcast**: a request to all servers. There is **never an answer**, no exception either. A write with function 06 to a register from 0 to 15 is carried out, at most 10 ms after the end of the frame. All other broadcasts have no effect.

In undamaged frames the other end sends functions from 1 to 127 only, and a frame with function 03 or 06, a right CRC and right parity always has 8 bytes if it is for the chip or a broadcast. Stop bits are always high.

## Host commands

| Command | Arguments | Result | Meaning |
|---|---|---|---|
| `set_address(address)` | 1 to 247 | none | the chip's own address. Given once, before the first frame |
| `set_register(number, value)` | 0 to 15, 0 to 65535 | none | put a value into a register. Once the command is done, a read by the controller gives this value |
| `get_register(number)` | 0 to 15 | the contents, 0 to 65535 | what the register holds now, whoever wrote it last: the host, the controller, or a broadcast |

- After the start all registers hold 0. Before `set_address` there is no frame on the wire.
- The host gives commands only while no exchange is under way: before the first frame, at least 1 ms after the end of an answer of the chip, or at least 10 ms after a broadcast or another frame that the chip doesn't answer.
- The first frame comes at least 2.05 ms after the last of the commands before it is done; later the other end waits at least 0.1 ms after a command is done, and never less than the 2.05 ms between two frames.
