"""Golden model of the feeder: four channels that move words between memory and the engines' queues, one at a time."""

from dataclasses import dataclass, field

from lib.sym import choose, pick

PICK, READ, DATA, WRITE = range(4)
CHANNELS = 4
TX, RX = 12, 13                             # queue registers of an engine
four = lambda: field(default_factory=lambda: [0] * CHANNELS)


@dataclass
class Feeder:
    run: list = four()
    done: list = four()
    endless: list = four()
    dir: list = four()                      # 0: memory to a TX queue, 1: an RX queue to memory
    eng: list = four()
    ring: list = four()                     # n > 0: the address goes round inside 2^(n+1) words
    addr: list = four()
    left: list = four()                     # 0 stands for 512
    phase: int = PICK
    ch: int = 0
    hold: int = 0

    def ready(self, k, tx_space, rx_avail):
        e = choose(self.eng, k)
        return pick(choose(self.dir, k) == 1, rx_avail >> e, tx_space >> e) & 1

    def access(self, free, tx_space, rx_avail):
        """(req, we, addr, data) of this clock. `free`: neither the host nor the byte-engine wants the bus."""
        to_mem = choose(self.dir, self.ch) == 1
        reading = self.phase == READ
        at_queue = pick(reading, pick(to_mem, 1, 0), pick(to_mem, 0, 1))
        moving = pick(reading, 1, pick(self.phase == WRITE, 1, 0))
        req = moving & free & pick(at_queue == 1, self.ready(self.ch, tx_space, rx_avail), 1)
        queue = 0x8000 | (choose(self.eng, self.ch) << 5) | pick(to_mem, RX, TX)
        return req, pick(self.phase == WRITE, 1, 0), pick(at_queue == 1, queue, choose(self.addr, self.ch)), self.hold

    def read(self, a):
        k, reg = a >> 2 & 3, a & 3
        if reg == 0:
            busy = pick(self.phase != PICK, pick(self.ch == k, 1, 0), 0)
            get = lambda f: choose(f, k)
            return (get(self.eng) | (get(self.dir) << 2) | (get(self.endless) << 3) | (get(self.ring) << 4) | (get(self.run) << 7)
                    | (busy << 8) | (get(self.done) << 9))
        return choose(self.addr, k) if reg == 1 else choose(self.left, k) if reg == 2 else 0

    def step(self, write, a, v, free, tx_space, rx_avail, returned, data):
        """`write`: register `a` is written with `v`; never on a clock when the feeder has the bus itself."""
        req, _, _, _ = self.access(free, tx_space, rx_avail)
        if self.phase == PICK:
            want = [choose(self.run, k) & self.ready(k, tx_space, rx_avail) for k in ((self.ch + n) & 3 for n in range(1, 5))]
            for n in range(CHANNELS):                   # the one after the last served goes first
                if want[n] == 1:
                    self.ch, self.phase = (self.ch + n + 1) & 3, READ
                    break
        elif self.phase == READ:
            from_queue = choose(self.dir, self.ch)
            if req == 1:
                self.phase = DATA
            elif (from_queue & (self.ready(self.ch, tx_space, rx_avail) ^ 1)) == 1:
                self.phase = PICK                       # somebody else took the word
        elif self.phase == DATA:
            if returned == 1:
                self.hold, self.phase = data, WRITE
        elif req == 1:
            self.phase = PICK
            put = lambda f, value: [pick(self.ch == k, value, x) for k, x in enumerate(f)]
            at, ring = choose(self.addr, self.ch), choose(self.ring, self.ch)
            inside = pick(ring == 0, 511, ((2 << ring) - 1) & 511)
            last = pick(choose(self.left, self.ch) == 1, 1, 0) & (choose(self.endless, self.ch) ^ 1)
            self.left = put(self.left, (choose(self.left, self.ch) - (choose(self.endless, self.ch) ^ 1)) & 511)
            self.run = put(self.run, choose(self.run, self.ch) & (last ^ 1))
            self.done = put(self.done, choose(self.done, self.ch) | last)
            self.addr = put(self.addr, (at & (inside ^ 511)) | ((at + 1) & inside))
        if write == 1:
            on = v >> 7 & 1
            for k in range(CHANNELS):
                hit = lambda reg: a == (k << 2 | reg)
                new = lambda f, reg, value: setattr(self, f, [pick(hit(reg), value, x) if j == k else x for j, x in enumerate(getattr(self, f))])
                new("run", 0, on)
                new("done", 0, 0)
                for f, value in (("eng", v & 3), ("dir", v >> 2 & 1), ("endless", v >> 3 & 1), ("ring", v >> 4 & 7)):
                    new(f, 0, pick(on == 1, value, getattr(self, f)[k]))      # a stop leaves them alone
                new("addr", 1, v & 511)
                new("left", 2, v & 511)
