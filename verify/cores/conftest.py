import os
import shutil
import sys

import pytest

collect_ignore = ["ip"]             # the cores bring tests of their own

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]


def pytest_collection_modifyitems(items):
    if not os.path.isdir(os.path.join(HERE, "ip", "swd")):
        for i in items:
            if str(i.path).startswith(HERE + os.sep):           # pytest hands over the tests of the other folders too
                i.add_marker(pytest.mark.skip(reason="get the cores first: cores/fetch.sh"))
    assert shutil.which("sigrok-cli"), "apt install sigrok-cli"
