"""What has to be in the flash so that the chip starts by itself: the host's own transfers, cut into blocks of 32 bytes.

  build([("w", 0x0000, words), ("w", 0x8080, [0x500])])      -> bytes, to be put at n * 4096 of the flash

The chip keeps the starts in it (G_CTRL) for the end: it does them when the whole image has arrived without a mistake
and the flash's pins are free again, unless bits 15 and 14 say at once."""

import lib.board  # noqa: F401  (puts sw/ on the path)
from braavos import regs as R

ROOM, BLOCK, STEP = 14, 32, 4096
AT_ONCE = 0xC000
G_CTRL = R.glob(R.G_CTRL)
STOP = ("w", G_CTRL, [0x6F0])                   # everything stands still and the byte-engine begins at word 0


def crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c << 1 ^ (0x07 if c & 0x80 else 0)) & 0xFF
    return c


def block(cmd, addr, words):
    assert 1 <= len(words) <= ROOM
    b = bytes([len(words) << 4 | cmd, addr >> 8, addr & 0xFF]) + b"".join(w.to_bytes(2, "big") for w in words)
    b = b.ljust(BLOCK - 1, b"\0")
    return b + bytes([crc8(b)])


def build(transfers, at_once=0):
    """The first `at_once` transfers may start something while the image is still on its way"""
    out = b""
    for i, (what, addr, words) in enumerate([STOP] + list(transfers)):
        if what == "r":
            out += b"".join(block(3, addr, [0]) for _ in range(words))
            continue
        words = list(words) if not isinstance(words, int) else [words]
        e, reg = divmod(addr - R.CSR_BASE, 0x20)
        if 0 <= e < 4 and reg == R.E_CTRL and len(words) == 1:      # a start of one engine doesn't wait, but the same by G_CTRL does
            addr, words = G_CTRL, [(1 if words[0] & 1 else 0x10) << e]
        if 0 < i <= at_once and addr == G_CTRL and words[0] & 0x10F:
            words[0] |= AT_ONCE
        for k in range(0, len(words), ROOM):
            out += block(2, addr + k, words[k:k + ROOM])
    return out + b"\xFF" * BLOCK
