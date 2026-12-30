/* SPDX-License-Identifier: GPL-2.0-or-later
 * S800 GTK 3 folder art. Both desktop components use the same bounded reader.
 * I/O runs outside GTK. Never open files or descend into subfolders.
 */
#pragma once
#include <gio/gio.h>
#include <dirent.h>
#include <fcntl.h>
#include <linux/openat2.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>

enum { S8_EMPTY, S8_FOLDER, S8_MIXED, S8_PAPER, S8_PHOTO, S8_MOVIE, S8_MUSIC,
       S8_CODE, S8_TABLE, S8_PDF, S8_ARCHIVE, S8_DOWNLOAD, S8_SCREEN, S8_COUNT };
typedef void (*S8Changed)(GObject *);
typedef struct {
    unsigned kind, revision;
    gboolean pending, valid;
    guint64 stamp;
#ifdef S8_WATCH
    GFileMonitor *monitor;
    S8Changed changed;
    gboolean invalidating;
#endif
} S8Preview;
typedef struct {
    GWeakRef ref;
    unsigned revision, kind;
    gboolean local;
    gchar *path;
    S8Changed changed;
} S8Query;
static GThreadPool *s8_pool;
static gint s8_outstanding;
#define S8_KEY "s800-folder-v1"
static const gchar *
s8_asset(unsigned kind) {
    static const gchar *names[S8_COUNT] = {
        "empty.png","folder.png","mixed.png","paper.png","photo.png","movie.png","music.png",
        "code.png","table.png","pdf.png","archive.png","download.png","screen.png"
    };
    static gchar *paths[S8_COUNT];
    static gboolean checked[S8_COUNT];
    if (kind>=S8_COUNT) return NULL;
    if (!checked[kind]) {
        /* Read only installed assets. A relocatable bin/ can keep its own
         * sibling folders/ tree. Never use a path from user settings. */
        gchar *self=g_file_read_link("/proc/self/exe",NULL);
        gchar *bin=self?g_path_get_dirname(self):NULL;
        gchar *root=bin?g_path_get_dirname(bin):NULL;
        gchar *dir=(root && g_strcmp0(bin,"/opt/m6-shell/bin")!=0)
            ? g_build_filename(root,"folders",NULL)
            : g_strdup("/opt/s800-desktop-v11/look/folders");
        gchar *p=g_build_filename(dir,names[kind],NULL);
        g_free(dir);g_free(root);g_free(bin);g_free(self);
        if (g_file_test(p,G_FILE_TEST_IS_REGULAR)) paths[kind]=p;
        else g_free(p);
        checked[kind]=TRUE;
    }
    return paths[kind];
}

static unsigned
s8_file_type(const char *name) {
    const char *ext=strrchr(name,'.');
    if (!ext || !ext[1] || strlen(ext)>10) return S8_PAPER;
    char suffix[13];
    g_snprintf(suffix,sizeof suffix,"|%s|",ext+1);
    for (char *s=suffix;*s;s++) *s=g_ascii_tolower(*s);
    if (strstr("|png|jpg|jpeg|avif|webp|heic|heif|tiff|tif|gif|svg|bmp|dng|raw|",suffix)) return S8_PHOTO;
    if (strstr("|mov|mp4|m4v|mkv|flv|avi|webm|mpg|mpeg|ts|wmv|",suffix)) return S8_MOVIE;
    if (strstr("|mp3|ogg|opus|m4a|alac|wav|aif|aiff|aac|flac|wma|",suffix)) return S8_MUSIC;
    if (strstr("|xls|xlsx|csv|ods|tsv|numbers|",suffix)) return S8_TABLE;
    if (strstr("|zip|gz|tgz|bz2|7z|rar|tar|xz|zst|",suffix)) return S8_ARCHIVE;
    if (strstr("|pdf|ppt|pptx|odp|",suffix)) return S8_PDF;
    if (strstr("|py|c|cpp|h|cs|hpp|rs|jsx|tsx|html|htm|go|java|lua|php|sh|js|mjs|css|vue|swift|",suffix)) return S8_CODE;
    return S8_PAPER;
}

static unsigned
s8_read_kind(const char *path, gboolean *local) {
    int base=open(g_get_home_dir(),O_RDONLY|O_CLOEXEC|O_DIRECTORY);
    if (base<0) return S8_EMPTY;
    struct open_how how={.flags=O_RDONLY|O_NONBLOCK|O_DIRECTORY|O_CLOEXEC,
                         .resolve=RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS|RESOLVE_NO_XDEV};
    int fd=syscall(SYS_openat2,base,path,&how,sizeof how);
    close(base);
    if (fd<0) return S8_EMPTY;
    DIR *d=fdopendir(fd);
    if (!d) {close(fd);return S8_EMPTY;}
    *local=TRUE;
    int entries=0,seen=0,folders=0,files=0;
    unsigned counts[S8_COUNT]={0};
    struct dirent *ent;
    while (entries++<64 && seen<16 && (ent=readdir(d))!=NULL) {
        if (ent->d_name[0]=='.') continue;
        if (ent->d_type==DT_DIR) folders++;
        else if (ent->d_type==DT_REG || ent->d_type==DT_UNKNOWN) {
            files++; counts[s8_file_type(ent->d_name)]++;
        } else if(ent->d_type==DT_LNK) {files++;counts[S8_PAPER]++;}
        else continue;
        ++seen;
    }
    closedir(d);
    if (!seen) return S8_EMPTY;
    if (folders) return files?S8_MIXED:S8_FOLDER;
    unsigned best=S8_PAPER;
    for (unsigned i=S8_PHOTO;i<=S8_ARCHIVE;i++)
        if (counts[i]>counts[best]) best=i;
    return best;
}

