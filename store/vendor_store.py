"""Mount the signed app tree inside the original sandbox, never over the host."""
import os, subprocess
from pathlib import Path
from pool import vendor

EXES={'wemeet':'bin/wemeetapp','workbuddy':'workbuddy','feishu':'bytedance-feishu',
      'netdisk':'baidunetdisk','rustdesk':'rustdesk','codex':'ChatGPT',
      'ding':'files/9.0.0-Release.261201001/com.alibabainc.dingtalk'}

def launch(key,dest,probe):
    prefix,sub=vendor[key][0].split('/runtime/')
    image=Path('/opt')/prefix/'runtime'
    files=dest/'files/opt'/prefix/'runtime'
    tree=files/sub
    binary=tree/EXES[key]
    need=[binary]
    if key=='wemeet':need.append(tree/'wemeetapp.sh')
    if (not image.is_dir() or image.resolve()!=image or image.stat().st_uid!=0
        or tree.resolve()!=tree or any(not p.is_file() or not p.resolve().is_relative_to(tree)
        or not os.access(p,os.X_OK) for p in need)):
        raise ValueError('应用或运行环境不完整')
    if sub.startswith('opt/'):
        overlay=['--ro-bind',files/'opt','/opt']
    else:
        parent=Path(sub).parent
        overlay=['--overlay-src',image/parent,'--tmp-overlay',Path('/')/parent,
                 '--ro-bind',tree,Path('/')/sub,'--remount-ro',Path('/')/parent]
    if probe:
        args=['/usr/bin/bwrap','--unshare-pid','--unshare-ipc','--new-session',
              '--ro-bind',image,'/',*overlay,'--dev','/dev','--proc','/proc',
              '--chdir','/','--','/usr/bin/stat','-Lc','%d:%i']
        for p in need:args.append(Path('/')/p.relative_to(files))
        result=subprocess.run(args,capture_output=True,timeout=25)
        expected=[('%s:%s'%(p.stat().st_dev,p.stat().st_ino)).encode() for p in need]
        if result.returncode or result.stdout.splitlines()!=expected:
            raise ValueError('应用文件挂载验证失败 '+result.stderr.decode(errors='replace')[:130])
        return
    if (key=='rustdesk' and os.getuid()==1000 and
            os.uname().nodename=='@LEGACY_HOST@' and
            (Path.home()/'.local/share/s800-workstation/rustdesk/.config/s900-remote.json').is_file()):
        # The Wayland desktop is not visible via Xwayland's black root window.
        # The user chooses whether this session allows inbound connections.
        control=Path(__file__).resolve().with_name('rustdesk_18.py')
        os.execv('/usr/bin/python3',['/usr/bin/python3','-IB',str(control),'ui'])
    if key=='workbuddy':
        import vendor_workbuddy
        return vendor_workbuddy.main(tree)
    if key=='codex':
        import vendor_codex
        return vendor_codex.launch(binary,overlay)
    import vendor_workspace
    return vendor_workspace.main(key,overlay)
