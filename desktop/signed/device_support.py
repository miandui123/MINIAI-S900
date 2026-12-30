"""Read-only enumeration, plus explicit user-initiated local input actions."""
from pathlib import Path
import os,re,json,stat,subprocess as sp
SRC_ALLOWED=re.compile(r'^[A-Za-z0-9_.:-]{1,200}$')
def video_inputs():
    """One row per real V4L2 capture node. Metadata streams are never offered."""
    props=Path('/run/udev/data')
    result=[]
    for node in sorted(Path('/sys/class/video4linux').glob('video[0-9]*')):
        try:
            if not re.fullmatch(r'video[0-9]+',node.name):continue
            if (node/'device/driver').resolve()!=Path('/sys/bus/usb/drivers/uvcvideo'):continue
            dev=Path('/dev')/node.name
            st=dev.lstat()
            if not stat.S_ISCHR(st.st_mode) or st.st_uid or os.major(st.st_rdev)!=81:continue
            key=f'81:{os.minor(st.st_rdev)}'
            if (node/'dev').read_text().strip()!=key:continue
            meta=props/('c'+key)
            if meta.is_symlink() or not meta.is_file() or meta.stat().st_uid:continue
            records=meta.read_bytes().splitlines()
            if not {b'E:ID_BUS=usb',b'E:ID_USB_DRIVER=uvcvideo'}.issubset(records):continue
            if not any(i.startswith(b'E:ID_V4L_CAPABILITIES=') and b':capture:' in i for i in records):continue
            name=(node/'name').read_text().strip().split(':')[0] or 'USB 摄像头'
            result.append((str(dev),name[:64],os.access(dev,os.R_OK|os.W_OK)))
        except (OSError,ValueError,RuntimeError):continue
    return result
def s8_audio_title(identifier,desc,kind):
    title=desc.strip() if isinstance(desc,str) else ''
    if not title or title.lower() in ('(null)','null','n/a','unknown','none'):
        title='麦克风' if kind=='sources' else '扬声器'
    title=' '.join(title.split())[:42]
    if 'hdmi' in identifier.lower():return 'HDMI 显示器'
    if 'platform-es8389' in identifier:return '本机音频输入' if kind=='sources' else '耳机和音箱'
    if 'platform-' in identifier:return '本机音频输入' if kind=='sources' else '本机音频输出'
    if 'usb' in identifier.lower():return 'USB  ·  '+title.removesuffix(' Mono')
    return title

def pulse_items(kind,available):
    if not available:return []
    one={'sources':'source','sinks':'sink'}[kind]
    def get(*args):
        return sp.check_output(['pactl',*args],stderr=sp.DEVNULL,timeout=1.3).decode().strip()
    items=[]
    try:
        current=get('get-default-'+one)
        for row in json.loads(get('-f','json','list',kind)):
            identifier=row.get('name','')
            if not SRC_ALLOWED.fullmatch(identifier) or identifier.endswith('.monitor') or identifier=='auto_null':continue
            title=s8_audio_title(identifier,row.get('description'),kind)
            items.append((identifier,title[:40],current==identifier,bool(row.get('mute'))))
    except (KeyError,TypeError,ValueError,OSError,sp.SubprocessError):pass
    return sorted(items,key=lambda x:not x[2])
def pulse_action(kind,identifier,mute=None):
    if not SRC_ALLOWED.fullmatch(identifier):return False
    try:
        op={'sources':'source','sinks':'sink'}[kind]
        args=['set-default-'+op,identifier] if mute is None else ['set-'+op+'-mute',identifier,str(int(mute))]
        sp.run(['pactl',*args],stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True,timeout=1.3)
        return True
    except (KeyError,OSError,sp.SubprocessError):return False

BLUE='org.bluez'
# BlueZ associates discovery with the caller's D-Bus connection. Keep it
# alive until StopDiscovery, and reconnect if the system bus restarts.
_s8_bluez_bus=None
def s8_bt_connection():
    from gi.repository import Gio
    global _s8_bluez_bus
    if _s8_bluez_bus is None or _s8_bluez_bus.is_closed():
        _s8_bluez_bus=Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
    return _s8_bluez_bus
