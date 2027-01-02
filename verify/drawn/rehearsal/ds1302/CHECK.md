# Check of the DS1302 test

## Step 1, blind

Before writing `second.py` I read only PROMPT.md, TASK.md, BENCH.md and entry.json. One blemish: my first command
listed the folder recursively, so I saw the *names* of the files in `judge/` and `judge/wrong/` (such as
`bits_survive_ce.py`), though not what is in them. TASK.md states a rule for each of those names, and nothing in
`second.py` rests on them, but strictly the blindness covers the contents and not the file names.

Places where the page or BENCH.md left me guessing:

1. `w.edge` with a list of names: BENCH.md doesn't say whether a timeout gives `None` or `(None, None)`. I take both.
2. More than one data byte after a single-byte write, more than 31 in a RAM burst, more than 8 in a clock burst: the page
   says what the controller sends ("one byte follows"), so I read it as "doesn't happen"; `second.py` ignores the surplus.
3. Clock addresses 9 to 30: "the controller does not use" them. Ignored, no answer.
4. Is a write-protected byte judged by WP at its storing or at the start of the transfer? No difference is possible, since
   no transfer both changes WP and goes on to store.
5. The extra pulse at the end of a read: I leave `IO` alone.
6. Read answers are taken from the contents at the eighth falling edge; no difference is possible within a transfer.

Hash of the blind version:

f5ebfcafbb2d672edbc2f995780b664280088bf332788d12f1a88661536dde99  second-blind.py

## Step 2, the judge against `second.py`

First run, seed "practice", 40 runs: single bytes 40/40, bursts 40/40, write protect 40/40, not addressed and broken off 40/40, new contents from
the host 40/40, at the limits 40/40. No failure, so there was nothing to attribute. `second.py` was not changed afterwards (it is identical to `second-blind.py`).

## Step 3, findings

How it was looked at: by reading, and with programs of mine in /tmp/ds1302-checker/t (200 runs of each scenario for the first two, 40 for the third):
- a **monitor** in the chip's place that measures every limit that the page promises for the controller and the host;
- a **right device that uses every freedom**: any levels before 200 ns, bit at 199.9 or 200 ns, letting go at 0 to 70 ns, sampling 49.9 ns before or 69.9 ns after the edge, rubbish in the free low phase. Accepted 1200 of 1200;
- 30 more **wrong devices**.

Sources: the data sheet, in Analog Devices' text version and in the PDF copy at forums.parallax.com. Direct downloads are blocked here, so I read both through a web tool that answers questions about a page; I have not seen the raw text or the timing drawings.

1. **Judge wrong: the partner breaks the page's rule.** After `get_clock`/`get_ram` in the middle of "write protect" the next transfer began 0 ns after the host was done; the page promises at least 5 us. Seen by the monitor in 200 of 200 runs. Repaired.
2. **Rule not checked:** "Reads work regardless of WP" was never tried with a RAM burst read while WP is set; a device that refuses it passed 240 of 240 runs. Repaired.
3. **Page, unclear:** "the registers don't count" can be read as "don't matter". Repaired.
4. **Page, unclear:** nothing said whether the controller may send more bytes than named (my guess 2). It never does. Repaired.
5. Protocol facts (command byte, addresses, bit order, edges, bursts, WP with its exception for control, all ten 5 V limits): agree with the data sheet. No limit of the page is tighter than there.
6. Worked example: recomputed, right (CAh, CBh, 5Ah, 8th and 15th falling edge, 4Ah).
7. No demand of the judge was found that the page doesn't state, and no check that can never fail.
8. Leniency, left as it is: in a low phase in which no bit is due (after the whole answer, or cut short by CE), a device may begin to drive up to 70 ns after the edge that ends the phase, if it has let go by then. It harms nobody.
9. Scope: matches the role in entry.json. The page goes beyond the data sheet in one place: a command with bit 7 = 0 is ignored for reads as well, where the data sheet speaks only of writes. The role asks for that.

## Step 4, changes

| File | Change | Reason |
|---|---|---|
| judge/judge.py, `compare` | waits 5 to 15 us after the get commands | finding 1 |
| judge/judge.py, `write_protect` | a RAM burst read of 1 to 31 bytes while WP is set | finding 2 |
| judge/wrong/ram_burst_read_protected.py | new wrong device | shows that finding 2 is now caught |
| TASK.md | "don't count" became "don't count up" | finding 3 |
| TASK.md, Write | "never more than laid down here" added | finding 4 |

judge/reference.py and judge/check.py needed no change.

After that: `judge/reference.py`, `second.py` and `second-blind.py` 40 of 40 in every scenario; `judge/check.py` refuses 31 of 31 and says PASS; the monitor finds no breach in 1200 runs; the right device with every freedom passes 1200 of 1200; all 30 of my wrong devices are refused over 40 runs.

## Doubts that remain

- Some mistakes are met only in few runs. A device that is confused by a CE pulse without any SCLK failed 3 of 240 runs, all in "not addressed and broken off"; with the bench's default of 10 runs it would slip through about every second time. One that loses the 12-hour
  bit failed 7 of 240. Judge with 40 runs or more. I didn't force these cases, to change as little as needed.
- Left out on purpose (judge/SOURCES.md) though the data sheet has it: extra clocks are ignored after a write and send the data again after a read. A solution that passes need not do this.
- The judge was tested only with devices in Python. The chip's simulation isn't in this folder, so whether the chip can meet the 70 ns for letting go was not tried.
