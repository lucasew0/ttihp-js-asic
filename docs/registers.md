<!-- Generated from sw/braavos/spec.toml by python -m braavos.spec. Change that file, not this one. -->
# Registers and instructions

| Host address | Words | Contents |
|---|---|---|
| 0x0000 | 512 | byte-engine code and data |
| 0x4000 | 32 x 4 | bit-program store of each engine; reads work only while the engine is halted |
| 0x8000 | 256 | registers; ports 0x00-0xFF of the byte-engine |

Access: rw reads back as written; ro is read only; wo only acts on a write; rc is changed by the chip too; w1c is cleared by writing 1; fifo pushes on a write and pops on a read.

## Bit-engine: 0x8000 + 0x20 each, 4 of them

| Offset | Register | Reset | Bits | Field | Access | Meaning |
|---|---|---|---|---|---|---|
| 0x00 | CTRL | 0x0 | 0 | RUN | rc | write 1 starts a halted engine, 0 stops it |
|  |  |  | 1 | RESTART | wo | start from START even while running |
| 0x01 | START | 0x0 | 5:0 | PC | rw | first instruction |
| 0x02 | WRAP | 0x3f | 5:0 | LAST | rw | after this instruction the program goes on at TARGET |
|  |  |  | 13:8 | TARGET | rw |  |
| 0x03 | DIV_INT | 0x1 | 15:0 | CLOCKS | rw | clocks per tick |
| 0x04 | DIV_FRAC | 0x0 | 7:0 | FRACTION | rw | 1/256 clocks per tick on top |
|  |  |  | 8 | HALF_OUT | rw | lanes change on half clocks, following the fraction of the tick |
|  |  |  | 12:9 | LATE | rw | these lanes always change half a clock late |
|  |  |  | 13 | HALF_IN | rw | inputs on half clocks: an edge restarts the tick, and IN samples, to half a clock |
| 0x05 | SHIFT | 0x0 | 3:0 | TX_BITS | rw | bits per word from the TX FIFO, 0 for 16 |
|  |  |  | 7:4 | RX_BITS | rw | bits per word to the RX FIFO, 0 for 16 |
|  |  |  | 8 | TX_LSB | rw | send the least significant bit first |
|  |  |  | 9 | RX_LSB | rw | receive the least significant bit first |
|  |  |  | 10 | AUTOPULL | rw | OUT fetches the next word itself |
|  |  |  | 11 | AUTOPUSH | rw | IN hands over a full word itself |
| 0x06 | CODE | 0x0 | 1:0 | TX | rw | 0 raw, 1 NRZI, 2 Manchester |
|  |  |  | 3:2 | RX | rw | 0 raw, 1 NRZI, 2 Manchester |
|  |  |  | 6:4 | STUFF_N | rw | stuff after this many equal bits, minus 1 |
|  |  |  | 7 | ONES_ONLY | rw | count only ones (USB), else either level (CAN) |
|  |  |  | 8 | TX_STUFF | rw | insert stuffed bits; the MODE instruction changes it too |
|  |  |  | 9 | RX_DESTUFF | rw | remove stuffed bits; the MODE instruction changes it too |
|  |  |  | 10 | THOMAS | rw | Manchester polarity: 0 is IEEE 802.3, 1 is G. E. Thomas |
|  |  |  | 11 | DPLL | rw | edges on DPLL_LANE restart the tick |
|  |  |  | 13:12 | DPLL_LANE | rw |  |
| 0x07 | LANECFG | 0x0 | 3:0 | LANE0 | rw | bit 0 open drain, bit 1 invert output, bit 2 invert input, bit 3 output enable |
|  |  |  | 7:4 | LANE1 | rw | same |
|  |  |  | 11:8 | LANE2 | rw | same |
|  |  |  | 15:12 | LANE3 | rw | same |
| 0x08 | LANEIN0 | 0x0 | 4:0 | LANE0 | rw | input of lane 0: 0-7 uio, 8-13 loopback of uo[0-5], 16-20 ui[0-4] |
|  |  |  | 12:8 | LANE1 | rw | same for lane 1 |
| 0x09 | LANEIN1 | 0x0 | 4:0 | LANE2 | rw | same for lane 2 |
|  |  |  | 12:8 | LANE3 | rw | same for lane 3 |
| 0x0a | SSCFG | 0x0 | 1:0 | LANE | rw | lane that side-set drives |
|  |  |  | 2 | DIFF | rw | OUT drives the neighbour lane (0 and 1, 2 and 3) with the opposite level |
|  |  |  | 3 | DPLL_HALF | rw | an edge restarts the tick with half a tick (not in a477263) |
| 0x0b | STATUS |  | 0 | REFLEX | ro | a reflex slot has matched |
|  |  |  | 1 | COLLISION | ro | a released or high lane read 0 |
|  |  |  | 2 | ERROR | ro | stuffing or Manchester error, or a full RX FIFO |
|  |  |  | 3 | IRQ | ro | the program ran IRQ |
|  |  |  | 4 | RUN | ro |  |
|  |  |  | 5 | RX_READY | ro | a received word is waiting |
|  |  |  | 6 | TX_FULL | ro |  |
|  |  |  | 7 | DOORBELL | ro |  |
|  |  |  | 10:8 | TX_LEVEL | ro | words in the TX FIFO |
|  |  |  | 13:11 | RX_LEVEL | ro | words in the RX FIFO |
|  |  |  | 14 | LATE | ro | data came for an OUT that had been waiting for it, so a bit on the wire lasted too long |
| 0x0c | TXFIFO |  | 15:0 | DATA | fifo | write a word to send; reads give the number of words waiting |
| 0x0d | RXFIFO |  | 15:0 | DATA | fifo | read a received word |
| 0x0e | FLAGS | 0x0 | 0 | REFLEX | w1c |  |
|  |  |  | 1 | COLLISION | w1c |  |
|  |  |  | 2 | ERROR | w1c |  |
|  |  |  | 3 | IRQ | w1c |  |
|  |  |  | 4 | LATE | w1c | also cleared by jmp late |
|  |  |  | 8 | RING | wo | ring the doorbell |
|  |  |  | 9 | UNRING | wo | take the ring back; reads give the doorbell |
| 0x0f | PC |  | 5:0 | PC | ro | current instruction; a write to bits 3:0 sets the four lane levels instead |
|  |  |  | 15:8 | X | ro | counter X |
| 0x10 (+2 each, 4) | REFLEX_MATCH | 0x0 | 7:0 | MATCH | rw |  |
|  |  |  | 15:8 | MASK | rw | bits that count |
| 0x11 (+2 each, 4) | REFLEX_CTL | 0x0 | 4:0 | COUNT | rw | received bits at which to compare |
|  |  |  | 5 | VALUE | rw | level that OUT reflex drives on a match |
|  |  |  | 6 | IRQ | rw | a match also raises the IRQ flag |
|  |  |  | 7 | ENABLE | rw |  |
| 0x18 | Y | 0x0 | 4:0 | RX_COUNT | ro | bits received since the last push or clear |
|  |  |  | 15:8 | Y | ro | counter Y |
| 0x19 | LANES | 0xf | 3:0 | LEVEL | ro | levels that the program has set |

