"""Learns a stranger's state machine by asking. Known: which messages there are and which carry a byte. Not known: what they mean and when they are allowed.

machine[state][input] = (output, next state). For a talker an input is (message, is there a byte to give?), the output (message, "new" or "same" byte, let go?).
For a listener an input is a message, the output (message, what it took: how many bytes ago it was sent, the last one is 0, more than FAR is "?")."""

import random

FAR = 3


class Bench:
    """The device with its owner's side in our hands"""

    def __init__(self, device, talker):
        self.device, self.talker, self.asked = device, talker, 0
        self.inputs = [(m, has) for m in ("-",) + tuple(device.asks) for has in (0, 1)] if talker else ["-", *device.asks]

    def pre(self):
        self.device.reset()
        self.count, self.last, self.sent = 0, None, []

    def post(self):
        pass

    def step(self, x):
        self.asked += 1
        self.count += 1
        if self.talker:
            m, has = x
            before = self.device.gone
            name, byte = self.device.hear((m, None), (lambda: self.count) if has else None)
            fresh = None if byte is None else "same" if byte == self.last else "new"
            self.last = self.last if byte is None else byte
            return name, fresh, self.device.gone > before
        byte = None
        if x in self.device.carries:
            byte = self.count
            self.sent = (self.sent + [byte])[-FAR - 1:]
        (name, _), took = self.device.hear((x, byte))
        took = () if took is None else took if isinstance(took, tuple) else (took,)
        return name, tuple(len(self.sent) - 1 - self.sent.index(b) if b in self.sent[-FAR:] else "?" for b in took)


def learn(device, talker, seed=1, known=()):
    """`known`: lists of inputs on which an earlier machine was wrong"""
    from aalpy.base import SUL, Oracle
    from aalpy.learning_algs import run_KV
    from aalpy.oracles import RandomWMethodEqOracle

    bench = Bench(device, talker)

    class Box(SUL):
        def pre(self):
            bench.pre()

        def post(self):
            pass

        def step(self, x):
            return bench.step(x)

    random.seed(seed)
    box = Box()
    walks = RandomWMethodEqOracle(bench.inputs, box, walks_per_state=60, walk_len=14)

    class Tests(Oracle):
        def find_cex(self, guess):
            for word in known:
                self.reset_hyp_and_sul(guess)
                for n, x in enumerate(word):
                    if guess.step(x) != box.step(x):
                        box.post()
                        return word[:n + 1]
                box.post()
            return walks.find_cex(guess)

    oracle = Tests(bench.inputs, box)
    model = run_KV(bench.inputs, box, oracle, "mealy", print_level=0)
    order, at = [model.initial_state], {id(model.initial_state): 0}
    for s in order:
        for x in bench.inputs:
            n = s.transitions[x]
            if id(n) not in at:
                at[id(n)] = len(order)
                order.append(n)
    return [{x: (s.output_fun[x], at[id(s.transitions[x])]) for x in bench.inputs} for s in order], bench.asked


def same(machine, device, talker, walks=300, length=60, seed=9):
    """Random walks: does the machine say what the device says?"""
    rng, bench = random.Random(seed), Bench(device, talker)
    for _ in range(walks):
        bench.pre()
        s = 0
        for _ in range(length):
            x = rng.choice(bench.inputs)
            out, s = machine[s][x]
            if bench.step(x) != out:
                return False
    return True
