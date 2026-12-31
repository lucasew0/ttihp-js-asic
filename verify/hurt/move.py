"""A program that was written for some engines, on others: what a host sends, with the engines renamed.

`moved(data, place)`: one transfer of the host; engine e becomes engine place[e]. Bit programs, registers, starts, output pins and CRC units
are renamed, and in a byte program that is loaded at address 0 its ports and events. A byte program that works out ports or starts
engines by itself has to be renamed by hand. Any tests of ours with their programs on other engines:

  PLACE=2310 PYTHONPATH=. python -m pytest -p hurt.move heldout"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]


def bits(v, place):
    return sum((v >> e & 1) << place[e] for e in range(4))


def instruction(w, place):
    op = w >> 12
    if op in (6, 7) and not w & 0x80:
        return w & ~0x60 | place[w >> 5 & 3] << 5
    if op == 11:
        return w & ~15 | bits(w, place)
    return w


def word(a, w, place):
    if a == 0x8080:
        return w & ~0xFF | bits(w, place) | bits(w >> 4, place) << 4
    if 0x8082 <= a < 0x8090:
        return w & ~12 | place[w >> 2 & 3] << 2
    if a in (0x8090, 0x80A0):
        return w & ~0x180 | place[w >> 7 & 3] << 7
    return w


def moved(data, place):
    data = bytes(data)
    if len(data) < 3 or data[0] not in (2, 3):
        return data
    a = data[1] << 8 | data[2]
    to = a & ~0x60 | place[a >> 5 & 3] << 5 if 0x4000 <= a < 0x4080 or 0x8000 <= a < 0x8080 else a
    if data[0] == 2:
        words = [data[i] << 8 | data[i + 1] for i in range(3, len(data) - 1, 2)]
        words = [instruction(w, place) if a == 0 else word(a + k, w, place) for k, w in enumerate(words)]
        data = bytes([2, 0, 0]) + b"".join(w.to_bytes(2, "big") for w in words)
    return bytes([data[0], to >> 8, to & 255]) + data[3:]


if "PLACE" in os.environ:
    from lib.board import Board

    PLACE = [int(c) for c in os.environ["PLACE"]]
    assert sorted(PLACE) == [0, 1, 2, 3]
    transfer = Board.transfer
    Board.transfer = lambda self, data: transfer(self, moved(data, PLACE))
