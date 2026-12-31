"""Some checks need other people's programs, which are not copied here. Whoever hasn't got them reads one line that says how to get them: a test is
skipped with it, a script stops with it."""

import multiprocessing
import os
import sys

CORES = "other people's cores: run cores/fetch.sh first"
HERE = os.path.dirname(os.path.abspath(__file__))
IP = os.path.join(HERE, "../cores/ip")


def ours(root):
    """Every file under `root`, without what has been fetched or built. Without git, because somebody may have only the files"""
    for folder, inside, files in os.walk(root):
        inside[:] = sorted(d for d in inside if d not in ("ip", "kernel", "download", "sim_build", "runs", "node_modules") and d[0] not in "._")
        yield from (os.path.relpath(os.path.join(folder, f), root) for f in sorted(files))


class Missing(Exception):
    pass


def _one_line(kind, error, trace, usual=sys.excepthook):
    if issubclass(kind, Missing):
        print(error, file=sys.stderr)
    else:
        usual(kind, error, trace)


sys.excepthook = _one_line


def needs(path, what):
    """`path`, if it is there"""
    if os.path.exists(path):
        return path
    text = f"This needs {what}"
    # A pool of processes waits for ever for one that ended with pytest's own exception, so there the ordinary one is raised
    if "pytest" in "/".join(sys.argv[0].split("/")[-2:]) and "pytest" in sys.modules and multiprocessing.parent_process() is None:
        sys.modules["pytest"].skip(text, allow_module_level=True)
    raise Missing(text)
