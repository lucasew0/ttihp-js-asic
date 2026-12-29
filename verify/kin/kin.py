"""Chips that load and heal each other.

A computer loads one chip. That chip finds a blank one behind it, loads it with everything it is itself, and starts it; the new one does the same with
the next. Closed into a ring, no chip has a computer any more: each one writes the program of the one behind it again and again, as long as they run.
Being born and being healed is the same thing: a neighbour that shows no sign of life is stopped, written and started.

  wires     uio4 data out, uio5 clock, uio6 select, uio7 data in: to the host port (ui5, ui7, ui6, uo7) of the chip behind. Nothing else is needed
  image     one block of the SRAM is all there is to a chip: code, the programs and settings of its engines, the answers of its own work, and a sum for
            every 32 words. A chip unpacks its engines from it, and does so again in every round
  rule      nobody hands on 32 words whose sum is wrong. Without that rule (`trust=True`) a mistake can walk round the ring for ever
            The look at the sum can be switched off by a flipped bit itself, and then hands itself on. So there are two that share nothing, and what goes
            out is the copy that both have looked at. `mutant.py` turns over every bit to see whether any can still copy itself
  work      meanwhile the chip is some device: engine 1 hears messages in one made-up protocol, engine 2 answers in another one. The answer is one of
            four, chosen by all bits of the message

Engine 0 is the hand that reaches for the neighbour. Engine 3 is free."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

PART = 32                               # words with one sum
VARS = "LINK CMD LEFT ACC WAS SEEN BEAT BEAT2 N PATIENCE STATE".split()

# A message is ten words. The first eight bits go out while the chip behind isn't selected, so that the rest falls into whole words: command,
# address, eight words of data. What came back last is handed over, which also says that the message is over
HAND = """
        ld   x 7
gap:    out  l0 tsr side 0 [1]
        nop  side 1 [2]
        jmp  x-- gap
        set  l1=0
        set  l2=0 [1]
        ld   x 151
bit:    out  l0 tsr side 0 [1]
        nop  side 1 [1]
        in   l3
        jmp  x-- bit
        set  l1=0 [1]
        set  l2=1 [1]
        push
        halt
"""

FIRMWARE = """
        call begin

; a little of the chip's own work. Changes r1, r2, r3 and sets r6
breathe: li  r6, VARS
        in   r1, STATUS1
        andi r1, 0x20
        beq  back
        in   r1, RX1
        st   r0, [r6+WAS]
        ld   r2, [r6+ACC]
        xor  r2, r1
        st   r2, [r6+ACC]
        ld   r1, [r6+LEFT]
        addi r1, r1, -1
        st   r1, [r6+LEFT]
        bne  back
        mov  r1, r2                     ; the message is complete: 16 bits become two
        shri r1, 8
        xor  r2, r1
        mov  r1, r2
        shri r1, 4
        xor  r2, r1
        mov  r1, r2
        shri r1, 2
        xor  r2, r1
        andi r2, 3
        shli r2, 2
        li   r3, ANSWERS
        add  r3, r2
        ldi  r1, {count}
        st   r1, [r6+LEFT]
        st   r0, [r6+ACC]
{again}
        out  r0, CTRL2
        in   r1, STATUS2
        shri r1, 8
        andi r1, 7
        bne  begin                      ; words that nobody put there
{say}
        ldi  r1, 1
        out  r1, CTRL2
back:   ret

; writes a list: address, how many, words, ... until an address is 0. r5: the list
unpack: ld   r4, [r5]
        beq  back
        ld   r3, [r5+1]
        addi r5, r5, 2
word:   ld   r1, [r5]
        st   r1, [r4]
        addi r5, r5, 1
        addi r4, r4, 1
        addi r3, r3, -1
        bne  word
        b    unpack

; twelve times a round: is the chip's own work well, and the sign of life for the chip before. That has to come from here: a chip that does its work
; and never gets round to the next one is ill too
life:   ld   r1, [r6+LEFT]
        cmpi r1, {over}
        bcc  begin                      ; so many can't be missing
        shli r1, 5
        in   r2, BITS1                  ; bits of a word that isn't complete yet
        andi r2, 31
        or   r1, r2
        cmpi r1, {all}
        beq  whole
        ld   r2, [r6+WAS]
        sub  r2, r1
        beq  begin                      ; half a message, and nothing more since the last time
