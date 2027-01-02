# Check of the test "Modbus RTU, device"

## Step 1: what was seen, and where the page left me guessing

Seen before its time: my first command was a recursive listing of this folder, made before I had read PROMPT.md. It showed the file
names in `judge/` and in `judge/wrong/` (such as `frame_by_count.py`, `parity_silent_write.py`), not their contents. `second.py` was written
after that, so it is blind to the contents of `judge/` but not to those names. Nothing outside this folder was opened.

Guesses:

1. A frame of 3 bytes (the page allows 3 to 64) with a right CRC has no function code. Taken as: no request, silent.
2. Function 03 or 06 with a length other than 8 and a right CRC: the page says it doesn't occur. `second.py` answers exception 03.
3. Where between 0.86 ms and 2.05 ms the frame counts as ended is free; 1.45 ms taken.

## Hash of second-blind.py

108c51c74094cf297a0e3f368e16a8b98b9c4a15483931d1faf0e1109632604b  second-blind.py

## Step 2: first run of second-blind.py

`python bench.py judge/judge.py second.py --reference --runs 40`, before any change to the judge or the page: 40 of 40 in each of "read registers",
"write registers", "exceptions", "damaged frames", "neighbours" and "broadcast". No failure to explain. `second.py` was never changed; it is still
the same as `second-blind.py`.

## Step 3: what I found

Judged against the Modbus serial line guide V1.02 and the application protocol V1.1b. Both were read through a web tool that gives extracts; the shell can't reach
the host, and I did not see the figures.

Right: every number of the worked example, both exception examples, 4B37h (recomputed with a second CRC routine of another form), the two character
patterns, 2.005 ms, 0.859 ms, 572.9 us. 8E1, low bit first, CRC low byte first, 1 % when sending and 2 % when receiving, addresses 1 to 247, no answer to
a broadcast or to a damaged frame agree with the standard. The scope is that of `role` in `entry.json`.

Wrong or missing:

1. **The judge refused a right program.** It counted the 0.5 ms for letting go of the wire from the *nominal* end of the last character. With a chip clock 1 % slow (allowed)
   that character ends up to 6 us later, so a chip that lets go 0.495 or 0.5 ms after its own stop bit failed 100 of 100 runs of every scenario.
2. **Not checked: the CRC of a read request and of a broadcast.** All damaged frames were writes to the chip's own address. Devices that ignore the CRC in one of the two
   other cases passed 100 of 100 runs of every scenario.
3. **Hardly checked: frames of up to 64 bytes.** The longest was 41 bytes, and seldom. A device whose buffer of 32 bytes runs over into its registers
   passed 97 of 100 runs of "exceptions" and every run of the other scenarios.
4. **The page contradicted the judge**: "functions from 1 to 127 only", but the judge can flip the top bit of the function in a frame with a wrong CRC.
5. **The page left open** what a frame of 3 bytes with a right CRC means (my guess 1). The judge never sends one.

Checks that can never fail: none found. Partner breaking the protocol: nothing that the page doesn't announce (see the doubts).

## Step 4: changes

- `judge/judge.py`, `Bus.receive`: the limit for letting go has 1 % of a character plus 0.5 us more, the tolerance that the page gives for the bit rate (finding 1).
- `judge/judge.py`, `damaged_frames`: one more frame at the start, a read or a broadcast write with one wrong bit in the CRC, then 10 ms of silence (2). The three frames there before are as they were.
- `judge/judge.py`, `neighbours`: in half of the runs the other server's answer is 39 to 63 bytes long (3).
- `judge/reference.py`: holds the wire for up to 0.499 ms, not 0.4 ms, so that finding 1 would show. The same line in every file of `judge/wrong/`, so that each still differs from the reference by its one mistake.
- `judge/wrong/`, new: `crc_not_checked_read`, `crc_not_checked_broadcast` (2), `buffer_of_32_bytes` (3), `lets_go_late` (0.6 ms; shows that the limit in 1 still holds), `address_before_count` (the order of the exceptions; was checked, but had no device).
- `judge/SOURCES.md`: the longest frame and the lengths of the runs.
- `TASK.md`: "undamaged ones have at least 4 bytes" (5); "In undamaged frames the other end sends functions from 1 to 127 only" (4). Nothing else.
- `judge/check.py`, both `bench.py`, `BENCH.md`, `entry.json`: not changed.

Tried and taken back: turning some of the three damaged writes into reads and broadcasts (`parity_silent_write` was then refused in 5 of 10 runs, not 10), and the new frame at the end of the scenario (`silence_too_long` then passed there).

After the changes: `judge/reference.py` and `second.py` 40 of 40 in every scenario, and 400 of 400 with another seed. `judge/check.py`: PASS, all 43 wrong devices refused.
Four devices at the limits of the page (clock 1 % slow or fast, letting go after 0.5 ms, answer at 1.985 or 9.98 ms, pauses of 0.86 ms, frame end seen only after 2.035 ms) 400 of 400.

## Doubts that remain

- **03 before 02** when both fit a read. The page says so clearly, so nobody has to guess. I remember the figure for function 03 the same way, but could not see it, and a web description of the standard's general flow chart has 02 before 03.
- **Stricter than the standard, but on the page**: an answer within 10 ms and letting go within 0.5 ms (the standard has no such limits); 10 ms after a broadcast (the standard: 100 to 200 ms); the next frame 2.05 ms after a damaged or unanswered one, where a real controller would wait for its timeout.
- **Easier than the standard, and on the page**: silences between 1.5 and 3.5 characters, which should spoil a frame, don't occur. Nor do low stop bits.
- "The register has its new contents when the answer begins" can't be seen from outside, as the host is idle during an exchange.
- A parity error is tried only in writes to the chip's own address.
- `buffer_of_32_bytes` is refused in 3 of 10 runs of one scenario only: a judgement from very few runs could miss it.
- All this was tried with Python devices, not with the chip itself: there is no `chip.so` or Verilog in this folder.
