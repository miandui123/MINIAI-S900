/* SPDX-License-Identifier: GPL-2.0-or-later
 * Per-client startup cursor. Let GTK schedule the native Xcursor frames on
 * the pointer surface, never redraw a desktop, grab input or poll for PIDs.
 * s800-progress accepts only a class hint. No filename goes over D-Bus.
 */
typedef struct {
    GdkWindow *surface;
    GdkCursor *previous;
} S8Tip;
static struct {
    S8Tip tips[2];
    GdkCursor *cursor;
    guint stop;
#ifdef S8_DESKTOP
    XfwScreen *screen;
    gulong active_id, open_id;
    gchar *match;
#else
    GtkWindow *owner;
    gulong focus_id, hide_id;
#endif
} s8_feedback;

static void
s8_progress_stop(void)
{
    if (!s8_feedback.cursor) return;
    if (s8_feedback.stop) g_source_remove(s8_feedback.stop);
#ifdef S8_DESKTOP
    if (s8_feedback.active_id)
        g_signal_handler_disconnect(s8_feedback.screen,s8_feedback.active_id);
    if (s8_feedback.open_id)
        g_signal_handler_disconnect(s8_feedback.screen,s8_feedback.open_id);
    g_clear_object(&s8_feedback.screen);
    g_clear_pointer(&s8_feedback.match,g_free);
#else
    if (s8_feedback.focus_id) g_signal_handler_disconnect(s8_feedback.owner,s8_feedback.focus_id);
    if (s8_feedback.hide_id) g_signal_handler_disconnect(s8_feedback.owner,s8_feedback.hide_id);
    g_clear_object(&s8_feedback.owner);
#endif
    for (guint i=0;i<G_N_ELEMENTS(s8_feedback.tips);++i) {
        S8Tip *p=&s8_feedback.tips[i];
        if (!p->surface) continue;
        /* A drag, a view change or an I-beam may already own this cursor. */
        if (!gdk_window_is_destroyed(p->surface) &&
                gdk_window_get_cursor(p->surface)==s8_feedback.cursor)
            gdk_window_set_cursor(p->surface,p->previous);
        g_clear_object(&p->surface);
        g_clear_object(&p->previous);
    }
    g_clear_object(&s8_feedback.cursor);
    memset(&s8_feedback,0,sizeof(s8_feedback));
}

static gboolean
s8_progress_timeout(gpointer data G_GNUC_UNUSED)
{
    s8_feedback.stop=0;
    s8_progress_stop();
    return G_SOURCE_REMOVE;
}

static void
s8_progress_place(guint slot, GdkWindow *surface)
{
    if (!surface || gdk_window_is_destroyed(surface)) return;
    S8Tip *p=&s8_feedback.tips[slot];
    p->surface=g_object_ref(surface);
    p->previous=gdk_window_get_cursor(surface);
    if (p->previous) g_object_ref(p->previous);
    gdk_window_set_cursor(surface,s8_feedback.cursor);
}

#ifdef S8_DESKTOP
static gboolean
s8_receives(XfwWindow *window)
{
    if (!window || xfw_window_is_minimized(window)) return FALSE;
    if (!s8_feedback.match) return !xfw_window_is_skip_tasklist(window);
    const gchar *const *ids=xfw_window_get_class_ids(window);
    for (guint i=0;ids && ids[i];++i) {
        gchar *key=g_ascii_strdown(ids[i],-1);
        gboolean found=strstr(key,s8_feedback.match)!=NULL;
        g_free(key);
        if (found) return TRUE;
    }
    return FALSE;
}

static void
s8_opened(XfwScreen *screen G_GNUC_UNUSED, XfwWindow *window, gpointer data G_GNUC_UNUSED)
{
    if (s8_receives(window)) s8_progress_stop();
}
static void
s8_focused(XfwScreen *screen, XfwWindow *old G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    if (s8_receives(xfw_screen_get_active_window(screen))) s8_progress_stop();
}
static void
s8_progress(GtkWidget *widget, XfwScreen *screen, const gchar *hint)
#else
static void
s8_lost_focus(GtkWindow *owner, GParamSpec *pspec G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    if (!gtk_window_is_active(owner)) s8_progress_stop();
}
static void
s8_hidden(GtkWidget *widget G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    s8_progress_stop();
}
static void
s8_progress(GtkWidget *widget)
#endif
{
    guint timeout=8500;
    s8_progress_stop();
    if (!widget) return;
    GtkWidget *top=gtk_widget_get_toplevel(widget);
    if (!GTK_IS_WINDOW(top) || !gtk_widget_get_mapped(top)) return;
#ifdef S8_DESKTOP
    if (!screen || !hint || !*hint || strlen(hint)>72) return;
#endif
    GdkWindow *base=gtk_widget_get_window(top);
    if (!base) return;
    GdkDisplay *display=gtk_widget_get_display(top);
    /* "progress" may become a server-side wp_cursor_shape with one
     * static frame. The Xcursor alias keeps the user's size, outline and
     * all 12 frames on the local pointer surface. */
    s8_feedback.cursor=gdk_cursor_new_from_name(display,"left_ptr_watch");
    if (!s8_feedback.cursor) s8_feedback.cursor=gdk_cursor_new_from_name(display,"progress");
    if (!s8_feedback.cursor) return;
    s8_progress_place(0,base);
    GdkEvent *event=gtk_get_current_event();
    if (event) {
        GdkWindow *source=gdk_event_get_window(event);
        if (source && source!=base && gdk_window_get_toplevel(source)==base)
            s8_progress_place(1,source);
        gdk_event_free(event);
    }
    gdk_display_flush(display);
#ifdef S8_DESKTOP
    s8_feedback.screen=g_object_ref(screen);
    const gchar *known[]={"thunar","firefox","wps","wechat","qq","workbuddy",
                          "libreoffice","mousepad","chatgpt","m6-browser","m6-computer","m6-settings",NULL};
    for (guint n=0;known[n];n++) {
        if (g_str_equal(known[n],hint)) {
            s8_feedback.match=g_strdup(hint);
            break;
        }
    }
    if (g_str_equal(hint,"thunar") || g_str_equal(hint,"m6-settings")) timeout=2500;
    else if (s8_feedback.match) timeout=11500;
    else if (g_str_equal(hint,"file")) timeout=6500;
    s8_feedback.active_id=g_signal_connect(screen,"active-window-changed",G_CALLBACK(s8_focused),NULL);
    s8_feedback.open_id=g_signal_connect(screen,"window-opened",G_CALLBACK(s8_opened),NULL);
#else
    s8_feedback.owner=g_object_ref(GTK_WINDOW(top));
    s8_feedback.focus_id=g_signal_connect(top,"notify::is-active",G_CALLBACK(s8_lost_focus),NULL);
    s8_feedback.hide_id=g_signal_connect(top,"hide",G_CALLBACK(s8_hidden),NULL);
#endif
    s8_feedback.stop=g_timeout_add(timeout,s8_progress_timeout,NULL);
}
