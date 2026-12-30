// SPDX-License-Identifier: GPL-2.0-only
#ifndef LAB_S800_MOTION_H
#define LAB_S800_MOTION_H
#include <stdbool.h>
#include <stdint.h>
struct view;
struct output;
struct wlr_buffer;
struct wlr_scene_layer_surface_v1;
struct wlr_buffer *s8_render_thumb(struct output *out, struct view *v, int width, int height);
void s8_cards_map(struct wlr_scene_layer_surface_v1 *scene);
enum s8_motion_kind { S8_OPEN, S8_HIDE, S8_SHOW, S8_RESIZE, S8_FOCUS };
void s8_motion_start(struct view *view, enum s8_motion_kind kind);
void s8_motion_stop(struct view *view);
void s8_motion_configure(void);
void s8_pulse(struct view *view, bool transition);
void s8_approach(struct view *v, uint32_t msec);
void s8_boot_map(struct wlr_scene_layer_surface_v1 *scene);
void s8_boot_frame(struct output *out);
void s8_boot_end(struct output *out);
void s8_prepare_frame(struct output *output);
void s8_finish_frame(struct output *output);
#endif
