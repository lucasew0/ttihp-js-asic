# Diary

- Sat Jan 2 07:32 UTC 2027: started. Read TASK, BENCH, bench.py (as the harness), docs, examples spi-target/swd/jtag/i2c-target, sw.
- Plan: engine 0 receives all bytes for the byte-engine; engine 1 answers reads, first word by a feeder lookup.
  The problem: IO has to be let go at two events (SCLK rises, CE falls), each within 70 ns = 4.2 clocks, and a guard watches one pin only.
  First experiments: how fast can a program let go, and can a program let go of a push-pull lane at all?
- 07:36: measured with small programs (times from pin to pin, random phase):
  `wait` then `out` on an open-drain lane lets go after 50 to 67 ns; `wait ... side` 33 to 50; a guard 25 to 42. `out reflex` without a hit
  on a push-pull lane does not let go (registers.md says "release": it means level 1). So only a guard can let go of a driven 1, and it has one pin.
  Way out: a gate signal on uo0, looped back inside the chip. Engine 1 makes it (side-set at SCLK edges) and engine 1's own guard on CE "lets go" of uo0,
  which then shows 1. Engine 2 drives IO with a guard on uo0. SCLK rises to IO free: 50 to 67 ns. CE falls to IO free: 42 to 58 ns.
- Reads: command bits (without the R/W bit, RAM bit taken twice) are the place of a feeder lookup; the following channel sends the burst. Writes: engine 3 and the byte-engine.
- 07:39: mytest.py with myreference.py: 20 of 20 in each scenario; 9 planted mistakes all noticed.
- 07:39: first run of the chip: everything right except single-byte writes to clock registers. `cmpi r5, 9` / `bcs`: I took carry for "no borrow" (as on ARM);
  it is the borrow. The manual says only "flags Z C N". Cost: about two minutes.
- 07:40 to 07:48: 1,800 runs with new random numbers, 200 of each of 9 scenarios: all right.
- 07:48: measured in 54 more runs, without idle levels from the judge: SCLK rises to IO free 50.0 to 66.7 ns (limit 70), CE falls to IO free 41.7 to 58.3 (limit 70),
  SCLK falls to driving 50.0 to 66.7, to the last change 100.0 at most (limit 200).
- Sizes: gate 17, answer 8, write 16 instructions; engine 0 unused; byte-engine 102 words. Handed in.

## Decisions
- Single reads and bursts come from a table of 256 words that the feeder looks up; the byte-engine only stores what is written. get_* read the table directly.
- Writes to clock addresses 9 to 30 (never used, says TASK.md) are ignored.
- After the last bit of an answer a further pulse brings a meaningless bit, which TASK.md allows.

## Where the manual made me guess
1. How a program lets go of a push-pull pin. "reflex (hit ? value : release)" sounds like it; on an "oe" lane release is level 1 and the pin stays driven. Nothing says
   that only a guard can do it, nor what to do with two reasons to let go (guards watch one pin each). What a uo pin shows while its guard is active (it is 1) is not said;
   the loop uo -> guard of another engine, and its time (1 clock), had to be measured.
2. Latency from pin to pin. Given: "2 clocks of input sync". Measured: `wait` + `out` 3 to 4 clocks, `wait ... side` 2 to 3. That the side-set of a `wait` takes effect
   when the wait ends, not when it begins, is not written.
3. `cmpi` and the carry: set means smaller (borrow). Guessed wrong.
4. Feeder lookup: no example of its settings. Not clear: whether TO_MEMORY has to be set (I left it 0), whether LEFT counts the first word ("LEFT in all"; I ask for one
   word more than needed), whether the word put into the ring wraps for the following channel too (it does), whether channel 1 needs settings of its own (no).
5. Autopull: whether the next word is fetched by the `out` or ahead of it, and whether `undo tx` then leaves the shift register empty. Assumed lazy and empty; the tests agree.
6. Guard with RESTART: whether the engine is held while the level lasts or started once. Programs here work either way (first instruction sets the gate, then waits for CE).
7. `inv_out` has no effect on an open-drain lane. Not written.
