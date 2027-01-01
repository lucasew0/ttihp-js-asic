"""A pin in steps finer than a clock is not in our chip. These tests make a copy of it with the patch and work on that.

Verilator knows no time between two clocks. So there is a second copy, `bench`, whose delay lies outside: the chip says what it has set, the test
gives back the pin as it was so much earlier (line.py). test_cells.py compares that with the cells of the real Verilog."""

import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../..")
if "FINE_TREE" not in os.environ:
    tree = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tree)
    for d in ("src", "sw", "test", "docs"):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(tree, d), ignore=shutil.ignore_patterns("__pycache__", "sim_build"))
    shutil.copy(os.path.join(ROOT, "info.yaml"), tree)
    subprocess.run(["git", "apply", "--unsafe-paths", "--directory=" + tree, os.path.join(HERE, "fine.patch")], cwd=tree, check=True)
    shutil.copytree(os.path.join(tree, "src"), os.path.join(tree, "bench"))
    os.remove(os.path.join(tree, "bench/braavos_delay.v"))
    top = os.path.join(tree, "bench/project.v")
    text, n = re.subn(r"  wire +late;\n  braavos_delay u_delay \(.*?\);\n", "  assign late_set = {late_on, late_ring, late_pin, late_by};\n", open(top).read(), flags=re.S)
    text, k = re.subn(r"(input +wire +rst_n)\n", r"\1,\n    output wire [10:0] late_set,\n    input  wire       late\n", text)
    assert n == k == 1
    open(top, "w").write(text)
    os.environ["FINE_TREE"] = tree
    os.environ["VERIFY_SRC"] = os.path.join(tree, "bench")
sys.path[:0] = [HERE] + [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../span")]
