from pathlib import Path
import json
# archive roots restricted to S800 programs and APK file lists
vendor={
'rustdesk':('s800-workstation/runtime/usr/share/rustdesk','1.5.5'),
'wechat':('s800-office/runtime/opt/wechat','4.1.13.29'),
'qq':('s800-office/runtime/opt/QQ','3.2.36-55723'),
'wps':('s800-office/runtime/opt/kingsoft/wps-office','12.1.2.30327'),
'wemeet':('s800-workstation/runtime/opt/wemeet','3.26.10.401'),
'ding':('s800-workstation/runtime/opt/apps/com.alibabainc.dingtalk','9.0.0.261201001'),
'feishu':('s800-workstation/runtime/opt/bytedance/feishu','8.4.23-0'),
'netdisk':('s800-workstation/runtime/opt/baidunetdisk','4.17.7'),
'codex':('s800-chatgpt/runtime/usr/lib/chatgpt','26.1212.42035'),
'workbuddy':('workbuddy/runtime/opt/WorkBuddy','适配版')}
apk={'mousepad':'mousepad','keepassxc':'keepassxc','remmina':'remmina','pinta':'pinta','gimp':'gimp','chromium':'chromium chromium-angle chromium-swiftshader chromium-common','thunderbird':'thunderbird','firefox':'firefox','libreoffice':'libreoffice-common libreoffice-calc libreoffice-gtk libreoffice-impress libreoffice-writer libreoffice-lang-zh_cn libreoffice-lang-en_us','pdfarranger':'pdfarranger','papers':'papers papers-libs','scan':'simple-scan','archive':'file-roller','printer':'system-config-printer system-config-printer-common','ristretto':'ristretto','calc':'galculator','tasks':'xfce4-taskmanager','thunar':'thunar','terminal':'foot'}
helpers={'share':'share.py','snip':'snip.py','office365':'365.html'}
def roots(k):
 if k in vendor:return ['opt/'+vendor[k][0]],vendor[k][1]
 if k in helpers:return ['opt/s800-office/'+helpers[k]],'适配版'
 names=apk[k].split()
 files=[];seen={}
 for block in Path('/lib/apk/db/installed').read_text().split('\n\n'):
  lines=block.splitlines()
  name=next((x[2:] for x in lines if x.startswith('P:')),None)
  if name not in names and name not in [n+'-lang' for n in names]:continue
  seen[name]=next(x[2:] for x in lines if x.startswith('V:'))
  for l in lines:
   if l.startswith('F:'):d=l[2:]
   if l.startswith('R:') and d.startswith(('usr/bin','usr/lib','usr/share','usr/libexec')):files.append(d+'/'+l[2:])
 assert set(names)<=set(seen),(k,seen)
 return sorted(set(files)),seen[names[0]]

