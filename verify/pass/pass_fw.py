"""pass.py, under a name that can be imported (``pass`` is a Python keyword)."""

import importlib.util
import os

_spec = importlib.util.spec_from_file_location("_pass_firmware", os.path.join(os.path.dirname(__file__), "pass.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
