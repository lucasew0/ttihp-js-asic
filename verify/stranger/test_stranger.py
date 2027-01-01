"""Can somebody who has only this repository run what we tell them to run? Here the quick part; `python stranger/stranger.py run` types every command (1 h)"""

import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
from stranger import VERIFY, commands, fresh, ours, run, target, texts, typed, verdict  # noqa: E402

ROOT = os.path.join(VERIFY, "..")
ALL = commands()


def test_what_a_stranger_types():
    assert typed("python kin/heal.py SEED FROM TO [ring|alone|trust]") == "python kin/heal.py a 0 1"
    assert typed("python screen/show.py photo SEED 0 4 FILE.png     a picture") == "python screen/show.py photo a 0 1 stranger.png"
    assert typed("python guard/accidents.py crowd|cable N [--off]") == "python guard/accidents.py crowd 2"
    assert typed("PYTHONPATH=. python -m pytest -p still.watch DIRECTORY") == "PYTHONPATH=. python -m pytest -p still.watch crowd"
    assert typed("python census/breaks.py [--seed S] [--count N] --out FILE.npz") == "python census/breaks.py --out stranger.npz"
    assert typed("python -m prove --src DIR") == "python -m prove --src ../src"
    assert typed("python samechip/chip.py SRC NETLIST.nl.v") is None                # only he has that file


def test_every_command_names_something_that_is_there():
    assert len(ALL) > 280
    assert not [(name, c) for (at, c), name in ALL.items() if not any(map(os.path.exists, target(at, c, ROOT)))]


def test_the_table_and_the_folders_are_the_same():
    table = set(re.findall(r"`(\w+)/`", open(os.path.join(VERIFY, "README.md")).read()))
    there = {d.name for d in os.scandir(VERIFY) if d.is_dir() and d.name[0] not in "._" and any(f.endswith(".py") for f in os.listdir(d))}
    assert table - there == {"test", "verify"}                  # folders of the chip itself
    assert there - table == set()


def test_every_text_is_read():
    """A command that the collector overlooks is never typed"""
    named = {re.search(r"[\w./]+\.py", c)[0].split("verify/")[-1] for (at, c) in ALL if ".py" in c}
    told = {name for name, text in texts(VERIFY) if name.endswith(".py") and re.search(rf"python3? (verify/)?{re.escape(name)}", text)}
    assert len(told) > 60
    assert told - named - {"stranger/stranger.py", "exam/dice.py", "samechip/chip.py", "samechip/plant.py", "silicon/faults.py", "hurt/breaks.py", "hurt/programs.py", "needless/plant.py", "habits/run.py", "shorter/shorter.py"} == set()


@pytest.mark.parametrize("code, text, how", [
    (0, "proved\n", "fine"), (None, "3 of 40\n", "at work"), (0, "", "nothing"), (1, "right\n", "broken"), (0, "Traceback (most recent call last):\nKeyError: 1", "broken"),
    (1, "This needs a Linux kernel: run linux/fetch.sh first", "needs"), (0, "ssss\n===== 4 skipped in 0.3s =====", "nothing"),
    (0, "SKIPPED [4] conftest.py: get the cores first: cores/fetch.sh\n===== 4 skipped in 0.3s =====", "needs"), (None, "collected 3 items\n\nkind/test_kind.py .F", "broken")])
def test_the_judge(code, text, how):
    assert verdict(code, text) == how


CHANGED = sorted({os.path.dirname(n) for n in ours(VERIFY) if n.endswith("/conftest.py") and '"git", "apply"' in open(os.path.join(VERIFY, n)).read()})
SCRIPTS = [n for n in ours(VERIFY) if os.path.dirname(n) in CHANGED and n.endswith(".py") and "__main__" in open(os.path.join(VERIFY, n)).read()]


@pytest.mark.parametrize("script", SCRIPTS)
def test_a_script_for_a_changed_chip_makes_that_chip(script):
    """aside/apart.py got it only from pytest, and without it asked our chip for registers that it hasn't got"""
    env = {k: v for k, v in os.environ.items() if k != "VERIFY_SRC"}
    code = f"import os, runpy, sys; sys.path[0] = {os.path.join(VERIFY, os.path.dirname(script))!r}; runpy.run_path({os.path.join(VERIFY, script)!r}); sys.exit('VERIFY_SRC' not in os.environ)"
    assert subprocess.run([sys.executable, "-c", code], env=env, cwd=VERIFY, timeout=120).returncode == 0


@pytest.fixture(scope="module")
def copy(tmp_path_factory):
    return fresh(str(tmp_path_factory.mktemp("stranger")))


LACKING = ["python steal/slack.py", "python events/mistakes.py", "python real/wires.py", "python real/spikes.py", "python sing/room.py noise 0 1", "python phone/air.py noise normal 0 1",
           "python linux/run.py -v", "python margin/shaky.py", "python firmware/breakit.py", "python steal/partners.py", "python touch/study.py --recordings",
           "python -m pytest partner", "python -m pytest cores"]


@pytest.mark.parametrize("command", LACKING)
def test_what_is_missing_is_said_in_one_line(copy, command):
    how, text = run(copy, "verify", command, 120)
    assert how == "needs", text[-1500:]


def test_a_script_that_only_works_from_inside_a_test_is_found(copy):
    """The mistake with which this check began: early/proofs.py imported a file that only pytest found"""
    p = os.path.join(copy, "verify/early/proofs.py")
    text = open(p).read()
    before = text.replace("sys.path[:0] = [HERE, ", "sys.path[:0] = [")
    assert before != text
    open(p, "w").write(before)
    how, said = run(copy, "verify", "python early/proofs.py", 120)
    assert how == "broken" and "ModuleNotFoundError" in said or "KeyError" in said
    open(p, "w").write(text)
    assert run(copy, "verify", "python early/proofs.py", 200)[0] == "fine"
