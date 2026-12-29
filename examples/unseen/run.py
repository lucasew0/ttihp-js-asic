"""The program that somebody wrote for the Loft bus with nothing but our documentation, judged again (README.md here).

    python examples/unseen/run.py              4,000 exchanges with the peer of demos/1-spec-to-wire, 30 seconds
    python examples/unseen/run.py --second     480 requests from the second judge (needs Icarus Verilog, 2 minutes)"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "..", "..", "demos", "1-spec-to-wire")
sys.path[:0] = [HERE, os.path.join(DEMO, "..")]
spec = importlib.util.spec_from_file_location("loft", os.path.join(DEMO, "run.py"))
loft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loft)
import mine  # noqa: E402

loft.transfers = mine.transfers                 # their program instead of ours; peer, judge and chip stay the same

if "--second" in sys.argv:
    loft.second()
else:
    run, simulator = loft.build(loft.CHIP + [os.path.join(DEMO, f) for f in ("peer.v", "bench.v")])
    r = loft.Report(f"The Loft bus, a program written from the documentation alone ({simulator})")
    parts = loft.together([(loft.simulate, run, 1000, s) for s in (11, 12, 13, 14)])
    right, asked, answers = (sum(x[i] for x in parts) for i in range(3))
    for x in parts:
        for why in x[4][:3]:
            print("      ", why)
    r.line(right, asked, f"exchanges as the page wants them: {answers} answers, {asked - answers} silences")
    r.end()
