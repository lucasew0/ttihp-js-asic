# Model learning

An algorithm that knows only the inputs asks a black box questions and draws its state machine from the answers
(Angluin 1987; used on bank cards, TLS and TCP by Vaandrager and others). Here the box is the chip playing a JTAG target,
seen through its pins only: TMS and TDI in, TDO out.

- `tap.py`: the boxes. The chip with the program of `test/test_jtag.py`, the standard's model, the OpenCores TAP.
- `machine.py`: the learner (AALpy, `pip install aalpy`), exact comparison of two machines, and complete tests (Chow's
  W-method): no box passes them all with a wrong answer anywhere, if it has no more states than the machine they are made from.
- `wrong_turns.py`: points each of the 32 arrows of the program's state table at each of the 15 wrong states and counts
  which tests notice. `python learn/wrong_turns.py 0 4` runs a quarter, about 15 minutes.
- `python -m pytest learn`: about 5 minutes; the chip against 106,134 complete tests, every TDO compared.

Learning the chip directly takes 5 to 16 million clocks of TCK, so the learner runs on the models and the chip answers
the complete tests of the standard's machine instead.
