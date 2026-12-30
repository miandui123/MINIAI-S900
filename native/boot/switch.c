#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <sys/wait.h>
#define NEXT "/mnt/.mn-system"
#define CTL "/etc/miniai-nvme"

static void guard(int state, int logfd) {
    if (setsid() < 0) _exit(1);
    signal(SIGHUP, SIG_IGN);
    signal(SIGPIPE, SIG_IGN);
    /* Release the watchdog descriptor inherited from procd and any console. */
    for (int i = 0; i < 1024; i++) if (i != state && i != logfd) close(i);
    struct stat st;
    for (int i = 0; i < 125; i++) {
        sleep(1);
        if (fstatat(state, "attempt", &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT) _exit(0);
    }
    if (logfd >= 0) dprintf(logfd, "<3>MINIAI: SSD startup not confirmed, rebooting to eMMC\n");
    /* Leave the attempt journal on eMMC. Request normal shutdown first. */
    kill(1, SIGTERM);
    sleep(40);
    if (fstatat(state, "attempt", &st, AT_SYMLINK_NOFOLLOW) == 0) reboot(RB_AUTOBOOT);
    _exit(1);
}

int main(int argc, char **argv) {
    int test = (argc == 2 && strcmp(argv[1],"--sandbox") == 0);
    if (argc != (test ? 2 : 1) || getuid() != 0) return 2;
    struct stat real, current;
    if (stat("/proc/1/ns/mnt", &real) || stat("/proc/self/ns/mnt", &current)) return 3;
    if (test != (real.st_ino != current.st_ino)) return 4;
    int state = open(CTL, O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
    if (state < 0 || access(CTL "/attempt", F_OK)) return 5;
    int msg = test ? -1 : open("/dev/kmsg", O_WRONLY|O_CLOEXEC);
    if (mount(NULL,"/",NULL,MS_REC|MS_PRIVATE,NULL) != 0) return 6;
    const char *paths[] = {"/dev", "/sys", "/proc", "/tmp", "/run", NULL};
    for (int i=0; paths[i]; i++) {
        char to[128];
        snprintf(to,sizeof(to),NEXT "%s",paths[i]);
        if (mount(paths[i],to,NULL,MS_BIND|MS_REC,NULL) != 0) { perror(to); return 7; }
    }
    if (mount(CTL, NEXT "/.miniai-state", NULL, MS_BIND, NULL)) return 8;
    if (chdir(NEXT)) return 9;
    pid_t child = 0;
    if (!test) {
        child = fork();
        if (child < 0) return 10;
        if (child == 0) guard(state, msg);
    }
    if (syscall(SYS_pivot_root, ".", ".miniai-old") != 0) {
        perror("pivot_root");
        if (child > 0) { kill(child, SIGKILL); waitpid(child, NULL, 0); }
        return 11;
    }
    /* pivot_root has already committed. Do not report a pre-switch failure. */
    if (chdir("/") != 0)
        perror("chdir after pivot_root");
    if (umount2("/.miniai-old", MNT_DETACH) && msg >= 0)
        dprintf(msg, "<4>MINIAI: previous root detach failed\n");
    if (msg >= 0) dprintf(msg, "<6>MINIAI: switched to NVMe root, overlay and desktop\n");
    return 0;
}
