# Take the place of a DS1302 clock chip

The DS1302 is a small real-time clock with 31 bytes of RAM, which a controller reads and writes over three wires. Your program makes the chip behave **as the DS1302**; at the other end is a controller. The controller makes every transfer and
all of the clock; you listen, store what it writes and answer what it reads. The limits are those of the data sheet for a 5 V supply.

Keeping time is not part of the task: the registers don't count up. They change only when the controller writes them or the host sets them.

## Wires

| Name | Kind | Who drives it | At rest |
|---|---|---|---|
| `CE` | `in` | the controller | 0 |
| `SCLK` | `in` | the controller | 0 |
| `IO` | `io-down` | the controller while it sends; you while you answer | nobody drives it, the pull-down makes it 0 |

You drive `IO` only in the answer to a read, as laid down below, and never otherwise.

## Contents

Two sets of bytes, each with addresses of its own:

- **Clock registers**, addresses 0 to 8: 0 seconds (bit 7: clock halt), 1 minutes, 2 hours (bit 7: 12-hour mode; then bit 5 is PM), 3 date, 4 month, 5 day of the week, 6 year, 7 **control** (bit 7 is the write-protect bit **WP**, the other bits
  are 0), 8 trickle charger. To you they are bytes, of which all eight bits are kept and given back; only WP has an effect. Controller and host put in only values that make sense in a DS1302 (BCD numbers in range, 00h or 80h in the control
  register, any value in the trickle charger register).
- **RAM**, addresses 0 to 30: any values.

## A transfer

`CE` rises, pulses of `SCLK` follow, `CE` falls. `SCLK` is 0 whenever `CE` changes. Every byte goes **lowest bit first**. The first eight bits after the rise of `CE` are the command byte, from the controller:

| Bit | 7 | 6 | 5 to 1 | 0 |
|---|---|---|---|---|
| Meaning | always 1 | 0: clock registers, 1: RAM | address, bit 5 the highest; 31 means **burst** | 0: write, 1: read |

So 80h writes the seconds and 81h reads them; 8Eh/8Fh is control, 90h/91h the trickle charger, BEh/BFh the clock burst; C0h/C1h is RAM byte 0, FCh/FDh RAM byte 30, FEh/FFh the RAM burst. The controller does not use the clock addresses 9 to 30.

**Write.** Data bytes follow the command from the controller, never more than laid down here. You take each bit, of command and data, at a rising edge of `SCLK`.

- Single byte: one byte follows. It is stored with its eighth bit.
- RAM burst: 1 to 31 bytes follow, for the addresses 0, 1, 2, ... Each byte is stored when its eighth bit has come; the others keep their values.
- Clock burst: eight bytes follow, for the registers 0 to 7 in this order (not the trickle charger). They are stored together when the last bit of the eighth byte has come. If fewer come, **none** is stored.

**Read.** You send the contents. The first bit belongs to the falling edge of `SCLK` that ends the eighth pulse (the last of the command), and each falling edge after it brings the next bit. At each **rising** edge you let go of `IO` again, so
that you drive only while `SCLK` is low. You drive both 0 and 1 actively.

- Single byte: the byte at the address.
- RAM burst: the bytes 0, 1, 2, ... to 30. Clock burst: the registers 0 to 7 in this order. The controller may stop earlier.
- After the last bit that it wants, the controller may or may not make one more pulse of `SCLK`. If it has taken all bits of the answer, the falling edge of this pulse brings a low phase without a bit: in it you may drive `IO` with any level or leave it alone, and the
  limits for letting go hold as ever. It never asks for more.

Each transfer stands alone, and sees everything that transfers before it have stored.

**Write protection.** While WP is 1, nothing that the controller writes is stored, in a single byte or a burst, in clock registers (trickle charger included) or RAM, with one exception: the single-byte write of the control register (8Eh)
always works, and so can set WP back to 0. A clock burst write while WP is 1 stores nothing at all, not even in control. A clock burst write while WP is 0 stores all eight bytes, even if the last sets WP. Reads work regardless of WP.

**Not for you, and broken off.**

- If bit 7 of the command is 0, ignore the whole transfer, whatever follows, until `CE` falls: store nothing and leave `IO` alone.
- While `CE` is 0, `SCLK` and `IO` may carry the traffic of other devices. Ignore it, and leave `IO` alone.
- The controller may drop `CE` after any number of pulses, also none, also in the middle of the command or of a byte. That ends the transfer. Bits of an unfinished command or byte have no effect; bytes of a RAM burst that were whole stay stored.
  The next transfer begins with a new command byte.

There are no check bits and no acknowledgement.

## Timing

**What the controller keeps** (times in ns unless noted):

| | |
|---|---|
| `SCLK` low, and `SCLK` high | at least 250 each (so up to 2 MHz); each phase on its own may be longer, up to 60 µs |
| `IO` valid before and after a rising edge of `SCLK` at which you take a bit | at least 50 before, 70 after; outside of that it may change at any time |
| `CE` rises to first rising edge of `SCLK` | at least 1000 |
| last falling edge of `SCLK` to `CE` falls | at least 60; after a transfer without pulses, `CE` was high for at least 1000 |
| `CE` low between two transfers | at least 1000 |
| traffic of others while `CE` is 0 | first rising edge of `SCLK` at least 1000 after `CE` fell, last falling edge at least 60 before `CE` rises, phases as above |
| the controller lets go of `IO` after a read command | at least 70 after the eighth rising edge, at the latest at the falling edge that follows |
| the controller drives `IO` again after a read | at least 100 after `CE` fell |

**What you keep**, measured on the wires:

| | |
|---|---|
| falling edge of `SCLK` to your bit on `IO` | at most 200. From then on you drive the bit without a change until `SCLK` rises (or `CE` falls). Between the falling edge and that moment `IO` may have any level |
| you start to drive | not before the falling edge |
| rising edge of `SCLK` to your letting go of `IO` | at most 70, and not before the edge |
| `CE` falls to your letting go of `IO` | at most 70; this also holds if `CE` falls less than 200 after the falling edge of `SCLK` |

## Example

Write 5Ah to RAM byte 5: the command is CAh (1 1 00101 0). `IO` at the 16 rising edges of `SCLK`, in the order of time:

    0 1 0 1 0 0 1 1   0 1 0 1 1 0 1 0
    command CAh       data 5Ah

Read it back: the command is CBh, sent as `1 1 0 1 0 0 1 1`. You answer `0 1 0 1 1 0 1 0`; the first 0 comes after the falling edge of the eighth pulse, the last 0 after the falling edge of the 15th pulse. Had the command been 4Ah (bit 7 is 0), the
byte would not be stored.

## Host commands

The host passes the contents. All values are whole numbers from 0 to 255, in lists in the order of the addresses.

| Command | Arguments | Result |
|---|---|---|
| `set_clock` | a list of 9 bytes: clock registers 0 to 8 | none |
| `set_ram` | a list of 31 bytes: RAM 0 to 30 | none |
| `get_clock` | none | the 9 bytes that the clock registers hold now |
| `get_ram` | none | the 31 bytes that the RAM holds now |

- The set commands replace the whole set, regardless of WP, and leave the other set as it is. `set_clock` also sets the control register, and thus WP.
- At the beginning the contents are undefined. Both set commands are given once, in either order, before the first transfer. Later each of the four may be given any number of times, in any order.
- A command is given only while `CE` is 0 and nothing moves on the wires, at least 20 µs after the last fall of `CE` or traffic. The controller waits until it is done and then at least 5 µs more before it goes on. Transfers after that see the new contents.
