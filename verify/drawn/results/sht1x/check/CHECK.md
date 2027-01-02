# Check of the SHT1x controller test

## Step 1, blind

**Seen too early.** The first listing of the folder was recursive, so the *names* of the files inside `judge/` (`SOURCES.md`, `check.py`, `right/limits.py` and the 31 names in `judge/wrong/`, such as `ready_too_early.py`) were seen before `second.py` was written. None of the files was opened. `second.py` uses nothing from the names, but the blindness is not perfect.

Places where the page left something open, and the reading taken:

1. *Inside the transmission start, SCK low between its two high times.* The 250 ns rows speak only of "while SCK is high". Taken: SCK low at least 700 ns, as everywhere. `second.py` has 1000 ns.
2. *SCK high in the transmission start.* The maximum of 1800 ns is for bytes and the reset only, so here only 700 ns at least and the 2 ms limit. Taken: 1000 ns.
3. *"SCK period from clock to clock of the connection reset", and the gap from the last reset clock to the transmission start.* Taken: the period does not bind the gap, the 2 ms does.
4. *Period between the ninth clock of one byte and the first of the next.* Taken: free between the low minimum and 2 ms; `second.py` goes on at 2000 ns.
5. *From ready to the first rising edge:* only a maximum (2 ms) is given, no minimum. Taken: a few hundred ns is enough.
6. *Upper four bits.* "Always 0"; what to do if not is not said. Taken: masked off after the checksum is right.
7. *"At rest" after the exchange.* The sensor lets go of DATA within 500 ns after the eighth bit of the checksum byte, so nothing is to be waited for.

The worked examples of the page were recomputed with the routine of `second.py`: 0xF5, 0xFF, 0x58 -> 0x1A, and 0x82 -> 0x41 are right.

45d22c6152056a8768407e16c6521050995ecc2d18a9a217032c07bff25c4b1e  second-blind.py

## Step 2, first run of `second-blind.py` against the judge as it came

`python3 bench.py judge/judge.py second.py --reference --runs 40`

| scenario | runs right |
|---|---|
| one measurement | 40 of 40 |
| two measurements | 40 of 40 |
| crc wrong | 40 of 40 |
| no acknowledge | 40 of 40 |
| sensor missing | **39 of 40** |

The one failure (run 29): "transmission start: SCK low before its rising edge: 651 ns, should be at least 700 ns".
**`second.py` is wrong**, not the page or the judge. It gave its result 500 ns after the last falling edge of the reset's transmission start; the next command was already waiting and the host was quick, so SCK was low for only 651 ns. The page says "SCK low, everywhere: at least 700 ns". Repaired in `second.py`: 1000 ns. `second-blind.py` is unchanged.

## Step 3, judge beside page and protocol

**Sources.** Compared with Sensirion's CRC application note (mikrocontroller.net), Sensirion's sample code V2.07 (home.mlab.cz) and Linux' driver `sht15.c` (android.googlesource.com). All were read through a web tool that gives summaries, not the text itself; direct downloads are blocked by the sandbox's network settings.
**The datasheet itself was not read**: the fetch of the copy named in `entry.json` was refused by the permission system, and I did not go for another copy. What only the datasheet can say (set-up 100 ns, hold 10 ns, 250 ns typical for "data valid", "up to 30 % shorter" measurement) therefore rests on `judge/SOURCES.md` and is not confirmed here.

Confirmed by these sources: command `0x05`, most significant bit first; order of edges in the transmission start; 9 clocks with DATA high, then a transmission start; DATA low = ready; acknowledge after the first and second byte, none after the checksum (sample code and Linux); polynomial, start value 0 by default, command byte included, result reversed; the example 05 09 31 -> 0x58 -> 0x1A.
All numbers of both worked examples were recomputed and are right.

Found:

