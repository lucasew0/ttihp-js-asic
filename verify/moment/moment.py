"""Two chips at the ends of a cable agree on the exact moment, although their crystals differ and nobody knows how long the cable is.

Two wires, one each way. Both chips beat: a pulse every 10,240 clocks or so, with 16 bits of data behind it. Each chip counts how many clocks after
its own beat the other's arrives. If the slave is late, it hears the master too early and the master hears the slave too late; the cable adds the
same to both. So the two counts are equal exactly when the beats are, whatever the cable. The chips tell each other their counts in the data behind the
pulse, and the slave makes its next round longer or shorter. Two-way time transfer, as in IEEE 1588, White Rabbit and DTP, here by program alone.

  engine 0     the metronome: pulse and data on uo1, the pulse alone on uo3. The fraction of its divider makes the round longer in steps of half a clock
  engine 1     from its own beat on it looks at the other wire on every clock, 64 times
  engine 2     reads the 16 bits behind the other's pulse
  engine 3     the bell: rings uo2 on the beat with the number that the host asked for
  byte-engine  counts, tells, steers; keeps the number of the beat the same on both sides

    python moment/moment.py both|oneway|noise|spikes FROM TO        random crystals and cables"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402

DIV, TICKS = 80, 128
BEAT = """
.wrap_target
        set l0=1 l2=1 [3]       ; the moment
on:     set l0=0 l2=0 [2]
        nop [7]
        pull
        ld x 15
bit:    out l0 tsr [2]
        jmp x-- bit
        set l0=0 [6]
        ld y 3
rest:   nop [6]
        jmp y-- rest
        nop [6]
.wrap
first:  wait rise l1 side 1 resync   ; the slave begins with the first pulse that it hears
        jmp on
"""
LOOK = """
.wrap_target
        wait rise l0
        ld x 3
word:   """ + "in l1\n" * 16 + """
        jmp x-- word
.wrap
"""
READ = """
.wrap_target
        wait rise l0 resync
        ld x 15
        nop [7]
        nop [7]
        nop
bit:    in l0 [2]
        jmp x-- bit
.wrap
"""
BELL = """
.wrap_target
        wait doorbell
        wait rise l0 side 1     ; on the very clock of the beat
        nop [7]
        set l1=0
        wait !doorbell
.wrap
"""
NONE = 127                      # nothing came in the time

VARS = "ROLE N TURN MISS FAR GOOD A B OFF BELL BEATS WHEN GAP WILD".split()   # words 1 to 14 of the SRAM
FIRMWARE = "        b   main\n" + "".join(f"{v}:{' ' * (7 - len(v))}.word 0\n" for v in VARS) + f"""
check:  mov  r3, r1                     ; r3: the four check bits for the lower twelve bits of r1; all zeros is not a good word
        shri r3, 4
        xor  r3, r1
        mov  r4, r1
        shri r4, 8
        xor  r3, r4
        andi r3, 15
        ldi  r4, 15
        xor  r3, r4
        jr   r7
main:   ldi  r6, 0                      ; r6: how many clocks after our beat the other one came
        ldi  r5, 4
        ldi  r4, 0
word:   in   r1, STATUS1
        andi r1, 0x20
        beq  word
        cmpi r5, 4
        bne  after
        in   r1, TIMER
        st   r1, [r0+WHEN]
after:  in   r1, RX1
        cmpi r4, 0
        bne  next
        cmpi r1, 0
        bne  low
        addi r6, r6, 17                 ; 16 looks and the jump between two words
        b    next
low:    mov  r2, r1
        andi r2, 1
        bne  hit
        addi r6, r6, 1
        shri r1, 1
        b    low
hit:    ldi  r4, 1
next:   addi r5, r5, -1
        bne  word
        cmpi r4, 0
        bne  tell
        ldi  r6, {NONE}
tell:   in   r1, STATUS2                ; whatever word is already here is from an earlier beat
        andi r1, 0x20
        beq  fresh
        in   r1, RX2                    ; again and again: somebody is there, but at another moment
        ld   r3, [r0+FAR]
        addi r3, r3, 1
        st   r3, [r0+FAR]
        b    tell
fresh:  ld   r2, [r0+N]
        addi r2, r2, 1                  ; the number of this beat
        andi r2, 31
        st   r2, [r0+N]
        ld   r1, [r0+BEATS]
        addi r1, r1, 1
        st   r1, [r0+BEATS]
        mov  r1, r2
        shli r1, 7
        or   r1, r6
        call check
        shli r3, 12
        or   r1, r3
        out  r1, TX0
hear:   in   r1, STATUS2
        andi r1, 0x20
        bne  got
        in   r1, STATUS1                ; our next beat already: nothing came
        andi r1, 0x20
        beq  hear
        b    lost
