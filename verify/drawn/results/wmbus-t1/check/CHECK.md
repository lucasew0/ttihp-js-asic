# Check of wmbus-t1 (role: sender)

## Step 1, blind: where the page leaves a guess

Disclosure: my first listing of the task folder was recursive, so before the blind step I saw the *file names* in `judge/wrong/`
(they name the mistakes the judge is meant to catch). I had opened nothing in `judge/`. `second.py` follows the page, but that step was not perfectly blind.

- "The end of" a telegram (5 ms limits for the next start and for the command's result): last edge, or the end of the last chip
  one chip later? Taken: the last edge, which the page names as the last thing visible. The two differ by about 10 us.
- "5 ms after its command was given": given = the moment the host calls it. Taken so.
- "a third is given only when the first telegram is over": taken as a promise of the caller; the device holds one telegram on the
  wire and one waiting.
- "two edges with k chips between them are k * T apart": taken as k = difference of chip positions of the edges.
- "1 % and another 0.5 us": taken as 1 % of k * T plus 0.5 us.

`second-blind.py` (sha256 below) uses the freedom of the page at random: rate, preamble length, closing pairs, delay, rest, small jitter.

414621bb3bbf9caff2359f408f1e91d9e51479a52015dcb7afef60240a91c8bf  second-blind.py

(The line above is the sha256 of `second-blind.py`, made before `judge/` was opened.)

## Step 2: first run of `second.py` (= `second-blind.py`) against the judge as delivered

| one telegram | block ends | close together | new reading | extremes |
|---|---|---|---|---|
| 40 of 40 | 40 of 40 | 40 of 40 | 40 of 40 | 40 of 40 |

No failure, so nothing to attribute. `second.py` was not changed afterwards.

## Step 3: findings

Compared with public material: the 3-out-of-6 table, the CRC table, start value, inversion and byte order in the source of rtl-wmbus; the order of maker, serial number, version and type in wmbusmeters;
Silicon Labs AN451, TI SWRA234 and a Microchip page (rate 90/100/110, drift 1 %, n >= 19 pairs, sync, closing chips, L). AN451, SWRA234 and the Microchip page were read through a fetch tool
that summarises, not page by page. The text of EN 13757-4 itself was not available.

- Facts about the protocol: no mistake found. 3000 random telegrams of `second.py` and `judge/reference.py` are equal and decode, with right CRCs, through the tables of rtl-wmbus (tables only; its program was not run).
- Worked example: bytes, both CRCs, every code word and the check value C2B7h are right.
- Rule not fully checked: "done at most 5 ms after the end of its telegram" was checked for the last command of a run only. REPAIRED.
- Rule not fully checked: "sends one telegram, once" / "without a command CHIP doesn't move". The judge listened for 0.7 to 3 ms after the last telegram, though a telegram may begin 5 ms late.
  A device that repeated itself 4 ms later passed all runs of three scenarios. REPAIRED.
- Page: the limits count from "the end" of a telegram, but the page did not say whether that is the last edge (the judge's reading) or the end of the last chip, 10 us later. REPAIRED.
- Demands that the page does not state: none found beyond that one.
- Limits against the standard: rate, minimum of the preamble and closing chips are not tighter. The maximum of 40 pairs, 5 ms, 300 us and the 0.5 us are the bench's own; the page states them all.
- Right programs failing by chance: none found. A device at the limits of rate, edge jitter, rest and start at once passed 200 of 200 runs of each scenario, one that is done after 4.9 ms did too.
- No partner drives a wire. Scope is that of `entry.json` for `sender`. Every kind of check was seen to fail for some device.
- Left as is: the result `None` is not checked (a wrong return value says nothing about the protocol); the odd choice of lengths in `extremes` (harmless).

## Step 4: changes

| File | Change | Reason |
|---|---|---|
| `TASK.md`, Timing | one sentence: "A telegram begins with its first edge and ends with its last one." | the judge measures so |
| `judge/judge.py`, `exchange` | the time at which each command is done is noted, and checked against the end of its own telegram | the page's rule holds for every command |
| `judge/judge.py`, `exchange` | listens 5.2 to 7 ms (was 0.7 to 3) after the last telegram | a superfluous telegram may begin as late as a right one |
| `judge/wrong/37_repeats_later.py`, `38_first_done_late.py` | new | show that the two repaired checks work |

`judge/reference.py`, `judge/check.py`, `bench.py` and `second.py` are unchanged.

## At the end

`judge/reference.py` and `second.py`: 40 of 40 in every scenario, and 300 of 300 with another seed. `judge/check.py`: GOOD, all 38 wrong devices refused.

## Doubts

- Closing chips: AN451 says 2 to 8 chips, SWRA234 2 to 4 pairs (4 to 8 chips). One pair stays allowed, as in `entry.json`. Only the standard can settle it.
- The reading of "+-1 %" (any two edges against the telegram's own average, plus 0.5 us) is the bench's, not a quotation.
- The chip itself (Verilog, `solution.py`) was not run; only Python devices were.
- `wrong/08`, `28`, `29`, `31` are refused in some runs or scenarios only, so a device with such a mistake is caught over several runs, not in each.
- `judge/SOURCES.md` still says that the comparison with rtl-wmbus did not take place; the comparison of tables above now exists.
