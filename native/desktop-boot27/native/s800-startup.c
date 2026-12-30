// SPDX-License-Identifier: GPL-2.0-only
/*
 * Startup surface for the S800 session. It is below the session-lock layer,
 * not a lock, and disappears as soon as the panel and desktop are ready.
 */
#include "s800-motion.h"
#include <stdio.h>
#include <math.h>
#include <time.h>
#include <string.h>
#include <unistd.h>
#include <stdlib.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_scene.h>
#include <pango/pangocairo.h>
#include "buffer.h"
#include "img/img-png.h"
#include "labwc.h"
#include "output.h"

#define ART "/opt/s800-desktop-v11/look/wallpapers/TsingWin-Signature.png"
static struct {
    bool attempted, panel_ready, wallpaper_ready;
    struct output *out;
    struct wlr_scene_buffer *image;
    struct wlr_scene_rect *pulse;
    struct wlr_scene_rect *back;
    struct wlr_scene_tree *tree;
    struct wl_event_source *timer;
    struct wl_listener destroy;
    long long start_ms, done_ms, marked_ms;
    double fill;
    int x, y, travel, width, height;
    char ready[1024], desktop[1024];
} splash;

static long long
now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000LL + ts.tv_nsec / 1000000;
}

static void
forget(struct wl_listener *listener, void *arg)
{
    wl_list_remove(&listener->link);
    if (splash.timer) wl_event_source_remove(splash.timer);
    splash.timer = NULL;
    splash.out = NULL;
    splash.tree = NULL;
    splash.image = NULL;
    splash.pulse = NULL;
    splash.back = NULL;
}

void
s8_boot_end(struct output *out)
{
    if (splash.out == out && splash.tree) {
        wlr_scene_node_destroy(&splash.tree->node);
    }
}

/* Layer mapping is stronger evidence than a process marker: don't reveal
 * a grey frame while the wallpaper and bar prepare their first buffers. */
void
s8_boot_map(struct wlr_scene_layer_surface_v1 *scene)
{
    if (!splash.tree || !scene || !scene->layer_surface) return;
    struct wlr_layer_surface_v1 *layer = scene->layer_surface;
    if (layer->output != splash.out->wlr_output) return;
    if (layer->namespace && !strcmp(layer->namespace, "m6-panel"))
        splash.panel_ready = true;
    if (layer->current.layer == ZWLR_LAYER_SHELL_V1_LAYER_BACKGROUND)
        splash.wallpaper_ready = true;
}

static int
step(void *arg)
{
    long long now = now_ms();
    long long elapsed = now - splash.start_ms;
    if (!splash.marked_ms && !access(splash.ready, F_OK) && !access(splash.desktop, F_OK))
        splash.marked_ms = now;
    bool mapped = splash.panel_ready && splash.wallpaper_ready;
    bool published = splash.marked_ms && now - splash.marked_ms > 285;
    if (!splash.done_ms && (mapped || published || elapsed >= 3200))
        splash.done_ms = now;
    double alpha = 1.;
    if (splash.done_ms) {
        double t = (now - splash.done_ms) / 164.;
        if (t >= 1.) {
            s8_boot_end(splash.out);
            return 0;
        }
        alpha = 1. - t * t * (3. - 2. * t);
        if (splash.back) {
            float c[] = {.029f*alpha,.012f*alpha,.15f*alpha,alpha};
            wlr_scene_rect_set_color(splash.back,c);
        }
        wlr_scene_buffer_set_opacity(splash.image, alpha);
    }
    if (splash.pulse) {
        /* Eased, one-way reveal. Never stall boot for the sake of animation. */
        double goal = splash.done_ms ? 1. : splash.marked_ms ? .92 :
            mapped ? .86 : (splash.panel_ready || splash.wallpaper_ready) ? .75 : .40;
        splash.fill += (goal - splash.fill) * (splash.done_ms ? .53 : .13);
        int width = (int)fmax(1., round(splash.travel * splash.fill));
        wlr_scene_rect_set_size(splash.pulse, width, (int)fmax(2.,round(splash.width * 3. / 1672.)));
        float c[] = {.82f*alpha,.73f*alpha,1.f*alpha,alpha};
        wlr_scene_rect_set_color(splash.pulse,c);
    }
    if (wl_event_source_timer_update(splash.timer, splash.done_ms ? 16 : 32) < 0)
        s8_boot_end(splash.out);
    return 0;
}

static void
lettering(cairo_t *cr, const char *font, const char *text, int y, double alpha)
{
    PangoLayout *layout = pango_cairo_create_layout(cr);
    PangoFontDescription *desc = pango_font_description_from_string(font);
    pango_layout_set_font_description(layout, desc);
    pango_font_description_free(desc);
    pango_layout_set_text(layout, text, -1);
    cairo_set_source_rgba(cr, 0.96, 0.96, 1., alpha);
    cairo_move_to(cr, 221, y);
    pango_cairo_show_layout(cr, layout);
    g_object_unref(layout);
}