whole:  st   r1, [r6+WAS]
        ld   r1, [r6+BEAT]
        addi r1, r1, 1
        st   r1, [r6+BEAT]
        st   r1, [r6+BEAT2]
        ret

begin:  li   r3, 0x8000                 ; empty all queues
        li   r4, 0x4000
        ldi  r5, 4
empty:  st   r0, [r3]
        st   r0, [r3+1]
        st   r0, [r3+2]
        ldi  r1, 1
        st   r1, [r3+3]
        st   r0, [r3+4]
        li   r2, {pull}
        st   r2, [r4]
        st   r1, [r3]
        ld   r2, [r3+13]
        ld   r2, [r3+13]
        ld   r2, [r3+13]
        ld   r2, [r3+13]
        st   r0, [r3]
        ldi  r2, 32
        add  r3, r2
        add  r4, r2
        addi r5, r5, -1
        bne  empty
        li   r5, LIST
        call unpack
        addi r5, r5, 1
        call unpack
        li   r6, VARS
        st   r0, [r6+ACC]
        st   r0, [r6+WAS]
        ldi  r1, {count}
        st   r1, [r6+LEFT]
        ldi  r1, 2
        out  r1, GCTRL

round:  li   r5, LIST
        call unpack
        in   r1, GCTRL
        andi r1, 2
        beq  begin
        call breathe
        call life

        ldi  r1, 3
        st   r1, [r6+CMD]
        li   r5, 0x807A
        call burst
        st   r0, [r6+STATE]
        andi r1, 0xFF
        cmpi r1, 0xC4                   ; the number that all our chips have
        bne  alone
        li   r5, VARS
        call burst
        ld   r2, [r6+SEEN]
        st   r1, [r6+SEEN]
        ldi  r3, 2
        st   r3, [r6+CMD]
        sub  r2, r1
        bne  alive
        st   r3, [r6+STATE]             ; it stands still, or is blank
        li   r4, STOP
        li   r5, 0x8079
        call burst
alive:  ldi  r4, 0
part:   mov  r1, r4
        andi r1, {inside}
        bne  again
        mov  r3, r4                     ; a copy is added up, and what goes out is the copy: a word that changes after the look must not slip through
        ldi  r2, {part}
        ldi  r5, 1                      ; (not 0, or else nothing but zeros would be right)
        ldi  r6, 0
        li   r7, COPY
sum:    ld   r1, [r3]
        st   r1, [r7]
        add  r5, r1
        add  r6, r5
        addi r3, r3, 1
        addi r7, r7, 1
        addi r2, r2, -1
        bne  sum
        add  r6, r6
        add  r5, r6
        li   r6, VARS
        mov  r1, r4
        shri r1, 5
        li   r3, SUM0
        sub  r3, r1
        ld   r1, [r3]
        sub  r1, r5
        {rule}
        mov  r5, r4
        li   r4, COPY
four:   call burst
        addi r5, r5, 8
        mov  r1, r5                     ; the end follows from the address, whatever has become of it
        andi r1, 7
        bne  again
        mov  r1, r5
        andi r1, {inside}
        bne  four
        mov  r4, r5
        b    next
bad:    st   r0, [r6+STATE]             ; not from me: somebody has to heal me first
        ldi  r1, {part}
        add  r4, r1
        call breathe
next:   call life
        mov  r1, r4
        shri r1, 5
        cmpi r1, {parts}
        bcs  part
        ld   r1, [r6+STATE]
        beq  round2
        li   r4, START
        li   r5, 0x8079
        call burst
round2: jal  r7, round
again:  jal  r7, begin

alone:  li   r5, 100                   ; nobody there: look again a little later
rest:   call breathe
        addi r5, r5, -1
        bne  rest
        jal  r7, round

