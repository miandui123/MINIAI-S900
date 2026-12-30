/* SPDX-License-Identifier: GPL-2.0-or-later
 * Vertical Thunar icon view. Only shape the text for a visible cell.
 * No change to the file, its model name, search, accessible name or editor.
 */
#pragma once
static gboolean
s800_draw_filename(GtkCellRenderer *cell, cairo_t *cr, GtkWidget *widget,
                   const GdkRectangle *rect, GtkCellRendererState flags) {
    gint w,h,xpad,ypad;
    gtk_cell_renderer_get_fixed_size(cell,&w,&h);
    if(w<=0 || h<=0)return FALSE;
    gtk_cell_renderer_get_padding(cell,&xpad,&ypad);
    gint width=rect->width-2*xpad;
    if(width<2)return FALSE;
    gchar *name=NULL;
    PangoAttrList *attrs=NULL;
    GdkRGBA *fg=NULL;
    gboolean has_fg=FALSE;
    g_object_get(cell,"text",&name,"attributes",&attrs,"foreground-set",&has_fg,NULL);
    if(has_fg)g_object_get(cell,"foreground-rgba",&fg,NULL);
    /* Embedded newlines are still present in properties and rename. */
    if(name)for (char *c=name;*c;c++) if(*c=='\n' || *c=='\r' || *c=='\t') *c=' ';
    PangoLayout *text=gtk_widget_create_pango_layout(widget,name?name:"");
    if (attrs) {pango_layout_set_attributes(text,attrs);pango_attr_list_unref(attrs);}
    pango_layout_set_width(text,width*PANGO_SCALE);
    pango_layout_set_alignment(text,PANGO_ALIGN_CENTER);
    pango_layout_set_wrap(text,PANGO_WRAP_WORD_CHAR);
    pango_layout_set_ellipsize(text,PANGO_ELLIPSIZE_MIDDLE);
    pango_layout_set_single_paragraph_mode(text,TRUE);
    pango_layout_set_height(text,-2);
    gint ph;
    pango_layout_get_pixel_size(text,NULL,&ph);
    if (ph>rect->height-ypad+1) pango_layout_set_height(text,-1);
    cairo_save(cr);
    gdk_cairo_rectangle(cr,rect);
    cairo_clip(cr);
    GtkStyleContext *style=gtk_widget_get_style_context(widget);
    GdkRGBA ink;
    gtk_style_context_get_color(style,gtk_widget_get_state_flags(widget)&~(GTK_STATE_FLAG_SELECTED|GTK_STATE_FLAG_PRELIGHT),&ink);
    if(fg)ink=*fg;
    if ((flags & GTK_CELL_RENDERER_INSENSITIVE) || !gtk_cell_renderer_get_sensitive(cell))ink.alpha*=.5;
    gdk_cairo_set_source_rgba(cr,&ink);
    cairo_move_to(cr,rect->x+xpad,rect->y+ypad);
    pango_cairo_show_layout(cr,text);
    cairo_restore(cr);
    if(fg)gdk_rgba_free(fg);
    g_object_unref(text);
    g_free(name);
    return TRUE;
}

/* Exo asks for the aligned area of every name after preferred-size.  For our
 * fixed two-line cells the two are the same. Avoid a second off-screen layout. */
static void
s800_name_bounds(GtkCellRenderer *cell,GtkWidget *widget,GtkCellRendererState flags,
                 const GdkRectangle *slot,GdkRectangle *out) {
    gint w,h;
    gtk_cell_renderer_get_fixed_size(cell,&w,&h);
    if (w>0 && h>0 && THUNAR_TEXT_RENDERER(cell)->rounded_corners) {
        *out=*slot;
        return;
    }
    GtkCellRendererClass *parent=GTK_CELL_RENDERER_CLASS(g_type_class_peek(GTK_TYPE_CELL_RENDERER_TEXT));
    parent->get_aligned_area(cell,widget,flags,slot,out);
}
