"""Jobs that keep two pairs of engines busy: engine 0 sends, engine 2 listens to the same wires, the host feeds one and
empties the other. With twins=True engines 1 and 3 copy them. `Bench.play` runs a job with at most one stored bit turned over."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../sw")]

import flipchip  # noqa: E402
from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from lib.sim import Sim  # noqa: E402

OUT = R.lane_cfg({k: {"oe"} for k in range(4)})
UO = [R.uo(k) for k in range(4)]                                    # lane k of the sender is pin uo[k], and read back from there


def job(send, listen, send_div, listen_div, word=16, lsb=True, crc=None, **code):
    shift = lambda **kw: R.shift_cfg(word, word, tx_lsb=lsb, rx_lsb=lsb, **kw)
    return dict(programs={0: assemble(send), 2: assemble(listen)}, word=word, crc=crc,
                settings={0: dict(div=send_div, shift=shift(autopull="pull" not in send, autopush=False), sscfg=code.pop("sscfg", 0),
                                  code=R.code_cfg(tx=code.get("line", "raw"), **{k: v for k, v in code.items() if k != "line"})),
                          2: dict(div=listen_div, shift=shift(autopull=False, autopush="push" not in listen),
                                  code=R.code_cfg(rx=code.get("line", "raw"), **{k: v for k, v in code.items() if k != "line"}))})


JOBS = {
    # start bit, 8 bits, stop bit
    "uart": job("""
        set l0=1
.wrap_target
        pull block
        out l0 0 [6]
        ld x 7
bit:    out l0 tsr crc [6]
        jmp x-- bit
        out l0 1 [7]
.wrap""", """
.wrap_target
        wait fall l0 resync [7]
        nop [2]
        ld x 7
bit:    in l0 crc [6]
        jmp x-- bit
        push block
        clr err rx
.wrap""", 3, 3, word=8, crc=(8, 0x07)),
    # data on lane 0, clock on lane 1: the listener samples when the clock rises
    "spi": job("""
        set l0=0 l1=0
.wrap_target
        out l0 tsr crc side 0 [3]
        nop side 1 [3]
.wrap""", """
.wrap_target
        wait rise l1
        in l0 crc
.wrap""", 3, 1, lsb=False, sscfg=1, crc=(16, 0x1021)),
    # Manchester: a start pulse, then two halves a bit
    "manchester": job("""
        set l0=0
.wrap_target
        pull block
        set l0=1 [3]
        set l0=0 [3]
        ld x 15
bit:    out l0 tsr crc [2]
        jmp x-- bit
        set l0=0 [7]
        nop [7]
.wrap""", """
.wrap_target
        wait rise l0 resync [7]
        nop
        ld x 15
bit:    in l0 dec crc [2]
        jmp x-- bit
        push block
        clr err rx
        wait low l0
.wrap""", 4, 4, line="manchester", crc=(32, 0x04C11DB7)),
    # a zero turns the level over, a seventh bit goes in after six ones; both wires of a pair
    "stuffed": job("""
        set l0=1 l1=0
.wrap_target
        pull block
        mode txstuff
        set l0=0 l1=1 [5]
        ld x 15
bit:    out l0 tsr crc [4]
        jmp x-- bit
        set l0=1 l1=0 [7]
        nop [7]
.wrap""", """
.wrap_target
        wait fall l0 resync
        mode rxdestuff
        nop [7]
        ld x 15
bit:    in l0 dec crc [4]
        jmp x-- bit
        push block
        clr err rx
        wait high l0 [7]
.wrap""", 4, 4, line="nrzi", stuff_n=6, ones_only=True, sscfg=R.SS_DIFF, crc=(16, 0x8005)),
}
PINS = [R.uo(k) for k in range(4)]                                   # lane k of the sender drives uo[k]; the listener hears uo[0] and uo[1]


class Bench:
    def __init__(self, src, work):
        files, self.places = flipchip.build(src, work)
        self.s = Sim(files, "flip_top")
        self.fresh = self.s.snapshot()

    # the chip, a clock at a time
    def clock(self, n=1):
        s = self.s
        for _ in range(n):
            if self.flip and self.n == self.flip[0]:
                s.on, (s.block, s.what, s.nth) = 1, self.flip[1:]
                s.clock()
                s.on = 0
            else:
                s.clock()
            self.n += 1
            pins = (s.uo_out & 63, s.uio_out, s.uio_oe)
            if pins != self.pins[-1][1]:
                self.pins.append((self.n, pins))
            if s.differ and not self.noticed:
                self.noticed = self.n

    def transfer(self, data):
        s, out = self.s, []
        s.ui_in = 0
        self.clock(4)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                s.ui_in = (byte >> i & 1) << 5
                self.clock(4)
                v = v << 1 | s.uo_out >> 7
                s.ui_in = (byte >> i & 1) << 5 | 1 << 7
                self.clock(4)
            out.append(v)
        s.ui_in = 0
        self.clock(4)
        s.ui_in = 1 << 6
        self.clock(4)
        return out

    def write(self, addr, *words):
        self.transfer([2, addr >> 8, addr & 255] + [b for w in words for b in (w >> 8, w & 255)])

    def read(self, addr):
        d = self.transfer([3, addr >> 8, addr & 255, 0, 0, 0])
        return d[4] << 8 | d[5]

    # a job
    def setup(self, name, twin):
        s = self.s
        s.restore(self.fresh)
        self.n, self.flip, self.noticed, self.pins = 0, None, 0, [(0, None)]
        s.on, s.uio_in, s.ui_in, s.rst_n = 0, 255, 1 << 6, 0
        self.clock(4)
        s.rst_n = 1
        self.clock(4)
        self.load(name, twin)
        self.ready, self.started = s.snapshot(), self.n

    def load(self, name, twin):
        j = JOBS[name]
        if twin:
            self.write(R.glob(R.TWIN), twin)
        for e, c in j["settings"].items():
            self.write(R.BANK_BASE + 32 * e, *j["programs"][e].words)
            p = j["programs"][e]
            self.write(R.eng(e, R.E_START), p.start, p.wrap_target << 8 | p.wrap, c["div"], 0, c["shift"], c["code"],
                       R.lane_cfg({k: {"oe"} for k in range(4)}) if e == 0 else 0, R.lane_in(PINS[0], PINS[1]), 0, c.get("sscfg", 0))
        self.write(R.glob(R.G_PINSEL + PINS[0]), R.pinsel(0, 0), R.pinsel(0, 1))
        if j["crc"]:
            width, poly = j["crc"]
            for unit, tap in ((R.CRC0, 0), (R.CRC1, 2 << 7 | 1 << 9)):
                self.write(R.glob(unit), width - 1 | 1 << 6 | tap, poly & 0xFFFF, poly >> 16, 0, 0, 0, 0)
        self.write(R.glob(R.G_CTRL), 0b0101)

    def play(self, words, flip=None):
        """After `setup`: four words at a time go in, come out at the other end and are read. flip = (clock, block, what, nth)"""
        self.s.restore(self.ready)
        self.n, self.flip, self.noticed, self.pins = self.started, flip, 0, [(0, None)]
        got = []
        for at in range(0, len(words), 4):
            for w in words[at:at + 4]:
                self.write(R.eng(0, R.E_TXFIFO), w)
            for w in words[at:at + 4]:
                self.clock(300)
                got.append(self.read(R.eng(2, R.E_RXFIFO)))
        sums = [self.read(R.glob(u + k)) for u in (R.CRC0, R.CRC1) for k in (5, 6)]
        return self.pins[1:], got, sums
