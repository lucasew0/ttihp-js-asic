"""Stage the experimental hybrid for the Tiny Tapeout action in a disposable CI checkout."""
import json
import shutil
from pathlib import Path

import yaml

src = Path("src")
config_path = src / "config.json"
config = json.loads(config_path.read_text())
# The four-SRAM 7 ns repair margin drove the eight-SRAM trial to 80.5%
# placement utilization before routing. Keep the 60 MHz clock and corner
# signoff intact while reserving wiring space during pre-route resizing.
config["PL_RESIZER_SETUP_SLACK_MARGIN"] = 3.5
# With a 0.20 ns hold margin the spread trial inserted 8153 hold buffers
# before the router had wire estimates. Repair again after global routing.
config["PL_RESIZER_HOLD_SLACK_MARGIN"] = 0.04
config["RUN_POST_GRT_RESIZER_TIMING"] = True
config["GRT_RESIZER_SETUP_SLACK_MARGIN"] = 0.5
config["GRT_RESIZER_HOLD_SLACK_MARGIN"] = 0.05
# Spread the two rows across the 1724.16 x 710.64 um tile. Each x coordinate
# preserves both the 0.48 um placement grid and 44.96 um power stripe pitch.
macros = {"u_core.u_code_sram_lo": 138.24, "u_core.u_code_sram_hi": 542.88,
          "u_be_sram": 947.52, "u_la_fuzz.u_la_sram": 1352.16}
macro = next(iter(config["MACROS"].values()))
macro["instances"] = {name: {"location": [x, 3.78], "orientation": "FS"}
                      for name, x in macros.items()}
compact = "RM_IHPSG13_1P_256x16_c2_bm_bist"
def compact_views(views):
    return [path.replace("512x16", "256x16") for path in views]

config["MACROS"][compact] = {
    "gds": compact_views(macro["gds"]),
    "lef": compact_views(macro["lef"]),
    "lib": {corner: compact_views(paths) for corner, paths in macro["lib"].items()},
    "instances": {
        f"u_symbols{bank}.ram": {"location": [x, 544.32], "orientation": "N"}
        for bank, x in enumerate(macros.values())
    },
}
config["PDN_MACRO_CONNECTIONS"] = [
    f"{name} VPWR VGND {rail} VSS!" for master in config["MACROS"].values()
    for name in master["instances"]
    for rail in ("VDD!", "VDDARRAY!")
]
config_path.write_text(json.dumps(config, indent=2))
info = yaml.safe_load(Path("info.yaml").read_text())
project = info["project"]
project["top_module"] = "tt_um_lucasew0_braavos_v02"
sources = ["braavos_byte_engine.v", "braavos_crc.v", "braavos_fifo.v", "braavos_host_spi.v", "sram_bb.v"]
for path in sorted(Path("v02/rtl").glob("*.v*")):
    shutil.copyfile(path, src / path.name)
    if path.suffix == ".v":
        sources.append(path.name)
project["source_files"] = sources
Path("info.yaml").write_text(yaml.safe_dump(info, sort_keys=False))
