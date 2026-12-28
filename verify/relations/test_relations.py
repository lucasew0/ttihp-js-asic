"""What must hold between two runs of the chip, whatever the right answer is.

Nobody has to know what a random program does to see that it must do the same in another engine, on other pins, a little
later, or beside a busy neighbour. Each test runs the Verilog twice (or compares a sender with a receiver) and needs neither
the golden model nor a written expectation, so a misunderstanding shared by chip and model can still show.

Metamorphic testing: Chen et al. 1998; for processors Riese, Herdt, Grosse, Drechsler, VLSI-SoC 2021."""

from dataclasses import replace

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from braavos import regs as R
from braavos.byteasm import assemble as basm
from design import examples
from test_lockstep import bit_instruction, engine_settings
from world import CTL, IN, JMP, LD, NOP, OUT, WAIT, Board, Engine, World, move_program, run, turn_lanes

word = st.integers(0, 0xFFFF)
order = lambda n: st.permutations(range(n))


@st.composite
def engine(draw, allow=lambda w: True):
    program = draw(st.lists(bit_instruction().filter(allow), min_size=12, max_size=12))
    regs = {R.E_CODE: 0, R.E_SSCFG: 0, R.E_LANECFG: draw(st.sampled_from([0x8888, 0x1111, 0x8181, 0xAAAA, 0xCCCC])), R.E_SHIFT: 0xC88}
    regs.update(draw(engine_settings()))
    return Engine(program + [0], regs, draw(st.lists(st.integers(0, 20), min_size=4, max_size=4)), draw(st.lists(word, max_size=4)))


@st.composite
def world(draw, engines=2, still=False, **kw):
    places = draw(order(4))[:draw(st.integers(1, engines))]
    pins = {p: (draw(st.sampled_from(places)), draw(st.integers(0, 3)))
            for p in draw(st.lists(st.integers(0, 13), min_size=3, max_size=10, unique=True))}
    outside = draw(st.lists(st.tuples(st.integers(1, 60), st.integers(0, 255), st.integers(0, 31)), min_size=1, max_size=8))
    if still:
        outside = [(200, *outside[0][1:])]
    return World({p: draw(engine(**kw)) for p in places}, pins, outside + [(60, *outside[-1][1:])])


def same(a, b, places=None):
    assert a.wires == b.wires
    for old, new in (places or {p: p for p in a.state}).items():
        assert a.state[old] == b.state[new], f"engine {old} against {new}"


# ---- where it stands and when it starts ----------------------------------------------------------------
@given(world(engines=3), order(4))
@settings(max_examples=examples(60))
def test_any_engine(w, to):
    """Programs that change places draw the same signals."""
    moved = replace(w, engines={to[p]: e for p, e in w.engines.items()}, pins={k: (to[p], l) for k, (p, l) in w.pins.items()})
    same(run(w), run(moved), {p: to[p] for p in w.engines})


@given(world(), order(8), order(6), order(5))
@settings(max_examples=examples(60))
def test_any_pin(w, uio, uo, ui):
    """Other wires, same signals on them."""
    pin = [*uio, *(8 + x for x in uo)]
    source = pin + [14, 15] + [16 + x for x in ui]
    turned = replace(w, pins={pin[k]: v for k, v in w.pins.items()},
                     engines={p: replace(e, sources=[source[s] for s in e.sources]) for p, e in w.engines.items()},
                     outside=[(n, shuffle(a, uio), shuffle(b, ui)) for n, a, b in w.outside])
    a, b = run(w), run(turned)
    assert [(shuffle(x, uio), shuffle(y, uio), shuffle(z, uo)) for x, y, z in a.wires] == b.wires
    assert a.state == b.state


def shuffle(v, to):
    return sum((v >> i & 1) << t for i, t in enumerate(to))