; one message to the neighbour: CMD, address r5, eight words from r4 on. r1: the last 16 bits that came back
burst:  st   r7, [r6+LINK]
        li   r1, 1000
        st   r1, [r6+PATIENCE]
        in   r1, STATUS0
        shri r1, 8                      ; a word left in one of the queues, or the last message is not over. (Not the flags before that: one can stay set)
        cmpi r1, 0
        bne  again
{second}
plain:  ldi  r1, 1
        out  r1, CTRL0
        ld   r1, [r6+CMD]
        out  r1, TX0
        out  r5, TX0
        ldi  r1, 8
        st   r1, [r6+N]
more:   call breathe
        call limit
        in   r1, STATUS0
        andi r1, 0x40
        bne  more
        ld   r1, [r4]
        addi r4, r4, 1
        out  r1, TX0
        ld   r1, [r6+N]
        addi r1, r1, -1
        st   r1, [r6+N]
        bne  more
done:   call breathe
        call limit
        in   r1, STATUS0
        andi r1, 0x20
        beq  done
        in   r1, RX0
        ld   r7, [r6+LINK]
        ret
limit:  ld   r1, [r6+PATIENCE]
        addi r1, r1, -1
        st   r1, [r6+PATIENCE]
        bne  fine
        call begin
fine:   ret
"""
AGAIN = """
        out  r0, CTRL1                  ; the listener begins anew
behind: in   r1, RX1
        in   r1, STATUS1
        andi r1, 0x20
        bne  behind
        ldi  r1, 1
        out  r1, CTRL1
"""
# The look at the sum is a part of the program too. If the bit that has flipped switches off just that look, the damaged chip would hand on its damage and
# the next one had no look either. So there are two, in two places, with nothing in common, and no single bit can switch off both
SECOND = """
        ld   r1, [r6+CMD]
        cmpi r1, 2
        bne  plain                      ; only a question
        mov  r1, r5
        shri r1, 5
        cmpi r1, {parts}
        bcs  look
        li   r1, 0x8079                 ; not a part of the program: then only the switch
        sub  r1, r5
        bne  again
        b    plain
look:   ldi  r2, 0
        ldi  r7, 0
        mov  r1, r5
        andi r1, {inside}
        mov  r3, r4
        sub  r3, r1                     ; (from where the words will be taken, not from where they ought to be)
minus:  ld   r1, [r3]
        sub  r2, r1
        add  r7, r2
        addi r3, r3, 1
        mov  r1, r3
        andi r1, {inside}
        bne  minus
        add  r7, r7
        add  r2, r7
        mov  r1, r5
        shri r1, 5
        li   r3, SUM0
        sub  r3, r1
        ld   r1, [r3]
        add  r1, r2
        cmpi r1, {empty}
        bne  again
