/* Thunar and Xfdesktop use the same local-file menu provider. */
#include <thunarx/thunarx.h>
typedef struct { GObject base; } MiniArchive;
typedef struct { GObjectClass base; } MiniArchiveClass;
static void arch_iface(ThunarxMenuProviderIface *iface);
THUNARX_DEFINE_TYPE_WITH_CODE(MiniArchive, mini_archive, G_TYPE_OBJECT,
    THUNARX_IMPLEMENT_INTERFACE(THUNARX_TYPE_MENU_PROVIDER,arch_iface))
static void mini_archive_class_init(MiniArchiveClass *klass) {}
static void mini_archive_init(MiniArchive *a) {}
static void start_action(ThunarxMenuItem *item,gpointer data) {
    gchar **argv=g_object_get_data(G_OBJECT(item),"args");
    GError *err=NULL;
    if (!g_spawn_async(NULL,argv,NULL,G_SPAWN_DEFAULT,NULL,NULL,NULL,&err)) {
        g_warning("Archive: %s",err->message); g_error_free(err);
    }
}
static ThunarxMenuItem *action(const char *id,const char *title,const char *icon,GPtrArray *paths){
    gchar *name=g_strconcat("MiniArchive::",id,NULL);
    ThunarxMenuItem *mi=thunarx_menu_item_new(name,title,title,icon);
    g_free(name);
    gchar **argv=g_new0(gchar*,paths->len+5);
    argv[0]=g_strdup("/usr/bin/python3");
    argv[1]=g_strdup("-IB");
    argv[2]=g_strdup("/opt/miniai-fix82/archive.py");
    argv[3]=g_strdup(id);
    for (guint i=0;i<paths->len;i++) argv[i+4]=g_strdup(paths->pdata[i]);
    g_object_set_data_full(G_OBJECT(mi),"args",argv,(GDestroyNotify)g_strfreev);
    g_signal_connect(mi,"activate",G_CALLBACK(start_action),NULL);
    return mi;
}
static GList *get_items(ThunarxMenuProvider *provider,GtkWidget *window,GList *files){
    if (!files) return NULL;
    GPtrArray *paths=g_ptr_array_new_with_free_func(g_free);
    GList *items=NULL;
    for (GList *n=files;n;n=n->next){
        GFile *file=thunarx_file_info_get_location(n->data);
        if (!file) goto out;
        gchar *s=g_file_get_path(file);
        g_object_unref(file);
        if (!s) goto out;
        g_ptr_array_add(paths,s);
    }
    if (paths->len==1 && !thunarx_file_info_is_directory(files->data)){
        gchar *s=g_ascii_strdown(paths->pdata[0],-1);
        const char *ext[]={".zip",".7z",".rar",".tar",".tgz",".tar.gz",".tar.bz2",".tar.xz",".tar.zst",".tbz2",".txz",NULL};
        for(int i=0;ext[i];i++) if (g_str_has_suffix(s,ext[i])){
            items=g_list_append(items,action("extract","解压到同名文件夹","folder-new",paths));
            items=g_list_append(items,action("choose","全部解压到…","folder-open",paths));
            break;
        }
        g_free(s);
    }
    items=g_list_append(items,action("zip","压缩为 ZIP 文件","package-x-generic",paths));
out:
    g_ptr_array_unref(paths);
    return items;
}
static void arch_iface(ThunarxMenuProviderIface *iface){iface->get_file_menu_items=get_items;}
static GType types[1];
G_MODULE_EXPORT void thunar_extension_initialize(ThunarxProviderPlugin *plugin){
    mini_archive_register_type(plugin); types[0]=mini_archive_get_type();
}
G_MODULE_EXPORT void thunar_extension_shutdown(void){}
G_MODULE_EXPORT void thunar_extension_list_types(const GType **out,gint *n){*out=types; *n=1;}
