"""Does everything that we tell others to run really run?

  python stranger/stranger.py list                      every command in our README files and at the top of our scripts, as it will be typed
  python stranger/stranger.py run [WORD] [-l SECONDS]   types each one (that contains WORD) in a fresh copy of what git knows, without other people's programs

A command may do its work, or go on with it until the time is up, or say in one line what it needs. It may not break down, and it may not end well without
having done anything. Whether what it says is good news is for the reader: the last line of each one is shown. Tests by hand never show this: they run where everything has long been fetched and built."""

import argparse
import concurrent.futures
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.normpath(os.path.join(HERE, ".."))
sys.path[:0] = [VERIFY]

from lib.needs import ours  # noqa: E402

COMMAND = re.compile(r"(?:[A-Z_0-9]+=\S+ )*python3? (?:-m )?[\w./]+[^`\"\n,;()]*|(?:[A-Z_0-9]+=\S+ )+make\b")
# What a stranger puts in for our capitals. The rest stands for a file that only he has
WORDS = {"--src DIR": "--src ../src", "VERIFY_SRC=DIR": "VERIFY_SRC=../src", "SEED": "a", "FROM TO": "0 1", "FROM": "0", "TO": "1", "FIRST": "0", "COUNT": "2", "LAST": "1", "NUMBER": "1", "N": "2", "S": "a", "SPEED": "normal", "MINUTES": "1", "SHORTEST": "40",
         "LONGEST": "150", "KIND": "moment", "IDEA": "", "FILE.json": "stranger.json", "FILE.png": "stranger.png", "FILE.npz": "stranger.npz", "FILE": "stranger.txt", "SUBJECT": "driver",
         "SCRIPT ARGUMENTS": "typist/moment.py a 0 1", "DIRECTORY": "crowd", "DIR": "crowd"}
THEIRS = re.compile(r"\b(OLD|NEW|NETLIST|CELLS|PROGRAM|OTHER_SRC|SRC|FOLDER|WORK|RUN)\b|=file\b|=directory\b|=n\b|\.\.\.")
ONE = threading.Lock()                                         # make has one folder for its simulation
FETCHES = "exam/dice.py", "stranger/stranger.py"                # one asks a weather service, the other would call itself


def texts(root):
    """(file, text in which commands stand)"""
    for name in sorted((n for n in ours(root) if n.endswith((".md", ".py"))), key=lambda n: (not n.endswith(".md"), n.count("/"), n)):
        p = os.path.join(root, name)
        s = open(p).read()
        if p.endswith(".md"):
            yield name, "\n".join(re.findall(r"`([^`\n]+)`", s) + [x for x in s.splitlines() if x.startswith("    ")])
        else:
            m = re.match(r'\s*(?:#.*\n)*r?"""(.*?)"""', s, re.S)
            yield name, m[1] if m else ""


def typed(command):
    """`command` as a stranger types it: no words of explanation, nothing optional, the first of several possibilities, one round instead of forty"""
    c = re.split(r"\s{2,}|: | #|(?<=[a-z\]])\. ", command.strip())[0]
    c = re.sub(r"\s*\[.*?(\]|$)", "", c)
    if THEIRS.search(c):
        return None
    c = re.sub(r"([\w.]+)\|\S+", r"\1", c)
    for a, b in WORDS.items():
        c = re.sub(rf"(?<![\w.-]){re.escape(a)}(?![\w.])", b, c)
    return re.sub(r" 0 (?:[2-9]|\d\d+)\b", " 0 1", c).rstrip(" .:")


def commands(root=VERIFY):
    """{(folder to stand in, command): the file that names it}"""
    out = {}
    for name, text in texts(root):
        for c in COMMAND.findall(text):
            c = typed(c)
            if not c or any(f in c for f in FETCHES):
                continue
            script = re.search(r"python3? ([\w./]+\.py)", c)
            at = "test" if c.endswith(" make") else "verify"
            if script and script[1].startswith("verify/"):
                at = "."
            elif script and "/" not in script[1] and "/" in name:
                at = "verify/" + os.path.dirname(name)
            out.setdefault((at, c), name)
    return out