got:    in   r1, RX2
        call check
        mov  r2, r1
        shri r2, 12
        sub  r2, r3
        bne  lost
        st   r2, [r0+MISS]
        mov  r5, r1
        andi r5, 127                    ; r5: how many clocks after its own beat the other one heard us
        st   r6, [r0+A]
        st   r5, [r0+B]
        ld   r2, [r0+ROLE]
        beq  far
        shri r1, 7
        andi r1, 31
        ld   r2, [r0+N]
        sub  r2, r1
        beq  far
        ld   r3, [r0+GOOD]              ; another number than ours: whoever has the beat wants to hear that twice
        cmpi r3, 16
        ldi  r3, 0
        st   r3, [r0+GOOD]
        beq  far
        st   r1, [r0+N]
far:    in   r3, TIMER                  ; the other's word must come a known time after our beat. If not, we took a bit of its data for its beat:
        ld   r2, [r0+WHEN]              ; both ends then see a high line at once and believe that they agree, half a round apart
        sub  r3, r2
        st   r3, [r0+GAP]
        CHECK
        ldi  r3, 0
        cmpi r5, {NONE}
        beq  away
        cmpi r6, {NONE}
        bne  near
away:   ld   r3, [r0+FAR]
        addi r3, r3, 1
near:   st   r3, [r0+FAR]
        ld   r2, [r0+ROLE]
        beq  bell                       ; the master only beats
        cmpi r3, 8
        bcs  steer
again:  ldi  r3, 0
        st   r3, [r0+FAR]
        st   r3, [r0+GOOD]
        ldi  r3, 3                      ; far away for eight beats: begin again with the next pulse
        out  r3, CTRL0
        jal  r0, main
steer:  mov  r2, r6                     ; r2: twice as much as we are early
        STEER
        st   r2, [r0+OFF]
        ld   r3, [r0+GOOD]              ; whoever has the beat does not believe one wild count (a spike on the wire), only four in a row
        cmpi r3, 16
        bne  take
        addi r3, r2, 12
        cmpi r3, 25
        bcs  take
        ld   r3, [r0+WILD]
        addi r3, r3, 1
        st   r3, [r0+WILD]
        cmpi r3, 4
        bcs  alone
take:   ldi  r3, 0
        st   r3, [r0+WILD]
        ld   r3, [r0+TURN]              ; the sum of all of them, kept between 1536 and 2560: what our crystal does wrong
        add  r3, r2
        li   r4, 1536
        mov  r1, r3
        sub  r1, r4
        bpl  above
        mov  r3, r4
above:  li   r4, 2560
        mov  r1, r3
        sub  r1, r4
        bmi  below
        mov  r3, r4
below:  st   r3, [r0+TURN]
        shri r3, 4
        li   r4, 256
        add  r2, r4
        shri r2, 1
        add  r3, r2
        li   r4, 128
        sub  r3, r4
        out  r3, FRAC0
        ld   r2, [r0+OFF]               ; two clocks or less for sixteen beats: we have it
        addi r2, r2, 4
        cmpi r2, 9
        ldi  r1, 0
        bcs  small
        b    bad
small:  ld   r1, [r0+GOOD]
        cmpi r1, 16
        beq  bad
        addi r1, r1, 1
bad:    st   r1, [r0+GOOD]
        shri r1, 4
        out  r1, LINE
        b    bell
lost:   ld   r1, [r0+MISS]
        addi r1, r1, 1
        st   r1, [r0+MISS]
        ld   r1, [r0+ROLE]
        beq  bell
        ld   r3, [r0+FAR]
        cmpi r3, 8
        bcs  alone
        jal  r0, again
alone:  ld   r1, [r0+TURN]              ; nothing heard: go on with the crystal's fault as it was
        shri r1, 4
        out  r1, FRAC0
bell:   ld   r1, [r0+N]
        addi r1, r1, 1
        andi r1, 31
        ld   r2, [r0+BELL]
        sub  r1, r2
        li   r1, 0x100
        beq  ring
        li   r1, 0x200
ring:   out  r1, FLAGS3
        jal  r0, main
"""
GAP = 6450                      # clocks from our beat to the end of the other's word when all is well
CHECK = f"""li   r2, {GAP - 400}
        sub  r3, r2
        cmpi r3, 0
        bmi  astray
        li   r2, 800
        sub  r3, r2
        bmi  fits
astray: ld   r3, [r0+FAR]
        addi r3, r3, 1
        st   r3, [r0+FAR]
        jal  r0, lost
