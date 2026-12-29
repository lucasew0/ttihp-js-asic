"""Break the firmware on purpose, one rule at a time: the campaign has to notice every one.   python3 mutants.py [name...]"""
import sys
import tempfile

import campaign
import lib

M = {
    "bytes handed on before the canary was seen": ("        call canary             ; rule 2\n", "        ldi r1, 0\n"),
    "a refusal is not passed on": ("        call dsend\n        beq write6\n", "        call dsend\n        b write6\n"),
    "a refused byte is not asked for again": ("        ldi r1, 3\nwrite4:", "        ldi r1, 1\nwrite4:"),
    "journal not repeated": ("        ld r3, [r0+JOUR]\n        call say\n", "        ld r3, [r0+KEEP]\n        addi r3, r3, -2\n        ld r1, [r0+KEEP]\n        st r1, [r0+END]\n        call say\n"),
    "canary not asked after the journal was repeated": ("        jal r6, dstop\n        call canary\n        beq heal4\n", "        jal r6, dstop\n        b heal4\n"),
    "open write not repeated": ("        bne ropen1\n        ld r3, [r0+TS]\n", "        bne ropen1\n        ld r3, [r0+JEND]\n"),
    "a second failure at the end of a rescue": ("        ld r1, [r0+TRIES]\nropen0:", "        ldi r1, 1\nropen0:"),
    "a START or STOP inside an acknowledge": ("        beq mark                ; a START or a STOP inside", "        ; a START or a STOP inside"),
    "power never cut": ("        ldi r2, D_DARK ", "        ldi r2, D_STOP ;"),
    "bus lines not pulled low while the power is off": ("dark:   set l0=0 l1=0 l2=0", "dark:   set l0=1 l1=1 l2=0"),
    "only one power cycle": ("heal0:  ld r1, [r0+TRIES]\nheal2:", "heal0:  ldi r1, 1\nheal2:"),
    "no look at the device while idle": ("        st r1, [r0+IDLE]\n        call heal\n        b top\n", "        st r1, [r0+IDLE]\n        b top\n"),
    "newer write does not replace, but drops the older neighbour": ("        sub r1, r3\n        sub r1, r4\n        bne wend5\n", "        sub r1, r3\n        sub r1, r4\n        beq wend5\n"),
    "read goes on at the old register after a rescue": ("        ld r1, [r0+PTR]\n        addi r1, r1, 1\n        st r1, [r0+PTR]\n", ""),
}

# Leaving this check out changes nothing that the computer or the device can see: the next reading, or the next look at an
# idle device, asks for the canary anyway and starts the rescue again.
SPARE = "canary not asked after the journal was repeated"


def main():
    text, wires, missed = open(lib.CORE).read(), lib.chips.DEVICE_SIDE, 0
    for name, (old, new) in M.items():
        if sys.argv[1:] and not any(a in name for a in sys.argv[1:]):
            continue
        lib.chips.DEVICE_SIDE = wires.replace(old, new)
        assert text.count(old) + wires.count(old) == 1, name
        t = text.replace(old, new)
        with tempfile.NamedTemporaryFile("w", suffix=".asm") as f:
            f.write(t)
            f.flush()
            print("===", name, flush=True)
            try:
                bad = campaign.main(["random", "0", "12", "--core", f.name, "--stop", "--limit", "20000000"]) \
                    or campaign.main(["rewrite", "0", "8", "--core", f.name, "--stop", "--limit", "20000000"]) \
                    or campaign.main(["again", "0", "8", "--core", f.name, "--stop", "--limit", "20000000"])
            except RuntimeError as e:
                bad = [e]
                print("   does not even start:", str(e).strip()[:80])
            missed += not bad and name != SPARE
            print("    ->", "noticed" if bad else "changes nothing, as expected" if name == SPARE else "MISSED", flush=True)
    print("missed:", missed)
    return missed


if __name__ == "__main__":
    raise SystemExit(bool(main()))
