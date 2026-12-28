"""Golden model of the feeder: four channels that move words between memory and the engines' queues, one at a time.
A channel can look things up instead: a word an engine received is an address, and the word there is the answer."""

from dataclasses import dataclass, field

from lib.sym import choose, pick

PICK, READ, DATA, WRITE = range(4)
CHANNELS = 4
TX, RX = 12, 13                             # queue registers of an engine
four = lambda: field(default_factory=lambda: [0] * CHANNELS)


def changing(ring):
    """The address bits that change inside a ring"""
    return pick(ring == 0, 511, ((2 << ring) - 1) & 511)


def after(at, ring):
    return (at & (changing(ring) ^ 511)) | ((at + 1) & changing(ring))


@dataclass
class Feeder:
    run: list = four()
    done: list = four()
    endless: list = four()
    dir: list = four()                      # 0: memory to a TX queue, 1: an RX queue to memory
    eng: list = four()
    ring: list = four()                     # n > 0: the address goes round inside 2^(n+1) words
    addr: list = four()
    page: list = four()                     # 1: ADDR is a place in the second memory. Lookups are always in the first
    left: list = four()                     # 0 stands for 512
    look: list = four()                     # a word from `eng` is an address in the ring, the answer goes to engine `to`
    to: list = four()
    keeps: list = field(default_factory=lambda: [0] * 2)    # HOLD, for channel 0 that sends and channel 1 that receives:
    kept: list = field(default_factory=lambda: [0] * 2)     # where the last message that counts ended
    said: tuple = (0, 0, 0, 0)              # what the engines said a clock ago: tx keep, rx keep, tx undo, rx undo
    asked: tuple = (0, 0)                   # 1 for a question on its way, newest first, and whose answer it is
    asked_to: tuple = (0, 0)
    step_on: int = 0                        # the channel `resting` is still at the word just looked up
    resting: int = 0
    phase: int = PICK
    ch: int = 0
    hold: int = 0

    def ready(self, k, tx_space, rx_avail):
        e = choose(self.eng, k)
        return pick(choose(self.dir, k) == 1, rx_avail >> e, tx_space >> e) & 1

    def question(self, free, rx_avail, heads):
        """(1 if one is taken on this clock, its channel, the place in memory)"""
        waiting = [choose(self.run, k) & choose(self.look, k) & (rx_avail >> choose(self.eng, k)) & 1 for k in range(CHANNELS)]
        any_, q = 0, 0
        for k in reversed(range(CHANNELS)):             # the lowest goes first
            any_, q = any_ | waiting[k], pick(waiting[k] == 1, k, q)
        rim = changing(choose(self.ring, q))
        return any_ & free, q, (choose(self.addr, q) & (rim ^ 511)) | (choose(heads, choose(self.eng, q)) & rim)

    def shortcuts(self, free, rx_avail, heads):
        """Four bits each: received word taken, old answer thrown away, answer put into the TX queue."""
        ask, q, _ = self.question(free, rx_avail, heads)
        return ask << choose(self.eng, q), ask << choose(self.to, q), self.asked[1] << self.asked_to[1]

    def told(self, k):
        """(keep, undo) for channel 0 or 1"""
        on, e = self.keeps[k] & (self.run[k] | self.done[k]) & ((self.look[0] | self.look[1]) ^ 1), self.eng[k]
        return on & self.said[k] >> e & 1, on & self.said[2 + k] >> e & 1

    def end(self, k, level):
        """Where the message that is over ended. `level`: words in the engine's queue"""
        flying = pick(self.phase >= DATA, pick(self.ch == k, 1, 0), 0)
        rim, addr = changing(self.ring[k]), self.addr[k]
        waiting = addr + choose(level, self.eng[k]) + flying if k else addr - choose(level, self.eng[k])
        return (addr & (rim ^ 511)) | (waiting & rim)

    def dropped(self):
        """The word on its way belongs to a message that never happened."""
        return pick(self.phase != PICK, sum(self.told(k)[1] & pick(self.ch == k, 1, 0) for k in (0, 1)), 0) & 1

    def access(self, free, tx_space, rx_avail, heads):
        """(req, we, addr, data, look, place) of this clock. `free`: neither the host nor the byte-engine wants the bus."""
        ask, _, place = self.question(free, rx_avail, heads)
        return *self.moving(free & (ask ^ 1), tx_space, rx_avail), ask, place

    def moving(self, free, tx_space, rx_avail):
        to_mem = choose(self.dir, self.ch) == 1
        reading = self.phase == READ
        at_queue = pick(reading, pick(to_mem, 1, 0), pick(to_mem, 0, 1))
        moving = pick(reading, 1, pick(self.phase == WRITE, 1, 0))
        req = moving & free & (self.dropped() ^ 1) & pick(at_queue == 1, self.ready(self.ch, tx_space, rx_avail), 1)
        queue = 0x8000 | (choose(self.eng, self.ch) << 5) | pick(to_mem, RX, TX)
        return req, pick(self.phase == WRITE, 1, 0), pick(at_queue == 1, queue, choose(self.addr, self.ch) | choose(self.page, self.ch) << 9), self.hold

    def read(self, a):
        k, reg = a >> 2 & 3, a & 3
        if reg == 0:
            busy = pick(self.phase != PICK, pick(self.ch == k, 1, 0), 0)
            get = lambda f: choose(f, k)
            return (get(self.eng) | (get(self.dir) << 2) | (get(self.endless) << 3) | (get(self.ring) << 4) | (get(self.run) << 7)
                    | (busy << 8) | (get(self.done) << 9) | (get(self.look) << 10) | (get(self.to) << 11) | (choose(self.keeps + [0, 0], k) << 13))
        return choose(self.addr, k) | choose(self.page, k) << 9 if reg == 1 else choose(self.left, k) if reg == 2 else choose(self.kept + [0, 0], k)

    def step(self, write, a, v, free, tx_space, rx_avail, heads, returned, data, says=(0, 0, 0, 0), tx_level=(0,) * 4, rx_level=(0,) * 4):
        """`write`: register `a` is written with `v`; never on a clock when the feeder has the bus itself."""
        ask, q, place = self.question(free, rx_avail, heads)
        req, _, _, _ = self.moving(free & (ask ^ 1), tx_space, rx_avail)
        news = [(*self.told(k), self.end(k, level)) for k, level in enumerate((tx_level, rx_level))]
        again = (self.addr[0] - self.kept[0]) & changing(self.ring[0])
        dropped, self.said = self.dropped(), says
        if self.phase == PICK:
            want = [choose(self.run, k) & (choose(self.look, k) ^ 1) & self.ready(k, tx_space, rx_avail) for k in ((self.ch + n) & 3 for n in range(1, 5))]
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
            if returned & (self.asked[1] ^ 1) == 1:
                self.hold, self.phase = data, WRITE
        elif req == 1:
            self.phase = PICK
            put = lambda f, value: [pick(self.ch == k, value, x) for k, x in enumerate(f)]
            last = pick(choose(self.left, self.ch) == 1, 1, 0) & (choose(self.endless, self.ch) ^ 1)
            self.left = put(self.left, (choose(self.left, self.ch) - (choose(self.endless, self.ch) ^ 1)) & 511)
            self.run = put(self.run, choose(self.run, self.ch) & (last ^ 1))
            answering = choose(self.run, self.ch ^ 1) & choose(self.look, self.ch ^ 1)     # the end of an answer is no news
            self.done = put(self.done, pick(last == 1, answering ^ 1, choose(self.done, self.ch)))
            self.addr = put(self.addr, after(choose(self.addr, self.ch), choose(self.ring, self.ch)))
        elif ((choose(self.dir, self.ch) ^ 1) & (self.ready(self.ch, tx_space, rx_avail) ^ 1)) == 1:
            self.phase = PICK                           # somebody else filled the queue: this word is read again later
        if dropped == 1:
            self.phase = PICK
        self.asked, self.asked_to = (ask, self.asked[0]), (choose(self.to, q), self.asked_to[0])
        moved_on = [pick(self.step_on == 1, pick(self.resting == k, after(x, r), x), x) for k, (x, r) in enumerate(zip(self.addr, self.ring))]
        self.addr, self.step_on, self.resting = moved_on, 0, q ^ 1
        for k, (keep, undo, end) in enumerate(news):
            self.addr[k], self.kept[k] = pick(undo == 1, self.kept[k], self.addr[k]), pick(keep == 1, end, self.kept[k])
            if k == 0:
                self.run[0], self.done[0] = pick(undo == 1, 1, self.run[0]), pick(undo == 1, 0, self.done[0])
                self.left[0] = pick(undo == 1, pick(self.endless[0] == 1, self.left[0], (self.left[0] + again) & 511), self.left[0])
        if ask == 1:                                    # the old answer ends, the channel next door sends the rest of the new one
            rest, endless, left, ring, to = q ^ 1, choose(self.endless, q), choose(self.left, q), choose(self.ring, q), choose(self.to, q)
            if self.ch == rest:
                self.phase = PICK
            self.page = [pick(rest == k, 0, x) for k, x in enumerate(self.page)]
            more = pick(endless == 1, 1, pick(left == 1, 0, 1))
            for f, value in (("eng", to), ("dir", 0), ("endless", endless), ("ring", ring), ("addr", place), ("left", (left - 1) & 511)):
                setattr(self, f, [pick(rest == k, pick(more == 1, value, x), x) for k, x in enumerate(getattr(self, f))])
            self.run = [pick(rest == k, more, x) for k, x in enumerate(self.run)]
            self.step_on = more
        if write == 1:
            on = v >> 7 & 1
            for k in range(CHANNELS):
                hit = lambda reg: a == (k << 2 | reg)
                new = lambda f, reg, value: setattr(self, f, [pick(hit(reg), value, x) if j == k else x for j, x in enumerate(getattr(self, f))])
                new("run", 0, on)
                new("done", 0, 0)
                for f, value in (("eng", v & 3), ("dir", v >> 2 & 1), ("endless", v >> 3 & 1), ("ring", v >> 4 & 7), ("look", v >> 10 & 1), ("to", v >> 11 & 3)):
                    new(f, 0, pick(on == 1, value, getattr(self, f)[k]))      # a stop leaves them alone
                new("addr", 1, v & 511)
                new("page", 1, v >> 9 & 1)
                if k < 2:
                    self.keeps[k] = pick(hit(0), pick(on == 1, v >> 13 & 1, self.keeps[k]), self.keeps[k])
                    self.kept[k] = pick(hit(1), v & 511, self.kept[k])
                new("left", 2, v & 511)
