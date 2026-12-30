import sys,os,gi,threading,subprocess,math
_before84=os.environ.get('GDK_BACKEND')
_ui84=('--check' not in sys.argv and os.environ.get('DISPLAY') and
       os.environ.get('GTK_IM_MODULE')=='ibus' and
       (not _before84 or _before84.split(',')[0]=='wayland'))
if _ui84:
 os.environ['GDK_BACKEND']='x11,wayland'
sys.path.insert(0,'/opt/miniai-store')
from engine import *
import transfers as tr
import app_data
gi.require_version('Gtk','3.0')
gi.require_version('GioUnix','2.0')
gi.require_version('Gdk','3.0')
from gi.repository import Gtk,Gdk,GdkPixbuf,GioUnix,GLib,Pango
if _ui84:
 if _before84 is None:os.environ.pop('GDK_BACKEND',None)
 else:os.environ['GDK_BACKEND']=_before84
ART=BASE/'art2'
QA='--check' in sys.argv
CSS="""
.updatebox {background:#f3edff;border-radius:16px;padding:21px}
button.pill.primary {background:#7436cf;color:white;padding:8px 19px}
button.pill.primary:hover {background:#6025b3}
button.pill.primary:disabled {background:#aa94c8}
.counter {background:#783bd2;color:white;font-weight:bold;font-size:12px;padding:1px 7px;border-radius:14px}
.transfer {background:#f9f7fd;border-radius:15px;padding:20px}
.accent {color:#6730bf}
.bad {color:#b5382d}
progressbar trough {background:#e6dcf5;border:none;min-height:7px;border-radius:5px}
progressbar progress {background:#8246dc;border:none;min-height:7px;border-radius:5px}
window, .main, .main viewport {background:#fff;color:#181921}
window, button, entry {font:15px "Noto Sans CJK SC";color:#191a21}
.titlebar {background:white;border:none;box-shadow:none;padding:0;min-height:0}
.side {background:#f6f3fc;border-right:1px solid #e8e1f1}
button,button:checked {border:none;box-shadow:none;text-shadow:none;background:transparent;padding:0;min-height:0;min-width:0;border-radius:10px}
button:hover {background-color:rgba(115,52,208,.065)}
button:active {background-color:rgba(115,52,208,.14)}
button.nav {padding:7px 12px}
button.nav.selected {background:#e6d9fc;color:#5721ab;font-weight:600}
button.link {color:#6a2bc1;font-size:14px;padding:5px 7px}
button.muted {font-size:14px;color:#565f6e;padding:6px 10px}
button.pill {background:#f2ecfd;color:#6225bb;border-radius:25px;font:bold 14px "Noto Sans CJK SC";padding:5px 17px}
button.pill:hover {background:#e6d9fd}
button.white {background:#fff;padding:7px 20px}
button.white:hover {background:#f2edfc}
button.redtext {color:#c23232}
button.pill.remove73 {color:#b4263d;background:#fff1f3}
button.pill.remove73:hover {background:#ffdee4}
button.pill.remove73:disabled {color:#a8989b;background:#f6f3f4}
button.caption {border-radius:0;min-width:46px;min-height:34px;color:#25262a;padding:0}
button.caption:hover {background:#e9e9eb}
button.caption:active {background:#dadbdd}
button.exit:hover {background:#c42b1c;color:white}
button.exit:active {background:#a9261b;color:white}
entry {background:#fefcff;border:1px solid #ded6eb;box-shadow:none;border-radius:11px;padding:5px 9px;font-size:14px;min-height:26px}
entry selection {background:#7436cf;color:white}
spinner {color:#7436cf}
entry:focus {border-color:#8a4ce5}
.dim {color:#70697e;font-size:13px}
.heading {font-weight:bold;font-size:33px}
.h2 {font-weight:bold;font-size:22px}
.name {font-weight:600;font-size:16px}
.group {font-weight:600;font-size:12px;color:#746987}
.hero {font-weight:bold;font-size:32px}
.intro {font-size:16px}
.tag {font-size:13px;font-weight:bold}
.purple {color:#271954}
.light {color:white}
.story {font-size:18px;font-weight:bold}
.blue {color:#153876}
.brown {color:#803816}
.rule {border-bottom:1px solid #ece7f2}
.detail {background:#f8f5fd;border-radius:16px;padding:24px}
"""
def style(w,*names):
 for n in names:w.get_style_context().add_class(n)
 return w
def box(v=False,gap=0):
 return Gtk.Box(orientation=int(v),spacing=gap)
def put(b,w,expand=False):
 b.pack_start(w,expand,True,0);return w
def pad(w,x=0,y=0):
 w.set_margin_start(x);w.set_margin_end(x);w.set_margin_top(y);w.set_margin_bottom(y);return w
def text(t,*classes,clip=False):
 w=style(Gtk.Label(label=t,xalign=0),*classes)
 if clip:w.set_ellipsize(Pango.EllipsizeMode.END);w.set_max_width_chars(1)
 return w
def btn(label,fn,*classes):
 w=style(Gtk.Button(),*classes)
 if isinstance(label,str):w.set_label(label)
 else:w.add(label)
 w.connect('clicked',lambda *_:fn());w.set_valign(Gtk.Align.CENTER)
 return w
def tip(w,t):w.set_tooltip_text(t);return w
def image(p,s):
 pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p),s,s,True)
 return Gtk.Image.new_from_pixbuf(pix)
def ico(name,s):
 return image(BASE/'store-v2-256.png' if name=='store' else ICONS/(name+'.png'),s)
def glyph(n,size=20):
 loader=GdkPixbuf.PixbufLoader.new_with_type('svg')
 loader.set_size(size,size)
 loader.write((ART/f'nav{n}.svg').read_bytes().replace(b'#1376e8',b'#763acb'))
 loader.close()
 return Gtk.Image.new_from_pixbuf(loader.get_pixbuf())
def icon(m,s):
 if m.get('_picture'):
  try:return image(m['_picture'],s)
  except Exception:pass
 if m['id']=='google-chrome':return image(BASE/'google-chrome.png',s)
 if ni.is_native(m['id']):return image(BASE/'native-icons'/(m['id']+'.png'),s)
 if m['id']==LS:
  p=lsbundle.ACTIVE/lsbundle.LOGO
  if not p.is_file():p=lsbundle.RUNTIME/lsbundle.LOGO
  if p.is_file():return image(p,s)
 if 'app' in m:
  try:
   app=m['app'];name=app.get_string('Icon') or ''
   if name.startswith('/'):return image(name,s)
   if name:return Gtk.Image.new_from_pixbuf(Gtk.IconTheme.get_default().load_icon(name,s,Gtk.IconLookupFlags.FORCE_SIZE))
  except Exception:pass
 return ico(m['icon'],s)
