"""The chip as the go-between: a table of plan.py in its memory and one short program that walks it. Side S is an SPI bus, side U a pair of serial lines.

An exchange on either side is three bytes there (code, byte, check) and three back. The check is code + byte + 0x5A."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, d) for d in ("..", "../fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

LOSTCODE, TABLE = 127, 96

SPI = """
        set l0=0 l3=1
.wrap_target
        wait txavail
        set l3=0 [1]
        ld y 47
bit:    out l1 tsr side {first} [1]
        in l2 side {second}
        jmp y-- bit
        set l0=0 [1]
        set l3=1 [3]
.wrap
"""
TX = """
.wrap_target
        pull block
        out l0 0
        ld x 7
bit:    out l0 tsr
        jmp x-- bit
        out l0 1
.wrap
"""
RX = """
.wrap_target
start:  wait fall l0 resync
        jmp pin l0 start
        ld x 7
bit:    in l0
        jmp x-- bit
.wrap
"""
# engine 0: SPI, 1: serial out, 2: serial in. r6: place in the table, r5: the byte that is on its way
WALK = """
S_TX = 0x0C
S_RX = 0x0D
U_TX = 0x2C
U_RX = 0x4D
U_ST = 0x4B
TIMER = 0xB8
MAIL = 0xB0
        li   r6, TABLE
        ldi  r5, 0
state:  ld   r4, [r6]
        mov  r1, r4
        andi r1, 0x7F               ; code
        ldi  r2, 0
        mov  r3, r4
        andi r3, 0x80
        beq  bare
        mov  r2, r5
bare:   mov  r3, r1
        add  r3, r2
        addi r3, r3, 30
        addi r3, r3, 30
        addi r3, r3, 30             ; 0x5A
        shri r4, 8
        andi r4, 1
        bne  serial

        out  r1, S_TX
        out  r2, S_TX
        out  r3, S_TX
        ldi  r4, 6
spi:    waitev 1
        mov  r1, r2
        mov  r2, r3
        in   r3, S_RX
        cmpi r4, 4
        bne  half
        out  r0, S_TX               ; the answer is ready, three more bytes to clock it in
        out  r0, S_TX
        out  r0, S_TX
half:   addi r4, r4, -1
        bne  spi
        b    check

serial: in   r7, U_ST               ; nothing old may be left
        andi r7, 0x20
        beq  clean
        in   r7, U_RX
        b    serial
clean:  out  r1, U_TX
        out  r2, U_TX
        out  r3, U_TX
        li   r7, LATE
        out  r7, TIMER
        ldi  r4, 3
hear:   waitev 0x84
        in   r7, U_ST
        andi r7, 0x20
        beq  late                   ; the timer
        mov  r1, r2
        mov  r2, r3
        in   r3, U_RX
        addi r4, r4, -1
        bne  hear
        b    check
late:   in   r7, TIMER              ; may be an old event: is the time really over?
        shri r7, 15
        bne  hear
        b    lost

check:  mov  r7, r1
        add  r7, r2
        addi r7, r7, 30
        addi r7, r7, 30
        addi r7, r7, 30
        sub  r7, r3
        andi r7, 0xFF
        beq  whole
lost:   ldi  r1, LOST
whole:  addi r6, r6, 1
        ld   r3, [r6]
        cmpi r3, 0
        beq  never                  ; an answer that this device never gave before
        mov  r7, r3
        shri r7, 9
        sub  r7, r1
        bne  whole
        mov  r7, r3
        shri r7, 8
        andi r7, 1
        beq  go
        mov  r5, r2
go:     mov  r6, r3
        andi r6, 0xFF
        shli r6, 1                  ; states begin at even places
        b    state
never:  out  r1, MAIL
        halt
