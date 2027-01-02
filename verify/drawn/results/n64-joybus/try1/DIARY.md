# Diary: N64 controller on Joybus

Started Jan 2 2027, 09:43 UTC. Solution, test and reference were written by about 09:50 and the first run on the chip was right in every scenario. The program was not changed after that. Ended about 10:40; nearly all of the
time after the first run was waiting for longer tests on a busy computer.

## The design
- Engine 0 does the whole wire, receiving and sending, on one open-drain lane (30 of 32 words). Tick 12 clocks = 0.2 us, so 1, 2, 3 and 4 us are 5, 10, 15 and 20 ticks.
- Receiving: level polling, not `wait fall`, because every wait for a falling edge needs a time limit: high for more than about 40 us means that the message is over. `y` counts pulses, and only the end of the ninth pushes the command.
- The byte-engine (24 instructions and 4 words of state) gets the command and writes 3, 4 or no bytes to the TX queue. The bit-engine sends until the queue is empty. For an unknown command nothing comes, and the engine is already back at rest.
- Sending: each pulse starts with the same low part; whether it is a bit or the stop bit is decided inside it, with both ways equally long.
- The host only writes the 4 bytes of state to the SRAM, in one burst.

## Decisions
- Command bytes other than 00, 01 and FF get no answer, 02 and 03 too. The length of the ninth pulse is not checked (the task rules other lengths out).
- Buttons bits 7 and 6 are sent as given, not masked.

## Tests
- `mytest.py` tried first against `reference.py` (20 runs of each of 8 scenarios, all right) and against ten wrong references (`BUG=...`), all of which it found.
- Chip: 10 and then 30 runs of each scenario (other seed), 320 in all, no failure. Answers start 1.85 to 2.05 us after the stop bit.
- Margins, by experiment: a 1 is read right up to 1.6 us low (limit 1.25) and a 0 from 2.2 us low (limit 2.75). 0.3 us pulses are missed, since the line is polled every 0.4 us; the page promises 0.75. Answer pulses are exactly 1, 3 and 2 us, bits exactly 4 us.

## What cost time
- A first long run (200 of each) did not finish in 40 minutes, because the computer was loaded by other work; I stopped it and ran 30 of each. It gave no result, neither good nor bad.
- No mistake in the program had to be searched for.

## Where the manual made me guess
1. Words shorter than 16 bits with the highest bit first: it is not said whether bits 7:0 or 15:8 of the word are sent (and where received bits end up). Guessed 7:0; right.
2. `jmp txempty`: not said whether it is true before the first PULL, or that it means the TSR and not the FIFO with TX_BITS counted (architecture.md says "TSR empty" in one table, registers.md nothing). Guessed: true after TX_BITS bits and after reset; right.
3. `"od"` alone or with `"oe"`: first-program.md writes `lane_cfg({0: {"od"}})`, registers.md calls bit 3 "output enable", and the example unseen/mine.py sets both, i2c-target only od. I set both.
4. Latency of `jmp pin`: 2 clocks of input sync are only given for WAIT. I left room for it after letting go of the line.
5. How a WAIT without `resync` gets back to the tick (next tick, or a whole one later) is not said; up to one tick of uncertainty in the start of the answer, which the limits allow.
6. Whether PUSH without AUTOPUSH also clears the bit count. I use `clr rx` before every message anyway.
7. No recipe for a time limit on a wait, the thing that this protocol needs most. The ps2-keyboard example shows a polling loop.

## Anything seen from outside
None of the folders or notes of other work were opened. At the start I read the first 140 lines of `bench.py` and a list of its function names, to see how it is used; that is the event kernel, not the chip's model. The session's
general instructions (lists of tools and skills) came along by themselves and say nothing on this task.
