# Diary

- 09:44 UTC (first command 09:43): read PROMPT, TASK, BENCH, first-program, registers, architecture.
- Wrote mytest.py and reference.py (mutants). Two bugs of my own in the judge (attribute named like a method; repeated equal values in chip_drives counted as changes).
- 09:5x wrote data.bit, control.bit, solution.py in one go.
- 09:50 CONTAMINATION, by accident: to see why the first run was slow I ran ps with full command lines. It printed command lines of other sessions on this
  computer, with the whole solution of another protocol (SHT1x), pieces of a judge for an optical audio link and the first plan for a PSX pad. None is EPP. My solution (data.bit, control.bit, solution.py)
  was complete before that and had been started on the bench. I use nothing of what I saw and list no processes with arguments any more.
- The first full run did not end in 2 minutes: nothing wrong, the computer was busy with other work. First complete run: 88 of 88 right, no change to the programs needed.
- margins.py, measured at the wires: byte and nWRITE at least 216 ns before the strobe; nWAIT up to strobe up 183 to 233 ns; nWAIT down to next strobe 333 to 383 ns; timeout 11.05 us;
  lines let go 167 to 217 ns after the last nWAIT down; longest command (16 cycles, slowest peripheral) 0.73 ms of the 5 ms allowed.

## Design
- Engines 0, 1, 2 (same 15 words): three, three and two data lines; lane 3 listens to nWAIT. Engine 3 (27 words): strobes, nWRITE, nRESET, all time limits. No byte-engine.
- Push-pull lines are let go by a guard that listens to the nWRITE pin inside the chip. Feeder channels 0 to 2 bring and take the bytes, so the host is not needed during a command.
- Count, direction and strobe are numbers inside engine 3's program: the host writes the program anew before each command.

## Where the manual made me guess
1. No way is given to get a number from the host (a count) into X or Y: LD takes only an immediate or received bits. I rewrite the program. That a store may be written while its engine is halted is only implied.
2. Is a pin driven while its engine has never been started, or after HALT? "The pin does nothing" says it needs a start in G_CTRL; it doesn't: LANECFG and PINSEL are enough, and HALT keeps the level.
3. Where the bits of a word shorter than 8 end up in the RX FIFO (low end, with RX_LSB) is not said. I assumed it, and mask.
4. Whether CTRL = RUN + RESTART in one write starts a halted engine at START. It does.
5. Feeder channel: only an example for LOOK, none for a plain block, so CTRL was put together from the table of registers. Whether a stop in the middle leaves anything behind is not said; `undo tx rx` at the start of each program clears the queues.
6. A guard on a uo pin lets go only once that pin is high, so nWRITE has to be set up before the data lines are; the order is not mentioned.
- Second run with other random numbers: 440 of 440 right. Handed in 10:27 UTC, programs as first written. (Tracebacks of my judge's bugs also showed four lines of bench.py's scheduler, and I
  looked up the head of setup_engine there for its argument names.)
