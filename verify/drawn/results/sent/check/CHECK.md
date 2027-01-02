# Check of the SENT receiver test

## Step 1: places where the page left me guessing (written before `judge/` was opened)

1. **Bad pulses of "28 to 50 ticks" and the calibration window.** With a slow sender 28 to 50 ticks reach 180 us, which is a length that
   "Which messages count" calls a calibration pulse "wherever it comes", and some lengths (38 ticks of 3.3 us = 125 us) lie in the gap that
   "isn't sent". I let the absolute length decide first (134.4 to 201.6 us is always a calibration pulse) and the tick count second.
   I read the gap statement as the stronger one: a bad pulse is never sent in the gaps.
2. **Limits**: 128 us and 206 us for the calibration pulse, middle of the gaps; 1/64 exactly for rule 4.
3. **A message refused by rule 4**: its nibbles are still followed, although nothing depends on that.
4. **More than 16 waiting messages**: the page doesn't say what happens; I keep them all.
5. **The falling edge at which a sender stops** begins a pulse that ends with the first edge of the next message. I take this as an
   ordinary long pulse (ignored, because a calibration pulse is due).
6. **Listening from the middle**: the first falling edge seen only starts the clock. A page sentence about a wire that is low when the
   chip starts is missing; "high for some unknown time" says that it doesn't happen.
7. The worked example (c = 2 D 5 A A 4 E, pulses 56 16 13 22 19 21 24 14 26), the other two CRC values, the table against the bit-by-bit
   rule, and the message length of 0.36 to 0.98 ms were recomputed: all right.

## Blind copy

09393235dfa83dec62f3fd813028efb9e17d82cef1f050f234e4ec1531542902  second-blind.py

(The only change to `second.py` since then: none. `cmp second.py second-blind.py` is silent.)

## Step 2: first run of `second-blind.py` against the judge as delivered

`python bench.py judge/judge.py second.py --reference --runs 40`: back to back 40/40, joining in 40/40, damaged messages 40/40, clock steps
40/40, pauses 40/40. No failure, so nothing to attribute. `judge/check.py` as delivered: reference and `right/at_the_limits.py` accepted,
45 of 45 wrong devices refused.

## Step 3: findings

Facts. The CRC in the judge gives the results of all six SENT examples that I took from Allegro AN296177 (53E53E F, 748748 3, 4AC4AC A, 78F78F 5,
91D91D 6, zeros 5), and the same table. Microchip's "recommended J2716" code uses start value 5, six nibbles and a closing XOR with 0, as the
page does. TI SPRAB22: falling edge to falling edge, 56 ticks, 12 + n, 1/64 between successive calibration pulses, 42 to 70 ticks. Infineon
AURIX: 1.5625 %, nibbles outside 0 to 15. The worked example is right. I found no wrong fact on the page.

Partner. `by_the_rules` recomputes every plan from the page's rules and stops a run that leaves them. I found no breach of the protocol.

Chance. 400 runs per scenario of `second.py` and of `right/at_the_limits.py` on the repaired judge: no failure. 200 more of a device whose `get_message` takes 1.95 ms for every message (2 ms are allowed): no failure.

Rules of the page that the judge did not check (each shown by a wrong device that the delivered judge accepted in 40 of 40 runs of every scenario):

- A. No run had more than 16 good messages, so a receiver whose store is used up after 16 messages for good was accepted. For the same reason the
  clock never went through the whole range of 2.4 to 3.6 us, which the page promises (1.4 % a message needs about 30 messages).
- B. A bad pulse or a pause always stood in the *place* of a nibble, so that only seven good ones were left. A receiver that simply leaves out
  bad pulses or pauses, and goes on counting, was accepted.
- C. "No matter what came between": the calibration pulse after a pause never differed from the one before it. A receiver that forgets the
  comparison after a pause was accepted.

Weakly checked: the 210 us border (a receiver that takes pulses up to 215 us for calibration pulses failed 1 run of 40 in "pauses", up to
230 us 6 of 40) and the 122.5 us border (from 120 us: 6 of 40).

Page against judge:

- D. "28 to 50 ticks" contradicts "134.4 to 201.6 us is a calibration pulse, wherever it comes" for most clocks. The judge only sends bad pulses
  under 122.5 us. The page was unclear, the judge right.
- E. The page did not say what happens with more than 16 waiting messages, and "the sender doesn't wait for the host" left it open that they come.

## Step 4: changes

`judge/judge.py`
1. New scenario "long run" (A): 34 messages in three parts, the clock going from one end of its range to the other, the host fetching meanwhile. Between the
   parts the sender pauses until the host has fetched everything, so never more than 16 wait. For this: `Plan.hold`, `Plan.holds`, `Sender.fetched`.
2. `Plan.message(extra=...)`: a pulse too many. Used in "damaged messages" (new kind `extra`, 8 to 11 or 28, 30, 33 ticks) and in half of the
   pauses within a message (B).
3. "pauses": after half of the pauses between messages the calibration pulse differs by 2 to 5 %, and that message has to be dropped (C).
4. "pauses": pulses in the place of a calibration pulse are now often close to the borders (210.1 to 212 us, 121 to 122.4 us). These lengths were
   allowed before as well. 215 us: 17 of 40 failed instead of 1; 120 us: 23 instead of 6.

`judge/wrong/`, seven new devices: `sixteen_in_all`, `bad_pulse_skipped`, `pause_skipped`, `pause_forgets_calibration` (A to C; the delivered judge
accepted all four), `calibration_to_230_us`, `start_is_a_pulse`, `compared_with_last_whole` (it refused these three already; they guard the rules).

`TASK.md`
1. Rule 2: 28 to 50 ticks "as long as that is shorter than 122.5 us" (D).
2. Rule 2: a bad pulse may also be one too many, between right nibbles (B). It followed from "one of the eight pulses after a calibration pulse", but
   is now said, because the judge sends it.
3. Host: never more than 16 waiting; no limit to the number of messages since the start (A, E). "The sender doesn't wait for the host" went, since
   the sender now sometimes does.

`judge/SOURCES.md`: one half sentence on the 16 messages. `judge/reference.py`, `judge/check.py`, `judge/right/`, `bench.py`, `BENCH.md`, `entry.json`: unchanged.

## Doubts that remain

- Nobody here has read SAE J2716 itself. Order of value 2 (low nibble first) and "status not in the CRC" rest on SOURCES.md; my own fetch of the NXP
  data sheet was refused (fetch budget). TI's text says the CRC protects "header and data", and AURIX can include the status
  nibble as an option; Microchip's code runs over six nibbles, which fits the page. The page states its rule plainly, so a solver isn't misled.
- AURIX also refuses a message with too many nibbles before the next calibration pulse. The page decides otherwise (complete with the CRC's last
  edge). The judge never sends a good message followed by extra nibbles, so both kinds of receiver pass.
- Which calibration pulse is "the one before" after a dropped message is a decision of the page; the sources leave it open.
- The judge was run only against Python devices. The chip was not simulated; "long run" makes its runs longer (about 25 ms on the wire, limit 120 ms).
- Some wrong devices fail only a part of the runs of one scenario (`pause_skipped` 3 of 10 with the seed "check"). `check.py` refused all 52 with five seeds.

## Blindness

Before the hash above was written I had read only PROMPT.md, TASK.md, BENCH.md and entry.json; a listing of file names in `judge/` was printed by the command that
also wrote the hash, after it. I opened no other folder, memory, note or connector. Seen by accident: session start-up text with names of tools and
skills and two lines of chat background without SENT content, and proxy notices naming web hosts that other programs on this computer had
asked for. Nothing in them concerned this task.
