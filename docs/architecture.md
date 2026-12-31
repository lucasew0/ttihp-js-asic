# BRAAVOS: how each part behaves

The reference. For the idea in ten minutes read the [write-up](writeup.md) first; every bit is in [registers.md](registers.md).
Tiny Tapeout ttihp27a, IHP SG13CMOS5L, 8x4 tiles, 60 MHz.

## 1. Idea in one paragraph

A protocol is split where real communication silicon splits it. Four small **bit-engines**
own the wire: cycle-exact timing, line coding (NRZI, Manchester, bit stuffing), open-drain
bus behaviour, clock recovery and a 4-slot **reflex table** for half-bit turnarounds such as
the I2C ACK. A **mid-plane** of FIFOs and two bit-serial **CRC/LFSR units** moves words
between the planes and computes checksums as bits stream past, for free. One shared 16-bit
**byte-engine**, running from a single IHP SRAM macro, owns the frame: headers, addressing,
command parsing, CRC finalisation and the host mailbox. Everything (both program stores and
all configuration) is loaded at run time by the host over SPI, so the chip can run protocols
it was never designed for.

```
 host SPI (RP2350) ──► host port ──► CSR bus ◄──────────────── byte-engine (16-bit, SRAM 512x16)
                                       │                             ▲ IN/OUT ports
            ┌──────────────────────────┼─────────────────────────────┤
            ▼                          ▼                             │
   4 program stores (32x16 latch)   mid-plane: 4x TX FIFO, 4x RX FIFO, 2x CRC/LFSR, mailbox
            │ one per engine                    ▲ ▼
   ┌────────┴────────┬────────────────┬─────────┴───────┐
   BE0              BE1              BE2               BE3    (bit-engines: coder, OD, reflex, DPLL)
   └──── 4 lanes each ──── pin crossbar ──── ui[4:0], uo[5:0], uio[7:0]
```

## 2. Pins

| Pin | Use |
|---|---|
| ui[7] / ui[6] / ui[5] | host SPI SCK / CS_n / MOSI (mode 0, SCK <= clk/8) |
| uo[7] / uo[6] | host SPI MISO / host IRQ (set by the byte-engine) |
| ui[4:0] | protocol inputs (P16..P20) |
| uo[5:0] | protocol outputs (P8..P13) |
| uio[7:0] | protocol bidirectional pins, open-drain capable (P0..P7) |
| clk, rst_n | system clock (60 MHz target, RP2350 supplied), synchronous reset |

The 19 protocol pins are reached through a crossbar: each bit-engine has 4 logical lanes.
Every lane picks any input source (any uio, any ui[4:0], or the internal loopback of any
uo[5:0]), and every output pin picks which engine/lane drives it. Loopback lets one chip run
controller and target of a protocol against each other with no external wiring.

External Pmod: series resistors only for push-pull lines; pull-ups (and 3.3 V tolerant
level shifting) for open-drain buses (such as I2C); a CAN transceiver for real CAN; a
USB LS transceiver or resistor network for USB.

## 3. Reset and volatility

`rst_n` (synchronised internally) clears every control flop: engines halted, FIFOs empty,
flags clear, pin crossbar disconnected (all uio as inputs). Program stores (bit-program
latches, SRAM) are not reset: they are always reloaded by the host after reset or after the
design is reselected. Nothing relies on power-up values.

## 4. Bit-engine (x4)

