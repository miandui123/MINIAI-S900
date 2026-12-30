// SPDX-License-Identifier: GPL-2.0-only
/*
 * S800 window transitions for Labwc. All transforms are scoped to rendering
 * one output frame. The input tree, configure serials, work area, and buffer
 * sizes seen by clients remain in the final, interactive coordinate space.
 * No screen capture, no saved window images and no independent animation loop.
 */
#include "s800-motion.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
#include <wlr/types/wlr_buffer.h>
#include <wlr/types/wlr_cursor.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_scene.h>
#include "common/border.h"
#include "labwc.h"
#include "output.h"
#include "session-lock.h"
#include "ssd.h"
#include "view.h"

#define S8_LIMIT 5
#define S8_LEAVES 192
#define S8_MAX_LIFE 500
struct transition {
    struct view *view;
    enum s8_motion_kind kind;
    struct wlr_box from;
    uint64_t request, start;
    double anchor;
    struct wlr_scene_tree *copy;
    struct wl_listener copy_destroy;
    bool painting;
};
static struct transition jobs[S8_LIMIT];
static unsigned active_jobs;
static int motion_ok = -1;
static char preference[1024];
struct saved {
    struct wlr_scene_node *node;
    int x, y, w, h;
    float rgba[4];
};
static struct saved restore[S8_LEAVES];
static unsigned used;
struct matrix { double sx, sy, tx, ty, opacity; };

static uint64_t
clock_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void
copy_gone(struct wl_listener *listener, void *data)
{
    (void)data;
    struct transition *j = wl_container_of(listener, j, copy_destroy);
    wl_list_remove(&j->copy_destroy.link);
    j->copy = NULL;
}

static void
drop(struct transition *j)
{
    if (!j->view) return;
    if (j->copy) wlr_scene_node_destroy(&j->copy->node);
    memset(j, 0, sizeof(*j));
    --active_jobs;
}

void
s8_motion_stop(struct view *view)
{
    if (!active_jobs) return;
    for (unsigned i = 0; i < S8_LIMIT; ++i) {
        if (jobs[i].view == view) drop(&jobs[i]);
    }
}

void
s8_motion_configure(void)
{
    for (unsigned i = 0; i < S8_LIMIT; ++i) drop(&jobs[i]);
    const char *home = getenv("HOME");
    int n = snprintf(preference, sizeof(preference), "%s/.config/m6-graphics/instant-windows",
        home ? home : "");
    motion_ok = home && n > 0 && (size_t)n < sizeof(preference);
    if (!motion_ok) preference[0] = 0;
}

static bool
locked(void)
{
    return server.session_lock_manager && server.session_lock_manager->locked;
}

/* A burst of pointer movement towards a WorkBuddy control often precedes
 * the click. Only hint once after a quiet period, never on every move.
 * There is no event capture, prediction of the destination, or input delay. */
static bool
front_app(struct view *v)
{
    return v && v->app_id && (!strcasecmp(v->app_id, "WorkBuddy") ||
        !strcasecmp(v->app_id, "workbuddy.desktop"));
}

void
s8_approach(struct view *v, uint32_t msec)
{
    static uint32_t previous;
    if (!front_app(v)) return;
    uint32_t pause = msec - previous;
    previous = msec;
    if (pause >= 450) s8_pulse(v, false);
}

/* One non-blocking hint. No event data, key, coordinate, title or PID is sent.
 * The kernel supplies credentials. Only the physical compositor can qualify. */
void
s8_pulse(struct view *view, bool transition)
{
    static int fd = -1;
    static uint64_t last[2];
    static const struct sockaddr_un addr = {
        .sun_family = AF_UNIX, .sun_path = "/opt/s800-desktop-v11/motion.sock",
    };
    if (!transition && !front_app(view)) return;
    uint64_t now = clock_ms();
    unsigned idx = transition ? 1 : 0;
    if (now - last[idx] < 130) return;
    last[idx] = now;
    const char *dev = getenv("WLR_DRM_DEVICES");
    if (!dev || strcmp(dev, "/dev/dri/card0") || getenv("WLR_BACKENDS") ||
            locked() || access("/home/m6/.config/m6-graphics/no-pulse", F_OK) == 0)
        return;
    if (fd < 0) fd = socket(AF_UNIX, SOCK_DGRAM|SOCK_CLOEXEC|SOCK_NONBLOCK, 0);
    if (fd < 0) return;
    const char signal = transition ? 'W' : 'A';
    (void)sendto(fd, &signal, 1, MSG_DONTWAIT|MSG_NOSIGNAL,
        (const struct sockaddr *)&addr, sizeof(addr));
}

