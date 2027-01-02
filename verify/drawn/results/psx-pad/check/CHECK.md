# Check of the test psx-pad (device)

## Seen before the blind step

- My first listing of the folder (`find . -type f`) showed the file names in `judge/`, also those of `judge/wrong/` (such as `torn_value.py`, `ack_late.py`, `address_seven_bits.py`). They hint at what the judge looks for. No file in `judge/` was opened before `second-blind.py` was frozen.
- The message that started me carried general notes of another session (no facts about this test, this protocol or the judge), and lists of tools. No memory, notes, connector or artifact was read.

## Places where the page (or BENCH.md) leaves a guess, and the reading taken

1. More than five bytes after a good `01h 42h`: the page says five follow, not what the pad does if more come. Taken: silent until `ATT` has gone high and low.
2. `DAT` after byte 5: "may keep the last bit or be let go". Taken: keep it until `ATT` rises.
3. Unknown second byte: `DAT` must go "10 µs after its last rising edge at the latest", but the last bit must be kept for 1 µs. Taken: let go after 2 µs.
4. First byte of an exchange with `ATT` already low at the start of a run: not said. Taken: as if it had just fallen.
5. BENCH.md doesn't say what `edge` with a list gives after a timeout, nor if the timeout may be left out. Taken: always a very long timeout.
6. Which value is sent when a command ends during an exchange: either one is allowed. Taken: the one from the fall of `ATT`.

## sha256 of second-blind.py

7f50845a1f8096544179c447aaaab75c9967a5412c12da741aa2cd57daf46e95  second-blind.py

(`second.py` was never changed afterwards, so it is still the same file.)

## Step 2: first run of second-blind.py

`python bench.py judge/judge.py second.py --reference --runs 40`, with the judge as I found it:

| Scenario | Right |
|---|---|
| read the buttons | 40 of 40 |
| buttons that change | 40 of 40 |
| other addresses | 40 of 40 |
| unknown commands | 40 of 40 |
| traffic on the other port | 40 of 40 |
| exchanges cut off | 40 of 40 |

No failures, so nobody was wrong here. None of the guesses above is touched by the judge, except 3, which is right on the page's own numbers.

## Step 3: what I looked at

Sources: PSX-SPX (the address in `entry.json`, its kraptor copy and its copy on forge.chapril.org) and psxcont (nakardo.github.io). All were read through a web-fetch tool, that is, as extracts by a small model and not as whole text. The fetch budget ran out before I could
look at two more pages (israpps.github.io on memory cards, hackaday.io on BlueRetro). GitHub's raw copy of PSX-SPX gave 404.

- **Facts.** Confirmed by the sources: least significant bit first; out on the falling, in on the rising edge; clock high at rest, about 250 kHz; 01h, 42h, 41h, 5Ah; `DAT` let go in byte 1; `/ACK` at least 2 us low, within 100 us, overlooked in the first 2 to 3 us, none after the last byte; 0 = pressed; open drain.
  The order of the button bits agrees with psxcont (Select, Start, Up, Right, Down, Left; L2, R2, L1, R1, Triangle, Circle, Cross, Square).
- **Worked example.** Worked out again by hand: BFF7h, F7h, BFh and all bit rows are right.
- **Demands that the page doesn't state.** None found.
- **The partner.** I ran a device that also watches the partner (select time, clock phases, `CMD` timing, gaps, `/ATT` high time, quiet time round `/ATT`): 500 runs of each scenario, no breach. It does object when the select time or the gap after `/ACK` in the judge is made too short.
- **Right programs that fail by chance.** None found: 1500 runs of each scenario with `second.py` and with `reference.py`, and 500 runs with each of three devices that sit exactly on the limits (0 or 1 us for `DAT`, 3 or 100 us to `/ACK`, 2 or 20 us of `/ACK`, 1 or 10 us to let go). All were accepted.
- **Limit tighter than the protocol.** "Up to 20 more bytes may follow" a foreign address. Reading a memory card takes 140 bytes on the same select line. The judge sent 11 more at most. Repaired (1).
- **Rules of the page that the judge didn't check.** Three, each shown by a wrong device that the old judge accepted in 40 of 40 runs of every scenario. Repaired (2 to 4).
- **Checks that can never fail.** None found.
- **Scope.** As in `entry.json` for the role.

## Step 4: changes

`TASK.md`

1. Another address: "Up to 20 more bytes may follow" is now "Any number of bytes may follow in the same exchange (reading a memory card takes 140 in all)". Reason: 20 is no limit of the protocol.

`judge/judge.py`

1. "other addresses": in 30 % of the runs the first foreign exchange has 140 bytes, with short pauses (`quick`). The time limit of this scenario is 30 ms instead of 20 ms for that.
2. "other addresses": the last byte of a foreign exchange may be cut short by `/ATT` (`part`). Reason: the page says that the rise of `/ATT` ends the exchange "wherever it is", but this was tried only in exchanges with the pad.
3. "unknown commands": the same for the last byte after an unknown second byte.
4. "buttons that change": in 30 % of the steps the command is given 0 to 40 us before `/ATT` falls. Reason: the page forbids a mixture of two values also when the command is under way as the exchange begins, and the judge only ever gave it after the fall. If the command is done before the fall, only the new value is right; else
   the old or the new one. To make room, "during" went from 75 to 55 %, "between" from 25 to 15 %.
5. "traffic on the other port" uses the new function `part` for what it did already. No change in what it does.

`judge/wrong/`: four new devices, one for each new case: `ignores_64_bytes.py`, `bits_not_reset_foreign.py`, `bits_not_reset_unknown.py`, `torn_at_start.py`. The old judge accepted all four.

`judge/SOURCES.md`: the 140 bytes, and what PSX-SPX says about invalid commands.

Not changed: `judge/reference.py`, `judge/check.py`, `BENCH.md`, `entry.json`, `second.py`.

## At the end

- `second.py` and `judge/reference.py`: 40 of 40 in each of the six scenarios.
- `judge/check.py`: PASS, 36 of 36 wrong devices refused.

## Doubts that remain

- The chip itself was not simulated: its sources are not in this folder. Whether a program for it can pass is not shown.
- `torn_at_start.py` is refused in about a third of the runs of its scenario, `torn_value.py` in about 4 of 10, `release_late.py` and `deaf_after_exchange.py` in only a few runs of some scenarios. A verdict needs 10 runs or more.
- In an exchange that is cut off, button bits that were already read are checked for timing but not for value (known, in `SOURCES.md`). Left so: a pad can't know that it will be cut off.
- An `/ACK` that begins after the rise of `/ATT` and ends within 10 us is accepted. The page can be read either way; the judge takes the milder reading.
- The page doesn't say what the pad does if more than five bytes come after `01h 42h`. The judge never sends them.
- Numbers that no source gives, but which the page states openly: `/ACK` at most 20 us, `DAT` within 1 us, 10 us to let go. psxcont gives about 60 us as the limit for `/ACK`; 100 us follows PSX-SPX and `entry.json`.
- A real pad may send one more byte (FFh) after an unknown command, says PSX-SPX. The page asks for silence at once, as `entry.json` does.