"""
SHIFT = R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=True, autopush=False)
OUT = [R.uo(0), R.uo(1), R.uo(2), R.uo(3)]      # W1, W2, W3 of the answering engine, and the lane that it keeps for itself


WEIGHTS = [2 * (PART - i) + 1 for i in range(PART)]
EMPTY = 2 * PART + 1                                            # the sum of nothing but zeros


def weigh(words):
    """The sum of a part. Every place counts differently, or else a program that copies all words one place further would not be noticed, and all weights are
    odd, so that every single bit counts"""
    return EMPTY + sum(a * b for a, b in zip(WEIGHTS, words)) & 0xFFFF


def engine(e, prog, div, frac, shift, code, lanes, see, side):
    return [(R.BANK_BASE + 32 * e + prog[0], prog[1]),
            (R.eng(e, R.E_START), [prog[2], prog[3], div, frac, shift, code, lanes, R.lane_in(*see[:2]), R.lane_in(*see[2:]), side])]


def taught(e, w, wires):
    """The lesson of idea 58 as records: what engine `e` has to be, and the levels it starts with"""
    n, ways = w[0] & 0xFF, [wires[w[8] >> 4 * i & 7] for i in range(4)]
    return engine(e, (0, w[10:10 + n], 0, w[1]), *w[2:7], ways, w[7] >> 4 & 15), w[7] & 15


def image(hear, say, answers, trust=False, once=False):
    """(words that never change, names). `hear`, `say`: lessons of the two protocols, `answers`: four messages as words. For comparison: `trust`, nobody looks at
    the sums; `once`, only in one place"""
    h = assemble(HAND)
    own = engine(0, (h.origin, h.words, h.start, h.wrap_target << 8 | h.wrap), 2, 0, SHIFT, 0, R.lane_cfg({i: {"oe"} for i in range(3)}), (0, 0, 0, R.uio(7)), 1)
    one, up1 = taught(1, hear.words, [R.uio(0), R.uio(1), R.uio(2), 31, 31, 31, 31, 31])
    two, up2 = taught(2, say.words, [31, *OUT[:3], OUT[3], OUT[3], OUT[3], OUT[3]])
    pins = [0] * 14
    for lane, pin in enumerate((4, 5, 6)):
        pins[pin] = R.pinsel(0, lane)
    for i, pin in enumerate(OUT):
        d = say.words[9] >> 4 * i & 7
        if d & 4:
            pins[pin] = 0x18 | d & 3
    always = own + one + two + [(R.glob(R.G_PINSEL), pins)]
    levels = [(R.eng(e, R.E_PC), [v]) for e, v in ((0, 0xC), (1, up1), (2, up2))]
    # (the settings first: a pin must not be driven before its level is right)
    lines = []
    for records in (always, levels):
        for a, ws in records:
            lines += [a, len(ws), *ws]
        lines.append(0)
    count, words = hear.p.count, len(answers[0])
    assert count <= 4 and words <= 4
    names = {n: i for i, n in enumerate(VARS)}
    e = [R.eng(i, 0) & 0xFF for i in range(4)]
    ports = dict(GCTRL=R.G_CTRL, CTRL0=e[0], CTRL1=e[1], CTRL2=e[2], **{f"STATUS{i}": e[i] + R.E_STATUS for i in range(3)}, TX0=e[0] + R.E_TXFIFO, RX0=e[0] + R.E_RXFIFO,
                 RX1=e[1] + R.E_RXFIFO, BITS1=e[1] + R.E_YCNT, TX2=e[2] + R.E_TXFIFO)
    names["VARS"] = names["COPY"] = 0

    def build(parts, gap):
        text = FIRMWARE.format(count=count, over=count + 1, all=count << 5, pull=assemble("pull").words[0], part=PART, parts=parts, inside=PART - 1, rule="nop" if trust else "bne  bad", second="" if trust or once else SECOND.format(parts=parts, inside=PART - 1, empty=EMPTY),
                               again=AGAIN if hear.listen else "", say="\n".join(f"        ld   r1, [r3+{i}]\n        out  r1, TX2" for i in range(words)))
        # (the switch is the last of eight words, and what is written to the seven addresses before it does nothing)
        data = [("LIST", lines[:-7]), ("STOP", lines[-7:-6]), ("START", lines[-6:] + [0x2F0, 0x500]), ("GAP", [0] * gap),
                ("SUMS", [0] * (parts - 1)), ("SUM0", [0]), ("ANSWERS", [w for a in answers for w in a + [0] * (4 - words)])]
        for name, ws in data:
            text += f"\n{name}:\n" + "\n".join(f".word {w}" for w in ws)
        return basm(text, origin=0, consts={**ports, **names})

    parts, gap = 1, 0
    while True:
        # the sums, the last part's first. That one is the last word of the part before, and all others are in the last part: the sum of a part must
        # never be in the part itself. If its highest bit turned over there, the sum and what it is compared with would change by the same
        names["COPY"] = parts * PART
        names["VARS"] = names["COPY"] + PART
        code, labels = build(parts, gap)
        room = (parts - 1) * PART - 1 - labels["SUMS"]
        if room < 0 or len(code) + 1 > parts * PART:
            parts, gap = parts + 1, 0
        elif room:
            gap += room
        else:
            break
    code += [0] * (parts * PART - len(code))
    for k in range(parts - 1):
        code[labels["SUM0"] - k] = weigh(code[k * PART:(k + 1) * PART])
    code[-1] = -weigh(code[-PART:]) * pow(WEIGHTS[-1], -1, 0x10000) & 0xFFFF      # (its sum is 0, or else the last two would have to know each other)
    assert names["VARS"] + len(VARS) <= 512
    return code, {**labels, **ports, **names, "PARTS": parts}
