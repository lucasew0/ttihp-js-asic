"""A per-lane input spike filter is not in our chip. These tests make a copy of it with the patch and work on that.

Verilator has no time between two clocks, and the filter works clock by clock, so there is no outside-time bench here.
But the filtered input `lin` is inside the engine. So the copy also exposes engine 0's `lin` on a new top output
`lin0`, which the clock-accurate test reads and compares against model.py."""

import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../..")

if "STEADY_TREE" not in os.environ:
    tree = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tree)
    for d in ("src", "sw", "test", "docs"):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(tree, d),
                        ignore=shutil.ignore_patterns("__pycache__", "sim_build"))
    subprocess.run(["git", "apply", "--unsafe-paths", "--directory=" + tree,
                    os.path.join(HERE, "steady.patch")], cwd=tree, check=True)

    # Expose engine 0's filtered input lin on a new top output lin0, for the clock-accurate test.
    eng = os.path.join(tree, "src/braavos_bit_engine.v")
    t = open(eng).read()
    t, a = re.subn(r"(    output wire        tx_space\n)\);",
                   r"\1    , output wire [3:0]  lin_o\n);", t)
    t, b = re.subn(r"(  wire \[3:0\] lin = lin_raw \^ l_invi;\n)",
                   r"\1  assign lin_o = lin;\n", t)
    assert a == 1 and b == 1, (a, b)
    open(eng, "w").write(t)

    proj = os.path.join(tree, "src/project.v")
    t = open(proj).read()
    t, a = re.subn(r"(    input  wire       rst_n\n)\)",
                   r"\1    , output wire [3:0] lin0\n)", t)
    t, b = re.subn(r"(  wire \[3:0\]  e_lin   \[0:3\];\n)",
                   r"\1  wire [3:0]  e_lin_dbg [0:3];\n", t)
    t, c = re.subn(r"(\.tx_space\(e_txs\[ge\])(\)\n      \);)",
                   r"\1), .lin_o(e_lin_dbg[ge]\2", t)
    t, d = re.subn(r"(\.lin_o\(e_lin_dbg\[ge\]\)\n      \);\n    end\n  endgenerate\n)",
                   r"\1  assign lin0 = e_lin_dbg[0];\n", t)
    assert a == b == c == d == 1, (a, b, c, d)
    open(proj, "w").write(t)

    os.environ["STEADY_TREE"] = tree
    os.environ["VERIFY_SRC"] = os.path.join(tree, "src")

sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]
