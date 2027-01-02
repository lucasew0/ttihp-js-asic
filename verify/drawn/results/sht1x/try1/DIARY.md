# Diary: SHT1x controller

Started 2027-01-02 09:43 UTC.

## Decisions
- One bit-engine does the whole exchange. No byte-engine, no CRC unit: the host computes the checksum from the bytes that arrived.
- A word is nine bits, the ninth is what the chip does in the acknowledge clock. So command, acknowledge and data share one loop, and `in` reads every wire bit back.
- The host fills the queue with all four words while the engine is halted, then starts the engine. Nothing on the wires waits for the host. HALT means "done".
- Tick 8 clocks (133.3 ns), 15 ticks for a clock of SCK: 2000 ns, 7 low and 8 high.
- Connection reset with 12 clocks (9 to 64 allowed).
- `uo0` is SCK, `uio0` is DATA. The lane levels are written through PC before PINSEL, so that SCK is never high.

## What happened
- First program: 41 instructions on paper, 32 fit. Two tricks made it fit: nine-bit words, and telling the cases apart by what is left in the queue (`txavail` after a high ninth bit: no acknowledge; none left: checksum byte; `txempty` after a start: that was the one of the reset).
- The program did not need a change after the first run on the simulated chip. All failures of that run were mistakes of my judge: consecutive zeros are one long low on DATA, and the state at time 0 is not an edge.
- Third mistake of the judge, found with `reference.py`: with queued commands the next exchange may begin right after the result, and the judge missed its first edge.
- `reference.py` (the controller in Python) passes the judge; 23 deliberate mistakes (`MUT=...`) are each found; "reset 9" and "reset 64" are legal and pass.
- Time lost: simulating the measurement time is slow. One run of all scenarios took about 8 minutes, and one call ran into its time limit.

## Slips against the rules of the test
- I created an empty file `/tmp/show.py` and removed it at once, outside `/tmp/sht1x-programmer`. I had not looked whether a file of that name was there before; if so, it is lost.
- Output files of commands in the background were put by the tool into its own folder under /tmp. I did not open them.

## Where the manual made me guess
1. What the TX queue and `txempty` are after `undo tx`; that it works without HOLD is said for `undo rx` and then "the same for sending".
2. Whether a write of RUN|RESTART to a halted engine starts it at START, and whether queue, lane levels and flags outlive halt and start. They do in the simulation.
3. Words of nine bits with the highest first: which bit of the written word goes out first (bit 8), and where received bits stand (right-aligned).
4. The lane levels after reset are 1, so a push-pull wire that rests low needs the write to PC before PINSEL. This is only in a remark of the register table ("a write to bits 3:0 sets the four lane levels").
5. What y is after `jmp y--` with y = 0. I avoided the question.
6. Whether an `"od"` lane needs `"oe"` too. Only the example shows that it does not.
7. That a side-set on `undo` and `pull` acts in the same tick as on `nop`.

## Result
Final judge, 15 scenarios, 4 runs each with the seed "second": 60 of 60 runs right on the chip (`run2.log`). The Python reference: 150 of 150.
Measured on the wires: SCK high 1067 to 1333 ns and period 2000 to 2133 ns inside a byte and the reset; DATA changes at least 133 ns after an edge of SCK and 800 ns before the next.
From the ninth clock of one byte to the first of the next 2933 to 3733 ns, which the page allows (up to 2 ms).
Finished 10:49 UTC.
