"""The chip of `signed/` once more, but one accident does not open its lock.

`signed/` believes a lesson when a comparison says that the signature is right. That is one instruction, and one accident is enough to get around it: a bit
of the program turns over, or a dip in the supply makes the chip leave out an instruction. (`lock.cpp` tries them all: `glitch.py`.)

Here two things have to be true that don't share an instruction:
- The comparison, as before; but whoever comes past it by accident runs into the refusal.
- What arrives from the wire is kept under a veil, a secret word of the key. The word that lifts the veil is not kept anywhere: it is worked out from the
  signature and right only if the signature is. Without it the lesson that somebody forged is rubbish, wherever in the program the chip ends up.
The checksum begins with secret words too, so that leaving it out altogether does not give a value that anybody knows."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "signed")]

import signed as S  # noqa: E402  (first: it sets the paths)
from lesson import seal  # noqa: E402

MORE = ("OPEN",)
KEYS = 1 + len(S.NAMES) + len(MORE)
VEIL, FIRST, SECOND, THIRD = (KEYS + i for i in (20, 19, 18, 17))        # four of the round keys
LEARN = "; the lesson in BUF is right"
HELPERS = S.T.FIRMWARE[S.T.FIRMWARE.index("; the next digit of r2"):]             # they stand where a wrong jump would otherwise land behind the last check
CHANGES = ((HELPERS, ""), (LEARN, HELPERS + LEARN)) + tuple((old, new.replace("VEIL", str(VEIL)).replace("FIRST", str(FIRST)).replace("SECOND", str(SECOND)).replace("THIRD", str(THIRD))) for old, new in (
    ("        st   r1, [r3]\n        addi r2, r2, 1\n", "        ld   r5, [r0+VEIL]\n        xor  r5, r1\n        st   r5, [r3]\n        ldi  r5, 0\n        addi r2, r2, 1\n"),
    ("        ld   r1, [r3]\n        st   r1, [r0+SIGN]\n        ld   r1, [r3+1]\n        st   r1, [r0+SIGN2]\n        st   r0, [r3] ",
     "        ld   r1, [r3]\n        ld   r5, [r0+VEIL]\n        xor  r1, r5\n        st   r1, [r0+SIGN]\n        ld   r1, [r3+1]\n        xor  r1, r5\n"
     "        st   r1, [r0+SIGN2]\n        st   r5, [r3] "),
    ("        ldi  r1, 0\n        ldi  r2, 0\ntwo_:   ld   r3, [r6]\n        xor  r1, r3\n        ld   r3, [r6+1]\n        xor  r2, r3\n",
     "        ld   r1, [r0+FIRST]\n        ld   r2, [r0+SECOND]\ntwo_:   ld   r5, [r0+VEIL]\n        ld   r3, [r6]\n        xor  r3, r5\n        xor  r1, r3\n"
     "        ld   r3, [r6+1]\n        xor  r3, r5\n        xor  r2, r3\n"),
    ("        xor  r1, r3\n        ld   r3, [r0+SIGN2]\n        xor  r2, r3\n        or   r1, r2\n        beq  known\n        li   r1, 0xFFFF\n        st   r1, [r0+DEAF]\n        jal  r7, never\nknown:  out  r0, CTRL1\n", """\
        xor  r1, r3
        st   r1, [r0+OPEN]              ; one half is the veil, if the signature is right
        ld   r3, [r0+SIGN2]
        xor  r2, r3
        ld   r3, [r0+THIRD]
        xor  r2, r3
        ld   r3, [r0+VEIL]
        xor  r1, r3
        or   r1, r2                     ; both halves are compared at once, or the time would tell which one is right (`../whisper/`)
        beq  known
refuse: li   r1, 0xFFFF
        st   r1, [r0+DEAF]
        jal  r7, never
        jal  r7, never
known:  ld   r5, [r0+OPEN]
        li   r3, BUF
bare:   ld   r1, [r3]                   ; only now is there anything to be read
        xor  r1, r5
        st   r1, [r3]
        addi r3, r3, 1
        ld   r1, [r0+STOP]
        sub  r1, r3
        bcc  bare
        ld   r5, [r0+OPEN]
        ld   r3, [r0+VEIL]
        sub  r3, r5
        bne  refuse                     ; whoever came here some other way
        st   r0, [r0+OPEN]
        out  r0, CTRL1
""")))


def image(key, change=()):
    return S.image(key, CHANGES + tuple(change), MORE)


def start(board, key, change=()):
    return S.start(board, key, CHANGES + tuple(change), MORE)


def signature(key, words):
    kept = S.round_keys(key)[::-1]
    x, y = S.signature(key, [words[0] ^ kept[FIRST - KEYS], words[1] ^ kept[SECOND - KEYS], *words[2:]])
    return [x ^ kept[VEIL - KEYS], y ^ kept[THIRD - KEYS]]


def sign(key, lesson):
    body = lesson[:-2]
    return seal(body + signature(key, body))


if __name__ == "__main__":
    print(image([1, 2, 3, 4])[2], "of 512 words;", S.image([1, 2, 3, 4])[2], "without this")
