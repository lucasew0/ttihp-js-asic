# Check of the SGPIO controller test

## Step 1: blind

Seen from outside before the blind step: the first listing of this folder also showed the **names** of the files in `judge/` (among them the 35 names in `judge/wrong/`). Their contents were not opened before `second-blind.py` was frozen.
None of the names decided anything in `second.py`.

Places where the page left something to guess, and what I took:

1. `start` while SLOAD goes low: may SLOAD fall before `start` is done? Taken: yes, any time after the command is given.
2. The clocks before the first frame: do period, high, low and the setup/hold of SLOAD hold there too? "From its first falling edge on, in every clock" - taken: yes; only SDATAOUT is excused.
3. SDATAOUT at clock 0 of the first frame: setup and hold are asked from this clock on, so SDATAOUT may still change up to 200 before its falling edge. Taken: changed at the rising edge as everywhere.
4. "older contents" in the first two frames after `set_outputs`: new ones are also allowed there. Taken: new contents at the next frame that begins.
5. In the table `SLOAD` high in clock 11 and the "(11)" column of the example: the clock before the first frame is meant as well. No doubt in the result.

second-blind.py:
2f1840d79925f8227423fc8ee73fadb9e53f3c9b2f9d5961982280d68dee616e  second-blind.py

Also seen from outside, none of it used: two background lines of the session that started this one (about a "ranking", nothing on SGPIO); and lines that this computer's network proxy added to the output of my commands, naming web hosts that
other work here had tried to reach. The output of one of my commands was cut off, with a full copy outside this folder; I did not open that copy and ran the command again.

## Step 2: the first run

`python bench.py judge/judge.py second.py --reference --runs 40`, with second.py = second-blind.py: start 40/40, lamps 40/40, inputs 40/40, both 40/40, quiet 40/40. There was no failure to explain. `second.py` was not changed afterwards.
It draws its period (10,050 to 10,450), low time, lead of SLOAD (300 to 20,000) and the 5 to 24 zeros anew in each run, so this is more than one point of what the page allows.

## Step 3: judge, page and standard

The standard (SFF-8485 rev. 0.7, members.snia.org/document/dl/25923) was read through the web-fetch tool, which answers questions about the PDF; I did not see its figures with my own eyes.

**Page against the standard: no error found.**
- Period 10,000 min, high 4,400, low 4,700, setup 200, hold 4,400 (Table 5); open drain with pull-ups; change on rising, take on falling; SLOAD = 1 marks the last clock; at least five 0s before it; L0 should be 0 in the first stream;
  order activity, locate, error; 1 = lamp on; lamps off after 64 ms of ones: all as on the page.
- L0 in the same clock as the first bit of drive 0: clause 7.1 says that SLOAD, SDATAOUT and SDATAIN all restart in the clock after SLOAD = 1, and 7.3 puts L0 to L3 in the next four positions of SLOAD. The same clause allows a restart
  from the third bit of drive 3 on, which fits 12 clocks in all. The fetch tool once read a figure as "the bits of drive 0 come after L0 to L3", and said itself that no sentence states it. I hold that reading to be wrong.

**Worked example:** every cell, `set_outputs([1, 3, 4, 0], 6)` and `[1, 3, 0, 5]` worked out by hand; all right.

**Tighter than the standard, all stated on the page, left as they are:** period at most 10,500 (standard: 31.25 ms; the entry says 100 kHz), at most 24 zeros, first edge within 200 us, no SLOAD pulse at once after power on.

**Demands not on the page:** none found. **Partner:** it keeps the page's times, sends on the right clocks, and never touches the chip's wires. In 60 % of the runs it puts wrong levels on SDATAIN outside the promised time; a real backplane
would hardly do that, but the page announces it.

**Checks that can't fail:** in `verify`, "the first falling edge came ... after start was done" and "SCLOCK never fell" are doubles of the check in `Backplane.start`, which ends the run first. Harmless.

**Rules checked loosely:** a frame may have contents that were given while it was running (`c[0] <= end`). A device that changes inside a frame gets through a frame only if the bits already sent happen to be equal, and then the frame on the
wires does have the whole contents of one command. So nothing wrong is accepted. Nor is a clock that stops in the last 20 us of a run noticed.

**Extra devices, made from judge/reference.py in /tmp/sgpio-checker (not added to the test):**
- 19 wrong ones, 10 runs of each scenario, all refused: 25 zeros; first edge too late; SLOAD low 100 ns before the first falling edge, together with it, or not at all; L0 always 0; a stray 1 in clock 4 of SLOAD; SDATAIN taken 3,500 after
  the rising edge or 4,500 after the falling one; inputs mixed from two frames; inputs that stop being renewed after 30 frames; ones in place of `None`; old contents that come back once; contents a frame too late; start contents only from
  the second frame on; pattern ignored if the lamps stay the same; one clock in 300 too short or too long; short glitches of SDATAOUT in the hold time.
- 8 right ones at the limits, 40 runs of each scenario, all accepted: 24 zeros with 200 ns lead; the shortest low and the shortest high time; period 10,500; first edge 198 us after `start`; data changed 4,400 after or 200 before the falling
  edge; SDATAIN taken 4,390 after the falling edge or 4,205 after the rising one; SDATAOUT moving before the first frame; two frames with old contents; host commands that take up to 0.9 ms.

**Failing by chance:** second.py, judge/reference.py and two of the right devices above ran 200 times in each scenario with each of two other seeds (8,000 runs in all); every run was right.

## Step 4: changes

None to `TASK.md`, `judge/judge.py`, `judge/reference.py`, `judge/wrong/` or `judge/check.py`: I found nothing that needed a repair. The five places noted in step 1 are all covered by the words of the page on a second reading, and no reading
that the page allows is refused. The page gives no hint of a list of scenarios.

At the end: second.py and judge/reference.py 40 of 40 in every scenario; judge/check.py refuses 35 of 35 wrong devices and ends with PASS.

## Doubts that remain

- The position of L0 rests on the wording of 7.1 and 7.3, not on a look at the figure. Somebody with the PDF open should look at figures 6 to 8.
- No run with the real chip: its Verilog is not in this folder. So whether the chip can meet the page is not shown here; only the Python devices were run.
- `wrong/` has no device for four rules that the judge does check: more than 24 zeros, first edge too late, SLOAD too late before the first falling edge, old contents coming back. I tried all four by hand and they are refused; adding them
  would only guard against later changes of the judge.
- My devices and the judge's reference may share a misreading that the page itself suggests; the comparison with the standard is the only guard against that.
