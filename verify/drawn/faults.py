"""Does each judge notice a small fault in a program on the chip? Takes the first program of each protocol, plants one fault, and expects the judge to refuse it.

    python faults.py [ID ...]        5 runs of each scenario

The devices in results/ID/wrong/ show the same for devices written in Python; here it is the chip itself that errs. We chose the faults after the programs had been judged.
Only one was chosen again: our first one for adat made a cell 0.08 % too short, which its page allows, and the judge rightly let it pass."""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench  # noqa: E402

# file, text, text with the fault, what it does
FAULTS = {
    "adat": ("solution.py", "DIV, FRACTION = 4, 226", "DIV, FRACTION = 4, 224", "a cell is 0.16 % too short; 0.1 % is allowed"),
    "epp": ("control.bit", "ld x 219", "ld x 190", "gives up after 9.5 us instead of 11"),
    "floppy-sa800": ("program.byte", "ldi  r5, 10             ; the index pulse", "ldi  r5, 30             ; the index pulse", "the index pulse lasts 2.30 ms instead of 1.66; 2.2 is allowed"),
    "modbus-rtu": ("server.byte", "        cmpi r5, 0\n        bne  init\n", "", "a wrong parity bit is ignored"),
    "n64-joybus": ("joybus.bit", "stop:   nop [6]", "stop:   nop [3]", "the last pulse of an answer is 1.4 us long instead of 2"),
    "opentherm": ("master.byte", "PAUSE   = 20", "PAUSE   = 19", "the pause between two exchanges is 97 ms instead of 102"),
    "psx-pad": ("solution.py", "nop [6]                 ; the last bit stays", "nop                     ; the last bit stays", "the last bit of a byte goes 0.85 us after the rise of the clock instead of 2.05"),
    "sent": ("sent.byte", "cmpi r2, 16", "cmpi r2, 15", "a pulse of 27 ticks is refused"),
    "sgpio": ("solution.py", "div=77", "div=74", "the clock has a period of 9.87 us instead of 10.27"),
    "sht1x": ("engine0.bit", "ld x 11 ", "ld x 7 ", "8 clocks reset the connection instead of 12"),
    "ti-link": ("calc.byte", "LIMIT = 92", "LIMIT = 105", "gives up after 114.7 ms instead of 100.5"),
    "wmbus-t1": ("frame.byte", "ldi  r2, 16\n        b    block", "ldi  r2, 15\n        b    block", "the second block has 15 bytes instead of 16"),
}
# This one the judge let pass: in its 40 runs the head never went to the last track. results/floppy-sa800/added/ has a test for it, made afterwards and counted apart
ADDED = {
    "floppy-sa800": ("program.byte", "cmpi r3, 76", "cmpi r3, 75", "the head stops one track too early", "added/last_track.py"),
}


def main():
    missed = 0
    names = sys.argv[1:] or list(FAULTS)
    for name, (file, right, wrong, what, *judge) in [(n, FAULTS[n]) for n in names] + [(n, ADDED[n]) for n in names if n in ADDED]:
        d = os.path.join(HERE, "results", name)
        with tempfile.TemporaryDirectory() as tmp:
            t = os.path.join(tmp, "try")
            shutil.copytree(os.path.join(d, "try1"), t)
            text = open(os.path.join(t, file)).read()
            assert right in text, name
            open(os.path.join(t, file), "w").write(text.replace(right, wrong))
            res = bench.trial(os.path.join(d, *(judge or ["judge.py"])), os.path.join(t, "solution.py"), runs=5, seed="faults", jobs=os.cpu_count())
        bad = [r for r in res if r[2]]
        missed += not bad
        print(f"{name:14} {what}: {'refused' if bad else 'NOT NOTICED'}, {len(bad)} of {len(res)} runs wrong." + (f" {bad[0][0]}: {str(bad[0][2][0])[:150]}" if bad else ""), flush=True)
    sys.exit(missed)


if __name__ == "__main__":
    main()
