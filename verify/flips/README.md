# Can the host bring the chip back without the reset pin?

A stored bit can flip: radiation, a dip on the supply, or a host that crashed half way through a write. These tests give
every register, program word and memory word of the running chip a random value (5,001 register bits and the memories), let it run on like that for a moment, and then
use nothing but the SPI port to get it going again. After that the project's ordinary tests have to pass.

    python verify/flips/queue_proof.py [directory] [directory with the older queue]
    cd test
    PYTHONPATH=../verify/flips COCOTB_TEST_MODULES=no_reset,test make                  # all bits random
    PYTHONPATH=../verify/flips COCOTB_TEST_MODULES=no_reset,test FLIPS=in-step make    # queue pointers agree with their count
    PYTHONPATH=../verify/flips COCOTB_TEST_MODULES=one_engine make                     # one engine repaired, three keep sending

`no_reset` replaces `reset()` in the test modules named after it. `FLIPS_SEED` gives other random values.
`revive.py` is also the recipe for a host: stop, empty the queues, write every setting.

**What it found.** The word queues (`braavos_fifo.v`) kept two pointers and a count. If a flip puts them out of step, they stay out of step
whatever is pushed or popped (proved), so every word comes out one to three places late until the next reset. Everything else can be repaired.

**The repair.** The write pointer is worked out from the other two and no longer stored, so they can't disagree. After a reset the queue does the same as before on every clock (proved).

Not covered: a flip in the two flops of the reset itself (it resets the chip), flips during the repair, and how likely a flip is.
