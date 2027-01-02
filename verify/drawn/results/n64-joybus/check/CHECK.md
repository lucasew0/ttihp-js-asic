# Check of the test "Nintendo 64 controller (Joybus)", role: device

## Step 1: blind

Contamination: before reading anything but PROMPT.md, a recursive directory listing of this folder (`ls -laR`) printed the file
names in `judge/`, among them the names of the devices in `judge/wrong/` (such as `deaf_too_long.py`, `last_value.py`).
No file in `judge/` was opened before `second-blind.py` was finished. The names say roughly what the judge tests, so the
blind test is slightly weakened. Nothing from outside this folder was seen, except unrelated general text that the session starts
with (tool descriptions, one line of background about a "ranking"); none of it is about Joybus or this test.

Where the page left me guessing, and what I took:

- How to tell a 1 from a 0: no threshold is stated, but the limits (at most 1.25 us, at least 2.75 us) leave 2 us as the natural middle.
- When to forget an incomplete message: anywhere between 3.5 us and 100 us of high is allowed; taken 50 us.
- What an unfinished 9th pulse or a stop bit of wrong length would mean: the page says that the console keeps its limits, so the
  9th low pulse is taken as the stop bit without looking at its length.
- The stated period limit "falling edge to falling edge" together with the limits of the low part: taken as independent limits.

448058c25de6492191b49562dcedbe9bc6ac5194d86153a0cbd5e348c9f57469  second-blind.py

## Step 2: first run of second-blind.py against the judge as delivered

`python bench.py judge/judge.py second.py --reference --runs 40`

| Scenario | Right |
|---|---|
| info | 40 of 40 |
| state | 40 of 40 |
| mixed | 40 of 40 |
| unknown command | 40 of 40 |
| incomplete byte | 40 of 40 |

No failure to explain. `second.py` was never changed afterwards; it is the same file as `second-blind.py`.

## Step 3: reading

Public sources, seen on 2027-01-02. The shell may not reach n64brew.dev or the Cornell page, so the wiki was read as extracts through
a web tool (a stored copy, without its pictures), as were consoleprotocols ("Nintendo 64 experiments") and BitBuilt. The Cornell page
was not read. joybus-pio's `n64_definitions.h` and `joybus.pio` were read directly.

Confirmed:

- Bits 0, 1 and the controller's stop bit last 4 us, the console's 3 us (wiki). The console's stop bit is 1 us low (consoleprotocols).
- The controller's stop bit is 2 us low: measured on the N64 by consoleprotocols, and 2.08 us on a GameCube controller by BitBuilt. This is a
  better source than the one `judge/SOURCES.md` relies on.
- 05 00 02 without a pak, the stick in two's complement (wiki); the order of the buttons (joybus-pio).
- No answer at all, not even a stop bit, to a command that is not supported (consoleprotocols).
- The worked example: every time, byte and bit was computed again and is right (35 us + 32 * 4 us = 163 us).
- 3.5 us as the longest high within a message follows from the limits (4.25 - 0.75).

Found:

1. **Judge, a rule of the page that it did not check.** The page says that the console's speed "may change from bit to bit" within the limits. The
   console strayed at most 0.1 us from its own speed within a run. Two devices that measure the speed once, in the first bits of a message, and rely
   on it afterwards passed 40 of 40 in every scenario.
2. **Judge, it broke a promise of the page.** The page promises 100.2 us of high before the first message too; the judge waited 100.0 to 200 us. About one run
   in 500 of those that begin with a message was too early. No failure was seen from it (6000 runs with a device that needs 100.04 us), but it was possible in principle.
3. **Page, facts about the real controller.** "L, R and Start together do nothing special" and "nothing else happens" after FFh are rules of this task, but not true of a real
   controller (wiki). The page did not say so, and a reader who knows the protocol could take it for a mistake.

Looked for and not found:

- Demands that the page does not state. Every limit in the judge stands in the page.
- Checks that can never fail. Those without a device in `wrong/` were made to fail with devices of my own (endless answer, line stuck low, a pulse during the host command, a pulse at the start).
- Right devices that fail by chance: 2000 runs of each scenario with `second.py` and with `judge/reference.py`, before and after the repair, all right. A device that forgets only after 100.1 us passes too.
- A partner that breaks the limits: times are clamped to them.
- Scope: as `entry.json` says for `device`. 02h and 03h are never sent, which the page states.

## Step 4: changes

| File | Change | Reason |
|---|---|---|
| `judge/judge.py` | `jitter` is chosen from 0, 30, 100 **and 500** ns (still clamped to the limits), and the comment says so | finding 1 |
| `judge/judge.py` | `begin` waits `READY + ROOM` (100.2 us) at least, not `READY` | finding 2 |
| `judge/wrong/learns_speed_once.py`, `judge/wrong/learns_low_once.py` | new; the old judge accepted both | finding 1 |
| `TASK.md` | at FFh and at L + R + Start: "here", and what a real controller does instead. No demand changed | finding 3 |

`judge/reference.py`, `judge/check.py`, `judge/SOURCES.md`, `bench.py` and `second.py` are unchanged.

After the changes: `second.py` and `judge/reference.py` 40 of 40 in every scenario; `judge/check.py` refuses 33 of 33 wrong devices (with two seeds).

## Doubts that remain

- The tolerances (0.25 us) and the window for the answer (1.5 to 10 us) are decisions of the test; no source gives any. Real devices lie well inside where they were measured,
  but a real console may accept more or, for the 10 us, less.
- joybus-pio, which works with real consoles, sends a stop bit of 1 us low. This test refuses that. The page states it clearly, so it is fair, but stricter than practice.
- That bit 7 of byte 1 is the reset bit is from general knowledge; the wiki's text names the bit, but its position is in a picture that could not be seen.
- Everything was run with Python devices. The simulated chip itself was not tried: its sources are outside this folder.
