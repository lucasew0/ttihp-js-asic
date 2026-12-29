# A second judge for the Loft bus

`judge.v` was written from [`../SPEC.md`](../SPEC.md) at commit 1fd24ba and nothing else. Its author had not opened the first
judge, the chip's program, the run script or the README of this demo, and had not seen the chip's answers. The author is another
Claude session, so this is a second reading of the page, not a second team's.

```verilog
judge #(.ADDR(4'h5)) j (.line(line), .pull(pull));   // line: pulled up, low while anybody pulls. pull = 1 pulls it low.
```

It sends 2,000 requests, prints the first ten that went wrong and a table, and ends with `DONE right asked`. `$finish` follows, unless
`FINISH` is 0. It takes `+ADDR=<hex> +N=<requests> +SEED=<n> +START_US=<wait before the first request> +SHOW=<n>`.

Use Icarus Verilog. The demo's author reports that in Verilator 5.020 `$random(seed)` does not advance the seed inside this judge, so the
same numbers repeat and the counts mean nothing.

**Read the table, not only the total.** Silence is the right answer to 909 of the 2,000 requests of seed 1, so a sensor that is
switched off scores 909. The rows `read` and `write` say whether it speaks.

## What it sends

| row | requests | right means |
|---|---|---|
| read, write | whole, for this sensor. One register gets three writes in four, to pass 255 | the answer, every edge and bit |
| bad check | one or more check bits wrong, or one data bit | silence, nothing written |
| ans check | check started at `0101010`, as an answer's is | silence, nothing written |
| other addr | whole, for one of the 15 other addresses | silence, nothing written |
| neighbour | the same, and the judge then answers as that sensor. Half of those answers read like a write to ours | silence, nothing written |
| cut, quiet | a mark and 0 to 22 bits, then rest | silence, nothing written |
| cut, mark | a mark and 0 to 22 bits, then the next request's mark | silence, and the next request is heard |
| no mark | 23 good bits with no mark, after a rest and a whole message | silence, nothing written |

A write that should not have happened shows up at a later read, and the last eight requests read all eight registers.
A quarter of the requests is sent exactly on time, a quarter 3 % fast or slow, a quarter at a random rate with random edges, and a
quarter at 3 % with every edge as far off as the page allows.

## Where the page can be read in two ways

| # | the page | readings | chosen |
|---|---|---|---|
| 1 | The sensor's address | It is never given. | A parameter, 5 unless told otherwise. |
| 2 | What the registers hold at first | It is never given. | The first answer teaches the judge what it cannot know, and is judged on the rest. The values are printed. |
| 3 | "The remainder", "the register starts at" (4) | The usual CRC (the start value is added to the first 7 bits, the remainder is that of 16 bits followed by 7 zeros), or the start value goes ahead of the message, or no zeros follow. | The usual CRC. |
| 4 | "11 write" (5) | 1 is a write, or 0 is. | 1 is a write. |
| 5 | The value in a read (5) | It must be 0, or it means nothing. | It means nothing. The judge sends random values. |
| 6 | "Answers with the register's 16 bits" (6) | After the write, or before it. | After: the page says "then". |
| 7 | "Within 3 % ... and every edge within 0.1 us of its place in the bit" (9) | (a) The place is counted from the bit's own fall. (b) It is counted from the start of the message by a clock up to 3 % off. (c) Both limits hold for each time by itself, so 0.5 us may be off by only 0.015. | An answer must pass both (a) and (b), with one rate for the whole answer. (c) would leave the 0.1 us nothing to do in a bit. The judge's own edges are legal under (a) and (b). A quarter of its requests are exact, so legal under (c) too. The table has a row for each kind. |
| 8 | "8 to 12 us" (7) | A hard limit, or one with rule 9's 3 % and 0.1 us added. | Hard: 8 to 12 already is the allowance. The extremes seen are printed. |
| 9 | "After an answer ... may ask again" (9) | After the last rise, or after the last bit's 2 us. | After the bit. The judge waits 2.2 us from the last fall, so that a slow sensor's bit is over too. |
| 10 | "20 us after a request without one" (9) | From its last fall, or from its end. | From its end, and by a slow clock: 20.7 us. That is legal under both. |
| 11 | How soon a mark may cut a message short (3) | Where the next bit would begin, or anywhere. | Where the next bit would begin. The 20 us of rule 9 is not kept there, because rule 3 allows a mark in the middle of a message. |
| 12 | "Not complete" (8) | The end is missing, or any part is, the mark too. | Any part. The row `no mark` is apart, so that it can be left out by who reads it otherwise. |
| 13 | "Nobody answers" a request for another address (8) | There is only one sensor, or this sensor stays silent and another may answer. | Other sensors exist ("sensors in the loft"). Both cases are sent. Under the first reading the neighbour's words are still a message with a wrong check. |
| 14 | A request cut in two by a pause | The page gives no time after which half a message is dead. | Not judged. Twenty are sent at the end, and the number answered is printed. |
| 15 | More than 23 bits after a mark; edges further off than rule 9 allows; a mark in the middle of an answer | The page does not say what follows. | Not sent. |

When an answer's check is right and its value is wrong, the judge counts one mistake and goes on from the value it was told.
A sensor that pulls the wire while the judge holds it low cannot be seen, unless it still pulls 0.1 us after the judge lets go.

## Is the judge itself right?

`./check.sh` (about two minutes on four cores; Icarus Verilog and Python 3) runs it against `device.v`, a sensor made from the same page.
The output is in `results.txt`.

- 8 right sensors, 3 seeds each: 3 % fast, 3 % slow, answers at 8.01 and at 11.99 us, edges 0.099 us off, edges on a 60 MHz clock, random first
  contents, never giving up on half a message. All 24 runs got 2,000 of 2,000.
- 45 sensors with one planted mistake each (`mistakes.txt`). All 45 were refused. The nearest miss is a high byte that goes from 255 to 1,
  which costs 2 requests of 2,000: ask for 2,000 or more. With fewer the judge says so if it never saw 255 become 0.
- `check_requests.py` reads the judge's own messages back from the wire and holds them to the page. Its check bits are worked out by long
  division and meet the published CRC-7/MMC value (`75` for "123456789").

What this cannot show: `device.v` and `judge.v` have one author, so a misreading of the page would be in both. The table above is the
place to look for one.
