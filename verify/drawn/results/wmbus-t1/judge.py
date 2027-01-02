"""Judge for "Wireless M-Bus mode T1, sender": a receiver on the wire CHIP that takes telegrams apart and measures them against TASK.md.
There is no wire towards the chip, so what varies from run to run is the contents and the moments of the commands."""

SIGNALS = {"CHIP": "out"}

US, MS = 1e3, 1e6
CHIP_MIN, CHIP_MAX = 1e6 / 110, 1e6 / 90          # ns: 110 and 90 kchip/s
DRIFT, JITTER = 0.01, 500.0                       # TASK.md: k chips last k*T, give or take 1 % and 0.5 us
SLACK = 50.0                                      # ns, in the chip's favour, on every time
PAIRS_MIN, PAIRS_MAX = 19, 40
START = 5 * MS                                    # a telegram begins at most so long after its command, or after the end of the one before
DONE = 5 * MS                                     # and the command is done at most so long after the telegram
REST = 300 * US                                   # rest between two telegrams
SILENCE = 150 * US                                # so long without an edge: the telegram is over (the longest run inside one is 4 chips)
LONGEST = 11 * MS                                 # 80 + 10 + 66 * 12 + 8 chips of 11.11 us are 9.9 ms

SYNC = "0000111101"
WORDS = ["010110", "001101", "001110", "001011", "011100", "011001", "011010", "010011",
         "101100", "100101", "100110", "100011", "110100", "110001", "110010", "101001"]
NIBBLE = {word: n for n, word in enumerate(WORDS)}


def crc(data):
    c = 0
    for byte in data:
        c ^= byte << 8
        for _ in range(8):
            c = (c << 1 ^ 0x3D65 if c & 0x8000 else c << 1) & 0xFFFF
    return c ^ 0xFFFF


def frame(maker, number, version, kind, data):
    """[(name, byte)] of a whole telegram, with its check words"""
    m = 0
    for letter in maker:
        m = m << 5 | ord(letter) - 64
    digits = f"{number:08d}"
    first = [("the length L", 9 + len(data)), ("the C field", 0x44), ("the maker, low byte,", m & 0xFF), ("the maker, high byte,", m >> 8)]
    first += [(f"byte {i + 1} of the serial number", int(digits[6 - 2 * i:8 - 2 * i], 16)) for i in range(4)]
    first += [("the version", version), ("the type", kind)]
    blocks = [first] + [[(f"data byte {i + j}", b) for j, b in enumerate(data[i:i + 16])] for i in range(0, len(data), 16)]
    out = []
    for n, block in enumerate(blocks, 1):
        c = crc([b for _, b in block])
        out += block + [(f"the CRC of block {n}, high byte,", c >> 8), (f"the CRC of block {n}, low byte,", c & 0xFF)]
    return out


def show(args):
    maker, number, version, kind, data = args
    return f"send({maker!r}, {number}, {version}, {kind}, bytes.fromhex({bytes(data).hex()!r}))"


# ------------------------------------------------------------------------------------------------------------- the receiver

async def receive(w, which, given, before):
    """Waits for a telegram and returns its edges. given: [when its command was given, or None]; before: end of the last telegram"""
    while True:
        # the command may be given while we wait, so look again every now and then
        t = await w.fall("CHIP", 100 * US)
        if t is not None:
            break
        if given[0] is not None and w.now > max(given[0], before) + START + SLACK:
            w.fail(f"{which}: nothing on CHIP, though the telegram should have begun within {START / MS:.0f} ms of its command" +
                   (" and of the end of the telegram before" if before else ""))
    if given[0] is None or t < given[0]:
        w.fail(f"{which}: CHIP moves before the command for it was given")
    w.check(t <= max(given[0], before) + START + SLACK, f"{which}: begins {(t - max(given[0], before)) / MS:.2f} ms after it could, allowed are {START / MS:.0f} ms")
    if before:
        w.check(t - before >= REST - SLACK, f"{which}: CHIP was at rest for only {(t - before) / US:.1f} us after the telegram before, should be at least {REST / US:.0f} us")
    while await w.edge("CHIP", "any", SILENCE) is not None:
        if w.now - t > LONGEST:
            w.fail(f"{which}: CHIP still moves {LONGEST / MS:.0f} ms after the start; the longest telegram is shorter")
    return [e for e in w.edges("CHIP", t - 1) if e[0] >= t - 0.5]


