"""python lcd/plants.py: mistakes planted in the program, one at a time. Each has to spoil the text or make the display complain"""

import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import study                                                    # noqa: E402
from display import PROGRAM                                     # noqa: E402
from expect import glass                                        # noqa: E402

TEXT = "Hello, Braavos!\nT=23.5 C\r\nthis line is longer than the glass\nend\n" + "".join(chr(33 + i * 7 % 90) for i in range(300)) + "\nok"


def but(old, new):
    assert PROGRAM.count(old) == 1, old
    return dict(text=PROGRAM.replace(old, new))


PLANTS = {
    "30 ms before the first word": but("ldi r5, 50", "ldi r5, 30"),
    "3 ms after the first 3": but("ldi r5, 5 ", "ldi r5, 3 "),
    "2 ms after clearing": but("ldi r5, 3 ", "ldi r5, 2 "),
    "37 us a letter, right for 270 kHz only": dict(SHORT=2220),
    "45 us a letter": dict(SHORT=2500),
    "never switched on": but("ldi r2, 0x0C", "ldi r2, 0x08"),
    "one line": but("ldi r2, 0x28", "ldi r2, 0x20"),
    "not cleared": but("        ldi r2, 0x01            ; clear\n        call byte\n", ""),
    "to the left": but("ldi r2, 0x06", "ldi r2, 0x04"),
    "two threes": but("        ldi r2, 3\n        call nibble\n        ldi r2, 2 ", "        ldi r2, 2 "),
    "E without its wait": but("        ldi r1, HIGH\n        call wait\n        out r6", "        out r6"),
    "RS together with E": but("        out r6, CTRL_PINS       ; RS", "        nop     ; "),
    "halves of a byte swapped": but("        shri r2, 4\n        call strobe\n        ld r2, [r0+LOW]\n", "        call strobe\n        ld r2, [r0+LOW]\n        shri r2, 4\n"),
    "second line at 0x20": but("full:   ldi r1, 0x40", "full:   ldi r1, 0x20"),
    "no blanks at the end of a line": but("blank:  cmpi r4, 16\n", "blank:  cmpi r4, 16\n        b full\n"),
    "17 letters a line": but("show:   cmpi r4, 16", "show:   cmpi r4, 17"),
    "the ring ends a word early at one end": but("        li r2, END", "        li r2, 0x1FF"),
    "the first waiting letter never turns": but("        li r1, RING\ntaken:", "taken:"),
    "the next free place never turns": but("        li r3, RING\nstore:", "store:"),
    "no look for new letters during a wait": but("poll:   in r2, STATUS\n        andi r2, 0x20", "poll:   in r2, STATUS\n        andi r2, 0"),
}


def one(name):
    got, wrong = study.read(TEXT, 57600, **(PLANTS[name] if name else {}))
    return name, got == glass(TEXT), wrong[:1]


if __name__ == "__main__":
    with multiprocessing.Pool() as pool:
        rows = pool.map(one, [None, *PLANTS], chunksize=1)
    for name, right, wrong in rows:
        print("right, no complaint" if right and not wrong else f"text {'right' if right else 'spoiled'}, {wrong[0][1] if wrong else 'no complaint'}", "|", name or "the program as it is")
    print(sum(not r or bool(w) for _, r, w in rows[1:]), "of", len(PLANTS), "noticed")
