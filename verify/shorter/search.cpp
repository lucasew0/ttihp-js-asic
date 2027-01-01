// Looks for a shorter way to do the same. One question a line: number, how many instructions at most, examples, what has to be right behind it (bits 1 to 7 registers, 8 Z, 9 C, 10 N; from
// bit 11 on: this register's number, but any register may have it), how many instructions may take part in a search for three (0: all), those, then for each example 8 registers and Z C N before and behind. Answers: "number register words...",
// every way that is right for all examples, and which register has the number.
#include <cstdint>
#include <cstdio>
#include <vector>
typedef uint16_t u;
struct State { u r[8]; int z, c, n; };

static inline void run(u w, State &s) {
    int op = w >> 12, rd = w >> 9 & 7, imm = w & 255;
    unsigned d = s.r[rd], b = s.r[w >> 6 & 7], a = 0;
    bool keep = true, flags = true, carry = false;
    switch (op) {
    case 0:
        switch (w & 7) {
        case 0: a = d + b; carry = true; break;
        case 1: a = (d - b) & 0x1FFFF; carry = true; break;
        case 2: a = d & b; break;
        case 3: a = d | b; break;
        case 4: a = d ^ b; break;
        case 5: a = d << (b & 15) & 0xFFFF; break;
        case 6: a = d >> (b & 15); break;
        default: a = b;
        }
        break;
    case 1: a = b + (w & 32 ? 0xFFC0 | (w & 63) : w & 63); carry = true; break;
    case 2: a = imm; flags = false; break;
    case 3: a = imm << 8 | (d & 255); flags = false; break;
    case 12: a = (d - imm) & 0x1FFFF; carry = true; keep = false; break;
    case 13: a = d & imm; break;
    default: a = w & 16 ? d >> (w & 15) : d << (w & 15) & 0xFFFF;
    }
    if (keep && rd) s.r[rd] = a;
    if (flags) {
        s.z = !(a & 0xFFFF);
        s.n = a >> 15 & 1;
        if (carry) s.c = a >> 16 & 1;
    }
}

// 0: no. Otherwise a bit for every register that can stand for the one that may be any
static inline int same(const State &a, const State &b, int need) {
    for (int k = 1; k < 8; k++)
        if (need >> k & 1 && a.r[k] != b.r[k]) return 0;
    if ((need >> 8 & 1 && a.z != b.z) || (need >> 9 & 1 && a.c != b.c) || (need >> 10 & 1 && a.n != b.n)) return 0;
    if (!(need >> 11)) return 1;
    int which = 0;
    for (int k = 0; k < 8; k++) which |= (a.r[k] == b.r[need >> 11]) << k;
    return which;
}

static State state() {
    State s;
    for (int k = 0, x; k < 8; k++) s.r[k] = scanf("%d", &x) == 1 ? x : 0;
    if (scanf("%d %d %d", &s.z, &s.c, &s.n) != 3) s.z = 0;
    return s;
}

int main() {
    std::vector<u> all;
    for (int op : {0, 1, 2, 3, 12, 13, 14})
        for (int x = 0; x < 4096; x++) {
            bool spare = op == 0 ? x & 0x38 : op == 1 ? false : op == 14 ? x & 0x1E0 : x & 256;
            if (!spare && (op < 2 || x >> 9)) all.push_back(op << 12 | x);
        }
    int id, most, count, need, some;
    while (scanf("%d %d %d %d %d", &id, &most, &count, &need, &some) == 5) {
        std::vector<u> few;
        for (int k = 0, x; k < some; k++) few.push_back(scanf("%d", &x) == 1 ? x : 0);
        std::vector<State> from(count), to(count);
        for (auto &s : from) s = state();
        for (auto &s : to) s = state();
        const int LIMIT = 200;
        int found = 0;
        auto good = [&](std::vector<u> way) {
            int which = 255;
            for (int v = 0; v < count; v++) {
                State s = from[v];
                for (u w : way) run(w, s);
                if (!(which &= same(s, to[v], need))) return;
            }
            printf("%d %d", id, __builtin_ctz(which));
            for (u w : way) printf(" %d", w);
            puts("");
            found++;
        };
        good({});
        if (!found && most > 0)
            for (u x : all) good({x});
        auto last = [&](std::vector<u> way, const std::vector<u> &from_these) {              // the first two examples sort out nearly all
            State a = from[0], b = from[1];
            for (u w : way) run(w, a), run(w, b);
            way.push_back(0);
            for (u y : from_these) {
                State s = a;
                run(y, s);
                if (!same(s, to[0], need)) continue;
                s = b;
                run(y, s);
                if (!same(s, to[1], need)) continue;
                way.back() = y;
                good(way);
                if (found >= LIMIT) return;
            }
        };
        if (!found && most > 1)
            for (u x : all)
                if (found < LIMIT) last({x}, all);
        if (!found && most > 2)
            for (u x : few)
                for (u y : few)
                    if (found < LIMIT) last({x, y}, few);
        printf("%d done\n", id);
        fflush(stdout);
    }
}
