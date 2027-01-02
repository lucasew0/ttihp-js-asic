# Check of the OpenTherm master test

## Blindness

- Before step 1 I listed the folder recursively (`ls -laR`), so I saw the **file names** inside `judge/`, among them those of `judge/wrong/` (`asks_again.py`, `stop_bit_not_awaited.py`, `pause_95_ms.py`, ...)
  and `judge/right/`. I opened none of these files before step 2. The names hint at what the judge looks for, so step 1 wasn't perfectly blind.
- The task reached me with two background notes of another session (no content about this protocol) and lists of skills, connectors and server instructions. I used none of them and read no memory.

## Step 1: what the page left open

1. **Several faulty bits in one answer.** The page speaks of "a bit" without an edge. I allow any number; a low of more than 3 ms ends the answer for me, and the pause still counts from the last fall of SOUT, whenever it comes.
2. **A stop bit that isn't 1**: not said whether it is a whole 0 (low, high, and a fall at its end) or no edge at all. I take both as broken; the pause counts from the last fall in both cases.
3. **More than 34 bits**: not said. I take it as broken.
4. **A status answer whose high byte isn't the flags that were sent**: "the master's flags again", but not in the list of faults. I report it as ACK.
5. **DATA-INVALID or UNKNOWN-DATAID for ID 0**: "never", so either way is right; I report it by name.
6. **"Given the command"**: taken as the moment when `do` is called.

f5ed2e1abca114802c04f85cb2e6339edbeaa1103a17f9d8e9c12d800c744880  second-blind.py

## Step 2: first run of second-blind.py against the judge as it was

`python bench.py judge/judge.py second.py --reference --runs 40`: answered 40/40, refused 40/40, two in a row 40/40, broken signal 40/40, broken contents 40/40, no answer 40/40. No failure, so nobody was wrong there.
`second.py` was not changed afterwards (same SHA-256 as `second-blind.py`).

## Step 3: what I found

Source: the OpenTherm specification V2.2 (address in `entry.json`), read through a web tool that gives summaries and short quotations, not the full text. Wikipedia too; it gives start and stop bit as 0, against the specification.

**Right:** line code and polarity, start and stop bit 1, field order and highest bit first, even parity over 32 bits, type codes, 900/1000/1150 us between middles, 20 ms to the answer, 100 ms pause, IDs 0, 1, 25, flag bits 0 to 4.
The worked example was recomputed: all four words, their parities, the drawing (68 halves), 58.25, 53.5, 21.5 and -4.75, and 30.6 to 39.1 ms.

**Rules of the page that the judge did not check** (each shown with a wrong device, 100 runs of each scenario; figures are failed runs of 100 in the scenario that catches it, before -> after):

| Wrong device | Rule | Before | After |
|---|---|---|---|
| `asks_again_later` | doesn't repeat a request by itself | 0 | 41 |
| `pause_from_command` | begins at most 10 ms after the command once the pause is over | 0 | 41 |
| `pause_skipped_after_refusal` | pause after every answer, also DATA-INVALID and UNKNOWN-DATAID | 0 | 32 |
| `type_first_bit_ignored` | a type of a request is no answer | 1 | 23 |
| `parity_checked_in_acks_only` | parity counts in every answer | 12 | 29 |
| `pause_from_fault` | pause counts from the last fall of SOUT, also if the fault was found long before | 31 | 50 |

Cause of the first two: the second command always came at once, so the limit of 10 ms never applied to a request after an answer.

**Fact about the protocol:** the page says that everything follows V2.2, and lets the boiler answer UNKNOWN-DATAID for ID 25 and both refusals for ID 1. The specification's table of mandatory IDs wants WRITE-ACK for ID 1 and
READ-ACK or DATA-INVALID for ID 25. So this partner breaks the standard. Its section 4.4 allows both types for IDs in general, and `entry.json` wants the chip to report them, so I kept the behaviour and made the page say so.

**Tighter than the standard, and said on the page:** 450 to 575 us for each half (the specification limits only the distance between middles), 100 instead of 800 ms for the answer, and the limits for start and result (10, 50, 130, 150 ms).
**Demands that the page doesn't state:** none found. **Right programs that fail by chance:** none found (reference, second.py and the five in `right/`). **Scope:** as `entry.json` says for the controller.

## Step 4: changes

`TASK.md`
1. Requests: two sentences say that the standard is stricter with boilers for IDs 1 and 25. Reason: see the fact above.
2. Faults: "no answer has more than 34 bits". Reason: I had to guess it in step 1; the judge never sends more.

`judge/judge.py`
1. "two in a row" and "broken contents": in 4 of 10 runs the second command comes 141 to 170 ms after the start of the first answer. Reason: first two rows of the table. Not in "broken signal": at first I had it there too, and `pause_from_fault` then got through 10 runs in `check.py`.
2. "two in a row": the first answer may be a refusal (half of the time for IDs 1 and 25). Reason: third row.
3. "broken contents": "type of a request" and "parity of a refusal" are faults of their own. Reason: fourth and fifth row.
4. "broken signal": a missing edge is drawn twice as often. Reason: last row.
5. Time limit of "two in a row" and "broken contents" 450 instead of 400 ms, because of change 1. Two comments adapted.

`judge/wrong/`: the six devices of the table added (49 in all). `judge/SOURCES.md`: their number, the length of a run, the answers for IDs 1 and 25. `judge/reference.py`, `judge/check.py`, `judge/right/`, `bench.py`, `entry.json`: unchanged.

## Doubts that remain

- The specification was read only in summaries, as by the author of the test. Exact wording was not verified.
- A run with a late second command takes up to about 335 ms instead of 300 ms (nominal chip). `SOURCES.md` treats 300 ms as a goal; nothing in `BENCH.md` demands it.
- Ten runs catch the rarest mistakes only with a probability of about 93 to 97 %. 40 runs are safer.
- A chip that repeats a request only much later (for instance after 1 s), or some time after a missing answer, is not found: after the last result the judge watches MOUT for 1 to 2 ms only.
- Nothing was tested with the chip itself, only with the Python devices.
