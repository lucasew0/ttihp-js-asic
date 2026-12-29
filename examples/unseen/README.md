# Can somebody program this chip from its documentation alone?

We tried it. On December 29, 2026 a new AI session got a folder with [`docs`](../../docs), [`examples`](..), the assemblers in [`sw`](../../sw), the page of rules of an
[invented bus](../../demos/1-spec-to-wire/SPEC.md), and a checker. It got no Verilog and none of our own programs for that bus. The task: make the chip a sensor on this bus, at address 5, without a host.

| | |
|---|---|
| Runs of the checker that failed | none |
| From the start to 200 of 200 right exchanges | 2 minutes |
| Judged again by us: [`run.py`](run.py), 4,000 new exchanges | 4,000 right |
| Judged by the second judge, which its author never saw: `run.py --second` | 480 of 480 requests right |
| Size | 22 + 18 words for two bit-engines, 28 words and 8 registers for the byte-engine |

Its solution is not ours: it uses two engines and two lanes on one wire, ours one engine and a trick with the time of reading.

**What this does not show.** The reader was the same AI model that helped us to build the chip, in a session that knew nothing of the work. A person needs longer. We had also written the tutorial after solving this bus,
though for another protocol. And it is one bus, tried once.

**What it cost the documentation.** It wrote down ten places where it had to guess ([its diary](DIARY.md)): how a checksum is set up, whether an event stays, what `undo` leaves behind. Those are now answered in
[first-program.md](../../docs/first-program.md) and [architecture.md](../../docs/architecture.md).

[`mine.py`](mine.py), [`mine.bit`](mine.bit), [`mine_send.bit`](mine_send.bit), [`mine.byte`](mine.byte), [`DIARY.md`](DIARY.md) and [`attempts.log`](attempts.log) are as it left them.