def bt_call(bus,path,iface,method,value=None,timeout=1700):
    from gi.repository import Gio
    return bus.call_sync(BLUE,path,iface,method,value,None,Gio.DBusCallFlags.NO_AUTO_START,timeout,None).unpack()
BT_PATH=re.compile(r'/org/bluez/hci[0-9]+/dev_(?:[A-Fa-f0-9]{2}_){5}[A-Fa-f0-9]{2}')
BT_MAC=re.compile(r'(?:[A-Fa-f0-9]{2}[-:_]){5}[A-Fa-f0-9]{2}')
BT_ICONS={'audio-headset':'audio-headset','audio-headphones':'audio-headphones','audio-card':'audio-speakers',
          'input-keyboard':'input-keyboard','input-mouse':'input-mouse','input-gaming':'input-gaming',
          'phone':'phone','computer':'computer','video-display':'video-display','camera-photo':'camera-photo'}

def s8_bt_title(value):
    import unicodedata
    if not isinstance(value,str):return ''
    text=''.join(c for c in value[:256] if unicodedata.category(c) not in ('Cc','Cf','Cs'))
    return ' '.join(text.split())[:50]

def s8_bt_allowed():
    # Keep an isolated desktop from using the HDMI user's controller.
    if not globals().get('TEST',False):return True
    prefix='unix:path='+str(Path.home().parent)+'/mockbt-'
    return (Path.home().parent.parent==Path('/tmp') and Path.home().parent.name.startswith('s800-qa.')
            and os.environ.get('DBUS_SYSTEM_BUS_ADDRESS','').startswith(prefix)
            and ';' not in os.environ['DBUS_SYSTEM_BUS_ADDRESS'])

def s8_bt_activate():
    from gi.repository import Gio,GLib
    if globals().get('TEST',False) or not Path('/etc/bluetooth/s800.conf').is_file():return False
    try:
        dbus='org.freedesktop.DBus'
        rv=s8_bt_connection().call_sync(dbus,'/org/freedesktop/DBus',dbus,'StartServiceByName',
              GLib.Variant('(su)',(BLUE,0)),None,Gio.DBusCallFlags.NO_AUTO_START,4500,None)
        return rv.unpack()[0] in (1,2)
    except (OSError,GLib.Error):return False

def s8_bt_rows(objects,path):
    items=[]
    icons={}
    anonymous=set()
    for p,props in objects.items():
        d=props.get(BLUE+'.Device1',{})
        if not d or d.get('Adapter')!=path or not BT_PATH.fullmatch(p) or not p.startswith(path+'/dev_'):continue
        # Raw BLE addresses would otherwise crowd out keyboards, speakers and phones.
        title=s8_bt_title(d.get('Alias')) or s8_bt_title(d.get('Name'))
        if BT_MAC.fullmatch(title):title=s8_bt_title(d.get('Name'))
        if not title or BT_MAC.fullmatch(title):
            anonymous.add(p)
            title='未命名设备  ·  '+p[-5:].replace('_','').upper()
        icons[p]=BT_ICONS.get(d.get('Icon'),'bluetooth')
        items.append((p,title,bool(d.get('Connected')),bool(d.get('Paired'))))
    items.sort(key=lambda x:(not x[2],not x[3],x[0] in anonymous,x[1].casefold(),x[0]))
    rows=items[:64]
    return dict(devices=rows,icons={r[0]:icons[r[0]] for r in rows},
                anonymous={r[0] for r in rows if r[0] in anonymous},truncated=len(items)>len(rows))

