// SPDX-License-Identifier: GPL-2.0-only
/* S800. Render the content of a named window directly into a small GPU buffer.
 * The surface surrounding the preview is the ordinary GTK layer-shell card.
 * No readback, screenshot service, persistent cache or input proxy is used.
 * This code shares Labwc's thumbnail path with Alt+Tab. */
#define _POSIX_C_SOURCE 200809L
#include "s800-motion.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wlr/render/allocator.h>
#include <wlr/render/pass.h>
#include <wlr/render/swapchain.h>
#include <wlr/render/wlr_renderer.h>
#include <wlr/types/wlr_buffer.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_compositor.h>
#include "common/scene-helpers.h"
#include "labwc.h"
#include "output.h"
#include "session-lock.h"
#include "view.h"

/* Content tree roots can be disabled for minimized windows. Descendants
 * honour their visibility. Do not change the coordinates of the source. */
static unsigned
draw_children(struct wlr_render_pass *pass, struct wlr_scene_node *node,
        double x, double y, double sx, double sy, unsigned depth, unsigned *budget)
{
    if (depth > 32 || !*budget || (depth && !node->enabled)) return 0;
    --*budget;
    if (depth) {
        x += node->x;
        y += node->y;
    }
    if (node->type == WLR_SCENE_NODE_TREE) {
        struct wlr_scene_tree *tree = wlr_scene_tree_from_node(node);
        struct wlr_scene_node *child;
        unsigned count = 0;
        wl_list_for_each(child, &tree->children, link) {
            if (!*budget) break;
            count += draw_children(pass, child, x, y, sx, sy, depth+1, budget);
        }
        return count;
    }
    if (node->type != WLR_SCENE_NODE_BUFFER) return 0;
    struct wlr_scene_buffer *sb = wlr_scene_buffer_from_node(node);
    if (!sb->buffer) return 0;
    struct wlr_client_buffer *client = wlr_client_buffer_get(sb->buffer);
    if (!client || !client->texture) return 0;
    double w = sb->dst_width > 0 ? sb->dst_width : sb->buffer->width;
    double h = sb->dst_height > 0 ? sb->dst_height : sb->buffer->height;
    if (w <= 0 || h <= 0 || w > 32768 || h > 32768 ||
            fabs(x) > 65536 || fabs(y) > 65536) return 0;
    int tx = lround(x*sx), ty = lround(y*sy);
    int tw = lround((x+w)*sx) - tx, th = lround((y+h)*sy) - ty;
    if (tw <= 0 || th <= 0) return 0;
    wlr_render_pass_add_texture(pass, &(struct wlr_render_texture_options){
        .texture = client->texture,
        .src_box = sb->src_box,
        .dst_box = { tx, ty, tw, th },
        .transform = sb->transform,
    });
    return 1;
}

struct wlr_buffer *
s8_render_thumb(struct output *out, struct view *v, int width, int height)
{
    if (!out || !out->wlr_output || !out->wlr_output->swapchain ||
            !v || !v->content_tree || width < 4 || height < 4 ||
            v->current.width < 2 || v->current.height < 2 ||
            (server.session_lock_manager && server.session_lock_manager->locked))
        return NULL;
    /* Slight supersampling is inexpensive and preserves small text. */
    double ratio = fmin(1.,fmin(fmin(width*1.35,560.)/v->current.width,
                                fmin(height*1.35,360.)/v->current.height));
    int w = lround(v->current.width * ratio);
    int h = lround(v->current.height * ratio);
    if (w < 2 || h < 2) return NULL;
    struct wlr_buffer *buf = wlr_allocator_create_buffer(server.allocator,w,h,
        &out->wlr_output->swapchain->format);
    if (!buf) return NULL;
    struct wlr_render_pass *pass = wlr_renderer_begin_buffer_pass(server.renderer,buf,NULL);
    if (!pass) {
        wlr_buffer_drop(buf);
        return NULL;
    }
    wlr_render_pass_add_rect(pass, &(struct wlr_render_rect_options){
        .box = {0,0,w,h}, .color = {0.93f,0.95f,0.98f,1.f},
        .blend_mode = WLR_RENDER_BLEND_MODE_NONE
    });
    unsigned budget = 256;
    bool any = draw_children(pass,&v->content_tree->node,0,0,
        (double)w/v->current.width,(double)h/v->current.height,0,&budget);
    if (!wlr_render_pass_submit(pass) || !any) {
        wlr_buffer_drop(buf);
        return NULL;
    }
    return buf;
}

