/* SPDX-License-Identifier: GPL-2.0-or-later
 * One low-priority, bounded stream of thumbnails for the files in view.
 * No user documents, extracted words or frames are persisted. */
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
typedef struct {
    GWeakRef owner;
    gchar *path;
    guint64 changed,bytes;
    guint micros;
    gint px;
    guint64 ticket;
    GdkPixbuf *cover;
} S8Cover;
static GQueue queue_s8 = G_QUEUE_INIT;
static gboolean busy_s8;
static guint64 ticket_s8;
static gchar *helper_s8;
static void next_s8(void);
static guint later_s8;
static gboolean schedule_s8(gpointer data)
{
    (void)data;later_s8=0;next_s8();return G_SOURCE_REMOVE;
}
static void free_s8(gpointer data)
{
    S8Cover *c=data;
    g_weak_ref_clear(&c->owner);
    g_free(c->path);
    g_clear_object(&c->cover);
    g_free(c);
}
/* Lightweight type details over the final thumbnail, drawn once and cached.
 * PDF pages keep a pencil-thin edge on a white background. Video frames
 * retain a play affordance even with filename extensions hidden. */
static void s8_finish_thumb(S8Cover *tag,const gchar *name)
{
    if (!tag->cover || tag->px<35) return;
    const gchar *x=strrchr(name,'.');
    if (!x) return;
    ++x;
    gboolean pdf=!g_ascii_strcasecmp(x,"pdf");
    if (!pdf) {
        const gchar *const videos[]={"mp4","avi","mkv","mov","m4v","webm","mpg","ts","mpeg","flv","ogv",NULL};
        gboolean movie=FALSE;
        for (int k=0;videos[k];++k) if (!g_ascii_strcasecmp(x,videos[k])) {movie=TRUE;break;}
        if(!movie) return;
    }
    gint w=gdk_pixbuf_get_width(tag->cover),h=gdk_pixbuf_get_height(tag->cover);
    if (w<17 || h<15) return;
    cairo_surface_t *surface=cairo_image_surface_create(CAIRO_FORMAT_ARGB32,w,h);
    cairo_t *cr=cairo_create(surface);
    gdk_cairo_set_source_pixbuf(cr,tag->cover,0,0);cairo_paint(cr);
    if (pdf) {
        cairo_set_line_width(cr,1.);
        cairo_set_source_rgba(cr,.18,.24,.36,.25);
        cairo_rectangle(cr,.5,.5,w-1.,h-1.);cairo_stroke(cr);
        double n=MIN(w,h)*.29;
        cairo_set_source_rgb(cr,.87,.21,.19);
        cairo_move_to(cr,w,0);cairo_line_to(cr,w,n);
        cairo_line_to(cr,w-n,0);cairo_close_path(cr);cairo_fill(cr);
    } else {
        double r=MIN(MIN(w,h)*.30,MIN(17.,MAX(6.,tag->px*.12)));
        cairo_translate(cr,w-r-2,h-r-2);
        cairo_set_source_rgba(cr,.038,.054,.11,.80);
        cairo_arc(cr,0,0,r,0,G_PI*2);cairo_fill_preserve(cr);
        cairo_set_line_width(cr,.8);
        cairo_set_source_rgba(cr,1.,1.,1.,.85);cairo_stroke(cr);
        cairo_set_source_rgb(cr,1,1,1);
        cairo_move_to(cr,-r*.27,-r*.5);cairo_line_to(cr,r*.55,0);
        cairo_line_to(cr,-r*.27,r*.5);cairo_close_path(cr);cairo_fill(cr);
    }
    GdkPixbuf *newly=gdk_pixbuf_get_from_surface(surface,0,0,w,h);
    if (newly) {g_object_unref(tag->cover);tag->cover=newly;}
    cairo_destroy(cr);cairo_surface_destroy(surface);
}
static void done_s8(GObject *proc,GAsyncResult *res,gpointer data)
{
    S8Cover *c=data;
    GBytes *output=NULL;
    gboolean ok=g_subprocess_communicate_finish(G_SUBPROCESS(proc),res,&output,NULL,NULL);
    GObject *file=g_weak_ref_get(&c->owner);
    S8Cover *tag=file ? g_object_get_data(file,"s800-cover") : NULL;
    if(ok && file && tag && c->ticket==tag->ticket && g_subprocess_get_successful(G_SUBPROCESS(proc)) &&
          output && g_bytes_get_size(output)>15 && g_bytes_get_size(output)<600000) {
        GInputStream *s=g_memory_input_stream_new_from_bytes(output);
        tag->cover=gdk_pixbuf_new_from_stream_at_scale(s,tag->px,tag->px,TRUE,NULL,NULL);
        g_object_unref(s);
        s8_finish_thumb(tag,c->path);
        if(tag->cover)s800_file_refresh(file);
    }
    if(output)g_bytes_unref(output);
    g_clear_object(&file);
    free_s8(c);
    busy_s8=FALSE;
    next_s8();
}
/* Plain text only needs 4 KiB and a text layout. Use an already validated
 * descriptor and the same document renderer without two Python startups. */