fits:"""
STEER = {"both": "sub  r2, r5", "one way": "addi r2, r2, -30"}       # "one way": the control. It wants the other beat 30 clocks after its own and does not ask how far it had come


def image(way="both", check=CHECK):
    names = {v: i + 1 for i, v in enumerate(VARS)}
    for e in range(4):
        names |= {f"STATUS{e}": R.eng(e, R.E_STATUS) & 255, f"RX{e}": R.eng(e, R.E_RXFIFO) & 255, f"TX{e}": R.eng(e, R.E_TXFIFO) & 255,
                  f"FLAGS{e}": R.eng(e, R.E_FLAGS) & 255, f"CTRL{e}": R.eng(e, 0) & 255, f"FRAC{e}": R.eng(e, R.E_DIV_FRAC) & 255}
    return byteasm(FIRMWARE.replace("STEER\n", STEER[way] + "\n").replace("CHECK\n", check + "\n"), consts=names | {"LINE": R.HOST_IRQ, "TIMER": R.TIMER})[0]


OUT, IN, RING, MOMENT = R.uo(1), R.uio(3), R.uo(2), R.uo(3)


class End(Board):
    pair = None

    def __init__(self, slave, way="both", check=CHECK):
        super().__init__(CHIP, TOP, uio_in=0xFF & ~8, ena=1)
        w = lambda reg, v: self.write(reg, [v])  # noqa: E731
        for e in range(4):
            w(R.eng(e, R.E_PC), 0)
        w(R.glob(R.G_PINSEL) + OUT, R.pinsel(0, 0))
        w(R.glob(R.G_PINSEL) + RING, R.pinsel(3, 1))
        w(R.glob(R.G_PINSEL) + MOMENT, R.pinsel(0, 2))
        raw = R.shift_cfg(16, 16, autopull=False, autopush=True)
        beat = bitasm(BEAT)
        self.setup_engine(0, beat, div=DIV, frac=128, shift=raw, lanecfg=R.lane_cfg({0: {"oe"}, 2: {"oe"}}), lanein0=R.lane_in(0, IN), sscfg=0)
        self.setup_engine(1, bitasm(LOOK), div=1, shift=raw, lanein0=R.lane_in(R.LOOP_UO(3), IN))
        self.setup_engine(2, bitasm(READ), div=DIV, shift=raw, lanein0=R.lane_in(IN))
        self.setup_engine(3, bitasm(BELL), div=DIV, sscfg=1, lanecfg=R.lane_cfg({1: {"oe"}}), lanein0=R.lane_in(R.LOOP_UO(3)))
        if slave:
            w(R.eng(0, R.E_START), beat.labels["first"])
        self.write(0, image(way, check))
        self.put(ROLE=int(slave), TURN=2048, BELL=99)
        w(R.glob(R.G_CTRL), 0x10E)

    def clock(self, n=1):
        """While the host talks to one chip, time goes on for the other one too"""
        if not self.pair:
            return super().clock(n)
        goal = self.n + n
        self.pair.run(lambda: self.n >= goal)

    def begin(self):
        self.write(R.glob(R.G_CTRL), [1])

    def put(self, **v):
        for n, x in v.items():
            self.write(1 + VARS.index(n), [x])

    def var(self, n):
        return self.read(1 + VARS.index(n))


class Pair:
    """Two chips, each with its own crystal, and a cable. All times in nanoseconds, the same for both."""

    def __init__(self, ns=100.0, ppm=(0.0, 0.0), seed=0, noise=0.0, way="both", check=CHECK, back=None, start=None, spikes=0.0):
        r = random.Random(f"moment/{seed}")
        self.spikes = spikes * 1e-6                          # per ns; given per ms
        self.r, self.noise, self.delay = r, noise, (ns, ns if back is None else back)       # to the slave, and back
        self.ends = End(False, way, check), End(True, way, check)
        self.period = [CLOCK_NS * (1 + p * 1e-6) for p in ppm]
        self.ends[1].clock(r.randrange(0, 12000) if start is None else start)       # the slave is switched on that much later
        for e in self.ends:
            e.begin()
        self.t = [r.uniform(0, 16), r.uniform(0, 16)]
        self.on_way = [[], []]                  # edges that travel to end 0, to end 1: (when they arrive, level)
        self.last = [0, 0]
        self.beats, self.rings, self.cut = [[], []], [[], []], [False, False]
        self.uo = [0, 0]
        for e in self.ends:
            e.pair = self

    def go(self, ns):
        end = max(self.t) + ns
        self.run(lambda: min(self.t) > end)

    def run(self, done):
        t, period, sims = self.t, self.period, [e.sim for e in self.ends]
        while not done():
            i = 0 if t[0] <= t[1] else 1
            now = t[i]
            s, way = sims[i], self.on_way[i]
            if self.spikes and self.r.random() < self.spikes * period[i]:       # 50 to 300 ns of the other level
                up = s.uio_in >> 3 & 1
                if not way or way[0][0] > now + 400:
                    way[:0] = [(now, 1 - up), (now + self.r.uniform(50, 300), up)]
            while way and way[0][0] <= now:
                level = way.pop(0)[1]
                s.uio_in = 0xFF if level and not self.cut[i] else 0xF7
            s.ui_in = self.ends[i].spi | self.ends[i].ui
            s.clock()
            self.ends[i].n += 1
            uo = s.uo_out & 14
            if uo != self.uo[i]:
                rose = uo & ~self.uo[i]
                if (uo ^ self.uo[i]) & 2:
                    arrive = now + self.delay[1 - i] + (self.r.gauss(0, self.noise) if self.noise else 0)
                    self.on_way[1 - i].append((arrive, uo >> 1 & 1))
                if rose & 8:
                    self.beats[i].append(now)
                if rose & 4:
                    self.rings[i].append(now)
                self.uo[i] = uo
            t[i] = now + period[i]

    def pull(self, *cut):
        """Unplug (True) or plug in the wire to end 0, to end 1"""
        self.cut = list(cut)
        for e, c in zip(self.ends, cut):
            if c:
                e.sim.uio_in = 0xF7

    def apart(self, since=0.0):
        """For every beat of the slave after `since`: how long after the master's nearest beat, in ns"""
        a = self.beats[0]
        return [min((b - x for x in a), key=abs) for b in self.beats[1] if since <= b < self.t[0] - 1e4]       # the very last one may still lack its partner