State per engine: PC (6 b, the low 5 address the engine's own 32-word store, with start/wrap registers), X and Y
(8 b counters), TSR and RSR (16 b shift registers with bit counters), a 16.8 fractional
clock divider producing a `tick`, 4 lanes, flags (reflex, collision, error, irq).

An instruction that does not wait takes exactly `1 + dly` ticks, so wire timing is exact and
readable from the listing. JMP and LD have no dly and take 1 tick. In Manchester mode OUT and
IN through the coder take `1 + dly` ticks for each half of the bit, and a stuffed bit adds its
own time (4.2). WAIT polls its condition every clock (not every tick), so edge latency is
2 clocks of input sync, independent of the divider.

### 4.1 Encoding (16 bits)

```
[15:13] op | [12:11] ss | [10:8] dly | [7:0] arg        (WAIT, OUT, IN, SET, CTL)
[15:13] op | [12:8] cond | [7:6] lane | [5:0] target    (JMP)
[15:13] op | [12] dst | [11:10] src | [9:8] 0 | [7:0] imm  (LD)
```
`ss` is side-set on the configured side-set lane: 00 none, 01 drive 0, 10 drive 1, 11 toggle.
An OUT or PULL that waits for data repeats its side-set on every tick, so do not toggle there.
`dly` adds 0..7 ticks.

| op | name | arg | meaning |
|---|---|---|---|
| 0 | JMP cond, lane, target | cond[4] invert, cond[3:0]: 0 always, 1 X!=0 (post-dec), 2 Y!=0 (post-dec), 3 lane pin high, 4 reflex hit, 5 collision, 6 TX data available, 7 RX FIFO not full, 8 error, 9 TSR empty, 10 doorbell (from byte-engine), 11 late (data came for an OUT that had been waiting; asking clears it), 12 a received checksum bit was wrong | branch |
| 1 | WAIT | [7] pol, [6] resync, [5:4] lane, [3:0] src: 0 pin level, 1 pin edge (pol 1 rise, 0 fall), 2 TX data available, 3 doorbell, 4 reflex hit | stall until true; an edge that came before the WAIT does not count; `resync` restarts the tick: the instruction after it runs a whole tick later, or half a tick in half mode (4.5) |
| 2 | OUT | [7:6] lane, [5:4] src: 0 TSR through TX coder, 1 const 0, 2 const 1, 3 reflex (hit ? value : release); [3] feed CRC; [0] with src 0: the next bit of the checksum instead of TSR | drive one bit time |
| 3 | IN | [7:6] lane, [5] through RX decoder, [4] feed CRC; [0] compare with the next bit of the checksum instead of storing | sample one bit into RSR, evaluate reflex table |
| 4 | SET | [7:4] lane mask, [3:0] values | set several lanes at once (e.g. USB SE0) |
| 5 | LD | dst X/Y; src 0 imm, 1 RSR[7:0], 2 RX bit count | load a counter |
| 6 | CTL | [7:4] sub, [3:0] a | 0 PULL (a0 block), 1 PUSH (a0 block), 2 IRQ, 3 CLR flags (a: reflex, coll, err, rx: the bits and the count of a word that has begun), 4 CRC init (a0 tx, a1 rx), 5 MODE (a0 tx stuff, a1 rx destuff), 6 HALT, 7 NOP, 8 KEEP and 9 UNDO the message (a0 tx, a1 rx; section 6) |
| 7 | (reserved, NOP) | | |

### 4.2 Line coding (zero-cycle stream modifiers)

TX path: `TSR bit -> CRC tap -> stuffer -> NRZI / Manchester -> lane`.
RX path: `lane -> NRZI / Manchester decode -> destuffer -> CRC tap -> RSR`.
Modes per engine: RAW, NRZI (transition on 0, as USB), Manchester (selectable polarity),
bit stuffing after N = 2..8 equal bits (1 would stuff for ever), either "ones only" (USB) or "either polarity" (CAN).
A stuffed bit **replays the instruction**: the stuff bit occupies the bit time and the same
OUT/IN executes again, so loop counters count data bits, never wire bits. Only the OUT/IN
repeats, but the stuffed bit lasts as long as a pass through the whole loop: the engine counts the
ticks from one coded bit to the next, separately for OUT and IN, and waits that long. The count goes
up to 32 ticks per bit; in a longer loop a stuffed bit still lasts 32, so use a larger divider there.
Every path through the loop must take the same number of ticks. A WAIT, a blocked PULL or PUSH and an
OUT without data restart the count, and the last complete one stays in use. So let two coded bits
follow each other without a stall before the first stuffed bit: until then, a stuffed bit lasts only
as long as its OUT or IN. After a jump to a loop of another length, the first bit there still counts
the ticks on the way in, and the second counts the new loop. Stuff violations
and Manchester errors set the error flag. With `autopull`/`autopush` the TSR/RSR refill
from and spill to the mid-plane FIFOs at a programmable threshold (1..16 bits, MSB or LSB
first).

### 4.3 Open drain and collision

A lane in open-drain mode never drives 1: writing 1 releases the pin (oe = 0). When an IN
samples a lane that is driven or released high but reads 0, the collision flag is set in
that same cycle, at the sample point the program chose. This gives CAN/I2C arbitration loss and I2C clock stretching (WAIT on the SCL lane).
Formal property: an OD lane never has `oe & out`.

### 4.4 Reflex table (4 slots)

Slot: `en, count[4:0], mask[7:0], match[7:0], value, irq`. After every IN, a slot fires if
`rx_count == count && (rx_data[7:0] & mask) == match`; the lowest firing slot latches
`reflex_hit` and `reflex_value` (and optionally raises an IRQ to the byte-engine). The next
`OUT src=reflex` drives it, one tick later. The byte-engine writes the slots, for example
its own I2C address, so ACK/NACK needs no byte-engine round trip.

### 4.5 Clock recovery

Besides WAIT resync, an engine can enable a simple DPLL: any edge on the selected lane
restarts the divider's tick. With UART, CAN or USB this tracks ppm drift across a frame.

- Whole mode (default): the edge loads a whole tick, for programs with two or more ticks per
  bit. An edge just before a tick postpones that tick, so such programs need divider settings
  that keep edges away from ticks. If you can't tell, use `WAIT ... resync` once in every bit instead; it has no such trap.
- Half mode (SSCFG bit 3): the edge loads half a tick, for programs with one tick per sample.
  They then sample halfway between edges. An edge on the clock of a tick counts as late: that
  tick stands and the next comes one and a half ticks later. `WAIT ... resync` also loads half
  a tick. This works down to 3 clocks per sample (10 Mbit/s Manchester at 60 MHz). DIV_INT must
  be at most 43690: above that, one and a half ticks overflow the 16-bit counter.
- Slowest settings: where the 16-bit counter overflows, one tick lasts a single clock. So never use DIV_INT 65535
  with a fraction, and leave HALF_IN off when DIV_INT is 32767 or more (a tick is then longer than 0.5 ms at
  60 MHz). `check_divider` in `sw/braavos/regs.py` refuses such settings. The rule also holds for every write to
  these registers while the engine runs.
- Half-clock pins (DIV_FRAC bits 13:8, all 0 after reset, which leaves the engine as it was): HALF_OUT
  lets a lane change on the falling clock edge when the tick's fraction is a half or more, LATE holds
  lanes back by half a clock always, and HALF_IN also reads the pins on the falling edge, so that an
  edge restarts the tick, and IN samples, to half a clock. The sample is then one clock old. This
  counts on a clock that is high for half its period. The chip's own inputs from its output-only pins keep
  whole clocks.
- Each output pin has flops of its own, for both clock edges, and the choice of the engine and lane comes before
  them (`braavos_halfedge.v`). What a program does to a lane shows at the pin right after the rising edge, as if
  there were one flop. What a write to PINSEL, LANECFG, GUARD or the lanes in PC changes reaches the pin one clock
  after the register. So a test that starts to record right after its last register write should wait two
  clocks, or it sees that change as an edge of the signal.

## 5. Mid-plane

- Per engine: TX FIFO and RX FIFO, 4 x 16 b each.
- Two CRC/LFSR units: polynomial up to 32 b, width 1..32, init, reflected or not.
  Each attaches to one engine's TX or RX tap and updates once per data bit (after
  destuffing, before stuffing). The tap is registered, so the value follows the engine by one
  clock. The byte-engine can also feed bytes (one bit per clock,
  8 clocks per byte) and read or seed the value. As an LFSR it serves PRBS and scramblers.
  The engine can send that checksum itself (`out l0 sum`) and compare what arrives with it (`in l0 sum`, then `jmp badsum`),
  so it knows on the clock of the last bit whether a message is good. A bit is ready 2 clocks after the one before.
  The second can also search for a flipped bit, one place per clock.
