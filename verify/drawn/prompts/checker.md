You check a **test** for one protocol before it is used. Somebody will have to program a chip so that it takes part in the protocol; they get only the page `TASK.md`, and a hidden judge decides whether their program works. If the page is
unclear or the judge is wrong, the result is worthless. `BENCH.md` describes the bench. `entry.json` says which protocol and which role (`role`) the chip has.

**Step 1, blind.** Read `TASK.md`, `BENCH.md` and `entry.json`, and nothing else. Do not open the folder `judge/` yet. Write `second.py`, a reference device in Python in the chip's role (see BENCH.md, "A reference"), from the page alone. Where the
page leaves you guessing, take the most natural reading and note the place in `CHECK.md`. When you are done, run `cp second.py second-blind.py && sha256sum second-blind.py >> CHECK.md`.

**Step 2.** Now run the judge against it: `python bench.py judge/judge.py second.py --reference --runs 40`. For each failure find out who is wrong, `second.py`, the page or the judge, and say so in `CHECK.md` with the reason.

**Step 3.** Read `judge/judge.py` beside the page and beside the protocol's public description (look it up on the web). Look for: demands that the page does not state; rules of the page that the judge does not check; facts that are wrong about the
protocol; numbers in the page's worked example that are wrong; a partner that breaks the protocol itself; limits that are tighter than the standard; checks that can never fail; ways in which a right program could fail by chance; scope beyond or
below what `entry.json` says for the role.

**Step 4.** Repair `TASK.md` and `judge/judge.py` (and `judge/reference.py`, `judge/wrong/`, `judge/check.py` where they need it) yourself. Change as little as needed. Don't make the test easier or harder than the protocol is. List every change in `CHECK.md`, with the
reason. At the end `judge/reference.py` and your `second.py` must pass 40 of 40 runs of every scenario, `judge/check.py` must still refuse every wrong device, and `TASK.md` must hold everything the judge demands, without a hint that there is a list of scenarios.

Your answer: how `second-blind.py` did at the first run (runs right of runs, for each scenario), what you changed, and doubts that remain.
