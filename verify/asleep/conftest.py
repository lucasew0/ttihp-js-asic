"""The sleeping registers are not in our chip. These tests make a copy of the source with the patch and work on that."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("VERIFY_SRC") or os.path.join(HERE, "../../src")
sys.path[:0] = [HERE, os.path.join(HERE, "../samechip"), os.path.join(HERE, "..")]


@pytest.fixture(scope="session")
def asleep():
    tree = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tree)
    shutil.copytree(os.path.join(HERE, "../../src"), os.path.join(tree, "src"))
    subprocess.run(["patch", "-p1", "-s", "-i", os.path.join(HERE, "asleep.patch")], cwd=tree, check=True)
    return os.path.join(tree, "src")