def examine(w, which, edges, args):
    """Chips, their timing, and the contents. Returns the time of the last edge"""
    times = [t for t, _ in edges]
    if edges[-1][1] != 1:
        w.fail(f"{which}: after its last edge CHIP stays 0, at rest it should be 1")
    gaps = [b - a for a, b in zip(times, times[1:])]
    if len(gaps) < 2 * PAIRS_MIN:
        w.fail(f"{which}: only {len(edges)} edges, that is less than a preamble")
    guess = sorted(gaps[:36])[18]
    if not 0.8 * CHIP_MIN < guess < 1.2 * CHIP_MAX:
        w.fail(f"{which}: the chips of the preamble last {guess / US:.3f} us, should be {CHIP_MIN / US:.2f} to {CHIP_MAX / US:.2f} us")
    chips, at, place = "", 0, [0]                 # place: the number of chips before each edge
    for (t, level), gap in zip(edges, gaps):
        n = round(gap / guess)
        if n == 0:
            w.fail(f"{which}: a pulse of only {gap:.0f} ns at chip {at}")
        chips += str(level) * n
        at += n
        place.append(at)
    chips += "1"                                  # the last closing chip has the level of rest

    # timing
    chip = (times[-1] - times[0]) / at
    w.check(CHIP_MIN - 5 <= chip <= CHIP_MAX + 5,
            f"{which}: a chip lasts {chip / US:.3f} us on average ({1e6 / chip:.1f} kchip/s), should be {CHIP_MIN / US:.2f} to {CHIP_MAX / US:.2f} us")
    for sign, word in ((1, "long"), (-1, "short")):
        best, since, worst = None, 0, (0, 0, 0)
        for t, k in zip(times, place):            # the worst pair of edges, in one pass
            x = sign * t - (sign + DRIFT) * chip * k
            if best is not None and x - best > worst[0]:
                worst = x - best, since, (t, k)
            if best is None or x < best:
                best, since = x, (t, k)
        if worst[0] > JITTER + SLACK:
            (t1, k1), (t2, k2) = worst[1:]
            w.check(False, f"{which}: too {word}: {k2 - k1} chips from chip {k1} on last {(t2 - t1) / US:.3f} us, should be {(k2 - k1) * chip / US:.3f} us"
                           f" +-1 % +-{JITTER / US:.1f} us")

    # preamble and sync
    pairs = 0
    while chips[2 * pairs:2 * pairs + 2] == "01":
        pairs += 1
    if chips[2 * pairs:2 * pairs + 10] != SYNC:
        w.fail(f"{which}: after {pairs} pairs 01 come the chips {chips[2 * pairs:2 * pairs + 10]}, should be the sync {SYNC}")
    w.check(PAIRS_MIN <= pairs <= PAIRS_MAX, f"{which}: the preamble has {pairs} pairs 01, should be {PAIRS_MIN} to {PAIRS_MAX}")

    # contents
    pos, want = 2 * pairs + 10, frame(*args)
    padded = chips + "1" * 12
    for n, (name, byte) in enumerate(want):
        got = 0
        for half in ("high", "low"):
            word = padded[pos:pos + 6]
            if pos >= len(chips) or len(word) < 6:
                w.fail(f"{which}: ends after {n} bytes, should have {len(want)}: {show(args)}")
            if word not in NIBBLE:
                w.fail(f"{which}: {name} ({half} half) is sent as {word}, which is no word of the code; should be {WORDS[byte >> 4 if half == 'high' else byte & 15]}: {show(args)}")
            got = got << 4 | NIBBLE[word]
            pos += 6
        if got != byte:
            w.fail(f"{which}: {name} is {got:02X}h, should be {byte:02X}h: {show(args)}")
    closing = chips[pos:]
    w.check(closing in ("01", "0101", "010101", "01010101"),
            f"{which}: after the last CRC come the chips {closing[:24] or 'of rest at once'}{'...' if len(closing) > 24 else ''}, should be 01, one to four times, and then rest")
    return times[-1]