"""


def encode(table, side, t_says, l_asks, codes):
    """[(action, {seen: next})] as memory words. `side`: 1 if the talker is on the serial lines; `codes`: (T or L, message) -> 1..126"""
    words, at = [], []
    for act, row in table:
        at.append(len(words))
        words += [0] * (len(row) + 2 + len(row) % 2)
    for n, (act, row) in enumerate(table):
        serial = side == (act[0] == "T")
        w = [codes[act[0], act[1]] | 0x80 * (len(act) == 3) | 0x100 * serial]
        for seen, to in sorted(row.items(), key=lambda kv: kv[0][0] == "LOST"):
            code = LOSTCODE if seen[0] == "LOST" else codes[act[0], seen[0]]
            keep = act[0] == "T" and seen[0] in t_says
            w.append(code << 9 | keep << 8 | (TABLE + at[to]) // 2)
        words[at[n]:at[n] + len(w) + 1] = w + [0]
    return words


class TooBig(Exception):
    pass


class Side:
    """A device behind a wire. Damages what it hears or says with probability `loss`."""

    def __init__(self, react, rng, loss):
        self.react, self.rng, self.loss, self.got, self.exchanges, self.lost = react, rng, loss, [], 0, 0

    def frame(self, got):
        """Three bytes in, three out, or None for silence"""
        self.exchanges += 1
        if self.rng.random() < self.loss:
            got[self.rng.randrange(3)] ^= 1 << self.rng.randrange(8)
            self.lost += 1
        if (got[0] + got[1] + 0x5A) & 255 != got[2]:
            return None
        code, byte = self.react(got[0], got[1])
        out = [code, byte, (code + byte + 0x5A) & 255]
        if self.rng.random() < self.loss:
            out[self.rng.randrange(3)] ^= 1 << self.rng.randrange(8)
            self.lost += 1
        return out


class SpiDevice(Side):
    CS, SCK, MOSI, MISO = 3, 1, 2, 1

    def wire(self, mode, msb):
        self.cpol, self.cpha, self.msb = mode >> 1, mode & 1, msb
        self.last, self.bits, self.out, self.level = self.cpol, None, [], 1
        return self

    def step(self, uo):
        if uo >> self.CS & 1:
            self.bits, self.level, self.last = None, 1, uo >> self.SCK & 1
            return self.level
        sck, mosi = uo >> self.SCK & 1, uo >> self.MOSI & 1
        if self.bits is None:
            self.bits, self.out, self.last = [], [], sck
        if sck != self.last:
            self.last = sck
            leading = sck != self.cpol
            if leading != bool(self.cpha):                           # sample
                self.bits.append(mosi)
                if len(self.bits) == 24:
                    b = [sum(v << (7 - i if self.msb else i) for i, v in enumerate(self.bits[8 * k:8 * k + 8])) for k in range(3)]
                    r = self.frame(b)
                    self.out = [] if r is None else [x >> (7 - i if self.msb else i) & 1 for x in r for i in range(8)]
            else:                                                    # shift
                n = len(self.bits) - 24
                self.level = self.out[n] if 0 <= n < len(self.out) else 1
        return self.level


class SerialDevice(Side):
    def wire(self, bit, msb, inverted):
        self.bit, self.msb, self.inv = bit, msb, inverted
        self.count, self.bytes, self.queue, self.wait, self.t = None, [], [], 0, 0
        self.last = 1
        return self

    def step(self, line):
        line ^= self.inv
        self.t += 1
        if self.count is None:
            if self.last and not line:
                self.count, self.sofar = 0, []
            elif self.bytes and self.t - self.when > 15 * self.bit:
                self.bytes = []                                      # a frame broken off
        else:
            self.count += 1
            if self.count % self.bit == self.bit // 2:
                self.sofar.append(line)
                if len(self.sofar) == 10:
                    self.count, self.when = None, self.t
                    v = self.sofar[1:9]
                    self.bytes.append(sum(b << (7 - i if self.msb else i) for i, b in enumerate(v)))
                    if len(self.bytes) == 3:
                        r = self.frame(self.bytes)
                        self.bytes = []
                        self.queue = [1] * (2 * self.bit)
                        for x in r or []:
                            order = [x >> (7 - i if self.msb else i) & 1 for i in range(8)]
                            for b in [0, *order, 1]:
                                self.queue += [b] * self.bit
                        self.queue.reverse()
        self.last = line
        return (self.queue.pop() if self.queue else 1) ^ self.inv


class Bridge:
    def __init__(self, table, talker, listener, seed, loss=0.0, serial_talker=False, wait=0.3, patch=None):
        rng = self.rng = random.Random(seed)
        self.given, self.taken = [], []
        talker.reset()
        listener.reset()
        names = {("T", m) for m in ("-", *talker.asks, *talker.says)} | {("L", m) for m in ("-", *listener.asks, *listener.says)}
        codes = {}
        for s in "TL":
            mine = sorted(m for x, m in names if x == s)
            codes.update(zip([(s, m) for m in mine], rng.sample(range(1, LOSTCODE), len(mine))))
        back = {(s, c): m for (s, m), c in codes.items()}

        def supply():
            self.given.append(rng.randrange(256))
            return self.given[-1]

        def talk(code, byte):
            m = back.get(("T", code), "-")
            name, b = talker.hear((m, None), supply if rng.random() >= wait else None)
            return codes["T", name], rng.randrange(256) if b is None else b

        def listen(code, byte):
            m = back.get(("L", code), "-")
            (name, _), took = listener.hear((m, byte))
            if took is not None:
                self.taken += took if isinstance(took, tuple) else (took,)
            return codes["L", name], rng.randrange(256)
        s_react, u_react = (listen, talk) if serial_talker else (talk, listen)
        self.mode, msb, half = rng.randrange(4), rng.random() < .5, rng.randint(2, 6)
        div, u_msb, inv = rng.randint(6, 30), rng.random() < .5, rng.random() < .5
        self.how = f"SPI mode {self.mode}, {60 / (4 * half):.1f} MHz, {'MSB' if msb else 'LSB'} first; serial {60e3 / (2 * div):.0f} kbit/s, {'MSB' if u_msb else 'LSB'} first{', inverted' if inv else ''}"
        self.spi = SpiDevice(s_react, random.Random(seed + 1), loss).wire(self.mode, msb)
        self.serial = SerialDevice(u_react, random.Random(seed + 2), loss).wire(2 * div, u_msb, int(inv))
        words = encode(table, int(serial_talker), talker.carries, listener.carries, codes)
        late = 65536 - min(60000, 2 * div * (3 * 10 + 4 + 3 * 10 + 8))
        code, _ = basm(WALK.replace("LATE", str(late)).replace("LOST", str(LOSTCODE)).replace("li   r6, TABLE", f"li   r6, {TABLE}"))
        assert len(code) <= TABLE
        if len(words) > 512 - TABLE:
            raise TooBig(len(words))
        self.size = len(code), len(words)
        b = self.b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.ui = int(not inv) | 2
        cpha = self.mode & 1
        b.setup_engine(0, assemble(SPI.format(first=cpha, second=1 - cpha)), div=half,
                       shift=R.shift_cfg(tx_lsb=not msb, rx_lsb=not msb), lanecfg=R.lane_cfg({0: {"oe", "inv_out"} if self.mode >> 1 else {"oe"}, 1: {"oe"}, 3: {"oe"}}),
                       lanein1=R.lane_in(R.ui(1), 0), sscfg=0)
        b.setup_engine(1, assemble(TX), div=div, shift=R.shift_cfg(tx_lsb=not u_msb, autopull=False, autopush=False), lanecfg=R.lane_cfg({0: {"oe", "inv_out"} if inv else {"oe"}}))
        b.setup_engine(2, assemble(RX), div=div, shift=R.shift_cfg(rx_lsb=not u_msb, autopull=False), lanecfg=R.lane_cfg({0: {"inv_in"} if inv else set()}), lanein0=R.lane_in(R.ui(0)))
        for pin, e, lane in ((0, 1, 0), (1, 0, 0), (2, 0, 1), (3, 0, 3)):
            b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(e, lane))
        b.write(R.SRAM_BASE, code)
        b.write(R.SRAM_BASE + TABLE, words)

        def world(sim):
            uo = sim.uo_out
            b.ui = self.serial.step(uo & 1) | self.spi.step(uo) << 1
        b.write(R.glob(R.G_CTRL), 0b0111)
        b.clock(20 * div)
        b.every_clock.append(world)
        b.write(R.glob(R.G_CTRL), 0x100)

    def run(self, count, limit=3_000_000):
        """Until `count` bytes have arrived. Returns "" or what went wrong."""
        b = self.b
        while len(self.taken) < count and b.n < limit:
            b.clock(500)
            if self.taken != self.given[:len(self.taken)]:
                return f"byte {len(self.taken)}: {self.taken[-3:]} instead of {self.given[len(self.taken) - 3:len(self.taken)]}"
        if len(self.taken) < count:
            stat = b.read(R.glob(R.MBOX_STAT))
            return f"stuck after {len(self.taken)} bytes" + (f", unknown answer {b.read(R.glob(R.MBOX))}" if stat & 0x80 else "")
        return ""
