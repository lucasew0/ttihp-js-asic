"""python lamp/real_time.py [number]     one lesson at the speed of a real screen: about 600 million clocks of the chip, some minutes

Everywhere else the light is 1,000 times faster, and so are eye and ear."""

import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from screen import CLOCK_NS, Held, Room  # noqa: E402  (first: it sets the paths)
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402
from plug import talk  # noqa: E402

if __name__ == "__main__":
    i = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    p, room, begin = Protocol("real", i), Room(f"real {i}", white=20), time.time()
    lesson, b = Lesson(p), Held(room, slow=1000)
    b.teach(lesson.words, p.rest)
    seconds, learned = b.n * CLOCK_NS * 1e-9, b.learned()
    b.allowed = 0xE
    b.heard()
    r = random.Random(i)
    print(f"{i} {p.dir} {p.family}: {seconds:.1f} s of the chip's time in {time.time() - begin:.0f} s, lessons learned {learned}, showings {b.shows}, "
          f"wrong messages {sum(talk(b, p, lesson, r) is not None for _ in range(5))} of 5", flush=True)
