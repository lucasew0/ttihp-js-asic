/* The only program of the little Linux in the emulator: loads the USB drivers, gives them the network connection to
   bridge.py as if it were a USB port, and prints what the mouse does. */
#include <arpa/inet.h>
#include <dirent.h>
#include <fcntl.h>
#include <linux/hidraw.h>
#include <linux/input.h>
#include <linux/reboot.h>
#include <net/if.h>
#include <net/route.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <termios.h>
#include <unistd.h>

static void load(const char *name) {
    int fd = open(name, O_RDONLY);
    if (fd < 0 || syscall(SYS_finit_module, fd, "", 0)) printf("BENCH cannot load %s\n", name);
    close(fd);
}

static struct sockaddr_in address(const char *ip, int port) {
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(port)};
    inet_pton(AF_INET, ip, &a.sin_addr);
    return a;
}

static void network(void) {
    int s = socket(AF_INET, SOCK_DGRAM, 0);
    struct ifreq r = {.ifr_name = "eth0"};
    struct sockaddr_in a = address("10.0.2.15", 0), m = address("255.255.255.0", 0);
    memcpy(&r.ifr_addr, &a, sizeof a); ioctl(s, SIOCSIFADDR, &r);
    memcpy(&r.ifr_netmask, &m, sizeof m); ioctl(s, SIOCSIFNETMASK, &r);
    r.ifr_flags = IFF_UP | IFF_RUNNING; ioctl(s, SIOCSIFFLAGS, &r);
    close(s);
}

static void show(const char *path, const char *name) {
    char text[4096];
    int fd = open(path, O_RDONLY), n = fd < 0 ? -1 : read(fd, text, sizeof text - 1);
    if (n > 0) { text[n] = 0; printf("BENCH %s %s%s", name, text, text[n - 1] == '\n' ? "" : "\n"); }
    close(fd);
}

