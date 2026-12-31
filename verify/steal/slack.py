"""python verify/steal/slack.py [--host] [--only NAME]: how much time can be taken from the byte-engine before our programs break?

Every request it makes for the bus is refused for L clocks (test/tb.v, +steal_hold), so an instruction takes 5 + L clocks
or more. The largest L at which a test of test/ still passes is found by doubling and halving, and the L above it is seen to fail.
With --host one clock is taken from the first request after every so many clocks. A real host needs 64 or more for a word
(SCK = clk / 4), 128 when it reads. +steal_from and +steal_to narrow it down to some instructions.
Build the simulation first (make in test/)."""

import argparse
import multiprocessing
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as xml

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
from lib.needs import needs  # noqa: E402

TEST = os.environ.get("TEST_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "test")
# the tests in which the byte-engine works while the wires do
TESTS = {"test": ["test_dual_plane_echo", "test_crc_read_after_last_bit"],
         "test_can": ["test_can_listen", "test_can_node_acknowledges", "test_can_node_emulates_an_ecu"],
         "test_eth10": ["test_eth_listen", "test_eth_send", "test_eth_arp_station"],
         "test_usb_ls": ["test_usb_listen", "test_usb_device_enumerates", "test_usb_device_error_handling"],
         "test_jtag": ["test_jtag_listen", "test_jtag_target", "test_jtag_probe"],
         "test_swd": ["test_swd_listen", "test_swd_target", "test_swd_probe"],
         "test_ps2": ["test_ps2_keyboard"]}
TOP = 1024


def compiled():
    """The simulation of test/"""
    return needs(os.path.join(TEST, "sim_build/rtl/sim.vvp"), "the simulation of test/: run make there first")


def passes(module, test, hold, every=0):
    """(passed, failed) among the tests whose name starts with `test`"""
    import cocotb_tools.config as c
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, COCOTB_TEST_MODULES=module, COCOTB_TEST_FILTER=f"{test}(/|$)", COCOTB_TOPLEVEL="tb",
                   TOPLEVEL_LANG="verilog", COCOTB_RESULTS_FILE=os.path.join(d, "r.xml"), PYTHONPATH=TEST, COCOTB_LOG_LEVEL="ERROR",
                   GPI_USERS=f"{c.find_libpython.find_libpython()};{c.pygpi_entry_point()}", PYGPI_PYTHON_BIN=sys.executable)
        env.pop("COCOTB_TESTCASE", None)
        try:
            r = subprocess.run(["vvp", "-m", str(c.lib_name_path("vpi", "icarus")), compiled(), "-none", f"+steal_hold={hold}",
                                f"+steal_every={every}"], cwd=TEST, env=env, capture_output=True, text=True, timeout=400)
        except subprocess.TimeoutExpired:
            return 0, 1                                 # nothing passes that hangs
        cases = xml.parse(env["COCOTB_RESULTS_FILE"]).getroot().iter("testcase") if os.path.exists(env["COCOTB_RESULTS_FILE"]) else ()
        cases = list(cases)
        assert cases, r.stdout[-1500:] + r.stderr[-1500:]
        bad = sum(x.find("failure") is not None or x.find("error") is not None for x in cases)
        return len(cases) - bad, bad


def search(job):
    module, test, host = job
    if host:
        for every in (71, 64, 61, 59, 47, 32, 23, 16, 11, 8):       # the odd ones move the moments about
            if passes(module, test, 1, every)[1]:
                return test, f"breaks when a clock is taken after every {every}"
        return test, "holds when a clock is taken after every 8"
    ok, bad = -1, None
    at = 0
    while bad is None and ok < TOP:
        if passes(module, test, at)[1]:
            bad = at
        else:
            ok, at = at, max(1, at * 2)
    while bad is not None and bad - ok > 1:
        mid = (ok + bad) // 2
        if passes(module, test, mid)[1]:
            bad = mid
        else:
            ok = mid
    return test, (ok, bad)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--host", action="store_true")
    a.add_argument("--only", default="")
    a = a.parse_args()
    jobs = [(m, t, a.host) for m, ts in TESTS.items() for t in ts if a.only in t]
    with multiprocessing.Pool(4) as p:
        for name, found in p.imap_unordered(search, jobs, chunksize=1):
            print(name, found, flush=True)
