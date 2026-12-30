#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/input.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define HOLD_NS 2000000000LL
#define MS 1000000LL

/* Take events only from the on-board GPIO controller, never from USB devices. */
static int key_open(void) {
    glob_t paths = {0};
    int fd = -1;
    if (glob("/sys/devices/platform/gpio-keys/input/input*/event*", 0, NULL, &paths) == 0) {
        for (size_t i = 0; i < paths.gl_pathc; i++) {
            char dev[64], name[80] = {0};
            unsigned char bits[KEY_MAX/8 + 1] = {0};
            int clk = CLOCK_MONOTONIC;
            const char *ev = strrchr(paths.gl_pathv[i], '/');
            if (!ev || snprintf(dev, sizeof(dev), "/dev/input%s", ev) >= (int)sizeof(dev)) continue;
            fd = open(dev, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
            if (fd < 0) continue;
            if (ioctl(fd, EVIOCGNAME(sizeof(name)-1), name) > 0 &&
                !strcmp(name, "gpio-keys") &&
                ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(bits)), bits) >= 0 &&
                (bits[BTN_1/8] & (1u << (BTN_1%8))) &&
                ioctl(fd, EVIOCSCLOCKID, &clk) == 0) break;
            close(fd);
            fd = -1;
        }
    }
    globfree(&paths);
    return fd;
}

static int down(int fd) {
    unsigned char keys[KEY_MAX/8+1] = {0};
    if (ioctl(fd, EVIOCGKEY(sizeof(keys)), keys) < 0) return -1;
    return !!(keys[BTN_1/8] & (1u << (BTN_1%8)));
}

static int64_t now_ns(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) exit(1);
    return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

enum phase { READY, TIMING, WAIT_UP, RESYNC };
struct hold { enum phase phase; int64_t deadline; };

static void event(struct hold *h, const struct input_event *e) {
    if (e->type == EV_SYN && e->code == SYN_DROPPED) h->phase = RESYNC;
    if (h->phase == RESYNC || e->type != EV_KEY || e->code != BTN_1) return;
    if (e->value == 0) h->phase = READY;
    if (e->value == 1 && h->phase == READY) {
        h->phase = TIMING;
        h->deadline = e->time.tv_sec * 1000000000LL + e->time.tv_usec * 1000LL + HOLD_NS;
    }
}

static int wait_ms(const struct hold *h, int64_t now) {
    if (h->phase != TIMING) return -1;
    int64_t left = h->deadline - now;
    return left <= 0 ? 0 : (int)((left + MS - 1) / MS);
}

static int expire(struct hold *h, int64_t now, int still_down) {
    if (h->phase != TIMING || now < h->deadline) return 0;
    h->phase = WAIT_UP;
    return still_down == 1;
}

#ifndef KEY_TEST
static int restart(void) {
    fprintf(stderr, "USER held for 2s, requesting normal reboot\n");
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (!pid) {
        execl("/sbin/reboot", "reboot", (char *)NULL);
        _exit(127);
    }
    int status;
    while (waitpid(pid, &status, 0) < 0) if (errno != EINTR) return -1;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : -1;
}

static int monitor(int fd, int dry) {
    int pressed = down(fd);
    if (pressed < 0) return 1;
    struct hold h = {pressed ? WAIT_UP : READY, 0};
    struct pollfd p = {fd, POLLIN, 0};
    if (dry) fprintf(stderr, "gpio-keys BTN_1 ready, pressed=%d (no reboot)\n", pressed);
    for (;;) {
        int rc = poll(&p, 1, wait_ms(&h, now_ns()));
        if (rc < 0 && errno == EINTR) continue;
        if (rc < 0 || (p.revents & (POLLERR|POLLHUP|POLLNVAL))) return 1;
        if (rc > 0) {
            struct input_event buf[32];
            ssize_t n = read(fd, buf, sizeof(buf));
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (n <= 0 || n % sizeof(*buf)) return 1;
            for (size_t i = 0; i < (size_t)n/sizeof(*buf); i++) {
                event(&h, &buf[i]);
                if (h.phase == RESYNC && buf[i].type == EV_SYN && buf[i].code == SYN_REPORT) {
                    pressed = down(fd);
                    if (pressed < 0) return 1;
                    h.phase = pressed ? WAIT_UP : READY;
                }
                if (dry && buf[i].type == EV_KEY && buf[i].code == BTN_1)
                    fprintf(stderr, "USER value=%d\n", buf[i].value);
            }
            continue; /* Drain any queued releases before considering a reboot. */
        }
        pressed = down(fd);
        if (pressed < 0) return 1;
        /* An intervening up/down pair must start a fresh two seconds. */
        if (poll(&p, 1, 0) != 0) continue;
        if (expire(&h, now_ns(), pressed)) {
            if (dry) fprintf(stderr, "USER threshold reached (no reboot)\n");
            else if (restart()) fprintf(stderr, "reboot request failed\n");
        }
    }
}

int main(int argc, char **argv) {
    int dry = argc == 2 && !strcmp(argv[1], "--dry-run");
    if (!dry && argc != 1) return 2;
    int fd = key_open();
    if (fd < 0) { fprintf(stderr, "on-board USER key unavailable\n"); return 1; }
    return monitor(fd, dry);
}
#endif
