"""Every word that a listening bit-engine can ever hand over, whatever the wires do.

The program runs in the golden model of the bit-engine (`model/engine.py`, equal to the Verilog by `prove/`). At every clock each wire may have any
level, and every state that can be reached that way is visited once."""

import os
import sys
from dataclasses import fields

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from model.engine import Config, Engine, Fifos, State  # noqa: E402

KEPT = "run pc delay x y rsr rx_cnt lin_d div frac".split()


def words(program, levels, limit=2_000_000, **config):
    """`program`: an assembled program. `levels`: what the four lanes can see together, one number for each case"""
    cfg = Config(wrap_top=program.wrap, wrap_bot=program.wrap_target, **config)
    assert cfg.code == 0 and cfg.shift >> 9 & 1 == 0         # no stuffing and no line code: then nothing else in the state counts. Highest bit first
    store, found = program.words + [0] * (32 - len(program.words)), set()
    names = [f.name for f in fields(State)]
    kept = [n for n in names if n in KEPT]
    base = State()
    first = Engine(True, cfg, State())
    first.start()
    todo = [tuple(getattr(first.s, n) for n in kept)]
    seen = set(todo)
    while todo:
        now = todo.pop()
        for level in levels:
            s = State(**{**{n: getattr(base, n) for n in names}, **dict(zip(kept, now))})
            e = Engine(True, cfg, s)
            act = e.step(store[s.pc & 31], level, Fifos())
            if act.rx_push:
                found.add(act.rx_data)
            e.s.rsr &= (1 << e.s.rx_cnt) - 1
            new = tuple(getattr(e.s, n) for n in kept)
            if new not in seen:
                seen.add(new)
                todo.append(new)
                if len(seen) > limit:
                    raise RuntimeError("too many states")
    return found, len(seen)