def bluetooth_state():
    from gi.repository import Gio,GLib
    try:
        if not s8_bt_allowed():return {'service':False,'hardware':False}
        b=s8_bt_connection()
        try:objects,=bt_call(b,'/','org.freedesktop.DBus.ObjectManager','GetManagedObjects')
        except GLib.Error:
            if not s8_bt_activate():raise
            objects,=bt_call(b,'/','org.freedesktop.DBus.ObjectManager','GetManagedObjects')
    except GLib.Error:
        try:hardware=any(Path('/sys/class/bluetooth').glob('hci[0-9]*'))
        except OSError:hardware=False
        return {'service':False,'hardware':hardware}
    for path,kinds in objects.items():
        a=kinds.get(BLUE+'.Adapter1')
        if a is None or not re.fullmatch('/org/bluez/hci[0-9]+',path):continue
        return dict(service=True,hardware=True,adapter=path,power=bool(a.get('Powered')),
                    **s8_bt_rows(objects,path))
    return {'service':True,'hardware':False}
def bluetooth_action(path,action):
    if not s8_bt_allowed():return False
    from gi.repository import Gio,GLib
    try:
        b=s8_bt_connection()
        if re.fullmatch('/org/bluez/hci[0-9]+',path):
            if action in ('off','on'):
                opts=GLib.Variant('(ssv)',(BLUE+'.Adapter1','Powered',GLib.Variant('b',action=='on')))
                bt_call(b,path,'org.freedesktop.DBus.Properties','Set',opts,5000)
            elif action in ('StartDiscovery','StopDiscovery'):
                bt_call(b,path,BLUE+'.Adapter1',action,timeout=5000)
            else:return False
        elif BT_PATH.fullmatch(path) and action in ('Pair','Connect','Disconnect'):
            bt_call(b,path,BLUE+'.Device1',action,timeout=25000)
        else:return False
        return True
    except (GLib.Error,ValueError,OSError):return False


