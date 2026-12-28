"""NOT TODAY on the chips of the family: wire programs, ports and the loader.

    for addr, words in image("combined", address=0x68, canary=(0x1F, 0xA5)): host.write(addr, words)

Wiring: uio0 SDA and uio1 SCL to the computer, uio2 SDA and uio3 SCL to the device, uo0 switches the device's
power (0: off, also while the chip is in reset). All four bus lines need their pull-ups."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from braavos import bitasm, byteasm, regs as R  # noqa: E402

# The computer's side, as an I2C device. Units of eight clocks (a byte) and one clock (its acknowledge) take
# turns. For each unit the engine holds the clock until it gets a word, plays its bits (1 lets go of the line)
# and reports what the line read: 0x100 + byte, 2 + acknowledge. START is reported as 1 and STOP as 0, also when they come
# inside a byte or inside the clock of an acknowledge.
HOST_SIDE = """
idle:   wait fall l0
        jmp !pin l1 idle
start:  clr rx
        in l2                   ; always 1
        push block
        wait low l1
        ld y 0
.wrap_target
unit:   set l1=0                ; the clock is held from here
        pull block
        clr rx
        in l2
        ld x 0
        jmp y-- bit
        ld y 1
        ld x 7
bit:    out l0 tsr [7]
        set l1=1
        wait high l1
        in l0
        jmp pin l0 one
zero:   jmp !pin l1 next
        jmp !pin l0 zero
        jmp !pin l1 next        ; did the data line move after the clock had already gone?
        clr rx
        push block
        jmp idle
one:    jmp !pin l1 next
        jmp pin l0 one
        jmp !pin l1 next
        jmp start
next:   jmp x-- bit
        push block
.wrap
"""

# The device's side, as the computer: three little programs, each reports one word and halts.
DEVICE_SIDE = """
start:  set l0=1 [7]            ; also in the middle of a transfer, with the clock low
        set l1=1
        wait high l1 [7]
        clr rx
        in l0                   ; 0: somebody holds the data line
        set l0=0 [7]
        set l1=0
        push block
        halt
byte:   clr rx
        pull block
        ld x 8
bit:    out l0 tsr [5]
        set l1=1
        wait high l1 [4]        ; the device may hold the clock
        in l0
        set l1=0 [1]
        jmp x-- bit
        push block
        halt
stop:   set l0=0 l2=1 [7]
        set l1=1
        wait high l1 [5]
        set l0=1 [7]
        clr rx
        in l0
over:   push block
        halt
dark:   set l0=0 l1=0 l2=0      ; power off, both lines low
        jmp over
"""

# The same two for the VLIW chip (v0.3.x): four threads take turns, so one step is four clocks.
# A thread starts with its lanes as T_LANECFG says: the device's thread with the data line free, the clock low
# and the power on.
HOST_SIDE_VLIW = """
idle:   wait PIN_1 0
        wait PIN_0 0
        jpin 1 0 idle
start:  rx=CLR
        rx=SAMP_L0_INV          ; the data line is low: 1
        rx=PUSH
        wait PIN_0 1
        set_y 0
unit:   ss=L1_0
        pull_wait
        rx=CLR
        rx=SAMP_L2              ; always 1
        set_x 0
        jnz_y bit
        set_y 1
        set_x 7
bit:    tx=TSR
        wait60 12
        ss=L1_1
        wait PIN_1 1
        jpin 0 1 one rx=SAMP_L0
zero:   jpin 1 0 next
        jpin 0 0 zero
        jpin 1 0 next
        rx=CLR
        jmp idle rx=PUSH
one:    jpin 1 0 next
        jpin 0 1 one
        jpin 1 0 next
        jmp start
next:   jnz_x bit
        jmp unit rx=PUSH
"""
DEVICE_SIDE_VLIW = """
start:  wait60 40
        ss=L1_1
        wait PIN_1 1
        wait60 40
        rx=CLR
        rx=SAMP_L0
        tx=C0
        wait60 40
        halt rx=PUSH ss=L1_0
byte:   pull_wait rx=CLR
        set_x 8
bit:    tx=TSR
        wait60 66
        ss=L1_1
        wait PIN_1 1
        wait60 34
        rx=SAMP_L0 ss=L1_0
        jnz_x bit
        halt rx=PUSH
stop:   tx=C0
        wait60 60
        ss=L1_1
        wait PIN_1 1
        wait60 40
        tx=C1
        wait60 60
        rx=CLR
        rx=SAMP_L0
        halt rx=PUSH
dark:   tx=SE0
        tx=L2_0
        halt rx=PUSH
