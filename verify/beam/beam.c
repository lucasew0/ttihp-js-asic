/* A chip that is an oscilloscope with a monitor: the wire of scope/copper.c at two of its input pins, and all that the monitor's pins do. */
#include "../scope/copper.c"

/* `probe`: 0 at the device's wire, 1 at the chip's own test pin. The changes of uio_out go to `when` and `what`; returns how many there were */
uint32_t show(wire *w, const double *at, const int32_t *to, void *chip, uint32_t n, uint32_t n0, double clock, uint32_t rest, int probe, int test_pin,
              uint32_t (*uio)(void *), uint32_t (*uo)(void *), void (*in)(void *, uint32_t), void (*tick)(void *), uint32_t *when, uint8_t *what, uint32_t room) {
    double a = 1 / w->rs, b = 1 / w->rd, s = clock * 1e-9, f = 1 - exp(-s * (a + b) / w->cpin);
    uint32_t many = 0, before = uio(chip);
    for (uint32_t i = 0; i < n; i++) {
        double t = (n0 + (double)i) * clock, left = clock;
        uint32_t o = uo(chip);
        int held = probe ? 2 + (o >> test_pin & 1) : 0;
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
        in(chip, rest | (w->pins & 1) << w->look | (w->pins >> 1) << w->sense);
        tick(chip);
        o = uio(chip);
        if (o != before && many < room) { when[many] = n0 + i + 1; what[many++] = o; before = o; }
    }
    return many;
}
