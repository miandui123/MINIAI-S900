/* SPDX-License-Identifier: GPL-2.0-or-later
 * Frame-clock driven hover. The view owns the tick, so a deleted/moved file
 * never leaves a callback holding its ViewItem. No idle frame subscription.
 */
#pragma once

static gboolean
s8_tick(GtkWidget *widget, GdkFrameClock *clock, gpointer data) {
    (void)clock; (void)data;
    XfdesktopIconView *v=XFDESKTOP_ICON_VIEW(widget);
    gboolean pending=FALSE;
    const gint64 now=g_get_monotonic_time();
    for (GList *l=v->items;l;l=l->next) {
        ViewItem *it=l->data;
        if (!it->s8_t0) continue;
        const gboolean in=(v->item_under_pointer==it);
        const double t=CLAMP((now-it->s8_t0)/(in ? 68000.0 : 82000.0),0.0,1.0);
        const double rest=(1.0-t)*(1.0-t);
        it->s8_alpha=(in ? 1.0-rest : 0.0)+it->s8_initial*rest;
        if (t>=1.0 || !it->placed) it->s8_t0=0;
        else pending=TRUE;
        if (it->placed) xfdesktop_icon_view_invalidate_item(v,it,FALSE);
    }
    if (!pending) v->s8_tick_id=0;
    return pending;
}
static void
s8_fade(XfdesktopIconView *v,ViewItem *it,gboolean in) {
    if (!it) return;
    gboolean motion=FALSE;
    g_object_get(gtk_widget_get_settings(GTK_WIDGET(v)),"gtk-enable-animations",&motion,NULL);
    if (!motion || !gtk_widget_get_mapped(GTK_WIDGET(v))) {
        it->s8_t0=0;
        it->s8_alpha=in ? 1.0 : 0.0;
        return;
    }
    it->s8_initial=it->s8_alpha=in?MAX(0.46,it->s8_alpha):it->s8_alpha;
    it->s8_t0=g_get_monotonic_time();
    if (!v->s8_tick_id) v->s8_tick_id=gtk_widget_add_tick_callback(GTK_WIDGET(v),s8_tick,NULL,NULL);
}
static void
s8_paint_tile(cairo_t *cr, ViewItem *it, const GdkRectangle *slot) {
    if (!it->selected && it->s8_alpha<=0) return;
    const double h=MIN(slot->height-3.0,MAX(it->text_extents.y+it->text_extents.height+4.0,
                                           it->icon_extents.y+it->icon_extents.height+6.0));
    const double w=slot->width-5.0, r=MIN(11.0,MIN(h,w)/6.0);
    if (r<=0.0) return;
    const double x=slot->x+2.5, y=slot->y+1.5;
    cairo_save(cr);
    cairo_new_path(cr);
    cairo_arc(cr,x+w-r,y+r,r,-G_PI_2,0);
    cairo_arc(cr,x+w-r,y+h-r,r,0,G_PI_2);
    cairo_arc(cr,x+r,y+h-r,r,G_PI_2,G_PI);
    cairo_arc(cr,x+r,y+r,r,G_PI,3*G_PI_2);
    cairo_close_path(cr);
    if (it->selected) cairo_set_source_rgba(cr,.27,.56,.95,.33+.07*it->s8_alpha);
    else cairo_set_source_rgba(cr,.87,.93,1.0,.16*it->s8_alpha);
    cairo_fill_preserve(cr);
    cairo_set_line_width(cr,1.0);
    cairo_set_source_rgba(cr,.97,.99,1.0,it->selected?.52:.24*it->s8_alpha);
    cairo_stroke(cr);
    cairo_restore(cr);
}
