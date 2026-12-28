"""A real Linux kernel takes the simulated chip for a mouse (run.py). Skipped without the kernel: linux/fetch.sh."""

import glob
import os
import random
import re
import subprocess
import sys

import pytest

import run

pytestmark = pytest.mark.skipif(not glob.glob(f"{run.KERNEL}/boot/vmlinuz-*"), reason="get the kernel first: linux/fetch.sh")
X, Y, WHEEL, BUTTONS = (2, 0), (2, 1), (2, 8), {(1, 272): 1, (1, 273): 2, (1, 274): 4}


@pytest.mark.parametrize("clock", [{}, dict(ppm=15000, jitter_ns=50)], ids=["good clock", "bad clock"])
def test_mouse(clock):
    """Two hundred random movements, clicks and wheel steps arrive once each and in order."""
    rng = random.Random(7)
    sent = [(rng.randrange(8), rng.choice((-1, 1)) * rng.randrange(1, 128), rng.randrange(-127, 128), rng.randrange(-3, 4)) for _ in range(200)]
    text, log = run.linux([bytes([b, x & 0xFF, y & 0xFF, w & 0xFF]) for b, x, y, w in sent], **clock)
    assert "USB HID v1.11 Mouse" in text and "BENCH end" in text, text[-3000:]
    assert not re.search(r"usb 1-1:.*(error|fail|unable|not )", text), text[-3000:]
    assert [status for _, status, _ in log].count(0) == len(log), log          # no request that the chip refused
    held, got = 0, []
    for m in run.moves(text):
        for k, bit in BUTTONS.items():
            held = held & ~bit | bit * m[k] if k in m else held
        got.append((held, m.get(X, 0), m.get(Y, 0), m.get(WHEEL, 0)))
    assert got == sent


def test_control(tmp_path):
    """Without the short answer about its configuration, which our first mouse did not have, Linux refuses it."""
    text = open(run.sys.modules["test_usb_ls"].__file__ if "test_usb_ls" in sys.modules else os.path.join(run.HERE, "../../test/test_usb_ls.py")).read()
    entry = "(6, 2, 9): CONFIG_DESC[:9], "
    assert entry in text
    (tmp_path / "test_usb_ls.py").write_text(text.replace(entry, ""))
    out = subprocess.run([sys.executable, run.__file__], env=os.environ | dict(FIRMWARE=str(tmp_path)), capture_output=True, text=True).stdout
    assert "BENCH no mouse" in out and "can't read configurations" in out and "USB HID v" not in out, out
