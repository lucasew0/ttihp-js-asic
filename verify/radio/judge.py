"""An independent LoRa receiver: gr-lora_sdr by J. Tapparel, EPFL (GPL, arXiv 2002.08208), run in its own Python and only fed with files.
    micromamba create -n gr -c tapparelj -c conda-forge gnuradio-lora_sdr        then LORA_PYTHON=.../envs/gr/bin/python

    LORA_PYTHON judge.py SF FILE ...        250,000 complex64 samples a second; prints for each file what it has received, in hex"""

import sys

import numpy as np
from gnuradio import blocks, gr
from gnuradio.lora_sdr import lora_sdr_lora_rx

sf = int(sys.argv[1])
for name in sys.argv[2:]:
    flow = gr.top_block()
    source, sink = blocks.vector_source_c(np.fromfile(name, np.complex64), False), blocks.vector_sink_b()
    receiver = lora_sdr_lora_rx(center_freq=903900000, bw=125000, cr=1, has_crc=True, impl_head=False, pay_len=255, samp_rate=250000, sf=sf,
                                sync_word=[0x34], soft_decoding=True, ldro_mode=2, print_rx=[False, False])
    flow.connect(source, receiver, sink)
    flow.run()
    print("RECEIVED", name, bytes(sink.data()).hex(), flush=True)
