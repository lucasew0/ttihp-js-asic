# Diary

- 2027-01-02 09:43 UTC: started. Read PROMPT, TASK, BENCH, first-program, registers, architecture, sw/, protocols.md, some examples.
- Worked example right at the first run of the first solution (edge.bit, pause.bit, sent.byte, solution.py).
- Wrote mytest.py and reference.py. The reference found two bugs in the *judge* (tick not set before the first calibration
  pulse; a clock jump could leave the range of calibration pulses).
- **Breach of the blind test, by accident.** To stop a run of mine that took too long I used `pgrep -af` and `pkill -f "bench.py mytest.py solution.py
  --runs 10 --jobs"`. (1) The listing showed command lines of other sessions: a folder `/home/user/p/epp` with files `data.bit`, `control.bit`
  and three names used in them (COUNT1, WRITE, STB), and that others run `bench.py mytest.py solution.py`. No program, nothing about SENT; nothing of it was used, no file there was opened.
  (2) The pattern was not limited to my own process, and the listing was cut at 10 lines. None of the ten lines shown fits the pattern, but if another session
  was running with exactly `--runs 10 --jobs`, I stopped it. I can't tell. Afterwards: only my own process ids, no more listings.

## Design

- Engine 0 (2 instructions): `wait fall`, `push`. The empty word wakes the byte-engine, which reads TIMER first thing, so the delay after an edge is constant.
- Engine 1 (7 instructions): raises IRQ after 514 us of high, because TIMER comes round every 1.092 ms and a pause of 1.092 ms + 168 us would else look like a calibration pulse.
- Byte-engine (111 instructions, 15 words of variables, 16 of CRC table: 142 words): sorts pulses, checks, writes good messages
  into a ring of 32 at 0x100 and then raises a count. The host reads the count and the message (2 reads, 1 write, < 0.1 ms) and keeps nothing itself.
- Decided: limits at 128.4 us and 205.8 us; rule 4 as 64 x |difference| > before, exact in clocks.

## Measured (an instrumented copy in /tmp/sent-programmer)

- Byte-engine busy at most 638 clocks after an edge; the next edge comes after 1,146 at the earliest (8 ticks of 2.4 us). Fetch ahead not needed.
- Length of a pulse right to about 1 clock, also while the host reads; rule 4 leaves 12 clocks.

## Judge

- Planted faults: 7 of 8 noticed at first. "28 ticks allowed" was not: the CRC hides it, except in the status nibble. New scenario `border`; now noticed.
- Message counter overflow (65,536) tried with a copy that starts at 65,528.

## Where the manual made me guess

- What the delay from an edge over `push` and `waitev` to an `in` is, and whether it is constant (host accesses!): nowhere. Measured.
- TIMER: "counts clocks", nothing about whether it always runs, or what its value is for. Its event lasts one clock, while first-program.md says "an event stays until its
  cause is gone"; whether a busy byte-engine misses it isn't said. So I left it alone and spent engine 1 on the long pauses.
- `push` with no bits received: not described. An example (ps2-keyboard) does it, so I did.
- `ld`/`st` offsets are signed 6 bits (only in the instruction table of architecture.md): direct addresses end at 31. And programs start at 0, so the variables have to lie behind a jump.
- Which byte-engine instructions set Z, N, C: "like a calculation" for `in` and `ld`; nothing about shifts, `ldi`, `out`, `mov`. I put a `cmpi` where I wasn't sure.
- How long an instruction takes: 5 clocks "plain"; memory reads and taken branches in the slow mode aren't given.

## Result

- First full run (8 runs each, with the judge before `border`) ran into my own time limit of 28 minutes and printed nothing: no evidence either way. The simulation is slow and the computer shared; then one scenario at a time.
- Chip, final program: 17 scenarios x 4 runs (seed beta), 68 of 68 right. Seed gamma: mixed 12/12, jumps 12/12, border 8/8, sixteen 8/8, stops 8/8;
  `pauses` with 12 runs hit my limit of 190 s, without a result (4 of 4 right with seed beta).
- The chip's program was never changed after its first version; all later work went into the judge and the measurements.
- Handed in 2027-01-02, about 11:00 UTC.
- Repeated with more time: pauses, seed delta, 8 of 8 right.
