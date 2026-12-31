"""The golden model of model/chip.py with a second byte-engine: it gets the bus when neither the host nor the first one wants it, and has its own start register."""

from model.byte_engine import ByteEngine
from model.chip import Access, Chip, Glue

SECOND = 0xB4


class Glue2(Glue):
    second = None

    def bus(self, host, byte):
        b, s = super().bus(host, byte), self.second.engine
        return b if b.valid or not s.req else Access(1, s.we, s.addr, s.data, 0, 0)

    def read_register(self, b, blocks):
        if b.addr & 255 == SECOND:
            return self.second.run << 15 | self.second.engine.pc
        return super().read_register(b, blocks)


class Second:
    def __init__(self):
        self.engine, self.run, self.begin, self.entry, self.tag1, self.tag2 = ByteEngine(), 0, 0, 0, 0, 0


class Chip2(Chip):
    def reset(self):
        super().reset()
        self.glue.__class__, self.glue.second = Glue2, Second()

    def step(self, ui, uio, rst_n=1):
        g, s = self.glue, self.glue.second
        b = g.bus(self.host, self.byte)
        granted = int(s.engine.req and not self.host.req and not self.byte.req)
        back, data = g.read2 & s.tag2, g.read_data(self.ram_out)
        events = (sum(int(f.level > 0) << k for k, f in enumerate(self.rx)) | int(any(f.level < 4 for f in self.tx)) << 4 | int(self.to_byte.level > 0) << 5
                  | int(any(e.s.irq for e in self.engines)) << 6 | int(g.timer == 0xFFFF) << 7)
        if back:
            g.read2 = 0                         # not for the host and not for the first one
        halted, begin, run, start = s.engine.halted, s.begin, s.run, b.writes_register() and b.addr & 255 == SECOND
        super().step(ui, uio, rst_n)
        if self.glue is not g:
            return                              # reset
        s.tag1, s.tag2 = granted, s.tag1
        if begin:
            s.engine = ByteEngine()
            s.engine.pc = s.entry
        else:
            s.engine.step(run, granted, back, data, events)
            s.run = run & (halted ^ 1)
        s.begin = 0
        if start:
            s.run = s.begin = b.data >> 15
            s.entry = b.data & 0x1FF if s.run else s.entry
