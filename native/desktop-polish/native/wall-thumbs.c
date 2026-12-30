/* Build the small fixed-size GTK chooser cache only. Keep full-size assets untouched. */
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <stdio.h>
#include <string.h>
int main(int n, char **args) {
    for(int i=1;i<n;i++){
        const char *filename = args[i];
        gchar *basename=g_path_get_basename(filename);
        gchar *ext = strrchr(basename,'.');
        if(!ext)return 2;
        *ext=0;
        gchar *out=g_strdup_printf("%s-thumb.png",basename);
        GError *err=NULL;
        GdkPixbuf *p=gdk_pixbuf_new_from_file_at_scale(filename,400,225,TRUE,&err);
        if(!p || !gdk_pixbuf_save(p,out,"png",&err,"compression","8",NULL)){
            g_printerr("%s: %s\n",filename,err?err->message:"unknown image");
            g_clear_error(&err);
            return 1;
        }
        g_print("%s %dx%d\n",out,gdk_pixbuf_get_width(p),gdk_pixbuf_get_height(p));
        g_object_unref(p);g_free(out);g_free(basename);
    }
    return 0;
}
