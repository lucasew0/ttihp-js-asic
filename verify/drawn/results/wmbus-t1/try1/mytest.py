"""Judge for the T1 meter, written from TASK.md alone (own CRC, own code table, chips measured from the edges)."""
SIGNALS = {"CHIP": "out"}
US, MS = 1e3, 1e6
WORDS = "010110 001101 001110 001011 011100 011001 011010 010011 101100 100101 100110 100011 110100 110001 110010 101001".split()
BACK = {w: i for i, w in enumerate(WORDS)}


def crc(block):
    """as a division of polynomials, not as a shift register"""
    n = int.from_bytes(block, "big") << 16
    for i in range(n.bit_length() - 1, 15, -1):
        if n >> i & 1:
            n ^= 0x13D65 << (i - 16)
    return (n ^ 0xFFFF).to_bytes(2, "big")


assert crc(b"123456789") == b"\xC2\xB7"


def contents(maker, number, version, kind, data):
    m = (ord(maker[0]) - 64) * 1024 + (ord(maker[1]) - 64) * 32 + ord(maker[2]) - 64
    d = f"{number:08d}"
    first = bytes([9 + len(data), 0x44, m % 256, m // 256] + [int(d[i:i + 2], 16) for i in (6, 4, 2, 0)] + [version, kind])
    out = first + crc(first)
    for i in range(0, len(data), 16):
        out += data[i:i + 16] + crc(data[i:i + 16])
    return out


EXAMPLE = ("CEN", 12345678, 1, 7, bytes.fromhex("780B13436587"))
assert contents(*EXAMPLE).hex() == "0f44ae0c785634120107444778" "0b134365871e6d"


def split(w, since=0.0):      # edges() has the level at 0 ns as its first entry, which is no edge
    """telegrams as lists of edges; a silence of more than 100 us at 1 ends one"""
    out = []
    for t, v in w.edges("CHIP", since or 1e-3):
        if not out or t - out[-1][-1][0] > 100 * US:
            out.append([])
        out[-1].append((t, v))
    return out


def chips(w, e):
    """the chips from the first edge to the last, and the last 1; checks the timing"""
    w.check(e[0][1] == 0, "first edge is not a falling one")
    w.check(e[-1][1] == 1, "last edge is not a rising one")
    w.check(all(a[1] != b[1] for a, b in zip(e, e[1:])), "edges don't alternate")
    t = [x[0] for x in e]
    if len(t) < 40:
        w.fail(f"only {len(t)} edges")
    T = (t[30] - t[0]) / 30
    for _ in range(3):
        at = [0]
        for a, b in zip(t, t[1:]):
            at.append(at[-1] + max(1, round((b - a) / T)))
        T = (t[-1] - t[0]) / at[-1]
    w.check(1e5 / 11 <= T <= 1e5 / 9, f"T is {T:.1f} ns")
    for i in range(len(t)):
        for j in range(i + 1, len(t)):
            k = at[j] - at[i]
            if abs(t[j] - t[i] - k * T) > 0.01 * k * T + 500:
                w.fail(f"edges {i} and {j}: {t[j] - t[i]:.0f} ns for {k} chips of {T:.0f}")
    return "".join(str(a[1]) * (q - p) for a, p, q in zip(e, at, at[1:])) + "1"


def compare(w, e, args):
    s = chips(w, e)
    n = 0
    while s.startswith("01", 2 * n):
        n += 1
    w.check(19 <= n <= 40, f"{n} pairs in the preamble")
    s = s[2 * n:]
    if not s.startswith("0000111101"):
        w.fail(f"sync is {s[:10]}")
    s = s[10:]
    want = contents(*args)
    got = []
    for i in range(0, 12 * len(want), 12):
        hi, lo = BACK.get(s[i:i + 6]), BACK.get(s[i + 6:i + 12])
        if hi is None or lo is None:
            w.fail(f"byte {i // 12} is no code: {s[i:i + 12]}")
        got.append(hi << 4 | lo)
    w.check(bytes(got) == want, f"got {bytes(got).hex()}, want {want.hex()}")
    w.check(s[12 * len(want):] in ("01", "0101", "010101", "01010101"), f"closing chips {s[12 * len(want):]}")


def args(r, n=None, extreme=False):
    if extreme:
        return (r.choice(["AAA", "ZZZ", "AZA", "ZAZ"]), r.choice([0, 99999999, 1, 90000000, 9]), r.choice([0, 255]), r.choice([0, 255]),
                bytes([r.choice([0, 255, 0x77, 0x99])]) * (n or r.choice([1, 48])))
    return ("".join(chr(65 + r.randrange(26)) for _ in range(3)), r.randrange(10 ** r.randint(1, 8)), r.randrange(256), r.randrange(256),
            r.randbytes(n or r.randint(1, 48)))


async def over(w, count, limit=5 * MS):
    """until telegram `count` (from 1) has ended: 110 us without an edge"""
    end = w.now + limit
    while True:
        s = split(w)
        if len(s) > count:
            return
        if len(s) == count:
            last = s[-1][-1][0]
            if w.level("CHIP") == 1 and w.now - last >= 110 * US:
                return
            if await w.edge("CHIP", "any", 111 * US) is None and w.level("CHIP") == 0:
                w.fail("stuck at 0")
        elif await w.fall("CHIP", max(1, end - w.now)) is None:
            w.fail(f"telegram {count} doesn't begin")


def final(w, given, sent):
    """given: times of the commands"""
    s = split(w)
    w.check(len(s) == len(sent), f"{len(s)} telegrams for {len(sent)} commands")
    for i, (e, a) in enumerate(zip(s, sent)):
        compare(w, e, a)
        start = given[i]
        if i:
            before = s[i - 1][-1][0]
            w.check(e[0][0] - before >= 300 * US, f"pause {(e[0][0] - before) / US:.0f} us")
            start = max(start, before)
        w.check(0 < e[0][0] - start <= 5 * MS, f"begins {(e[0][0] - start) / US:.0f} us after its command or the last end")
        w.note(f"start {(e[0][0] - start) / US:.0f} us")
    w.check(w.level("CHIP") == 1, "not at rest")


async def series(w, todo, gap):
    """each command when the telegram before it is over, and gap(r) ns later"""
    given, tasks = [], []
    await w.delay(w.rng.uniform(0, 300) * US)
    w.check(not w.edges("CHIP", 1e-3) and w.level("CHIP") == 1, "moves before the first command")
    for i, a in enumerate(todo):
        given.append(w.now)
        tasks.append(w.host("send", *a))
        await over(w, i + 1)
        await w.delay(gap(w.rng))
    for t in tasks:
        w.check(await t is None, "result is not None")
    await w.delay(6 * MS)
    final(w, given, todo)


async def example(w):
    await series(w, [EXAMPLE], lambda r: 0)


async def single(w):
    await series(w, [args(w.rng)], lambda r: 0)


async def extremes(w):
    await series(w, [args(w.rng, extreme=True) for _ in range(2)], lambda r: 0)


async def lengths(w):
    await series(w, [args(w.rng, n) for n in w.rng.sample([1, 2, 15, 16, 17, 31, 32, 33, 47, 48], 3)], lambda r: 0)


async def pauses(w):
    await series(w, [args(w.rng, w.rng.randint(1, 20)) for _ in range(4)], lambda r: r.choice([0, 10, 200, 330, 500, 3000, 20000]) * US * r.random())


async def waiting(w, todo, when):
    """always one on the wire and one that waits; command i + 2 as soon as telegram i is over"""
    given, tasks = [], []

    def give(a):
        given.append(w.now)
        tasks.append(w.host("send", *a))
    give(todo[0])
    await w.delay(when(w.rng))
    give(todo[1])
    for i, a in enumerate(todo[2:]):
        # the last edge of telegram i, without waiting longer than needed to see that it is the last one
        await over(w, i + 1)
        give(a)
    for i in range(len(todo) - 2, len(todo)):
        await over(w, i + 1)
    for t in tasks:
        w.check(await t is None, "result is not None")
    await w.delay(6 * MS)
    final(w, given, todo)


async def at_once(w):
    await waiting(w, [args(w.rng, w.rng.choice([1, 1, 5, 48])) for _ in range(5)], lambda r: 0)


async def meanwhile(w):
    await waiting(w, [args(w.rng) for _ in range(3)], lambda r: r.uniform(0, 9000) * US)


async def at_the_end(w):
    """the second command around the last chips of the first telegram and in the pause after it"""
    a, b = args(w.rng, 1), args(w.rng)
    length = (60 + 12 * 15 + 4) * 10 * US
    await waiting(w, [a, b], lambda r: length + r.uniform(-300, 900) * US)


async def many(w):
    await waiting(w, [args(w.rng, w.rng.randint(1, 48)) for _ in range(12)], lambda r: 1000 * US)


async def quiet(w):
    await w.delay(50 * MS)
    w.check(not w.edges("CHIP", 1e-3) and w.level("CHIP") == 1, "moves without a command")


SCENARIOS = {"example": (example, 40_000), "single": (single, 40_000), "extremes": (extremes, 60_000), "lengths": (lengths, 80_000),
             "pauses": (pauses, 200_000), "at once": (at_once, 100_000), "meanwhile": (meanwhile, 80_000), "at the end": (at_the_end, 60_000),
             "many": (many, 250_000), "quiet": (quiet, 60_000)}
