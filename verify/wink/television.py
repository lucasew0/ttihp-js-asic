"""Two strict judges of an infrared remote, written from the published NEC code and from the data sheets of receiver modules
(Vishay TSOP382xx, TSOP384xx), in nanoseconds. Neither knows how the remote is made.

`flaws` looks at every flash on the pin. `Television` hears what such a module gives out and decodes it, with the repeats."""

CARRIER = 38_000.0
NEC = dict(lead=9_000_000, wait=4_500_000, again=2_250_000, burst=562_500, zero=562_500, one=1_687_500)
TURN = 108_000_000


def bursts(wire, rest=15e9 / CARRIER):
    """wire: [(ns, level)] -> [[(on, off), ...] of each burst], one that isn't over left out. A burst ends with a rest of over 15 periods."""
    flashes, up = [], None
    for t, v in wire:
        if v == 1 and up is None:
            up = t
        elif v != 1 and up is not None:
            flashes.append((up, t))
            up = None
    out = []
    for f in flashes:
        if out and f[0] - out[-1][-1][0] <= rest:
            out[-1].append(f)
        else:
            out.append([f])
    return out


def flaws(wire, end, carrier=0.01, duty=(0.25, 0.4), length=0.05):
    """-> what is wrong with the light. carrier: how far off a period may be. duty: how much of it is light (the code asks for 1/4 to 1/3,
    0.4 leaves room for a slow transistor). length: how far off a burst or a pause may be."""
    bad, period = [], 1e9 / CARRIER
    first = next((t for t, v in wire if v is not None), None)
    if first is None or any(v is None for t, v in wire if t > first):
        bad.append("nobody drives the pin")
    last = wire[-1]
    if last[1] == 1 and end - last[0] > period:
        bad.append("the light stays on")
    bs = bursts(wire)
    for b in bs:
        for a, c in zip(b, b[1:]):
            if abs(c[0] - a[0] - period) > carrier * period:
                bad.append(f"a period of {c[0] - a[0]:.0f} ns at {a[0]:.0f}")
        for on, off in b:
            if not duty[0] * period <= off - on <= duty[1] * period:
                bad.append(f"a flash of {off - on:.0f} ns at {on:.0f}")
    close = lambda x, name: abs(x - NEC[name]) <= length * NEC[name]
    lasts = [b[-1][0] + period - b[0][0] for b in bs]
    for k, (b, n) in enumerate(zip(bs, lasts)):
        if not close(n, "lead") and not close(n, "burst"):
            bad.append(f"a burst of {n / 1000:.0f} us at {b[0][0]:.0f}")
        if k + 1 < len(bs):
            pause = bs[k + 1][0][0] - b[0][0] - n
            fits = [x for x in (("wait", "again") if close(n, "lead") else ("zero", "one")) if close(pause, x)]
            if not fits and close(lasts[k + 1], "burst"):
                bad.append(f"a pause of {pause / 1000:.0f} us at {b[-1][1]:.0f}")
    return bad


class Television:
    """What a receiver module and the decoder behind it make of the light."""

    def __init__(s, wire, cycles=10, carrier=0.05, tolerance=0.2):
        """cycles: the shortest burst and the shortest pause that the module takes. carrier: beyond it the module hears little. tolerance: of the decoder"""
        s.tolerance, period = tolerance, 1e9 / CARRIER
        s.heard = []                                            # [(from, to)] with carrier
        for b in bursts(wire, cycles * period):
            steps = sorted(c[0] - a[0] for a, c in zip(b, b[1:]))
            light = sum(off - on for on, off in b) / (len(b) * period)
            if len(b) >= cycles and abs(steps[len(steps) // 2] - period) <= carrier * period and 0.05 <= light <= 0.7:
                s.heard.append((b[0][0], b[-1][0] + period))

    def presses(s):
        """-> [(ns, address, command, repeats)]; something that is no message: (ns, None, why, 0)"""
        near = lambda x, name: abs(x - NEC[name]) <= s.tolerance * NEC[name]
        out, k, h = [], 0, s.heard
        while k < len(h):
            t = h[k][0]
            if not near(h[k][1] - t, "lead") or k + 1 >= len(h):
                out.append((t, None, "no leader", 0))
                k += 1
                continue
            pause = h[k + 1][0] - h[k][1]
            k += 1
            if near(pause, "again"):
                if out and out[-1][1] is not None and near(h[k][1] - h[k][0], "burst") and abs(t - s.before - TURN) < 0.05 * TURN:
                    out[-1] = (*out[-1][:3], out[-1][3] + 1)
                else:
                    out.append((t, None, "a repeat of nothing", 0))
                s.before = t
                k += 1
                continue
            s.before, bits, why = t, [], None if near(pause, "wait") else "no pause behind the leader"
            while not why:                                      # a bit: a burst, and the pause behind it
                if not near(h[k][1] - h[k][0], "burst"):
                    why = "a burst of a wrong length"
                elif k + 1 == len(h) or h[k + 1][0] - h[k][1] > 5_000_000:
                    why = None if len(bits) == 32 else f"{len(bits)} bits"
                    k += 1
                    break
                else:
                    pause = h[k + 1][0] - h[k][1]
                    k += 1
                    if near(pause, "zero") or near(pause, "one"):
                        bits.append(int(near(pause, "one")))
                    else:
                        why = "a pause of a wrong length"
            if why:
                out.append((t, None, why, 0))
                while k < len(h) and h[k][0] - h[k - 1][1] < 5_000_000:
                    k += 1
                continue
            low, high, command, turned = (sum(b << i for i, b in enumerate(bits[n:n + 8])) for n in (0, 8, 16, 24))
            out.append((t, low | high << 8, command, 0) if command ^ turned == 255 else (t, None, "the command isn't confirmed", 0))
        return out
