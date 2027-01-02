Make a chip speak a protocol. You have never seen the chip. In your folder:

- `TASK.md`: the protocol, the chip's role in it, and the commands that the host gives
- `docs/`: the chip's manual. Start with `docs/first-program.md`; `docs/registers.md` and `docs/architecture.md` are the reference
- `examples/`: programs for other protocols; `sw/`: the two assemblers and the names of the registers
- `BENCH.md` and `bench.py`: the chip in simulation with the wires of a protocol, and how a solution must look (section "A solution"). `chip.so` is the simulated chip
(Scripts in `examples/` and links in `docs/` that need other folders of the chip's repository don't work here.)

Write **`solution.py`** (with program files beside it if you like). A judge that you can't see will run it against a partner that keeps to TASK.md, with random contents and timing within the limits of the page, and measures whether the chip keeps to it as well. So
write a test of your own first (`mytest.py`, section "A judge"), strict and with the limits of the page in it, and try the corners: fastest and slowest partner, long and short pauses, one exchange right after another, messages for others, errors.

Your **first submission is what counts**, and there is one: hand in only when you believe that it is right. If the protocol can't be done completely, hand in what comes closest and say what is missing.

Don't change `bench.py`, `chip.so`, `sw/` or `docs/`. Don't take the simulated chip or the bench apart to learn what the manual doesn't say; experiments with programs on it are fine. Don't use the web. Keep `DIARY.md`: when you started, what
you tried, which mistakes cost you time, and every place where the manual made you guess or was wrong.

Your answer: whether you believe that it works, what your own test says, how many instructions each engine uses, what the host has to do while the wires are busy, and the three things in the manual that cost you most.
