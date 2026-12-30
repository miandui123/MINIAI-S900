"""Public metadata. Only named desktop apps are managed by the privileged worker."""
BUNDLES={
 "wechat": "s800-office/runtime/opt/wechat",
 "qq": "s800-office/runtime/opt/QQ",
 "wps": "s800-office/runtime/opt/kingsoft",
 "workbuddy": "workbuddy/runtime/opt/WorkBuddy",
 "chatgpt": "s800-chatgpt/runtime/usr/lib/chatgpt",
 "ding": "s800-workstation/runtime/opt/apps/com.alibabainc.dingtalk",
 "feishu": "s800-workstation/runtime/opt/bytedance",
 "wemeet": "s800-workstation/runtime/opt/wemeet",
 "localsend": "s800-workstation/runtime/opt/localsend_app",
 "baidu": "s800-workstation/runtime/opt/baidunetdisk",
 "rustdesk": "s800-workstation/runtime/usr/share/rustdesk"
}
APP54={}
def item54(key,title,group,ids,binary,match,version=''):
    APP54[key]=dict(title=title,group=group,ids=[n+'.desktop' for n in ids.split()],path=binary,match=match.split(),version=version)
item54('wechat','微信','沟通','wechat','/opt/s800-office/runtime/opt/wechat/wechat','wechat weixin','4.1.13.29')
item54('qq','QQ','沟通','qq','/opt/s800-office/runtime/opt/QQ/qq','qq','3.2.36-55723')
item54('wps','WPS Office','办公','wps-office wps-office-wps wps-office-et wps-office-wpp wps-office-pdf','/opt/s800-office/runtime/opt/kingsoft/wps-office/office6/wpsoffice','wpsoffice wps wpp et wpspdf','12.1.2.30327')
item54('workbuddy','WorkBuddy','AI 助手','workbuddy','/opt/workbuddy/runtime/opt/WorkBuddy/workbuddy','workbuddy','5.11.8')
item54('chatgpt','ChatGPT / Codex','AI 助手','chatgpt','/opt/s800-chatgpt/runtime/usr/lib/chatgpt/ChatGPT','chatgpt codex','26.1212.42035')
item54('ding','钉钉','沟通','com.alibabainc.dingtalk','/opt/s800-workstation/runtime/opt/apps/com.alibabainc.dingtalk','dingtalk com.alibabainc.dingtalk','9.0.0.261201001')
item54('feishu','飞书','沟通','bytedance-feishu','/opt/s800-workstation/runtime/opt/bytedance','feishu bytedance-feishu','8.4.23')
item54('wemeet','腾讯会议','沟通','wemeetapp','/opt/s800-workstation/runtime/opt/wemeet','wemeet wemeetapp','3.26.10.401')
item54('localsend','LocalSend','工具','localsend_app','/opt/s800-workstation/runtime/opt/localsend_app','localsend_app localsend','1.19.1')
item54('baidu','百度网盘','工具','baidunetdisk','/opt/s800-workstation/runtime/opt/baidunetdisk','baidunetdisk','4.17.7')
item54('rustdesk','RustDesk','工具','rustdesk','/opt/s800-workstation/runtime/usr/share/rustdesk/rustdesk','rustdesk','1.5.5')
item54('libreoffice','LibreOffice','办公','libreoffice-startcenter libreoffice-writer libreoffice-calc libreoffice-impress','/usr/bin/libreoffice','libreoffice soffice.bin soffice')
item54('chromium','Chromium','网络','chromium','/usr/bin/chromium','chromium chrome')
item54('firefox','Firefox','网络','firefox','/usr/bin/firefox','firefox firefox-bin')
item54('gimp','GIMP','创作','gimp','/usr/bin/gimp-3.2','gimp gimp-3.2')
item54('thunderbird','Thunderbird','办公','thunderbird','/usr/bin/thunderbird','thunderbird')
item54('pinta','Pinta','创作','com.github.PintaProject.Pinta','/usr/bin/pinta','pinta')
item54('remmina','Remmina','网络','org.remmina.Remmina','/usr/bin/remmina','remmina')
item54('keepassxc','KeePassXC','工具','org.keepassxc.KeePassXC','/usr/bin/keepassxc','keepassxc')
item54('papers','文档查看器','办公','org.gnome.Papers','/usr/bin/papers','papers')
item54('pdfarranger','PDF 编排','办公','com.github.jeromerobert.pdfarranger','/usr/bin/pdfarranger','pdfarranger')
item54('file-roller','归档管理器','工具','org.gnome.FileRoller','/usr/bin/file-roller','file-roller')
item54('simple-scan','文档扫描仪','办公','org.gnome.SimpleScan','/usr/bin/simple-scan','simple-scan')
item54('drawing','画图','创作','com.github.maoschanz.drawing','/usr/bin/drawing','drawing')
item54('gcolor3','取色器','创作','nl.hjdskes.gcolor3','/usr/bin/gcolor3','gcolor3')
item54('gnome-font-viewer','字体查看器','创作','org.gnome.font-viewer','/usr/bin/gnome-font-viewer','gnome-font-viewer')
item54('gnome-calculator','科学计算器','工具','org.gnome.Calculator','/usr/bin/gnome-calculator','gnome-calculator')
item54('baobab','磁盘用量分析器','工具','org.gnome.baobab','/usr/bin/baobab','baobab')
item54('geany','Geany 代码编辑器','创作','geany','/usr/bin/geany','geany')
item54('meld','Meld 文件对比','工具','org.gnome.Meld','/usr/bin/meld','meld')
item54('gnome-mines','扫雷','休闲','org.gnome.Mines','/usr/bin/gnome-mines','gnome-mines')
item54('gnome-sudoku','数独','休闲','org.gnome.Sudoku','/usr/bin/gnome-sudoku','gnome-sudoku')
item54('gnome-2048','2048','休闲','org.gnome.TwentyFortyEight','/usr/bin/gnome-2048','gnome-2048')
item54('gnome-taquin','数字华容道','休闲','org.gnome.Taquin','/usr/bin/gnome-taquin','gnome-taquin')
LEGACY54={'drawing':[],'gnome-font-viewer':[],'gcolor3':['libportal','libportal-gtk3'],'gnome-calculator':['libgee','gtksourceview5','mpc1']}
FRESH54={'geany','baobab','meld','gnome-mines','gnome-sudoku','gnome-2048','gnome-taquin'}