def draw(seed):
    r = random.Random(f"pair/{seed}")
    return dict(ns=r.uniform(1, 500), ppm=(r.uniform(-100, 100), r.uniform(-100, 100)), seed=seed)


def one(job):
    """(worst distance between the beats after 20 ms, average, were all bells rung on the same beat, does the chip say that it has it, metres felt, metres)"""
    seed, k = job
    d = draw(seed) | k
    p = Pair(**d)
    for e in p.ends:
        e.put(BELL=seed % 32)
    p.go(20e6)
    t = p.t[0]
    p.go(20e6)
    x = p.apart(t)
    a, b = ([y for y in q if y > t] for q in p.rings)
    same = len(a) == len(b) > 1 and all(abs(u - v) < 60 for u, v in zip(a, b))
    felt = (p.ends[1].var("A") + p.ends[1].var("B") + 1) / 2 * CLOCK_NS / 5
    return max(map(abs, x)), sum(x) / len(x), same, p.ends[1].var("GOOD"), felt, d["ns"] / 5


def holdover(job):
    """Both wires are pulled for a while and put back: (worst distance while they were off, worst from 10 ms after)"""
    seed, off_ms = job
    p = Pair(**draw(seed))
    p.go(25e6)
    p.pull(True, True)
    t = p.t[0]
    p.go(off_ms * 1e6)
    u = p.t[0]
    p.pull(False, False)
    p.go(10e6)
    v = p.t[0]
    p.go(10e6)
    away = [min((b - x for x in p.beats[0]), key=abs) for b in p.beats[1] if t <= b < u]
    return max(map(abs, away)), max(map(abs, p.apart(v)))


def replaced(job):
    """The two agree, the cable is pulled, the master is another one that beats at another moment, and the cable is put back. The distance after 16 ms.
    check: with or without the look at when the other's word comes"""
    seed, later, check = job
    p = Pair(**draw(seed), check=CHECK if check else "fits:")
    p.go(12e6)
    p.pull(True, True)
    p.go(1e5)
    m = p.ends[0]
    m.pair, m.sim.uio_in = None, 0xF7
    m.clock(later)                          # its beat is somewhere else now
    m.pair, p.on_way[1], p.uo[0] = p, [], m.sim.uo_out & 14
    p.go(1e5)
    p.pull(False, False)
    p.go(16e6)
    t = p.t[0]
    p.go(3e6)
    return max(map(abs, p.apart(t)))


def main():
    import multiprocessing
    what, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    k = {"both": {}, "oneway": dict(way="one way"), "noise": dict(noise=10.0), "spikes": dict(spikes=1.0)}[what]
    with multiprocessing.Pool(int(os.environ.get("JOBS", 4))) as pool:
        out = pool.map(one, [(s, k) for s in range(lo, hi)], chunksize=1)
    worst = sorted(x[0] for x in out)
    print(what, len(out), "pairs: worst distance in ns, middle", round(worst[len(worst) // 2]), "largest", round(worst[-1]), "| averages, less the cable's delay, from" if what == "oneway" else "| averages from", round(min(x[1] - 5 * x[5] * (what == "oneway") for x in out)), "to",
          round(max(x[1] - 5 * x[5] * (what == "oneway") for x in out)), "| bells on the same beat", sum(x[2] for x in out), "| metres felt minus metres", round(min(x[4] - x[5] for x in out), 1), "to",
          round(max(x[4] - x[5] for x in out), 1), "| says it has it", sum(x[3] >= 16 for x in out))


if __name__ == "__main__":
    main()