# Match registered launchers, never execute a string supplied by a catalog.
native=[
('wechat','微信','社交通讯','聊天、语音与文件传输','weixin wechat wx','messages'),
('qq','QQ','社交通讯','好友聊天与群消息','tengxun qq','messages'),
('wps-office','WPS Office','效率办公','文档、表格与演示','wps wendang','office'),
('workbuddy','WorkBuddy','AI 工具','办公任务与文档处理','work buddy','assistant'),
('chatgpt','Codex','AI 工具','代码编写与项目协作','codex chatgpt','code'),
('bytedance-feishu','飞书','社交通讯','团队沟通与协作','feishu fs','messages'),
('com.alibabainc.dingtalk','钉钉','社交通讯','企业沟通与协同办公','dingding dd','messages'),
('wemeetapp','腾讯会议','社交通讯','音视频会议','tengxunhuiyi txhy','video'),
('thunderbird','Thunderbird','社交通讯','收发与整理电子邮件','youjian mail','mail'),
('libreoffice-startcenter','LibreOffice','效率办公','开源办公套件','office bangong','office'),
('org.xfce.mousepad','记事本','效率办公','随手记录文字','jishiben jsb','notes'),
('localsend_app','LocalSend','文件共享','在局域网中传输文件','huchuan localsend','share'),
('s800-share','网络共享','文件共享','访问局域网共享目录','wangluogongxiang nas smb','nas'),
('baidunetdisk','百度网盘','文件共享','保存与同步云端文件','baiduwangpan bdwp','cloud'),
('gimp','GIMP','摄影与设计','编辑图片与图层','tupian gimp','photos'),
('com.github.PintaProject.Pinta','Pinta','摄影与设计','画图与照片编辑','pinta huatu','brush'),
('s800-snip','截图','摄影与设计','截取屏幕区域','jietu','capture'),
('firefox','Firefox','实用工具','浏览网页','huohu browser','browser'),
('rustdesk','RustDesk','实用工具','远程桌面协助','yuancheng','desktop'),
('org.keepassxc.KeePassXC','KeePassXC','实用工具','管理本地密码库','mima','passwords')]
from native_map import more
native.extend(more)
from gi.repository import Gio
SYSTEM_INVENTORY=Path('/opt/s800-apps54/inventory.json')
SYSTEM_META={'wechat': ('wechat', '微信', '沟通'), 'qq': ('qq', 'QQ', '沟通'), 'wps': ('wps-office', 'WPS Office', '办公'), 'workbuddy': ('workbuddy', 'WorkBuddy', 'AI 助手'), 'chatgpt': ('chatgpt', 'ChatGPT / Codex', 'AI 助手'), 'ding': ('com.alibabainc.dingtalk', '钉钉', '沟通'), 'feishu': ('bytedance-feishu', '飞书', '沟通'), 'wemeet': ('wemeetapp', '腾讯会议', '沟通'), 'localsend': ('localsend_app', 'LocalSend', '工具'), 'baidu': ('baidunetdisk', '百度网盘', '工具'), 'rustdesk': ('rustdesk', 'RustDesk', '工具'), 'libreoffice': ('libreoffice-startcenter', 'LibreOffice', '办公'), 'firefox': ('firefox', 'Firefox', '网络'), 'gimp': ('gimp', 'GIMP', '创作'), 'thunderbird': ('thunderbird', 'Thunderbird', '办公'), 'pinta': ('com.github.PintaProject.Pinta', 'Pinta', '创作'), 'remmina': ('org.remmina.Remmina', 'Remmina', '网络'), 'keepassxc': ('org.keepassxc.KeePassXC', 'KeePassXC', '工具'), 'papers': ('org.gnome.Papers', '文档查看器', '办公'), 'pdfarranger': ('com.github.jeromerobert.pdfarranger', 'PDF 编排', '办公'), 'file-roller': ('org.gnome.FileRoller', '归档管理器', '工具'), 'simple-scan': ('org.gnome.SimpleScan', '文档扫描仪', '办公'), 'drawing': ('com.github.maoschanz.drawing', '画图', '创作'), 'gcolor3': ('nl.hjdskes.gcolor3', '取色器', '创作'), 'gnome-font-viewer': ('org.gnome.font-viewer', '字体查看器', '创作'), 'gnome-calculator': ('org.gnome.Calculator', '科学计算器', '工具')}
SYSTEM_IDS={app[0]:key for key,app in SYSTEM_META.items()}
def inventory73():
 try:
  data=json.loads(SYSTEM_INVENTORY.read_bytes())
  return {k:v for k,v in data.items() if k in SYSTEM_META and v.get('managed')}
 except (OSError,ValueError,AttributeError):return {}
def shared_profile97(key):
 # The sales image also lists unmanaged apps. A missing inventory entry
 # is not evidence that the system copy is absent. Recheck at each step.
 if key!='rustdesk':
  return key in SYSTEM_META and inventory73().get(key,{}).get('installed') is not False
 try:
  p=SYSTEM_INVENTORY
  st=p.lstat()
  if (p.resolve()!=p or not p.is_file() or st.st_uid!=0 or st.st_mode & 0o022 or st.st_size>262144):
   return True
  entry=json.loads(p.read_bytes())[key]
  if not isinstance(entry,dict) or entry.get('installed') is not False:return True
  return os.path.lexists('/opt/s800-workstation/runtime/usr/share/rustdesk/rustdesk')
 except (OSError,KeyError,ValueError,TypeError,RuntimeError):return True
def system_key73(m):
 if 'app' not in m:return ''
 key=m['id']
 if key.startswith('ext:'):return SYSTEM_IDS.get(key[4:],'')
 if key==LS:return 'localsend'
 if key in ni.mapping:return SYSTEM_IDS.get(ni.mapping[key][0],'')
 return ''
def clean_version(value):
 # Exclude distribution revisions, keep vendor build IDs such as QQ's -55723.
 if not isinstance(value,str) or not re.fullmatch(r'[0-9][0-9A-Za-z.+_-]{0,59}',value):return ''
 return re.sub(r'-r\d+$','',value)
# Display data is keyed to the exact signed payload. It never drives install ordering.
_display_versions={}
def version_id(m):return (m['id'],m.get('version',''),m.get('sha256',''))
def load_versions(rows):
 global _display_versions
 path=HOME/'.cache/miniai-store/app-versions.json'
 try:
  data=json.loads(path.read_bytes()) if path.stat().st_size<=512*1024 else {}
  if not isinstance(data,dict):data={}
 except (OSError,ValueError):data={}
 changed=False
 for i,(m,d) in rows.items():
  if not hasattr(rows,'app_versions'):continue
  rec=rows.app_versions.get(d)
  if not isinstance(rec,dict):continue
  k,v=rec.get('kind'),rec.get('value')
  if k in ('web','system'):value={'web':'网页版','system':'随系统更新'}[k]
  elif k in ('core','upstream','product') and clean_version(v):value=('核心 ' if k=='core' else '')+clean_version(v)
  else:value=''
  key=':'.join(version_id(m))
  if data.get(key)!=value:data[key]=value;changed=True
 if changed:
  data=dict(list(data.items())[-1000:])
  try:atomic(path,canonical(data))
  except OSError:pass
 _display_versions={k:v for k,v in data.items() if isinstance(v,str) and (v in ('网页版','随系统更新') or clean_version(v.removeprefix('核心 ')))}
def program_version(m):
 if 'app' in m:
  here=clean_version(inventory73().get(system_key73(m),{}).get('version'))
  if here:return here
 i=m['id']
 v=_display_versions.get(':'.join(version_id(m)))
 if v:return v
 if i=='s800-office365':return '网页版'
 if i in ('s800-share','s800-snip'):return '随系统更新'
 if i=='s800-ai-album' and m.get('sha256')=='bf6e00e7176c6eac4f73c26d7e64355a65d0d4620be779f5a2b2f2efd80a0493':return '核心 3.3.1'
 if i in ('s800-ai-album','s800-tsingpaws'):
  hit=re.search(r'(?:核心 |Immich |升级至 |独立 Linux 服务 · )([0-9]+\.[0-9]+\.[0-9]+)',m.get('changes',''))
  return '核心 '+hit[1] if hit else ''
 if i in ('system-update','capacity','focus-timer'):return clean_version(m.get('version'))
 if i=='s800-workbuddy' and m.get('sha256')=='14285f83f7eb8b68fbc1619c4be0d2b5fddf9338bc7fb1fbdd789a1274b5481a':return '5.11.8'
 hit=re.match(r'(?:原生应用 · |LocalSend |Chrome )([0-9][0-9A-Za-z.+_-]{0,59})(?:[。， ；]|$)',m.get('changes',''))
 if not hit:return ''
 v=clean_version(hit[1])
 return v.removesuffix('-0') if i=='s800-feishu' else v
def adapted_core_version(m):
 # Only the exact signed shell supported by the local M6 adapter uses this runtime.
 # Stay deterministic while the service is stopped or being installed.
 if not m or m.get('id')!='s800-tsingpaws':return ''
 import tsingpaws_desktop as td
 return td.RUNTIME_VERSION if td.supported(m) else ''
def installed_version(m):
 core=adapted_core_version(m)
 return '核心 '+core if core else program_version(m)
def version_change(old,new):
 before=installed_version(old) if old else ''
 after=program_version(new)
 if old and old.get('version')!=new.get('version') and before and before==after:return '兼容性更新 · '+after
 return '软件更新 · '+before+' → '+after if before and after and before!=after else after


def download_key(i):
 if i==LS:return 'localsend'
 return SYSTEM_IDS.get(ni.mapping[i][0],'') if i in ni.mapping else ''
