#!/usr/bin/python3 -IB
"""Idempotent, per-user menu and a single desktop folder. Keep personal defaults intact."""
from pathlib import Path as P
import os,sys,re,hashlib,subprocess as sp,json,stat,tempfile,runpy
from gi.repository import Gio,GioUnix,GLib
base=P(__file__).resolve().parent
image=base/'runtime'
off=P('/opt/s800-office')
bridge=runpy.run_path(str(off/'launch.py'))
lib=runpy.run_path(str(off/'publish.py'))
put=lib['put'];digest=lib['digest'];owned=lib['owned'];meta=lib['meta'];check=lib['check']
home=P.home();apps=home/'.local/share/applications'
desk=home/'桌面';drawer=desk/'常用软件'
state=home/'.local/share/s800-workstation'
db=state/'menu.json'
mime=home/'.config/mimeapps.list'
icons='usr/share/icons/hicolor/256x256/apps/'
makers={
 'wemeet':('wemeetapp','腾讯会议','opt/wemeet/wemeet.svg','wemeetapp','Network;VideoConference;','wemeet tencent meeting tengxunhuiyi txhy 会议 视频会议 开会'),
 'ding':('com.alibabainc.dingtalk','钉钉','opt/apps/com.alibabainc.dingtalk/files/logo.ico','com.alibabainc.dingtalk','Network;InstantMessaging;','dingtalk dingding dd 消息 群聊 会议 视频会议 办公'),
 'feishu':('bytedance-feishu','飞书','opt/bytedance/feishu/product_logo_256.png','Bytedance-feishu','Network;InstantMessaging;','feishu lark fs 协作 云文档 视频会议 办公'),
 'netdisk':('baidunetdisk','百度网盘','opt/baidunetdisk/desktop-original.png','baidunetdisk','Network;FileTransfer;','baidunetdisk baiduwangpan bdwp 云盘 网盘 文件 同步'),
 'localsend':('localsend_app','LocalSend 互传',icons+'localsend_app.png','Org.localsend.localsend_app','Network;FileTransfer;','localsend shouji huchuan 手机互传 局域网 传输 文件传输 发送 接收'),
 'rustdesk':('rustdesk','RustDesk 远程协助',icons+'rustdesk.png','Rustdesk','Network;RemoteAccess;','rustdesk yuancheng xiezhu 远程桌面 远程控制 远程协助')}
native={
 'chromium':('chromium','Chromium 浏览器','Chromium','chromium google chrome 谷歌 浏览器 上网 liulanqi'),
 'pinta':('com.github.PintaProject.Pinta','Pinta 画图','com.github.PintaProject.Pinta','pinta paint 画图 绘图 huatu 画板 图片 编辑'),
 'gimp':('gimp','GIMP 图像编辑','gimp','gimp 修图 xiutu tuxiang 图像处理 图片 照片 编辑'),
 'thunderbird':('thunderbird','Thunderbird 邮件','thunderbird','thunderbird 邮箱 mail youjian youxiang 电子邮件 雷鸟'),
 'remmina':('org.remmina.Remmina','Remmina 远程桌面','org.remmina.Remmina','remmina rdp vnc ssh 远程桌面 远程连接 yuancheng 远程协助'),
 'keepassxc':('org.keepassxc.KeePassXC','KeePassXC 密码库','org.keepassxc.KeePassXC','keepassxc mima 密码 密码管理器 密码库 保险箱')}
def menu():
    result={}
    for act,(key,name,icon,wm,groups,words) in makers.items():
        full=image/icon
        check(full.is_file() and full.resolve()==full,'图片缺失 '+key)
        data=f'[Desktop Entry]\nType=Application\nExec={base}/app {act}\nIcon={full}\nTerminal=false\nStartupNotify=false\nCategories={groups}\n'
        result[act]=(key,name,decorate(data,act,name,wm,words))
    for act,(key,name,wm,words) in native.items():
        f=P('/usr/share/applications')/(key+'.desktop')
        check(f.is_file() and f.stat().st_uid==0,f)
        data=f.read_text()
        if act=='chromium':
            data=data.replace('Exec=chromium %U','Exec='+str(base)+'/app chromium %U')
            data=re.sub(r'(?m)^Exec=chromium( --incognito)?$',r'Exec=/usr/bin/chromium --no-first-run --no-default-browser-check --lang=zh-CN --ozone-platform=wayland --enable-wayland-ime --disable-background-mode\1',data)
        elif act=='remmina':
            data=data.replace('Exec=remmina-file-wrapper %U','Exec=/usr/bin/remmina --no-tray-icon --disable-stats --disable-news %U')
        elif act=='gimp':
            # The desktop shell and Thunar have different LANGUAGE fallbacks. Pin GIMP
            # to the Chinese cache's locale to avoid rescanning 123 plug-ins on each switch.
            data=data.replace('Exec=gimp-3.2 %U','Exec=/usr/bin/env LANGUAGE=zh_CN:zh gimp-3.2 --no-splash %U')
        result[act]=(key,name,decorate(data,act,name,wm,words))
    return result
