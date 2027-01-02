# Diary

Times are UTC, 2027-01-02.

- 09:43 start. Read PROMPT, TASK, BENCH, `docs/first-program.md`, `registers.md`, `architecture.md`, `not-today.md`, `protocols.md`, `info.md`, `extensions.md`, the two
  assemblers, `regs.py`, `examples/README.md` and `examples/i2c-target`. Also read `bench.py` as text, for the interface (how `args` arrive, when the clock stands still). I did not open `chip.so`.
- Design. The protocol is a handshake with limits of 50 us, 3000 clocks, and the chip's byte-engine does an instruction in about 5. So everything is one sequential program
  in the byte-engine, and no bit-engine runs at all. Advantage: one place that knows the time since the last change, and giving up is a branch.
  - Reading the wires: guards of engines 2 and 3 with LEVEL 0; their bit ACTIVE is "the pin is low". These engines drive nothing, so the guards disturb nobody.
  - Driving the wires: a write to PC of (halted) engine 0 sets its lanes, which are open drain.
  - 100 ms: TIMER is set to 0 at each step, and every waiting loop counts its turns; 92 turns of 65536 clocks are 100.5 ms.
  - The host computes the sum and writes 13 words in one SPI access. It does nothing else.
- First version written in one go, with `mytest.py`.

## Mistakes that cost time

1. `branch out of range`, three times: branches reach 127 words, the program has about 250. `jal` with a register that isn't needed serves as a far jump.
2. `rxbyte` shifted bits in from the top without clearing the register first. After a DATA packet `shli r4, 8` had left bits in the upper half, and they slid into the
   next packet's machine ID, which then was "not for me". The first run of my test found it (version exchange with another machine's packet in between). One line.
3. My judge: in the scenario "both wires fall at once" it is open whether the chip pulls, and I allowed for that once per run instead of once per hang.
4. Simulation is slow on this busy machine: 0.25 s of wire time cost 40 s of processor time and a few minutes by the clock. I shortened the scenarios.

## Testing the test

`reference.py` is the same calculator in Python. It passes, and with each of 13 planted mistakes (`FAULT=...`: gives up at 84 or 112 ms, acknowledges after 51 us, 3 us of pause, doesn't let go,
takes a held wire for a new bit, ignores the data of foreign packets, 8-bit sum, believes bytes 2 and 3 without data, answers ID 73h, a foreign packet ends the exchange, ACK before a repeated
DATA, keeps the exchange after a hang) the judge says FAIL, but for the last: the page lets no computer send a CTS or ERR after a hang, so that one can't be seen.

## Decisions where TASK.md leaves room

- ERR counts only after my DATA, CTS only after a request. Otherwise no answer. After a hang the exchange is forgotten, so these get no answer then.
- A hang in a packet whose machine ID was already known to be another one does not end the exchange ("It changes nothing"). If the ID wasn't complete, it does.
- Both wires pulled at the same moment: the chip takes it for a 0, pulls RING too (which is low already) and lets go after 100 ms.
- A DATA packet of length 0 (the page excludes it) would be read with its two bytes of sum.

## Where the manual made me guess, or was wrong

Nothing was wrong as far as I used it. Guessed, and the guesses held:

- No page says how the byte-engine can look at a pin. I found GUARD.ACTIVE ("the lanes are let go now") in the table of registers and supposed that it follows the pin all the time, and also when the engine is halted.
- "a write to bits 3:0 sets the four lane levels instead" (register PC): not said whether this works in a halted engine that has never run, and that the lanes then reach the pins without a start.
  `first-program.md` says the opposite: a pin needs "a start in G_CTRL".
- Which byte-engine instructions set the flags. "flags Z C N (LD and IN set Z and N too)" leaves open `shli`, `andi`, `mov`, `ldi`, `st`, `out`. I relied on shli, shri, andi, addi and sub, put a `cmpi` elsewhere,
  and put no instruction between `sub` and its `bcs`.
- Whether `cmpi` compares all 16 bits with a number of 8 bits. I took it so.
- Whether `andi` clears the upper byte. I took it so for bit 0, and for bit 9 of a guard I shifted it to the sign instead.
- TIMER: "rc, counts clocks". Not said that it runs without being started, goes on through 0xFFFF, or can be set by a write. All three are so.
- Times of `in`, `out` and branches without fetch ahead: only "5 clocks for a plain instruction". I measured the whole instead.
- The range of branches stands only in the encoding (8 bits); that `jal` is the way out is not mentioned.

## Results

- `run_all.sh` (16 scenarios, random contents), the finished program: 15 full rounds, every run right; the counts are in the answer. Before that single runs of some scenarios.
- Measured with the fastest computer: chip's step 2 after 0.6 to 2.2 us, step 3 after 0.7, step 4 after 0.8 to 0.9; both wires high for 10.3 to 10.7 us before its bits. It still follows a
  computer that leaves only 0.8 us between its bits (the page promises 2), not one with 0.5.
- Finished at about 11:40.