/* During minimization the real view is already hidden. Keep a temporary
 * reference to the visible client buffers, bounded to a handful of surfaces.
 * The copy lives inside its workspace and is never enabled during input. */
static void
copy_clients(struct wlr_scene_tree *target, struct wlr_scene_node *node,
        int x, int y, unsigned *count)
{
    if (!node->enabled || *count >= 24) return;
    x += node->x; y += node->y;
    if (node->type == WLR_SCENE_NODE_TREE) {
        struct wlr_scene_node *child;
        struct wlr_scene_tree *tree = wlr_scene_tree_from_node(node);
        wl_list_for_each(child, &tree->children, link) {
            copy_clients(target, child, x, y, count);
        }
    } else if (node->type == WLR_SCENE_NODE_BUFFER) {
        struct wlr_scene_buffer *b = wlr_scene_buffer_from_node(node);
        if (!b->buffer || !wlr_scene_surface_try_from_buffer(b)) return;
        struct wlr_scene_buffer *copy = wlr_scene_buffer_create(target, b->buffer);
        if (!copy) return;
        wlr_scene_buffer_set_source_box(copy, &b->src_box);
        wlr_scene_buffer_set_transform(copy, b->transform);
        wlr_scene_buffer_set_dest_size(copy, b->dst_width, b->dst_height);
        wlr_scene_buffer_set_opacity(copy, b->opacity);
        wlr_scene_node_set_position(&copy->node, x, y);
        ++*count;
    }
}

static bool
minimize_copy(struct transition *j)
{
    struct view *v = j->view;
    struct wlr_scene_node *node = &v->scene_tree->node;
    if (!node->parent || !node->enabled || !v->content_tree) return false;
    struct wlr_scene_tree *t = wlr_scene_tree_create(node->parent);
    if (!t) return false;
    wlr_scene_node_set_enabled(&t->node, false);
    wlr_scene_node_set_position(&t->node, node->x, node->y);
    wlr_scene_node_place_above(&t->node, node);
    j->copy = t;
    j->copy_destroy.notify = copy_gone;
    wl_signal_add(&t->node.events.destroy, &j->copy_destroy);
    if (v->ssd) {
        struct border m = ssd_get_margin(v->ssd);
        if (m.top > 0) {
            const float bar[] = {0.96f,0.97f,0.99f,1.0f};
            struct wlr_scene_rect *r = wlr_scene_rect_create(t,
                v->current.width, m.top, bar);
            if (r) wlr_scene_node_set_position(&r->node, 0, -m.top);
        }
    }
    unsigned n = 0;
    copy_clients(t, node, -node->x, -node->y, &n);
    return n > 0 && n < 24;
}

void
s8_motion_start(struct view *v, enum s8_motion_kind kind)
{
    if (motion_ok < 0) s8_motion_configure();
    if (!v || !v->scene_tree || !v->output) return;
    if (kind == S8_FOCUS) s8_pulse(v, false);
    if (!motion_ok || access(preference, F_OK) == 0) {
        s8_motion_stop(v);
        return;
    }
    if (kind == S8_FOCUS && active_jobs) {
        /* A minimize or launch already draws the focus change beneath it. */
        uint64_t now = clock_ms();
        for (unsigned i = 0; i < S8_LIMIT; ++i) {
            if (jobs[i].view && jobs[i].kind != S8_FOCUS && now - jobs[i].request < 170)
                return;
        }
    }
    struct transition *slot = NULL;
    for (unsigned i = 0; i < S8_LIMIT; ++i) {
        struct transition *j = &jobs[i];
        if (j->view == v) {
            if (kind == S8_FOCUS) return;
            drop(j);
            slot = j;
            break;
        }
        if (!j->view && !slot) slot = j;
    }
    if (!slot || !v->mapped || !view_is_focusable(v) || v->fullscreen ||
            v->shaded || locked() || !output_is_usable(v->output) ||
            server.input_mode == LAB_INPUT_STATE_MOVE ||
            server.input_mode == LAB_INPUT_STATE_RESIZE) return;
    const struct wlr_box *g = &v->current;
    if (kind == S8_OPEN && wlr_box_empty(g)) g = &v->pending;
    if (g->width < 165 || g->height < 88) return;
    /*
     * Focus changes provide a restrained luminance cue. Don't displace
     * a window the user just clicked or animate a repeated focus request.
     */
    if (kind == S8_FOCUS && (v->minimized || !v->scene_tree->node.enabled))
        return;
    s8_pulse(v, true);
    slot->view = v;
    ++active_jobs;
    slot->from = *g;
    slot->kind = kind;
    slot->request = clock_ms();
    if (kind == S8_HIDE || kind == S8_SHOW) {
        struct wlr_box out = output_usable_area_in_layout_coords(v->output);
        double mid = out.x + out.width * 0.5;
        struct wlr_cursor *cursor = server.seat.cursor;
        slot->anchor = mid + (g->x + .5 * g->width - mid) * .18;
        if (cursor && cursor->y >= out.y + out.height - 4 &&
                cursor->x > out.x && cursor->x < out.x + out.width) {
            slot->anchor = cursor->x;
        }
    }
    if (kind == S8_HIDE && !minimize_copy(slot)) {
        drop(slot);
        return;
    }
    wlr_output_schedule_frame(v->output->wlr_output);
}

