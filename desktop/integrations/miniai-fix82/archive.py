#!/usr/bin/python3
"""Local ZIP creation and private, no-overwrite extraction for Thunar."""
from pathlib import Path
import ctypes as C
import os,sys,tempfile,zipfile,stat,threading,errno,shutil
from contextlib import contextmanager

class Invalid(Exception):pass
class Cancelled(Exception):pass
def base_name(file):
    for ext in ('.tar.gz','.tar.bz2','.tar.xz','.tar.zst'):
        if file.name.casefold().endswith(ext):return file.name[:-len(ext)] or '文件'
    return file.stem

def install(src,parent,stem,ext=''):
    rename=C.CDLL(None,use_errno=True).renameat2
    rename.argtypes=[C.c_int,C.c_char_p,C.c_int,C.c_char_p,C.c_uint]
    if stem in ('','.','..'):stem='文件'
    while len(os.fsencode(stem))>232:stem=stem[:-1]
    for i in range(1,10001):
        target=parent/(stem+('' if i==1 else ' ('+str(i)+')')+ext)
        if rename(-100,bytes(src),-100,bytes(target),1)==0:return target
        e=C.get_errno()
        if e not in (errno.EEXIST,errno.ENOTEMPTY):raise OSError(e,os.strerror(e))
    raise Invalid('同名项目过多，请选择其他文件夹。')

def add_zip(dest,files,update):
    seen=set()
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as out:
        def add(f,name):
            update(name)
            st=f.lstat()
            if stat.S_ISLNK(st.st_mode) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                raise Invalid('包含链接或特殊文件，无法压缩。')
            if name in seen:raise Invalid('存在重名文件，请分别压缩。')
            seen.add(name)
            if stat.S_ISDIR(st.st_mode):
                out.writestr(name+'/',b'')
                for sub in f.iterdir():
                    if sub==dest.parent:continue
                    add(sub,name+'/'+sub.name)
            else:
                info=zipfile.ZipInfo.from_file(f,name,strict_timestamps=False)
                info.compress_type=zipfile.ZIP_DEFLATED
                with os.fdopen(os.open(f,os.O_RDONLY|os.O_NOFOLLOW),'rb') as stream, out.open(info,'w',force_zip64=st.st_size>=2**31-1) as writer:
                    while b:=stream.read(1024*1024):
                        writer.write(b)
                        update(name)
                    if stream.tell()!=st.st_size or f.stat().st_mtime_ns!=st.st_mtime_ns:raise Invalid('文件已更改，请重新压缩。')
        for f in files:add(f,f.name)

def unpack(source,dest,update):
    lib=C.CDLL('libarchive.so.13')
    ptr,s,num=C.c_void_p,C.c_char_p,C.c_int
    def bind(name,rest,*args):
        f=getattr(lib,'archive_'+name);f.restype=rest;f.argtypes=list(args);return f
    a=bind('read_new',ptr)()
    if not a:raise MemoryError()
    free=bind('read_free',num,ptr)
    try:
        bind('read_support_filter_all',num,ptr)(a)
        for fmt in ('zip','tar','7zip','rar','rar5'):
            bind('read_support_format_'+fmt,num,ptr)(a)
        result=bind('read_open_filename',num,ptr,s,C.c_size_t)(a,bytes(source),131072)
        if result!=0:raise Invalid('无法读取此压缩包，请确认文件完整。')
        entry=ptr()
        next_entry=bind('read_next_header',num,ptr,C.POINTER(ptr))
        content=bind('read_data',C.c_ssize_t,ptr,ptr,C.c_size_t)
        name=bind('entry_pathname',s,ptr)
        encrypted=bind('entry_is_encrypted',num,ptr)
        mode=bind('entry_filetype',C.c_uint,ptr)
        link=bind('entry_hardlink',s,ptr)
        symlink=bind('entry_symlink',s,ptr)
        size=bind('entry_size',C.c_int64,ptr)
        buf=C.create_string_buffer(1024*512)
        left=shutil.disk_usage(dest).free-64*1024**2
        for index in range(100001):
            rc=next_entry(a,C.byref(entry))
            if rc==1:break
            if index==100000:raise Invalid('压缩包内文件过多。')
            if rc!=0 or not name(entry):raise Invalid('无法读取压缩包中的文件名。')
            if encrypted(entry):raise Invalid('请用压缩包管理器输入密码后解压。')
            raw=os.fsdecode(name(entry)).replace('\\','/')
            path=Path(raw)
            if (path.is_absolute() or '..' in path.parts or ':' in raw[:2] or link(entry)!=None
                or symlink(entry)!=None or mode(entry) not in (stat.S_IFDIR,stat.S_IFREG)):
                raise Invalid('压缩包含有不安全路径、链接或特殊文件。')
            update(raw)
            target=dest/path
            if mode(entry)==stat.S_IFDIR:
                target.mkdir(parents=True,exist_ok=True)
                continue
            if not path.parts:raise Invalid('文件名无效。')
            if size(entry)>left:raise Invalid('剩余空间不足，请选择其他位置。')
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as out:
                while True:
                    n=content(a,buf,len(buf))
                    if n==0:break
                    if n<0:raise Invalid('文件损坏或需要密码，未完成解压。')
                    left-=n
                    if left<0:raise Invalid('剩余空间不足。')
                    out.write(buf.raw[:n]);update(raw)
        if bind('read_close',num,ptr)(a)!=0:raise Invalid('压缩包校验失败。')
    finally:free(a)

