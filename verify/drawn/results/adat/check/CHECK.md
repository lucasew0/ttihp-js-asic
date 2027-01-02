# Check of the ADAT sender test

## Step 1, blind: where the page left me guessing

- `start()`: the page does not say what "done" is for the chip; I took any first edge from the moment the command is given up to 200 us after it is done. `second.py` puts cell 0 of the first frame 20 us after the command.
- What happens between the grid and the cells 0 to 9 of the very first frame: they can't be seen on the wire (low, no edge). I took the first visible edge as bit 10.
- "The limit of 200 us" is for the first edge (bit 10), not for the beginning of the frame; the difference is 0.8 us.
- How long the stream is looked at is not stated; "never ends" taken literally.

The worked example (bits, hex number, levels, edge places, count of ones) was calculated again from the rules: see step 3.

e258ea064c48cbfd4dc4934904e7a6257ea85e247e21fe7744455bbb7efa2327  second-blind.py

## Step 2: first run of second.py (= second-blind.py) against the judge as it was given

| Scenario | Right |
|---|---|
| random contents | 40 of 40 |
| extreme contents | 40 of 40 |
| contents replaced before start | 40 of 40 |
| long stream | 40 of 40 |

No failures, so none to attribute. Page and judge agreed with each other, but both were wrong about the protocol in one point (next section). A blind device can't show that.

## Step 3: findings

1. **Wrong fact, in page and judge alike: the order of the user bits.** The page sent U0 first. Real equipment sends U3 first and U0 last (most significant bit first, like the samples). Evidence, read on the web:
   - XMOS lib_adat (named as a source in `entry.json`), `lib_adat/src/adat_tx_port.xc` and `adat_tx.xc`: user bit 2 is the S/MUX flag. I decoded the start word for S/MUX: after the sync and the 1 come 0, 1, 0, 0, so U2 is the second bit sent.
   - hansfbaier/adat-core, `transmitter.py`: the user nibble is shifted out from its bit 3 down.
   - AkiyukiOkayasu/gndless-adat-veryl, `ADAT-SPEC.md` and `CHANGELOG.md`: "U3 first, U0 last", and a measurement with a logic analyser on an RME Babyface Pro at 96 kHz: 0, 1, 0, 0.
   `SOURCES.md` already called U0 first "the weakest point of the page". The patent and Wikipedia don't give the order.
2. **Rule not checked:** section 2 says that the chip drives `OPT` always. Letting go instead of driving high looked the same on the wire, and the judge did not notice it.
3. **Small wrong sentence:** "The fixed 1 bits are all that a receiver can check"; it can check the sync as well.

Looked at and found in order: 256 bits, ten 0 bits, NRZI, 12.288 MHz, most significant bit first, channel 1 first; every number of the worked example (calculated again by program, before and after the repair); the time limits of the scenarios against the longest set-up that the page allows; the 0.35 cell window (the worst case inside the page's limits is 0.31) and the 11.5 cells for a break (worst case 11.31); the search for the best grid (200 random streams at the limits, compared with a dense scan). The partner only listens, so it can't break the protocol. The scope fits `entry.json`. No check is impossible to fail.

## Step 4: changes

| File | Change | Reason |
|---|---|---|
| `TASK.md` 4 | bits 11 to 14 are U3, U2, U1, U0, U3 first | finding 1 |
| `TASK.md` worked example | user bits `0010`; number begins `0025`; levels of cells 0 to 15 `0000000000111001`; edges 10, 13, 15, ...; "U3 = 0, U2 = 0, U1 = 1, U0 = 0" | follows from finding 1; the rest of the example is unchanged |
| `TASK.md` 4 | "The sync and the fixed 1 bits are all that ..." | finding 3 |
| `judge/judge.py` | `frame_bits`, `place`, `contents`: U3 first | finding 1 |
| `judge/judge.py` | new check in `listen`: the chip never lets go of `OPT` | finding 2; the page stated it already |
| `judge/reference.py`, all of `judge/wrong/` | U3 first | finding 1 |
| `judge/wrong/user_bits_reversed.py` | now sends U0 first | it was the right order and had become a correct device |
| `judge/wrong/lets_go_for_high.py` | new | shows that the new check can fail |
| `judge/SOURCES.md` | order of user bits, samples and channels with sources; two "decided" points taken out | it would contradict the page |
| `second.py` | U3 first | follows the repaired page; `second-blind.py` is unchanged |

`judge/check.py`, `bench.py`, `BENCH.md` and `entry.json` are unchanged.

## After the changes

- `judge/reference.py` and `second.py`: 40 of 40 in all four scenarios, and 150 of 150 with each of two other seeds.
- `judge/check.py`: PASS, 31 of 31 wrong devices refused.
- `second-blind.py` against the repaired judge: 10, 10, 12 and 10 of 40. It sends U0 first, as the old page said, and passes only where the user bits read the same both ways.

## Doubts that remain

- The evidence for U3 first is source code and one measurement reported by others, not an official text. I did not see the patent's figures or the Alesis papers. The sources don't depend on each other visibly, but they may have a common origin.
- 1000 ppm and 12 ns are the author's choice; no source gives a limit for a sender. They look fair: a 60 MHz clock in half steps errs by at most 8.4 ns.
- Streams are checked for at most 600 frames (12.5 ms). "Never ends" is not tested beyond that, for example a counter that runs over after 1024 frames.
- Only Python devices were run, not the chip itself.

## How blind it was

- My first command listed the folder with its subfolders, so I saw the names of the files in `judge/` (also of `judge/wrong/`, such as `user_bits_reversed.py`) before I wrote `second.py`. I opened none of them until `second-blind.py` was frozen. The names say nothing that the page doesn't say.
- The session's start text held two short, general notes from another session, without anything about ADAT. I opened no other folder, memory, notes or connector. The public source code was cloned into `/tmp/adat-checker`.
