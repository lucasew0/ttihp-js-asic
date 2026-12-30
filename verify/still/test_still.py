"""Does the watcher find a bench whose world stands still while the host talks, and leave a good one alone?"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.dirname(HERE)

BENCH = '''
import sys
sys.path[:0] = [{verify!r} + "/scope"]
from design import CHIP, TOP
from lib.board import Board, R
from braavos.bitasm import assemble


class Hears(Board):
    """A device that moves its wire every 300 clocks, whatever the host does"""
    def __init__(self):
        super().__init__(CHIP, TOP, uio_in=0, ena=1)
        self.every_clock.append(self.device)

    def device(self, s):
        s.uio_in = self.n // 300 & 1


def play(b, loud=False):
    if loud:                                        # an engine that never stops moving a pin
        b.setup_engine(0, assemble(".wrap_target\\nset l0=0 [7]\\nset l0=1 [7]\\n.wrap"), div=9, lanecfg=R.lane_cfg({{0: {{"oe"}}}}))
        b.write(R.glob(R.G_PINSEL) + 3, R.pinsel(0, 0))
        b.write(R.eng(0, 0), [1])
    for k in range(20):
        if not isinstance(b, Hears):
            b.sim.uio_in = k & 1
        b.clock(300)
        b.read(R.eng(0, R.E_STATUS))


def test_it():
    {what}
'''


def watch(tmp_path, what):
    d = tmp_path / "verify"                         # (the watcher names places by what follows /verify/)
    d.mkdir()
    (d / "test_toy.py").write_text(BENCH.format(verify=VERIFY, what=what))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "still.watch", str(d / "test_toy.py")], cwd=VERIFY,
                       env={**os.environ, "PYTHONPATH": VERIFY + os.pathsep + os.path.join(VERIFY, "fuzz")}, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return {x.split()[0]: int(x.split()[1]) for x in r.stdout.splitlines() if x.startswith(("blind", "frozen"))}


def test_a_wire_that_waits_for_the_host(tmp_path):
    assert watch(tmp_path, "play(Board(CHIP, TOP, uio_in=0, ena=1))") == {"frozen": 18}         # between the first change and the last


def test_a_pin_that_nobody_sees(tmp_path):
    assert watch(tmp_path, "play(Board(CHIP, TOP, uio_in=0, ena=1), loud=True)") == {"blind": 20, "frozen": 18}


def test_a_good_bench(tmp_path):
    assert watch(tmp_path, "play(Hears(), loud=True)") == {}
