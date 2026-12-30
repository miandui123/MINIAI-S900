/* SPDX-License-Identifier: GPL-2.0-or-later
 * Bounded to an icon view, not shared by unrelated folders or screens.
 * Pango's serial invalidates the cache on language, font and DPI changes. */
static PangoLayout *
s8_cached_name(GtkWidget *widget,const char *name,int width,int h,PangoAttrList *attrs)
{
    GHashTable *cache=g_object_get_data(G_OBJECT(widget),"s8-glyphs");
    if(!cache) {
        cache=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,g_object_unref);
        g_object_set_data_full(G_OBJECT(widget),"s8-glyphs",cache,(GDestroyNotify)g_hash_table_unref);
    }
    PangoContext *ctx=gtk_widget_get_pango_context(widget);
    gchar *id=g_strdup_printf("%u|%d|%d|%s",pango_context_get_serial(ctx),width,h,name?name:"");
    PangoLayout *text=g_hash_table_lookup(cache,id);
    if(text){
        PangoAttrList *previous=pango_layout_get_attributes(text);
        if((previous==attrs)||(previous && attrs && pango_attr_list_equal(previous,attrs))){
            g_free(id);if(attrs)pango_attr_list_unref(attrs);
            return g_object_ref(text);
        }
    }
    text=gtk_widget_create_pango_layout(widget,name?name:"");
    if(attrs){pango_layout_set_attributes(text,attrs);pango_attr_list_unref(attrs);}
    pango_layout_set_width(text,width*PANGO_SCALE);
    pango_layout_set_alignment(text,PANGO_ALIGN_CENTER);
    pango_layout_set_wrap(text,PANGO_WRAP_WORD_CHAR);
    pango_layout_set_ellipsize(text,PANGO_ELLIPSIZE_MIDDLE);
    pango_layout_set_single_paragraph_mode(text,TRUE);
    pango_layout_set_height(text,-2);
    gint ph;
    pango_layout_get_pixel_size(text,NULL,&ph);
    if (ph>h)pango_layout_set_height(text,-1);
    if(g_hash_table_size(cache)>=180)g_hash_table_remove_all(cache);
    g_hash_table_replace(cache,id,g_object_ref(text));
    return text;
}