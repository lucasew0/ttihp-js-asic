# Check of the test "ti-link", role device

## Step 1, blind

Read before `second-blind.py` was frozen: `PROMPT.md`, `TASK.md`, `BENCH.md`, `entry.json`.

**A leak:** in the command that printed `PROMPT.md` I also listed the folder with `find`. So I saw the *names* of the files in
`judge/`, `judge/wrong/` (for example `hang_low_wire_is_a_bit`, `packet_other_machine_ends_exchange`, `again_ack_first`) and
`judge/limits/`, but not their contents, before I wrote `second.py`. The names say which mistakes the judge looks for. So the first run is not perfectly blind.
The session's own context also held lists of tools and a few lines about an unrelated ranking; nothing about this protocol.

Places where the page left me guessing, and how I read them:

1. Both wires low at once from rest: no bit, pull nothing, wait for the hang. The page says that it is a hang, not whether a device may pull the (already low) second wire.
2. The computer keeps "the other" wire low after step 4 of the last bit of a packet: the bit isn't over, so it is a hang and the packet is forgotten.
3. A wire that the computer still holds after a hang: wait without a limit until both are high.
4. ready?, or DATA, inside a version exchange; ERR or ACK when no DATA was sent; CTS without a request: the page says that some of these don't come and is silent on the others.
   I answer ready? and DATA without touching the exchange, and ignore the rest.
5. Is the exchange still open after my DATA, with no limit, until ACK? Read as yes ("you wait for the next packet without a limit").
6. May ERR come again after the closing ACK? Read as no; ignored.

541a90d3bed824850f120134617f11e8fe5f30db9e33915658629fa1a49bfc88  second-blind.py

`second.py` was not changed after this; it is still equal to `second-blind.py`.

## Step 2, the first run

`python bench.py judge/judge.py second.py --reference --runs 40`, with the judge as it was delivered:

| Scenario | Right |
|---|---|
| version | 40 of 40 |
| send again | 40 of 40 |
| sums | 40 of 40 |
| others | 40 of 40 |
| hang receiving | 40 of 40 |
| hang sending | 40 of 40 |

No failures, so none to assign. That does not show that the judge is right: see 1 below.

## Step 3, what is wrong

Each of 1 to 4 was shown with a device, run 40 times against the delivered judge.

1. **The judge breaks a promise of the page, and refuses a right device.** The page: a computer that hangs leaves the wires as they are for at least 112 ms.
   In "hang sending", kind "no answer", the judge began a new packet 1 ms after the chip let go, so as early as about 91 ms after the last change (its variable `over` was computed and not used).
   A device that lets go at 90.1 ms and listens again at 111.5 ms obeys the page, and got 0 of 40 there. Now `judge/limits/late.py`.
2. **Not checked:** "between your ACK and CTS, or after your DATA, the exchange goes on after a foreign packet". The second half was never tested: after the foreign packet came only ACK, which wants no answer. A device that forgets the exchange there passed 240 of 240.
3. **Not checked:** the time-out inside the data of a packet. The judge stopped only in the first 32 bits. A device that never gives up inside data passed 240 of 240.
4. **Not checked:** "forget the packet". After a hang came only ready?, which has no sum. A device that keeps the half sum passed 240 of 240.
5. **Page:** "DATA packets of the computer have 1 to 32 bytes" leaves open how long those of other machines are. They keep to the same limit.
6. **Page:** "not 23h is not for you" reads like a fact about the calculator. Real ones accept other IDs too (the analysis of the TI-84+ system lists 73h, 23h, 74h, 82h, 02h, 12h, 83h, 03h, 13h, 08h). Somebody who knows that could doubt the page.
7. **Page:** silent on ready? and request version inside a version exchange. The judge never sends them there, and SOURCES.md says that the page says so.

Looked at and found right: both worked sums (0026h, 020Fh) and the length 0Bh; the example packet is the Guide's own; 73h as `RING RING TIP TIP RING RING RING TIP`; 0 = TIP, 1 = RING; least significant bit first; commands and IDs;
the sum over the data only, low byte first; length field without meaning in packets without data; 2 s in real calculators. The partner's other times lie inside the page's table.
`chip_drives(name)[-1]` can't meet an empty list, as the bench puts a first entry in. I found no check that can never fail, except that an overflow of the 16-bit sum can't occur with 32 bytes (SOURCES.md says so).

## Step 4, changes

`judge/judge.py`
- hang sending, "no answer": the computer now stays quiet until `over` (112 to 118 ms) after the last change, then the 1 ms or more as before. (1)
- others: the foreign packet after DATA may also be an ACK; then in 70 % of the runs ERR follows, and DATA has to come again. (2)
- hang receiving: half of the broken packets are DATA (was a third), and the break may be at any bit of the packet. (3)
- hang receiving: after a broken DATA packet comes a DATA packet with a right sum, to be answered with ACK, in place of ready?. (4)

`judge/check.py`: also runs `limits/late.py`.
New: `judge/limits/late.py`, `judge/wrong/packet_other_machine_ends_data.py` (2), `judge/wrong/hang_not_in_data.py` (3), `judge/wrong/hang_sum_kept.py` (4).
`judge/reference.py`: no change needed. `judge/SOURCES.md`: one line for (1).

`TASK.md`
- The 112 ms are of the computer's side of the wires, count from the same change as the chip's 100 ms, and hold also when the chip has let go before. (1)
- "DATA packets that you receive have 1 to 32 bytes". (5)
- A note that real calculators accept other IDs and this one does not. (6)
- ready? and request version come only outside a version exchange. (7)

No limit was changed. The new demands (2 to 4) were all in the page already.

## Results at the end

- `second.py`: 40 of 40 in every scenario, with the seeds "practice" and "a".
- `judge/check.py` with the seeds "practice", "a", "b", "c": `reference.py`, `limits/fast.py`, `limits/slow.py`, `limits/late.py` 40 of 40 in every scenario; 41 of 41 wrong devices refused within 10 runs.

## Doubts that remain

- **Limits tighter than the protocol.** The Guide has only the 2 s per bit. 50 us, 5 us, 200 us and 5 ms are the test's own. They are stated in the page and fit the 110 us per bit of `entry.json`, so I left them.
- **Foreign packets go beyond `entry.json`,** whose role does not name them, and real calculators would answer some of the IDs used (02h, 03h, 82h, 83h). The page states the rule plainly, so it is fair, but it is the test's rule and not the calculator's.
- **Both wires low** is an abort after about 250 us in the Guide; here it is only a hang of 100 ms, as `entry.json` wants it. The page does not mention the abort.
- A real system reports a link error after a wrong sum; that it goes on to any next packet is a simplification.
- `hang_counted_from_packet` was refused only in run 7 of 10 with the seed "practice" (3 of 10 runs of "sums"). With few runs such a device could slip through by chance.
- That both wires low lead to giving up not *before* 90 ms can't be seen on the wires.
- Web pages were read through a tool that summarises them, not raw. The simulated chip itself was not run, only Python devices.
