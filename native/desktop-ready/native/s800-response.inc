/* SPDX-License-Identifier: GPL-2.0-only
 * Included by view.c. Probe only the client the user has interacted with.
 * The compulsory xdg-shell pong and opt-in X11 _NET_WM_PING are handled
 * by wlroots. No process control, content capture or input forwarding.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "session-lock.h"

#if HAVE_XWAYLAND
static xcb_atom_t s8_ping_atom;
void s8_xwm_ready(void)
{
    /* Do the one round trip while the XWM is initialising, never on a click. */
    s8_ping_atom = XCB_ATOM_NONE;
    xcb_connection_t *xc = wlr_xwayland_get_xwm_connection(server.xwayland);
    if (!xc || xcb_connection_has_error(xc)) return;
    const char atom[] = "_NET_WM_PING";
    xcb_intern_atom_cookie_t c = xcb_intern_atom(xc, 0, sizeof(atom)-1, atom);
    xcb_intern_atom_reply_t *reply = xcb_intern_atom_reply(xc, c, NULL);
    if (reply) s8_ping_atom = reply->atom;
    free(reply);
}
#endif

static uint64_t s8_watch_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

const char *s8_display_title(const struct view *v)
{
    return v->s8_notice ? v->s8_notice : v->title;
}

static void s8_status_text(struct view *v)
{
    const char *tag = v->s8_opening ? "（正在准备）" : "（未响应）";
    size_t length = strlen(tag);
    const char *title = v->title ? v->title : "";
    size_t n = strlen(title);
    if (n > 3000) { title = ""; n = 0; }
    char *next = malloc(n + length+1);
    if (!next) return;
    memcpy(next, tag, length);
    memcpy(next + length, title, n+1);
    free(v->s8_notice);
    v->s8_notice = next;
}

static void s8_status_publish(struct view *v)
{
    ssd_update_title(v->ssd);
    wl_signal_emit_mutable(&v->events.new_title, NULL);
}

void s8_watch_stop(struct view *v)
{
    if (v->s8_check) wl_event_source_remove(v->s8_check);
    v->s8_check = NULL;
    v->s8_started = 0;
    v->s8_ready_at = 0;
    v->s8_measure_at = v->s8_quiet_at = 0;
    v->s8_opening = false;
    v->s8_staged = false;
    v->s8_confirm = false;
    free(v->s8_notice);
    v->s8_notice = NULL;
}

/* -1 means unsupported, 0 acknowledged, 1 outstanding. */
static int s8_sample_client(struct view *v, bool send_ping)
{
    if (!v->surface || !v->mapped) return -1;
    if (v->type == LAB_XDG_SHELL_VIEW) {
        struct wlr_xdg_surface *s = wlr_xdg_surface_try_from_wlr_surface(v->surface);
        if (!s || !s->client || !s->initialized) return -1;
        if (send_ping && !s->client->ping_serial) wlr_xdg_surface_ping(s);
        return s->client->ping_serial != 0;
    }
#if HAVE_XWAYLAND
    if (v->type == LAB_XWAYLAND_VIEW && s8_ping_atom != XCB_ATOM_NONE) {
        struct wlr_xwayland_surface *x = wlr_xwayland_surface_try_from_wlr_surface(v->surface);
        if (!x || x->override_redirect) return -1;
        for (size_t i=0; i < x->protocols_len; ++i) {
            if (x->protocols[i] != s8_ping_atom) continue;
            if (send_ping && !x->pinging) wlr_xwayland_surface_ping(x);
            return x->pinging;
        }
    }
#endif
    return -1;
}

static int s8_check_client(void *data)
{
    struct view *v = data;
    if (!v->mapped || !v->surface || (server.session_lock_manager &&
            server.session_lock_manager->locked)) {
        bool clear = v->mapped && v->s8_notice;
        s8_watch_stop(v);
        if (clear) s8_status_publish(v);
        return 0;
    }
    bool first = v->s8_started == 0;
    uint64_t now = s8_watch_ms();
    int outstanding = s8_sample_client(v, first);
    if (first) v->s8_started = now;
    /* An expired ping can also clear wlroots' flag. Only report a
     * recovery if a second, fresh probe is answered promptly. */
    if (!outstanding && v->s8_notice && !v->s8_confirm) {
        outstanding = s8_sample_client(v, true);
        v->s8_confirm = true;
    } else if (outstanding) {
        v->s8_confirm = false;
    }
    if (outstanding < 1) {
        bool clear = v->s8_notice != NULL;
        s8_watch_stop(v);
        if (clear) s8_status_publish(v);
        return 0;
    }
    uint64_t age = now - v->s8_started;
    bool change = !v->s8_notice && age >= 4200;
    /* One check suffices for a responsive client. There is no idle scanner. */
    int wait = first ? 740 : (age < 4200 ? 400 : (age > 30000 ? 900 : 260));
    if (wl_event_source_timer_update(v->s8_check,wait) < 0) {
        bool clear = v->s8_notice != NULL;
        s8_watch_stop(v);
        if (clear) s8_status_publish(v);
    } else if (change) {
        s8_status_text(v);
        if (v->s8_notice) s8_status_publish(v);
    }
    return 0;
}

