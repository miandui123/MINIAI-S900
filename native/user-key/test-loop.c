/* Run the actual poll/read loop against a private pipe. No system input events.
   Use the dry path and replace exec as an extra guard in this build. */
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/input.h>
#include <assert.h>
#include <signal.h>
#include <string.h>

static int fake_ioctl(int fd, unsigned long req, void *ptr) {
    static int samples;
    (void)fd;
    if (req != EVIOCGKEY(KEY_MAX/8+1)) return -1;
    unsigned char *keys = ptr;
    if (samples++) keys[BTN_1/8] |= 1u << (BTN_1%8);
    return 0;
}
#define ioctl fake_ioctl
#define execl(...) _exit(101)
#define main unused_production_main
#include "user-key.c"
#undef main
#undef ioctl
#undef execl

static int64_t send_key(int fd, int value) {
    struct input_event data[2] = {{.type=EV_KEY, .code=BTN_1, .value=value},
                                   {.type=EV_SYN, .code=SYN_REPORT}};
    int64_t now=now_ns();
    data[0].time.tv_sec=now/1000000000LL;
    data[0].time.tv_usec=(now%1000000000LL)/1000;
    assert(write(fd,data,sizeof(data))==(ssize_t)sizeof(data));
    return now;
}

static void expect_line(FILE *logs, const char *needle) {
    char line[160];
    assert(fgets(line,sizeof(line),logs) && strstr(line,needle));
}

int main(void) {
    alarm(15);
    int input[2], output[2];
    assert(!pipe(input) && !pipe(output));
    pid_t child=fork();
    assert(child>=0);
    if (!child) {
        close(input[1]); close(output[0]);
        assert(dup2(output[1],2)==2);
        close(output[1]);
        _exit(monitor(input[0],1));
    }
    close(input[0]); close(output[1]);
    FILE *logs=fdopen(output[0],"r");
    assert(logs);
    expect_line(logs,"pressed=0");
    for (int n=0;n<10;n++) {
        send_key(input[1],1);
        usleep(30000);
        send_key(input[1],0);
        expect_line(logs,"value=1"); expect_line(logs,"value=0");
    }
    send_key(input[1],1);
    usleep(1900000);
    send_key(input[1],0);
    expect_line(logs,"value=1"); expect_line(logs,"value=0");
    for(int n=0;n<2;n++) {
        int64_t start=send_key(input[1],1);
        expect_line(logs,"value=1");
        usleep(250000);
        send_key(input[1],2);
        expect_line(logs,"value=2");
        expect_line(logs,"threshold reached (no reboot)");
        int64_t elapsed=now_ns()-start;
        assert(elapsed>=HOLD_NS && elapsed<HOLD_NS+200*MS);
        printf("round %d: single dry event at %.3f ms\n",n+1,elapsed/1e6);
        send_key(input[1],2);
        expect_line(logs,"value=2");
        if(!n) usleep(2100000);
        send_key(input[1],0);
        expect_line(logs,"value=0");
    }
    close(input[1]);
    int status;
    assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==1);
    assert(fgetc(logs)==EOF);
    fclose(logs);
    puts("Private pipe OK: 10 taps, 1.9s cancel, 4.1s hold, release + second hold.");
    return 0;
}
