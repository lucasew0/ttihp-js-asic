You write a **test** for one protocol. Somebody else, who will never see your test, has to program a chip so that it takes part in this protocol. They get only the page `TASK.md` that you write, and your hidden test decides whether their
program works. You don't know the chip and need not: `BENCH.md` in your folder describes the bench, and `bench.py` runs your test against a device written in Python in the chip's place.

The protocol and the role of the chip are in `entry.json` (`role` is the chip's role; its text under `roles` is the scope: keep to it, no less and no more). Work from the protocol's public description, which you should look up on the web where you
can, and not from memory alone. If sources disagree, take the official one.

Write in your folder:

1. **`TASK.md`**, one to three pages: everything that a programmer needs, without a look at any other source. What the protocol is; the wires with their names, kinds (as in BENCH.md) and levels at rest; the bits, their order and their timing, with
   the limits that the chip has to keep and the limits that the other end will keep; frames, check bits with polynomial, start value and **one worked example that you have computed**; what happens in errors and with messages for
   others; and the **host commands** (name, arguments, result, when it may be given) by which the host passes contents to and from the chip. The host deals in contents (values, bytes, addresses), not in pictures of the wire. Say nothing about how
   one might program it, and don't mention that there is a list of scenarios. Everything that the test demands must stand in this page. If the protocol leaves something open, decide it here.
2. **`judge.py`**: 3 to 6 scenarios with random contents. The partner behaves as a real one: its speed and its pauses vary within what the protocol allows, drawn anew for each run, also near the limits. It measures the chip's timing against
   the limits in the task. Use the tolerances of the standard; where it gives none, set sensible ones and write them in the task. The chip moves a wire only every 8.33 ns and sees it up to 40 ns late, so leave room for that if the
   protocol's own limits do. Messages say what was expected and what came. A wrong or silent chip must give a failure, not an endless run. One run should take under 50 ms on the wires if the protocol allows it, 300 ms at most.
3. **`reference.py`**: a correct device in Python in the chip's role.
4. **`wrong/`**: at least ten copies of the reference with one mistake each, of the kind a programmer makes (bit order, a check bit, off by one bit, timing just outside the limit, answers to somebody else's address, a level at rest, a second
   message right after the first, the last value instead of the new one, ...). The judge has to refuse every one within 10 runs, and accept the reference in 40 of 40 runs of every scenario. Show it with a script `check.py`.
5. **`SOURCES.md`**: what you used, what you decided where sources were silent, and what the test leaves out.

Be fair: a program that does what TASK.md says must pass every time, and nothing may be demanded that TASK.md does not say. Be strict: a program that breaks a rule of TASK.md should fail.

Your answer: the scenarios in one line each, the numbers of `check.py`, and doubts that remain.