def target(at, command, root):
    """The files one of which must exist for this command"""
    if at == "test":
        return [os.path.join(root, *re.search("PYTHONPATH=\\.\\./(\\S+)", command)[1].split("/"), re.search(r"MODULES=(\w+)", command)[1] + ".py")]
    m = re.search(r"python3? (-m )?([\w./]+)", command)
    if m[1] and m[2] == "pytest":
        return [os.path.join(root, at, w) for w in command.split("pytest")[1].split() if re.fullmatch(r"[a-z]\w*(/\w+\.py)?", w)][:1]
    return [os.path.join(root, at, m[2], "__main__.py"), os.path.join(root, at, m[2] + ".py")] if m[1] else [os.path.join(root, at, m[2])]


def verdict(code, text):
    """`code`: None if it was still at work"""
    lines = text.strip().splitlines() or [""]
    if re.fullmatch(r"(?:Skipped: )?This needs .*", lines[-1]) and "Traceback" not in text:
        return "needs"
    if "Traceback" in text or code not in (0, None) or re.search(r"^\S+\.py \S*[FE]", text, re.M) or re.search(r"FAIL=[1-9]", text):
        return "broken"
    if re.search(r"=+ \d+ skipped in", lines[-1]):
        return "needs" if "fetch.sh" in text or "eeds" in text else "nothing"
    return "at work" if code is None else "nothing" if not text.strip() else "fine"


def run(root, at, command, limit):
    if at == "test":
        with ONE:
            return typed_in(root, at, command, limit)
    return typed_in(root, at, command, limit)


def typed_in(root, at, command, limit):
    env = {k: v for k, v in os.environ.items() if k not in ("VERIFY_SRC", "PYTHONPATH", "PYTEST_CURRENT_TEST")} | dict(PYTHONDONTWRITEBYTECODE="1", PYTEST_ADDOPTS="-rs -p no:cacheprovider")
    p = subprocess.Popen(["bash", "-c", command], cwd=os.path.join(root, at), env=env, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace")
    try:
        text, code = p.communicate(timeout=limit)[0], p.returncode
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        text, code = p.communicate()[0], None
    return verdict(code, text), text


def fresh(folder):
    """Only what git knows, as it is now, so a file that somebody forgot to add is missing. And no repository, as if it came in a zip file"""
    root = os.path.join(VERIFY, "..")
    if os.path.exists(os.path.join(root, ".git")):
        names = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout
    else:
        names = "\0".join(ours(root)).encode()
    tar = subprocess.run(["tar", "c", "--null", "-T", "-"], cwd=root, input=names, check=True, capture_output=True).stdout
    subprocess.run(["tar", "x", "-C", folder], input=tar, check=True)
    return folder


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["list", "run"])
    a.add_argument("word", nargs="?", default="")
    a.add_argument("-l", type=float, default=60)
    a = a.parse_args()
    if a.what == "list":
        for (at, c), name in commands().items():
            print(f"{name:28} {at + ':' if at != 'verify' else ''} {c}")
        sys.exit()
    with tempfile.TemporaryDirectory() as d, concurrent.futures.ThreadPoolExecutor(4) as ex:
        fresh(d)
        todo, bad, start = {k: v for k, v in commands(d + "/verify").items() if a.word in k[1]}, 0, time.time()
        for (key, name), (how, text) in zip(todo.items(), ex.map(lambda k: run(d, *k, a.l), todo)):
            bad += how in ("broken", "nothing")
            print(f"{how:8} {key[1]}   ({name})  " + (text.strip().splitlines() or [""])[-1][:140], flush=True)
        print(f"{len(todo)} commands, {bad} broken or without any work, {time.time() - start:.0f} s")
        sys.exit(bad > 0)
