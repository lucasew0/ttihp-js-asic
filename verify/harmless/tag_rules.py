"""What `nfc/` (the chip as an NFC tag that says what a device has said) may do, whatever the field, the reader and the device do"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "nfc")]

import z3  # noqa: E402
from walk import Rules, Walk  # noqa: E402  (first, `kin/` has another one)
import nfctag  # noqa: E402
from nfctag import R  # noqa: E402

CELLS = 0, 0xAA, 0xAA00                 # what the answering engine is ever given: nothing, a 0 and a 1


def within(v, low, end):
    return z3.And(z3.UGE(v, low), z3.ULT(v, end))


def among(v, *values):
    return z3.Or(*(v == x for x in values))


def returns(words, labels, name):
    """The places behind the calls of `name`"""
    return [a + 1 for a, w in enumerate(words) if w >> 12 == 9 and w & 511 == labels[name]]


def rules(words, at, count, pages):
    IN, N, LEFT, LINK, STATE, BACK, FRAME, NEW, TEXT, HEX, ATQA, ONE, TWO, MEMORY = (at[n] for n in (
        "IN N LEFT LINK STATE BACK FRAME NEW TEXT HEX ATQA LEVEL1 LEVEL2 MEMORY").split())
    variables = range(at["STATE"], at["HOLD"] + 1)
    end_of_data = MEMORY + 4 * pages + 12
    begins, (more,) = returns(words, at, "begin"), returns(words, at, "more")
    puts = returns(words, at, "put")
    after_first, after_cell = (next(a for a in puts if a > at[n]) for n in ("begin", "is1"))
    after_end = next(a for a in puts if a > at["end"])
    assert {after_first, after_cell, after_end} == set(puts) and len(begins) == 2
    say, read = sorted(begins, key=lambda a: abs(a - at["say"]))
    parts = [(ATQA, 2), (ONE + 1, 5), (ONE + 6, 3), (TWO + 1, 5), (TWO + 6, 3)]               # everything that `say` ever says

    def always(s):
        return z3.And(within(s.at(LEFT), 1, count + 1), z3.ULE(s.at(N), 9), z3.ULE(s.at(STATE), 4), among(s.at(BACK), 0, 4))

    def clean(s):
        return z3.And(always(s), z3.Or(s.at(IN) == 0, z3.ULT(s.reg(2), 9)))

    def figure(s):
        done = count - s.reg(4)
        return z3.And(always(s), s.at(IN) == 0, within(s.reg(4), 1, count + 1), s.reg(2) == NEW + done, s.reg(3) == TEXT + 4 * done)

    def digit(s):
        done = count - s.reg(4)
        return z3.And(always(s), s.at(IN) == 0, within(s.reg(4), 1, count + 1), s.reg(2) == NEW + done,
                      z3.Or(*(z3.And(s.reg(6) == 12 - 4 * k, s.reg(3) == TEXT + 4 * done + k) for k in range(4))))

    def same(s):
        k = s.reg(6) - FRAME
        return z3.And(always(s), s.at(IN) == 0, within(k, 2, 7), z3.Or(z3.And(s.reg(4) == 1, s.reg(5) == ONE + k - 1), z3.And(s.reg(4) == 2, s.reg(5) == TWO + k - 1)))

    def a_page(a):
        return z3.And(within(a, MEMORY, MEMORY + 4 * pages), (a - MEMORY) & 3 == 0)

    def total(s):
        return z3.And(always(s), s.at(IN) == 0, within(s.reg(4), 1, 17), a_page(s.reg(5)), s.reg(3) == s.reg(5) + 16 - s.reg(4))

    def chars(s):
        """r4 characters from r5 on are the rest of something that a tag may say, and the way back is known"""
        r4, stop = s.reg(4), s.reg(5) + s.reg(4)
        return z3.And(always(s), z3.Or(
            z3.And(s.at(LINK) == say, z3.Or(*(z3.And(within(r4, 1, n + 1), stop == a + n) for a, n in parts))),
            z3.And(s.at(LINK) == read, within(r4, 1, 17), a_page(stop - 16)),
            z3.And(s.at(LINK) == more, within(r4, 1, 3), stop == FRAME + 2)))

    def cells(s):
        return z3.And(chars(s), within(s.reg(2), 1, 10))

    def put(s):
        return z3.And(among(s.reg(3), *CELLS), z3.Or(z3.And(s.reg(6) == after_first, chars(s)), z3.And(s.reg(6) == after_cell, cells(s)),
                                                     z3.And(s.reg(6) == after_end, s.reg(3) == 0, always(s))))

    def stores(a, value, loads):
        figures = [z3.And(within(x, HEX, HEX + 16), v == value) for x, v in loads]
        return z3.Or(within(a, variables[0], variables[-1] + 1), within(a, FRAME, FRAME + 10), within(a, NEW, NEW + count),
                     z3.And(within(a, TEXT, TEXT + 4 * count), z3.Or(*figures)))                    # into the address only figures from the table

    heads = dict(word=clean, look=lambda s: z3.And(clean(s), within(s.reg(4), 1, 9)), figure=figure, digit=digit, same=same, sum=total,
                 chars=chars, cells=cells, put=put, gone=always)
    return Rules(heads=heads, stores=stores, track=(IN, N, LEFT, LINK, STATE, BACK, at["HOLD"]), data=range(1, end_of_data),
                 ports={at["POLY"]: lambda v: v == 0x8408, at["CRC"]: lambda v: v == 0x42F, at["VALUE"]: lambda v: v == 0x6363, at["FEED"]: None,
                        at["FLAGS3"]: lambda v: among(v, 0x100, 0x200), at["CTRL3"]: lambda v: v == 2, at["TX3"]: lambda v: among(v, *CELLS),
                        at["CTRL1"]: lambda v: v == 2},
                 reads={at[n]: None for n in ("STATUS0", "RX0", "STATUS1", "RX1", "STATUS3", "VALUE", "BITS1", "LANES2")})


def walk(count=1, again=True, change=(), code=None):
    words, at = nfctag.image(nfctag.SITE, list(nfctag.UID), count, again, change)
    ports = dict(STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, CTRL1=R.eng(1, 0) & 0xFF, STATUS1=R.eng(1, R.E_STATUS) & 0xFF, RX1=R.eng(1, R.E_RXFIFO) & 0xFF, BITS1=R.eng(1, 0x18) & 0xFF, LANES2=R.eng(2, 0x19) & 0xFF,
                 CTRL3=R.eng(3, 0) & 0xFF, FLAGS3=R.eng(3, R.E_FLAGS) & 0xFF, STATUS3=R.eng(3, R.E_STATUS) & 0xFF, TX3=R.eng(3, R.E_TXFIFO) & 0xFF,
                 CRC=R.CRC0, POLY=R.CRC0 + 1, VALUE=R.CRC0 + 5, FEED=R.CRC0 + 7)
    size = len(nfctag.ndef(nfctag.SITE + "#" + "0" * 4 * count))
    pages = (size + 16 + 7) // 8 * 2
    code = code or words
    return Walk(code, {k: v for k, v in at.items() if k.islower() and v < len(words)}, rules(words, at | ports, count, pages))


if __name__ == "__main__":
    for count in map(int, sys.argv[1:] or range(1, 7)):
        for again in (False, True):
            w = walk(count, again)
            ways = w.all()
            left = set(range(len(w.code))) - set(w.rules.data) - w.instructions
            print(count, again, len(w.code), "words,", len(w.instructions), "of the program,", sum(p for _, p in ways.values()), "paths, never reached:", sorted(map(w.place, left)), flush=True)