## Whole chip: 0x8080

| Offset | Register | Reset | Bits | Field | Access | Meaning |
|---|---|---|---|---|---|---|
| 0x00 | GCTRL | 0x0 | 3:0 | ENGINES | rc | write 1 to start these engines on the same clock; reads show which run |
|  |  |  | 7:4 | STOP | wo | stop these engines |
|  |  |  | 8 | BYTE_RUN | rc | write 1 to run the byte-engine; reads show whether it runs |
|  |  |  | 9 | BYTE_STOP | wo |  |
|  |  |  | 10 | BYTE_RESET | wo | back to address 0 |
|  |  |  | 11 | BYTE_FAST | wo | the byte-engine fetches ahead, about twice as fast |
|  |  |  | 12 | BYTE_SLOW | wo | one instruction at a time, as after reset |
| 0x01 | ID | 0xc401 | 15:0 | ID | ro |  |
| 0x02 (+1 each, 14) | PINSEL | 0x0 | 1:0 | LANE | rw | lane that drives this pin (0-7 uio, 8-13 uo[0-5]) |
|  |  |  | 3:2 | ENGINE | rw |  |
|  |  |  | 4 | ENABLE | rw |  |
| 0x30 | MAILBOX |  | 15:0 | DATA | fifo | host and byte-engine each push to the other and pop what the other pushed |
| 0x31 | MAILBOX_STATUS | 0x0 | 2:0 | TO_BYTE_LEVEL | ro |  |
|  |  |  | 5:3 | TO_HOST_LEVEL | ro |  |
|  |  |  | 6 | TO_BYTE_WAITING | ro |  |
|  |  |  | 7 | TO_HOST_WAITING | ro |  |
| 0x32 | HOST_IRQ | 0x0 | 0 | LEVEL | rw | level of uo[6] |
| 0x33 | BYTE_STATUS | 0x0 | 8:0 | PC | ro |  |
|  |  |  | 9 | RUN | ro |  |
| 0x38 | TIMER |  | 15:0 | CLOCKS | rc | counts clocks; the timer event is the clock in which it reads 0xFFFF |
| 0x3a | TWIN | 0x0 | 1:0 | ON | rw | bit 0: engine 1 copies engine 0, bit 1: engine 3 copies engine 2. The copy takes every write, start and program word meant for its original, and the two are compared on every clock. A write to TWIN resets both engines of a pair that is on or was on, so write it before the settings and the program |
|  |  |  | 5:4 | HOLD | rw | a pair that differs also stays in reset, which lets go of its pins 2 clocks after they went wrong, until TWIN is written again |
|  |  |  | 9:8 | DIFFER | ro | the pair has differed since TWIN was written; also raises event 6 of the byte-engine |
|  |  |  | 12:10 | WHY_0 | ro | what the first difference of engines 0 and 1 was. Bit 0: pins, bit 1: program address, flags, queues or CRC bits, bit 2: a register that was being read |
|  |  |  | 15:13 | WHY_2 | ro | the same for engines 2 and 3 |
| 0x34 (+1 each, 4) | GUARD | 0x0 | 4:0 | PIN | rw | input to watch, numbered as in LANEIN0; one register per engine |
|  |  |  | 5 | LEVEL | rw | level that means let go |
|  |  |  | 6 | ON | rw |  |
|  |  |  | 7 | STAY | rw | stay let go until this register is written |
|  |  |  | 8 | RESTART | rw | start the engine again when it happens, if it runs |
|  |  |  | 9 | ACTIVE | ro | the lanes are let go now |
|  |  |  | 15:12 | LANES | rw | lanes of this engine that let go, 1.5 to 2.5 clocks from pin to pin |
| 0x28 | LEARN_MODE |  | 0 | LEARN | wo | write every heard word into the trace; reads give 0 |
|  |  |  | 1 | SPEAK | wo | say what followed last time; switching it on starts a fresh context |
|  |  |  | 2 | STRICT | wo | say nothing when two equally good places disagree |
|  |  |  | 7:4 | MIN_MATCH | wo | words that must agree, 2 after reset |
|  |  |  | 8 | HALF | wo | trace in memory words 256 to 511, else in all of it |
|  |  |  | 15:12 | TAP | wo | engines whose received words go to the learner instead of to software |
| 0x29 | LEARN_SELF |  | 2:0 | MARK | wo | say only words with this mark (bits 10:8 of a received word) |
|  |  |  | 4:3 | VOICE | wo | the voice we stand in for |
|  |  |  | 6:5 | ENGINE | wo | engine that sends the answers |
|  |  |  | 7 | ANY_MARK | wo |  |
| 0x2a | LEARN_LENGTH | 0x0 | 9:0 | WORDS | rc | words in the trace |
| 0x2b | LEARN_WORD |  | 12:0 | WORD | rc | write: a word heard by software; read: the prediction {voice, mark, byte} |
|  |  |  | 15 | VALID | ro |  |
| 0x2c | LEARN_STATUS | 0x0 | 7:0 | MISSES | ro | own words that the wires contradicted |
|  |  |  | 11:8 | MATCH | ro |  |
|  |  |  | 12 | AMBIGUOUS | ro |  |
|  |  |  | 13 | LOST | rc | a software word came too soon; any write clears it |
|  |  |  | 14 | BUSY | ro |  |
| 0x2d | LEARN_VOICES |  | 7:0 | VOICES | wo | voice of engine n in bits 2n+1:2n |