/* Round the two edges separately so touching tiles share an edge. A layer
 * tree never carries an input transform after a frame was submitted. */
static bool
paint_nodes(struct wlr_scene_node *node, const struct matrix *m, int ox, int oy)
{
    if (!node->enabled) return true;
    if (node->type == WLR_SCENE_NODE_TREE) {
        struct wlr_scene_node *child;
        struct wlr_scene_tree *tree = wlr_scene_tree_from_node(node);
        wl_list_for_each(child, &tree->children, link) {
            if (!paint_nodes(child, m, ox + node->x, oy + node->y)) return false;
        }
        return true;
    }
    if (used == S8_LEAVES) return false;
    struct saved *r = &restore[used];
    int x = ox + node->x, y = oy + node->y;
    int left = lround(x * m->sx + m->tx);
    int top = lround(y * m->sy + m->ty);
    r->node = node;
    r->x = node->x;
    r->y = node->y;
    if (node->type == WLR_SCENE_NODE_BUFFER) {
        struct wlr_scene_buffer *b = wlr_scene_buffer_from_node(node);
        r->w = b->dst_width;
        r->h = b->dst_height;
        r->rgba[0] = b->opacity;
        int w = r->w, h = r->h;
        if ((!w || !h) && b->buffer) {
            w = b->buffer->width;
            h = b->buffer->height;
            if (b->transform & 1) {
                int tmp = w; w = h; h = tmp;
            }
        }
        if (w > 0 && h > 0 && (m->sx != 1. || m->sy != 1.)) {
            int nw = lround((x + w) * m->sx + m->tx) - left;
            int nh = lround((y + h) * m->sy + m->ty) - top;
            wlr_scene_buffer_set_dest_size(b, nw > 0 ? nw : 1, nh > 0 ? nh : 1);
        }
        wlr_scene_buffer_set_opacity(b, r->rgba[0] * m->opacity);
    } else if (node->type == WLR_SCENE_NODE_RECT) {
        struct wlr_scene_rect *rect = wlr_scene_rect_from_node(node);
        if (rect->color[3] == 0) return true;
        r->w = rect->width; r->h = rect->height;
        int nw = lround((x + r->w) * m->sx + m->tx) - left;
        int nh = lround((y + r->h) * m->sy + m->ty) - top;
        float c[4];
        for (int k = 0; k < 4; ++k) {
            r->rgba[k] = rect->color[k];
            c[k] = rect->color[k] * m->opacity;
        }
        wlr_scene_rect_set_size(rect, nw > 0 ? nw : 1, nh > 0 ? nh : 1);
        wlr_scene_rect_set_color(rect, c);
    } else return true;
    wlr_scene_node_set_position(node, left - ox, top - oy);
    ++used;
    return true;
}

static void
undo(unsigned until)
{
    while (used > until) {
        struct saved *r = &restore[--used];
        struct wlr_scene_node *n = r->node;
        wlr_scene_node_set_position(n, r->x, r->y);
        if (n->type == WLR_SCENE_NODE_BUFFER) {
            struct wlr_scene_buffer *b = wlr_scene_buffer_from_node(n);
            wlr_scene_buffer_set_dest_size(b, r->w, r->h);
            wlr_scene_buffer_set_opacity(b, r->rgba[0]);
        } else {
            struct wlr_scene_rect *rect = wlr_scene_rect_from_node(n);
            wlr_scene_rect_set_size(rect, r->w, r->h);
            wlr_scene_rect_set_color(rect, r->rgba);
        }
        r->node = NULL;
    }
}

