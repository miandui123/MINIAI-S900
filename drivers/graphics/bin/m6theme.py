#!/usr/bin/python3
"""Use the same artwork for XFCE, GTK dialogs and the M6 panel."""
from pathlib import Path
import os,sys
items={
 'places':{
 'files':'folder folder-open folder-publicshare inode-directory',
 'trash':'user-trash','home':'user-home folder-home','desktop':'user-desktop folder-desktop',
 'folder-doc':'folder-documents','image':'folder-pictures','folder-download':'folder-download','folder-music':'folder-music','video':'folder-videos',
 'clock':'document-open-recent user-bookmarks-recent folder-recent','internet':'network-workgroup network-server folder-remote',
 },
 'status':{'trash-full':'user-trash-full'},
 'devices':{'monitor':'computer','disk':'drive-harddisk drive-harddisk-system drive-harddisk-solidstate',
 'usb':'drive-removable-media drive-removable-media-usb drive-harddisk-usb media-flash media-flash-sd','keyboard':'input-keyboard','volume':'audio-speakers'},
 'apps':{'files':'org.xfce.thunar thunar system-file-manager','notes':'org.xfce.mousepad mousepad accessories-text-editor',
 'photos':'org.xfce.ristretto ristretto image-viewer','workbuddy':'workbuddy','firefox':'firefox','player':'mpv io.mpv.Mpv m6-player','browser':'m6-browser',
 'calc':'galculator accessories-calculator','taskmgr':'org.xfce.taskmanager xfce4-taskmanager utilities-system-monitor',
 'volume':'org.pulseaudio.pavucontrol pavucontrol multimedia-volume-control','terminal':'foot utilities-terminal',
 'sogou':'fcitx-sogoupinyin m6-sogou','ibus':'ibus org.freedesktop.IBus.Setup','screen':'video-display preferences-desktop-display',
 'settings':'preferences-system local.m6.Desktop','bulk':'org.xfce.thunar-bulk-rename','calendar':'x-office-calendar','camera':'camera-photo'},
 'mimetypes':{
 'pdf':'application-pdf application-x-pdf',
 'writer':'x-office-document application-msword application-vnd.openxmlformats-officedocument.wordprocessingml.document application-vnd.oasis.opendocument.text application-rtf text-rtf',
 'table':'x-office-spreadsheet application-vnd.ms-excel application-vnd.openxmlformats-officedocument.spreadsheetml.sheet application-vnd.oasis.opendocument.spreadsheet text-csv text-tab-separated-values',
 'slides':'x-office-presentation application-vnd.ms-powerpoint application-vnd.openxmlformats-officedocument.presentationml.presentation application-vnd.oasis.opendocument.presentation',
 'html':'text-html application-xhtml+xml application-x-mimearchive',
 'code':'text-x-script text-x-python text-javascript text-css application-javascript application-x-shellscript text-x-csrc text-x-c++src text-x-chdr text-x-c++hdr text-x-java text-x-rust text-x-go text-x-lua text-x-sql',
 'config':'application-json application-toml application-yaml text-x-yaml text-x-ini text-x-config application-xml text-xml',
 'vector':'image-svg+xml image-svg+xml-compressed',
 'archive':'application-zip application-x-compressed-tar application-x-7z-compressed application-x-archive package-x-generic',
 'doc':'text-x-generic text-plain','player':'video-x-generic','music':'audio-x-generic','photos':'image-x-generic'}
}
def theme(base, root):
 for category, vals in items.items():
  for source, ns in vals.items():
   for name in ns.split():
    for size,src in [('16x16',base/'raster/16'/(source+'.png')),('scalable',base/(source+'.svg'))]:
     path=root/'Adwaita'/size/category/(name+src.suffix)
     assert src.is_file(),src
     yield path,src
if __name__=='__main__':
 base,root=map(Path,sys.argv[1:])
 for path,src in theme(base,root):
  path.parent.mkdir(exist_ok=True,parents=True)
  if path.is_symlink() and path.readlink()==src:continue
  if path.exists():raise FileExistsError(path)
  path.symlink_to(src)
