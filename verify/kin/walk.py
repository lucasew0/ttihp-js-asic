"""Why nobody may hand on what he has not checked: one word in a ring of chips, every order of events.

A state says for each chip whether its copy of the word is right. Now and then a chip looks at its copy and writes it into the next chip; in between
anything else may happen. `spread(n, rule)` follows every order and says whether the damage can go round for ever although every chip gets its turn
again and again, and whether a right copy can be lost"""


def step(state, k, rule, n):
    if rule and not state[k]:
        return state
    s = list(state)
    s[(k + 1) % n] = state[k]
    return tuple(s)


def forever(n, rule):
    """States with damage from which a fair order (all chips, again and again) leads back to the same state without ever being well"""
    states = [tuple(x >> i & 1 for i in range(n)) for x in range(2 ** n)]
    well, out = (1,) * n, []
    for s in states:
        if s == well or not any(s):
            continue                    # nothing wrong, or nobody left who knows
        seen, todo = {(s, 0)}, [(s, 0)]
        found = False
        while todo and not found:
            t, had = todo.pop()
            for k in range(n):
                u = step(t, k, rule, n)
                if u == well:
                    continue
                v = u, had | 1 << k
                if v == (s, 2 ** n - 1):
                    found = True
                if v not in seen:
                    seen.add(v)
                    todo.append(v)
        if found:
            out.append(s)
    return out


def lost(n, rule):
    """Can a state with a right copy lead to one without?"""
    return any(any(s) and not any(step(s, k, rule, n)) for x in range(2 ** n) for s in [tuple(x >> i & 1 for i in range(n))] for k in range(n))


if __name__ == "__main__":
    for n in range(2, 8):
        print(n, "chips:", *(f"{name}: {len(forever(n, rule))} of {2 ** n - 2} damaged states can last for ever, the last right copy "
                             f"{'can' if lost(n, rule) else 'can not'} get lost;" for name, rule in (("checked", True), ("unchecked", False))))
