#!/bin/sh
# Desktop: fast demand response, no changes to maximum clocks or thermal limits.
set -eu
base=/sys/devices/system/cpu/cpufreq
for policy in "$base"/policy*; do
    [ -w "$policy/scaling_governor" ] || continue
    cur=$(cat "$policy/scaling_governor") || continue
    case "${1:-on}:$cur" in
        on:conservative)
            grep -qw schedutil "$policy/scaling_available_governors" &&
                printf '%s\n' schedutil > "$policy/scaling_governor" || :
            ;;
        restore:schedutil)
            [ -e /opt/m6-desktop/m6-shell-before/governors ] || continue
            if grep -qx "${policy##*/} conservative" /opt/m6-desktop/m6-shell-before/governors; then
                printf '%s\n' conservative > "$policy/scaling_governor" || :
            fi
            ;;
    esac
done

p=$base/policy4
saved=/opt/m6-desktop/m6-shell-before/policy4-min
if [ -w "$p/scaling_min_freq" ] && [ -s "$saved" ] && [ "$(cat "$p/related_cpus")" = '4 5' ]; then
    cur=$(cat "$p/scaling_min_freq")
    original=$(cat "$saved")
    case "${1:-on}:$cur:$original" in
        on:408000:408000)
            [ "$(cat "$p/scaling_governor")" = schedutil ] &&
                grep -qw 1008000 "$p/scaling_available_frequencies" &&
                echo 1008000 >"$p/scaling_min_freq" || :
            ;;
        restore:1008000:408000)
            echo "$original" >"$p/scaling_min_freq" || :
            ;;
    esac
fi
