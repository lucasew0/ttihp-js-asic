"""Stage the experimental hybrid for the Tiny Tapeout action in a disposable CI checkout."""
import json
import shutil
from pathlib import Path

import yaml

src = Path("src")
config_path = src / "config.json"
config = json.loads(config_path.read_text())
macros = {"u_core.u_code_sram_lo": 3.36, "u_core.u_code_sram_hi": 273.12,
          "u_be_sram": 542.88, "u_la_fuzz.u_la_sram": 812.64}
macro = next(iter(config["MACROS"].values()))
macro["instances"] = {name: {"location": [x, 3.78], "orientation": "FS"}
                      for name, x in macros.items()}
for bank, x in enumerate(macros.values()):
    macro["instances"][f"u_symbols{bank}.ram"] = {
        "location": [x, 396.90], "orientation": "N"
    }
config["PDN_MACRO_CONNECTIONS"] = [
    f"{name} VPWR VGND {rail} VSS!" for name in macro["instances"]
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
