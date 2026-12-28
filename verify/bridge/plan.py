"""From a plan over sets of situations to a small table: what to send, and where to go for each answer."""


def table(plan, start):
    """Merge what acts alike. An answer that cannot come fits any."""
    names = list(plan)
    at = {b: i for i, b in enumerate(names)}
    act = [plan[b][0] for b in names]
    go = [{k: at[s] for k, s in plan[b][1].items()} for b in names]
    # states that must differ: another action, or an answer that leads to two that must differ
    n = len(names)
    into = [[] for _ in range(n)]
    for i, row in enumerate(go):
        for k, j in row.items():
            into[j].append((i, k))
    differ = [[False] * n for _ in range(n)]
    todo = []
    for i in range(n):
        for j in range(i):
            if act[i] != act[j]:
                differ[i][j] = differ[j][i] = True
                todo.append((i, j))
    while todo:
        i, j = todo.pop()
        for a, k in into[i]:
            for b, k2 in into[j]:
                if k == k2 and not differ[a][b]:
                    differ[a][b] = differ[b][a] = True
                    todo.append((a, b))
    # greedy: put each state where nothing contradicts, and check the merge as a whole (merging can force others)
    group = list(range(n))

    def find(x, g):
        while g[x] != x:
            x = g[x]
        return x

    def merge(i, j):
        g, work = group[:], [(i, j)]
        members = {}
        for x in range(n):
            members.setdefault(find(x, g), []).append(x)
        while work:
            a, b = (find(x, g) for x in work.pop())
            if a == b:
                continue
            if any(differ[x][y] for x in members[a] for y in members[b]):
                return None
            g[b] = a
            members[a] += members.pop(b)
            seen = {}
            for x in members[a]:
                for k, y in go[x].items():
                    if k in seen:
                        if find(seen[k], g) != find(y, g):
                            work.append((seen[k], y))
                    else:
                        seen[k] = y
        return g
    for i in range(n):
        for j in range(i):
            if find(j, group) == j and find(i, group) == i and not differ[i][j]:
                g = merge(j, i)
                if g:
                    group[:] = g
                    break
    roots, num = [find(at[start], group)], {}
    out = []
    num[roots[0]] = 0
    rows = {}
    for x in range(n):
        rows.setdefault(find(x, group), {}).update({k: find(y, group) for k, y in go[x].items()})
    for r in roots:
        for y in rows[r].values():
            if y not in num:
                num[y] = len(roots)
                roots.append(y)
        out.append((act[r], {k: num[y] for k, y in rows[r].items()}))
    return out


START = frozenset([(0, None, 0, 0, (), ())])