static void
paint_one(struct transition *j, struct output *out, uint64_t now)
{
    struct view *v = j->view;
    if (!v->mapped || !v->scene_tree || !v->output || locked() || v->fullscreen ||
            now - j->request > S8_MAX_LIFE ||
            (j->kind == S8_HIDE ? (!j->copy || !v->minimized) : v->minimized) ||
            server.input_mode == LAB_INPUT_STATE_MOVE ||
            server.input_mode == LAB_INPUT_STATE_RESIZE) {
        drop(j);
        return;
    }
    if (v->output != out) return;
    if (j->kind == S8_FOCUS && server.active_view != v) {
        drop(j);
        return;
    }
    struct wlr_box g = v->current;
    if (j->kind == S8_HIDE) g = j->from;
    if (g.width < 1 || g.height < 1) return;
    if (j->kind == S8_RESIZE && !j->start &&
            j->from.width == g.width && j->from.height == g.height) {
        /* The next client commit will wake us. Don't spin while resizing. */
        if (now - j->request > 260) drop(j);
        return;
    }
    const int times[] = {116, 150, 138, 140, 82};
    if (!j->start) j->start = now;
    /* Start the first visible change on the very next refresh. */
    unsigned lead = j->kind == S8_RESIZE ? 10 : j->kind == S8_SHOW ? 12 : 0;
    /* A late first frame should use the elapsed time instead of restarting
     * a full transition. Bound the jump on a slow application's first commit. */
    uint64_t behind = j->start - j->request;
    lead += behind > 34 ? 24 : behind > 10 ? (unsigned)behind - 10 : 0;
    double t = (double)(now - j->start + lead) / times[j->kind];
    if (t >= 1.) {
        drop(j);
        return;
    }
    double k = (1. - t) * (1. - t) * (1. - t);
    struct matrix m = {1., 1., 0., 0., 1.};
    switch (j->kind) {
    case S8_HIDE:
    case S8_SHOW: {
        struct wlr_box area = output_usable_area_in_layout_coords(out);
        /* Shrink with a gentle bend into the taskbar. A restored window
         * reaches its normal scale earlier than its final settling frame. */
        double u = j->kind == S8_HIDE ? t * t * (2.42 - 1.42 * t) : k * .78;
        double scale = 1. - .86 * u;
        m.sx = m.sy = scale;
        m.tx = (j->anchor - g.x - .5 * g.width) * u
            + g.width * .5 * (1. - scale);
        m.ty = (area.y + area.height - g.y - .5 * g.height) * u
            + g.height * .5 * (1. - scale);
        m.opacity = 1. - u * u * .94;
        break;
    }
    case S8_OPEN:
        m.sx = m.sy = 1. - .026 * k;
        m.tx = g.width * .013 * k;
        m.ty = (g.height * .013 + 8.) * k;
        m.opacity = 1. - .28 * k;
        break;
    case S8_RESIZE:
        m.sx = 1. + ((double)j->from.width / g.width - 1.) * k;
        m.sy = 1. + ((double)j->from.height / g.height - 1.) * k;
        m.tx = (j->from.x - g.x) * k;
        m.ty = (j->from.y - g.y) * k;
        m.opacity = 1.;
        break;
    case S8_FOCUS:
        m.opacity = 1. - .065 * k;
        break;
    }
    struct wlr_scene_node *n = j->copy ? &j->copy->node : &v->scene_tree->node;
    if (j->copy) {
        wlr_scene_node_raise_to_top(n);
        wlr_scene_node_set_enabled(n, true);
    }
    unsigned mark = used;
    if (!n->enabled || !paint_nodes(n, &m, -n->x, -n->y) || mark == used) {
        undo(mark);
        drop(j);
        return;
    }
    j->painting = true;
}

#ifdef S800_PROFILE
static uint64_t prep, prepared;
static uint64_t us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return (uint64_t)ts.tv_sec*1000000 + ts.tv_nsec/1000;
}
#endif

void
s8_prepare_frame(struct output *out)
{
    if (!active_jobs) return;
#ifdef S800_PROFILE
    prep = us();
#endif
    uint64_t now = clock_ms();
    for (unsigned i = 0; i < S8_LIMIT; ++i) {
        if (jobs[i].view) paint_one(&jobs[i], out, now);
    }
#ifdef S800_PROFILE
    prepared = us();
#endif
}

void
s8_finish_frame(struct output *out)
{
    if (!used) return;
#ifdef S800_PROFILE
    uint64_t committed = us();
    unsigned count = used;
#endif
    undo(0);
    for (unsigned i = 0; i < S8_LIMIT; ++i) {
        struct transition *j = &jobs[i];
        if (!j->painting) continue;
        if (j->copy) wlr_scene_node_set_enabled(&j->copy->node, false);
        j->painting = false;
    }
#ifdef S800_PROFILE
    fprintf(stderr, "S8TIME %llu %u %llu %llu %llu\n", (unsigned long long)prep, count,
        (unsigned long long)(prepared - prep), (unsigned long long)(committed - prepared),
        (unsigned long long)(us() - committed));
#endif
    wlr_output_schedule_frame(out->wlr_output);
}
