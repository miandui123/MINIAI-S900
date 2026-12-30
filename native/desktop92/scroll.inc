/* SPDX-License-Identifier: GPL-2.0-or-later
 * The icon view receives the event only while the pointer is on the desktop.
 * On Wayland GTK3 delivers a smooth delta even for a notched wheel. */
static gboolean
m6_apply_zoom(gpointer data)
{
    XfdesktopIconView *view = XFDESKTOP_ICON_VIEW(data);
    view->wheel_timer = 0;
    if (view->channel && view->wheel_target != view->icon_size)
        xfconf_channel_set_uint(view->channel, DESKTOP_ICONS_ICON_SIZE_PROP, view->wheel_target);
    return G_SOURCE_REMOVE;
}

static gboolean
m6_desktop_scroll(GtkWidget *widget, GdkEventScroll *event)
{
    XfdesktopIconView *view = XFDESKTOP_ICON_VIEW(widget);
    const guint ignored = GDK_SHIFT_MASK | GDK_MOD1_MASK | GDK_SUPER_MASK | GDK_MOD4_MASK
                        | GDK_BUTTON1_MASK | GDK_BUTTON2_MASK | GDK_BUTTON3_MASK;
    if (!(event->state & GDK_CONTROL_MASK) || (event->state & ignored)
        || view->definitely_dragging || view->definitely_rubber_banding || view->maybe_begin_drag) {
        view->wheel_delta = 0.0;
        return FALSE;
    }

    gint steps;
    if (event->direction == GDK_SCROLL_SMOOTH) {
        gdouble dx, dy;
        if (!gdk_event_get_scroll_deltas((GdkEvent *)event, &dx, &dy) || ABS(dx) > ABS(dy))
            return FALSE;
        if (dy == 0.0) {
            view->wheel_delta = 0.0;
            return TRUE;
        }
        /* Common wheel devices report either 10 or 15 logical pixels per
         * notch. Keep fractional movement on high resolution devices. */
        GdkDevice *source = gdk_event_get_source_device((GdkEvent *)event);
        if (source && gdk_device_get_source(source) == GDK_SOURCE_MOUSE && ABS(dy) >= 1.0) {
            dy = dy < 0.0 ? -1.0 : 1.0;
            view->wheel_delta = 0.0;
        }
        if ((guint32)(event->time - view->wheel_time) > 250 || view->wheel_delta * dy < 0)
            view->wheel_delta = 0.0;
        view->wheel_time = event->time;
        view->wheel_delta += dy;
        steps = (gint)CLAMP(view->wheel_delta, -14.0, 14.0);
        if (steps == 0)
            return TRUE;
        view->wheel_delta = CLAMP(view->wheel_delta, -14.0, 14.0) - steps;
    } else if (event->direction == GDK_SCROLL_UP || event->direction == GDK_SCROLL_DOWN) {
        view->wheel_delta = 0.0;
        steps = event->direction == GDK_SCROLL_UP ? -1 : 1;
    } else {
        return FALSE;
    }

    /* Group adjacent ticks. Never wait for a previous asynchronous settings
     * write to determine the next size. */
    if (!view->wheel_timer) {
        view->wheel_target = view->icon_size;
        view->wheel_timer = g_timeout_add(64, m6_apply_zoom, view);
    }
    view->wheel_target = CLAMP(view->wheel_target - 4 * steps, 32, 88);
    return TRUE;
}
