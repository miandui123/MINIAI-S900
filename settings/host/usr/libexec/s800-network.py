"""Host-only configuration API. A private UCI tree is compiled from allowlisted fields."""
from pathlib import Path as P
import base64,fcntl,hashlib,ipaddress as ip,json,os,re,shlex,socket,stat,struct,subprocess as sp,sys,tempfile,time,runpy,contextlib,copy
ROOT=P('/opt/m6-desktop/system')
PUBLIC=ROOT/'opt/s800-net'
VAULT=P('/etc/s800-net')
TMP=P('/tmp/s800-net')
PACKS=('network','wireless','dhcp','firewall','upnpd')
PATHS={k:P('/etc/config')/k for k in PACKS}
PATHS.update(clients=VAULT/'clients.json',limit=P('/etc/nftables.d/90-s800.nft'))
JOURNAL=VAULT/'pending'
POINT=VAULT/'point'
PULSE=TMP/'keepalive'
RESULT=TMP/'result'
UID=1000
ENC=('none','psk2','sae-mixed','sae')
PROTO=('dhcp','pppoe','static')
CHANNELS={'2g':['auto','1','6','11'],'5g':['auto','36','40','44','48','149','153','157','161']}
LEASES=['1h','6h','12h','24h']
def need(ok,msg='请求字段无效'):
    if not ok:raise ValueError(msg)