async def exchange(w, telegrams):
    """telegrams: [(pause in ns, True if it counts from the end of the telegram before or False if from its command, arguments)]"""
    w.check(w.level("CHIP") == 1, "CHIP is 0 at rest, should be 1")
    given, done, ends = [[None] for _ in telegrams], [None] * len(telegrams), []

    async def command(i, pause, args):
        await w.delay(pause)
        given[i][0] = w.now
        await w.host("send", *args)
        done[i] = w.now

    end = 0
    for i, (pause, after_end, args) in enumerate(telegrams):
        if i == 0 or after_end:
            w.start(command(i, pause, args))
        if i + 1 < len(telegrams) and not telegrams[i + 1][1]:
            w.start(command(i + 1, pause + telegrams[i + 1][0], telegrams[i + 1][2]))
        which = "the telegram" if len(telegrams) == 1 else f"telegram {i + 1}"
        end = examine(w, which, await receive(w, which, given[i], end), args)
        ends.append(end)
    quiet = end + w.rng.uniform(5.2, 7) * MS          # a telegram may begin 5 ms late, so one too many may too
    t = await w.edge("CHIP", "any", quiet - w.now)
    if t is not None:
        w.fail(f"CHIP moves again {(t - end) / US:.1f} us after the last telegram, without a command")
    for i, end in enumerate(ends):                    # quiet is longer than DONE: by now every command has to be done
        w.check(done[i] is not None and done[i] <= end + DONE + SLACK, f"send number {i + 1} is not done {DONE / MS:.0f} ms after the end of its telegram")


# ------------------------------------------------------------------------------------------------------------ the scenarios

def some_bytes(w, n):
    return bytes(w.rng.randrange(256) for _ in range(n))


def meter(w):
    return ("".join(w.rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(3)), w.rng.randrange(100_000_000), w.rng.randrange(256), w.rng.randrange(256))


async def one(w):
    await exchange(w, [(w.rng.uniform(0, 2) * MS, True, (*meter(w), some_bytes(w, w.rng.randint(1, 48))))])


async def block_ends(w):
    """A last block that is exactly full, and one that is nearly full or hardly begun, in either order"""
    sizes = [w.rng.choice([16, 32, 48]), w.rng.choice([1, 15, 17, 31, 33, 47])]
    w.rng.shuffle(sizes)
    await exchange(w, [(w.rng.uniform(0, 1) * MS, True, (*meter(w), some_bytes(w, n))) for n in sizes])


async def close_together(w):
    """The second command comes at once, while the first telegram is on the wire, or a little after it"""
    pause = w.rng.choice([0, w.rng.uniform(0, 6), w.rng.uniform(4, 11)]) * MS
    await exchange(w, [(w.rng.uniform(0, 1) * MS, True, (*meter(w), some_bytes(w, w.rng.randint(1, 48)))),
                       (pause, False, (*meter(w), some_bytes(w, w.rng.randint(1, 48))))])


async def new_reading(w):
    """The same meter again with one byte changed, then with fewer bytes"""
    who, data = meter(w), some_bytes(w, w.rng.randint(8, 40))
    i = w.rng.randrange(len(data))
    second = data[:i] + bytes([data[i] ^ w.rng.randrange(1, 256)]) + data[i + 1:]
    await exchange(w, [(w.rng.uniform(0, 1) * MS, True, (*who, data)), (w.rng.uniform(0, 5) * MS, True, (*who, second)),
                       (w.rng.uniform(0, 5) * MS, True, (*who, second[:w.rng.randint(1, len(data) - 1)]))])


async def extremes(w):
    """Leading zeros, first and last letters, equal bytes, and check words with a byte 00"""
    pick = w.rng.choice
    who = ("".join(pick("AZ") for _ in range(3)), pick([0, 99_999_999, w.rng.randrange(100), w.rng.randrange(1_000_000), w.rng.randrange(10_000) * 10_000]),
           pick([0, 1, 128, 255]), pick([0, 1, 128, 255]))
    n = w.rng.randint(1, 48)
    data = pick([bytes(n), b"\xff" * n, bytes(range(n)), None])
    if data is None:
        data = some_bytes(w, n + 2 if n % 16 in (0, 15) and n < 46 else min(n, 46))
        last = (len(data) - 1) // 16 * 16
        for _ in range(600):
            c = crc(data[last:])
            if c >> 8 == 0 or c & 0xFF == 0:
                break
            data = data[:last] + some_bytes(w, len(data) - last)
    await exchange(w, [(w.rng.uniform(0, 1) * MS, True, (*who, data))])


SCENARIOS = {
    "one telegram": (one, 30_000),
    "block ends": (block_ends, 60_000),
    "close together": (close_together, 60_000),
    "new reading": (new_reading, 90_000),
    "extremes": (extremes, 30_000),
}