def execute(mode,files,parent,update=lambda _:None):
    if not files or mode not in ('zip','extract','choose') or (mode!='zip' and len(files)!=1):
        raise Invalid('请选择文件。')
    if any(f.is_symlink() for f in files):raise Invalid('请直接选择原文件。')
    source=files[0]
    with tempfile.TemporaryDirectory(dir=parent,prefix='.miniai-archive-') as folder:
        temp=Path(folder)/'data'
        if mode=='zip':
            stem=(source.name if source.is_dir() else source.stem) if len(files)==1 else '压缩文件'
            add_zip(temp,files,update)
            update('')
            return install(temp,parent,stem,'.zip')
        temp.mkdir()
        unpack(source,temp,update)
        update('')
        return install(temp,parent,base_name(source))

def main(mode,files):
    import gi,subprocess
    gi.require_version('Gtk','3.0')
    from gi.repository import Gtk,GLib
    os.umask(0o077)
    parent=files[0].parent
    if mode=='choose':
        d=Gtk.FileChooserDialog(title='选择解压位置',action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons('取消',Gtk.ResponseType.CANCEL,'解压',Gtk.ResponseType.OK)
        d.set_current_folder(str(parent))
        if d.run()!=Gtk.ResponseType.OK:return
        parent=Path(d.get_filename());d.destroy()
    title='正在压缩' if mode=='zip' else '正在解压'
    dialog=Gtk.Dialog(title=title)
    dialog.set_default_size(380,116)
    area=dialog.get_content_area();area.set_border_width(16);area.set_spacing(12)
    label=Gtk.Label(label=title,xalign=0,ellipsize=2,max_width_chars=40)
    progress=Gtk.ProgressBar()
    area.add(label);area.add(progress)
    stop=threading.Event()
    button=dialog.add_button('取消',Gtk.ResponseType.CANCEL)
    def cancel(*args):
        stop.set();label.set_text('正在取消…');button.set_sensitive(False);return True
    dialog.connect('delete-event',cancel);dialog.connect('response',cancel)
    status=['']
    def update(name):
        if stop.is_set():raise Cancelled()
        status[0]=name
    def tick():
        if not stop.is_set():label.set_text(title+'  '+status[0])
        progress.pulse();return True
    def complete(result,problem):
        dialog.destroy()
        if problem:
            d=Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,buttons=Gtk.ButtonsType.CLOSE,text='压缩失败' if mode=='zip' else '解压失败')
            d.format_secondary_text(problem);d.run();d.destroy()
        elif result:
            if mode=='zip':
                subprocess.Popen(['notify-send','压缩完成',GLib.markup_escape_text(result.name)])
            else:subprocess.Popen(['thunar','--window',str(result)])
        Gtk.main_quit();return False
    def worker():
        problem=result=None
        try:result=execute(mode,files,parent,update)
        except Cancelled:pass
        except Invalid as e:problem=str(e)
        except PermissionError:problem='没有写入权限，请选择其他文件夹。'
        except FileExistsError:problem='压缩包内有重名文件，未覆盖任何文件。'
        except OSError as e:problem='磁盘空间不足。' if e.errno==errno.ENOSPC else '请检查文件、保存目录和可用空间。'
        except Exception:problem='无法处理这些文件。'
        GLib.idle_add(complete,result,problem)
    GLib.timeout_add(95,tick)
    dialog.show_all()
    threading.Thread(target=worker).start()
    Gtk.main()

if __name__=='__main__' and len(sys.argv)>2:
    main(sys.argv[1],[Path(x).absolute() for x in sys.argv[2:]])
