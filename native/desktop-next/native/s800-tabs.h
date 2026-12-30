/* SPDX-License-Identifier: GPL-2.0-or-later */
static void
s8_plus(GtkWidget *button, ThunarWindow *window)
{
    GtkWidget *book=gtk_widget_get_ancestor(button,GTK_TYPE_NOTEBOOK);
    if(book && book!=window->notebook_selected) {
        GtkWidget *v=gtk_notebook_get_nth_page(GTK_NOTEBOOK(book),gtk_notebook_get_current_page(GTK_NOTEBOOK(book)));
        if(v)gtk_widget_grab_focus(v);
    }
    if(window->view && thunar_window_get_current_directory(window))
        thunar_window_action_open_new_tab(window,button);
}

static void
s8_tab_controls(GtkWidget *notebook, ThunarWindow *window)
{
    gtk_style_context_add_class(gtk_widget_get_style_context(notebook),"s8-tabs");
    GtkWidget *plus=gtk_button_new_from_icon_name("list-add-symbolic",GTK_ICON_SIZE_MENU);
    gtk_style_context_add_class(gtk_widget_get_style_context(plus),"tab-plus");
    gtk_widget_set_can_focus(plus,FALSE);
    atk_object_set_name(gtk_widget_get_accessible(plus),"新建标签页");
    gtk_notebook_set_action_widget(GTK_NOTEBOOK(notebook),plus,GTK_PACK_END);
    g_signal_connect_object(plus,"clicked",G_CALLBACK(s8_plus),window,0);
    gtk_widget_show_all(plus);
}