## Feeder channel: 0x80c0 + 0x4 each, 4 of them

| Offset | Register | Reset | Bits | Field | Access | Meaning |
|---|---|---|---|---|---|---|
| 0x00 | CTRL | 0x0 | 1:0 | ENGINE | rc | whose queue; this and the next three change only when RUN is written as 1 |
|  |  |  | 2 | TO_MEMORY | rc | 0: memory to the TX queue, 1: RX queue to memory |
|  |  |  | 3 | ENDLESS | rc | LEFT does not count |
|  |  |  | 6:4 | RING | rc | n > 0: ADDR goes round inside 2^(n+1) words |
|  |  |  | 7 | RUN | rc | goes to 0 after the last word; writing 0 stops the channel and leaves the bits below as they are |
|  |  |  | 8 | BUSY | ro | a word is on its way; after a stop wait for 0 |
|  |  |  | 9 | DONE | ro | last word moved; any write to CTRL clears it; wakes WAITEV like an engine's IRQ |
|  |  |  | 10 | LOOK | rc | look up instead: a word that ENGINE receives is a place in the ring at ADDR, and the word there goes to engine TO at once; whatever TO had left in its TX queue is thrown away |
|  |  |  | 12:11 | TO | rc | LOOK: who sends the answer. The words that follow, LEFT in all or without end if ENDLESS, are sent by the channel next to this one (0 and 1, 2 and 3), which is then not free for anything else |
|  |  |  | 13 | HOLD | rc | channel 0 for sending and channel 1 for receiving without end only, and not while either looks things up: remember in KEPT where the last good message ended. KEEP of the engine moves KEPT on, UNDO takes the channel back to it |
| 0x01 | ADDR | 0x0 | 8:0 | ADDR | rc | next word of memory; write it only while the channel is stopped |
| 0x02 | LEFT | 0x0 | 8:0 | WORDS | rc | words still to move, 0 for 512; with LOOK the words of an answer, and it does not count down |
| 0x03 | KEPT | 0x0 | 8:0 | ADDR | ro | with HOLD: the first word after the messages that count; a write to ADDR sets it too |