def decorate(data,act,name,wm,words):
    first,sep,actions=data.partition('\n[Desktop Action ')
    # Keep the original file filters, action submenus and non-Chinese translations.
    first=re.sub(r'(?m)^(?:(?:Name|X-GNOME-FullName|Keywords)(?:\[zh(?:_CN)?\])?|Comment(?:\[[^]]+\])?|StartupWMClass|X-S800-[A-Za-z]+)=.*\n?', '',first+'\n')
    fields=['Name='+name,'Name[zh_CN]='+name,'Keywords='+words.replace(' ',';')+';', 'StartupWMClass='+wm,
            'X-S800-Workstation='+act,'X-S800-Office=workstation-'+act]
    first=first.rstrip()+'\n'+'\n'.join(fields)+'\n'
    return (first+sep+actions).encode()
def handler(m):
    x=Gio.AppInfo.get_default_for_type(m,False)
    return x.get_id() if x else None
def items():
    files={};records=menu()
    for action,(key,name,data) in records.items():
        files[apps/(key+'.desktop')]=data,0o644
        short={'keepassxc':'KeePassXC','remmina':'Remmina 远程','rustdesk':'RustDesk 协助'}.get(action,name)
        icondata=data.replace(('Name='+name+'\n').encode(),('Name='+short+'\n').encode()).replace(
            ('Name[zh_CN]='+name+'\n').encode(),('Name[zh_CN]='+short+'\n').encode())
        files[drawer/(name+'.desktop')]=icondata,0o755
    label='百度网盘文件夹（仅复制）'
    item=home/'.local/share/Thunar/sendto/s800-netdisk.desktop'
    files[item]=(f'[Desktop Entry]\nType=Application\nName={label}\nName[zh_CN]={label}\nIcon={image}/opt/baidunetdisk/desktop-original.png\nExec={base}/sendto %F\nTerminal=false\nStartupNotify=false\n').encode(),0o644
    return files,records
def validate(records):
    with tempfile.TemporaryDirectory() as d:
        for key,name,data in records.values():
            f=P(d)/(key+'.desktop')
            f.write_bytes(data)
            r=sp.run(['desktop-file-validate',f],capture_output=True,text=True)
            check(r.returncode==0,r.stdout[:350]+r.stderr[:100])
def remmina_defaults(home):
    # Remmina 1.4.43 otherwise creates an enabled "remmina -i" at first launch,
    # even with --no-tray-icon. Respect pre-existing user preferences.
    d=home/'.config/autostart'
    target=d/'remmina-applet.desktop'
    if target.exists() or target.is_symlink() or (home/'.config/remmina/remmina.pref').exists():return
    owned(d)
    d.mkdir(0o700,parents=True,exist_ok=True)
    owned(d)
    try:
        with target.open('x') as f:
            f.write('[Desktop Entry]\nVersion=1.0\nType=Application\nName=Remmina\nExec=remmina -i\nHidden=true\nX-GNOME-Autostart-enabled=false\n')
    except FileExistsError:pass
