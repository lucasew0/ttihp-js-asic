# Check of floppy-sa800, role device

## Step 1, blind

**Contamination.** The first command listed the folder recursively, so the *file names* in `judge/` were seen before `second.py` was written,
among them the names of the wrong devices (`track_of_the_start.py`, `gap_one_short.py`, ...), which hint at what the judge looks for. No file in `judge/`
was opened, nor `bench.py`. `second.py` was written from the page; nothing in it was chosen because of those names.

`second.py` was tried with a small smoke judge of my own (in /tmp, one scenario: outputs, one step, index period, first bytes) so that the first real run would not
measure a typing error. It ran the first time and was not changed.

Places where the page left me guessing, and the reading taken:

1. Names of the wires for the program: `/SELECT` etc. with the slash, as in the table.
2. `/DIR` is sampled at the fall of `/STEP`. The page says only that it is steady from before the fall until after the rise, so any moment in between will do.
3. Whether `/READDATA` may carry pulses between `insert` and the first index: "may do anything", so nothing is sent.
4. `/INDEX` between `insert` and the first fall: high ("There are no other pulses").
5. "Each command has to be done within 3 ms" and "the first index falls 40 to 60 ms after the command is done": counted from the return of `do`.
6. "about 4571 bytes" of FF after sector 3: 166.7 ms are 5209.4 bytes, less 637 makes 4572.4. Harmless ("as many as needed").
7. A selection that begins in the middle of a read pulse's place: the first pulse sent is the next whole one (the 35 ms cover it anyway).

Worked numbers of the page computed again: the three CRCs (1C4C, 5D30, 063D), all rows of the mark table, 1472 us = 46 bytes, and "10 ms after an index sector 2's data go past" (9.344 to 13.440 ms) are right.

Hash of the blind version:

bbe310a5196b446bcd07e99364579b0413ae9869a7e2674a1dc6ce566a8ed5f7  second-blind.py

## Step 2, the judge against `second.py`

| Scenario | `second-blind.py`, first run, original judge | repaired judge |
|---|---|---|
| read a track | 40 of 40 | 40 of 40 |
| a full turn | 40 of 40 | 40 of 40 |
| step and read | 40 of 40 | 40 of 40 |
| track zero | 40 of 40 | 40 of 40 |
| another drive | 40 of 40 | 40 of 40 |
| new contents | 40 of 40 | 40 of 40 |

No failure, so nothing to assign. `second.py` was never changed; it is still equal to `second-blind.py`.

## Step 3, findings

Sources, all read through a fetch tool that summarises (direct download is blocked here): the SA800/801 OEM manual (hxc2001.com and retrocmp.de), the SA800/801 service manual of Mar 1982 (bitsavers mirror, first 100000 characters),
PERTEC note 75607 and page 60 of the Graf FLO3 manual for the IBM 3740 layout.

1. **The partner broke the protocol when it reversed.** The manual wants an *additional* 8 ms when the direction changes; page and partner had 8 ms in all.
2. **Steps 7.81 ms apart.** The partner kept 8 ms from fall to fall with pulses of 10 to 200 us. The drive moves at the rise (trailing edge), and the rises were only 7.81 ms apart (measured over 900 runs).
3. **16 ms counted from the wrong edge.** The head starts at the rise, so a drive that takes exactly 8 + 8 ms was up to 0.2 ms too late for the page. Tighter than the standard.
4. **+- 0.2 us between two pulses is tighter than the manual,** which allows the edge of a pulse +- 400 ns (case A) or +- 200 ns (case B) from its place.
5. **A rule that was hardly checked:** "right at once, also in the middle of a turn". After a selection the 35 ms always ended before the first index or in the long FF gap. A drive that sends FF until the next index passed 240 of 240 runs.
6. **A rule that was not checked:** the average "over 1000 cells or more" was taken only over a whole window.
7. **A right drive could fail by chance** (by reading; not seen in a run): a pulse that begins less than 250 ns before the free time around an index may be cut short by the new turn, and was judged for its width.
8. **A right drive with uneven speed could fail** (by reading; became reachable with the repair of 5): the place in the track was computed from the average cell of the *window*, not from the page's limits.
9. The pause with `/SELECT` high could be 40 us in "new contents" (20 + a fast host + 20); the page promises 50 us.
10. "about 4571 bytes": 5209.4 - 637 = 4572.4. All other worked numbers are right.

