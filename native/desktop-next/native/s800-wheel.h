/* SPDX-License-Identifier: GPL-2.0-or-later
 * Only convert notched mouse-wheel steps. A touchpad has its own kinetic
 * scroll path and the existing native accelerators always have priority. */
#ifdef S800_WHEEL_PROFILE
static gboolean s8_draw_probe(GtkWidget *w,cairo_t *c,gpointer stage)
{
    g_printerr("M %ld %s\n",(long)g_get_monotonic_time(),(const char*)stage);
    return FALSE;
}
#endif
typedef struct {
    gdouble start, target, last;
    gint64 anchor;
    guint id;
} S8Wheel;

static gboolean
s8_wheel_frame(GtkWidget *widget, GdkFrameClock *clock, gpointer user_data)
{
#ifdef S800_WHEEL_PROFILE
    g_printerr("M %ld frame %ld\n",(long)g_get_monotonic_time(),(long)gdk_frame_clock_get_frame_time(clock));
#endif
    S8Wheel *s=user_data;
    GtkAdjustment *a=gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(widget));
    if (ABS(gtk_adjustment_get_value(a)-s->last)>.55) {
        s->id=0;
        return G_SOURCE_REMOVE;
    }
    gdouble t=CLAMP((gdk_frame_clock_get_frame_time(clock)-s->anchor)/113000.,0.,1.);
    gdouble step=1.-(1.-t)*(1.-t)*(1.-t);
    gtk_adjustment_set_value(a,s->start+(s->target-s->start)*step);
    s->last=gtk_adjustment_get_value(a);
    if(t>=1. || ABS(s->target-s->last)<.4){
        s->id=0;
        return G_SOURCE_REMOVE;
    }
    return G_SOURCE_CONTINUE;
}

static gboolean
s8_enable_wheel(GtkWidget *w)
{
    static gint64 then=0;
    static gboolean use=TRUE;
    gint64 now=g_get_monotonic_time();
    gboolean gtk=TRUE;
    g_object_get(gtk_widget_get_settings(w),"gtk-enable-animations",&gtk,NULL);
    if (!gtk) return FALSE;
    if(now-then>2000000) {
        then=now;
        gchar *fn=g_build_filename(g_get_user_config_dir(),"m6-shell.json",NULL);
        gchar *body=NULL;
        if(g_file_get_contents(fn,&body,NULL,NULL))
            use=!g_regex_match_simple("\"motion\"\\s*:\\s*false",body,0,0);
        g_free(fn);g_free(body);
    }
    return use;
}

static gboolean
s8_wheel(GtkWidget *w, GdkEventScroll *e)
{
    if (e->state&(GDK_SHIFT_MASK|GDK_CONTROL_MASK|GDK_MOD1_MASK|GDK_BUTTON1_MASK) ||
        !GTK_IS_SCROLLED_WINDOW(w)) return FALSE;
    GdkDevice *device=gdk_event_get_source_device((GdkEvent *)e);
    if(device && gdk_device_get_source(device)!=GDK_SOURCE_MOUSE) return FALSE;
    gdouble dy=0;
    switch(e->direction){
        case GDK_SCROLL_UP:dy=-1;break;
        case GDK_SCROLL_DOWN:dy=1;break;
        case GDK_SCROLL_SMOOTH:
            if(ABS(e->delta_x)>.001 || ABS(e->delta_y)<.001)return FALSE;
            dy=CLAMP(e->delta_y,-4.,4.);break;
        default:return FALSE;
    }
    GtkAdjustment *a=gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(w));
    gdouble lo=gtk_adjustment_get_lower(a), page=gtk_adjustment_get_page_size(a);
    gdouble hi=gtk_adjustment_get_upper(a)-page, here=gtk_adjustment_get_value(a);
    if(hi<=lo || !s8_enable_wheel(w))return FALSE;
    S8Wheel *s=g_object_get_data(G_OBJECT(w),"s8-wheel");
    if(!s){
#ifdef S800_WHEEL_PROFILE
        g_signal_connect(gtk_widget_get_toplevel(w),"draw",G_CALLBACK(s8_draw_probe),"draw");
        g_signal_connect_after(gtk_widget_get_toplevel(w),"draw",G_CALLBACK(s8_draw_probe),"end");
#endif
        s=g_new0(S8Wheel,1);
        g_object_set_data_full(G_OBJECT(w),"s8-wheel",s,g_free);
    }
#ifdef S800_WHEEL_PROFILE
    g_printerr("M %ld input %d %.2f\n",(long)g_get_monotonic_time(),(int)e->direction,dy);
#endif
    gdouble more=s->id && ABS(s->last-here)<.6 && (s->target-here)*dy>0 ? s->target-here : 0;
    gdouble step=CLAMP(page*.155,53.,109.);
    gdouble dest=CLAMP(here+CLAMP(more+step*dy,-step*4.,step*4.),lo,hi);
    if(s->id) gtk_widget_remove_tick_callback(w,s->id);
    s->id=0;
    if(ABS(dest-here)<.01)return TRUE;
    /* Move on the input event itself, then decelerate on frame boundaries. */
    gtk_adjustment_set_value(a,here+(dest-here)*.20);
    s->start=s->last=gtk_adjustment_get_value(a);
    s->target=dest;
    s->anchor=g_get_monotonic_time();
    s->id=gtk_widget_add_tick_callback(w,s8_wheel_frame,s,NULL);
    return TRUE;
}
