# Sources, decisions, omissions

## Used

- Sensirion, *Datasheet SHT1x (SHT10, SHT11, SHT15)*, copy at https://courses.cs.tau.ac.il/0368-4166/docs/TelosB/SHT11.pdf, and its pages 6 and 7 at https://www.qdatasheet.com/pdf-html/190500/ETC/6page/SHT11.html and `.../7page/SHT15.html`:
  wires, transmission start, command, acknowledge, data ready, acknowledges of the bytes, connection reset, Table 3 (timing).
- Sensirion, *Datasheet SHT1x/SHT7x* v2.02 (older), https://archive.eol.ucar.edu/docs/isf/facilities/isff/tram/doc/sht75.pdf: the same points, for comparison.
- Sensirion, *CRC Checksum Calculation* (application note), https://mikrocontroller.net/attachment/147892/Sensirion_Humidity_SHT1x_SHT7x_CRC_Calculation_V1.pdf: polynomial, start value, bit reversal, examples.
- Sensirion, *Sample Code SHTxx* V2.07, https://home.mlab.cz/Designs/Measuring_instruments/AWS01A/pdf/Sensirion_Humidity_SHTxx_Sample_Code_V2.07.pdf: acknowledge after the checksum.
- `entry.json` for role, scope and speed.

How they were read: the sandbox could not download the files itself, so they were read through a web tool that answers questions about a page with summaries and short quotes. The figures were **not seen**, only described. The shape of the transmission start
and the count of reset clocks are stated in the text as well.

The worked example in TASK.md (05 09 31, register F5 FF 58, checksum 1A) was computed with `reference.py` and with the separate routine in `judge.py`, and agrees with the application note's example, as does its second one (start 80, bytes 07 01: ED, BC). `0xA5C` -> `0x41` is computed only.

## From the sources

- DATA valid at SCK's rising edge, stable while SCK is high; set-up at least 100 ns, hold at least 10 ns (Table 3; the old datasheet has 0).
- The sensor's bits are valid from TV after the falling edge until the next falling edge. TV is 250 ns typical; its maximum depends on pull-up and capacitance.
- 12-bit measurement: 80 ms, up to 30 % shorter, hence 56 to 80 ms. The controller must wait for data ready before it restarts SCK.
- Connection reset: 9 or more clocks with DATA high, then a transmission start.
- The CRC covers the command byte too. Its start value is the reversed low half of the status register, 0 by default. This controller never writes the register, so 0.

## Decided here

- **SCK 500 kHz** comes from `entry.json`; the datasheet only gives upper limits (1 MHz below 4.5 V; high and low at least 100 ns) and no lower one. Chosen: period 1800 to 2500 ns, high and low at least 700 ns.
- **TV at most 500 ns**, twice the typical value, as room for a slow pull-up. At least 200 ns are left to the earliest rising edge. Least delay 0, as the datasheet promises the old bit only until the falling edge.
- **Transmission start**: the sources give no times. 250 ns around each edge of DATA, 700 ns high and low as everywhere.
- **The checksum byte is not acknowledged.** The datasheet's text says that communication ends "after the acknowledge bit of the CRC data" and that each byte is acknowledged by a low level; its figure says "skip ACK to end transmission", and Sensirion's sample code
  reads the checksum with "noACK". Followed: the sample code.
- **Rest level of SCK low**, as in the datasheet's sequences and the sample code. The sources have no explicit rule.
- **No clocks beyond those described**, at most 64 in a reset, and the ninth clock of the command does not count among the nine. The sensor would bear more; a fixed number makes stray clocks visible.
- **Limits of waiting** (2 ms inside an exchange, 5 ms to and from the host): the interface is static and has none. They are wide for a program and let a silent chip fail soon. The 2 ms after "ready" also show whether the chip watches DATA or just waits 80 ms.
- **Wrong checksum**: only reported. The application note advises a soft reset and a new measurement; `entry.json` asks only for the report.
- The names `measure`, `"crc wrong"`, `"no acknowledge"`.

## Left out

- Temperature, status register, soft reset, heater, other resolutions, conversion to %RH: outside the role's text.
- A sensor that never gets ready, or that holds DATA low at the wrong time, e.g. stuck in the middle of a byte. TASK.md says that "ready" always comes.
- The 11 ms after power-up, and the advice to measure at most about once per second because of self-heating. The judge gives commands faster than that.
- Voltages, edge steepness, pull-up strength. Edges are ideal; the sensor's late changes stand for a slow rise.
- The sensor ignores nothing by itself: the partner stops at the first exchange that has the wrong form, and doesn't act out what a real sensor would do next.

## Files beyond those asked for

`right/limits.py` is a second correct controller that works at the limits of TASK.md, in steps of 8.33 ns and with a view 40 ns late. It tests fairness, and `check.py` runs it too.
