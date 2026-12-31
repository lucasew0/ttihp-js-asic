"""The greeting and the two commands for queues are not in our chip. These tests make a copy of it with the patch and work on that."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../..")
if "greet" not in open(os.path.join(os.environ.get("VERIFY_SRC", os.path.join(ROOT, "src")), "braavos_host_spi.v")).read():
    tree = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tree)
    for d in ("src", "sw", "test", "docs"):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(tree, d), ignore=shutil.ignore_patterns("__pycache__", "sim_build"))
    subprocess.run(["git", "apply", "--unsafe-paths", "--directory=" + tree, os.path.join(HERE, "greet.patch")], cwd=tree, check=True)
    os.environ["VERIFY_SRC"] = os.path.join(tree, "src")
sys.path[:0] = [HERE, os.path.join(HERE, "../computer"), os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]
