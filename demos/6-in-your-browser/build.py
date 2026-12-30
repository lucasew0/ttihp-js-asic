"""Makes index.html: the chip's Verilog as WebAssembly, the firmware as the Python assemblers make it, and page.html around them.

    python demos/6-in-your-browser/build.py             needs Verilator 5 and Emscripten (tried with 5.020 and 4.0.9)
    python demos/6-in-your-browser/build.py --page      only the page again, with the chip.wasm of the last build

index.html needs neither: open it in a browser. run.py compares what is in it with the Python programs and the native simulation."""

import base64
import concurrent.futures
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../../verify/teach", "../../verify/cable")]
from common import CHIP, WORK  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

OUT = os.path.join(WORK, "browser")
CABLE = os.path.join(HERE, "../../verify/cable/cable.v")
PARTS = "page.html", "rules.js", "chip.js", "page.js"
EXPORTS = "one_make one_drop one_edge two_make two_drop two_wires two_power two_run two_out malloc free".split()


def run(*a, **k):
    r = subprocess.run(a, capture_output=True, text=True, **k)
    if r.returncode:
        sys.exit(" ".join(a)[:300] + "\n" + r.stderr[-3000:])
    return r.stdout.strip()


def compile_chip():
    os.makedirs(OUT, exist_ok=True)
    for name, top, files in ("one", "tt_um_lucasew0_braavos", CHIP), ("two", "cable_top", [*CHIP, CABLE]):
        run("verilator", "--cc", "-O3", "--x-assign", "fast", "--x-initial", "fast", "--no-timing", "-Wno-fatal", "-Wno-lint", "-Wno-TIMESCALEMOD",
            "-Mdir", os.path.join(OUT, name), "--prefix", "V" + name, "--top-module", top, *files)
    include = os.path.join(run("verilator", "--getenv", "VERILATOR_ROOT") or "/usr/share/verilator", "include")
    flags = ["-O2", "-fno-exceptions", "-DVL_IGNORE_UNKNOWN_ARCH", "-I" + include, "-I" + include + "/vltstd", *["-I" + os.path.join(OUT, d) for d in ("one", "two")]]
    sources = [os.path.join(HERE, "chip.cpp"), *[os.path.join(include, f) for f in ("verilated.cpp", "verilated_threads.cpp")],
               *sorted(glob.glob(OUT + "/one/*.cpp") + glob.glob(OUT + "/two/*.cpp"))]
    objects = [os.path.join(OUT, f"{i}.o") for i in range(len(sources))]
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        list(pool.map(lambda so: run("emcc", "-c", *flags, so[0], "-o", so[1]), zip(sources, objects)))
    run("emcc", "-O2", *objects, "-o", os.path.join(OUT, "chip.js"), "-sMODULARIZE", "-sEXPORT_NAME=BraavosChip", "-sENVIRONMENT=web,node", "-sALLOW_MEMORY_GROWTH",
        "-sFILESYSTEM=0", "-sEXPORTED_FUNCTIONS=" + ",".join("_" + e for e in EXPORTS), "-sEXPORTED_RUNTIME_METHODS=HEAPU32")


def firmware():
    """What the page loads into the chips, as the Python programs of the other demos make it"""
    import teach
    from cable import SLOWEST, image
    code, names, _ = teach.image()
    cable = [image(role) for role in (0, 1)]
    demo = os.path.join(HERE, "../1-spec-to-wire")
    return dict(teach=dict(ram=code, good=names["GOOD"], ear=assemble(teach.EAR).words, pull=assemble("pull").words[0]),
                cable=dict(ram=[c[0] for c in cable], bits=cable[0][1], slowest=SLOWEST),
                loft=dict(bit=open(os.path.join(demo, "loft.bit")).read(), byte=open(os.path.join(demo, "loft.byte")).read()))


def page():
    html, rules, chip, script = (open(os.path.join(HERE, f), encoding="utf-8").read() for f in PARTS)
    wasm = base64.b64encode(open(os.path.join(OUT, "chip.wasm"), "rb").read()).decode()
    loader = open(os.path.join(OUT, "chip.js"), encoding="utf-8").read()
    data = f"const FIRMWARE = {json.dumps(firmware(), separators=(',', ':'))};\nconst CHIP_WASM = \"{wasm}\";\n"
    for mark, text in ("DATA", loader + "\n" + data), ("RULES", rules), ("CHIP", chip), ("PAGE", script):
        assert html.count(f"/*{mark}*/") == 1 and "</script" not in text, mark
        html = html.replace(f"/*{mark}*/", text)
    with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    print(f"index.html: {len(html) / 1e6:.2f} MB, the chip is {len(wasm) * 3 / 4e6:.2f} MB of it")


if __name__ == "__main__":
    if "--page" not in sys.argv:
        compile_chip()
    page()