class S8Pairing:
    """One explicit local action, one peer and one disposable bus connection.

    run() belongs on a worker. Gio dispatches incoming calls on GTK's default
    main context, which also owns the prompt and any outstanding reply.
    """
    path='/com/tsingwin/S800/Pairing'
    manager=BLUE+'.AgentManager1'
    methods=(('Release','',''),('Cancel','',''),('RequestConfirmation','ou',''),
             ('RequestAuthorization','o',''),('AuthorizeService','os',''),
             ('RequestPasskey','o','u'),('RequestPinCode','o','s'),
             ('DisplayPinCode','os',''),('DisplayPasskey','ouq',''))
    def __init__(self,device,prompt):
        from gi.repository import Gio
        if not BT_PATH.fullmatch(device) or not s8_bt_allowed():raise ValueError('Invalid Bluetooth device')
        self.device,self.prompt=device,prompt
        self.bus=self.owner=self.pending=None
        self.cancellable=Gio.Cancellable()
        self.active=False
        self.phase='register'
    @staticmethod
    def reject(inv):
        inv.return_dbus_error('org.bluez.Error.Rejected','Request not approved')
    def discard(self):
        if self.pending is not None:
            inv,_=self.pending
            self.pending=None
            self.reject(inv)
    def cancel(self):
        self.cancellable.cancel()
        self.discard()
    def confirm(self,text=''):
        from gi.repository import GLib
        if not self.active or self.cancellable.is_cancelled() or not self.pending:return False
        inv,method=self.pending
        args=GLib.Variant('()',())
        if method=='RequestPasskey':
            if not re.fullmatch('[0-9]{1,6}',text):return False
            args=GLib.Variant('(u)',(int(text),))
        if method=='RequestPinCode':
            if not re.fullmatch('[0-9A-Za-z]{1,16}',text):return False
            args=GLib.Variant('(s)',(text,))
        self.pending=None
        inv.return_value(args)
        return True
    def handle(self,bus,sender,path,iface,method,value,inv):
        from gi.repository import GLib
        args=value.unpack()
        if (sender!=self.owner or not self.active or self.cancellable.is_cancelled()
                or (args and args[0]!=self.device)):
            self.reject(inv)
            return
        empty=GLib.Variant('()',())
        if method in ('Release','Cancel'):
            self.discard()
            inv.return_value(empty)
            if method=='Release':self.cancellable.cancel()
            else:self.prompt('Waiting','',0)
            return
        if not args or self.pending is not None:
            self.reject(inv)
            return
        code=''
        if method in ('RequestConfirmation','DisplayPasskey'):
            if args[1]>999999:
                self.reject(inv)
                return
            code=f'{args[1]:06d}'
        elif method=='DisplayPinCode':
            if not re.fullmatch('[a-zA-Z0-9]{1,16}',args[1]):
                self.reject(inv)
                return
            code=args[1].zfill(6) if args[1].isdigit() else args[1]
        if method.startswith('Display'):inv.return_value(empty)
        else:self.pending=inv,method
        self.prompt(method,code,min(args[2],6) if method=='DisplayPasskey' else 0)
    def run(self):
        from gi.repository import Gio,GLib
        flags=Gio.DBusConnectionFlags
        node='<node><interface name="org.bluez.Agent1">'
        for name,inputs,outputs in self.methods:
            node+='<method name="'+name+'">'
            for direction,fields in (('in',inputs),('out',outputs)):
                node+=''.join('<arg type="'+t+'" direction="'+direction+'"/>' for t in fields)
            node+='</method>'
        info=Gio.DBusNodeInfo.new_for_xml(node+'</interface></node>')
        obj=0
        registered=False
        def send(path,iface,name,params=None,ms=2400,cleanup=False):
            return self.bus.call_sync(self.owner,path,iface,name,params,None,Gio.DBusCallFlags.NO_AUTO_START,ms,
                                      None if cleanup else self.cancellable)
        try:
            addr=Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM,self.cancellable)
            self.bus=Gio.DBusConnection.new_for_address_sync(addr,flags.AUTHENTICATION_CLIENT|flags.MESSAGE_BUS_CONNECTION,
                                                             None,self.cancellable)
            self.bus.set_exit_on_close(False)
            dbus='org.freedesktop.DBus'
            self.owner,=self.bus.call_sync(dbus,'/org/freedesktop/DBus',dbus,'GetNameOwner',GLib.Variant('(s)',(BLUE,)),
                None,Gio.DBusCallFlags.NO_AUTO_START,1600,self.cancellable).unpack()
            obj=self.bus.register_object(self.path,info.interfaces[0],self.handle,None,None)
            if not obj:return 'unavailable'
            self.active=True
            send('/org/bluez',self.manager,'RegisterAgent',GLib.Variant('(os)',(self.path,'KeyboardDisplay')))
            registered=True
            self.phase='pair'
            send(self.device,BLUE+'.Device1','Pair',ms=65000)
            self.phase='connect'
            send(self.device,BLUE+'.Device1','Connect',ms=16000)
            return 'connected'
        except GLib.Error as ex:
            name=Gio.DBusError.get_remote_error(ex) or ''
            if self.phase=='pair' and (self.cancellable.is_cancelled() or not name):
                try:send(self.device,BLUE+'.Device1','CancelPairing',ms=1300,cleanup=True)
                except GLib.Error:pass
            if self.phase=='connect':
                return 'connected' if name==BLUE+'.Error.AlreadyConnected' else 'paired'
            if self.cancellable.is_cancelled() or name.endswith('AuthenticationCanceled'):return 'cancelled'
            if name.endswith(('AuthenticationFailed','AuthenticationRejected')):return 'rejected'
            if name.endswith(('UnknownObject','DoesNotExist')):return 'missing'
            return 'failed'
        except Exception:return 'failed'
        finally:
            self.active=False
            if registered:
                try:send('/org/bluez',self.manager,'UnregisterAgent',GLib.Variant('(o)',(self.path,)),1300,True)
                except GLib.Error:pass
            if obj:self.bus.unregister_object(obj)
            if self.bus is not None:
                try:self.bus.close_sync(None)
                except GLib.Error:pass

def system_devices(allow):
    result=[]
    for fn,default in [(video_inputs,[]),(lambda:pulse_items('sources',allow),[]),
                       (lambda:pulse_items('sinks',allow),[]),(bluetooth_state,{'service':False,'hardware':False})]:
        try:result.append(fn())
        except Exception:result.append(default)
    return tuple(result)