1. *Rules of the page that the judge did not check.* DATA pulled low for a moment while SCK is low, and let go before SCK rises, was seen only in the eight data bits. It was accepted in the ninth clock of the command, in the ninth clock of the checksum byte, between the clocks of a connection reset, and at rest right before a transmission start. The page forbids all four ("leaves DATA alone", "never pulls DATA low", "while DATA stays high", "at rest nothing moves"). Shown with four devices: each passed every run.
2. *A demand that the page does not state.* "sensor missing" had a limit of 60 ms for up to four exchanges. A device that uses the times the page allows (5 ms to the first edge, 2 ms between edges, 5 ms to the result) needs about 36 ms for each, 145 ms in all. Such a device failed 20 of 20 runs. The other limits are long enough.
3. *Page and judge differ on the 2 ms.* The page limited the time "between two edges of SCK or DATA". The judge, outside the transmission start, measures from SCK edge to SCK edge. A device that moves DATA 1.5 ms after an edge and SCK 1.5 ms after that kept the page's words and was refused.
4. *Partner:* its bits, acknowledge, ready and checksum agree with the sources. It breaks no rule of the page.
5. *Chance:* no right device failed by chance. All randomly drawn sensor times lie inside the page's limits.
6. *Checks that can never fail:* none found.
7. *Scope:* as in `entry.json` for the controller, neither more nor less.
8. *Tighter than the standard, left as it is* because the page states it and `entry.json` sets 500 kHz: SCK period 1800 to 2500 ns, high and low at least 700 ns, 250 ns steps in the transmission start, at most 64 reset clocks, and the 2 ms and 5 ms limits. The interface is static and has no lower limit of speed; Linux uses 100 ns for SCK high and low.

## Step 4, changes

| file | change | reason |
|---|---|---|
| `judge/judge.py` | new `left_alone()`, used in `start()` (before every rising edge, so at rest and in the reset), in the command's ninth clock and in the checksum byte's ninth clock | finding 1 |
| `judge/judge.py` | limit of "sensor missing" 60 -> 160 ms | finding 2 |
| `TASK.md` | timing table, row of the 2 ms: from each edge of SCK to the next; inside a transmission start from each edge of SCK or DATA to the next | finding 3; the judge stays as it was |
| `judge/wrong/` | new: `reset_data_pulsed.py`, `command_acknowledge_pulsed.py`, `checksum_acknowledge_pulsed.py`, `data_pulsed_at_rest.py` | tests of the new checks |
| `second.py` | SCK stays low 1000 ns before the result is given | its own fault, step 2 |

`judge/reference.py`, `judge/right/limits.py`, `judge/check.py` and both copies of `bench.py` are unchanged.

## Result after the changes

- `second.py`, `judge/reference.py` and `judge/right/limits.py`: 40 of 40 in every scenario. With other random numbers: `second.py` 1000 of 1000, the other two 400 of 400, in every scenario.
- `judge/check.py`: PASS, 35 of 35 wrong devices refused (31 old, 4 new).
- `second-blind.py` as before: 40, 40, 40, 40, 39 of 40. Its fault is real and should be refused.
- The slowest device that the page allows now passes 20 of 20 in every scenario (before: 0 of 20 in "sensor missing").
- Nine further wrong devices (65 reset clocks, period 2530 ns, steps of 200 ns, low time of 690 ns, first edge, reading or result too late, a second try after a missing acknowledge, "ready" looked for after 300 ns) are refused.

## Doubts that remain

- The blindness has the small hole told at the top: file names in `judge/` were seen.
- The datasheet was not read here (see step 3).
- `SOURCES.md` reports that the datasheet's text speaks of an acknowledge after the checksum, while its figure leaves it out. The page says clearly which one it wants, and sample code and Linux agree with it.
- On a wrong checksum the application note wants a soft reset and a repetition. The page asks only for the report, as `entry.json` does.
- The judge was tested only with Python devices, not with the simulated chip: no solution for the chip is in this folder.