## CRC unit: 0x8090 + 0x10 each, 2 of them

| Offset | Register | Reset | Bits | Field | Access | Meaning |
|---|---|---|---|---|---|---|
| 0x00 | CFG | 0x0 | 4:0 | WIDTH | rw | width minus 1 |
|  |  |  | 5 | REFLECT | rw |  |
|  |  |  | 6 | TAP | rw | follow an engine's data bits |
|  |  |  | 8:7 | ENGINE | rw |  |
|  |  |  | 9 | TAP_RX | rw | received bits, else sent bits |
|  |  |  | 10 | FEED_LSB | rw | FEED starts with the least significant bit |
|  |  |  | 11 | SEARCH_ON | rw | only in the second unit, reads 0 in the first: address 7 is SEARCH instead of FEED |
|  |  |  | 12 | INVERT | rw | OUT sum sends and IN sum expects the checksum inverted |
|  |  |  | 15 | BUSY | ro | a fed byte is still going in |
| 0x01 (+1 each, 2) | POLY | 0x0 | 15:0 | BITS | rw | low half, high half |
| 0x03 (+1 each, 2) | INIT | 0x0 | 15:0 | BITS | rw | low half, high half; loaded by CRCINIT |
| 0x05 (+1 each, 2) | VALUE | 0x0 | 15:0 | BITS | rw | low half, high half |
| 0x07 | FEED |  | 7:0 | BYTE | wo | take in one byte, a bit per clock. With SEARCH_ON, bits 13:0 instead say how many places to search: VALUE steps with zeros, a place per clock, until it equals INIT; reads what is left, and bit 15 while it searches |

