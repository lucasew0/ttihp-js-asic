"""The chip SENDS 8b/10b by program alone (idea 77). A byte-engine program encodes a byte stream into
10-bit 8b/10b symbols with running disparity, from the compact sub-block tables in SRAM; a bit-engine
streams the symbols onto a pin. codec.py is the Python codec that judges it. The chip's tables
are made from the ones in codec.py, so a wrong table entry would show only as a broken rule of the code (balance,
run length, two bytes with one symbol), not as a difference between the two."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(HERE, "..", x) for x in ("", "fuzz", "cores")] \
    + [os.path.join(HERE, "..", "..", "sw")]

import codec as ref  # noqa: E402

# SRAM layout (word addresses)
T6, T4, A7, CNT, IN, OUT = 128, 160, 168, 169, 192, 320
RD, C6, RD6, E6 = 1, 2, 3, 4                      # variables, behind the first word of the program where [r0+n] reaches them


def tables(track=True):
    """Both-column sub-block tables: word = minus | plus<<w | flip<<2w | a7m | a7p (6b only).
    track=False leaves the flip bits out, so the chip never follows the running disparity (the control)."""
    def d(s):
        return s.count("1") - s.count("0")
    t6 = []
    for low in range(32):
        m, p = ref.SIX[low]
        t6.append(int(m, 2) | int(p, 2) << 6 | (track and d(m) != 0) << 12
                  | (low in (17, 18, 20)) << 13 | (low in (11, 13, 14)) << 14)
    t4 = [int(ref.FOUR[h][0], 2) | int(ref.FOUR[h][1], 2) << 4 | (track and d(ref.FOUR[h][0]) != 0) << 8
          for h in range(8)]
    a7 = int(ref.A7[0], 2) | int(ref.A7[1], 2) << 4 | track << 8
    return t6, t4, a7


ENC = f"""
        b    start
        .word 0
        .word 0
        .word 0
        .word 0
start:  ldi  r1, 0
        st   r1, [r0+{RD}]          ; running disparity: 0 = negative
        li   r3, {IN}
        li   r4, {OUT}
        li   r1, {CNT}
        ld   r5, [r1]
        li   r1, 250               ; lead with a K28.5 comma (rd -) for framing; it flips rd to +
        st   r1, [r4]
        addi r4, r4, 1
        ldi  r1, 1
        st   r1, [r0+{RD}]
loop:   cmpi r5, 0
        beq  done
        ; ---- 6b sub-block ----
        ld   r1, [r3]               ; byte
        andi r1, 0x1F               ; low
        li   r2, {T6}
        add  r1, r2
        ld   r1, [r1]               ; e6
        st   r1, [r0+{E6}]
        ld   r2, [r0+{RD}]
        cmpi r2, 0
        beq  c6min
        mov  r2, r1
        shri r2, 6
        andi r2, 0x3F               ; c6 = plus column
        b    c6save
c6min:  mov  r2, r1
        andi r2, 0x3F               ; c6 = minus column
c6save: st   r2, [r0+{C6}]
        mov  r2, r1
        shri r2, 12
        andi r2, 1                  ; flip6
        ld   r6, [r0+{RD}]
        cmpi r2, 0
        beq  rd6s
        ldi  r2, 1
        sub  r2, r6
        mov  r6, r2                 ; rd6 = 1 - rd
rd6s:   st   r6, [r0+{RD6}]
        ; ---- 4b sub-block ----
        ld   r1, [r3]
        shri r1, 5
        andi r1, 7                  ; high
        cmpi r1, 7
        bne  t4load
        ld   r2, [r0+{E6}]          ; a7 bits live in e6
        ld   r6, [r0+{RD6}]
        cmpi r6, 0
        bne  a7pos
        shri r2, 13
        andi r2, 1                  ; a7m
        b    a7test
a7pos:  shri r2, 14
        andi r2, 1                  ; a7p
a7test: cmpi r2, 0
        beq  t4load
        li   r1, {A7}
        ld   r1, [r1]               ; e4 = A7 word
        b    have4
t4load: li   r2, {T4}
        add  r1, r2
        ld   r1, [r1]               ; e4 = T4[high]
have4:  ld   r6, [r0+{RD6}]
        cmpi r6, 0
        beq  c4min
        mov  r2, r1
        shri r2, 4
        andi r2, 0xF                ; c4 = plus
        b    c4done
c4min:  mov  r2, r1
        andi r2, 0xF                ; c4 = minus
c4done: mov  r6, r1
        shri r6, 8
        andi r6, 1                  ; flip4
        cmpi r6, 0
        beq  rdkeep
        ld   r6, [r0+{RD6}]
        ldi  r1, 1
        sub  r1, r6
        st   r1, [r0+{RD}]          ; rd = 1 - rd6
        b    emit
rdkeep: ld   r6, [r0+{RD6}]
        st   r6, [r0+{RD}]          ; rd = rd6
emit:   ld   r1, [r0+{C6}]
        shli r1, 4
        or   r1, r2                 ; symbol = c6<<4 | c4
        st   r1, [r4]
        addi r4, r4, 1
        addi r3, r3, 1
        addi r5, r5, -1
        b    loop
