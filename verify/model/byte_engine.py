"""Golden model of the byte-engine: the instruction set (`execute`) and its bus phases (`step`)."""

from dataclasses import dataclass, field

from lib.sym import choose, pick
from model.engine import bit, field_

FETCH, FETCH_WAIT, EXECUTE, BUS, BUS_WAIT, SLEEP = range(6)
HALT = 0xF001


def signed(v, width):
    """`width`-bit two's complement to 16 bits"""
    return pick(bit(v, width - 1), v | (0xFFFF ^ ((1 << width) - 1)), v)


@dataclass
class ByteEngine:
    phase: int = FETCH
    pc: int = 0
    ir: int = 0
    r: list = field(default_factory=lambda: [0] * 8)      # r[0] stays 0
    z: int = 0
    c: int = 0
    n: int = 0
    dest: int = 0
    req: int = 0
    we: int = 0
    addr: int = 0
    data: int = 0
    halted: int = 0         # one-clock pulse
    stopped: int = 0        # HALT seen, until run drops

    def set_reg(self, i, v):
        for k in range(1, 8):
            self.r[k] = pick(i == k, v, self.r[k])

    def flags(self, v):
        self.z, self.n = pick(v == 0, 1, 0), v >> 15

    def access(self, we, addr, data=None):
        self.req, self.we, self.addr, self.phase = 1, we, addr, BUS
        if data is not None:
            self.data = data

    def fetch_again(self, written, run, grant, events):
        waits = self.phase == SLEEP and (events & self.ir & 255) == 0 or self.phase == EXECUTE and self.ir >> 12 == 11
        coming = self.phase == FETCH_WAIT or self.phase == FETCH and self.req and grant
        here = self.pc - 1 if waits else self.pc
        if not (waits or coming) or (written - here) & 511 > 2:
            return False
        self.pc, self.req, self.phase = here & 511, 0, FETCH
        self.halted, self.stopped = 0, self.stopped & run
        return True

    def execute(self):
        """One instruction from docs/architecture.md section 6. `pc` already points past it."""
        ir = self.ir
        op, rd, rs, imm8 = field_(ir, 12, 4), field_(ir, 9, 3), field_(ir, 6, 3), ir & 255
        a, b = choose(self.r, rd), choose(self.r, rs)
        imm6 = signed(ir & 63, 6)
        self.phase = FETCH
        if op == 0:                                         # ALU
            fn = ir & 7
            if fn == 0:
                t = a + b
                v, self.c = t & 0xFFFF, field_(t, 16, 1)
            elif fn == 1:
                v, self.c = (a - b) & 0xFFFF, pick(a < b, 1, 0)
            elif fn == 2:
                v = a & b
            elif fn == 3:
                v = a | b
            elif fn == 4:
                v = a ^ b
            elif fn == 5:
                v = (a << (b & 15)) & 0xFFFF
            elif fn == 6:
                v = a >> (b & 15)
            else:
                v = b
            self.set_reg(rd, v)
            self.flags(v)
        elif op == 1:                                       # ADDI
            t = b + imm6
            v, self.c = t & 0xFFFF, field_(t, 16, 1)
            self.set_reg(rd, v)
            self.flags(v)
        elif op == 2:                                       # LDI
            self.set_reg(rd, imm8)
        elif op == 3:                                       # LUI
            self.set_reg(rd, (imm8 << 8) | (a & 255))
        elif op == 4:                                       # LD
            self.dest = rd
            self.access(0, (b + imm6) & 0xFFFF)
        elif op == 5:                                       # ST
            self.access(1, (b + imm6) & 0xFFFF, a)
        elif op == 6:                                       # IN
            self.dest = rd
            self.access(0, 0x8000 | imm8)
        elif op == 7:                                       # OUT
            self.access(1, 0x8000 | imm8, a)
        elif op == 8:                                       # B
            cond = field_(ir, 8, 4)
            taken = choose([1, self.z, self.z ^ 1, self.c, self.c ^ 1, self.n, self.n ^ 1, 0], cond)
            self.pc = pick(taken, (self.pc + signed(imm8, 8)) & 511, self.pc)
        elif op == 9:                                       # JAL
            self.set_reg(rd, self.pc)
            self.pc = ir & 511
        elif op == 10:                                      # JR
            self.pc = b & 511
        elif op == 11:                                      # WAITEV
            self.phase = SLEEP
        elif op == 12:                                      # CMPI
            self.flags((a - imm8) & 0xFFFF)
            self.c = pick(a < imm8, 1, 0)
        elif op == 13:                                      # ANDI
            v = a & imm8
            self.set_reg(rd, v)
            self.flags(v)
        elif op == 14:                                      # SHI
            v = pick(bit(ir, 4), a >> (ir & 15), (a << (ir & 15)) & 0xFFFF)
            self.set_reg(rd, v)
            self.flags(v)
        elif bit(ir, 0):                                    # HALT, else NOP
            self.halted = self.stopped = 1

    def step(self, run, grant, valid, data, events, written=None):
        """One clock. grant: the bus took our request. valid, data: a read comes back. `written`: somebody else has just written
        this memory word. An engine that can fetch ahead (patch 14) then reads an instruction again that it has not run yet,
        if the word is it or one of the next two; older ones run what they have."""
        if written is not None and self.fetch_again(written, run, grant, events):
            return
        may_run = run & (self.stopped ^ 1)
        self.halted = 0
        self.stopped = self.stopped & run
        phase = self.phase
        if phase == FETCH:
            if self.req & grant:
                self.req, self.phase = 0, FETCH_WAIT
            elif may_run:
                self.req, self.we, self.addr = 1, 0, self.pc
            else:
                self.req = 0
        elif phase == FETCH_WAIT:
            if valid:
                self.ir, self.pc, self.phase = data, (self.pc + 1) & 511, EXECUTE
        elif phase == EXECUTE:
            self.execute()
        elif phase == BUS:
            if grant:
                self.req, self.phase = 0, pick(self.we, FETCH, BUS_WAIT)
        elif phase == BUS_WAIT:
            if valid:
                self.set_reg(self.dest, data)
                self.flags(data)
                self.phase = FETCH
        else:
            self.phase = pick((events & self.ir & 255) != 0, FETCH, SLEEP)
