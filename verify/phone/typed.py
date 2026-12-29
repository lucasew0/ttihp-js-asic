"""From the phone to a made-up device, on the Verilog. ggwave itself sings (see ggtell.cpp), noise is added, a comparator turns the sound into one bit.

  python3 typed.py whole SEED 0 4     protocols 0 to 3: phone, noise as loud as the sound, chip, device (one to three minutes each)
  python3 typed.py normal SEED 0 4    the same at ggwave's slowest speed with noise 12 dB louder than the sound
  python3 typed.py say SEED 0 40      only from the bytes on: does the chip say it to the device as the protocol wants? (a second each)"""

import random
import sys

from answer import EAR, Chip, R  # isort: skip  (first: it sets the paths)
from air import comparator, message, np, phone, room, windows
from lesson import Lesson
from made_up import Protocol
from sing import ecc, redundancy


def listener(seed, i, shortest=(40, 4000)):
    """The i-th made-up protocol in which the device listens (the families in turn), its lesson, a message, and the text that somebody has to type"""
    k = 16 * (i // 7) + 8 + i % 7
    p, r = Protocol(seed, k, shortest), random.Random(f"{seed}/{k}/type")
    lesson, bits = Lesson(p), p.message(r)
    text = "".join("%04X" % w for w in lesson.send(bits))
    return p, lesson, bits, (text.lower() if r.random() < 0.5 else text).encode()


def whole(seed, i, speed="fastest", noise=0):
    p, lesson, bits, text = listener(seed, i)
    c, r = Chip(lesson, speed), np.random.default_rng(i)
    level = comparator(room(phone(text, speed), r, noise))
    c.listen(level)
    wrong = c.judge(bits)
    said = message(windows(np.concatenate([[0], level]), speed), len(text))
    return p, not wrong, f"{text.decode()}, {len(level) / 48000:.1f} s, {wrong or 'as the protocol wants'}, in numbers {'the same' if said == [text] else said}"


def normal(seed, i):
    return whole(seed, i, "normal", 12)


def say(seed, i, change=(), spoil=()):
    p, lesson, bits, text = listener(seed, i)
    c = Chip(lesson, change=change)
    c.sim.uio_in = 1 << EAR
    c.write(R.glob(R.G_CTRL), 0x200)
    data = list(text) + redundancy(text, ecc(len(text)))
    for k, x in spoil:
        data[k % len(data)] ^= x
    c.write(c.names["BYTES"], data)
    c.write(0, [0x9000 | 7 << 9 | c.names["check"]])            # begins where the bytes have come together
    c.out.clear()
    c.every_clock.append(c.look)
    c.write(R.glob(R.G_CTRL), 0x500)
    c.listen(np.zeros(int(48e3 * (300e-6 + 2.5 * p.size * 4 * p.pulse * 1e-9)) + 4, int))
    wrong = c.judge(bits)
    return p, not wrong, f"{text.decode()}, {wrong or 'right'}"


if __name__ == "__main__":
    what, seed, a, b = sys.argv[1:]
    good = 0
    for i in range(int(a), int(b)):
        p, right, more = globals()[what](seed, i)
        good += right
        if what != "say" or not right:
            print(p.name, p.family, f"{p.pulse:.0f} ns", "right" if right else "WRONG", more, sep=", ", flush=True)
    print(good, "right of", int(b) - int(a))
