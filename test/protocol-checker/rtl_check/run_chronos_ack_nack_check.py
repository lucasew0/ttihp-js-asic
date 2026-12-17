"""
Run the I2C checker on Aanandii's CHRONOS ACK/NACK simulation
(protocols/i2c/ack_nack_simulation.py, included unmodified).

    python rtl_check/run_chronos_ack_nack_check.py

For both the ACK and the NACK run it prints what the checker finds, with timing checks
off ("none") and at Fast-mode Plus, using the chip's own SCL/SDA drive for rule I6.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from protocols.common import run_checker                                  # noqa: E402
from protocols.i2c.checker import I2cChecker, I2cConfig, I2cPins          # noqa: E402
from protocols.i2c.chronos_capture import PINS, capture_ack_nack          # noqa: E402

for ack in (True, False):
    rows = capture_ack_nack(ack)
    for speed in ("none", "fast_plus"):
        chk = run_checker(I2cChecker(I2cConfig(speed=speed, pins=I2cPins(**PINS))), rows)
        print(f"{'ACK ' if ack else 'NACK'} run, timing={speed:9s} {len(rows)} cycles, "
              f"transactions decoded: {len(chk.transactions)}, "
              f"rules fired: {sorted(chk.rules_hit()) or 'none'}")
        for v in chk.violations:
            print("   ", v)
