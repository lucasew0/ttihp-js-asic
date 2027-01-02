"""Makes the folder in which one session works: its files and its prompt, and nothing else.

    python stage.py judge DIR ID ENTRY.json
    python stage.py checker DIR ID ENTRY.json JUDGE_DIR
    python stage.py programmer DIR ID TASK.md"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
NOT_JUDGE = ("bench.py", "BENCH.md", "PROMPT.md", "entry.json", "TASK.md", "__pycache__")       # all else that an author leaves belongs to the judge


def prompt(stage, d, name):
    text = open(os.path.join(HERE, "prompts", "common.md")).read() + "\n" + open(os.path.join(HERE, "prompts", stage + ".md")).read()
    with open(os.path.join(d, "PROMPT.md"), "w") as f:
        f.write(text.replace("{DIR}", d).replace("{ID}", name).replace("{STAGE}", stage))


def main(stage, d, name, *rest):
    d = os.path.abspath(d)
    os.makedirs(d)
    for f in ("bench.py", "BENCH.md"):
        shutil.copy(os.path.join(HERE, f), d)
    if stage == "programmer":
        sys.path.insert(0, HERE)
        import bench
        shutil.copy(rest[0], os.path.join(d, "TASK.md"))
        shutil.copy(bench.library(), os.path.join(d, "chip.so"))
        for f in ("docs", "examples"):
            shutil.copytree(os.path.join(ROOT, f), os.path.join(d, f))
        shutil.copytree(os.path.join(ROOT, "sw", "braavos"), os.path.join(d, "sw", "braavos"), ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy(rest[0], os.path.join(d, "entry.json"))
    if stage == "checker":
        shutil.copy(os.path.join(rest[1], "TASK.md"), d)
        os.makedirs(os.path.join(d, "judge"))
        shutil.copy(os.path.join(HERE, "bench.py"), os.path.join(d, "judge"))
        for f in sorted(set(os.listdir(rest[1])) - set(NOT_JUDGE)):
            s, t = os.path.join(rest[1], f), os.path.join(d, "judge", f)
            shutil.copytree(s, t, ignore=shutil.ignore_patterns("__pycache__")) if os.path.isdir(s) else shutil.copy(s, t)
    prompt(stage, d, name)


if __name__ == "__main__":
    main(*sys.argv[1:])
