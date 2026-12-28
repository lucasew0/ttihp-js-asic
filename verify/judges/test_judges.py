"""The tool that plants slips, and the rule it leads to: every complaint of a judge has been heard at least once."""

import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from judges.__main__ import JUDGES, ROOT, models  # noqa: E402
from judges.slips import slips  # noqa: E402

SAMPLE = '''"""A text with 1 number"""
def f(x):
    out = []
    if x > 3 and not x == 7:
        out.append(f"{x} is 1 too many")
    return x + 2
'''


def test_slips():
    got = [(s.line, s.kind, s.now) for s in slips(SAMPLE)]
    assert (4, "comparison", "if x >= 3 and (not x == 7):") in got and (4, "and, or", "if x > 3 or not x == 7:") in got
    assert (6, "arithmetic", "return x - 2") in got and (6, "number", "return x + 3") in got and (6, "number", "return x + 1") in got
    assert (4, "condition always untrue", "if False:") in got and (5, "left out", "pass") in got
    assert not [s for s in slips(SAMPLE) if s.line == 1] and not [s for s in slips(SAMPLE) if s.line == 5 and s.kind != "left out"]
    assert len({s.apply() for s in slips(SAMPLE)}) == len(got) and all(compile(s.apply(), "x", "exec") for s in slips(SAMPLE))


def test_every_complaint_is_heard(tmp_path):
    """Leave out one complaint at a time, in every judge: the judges' own tests must miss it."""
    jobs = []
    for name in JUDGES:
        with open(os.path.join(ROOT, "test", "protocols", name + ".py")) as f:
            jobs += [(name, s) for s in slips(f.read()) if s.kind == "left out" and "errors" in s.was and ("append" in s.was or "+=" in s.was)]
    assert len(jobs) >= 33

    def deaf(job):
        n, (name, s) = job
        there = tmp_path / str(n)
        shutil.copytree(os.path.join(ROOT, "test", "protocols"), there / "test" / "protocols", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "test", "test_models.py"), there / "test")
        (there / "test" / "protocols" / (name + ".py")).write_text(s.apply())
        return "" if models(str(there), name, limit=60) else f"{name}:{s.line} {s.was}"

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        assert [x for x in pool.map(deaf, enumerate(jobs)) if x] == []
