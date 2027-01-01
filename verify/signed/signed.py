"""A device brings its own driver, and the chip only believes the maker it knows.

In `teach/` whoever can touch the wire can teach the chip. Here a lesson carries a signature: 32 bits that only somebody with the key can work out
(SPECK32/64 as a chained checksum, a CBC-MAC; the first word says how long the lesson is, so no lesson is the beginning of another one). The chip looks
at it before anything of the lesson is used. After a wrong one it takes no lesson at all for a while, 0.1 seconds or more, so that nobody can try all
signatures; the device that is already plugged in works on.

The key is one for maker and chip, loaded with the program by the chip's owner. Everything else is `teach/`: what a lesson may reach is limited there."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../teach")]

import teach as T  # noqa: E402  (first: it sets the paths)
from teach import HEAD, MAGIC, UNIT, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

NAMES = T.NAMES + ["DEAF", "STOP", "SIGN", "SIGN2"]
CHIP_KEY = [0x1918, 0x1110, 0x0908, 0x0100]          # for the tests, from the paper on SPECK
CHIP_IV = [0xACE1, 0x2B7F]                           # the secret start of the CBC-MAC: loaded with the key, never on the wire
#                                                      (a model of the chip's switching recovers the key when this start is 0, 0 and
#                                                       the attacker knows the first words; a secret start removes that known input.
#                                                       In practice the owner picks a fresh random pair; these two are only for the tests.)
KEYS = 1 + len(NAMES) + len(CHIP_IV)    # first round key's word, after the names and the two secret IV words
assert KEYS < 32

CHECK = """
; the lesson came over whole. But does it come from somebody who has the key?
learn:  li   r6, BUF
        ld   r3, [r0+END]
        add  r3, r6
        addi r3, r3, -4
        st   r3, [r0+STOP]
        ld   r1, [r3]
        st   r1, [r0+SIGN]
        ld   r1, [r3+1]
        st   r1, [r0+SIGN2]
        st   r0, [r3]                   ; (a lesson of an odd length is filled up with a 0)
        ld   r1, [r0+IV0]               ; start the CBC-MAC from the secret IV, not 0, 0
        ld   r2, [r0+IV1]
two_:   ld   r3, [r6]
        xor  r1, r3
        ld   r3, [r6+1]
        xor  r2, r3
        addi r6, r6, 2
        ldi  r3, 21
speck:  mov  r5, r1
        shri r5, 7
        shli r1, 9
        or   r1, r5
        add  r1, r2
        ld   r5, [r3+KEYS]
        xor  r1, r5
        mov  r5, r2
        shri r5, 14
        shli r2, 2
        or   r2, r5
        xor  r2, r1
        addi r3, r3, -1
        bpl  speck
        mov  r5, r6
        ld   r3, [r0+STOP]
        sub  r5, r3
        bcs  two_
        ld   r3, [r0+SIGN]
        xor  r1, r3
        ld   r3, [r0+SIGN2]
        xor  r2, r3
        or   r1, r2
        beq  known
        li   r1, 0xFFFF
        st   r1, [r0+DEAF]
        jal  r7, never
