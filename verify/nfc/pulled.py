"""The phone is pulled away at any moment, also in the middle of an answer. The device says something new while nobody is there; the next phone must be
told the last message, whole.

  python3 pulled.py SEED 0 40        a random device and a random moment each time
  python3 pulled.py SEED 0 40 late   always between a question and its answer"""

import sys

import phone
from phone import Table
from reader import Wrong


class Gone(Exception):
    pass


def pulled(seed, i, late=False, **k):
    """-> (right, what the second phone was told, what the device had said, how long after the last question it was pulled in us)"""
    t = Table(seed, i, **k)
    r, tag, rnd = t.phone, t.tag, t.rnd
    said, us = t.say(1)
    r.rest(us + 11000)
    ask, n, at = r.ask, [0], [None, None]
    which = rnd.randint(1, 7)                        # finding and choosing takes 6 questions, then come the pages

    def cut(data, *a, **k):
        n[0] += 1
        if n[0] == which:
            send = r.send

            def last(bits):
                end = send(bits)
                gone = end + (rnd.uniform(1000, 95000) if late else rnd.uniform(-1e5, 2e6))
                at[:] = gone, gone - end
                r.off = [x for x in r.off if x[1] < gone] + [(gone, 1e18)]
                r.send = send
                return end
            r.send = last
        got = ask(data, *a, **k)
        if at[0] is not None:
            raise Gone
        return got
    r.ask = cut
    try:
        r.find()
        r.message()
    except (Gone, Wrong, IndexError, ValueError):
        pass
    assert at[0] is not None
    r.ask, r.off, r.free = ask, [(at[0], 1e18)], tag.ns
    r.rest(500)
    more, us = t.say(rnd.randint(1, 3))
    said += more
    r.rest(us + 11000)
    r.off = []
    r.rest(rnd.uniform(5000, 6000))                  # a phone switches its field on and waits at least 5 ms
    try:
        r.find()
        got = t.shown()
    except Wrong as e:
        got = str(e)
    return got == said[-1], got, said, at[1] / 1000


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    good, refused = 0, 0
    for i in range(a, b):
        if phone.sure(seed, i) is False:
            refused += 1
            continue
        ok, got, said, us = pulled(seed, i, "late" in sys.argv)
        good += ok
        if not ok:
            what = got if isinstance(got, str) else f"message {said.index(got)} of {len(said)}" if got in said else "a mixture"
            print(i, phone.talker(seed, i)[0].family, f"pulled {us:.0f} us after a question:", what, flush=True)
    print(good, "of", b - a - refused, "and", refused, "refused beforehand")
