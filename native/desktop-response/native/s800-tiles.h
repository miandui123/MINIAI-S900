/* SPDX-License-Identifier: GPL-2.0-or-later
 * Keep only the fixed S800 folder artwork between file windows. No file,
 * location, thumbnail, history, user-selected icon or GtkWindow is retained.
 * Paths come from the private s8_asset() table. A hit always passes the same
 * pointer, never user-provided text. Cross-window cache <= 13 x 128^2 x 4.
 */
static struct {
    GdkPixbuf *image;
    gint pixels;
} s8_tiles[S8_COUNT];
static guint s8_queue_source;
static guint s8_next_tile;
static gboolean s8_prepared;

static GdkPixbuf *
s8_tile(ThunarIconFactory *factory, const gchar *path, gint size, gint scale)
{
    if (!path || size<32 || size>128 || scale<1 || scale>128/size)
        return NULL;
    for (guint i=0;i<S8_COUNT;++i) {
        if (path!=s8_asset(i)) continue;
        if (!s8_tiles[i].image || s8_tiles[i].pixels!=size*scale) {
            GdkPixbuf *icon=thunar_icon_factory_load_from_file(factory,path,size,scale);
            if (!icon) return NULL;
            g_clear_object(&s8_tiles[i].image);
            s8_tiles[i].image=icon;
            s8_tiles[i].pixels=size*scale;
        }
        return g_object_ref(s8_tiles[i].image);
    }
    return NULL;
}

static gboolean
s8_one_tile(gpointer data)
{
    /* Yield after every icon. If a real window has already filled a slot,
     * don't replace it with the default scale. */
    guint slot=s8_next_tile++;
    if (!s8_tiles[slot].image) {
        ThunarIconFactory *factory=THUNAR_ICON_FACTORY(data);
        GdkPixbuf *image=s8_tile(factory,s8_asset(slot),64,1);
        g_clear_object(&image);
    }
    if (s8_next_tile<S8_COUNT) return G_SOURCE_CONTINUE;
    s8_queue_source=0;
    return G_SOURCE_REMOVE;
}

void s8_warm_tiles(gboolean stop);
void
s8_warm_tiles(gboolean stop)
{
    if (stop) {
        if (s8_queue_source) g_source_remove(s8_queue_source);
        s8_queue_source=0;
        for (guint i=0;i<S8_COUNT;++i)
            g_clear_object(&s8_tiles[i].image);
    } else if (!s8_prepared) {
        s8_prepared=TRUE;
        s8_queue_source=g_timeout_add_full(G_PRIORITY_LOW,47,s8_one_tile,
            thunar_icon_factory_get_default(),g_object_unref);
    }
}