static GSubprocess *fast_s8(S8Cover *c)
{
    const gchar *ext=strrchr(c->path,'.');
    if(!ext)return NULL;
    gchar *name=g_ascii_strup(ext+1,-1);
    if(strcmp(name,"TXT") && strcmp(name,"MD") && strcmp(name,"LOG") && strcmp(name,"CSV")){
        g_free(name);return NULL;
    }
    struct stat st;
    int fd=open(c->path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    if(fd<0||fstat(fd,&st)||!S_ISREG(st.st_mode)){
        if(fd>=0)close(fd);
        g_free(name);return NULL;
    }
    gchar *base=g_path_get_dirname(helper_s8),*app=g_build_filename(base,"media","sheet",NULL);
    GSubprocessLauncher *ctx=g_subprocess_launcher_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE|G_SUBPROCESS_FLAGS_STDERR_SILENCE);
    g_subprocess_launcher_take_fd(ctx,fd,3);
    GSubprocess *proc=g_subprocess_launcher_spawn(ctx,NULL,"/usr/bin/bwrap","--unshare-all","--die-with-parent",
          "--new-session","--clearenv","--setenv","LANG","C.UTF-8","--setenv","HOME","/tmp",
          "--dev","/dev","--proc","/proc","--tmpfs","/tmp","--ro-bind","/usr","/usr",
          "--ro-bind","/lib","/lib","--ro-bind","/etc/fonts","/etc/fonts",
          "--ro-bind-try","/var/cache/fontconfig","/var/cache/fontconfig",
          "--ro-bind",app,"/sheet","--ro-bind-fd","3","/input","--chdir","/tmp","--","/sheet",name,"/input",NULL);
    g_object_unref(ctx);
    g_free(name);g_free(base);g_free(app);
    return proc;
}
static void next_s8(void)
{
    while(!busy_s8 && !g_queue_is_empty(&queue_s8)) {
        S8Cover *c=g_queue_pop_head(&queue_s8);
        GObject *f=g_weak_ref_get(&c->owner);
        S8Cover *tag=f?g_object_get_data(f,"s800-cover"):NULL;
        GSubprocess *p=NULL;
        if(tag && c->ticket==tag->ticket)p=fast_s8(c);
        if(tag && c->ticket==tag->ticket && !p)
            p=g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE|G_SUBPROCESS_FLAGS_STDERR_SILENCE,
                               NULL,"/usr/bin/python3","-IB",helper_s8,"thumb",c->path,NULL);
        g_clear_object(&f);
        if(p) {
            busy_s8=TRUE;
            g_subprocess_communicate_async(p,NULL,NULL,done_s8,c);
            g_object_unref(p);
        }else free_s8(c);
    }
}
static gboolean is_s8_doc(const gchar *name) {
    if(!name)return FALSE;
    const gchar *ext=strrchr(name,'.');
    if(!ext||ext==name)return FALSE;
    static const gchar *allow[]={"mp4","avi","mkv","mov","m4v","webm","mpg","ts","mpeg","flv","ogv",
       "pdf","docx","pptx","xlsx","odt","ods","odp","txt","md","csv","log","rtf",NULL};
    for(int i=0;allow[i];++i)if(!g_ascii_strcasecmp(ext+1,allow[i]))return TRUE;
    return FALSE;
}
static GdkPixbuf *
s800_media_icon(ThunarFile *file,int size)
{
    if(!thunar_file_is_local(file) || thunar_file_is_directory(file))return NULL;
    GFileInfo *i=thunar_file_get_info(file);
    if(!i||g_file_info_get_file_type(i)!=G_FILE_TYPE_REGULAR||g_file_info_get_is_symlink(i)||
         !is_s8_doc(g_file_info_get_name(i)))return NULL;
    if(!helper_s8) {
        gchar *exe=g_file_read_link("/proc/self/exe",NULL);
        if(!exe)return NULL;
        gchar *p=g_path_get_dirname(exe);
        helper_s8=g_canonicalize_filename("../../preview.py",p);
        g_free(p);g_free(exe);
        if(!g_file_test(helper_s8,G_FILE_TEST_IS_REGULAR)) {
            g_free(helper_s8);helper_s8=g_strdup("");
        }
    }
    if(!*helper_s8)return NULL;
    guint64 bytes=thunar_file_get_size(file);
    guint64 updated=g_file_info_get_attribute_uint64(i,G_FILE_ATTRIBUTE_TIME_MODIFIED);
    guint micro=g_file_info_get_attribute_uint32(i,G_FILE_ATTRIBUTE_TIME_MODIFIED_USEC);
    if(!bytes || bytes>G_GUINT64_CONSTANT(34359738368))return NULL;
    S8Cover *tag=g_object_get_data(G_OBJECT(file),"s800-cover");
    gint px=CLAMP(size,24,200);
    if(tag && tag->bytes==bytes && tag->changed==updated && tag->micros==micro && tag->px==px)
        return tag->cover ? g_object_ref(tag->cover):NULL;
    S8Cover *c=g_new0(S8Cover,1);
    g_weak_ref_init(&c->owner,file);
    c->path=g_file_get_path(thunar_file_get_file(file));
    if(!c->path){free_s8(c);return NULL;}
    c->ticket=++ticket_s8;
    tag=g_new0(S8Cover,1);
    g_weak_ref_init(&tag->owner,NULL);
    tag->ticket=c->ticket;tag->changed=updated;tag->micros=micro;tag->bytes=bytes;tag->px=px;
    g_object_set_data_full(G_OBJECT(file),"s800-cover",tag,free_s8);
    if(queue_s8.length>=60){
        S8Cover *stale=g_queue_pop_head(&queue_s8);
        GObject *old=g_weak_ref_get(&stale->owner);
        if(old) {
            S8Cover *test=g_object_get_data(old,"s800-cover");
            if(test && test->ticket==stale->ticket) {
                g_object_set_data(old,"s800-cover",NULL);
                thunar_icon_factory_clear_pixmap_cache(THUNAR_FILE(old));
            }
            g_object_unref(old);
        }
        free_s8(stale);
    }
    g_queue_push_tail(&queue_s8,c);
    if(!busy_s8 && !later_s8)later_s8=g_timeout_add_full(G_PRIORITY_LOW,72,schedule_s8,NULL,NULL);
    return NULL;
}
