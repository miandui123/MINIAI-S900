#!/usr/bin/python3 -IB
"""Register user-facing shortcuts and file associations. No systemwide defaults."""
import os,hashlib,sys,json,re,stat,tempfile,subprocess as sp,shutil
from pathlib import Path
from gi.repository import Gio,GLib,GioUnix
BASE=Path(__file__).resolve().parent
HOME=Path.home()
RUN=Path(os.environ['XDG_RUNTIME_DIR'])
APP=HOME/'.local/share/applications'
CONFIG=HOME/'.config'
DESK=HOME/'桌面'
STATE=HOME/'.local/share/s800-office'
OFFICE=BASE/'runtime/opt/kingsoft/wps-office/office6/mui/zh_CN/templates'
ICONS=BASE/'runtime/usr/share/icons/hicolor'
WICON=lambda n:str(ICONS/'256x256/apps'/('wps-office2023-'+n+'.png'))
def check(test,why):
    if not test:raise RuntimeError(str(why))
def owned(path):
    check(path.resolve()==path and (not path.exists() or path.stat().st_uid==1000),path)
def digest(data):return hashlib.sha256(data).hexdigest()
def put(p,data,mode):
    owned(p)
    if p.exists() and p.read_bytes()==data:
        if stat.S_IMODE(p.stat().st_mode)!=mode:p.chmod(mode)
        return
    p.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        f.write(data);f.flush();os.fchmod(f.fileno(),mode)
    os.replace(f.name,p)
def meta(p,data,write):
    target=Gio.File.new_for_path(str(p))
    for key,value in [('metadata::xfce-exe-checksum',digest(data)),('metadata::trusted','true')]:
        check(p.read_bytes()==data and stat.S_IMODE(p.stat().st_mode)==0o755,'desktop file differs')
        if write:sp.run(['gio','set',str(p),key,value],check=True)
        check(target.query_info(key,Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,None).get_attribute_string(key)==value,'desktop registration failed: '+p.name)
def system_mimes(key):
    p=Path('/usr/share/applications')/(key+'.desktop')
    if not p.is_file():return []
    v=next((s[9:] for s in p.read_text().splitlines() if s.startswith('MimeType=')),'')
    return [v for v in v.split(';') if v and '/' in v and not v.startswith('x-scheme-handler/')]