done:   halt
"""


UNIT = 8                                         # SWCLK-less line: clocks per streamed bit

FEED = f"""
done:   li   r3, {OUT}
        li   r1, {CNT}
        ld   r5, [r1]
        addi r5, r5, 1              ; comma + the data symbols
feed:   in   r2, 0x2B               ; engine 1 STATUS
        andi r2, 0x40               ; TX FIFO full?
        bne  feed
        ld   r1, [r3]
        out  r1, 0x2C               ; engine 1 TX FIFO
        addi r3, r3, 1
        addi r5, r5, -1
        bne  feed
        halt
"""


def stream_wire(byte_list, div=UNIT, track=True, raw=False):
    """Encode then stream the symbols out of uio5 via a bit-engine; return the wire bit string (MSB/a first)."""
    import test_cores as cores
    from braavos.bitasm import assemble as basm
    from braavos.byteasm import assemble
    from lib.board import R
    PIN = R.uio(5)
    b = cores.bench_chip()
    code, _ = assemble(ENC.replace("done:   halt", FEED.strip("\n")))
    t6, t4, a7 = tables(track)
    b.write(R.SRAM_BASE, code)
    b.write(R.SRAM_BASE + T6, t6)
    b.write(R.SRAM_BASE + T4, t4)
    b.write(R.SRAM_BASE + A7, [a7])
    b.write(R.SRAM_BASE + CNT, [len(byte_list)])
    b.write(R.SRAM_BASE + IN, list(byte_list))
    # engine 1 is a plain streamer on uio5: 10 bits a word, a (MSB) first
    b.setup_engine(1, basm("out l0 tsr"), div=div,
                   shift=R.shift_cfg(tx_bits=10, tx_lsb=False, autopull=True, autopush=False),
                   lanecfg=R.lane_cfg({0: {"oe"}}), frac=0)
    b.write(R.glob(R.G_PINSEL) + PIN, [R.pinsel(1, 0)])
    wire = []
    b.every_clock.append(lambda s: wire.append((s.uio_oe >> PIN & 1, s.uio_out >> PIN & 1)))
    b.write(R.glob(R.G_CTRL), 0x100 | 0x2)       # byte-engine and engine 1
    b.clock(400 * len(byte_list) + div * 10 * (len(byte_list) + 2) + 3000)
    # the stream is framed by a leading K28.5 comma (0011111010); its first bit is the
    # idle-high -> 0 transition, a clean bit boundary to anchor the sampling on.
    start = next(i for i, (oe, o) in enumerate(wire) if oe and o == 0)
    nbits = 10 * (len(byte_list) + 1)
    if raw:                                      # the level at every clock, the resting line in front
        return [1] * 40 * div + [o for _, o in wire[start:start + nbits * div]]
    return "".join(str(wire[start + m * div + div // 2][1]) for m in range(nbits))


def golden_stream(byte_list):
    """The wire the golden codec would put out for the same bytes: a leading comma, then the data."""
    sym, rd = ref.enc_comma(-1)
    out = sym
    for b_ in byte_list:
        s, rd = ref.enc_byte(b_, rd)
        out += s
    return out


def encode_to_sram(byte_list):
    """Run the byte-engine encoder on a bench chip; return the list of 10-bit symbols it wrote."""
    import test_cores as cores
    from braavos.byteasm import assemble
    from lib.board import R
    b = cores.bench_chip()
    code, _ = assemble(ENC)
    t6, t4, a7 = tables()
    b.write(R.SRAM_BASE, code)
    b.write(R.SRAM_BASE + T6, t6)
    b.write(R.SRAM_BASE + T4, t4)
    b.write(R.SRAM_BASE + A7, [a7])
    b.write(R.SRAM_BASE + CNT, [len(byte_list)])
    b.write(R.SRAM_BASE + IN, list(byte_list))
    b.write(R.glob(R.G_CTRL), 0x100)             # the byte-engine only
    b.clock(300 * len(byte_list) + 800)
    out = b.read(R.SRAM_BASE + OUT, len(byte_list) + 1)
    assert b.read(R.SRAM_BASE + 5, len(code) - 5) == code[5:]        # the program is still what it was (words 1 to 4 are its variables)
    assert out[0] == 250, out[0]                 # the leading comma
    return out[1:]


if __name__ == "__main__":
    data = [0x00, 0xA5, 0xFF, 0x60, 0xBC, 0x3C, 0x7C, 0x01, 0xE0, 0x55]
    got = encode_to_sram(data)
    rd = 1                                       # the comma in front left it positive
    ok = True
    for b_, sym in zip(data, got):
        want, rd = ref.enc_byte(b_, rd)
        mark = "ok" if sym == int(want, 2) else "FAIL"
        if sym != int(want, 2):
            ok = False
        print(f"byte {b_:#04x}: chip {sym:010b}  golden {want}  {mark}")
    print("ENCODER MATCHES GOLDEN" if ok else "MISMATCH")
