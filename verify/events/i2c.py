"""An I2C target that takes writes, against the rules of the bus (NXP UM10204)."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    sys.path.insert(0, HERE)
from walk import Program, R, on_the_chip, walk  # noqa: E402

ADDRESS = 0x50

# START and STOP count anywhere, also in the middle of a byte. Only the data bytes go to the host; a byte that finds the
# queue full is not acknowledged. l0 SCL, l1 SDA; reflex slot 0 holds the address byte.
TARGET = """
idle:   wait fall l1
        jmp !pin l0 idle        ; SDA fell while SCL was low: data for someone else
start:  clr reflex rx
        ld y 1                  ; the first byte is the address
        ld x 8
        jmp zero                ; a STOP can come at once
byte:   ld x 7
bit:    wait rise l0
        in l1
        jmp !pin l1 zero
one:    jmp !pin l0 next        ; while SCL is high, SDA has to stay
        jmp pin l1 one
        jmp pin l0 start        ; it fell: a new START
zero:   jmp !pin l0 next
        jmp !pin l1 zero
        jmp pin l0 idle         ; it rose: STOP
next:   jmp x-- bit
        jmp !reflex idle        ; not for us
        jmp !rxspace idle
        set l1=0                ; acknowledge
        jmp y-- skip
        push
skip:   clr rx
        wait rise l0
        wait fall l0
        set l1=1
        jmp byte
"""


def target(text=TARGET, autopush=False, mask=0xFF):
    return Program(text, {0: "scl", 1: "sda"}, {1: "od"}, R.shift_cfg(rx_bits=8, rx_lsb=False, autopull=False, autopush=autopush),
                   R.reflex(count=8, mask=mask, match=ADDRESS << 1, value=0))


OLD = open(os.path.join(HERE, "../../test/test.py")).read().split('I2C_TARGET = """')[1].split('"""')[0]


class Rules:
    """What a target of writes must and may do. State: (phase, bits so far, their value, data bytes: 0 or more)."""
    IDLE, ADDR, ADDR_ACK, DATA, DATA_ACK = range(5)

    def __init__(self, words=True, several=True):
        """`words`: just the acknowledged bytes reach the host. `several`: more than one data byte must be taken."""
        self.words, self.several = words, several

    def begin(self):
        return self.IDLE, 0, 0, 0

    def step(self, r, before, seen, words, holds):
        """`seen`: the levels that followed; the first are the other side's change, later ones the chip's. `holds`: the lines it pulls now."""
        phase, n, v, some = r
        last, slot = before, 0
        for k, w in enumerate(seen):
            scl, sda = w["scl"], w["sda"]
            if scl and last["scl"] and sda != last["sda"]:
                if k:
                    return r, "the chip moves SDA while SCL is high"
                phase, n, v, some = (self.IDLE if sda else self.ADDR), 0, 0, 0
            elif scl > last["scl"] and phase in (self.ADDR, self.DATA):
                n, v = n + 1, v << 1 | sda
            elif scl < last["scl"]:
                if phase in (self.ADDR_ACK, self.DATA_ACK):
                    phase = self.DATA
                    n = v = 0
                elif n == 8:
                    slot = 1
                    if phase == self.ADDR and v != ADDRESS << 1:
                        phase = self.IDLE
                    phase = {self.ADDR: self.ADDR_ACK, self.DATA: self.DATA_ACK}.get(phase, self.IDLE)
            last = w
        full = seen[-1].get("full", 0)                        # then the program may refuse
        pulls, want = "sda" in holds, []
        if phase not in (self.ADDR_ACK, self.DATA_ACK):
            if pulls:
                return r, "the chip pulls SDA low outside its own acknowledge"
        elif not pulls:
            if not slot:
                return r, "the chip lets go before the acknowledge is over"
            if phase == self.ADDR_ACK and not full:
                return r, "its address is not acknowledged"
            if phase == self.DATA_ACK and not full and (self.several or not some):
                return r, "a data byte is not acknowledged"
            phase = self.IDLE                                   # refused: nothing more until the next START
        elif slot and phase == self.DATA_ACK:
            want, some = [v], 1
        if phase == self.IDLE:
            n = v = some = 0
        if slot and phase != self.IDLE:
            v = 0
        if self.words and words != want:
            return r, f"the host gets {'a wrong byte' if words else 'nothing'} when {'a byte is acknowledged' if want else 'there is nothing to get'}"
        return (phase, n % 9 if phase in (self.ADDR, self.DATA) else 0, v, some), None


IDLE_BUS = {"scl": 1, "sda": 1}


def show(program, rules, lines, what):
    n, tried, wrong = walk(program, rules, tuple(lines), lines)
    print(f"{what}: {n} situations, {tried} changes, {len(wrong)} kinds of mistake")
    for why, way in wrong.items():
        print(f"   {why}, after {len(way)} changes: {reading(way)}")
    return wrong


def path(program, way, start=None):
    """The changes in `way` one after the other, in the form of a log, with no rules."""
    from walk import M, astuple
    out, was = [], dict(start or IDLE_BUS)
    state = program.settle(astuple(program.begin()), was, was)[0]
    for n, line in enumerate(way):
        now = {**was, line: was[line] ^ 1}
        new, words, taken, seen = program.settle(state, was, now)
        out.append(((state, n, tuple(sorted(was.items()))), line, (new, n + 1, tuple(sorted(now.items()))), seen[-1], words, taken))
        state, was = new, now
    return out


def reading(way):
    """The sequence as a person would say it."""
    w, out = dict(IDLE_BUS), []
    for line in way:
        w[line] ^= 1
        if line == "sda" and w["scl"]:
            out.append(" STOP " if w["sda"] else " START ")
        elif line == "scl" and w["scl"]:
            out.append(str(w["sda"]))
    return "".join(out).strip() + (" SCL falls" if way[-1] == "scl" and not w["scl"] else "")


if __name__ == "__main__":
    show(target(OLD, True, 0xFE), Rules(words=False, several=False), IDLE_BUS, "the sample program of test/test.py")
    new = target()
    new.log = []
    show(new, Rules(), {**IDLE_BUS, "full": 0}, "the new program, with a host that stops and starts")
    new.log = []
    show(new, Rules(), IDLE_BUS, "the new program")
    print("the same changes on the Verilog:", on_the_chip(new, new.log, IDLE_BUS, {"scl": 1, "sda": 0}))