types={
    'writer':['application/msword','application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/vnd.oasis.opendocument.text','application/vnd.ms-word.document.macroEnabled.12','application/rtf'],
    'calc':['application/vnd.ms-excel','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','application/vnd.oasis.opendocument.spreadsheet','application/vnd.ms-excel.sheet.macroEnabled.12','text/csv'],
    'impress':['application/vnd.ms-powerpoint','application/vnd.openxmlformats-officedocument.presentationml.presentation','application/vnd.oasis.opendocument.presentation','application/vnd.ms-powerpoint.presentation.macroEnabled.12'],
    'archive':['application/zip','application/x-7z-compressed','application/vnd.rar','application/x-rar','application/x-rar-compressed','application/x-tar','application/x-compressed-tar','application/x-xz-compressed-tar','application/gzip','application/x-bzip-compressed-tar'],
    'reader':['application/pdf'],
    'wps':['application/x-s800-wps'],'et':['application/x-s800-et'],'wpp':['application/x-s800-dps']
}
extra={'wps':types['writer'][:-1],'et':types['calc'][:4],'wpp':types['impress'],'wpspdf':['application/pdf'],'pages':['application/pdf']}
launchers=[
 ('wechat','wechat','微信','微信',str(ICONS/'512x512/apps/wechat.png'),'wechat','聊天 通话 文件传输 weixin wechat','Network;InstantMessaging;'),
 ('qq','qq','QQ','QQ',str(ICONS/'512x512/apps/qq.png'),'QQ','腾讯 QQ 聊天 群聊 文件传输','Network;InstantMessaging;'),
 ('startcenter','libreoffice-startcenter','LibreOffice 办公','LibreOffice 办公','libreoffice-startcenter','libreoffice-startcenter','本地办公 文字 表格 演示 文档 office bangong','Office;'),
 ('writer','libreoffice-writer','LibreOffice 文字',None,'libreoffice-writer','libreoffice-writer','文档 Word Writer DOC DOCX 打字 wendang wenzi','Office;WordProcessor;'),
 ('calc','libreoffice-calc','LibreOffice 表格',None,'libreoffice-calc','libreoffice-calc','电子表格 Excel Calc XLS XLSX CSV 统计 制表 biaoge','Office;Spreadsheet;'),
 ('impress','libreoffice-impress','LibreOffice 演示',None,'libreoffice-impress','libreoffice-impress','幻灯片 PowerPoint Impress PPT PPTX yanshi huandengpian','Office;Presentation;'),
 ('wpsoffice','wps-office','WPS Office','WPS Office',WICON('kprometheus'),'wpsoffice','金山 WPS 365 办公 文档 bangong','Office;'),
 ('wps','wps-office-wps','WPS 文字',None,WICON('wpsmain'),'wps','Word 文档 金山 docx wenzi','Office;WordProcessor;'),
 ('et','wps-office-et','WPS 表格',None,WICON('etmain'),'et','Excel 电子表格 金山 xlsx biaoge','Office;Spreadsheet;'),
 ('wpp','wps-office-wpp','WPS 演示',None,WICON('wppmain'),'wpp','PowerPoint 幻灯片 金山 pptx yanshi','Office;Presentation;'),
 ('wpspdf','wps-office-pdf','WPS PDF',None,WICON('pdfmain'),'wpspdf','金山 PDF 阅读 转换','Office;Viewer;'),
 ('web','s800-microsoft365','Microsoft 365 网页版','Microsoft 365',str(BASE/'365.svg'),'','微软 Office 365 Word Excel PowerPoint 在线办公','Office;Network;'),
 ('archive','org.gnome.FileRoller','压缩与解压',None,'org.gnome.FileRoller','org.gnome.FileRoller','7-Zip 7zip zip 7z rar 解压缩 归档 jieya yasuo','Utility;Archiving;Compression;'),
 ('reader','org.gnome.Papers','PDF 阅读器',None,'org.gnome.Papers','org.gnome.Papers','PDF 查看 阅读 打印 yuedu','Office;Viewer;'),
 ('pages','com.github.jeromerobert.pdfarranger','PDF 合并与拆分',None,'com.github.jeromerobert.pdfarranger','com.github.jeromerobert.pdfarranger','PDF 整理 拆分 合并 旋转 页面 提取 hebing chaifen','Office;'),
 ('scan','org.gnome.SimpleScan','文档扫描',None,'org.gnome.SimpleScan','org.gnome.SimpleScan','扫描仪 图片 PDF scanner saomiao','Graphics;Scanning;'),
 ('print','system-config-printer','打印机与队列',None,'printer','system-config-printer','打印设置 添加打印机 printer dayin','Settings;HardwareSettings;'),
 ('share','s800-share','连接网络文件夹',None,'folder-remote','s800-share','网络邻居 共享 局域网 Windows NAS SMB 连接网络驱动器 gongxiang wangluo','Network;FileTransfer;'),
 ('snip','s800-snip','截图与标注',None,'/opt/m6-shell/icons/camera.svg','s800-snip','截屏 剪图 Snip 画笔 屏幕截图 Win Shift S jietu biaozhu','Utility;')
]
def records():
    files={};by={}
    for action,key,label,desk,icon,wm,desc,category in launchers:
        by[action]=key+'.desktop'
        mime=list(dict.fromkeys(types.get(action,[])+extra.get(action,[])+(system_mimes(key) if action in ('writer','calc','impress','reader','archive') else [])))
        if action in ('writer','calc','impress'):mime=[t for t in mime if t not in ('text/plain','text/html','application/pdf')]
        arg=' %F' if action in ('wps','et','wpp','wpspdf') else ' %U' if mime else ''
        if icon.startswith('/'):check(Path(icon).is_file(),icon)
        data=('[Desktop Entry]\nVersion=1.0\nType=Application\nName='+label+'\nName[zh_CN]='+label+
              '\nExec='+str(BASE/'office')+' '+action+arg+'\nIcon='+icon+'\nTerminal=false\nStartupNotify=false\nCategories='+category+
              '\nKeywords='+desc.replace(' ',';')+';\n'+('StartupWMClass='+wm+'\n' if wm else '')+
              ('MimeType='+';'.join(mime)+';\n' if mime else '')+
              'X-S800-Office='+action+'\n').encode()
        files[APP/(key+'.desktop')]=(data,0o644)
        if desk:
            # No long comments or paths in hover labels.
            desktop=data.decode().replace('Name='+label+'\n','Name='+desk+'\n').replace('Name[zh_CN]='+label+'\n','Name[zh_CN]='+desk+'\n')
            files[DESK/(desk+'.desktop')]=(desktop.encode(),0o755)
    m=['<?xml version="1.0" encoding="UTF-8"?>','<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">']
    for ext,n in [('wps','文字'),('et','表格'),('dps','演示')]:
        m.append('<mime-type type="application/x-s800-'+ext+'"><comment>WPS '+n+'</comment><glob pattern="*.'+ext+'" weight="61"/></mime-type>')
    m.append('</mime-info>')
    files[HOME/'.local/share/mime/packages/s800-office.xml']=(('\n'.join(m)+'\n').encode(),0o644)
    return files,by