static bool
owned_by_panel(struct wlr_layer_surface_v1 *layer)
{
    const char *run = getenv("XDG_RUNTIME_DIR");
    if (!run || !*run || !layer->resource) return false;
    pid_t pid;
    uid_t uid;
    gid_t gid;
    wl_client_get_credentials(wl_resource_get_client(layer->resource), &pid,&uid,&gid);
    if (pid <= 1 || uid != getuid()) return false;
    char name[PATH_MAX], buf[36];
    int n = snprintf(name,sizeof(name),"%s/m6-shell.ready",run);
    if (n <= 0 || n >= (int)sizeof(name)) return false;
    int fd = open(name,O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    if (fd < 0) return false;
    struct stat st;
    ssize_t len = -1;
    if (!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==uid && st.st_size < 32)
        len = read(fd,buf,sizeof(buf)-1);
    close(fd);
    if (len <= 0) return false;
    buf[len] = 0;
    char expected[36];
    snprintf(expected,sizeof(expected),"%ld\n",(long)pid);
    return !strcmp(expected,buf);
}

static bool
card_input(struct wlr_scene_buffer *buf, double *sx, double *sy)
{
    (void)buf; (void)sx; (void)sy;
    return false; /* GTK painted the hit targets directly below us */
}

/* The hash is a label for matching Xfw and Labwc objects, never a credential.
 * Duplicate labels intentionally fall back to an icon, never a guessed window. */
static uint64_t
token(const char *text)
{
    uint64_t code = UINT64_C(14695981039346656037);
    const unsigned char *at=(const unsigned char *)text;
    for (; *at; ++at) code = (code ^ *at) * UINT64_C(1099511628211);
    return code;
}

static struct view *
find_card(uint64_t title, uint64_t app)
{
    struct view *v, *only=NULL, *match=NULL;
    unsigned hits=0, exact=0;
    wl_list_for_each(v,&server.views,link) {
        if (!v->content_tree || !v->been_mapped || !v->title || !*v->title ||
                (!v->mapped && !v->minimized) || token(v->title)!=title) continue;
        only=v;
        ++hits;
        if (v->app_id && token(v->app_id)==app) {
            match=v;
            ++exact;
        }
    }
    return exact==1 ? match : (hits==1 ? only : NULL);
}

void
s8_cards_map(struct wlr_scene_layer_surface_v1 *scene)
{
    struct wlr_layer_surface_v1 *layer=scene->layer_surface;
    static const char prefix[]="m6-s8cards-v1/";
    const char *arg=layer->namespace;
    if (!arg || strncmp(arg,prefix,sizeof(prefix)-1) ||
            !layer->output || !layer->surface || !owned_by_panel(layer)) return;
    arg+=sizeof(prefix)-1;
    for (unsigned index=0; index<12 && *arg; ++index) {
        uint64_t title,app;
        unsigned x,y,w,h;
        int used=0;
        if (sscanf(arg,"%16"SCNx64".%16"SCNx64".%5u.%5u.%4u.%4u/%n",
                &title,&app,&x,&y,&w,&h,&used)!=6 || used<=0) break;
        arg+=used;
        if (x>8192 || y>8192 || w<30 || h<25 || w>480 || h>330 ||
                (int)(x+w)>layer->surface->current.width ||
                (int)(y+h)>layer->surface->current.height) continue;
        struct view *view=find_card(title,app);
        if (!view) continue;
        struct wlr_buffer *buf=s8_render_thumb(layer->output->data,view,w,h);
        if (!buf) continue;
        double s=fmin((double)w/buf->width,(double)h/buf->height);
        int dw=lround(s*buf->width),dh=lround(s*buf->height);
        struct wlr_scene_buffer *card=lab_wlr_scene_buffer_create(scene->tree,buf);
        wlr_buffer_drop(buf);
        if (!card) continue;
        card->point_accepts_input=card_input;
        wlr_scene_buffer_set_dest_size(card,dw,dh);
        wlr_scene_node_set_position(&card->node,x+(w-dw)/2,y+(h-dh)/2);
    }
}
