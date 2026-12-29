"""Assemble a program from the command line.

    python -m braavos program.bit              listing: address, word, what the chip will do
    python -m braavos program.byte NAME=5      the same for the byte-engine, with a constant
    python -m braavos program.bit --c          a C array for the host's firmware

A .bit file is for a bit-engine, a .byte file for the byte-engine. Run it from sw/, or with PYTHONPATH=sw."""

import sys

from . import bitasm, byteasm, spec


def main(args):
    names = [a for a in args if not a.startswith("--") and "=" not in a]
    if len(names) != 1 or not names[0].endswith((".bit", ".byte")):
        sys.exit(__doc__)
    consts = {k: int(v, 0) for k, v in (a.split("=", 1) for a in args if "=" in a)}
    text = open(names[0]).read()
    try:
        if names[0].endswith(".bit"):
            p = bitasm.assemble(text)
            words, labels = p.words, p.labels
            about = f"{len(words)} of {bitasm.STORE_WORDS} words. START = {p.start}, WRAP = {p.wrap_target << 8 | p.wrap:#06x}"
            show = [spec.disassemble_bit(w) for w in words]
        else:
            words, labels = byteasm.assemble(text, consts=consts)
            about, show = f"{len(words)} of 512 words", [spec.disassemble_byte(w, n) for n, w in enumerate(words)]
    except (bitasm.AsmError, byteasm.AsmError) as e:
        sys.exit(f"{names[0]}: {e}")
    if "--c" in args:
        print(f"/* {names[0]}: {about} */\nstatic const uint16_t program[{len(words)}] = {{")
        for i in range(0, len(words), 8):
            print("    " + " ".join(f"0x{w:04x}," for w in words[i:i + 8]))
        print("};")
        return
    at = {v: k for k, v in labels.items()}
    for n, w in enumerate(words):
        print(f"{n:3d}  {w:04x}  {at[n] + ':' if n in at else '':10s} {show[n]}")
    print(about)


if __name__ == "__main__":
    main(sys.argv[1:])