def main():
    os.umask(0o077)
    check(os.getuid()==os.geteuid()==1000 and BASE.stat().st_uid==0 and not BASE.stat().st_mode&0o022,'invalid user or app')
    qa=HOME.name=='m6-ui-preview' and HOME.parent.parent==Path('/tmp') and re.fullmatch(r's800-qa\.[A-Za-z0-9]{8}',HOME.parent.name) and RUN==HOME/'run' and os.environ.get('WLR_BACKENDS')=='headless'
    live=BASE==Path('/opt/s800-office') and HOME==Path('/home/m6') and RUN==Path('/run/user/1000')
    check(live or qa,'invalid session')
    check(os.environ['DBUS_SESSION_BUS_ADDRESS']==(RUN/('bus-address' if qa else 'session-bus')).read_text().strip(),'wrong bus')
    check(Path(GLib.get_user_data_dir())==APP.parent and GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)==str(DESK),'custom home')
    write=sys.argv[1:]==['install']
    check(write or sys.argv[1:]==['check'],'mode')
    for d in [APP,DESK,CONFIG,STATE,HOME/'模板',HOME/'.local/share/mime']:
        owned(d);d.mkdir(exist_ok=True,parents=True);owned(d)
    check(not STATE.stat().st_mode&0o077,'private directory')
    db=STATE/'desktop.json'
    owned(db)
    old=json.loads(db.read_text()) if db.exists() else {}
    files,by=records()
    profile=CONFIG/'libreoffice/4/user/registrymodifications.xcu'
    if not profile.exists() and write:files[profile]=((BASE/'first-run.xcu').read_bytes(),0o600)
    for ext,label in [('docx','Word 文档'),('xlsx','Excel 工作表'),('pptx','PowerPoint 演示文稿')]:
        p=HOME/'模板'/(label+'.'+ext)
        if not p.exists() and write:files[p]=((OFFICE/('newfile.'+ext)).read_bytes(),0o600)
    mime=CONFIG/'mimeapps.list'
    for p in [*files,mime]:owned(p)
    for p,(b,mode) in files.items():
        if p.exists() and p.read_bytes()!=b:
            check(write and digest(p.read_bytes())==old.get('managed',{}).get(str(p)),'personalized shortcut: '+str(p))
    if write:
        if not db.exists() and mime.exists():put(STATE/'mimeapps.before',mime.read_bytes(),0o600)
        for p,(b,mode) in files.items():put(p,b,mode)
        for p in files:
            if p.parent==APP:
                ans=sp.run(['desktop-file-validate',p],text=True,stdout=sp.PIPE,stderr=sp.STDOUT)
                check(ans.returncode==0,p.name+': '+ans.stdout[:400])
        for prog,d in [('update-desktop-database',APP),('update-mime-database',HOME/'.local/share/mime')]:
            sp.run([prog,d],check=True)
        for action,exts in types.items():
            item=GioUnix.DesktopAppInfo.new(by[action])
            check(item is not None,by[action])
            for key in exts:check(item.set_as_default_for_type(key),key)
        owned(mime)
        saved=old.get('managed',{})
        saved.update({str(p):digest(b) for p,(b,m) in files.items()})
        put(db,(json.dumps({'managed':saved},ensure_ascii=False,indent=2)+'\n').encode(),0o600)
    for p,(data,mode) in files.items():
        check(p.read_bytes()==data and stat.S_IMODE(p.stat().st_mode)==mode,p.name)
        if p.parent==DESK:meta(p,data,write)
    for action,key in by.items():
        info=GioUnix.DesktopAppInfo.new(key)
        check(info and info.should_show() and Path(info.get_filename())==APP/key,key)
    for action,exts in types.items():
        for key in exts:
            item=Gio.AppInfo.get_default_for_type(key,False)
            check(item and item.get_id()==by[action],key+' default')
    for office,wps in [('writer','wps'),('calc','et'),('impress','wpp'),('reader','wpspdf')]:
        k=types[office][1 if office!='reader' else 0]
        check(by[wps] in [i.get_id() for i in Gio.AppInfo.get_all_for_type(k)],k+' app list')
    if live:
        for key,id_ in [('x-scheme-handler/https','firefox.desktop'),('text/plain','org.xfce.mousepad.desktop'),('inode/directory','thunar.desktop')]:
            check(Gio.AppInfo.get_default_for_type(key,False).get_id()==id_,key)
    print(len(by),'launchers,',len([p for p in files if p.parent==DESK]),'trusted desktop icons,',sum(map(len,types.values())),'associations verified')
if __name__=='__main__':main()