static void
fit(struct output *out, int w, int h)
{
    if (w <= 0 || h <= 0 || !splash.tree || !splash.image) return;
    wlr_scene_node_set_position(&splash.tree->node, out->scene_output->x, out->scene_output->y);
    if (w == splash.width && h == splash.height) return;
    splash.width = w;
    splash.height = h;
    int fit_h = lround(941. * w / 1672.);
    if (fit_h > h || h - fit_h <= 2) fit_h = h;
    int top = (h - fit_h)/2;
    double span = fmin(941., fmax(268., 1672. * fit_h / w));
    double offset = (941. - span) * .5;
    struct wlr_fbox src = {0.,offset,1672.,span};
    wlr_scene_buffer_set_source_box(splash.image, &src);
    wlr_scene_buffer_set_dest_size(splash.image,w,fit_h);
    wlr_scene_node_set_position(&splash.image->node,0,top);
    if (splash.back) {
        wlr_scene_rect_set_size(splash.back,w,h);
        wlr_scene_node_set_enabled(&splash.back->node, fit_h < h);
    }
    splash.x = lround(w * 224. / 1672.);
    splash.y = top + lround(fit_h * (538. - offset) / span);
    splash.travel = lround(w * 184. / 1672.);
    if (splash.pulse) {
        wlr_scene_rect_set_size(splash.pulse,(int)fmax(1.,splash.fill * splash.travel),
            (int)fmax(1.,round(fit_h * 3. / span)));
        wlr_scene_node_set_position(&splash.pulse->node,splash.x,splash.y);
    }
}

void
s8_boot_frame(struct output *out)
{
    if (splash.attempted) {
        if (splash.out==out && splash.image) {
            int w,h;
            wlr_output_effective_resolution(out->wlr_output, &w, &h);
            fit(out,w,h);
        }
        return;
    }
    const char *name = out->wlr_output->name;
    if (!name) return;
    bool preview = !strcmp(name, "HEADLESS-1") && getenv("S800_BOOT_PREVIEW");
    if (strcmp(name, "HDMI-A-1") && !preview) return;
    int w,h;
    wlr_output_effective_resolution(out->wlr_output, &w, &h);
    if (w < 320 || h < 200 || !out->session_lock_tree) return;
    splash.attempted = true;
    const char *run = getenv("XDG_RUNTIME_DIR");
    if (!run || strlen(run)>970) return;
    snprintf(splash.ready,sizeof(splash.ready),"%s/m6-shell.ready",run);
    snprintf(splash.desktop,sizeof(splash.desktop),"%s/m6-desktop.child",run);
    if (!access(splash.ready,F_OK)) return;
    struct lab_data_buffer *img = img_png_load(ART);
    if (!img) return;
    if (!img->surface || img->base.width != 1672 || img->base.height != 941) {
        wlr_buffer_drop(&img->base);
        return;
    }
    cairo_t *cr = cairo_create(img->surface);
    lettering(cr, "Adwaita Sans Light 62px", "TsingWin * MINIAI", 372, 1.);
    lettering(cr, "Noto Sans CJK SC 22px", "正在启动", 470, .84);
    cairo_set_source_rgba(cr, .82, .75, 1., .20);
    cairo_rectangle(cr, 224, 538, 184, 3);
    cairo_fill(cr);
    cairo_destroy(cr);
    cairo_surface_flush(img->surface);
    struct wlr_scene_tree *t = wlr_scene_tree_create(&server.scene->tree);
    if (!t) {
        wlr_buffer_drop(&img->base);
        return;
    }
    splash.tree = t;
    splash.out = out;
    splash.destroy.notify = forget;
    wl_signal_add(&t->node.events.destroy, &splash.destroy);
    wlr_scene_node_place_below(&t->node, &out->session_lock_tree->node);
    wlr_scene_node_set_position(&t->node, out->scene_output->x, out->scene_output->y);
    const float dark[] = {.029f,.012f,.15f,1.f};
    splash.back = wlr_scene_rect_create(t,w,h,dark);
    splash.image = wlr_scene_buffer_create(t, &img->base);
    wlr_buffer_drop(&img->base);
    if (!splash.image) {
        s8_boot_end(out);
        return;
    }
    const float tint[4] = {.80f,.68f,1.f,1.f};
    splash.pulse = wlr_scene_rect_create(t, 1, 1, tint);
    fit(out,w,h);
    splash.start_ms = now_ms();
    splash.timer = wl_event_loop_add_timer(server.wl_event_loop, step, NULL);
    if (splash.timer) step(NULL);
    else s8_boot_end(out);
}
