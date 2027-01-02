"""Added after the programs had been judged, and counted apart: the head arrives on the last track, 76.

faults.py showed that the judge hardly ever goes there (in none of its 40 runs of "step and read"), so it let a drive pass that stops on track 75. The judge stays as it was."""

import importlib.util
import os

spec = importlib.util.spec_from_file_location("floppy_judge", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "judge.py"))
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)


async def last_track(w):
    n = w.rng.randint(1, 3)
    c = await judge.begin(w, 76 - n, (76, 75, 74))
    for _ in range(n):
        await c.step(True)
    h = await c.hole()
    await w.until(h + judge.LAST_SECTOR)
    await c.finish()


globals().update({k: v for k, v in vars(judge).items() if k.isupper()})
SCENARIOS = {"last track": (last_track, judge.SCENARIOS["step and read"][1])}
