"""Seeded transaction-level oracle evaluated against the standalone synthesizable RTL."""
import random
import subprocess
import tempfile
from pathlib import Path

RTL = Path(__file__).resolve().parents[1] / "rtl" / "braavos_pair.v"


def vectors():
    rng = random.Random(31027)
    for window in (0, 1, 7, 255):
        for gap in (1, window + 1, window + 2):
            for first_tid in (0, 1):
                for failure in ("none", "data", "order", "missing"):
                    samples = [(0, 0)] * (gap + 8)
                    value = rng.randrange(65536)
                    samples[0] = (1 << first_tid, value)
                    if failure != "missing":
                        peer = first_tid if failure == "order" else 1 - first_tid
                        samples[gap] = (1 << peer, value ^ (failure == "data"))
                    # Independent oracle uses absolute event times and transaction fields.
                    timeout = failure == "missing" or gap > window + 1
                    verdict = 3 if timeout else {"data": 1, "order": 2, "none": 0}[failure]
                    result_at = window + 1 if timeout else gap
                    if len(samples) <= result_at:
                        samples.extend([(0, 0)] * (result_at + 2 - len(samples)))
                    yield window, samples, verdict, result_at, value


def main():
    lines = []
    trials = 0
    for window, samples, verdict, result_at, first in vectors():
        trials += 1
        lines.append(f"cfg=1; setting=16'h{window*256+1:04x}; tick; cfg=0;")
        for t, (event, word) in enumerate(samples):
            fault = verdict if t >= result_at else 0
            matches = int(t >= result_at and verdict == 0)
            lines.append(f"ev={event}; word={word}; tick; if(status[1:0]!={fault} || count!={matches} || a!={first}) $fatal;")
    body = "\n".join(lines)
    tb = """module tb;
reg clk=0,rst=0,cfg=0; reg [15:0] setting=0,word=0; reg [1:0] ev=0;
wire en; wire [15:0] status,count,a,b;
braavos_pair dut(clk,rst,cfg,setting,ev,word,en,status,count,a,b);
task tick; begin #1;clk=1;#1;clk=0;#1; end endtask
initial begin rst=1;tick;rst=0;
""" + body.replace("!=", "!==") + "\n$finish;end endmodule"
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "tb.v"
        path.write_text(tb)
        def simulate(source):
            subprocess.run(["iverilog", "-g2012", "-o", "sim", str(source), str(path)], cwd=work, check=True)
            return subprocess.run(["vvp", "sim"], cwd=work, capture_output=True, text=True)

        original = simulate(RTL)
        if original.returncode:
            raise RuntimeError(original.stdout + original.stderr)
        mutations = {
            "ignore data mismatch": ("event_word != first_word", "1'b0"),
            "accept repeated producer": ("event_valid[1] == first_tid", "1'b0"),
            "expire a clock late": ("age == window", "age > window"),
        }
        for name, (before, after) in mutations.items():
            rtl = RTL.read_text()
            assert rtl.count(before) == 1
            mutant = Path(work) / "mutant.v"
            mutant.write_text(rtl.replace(before, after))
            result = simulate(mutant)
            if result.returncode == 0 or "FATAL" not in result.stdout.upper():
                raise AssertionError(f"Expected a behavioral counterexample for {name}: {result.stdout}")
            print(f"Mutation detected: {name}")
    print(f"{trials} timing and ordering trials passed")


if __name__ == "__main__":
    main()
