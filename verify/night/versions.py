"""The other finished versions, each with its own tests and new random values every time (see salt/)."""

import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.environ.get("NIGHT_VERSIONS", os.path.join(os.path.dirname(REPO), "versions"))
OLD = "test test_can test_eth10 test_jtag test_swd test_ps2 test_usb_ls".split()
SUITES = {
    "merged": (os.path.join(REPO, "test"), OLD + ["test_stuffing"]),
    "half": ("half/test", OLD + ["test_stuffing", "test_half", "test_half_in", "test_slow_divider"]),
    # learner, guards, late flag and fetch ahead on half: the combined chip
    "flgt": ("flgt/test", OLD + ["test_stuffing", "test_half", "test_half_in", "test_learn", "test_guard", "test_slow_divider"]),
    # the second combined chip: undo, twins, checksums and lookups instead of the learner
    "undotwins": ("undotwins/test", OLD + ["test_stuffing", "test_half", "test_half_in", "test_guard", "test_slow_divider", "test_parts"]),
    # the same with its restart faults repaired: 26efc2d, the team's pick among our chips since Dec 31
    "margin": ("margin/test", OLD + ["test_stuffing", "test_half", "test_half_in", "test_guard", "test_slow_divider", "test_parts",
                                     "test_nottoday"]),
}
if os.path.exists(os.path.join(ROOT, "suites.json")):       # more versions: {name: [directory of its tests, [modules]]}
    SUITES |= json.load(open(os.path.join(ROOT, "suites.json")))
SUITES = {k: v for k, v in SUITES.items() if os.path.isdir(os.path.join(ROOT, v[0]))}
SUITES = {k: v for k, v in SUITES.items() if k not in os.environ.get("NIGHT_PAUSED", "").split(",")}
# one module of each version in turn
LIST = [f"{v}/{SUITES[v][1][i]}" for i in range(30) for v in SUITES if i < len(SUITES[v][1])]


def command(name, seed):
    version, module = name.split("/")
    module, _, only = module.partition(":")             # module:part of a test's name, for suites that take too long
    cwd = os.path.join(ROOT, SUITES[version][0])
    salt = "" if int(seed) == 0 else str(seed)          # seed 0: the suite exactly as written
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "salt")
    env = dict(os.environ, PWD=os.path.realpath(cwd), NIGHT_SALT=salt, COCOTB_RANDOM_SEED=str(int(seed) + 1), PYTHONPATH=here)
    b = f"night_{module}"
    return ["make", "-s", f"SIM_BUILD=sim_{b}", f"COCOTB_RESULTS_FILE={b}.xml", f"COCOTB_TEST_MODULES={module}", "WAVES=0", f"LINES={REPO}/test",
            *([f"COCOTB_TEST_FILTER={only}"] if only else [])], env, cwd
