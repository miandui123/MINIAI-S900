/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Retain the source pixels while zooming. Scale each size directly from
 * the source, never from a previous zoom result. */
static cairo_surface_t *
m6_icon_surface(XfdesktopIconView *icon_view, GdkPixbuf *source)
{
    gint scale = gtk_widget_get_scale_factor(GTK_WIDGET(icon_view));
    GdkPixbuf *pix = exo_gdk_pixbuf_scale_down(source, TRUE, ICON_WIDTH * scale, ICON_SIZE * scale);
    cairo_surface_t *result = gdk_cairo_surface_create_from_pixbuf(pix, scale,
                                                                  gtk_widget_get_window(GTK_WIDGET(icon_view)));
    g_object_unref(pix);
    return result;
}

/* A normal Ctrl+wheel zoom doesn't move files between slots. Keep each
 * ViewItem (selection, cached pixels, row, column) if all icons still fit.
 * Hand overflow, unplaced items and monitor changes to the XFCE manager. */
static gboolean
m6_resize_existing_grid(XfdesktopIconView *icon_view)
{
    if (!icon_view->grid_layout || !icon_view->items)
        return FALSE;
    GtkAllocation allocation;
    GridParams params;
    gtk_widget_get_allocation(GTK_WIDGET(icon_view), &allocation);
    if (!_xfdesktop_icon_view_build_grid_params(icon_view, &allocation, &params))
        return FALSE;
    for (GList *l = icon_view->items; l; l = l->next) {
        ViewItem *item = l->data;
        if (!item->placed || item->row < 0 || item->col < 0
            || item->row >= params.nrows || item->col >= params.ncols)
            return FALSE;
    }
    ViewItem **next = g_malloc0(grid_layout_bytes(params.nrows, params.ncols));
    for (GList *l = icon_view->items; l; l = l->next) {
        ViewItem *item = l->data;
        next[item->col * params.nrows + item->row] = item;
    }
    g_free(icon_view->grid_layout);
    icon_view->grid_layout = next;
    icon_view->nrows = params.nrows;
    icon_view->ncols = params.ncols;
    icon_view->xmargin = params.xmargin;
    icon_view->ymargin = params.ymargin;
    icon_view->xspacing = params.xspacing;
    icon_view->yspacing = params.yspacing;
    g_signal_emit(G_OBJECT(icon_view), __signals[SIG_RESIZE_EVENT], 0, NULL);
    return TRUE;
}
