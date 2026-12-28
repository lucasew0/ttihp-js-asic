/* What the processor finds in "its flash": it prints all primes below 100 and a check sum of the program it is running from. */
#define UART_DIV  (*(volatile unsigned *)0x02000004)
#define UART_DATA (*(volatile unsigned *)0x02000008)

__asm__(".text\n.globl _start\n_start: li sp, 1024\n jal show\n1: j 1b\n");

static void put(char c) { UART_DATA = c; }

static void number(unsigned n) {
    if (n >= 10) number(n / 10);
    put('0' + n % 10);
}

void show(void) {
    UART_DIV = 8;
    unsigned sieve[4] = {0};
    for (const char *s = "Primes from a borrowed flash:"; *s; s++) put(*s);
    for (unsigned n = 2; n < 100; n++) {
        if (sieve[n >> 5] >> (n & 31) & 1) continue;
        put(' ');
        number(n);
        for (unsigned m = n * n; m < 100; m += n) sieve[m >> 5] |= 1u << (m & 31);
    }
    unsigned sum = 0;
    for (const volatile unsigned char *p = (const volatile unsigned char *)0x00100000; p != (const volatile unsigned char *)0x00100400; p += 1)
        sum = (sum << 5 | sum >> 27) ^ *p;
    put('\n');
    number(sum);
    put('\n');
}
