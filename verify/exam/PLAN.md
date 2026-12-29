# The exam

Published on December 29, 2026, before 03:50 UTC. The questions are drawn from weather reports that did not exist when this was published.

**Why.** We choose our own test protocols, and nobody can check that we didn't choose the ones that work. So we do here what clinical trials do: say
first what will be tested, how it will be judged and what we expect, and only then learn the questions.

**The dice.** The first weather report with a text of each of twelve airports between 03:50:00 and 03:59:59 UTC on December 29, 2026
(`dice.py`: Kennedy, Boston, O'Hare, Atlanta, Miami, Dallas/Fort Worth, Denver, Seattle, Los Angeles, Anchorage, Honolulu, Minneapolis), exactly as
the US National Weather Service hands them out. An airport without one is left out; with fewer than eight the ten minutes an hour later count. SHA-256 of
these lines is the seed, and every question follows from SHA-256 of the seed, the subject and the question's number, or from Python's `random` started with
them. The reports will stand in `weather.txt`; they are kept in public archives, so anybody can look them up.

**The rules.**
1. What is examined is this very commit: chip (`src/`), programs, judges, questions. Nothing in it changes until the results are published.
2. One try. If the computer fails, only what did not finish is asked again, with the same questions, and we say so.
3. All results are published, with every question that was not answered right, whatever they are.
4. A wrong answer is a wrong answer, also when the judge or the question turns out to be at fault. We may explain it, not take it away.

**What we expect.** The numbers of the last column were written down beforehand. They come from earlier runs with other questions.

| subject | questions | rehearsal with other questions, right | **predicted: right answers** |
|---|---|---|---|
| `driver`: a device with a made-up protocol, 40 to 4,000 ns, brings its own driver; the chip then speaks it | 320 | 318 | **313 to 320** |
| `limit`: the same at 20 to 150 ns, where we know that the chip is often too slow | 320 | 232 | **214 to 262** |
| `hear`: will this listener hear every message? The proof's answer against the Verilog | 140 | 138 (two were faults of the question, repaired; then 220 of 220) | **139 to 140** |
| `cable`: two chips on any four wires, crossed, broken, touching, pulled: nothing may be lost | 120 | 120 | **119 to 120** |
| `crowd`: one chip plays 1 to 112 I2C devices at 400 kHz or 1 MHz | 160 | 160 | **159 to 160** |
| `never`: two chips whose wire format changes with every message, also with noise and with a wrong key | 120 | 120 | **119 to 120** |
| `heal`: three chips in a ring, one of all stored bits turns over; they repair each other | 200 | 200 | **197 to 200** |
| `sing`: the chip turns what it heard into the text and the code of a song for a phone | 160 | 158 | **155 to 160** |
| `model`: 2,000 or so random programs and settings, the Verilog and the golden model in step | 6 | 6 | **6** |
| `spoiled`: control: a chip with one small mistake in its Verilog must fail (some mistakes change nothing) | 24 | 17 | **14 to 24** |

Where we expect some wrong answers in `driver` and `sing`: at 40 to 70 ns, above all with two data wires, some listeners can't hear every message (idea 61).
`heal`: about one flip in 900 inside the program is known to be fatal.

`limit` and `spoiled` are there because an exam that everybody passes says nothing. In `limit` the protocols are partly faster than the chip can follow,
and we predict that it fails about a quarter. In `spoiled` the chip gets one small random mistake in its Verilog and has to be noticed; some of
these mistakes change nothing that anybody could see, so we don't expect all.

**What it can't say.** Everything runs in simulation, against judges that we wrote ourselves, and the kinds of questions are our choice. It says only
that we did not choose the questions, and how well we know our own limits.

**Not new.** Registering a study beforehand is the rule in medicine. Public dice are old too (NIST's randomness beacon, drand). Among the contest entries,
MarcosAsh/protocol-emulator drew protocols by a public beacon and published hashes of others before; that gave us the idea. What we add are the
predictions, the subjects that must fail, and the weather.

To sit it again: `python exam/dice.py 2026-12-29T03:50 > exam/weather.txt; python exam/exam.py` (about 15 minutes on four processors).
