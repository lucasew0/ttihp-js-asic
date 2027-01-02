# Sources, decisions, gaps

## Used

The text of SAE J2716 itself is sold, and I had no access to it. So no clause of the standard was read; what the standard says is taken from documents of chip makers that quote it. I read them through a web tool that answers questions about a page, not page by page.

| Source | For |
|---|---|
| `entry.json` in this folder | scope, 3 us tick, low part of 5 ticks, CRC with the extra zero nibble, 20 %, 1/64, what has to be dropped |
| Texas Instruments SPRAB22, https://ti.com/lit/pdf/sprab22 (edition of 2008) | falling edge to falling edge, 12 + n, 56 ticks, 1/64 between successive calibration pulses, calibration pulses from 42 to 70 ticks (+- 25 %), CRC polynomial and start value |
| Wikipedia, https://en.wikipedia.org/wiki/SENT_(protocol) | structure, pulse lengths, low part |
| NXP KMA320 data sheet, https://nxp.com/docs/en/data-sheet/KMA320_A.pdf | format A.1/H.1 (two 12-bit values): the first with the high nibble first, **the second with the low nibble first**; CRC over the data nibbles only; the forms of 2008 and 2010; 0.1 us jitter of a pulse at 3 us per tick |
| Melexis MLX90372 data sheet, https://www.melexis.com/-/media/files/documents/datasheets/MLX90372-datasheet-melexis.pdf | the same nibble order |
| Infineon KP276 data sheet, https://www.mouser.com/datasheet/2/196/Infineon_KP276A1201_DataSheet_v01_02_EN-3363611.pdf | low part of more than 4 ticks, 0.1 us jitter, edges of up to 18 us; its second value is drawn with the low nibble first as well |
| Allegro AN296177, https://allegromicro.com/-/media/files/application-notes/an296177-crc-algorithms-in-sensor-communication.pdf?sc_lang=en | CRC results computed by others: nibbles 5 3 E 5 3 E give F, zeros give 5. The CRC here gives the same |
| Renesas app note, https://copperhilltech.com/content/Renesas_SENT_Communication_App_Note.pdf | CRC over the six data nibbles with a zero nibble at the end, low part of 5 ticks |
| Infineon AURIX documentation, https://documentation.infineon.com/aurixtc4xx/docs/hpa1539789103200 | what a receiver checks: +- 25 %, 1.5625 %, nibbles outside 0 to 15, number of nibbles |
| US patent 8645020, https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8645020 | calibration pulse 56 ticks +- 20 %; of two frames whose calibration pulses differ, one is rejected |

## Decided

- **Order of value 2**: low nibble first, as in format H.1. `entry.json` says only "two 12-bit values".
- **The calibration pulse before** (1/64) is the last one on the wire, good message or not. `entry.json` says "the one before"; receivers exist that compare with the last valid one. One pulse that is off therefore costs two messages, a lasting step one.
- **Room around 1/64**: up to 1.40 % has to pass, from 1.72 % on it has to be refused.
- **What is a calibration pulse**: 134.4 to 201.6 us, from 3 us +- 20 %. Lengths of 122.5 to 134.4 and 201.6 to 210 us are not sent; 210 us is the 70 ticks of SPRAB22. Anything else in its place is ignored, with the nibbles after it, and doesn't become "the one before".
- **A message is complete with the edge that ends its CRC**, and later pulses don't change it. Some receivers (an option of AURIX) wait for the next calibration pulse.
- **Jitter** 0.1 us per pulse (data sheets); bad nibble pulses are whole ticks, so rounding to the nearest tick is always right.
- **Low part** 4 to 6 ticks (nominal: 5): data sheets say more than 4, and slow rising edges make it look longer.
- **Pauses** of more than 210 us, as when a sensor starts anew. They are not the pause pulse of the 2010 edition, which the scope leaves out.
- **Host side**: `get_message`, 1 ms until a message is ready, 2 ms per command, 16 waiting messages.

## Left out

- Pause pulse, slow (serial) channel in the status nibble, other numbers of nibbles and formats, other nominal ticks than 3 us, SPC.
- Edge shapes and voltages; glitches; two nibbles melted into one by a lost edge, since the sum can look like a calibration pulse.
- Lengths in the gaps named above, half ticks, and more than 16 waiting messages (the sender pauses until the host has fetched them).
- The chip has no output in this protocol. So the judge's only timing measurements on the chip are the 1 ms until a message is ready and the 2 ms of a command; the limits of reception are tested by what the sender sends.