Found right: wires and levels, direction, mark and clock patterns, gaps, CRCs, 1.2 to 2.2 ms index pulse, 166.7 ms +- 2 %, 200 ns pulses, 35 ms. No demand of the judge is missing from the page. Every check can fail (the one for a `/TRACK00` that bounces had
no wrong device; it has one now). The scope agrees with `entry.json`. The page has no hint of a list of scenarios.

## Step 4, changes

`TASK.md`
- step distance: at least 8 ms, and 16 ms if the direction changes, both from fall to fall and from rise to rise (1, 2)
- `/READDATA` is free from the fall of a step pulse until 16 ms after its rise (3)
- distance of pulses 2 or 4 us +- 0.4 us (4)
- 4572 bytes (10)

`judge/judge.py`
- `step()`: the next step counts from the rise, and has 8 ms more if the direction changes (1, 2); the rises are remembered, and the free time ends 16 ms after them (3)
- `NEAR`, `FAR` and their messages: +- 0.4 us (4). The rounding allowance of the average cell is 1 ns in place of 0.5, as +- 0.4 us at both ends of 1000 cells makes 0.8 ns
- "new contents": in 7 of 10 runs the drive is selected so that the 35 ms end among the sectors of the next turn (5)
- the average cell is checked for each piece of 1000 cells as well (6)
- the last 250 ns before a free time are not judged (7)
- the place in the track may be anything that the limits for the index mark and for the cell allow together (8)
- "new contents": `/SELECT` stays high for at least 50 us (9)

`judge/wrong/`: new are `waits_for_index.py` (5), `cells_uneven.py` (6), `track00_bounces.py`.
`judge/SOURCES.md`: what is now known from the manual, and the changed limits. This file is not in the list of step 4; it would have been wrong otherwise.
`judge/reference.py`, `judge/check.py`, `bench.py`: unchanged.

## Results at the end

- `judge/reference.py` and `second.py`: 40 of 40 in every scenario.
- `judge/check.py`: ALL RIGHT, all 36 wrong devices refused.
- A right drive at the limits (made in /tmp: steps at the rise, silent in the free times after selection and steps, pulses 151 or 249 ns, +- 160 ns jitter, speed changing by 3.5 %): 200 of 200 in every scenario. Earlier versions of it were refused, rightly: their
  jitter and speed error together, or their `/TRACK00`, were outside the page.
- `waits_for_index.py`: 240 of 240 accepted by the original judge; 16 of 40 in "new contents" by the repaired one.

## Doubts that remain

- The chip itself was not run, only devices in Python.
- The manual's figures were not legible. 10 to 200 us for the step pulse is unconfirmed, and so is which pulses have +- 400 and which +- 200 ns; if both errors add up, real distances vary by more than +- 0.4 us.
- The page keeps `/DIR` steady during the whole pulse. The manual only wants 1 us before the rise, so a chip that reads `/DIR` at the fall passes here and could fail with a controller that uses this. Left, because it is a stated decision and the partner breaks no rule.
- Since change 8 a stream that resumes in the middle of a turn may be up to about 0.1 ms + 2 % of the time since the index mark off its place before it is refused.
- ECMA-54 itself was not read. 40 to 60 ms to the first index, 5 us gating, 5 ms for `/TRACK00` and +- 100 us for the index mark are decisions of the page. The real `/READY` waits for two index holes; `SOURCES.md` says that this is left out.
- The blind step saw the file names in `judge/` (see above).
