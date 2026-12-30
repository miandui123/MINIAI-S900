# Re-enumerate cameras connected before desktop udev started. Other video
# devices on the SoC keep their original access permissions.
for camera in /sys/class/video4linux/video[0-9]*; do
    [ -c "/dev/${camera##*/}" ] || continue
    [ "$(readlink -f "$camera/device/driver" 2>/dev/null || :)" = /sys/bus/usb/drivers/uvcvideo ] || continue
    udevadm trigger --action=add --subsystem-match=video4linux --sysname-match="${camera##*/}" || :
done
