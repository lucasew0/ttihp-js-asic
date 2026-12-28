"""Learn, make a plan, try the plan on the bench with the devices, and learn again from the first answer that was not foreseen: so the machines need to be
right only where the plan goes."""

import random

from bridge.ask import Bench, learn
from bridge.plan import START, table
from bridge.solve import hopeless, solve


def rehearse(tab, talker, listener, tm, lm, seed, count=20000, loss=0.0):
    """Walks the plan with both devices on the bench. Returns (None, None), or the side and the inputs whose answer the learned machine has wrong."""
    rng = random.Random(seed)
    benches = {"T": Bench(talker, True), "L": Bench(listener, False)}
    machine, at, words = {"T": tm, "L": lm}, {"T": 0, "L": 0}, {"T": [], "L": []}
    for b in benches.values():
        b.pre()
    s = 0
    for _ in range(count):
        act, row = tab[s]
        side, there = act[0], rng.random() >= loss
        seen = ("LOST",)
        if there:
            x = (act[1], int(rng.random() < .7)) if side == "T" else act[1]
            words[side].append(x)
            say = benches[side].step(x)
            want, at[side] = machine[side][at[side]][x]
            if say != want:
                return side, words[side]
            if rng.random() >= loss:
                seen = (say[0],)
        s = row[seen]
    return None, None


LEARNED = {}


def machine_of(device, talker, seed, known, name):
    """learn(), but each device only once in a study of many pairs"""
    key = name, seed, tuple(map(tuple, known))
    if name is None:
        return learn(device, talker, seed, known)
    if key not in LEARNED:
        LEARNED[key] = learn(device, talker, seed, known)
    return LEARNED[key]


def bridge(talker, listener, lossy, limit=3000, seed=1, rounds=30, names=(None, None)):
    """(table or None or "too many", rounds, messages asked)"""
    known, asked = {"T": [], "L": []}, 0
    for n in range(1, rounds + 1):
        tm, a = machine_of(talker, True, seed, known["T"], names[0])
        lm, b = machine_of(listener, False, seed, known["L"], names[1])
        asked += a + b
        if lossy and (hopeless(tm, talker.carries, True) or hopeless(lm, listener.carries, False)):
            return None, n, asked
        p, _ = solve(tm, lm, talker.carries, listener.carries, lossy="TL" if lossy else "", strict=True, limit=limit)
        if not isinstance(p, dict):
            return p, n, asked
        t = table(p, START)
        side, word = rehearse(t, talker, listener, tm, lm, n, loss=0.1 if lossy else 0)
        if side is None:
            return t, n, asked
        known[side].append(word)
    return "never right", n, asked