void s8_watch_input(struct view *v)
{
    if (!v || v->s8_present || !v->mapped || !v->surface || v->minimized || v->s8_notice) return;
    if (v->s8_check) {
        if (!v->s8_started || s8_sample_client(v, false) != 0) return;
        v->s8_started = 0;
    } else {
        v->s8_check = wl_event_loop_add_timer(server.wl_event_loop, s8_check_client, v);
    }
    /* Let wlroots deliver the initiating click first. No input is held. */
    if (v->s8_check && wl_event_source_timer_update(v->s8_check,160) < 0)
        s8_watch_stop(v);
}

/* Progress decorates the view title. Only a newly mapped Writer can
 * defer its first presentation. Keyboard events keep the standard path.
 * Never inspect the contents of input method or keyboard events. */
#include "input/ime.h"
#include <stdio.h>
#include <unistd.h>

static bool s8_editor_id(const char *id)
{
    return id && (!strcmp(id, "libreoffice-writer") || !strcmp(id, "libreoffice-calc")
        || !strcmp(id, "libreoffice-impress"));
}

/* A nested event loop may answer an xdg ping before Calc has completed
 * layout. Check the verified editor's total CPU clock during startup only.
 * This does not read files, keys, document data or the process environment.
 * No affinity, frequency, priority or scheduler settings are changed. */
