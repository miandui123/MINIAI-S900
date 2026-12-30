# Keep system ISP/codec and camera metadata devices out of the browser sandbox.
# Query udev metadata only. Firefox obtains the video stream after site consent.
def usb_video_devices():
    import stat
    base=Path('/sys/class/video4linux')
    driver=Path('/sys/bus/usb/drivers/uvcvideo')
    try:
        candidates=sorted(base.glob('video[0-9]*'))
    except OSError:
        return
    for item in candidates:
        try:
            if not re.fullmatch(r'video[0-9]+',item.name):continue
            if (item/'device/driver').resolve()!=driver:continue
            node=Path('/dev')/item.name
            st=node.lstat()
            if not stat.S_ISCHR(st.st_mode) or st.st_uid!=0 or os.major(st.st_rdev)!=81:continue
            dev=f'81:{os.minor(st.st_rdev)}'
            if (item/'dev').read_text().strip()!=dev or not os.access(node,os.R_OK|os.W_OK):continue
            rec=Path('/run/udev/data')/('c'+dev)
            if not rec.is_file() or rec.is_symlink() or rec.stat().st_uid!=0:continue
            props=rec.read_bytes().splitlines()
            if not {b'E:ID_BUS=usb',b'E:ID_USB_DRIVER=uvcvideo'}.issubset(props):continue
            if not any(x.startswith(b'E:ID_V4L_CAPABILITIES=') and b':capture:' in x for x in props):continue
            yield str(node)
        except (OSError,RuntimeError,ValueError):
            continue

