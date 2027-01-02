# The drive's end of the Shugart SA800 interface

Make the chip behave as an 8-inch floppy disk drive (Shugart SA800) with a single-density disk in the IBM 3740 format. A floppy disk controller selects the drive, steps its head from track to track, and reads what goes past the head. Nothing is
written over the wires: the contents of the disk come from the host. The disk here has tracks 0 to 76, one side, and **three sectors of 128 bytes on each track** (a real one has 26; the rest of the track is gap).

## Wires

All wires are active low and rest high. `in` is driven by the controller. `od` is open drain: the chip pulls the wire low or lets go of it, and never drives it high. "Falls" below is the beginning of a pulse.

| Wire | Kind | Meaning |
|---|---|---|
| `/SELECT` | in | low: this drive is selected, and its head is on the disk |
| `/DIR` | in | direction of a step: low = towards the centre (track number + 1), high = outwards (track number - 1) |
| `/STEP` | in | each low pulse moves the head by one track |
| `/INDEX` | od | a low pulse once per turn of the disk |
| `/TRACK00` | od | low while the head is on track 0 |
| `/READY` | od | low: a disk is in and turning |
| `/READDATA` | od | one short low pulse for each flux change that passes the head |

**Selection.** While `/SELECT` is high, all four outputs are released, and steps are for another drive: ignore them. At the latest 5 us after `/SELECT` rises all outputs are released (a read pulse may be cut short). At the latest 5 us after it
falls, `/READY`, `/TRACK00` and `/INDEX` show the present state, also if that is the middle of an index pulse. The disk goes on turning whether the drive is selected or not, and steps don't change the place or the time of the index.

**Ready.** `/READY` is low all the time while the drive is selected (the disk is always in by then, see `insert`).

## Stepping

The controller keeps these limits:

- a step pulse is low for 10 to 200 us; from one pulse to the next there are at least 8 ms, and at least 16 ms if the direction changes (both from fall to fall and from rise to rise)
- `/DIR` is steady from 1 us before the fall of `/STEP` until 1 us after its rise. At all other times it may have any level and change, which means nothing
- `/SELECT` doesn't change from 20 us before a step pulse until 20 us after it; it stays at each level for at least 50 us
- it makes no step inwards on track 76

A step outwards on track 0 changes nothing: the head stays on track 0, and the next step inwards leads to track 1.

`/TRACK00` has its new level at the latest 5 ms after the fall of `/STEP`, and changes once, without going back and forth. If a step neither leaves nor reaches track 0, `/TRACK00` doesn't move.

## Index

The first index pulse after the command `insert` falls 40 to 60 ms after the command is done. From then on `/INDEX` falls every 166.7 ms (360 turns a minute); 163.3 to 170.0 ms are allowed from each fall to the next. The pulse is low for 1.2 to
2.2 ms (1.7 ms nominal). There are no other pulses.

## Read data

**Bits.** The recording is FM. A bit cell lasts 4 us. It begins with a clock pulse, and 2 us later, in its middle, there is a data pulse if the bit is 1 and none if it is 0. Each byte goes out with its most significant bit first. In ordinary
bytes all eight clock pulses are there (clock pattern FF). In the address marks some are left out: the clock pattern says which, most significant bit first as well.

| Mark | Data | Clock | pulses, as pairs (clock, data), from the first bit to the last |
|---|---|---|---|
| index mark | FC | D7 | `11 11 01 11 01 11 10 10` |
| ID mark | FE | C7 | `11 11 01 01 01 11 11 10` |
| data mark | FB | C7 | `11 11 01 01 01 10 11 11` |
| data mark of a deleted sector | F8 | C7 | `11 11 01 01 01 10 10 10` |
| (an ordinary byte, A1) | A1 | FF | `11 10 11 10 10 10 10 11` |

**Limits.** A pulse is low for 150 to 250 ns (200 ns nominal). From the fall of a pulse to the fall of the next there are 2 us +- 0.4 us or 4 us +- 0.4 us, according to the bits. Over 1000 cells or more the average cell lasts 3.92 to 4.08 us.

**The track.** After each fall of `/INDEX` the same track goes out from its beginning, without a pause between the bytes:

| Bytes | Value |
|---|---|
| 40 | FF |
| 6 | 00 |
| 1 | index mark FC (clock D7) |
| 26 | FF |
| *for each of the sectors 1, 2, 3, in this order:* | |
| 6 | 00 |
| 1 | ID mark FE (clock C7) |
| 4 | track number (0 to 76), side 00, sector number (01 to 03), length code 00 (= 128 bytes) |
| 2 | CRC of the ID |
| 11 | FF |
| 6 | 00 |
| 1 | data mark FB, or F8 if the sector is marked as deleted (clock C7) |
| 128 | the data |
| 2 | CRC of the data |
| 27 | FF |
| *after sector 3:* | |
| as many as needed | FF until the next index (about 4572 bytes) |

**Place.** The first pulse of the index mark falls 1472 us +- 100 us after the fall of `/INDEX` (46 bytes of 32 us), in every turn. The end of one turn's FF and the beginning of the next turn's track need not fit together: from 100 us before the
fall of `/INDEX` until 100 us after it, the pulses on `/READDATA` are not looked at. So there may also be up to three bytes more or less than 40 in the first gap, as the place of the index mark requires.

**CRC.** Two bytes, the high one first. Polynomial x^16 + x^12 + x^5 + 1 (1021 hex), start value FFFF, most significant bit first, nothing reversed or inverted at the end. It covers the mark (FE, FB or F8: its data bits, not the clock) and everything
after it up to the CRC.

- ID of track 3, sector 2: `FE 03 00 02 00` gives CRC `1C4C`, so the bytes `1C 4C` follow.
- Data of a sector with 128 bytes E5: `FB` and 128 times `E5` gives CRC `5D30`; with `F8` in place of `FB` it is `063D`.

**When it has to be right.** While the drive is selected, `/READDATA` has to carry the track on which the head is, except

- before the first index after `insert`,
- during the first 35 ms after the fall of `/SELECT` (the head comes down), and
- from the fall of each `/STEP` pulse until 16 ms after its rise (8 ms step, 8 ms settling).

In these times `/READDATA` may do anything. Afterwards it has to be right at once, also in the middle of a turn: what goes out then is what the turning disk has at this place. For example, if the 35 ms end 10 ms after an index, then sector 2's data of the
present track are going past, and sector 3 follows at its usual time.

## Host commands

| Command | Arguments | Result |
|---|---|---|
| `write_sector` | `track` (0 to 76), `sector` (1 to 3), `data` (list of 128 numbers from 0 to 255), `deleted` (0 or 1) | none |
| `insert` | `track` (0 to 76) | none |

`write_sector` gives a sector its contents. A later one for the same sector replaces data and deleted mark. A sector that never got any contents has 128 bytes E5 and the mark FB. The command comes before `insert`, and also after it, but only
while `/SELECT` is high and no step pulse is under way. New contents have to go out the next time the drive is selected. Sectors of at most four different tracks get contents, in any order; the head may be on other tracks as well.

`insert` puts the disk in and the head on this track. It comes exactly once; `/SELECT` is high from the start until at least 20 us after it is done.

Each command has to be done within 3 ms. After a command the controller waits at least 20 us before it pulls `/SELECT` low, and no command comes while `/SELECT` is low.
