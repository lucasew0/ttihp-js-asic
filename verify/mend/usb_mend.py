"""Mends low-speed USB data packets that the listener of test/test_usb_ls.py has written to the SRAM. Same method as mend.py."""

import random

from mend import R, assemble, basm, cores  # noqa: F401  (also sets the paths)
import test_usb_ls as fw
from lib.board import run
from protocols import usb_ls as usb

# The end of a packet, with patience: both wires low for 1.3 us of the 1.33 - a short pulse on one wire is not the end.
END_OF_PACKET = """
.wrap_target
low:    wait low l0
        ld x {times}
again:  jmp pin l1 low
        jmp pin l0 low
        jmp x-- again
        push
        wait high l0
.wrap
"""
TIMES = 5
LOG, MARK, EMPTY = 72, 0x8000, 0xDEAD

# A pulse on the wires turns two neighbouring bits, as USB sends a 0 as a change. The type byte is not covered by the CRC.
MEND = """
VALUE = 0xA5
FEED  = 0xA7
        b    begin
        .word 0                     ; END: where the packet stops
begin:  li   r6, LOG
packet: ld   r1, [r6]
        li   r2, 0xDEAD
        xor  r2, r1
        bne  p1
        halt
p1:     li   r1, 0xFFFF
        out  r1, VALUE
        addi r4, r6, 0
p2:     ld   r1, [r4]
        bmi  p4                     ; the mark after the packet
        mov  r3, r4
        sub  r3, r6
        cmpi r3, 2                  ; SYNC and type
        bmi  p3
        out  r1, FEED
p3:     addi r4, r4, 1
        b    p2
p4:     st   r4, [r0+END]
        sub  r4, r6
        addi r4, r4, -2             ; bytes with the CRC
        cmpi r4, 2
        bmi  next
        ld   r1, [r6+1]
        andi r1, 3
        cmpi r1, 3
        bne  next                   ; no data packet
        in   r2, VALUE
        li   r1, 0x800D
        xor  r2, r1
        beq  next
        shli r4, 3
        addi r3, r4, -1
        li   r5, {two}
        li   r1, 0x8005
walk:   mov  r4, r5
        xor  r4, r2
        beq  found
        add  r5, r5
        bcc  w1
        xor  r5, r1
w1:     addi r3, r3, -1
        bne  walk
        b    next
found:  call flip                   ; bit r3 and its left neighbour, both from 0
        addi r3, r3, -1
        call flip
next:   ld   r6, [r0+END]
        addi r6, r6, 1
        b    packet
flip:   mov  r4, r3
        shri r4, 3
        add  r4, r6
        mov  r2, r3
        andi r2, 7
        ldi  r1, 1
        shl  r1, r2
        ld   r5, [r4+2]
        xor  r5, r1
        st   r5, [r4+2]
        ret
"""


def step(crc):
    return (crc << 1 ^ (0x8005 if crc & 0x8000 else 0)) & 0xFFFF


def listen(waves, mending, receiver=None):
    """`waves`: packets as (D+, D-) edges in ns from their start, after a rest. Returns what the SRAM holds for each packet."""
    b = cores.bench_chip()
    b.ui = usb.J[0] << 1 | usb.J[1]
    b.host.set_input = lambda pin, level: None
    run(fw.setup_rx(b.host))
    if receiver:
        b.setup_engine(fw.RX, assemble(receiver), div=fw.BIT_CLOCKS // 4, shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                       code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True), lanein0=R.lane_in(R.ui(0), R.ui(1)))
    b.setup_engine(fw.EOP, assemble(END_OF_PACKET.format(times=TIMES)), div=fw.EOP_DIV, shift=R.shift_cfg(autopush=False, autopull=False),
                   lanein0=R.lane_in(R.ui(0), R.ui(1)))
    words, _ = fw.basm(fw.SNIFFER, consts=dict(LOG=LOG))
    b.write(R.SRAM_BASE + LOG, [EMPTY] * (512 - LOG))
    b.write(R.SRAM_BASE, words)
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << fw.RX | 1 << fw.EOP)
    for wave in waves:
        start = b.ns + 4 * usb.BIT_NS
        for t, v in wave:
            while b.ns < start + t:
                b.clock()
            b.ui = v[0] << 1 | v[1]
        b.clock(80)
    b.clock(400)
    if mending:
        b.write(R.glob(R.G_CTRL), 0x600)
        b.write(R.glob(R.CRC1), [15 | 1 << 10, 0x8005, 0, 0, 0, 0, 0])
        one = step(0x8000)
        code, _ = basm(MEND.format(two=one ^ step(one)), consts=dict(LOG=LOG, END=1))
        assert len(code) <= LOG, len(code)
        b.write(R.SRAM_BASE, code)
        b.write(R.glob(R.G_CTRL), 0x100)
        for _ in range(500):
            b.clock(2000)
            if not b.read(R.glob(R.G_CTRL)) & 0x100:
                break
        else:
            raise AssertionError("the mender does not come to an end")
    got, cur = [], []
    for w in b.read(R.SRAM_BASE + LOG, 512 - LOG):
        if w == EMPTY:
            break
        if w == MARK:
            got.append(bytes(cur[1:]))
            cur = []
        else:
            cur.append(w & 0xFF)
    return got


def pulse(wave, at, length, wires):
    """The wires (0: D+, 1: D-) show the opposite for `length` ns."""
    def level(t):
        return [v for t0, v in wave if t0 <= t][-1]
    times = sorted({t for t, _ in wave} | {at, at + length})
    out = []
    for t in times:
        v = level(t)
        if at <= t < at + length:
            v = tuple(1 - x if i in wires else x for i, x in enumerate(v))
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out


def count(got, sent):
    """(right, accepted but wrong): the CRC and the two halves of the type byte fit."""
    good = [g for g in got if usb.check_bytes(g) == []]
    return sum(g in sent for g in good), sum(g not in sent for g in good)