def packed(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
def token():return os.urandom(24).hex()
def cmd(*args,data=None,timeout=6):
    return sp.run(args,input=data,timeout=timeout,stdout=sp.PIPE,stderr=sp.DEVNULL,env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C','HOME':'/root'},check=True).stdout.decode()
def trycmd(*args,timeout=3):
    try:return cmd(*args,timeout=timeout)
    except (sp.SubprocessError,OSError,UnicodeError):return ''
def safe_dir(p,mode=0o700):
    p.mkdir(exist_ok=True,mode=mode)
    s=p.lstat()
    need(p.resolve()==p and stat.S_ISDIR(s.st_mode) and s.st_uid==0 and stat.S_IMODE(s.st_mode)==mode,'管理服务目录权限异常')
def syncdir(p):
    fd=os.open(p,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
def put(p,data,mode=0o600):
    need(p.parent.resolve()==p.parent and p.parent.stat().st_uid==0 and not p.parent.stat().st_mode&0o022)
    if data is None:
        p.unlink(missing_ok=True)
    else:
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
            t=P(f.name)
            os.fchmod(f.fileno(),mode)
            f.write(data);f.flush();os.fsync(f.fileno())
        try:os.replace(t,p)
        finally:t.unlink(missing_ok=True)
    syncdir(p.parent)
def current():
    out={}
    for k,p in PATHS.items():
        if not os.path.lexists(p):
            if k=='wireless':out[k]=None;continue
            if k not in PACKS:out[k]=None;continue
        s=p.lstat()
        need(p.resolve()==p and s.st_uid==0 and stat.S_ISREG(s.st_mode) and s.st_size<=262144 and not s.st_mode&0o022,'网络文件异常')
        out[k]=[base64.b64encode(p.read_bytes()).decode(),stat.S_IMODE(s.st_mode)]
    return out
def raw(v):return base64.b64decode(v[0],validate=True) if v else None
def digest(d):
    return hashlib.sha256((TMP/'salt').read_bytes()+packed(d)).hexdigest()
def no_external():
    for k in PACKS:
        need(not cmd('/sbin/uci','-q','changes',k).strip(),'存在尚未应用的外部更改，请先完成或撤销')
def string(x,low=0,high=80):
    need(isinstance(x,str) and low<=len(x.encode())<=high and all(c.isprintable() for c in x),'文字长度或字符无效')
    return x
def integer(x,a,b):
    need(type(x) is int and a<=x<=b,f'数值须为 {a} 到 {b} 的整数')
    return x
def host(x):
    try:v=ip.IPv4Address(string(x,7,15))
    except ValueError:raise ValueError('请检查 IPv4 地址')
    need(not (v.is_multicast or v.is_unspecified or v.is_loopback or v.is_reserved or v.is_link_local or int(v)<2**24),'该地址不可用')
    return v
def interface(a,m):
    try:i=ip.IPv4Interface(str(host(a))+'/'+string(m,7,15))
    except ValueError:raise ValueError('请检查地址和子网掩码')
    need(i.network.prefixlen in range(8,31) and str(i.netmask)==m and usable(i.ip,i.network),'子网掩码或主机地址无效')
    return i
def usable(a,n):return a in n and a not in (n.network_address,n.broadcast_address)
def shape(obj,spec):
    need(type(obj) is dict and set(obj)==set(spec))
    for k,v in spec.items():need(type(obj[k]) is type(v))
def checked_bool(x):
    need(type(x) is bool)
    return str(int(x))
def running():
    try:return json.loads(cmd('/bin/ubus','call','network.interface.wan','status',timeout=2))
    except Exception:return {}
def endpoints():
    t=running()
    addrs=t.get('ipv4-address') or [{}]
    addr=addrs[0]
    gw=next((r.get('nexthop','') for r in t.get('route',[]) if r.get('target')=='0.0.0.0'),'')
    return addr.get('address',''),str(ip.IPv4Network('0.0.0.0/'+str(addr.get('mask',24))).netmask),gw
def mac_ok(m):
    return bool(re.fullmatch('[0-9a-f]{2}(:[0-9a-f]{2}){5}',m)) and int(m[:2],16)%2==0 and m!='00:00:00:00:00:00'
def devices():
    d={}
    for line in trycmd('/sbin/ip','-4','neigh','show','dev','br-lan').splitlines():
        a=line.split()
        if 'lladdr' not in a or a[-1] not in ('REACHABLE','PROBE','DELAY','STALE'):continue
        m=a[a.index('lladdr')+1].lower()
        if mac_ok(m):d[m]=[a[0],a[-1]!='STALE']
    try:
        for line in P('/tmp/dhcp.leases').read_text(errors='replace')[:65536].splitlines():
            a=line.split()
            if len(a)>=3 and mac_ok(a[1].lower()) and a[0].isdigit() and (int(a[0])>time.time() or a[0]=='0'):
                d.setdefault(a[1].lower(),[a[2],False])
    except OSError:pass
    return d
class Config:
    def __init__(self,source,base):
        self.source=source;self.base=base
        for name in ('db','delta','override'):(base/name).mkdir()
        for k in PACKS:(base/'db'/k).write_bytes(raw(source[k]) or b'')
        self.lines=[]
        self.clients=json.loads(raw(source['clients']) or b'{}')
        self.read()
    def uci(self,*args,data=None):
        return cmd('/sbin/uci','-q','-c',str(self.base/'db'),'-t',str(self.base/'delta'),'-C',str(self.base/'override'),*args,data=data)
    def read(self):
        self.db={}
        for line in self.uci('show').splitlines():
            k,_,v=line.partition('=')
            self.db[k]=shlex.split(v)
        def find(section,kind,name):
            matches=[k for k,v in self.db.items() if k.startswith(section+'.') and v==[kind] and self.get(k+'.name')==name]
            return matches[0] if len(matches)==1 else ''
        self.wandev=find('network','device','eth0')
        self.bridge=find('network','device','br-lan')
        self.zone=find('firewall','zone','wan')
        g=self.get
        self.readonly=''
        if not (self.wandev and self.zone and self.bridge and g(self.bridge+'.type')=='bridge'
                and g('network.wan.device')=='eth0' and g('network.lan.device')=='br-lan'
                and g('network.lan.proto')=='static' and g('network.wan.proto') in PROTO):
            self.readonly='自定义端口配置，仅显示地址。请在路由管理页面检查上网口和局域网桥。'
        self.wifi_issue=''
        if not g('wireless.radio0'):
            self.wifi_issue='未检测到无线网卡。请稍后刷新，仍无设备时请检查无线模块。有线网络可继续使用。'
        elif not (g('wireless.radio0.type')=='mac80211' and g('wireless.default_radio0.device')=='radio0'
                  and g('wireless.default_radio0.mode')=='ap' and g('wireless.default_radio0.network') in ('lan','s8guest')):
            self.wifi_issue='无线接口使用了自定义配置，请在路由管理页面核对 radio0。'
    def get(self,k,f=''):return ' '.join(self.db[k]) if k in self.db else f
    def set(self,k,v):
        need(re.fullmatch(r'[a-z0-9_@.\[\]-]+',k))
        if v is None:
            if k in self.db:self.lines.append('delete '+k)
            return
        if isinstance(v,bool):v=checked_bool(v)
        text=string(str(v),0,160)
        self.lines.append('set '+k+'='+shlex.quote(text))
    def section(self,k,kind,**opts):
        self.set(k,kind)
        for name,val in opts.items():self.set(k+'.'+name,val)
    def state(self):
        g=self.get
        if self.readonly:
            return dict(wan=dict(ip=endpoints()[0]),lan=dict(ip=g('network.lan.ipaddr')))
        addr=g('network.lan.ipaddr')
        i=ip.IPv4Interface(addr if '/' in addr else addr+'/'+g('network.lan.netmask','255.255.255.0'))
        start=int(g('dhcp.lan.start','100'));count=int(g('dhcp.lan.limit','150'))
        a,m,r=endpoints()
        w='network.wan.';ap='wireless.default_radio0.';rad='wireless.radio0.'
        proto=g(w+'proto')
        if proto=='static':
            value=g(w+'ipaddr')
            static=ip.IPv4Interface(value if '/' in value else value+'/'+g(w+'netmask','255.255.255.0'))
            a,m,r=str(static.ip),str(static.netmask),g(w+'gateway')
        rules=[]
        for key,val in self.db.items():
            if re.fullmatch(r'firewall\.s8p[0-9a-f]{12}',key) and val==['redirect']:
                rules.append(dict(proto=g(key+'.proto').upper(),port=int(g(key+'.src_dport')),ip=g(key+'.dest_ip'),inside=int(g(key+'.dest_port'))))
        inp=g(self.zone+'.input')
        return dict(wan=dict(mode=proto,ip=a,mask=m,gw=r,manual=g(w+'peerdns')=='0' or (proto=='static' and bool(g(w+'dns'))),dns=g(w+'dns'),account=g(w+'username')),
            lan=dict(ip=str(i.ip),mask=str(i.netmask),dhcp=g('dhcp.lan.ignore')!='1' and g('dhcp.lan.dhcpv4')!='disabled',begin=str(i.network.network_address+start),end=str(i.network.network_address+start+count-1),lease=g('dhcp.lan.leasetime','12h')),
            ap=dict(enabled=not self.wifi_issue and g(rad+'disabled')!='1' and g(ap+'disabled')!='1',ssid=g(ap+'ssid'),band=g(rad+'band'),channel=g(rad+'channel'),auth=g(ap+'encryption'),hide=g(ap+'hidden')=='1',guest=g(ap+'network')=='s8guest'),
            advanced=dict(ipv6=g('network.wan6.disabled')!='1' and g('network.wan6.auto','1')!='0',mtu=int(g(w+'mtu','1492') if proto=='pppoe' else g(self.wandev+'.mtu','1500')),upnp=g('upnpd.config.enabled')=='1'),
            security=dict(shield=inp!='ACCEPT',remote=(inp=='ACCEPT' and not g('firewall.s8webblock')) or bool(g('firewall.s8weballow')),isolate=g(ap+'isolate')=='1',redirects=rules),clients=self.clients)

    def edit(self,page,d,password=''):
        orig=self.state();g=self.get;s=self.set
        need(page in orig)
        if page!='clients':shape(d,orig[page])
        need(orig[page]!=d or password,'没有需要保存的更改')
        old=orig[page];lan=orig['lan']
        l=interface(lan['ip'],lan['mask'])
        if page=='wan':
            w='network.wan.';mode=d['mode']
            need(mode in PROTO)
            s(w+'proto',mode)
            if mode=='static':
                a=interface(d['ip'],d['mask']);gw=host(d['gw'])
                need(not a.network.overlaps(l.network) and usable(gw,a.network) and gw!=a.ip,'上网口网段或网关不正确')
                for k,v in [('ipaddr',d['ip']),('netmask',d['mask']),('gateway',d['gw'])]:s(w+k,v)
                need(d['manual'],'静态地址需要指定 DNS 服务器')
            else:
                for k in ('ipaddr','netmask','gateway'):s(w+k,None)
            if mode=='pppoe':
                need(P('/usr/sbin/pppd').exists(),'缺少拨号组件')
                s(w+'username',string(d['account'],1,96))
                if password:s(w+'password',string(password,1,96))
                else:need(g(w+'password') and old['account']==d['account'],'请输入宽带密码')
                s(w+'mtu',min(1492,orig['advanced']['mtu']))
            elif old['mode']=='pppoe':
                for k in ('username','password'):s(w+k,None)
            if d['manual']:
                servers=d['dns'].split()
                need(1<=len(servers)<=2,'请填写 1 至 2 个 DNS 地址，以空格分隔')
                for entry in servers:host(entry)
                s(w+'dns',' '.join(servers));s(w+'peerdns',False)
            else:s(w+'dns',None);s(w+'peerdns',None)
        elif page=='lan':
            n=interface(d['ip'],d['mask'])
            a,m,r=endpoints()
            if a:need(not n.network.overlaps(ip.IPv4Interface(a+'/'+m).network),'局域网和上网口网段重叠')
            need(not n.network.overlaps(ip.IPv4Network('192.168.233.0/24')),'网段与访客网络重叠')
            if l!=n:
                for rec in [*self.clients.values(),*orig['security']['redirects']]:
                    need(usable(host(rec['ip']),n.network) and host(rec['ip'])!=n.ip,'请先移除旧网段中的设备策略或转发规则')
                for k,v in self.db.items():
                    if k.startswith('dhcp.') and v==['host'] and self.get(k+'.ip'):
                        need(usable(host(self.get(k+'.ip')),n.network) and host(self.get(k+'.ip'))!=n.ip,'固定地址与新网段冲突')
                s('network.lan.ipaddr',str(n));s('network.lan.netmask',None)
            if d['dhcp']:
                a,b=host(d['begin']),host(d['end'])
                need(usable(a,n.network) and usable(b,n.network) and a<=b and not a<=n.ip<=b and int(b)-int(a)<4096,'请检查 DHCP 范围，不可包含网关')
                need(d['lease'] in LEASES,'租期无效')
                s('dhcp.lan.start',int(a)-int(n.network.network_address));s('dhcp.lan.limit',1+int(b)-int(a));s('dhcp.lan.leasetime',d['lease'])
            s('dhcp.lan.dhcpv4','server' if d['dhcp'] else 'disabled')
            if d['dhcp']:s('dhcp.lan.ignore',None)
        elif page=='ap':
            ap='wireless.default_radio0.';rad='wireless.radio0.'
            need(d['band'] in CHANNELS and d['channel'] in CHANNELS[d['band']] and d['auth'] in ENC,'该频段、信道或加密方式不支持')
            need(string(d['ssid'],1,32).strip(),'请填写无线名称')
            need(not (d['enabled'] and d['auth']=='none' and orig['advanced']['upnp']),'请先关闭 UPnP，再开放无线网络')
            if d['guest']:
                need(d['auth']!='none' and d['enabled'],'访客模式须启用带密码的热点')
                need(not l.network.overlaps(ip.IPv4Network('192.168.233.0/24')),'访客网段与局域网冲突')
                a,m,_=endpoints()
                if a:need(not ip.IPv4Interface(a+'/'+m).network.overlaps(ip.IPv4Network('192.168.233.0/24')),'访客网段与上网口冲突')
            if d['auth']!='none':
                if password:
                    need(8<=len(password)<=63 and password.isascii() and password.isprintable(),'请用 8 至 63 位可显示的英文、数字或符号')
                    s(ap+'key',password)
                else:need(old['auth']!='none' and g(ap+'key'),'请填写新无线密码')
            elif old['auth']!='none':s(ap+'key',None)
            if old['guest']!=d['guest']:self.guest(d['guest'])
            if not d['enabled'] or d['guest'] or d['band']!=old['band']:
                bridge=next(k for k,v in self.db.items() if v==['device'] and g(k+'.name')=='br-lan')
                s(bridge+'.bridge_empty',True)
            if old['enabled']!=d['enabled']:s(rad+'disabled',not d['enabled']);s(ap+'disabled',None)
            for k,v in [('ssid',d['ssid']),('hidden',d['hide']),('encryption',d['auth'])]:s(ap+k,v)
            if old['band']!=d['band']:s(rad+'htmode','HT20' if d['band']=='2g' else 'VHT80')
            s(rad+'band',d['band']);s(rad+'channel',d['channel'])
        elif page=='security':
            if old['shield']!=d['shield']:
                need(d['shield'] or self.get(self.zone+'.input')=='REJECT','请检查已有防火墙策略')
                s(self.zone+'.input','REJECT' if d['shield'] else 'ACCEPT')
            if old['remote']!=d['remote'] or old['shield']!=d['shield']:
                s('firewall.s8weballow',None);s('firewall.s8webblock',None)
                if d['remote'] and d['shield']:
                    a,m,_=endpoints()
                    need(a and ip.IPv4Address(a).is_private,'仅允许在私有上级网络中启用网页管理')
                    self.section('firewall.s8weballow','rule',name='MINIAI Management',src='wan',proto='tcp',dest_port='80 443',src_ip=str(ip.IPv4Interface(a+'/'+m).network),target='ACCEPT',family='ipv4')
                if not d['remote']:
                    self.section('firewall.s8webblock','rule',name='MINIAI Block HTTP',src='wan',proto='tcp',dest_port='80 443',target='REJECT')
            if old['isolate']!=d['isolate']:
                need(not self.wifi_issue,self.wifi_issue)
                need(not orig['ap']['guest'] or d['isolate'],'访客模式需要保持设备隔离')
                s('wireless.default_radio0.isolate',d['isolate'])
            if old['redirects']!=d['redirects']:
                need(len(d['redirects'])<=32,'最多设置 32 条端口转发')
                seen=set()
                for key in self.db:
                    if re.fullmatch(r'firewall\.s8p[0-9a-f]{12}',key):s(key,None)
                for rule in d['redirects']:
                    shape(rule,dict(proto='',ip='',port=0,inside=0))
                    a=host(rule['ip']);p=integer(rule['port'],1024,65535);proto=rule['proto'].lower()
                    need(proto in ('tcp','udp') and (proto,p) not in seen and p not in (8080,8443) and usable(a,l.network) and a!=l.ip,'请检查目标地址、管理端口或重复转发规则')
                    seen.add((proto,p))
                    for k,v in self.db.items():
                        if v==['redirect'] and not k.startswith('firewall.s8p'):
                            need(str(p)!=g(k+'.src_dport'),'外部端口已被其他规则使用')
                    key='firewall.s8p'+hashlib.sha256(packed(rule)).hexdigest()[:12]
                    self.section(key,'redirect',name='MINIAI '+str(p),src='wan',dest='lan',src_dport=p,dest_ip=str(a),dest_port=integer(rule['inside'],1,65535),proto=proto,family='ipv4',target='DNAT')
        elif page=='advanced':
            if d['mtu']!=old['mtu']:s('network.wan.mtu' if orig['wan']['mode']=='pppoe' else self.wandev+'.mtu',integer(d['mtu'],1280,1492 if orig['wan']['mode']=='pppoe' else 1500))
            if d['ipv6']!=old['ipv6']:
                need(g('network.wan6.proto')=='dhcpv6','未配置 IPv6 上网口')
                s('network.wan6.disabled',not d['ipv6']);s('network.wan6.auto',d['ipv6'])
            if d['upnp']!=old['upnp']:
                need(g('upnpd.config.internal_iface')=='lan' and g('upnpd.config.secure_mode')=='1','需先启用安全的本地端口映射模式')
                need(not d['upnp'] or orig['ap']['auth']!='none' or not orig['ap']['enabled'],'请先为无线网络设置密码')
                if d['upnp'] and not g('upnpd.config.uuid'):s('upnpd.config.uuid',P('/proc/sys/kernel/random/uuid').read_text().strip())
                s('upnpd.config.enabled',d['upnp'])
        elif page=='clients':
            shape(d,dict(mac='',ip='',name='',blocked=False,limit=0,clear=False))
            m=d['mac'];need(mac_ok(m))
            key='s8c'+m.replace(':','')
            k='firewall.'+key
            s(k,None);s('dhcp.'+key,None)
            if d['clear']:
                need(m in self.clients)
                self.clients.pop(m)
            else:
                a=host(d['ip']);found=devices().get(m)
                need((found and found[0]==d['ip']) or self.clients.get(m,{}).get('ip')==d['ip'],'设备已离线或地址已更换，请刷新')
                need(usable(a,l.network) and a!=l.ip and string(d['name'],1,64).strip(),'设备名称或地址无效')
                integer(d['limit'],0,10000)
                if d['blocked']:self.section(k,'rule',name='MINIAI block',src='lan',dest='wan',src_mac=m,proto='all',target='REJECT')
                if d['limit']:
                    need(g('firewall.@defaults[0].flow_offloading','0')=='0','请先关闭流量分载')
                    for t,v in self.db.items():
                        if v==['host'] and t!='dhcp.'+key:need(g(t+'.ip')!=str(a) and m not in g(t+'.mac').lower(),'已有固定地址冲突')
                    self.section('dhcp.'+key,'host',mac=m,ip=str(a))
                self.clients[m]={k:d[k] for k in ('name','ip','blocked','limit')}
    def guest(self,on):
        self.set('wireless.default_radio0.network','s8guest' if on else 'lan')
        self.set('wireless.default_radio0.isolate',True)
        if on:
            self.section('network.s8guest','interface',proto='static',ipaddr='192.168.233.1',netmask='255.255.255.0')
            self.section('dhcp.s8guest','dhcp',interface='s8guest',start=20,limit=150,leasetime='2h',dhcpv4='server')
            self.section('firewall.s8guest','zone',name='s8guest',network='s8guest',input='REJECT',output='ACCEPT',forward='REJECT')
            for name,port,proto in [('dns',53,'tcp udp'),('dhcp',67,'udp')]:
                self.section('firewall.s8g'+name,'rule',name='Guest '+name,src='s8guest',dest_port=port,proto=proto,target='ACCEPT',family='ipv4')
            self.section('firewall.s8gprivate','rule',name='Guest private',src='s8guest',dest='wan',dest_ip='10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10',family='ipv4',proto='all',target='REJECT')
            self.section('firewall.s8gwan','rule',name='Guest outbound',src='s8guest',dest='wan',proto='all',family='ipv4',target='ACCEPT')
        else:
            for k in ('network.s8guest','dhcp.s8guest','firewall.s8guest','firewall.s8gdns','firewall.s8gdhcp','firewall.s8gprivate','firewall.s8gwan'):self.set(k,None)
    def build(self):
        if self.lines:
            self.uci('batch',data=('\n'.join(self.lines)+'\n').encode())
            self.uci('commit')
            self.lines=[]
            self.read()
        out=copy.deepcopy(self.source)
        for k in PACKS:
            v=(self.base/'db'/k).read_bytes()
            if v!=(raw(out[k]) or b''):
                out[k]=[base64.b64encode(v).decode(),0o600 if k in ('wireless','network') else out[k][1]]
        if self.clients!=json.loads(raw(out['clients']) or b'{}'):
            out['clients']=[base64.b64encode(packed(self.clients)).decode(),0o600] if self.clients else None
            rules=[]
            for m,c in self.clients.items():
                if c['limit']:
                    rules.append('  oifname "br-lan" ip daddr %s limit rate over %d kbytes/second burst 128 kbytes counter drop'%(host(c['ip']),integer(c['limit'],1,10000)*122))
            b=('chain s800_download {\n  type filter hook forward priority -5; policy accept;\n'+'\n'.join(rules)+'\n}\n').encode()
            out['limit']=[base64.b64encode(b).decode(),0o600] if rules else None
        need(out!=self.source,'没有需要保存的更改')
        return out


@contextlib.contextmanager
def lock():
    with (TMP/'lock').open('ab') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield
@contextlib.contextmanager
def config(source):
    with tempfile.TemporaryDirectory(dir=TMP) as d:yield Config(source,P(d))
def stamp():return time.clock_gettime(time.CLOCK_BOOTTIME)
def saved(p):return json.loads(p.read_bytes())
def write(p,x):put(p,packed(x))
def restore_files(j,old):
    for k in j['changed']:
        p=PATHS[k];v=j['old' if old else 'new'][k]
        if current()[k]!=v:put(p,raw(v),v[1] if v else 0o600)
def reload(keys):
    if set(keys)&{'firewall','limit'}:cmd('/sbin/fw4','check')
    if 'wireless' in keys:
        cycle_radio()
    elif 'network' in keys:
        cmd('/bin/ubus','call','network','reload',timeout=8)
        ensure_lan()
        phys=trycmd('/sbin/uci','-q','get','network.@device[0].name').strip()
        mtu=trycmd('/sbin/uci','-q','get','network.@device[0].mtu').strip() or '1500'
        if phys=='eth0' and mtu.isdigit() and 1280<=int(mtu)<=1500 and P('/sys/class/net/eth0/mtu').read_text().strip()!=mtu:
            cmd('/sbin/ip','link','set','dev','eth0','mtu',mtu)
    if set(keys)&{'dhcp','network'}:
        cmd('/etc/init.d/dnsmasq','reload',timeout=8)
        cmd('/etc/init.d/odhcpd','reload')
    if set(keys)&{'firewall','limit','network'}:cmd('/etc/init.d/firewall','reload',timeout=10)
    if set(keys)&{'upnpd','firewall','limit'}:cmd('/etc/init.d/miniupnpd','restart',timeout=8)
def cycle_radio():
    # On this single-radio board a band change via reload may orphan br-lan.
    cmd('/sbin/wifi','down','radio0',timeout=10)
    time.sleep(.9)
    cmd('/sbin/wifi','up','radio0',timeout=10)
    time.sleep(1.1)
    ensure_lan()
def ensure_lan():
    for i in range(4):
        if 'inet ' in trycmd('/sbin/ip','-4','addr','show','dev','br-lan'):return True
        trycmd('/bin/ubus','call','network.interface.lan','up')
        time.sleep(.55)
    return 'inet ' in trycmd('/sbin/ip','-4','addr','show','dev','br-lan')
def probe(target=None):
    a,m,r=endpoints()
    wired=bool(a and 'default ' in trycmd('/sbin/ip','-4','route','show','default'))
    gw=bool(r and trycmd('/bin/ping','-c','1','-W','1',str(host(r)),timeout=2))
    dns=bool(wired and 'Name:' in trycmd('/usr/bin/nslookup','openwrt.org',timeout=3))
    test=False
    if dns:
        try:
            with socket.create_connection(('openwrt.org',443),timeout=2):test=True
        except OSError:pass
    p={'route':wired,'gateway':gw,'dns':dns,'external':test}
    if target:
        lan=target['lan'];radio=target['ap']
        p['lan']=('inet '+lan['ip']+'/') in trycmd('/sbin/ip','-4','addr','show','dev','br-lan')
        p['ap']='hostapd.phy0-ap0' in trycmd('/bin/ubus','list','hostapd.*')
        if p['ap'] and radio['enabled']:
            try:
                radio_state=json.loads(cmd('/bin/ubus','call','iwinfo','info','{"device":"phy0-ap0"}'))
                p['ap']=(radio_state.get('mode')=='Master' and radio_state.get('ssid')==radio['ssid'] and
                  (radio['channel']=='auto' or str(radio_state.get('channel'))==radio['channel']) and
                  radio_state.get('encryption',{}).get('enabled')==(radio['auth']!='none'))
            except Exception:p['ap']=False
        elif not radio['enabled']:p['ap']=not p['ap']
        if radio['guest']:p['guest']=bool(trycmd('/bin/ubus','call','network.interface.s8guest','status')) and '192.168.233.1/' in trycmd('/sbin/ip','-4','addr')
        p['dhcp']=not lan['dhcp'] or bool(trycmd('/bin/pidof','dnsmasq').strip())
        if target['wan']['mode']!='pppoe':
            p['mtu']=P('/sys/class/net/eth0/mtu').read_text().strip()==str(target['advanced']['mtu'])
        if target['wan']['mode']=='static':p['address']=target['wan']['ip']==a and target['wan']['gw']==r
        if target['wan']['mode']=='pppoe':p['pppoe']=running().get('proto')=='pppoe' and wired
        if target['advanced']['upnp']:p['upnp']=bool(trycmd('/bin/pidof','miniupnpd').strip())
    return p
def legacy(j):
    return j['boot']!=P('/proc/sys/kernel/random/boot_id').read_text().strip()
def finish(j,kind,reason):
    write(RESULT,dict(id=j['id'],state=kind,reason=reason,stamp=stamp()))
    put(JOURNAL,None)
    PULSE.unlink(missing_ok=True)
def revert(j,reason,boot=False):
    write(RESULT,dict(id=j['id'],state='restoring',reason=reason,stamp=stamp()))
    restore_files(j,True)
    need(all(current()[k]==j['old'][k] for k in j['changed']),'恢复文件校验失败')
    if not boot:
        reload(j['changed'])
        if set(j['changed'])&{'network','wireless','dhcp','upnpd','firewall','limit'}:
            with config(j['old']) as cfg:expected=cfg.state()
            verified=False;check_started=stamp()
            for attempt in range(42):
                ensure_lan()
                current_state=probe(expected)
                missing=[k for k,ok in current_state.items() if not ok and j.get('before',{}).get(k,True)]
                if not missing:
                    verified=True;break
                if 'route' in missing and attempt in (2,22):trycmd('/bin/ubus','call','network.interface.wan','up')
                if ('ap' in missing or 'lan' in missing) and 'wireless' in j['changed'] and attempt==2:cycle_radio()
                if attempt>=5 and ('route' not in missing or stamp()-check_started>=37):break
                time.sleep(.85)
            if not verified:reason+='。原配置已恢复，部分网络服务暂未连通，请检查网络诊断'
    finish(j,'reverted',reason)
def health(j):
    return saved(RESULT) if RESULT.exists() and saved(RESULT).get('id')==j['id'] else {}
def prepare(source,request):
    need(not JOURNAL.exists(),'正在试用其他设置')
    no_external()
    need(request['rev']==digest(source),'配置已在别处更新，请刷新后重试')
    page=request['page']
    if page=='restore':
        need(POINT.is_file() and digest(saved(POINT)['cfg'])==request['data'],'还原点已变化，请刷新')
        target=saved(POINT)['cfg']
        need(target!=source,'已经是还原点中的配置')
        with config(source) as db:need(not db.readonly,db.readonly)
        with config(target) as db:
            need(not db.readonly,db.readonly)
            ui=db.state()
    else:
        with config(source) as db:
            db.edit(page,request['data'],request.get('pass',''))
            target=db.build()
            ui=db.state()
    return dict(old=source,new=target,changed=[k for k in PATHS if source[k]!=target[k]],page=page,
        id=token(),target=ui)
def begin(j):
    need((TMP/'guardian').is_file() and 0<=time.time()-(TMP/'guardian').stat().st_mtime<7,'保护进程刚完成恢复或暂未就绪，请稍后重试')
    need(not JOURNAL.exists(),'另一项修改正在进行')
    before=probe()
    no_external()
    need(not JOURNAL.exists() and current()==j['old'],'配置已更新，请重试')
    j.update(before=before,boot=P('/proc/sys/kernel/random/boot_id').read_text().strip(),start=stamp(),deadline=stamp()+60)
    write(PULSE,dict(id=j['id'],at=stamp()))
    write(RESULT,dict(id=j['id'],state='testing',reason='正在应用配置',stamp=stamp()))
    write(JOURNAL,j)
    try:
        restore_files(j,False);reload(j['changed']);fit_station_id(j)
        need(current()==j['new'],'实机配置与提交不一致')
        write(PULSE,dict(id=j['id'],at=stamp()))
        return status(j['id'])
    except Exception:
        revert(j,'服务拒绝新配置')
        raise ValueError('新配置启动失败，已恢复原配置')
def status(tx):
    if JOURNAL.exists():
        j=saved(JOURNAL)
        need(tx==j['id'],'试用编号已变更')
        r=health(j)
        r.update(left=max(0,int(j['deadline']-stamp())),state=r.get('state','testing'))
        return r
    r=saved(RESULT) if RESULT.exists() else {}
    need(r.get('id')==tx,'试用已结束，请刷新')
    return r
def resolve(tx,verb):
    if not JOURNAL.exists():return status(tx)
    j=saved(JOURNAL)
    need(tx==j['id'],'试用编号无效')
    if verb=='cancel':revert(j,'已撤销更改')
    elif verb=='confirm':
        r=health(j)
        need(r.get('state')=='ready' and stamp()-r['stamp']<7,'正在检查网络，请稍候')
        no_external()
        need(current()==j['new'],'外部更改冲突，无法保留')
        ok,_=evaluate(j)
        if ok and stamp()<j['deadline'] and stamp()-saved(PULSE)['at']<12:finish(j,'kept','已保留新设置')
        else:revert(j,'网络检查未通过或确认超时')
    elif verb=='poll':
        if stamp()<j['deadline']:write(PULSE,dict(id=tx,at=stamp()))
    else:raise ValueError('未知操作')
    return status(tx)
def evaluate(j):
    if 'wireless' in j['changed']:ensure_lan()
    live=probe(j['target'])
    keys={'mtu':'上网口 MTU','lan':'局域网','ap':'无线热点','guest':'访客热点','dhcp':'地址分配','address':'上网口地址','pppoe':'拨号','upnp':'自动端口映射',
          'route':'上网连接','gateway':'上级网关','dns':'域名解析','external':'外网连接'}
    for k,title in keys.items():
        if k not in live or live[k]:continue
        if k in j['before'] and not j['before'][k] and not (k=='route' and j['page']=='wan'):continue
        if k=='gateway' and live['external'] and j['page']=='wan' and j['target']['wan']['mode']=='pppoe':continue
        return False,title+'未恢复'
    return True,'网络检查通过，请确认可以正常使用'
def guard_once():
    with lock():
        if not JOURNAL.exists():return
        j=saved(JOURNAL)
        reason=None
        if legacy(j):reason='设备重启'
        elif stamp()>=j['deadline']:reason='60 秒未确认'
        elif not PULSE.exists() or saved(PULSE)['id']!=j['id'] or stamp()-saved(PULSE)['at']>=12:reason='设置窗口已关闭或失去响应'
        elif health(j).get('state')=='restoring':reason='继续恢复原配置'
        elif current()!=j['new']:reason='检测到配置冲突'
        if reason:revert(j,reason);return
        prev=health(j)
    ok,info=evaluate(j)
    with lock():
        if not JOURNAL.exists() or saved(JOURNAL)['id']!=j['id']:return
        n=1+prev.get('good',0) if ok else 0
        bad=1+prev.get('bad',0) if not ok else 0
        age=stamp()-j['start']
        if stamp()>=j['deadline']:revert(j,'确认超时');return
        grace=36 if j['page'] in ('station','tunnel') else 46 if j['target']['wan']['mode'] in ('dhcp','pppoe') and 'network' in j['changed'] and (j['page'] in ('advanced','wan','restore')) else 15
        if bad>=3 and age>=grace:revert(j,info);return
        ready=n>=2 and age>=4
        write(RESULT,dict(id=j['id'],state='ready' if ready else 'testing',good=n,bad=bad,
                reason=info if ready or not ok else '正在复核连接',stamp=stamp()))
def guardian():
    while True:
        (TMP/'guardian').touch()
        if JOURNAL.exists():
            try:
                guard_once()
                (TMP/'guardian').touch()
            except Exception as e:
                print('network recovery retry',type(e).__name__,flush=True)
                with lock():
                    if JOURNAL.exists():revert(saved(JOURNAL),'检查服务异常')
        time.sleep(1.35)
def overview():
    data=current()
    with config(data) as c:state=c.state()
    point=saved(POINT) if POINT.exists() else None
    result=saved(RESULT) if RESULT.exists() else {}
    return dict(cfg=state,readonly=c.readonly,wifi_issue=c.wifi_issue,rev=digest(data),devices=devices(),pending=JOURNAL.exists(),
        backup=dict(time=point['time'],rev=digest(point['cfg'])) if point else None,
        last=result.get('reason','') if result.get('state') in ('kept','reverted') and stamp()-result['stamp']<300 else '')
class Service:
    def __init__(self):self.pending=None;self.owner=None
    def handle(self,who,q):
        need(who and type(q) is dict,'仅允许本机设置窗口管理网络')
        op=q['op']
        if op=='poll' and who==self.owner and RESULT.exists():
            r=saved(RESULT)
            if r.get('id')==q.get('id') and r.get('state')=='restoring':
                return dict(r,left=0)
        with lock():
            if op=='read':return overview()
            if op=='plan':
                j=prepare(current(),q)
                self.pending=(who,j,stamp())
                return dict(id=j['id'],changed=j['changed'])
            if op=='point':
                no_external();a=current()
                need(not JOURNAL.exists() and digest(a)==q['rev'],'配置已更新或试用未完成')
                write(POINT,dict(cfg=a,time=time.strftime('%Y-%m-%d %H:%M',time.gmtime(time.time()+28800))))
                return dict(saved=True)
            if op=='apply':
                need(self.pending,'请重新确认')
                pid,j,when=self.pending
                need(who==pid and j['id']==q['id'] and .25<=stamp()-when<120,'确认已失效，请重新操作')
                self.pending=None;self.owner=who
                return begin(j)
            need(self.owner==who and op in ('poll','confirm','cancel'),'需要从原设置窗口确认')
            return resolve(q['id'],op)
def session_guard(auth):
    active=stamp=None
    def check(*peer):
        nonlocal active,stamp
        props=auth.lstat()
        need(auth.resolve()==auth and stat.S_ISREG(props.st_mode) and props.st_uid==0 and not props.st_mode&0o022)
        identity=(props.st_dev,props.st_ino,props.st_ctime_ns,props.st_size)
        if stamp!=identity:
            verifier=runpy.run_path(str(auth))['same_desktop']
            again=auth.lstat()
            need((again.st_dev,again.st_ino,again.st_ctime_ns,again.st_size)==identity)
            active,stamp=verifier,identity
        return active(*peer)
    return check

def run():
    check=session_guard(ROOT/'opt/s800-desktop-v11/powerd.py')
    svc=Service()
    sock=PUBLIC/'control.sock'
    sock.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.bind(str(sock));os.chown(sock,0,UID);os.chmod(sock,0o660);s.listen(8);s.settimeout(4)
        while True:
            if svc.pending and stamp()-svc.pending[2]>120:svc.pending=None
            try:c,_=s.accept()
            except socket.timeout:continue
            with c:
                c.settimeout(2)
                try:
                    who=check(*struct.unpack('3i',c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12)))
                    need(who,'仅允许本机设置窗口管理网络')
                    msg=c.makefile('rb').readline(24577)
                    need(len(msg)<24577 and msg.endswith(b'\n'))
                    reply={'ok':svc.handle(who,json.loads(msg))}
                except ValueError as exc:reply={'error':str(exc) if type(exc) is ValueError and re.fullmatch('[^\\x00-\\x1f]{1,85}',str(exc)) and any('\u4e00'<=k<='\u9fff' for k in str(exc)) else '配置格式不正确'}
                except Exception as e:
                    print('network request failure',type(e).__name__,flush=True)
                    reply={'error':'未能完成网络操作，请稍后刷新'}
                try:c.sendall(packed(reply)+b'\n')
                except OSError:pass
def init():
    need(__debug__ and os.getuid()==0 and P('/tmp/sysinfo/board_name').read_text().strip()=='friendlyelec,nanopi-m6')
    os.umask(0o077)
    safe_dir(VAULT);safe_dir(TMP)
    with lock():
        if not (TMP/'salt').exists():put(TMP/'salt',os.urandom(32))
"""Additional narrow operations on the trusted side of the MINIAI socket."""
_base_edit=Config.edit
_base_state=Config.state
_handle=Service.handle
_evaluate=evaluate
def state25(self):
    g=self.get
    profile=_base_state(self)
    clients={}
    for k,v in self.db.items():
        if not re.fullmatch(r'(dhcp\.s8h|firewall\.s8t)[0-9a-f]{12}',k):continue
        m=g(k+('.mac' if k.startswith('dhcp.') else '.src_mac')).lower()
        if mac_ok(m):clients.setdefault(m,{}).update(ip=g('dhcp.s8h'+m.replace(':','')+'.ip'),start=g('firewall.s8t'+m.replace(':','')+'.start_time')[:5],end=g('firewall.s8t'+m.replace(':','')+'.stop_time')[:5])
    profile['policies']=clients
    profile['station']=dict(saved=g('wireless.s8station.ssid'),auth=g('wireless.s8station.encryption'),enabled=bool(g('wireless.s8station') and g('wireless.s8station.disabled')!='1'))
    profile['tunnel']=dict(on=bool(g('network.s8wg')),endpoint=g('network.s8peer.endpoint_host'),route=g('network.s8peer.allowed_ips'))
    return profile
def zone_add(db,name,on):
    k=db.zone+'.network'
    a=glist=db.get(k).split()
    vals=[x for x in glist if x!=name]
    if on:vals.append(name)
    need('wan' in vals and all(re.fullmatch('[A-Za-z0-9_.-]+',x) for x in vals))
    if vals==a:return
    db.set(k,None)
    for v in vals:db.lines.append('add_list '+k+'='+v)
def edit25(self,page,d,password=''):
    g=self.get;t=self.set
    need(not self.readonly,self.readonly)
    st=self.state()
    if page in ('station','ap'):need(not self.wifi_issue,self.wifi_issue)
    if page=='station':
        shape(d,dict(action='',ssid='',band='',auth=''))
        act=d['action'];saved=st['station']['saved']
        need(act in ('connect','stop','forget','resume'))
        if act=='connect':
            ssid=string(d['ssid'],1,32)
            need(d['band'] in ('2g','5g') and d['auth'] in ('psk2','sae','none'))
            if d['auth']!='none':string(password,8,63)
            else:need(password=='')
            need(not st['station']['enabled'] or g('wireless.s8station.backband'),'请检查当前无线配置')
            self.section('wireless.s8station','wifi-iface',device='radio0',network='s8wifi',mode='sta',encryption=d['auth'],ssid=ssid,
              key=password or None,backband=g('wireless.s8station.backband') if st['station']['enabled'] else g('wireless.radio0.band'),
              backchannel=g('wireless.s8station.backchannel') if st['station']['enabled'] else g('wireless.radio0.channel','auto'),
              backap=g('wireless.s8station.backap') if st['station']['enabled'] else checked_bool(st['ap']['enabled']),savedband=d['band'])
        else:need(bool(saved),'尚未保存 Wi-Fi')
        start=act in ('connect','resume')
        if start:
            if act=='resume':
                need(not st['station']['enabled'])
                t('wireless.s8station.backband',g('wireless.radio0.band'))
                t('wireless.s8station.backchannel',g('wireless.radio0.channel','auto'))
                t('wireless.s8station.backap',st['ap']['enabled'])
            t('wireless.radio0.disabled',False)
            t('wireless.default_radio0.disabled',True)
            t('wireless.s8station.disabled',False)
            t('wireless.radio0.band',d['band'] if act=='connect' else g('wireless.s8station.savedband'))
            t('wireless.radio0.channel','auto')
            t(self.bridge+'.bridge_empty',True)
            if g(self.bridge+'.ports')=='wlan0':t(self.bridge+'.ports',None)
            if g('wireless.radio0.band')!= (d['band'] if act=='connect' else g('wireless.s8station.savedband')):
                t('wireless.radio0.htmode','HT20' if (d['band'] if act=='connect' else g('wireless.s8station.savedband'))=='2g' else 'VHT80')
            # Keep this Wi-Fi radio's DHCP identity independent from the wired DUID.
            nic=P('/sys/class/net/wlan0/address')
            if not nic.exists():nic=P('/sys/class/net/phy0-sta0/address')
            if not nic.exists():nic=P('/sys/class/net/phy0-ap0/address')
            if not nic.exists():nic=P('/sys/class/ieee80211/phy0/macaddress')
            need(nic.exists(),'无线网卡未就绪，请刷新后重试')
            hw=nic.read_text().strip().lower()
            need(mac_ok(hw),'无法识别无线网卡')
            if (VAULT/'radio-address').is_file():
                primary,station=json.loads((VAULT/'radio-address').read_bytes())
                if primary==hw and mac_ok(station):hw=station
            self.section('network.s8wifi','interface',proto='dhcp',metric='50',peerdns=True,clientid='01'+hw.replace(':',''))
        else:
            if st['station']['enabled']:
                t('wireless.default_radio0.disabled',g('wireless.s8station.backap')!='1')
                t('wireless.radio0.band',g('wireless.s8station.backband','5g'))
                t('wireless.radio0.htmode','HT20' if g('wireless.s8station.backband')=='2g' else 'VHT80')
                t('wireless.radio0.channel',g('wireless.s8station.backchannel','auto'))
            t('wireless.s8station' if act=='forget' else 'wireless.s8station.disabled',None if act=='forget' else True)
            t('network.s8wifi',None)
        zone_add(self,'s8wifi',start)
    elif page=='policies':
        shape(d,dict(mac='',ip='',start='',end=''))
        m=d['mac'].lower()
        need(mac_ok(m),'请填写单播 MAC 地址')
        suffix=m.replace(':','')
        k='dhcp.s8h'+suffix;f='firewall.s8t'+suffix
        if d['ip']:
            local=interface(st['lan']['ip'],st['lan']['mask'])
            addr=host(d['ip'])
            need(usable(addr,local.network) and addr!=local.ip,'固定地址必须在局域网内并避开网关')
            need(all(a==m or v[0]!=str(addr) for a,v in devices().items()),'此地址已有其他设备使用')
            for key in self.db:
                if self.db[key]==['host'] and key.startswith('dhcp.') and key!=k:
                    need(g(key+'.ip')!=str(addr) and m not in g(key+'.mac').lower().split(),'地址或设备已有其他保留规则')
            self.section(k,'host',mac=m,ip=str(addr))
        else:t(k,None)
        if d['start'] or d['end']:
            a,b=d['start'],d['end']
            need(a!=b and all(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',x) for x in [a,b]),'请填写两个不同的时间，如 22:00 和 07:00')
            self.section(f,'rule',name='MINIAI-Schedule-'+suffix,src='lan',dest='wan',src_mac=m,proto='all',target='REJECT',start_time=a+':00',stop_time=b+':00',utc_time=False)
        else:t(f,None)
    elif page=='tunnel':
        shape(d,dict(on=False,address='',peer='',endpoint='',port=0,route=''))
        if d['on']:
            for key in (d['peer'],password):need(len(base64.b64decode(string(key,44,44),validate=True))==32,'请检查 WireGuard 密钥')
            addr=ip.IPv4Interface(d['address']);route=ip.IPv4Network(d['route']);ep=host(d['endpoint'])
            need(addr.network.prefixlen==32 and addr.ip.is_private and not addr.ip.is_loopback and route.is_private and route.prefixlen>=16 and not route.is_loopback and ep not in route,'使用 /32 隧道地址和独立的远端私网段，保留默认上网路径')
            for name in ('lan','wan'):
                if st[name]['ip']:need(not route.overlaps(interface(st[name]['ip'],st[name]['mask']).network),'VPN 与已有网络冲突')
            self.section('network.s8wg','interface',proto='wireguard',private_key=password,nohostroute=True)
            t('network.s8wg.addresses',None);self.lines.append('add_list network.s8wg.addresses='+str(addr))
            self.section('network.s8peer','wireguard_s8wg',public_key=d['peer'],endpoint_host=str(ep),endpoint_port=integer(d['port'],1,65535),persistent_keepalive=25,route_allowed_ips=True)
            t('network.s8peer.allowed_ips',None);self.lines.append('add_list network.s8peer.allowed_ips='+str(route))
        else:t('network.s8peer',None);t('network.s8wg',None)
        zone_add(self,'s8wg',d['on'])
    else:
        need(page not in ('ap','advanced') or not st['station']['enabled'],'请先断开 Wi-Fi 上网，再调整热点或高级设置')
        _base_edit(self,page,d,password)
Config.edit=edit25
Config.state=state25
def wifi_status():
    try:
        x=json.loads(cmd('/bin/ubus','call','network.interface.s8wifi','status'))
        return x.get('l3_device',''),x['ipv4-address'][0]['address'],next(r['nexthop'] for r in x['route'] if r.get('target')=='0.0.0.0')
    except Exception:return '','',''
def evaluate(j):
    ok,why=_evaluate(j)
    if not ok:return ok,why
    if j['target'].get('station',{}).get('enabled'):
        dev,addr,gw=wifi_status()
        if not dev or not addr or not trycmd('/bin/ping','-c','1','-I',dev,'-W','1',gw):return False,'Wi-Fi 未取得地址或无法访问网关'
    if j['page']=='tunnel' and j['target']['tunnel']['on']:
        line=trycmd('/usr/bin/wg','show','s8wg','latest-handshakes').split()
        if len(line)!=2 or int(line[1])<time.time()-180:return False,'VPN 尚未握手'
    return True,why
def scan25():
    found={}
    names=[n for n in ('phy0-sta0','phy0-ap0','wlan0','wlan1') if P('/sys/class/net',n).exists()]
    if not names and P('/sys/class/ieee80211/phy0').exists():names=['phy0','radio0']
    need(names,'无线网卡暂未就绪，请稍后刷新')
    out=None
    for radio in names[:2]:
        try:
            response=json.loads(cmd('/bin/ubus','call','iwinfo','scan',json.dumps(dict(device=radio)),timeout=7))
            if isinstance(response.get('results'),list):
                out=response
                if out['results']:break
        except (OSError,ValueError,sp.SubprocessError):continue
    need(out is not None,'无线扫描暂不可用，请检查无线模块或稍后重试')
    for row in sorted(out.get('results',[]),key=lambda x:-x.get('signal',-100)):
        name=row.get('ssid','');enc=row.get('encryption') or {}
        if not name or not name.isprintable() or row.get('mode')!='Master':continue
        band='5g' if row.get('channel',0)>14 else '2g'
        auth='none' if not enc.get('enabled') else 'psk2' if 'psk' in enc.get('authentication',[]) and 2 in enc.get('wpa',[]) else 'sae' if 'sae' in enc.get('authentication',[]) else ''
        if auth:found.setdefault((name,band),dict(ssid=name,band=band,auth=auth,signal=int(row.get('signal',-100))))
    return list(found.values())[:48]
def counter25():
    rows=json.loads(cmd('/usr/sbin/nlbw','-c','json','-g','mac'))
    result={}
    for r in rows.get('data',[]):
        v=dict(zip(rows['columns'],r))
        m=v['mac'].lower()
        if mac_ok(m):result[m]=[int(v['rx_bytes']),int(v['tx_bytes'])]
    return result

def rootdesk(*command):
    for pid in trycmd('/bin/pidof','labwc').split():
        path=P('/proc')/pid
        if not (path/'exe').samefile(ROOT/'opt/m6-accel/session/bin/labwc'):continue
        if b'WLR_DRM_DEVICES=/dev/dri/card0' not in (path/'environ').read_bytes().split(b'\0'):continue
        return cmd(str(ROOT/'lib/ld-musl-aarch64.so.1'),'--library-path',str(ROOT/'lib')+':'+str(ROOT/'usr/lib'),str(ROOT/'bin/busybox'),'nsenter','-t',pid,'-m','-i','-p','-r','-w','--','/usr/bin/env','-i','PATH=/usr/sbin:/usr/bin:/bin:/sbin','HOME=/root','CUPS_SERVER=/run/cups/cups.sock',*command,timeout=36)
    raise ValueError('本机桌面尚未就绪')
"""Executed by the authenticated, local network settings broker."""
def ssh82(q):
    need(set(q) in ({'op'},{'op','enabled'}))
    paths=('/proc/net/tcp','/proc/net/tcp6')
    service='/etc/init.d/dropbear'
    def listening():
        for name in paths:
            path=P(name)
            if not path.exists():continue
            for line in path.read_text().splitlines()[1:]:
                fields=line.split()
                if len(fields)>3 and fields[1].endswith(':0016') and fields[3]=='0A':return True
        return False
    def running82():
        data=json.loads(cmd('/bin/ubus','call','service','list','{"name":"dropbear"}',timeout=3))
        return any(x.get('running') is True for x in data.get('dropbear',{}).get('instances',{}).values()) and listening()
    def status():
        output=trycmd('/sbin/ip','-o','-4','addr','show','scope','global')
        choices=[]
        for line in output.splitlines():
            fields=line.split()
            if len(fields)<4 or fields[2]!='inet':continue
            dev=fields[1].partition('@')[0]
            if dev!='eth0' and dev!='br-lan' and not re.fullmatch(r'phy[0-9]+-sta[0-9]+',dev):continue
            addr=ip.IPv4Interface(fields[3]).ip
            if any(addr in ip.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
                choices.append((dev=='br-lan',str(addr)))
        return dict(enabled=running82(),address=min(choices)[1] if choices else '')
    if 'enabled' not in q:return status()
    on=q['enabled']
    need(type(on) is bool)
    with lock():
        need(not JOURNAL.exists(),'请先完成网络设置')
        uci='/sbin/uci'
        need(not cmd(uci,'changes','dropbear').strip(),'SSH 配置正被修改')
        configfile=P('/etc/config/dropbear')
        need(configfile.resolve()==configfile and configfile.stat().st_uid==0)
        original=configfile.read_bytes()
        before=running82()
        def update_service(active):
            cmd(service,'start' if active else 'stop',timeout=16)
            for _ in range(35):
                if (running82() if active else not listening()):return
                time.sleep(.12)
            raise ValueError('SSH 服务未就绪')
        try:
            if on:
                need(status()['address'],'请连接局域网后再开启 SSH')
                cmd('/sbin/fw4','check',timeout=8)
                need('MINIAI SSH private' in cmd('/usr/sbin/nft','list','chain','inet','fw4','input_wan',timeout=4),'未加载 SSH 防火墙规则')
            cmd(uci,'set','dropbear.main.enable='+str(int(on)))
            cmd(uci,'commit','dropbear')
            update_service(on)
            result=status()
            need(result['enabled']==on)
            return result
        except Exception:
            trycmd(uci,'revert','dropbear.main.enable')
            put(configfile,original)
            if before!=running82() or (not before and listening()):update_service(before)
            raise

def handle25(self,who,q):
    need(who and type(q) is dict)
    op=q['op']

    if op=='ssh82':return ssh82(q)
    if op=='apps54':
        need(type(q.get('name')) is str and q['name'] in ('wechat', 'qq', 'wps', 'workbuddy', 'chatgpt', 'ding', 'feishu', 'wemeet', 'localsend', 'baidu', 'rustdesk', 'libreoffice', 'chromium', 'firefox', 'gimp', 'thunderbird', 'pinta', 'remmina', 'keepassxc', 'papers', 'pdfarranger', 'file-roller', 'simple-scan', 'drawing', 'gcolor3', 'gnome-font-viewer', 'gnome-calculator', 'baobab', 'geany', 'meld', 'gnome-mines', 'gnome-sudoku', 'gnome-2048', 'gnome-taquin'))
        need(q.get('verb') in ('add','del','repair','upgrade','refresh'))
        path=ROOT/'opt/s800-apps54'
        need(path.resolve()==path and path.stat().st_uid==0 and not path.stat().st_mode&0o022)
        for n,sha in {'catalog.py': '16c7a37937fc3cce4f1bcaea489a471ea7e9b60c6dfcf68eb56ae27c389143af', 'manager.py': '470eb49d8191bca28ce07c0b72519d7c71917a96a97f7d54f5860d79b3cb04bb'}.items():
            f=path/n
            need(f.is_file() and not f.is_symlink() and f.stat().st_uid==0 and not f.stat().st_mode&0o022)
            need(hashlib.sha256(f.read_bytes()).hexdigest()==sha)
        return json.loads(rootdesk('/usr/bin/python3','-IB','/opt/s800-apps54/manager.py',q['verb'],q['name']))
    if op=='scan':return scan25()
    if op=='traffic':return dict(totals=counter25(),clients=devices(),station=wifi_status()[1])
    if op=='sysinfo':
        alarm=P('/sys/class/rtc/rtc0/wakealarm')
        return dict(ntp=bool(trycmd('/bin/pidof','ntpd').strip()),alarm=alarm.read_text().strip() if alarm.exists() else None)
    if op=='pingtest':
        target=str(host(q['ip']))
        need(ip.ip_address(target).is_private)
        x=json.loads(cmd('/usr/bin/iperf3','-c',target,'-t','3','-b','100M','-J','--connect-timeout','2500',timeout=9))
        return round(x['end']['sum_received']['bits_per_second']/1e6,1)
    if op=='sharing':
        if 'on' in q:share25(q['on'])
        return dict(on=share_live(),ip=trycmd('/sbin/uci','-q','get','network.lan.ipaddr').strip().split('/')[0])
    if op=='catalog':
        need(q['name'] in ('drawing','gcolor3','gnome-font-viewer','gnome-calculator') and q['verb'] in ('add','del','upgrade'))
        return json.loads(rootdesk('/usr/bin/python3','-IB','/opt/s800-catalog/manage.py',q['verb'],q['name']))
    if op=='printadd':
        addr=host(q['ip']);need(addr.is_private,'仅支持局域网内的 IPP 打印机')
        name='MINIAI-'+str(addr).replace('.','-')
        # IPP Everywhere creates the queue using the printer's firmware default.
        # Query the newly generated driver, then set the supported local default.
        rootdesk('/usr/sbin/lpadmin','-U','root','-p',name,'-v','ipp://'+str(addr)+':631/ipp/print','-m','everywhere','-o','printer-is-shared=false','-E')
        def sizes():
            rows=rootdesk('/usr/bin/lpoptions','-p',name,'-l').splitlines()
            return next((r.split(':',1)[1].split() for r in rows if r.startswith(('PageSize/','PageSize:')) and ':' in r),[])
        choices=sizes()
        if 'A4' in choices or '*A4' in choices:
            rootdesk('/usr/sbin/lpadmin','-U','root','-p',name,'-o','PageSize=A4','-o','media-default=iso_a4_210x297mm')
            need('*A4' in sizes(),'未能设置 A4 纸型，请检查打印设置')
        return name
    if op=='clock':
        with lock():
            need(not JOURNAL.exists() and not cmd('/sbin/uci','changes','system').strip(),'请先完成正在进行的修改')
            cmd('/sbin/uci','set','system.ntp.enabled='+checked_bool(q['enabled']))
            cmd('/sbin/uci','commit','system')
            cmd('/etc/init.d/sysntpd','restart')
            return True
    if op=='alarm':
        p=P('/sys/class/rtc/rtc0/wakealarm')
        v=integer(q['minutes'],0,10080)
        need(not v or not p.read_text().strip(),'已有唤醒计划，请先取消')
        p.write_text('+'+str(v*60) if v else '0')
        return p.read_text().strip()
    if op=='repair':
        with lock():
            need(not JOURNAL.exists(),'请先完成网络试用')
            no_external()
            if not running().get('up'):trycmd('/bin/ubus','call','network.interface.wan','up')
            ensure_lan()
            if not probe()['dns']:cmd('/etc/init.d/dnsmasq','restart',timeout=10);time.sleep(1)
            return probe()
    return _handle(self,who,q)
Service.handle=handle25

def cycle_radio():
    cmd('/sbin/wifi','down','radio0',timeout=10)
    time.sleep(1)
    if trycmd('/sbin/uci','-q','get','wireless.s8station.mode').strip()!='sta' or trycmd('/sbin/uci','-q','get','wireless.s8station.disabled').strip()=='1':
        sta=P('/sys/class/net/phy0-sta0')
        if sta.exists() and not P('/sys/class/net/phy0-ap0').exists() and (sta/'device/driver').resolve().name=='rtl88x2ce':
            cmd('/sbin/ip','link','set','dev','phy0-sta0','down')
            cmd('/sbin/ip','link','set','dev','phy0-sta0','name','phy0-ap0')
    cmd('/sbin/wifi','up','radio0',timeout=10)
    time.sleep(1.5)
    ensure_lan()

SHARED=ROOT/'opt/MINIAI-Public'
EXPORT=P('/opt/s800-publish')
def share_mount():
    need(SHARED.resolve()==SHARED and SHARED.is_dir() and SHARED.stat().st_uid==1000)
    need(EXPORT.resolve()==EXPORT and EXPORT.is_dir())
    if not EXPORT.samefile(SHARED):
        need(EXPORT.stat().st_uid==0 and not any(EXPORT.iterdir()))
        cmd('/usr/bin/mount','--bind',str(SHARED),str(EXPORT))
    need(EXPORT.samefile(SHARED))
def share_live():
    return trycmd('/sbin/uci','-q','get','samba4.s800pub.path').strip()==str(EXPORT)
def share25(on):
    checked_bool(on)
    with lock():
        p=P('/etc/config/samba4')
        need(not JOURNAL.exists() and not cmd('/sbin/uci','changes','samba4').strip())
        need(not trycmd('/sbin/uci','-q','get','samba4.s800pub').strip() or share_live(),'发现已有共享，请先检查网络文件夹')
        if on==share_live():return on
        original=p.read_bytes()
        try:
            if on:
                cfg=P('/var/etc/smb.conf').read_text()
                need(re.search(r'(?m)^\s*interfaces\s*=\s*br-lan\s*$',cfg) and re.search(r'(?m)^\s*bind interfaces only\s*=\s*yes\s*$',cfg),'请先将共享服务限制在局域网')
                share_mount()
                rows=['set samba4.s800pub=sambashare']
                for k,v in dict(name='MINIAI',path=str(EXPORT),read_only='yes',guest_ok='yes',guest_only='yes',browseable='yes').items():
                    rows.append('set samba4.s800pub.'+k+'='+v)
            else:rows=['delete samba4.s800pub']
            cmd('/sbin/uci','batch',data=('\n'.join(rows+['commit samba4'])+'\n').encode())
            cmd('/etc/init.d/samba4','restart',timeout=12)
            time.sleep(.8)
            need(share_live()==on and ('[MINIAI]' in P('/var/etc/smb.conf').read_text())==on)
        except Exception:
            trycmd('/sbin/uci','revert','samba4')
            put(p,original)
            trycmd('/etc/init.d/samba4','restart',timeout=12)
            raise
        return on
_original_init=init
def init():
    _original_init()
    if sys.argv[-1]=='guard' and trycmd('/sbin/uci','-q','get','network.s8wifi.proto').strip()=='dhcp':
        import threading
        threading.Thread(target=retry_wifi_once_per_boot,daemon=True).start()
    if sys.argv[-1]=='serve' and share_live():
        try:share_mount()
        except Exception:print('MINIAI public folder unavailable',flush=True)

def retry_wifi_once_per_boot():
    # Some dual-port Realtek radios expose a different station MAC after netifd starts.
    # No scans or periodic retries on normal hotspot-only systems.
    if (TMP/'sta-checked').exists():return
    for delay in (31,32,40):
        time.sleep(delay)
        with lock():
            if JOURNAL.exists():return
            if trycmd('/sbin/uci','-q','get','network.s8wifi.proto').strip()!='dhcp':return
            if trycmd('/sbin/uci','-q','get','wireless.s8station.network').strip()!='s8wifi':return
            if trycmd('/sbin/uci','-q','changes','network').strip():return
            if wifi_status()[1]:
                (TMP/'sta-checked').touch();return
            a=P('/sys/class/net/wlan0/address');b=P('/sys/class/net/phy0-sta0/address')
            if not a.is_file() or not b.is_file() or (b.parent/'carrier').read_text().strip()!='1':continue
            base,mac=[p.read_text().strip() for p in (a,b)]
            if not mac_ok(base) or not mac_ok(mac):continue
            write(VAULT/'radio-address',[base,mac])
            ident='01'+mac.replace(':','')
            if trycmd('/sbin/uci','-q','get','network.s8wifi.clientid').strip()!=ident:
                cmd('/sbin/uci','set','network.s8wifi.clientid='+ident)
                cmd('/sbin/uci','commit','network')
                reconnect_station()
            else:
                trycmd('/bin/ubus','call','network.interface.s8wifi','down')
                trycmd('/bin/ubus','call','network.interface.s8wifi','up')
    (TMP/'sta-checked').touch()

def fit_station_id(j):
    """Check the actual port address only after the driver has created its station."""
    if j['page']!='station' or not j['target']['station']['enabled']:return
    physical=P('/sys/class/net/wlan0/address')
    station=P('/sys/class/net/phy0-sta0/address')
    if not physical.exists():return
    for _ in range(12):
        if station.exists() and (station.parent/'operstate').read_text().strip()=='up':break
        time.sleep(.3)
    if not station.exists():return
    addr,actual=[f.read_text().strip().lower() for f in (physical,station)]
    need(mac_ok(addr) and mac_ok(actual),'无线网卡地址异常')
    no_external()
    need(j['new']==current(),'网络配置已更新')
    write(VAULT/'radio-address',[addr,actual])
    with config(j['new']) as db:
        desired='01'+actual.replace(':','')
        if db.get('network.s8wifi.clientid')==desired:return
        db.set('network.s8wifi.clientid',desired)
        fixed=db.build()
    need([k for k in PATHS if j['new'][k]!=fixed[k]]==['network'])
    need(j['new']==current(),'网络配置已更新')
    j['new']=fixed
    if 'network' not in j['changed']:j['changed'].append('network')
    write(JOURNAL,j)
    restore_files(j,False)
    reconnect_station()

def reconnect_station():
    cmd('/bin/ubus','call','network','reload',timeout=8)
    time.sleep(.75)
    trycmd('/bin/ubus','call','network.interface.s8wifi','add_device','{"name":"phy0-sta0","link-ext":true}')
    trycmd('/bin/ubus','call','network.interface.s8wifi','up')

if __name__=='__main__':
    init()
    if sys.argv[1]=='recover':
        with lock():
            if JOURNAL.exists():revert(saved(JOURNAL),'重启前的改动未确认',True)
    elif sys.argv[1]=='serve':run()
    elif sys.argv[1]=='guard':guardian()