@given(world(engines=1), order(4), st.booleans(), st.booleans(), st.booleans())
@settings(max_examples=examples(60))
def test_any_lane(w, to, swap, first, second):
    """The four lanes of an engine are alike. With DIFF they are two pairs."""
    (p, e), = w.engines.items()
    if e.regs[R.E_SSCFG] & 4:
        to = [(l // 2 ^ swap) * 2 + (l % 2 ^ (first, second)[l // 2]) for l in range(4)]
    turned = replace(w, engines={p: turn_lanes(e, to)}, pins={k: (p, to[l]) for k, (_, l) in w.pins.items()})
    a, b = run(w), run(turned)
    a.state[p]["lanes"] = shuffle(a.state[p]["lanes"], to)
    same(a, b)


@given(world(), st.integers(1, 19))
@settings(max_examples=examples(50))
def test_any_address(w, at):
    """A program works anywhere in its store."""
    a, b = run(w), run(replace(w, at=at, engines={p: move_program(e, at) for p, e in w.engines.items()}))
    for s in b.state.values():
        s["pc"] -= at
    same(a, b)


@given(world(), st.integers(1, 300))
@settings(max_examples=examples(50))
def test_any_time(w, wait):
    """Nothing depends on what the clock counters read at the start."""
    same(run(w), run(replace(w, wait=wait)))


@given(world(engines=1), world(engines=1), st.integers(1, 3))
@settings(max_examples=examples(60))
def test_alone_or_not(w, other, step):
    """A neighbour with its own pins changes nothing."""
    (p, e), (_, n) = *w.engines.items(), *other.engines.items()
    n = replace(n, words=(n.words + [0] * 4)[:4])
    q = (p + step) % 4
    mine = {k: v for k, v in w.pins.items() if k < 7}
    e = replace(e, sources=[s if s != 7 and not 8 <= s < 14 else 0 for s in e.sources])
    alone = run(replace(w, engines={p: e}, pins=mine))
    both = run(replace(w, engines={p: e, q: n}, pins={**mine, **{k: (q, k & 3) for k in range(7, 14)}}))
    assert [(o & 127, d & 127) for o, d, _ in alone.wires] == [(o & 127, d & 127) for o, d, _ in both.wires]
    assert alone.state[p] == both.state[p]


# ---- speed ---------------------------------------------------------------------------------------------
START = 166                                                     # clocks from the first bit of the start command to the first tick
timed = lambda w: w >> 13 != WAIT                               # WAIT looks every clock, not every tick


def edges(wires):
    return [(t, b) for t, (a, b) in enumerate(zip(wires, wires[1:]), 1) if a != b]


@given(world(engines=1, still=True, allow=timed), st.integers(2, 5))
@settings(max_examples=examples(60))
def test_any_speed(w, slower):
    """With every tick k times as long the signal is k times as long, to the clock (whole ticks) or to one tick's rounding."""
    (p, e), = w.engines.items()
    whole, part = max(e.regs[R.E_DIV_INT], 1), e.regs.get(R.E_DIV_FRAC, 0)
    regs = {**e.regs, R.E_CODE: e.regs[R.E_CODE] & ~0x800, R.E_DIV_INT: whole, R.E_DIV_FRAC: part}
    e = replace(e, regs=regs, sources=[s % 5 + 16 for s in e.sources])
    k = slower
    total = k * (whole * 256 + part)
    f = replace(e, regs={**regs, R.E_DIV_INT: total >> 8, R.E_DIV_FRAC: total & 255})
    n, uio, ui = w.outside[0]
    a = edges(run(replace(w, engines={p: e}, outside=[(300, uio, ui)])).wires)
    b = edges(run(replace(w, engines={p: f}, outside=[(300 * k + 300, uio, ui)])).wires)
    a = [(t - START, v) for t, v in a if t < 290 + START]
    b = [(t - START, v) for t, v in b]
    assert [v for _, v in a] == [v for _, v in b[:len(a)]]
    for (t, _), (u, _) in zip(a, b):
        assert k * t <= u <= k * t + (k - 1 if part else 0), (t, u)      # tick n comes n * T after the first, rounded down


# ---- mirrors ------------------------------------------------------------------------------------------
plain_in = lambda w: not (w >> 13 == LD and w >> 10 & 3 == 1)   # LD RX takes the last bits, whichever those are


@given(world(engines=1, allow=plain_in), st.integers(1, 16), st.integers(1, 16))
@settings(max_examples=examples(60))
def test_other_end_first(w, out, into):
    """Least significant bit first, with every word written backwards, is most significant bit first."""
    (p, e), = w.engines.items()
    back = lambda v, n: int(f"{v & (1 << n) - 1:0{n}b}"[::-1], 2)
    regs = {r: v for r, v in e.regs.items() if r < R.E_REFLEX}
    regs[R.E_SHIFT] = 0xC00 | (into & 15) << 4 | out & 15
    program = [CTL << 13 | 7 << 4 if x >> 13 == CTL and x >> 4 & 15 in (1, 3) else x for x in e.program]     # whole words only
    a = run(replace(w, engines={p: replace(e, program=program, regs=regs)}))
    regs = {**regs, R.E_SHIFT: regs[R.E_SHIFT] | 0x300}
    b = run(replace(w, engines={p: replace(e, program=program, regs=regs, words=[back(x, out) for x in e.words])}))
    assert a.wires == b.wires
    a, b = a.state[p], b.state[p]
    a["words"] = [back(x, into) for x in a["words"]]
    assert a == b


@given(world(engines=1))
@settings(max_examples=examples(60))
def test_negative(w):
    """Every wire the other way round, with both inversions switched on, is the same thing upside down."""
    (p, e), = w.engines.items()
    flip = lambda s: s % 8 if s < 16 else s                     # not from outputs that are let go, which always show a 1
    e = replace(e, regs={**e.regs, R.E_LANECFG: e.regs[R.E_LANECFG] & 0x6666 | 0x8888}, sources=[flip(s) for s in e.sources])
    f = replace(e, regs={**e.regs, R.E_LANECFG: e.regs[R.E_LANECFG] ^ 0x6666})
    a = run(replace(w, engines={p: e}))
    b = run(replace(w, engines={p: f}, outside=[(n, x ^ 255, y ^ 31) for n, x, y in w.outside]))
    used = sum(1 << k - 8 for k in w.pins if k > 7)
    assert [(o ^ d, d, u ^ used) for o, d, u in a.wires] == b.wires
    assert a.state == b.state


# ---- there and back -----------------------------------------------------------------------------------
def loop(op, ticks, split):
    """One instruction that takes `ticks`, or the same time shared with a NOP after `split` of them"""
    return [op | ticks - 1 << 8] if not split else [op | split - 1 << 8, NOP << 13 | ticks - split - 1 << 8]


@given(st.integers(0, 2), st.integers(0, 15), st.booleans(), st.booleans(), st.booleans(), st.integers(2, 8), st.integers(1, 3), st.integers(0, 7),
       st.integers(0, 7), st.integers(1, 16), st.booleans(), st.lists(word, min_size=4, max_size=4), order(4))
@settings(max_examples=examples(100))
def test_sender_and_receiver(code, rule, stuff, thomas, pair, ticks, clocks, split, other, bits, lsb, words, places):
    """What one engine codes another decodes, with every code, stuffing, word length and speed, however each loop shares out its time."""
    assume(ticks * clocks > 4 and (rule or not stuff))          # stuffing after every single bit never gets to the data
    split, other = (0, 0) if code == 2 else (split % ticks, other % ticks)
    a, b = places[:2]
    regs = {R.E_DIV_INT: clocks, R.E_SHIFT: 0xC00 | (bits & 15) * 0x11 | lsb * 0x300, R.E_LANECFG: 0x88,
            R.E_CODE: code * 5 | rule << 4 | stuff * 0x300 | thomas << 10}
    send, take = loop(OUT << 13, ticks, split), loop(IN << 13 | 0x20, ticks, other)
    first = {1: 3, 2: 1, 3: 1}[clocks]                          # looks 4 clocks or more after the sender has driven
    w = World({a: Engine((send + [0] * 12)[:13], {**regs, R.E_WRAP: len(send) - 1, R.E_SSCFG: 4 * pair}, [16] * 4, words),
               b: Engine([NOP << 13 | first << 8, *(take + [0] * 11)[:12]], {**regs, R.E_WRAP: 0x100 | len(take)}, [0] * 4)},
              {0: (a, 0), 1: (a, 1)}, [(2 * bits * 9 * ticks * clocks + 40, 255, 0)])
    seen = run(w)
    assert seen.state[b]["words"] == [x & (1 << bits) - 1 for x in words]
    if pair:
        after = [o for o, _, _ in seen.wires[START + 2:]]
        assert all((o ^ o >> 1) & 1 for o in after)             # the pair is never at one level


@given(st.integers(24, 60), st.integers(-1, 1), st.integers(0, 80), st.integers(2, 5), st.lists(word, min_size=4, max_size=4), order(4))
@settings(max_examples=examples(40))
def test_a_clock_of_its_own(clocks, off, wait, run_of, words, places):
    """A receiver that follows the edges gets the same words from a sender with another clock, whenever that begins."""
    a, b = places[:2]
    words = [words[0] & 0x7FFF, *words[1:]]                     # begins with a 0, which wakes the receiver
    regs = {R.E_SHIFT: 0xC00, R.E_LANECFG: 8, R.E_CODE: run_of - 1 << 4 | 0xB00}
    w = World({a: Engine([LD << 13 | wait, JMP << 13 | 1 << 8 | 1, OUT << 13] + [0] * 10, {**regs, R.E_DIV_INT: clocks + off, R.E_WRAP: 0x202}, [16] * 4, words),
               b: Engine([WAIT << 13 | 1, IN << 13 | 0x20] + [0] * 11, {**regs, R.E_DIV_INT: clocks, R.E_SSCFG: 8, R.E_WRAP: 0x101}, [0] * 4)},
              {0: (a, 0)}, [((130 + wait) * (clocks + 1), 255, 0)])
    assert run(w).state[b]["words"] == words


# ---- checksums -----------------------------------------------------------------------------------------
back = lambda v, n: int(f"{v & (1 << n) - 1:0{n}b}"[::-1], 2)


def crc(board, unit, width, poly, init, data, flags=0):
    at = R.glob((R.CRC0, R.CRC1)[unit])
    board.write(at, width - 1 | flags, poly & 0xFFFF, poly >> 16, init & 0xFFFF, init >> 16, init & 0xFFFF, init >> 16)
    for x in data:
        board.write(at + 7, x)
        board.clock(8)
    lo, hi = board.read(at + 5, 2)
    return (hi << 16 | lo) & (1 << width) - 1


@given(st.integers(3, 32), st.integers(0, 2 ** 32 - 1), st.integers(0, 2 ** 32 - 1), st.binary(min_size=1, max_size=5), st.binary(min_size=5, max_size=5))
@settings(max_examples=examples(40))
def test_checksum_rules(width, poly, init, a, b):
    """A CRC is linear, the same in both units and from either end, and the CRC of a message with its CRC is 0."""
    m = (1 << width) - 1
    poly, init, b = poly & m | 1, init & m, b[:len(a)]
    d = Board(half=4)
    whole = crc(d, 0, width, poly, init, a)
    assert whole == crc(d, 1, width, poly, init, a)
    assert whole ^ crc(d, 0, width, poly, init, b) == crc(d, 0, width, poly, 0, bytes(x ^ y for x, y in zip(a, b)))
    assert whole == crc(d, 0, width, poly, crc(d, 0, width, poly, init, a[:1]), a[1:])
    turned = [back(x, 8) for x in a]
    assert whole == crc(d, 0, width, poly, init, turned, 0x400)
    assert back(whole, width) == crc(d, 1, width, back(poly, width), back(init, width), turned, 0x420)
    if width % 8 == 0:
        assert crc(d, 0, width, poly, init, a + whole.to_bytes(width // 8, "big")) == 0


@given(world(engines=1), st.integers(0, 1), st.integers(7, 31), word, word, st.booleans(), st.booleans(), st.lists(word, min_size=4, max_size=4))
@settings(max_examples=examples(40))
def test_checksum_in_passing(w, unit, width, poly, init, sending, lsb, words):
    """The CRC of the bits that pass through an engine is that of the bytes that went in or came out."""
    p, = w.engines
    regs = {R.E_SHIFT: 0xC88 | lsb * 0x300, R.E_WRAP: 0x101, R.E_LANECFG: 8, R.E_CODE: 0x111 | lsb << 7}
    program = [LD << 13 | 31, OUT << 13 | 8 | 1 << 8] if sending else \
        [LD << 13 | 31, IN << 13 | 0x10 | 1 << 8, JMP << 13 | 1 << 8 | 1, CTL << 13 | 6 << 4]
    if not sending:
        regs[R.E_WRAP] = 63
    e = Engine((program + [0] * 12)[:13], regs, [0] * 4, words if sending else [])
    tap = width | 1 << 6 | p << 7 | (not sending) << 9
    at = R.glob((R.CRC0, R.CRC1)[unit])
    w = replace(w, engines={p: e}, pins={}, outside=w.outside + [(150, 255, 0)], extra=[(at, [tap, poly | 1, 0, init, 0, init, 0])])
    d = Board()
    got = run(w, board=d).state[p]["words"]
    data = [x & 255 for x in words] if sending else got
    lo, hi = d.read(at + 5, 2)
    assert hi << 16 | lo == crc(d, unit ^ 1, width + 1, poly | 1, init, data, lsb << 10)


# ---- the byte-engine -----------------------------------------------------------------------------------
@st.composite
def work(draw):
    """[(operation word without registers, d, s, how many instructions a branch skips)]"""
    out = []
    for _ in range(draw(st.integers(4, 24))):
        op = draw(st.sampled_from([0, 0, 0, 0, 1, 1, 2, 3, 4, 5, 8, 12, 13, 14, 14]))
        n, d, s = draw(st.integers(0, 255)), draw(st.integers(0, 6)), draw(st.integers(0, 6))
        out.append({0: (n & 7, d, s, 0), 1: (0x1000 | n & 63, d, s, 0), 4: (0x4000 | n & 31, d, 7, 0), 5: (0x5000 | n & 31, d, 7, 0),
                    8: (0x8000 | (n % 7) << 8, None, None, 1 + (n >> 4) % 4), 14: (0xE000 | n & 31, d, None, 0)}.get(op, (op << 12 | n, d, None, 0)))
    return out


def compute(ops, start, names=range(8), at=0, gaps=(), traffic=False):
    """Registers 0-6 and 32 words of memory after the program, which knows register i as names[i]"""
    load = [(0x2000 | v & 255, i, None, 0) for i, v in enumerate(start)] + [(0x3000 | v >> 8, i, None, 0) for i, v in enumerate(start)]
    store = [(0x5000 | 32 + i, i, 7, 0) for i in range(7)] + [(0xF001, None, None, 0)]
    head = [(0x2000, 7, None, 0), (0x3001, 7, None, 0), *load, *[(0x5000 | i, i % 7, 7, 0) for i in range(32)]]
    ops = [*head, *ops, *store]
    place, words = [], []
    for k, _ in enumerate(ops):
        words += [0xF000] * (k in gaps)
        place.append(len(words))
        words.append(0)
    for k, (w, d, s, skip) in enumerate(ops):
        if skip:
            to = place[min(k + 1 + skip, len(ops) - len(store))]
            w |= to - place[k] - 1 & 255
        words[place[k]] = w | (0 if d is None else names[d] << 9) | (0 if s is None else names[s] << 6)
    b = Board(half=4)
    if at:
        b.write(0, 0x8000 | at - 1)
    b.write(at, *words)
    b.write(R.glob(R.G_CTRL), 0x100)
    b.clock(10 * len(words))
    if traffic:
        for _ in range(9):
            b.read(R.glob(R.G_ID), 4)
    b.clock(200)
    assert not b.read(R.glob(R.BE_STAT))[0] >> 9
    return b.read(256, 32 + 7)


numbers = st.lists(word, min_size=7, max_size=7)


@given(work(), numbers, order(7), st.integers(1, 26), st.sets(st.integers(48, 71), max_size=8))
@settings(max_examples=examples(60))
def test_any_register_and_address(ops, start, names, at, gaps):
    """Registers but r0 can be renamed, the program moved, and pauses put in: the numbers stay the same."""
    want = compute(ops, start)
    assert want == compute(ops, start, names=[0, *(1 + x for x in names)])
    assert want == compute(ops, start, at=at)
    assert want == compute(ops, start, gaps=gaps, traffic=True)


# Two ways to the same number, from r1 and r2 (r5 is 0xFFFF). NOT, minus and "is it less" are made of what is there.
WAYS = {
    "add turns round": ("mov r3, r1\nadd r3, r2", "mov r3, r2\nadd r3, r1"),
    "minus adds the opposite": ("mov r3, r1\nsub r3, r2", "mov r3, r2\nxor r3, r5\naddi r3, r3, 1\nadd r3, r1"),
    "sum less one is the other": ("mov r3, r1\nadd r3, r2\nsub r3, r2", "mov r3, r1"),
    "de Morgan": ("mov r3, r1\nand r3, r2", "mov r3, r1\nxor r3, r5\nmov r4, r2\nxor r4, r5\nor r3, r4\nxor r3, r5"),
    "sum of and and or": ("mov r3, r1\nadd r3, r2", "mov r3, r1\nand r3, r2\nmov r4, r1\nor r4, r2\nadd r3, r4"),
    "xor is or without and": ("mov r3, r1\nxor r3, r2", "mov r3, r1\nor r3, r2\nmov r4, r1\nand r4, r2\nsub r3, r4"),
    "doubling": ("mov r3, r1\nshli r3, 1", "mov r3, r1\nadd r3, r1"),
    "shift in two steps": ("mov r3, r1\nshri r3, 7", "mov r3, r1\nshri r3, 3\nshri r3, 4"),
    "there and back": ("mov r3, r1\nshli r3, 5\nshri r3, 5", "mov r3, r1\nli r4, 0x7FF\nand r3, r4"),
    "shift by a register": ("mov r3, r1\nldi r4, 6\nshl r3, r4\nmov r6, r1\nshr r6, r4\nxor r3, r6", "mov r3, r1\nshli r3, 6\nmov r6, r1\nshri r6, 6\nxor r3, r6"),
    "low byte": ("mov r3, r1\nandi r3, 0xFF", "mov r3, r1\nshli r3, 8\nshri r3, 8"),
    "through memory": ("mov r3, r1", "st r1, [r7+31]\nldi r3, 0\nld r3, [r7+31]"),
}
# A question and its opposite: exactly one of the two branches goes
OPPOSITES = [("bcs", "bcc"), ("beq", "bne"), ("bmi", "bpl")]
FLAGS = {"add r3, r2": "add r4, r1", "sub r3, r2": "sub r3, r2", "shli r3, 3": "shli r3, 3", "and r3, r2": "and r4, r1"}


@given(word, word)
@settings(max_examples=examples(30))
def test_two_ways(a, b):
    """The byte-engine reaches the same number by two ways, and every question has one answer."""
    text, n = [f"li r1, {a}\nli r2, {b}\nli r5, 0xFFFF\nli r7, 480"], 0
    for ways in WAYS.values():
        for way in ways:
            text.append(f"{way}\nst r3, [r7{n - 32:+}]")
            n += 1
    questions = []
    for first, second in FLAGS.items():
        for pair in OPPOSITES:
            for how, branch in ((first, pair[0]), (second, pair[1])):
                k = len(questions)
                text.append(f"mov r3, r1\nmov r4, r2\nldi r6, 1\n{how}\n{branch} q{k}\nldi r6, 0\nq{k}: st r6, [r7{n - 32:+}]")
                questions.append(n)
                n += 1
    program, _ = basm("\n".join(text) + "\nhalt")
    d = Board(half=4)
    d.write(0, *program)
    d.write(R.glob(R.G_CTRL), 0x100)
    d.clock(9 * len(program))
    got = d.read(448, n)
    for k, name in enumerate(WAYS):
        assert got[2 * k] == got[2 * k + 1], name
    for k in range(0, len(questions), 2):
        assert got[questions[k]] ^ got[questions[k + 1]] == 1, k


@given(world(engines=1))
@settings(max_examples=examples(30))
def test_either_may_write(w):
    """The byte-engine sets up an engine as well as the host does."""
    (p, e), = w.engines.items()
    regs = [(reg, v) for reg, v in e.regs.items() if reg < 24]
    by_host, by_byte = Board(half=4), Board(half=4)
    for reg, v in regs:
        by_host.write(R.eng(p, reg), v)
    program, _ = basm("\n".join(f"li r1, {v}\nout r1, {p * 32 + reg}" for reg, v in regs) + "\nhalt")
    by_byte.write(0, *program)
    by_byte.write(R.glob(R.G_CTRL), 0x100)
    by_byte.clock(9 * len(program))
    for a in [*range(1, 11), *range(16, 24)]:
        assert by_host.read(R.eng(p, a)) == by_byte.read(R.eng(p, a)), a


if __name__ == "__main__":
    pytest.main([__file__, "-x", "-q"])
