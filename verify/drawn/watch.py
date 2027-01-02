"""Which files did a session open outside its own folder? Reads the record of `fatrace -t -f O`, kept while sessions work.

    python watch.py RECORD DIR [DIR ...]      DIR: the folders of the sessions at work"""

import collections
import re
import sys

HOMES = ("/home/", "/mnt/", "/root/", "/tmp/")          # where people's files are; programs and libraries lie elsewhere
HARMLESS = re.compile(r"^(/root/\.(cache|claude|config|npm|local|ccr)\b|/root/\.claude\.json|/root/\.(bash|profile|gitconfig)|/tmp/(claude-|drawn-chip-|pymp-|tmp))")


def main(record, *dirs):
    seen = collections.Counter()
    for line in open(record, errors="replace"):
        m = re.match(r"(\S+) ([^ ]*)\(\d+\): (\S+)\s+(/.*)", line)
        if m and m.group(4).startswith(HOMES):
            path = m.group(4).rstrip()
            if not any(path == d or path.startswith(d.rstrip("/") + "/") for d in dirs) and not HARMLESS.match(path):
                seen[m.group(2), path] += 1
    for (program, path), n in sorted(seen.items(), key=lambda x: x[0][1]):
        print(f"{n:5} {program:12} {path}")
    print(len(seen), "files outside")


if __name__ == "__main__":
    main(*sys.argv[1:])
