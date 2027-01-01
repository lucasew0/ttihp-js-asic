"""python computer/window.py [N] [W]. What does the computer have to keep to, so that the chip understands every bit?

The computer's clock has nothing to do with the chip's. So: time in steps of 1/N of a chip clock; at every step the computer may move any of its three wires
that has rested long enough; a wire that moved within the last W steps before the chip's clock edge is read as old or as new, each wire for itself (the ways
through pads and multiplexer differ, and a flip-flop may fall either way). Every order of events is walked through, for messages of any length, with pauses of
any length. The chip's side is what stands in src/project.v (two registers in a row) and src/braavos_host_spi.v (`rise`, `csn`, `mosi`); test_computer.py checks
the result on the Verilog.

What must hold: the chip takes every bit once, with the right value, never one that was meant for somebody else, and it sees the end of every message."""

import sys

RULES = {                      # name: meaning. All in steps, all shortest times
    "low": "SCK low",
    "high": "SCK high",
    "setup": "MOSI ready before SCK rises",
    "hold": "MOSI kept after SCK rose",
    "lead": "CS_n low before SCK rises",
    "trail": "CS_n kept low after the last rise",
    "rest": "CS_n high between two messages",
    "quiet": "SCK's last rise for another chip before CS_n falls",
    "leave": "CS_n high before SCK rises for another chip",
}


def walk(rules, N=12, W=2, limit=30_000_000):
    """None if nothing can go wrong, else the shortest story that does: [(step, event)]"""
    r = [rules[k] for k in RULES]
    low, high, setup, hold, lead, trail, rest, quiet, leave = r
    cap = max(max(r), W + 1) + 1
    # phase, sck, csn, mosi, steps since: sck moved, sck rose, mosi moved, csn moved; chip: s1 (3 bits), s2, sck_d, csn_d; what is on its way: "S" start, "0" "1" bits, "E" end; bits sent
    first = (0, 0, 1, 0, cap, cap, cap, cap, 0b010, 0b010, 0, 1, "", 0)
    came = {first: None}
    front = [first]
    while front:
        nxt = []
        for st in front:
            ph, sck, csn, mosi, ts, tr, tm, tc, s1, s2, d, u, way, any_ = st
            for move in range(8):
                k, c, m, a, b, e, f, q, w = sck, csn, mosi, ts, tr, tm, tc, way, any_
                if move & 4:                                    # MOSI first: with SCK in the same step only if setup is 0
                    if tr < hold or tm <= W:
                        continue
                    m, e = m ^ 1, 0
                if move & 2:
                    if c:                                       # a message begins
                        if tc < rest or tr < quiet:
                            continue
                        c, f, q, w = 0, 0, q + "S", 0
                    else:
                        if tr < trail or tc <= W or not w:      # (messages without a bit: test_computer.py)
                            continue
                        c, f, q = 1, 0, q + "E"
                if move & 1:
                    if k:
                        if ts < high:
                            continue
                        k, a = 0, 0
                    else:
                        if ts < low or (not c and (e < setup or f < lead)) or (c and f < leave):
                            continue
                        k, a, b = 1, 0, 0
                        if not c:
                            q, w = q + "01"[m], 1
                if len(q) > 5:
                    return story(came, st, move, "a bit never arrived")
                a, b, e, f = min(a + 1, cap), min(b + 1, cap), min(e + 1, cap), min(f + 1, cap)
                p = ph + 1
                if p < N:
                    new = (p, k, c, m, a, b, e, f, s1, s2, d, u, q, w)
                    if new not in came:
                        came[new] = (st, move)
                        nxt.append(new)
                    continue
                # the chip's clock edge: first what the registers held, then the new sample
                S, C, M = s2 >> 2, s2 >> 1 & 1, s2 & 1
                if C != u:
                    if q[:1] != "SE"[C]:
                        return story(came, st, move, "the message ended before its last bit arrived")
                    q = q[1:]
                if S and not d and not C:
                    if q[:1] not in ("0", "1"):
                        return story(came, st, move, "a bit that nobody sent, or two messages run together")
                    if q[0] != "01"[M]:
                        return story(came, st, move, "wrong bit")
                    q = q[1:]
                for x in ((k, k ^ 1) if a <= W else (k,)):
                    for y in ((c, c ^ 1) if f <= W else (c,)):
                        for z in ((m, m ^ 1) if e <= W else (m,)):
                            new = (0, k, c, m, a, b, e, f, x << 2 | y << 1 | z, s1, S, C, q, w)
                            if new not in came:
                                came[new] = (st, move)
                                nxt.append(new)
        front = nxt
        if len(came) > limit:
            raise RuntimeError("too many states")
    walk.states = len(came)
    return None


def story(came, st, move, what):
    steps = [move]
    while came[st]:
        st, m = came[st]
        steps.append(m)
    steps.reverse()
    out, sck, csn, mosi = [], 0, 1, 0
    for i, m in enumerate(steps):
        mosi ^= m >> 2 & 1
        csn ^= m >> 1 & 1
        sck ^= m & 1
        if m:
            out.append((i, " ".join(t for t in (m & 4 and f"MOSI={mosi}", m & 2 and f"CS_n={csn}", m & 1 and f"SCK={sck}") if t)))
    return out + [(len(steps), what)]


def smallest(N, W):
    """Every time as short as it can be while the others are; one step less of any must fail"""
    rules = {k: N + W + 1 for k in RULES}
    assert walk(rules, N, W) is None
    for k in RULES:
        for less in (N + W, W, 0):              # the answer is one of these; the test tries one step less of each
            if less >= rules[k] or walk({**rules, k: less}, N, W):
                break
            rules[k] = less
    return rules


if __name__ == "__main__":
    N, W = (int(x) for x in (sys.argv[1:] + ["12", "2"][len(sys.argv) - 1:])[:2])
    got = smallest(N, W)
    assert walk(got, N, W) is None
    print(f"one chip clock = {N} steps, a wire is uncertain for {W}; {walk.states} states")
    for k, v in got.items():
        bad = walk({**got, k: v - 1}, N, W) if v else None
        print(f"{RULES[k]:52} {v:3} steps = {v / N:.2f} clocks = {v / N * 1000 / 60:5.1f} ns" + (f"   one less: {bad[-1][1]}" if bad else "   (nothing needed)"))
