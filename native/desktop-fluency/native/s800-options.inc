/* SPDX-License-Identifier: GPL-2.0-or-later
 * Only the desktop's "More" submenu needs the older providers. Never
 * resolve a template, mount, or application list on a simple desktop click. */
typedef struct {
    GWeakRef manager;
    GWeakRef desktop;
    GWeakRef root;
    gint row, col;
    gboolean populated;
} S8More;

static void s8_more_free(gpointer data) {
    S8More *ctx=data;
    g_weak_ref_clear(&ctx->manager);
    g_weak_ref_clear(&ctx->desktop);
    g_weak_ref_clear(&ctx->root);
    g_free(ctx);
}

static void s8_fill_more(GtkWidget *unused, GtkWidget *more) {
    (void)unused;
    S8More *ctx=g_object_get_data(G_OBJECT(more),"s8-more");
    if (!ctx || ctx->populated) return;
    ctx->populated=TRUE;
    XfdesktopFileIconManager *manager=g_weak_ref_get(&ctx->manager);
    XfceDesktop *desktop=g_weak_ref_get(&ctx->desktop);
    GtkWidget *root=g_weak_ref_get(&ctx->root);
    if (manager && desktop && root && gtk_widget_get_mapped(root) && !gtk_widget_in_destruction(root)) {
        MonitorData *md=g_hash_table_lookup(manager->monitor_data, xfce_desktop_get_monitor(desktop));
        GList *selected=g_object_get_data(G_OBJECT(root),"--xfdesktop-icon-list");
        if (md && selected && !selected->next && selected->data==manager->desktop_icon) {
            g_object_set_data(G_OBJECT(more),"--xfdesktop-icon-list",selected);
            s8_menu_fill(more,manager,desktop,md,selected,ctx->row,ctx->col);
        }
    }
    g_clear_object(&root);
    g_clear_object(&desktop);
    g_clear_object(&manager);
}

static void s8_lazy_more(GtkWidget *root, XfdesktopFileIconManager *manager,
                         XfceDesktop *desktop, gint row, gint col) {
    GtkWidget *more=g_object_get_data(G_OBJECT(root),"m6-more");
    if (!more) return;
    S8More *ctx=g_new0(S8More,1);
    g_weak_ref_init(&ctx->root,root);
    g_weak_ref_init(&ctx->manager,manager);
    g_weak_ref_init(&ctx->desktop,desktop);
    ctx->row=row;
    ctx->col=col;
    g_object_set_data_full(G_OBJECT(more),"s8-more",ctx,s8_more_free);
    GtkWidget *item=gtk_menu_get_attach_widget(GTK_MENU(more));
    if (item) g_signal_connect_object(item,"select",G_CALLBACK(s8_fill_more),more,0);
    g_signal_connect(more,"show",G_CALLBACK(s8_fill_more),more);
}
