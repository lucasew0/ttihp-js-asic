"""
Run the SPI checker on pin traces captured from real RTL (nandland SPI_Master),
then repeat on deliberately broken copies of the RTL (mutants).

Needs Icarus Verilog (`iverilog`, `vvp`). From the repository root:

    python rtl_check/run_check.py --rtl path/to/SPI_Master.v

The script does not ship SPI_Master.v; get it from github.com/nandland/spi-master.
For each variant and each SPI mode it sends a few bytes, captures one pin sample
per system clock (tb_trace.v adds a CS signal and a peripheral model on MISO),
runs `SpiChecker`, and compares the decoded words with the bytes that were sent.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from protocols.common import run_checker                      # noqa: E402
from protocols.spi.checker import SpiChecker, SpiConfig       # noqa: E402

BYTES = [(0xA5, 0xBA), (0x01, 0x80), (0x80, 0x01), (0x00, 0xFF), (0xFF, 0x00)]

# name -> list of (old text, new text) applied to the RTL source
MUTANTS = {
    "original (no bug)": [],
    "MOSI shifts on the sample edge": [(
        "else if ((r_Leading_Edge & w_CPHA) | (r_Trailing_Edge & ~w_CPHA))",
        "else if ((r_Leading_Edge & ~w_CPHA) | (r_Trailing_Edge & w_CPHA))")],
    "15 clock edges instead of 16": [("r_SPI_Clk_Edges <= 16;", "r_SPI_Clk_Edges <= 15;")],
    "MOSI sent LSB first": [
        ("o_SPI_MOSI     <= r_TX_Byte[r_TX_Bit_Count];",
         "o_SPI_MOSI     <= r_TX_Byte[7 - r_TX_Bit_Count];"),
        ("o_SPI_MOSI     <= r_TX_Byte[3'b111];", "o_SPI_MOSI     <= r_TX_Byte[0];")],
}


def capture(rtl: Path, mode: int, tx: int, rx: int, workdir: Path):
    exe = workdir / "sim"
    subprocess.run(["iverilog", "-g2012", f"-Ptb.MODE={mode}", f"-Ptb.BYTE_MOSI=8'h{tx:02X}",
                    f"-Ptb.BYTE_MISO=8'h{rx:02X}", "-o", str(exe),
                    str(ROOT / "rtl_check" / "tb_trace.v"), str(rtl)], check=True)
    out = subprocess.run(["vvp", str(exe)], check=True, capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        if line.startswith("T "):
            _, _, sclk, cs, mosi, miso = line.split()
            rows.append({"sclk": sclk, "cs": cs, "mosi": mosi, "miso": miso})
    return rows[1:]                                           # cycle 0 is before reset ends


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtl", required=True, type=Path, help="path to SPI_Master.v")
    args = ap.parse_args()
    source = args.rtl.read_text()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, edits in MUTANTS.items():
            text = source
            for old, new in edits:
                if old not in text:
                    print(f"cannot apply mutant '{name}': text not found in the RTL")
                    return 1
                text = text.replace(old, new)
            rtl = work / "SPI_Master.v"
            rtl.write_text(text)
            print(f"\n=== {name} ===")
            for mode in range(4):
                rules, wrong = set(), 0
                for tx, rx in BYTES:
                    chk = run_checker(SpiChecker(SpiConfig(mode=mode)), capture(rtl, mode, tx, rx, work))
                    rules |= chk.rules_hit()
                    t = chk.transactions[0] if chk.transactions else None
                    if not t or t.mosi_words != [tx] or t.miso_words != [rx]:
                        wrong += 1
                print(f"  mode {mode}: wire-level rules fired: {sorted(rules) or 'none'}; "
                      f"words decoded wrongly in {wrong}/{len(BYTES)} transfers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
