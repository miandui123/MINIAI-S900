# Stable S800 launch actions. No remote-supplied command lines.
import shlex
from pool import vendor,apk,helpers
mapping={}
def app(k,desktop,cmd):
 mapping['s800-'+k]=(desktop,shlex.split(cmd))
for k,d in [('wechat','wechat'),('qq','qq'),('wps','wps-office'),('libreoffice','libreoffice-startcenter'),('share','s800-share'),('snip','s800-snip'),('office365','s800-microsoft365'),('papers','org.gnome.Papers'),('scan','org.gnome.SimpleScan'),('archive','org.gnome.FileRoller'),('printer','system-config-printer'),('pdfarranger','com.github.jeromerobert.pdfarranger')]:
 act={'wps':'wpsoffice','libreoffice':'startcenter','office365':'web','papers':'reader','printer':'print','pdfarranger':'pages'}.get(k,k)
 app(k,d,'/opt/s800-office/office '+act)
for k,d in [('feishu','bytedance-feishu'),('wemeet','wemeetapp'),('ding','com.alibabainc.dingtalk'),('netdisk','baidunetdisk'),('rustdesk','rustdesk'),('chromium','chromium')]:
 app(k,d,'/opt/s800-workstation/app '+k)
app('codex','chatgpt','/opt/s800-chatgpt/launch.py')
app('workbuddy','workbuddy','/usr/local/bin/workbuddy')
app('gimp','gimp','/usr/bin/env LANGUAGE=zh_CN:zh gimp-3.2 --no-splash')
app('pinta','com.github.PintaProject.Pinta','/usr/bin/pinta')
app('remmina','org.remmina.Remmina','/usr/bin/remmina --no-tray-icon --disable-stats --disable-news')
app('firefox','firefox','/usr/lib/firefox/firefox')
for k,d,binname in [('keepassxc','org.keepassxc.KeePassXC','keepassxc'),('mousepad','org.xfce.mousepad','mousepad'),('thunderbird','thunderbird','thunderbird'),('thunar','thunar','thunar'),('calc','galculator','galculator'),('tasks','xfce4-taskmanager','xfce4-taskmanager'),('terminal','foot','foot'),('ristretto','org.xfce.ristretto','ristretto')]:
 app(k,d,'/usr/bin/'+binname)
more=[
('chromium','Chromium 浏览器','实用工具','网页浏览与开发者工具','chromium liulanqi','browser'),
('org.remmina.Remmina','Remmina 远程桌面','实用工具','连接远程计算机','remmina rdp yuancheng','desktop'),
('com.github.jeromerobert.pdfarranger','PDF 页面整理','效率办公','拆分、合并和重排 PDF 页面','pdfarranger pdf','pdf'),
('org.gnome.Papers','文档阅读器','效率办公','阅读 PDF 等文件','papers pdf yuedu','books'),
('org.gnome.FileRoller','压缩包管理器','实用工具','查看、创建和解压归档文件','yasuo unzip','archive'),
('org.gnome.SimpleScan','文档扫描','效率办公','使用兼容扫描仪采集文档','saomiao scan','scan'),
('system-config-printer','打印机管理','效率办公','设置打印机和管理打印队列','dayinji printer','printer'),
('s800-microsoft365','Microsoft 365 网页版','效率办公','打开在线办公入口，需要网络和账号','office 365 web','office'),
('org.xfce.ristretto','图片查看器','摄影与设计','浏览本地图片','ristretto tupian','photos'),
('galculator','计算器','实用工具','日常计算与科学计算','calc jisuanqi','calc'),
('xfce4-taskmanager','任务管理器','实用工具','查看进程、处理器与内存占用','tasks renwu','monitor'),
('thunar','文件管理器','文件共享','整理本地文件和目录','thunar wenjian','files'),
('foot','终端','实用工具','打开桌面命令行终端','terminal zhongduan','terminal')]
assert set(mapping)=={'s800-'+k for k in [*vendor,*apk,*helpers]}

services={'s800-tsingpaws','s800-ai-album'}
for ident in services:mapping[ident]=(ident,[])
