/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <pango/pangocairo.h>
#include <unistd.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/resource.h>

static cairo_status_t output(void *v,const unsigned char *b,unsigned int n)
{
    (void)v;
    return fwrite(b,1,n,stdout)==n ? CAIRO_STATUS_SUCCESS : CAIRO_STATUS_WRITE_ERROR;
}
static void text(cairo_t *cr,const char *s,const char *font,double x,double y,int w,int h)
{
    PangoLayout *l=pango_cairo_create_layout(cr);
    PangoFontDescription *f=pango_font_description_from_string(font);
    pango_layout_set_font_description(l,f);
    pango_layout_set_width(l,w*PANGO_SCALE);
    pango_layout_set_height(l,h*PANGO_SCALE);
    pango_layout_set_spacing(l,3*PANGO_SCALE);
    pango_layout_set_wrap(l,PANGO_WRAP_WORD_CHAR);
    pango_layout_set_ellipsize(l,PANGO_ELLIPSIZE_END);
    pango_layout_set_text(l,s,-1);
    cairo_move_to(cr,x,y);
    pango_cairo_show_layout(cr,l);
    pango_font_description_free(f);g_object_unref(l);
}
static void page(cairo_t *cr,double inset,double radius)
{
    cairo_new_sub_path(cr);
    for(int q=0;q<4;q++){
        double x=(q==0||q==3)?177-inset-radius:3+inset+radius;
        double y=(q==0||q==1)?215-inset-radius:3+inset+radius;
        cairo_arc(cr,x,y,radius,q*G_PI_2,(q+1)*G_PI_2);
    }
    cairo_close_path(cr);
}
int main(int argc,char **argv)
{
    if((argc!=2 && argc!=3) || strlen(argv[1])>6)return 1;
    if(argc==3) {
        struct rlimit as={256*1024*1024,256*1024*1024},cpu={3,4},none={0,0};
        if(setrlimit(RLIMIT_CORE,&none) || setrlimit(RLIMIT_CPU,&cpu) || setrlimit(RLIMIT_AS,&as))return 1;
        int fd=open(argv[2],O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
        struct stat st;
        if(fd<0 || fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_size>130*1024*1024)return 1;
        if(dup2(fd,STDIN_FILENO)<0)return 1;
        if(fd!=STDIN_FILENO)close(fd);
    }
    char content[4097];
    size_t n=fread(content,1,4096,stdin);
    if(!n || memchr(content,0,n))return 1;
    content[n]=0;
    char *s=g_utf8_make_valid(content,n);
    cairo_surface_t *surface=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,180,220);
    cairo_t *cr=cairo_create(surface);
    cairo_set_source_rgb(cr,.70,.76,.84);
    page(cr,0,13);cairo_fill(cr);
    page(cr,2,11);cairo_clip(cr);
    cairo_set_source_rgb(cr,1.,1.,1.);cairo_paint(cr);
    const char *t=argv[1];
    if(!strcmp(t,"XLSX")||!strcmp(t,"CSV")||!strcmp(t,"ODS"))
        cairo_set_source_rgb(cr,.08,.53,.34);
    else if(!strcmp(t,"PPTX")||!strcmp(t,"ODP"))cairo_set_source_rgb(cr,.90,.37,.19);
    else if(!strcmp(t,"TXT")||!strcmp(t,"MD")||!strcmp(t,"LOG"))cairo_set_source_rgb(cr,.32,.42,.58);
    else cairo_set_source_rgb(cr,.13,.4,.81);
    cairo_rectangle(cr,0,0,180,44);cairo_fill(cr);
    cairo_set_source_rgb(cr,1.,1.,1.);
    text(cr,t,"DejaVu Sans Bold 15",17,12,145,32);
    cairo_rectangle(cr,15,53,150,151);cairo_clip(cr);
    cairo_set_source_rgb(cr,.15,.23,.33);
    text(cr,s,"Noto Sans CJK SC 11",16,54,149,148);
    cairo_destroy(cr);
    cairo_status_t ok=cairo_surface_write_to_png_stream(surface,output,NULL);
    cairo_surface_destroy(surface);
    g_free(s);
    return ok==CAIRO_STATUS_SUCCESS?0:1;
}