static bool s8_layout_quiet(struct view *v, uint64_t now)
{
    if (v->s8_measure_at && now - v->s8_measure_at < 60)
        return v->s8_quiet_at && now - v->s8_quiet_at >= 165;
    pid_t target = v->impl->get_pid(v);
    clockid_t clock_id;
    struct timespec t;
    if (target <= 0 || clock_getcpuclockid(target, &clock_id) ||
            clock_gettime(clock_id, &t)) {
        v->s8_quiet_at = v->s8_measure_at = 0;
        return now - v->s8_started >= 2150;
    }
    uint64_t ns = (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
    uint64_t elapsed = now - v->s8_measure_at;
    /* Require more than one quiet sample. Missed samples cannot certify
     * readiness after a scheduling delay. Exclude startup stalls and
     * large formatting bursts without penalizing routine caret repaints. */
    if (!v->s8_measure_at || elapsed > 210 || ns < v->s8_cpu_ns ||
            ns - v->s8_cpu_ns > elapsed * 235000) {
        v->s8_quiet_at = 0;
    } else if (!v->s8_quiet_at) {
        v->s8_quiet_at = v->s8_measure_at;
    }
    v->s8_measure_at = now;
    v->s8_cpu_ns = ns;
    return v->s8_quiet_at && now - v->s8_quiet_at >= 165;
}

static int s8_open_check(void *data)
{
    struct view *v = data;
    struct input_method_relay *relay = server.seat.input_method_relay;
    uint64_t now = s8_watch_ms();
    bool alive = v->mapped && v->surface && !v->minimized && server.active_view == v;
    /* A file launch first maps StartCenter and then reuses the surface.
     * Give StartCenter a bounded status and reset when the editor takes
     * over. This never inspects the document name or a command line. */
    if (alive && v->app_id && !strcmp(v->app_id, "libreoffice-startcenter")) {
        uint64_t age = now - v->s8_started;
        if (age >= 450 && !v->s8_confirm) {
            v->s8_confirm = true;
            s8_sample_client(v,true);
        }
        if (age < 4400 && (age < 1250 || s8_sample_client(v,false)>0) &&
                wl_event_source_timer_update(v->s8_check,55)>=0) return 0;
    } else if (alive && relay && relay->input_method && now < v->s8_started + 4550) {
        bool writer = v->app_id && !strcmp(v->app_id,"libreoffice-writer");
        bool enabled = relay->focused_surface == v->surface && relay->active_text_input;
        /* A staged Writer has already gone through its first layout.
         * Check that the focused window answers after its next paint.
         * Caret or typing repaints must not perpetually reset the cue. */
        if (writer && v->s8_staged) {
            bool painted = v->s8_sequence != v->surface->current.seq;
            uint64_t age = now - v->s8_started;
            if ((painted || age >= 350) && age >= 160 && !v->s8_confirm
                    && s8_sample_client(v, false) == 0)
                v->s8_confirm = s8_sample_client(v, true) == 1;
            if ((!v->s8_confirm || s8_sample_client(v,false)>0) &&
                    wl_event_source_timer_update(v->s8_check,22)>=0) return 0;
            goto done;
        }
        if (v->s8_sequence != v->surface->current.seq) {
            v->s8_sequence = v->surface->current.seq;
            v->s8_last_paint = now;
            v->s8_confirm = false;
        }
        if (!enabled) {
            if (v->s8_ready_at && writer) v->s8_confirm = false;
            v->s8_ready_at = 0;
        } else if (!v->s8_ready_at) v->s8_ready_at = now;
        /* GTK's direct IBus module does not advertise a Wayland text
         * context. Do not hold its hint to the full safety timeout.
         * Require settled surface commits followed by a fresh round
         * trip after initial layout, including when no field is active.
         * No event data, filenames or process environment are examined. */
        bool direct = writer && !enabled;
        uint64_t layout_ms = direct ? 880 : (writer ? 175 : 740);
        uint64_t idle_ms = direct ? 155 : (writer ? 105 : 165);
        bool quiet = s8_layout_quiet(v, now);
        bool ready = quiet && (!writer || direct || now >= v->s8_ready_at + 80)
            && now >= v->s8_started + layout_ms
            && now >= v->s8_last_paint + idle_ms;
        if (!ready) v->s8_confirm = false;
        if (ready && !v->s8_confirm && s8_sample_client(v,false) == 0) {
            v->s8_confirm = true;
            s8_sample_client(v,true);
        }
        if ((!v->s8_confirm || s8_sample_client(v,false)>0) &&
                wl_event_source_timer_update(v->s8_check, 22)>=0) return 0;
    }
done:
    s8_watch_stop(v);
    if (v->mapped) s8_status_publish(v);
    return 0;
}

static bool s8_office_identity(struct view *v)
{
    /* Require an ordinary native top-level in the S800 IME session. The
     * app_id alone is not sufficient. Never match prompts or child dialogs. */
    if (v->minimized || !v->surface || v->type != LAB_XDG_SHELL_VIEW ||
            !v->impl->get_pid || v->impl->get_parent(v) ||
            !server.seat.input_method_relay || !server.seat.input_method_relay->input_method)
        return false;
    char path[48], exe[128];
    snprintf(path, sizeof(path), "/proc/%ld/exe", (long)v->impl->get_pid(v));
    ssize_t n = readlink(path, exe, sizeof(exe)-1);
    if (n <= 0) return false;
    exe[n] = 0;
    return !strcmp(exe, "/usr/lib/libreoffice/program/soffice.bin");
}

static bool s8_office_window(struct view *v)
{
    return v->mapped && s8_office_identity(v);
}

void s8_editor_start(struct view *v)
{
    if (v->s8_present || v->s8_check || !v->app_id) return;
    if (!s8_editor_id(v->app_id) && strcmp(v->app_id, "libreoffice-startcenter")) return;
    /* Ctrl+N and file launches can share a process with existing documents. */
    if (!s8_office_window(v)) return;
    v->s8_started = s8_watch_ms();
    v->s8_measure_at = v->s8_quiet_at = 0;
    v->s8_last_paint = v->s8_started;
    v->s8_sequence = v->surface->current.seq;
    v->s8_opening = true;
    v->s8_check = wl_event_loop_add_timer(server.wl_event_loop, s8_open_check, v);
    if (!v->s8_check || wl_event_source_timer_update(v->s8_check,18) < 0) {
        s8_watch_stop(v);
        return;
    }
    s8_status_text(v);
    if (v->s8_notice) s8_status_publish(v);
    else s8_watch_stop(v);
}

/* New Writer frames can map during the focus setup of the notebookbar.
 * Bring the scene, task switcher and keyboard focus online in the same
 * callback. No input is inspected or retained. */
#include <wlr/types/wlr_seat.h>
#include <wlr/types/wlr_layer_shell_v1.h>

static void s8_other_focus(struct wl_listener *listener, void *unused)
{
    (void)unused;
    struct view *v = wl_container_of(listener, v, s8_focus_listener);
    v->s8_foreground = false;
}

/* GTK can create its Writer toplevel well before mapping the first
 * buffer. Respect a focus switch during that work, even if the document
 * re-announces its application ID while building the notebookbar.
 * New windows first advertise StartCenter. Recheck the final type
 * on map so only a native Writer document can defer presentation. */
static void s8_track_writer(struct view *v)
{
    if (v->s8_tracking || !v->app_id ||
            (strcmp(v->app_id, "libreoffice-writer") &&
             strcmp(v->app_id, "libreoffice-startcenter")) ||
            !s8_office_identity(v)) return;
    v->s8_tracking = true;
    v->s8_foreground = true;
    v->s8_focus_listener.notify = s8_other_focus;
    wl_signal_add(&server.seat.wlr_seat->keyboard_state.events.focus_change, &v->s8_focus_listener);
}

void s8_cancel_present(struct view *v)
{
    if (v->s8_present) {
        wl_event_source_remove(v->s8_present);
        v->s8_present = NULL;
    }
    if (v->s8_tracking) {
        wl_list_remove(&v->s8_focus_listener.link);
        v->s8_tracking = false;
    }
}

static int s8_present_writer(void *data)
{
    struct view *v = data;
    uint64_t now = s8_watch_ms();
    uint64_t age = now - v->s8_started;
    /* Wait for a quiet CPU sample and then a fresh xdg pong. A client
     * that takes longer than the deadline still gets its window. */
    if (age < 1700 && v->app_id &&
            !strcmp(v->app_id, "libreoffice-writer") && v->mapped && v->surface && !v->minimized) {
        int ping = s8_sample_client(v, false);
        bool quiet = s8_layout_quiet(v, now);
        if (v->s8_quiet_at && now - v->s8_quiet_at >= 80) quiet = true;
        if (!quiet || ping != 0) v->s8_confirm = false;
        if (!v->s8_confirm && quiet && ping == 0) {
            v->s8_confirm = s8_sample_client(v, true) == 1;
        }
        if ((!v->s8_confirm || s8_sample_client(v, false)>0) &&
            wl_event_source_timer_update(v->s8_present, 20)>=0) return 0;
        v->s8_staged = v->s8_confirm && s8_sample_client(v, false)==0;
    }
    s8_cancel_present(v);
    v->s8_started = v->s8_measure_at = v->s8_quiet_at = 0;
    v->s8_confirm = false;
    if (!v->mapped || !v->surface) return 0;
    /* Xfdesktop receives keyboard focus on an icon double-click. Its
     * existing ON_DEMAND bottom layer is the launch origin. A subsequent
     * focus change is still vetoed by s8_other_focus. Never take focus
     * from a menu, a lock screen, an exclusive layer or another task. */
    struct wlr_layer_surface_v1 *layer = server.seat.focused_layer;
    bool from_desktop = layer && layer->namespace &&
        !strcmp(layer->namespace, "desktop-icons") &&
        layer->current.layer == ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM &&
        layer->current.keyboard_interactive == ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_ON_DEMAND;
    bool show = v->s8_foreground && !v->minimized &&
        !server.session_lock_manager->locked &&
        server.input_mode == LAB_INPUT_STATE_PASSTHROUGH &&
        v->workspace == server.workspaces.current &&
        (!layer || from_desktop) && !server.seat.drag.active &&
        !server.seat.wlr_seat->pointer_state.button_count;
    if (!show && server.active_view && server.active_view != v)
        wlr_scene_node_lower_to_bottom(&v->scene_tree->node);
    s8_present_window(v, true, show);
    return 0;
}

bool s8_defer_writer(struct view *v)
{
    if (v->s8_present || v->s8_check || !v->app_id ||
            strcmp(v->app_id, "libreoffice-writer") || !s8_office_window(v))
        return false;
    v->s8_present = wl_event_loop_add_timer(server.wl_event_loop, s8_present_writer, v);
    if (!v->s8_present) return false;
    struct view *pending;
    wl_list_for_each(pending, &server.views, link) {
        if (pending != v && pending->s8_present) pending->s8_foreground = false;
    }
    s8_track_writer(v);
    v->s8_started = s8_watch_ms();
    if (wl_event_source_timer_update(v->s8_present, 80) < 0) {
        s8_cancel_present(v);
        return false;
    }
    return true;
}
