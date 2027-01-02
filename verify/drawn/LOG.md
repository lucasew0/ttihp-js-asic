# Log

What happened, in order. Times are UTC.

- 2027-01-02: rules, pool and tools published, before the draw.
- 2027-01-02 08:31: the value of round 35358412 is out; [`drawn.json`](drawn.json) holds the signature, and `python draw.py --verify` repeats the draw:

| Protocol | The chip is the |
|---|---|
| `n64-joybus` | device |
| `opentherm` | controller |
| `sht1x` | controller |
| `sgpio` | controller |
| `floppy-sa800` | device |
| `modbus-rtu` | device |
| `epp` | controller |
| `ti-link` | device |
| `psx-pad` | device |
| `adat` | sender |
| `sent` | receiver |
| `wmbus-t1` | sender |

- 08:32 to 09:03: twelve authors wrote twelve pages and judges. Every judge accepted its author's own device in 40 of 40 runs of every scenario and refused 30 to 45 faulty ones each.
- After that twelve checkers each wrote a second device from the page alone and only then opened the judge. Eleven of the twelve second devices were right in every run at the first go; that of `sht1x` in 39 of 40 runs of one scenario (a fault of that device).
  Then the checkers compared judge, page and standard, and repaired:

| Protocol | What the checker changed | Faulty devices at the end, all refused |
|---|---|---|
| `n64-joybus` | the console's speed and its first pause vary more | 33 |
| `opentherm` | four checks were missing | 49 |
| `sht1x` | four checks were missing; the judge had demanded a pause that the page didn't mention; a row of a table | 35 |
| `sgpio` | nothing. That the first bit of the vendor's message comes where the page says it rests on the standard's text, not on a figure | 35 |
| `floppy-sa800` | when the head may turn round and settle, the distance of the read pulses, a stop in the middle of a turn | 36 |
| `modbus-rtu` | the judge had refused a correct device with a slow clock; the checksum on reads and broadcasts, messages that are too long | 43 |
| `epp` | two checks were missing, two sentences | 33 |
| `ti-link` | the judge had refused a correct device; three checks were missing | 41 |
| `psx-pad` | long messages for other devices, a message that ends inside a byte, values torn in two | 36 |
| `adat` | page and judge had the four user bits in the wrong order | 31 |
| `sent` | a long run without a pause, the limits on the page | 52 |
| `wmbus-t1` | two checks were missing, a sentence | 38 |

- Then the judges were closed. [`judges.sha256`](judges.sha256) has the fingerprint of each file, as it will stand in `results/` afterwards (`before-check/` is the author's version). The pages for the programmers are in `results/` already.
- `stage.py` got one change after the draw: the checker's folder now gets everything that the author left. It doesn't touch what the programmers get.
- What was not as clean as the rules want it: most checkers saw the file names of the faulty devices in a listing before they wrote their second device (not the contents). Every session starts with a list of tools and a few lines about its
  surroundings that we can't take away; some say that this is about our own test. Most standards were read through a web tool that summarises pages. Two authors saw command lines of other sessions in a list of processes. We found nothing copied.
- 09:43 to 12:10: twelve sessions new to the chip programmed it, all at once on one computer with four processors. Each handed in one solution and believed that it was complete. The programs as handed in were pushed (commit `56b20f1`) before the judges were unlocked.
- `watch.py` on the record of opened files: nothing outside the sessions' folders but one empty file in `/tmp`. But eight of the twelve looked for their own slow test runs in the computer's list of processes, and so saw command lines of other sessions, for three of them
  with pieces of programs or tests (`epp` saw a program for `sht1x` and bits of two others, `sgpio` parts of several, `wmbus-t1` a piece of the `ti-link` session's own test). All of them reported it themselves. Nobody saw anything about their own protocol, `epp`, `sgpio` and `wmbus-t1` had finished their programs before, and the locked judges were not among it.
  We don't count this as looking outside the folder and let the work stand. Who repeats this should give each session a computer of its own.
- One session (`sent`) stopped its own run with a pattern that could have hit others' runs too. No session reported a lost run.
- Several programmers read parts of `bench.py`, which lies in their folder, to see how it calls a solution; four read it all. We had forbidden to take it apart to learn what the manual doesn't say about the chip. It holds the kernel and the SPI host, not the chip's logic,
  and no diary names anything about the chip that came from there.
- 12:10 to 13:47: judged, 40 runs of each scenario. **All twelve first programs are right in every run, 2,640 of 2,640.** No corrections were needed, and no judge had to be changed.
- Afterwards `faults.py` planted one fault in each program. Two of our faults needed a second look. For `adat` our first one (a cell 0.08 % too short) lies within what the page allows, so the judge was right to let it pass; a larger one is refused. For `floppy-sa800` the judge didn't notice that the head stops one track before
  the last: a gap in the judge. It stays as it was; `results/floppy-sa800/added/last_track.py` tests that place, apart from the count: 40 of 40 right, the faulty program refused. (GitHub's run for commit `ecd33cd` is red because of this.)
- GitHub judged all twelve again in public, with the faults and the authors' own devices: run 53307726716 for commit `86f262f`, all green.
