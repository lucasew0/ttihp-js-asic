# Sources, decisions, and what is left out

## Used

The text of EN 13757-4 itself is not free and was not at hand. Application notes were read through a fetching tool that extracts text, not page by page. Where a point rests on memory it is said so.

| What | From |
|---|---|
| 100 kchip/s, preamble n x 01, sync 0000111101, 2 to 8 closing chips of the form 0101, high half of a byte first, 3-out-of-6 words of 1 to 4, CRC polynomial, blocks of 12 and 16 + 2 bytes, maker code | Silicon Labs AN451, https://www.silabs.com/documents/public/application-notes/AN451.pdf |
| Meter's rate 90 / 100 / 110 kchip/s, drift +-1 %, preamble n >= 19, L without itself and without CRCs, CRC start 0 and inverted | Texas Instruments SWRA234, https://ti.com/lit/swra234 ; the rate also in SWRA522, https://ti.com/lit/swra522 |
| Preamble, sync, closing chips, CRC start and inversion once more | Infineon TDA5340 WMBus note, https://www.infineon.com/dgdl/TDA5340_AN_WMBus_v1.0.pdf ; ST AN4772 (CRC) |
| All 16 words of the code, left chip first; CRC high byte first, a CRC of its own for each block | source of the receiver rtl-wmbus, https://github.com/xaelsouth/rtl-wmbus, `t1_c1_packet_decoder.h` (read, and compared by eye with the table here) |
| Maker low byte first; serial number low byte first, then version and type | source of wmbusmeters, https://github.com/wmbusmeters/wmbusmeters, `wmbus.cc` |
| Role and scope | `entry.json` |

The worked example is, **from memory**, the example telegram in the annex of EN 13757-4; no page with it was found. Its CRCs (4447h, 1E6Dh) were computed and agree with the remembered ones. C2B7h is the check value computed for
`123456789`.

## Where sources disagree

- Closing chips: AN451 and `entry.json` say 2 to 8 chips, SWRA234 as extracted says 2 to 4 pairs (4 to 8 chips), Infineon 1 <= n < 4 pairs. Taken: 2 to 8, the widest and the one in the scope.
- AN451 as extracted calls the minimum of the preamble "19 chips, n x (01), so 38 chips". Taken: 19 pairs.

## Decided here

- Rest level 1, chip 1 = high. The standard deals with frequencies on the air, not with a wire at rest.
- Closing chips begin with 0 (`01`), as in the notes.
- At most 40 pairs of preamble. The notes give no upper end for T1.
- How the +-1 % is measured (any two edges, against the telegram's own average) and the 0.5 us for single edges. The judge adds 50 ns to this and to the other times (5 ns to `T`), for the chip's steps of 8.33 ns.
- 5 ms until a telegram starts, 300 us of rest between two, 5 ms until the command is done. A real meter waits far longer between telegrams (OMS: 0.72 s in T modes); that would make runs too long and is the host's business here.
- A second command may come while a telegram is on the wire, and only one may wait.
- 1 to 48 data bytes, so a telegram has 15 to 66 bytes; about 2.3 to 9.9 ms. No telegram without data, although L = 9 is allowed in AN451.

## Left out

- Everything of the radio: frequency, deviation, power. The content of the data (CI field, records, encryption) is bytes as given by the host.
- Other C fields, frame format B, the modes S, C, N, R, and T2 with its answers.
- There is no partner that drives a wire, so no speed or pause of a partner can vary. What varies is the contents, the lengths and the moments of the commands.
- The judge doesn't look whether the chip releases `CHIP` at rest, as it reads 1 either way.
- `reference.py` draws rate, drift, jitter, preamble and closing chips from nearly the whole allowed range, to test the judge's fairness, but it isn't a second opinion: judge and reference have the same author. A planned run of the
  reference's chips through the decoder of rtl-wmbus did not take place, because the permission system of the session refused the command it was in.
