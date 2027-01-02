# Sources, decisions, omissions

## Used

- **IEEE P1284 revision draft of 3 May 1999** (`https://pic.hallikainen.org/techref/io/parallel/1284/1284r-990503.pdf`), the nearest to the official standard that could be read. Only through a web reader that returns extracts in its own words, not the
  page itself. From it: the order of events in the four cycles (7.5.4: nWrite and byte, strobe (56, 62, 64, 67), nWait high (58), strobe high (59, 63), peripheral frees the lines (66), nWait low (60)); that the host may change byte and nWrite
  only after event 60; data setup T_D at least 0; the two EPP answer times, "short" 0 to 125 ns and "long" 0 to 10 us. The EPP figures (17 to 20) and Annex B, which tie times to events, were not in the extracts.
- `https://pic.hallikainen.org/techref/io/parallel/1284/eppmode.htm` (named in `entry.json`): wires, the seven phases of a write cycle, difference from EPP 1.7.
- SMSC FDC37B78x data sheet, page 93 (`https://www.qdatasheet.com/pdf-html/144003/SMSC/93page/FDC37B78X.html`), extract: the read sequence of EPP 1.9; nWRITE may change only when nWAIT is low again; watchdog of more than 10 us.
- Winbond W83877 data sheet, page 58 (`https://elcodis.com/parts/6146834/W83877_p58.html`) and `https://www.mikrocontroller.net/attachment/7236/epp.pdf`, extracts: EPP 1.9 waits for nWAIT low before a cycle; timeout after about 10 us.
- `entry.json` for the scope, `BENCH.md` and `bench.py` for the bench.

Not reached: the published standard (IEEE 1284-1994 and -2000; the copy found on the web gave no usable text) and the timing tables of the data sheets (the allowance for web pages ran out). The shell had no access to these sites.

## Sources disagree

- **How long a write byte is held.** `entry.json` says until nWAIT is high; the draft standard says until nWAIT is low again, and the SMSC sheet says the same of nWRITE. The task takes the standard, which is the stricter one.
- **Start of a cycle.** EPP 1.7 starts without a look at nWAIT, IEEE 1284 waits for low. The task takes IEEE 1284, as `entry.json` does.

## Decided here

- Setup of nWRITE and byte before the strobe: 0 ns (T_D), the same moment is allowed.
- The chip's longest answer to nWAIT, and its longest pause between cycles of one command: 10 us, taken from the standard's "long" EPP answer. That this time belongs to these events is my reading, not a quotation.
  The draft names no limit for the pause between two cycles (EPP idle): that one is a demand of this task, from the speed in `entry.json`, not of the protocol.
- The peripheral answers after 20 ns to 9.5 us, so that it stays clear of the 10 us timeout; read data are valid 50 ns before nWAIT rises (the standard's minimum seems to be 0), because the chip may see wires up to 40 ns late.
- Timeout 10 to 12 us, counted from the last edge of the strobe. Sources say only "more than 10 us", and the data sheets count from the start of the bus access. The same timeout holds for the wait for nWAIT low, before and after a cycle.
- A missing end of the last cycle is a timeout too, although the byte has passed. Bytes read before a timeout are not handed over. After a timeout there is no retry.
- Levels at rest: nWRITE high and the lines free between commands. The standard leaves it open; a real PC port may go on driving its last byte.
- The four host commands, blocks of 1 to 16 bytes, results, and 5 ms for a result.
- EPP has no check bits, so the worked example in TASK.md shows two cycles instead. Its table comes from a run of reference and judge with fixed answer times.

## Left out of the test

- Negotiation into EPP, termination, and every use of nRESET: the scope of the controller doesn't name them. nRESET must only stay high. PError, Select and nFault are not among the wires.
- A meaning of nINTR. The peripheral moves it at random, and the chip has to ignore it.
- Speed beyond the 10 us limits: a chip that needs several microseconds for a cycle passes, though a PC takes about 1 us.
- The moment of giving up when nWAIT is stuck high: only "not before 10 us" can be seen on the wires, and only after a cycle's strobe (by the result, and by nWRITE and the lines). When nWAIT is high from the start of a command, the test sees that no strobe
  falls, that nWRITE and the lines stay at rest, that the result is "timeout", and that it does not come before 10 us after the command was given; part of that time
  belongs to the host, so a chip that gives up somewhat early is not found.
- nWAIT that goes low while a command waits for its beginning: the peripheral can't know when the chip began to wait, so either outcome would be right. The task rules it out.
- A peripheral that answers after the chip has given up, answers between 9.5 and 10 us, glitches, slow edges, and everything electrical.
