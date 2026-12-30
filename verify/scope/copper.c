/* The wire of copper.py, clock by clock together with the chip's Verilog. All times in ns, all voltages in parts of the supply. */
#include <math.h>
#include <stdint.h>

typedef struct {
    double v, slow, node, turn, period;                 /* state; how long the device's story is and when it began again */
    double rs, rd, r1, c1, cpin, load;
    double g[4], gv[4];                                 /* pull on the wire with the device at 0, at 1, and with the chip holding it at 0, at 1 */
    double limit[2], hyst, noise;
    uint64_t seed;
    int32_t level, k, events, pins, look, sense, slow_pin;
} wire;

static double uniform(uint64_t *s) {
    *s ^= *s << 13; *s ^= *s >> 7; *s ^= *s << 17;
    return ((*s >> 11) + 0.5) / 9007199254740992.0;
}

static double gauss(uint64_t *s) { return sqrt(-2 * log(uniform(s))) * cos(6.283185307179586 * uniform(s)); }

static void move(wire *w, double dt, int held) {
    int i = held ? held : w->level;
    double g = w->g[i] + 1 / w->rs;
    w->v += ((w->gv[i] + w->node / w->rs) / g - w->v) * (1 - exp(-dt * 1e-9 * g / w->load));
}

void run(wire *w, const double *at, const int32_t *to, void *chip, uint32_t n, double t, double clock,
         uint32_t (*out)(void *), uint32_t (*oe)(void *), void (*in)(void *, uint32_t), void (*tick)(void *)) {
    double a = 1 / w->rs, b = 1 / w->rd, s = clock * 1e-9, f = 1 - exp(-s * (a + b) / w->cpin);
    for (uint32_t i = 0; i < n; i++, t += clock) {
        uint32_t o = out(chip), e = oe(chip);
        int held = e >> w->look & 1 ? 2 + (o >> w->look & 1) : 0;
        double left = clock;
        while (w->events) {
            if (w->k == w->events) { w->k = 0; w->turn += w->period; }
            double part = at[w->k] + w->turn - (t + clock - left);
            if (part >= left) break;
            if (part > 0) { move(w, part, held); left -= part; }
            w->level = to[w->k++];
        }
        move(w, left, held);
        w->slow += (((o >> w->slow_pin & 1) - w->slow) / w->r1 - (w->slow - w->node) / w->rd) * s / w->c1;
        w->node += ((w->v * a + w->slow * b) / (a + b) - w->node) * f;
        for (int j = 0; j < 2; j++) {
            double v = (j ? w->node : w->v) + w->noise * gauss(&w->seed);
            if (v > w->limit[j] + w->hyst / 2) w->pins |= 1 << j;
            else if (v < w->limit[j] - w->hyst / 2) w->pins &= ~(1 << j);
        }
        in(chip, (w->pins & 1) << w->look | (w->pins >> 1) << w->sense);
        tick(chip);
    }
}
