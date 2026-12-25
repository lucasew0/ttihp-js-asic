import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sw"))
from v02_defs import pack_wheel


def test_duplex_issue_period():
    assert pack_wheel([0, 1, 2], exact_issue_periods={0: 3, 1: 3}) == (10, 0x654, 0)


@pytest.mark.parametrize("slots, constraints", [
    ([0, 1, 2, 3], {0: 3}),
    ([0, 1, 0, None, None, None], {0: 2}),  # wrap gap is four clocks
    ([0, 1, 2], {3: 3}),
    ([4], {}),
])
def test_unserviceable_wheel(slots, constraints):
    with pytest.raises(ValueError):
        pack_wheel(slots, exact_issue_periods=constraints)
