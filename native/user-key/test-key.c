/* This build contains no reboot code. Only query the physical key, never inject events. */
#define KEY_TEST
#include "user-key.c"
#include <assert.h>

static void input(struct hold *h, int ms, int type, int code, int value) {
    struct input_event e = {.type = type, .code = code, .value = value};
    e.time.tv_sec = ms/1000;
    e.time.tv_usec = 1000*(ms%1000);
    event(h, &e);
}
#define user(h,t,v) input(&(h),t,EV_KEY,BTN_1,v)
int main(void) {
    int fd = key_open();
    assert(fd >= 0);
    int live = down(fd);
    assert(live >= 0);
    printf("GPIO K1 open, BTN_1=%d\n", live);
    close(fd);
    for (int round=0; round<3; ++round) {
        struct hold h = {READY,0};
        assert(wait_ms(&h, 0) == -1);
        input(&h, 0, EV_KEY, KEY_POWER, 1);
        input(&h, 1, EV_KEY, BTN_0, 1);
        user(h,2,2);
        assert(!expire(&h, 3000*MS, 1));
        for (int ms=1; ms<2000; ms++) {
            user(h, 10, 1);
            assert(!expire(&h, (10+ms)*MS, 1));
            user(h, 10+ms, 0);
            assert(!expire(&h, 4000*MS, 1));
        }
        for (int n=0;n<40;++n) {
            user(h,n*200,1);
            assert(!expire(&h,(n*200+110)*MS,1));
            user(h,n*200+120,0);
        }
        user(h,8000,1);
        user(h,8300,2);
        user(h,9600,1);
        assert(wait_ms(&h,9999*MS+999999)==1);
        assert(!expire(&h,10000*MS-1,1));
        assert(expire(&h,10000*MS,1));
        for(int n=0;n<20;n++) {
            user(h,10100+n*500,2);
            user(h,10101+n*500,1);
            assert(!expire(&h,(10102+n*500)*MS,1));
        }
        user(h,22000,0);
        user(h,23000,1);
        assert(expire(&h,25001*MS,1));
        user(h,26000,0);
        user(h,27000,1);
        assert(!expire(&h,29000*MS,0));
        user(h,30000,0);
        user(h,31000,1);
        input(&h,31500,EV_SYN,SYN_DROPPED,0);
        user(h,31600,1);
        assert(!expire(&h,35000*MS,1));
        h.phase=WAIT_UP;
        user(h,36000,1);
        assert(!expire(&h,41000*MS,1));
        h.phase=READY;
        int64_t start=now_ns();
        user(h,0,1);
        int delay;
        while((delay=wait_ms(&h,now_ns()-start))>0) assert(poll(NULL,0,delay)==0);
        int64_t elapsed=now_ns()-start;
        assert(expire(&h,elapsed,1));
        assert(!expire(&h,elapsed+MS,1));
        printf("round %d: 1-1999 ms, rapid taps, repeat, stuck, dropped, rearm OK; real wait %.3f ms\n", round+1,elapsed/1e6);
    }
    return 0;
}