- Mailbox: host-to-byte-engine and byte-engine-to-host FIFOs (4 x 16 b) plus host IRQ.

## 6. Byte-engine

16-bit load/store machine, 8 registers (r0 reads 0), flags Z C N (LD and IN set Z and N too), multi-cycle: 5 clocks for a
plain instruction. With fetch ahead on (GCTRL bit 11) a plain instruction takes about 1.3 clocks, a read 4 to 5, a write 2
and a taken branch 4 to 5. A CRC unit needs 8 clocks for a byte. Two writes to its FEED must not come closer together, or the
checksum is wrong: put at least one plain instruction between them, with fetch ahead on at least five, or read its busy bit. An instruction that the host or the feeder overwrites while it
waits to run is read again. Code and data share one
`RM_IHPSG13_1P_512x16_c2_bm_bist` SRAM. At 1 Mbit/s it has 480 clocks per byte.

The feeder (`src/braavos_feeder.v`, CSR 0xC0) moves words between the SRAM and the engines' queues on its own: four channels, each
with an engine, a direction, an address and a count, or an endless ring. A word takes 5 clocks. It uses the bus only when neither the host nor the
byte-engine wants it, so it never delays them. With fetch ahead on, a long row of writes (ST or OUT) takes every
clock of the bus, and the feeder stands still until the row ends. The same happens with a single plain instruction after each write. With two
plain instructions, a read or a taken branch for each write the feeder gets a word through in 15 clocks or better, enough for one lane at a bit a clock.
So put something else, or a `waitev`, between the writes while the feeder has to keep up. A finished channel raises the byte-engine's IRQ event. All channels are off after reset.