"""

H, D = 0, 1                     # engines
NOTHING = 31                    # an input that always reads 0
SAVES = 17                      # address of the counter of rescues


def image(chip="combined", address=0x68, canary=None, mode=1, off=1, wake=1, pat=1, tries=5, beat=100, reset=0xFFFF,
          journal=(), speed=9, fast=None, core=None):
    """[(host address, words)]: writes that set up and start the chip.

    canary: (register, value), a register that the computer never uses and a value unlike its reset value.
    mode 1: registers that count up. mode 0: every write is kept as it is, `journal` may hold some to begin with.
    reset: register << 8 | value of the device's own reset command.
    speed: clocks per tick on the device's side, 9 for 400 kbit/s."""
    p = dict(D_TX=R.eng(D, R.E_TXFIFO), D_RX=R.eng(D, R.E_RXFIFO), D_STAT=R.eng(D, R.E_STATUS), D_RDY=1 << 5,
             D_PC=R.eng(D, R.E_START), D_GO=1 << D, D_HALT=16 << D, D_WAKE=0x80 | 1 << D,
             H_TX=R.eng(H, R.E_TXFIFO), H_RX=R.eng(H, R.E_RXFIFO), H_STAT=R.eng(H, R.E_STATUS), H_RDY=1 << 5,
             H_EV=1 << H, H_WAKE=0x80 | 1 << H, EV_TIMER=0x80, GCTRL=R.glob(R.G_CTRL), MBOX=R.glob(R.MBOX),
             D_DARK=0)
    if chip == "vliw":
        p.update(D_TX=0x27, D_RX=0x28, D_STAT=0x27, D_RDY=7, D_PC=0x21, H_TX=0x07, H_RX=0x08, H_STAT=0x07, H_RDY=7)
    p = {k: v & 0xFF if v >= R.CSR_BASE else v for k, v in p.items()}
    h, d = (vliw(HOST_SIDE_VLIW), vliw(DEVICE_SIDE_VLIW)) if chip == "vliw" else (bitasm.assemble(HOST_SIDE), bitasm.assemble(DEVICE_SIDE))
    p.update(D_START=d.labels["start"], D_BYTE=d.labels["byte"], D_STOP=d.labels["stop"], D_DARK=d.labels["dark"])
    words, at = build(p, core)
    j = at["JBASE"]
    known = [(canary[0] | 0x100), canary[1]] if canary else []
    for w in journal:
        known += [w[0] | 0x100, *w[1:]]
    val = dict(ADDR=address, CREG=canary[0] if canary else 0, CVAL=canary[1] if canary else 0x8000, MODE=mode, OFF=off,
               WAKE=wake, PAT=pat, TRIES=tries, BEAT=beat, RESET=reset, KEEP=j + len(known), TS=j + len(known),
               JEND=j + len(known))
    for k, v in val.items():
        words[at[k]] = v
    fast = chip == "combined" if fast is None else fast
    if chip == "vliw":
        out = [(0x0000, words + known)]
        for t, prog, lanes, i0, i1 in ((H, h, 0x0333, 0x0100, 8), (D, d, 0x0753, 0x0302, 0)):
            out += [(0x4000 + 256 * t, prog.to_u16_words()),
                    (R.CSR_BASE + 32 * t + 1, [0, 0, 8 << 4 | (7, 8)[t], lanes, i0, i1])]      # start, DIV, SHIFT, LANECFG, LANEIN
        for pin, lane in ((0, (H, 0)), (1, (H, 1)), (2, (D, 0)), (3, (D, 1)), (8, (D, 2))):
            out.append((R.glob(R.G_PINSEL + pin), [R.pinsel(*lane)]))
        return out + [(R.glob(R.G_CTRL), [0x100 | 1 << H])]
    out = [(R.SRAM_BASE, words + known), (R.BANK_BASE + R.STORE_WORDS * H, h.words), (R.BANK_BASE + R.STORE_WORDS * D, d.words)]
    engine = lambda e, prog, div, shift, lanes, i0, i1: (R.eng(e, R.E_START), [    # noqa: E731
        prog.start, (prog.wrap_target << 8) | prog.wrap, div, 0, shift, 0, R.lane_cfg(lanes), i0, i1, 0])
    out += [engine(H, h, 2, R.shift_cfg(8, 8, False, False, False, False), {0: {"od"}, 1: {"od"}, 2: {"inv_in"}},
                   R.lane_in(R.uio(0), R.uio(1)), R.lane_in(NOTHING, NOTHING)),
            engine(D, d, speed, R.shift_cfg(9, 9, False, False, False, False), {0: {"od"}, 1: {"od"}, 2: {"oe"}},
                   R.lane_in(R.uio(2), R.uio(3)), R.lane_in(NOTHING, NOTHING))]
    for pin, lane in ((R.uio(0), (H, 0)), (R.uio(1), (H, 1)), (R.uio(2), (D, 0)), (R.uio(3), (D, 1)), (R.uo(0), (D, 2))):
        out.append((R.glob(R.G_PINSEL + pin), [R.pinsel(*lane)]))
    out.append((R.glob(R.G_CTRL), [1 << H | 0x100 | (0x800 if fast else 0)]))
    return out


def vliw(text):
    """The assembler comes with the VLIW chip: VLIW_SW is the directory of v02_asm.py."""
    if os.environ["VLIW_SW"] not in sys.path:
        sys.path.append(os.environ["VLIW_SW"])
    import v02_asm
    return v02_asm.assemble(text)


def build(ports, core=None):
    """(words, labels) of core.asm for a chip's ports."""
    if core is None:
        with open(os.path.join(HERE, "core.asm")) as f:
            core = f.read()
    p = dict(ports, BUFLEN=16, BUF=512 - 16)
    words, at = byteasm.assemble(core, 0, dict(p, JBASE=0))
    words, at = byteasm.assemble(core, 0, dict(p, JBASE=len(words)))
    at["JBASE"] = len(words)
    assert len(words) < p["BUF"] - 16, "no room for a journal"
    return words, at


if __name__ == "__main__":
    w = image()
    print("byte-engine", len(w[0][1]), "words of 512, engines", len(w[1][1]), "and", len(w[2][1]), "words of 32")
