/* One-shot framebuffer viewer for the S800. No mode setting, no DRM master.
 * Load an exact P6 frame exported by the isolated S800 startup renderer. */
#include <fcntl.h>
#include <limits.h>
#include <linux/fb.h>
#include <linux/kd.h>
#include <linux/vt.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#define W 1672
#define H 941
#define HEADER "P6\n1672 941\n255\n"
#define N (sizeof(HEADER)-1+3*W*H)
#define FRAME "/usr/share/s800-startup/first.ppm"
static int frame_ok(int fd) {
    struct stat st;
    return !fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size==N;
}
static int valid(const struct fb_var_screeninfo *v, const struct fb_fix_screeninfo *f) {
    return !strncmp(f->id,"rockchipdrmfb",sizeof(f->id)) && v->xres>=320 && v->xres<=4096 &&
        v->yres>=200 && v->yres<=4096 && !v->xoffset && !v->yoffset &&
        v->xres<=v->xres_virtual && v->yres<=v->yres_virtual &&
        !v->rotate && !v->nonstd && !v->grayscale && v->bits_per_pixel==32 &&
        v->red.offset==16 && v->green.offset==8 && v->blue.offset==0 &&
        v->red.length==8 && v->green.length==8 && v->blue.length==8 &&
        f->type==FB_TYPE_PACKED_PIXELS && f->visual==FB_VISUAL_TRUECOLOR &&
        f->line_length>=4*v->xres && f->line_length<=32768 && !(f->line_length&3) &&
        f->smem_len>=(size_t)f->line_length*v->yres;
}
static uint32_t sample(const unsigned char *src,unsigned x,unsigned y) {
    const unsigned char *p=src+3*(y*W+x);
    return 0xff000000u|((uint32_t)p[0]<<16)|((uint32_t)p[1]<<8)|p[2];
}
static uint32_t mix(uint32_t a,uint32_t b,unsigned f) {
    const uint32_t rb=0xff00ffu, g=0xff00u;
    return 0xff000000u|(((((a&rb)*(256-f))+((b&rb)*f))>>8)&rb)|
           (((((a&g)*(256-f))+((b&g)*f))>>8)&g);
}
static void draw(const unsigned char *src,unsigned char *out,unsigned width,unsigned height,unsigned stride) {
    unsigned fit=(width*H+W/2)/W;
    if (fit>height || height-fit<=2) fit=height;
    unsigned top=(height-fit)/2;
    unsigned span=(fit*W*256u)/width;
    if (span>256u*H) span=256u*H;
    unsigned offset=(256u*H-span)/2;
    unsigned col[4096];
    for (unsigned x=0;x<width;x++) col[x]=x*(W-1)*256u/(width-1);
    for (unsigned y=0;y<height;y++) {
        uint32_t *row=(uint32_t *)(out+(size_t)y*stride);
        if (y<top || y>=top+fit) {
            for (unsigned x=0;x<width;x++) row[x]=0xff070326u;
            continue;
        }
        unsigned q=offset+(y-top)*(span-256)/(fit-1);
        unsigned y0=q>>8,y1=y0<H-1?y0+1:y0;
        for (unsigned x=0;x<width;x++) {
            unsigned x0=col[x]>>8,x1=x0<W-1?x0+1:x0;
            uint32_t a=mix(sample(src,x0,y0),sample(src,x1,y0),col[x]&255);
            uint32_t b=mix(sample(src,x0,y1),sample(src,x1,y1),col[x]&255);
            row[x]=mix(a,b,q&255);
        }
    }
}
int main(int argc,char **argv) {
    int test=argc==2 && !strcmp(argv[1],"--test");
    if (!test && argc!=1) return 2;
    int in=open(test?"first.ppm":FRAME,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(in<0 || !frame_ok(in)) return 3;
    const unsigned char *img=mmap(NULL,N,PROT_READ,MAP_PRIVATE,in,0);
    if(img==MAP_FAILED || memcmp(img,HEADER,sizeof(HEADER)-1)) return 4;
    img+=sizeof(HEADER)-1;
    if(test) {
        unsigned modes[][2]={{320,200},{1280,720},{1920,1080},{2560,1440},{3440,1440},{1920,1200},{3840,2160}};
        for (unsigned i=0;i<sizeof(modes)/sizeof(modes[0]);i++) {
            unsigned w=modes[i][0],h=modes[i][1],stride=4*w+32;
            unsigned char *buf=malloc((size_t)stride*h);
            if(!buf)return 5;
            memset(buf,0x5a,(size_t)stride*h);
            draw(img,buf,w,h,stride);
            for(unsigned y=0;y<h;y++) {
                if (buf[y*stride+3]!=255 || buf[y*stride+4*w-1]!=255)return 6;
                for(unsigned x=w*4;x<stride;x++) if(buf[y*stride+x]!=0x5a)return 7;
            }
            free(buf);
        }
        puts("7 modes OK");
        return 0;
    }
    struct timespec ts;
    if(clock_gettime(CLOCK_BOOTTIME,&ts) || ts.tv_sec>=90) return 8;
    int tty=open("/dev/tty1",O_RDWR|O_NOCTTY|O_CLOEXEC|O_NOFOLLOW);
    int mode=-1;
    struct vt_stat vt;
    if(tty<0 || ioctl(tty,KDGETMODE,&mode) || mode!=KD_TEXT ||
       ioctl(tty,VT_GETSTATE,&vt) || vt.v_active!=1) return 9;
    int fb=open("/dev/fb0",O_RDWR|O_CLOEXEC|O_NOFOLLOW);
    struct fb_var_screeninfo v;
    struct fb_fix_screeninfo f;
    if(fb<0 || ioctl(fb,FBIOGET_VSCREENINFO,&v) || ioctl(fb,FBIOGET_FSCREENINFO,&f))return 10;
    if(!valid(&v,&f))return 11;
    unsigned char *out=mmap(NULL,(size_t)v.yres*f.line_length,PROT_READ|PROT_WRITE,MAP_SHARED,fb,0);
    if(out==MAP_FAILED)return 12;
    if(write(tty,"\033[?25l",6)!=6)return 13;
    draw(img,out,v.xres,v.yres,f.line_length);
    return 0;
}
