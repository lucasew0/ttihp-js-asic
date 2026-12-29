# Demos

Each runs from a clean checkout with one command and ends in a line that says PASS or FAIL and how many of how many. All of them run the chip's own
Verilog in simulation; nothing here has run on hardware yet.

    sudo apt install verilator        # 5 or newer
    pip install -r demos/requirements.txt

| Demo | What happens | Result | Judge | Command | Time |
|---|---|---|---|---|---|
| [1. From a page of text to the wire](1-spec-to-wire/README.md) | An invented bus: the chip hears requests, keeps registers and answers by itself, after the host has let go | 4,000 of 4,000 exchanges; 14 of 14 planted mistakes noticed | a peer written from the page | `python demos/1-spec-to-wire/run.py` | 35 s |