"""
CHANGES = (("top:    in   r1, STATUS\n", "top:    ld   r1, [r0+DEAF]\n        beq  ears\n        addi r1, r1, -1\n        st   r1, [r0+DEAF]\nears:   in   r1, STATUS\n"),
           ("fresh:  st   r0, [r0+COUNT]\n        b    device\n", "fresh:  ld   r1, [r0+DEAF]\n        bne  device\n        st   r0, [r0+COUNT]\n        b    device\n"),
           ("begin:  st   r0, [r0+LEFT]\n", "begin:  st   r0, [r0+LEFT]\n        st   r0, [r0+DEAF]\n"),
           ("        b    learn\n", "        jal  r7, learn\n"),
           ("learn:  out  r0, CTRL1\n", CHECK + "known:  out  r0, CTRL1\n"))


def speck(keys, x, y):
    for k in keys:
        x = ((x >> 7 | x << 9) + y & 0xFFFF) ^ k
        y = (y << 2 | y >> 14) & 0xFFFF ^ x
    return x, y


def round_keys(key):
    """Of SPECK32/64 (Beaulieu and others, 2013), from four words, in the order in which they are used"""
    a, k = list(key[:3])[::-1], key[3]
    out = [k]
    for i in range(21):
        a.append((k + (a[i] >> 7 | a[i] << 9) & 0xFFFF) ^ i)
        k = (k << 2 | k >> 14) & 0xFFFF ^ a[-1]
        out.append(k)
    return out


def signature(key, words, iv=None):
    iv = CHIP_IV if iv is None else iv
    x, y, keys = iv[0], iv[1], round_keys(key)
    words = list(words) + [0] * (len(words) % 2)
    for a, b in zip(words[::2], words[1::2]):
        x, y = speck(keys, x ^ a, y ^ b)
    return [x, y]


def sign(key, lesson):
    """A lesson of `teach/` (its words with the checksum) with the maker's signature before the checksum"""
    from lesson import seal
    body = lesson[:-2]
    return seal(body + signature(key, body))


def image(key, change=(), more=(), iv=None):
    """`more`: names of further words that the program keeps"""
    iv = CHIP_IV if iv is None else iv
    e0, e1 = R.eng(0, 0) & 0xFF, R.eng(1, 0) & 0xFF
    kept = [*NAMES, *more, "IV0", "IV1"]
    names = {n: 1 + i for i, n in enumerate(kept)} | {"KEYS": 1 + len(kept)}
    assert names["KEYS"] < 32
    ports = dict(STATUS=e0 + R.E_STATUS, FLAGS=e0 + R.E_FLAGS, RX=e0 + R.E_RXFIFO, CTRL1=e1, START1=e1 + R.E_START, WRAP1=e1 + 2, DIV1=e1 + R.E_DIV_INT, FRAC1=e1 + 4,
                 SHIFT1=e1 + 5, CODE1=e1 + 6, LANES1=e1 + 7, IN1=e1 + 8, IN1B=e1 + 9, SIDE1=e1 + 10, STATUS1=e1 + R.E_STATUS, TX1=e1 + R.E_TXFIFO, RX1=e1 + R.E_RXFIFO,
                 LEVELS1=e1 + R.E_PC, PIN1=R.G_PINSEL + 1, PIN2=R.G_PINSEL + 2, PIN3=R.G_PINSEL + 3, PINS=R.G_PINSEL + R.uo(T.SCRATCH), KNOWN=0xB2,
                 BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCLO=0x95, CRCHI=0x96, BUF=512 - HEAD - 32 - 4)
    text = T.FIRMWARE
    for old, new in CHANGES + tuple(change):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    text = text.format(magic=MAGIC, rest=HEAD + 4, head=HEAD, own=R.uo(T.SCRATCH), pull=assemble("pull").words[0])
    data = [0] * len(kept) + round_keys(key)[::-1]
    data[names["IV0"] - 1], data[names["IV1"] - 1] = iv        # the secret CBC-MAC start, stored with the key
    code, labels = basm(text.replace(".space", "\n".join(f".word {w}" for w in data)), origin=0, consts={**names, **ports})
    assert len(code) <= ports["BUF"], len(code)
    return code, {**labels, **ports, **names}, len(code)


def start(board, key, change=(), more=()):
    """All that the chip's owner does"""
    code, names, _ = image(key, change, more)
    board.write(R.SRAM_BASE, code)
    board.setup_engine(0, assemble(T.EAR), div=UNIT // 2, shift=R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False), lanein0=R.lane_in(R.uio(0)))
    board.write(0x8090, [31 | 1 << 6 | 1 << 9, 0x1DB7, 0x04C1, 0xFFFF, 0xFFFF])
    board.write(R.glob(R.G_CTRL), 0x501)
    return names


if __name__ == "__main__":
    print(image([1, 2, 3, 4])[2], "of 512 words, and", HEAD + 32 + 4, "for the lesson")
