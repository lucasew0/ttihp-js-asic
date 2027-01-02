"""Not a test: measures the chip's own times with mytest's peripheral and notes them. python bench.py margins.py solution.py --notes"""
from mytest import *
import mytest


def measure(kind):
    async def run(w):
        r, p = w.rng, Peripheral(w, "mix")
        for _ in range(5):
            c = random_command(r)
            f = r.choice([None, "answer", "end"]) if kind else None
            start, n = w.now, len(p.log)
            await p.command(*c, fault=f)
            w.note(f"M command {w.now - start:.0f}")
            for tf, tr, s in p.log[n:]:
                ups = [t for t, v in w.edges("nWAIT", 0) if v and tf < t <= tr]
                downs = [t for t, v in w.edges("nWAIT", 0) if not v and start < t < tf]
                if ups:
                    w.note(f"M answer_to_rise {tr - ups[-1]:.1f}")
                else:
                    w.note(f"M timeout {tr - tf:.1f}")
                if downs:
                    w.note(f"M end_to_next {tf - downs[-1]:.1f}")
                if c[0].startswith("write"):
                    last = max(t for a in AD + ["nWRITE"] for t, v in w.chip_drives(a, 0) if t <= tf)
                    w.note(f"M setup {tf - last:.1f}")
            if f is None and c[0].startswith("write"):
                w.note(f"M release {max(t for a in AD for t, v in w.chip_drives(a, 0)) - w.edges('nWAIT', 0)[-1][0]:.1f}")
            w.drive("nWAIT", 0)
    return run


async def longest(w):
    p = Peripheral(w, "slow")
    for c in (("write_data", [0xA5] * 16), ("read_data", 16)):
        start = w.now
        await p.command(*c)
        w.note(f"M longest {w.now - start:.0f}")


SCENARIOS = {"good": (measure(0), 80_000), "stuck": (measure(1), 80_000), "longest": (longest, 30_000)}
