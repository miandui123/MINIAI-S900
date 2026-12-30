/* SPDX-License-Identifier: GPL-2.0-or-later
 * One directory-free window scaffold for the session daemon. Never register
 * it in GtkApplication or present it until a real request consumes it.
 * Do not keep an opened directory, a selection, or a history stack alive. */
static GtkWidget *s8_empty;
static guint s8_delay;
static gboolean s8_stopping;
static gint64 s8_when;
static gint s8_w,s8_h;
static gboolean s8_max;
static gboolean s8_size_changed(void)
{
    ThunarPreferences *pref=thunar_preferences_get();
    gint width=0,height=0;
    gboolean maximized=FALSE;
    g_object_get(pref,"last-window-width",&width,"last-window-height",&height,
                 "last-window-maximized",&maximized,NULL);
    g_object_unref(pref);
    gboolean different=width!=s8_w || height!=s8_h || s8_max!=maximized;
    s8_w=width;s8_h=height;s8_max=maximized;
    return different;
}
static gboolean s8_make_empty(gpointer data)
{
    ThunarApplication *app=THUNAR_APPLICATION(data);
    s8_delay=0;
    if (!app->daemon || s8_stopping || s8_empty) return G_SOURCE_REMOVE;
    if (!gdk_screen_get_default()) return G_SOURCE_REMOVE;
    s8_empty=g_object_new(THUNAR_TYPE_WINDOW,"screen",gdk_screen_get_default(),NULL);
    g_object_add_weak_pointer(G_OBJECT(s8_empty),(gpointer *)&s8_empty);
    s8_when=g_get_monotonic_time();
    (void)s8_size_changed();
    GtkWidget *box=gtk_bin_get_child(GTK_BIN(s8_empty));
    if (box) {
        GtkRequisition req;
        gtk_widget_get_preferred_size(box,&req,NULL);
    }
    return G_SOURCE_REMOVE;
}
static void s8_schedule_empty(ThunarApplication *app)
{
    if (app->daemon && !s8_stopping && !s8_empty && !s8_delay &&
        !g_getenv("S800_NO_FILE_WARMUP"))
        s8_delay=g_timeout_add_full(G_PRIORITY_LOW,410,s8_make_empty,app,NULL);
}
static GtkWidget *s8_use_empty(const gchar *role,GdkScreen *screen)
{
    GtkWidget *result=s8_empty;
    if (!result) return NULL;
    g_object_remove_weak_pointer(G_OBJECT(result),(gpointer *)&s8_empty);
    s8_empty=NULL;
    if (gtk_window_get_screen(GTK_WINDOW(result))!=screen || s8_size_changed() ||
        gtk_widget_get_mapped(result) || g_get_monotonic_time()-s8_when>G_GINT64_CONSTANT(7200)*G_USEC_PER_SEC) {
        gtk_widget_destroy(result);
        return NULL;
    }
    gtk_window_set_role(GTK_WINDOW(result),role);
    return result;
}
static void s8_finish_empty(void)
{
    s8_stopping=TRUE;
    if (s8_delay) {g_source_remove(s8_delay);s8_delay=0;}
    if (s8_empty) {
        GtkWidget *w=s8_empty;
        g_object_remove_weak_pointer(G_OBJECT(w),(gpointer *)&s8_empty);
        s8_empty=NULL;
        gtk_widget_destroy(w);
    }
}