## Bit-engine instructions

| 15 to 0 | Assembler | Meaning |
|---|---|---|
| `000nccccllaaaaaa` | `jmp [!]{c} [l{l}] {a}` | branch; x-- and y-- are true when the counter is not 0, and count down afterwards |
| `001ssdddprll000q` | `wait high\|low\|rise\|fall l{l} [resync]` | until a lane is high or low (q = 0), or rises or falls (q = 1); polled every clock |
| `001ssdddpxxxeeee` | `wait [!]txavail\|doorbell\|reflex` | until TX data is available (2), the doorbell rings (3) or a reflex slot has matched (4) |
| `010ssdddll00xxx1` | `out l{l} sum` | send the next bit of the checksum that a CRC unit has worked out, through the coder, 2 clocks after the bit before at the earliest |
| `010ssdddlleecxxx` | `out l{l} tsr\|0\|1\|reflex [crc]` | drive one bit; tsr goes through the coder |
| `011ssdddllexxxx1` | `in l{l} [dec] sum` | sample one bit and compare it with the next one of the checksum instead of storing it; badsum is true from the first wrong one to CRCINIT rx |
| `011ssdddllecxxxx` | `in l{l} [dec] [crc]` | sample one bit |
| `100ssdddmmmmvvvv` | `set l0={v} l1={v} ...` | set several lanes at once |
| `101reexxiiiiiiii` | `ld x\|y {i}\|rx\|rxcnt` | load a counter with a number, the last 8 received bits or the count of received bits |
| `110ssdddeeeeaaaa` | `pull\|push\|irq\|clr\|crcinit\|mode\|halt\|nop\|keep\|undo {a}` | pull and push: a0 block; clr: reflex, coll, err, rx; crcinit, keep, undo: tx, rx; mode: txstuff, rxdestuff |

Conditions c, from 0: always, x--, y--, pin, reflex, coll, txavail, rxspace, err, txempty, doorbell, late, badsum.  
Side-set s, from 0: none, side 0, side 1, side ~.  

## Byte-engine instructions

| 15 to 0 | Assembler |
|---|---|
| `0000dddsssxxxfff` | `{f} r{d}, r{s}` |
| `0001dddsssiiiiii` | `addi r{d}, r{s}, {i}` |
| `0010dddxiiiiiiii` | `ldi r{d}, {i}` |
| `0011dddxiiiiiiii` | `lui r{d}, {i}` |
| `0100dddsssiiiiii` | `ld r{d}, [r{s}+{i}]` |
| `0101dddsssiiiiii` | `st r{d}, [r{s}+{i}]` |
| `0110dddxiiiiiiii` | `in r{d}, {i}` |
| `0111dddxiiiiiiii` | `out r{d}, {i}` |
| `1000ccccoooooooo` | `{c} {o}` |
| `1001dddaaaaaaaaa` | `jal r{d}, {a}` |
| `1010xxxsssxxxxxx` | `jr r{s}` |
| `1011xxxxiiiiiiii` | `waitev {i}` |
| `1100dddxiiiiiiii` | `cmpi r{d}, {i}` |
| `1101dddxiiiiiiii` | `andi r{d}, {i}` |
| `1110dddxxxxriiii` | `shli\|shri r{d}, {i}` |
| `1111xxxxxxxxxxxh` | `nop\|halt` |

Functions f, from 0: add, sub, and, or, xor, shl, shr, mov.  
Conditions c, from 0: b, beq, bne, bcs, bcc, bmi, bpl.  
Event bits, from 0: RX data of engine 0, RX data of engine 1, RX data of engine 2, RX data of engine 3, space in any TX FIFO, mailbox, IRQ of any engine, timer.