class ApplicationManagement:
 def start73(self):
  self.asking73=False
  self.pending73=0
  self.version73=ver(versions()['desktop'])>=(1,1,73)
  self.monitor73=Gio.File.new_for_path(str(SYSTEM_INVENTORY.parent)).monitor_directory(Gio.FileMonitorFlags.NONE,None)
  self.monitor73.connect('changed',self.watch73)
 def watch73(self,monitor,src,other,kind):
  if not any(f and f.get_basename()=='inventory.json' for f in (src,other)):return
  if self.pending73:GLib.source_remove(self.pending73)
  def refresh():
   self.pending73=0
   if self.closing:return False
   self.ext=detected()
   if not self.busy and self.page not in ('下载管理','更新'):
    self.render()
   return False
  self.pending73=GLib.timeout_add(400,refresh)
 def desktop_task73(self,key):
  verb='del'
  if self.asking73 or self.closing or self.active or self.busy:return
  row=inventory73().get(key)
  if not row or bool(row['installed'])!=(verb=='del'):
   self.ext=detected();self.render();self.status.set_text('应用状态已改变');return
  try:
   bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
   action='manage-package' if self.version73 else 'software'
   args=[GLib.Variant('s',verb+':'+key)] if self.version73 else []
   bus.call_sync('local.m6.Desktop','/local/m6/Desktop','org.gtk.Actions','Activate',
    GLib.Variant('(sava{sv})',(action,args,{})),None,Gio.DBusCallFlags.NONE,2500,None)
  except GLib.Error:self.status.set_text('请在设置中管理此应用')
 def system_button73(self,key):
  b=btn('卸载' if self.version73 else '管理',lambda:self.desktop_task73(key),'pill','remove73')
  b.set_sensitive(not self.active and not self.busy)
  return b
 def store_button73(self,i):
  b=btn('卸载',lambda:self.remove(i),'pill','remove73')
  b.set_sensitive(not self.busy and not self.active and i not in self.book.jobs)
  return b
 def remove(self,i):
  if self.asking73 or self.closing:return
  if self.busy or self.active or i in self.book.jobs:
   self.status.set_text('请先完成下载或移除下载任务');return
  if i not in self.local:
   self.status.set_text('应用已卸载');return
  name=self.local[i]['name']
  key=app_data.ALIASES.get(i)
  def shared():
   return shared_profile97(key)
  can_clear=bool(key and not shared())
  self.asking73=True
  try:
   dlg=Gtk.MessageDialog(transient_for=self.win,modal=True,destroy_with_parent=True,
      message_type=Gtk.MessageType.QUESTION,buttons=Gtk.ButtonsType.NONE,text='卸载「'+name+'」？')
   dlg.set_title('卸载 '+name)
   keep=Gtk.CheckButton.new_with_label('保留应用数据')
   keep.set_active(True)
   if can_clear:
    dlg.get_message_area().pack_start(keep,False,False,4)
    keep.show()
   dlg.add_button('取消',Gtk.ResponseType.CANCEL)
   dlg.add_button('卸载',Gtk.ResponseType.OK)
   dlg.set_default_response(Gtk.ResponseType.CANCEL)
   yes=dlg.run()==Gtk.ResponseType.OK
   erase=can_clear and not keep.get_active()
   dlg.destroy()
   if yes and erase:
    dlg=Gtk.MessageDialog(transient_for=self.win,modal=True,destroy_with_parent=True,
       message_type=Gtk.MessageType.WARNING,buttons=Gtk.ButtonsType.NONE,text='同时删除「'+name+'」的应用数据？')
    dlg.format_secondary_text(app_data.warning(key))
    dlg.add_button('取消',Gtk.ResponseType.CANCEL)
    confirm=dlg.add_button('卸载并删除数据',Gtk.ResponseType.OK)
    confirm.get_style_context().add_class('destructive-action')
    dlg.set_default_response(Gtk.ResponseType.CANCEL)
    yes=dlg.run()==Gtk.ResponseType.OK
    dlg.destroy()
  finally:self.asking73=False
  if not yes:return
  def uninstall():
   if erase:
    if shared():raise ValueError('预装版本仍在使用应用数据')
    targets=app_data.plan(key)
   change(i,None)
   if not erase:return '已卸载 '+name
   try:
    if i in installed() or shared():raise ValueError('应用状态已改变')
    app_data.clear(key,targets)
   except (OSError,ValueError,RuntimeError):
    return '已卸载 '+name+'，应用数据未完全清理'
   return '已卸载 '+name+' 并清理应用数据'
  self.task('卸载 '+name,uninstall,lambda result:result)
 def settings_remove73(self,action,param):
  if self.asking73 or self.closing:return
  i=param.get_string()
  if not getattr(self,'win',None):self.activate()
  self.win.present()
  try:self.local=installed()
  except Exception:
   self.status.set_text('无法读取安装记录');return
  if i not in self.local:
   self.status.set_text('应用未安装');return
  self.go('我的应用')
  # Wait for the compositor to raise the store before mapping its modal.
  self.asking73=True
  def ask():
   self.asking73=False
   if not self.closing and self.win.get_visible():self.remove(i)
   return False
  GLib.timeout_add(380,ask)
 def mine73(self):
  rows=inventory73()
  def line(m,title,open_page,can_open,action):
   r=put(self.list,style(box(False,10),'rule'))
   body=box(False,15)
   try:im=icon(m,48)
   except Exception:im=Gtk.Image.new_from_icon_name('application-x-executable',Gtk.IconSize.DIALOG)
   put(body,im)
   put(body,text(title,'name',clip=True),True)
   if open_page:put(r,btn(pad(body,0,10),open_page),True)
   else:put(r,pad(body,0,10),True)
   local=self.local.get(m['id'])
   if adapted_core_version(local):put(r,text(installed_version(local),'dim'))
   if can_open:put(r,self.action(m))
   if action:put(r,action)
  listed={download_key(i):i for i in self.all if download_key(i) and i not in self.local}
  users=sorted(self.local.keys() & self.all.keys(),key=lambda i:self.local[i]['name'].casefold())
  if users:self.block('商店安装')
  for i in users:
   m=self.all[i]
   line(m,m['name'],lambda i=i:self.go(i),True,self.store_button73(i))
  installed_keys=[k for k in SYSTEM_META if k in listed and rows.get(k,{}).get('installed')]
  if installed_keys:self.block('预装应用')
  for k in installed_keys:
   i=listed[k];m=self.all[i]
   line(m,m['name'],lambda i=i:self.go(i),'app' in m,self.system_button73(k))
  available=[listed[k] for k in SYSTEM_META if k in listed and rows.get(k,{}).get('installed') is False]
  if available:self.block('可下载')
  for i in available:
   m=self.all[i]
   line(m,m['name'],lambda i=i:self.go(i),False,self.action(m))

for k in ('drawing','gcolor3','gnome-font-viewer','gnome-calculator'):
 first,title,cat=SYSTEM_META[k]
 native.append((first,title,'摄影与设计' if cat=='创作' else '实用工具',title,k,'grid'))
def detected():
 result={}
 rows=inventory73()
 for key,name,cat,about,kw,ic in native:
  k=SYSTEM_IDS.get(key)
  if k in rows and not rows[k]['installed']:continue
  try:a=GioUnix.DesktopAppInfo.new(key+'.desktop')
  except (TypeError,GLib.Error):continue
  if not a or a.get_is_hidden():continue
  if key in ('qq','wechat'):
   exe='/opt/s800-office/runtime/opt/'+('QQ/qq' if key=='qq' else 'wechat/wechat')
   if not os.access(exe,os.X_OK) or a.get_commandline()!='/opt/s800-office/office '+key:continue
  result['ext:'+key]=dict(name=name,id='ext:'+key,category=cat,about=about,keywords=kw,icon=ic,app=a)
 return result
class Panel(Gtk.Overlay):
 cache={}
 def __init__(self,index,h,content):
  super().__init__()
  if index not in self.cache:self.cache[index]=GdkPixbuf.Pixbuf.new_from_file(str(ART/f'panel{index}.png'))
  pix=self.cache[index]
  base=Gtk.DrawingArea();base.set_size_request(-1,h);self.add(base)
  def draw(w,c):
   width,height=w.get_allocated_width(),w.get_allocated_height()
   r=17 if index<2 else 14
   for x,y,a in [(width-r,r,-1),(width-r,height-r,0),(r,height-r,1),(r,r,2)]:c.arc(x,y,r,a*math.pi/2,(a+1)*math.pi/2)
   c.close_path();c.clip()
   if index==0:
    import cairo
    grad=cairo.LinearGradient(0,0,width,height)
    grad.add_color_stop_rgb(0,.88,.93,1);grad.add_color_stop_rgb(.62,.89,.86,1);grad.add_color_stop_rgb(1,.63,.53,.99)
    c.set_source(grad);c.paint()
    c.translate(width*.83,height*.42);c.rotate(-.56);c.scale(1,.55)
    for radius in (95,148,200):
     c.arc(0,0,radius,0,math.tau);c.set_source_rgba(1,1,1,.16);c.fill_preserve();c.set_source_rgba(1,1,1,.7);c.set_line_width(2);c.stroke()
    return
   c.scale(width/pix.get_width(),height/pix.get_height());Gdk.cairo_set_source_pixbuf(c,pix,0,0);c.paint()
  base.connect('draw',draw);self.add_overlay(content)