A channel can also **look things up**: a word that its engine receives is an address, and the word of memory at that place is in a TX queue
3 clocks later, without the byte-engine. That is enough for a device with registers whose answer begins half a clock after the address, for a
memory that is read from any address on (the next channel sends what follows), or for a code table between a receiving and a sending engine.
A new question throws the rest of the last answer away. While the host or the byte-engine has the bus, the question waits. Programs: `verify/lookup/`.

With HOLD the first two feeder channels treat **a message as something that happened or did not**. Channel 0 (sending) and channel 1 (receiving into an endless
ring) remember in KEPT where the last good message ended. After a good message the engine says `keep`, and KEPT moves past it. After a bad or a refused one
it says `undo`: its queue is emptied and the channel goes back to KEPT, so a damaged message leaves nothing behind and a refused one is sent again,
without the byte-engine. Words that were fetched ahead for the next message are no obstacle. A message must be shorter than the ring. DONE of
channel 0 only says that the last word has left the memory; let the program raise IRQ after `keep`. Without HOLD, `undo rx` empties the queue of received words and forgets the bits of a word that has begun, and `undo tx` does the same for sending; neither touches the other direction or a checksum. Programs: `verify/undo/`.
The principle is old: AT&T's PROVE chip kept a channel's new state apart until its packet proved valid (Krishnakumar and others, IEEE
Transactions on Communications 42(8), 1994).

**Guards** (CSR 0xB4 to 0xB7, one per engine). A chosen input makes chosen lanes let go of their pins 1.5 to 2.5 clocks later,
whatever the program is doing. It can hold them until software writes the register, and can start the engine again.

Feeder, lookups, HOLD, guards, twins and fetch ahead are off after reset.

| op[15:12] | name | fields |
|---|---|---|
| 0 | ALU rd, rs | [11:9] rd, [8:6] rs, [2:0] fn: add sub and or xor shl shr mov |
| 1 | ADDI rd, imm6 | signed |
| 2 | LDI rd, imm8 | rd = imm8 |
| 3 | LUI rd, imm8 | rd[15:8] = imm8 |
| 4 / 5 | LD / ST rd, [rs+imm6] | SRAM data |
| 6 / 7 | IN / OUT rd, port8 | CSR bus (FIFOs, CRC, engine config, mailbox, timer) |
| 8 | B cond, off8 | [11:8] cond, from 0: always eq ne cs cc mi pl, 7 to 15 never |
| 9 | JAL rd, addr9 | |
| 10 | JR rs | |
| 11 | WAITEV mask8 | sleep until one of these is true, and go on at once if one already is ([bits](registers.md)): RX data (per engine), TX space, mailbox, reflex IRQ, timer |
| 12 | CMPI rd, imm8 | flags only; imm8 is 0 to 255 |
| 13 | ANDI rd, imm8 | |
| 14 | SHI rd, imm | shift by constant |
| 15 | HALT / NOP | |

After a HALT the run bit falls, and the next start goes on with the instruction behind it; a start with a reset begins at address 0.
The host may write either at any moment, also just as the program halts (`verify/fuzz/test_halt.py` tries every clock around it).

## 7. Host port and memory map

SPI mode 0. `0x02 addrH addrL dH dL ...` writes 16-bit words with auto-increment;
`0x03 addrH addrL dummy` then reads. Only the first word of a read burst has side effects
(FIFO pops); later words are prefetched, so FIFOs are read one word per transaction.
Host accesses win arbitration; the byte-engine waits a cycle.