def main():
    os.umask(0o077)
    _,run,_,_,_,_,qa=bridge['desktop']()
    check(base.stat().st_uid==0 and not base.stat().st_mode&0o022 and
        (base==P('/opt/s800-workstation') or qa and re.fullmatch('/opt/[.]s800-apps[.][A-Za-z0-9]{8}/out',str(base))),'安装路径异常')
    check(P(GLib.get_user_data_dir())==apps.parent and GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)==str(desk),'桌面目录异常')
    check(sys.argv[1:] in (['check'],['install'],['plan']),'mode')
    write=sys.argv[1]=='install'
    for p in (desk,apps,state,drawer,db,mime):owned(p)
    files,records=items()
    validate(records)
    old=json.loads(db.read_text()) if db.is_file() else {}
    for path,(data,mode) in files.items():
        owned(path)
        if path.exists() and path.read_bytes()!=data:
            check(digest(path.read_bytes())==old.get('files',{}).get(str(path)),'已自定义 '+path.name)
    if sys.argv[1]=='plan':
        print('validated',len(records),'launchers');return
    if write:
        for d in (state,drawer,apps):
            d.mkdir(0o700,exist_ok=True,parents=True);owned(d)
        check(not state.stat().st_mode&0o077,'配置目录权限异常')
        if not db.exists() and mime.exists() and not (state/'mimeapps.before').exists():put(state/'mimeapps.before',mime.read_bytes(),0o600)
        # First use only. Keep existing per-user preferences and let GIMP manage future edits.
        runpy.run_path(str(base/'seed-gimp.py'))['first'](home)
        remmina_defaults(home)
        for p,(data,mode) in files.items():
            put(p,data,mode)
            if p.parent==drawer:meta(p,data,True)
        sp.run(['update-desktop-database',apps],check=True)
        # Preserve an explicit default. Only resolve implicit fallback to the newly installed browser.
        chosen={}
        fallbacks=dict.fromkeys(('x-scheme-handler/https','x-scheme-handler/http','text/html','application/xhtml+xml'),'firefox.desktop')
        fallbacks.update(dict.fromkeys(('image/png','image/jpeg','image/gif','image/webp'),'org.xfce.ristretto.desktop'))
        if mime.is_file():
            keyfile=GLib.KeyFile()
            keyfile.load_from_file(str(mime),GLib.KeyFileFlags.NONE)
            for fmt in fallbacks:
                try:chosen[fmt]=keyfile.get_string('Default Applications',fmt)
                except GLib.Error:pass
        for fmt,target in fallbacks.items():
            if not chosen.get(fmt) and handler(fmt) in ('chromium.desktop',None):
                if target=='firefox.desktop' and chosen.get('x-scheme-handler/https','firefox.desktop').split(';')[0]!='firefox.desktop':
                    continue
                original=GioUnix.DesktopAppInfo.new(target)
                if original and fmt in original.get_supported_types():check(original.set_as_default_for_type(fmt),fmt)
        data={'files':{str(p):digest(b) for p,(b,_) in files.items()}}
        put(db,(json.dumps(data,indent=2,ensure_ascii=False)+'\n').encode(),0o600)
    for p,(data,mode) in files.items():
        check(p.is_file() and stat.S_IMODE(p.stat().st_mode)==mode and p.read_bytes()==data,p.name)
        if p.parent==drawer:meta(p,data,False)
    for act,(key,name,data) in records.items():
        f=GioUnix.DesktopAppInfo.new(key+'.desktop')
        check(f and f.should_show() and P(f.get_filename())==apps/(key+'.desktop') and f.get_display_name()==name,'显示名称 '+key)
        check(f.get_icon() and f.get_keywords() and f.get_startup_wm_class(),'图标或索引 '+key)
        check(not (home/'.config/autostart'/(key+'.desktop')).exists(),'意外自启动 '+key)
    defaults={m:handler(m) for m in ['text/html','application/xhtml+xml','x-scheme-handler/http','x-scheme-handler/https','image/png','image/jpeg','text/plain','inode/directory','application/pdf','application/zip','application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','application/vnd.openxmlformats-officedocument.presentationml.presentation','message/rfc822','application/x-keepass2']}
    if not qa:
        for m,e in [('x-scheme-handler/https','firefox.desktop'),('image/png','org.xfce.ristretto.desktop'),('application/pdf','org.gnome.Papers.desktop'),('inode/directory','thunar.desktop')]:
            check(defaults[m]==e,m)
    print(json.dumps(dict(launchers=len(records),trusted=len(records),desktop_folders=1,defaults=defaults,qa=bool(qa)),sort_keys=True))
if __name__=='__main__':main()
