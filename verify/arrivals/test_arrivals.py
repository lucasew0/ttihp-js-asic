"""Does the watcher see what was there, and does it list the blind spots that we know?"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", ".")]

import keys  # noqa: E402
import moves  # noqa: E402
import pytest  # noqa: E402
from arrivals.watch import Eye  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from lib.needs import CORES, IP, needs  # noqa: E402

RESET, REPORT, TOGGLE = "ui0-", 7, 8                            # a reset or a keep-alive: D- falls alone. Two words of the mouse program


def test_the_eye_sees_what_the_host_reads():
    b = Board(CHIP, TOP)
    eye = Eye(b.sim, lambda: Board(CHIP, TOP))
    for where in (3, 77, 300, 511):
        b.write(R.SRAM_BASE, assemble(f"jal r0, {where}")[0])
        b.write(R.SRAM_BASE + where, assemble("halt")[0])
        b.write(R.glob(R.G_CTRL), [0x500])
        b.clock(60)
        assert eye.pc == b.read(R.glob(0xB3)) & 511 == where + 1 & 511
        assert list(eye.ram) == b.read(R.SRAM_BASE, 512)


def look(which, at):
    needs(f"{IP}/swd", CORES)                                   # else every test of partner/ is skipped and there is nothing to see
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "arrivals.watch", "partner/test_usb_partner.py", "-k", which],
                   cwd=os.path.join(HERE, ".."), env=os.environ | dict(ARRIVALS=str(at), PYTHONPATH="."), check=True, capture_output=True)
    (events,) = json.load(open(at)).values()
    return {what: (times, zero, other) for what, times, _, _, zero, other in events}


def test_it_lists_what_was_never_tried(tmp_path):
    """The 28 situations of before: no reset ever came while a report waited or while the toggle was 1. And that was where the mouse program was wrong"""
    times, zero, other = look("good and not waits and not configured_while", tmp_path / "a")[RESET]
    assert times > 5 and REPORT in other and TOGGLE in other
    times, zero, other = look("good", tmp_path / "b")[RESET]
    assert REPORT not in other and TOGGLE not in other


@pytest.mark.parametrize("i", range(3))
def test_the_mouse_moves_at_any_moment(i):
    assert not moves.trial("test", i, 30)[-1]


@pytest.mark.parametrize("i", range(2))
def test_keys_at_any_moment(i):
    assert not keys.trial("test", i, 8)[-1]


def test_the_mouse_is_configured_again_and_again():
    """The host's half of the repair. With fewer configurations its mistake doesn't show (found by another session of this project)"""
    often = dict(movements=60, anew=0.35, rest=20000)
    assert not any(moves.trial("test", i, **often)[-1] for i in range(2))
    assert any(moves.trial("test", i, send=moves.old, **often)[-1] for i in range(2))


def test_the_mouse_as_it_was(monkeypatch):
    """control"""
    new = "        st   r0, [r0+REPORT]        ; one that still waits"
    assert moves.fw.DEVICE.count(new) == 1
    monkeypatch.setattr(moves.fw, "DEVICE", moves.fw.DEVICE.replace(new, "        nop                         ;"))
    assert any(moves.trial("test", i, 30)[-1] for i in range(3))


def test_the_keyboard_as_it_was(monkeypatch):
    """control"""
    from test_ps2 import KEYBOARD
    assert KEYBOARD.count("        beq  passed\n") == 1
    monkeypatch.setattr("test_ps2.KEYBOARD", KEYBOARD.replace("        beq  passed\n", "        b    passed\n"))
    assert any(keys.trial("k94", i, 15)[-1] for i in range(2))