#ifdef S8_WATCH
/* Thunar watches its current directory. Only attach extra, nonrecursive
 * watchers for subfolders recently rendered at large icon sizes. */
static gint s8_watches;
static gboolean
s8_after_burst(gpointer data) {
    GObject *o=data;
    S8Preview *s=g_object_get_data(o,S8_KEY);
    if (s) {
        s->invalidating=FALSE;
        s->valid=FALSE;
        s->revision++;
        s->changed(o);
    }
    return G_SOURCE_REMOVE;
}
static void
s8_event(GFileMonitor *m, GFile *item, GFile *other, GFileMonitorEvent event, gpointer data) {
    (void)m;(void)item;(void)other;
    if(event!=G_FILE_MONITOR_EVENT_CREATED && event!=G_FILE_MONITOR_EVENT_DELETED &&
       event!=G_FILE_MONITOR_EVENT_MOVED_IN && event!=G_FILE_MONITOR_EVENT_MOVED_OUT &&
       event!=G_FILE_MONITOR_EVENT_RENAMED && event!=G_FILE_MONITOR_EVENT_MOVED) return;
    GObject *o=data;
    S8Preview *s=g_object_get_data(o,S8_KEY);
    if (s && !s->invalidating) {
        s->invalidating=TRUE;
        g_timeout_add_full(G_PRIORITY_DEFAULT_IDLE,65,s8_after_burst,g_object_ref(o),g_object_unref);
    }
}
static void
s8_attach(GObject *o,S8Preview *s,S8Query *q) {
    if (!q->local || s->monitor || g_atomic_int_get(&s8_watches)>=128) return;
    gchar *path=g_build_filename(g_get_home_dir(),q->path,NULL);
    GFile *f=g_file_new_for_path(path);
    s->monitor=g_file_monitor_directory(f,G_FILE_MONITOR_WATCH_MOVES,NULL,NULL);
    if (s->monitor) {
        g_atomic_int_inc(&s8_watches);
        s->changed=q->changed;
        g_signal_connect_object(s->monitor,"changed",G_CALLBACK(s8_event),o,0);
    }
    g_object_unref(f);
    g_free(path);
}
#endif

static void s8_release(gpointer data) {
    S8Preview *s=data;
#ifdef S8_WATCH
    if(s->monitor) {
        g_file_monitor_cancel(s->monitor);
        g_object_unref(s->monitor);
        g_atomic_int_add(&s8_watches,-1);
    }
#endif
    g_free(s);
}

/* Object state is owned exclusively by the GUI thread. A late response to a
 * move, deletion or rapid rename cannot apply to a new directory. */
static gboolean
s8_done(gpointer data) {
    S8Query *q=data;
    GObject *o=g_weak_ref_get(&q->ref);
    s8_outstanding--;
    if (o) {
        S8Preview *s=g_object_get_data(o,S8_KEY);
        if(s){
            s->pending=FALSE;
            gboolean stale=(s->revision!=q->revision);
            gboolean refresh=(stale || s->kind!=q->kind);
            if (!stale) {
                s->kind=q->kind;
                s->valid=TRUE;
#ifdef S8_WATCH
                s8_attach(o,s,q);
#endif
            }
            if (refresh) q->changed(o);
        }
        g_object_unref(o);
    }
    g_weak_ref_clear(&q->ref);
    g_free(q->path);
    g_free(q);
    return G_SOURCE_REMOVE;
}
static void
s8_run(gpointer data,gpointer unused) {
    (void)unused;
    S8Query *q=data;
    q->kind=s8_read_kind(q->path,&q->local);
    g_idle_add_full(G_PRIORITY_DEFAULT_IDLE,s8_done,q,NULL);
}

static inline void
s8_mark_dirty(GObject *o) {
    S8Preview *s=g_object_get_data(o,S8_KEY);
    if(s){s->revision++;s->valid=FALSE;}
}

static const gchar *
s8_folder_icon(GObject *o,GFile *file,GFileInfo *info,S8Changed changed) {
    if(!file || !info || !g_file_is_native(file) || g_file_info_get_is_symlink(info))return NULL;
    const gchar *path=g_file_peek_path(file);
    const gchar *home=g_get_home_dir();
    gsize len=strlen(home);
    if(!path || !g_str_has_prefix(path,home) || path[len]!='/' || !path[len+1] || strstr(path,"/."))return NULL;
    S8Preview *s=g_object_get_data(o,S8_KEY);
    if (!s) {
        s=g_new0(S8Preview,1);
        g_object_set_data_full(o,S8_KEY,s,s8_release);
    }
    guint64 stamp=(g_file_info_get_attribute_uint64(info,G_FILE_ATTRIBUTE_TIME_MODIFIED)<<20)
                  |g_file_info_get_attribute_uint32(info,G_FILE_ATTRIBUTE_TIME_MODIFIED_USEC);
    if(s->stamp!=stamp){s->stamp=stamp;s8_mark_dirty(o);}
    if(!s->valid && !s->pending && s8_outstanding<192) {
        if (!s8_pool) s8_pool=g_thread_pool_new(s8_run,NULL,2,FALSE,NULL);
        if (s8_pool) {
            S8Query *q=g_new0(S8Query,1);
            q->revision=s->revision;
            q->changed=changed;
            q->path=g_strdup(path+len+1);
            g_weak_ref_init(&q->ref,o);
            s->pending=TRUE;
            s8_outstanding++;
            g_thread_pool_push(s8_pool,q,NULL);
        }
    }
    return s8_asset(s->kind);
}
