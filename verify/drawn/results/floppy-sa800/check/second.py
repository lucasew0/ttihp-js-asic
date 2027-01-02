"""A second reference for the SA800 drive, written from TASK.md, BENCH.md and entry.json alone."""

HALF = 2_000                     # ns, half a bit cell
PERIOD = 166_700_000             # ns, one turn: 83350 half cells
HALVES = PERIOD // HALF
PULSE = 200
INDEX_LOW = 1_700_000
FIRST_INDEX = 50_000_000


def crc16(data):
    c = 0xFFFF
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return [c >> 8, c & 0xFF]


def track_halves(track, sectors):
    """One entry for each half cell (clock, data, clock, ...): 1 if there is a pulse. After the end: all FF."""
    out = bytearray()

    def put(data, clock=0xFF):
        for i in range(7, -1, -1):
            out.append(clock >> i & 1)
            out.append(data >> i & 1)

    def many(values):
        for v in values:
            put(v)

    many([0xFF] * 40)
    many([0x00] * 6)
    put(0xFC, 0xD7)
    many([0xFF] * 26)
    for s in (1, 2, 3):
        data, deleted = sectors.get((track, s), ([0xE5] * 128, 0))
        many([0x00] * 6)
        ident = [0xFE, track, 0, s, 0]
        put(0xFE, 0xC7)
        many(ident[1:] + crc16(ident))
        many([0xFF] * 11)
        many([0x00] * 6)
        mark = 0xF8 if deleted else 0xFB
        put(mark, 0xC7)
        many(list(data) + crc16([mark] + list(data)))
        many([0xFF] * 27)
    return out


class Reference:
    def __init__(self, c):
        self.c = c
        self.sectors = {}
        self.track = None        # None: no disk yet
        self.turn = None         # time of the latest fall of the index (also while deselected)
        self.index = False
        self.reading = False
        self.bits = bytearray()
        for name in ("/INDEX", "/TRACK00", "/READY", "/READDATA"):
            c.release(name)

    def selected(self):
        return self.c.level("/SELECT") == 0

    def pull(self, name, on):
        if on:
            self.c.drive(name, 0)
        else:
            self.c.release(name)

    def show(self):
        on = self.selected() and self.track is not None
        self.pull("/READY", on)
        self.pull("/TRACK00", on and self.track == 0)
        self.pull("/INDEX", on and self.index)
        if not on:
            self.c.release("/READDATA")

    async def main(self):
        self.c.start(self.steps())
        while True:
            self.show()
            await self.c.edge("/SELECT", "any")

    async def steps(self):
        c = self.c
        while True:
            await c.edge("/STEP", "fall")
            if not self.selected() or self.track is None:
                continue
            if c.level("/DIR") == 0:
                self.track = min(76, self.track + 1)
            else:
                self.track = max(0, self.track - 1)
            self.bits = track_halves(self.track, self.sectors)
            self.show()

    async def turning(self, first):
        c = self.c
        fall = first
        while True:
            await c.until(fall)
            self.turn = fall
            self.index = True
            self.show()
            if not self.reading:
                self.reading = True
                c.start(self.read())
            await c.until(fall + INDEX_LOW)
            self.index = False
            self.show()
            fall += PERIOD

    async def read(self):
        c = self.c
        start, h = self.turn, 0
        while True:
            if not self.selected():
                await c.edge("/SELECT", "fall")
                place = int((c.now - start) // HALF) + 1
                start += place // HALVES * PERIOD
                h = place % HALVES
            if h >= len(self.bits) or self.bits[h]:
                at = start + h * HALF
                await c.until(at)
                if self.selected():
                    c.drive("/READDATA", 0)
                    await c.until(at + PULSE)
                    c.release("/READDATA")
            h += 1
            if h == HALVES:
                h = 0
                start += PERIOD

    async def do(self, command, *args):
        if command == "write_sector":
            track, sector, data, deleted = args
            self.sectors[track, sector] = (list(data), deleted)
            if track == self.track:
                self.bits = track_halves(track, self.sectors)
        elif command == "insert":
            self.track = args[0]
            self.bits = track_halves(self.track, self.sectors)
            self.c.start(self.turning(self.c.now + FIRST_INDEX))
            self.show()
        else:
            raise ValueError(command)
