/* SPDX-License-Identifier: GPL-2.0-or-later */
static gchar *
s8_peek_binary(void)
{
    gchar *file=g_file_read_link("/proc/self/exe",NULL);
    if(!file)return NULL;
    gchar *parent=g_path_get_dirname(file);
    gchar *helper=g_canonicalize_filename("../../preview.py",parent);
    g_free(file);g_free(parent);
    if(!g_file_test(helper,G_FILE_TEST_IS_REGULAR))g_clear_pointer(&helper,g_free);
    return helper;
}
static gboolean
s8_peek(ThunarStandardView *standard_view)
{
    if(!standard_view->priv->selected_files && !standard_view->priv->current_directory)return FALSE;
    static gint64 last_request=0;
    gint64 now=g_get_monotonic_time();
    if(now-last_request<445000)return TRUE;
    last_request=now;
    gchar *helper=s8_peek_binary();
    if(!helper)return FALSE;
    GPtrArray *args=g_ptr_array_new_with_free_func(g_free);
    g_ptr_array_add(args,g_strdup("/usr/bin/python3"));
    g_ptr_array_add(args,g_strdup("-IB"));
    g_ptr_array_add(args,helper);
    g_ptr_array_add(args,g_strdup("preview"));
    gsize bytes=0;
    for(GList *it=standard_view->priv->selected_files;it && args->len<52;it=it->next) {
        ThunarFile *file=THUNAR_FILE(it->data);
        if(!thunar_file_is_local(file))continue;
        gchar *path=g_file_get_path(thunar_file_get_file(file));
        if(!path)continue;
        bytes+=strlen(path);
        if(bytes>98304){g_free(path);break;}
        g_ptr_array_add(args,path);
    }
    if(!standard_view->priv->selected_files) {
        ThunarFile *cwd=standard_view->priv->current_directory;
        gchar *path=g_file_get_path(thunar_file_get_file(cwd));
        if(path)g_ptr_array_add(args,path);
    }
    gboolean ok=FALSE;
    if(args->len>4) {
        g_ptr_array_add(args,NULL);
        ok=g_spawn_async(NULL,(gchar **)args->pdata,NULL,G_SPAWN_DEFAULT,NULL,NULL,NULL,NULL);
    }
    g_ptr_array_free(args,TRUE);
    return ok;
}
gboolean s8_toolbar_peek(GtkWidget *widget);
gboolean s8_toolbar_peek(GtkWidget *widget)
{
    return widget && THUNAR_IS_STANDARD_VIEW(widget) && s8_peek(THUNAR_STANDARD_VIEW(widget));
}