int main(void) {
    mkdir("/proc", 0755); mkdir("/sys", 0755); mkdir("/dev", 0755);
    mount("none", "/proc", "proc", 0, 0); mount("none", "/sys", "sysfs", 0, 0); mount("none", "/dev", "devtmpfs", 0, 0);
    int c = open("/dev/console", O_RDWR); dup2(c, 0); dup2(c, 1); dup2(c, 2);
    setvbuf(stdout, 0, _IOLBF, 0);
    const char *modules[] = {MODULES};
    for (unsigned i = 0; i < sizeof modules / sizeof *modules; i++) load(modules[i]);
    sleep(1);
    network();
    int s = -1;
    for (int i = 0; i < 20; i++) {
        struct sockaddr_in a = address("10.0.2.2", PORT);
        s = socket(AF_INET, SOCK_STREAM, 0);
        if (!connect(s, (void *)&a, sizeof a)) break;
        close(s); s = -1; sleep(1);
    }
    char line[64];
#ifndef SPEED
#define SPEED 1                                         /* 1: low speed, 2: full speed */
#endif
    int n = sprintf(line, "0 %d 65538 %d", s, SPEED), fd = open("/sys/devices/platform/vhci_hcd.0/attach", O_WRONLY);
    printf("BENCH attach %s\n", write(fd, line, n) == n ? "ok" : "FAILED");
    close(fd);
#ifdef TEXT                                             /* what somebody who types into this Linux's screen gets: lines of text */
    int tty = open("/dev/tty1", O_RDONLY | O_NOCTTY);
    struct pollfd key = {.fd = tty, .events = POLLIN};
    printf("BENCH text %s\n", tty < 0 ? "FAILED" : "ok");
    while (poll(&key, 1, SECONDS * 1000) > 0) {
        char text[256];
        int k = read(tty, text, sizeof text - 1);
        if (k <= 0) break;
        text[k] = 0;
        printf("BENCH typed %s", text);
    }
    show("/proc/bus/input/devices", "inputs");
    printf("BENCH end\n");
    sleep(1);
    reboot(LINUX_REBOOT_CMD_POWER_OFF);
#endif
#ifdef SERIAL                                           /* a program that talks through a serial port: writes a line, reads as many bytes as an answer */
    static const unsigned char lines[][256] = {SERIAL};
    int port = -1;
    for (int i = 0; i < 10 * SECONDS && port < 0; i++) { usleep(100000); port = open("/dev/ttyACM0", O_RDWR | O_NOCTTY); }
    printf("BENCH port %s\n", port < 0 ? "FAILED" : "ok");
    struct termios t;
    tcgetattr(port, &t); cfmakeraw(&t); cfsetspeed(&t, B115200); tcsetattr(port, TCSANOW, &t);
    struct pollfd come = {.fd = port, .events = POLLIN};
    for (unsigned i = 0; port >= 0 && i < sizeof lines / sizeof *lines; i++) {
        int all = lines[i][0], n = 0;
        if (write(port, lines[i], 1 + all) != 1 + all) printf("BENCH write FAILED\n");
        printf("BENCH answer %u ", i);
        for (unsigned char got[256]; n < all && poll(&come, 1, SECONDS * 1000) > 0;) {
            int k = read(port, got, sizeof got);
            for (int j = 0; j < k; j++) printf("%02x", got[j]);
            if (k <= 0) break;
            n += k;
        }
        printf("\n");
        if (n < all) break;
    }
    printf("BENCH end\n");
    close(port);
    sleep(1);
    reboot(LINUX_REBOOT_CMD_POWER_OFF);
#endif
#ifdef SCRIPT                                           /* a program that talks through plain 8-byte reports: /dev/hidraw0 */
    static const struct { char what; unsigned char data[8]; } script[] = {
#include SCRIPT
    };
    int raw = -1;
    for (int i = 0; i < 10 * SECONDS && raw < 0; i++) { usleep(100000); raw = open("/dev/hidraw0", O_RDWR); }
    printf("BENCH hidraw %s\n", raw < 0 ? "FAILED" : "ok");
    for (unsigned i = 0; i < sizeof script / sizeof *script; i++) {
        unsigned char report[9] = {0};                  /* the first byte is the report's number: 0, there is only one */
        struct pollfd in = {.fd = raw, .events = POLLIN};
        memcpy(report + 1, script[i].data, 8);
        if (script[i].what == 'w' && write(raw, report, 9) != 9) printf("BENCH write FAILED\n");
        if (script[i].what == 'f' && ioctl(raw, HIDIOCSFEATURE(9), report) != 9) printf("BENCH feature FAILED\n");
        if (script[i].what == 's') usleep(1000 * (report[1] | report[2] << 8));
        if (script[i].what == 'p') {                    /* peek: a feature report */
            int n = ioctl(raw, HIDIOCGFEATURE(9), report);
            printf("BENCH peek %d", n);
            for (int k = 1; k < 9; k++) printf("%s%02x", k == 1 ? " " : "", report[k]);
            printf("\n");
        }
        for (int k = 0; script[i].what == 'r' && k < report[1]; k++) {
            unsigned char got[64];
            int n = poll(&in, 1, SECONDS * 1000) > 0 ? read(raw, got, sizeof got) : -1;
            printf("BENCH report %d ", n);
            for (int j = 0; j < n; j++) printf("%02x", got[j]);
            printf("\n");
        }
    }
    printf("BENCH end\n");
    sleep(1);
    reboot(LINUX_REBOOT_CMD_POWER_OFF);
#endif
    int e = -1;
    for (int i = 0; i < SECONDS && e < 0; i++) { 
        sleep(1);
        for (int k = 0; k < 8 && e < 0; k++) {
            char p[64], name[128] = "";
            sprintf(p, "/dev/input/event%d", k);
            int f = open(p, O_RDONLY);
            struct input_id id;
            if (f >= 0 && !ioctl(f, EVIOCGID, &id) && id.bustype == BUS_USB) {
                ioctl(f, EVIOCGNAME(sizeof name), name);
                printf("BENCH mouse %04x:%04x %s\n", id.vendor, id.product, name);
                e = f;
            } else if (f >= 0) close(f);
        }
    }
    show("/proc/bus/input/devices", "inputs");
    if (e < 0) printf("BENCH no mouse\n");
    struct input_event ev;
    struct pollfd p = {.fd = e, .events = POLLIN};
    while (e >= 0 && poll(&p, 1, SECONDS * 1000) > 0 && read(e, &ev, sizeof ev) == sizeof ev)
        printf("BENCH event %d %d %d\n", ev.type, ev.code, ev.value);
    printf("BENCH end\n");
    sleep(1);
    reboot(LINUX_REBOOT_CMD_POWER_OFF);
}
