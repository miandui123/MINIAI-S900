#!/bin/sh
set -eu
test "$(id -u)" = 1000
export HOME=/home/m6 XDG_RUNTIME_DIR=/run/user/1000
. /etc/profile.d/r5s-locale.sh
export XDG_CURRENT_DESKTOP=labwc XDG_SESSION_TYPE=wayland GDK_BACKEND=wayland
export DBUS_SESSION_BUS_ADDRESS="$(cat "$XDG_RUNTIME_DIR/session-bus")"
export WAYLAND_DISPLAY="$(cat "$XDG_RUNTIME_DIR/display")"
test "$WAYLAND_DISPLAY" = wayland-0
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
wlr-randr | grep -q '^HDMI-A-1 '
cd "$HOME"
bin=/opt/m6-shell/bin
usr=/opt/s800-desktop-v11/user.py
pointer() { python3 -IB /opt/s800-desktop-v11/pointers.py "$1"; }
look() { python3 -IB /opt/s800-desktop-v11/lookctl.py "$1"; }
ready=$XDG_RUNTIME_DIR/m6-shell.ready
child=$XDG_RUNTIME_DIR/m6-panel.child
status=$XDG_RUNTIME_DIR/m6-power.ready
before=$(cat "$ready")
test "$before" = "$(cat "$child")"
LABWC_PID=$(tr '\000' '\n' <"/proc/$before/environ" | sed -n 's/^LABWC_PID=//p')
export LABWC_PID
test -n "$LABWC_PID"
test "$(cat "/proc/$LABWC_PID/comm")" = labwc
actions() {
    gdbus call --session --timeout 2 --dest local.m6.Desktop --object-path /local/m6/Desktop --method org.gtk.Actions.List
}
new_ui() { actions | grep -q "'powercheck'"; }
reload_panel() {
    labwc --reconfigure
    "$bin/m6-ui" quit
    for n in $(seq 1 80); do
        sleep .12
        if [ -s "$ready" ] && [ "$(cat "$ready")" != "$before" ] &&
           [ "$(cat "$ready")" = "$(cat "$child")" ] && actions >/dev/null 2>&1; then
            sleep .6
            "$bin/m6-switch" check
            return
        fi
    done
    echo "Panel did not become ready" >&2
    exit 1
}
probe() {
    new_ui
    before_check=$(cat "$ready")
    if [ -f "$status" ] && [ ! -L "$status" ];then unlink "$status";fi
    gdbus call --session --timeout 2 --dest local.m6.Desktop --object-path /local/m6/Desktop \
        --method org.gtk.Actions.Activate powercheck '[]' '{}' >/dev/null
    for i in $(seq 1 90);do
        if [ -f "$status" ] && [ "$(cat "$status")" = "$before_check READY logout poweroff reboot" ];then
            echo "Physical panel $before_check reported logout, poweroff, reboot ready"
            return
        fi
        sleep .12
    done
    echo "No valid power capability reply" >&2
    exit 1
}
case "$1" in
  plan) python3 -IB "$usr" plan; pointer plan; look plan; actions | grep -q "'startsettings'" ;;
  refresh)
    python3 -IB "$usr" apply
    pointer apply
    look apply
    reload_panel
    ;;
  apply|adopt)
    python3 -IB "$usr" "$1"
    pointer apply
    look apply
    if ! actions | grep -q "'pointer'";then reload_panel;else labwc --reconfigure;fi
    ;;
  verify)
    python3 -IB "$usr" verify
    pointer verify
    look verify
    actions | grep -q "'pointer'"
    "$bin/m6-switch" check
    probe
    ;;
  rollback)
    pointer rollback
    look rollback
    python3 -IB "$usr" rollback
    if new_ui;then reload_panel;else labwc --reconfigure;fi
    ;;
  original)
    python3 -IB "$usr" original
    pointer original
    look original
    "$bin/m6-switch" check
    if new_ui;then exit 1;fi
    ;;
  *) exit 2 ;;
esac