class Store(Gtk.Application,ApplicationManagement):
 def __init__(self):
  super().__init__(application_id='cn.tsingwin.Store'+('.Check' if QA else ''))
  rm=Gio.SimpleAction.new('remove-installed',GLib.VariantType.new('s'))
  rm.connect('activate',self.settings_remove73)
  self.add_action(rm)
  self.checking=False;self.checked_at='';self.check_error='';self.check_due=0;self.update_badge=None
  self.page='探索';self.history=[];self.forward=[];self.busy=False;self.rows={};self.local={};self.book=tr.Book();self.active=None;self.closing=False;self.meters={};self.nav={};self.filtering=False;self.small=False
 def do_activate(self):
  if getattr(self,'win',None) is not None:
   if not self.closing:
    if not QA:self.win.present()
    self.refresh_reopened()
   return
  css=Gtk.CssProvider();css.load_from_data(CSS.encode())
  Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,800)
  self.start73()
  self.ext=detected()
  self.win=w=Gtk.OffscreenWindow() if QA else Gtk.ApplicationWindow(application=self,title='应用商店')
  w.set_icon_from_file(str(BASE/'store-v2-256.png'))
  screen=Gdk.Display.get_default().get_monitor(0).get_workarea()
  w.set_default_size(min(1344,screen.width-50),min(894,screen.height-65))
  if QA:w.set_size_request(min(1344,screen.width-50),min(894,screen.height-65))
  w.connect('delete-event',self.close_request)
  w.connect('window-state-event',self.restored)
  if not QA:self.watch_restore()
  root=box(True);w.add(root)
  head=box();head.set_size_request(-1,60)
  if QA:put(root,head)
  else:
   bar=style(Gtk.EventBox(),'titlebar');bar.add(head);w.set_titlebar(bar)
  brand=put(head,style(box(),'side'));brand.set_size_request(233,-1)
  put(brand,pad(text('应用商店','name'),23))
  tools=put(head,pad(box(False,6),26),True)
  self.prev=put(tools,tip(btn(pad(Gtk.Image.new_from_icon_name('go-previous-symbolic',1),5,5),lambda:self.step(False)),'后退'))
  self.next=put(tools,tip(btn(pad(Gtk.Image.new_from_icon_name('go-next-symbolic',1),5,5),lambda:self.step(True)),'前进'))
  self.status=put(tools,text('','dim',clip=True),True);self.status.set_xalign(1)
  self.pausebtn=put(tools,btn('查看下载',lambda:self.go('下载管理'),'link'))
  self.pausebtn.set_no_show_all(True)
  self.spinner=put(tools,Gtk.Spinner())
  self.refreshbtn=put(tools,tip(btn(pad(Gtk.Image.new_from_icon_name('view-refresh-symbolic',1),6,6),self.refresh,'muted'),'刷新应用'))
  controls=put(head,box());controls.set_valign(Gtk.Align.START)
  def paint(area,c,k,b):
   rgba=b.get_style_context().get_color(b.get_state_flags())
   c.set_source_rgba(rgba.red,rgba.green,rgba.blue,rgba.alpha)
   c.translate(area.get_allocated_width()//2+.5,area.get_allocated_height()//2+.5)
   c.set_line_width(1)
   if k==0:c.move_to(-5,0);c.line_to(5,0)
   elif k==1:
    if w.is_maximized():
     c.rectangle(-5,-3,8,8);c.move_to(-3,-3);c.line_to(-3,-5);c.line_to(5,-5);c.line_to(5,3);c.line_to(3,3)
    else:c.rectangle(-5,-5,10,10)
   else:
    c.move_to(-5,-5);c.line_to(5,5);c.move_to(5,-5);c.line_to(-5,5)
   c.stroke()
  for k,(name,fn) in enumerate([('最小化',w.iconify),('最大化',lambda:w.unmaximize() if w.is_maximized() else w.maximize()),('关闭',w.close)]):
   area=Gtk.DrawingArea();area.set_size_request(46,34)
   b=btn(area,fn,'caption');area.connect('draw',paint,k,b)
   if k==2:style(b,'exit')
   b.get_accessible().set_name(name);put(controls,tip(b,name))
   if k==1:
    def state(win,pspec,b=b):
     t='还原' if win.is_maximized() else '最大化'
     tip(b,t);b.get_accessible().set_name(t);b.queue_draw()
    w.connect('notify::is-maximized',state)
  body=put(root,box(),True)
  rail=put(body,style(box(True),'side'));rail.set_size_request(233,-1)
  self.search=put(rail,pad(Gtk.SearchEntry(placeholder_text='搜索应用'),16,4));self.search.set_width_chars(12)
  self.search.connect('search-changed',lambda *_:self.render())
  self.search.connect('stop-search',lambda *_:self.search.set_text(''))
  sw=put(rail,Gtk.ScrolledWindow(),True);sw.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
  menu=pad(box(True,3),15,12);sw.add(menu)
  self.sections=put(menu,box(True,3))
  self.rebuild_nav()
  offline_row=box(False,11);put(offline_row,glyph(10));put(offline_row,text('离线安装'))
  self.offbtn=put(menu,btn(offline_row,self.offline,'nav'));self.offbtn.set_size_request(-1,40)
  self.scroll=put(body,style(Gtk.ScrolledWindow(),'main'),True);self.scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
  self.list=pad(box(True),34);self.list.set_margin_bottom(28);self.scroll.add(self.list)
  def size(_,a):
   if (a.width<966)!=self.small:
    self.small=a.width<966;GLib.idle_add(self.render)
  self.scroll.connect('size-allocate',size)
  w.connect('key-press-event',self.key)
  if QA:self.local=installed();self.load_rows(catalog())
  self.render();w.show_all()
  if QA:
   self.hold();GLib.timeout_add(500,self.check);return
  self.refresh(True);GLib.timeout_add_seconds(15,self.periodic_check)
  if "--verify-ui" in sys.argv:GLib.timeout_add(2300,self.capture)
 def capture(self):
  import cairo
  if self.busy or self.checking:return True
  surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,self.win.get_allocated_width(),self.win.get_allocated_height())
  self.win.draw(cairo.Context(surf))
  surf.write_to_png("/run/user/1000/store-v2-real.png")
  return False
 def key(self,w,e):
  if e.state & Gdk.ModifierType.CONTROL_MASK and e.keyval==Gdk.KEY_f:self.search.grab_focus();return True
  if e.keyval==Gdk.KEY_Escape:
   if self.search.get_text():self.search.set_text('')
   else:self.step(False)
   return True
  return False
 def go(self,page):
  if page!=self.page:self.history.append(self.page);self.forward=[]
  self.page=page;self.search.set_text('');self.render()
 def step(self,fwd):
  a,b=(self.forward,self.history) if fwd else (self.history,self.forward)
  if self.search.get_text():self.search.set_text('');return
  if a:b.append(self.page);self.page=a.pop();self.render()
 def task(self,title,fn,done):
  if self.busy or self.active:return
  self.busy=True;self.offbtn.set_sensitive(False);self.refreshbtn.set_sensitive(False);self.list.set_sensitive(False)
  self.spinner.start();self.status.set_text(title+'…')
  def finish(result,error):
   self.pausebtn.hide();self.busy=False;self.spinner.stop();self.list.set_sensitive(True);self.refreshbtn.set_sensitive(True);self.offbtn.set_sensitive(True)
   try:
    self.ext=detected();self.local=installed()
    if error:raise error
    msg=done(result)
   except InterruptedError:msg='下载已暂停，可点击继续或在下载管理中恢复'
   except Exception as ex:msg=title+('失败，已回退 · ' if getattr(ex,'store_restored',False) else '失败 · ')+str(ex)
   self.status.set_text(msg);self.status.set_tooltip_text(msg)
   if title!='刷新' and not error:
    try:self.book.record(msg)
    except OSError:pass
   self.render()
  def worker():
   try:GLib.idle_add(finish,fn(),None)
   except Exception as ex:GLib.idle_add(finish,None,ex)
  threading.Thread(target=worker,daemon=True).start()
 def rebuild_nav(self):
  self.nav.clear()
  for w in self.sections.get_children():w.destroy()
  symbols={'AI 工具':2,'效率办公':3,'社交通讯':'chat','摄影与设计':4,'影音娱乐':1,'文件共享':5,'实用工具':6}
  self.names={c['id']:c['name'] for c in self.rows.categories} if hasattr(self.rows,'categories') else dict(enumerate(symbols,1))
  self.aliases=self.rows.defaults if hasattr(self.rows,'defaults') else {n:k for k,n in self.names.items()}
  self.byname={n:'category/'+str(k) for k,n in self.names.items()}
  self.sectionTitles={v:k for k,v in self.byname.items()}
  entries=[('探索',0,'探索'),('分类',1,'分类'),('应用分类',None,'')]
  for k,n in self.names.items():
   symbol=next((v for label,v in symbols.items() if self.aliases.get(label)==k),1)
   entries.append((n,symbol,self.byname[n]))
  entries.extend([('管理',None,''),('我的应用',7,'我的应用'),('下载管理',8,'下载管理'),('更新中心',9,'更新')])
  for n,num,key in entries:
   if num is None:
    t=put(self.sections,pad(text(n,'group'),12,5));t.set_margin_top(15);continue
   row=box(False,11);put(row,glyph(num));put(row,text(n,clip=True),True)
   if key=='更新':
    self.update_badge=put(row,text('','counter'));self.update_badge.set_no_show_all(True)
   b=tip(btn(row,lambda key=key:self.go(key),'nav'),n);b.set_size_request(-1,40)
   put(self.sections,b);self.nav[key]=b
  self.sections.show_all()
 def section(self,name):
  return self.names.get(self.aliases.get(name),name)
 def pending(self):
  return [i for i in self.local if self.newer(i) and not self.update_block(i)]
 def update_block(self,i):
  try:compatible(self.rows[i][0])
  except (ValueError,OSError,TypeError) as ex:return str(ex)
  return ''
 def ready_updates(self):
  ready=[]
  for i in self.pending():
   j=self.book.jobs.get(i)
   if self.update_block(i):continue
   if j and (j['state'] in ('等待中','下载中') or j['digest']!=self.rows[i][1]):continue
   ready.append(i)
  return ready
 def load_rows(self,rows):
  load_versions(rows)
  self.rows=rows;self.book.restore(rows);self.rebuild_nav()
  self.checked_at=tr.time.strftime('%m月%d日 %H:%M')
  self.check_error='';self.check_due=tr.time.monotonic()+1800
  return ''
 def watch_restore(self):
  # GTK on this Wayland compositor only reports focus changes. The desktop's
  # windowing API can tell a real restore from an ordinary focus change.
  try:
   gi.require_version('Libxfce4windowing','0.0')
   from gi.repository import Libxfce4windowing as X
   self.screen=X.Screen.get_default()
   def changed(window,mask,state):
    if mask & X.WindowState.MINIMIZED and not window.is_minimized() and window.get_name()==self.win.get_title():
     self.refresh_reopened()
   def opened(screen,window):
    if window.get_name()==self.win.get_title():
     window.connect('state-changed',changed)
   self.screen.connect('window-opened',opened)
   for window in self.screen.get_windows():opened(self.screen,window)
  except (ImportError,ValueError,TypeError,AttributeError):pass
 def restored(self,win,event):
  flag=Gdk.WindowState.ICONIFIED
  if event.changed_mask & flag and not (event.new_window_state & flag):
   self.refresh_reopened()
  return False
 def refresh_reopened(self):
  if self.closing or self.checking:return
  if self.busy or self.active or self.asking73:
   self.check_due=0
   return
  self.refresh(True)
 def periodic_check(self):
  if self.closing:return False
  if not (self.checking or self.active or self.busy or self.asking73) and tr.time.monotonic()>=self.check_due:
   self.refresh(True)
  return True
 def refresh(self,automatic=False):
  if self.checking or self.closing or self.busy or self.active:return
  self.checking=True;self.check_error=''
  self.refreshbtn.set_sensitive(False);self.spinner.start()
  self.status.set_text('正在检查应用更新…')
  if self.page=='更新':self.render()
  def complete(rows,err):
   self.checking=False
   if self.closing:return False
   if self.busy or self.active:
    self.check_due=tr.time.monotonic()+15
    return False
   self.refreshbtn.set_sensitive(True);self.spinner.stop()
   try:
    self.local=installed();self.ext=detected()
    if err:raise err
    self.load_rows(rows)
    n=len(self.pending())
    message=('%d 款应用可更新'%n) if n else ('' if automatic else '已检查应用更新')
   except Exception as ex:
    self.check_due=tr.time.monotonic()+300
    self.check_error='无法完成检查，请确认商店连接后重试' if isinstance(ex,(OSError,http.client.HTTPException)) else '检查失败 · '+str(ex)[:80]
    message=self.check_error
   self.status.set_text(message);self.status.set_tooltip_text(message)
   before=self.scroll.get_vadjustment().get_value()
   self.render()
   if before and automatic:
    page=self.page
    def restore_scroll():
     if not self.closing and self.page==page:self.scroll.get_vadjustment().set_value(before)
     return False
    GLib.idle_add(restore_scroll)
   return False
  def fetch_updates():
   try:rows=catalog()
   except Exception as ex:GLib.idle_add(complete,None,ex)
   else:GLib.idle_add(complete,rows,None)
  threading.Thread(target=fetch_updates,daemon=True).start()
 def update_all(self):
  if self.busy or self.closing or self.checking or self.check_error:return
  ready=self.ready_updates()
  if not ready:return
  for i in ready:
   if i in self.book.jobs:
    self.book.jobs[i].update(state='等待中',error='')
   else:self.book.add(self.rows[i])
  self.persist();self.go('下载管理');self.advance()
 def update_page(self):
  pending=self.pending();ready=self.ready_updates()
  accessible=sum(i in self.rows for i in self.local)
  absent=len(self.local)-accessible
  if self.checking:headline='正在检查应用更新…'
  elif self.check_error:headline='暂时无法检查更新'
  elif not self.checked_at:headline='尚未检查更新'
  elif pending:headline='%d 款应用可更新'%len(pending)
  elif not self.local:headline='还没有安装商店应用'
  elif absent:headline='其余应用暂无可用更新' if accessible else '暂时没有可比对的应用'
  else:headline='商店应用均为最新版本'
  r=put(self.list,style(box(False,14),'updatebox'))
  put(r,ico('updates',54))
  v=put(r,box(True,5),True);v.set_valign(Gtk.Align.CENTER)
  put(v,text(headline,'h2',clip=True))
  if self.checked_at:put(v,text('上次检查  '+self.checked_at,'dim',clip=True))
  check=put(r,btn('检查中…' if self.checking else '重新检查' if self.check_error else '检查更新',self.refresh,'pill','white'))
  check.set_sensitive(not (self.checking or self.active or self.busy))
  if ready:
   allbtn=put(r,btn('全部更新 ('+str(len(ready))+')',self.update_all,'pill','primary'))
   allbtn.set_sensitive(not (self.checking or self.busy or self.check_error))
  if self.check_error:put(self.list,pad(text(self.check_error+'。5 分钟后自动重试。','bad','dim'),0,9))
  if self.active:put(self.list,text('当前正在下载安装，完成后可重新检查。','dim'))
  if pending:
   heading='上次检查结果' if self.check_error else '可用更新'
   if ready:heading+='  ·  约 '+tr.amount(sum(self.rows[i][0]['size'] for i in ready))
   self.block(heading)
   for i in pending:
    m=self.all[i];new,d=self.rows[i];j=self.book.jobs.get(i)
    row=put(self.list,style(box(False,16),'rule'))
    row.set_margin_top(7);row.set_margin_bottom(5)
    put(row,btn(icon(m,60),lambda i=i:self.go(i)))
    col=put(row,pad(box(True,5),0,12),True)
    put(col,text(m['name'],'name',clip=True))
    delta=version_change(self.local[i],new)
    put(col,text((delta+'     ·     ' if delta else '')+tr.amount(new['size']),'accent','tag',clip=True))
    notes=put(col,text(new['changes'],'dim'));notes.set_line_wrap(True);notes.set_max_width_chars(36);notes.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    reason=self.update_block(i)
    if reason:put(col,text(reason,'dim','bad',clip=True))
    elif j:
     if j['digest']!=d:put(col,text('旧版断点已失效，请单独选择新版。','bad','dim'))
     elif j['state']=='失败':put(col,text('上次更新失败，可重试。','bad','dim'))
     else:put(col,text(j['state'],'dim'))
    if reason:b=put(row,btn('桌面设置',self.update,'pill'))
    elif j and j['digest']!=d:b=put(row,btn('获取新版',lambda i=i:self.apply(i),'pill'))
    else:b=put(row,self.action(m))
    b.set_sensitive(not self.checking and not self.check_error)
   if any(i in self.book.jobs for i in ready):put(self.list,pad(text('全部更新会继续已暂停的更新并重试失败项。','dim'),0,8))
   if any(i in ni.services for i in pending):put(self.list,pad(text('更新本机服务前请保存工作，安装期间服务会短暂中断。','dim'),0,8))
  current=[i for i in self.local if i in self.all and i not in pending]
  if current:
   self.block('已安装的商店应用  ·  '+str(len(current)))
   for i in current:
    m=self.all[i];row=put(self.list,style(box(False,13),'rule'))
    put(row,btn(pad(icon(m,40),0,10),lambda i=i:self.go(i)))
    put(row,text(m['name'],'name',clip=True),True)
    put(row,text(installed_version(self.local[i]),'dim'))
    state='未检查' if not self.checked_at else '待确认' if self.check_error else '未上架' if i not in self.rows else '已是最新' if self.local[i]['version']==self.rows[i][0]['version'] else '新版本待验证' if self.newer(i) else '本地版本较新'
    put(row,text(state,'dim'));put(row,btn('打开',lambda m=m:self.open_app(m),'pill'));put(row,self.store_button73(i))
  self.block('版本信息')
  versions_now=versions()
  problem=getattr(self.rows,'feed_error','')
  r=put(self.list,style(box(False,14),'detail'));v=put(r,box(True,5),True)
  put(v,text('TsingWin·MINIAI-S900','name'))
  put(v,text('桌面  '+versions_now['desktop']+'     ·     应用商店  '+versions_now['store'],'dim',clip=True))
  if problem:put(v,text(problem,'bad','dim',clip=True))
  put(r,btn('打开设置',self.update,'pill'))

 def open_app(self,m):
  try:
   if 'app' in m and m['id'] not in self.local:
    if not m['app'].launch([],Gdk.Display.get_default().get_app_launch_context()):raise RuntimeError('无法启动')
   else:
    child=launch(m['id'])
    message='正在打开 '+m['name']+'…'
    self.status.set_text(message)
    elapsed=[0]
    def check():
     code=child.poll();elapsed[0]+=1
     if code is None and elapsed[0]<180:
      if elapsed[0]==24 and self.status.get_text()==message:self.status.set_text('')
      return True
     if code and not self.closing:self.status.set_text(m['name']+' 启动失败，请检查应用或重新安装')
     elif self.status.get_text()==message:self.status.set_text('')
     return False
    GLib.timeout_add(500,check)
    return
   self.status.set_text('')
  except Exception as e:self.status.set_text(str(e))
 def confirm(self,t):
  d=Gtk.MessageDialog(transient_for=self.win,modal=True,message_type=Gtk.MessageType.QUESTION,buttons=Gtk.ButtonsType.OK_CANCEL,text=t)
  ok=d.run()==Gtk.ResponseType.OK;d.destroy();return ok
 def offline(self):
  d=Gtk.FileChooserDialog(title='选择已签名的应用包',transient_for=self.win,action=Gtk.FileChooserAction.OPEN)
  d.add_buttons('取消',Gtk.ResponseType.CANCEL,'选择',Gtk.ResponseType.OK)
  f=Gtk.FileFilter();f.set_name('应用安装包');f.add_pattern('*.miniapp');d.add_filter(f)
  p=d.get_filename() if d.run()==Gtk.ResponseType.OK else None;d.destroy()
  if not p:return
  try:
   with Path(p).open('rb') as source:
    if source.read(len(ni.NATIVE))==ni.NATIVE:
     source.seek(0);m=ni.header(source)[0];b=Path(p)
    else:b=read(Path(p));m=unpack(b)[0]
   compatible(m)
   if self.confirm('安装 '+(m['name']+' '+program_version(m)).strip()+'？'):self.task('安装 '+m['name'],lambda:change(m['id'],b),lambda _:'离线安装成功 · '+m['name'])
  except Exception as ex:self.status.set_text(str(ex))
 def close_request(self,*_):
  if self.busy:return True
  self.closing=True
  if not self.active:return False
  if self.active.pause():self.status.set_text('正在保存下载进度…')
  else:self.status.set_text('安装结束后将自动关闭')
  self.win.set_sensitive(False)
  return True
 def persist(self):
  try:self.book.save();return True
  except OSError as ex:
   self.status.set_text('无法保存下载记录 · '+tr.failure(ex));return False
 def apply(self,i):
  if self.busy or self.closing or i not in self.rows:return
  reason=self.update_block(i)
  if reason:self.status.set_text(reason);return
  j=self.book.jobs.get(i)
  if j and (j['state']=='等待中' or self.active and self.active.app==i):
   self.go('下载管理');return
  if j and j['digest']!=self.rows[i][1]:
   if not self.confirm('商店版本已变化，清除旧断点并下载当前版本？'):return
   self.book.drop(i);j=None
  if j:
   self.book.jobs[i]=self.book.jobs.pop(i)
   j.update(state='等待中',error='')
  else:self.book.add(self.rows[i])
  self.persist();self.go('下载管理');self.advance()
 def advance(self):
  if self.active or self.busy or self.closing:return
  for i,j in self.book.jobs.items():
   if j['state']!='等待中':continue
   if i not in self.rows or j['digest']!=self.rows[i][1]:
    j.update(state='失败',error='上架版本已变化，请刷新');self.persist();continue
   reason=self.update_block(i)
   if reason:
    j.update(state='失败',error=reason);self.persist();continue
   t=self.active=tr.Transfer(self.rows[i])
   j['state']='下载中'
   self.offbtn.set_sensitive(False);self.refreshbtn.set_sensitive(False)
   self.pausebtn.show();self.spinner.start();self.render()
   def work():
    try:t.run()
    except Exception as ex:GLib.idle_add(self.finished,t,ex)
    else:GLib.idle_add(self.finished,t,None)
   threading.Thread(target=work,daemon=True).start()
   self.tick();GLib.timeout_add(160,lambda:self.active is t and self.tick())
   return
  self.render()
 def finished(self,t,err):
  self.active=None;self.pausebtn.hide();self.spinner.stop()
  self.offbtn.set_sensitive(True);self.refreshbtn.set_sensitive(True)
  i=t.app;j=self.book.jobs[i];name=j['name']
  if not err:
   del self.book.jobs[i]
   v=version_change(self.local.get(i),t.m)
   msg=(('已更新 ' if self.newer(i) else '已安装 ')+name+'  '+v).strip()
   self.book.history.insert(0,tr.time.strftime('%m-%d  %H:%M   ')+msg)
   self.book.history=self.book.history[:40]
   try:self.local=installed();self.ext=detected()
   except Exception:msg+=' · 请刷新列表'
  else:
   paused=isinstance(err,tr.Paused) or t.stop.is_set()
   j.update(n=tr.progress_bytes(t.p),total=t.total or j['total'],state='已暂停' if paused else '失败',error='' if paused else tr.failure(err))
   if getattr(err,'store_restored',False):j['error']='已回退 · '+j['error']
   msg=name+' · '+('已保留断点' if paused else '已回退，可在下载管理中重试' if getattr(err,'store_restored',False) else '失败，可在下载管理中重试')
  self.status.set_text(msg);self.status.set_tooltip_text(msg);self.persist()
  if self.closing:self.win.close()
  else:self.advance()
  return False
 def hold_job(self,i):
  if self.active and self.active.app==i:
   self.active.pause();self.tick()
  else:
   self.book.jobs[i]['state']='已暂停';self.persist();self.render()
 def discard(self,i):
  j=self.book.jobs[i]
  if self.active and self.active.app==i:return
  if self.confirm('移除「'+j['name']+'」的下载任务和临时文件？已安装的应用会保留。'):
   try:self.book.drop(i)
   except OSError as err:self.status.set_text(tr.failure(err))
   self.render()
 def clear_history(self):
  self.book.history.clear();self.persist();self.render()
 def meter(self,i):
  j=self.book.jobs[i];t=self.active if self.active and self.active.app==i else None
  n=t.n if t else j['n'];total=(t.total if t else 0) or j['total']
  phase=('暂停中' if t.stop.is_set() else t.phase) if t else j['state']
  f=min(1,n/total) if total else 0
  value=('%d%%  ·  '%int(100*f) if total else '')+tr.amount(n)+(' / '+tr.amount(total) if total else '')
  if t and t.speed and phase=='下载中':
   seconds=max(1,math.ceil((total-n)/t.speed))
   value+='    '+tr.amount(t.speed)+'/s    约 '+(str(seconds)+' 秒' if seconds<60 else str(math.ceil(seconds/60))+' 分钟')
  if i in self.meters:
   bar,state,progress,b=self.meters[i]
   bar.set_fraction(f);state.set_text(phase);progress.set_text(value)
   if t:b.set_sensitive(phase in ('下载中','连接中') or phase.startswith('正在重连'))
  if t:
   msg=j['name']+'  ·  '+phase+('  '+str(int(100*f))+'%' if total else '')
   self.status.set_text(msg);self.status.set_tooltip_text(msg)
 def tick(self):
  if not self.active:return False
  self.meter(self.active.app);return True
 def downloads(self):
  jobs=self.book.jobs
  if not jobs:
   card=put(self.list,style(box(False,18),'detail'));put(card,glyph(8,40))
   v=put(card,box(True,6),True);put(v,text('暂无下载任务','name'))
   put(card,btn('浏览应用',lambda:self.go('全部应用'),'pill'))
  else:
   put(self.list,text('共 %d 个任务   ·   关闭商店会暂停下载'%len(jobs),'dim'))
   for i,j in sorted(jobs.items(),key=lambda pair:0 if self.active and self.active.app==pair[0] else 1 if pair[1]['state']=='等待中' else 2):
    running=self.active and self.active.app==i
    row=put(self.list,style(box(False,18),'transfer'));row.set_margin_top(14)
    if i in self.all:put(row,btn(icon(self.all[i],56),lambda i=i:self.go(i)))
    else:put(row,glyph(8,48))
    v=put(row,box(True,8),True)
    info=self.rows.get(i)
    version=program_version(info[0]) if info and info[1]==j['digest'] else ''
    head=put(v,box(False,12));put(head,text((j['name']+'   '+version).strip(),'name',clip=True),True)
    state=put(head,text('','tag','bad' if j['state']=='失败' else 'accent'))
    bar=put(v,Gtk.ProgressBar());progress=put(v,text('','dim',clip=True))
    label=j['error']
    if running or j['state']=='等待中':b=put(row,btn('暂停',lambda i=i:self.hold_job(i),'pill'))
    elif i not in self.rows:
     label='请刷新商店，确认此版本仍可下载';b=put(row,btn('刷新',self.refresh,'pill'))
    else:
     changed=j['digest']!=self.rows[i][1]
     if changed:label='原版本已变更，新版需要重新下载'
     b=put(row,btn('获取新版' if changed else '重试' if j['state']=='失败' else '继续',lambda i=i:self.apply(i),'pill'))
    if label:
     note=put(v,text(label,'bad','dim'));note.set_line_wrap(True);note.set_max_width_chars(34);note.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if not running:put(row,btn('移除',lambda i=i:self.discard(i),'muted'))
    self.meters[i]=(bar,state,progress,b);self.meter(i)
  h=put(self.list,box());h.set_margin_top(28);put(h,text('已完成','h2'),True)
  if self.book.history:put(h,btn('清空记录',self.clear_history,'link'))
  for line in self.book.history or ['还没有安装或卸载记录']:
   put(self.list,pad(text(line,'dim'),0,10))

 def update(self):
  subprocess.Popen(['gdbus','call','--session','--dest','local.m6.Desktop','--object-path','/local/m6/Desktop','--method','org.gtk.Actions.Activate','updates','[]','{}'])
 def newer(self,i):
  return i in self.rows and i in self.local and ver(self.rows[i][0]['version'])>ver(self.local[i]['version'])
 def version_hint(self,m):
  i=m['id']
  if i in self.rows and m['version']==self.rows[i][0]['version']:
   return self.update_block(i) or '已适配本机'
  return '本地安装'
 def action(self,m):
  i=m['id']
  if i in self.rows and 'app' not in m and i not in self.local:
   reason=self.update_block(i)
   if reason:
    b=btn('待验证' if '尚未通过' in reason else '缺少组件',lambda:None,'pill');b.set_sensitive(False);return tip(b,reason)
  if i in self.book.jobs:
   j=self.book.jobs[i];inflight=self.active and self.active.app==i or j['state']=='等待中'
   label='查看下载' if inflight or i not in self.rows else '重试' if j['state']=='失败' else '继续'
   return btn(label,(lambda:self.go('下载管理')) if inflight or i not in self.rows else (lambda:self.apply(i)),'pill')
  if self.newer(i) and not self.update_block(i):return btn('更新',lambda:self.apply(i),'pill')
  if 'app' in m or i in self.ext or i in self.local:return btn('打开',lambda:self.open_app(m),'pill')
  return btn('获取',lambda:self.apply(i),'pill')
 def block(self,t,more=None):
  row=put(self.list,box());row.set_margin_top(24);row.set_margin_bottom(9)
  put(row,text(t,'h2',clip=True),True)
  if more:put(row,btn('查看全部  ›',lambda:self.go(more),'link'))
 def grid(self,items):
  if not items:put(self.list,pad(text('暂无符合条件的应用','dim'),0,15));return
  grid=put(self.list,Gtk.Grid(column_spacing=23,column_homogeneous=True))
  cols=2 if self.small else 3
  for j,m in enumerate(items):
   i=m['id'];row=style(box(False,6),'rule');row.set_margin_top(3)
   left=box(False,10);put(left,icon(m,60));info=put(left,box(True,3),True);info.set_valign(Gtk.Align.CENTER)
   put(info,text(m['name'],'name',clip=True))
   put(row,btn(pad(left,0,12),lambda i=i:self.go(i)),True);put(row,self.action(m))
   grid.attach(row,j%cols,j//cols,1,1)
  if len(items)<cols:grid.attach(box(),cols-1,0,1,1)
 def explore(self):
  featured=sorted((m for m in self.all.values() if m.get('_display',{}).get('slot')),key=lambda x:x['_display']['slot'])
  if featured:
   holder=put(self.list,box(self.small,18));holder.set_homogeneous(True)
   for m in featured:
    d=m['_display'];j=d['slot']-1
    v=pad(box(True,4),25,23);color='light' if j else 'purple'
    headline=put(v,box(False,8));copy=put(headline,box(True,4),True)
    if not j:put(headline,icon(m,104))
    put(copy,text('编辑精选' if j else '今日推荐','tag',color))
    for value,kind in [(d.get('title') or m['name'],'hero'),(d.get('subtitle') or m['about'].partition(chr(10))[0],'intro')]:
     label=put(copy,tip(text(value,kind,color,clip=True),value));label.set_hexpand(True)
    put(v,box(),True);r=put(v,box(False,10));put(r,icon(m,48))
    z=put(r,box(True),True);put(z,text(m['name'],'name',color,clip=True));put(z,text(m['category'],'tag',color,clip=True))
    put(r,btn('查看详情',lambda i=m['id']:self.go(i),'pill','white'))
    put(holder,Panel(j,255 if self.small else 274,v),True)
  self.block('常用应用','全部应用')
  self.grid([m for i,m in self.all.items() if i in self.rows][:6] or list(self.all.values())[:6])
  self.block('精选专题','分类')
  row=put(self.list,box(False,16));row.set_homogeneous(True);row.set_margin_top(8)
  for j,(title,sub,cat,color) in enumerate([('家庭云盘','备份与共享文件','文件共享','blue'),('专注工作','记录与办公','效率办公','brown'),('AI 工作台','编程与协作','AI 工具','purple')]):
   v=pad(box(True,6),16);v.set_valign(Gtk.Align.CENTER);put(v,text(title,'story',color));put(v,text(sub,color,'tag'))
   put(row,btn(Panel(j+2,120,v),lambda cat=cat:self.go(self.byname.get(self.section(cat),'分类'))),True)



 def previews(self,keys):
  self.block('应用截图')
  pane=put(self.list,Gtk.ScrolledWindow());pane.set_policy(Gtk.PolicyType.AUTOMATIC,Gtk.PolicyType.NEVER)
  pane.set_min_content_height(204);row=box(False,12);pane.add(row)
  def zoom(path):
   dlg=Gtk.Dialog(title='应用截图',transient_for=self.win,modal=True)
   dlg.add_button('关闭',Gtk.ResponseType.CLOSE)
   pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path),max(500,self.win.get_allocated_width()-80),max(330,self.win.get_allocated_height()-130),True)
   dlg.get_content_area().add(Gtk.Image.new_from_pixbuf(pix));dlg.show_all();dlg.run();dlg.destroy()
  def show(b,path):
   if b.get_parent() is None:return False
   try:
    pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path),310,172,True)
    b.get_child().destroy();b.add(Gtk.Image.new_from_pixbuf(pix));b.connect('clicked',lambda *_:zoom(path));b.show_all()
   except Exception:b.set_label('图片加载失败，请刷新')
   return False
  def load(jobs):
   for b,k in jobs:
    if cancelled.is_set():return
    try:path=visual(k)
    except Exception:path=None
    GLib.idle_add(show,b,path)
  cancelled=threading.Event();pane.connect('destroy',lambda *_:cancelled.set())
  jobs=[]
  for k in keys:
   b=put(row,Gtk.Button(label='加载中…'));b.set_size_request(180,180);jobs.append((b,k))
  threading.Thread(target=load,args=(jobs,),daemon=True).start()
 def detail(self,m):
  i=m['id'];r=put(self.list,style(box(False,18),'detail'));put(r,icon(m,96))
  v=put(r,box(True,6),True);v.set_valign(Gtk.Align.CENTER);put(v,text(m['category'],'dim',clip=True))
  l=put(v,text(m['about'],'name'));l.set_line_wrap(True);l.set_max_width_chars(30);l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
  version=installed_version(self.local[i]) if i in self.local else program_version(m)
  if 'app' in m or i in self.local:
   kind='已安装' if i in self.local else '预装应用' if system_key73(m) else '系统组件'
   put(v,text(kind+(' · '+version if version else ''),'dim'))
  elif version:put(v,text(version if version in ('网页版','随系统更新') or version.startswith('核心 ') else '版本 '+version,'dim'))
  if i in self.rows:
   offered=program_version(self.rows[i][0])
   if i in self.local and self.newer(i):put(v,text(version_change(self.local[i],self.rows[i][0]),'accent'))
   elif offered and offered!=version:put(v,text('商店版本 '+offered,'dim'))
  put(r,self.action(m))
  if i in self.local:
   if self.newer(i) and not self.update_block(i):put(r,btn('打开',lambda:self.open_app(m),'pill'))
   put(r,self.store_button73(i))
  elif 'app' in m:
   key=system_key73(m)
   if key and inventory73().get(key,{}).get('installed'):put(r,self.system_button73(key))
  shots=m.get('_display',{}).get('shots')
  if shots:self.previews(shots)
  if 'app' not in m and not m.get('changes','').startswith(('原生应用 · ','系统组件 · ')):
   self.block('版本说明')
   notes=m['changes']
   if adapted_core_version(self.local.get(i)) and version_id(m)==version_id(self.local[i]):
    notes='本机'+version+' · 签名入口包 '+self.local[i]['version']+'。关闭窗口后应用会留在托盘，再次点击图标可回到原页面。'
   l=put(self.list,text(notes));l.set_line_wrap(True);l.set_max_width_chars(50)
   put(self.list,pad(text(self.version_hint(m)+('    ·    安装器' if i=='google-chrome' else '')+('    ·    %.1f MiB'%(m['size']/1048576) if m['size']>=1048576 else '    ·    %.1f KiB'%(m['size']/1024)),'dim'),0,16))
  self.block('同类应用')
  self.grid([a for a in self.all.values() if a['category']==m['category'] and a['id']!=i][:6])
 def render(self):
  self.meters.clear()
  if self.update_badge is not None:
   count=len(self.pending());self.update_badge.set_text(str(count));self.update_badge.set_visible(count>0)
  for w in self.list.get_children():w.destroy()
  self.all=dict(self.local)
  inventory=inventory73()
  for i,(m,d) in self.rows.items():
   if i in self.local:
    self.all[i]=m if self.newer(i) and not self.update_block(i) else self.local[i]
    continue
   if self.update_block(i):continue
   key=download_key(i)
   removed=inventory.get(key,{}).get('installed') is False
   # Distro overlays contain deltas only and require the OS package.
   if removed and i in ni.mapping and i[5:] in ni.apk and i not in ('s800-chromium','s800-firefox'):continue
   old='ext:localsend_app' if i==LS else 'ext:'+ni.mapping[i][0] if i in ni.mapping else None
   if not removed and old in self.ext:m=dict(m,app=self.ext[old]['app'])
   self.all[i]=m
  if hasattr(self.rows,'assignments'):
   for i,m in self.all.items():
    cat=self.names.get(self.rows.assignments.get(i),self.section(m['category']))
    self.all[i]=dict(m,category=cat)
  if hasattr(self.rows,'display'):
   for i,d in self.rows.display.items():
    if i in self.all:
     m=self.all[i];self.all[i]=dict(m,_display=d,_picture=self.rows.icons.get(i),about=d.get('intro') or m['about'])
   order={i:j for j,i in enumerate(self.rows)}
   self.all=dict(sorted(self.all.items(),key=lambda x:(x[1].get('_display',{}).get('rank') or 100000,order.get(x[0],1000000))))
  q=''.join(self.search.get_text().casefold().split())
  p='搜索结果' if q else self.page
  if p.startswith('category/') and p not in self.sectionTitles:self.page=p='分类'
  self.prev.set_sensitive(bool(q or self.history));self.next.set_sensitive(bool(self.forward))
  for n,b in self.nav.items():
   c=b.get_style_context();(c.add_class if n==p else c.remove_class)('selected')
  title=self.all[p]['name'] if p in self.all else self.sectionTitles.get(p,p)
  if p=='更新':title='更新中心'
  t=put(self.list,text(title,'heading'));t.set_margin_bottom(14)
  builtin=Path('/opt/sogou/daemon.py').is_file() and ((q and q in '搜狗拼音输入法sogoupinyinshurufa') or (not q and p in ('我的应用','全部应用')))
  if builtin:
   row=put(self.list,style(box(False,14),'detail'))
   put(row,image('/opt/sogou/runtime/usr/share/icons/hicolor/48x48/apps/fcitx-sogoupinyin.png',44))
   put(row,text('搜狗拼音输入法  ·  系统内置','name'),True)
   put(row,btn('设置',lambda:subprocess.Popen(['/opt/sogou/chooser.py']),'pill'))
  if q and builtin and not any(q in ''.join((m['name']+m['keywords']+m['category']+m['about']+m['id']).casefold().split()) for m in self.all.values()):pass
  elif q:self.grid([m for m in self.all.values() if q in ''.join((m['name']+m['keywords']+m['category']+m['about']+m['id']).casefold().split())])
  elif p in self.sectionTitles:self.grid([m for m in self.all.values() if m['category']==self.sectionTitles[p]])
  elif p=='探索':self.explore()
  elif p in self.all:self.detail(self.all[p])
  elif p in ('AI 相册','TsingPaws'):
   a=p=='AI 相册';r=put(self.list,style(box(False,22),'detail'));put(r,image(BASE/'native-icons'/('s800-ai-album.png' if a else 's800-tsingpaws.png'),104))
   v=put(r,box(True,8),True);put(v,text('应用预告 · 尚未上架','name'))
   l=put(v,text('集中管理照片和视频，按人物归类，回看旅行中的合影。' if a else '连接 AI 模型和消息渠道，提取会议要点，按负责人整理待办事项和截止日期。'));l.set_line_wrap(True);l.set_max_width_chars(34)
   self.block('更多应用');self.grid([m for m in self.all.values() if m['category']==self.section('摄影与设计' if a else 'AI 工具')])
  elif p=='下载管理':self.downloads()
  elif p=='更新':self.update_page()
  elif p=='分类':
   for n in dict.fromkeys(m['category'] for m in self.all.values()):
    self.block(n,self.byname.get(n,'全部应用'));self.grid([m for m in self.all.values() if m['category']==n][:3])
  elif p=='我的应用':self.mine73()
  elif p=='全部应用':self.grid(list(self.all.values()))
  elif p.startswith('ext:') or '-' in p or p=='capacity':self.go('我的应用');return
  else:self.grid([m for m in self.all.values() if m['category']==p])
  self.list.show_all();self.scroll.get_vadjustment().set_value(0)
 def check(self):
  try:
   pix=self.win.get_pixbuf();pix.savev(sys.argv[-1],'png',[],[])
   print('size',pix.get_width(),pix.get_height(),'apps',list(self.ext),'store',list(self.rows))
   for i in ('s800-qq','s800-wechat'):
    if i in self.rows:assert i in self.all
   for p in [*self.nav,'全部应用',*self.all,'TsingPaws','AI 相册']:self.go(p)
   self.search.set_text('weixin');self.render()
   print('pages checked')
  finally:self.win.destroy();self.release();self.quit()
if __name__=='__main__':
 store=Store()
 if len(sys.argv)==3 and sys.argv[1]=='--uninstall':
  param=GLib.Variant('s',validid(sys.argv[2]))
  store.register(None)
  if store.get_is_remote():
   store.activate_action('remove-installed',param)
   store.get_dbus_connection().flush_sync(None)
   sys.exit(0)
  def request():
   store.activate_action('remove-installed',param)
   return False
  GLib.idle_add(request)
 sys.exit(store.run(sys.argv[:1]))


