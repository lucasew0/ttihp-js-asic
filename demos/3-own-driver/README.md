# A device that brings its own driver

Plug in a device that speaks a protocol nobody has written down. Its first message is a small program. The chip takes the program from the wire, checks it,
runs it on one of its engines, and from then on speaks the device's language. Neither the chip nor its host is told anything.

![The lesson, and then a question and an answer in the device's own protocol](wave.svg)

    python demos/3-own-driver/run.py                    # 96 protocols made up by chance, 20 s
    python demos/3-own-driver/run.py --seed yourname    # any word gives 96 new ones
    python demos/3-own-driver/run.py --tell 7           # one of them in words, with its program

| | Result |
|---|---|
| Protocols that the chip speaks after the lesson, three messages each | 96 of 96 (seed `demo`) |
| A larger run, seed `second`, 320 protocols | 318 of 320. Both misses have pulses of 40 to 42 ns, 2.5 clocks of the chip |
| Control: the chip was taught another protocol of the same kind | 1 of 96 understood, by luck |
| Damaged lessons, one to three flipped bits | 80 of 80 change nothing, and the right one is then understood |

Chance picks the kind (eight families, from start and stop bits to Manchester, pulse lengths and clocked data), the bit time from 40 ns to 4 us, word
length, number of words, polarity and direction. The made-up device is up to 1.5 % off (3 % where pulse lengths count) and its edges shake.

**The judge** is [`made_up.py`](../../verify/teach/made_up.py). It knows the protocol and nothing about the chip: messages must come out bit for bit, and what the
chip sends must have every edge in its place.

**A lesson can do no harm.** Whatever it says, it reaches one engine and three wires. [`verify/harmless`](../../verify/README.md) proves that no signal on the wire
leads the program out of its own places.

**What this does not show.** It is simulation of the chip's Verilog, not hardware. The chip knows one thing beforehand: how a lesson looks on the wire. The device's maker writes the lesson;
here [`lesson.py`](../../verify/teach/lesson.py) does it, which was written together with the chip's program. The eight families are ours too.