Times the host keeps, in clocks of the chip: SCK low 1.25 and high 1.25 at least; MOSI steady from
0.25 before SCK rises to 1.25 after; CS_n low 0.25 before the first rise and 1.25 after the last,
and high 1.25 between transactions. MISO is right from 3 clocks after SCK fell, plus the way
there and back through the pads (up to 20 ns), until 2 clocks after SCK fell again.
So at clk/8 the host takes MISO when SCK falls again. Taking it when SCK rises needs clk/10
or slower, and clk/12 with a PIO of the RP2350, which sees its inputs 2 of its clocks late.
Mode 3 works as well. An SPI block that raises CS_n by itself after every byte, as the one of
the RP2350 does in mode 0, is not understood: use mode 3 or drive CS_n by program.
A transaction that breaks off has written its whole words and does not disturb the next one.
A read that breaks off after the address has taken its word out of the FIFO all the same.

### 7.1 Starting without a host

If SCK (ui7) is high and CS_n (ui6) is low when the reset ends, which no host in mode 0 does, the chip reads its own
program from an ordinary SPI flash and plays it into the host port, at clk/8. The pins are those of Tiny Tapeout's QSPI
Pmod: uio0 CS_n, uio1 data to the flash, uio2 data from it, uio3 SCK; uio5 to uio7 are held high meanwhile; uio4 is not driven, so a
device may hang on it. ui0 to ui4
say which of the images 0 to 31 it is; image n lies at n * 4096. The chip tries until one arrives whole, and takes back what a damaged one wrote into
registers by resetting itself (the byte-engine's memory and the program stores keep it).
A write to BOOT (0xBC) reads image 0 to 255, one try; reading BOOT gives busy (bit 0) and whole (bit 1).

An image is made of blocks of 32 bytes: a byte with the number of words (1 to 14) in the upper half and 2 (write) or 3
(read one word) in the lower, two bytes of address, 28 bytes of words filled up with 0, and a CRC-8 (0x07) of the 31
bytes before. A byte 0xFF in place of the first ends it. The first wrong block ends the reading. What an image starts
through GCTRL waits until the whole image was right and the pins are free again, unless bits 15 and 14 are both set.
The host port is deaf while the flash is read, and then until CS_n has been high. `verify/alone/image.py` on branch `claude/project-thread-b0jedm` makes images.

| Address | Contents |
|---|---|
| 0x0000-0x01FF | byte-engine SRAM |
| 0x4000-0x407F | bit-program stores, engine e at 0x4000 + e*0x20 (read back only while engine e is halted) |
| 0x8000-0x80FF | CSRs (the byte-engine sees the same 256 registers as ports 0x00-0xFF) |

CSR map: engine e at `e*0x20`: CTRL, START, WRAP, DIV_INT, DIV_FRAC, SHIFT, CODE,
LANECFG, LANEIN0/1, SSCFG, STATUS, TXFIFO, RXFIFO, FLAGS, reflex slots at +0x10.
Global at 0x80: GCTRL (start engines together, byte-engine run/reset), ID, output pin
select (0x82 + pin), CRC0 at 0x90, CRC1 at 0xA0, mailbox at 0xB0, guards at 0xB4, timer at 0xB8, TWIN at 0xBA,
feeder at 0xC0.
Exact bit fields live in `sw/braavos/regs.py` and the toolchain.

### 7.1 Twins

Four engines can be four jobs, or fewer jobs that watch themselves. With TWIN bit 0 engine 1 copies engine 0, with bit
1 engine 3 copies engine 2. The copy takes every register write, start, stop and program word meant for its original
and sees the same pins, so firmware is written and loaded as for one engine. On every clock the chip compares what
leaves the two: lanes, program counter, flags, queue levels, bits for the CRC units, and each register while it is
read. The first difference (half-clock pin settings, guards, feeder and checksum signals included) stays in
TWIN, wakes the byte-engine (event 6) and, with HOLD, keeps the pair in reset: a wrong level lasts 2 clocks, then the
pins are let go. Write TWIN before the settings and the program: it resets the pair, and the two stores hold different
words until the program is loaded. Only pins of the original belong in PINSEL.

Not covered: what the two share (host port, bus, byte-engine and SRAM, CRC units, input synchronisers, PINSEL), and TWIN itself.
The flops at the pins stand behind the comparison: one that is turned over is right again after the next edge.

## 8. Size

8x4 tiles of Tiny Tapeout, 1.72 x 0.71 mm, about two thirds full. The SRAM macro is 236.8 x 191.3 um, 3.7 % of it. The four program stores are made of 2,048 latches, which are smaller
than flops. The state of the finished layout is in the [README](../README.md#state-of-the-layout).

## 9. Verification

See [`verify/README.md`](../verify/README.md) and [`test/README.md`](../test/README.md).
