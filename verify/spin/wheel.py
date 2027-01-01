"""Drive a quadrature A/B waveform into the chip and let it decode the encoder, by program alone.

Two ways, both on merged v0.1 with no chip change:

* `count_forward` -- a single bit-engine runs the x4 Gray cycle as a wait-based state machine and
  clicks (an `in`) on each forward edge; its rx_cnt (E_YCNT, <=31) is the count. Forward only; the
  simplest demonstration that the chip counts quadrature edges.

* `decode_motion` -- the full interface. A bit-engine is a plain 2-bit sampler: every tick it reads
  A and B and pushes the code (A<<1|B) to its RX FIFO. The byte-engine pops the codes and decodes
  direction with the standard identity dir = (oldA ^ newB) - (newA ^ oldB), which is +1 / -1 for a
  single Gray step and 0 for no change or an illegal diagonal, keeping a signed 16-bit position that
  it publishes to the host mailbox. Unbounded, bidirectional, and matched against the golden model.

A is lane 0 (from ui0), B is lane 1 (from ui1). An index Z and a speed estimate would add a third
lane and the timer (idea 103's edge stamps); left as extensions -- the A/B decoder is the core.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from lib.board import Board, R                 # noqa: E402
from braavos.bitasm import assemble as bits    # noqa: E402
from braavos.byteasm import assemble as byts   # noqa: E402
from design import CHIP, TOP                   # noqa: E402
import quad                                    # noqa: E402

A_UI, B_UI = 0, 1

# --- forward-only: wait for each forward edge and click ---
FORWARD = """
.wrap_target
        wait rise l1        ; 00 -> 01  (B rises)
        in   l0
        wait rise l0        ; 01 -> 11  (A rises)
        in   l0
        wait fall l1        ; 11 -> 10  (B falls)
        in   l0
        wait fall l0        ; 10 -> 00  (A falls)
        in   l0
.wrap
"""

# --- full interface: a 2-bit sampler feeding the byte-engine's software decoder ---
SAMPLER = """
.wrap_target
        in   l0
        in   l1
        push
.wrap
"""

_STATUS = R.eng(0, R.E_STATUS) & 0xFF
_RXFIFO = R.eng(0, R.E_RXFIFO) & 0xFF
_MBOX = 0xB0
# dir = (oldA ^ newB) - (newA ^ oldB); r1 last code, r2 signed position, r5 = 1 (shift amount)
DECODER = f"""
        ldi  r5, 1
        ldi  r1, 0
        ldi  r2, 0
loop:   in   r3, {_STATUS}
        andi r3, 0x20                   ; RX_READY?
        beq  loop
        in   r3, {_RXFIFO}              ; new code (A<<1|B)
        mov  r6, r3                     ; save new
        mov  r7, r3
        shr  r7, r5
        andi r7, 1                      ; newA
        andi r3, 1                      ; newB
        mov  r4, r1
        shr  r4, r5
        andi r4, 1                      ; oldA
        xor  r4, r3                     ; t1 = oldA ^ newB
        mov  r3, r1
        andi r3, 1                      ; oldB
        xor  r7, r3                     ; t2 = newA ^ oldB
        sub  r4, r7                     ; dir
        add  r2, r4                     ; position += dir
        mov  r1, r6                     ; last = new
        cmpi r4, 0
        beq  loop                       ; no change -> do not publish
        out  r2, {_MBOX}
        b    loop
"""


def _rd(b, a):
    v = b.read(a)
    return v[0] if isinstance(v, (list, tuple)) else v


def count_forward(steps, hold=2, div=1):
    """Drive `steps` forward quadrature steps; return the forward-engine's click count (rx_cnt)."""
    b = Board(CHIP, TOP, uio_in=0, ena=1)
    b.setup_engine(0, bits(FORWARD), div, 0, 0, 0, lanein0=R.lane_in(R.ui(A_UI), R.ui(B_UI)))
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(8)
    for a, bb, _z in quad.Encoder().trace([(+1, hold)] * steps):
        b.ui = (b.ui & ~0b11) | (a << A_UI) | (bb << B_UI)
        b.clock(hold)
    b.clock(8)
    return _rd(b, R.eng(0, R.E_YCNT)) & 0x1F


# a broken decoder (adds the direction terms instead of subtracting) -- a control that must disagree
BROKEN_DECODER = DECODER.replace("sub  r4, r7", "add  r4, r7")


def decode_motion(steps, clocks=150, div=32, program=DECODER):
    """Drive a motion (list of (+1/-1, _) steps); return the chip's signed decoded position."""
    b = Board(CHIP, TOP, uio_in=0, ena=1)
    b.setup_engine(0, bits(SAMPLER), div, 0, 0, 0, lanein0=R.lane_in(R.ui(A_UI), R.ui(B_UI)))
    b.write(0, byts(program)[0])
    b.write(R.glob(R.G_CTRL), 1 | 0x100)             # start the sampler (bit 0) and the byte-engine (bit 8)
    b.clock(40)
    pos = 0

    def drain():
        nonlocal pos
        for _ in range(12):
            if not (_rd(b, R.glob(R.MBOX_STAT)) & 0x80):   # b2h (byte -> host) not empty
                break
            pos = _rd(b, R.glob(R.MBOX))

    for a, bb, _z in quad.Encoder().trace(steps):
        b.ui = (b.ui & ~0b11) | (a << A_UI) | (bb << B_UI)
        b.clock(clocks)
        drain()
    b.clock(300)
    drain()
    return pos - 0x10000 if pos >= 0x8000 else pos


if __name__ == "__main__":
    for n in (1, 4, 20, 31):
        print(f"{n} forward steps -> rx_cnt {count_forward(n)}")
    for name, steps in [("fwd 20", [(+1, 1)] * 20), ("fwd6 back4", [(+1, 1)] * 6 + [(-1, 1)] * 4),
                        ("rev 5", [(-1, 1)] * 5)]:
        print(f"{name}: chip {decode_motion(steps)}  golden {quad.decode(quad.Encoder().trace(steps))['position']}")
