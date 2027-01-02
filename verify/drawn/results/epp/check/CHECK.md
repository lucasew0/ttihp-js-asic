# Check of the EPP host test

## Step 1: places where the page leaves a guess (written before opening the judge)

- Between two cycles of one write command: may `nWRITE` and the lines go to rest, or must they stay? The page forbids neither; `second.py` simply keeps them until the next byte.
- "No answer": may `nWRITE` and the byte change in the same moment as the strobe rises? "Until the strobe rises" says yes; done so.
- The pause allowed between the command being given and the first strobe is not in the table (only "of the same command"); only the 5 ms for the result bound it.
- After "No beginning" or "No end" the wait is "at least 10 us" with no real maximum ("12 us are enough"); taken as 11 us.
- "No beginning" within a command (second cycle) cannot occur apart from "No end" of the cycle before; treated as that.
- The chip's answer times in `second.py` are random, up to 0, 0.1, 1 or 9.9 us in a run, all inside the table.

d9ad598fe1a47a1b5510d9333b30094076980bb0a2d2e3cc417abe6c71b26f0f  second-blind.py

(The line above is the sum of `second-blind.py`. Everything from here on was written after the judge had been opened.)

## Step 2: first run of `second-blind.py` against the judge as it was

block 40 of 40, address cycles 40 of 40, mixture 40 of 40, slow peripheral 40 of 40, no answer 40 of 40, stuck busy 40 of 40. No failure to explain.
`second.py` was never changed; it is still the same file as `second-blind.py`. With other seeds, 1000 runs of each scenario (judge as it was) and 800 (judge repaired) had no failure either, for `second.py` and `judge/reference.py`.

## Step 3: what I found

Sources read, all through a web reader that gives extracts, not the page itself: the two hallikainen.org pages (EPP page, P1284 draft of 1999), `mikrocontroller.net/attachment/7236/epp.pdf`,
SMSC FDC37B787 page 92 and FDC37M81 page 88 (elcodis.com). The published standard, its Annex B and a data sheet's timing table were not reached (the allowance for web pages ran out).

- **Facts.** Order of events, polarities, directions, byte and nWRITE held until nWAIT is low again, lines free in reads, start only when nWAIT is low, setup 0, timeout of about 10 us: agree with these sources.
- **Worked example.** Checked by hand: bits, hex and decimal values, order of the edges, and all times against the table. No error.
- **Partner.** Its answers lie in 20 ns to 9.5 us, data are valid 50 ns or more before nWAIT rises and stay until the strobe rises, lines are let go before nWAIT falls. No breach found.
- **Rule not checked (a):** "No beginning ... waits at least 10 us": a chip that reported a timeout at once passed.
- **Rule not checked (b):** step 1 before step 2 of a write: with nWAIT high at the start of a command, a chip could already drive nWRITE and the byte. The SMSC sheet too has the host wait for nWAIT low before it changes nWRITE. The page said it
  only through the order of the steps, and its paragraph "No beginning" spoke of the strobe alone.
- **Page silent, judge tolerant:** whether nWRITE and the byte may change between two cycles of one command. The judge allows both.
- **Tighter than the standard:** the chip's pause between two cycles of one command, at most 10 us. The draft names no limit for the idle phase. It is a demand of this test, stated on the page, and ten times looser than the "about 1 us per cycle" of `entry.json`. Kept;
  `SOURCES.md` now says openly where it comes from. The same holds, less surely, for the 10 us from nWAIT to the end of the strobe and for the upper end (12 us) of the timeout.
- **A check that cannot fail:** "strobe fell while nWAIT was high" in `cycle`: nWAIT is always low there. The fault is caught elsewhere ("fell again while nWAIT was still high", "no cycle was to come"; `start_while_busy` and `next_without_wait` are refused). Left.
- **Chance failures:** none found, in reading or in the runs above. The scenarios' time limits leave room for 5 ms in every command.
- **Scope:** the four cycles, block of 16 and back, timeout: as in `entry.json` for the controller. Nothing beyond it.

## Step 4: changes

1. `TASK.md`, "A write cycle": one sentence added: once nWAIT is low, nWRITE and byte may change or stay until the next strobe. Reason: the page left it open; the judge is unchanged here.
2. `TASK.md`, "No beginning": one sentence added: the wires stay at rest while the chip waits. Reason: (b), now said plainly because it is now checked.
3. `judge/judge.py`, `command`: if nWAIT is high for the whole command, the result may not come earlier than 10 us after the command was given (a), and nWRITE and AD0-AD7 may not move (b).
4. `judge/wrong/gives_up_at_once.py` and `judge/wrong/byte_before_ready.py`: new, for the two checks.
5. `judge/SOURCES.md`: origin of the 10 us pause; what the test sees when nWAIT is high from the start.

`judge/reference.py`, `judge/check.py` and `bench.py` are unchanged.

## Result

`judge/reference.py` and `second.py`: 40 of 40 in all six scenarios. `judge/check.py`: 33 of 33 wrong devices refused.

## Doubts that remain

- Check (a) is weak: the host's own delay counts as waiting. A chip that gives up somewhat before 10 us when nWAIT is high from the start is not found, and with the real chip, whose host is slow, hardly any is.
- The 10 us limits of the chip and the 12 us of the timeout rest on no quotation from the standard.
- The judge never sends two equal bytes side by side, so a chip that fails only on those would pass.
- The judge was run with Python devices only, never with the simulated chip (its sources are not in this folder).
