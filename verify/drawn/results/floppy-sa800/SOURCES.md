# Sources, decisions, gaps

## Used

- `entry.json`: wires, scope of the role, 200 ns read pulses, 360 rpm, 250 kbit/s, 8 ms step, 8 ms settling, 35 ms head load, all outputs high while `/SELECT` is high.
- PERTEC application note 75607, "Soft-Sector Formatting for PERTEC Flexible Disk Drives", Feb 1977 (bitsavers mirror at ftp.mirrorservice.org), read through a fetch tool that summarises: clock bit first in the cell, most significant bit first; marks
  FC/D7, FE/C7, FB/C7, F8/C7; gaps of 26, 11 and 27 bytes FF, each followed by 6 bytes 00; order of the ID bytes; CRC x^16+x^12+x^5+1, preset to ones, mark included; 200 ns read pulses. It gives the CRC 5D 30 for a data field of E5;
  the CRC routine here gives the same.
- Graf Elektronik FLO3 manual, page 60 (manualslib.de), the IBM 3740 table for FD179x controllers: 40 bytes FF and 6 bytes 00 before the index mark, and the same gaps after it.
- Shugart "SA800/801 Theory of Operations", Apr 1976 (same mirror, same tool, the text is a poor OCR): index pulse 1.7 +- 0.5 ms, open-collector outputs, one track per step pulse, read pulses 2 or 4 us apart, 360 rpm.

## Not available

- **The SA800/801 OEM manual named in `entry.json` was read only in the check, through a fetch tool that summarises; its timing figures are garbled there.** Its text gives: the head moves at the trailing edge of `/STEP`; `/DIR` changes at least 1 us
  before that edge; an additional 8 ms when the direction changes; 35 ms head load, 8 ms settling; 166.67 +- 3.33 ms; the leading edge of a read pulse +- 400 ns or +- 200 ns (two cases, A and B) from its nominal place. The width of a step pulse
  (10 to 200 us) is still from memory. The service manual (Mar 1982) gives 1.2 to 2.2 ms for the index pulse.
- **ECMA-54 was not read.** ecma-international.org is blocked for downloads here, and the fetch tool found no text in the PDF (a scan). NIST's FIPS 114, which adopts ISO 5654/2, gives no layout. The layout is from the two secondary sources above; the limits
  for cell length and pulse distance are decisions, not ECMA's.

## Decided here

- Three sectors per track, numbered 1 to 3, and FF up to the next index. The scope asks for at least three; the standard has 26.
- Kind `od` for the outputs: the drive's are open collector.
- 5 us for the outputs to follow `/SELECT`; 5 ms for `/TRACK00` to follow a step.
- `/DIR` is steady from before the pulse until after it, so that it doesn't matter at which edge a drive takes the step.
- 163.3 to 170.0 ms per turn and 3.92 to 4.08 us per cell (2 %); +- 0.4 us for the distance of two pulses (after the manual's +- 400 ns); 150 to 250 ns for a pulse.
- The index mark 1472 +- 100 us after the index, and 100 us on either side of the index in which the joint of the track may lie.
- When `/READDATA` begins to count: 35 ms after the selection, 16 ms after the rise of a step pulse, never before the first index. In the meantime anything is allowed.
- `/READY` is simply "selected and disk in"; the start-up of the motor is left out. The first index 40 to 60 ms after `insert` keeps a run short.
- E5 for sectors without contents, as on new disks.
- At most 3 ms for a host command, so that a run stays below 300 ms.

## The test leaves out

- Writing, write protect, disk change, in use, the separated data and clock lines, the hard-sectored SA801, a separate head load line, and other formats.
- Steps inwards on track 76; taking the disk out or a second `insert`; the time before `insert` with `/SELECT` low.
- More than two turns in a row, so a slow drift within the limits is not seen.
- What `/READDATA` does in the times in which TASK.md allows anything.
- Three scenarios take about 250 ms on the wires: a second index can't come sooner. The other three take about 80 ms.
