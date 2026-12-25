"""Line models of real protocols, written from the standards and free of any chip detail.

Each module turns a frame into timed line levels and turns recorded line levels back into
frames, checking timing on the way. Nothing here imports cocotb or knows about BRAAVOS, so
the same models can test any design (or a logic-analyser capture).

A waveform is a list of (time_ns, level) edges: the line holds `level` from `time_ns` until
the next edge.
"""
