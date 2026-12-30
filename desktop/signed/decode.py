#!/usr/bin/python3
"""One read-only input, no network, no desktop bus, no user profile.
Emit bounded bytes through the pipe. No viewer plugin, macro or URL is run."""
import sys,os,resource,subprocess as sp
from pathlib import Path

def stop(limit):
    resource.setrlimit(resource.RLIMIT_AS,(limit,limit))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))

def xml_text(z,name,capacity=2000000):
    from xml.parsers import expat
    try:info=z.getinfo(name)
    except KeyError:return ''
    if info.file_size>capacity or info.flag_bits&1:return ''
    p=expat.ParserCreate(namespace_separator='}')
    p.buffer_text=True
    out=[]
    def reject(*_):raise ValueError('entity')
    def open_element(tag,attrs):
        if tag.endswith('}tab'):out.append('\t')
        elif tag.endswith(('}br','}line-break')):out.append('\n')
    def close(tag):
        if tag.rsplit('}',1)[-1] in ('p','h','row','tr','si','table-row','table'):out.append('\n')
        elif tag.endswith(('}tc','}table-cell','}c')):out.append('  ')
    p.StartDoctypeDeclHandler=reject
    p.ExternalEntityRefHandler=reject
    p.EntityDeclHandler=reject
    p.StartElementHandler=open_element
    p.EndElementHandler=close
    p.CharacterDataHandler=out.append
    p.Parse(z.read(info),True)
    return ''.join(out)[:180000]

def clean(text):
    return '\n'.join(s.strip().replace('\x00','')[:2500] for s in text[:180000].splitlines()[:3500]).strip()

def xlsx(z):
    import xml.etree.ElementTree as ET
    def doc(name):
        try:info=z.getinfo(name)
        except KeyError:return None
        if info.file_size>3000000:raise ValueError('limit')
        data=z.read(info)
        if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():raise ValueError('entity')
        return ET.fromstring(data)
    shared=doc('xl/sharedStrings.xml')
    words=[''.join(t.text or '' for t in v.iter() if t.tag.endswith('}t')) for v in shared] if shared is not None else []
    result=[]
    for n in range(1,5):
        sheet=doc('xl/worksheets/sheet%d.xml'%n)
        if sheet is None:break
        result.append('工作表 %d\n'%n)
        for line in sheet.findall('.//{*}row')[:240]:
            cols=[]
            for c in line.findall('{*}c')[:20]:
                val=c.findtext('{*}v') or c.findtext('{*}is/{*}t') or ''
                if c.get('t')=='s' and val.isdigit() and len(val)<7 and int(val)<len(words):
                    val=words[int(val)]
                cols.append(val[:130])
            result.append('\t'.join(cols))
        result.append('')
    return '\n'.join(result)

def extract(ext):
    if ext in ('docx','pptx','xlsx','odt','ods','odp','zip'):
        from zipfile import ZipFile
        with ZipFile('/input') as z:
            if len(z.filelist)>8192:raise ValueError('limit')
            if ext=='zip':
                return '\n'.join('%s   ·   %.0f KB'%(f.filename[:128],f.file_size/1024)
                        for f in z.infolist()[:500] if not f.is_dir())
            if ext=='docx':return xml_text(z,'word/document.xml')
            if ext=='xlsx':return xlsx(z)
            if ext=='pptx':
                buf=[]
                for i in range(1,33):
                    name='ppt/slides/slide%d.xml'%i
                    if name not in z.namelist():break
                    buf.append('第 %d 页\n%s'%(i,xml_text(z,name,650000)[:4600]))
                return '\n\n'.join(buf)
            return xml_text(z,'content.xml',3600000)
    with open('/input','rb') as f:raw=f.read(300000)
    enc='utf-16' if raw[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig'
    if b'\0' in raw[:4096] and enc!='utf-16':raise ValueError('binary')
    try:text=raw.decode(enc)
    except UnicodeError:text=raw.decode('gb18030','replace')
    if ext=='rtf':
        import re
        text=re.sub(r'\\[a-zA-Z]+(-?\d+)?[ ]?|[{}]','',text.replace(r'\par','\n'))
    return text[:160000]

def media(tool,options):
    path='/media/'+tool
    os.execv('/lib/ld-musl-aarch64.so.1',['ld-musl-aarch64.so.1','--library-path','/media:/lib:/usr/lib',path,*options])

def main(mode,ext,size,page):
    assert os.getuid()!=0 and os.environ.get('S800_READER')=='1'
    rgb=mode.startswith('rgb-')
    if rgb:mode=mode[4:]
    stop((830 if mode in ('play','video','image') else 560)*1024*1024)
    resource.setrlimit(resource.RLIMIT_CPU,(125 if mode=='play' else 5,150 if mode=='play' else 6))
    size=max(64,min(int(size),2450))
    page=max(1,min(int(page),9999))
    if mode in ('text','sheet'):
        text=clean(extract(ext))
        if not text:raise ValueError('no text')
        if mode=='text':sys.stdout.buffer.write(text.encode('utf8')[:520000]);return
        data=sp.run(['/media/sheet',ext.upper()],input=text[:980].encode('utf8'),timeout=2,check=True,stdout=sp.PIPE)
        sys.stdout.buffer.write(data.stdout);return
    if mode=='pages':media('pdfinfo',['-f','1','-l','1','/input'])
    if mode=='pdf':
        media('pdftoppm',['-q','-r','110','-scale-to',str(size),'-singlefile','-f',str(page),'-l',str(page)]+([] if rgb else ['-png'])+['/input'])
    if mode=='duration':
        media('ffprobe',['-v','error','-protocol_whitelist','file','-of','csv=p=0','-show_entries','format=duration','/input'])
    if mode in ('image','video','play'):
        # Only a local demuxer can open the one bound file. Disallow playlists,
        # attachments, network protocols and concat sources.
        formats=('mov,mp4,m4a,3gp,3g2,mj2,avi,matroska,webm,mpeg,mpegts,flv,ogg,asf,hevc,h264,ivf,'
                 'png_pipe,jpeg_pipe,webp_pipe,tiff_pipe,bmp_pipe,gif,image2,image2pipe,avif,apng,qoi_pipe')
        opts=['-nostdin','-v','error','-protocol_whitelist','file','-format_whitelist',formats,'-max_alloc','170000000',
              '-probesize','5000000','-analyzeduration','2000000','-threads','2','-filter_threads','1']
        if mode=='play' and page>1:opts+=['-ss',str(page-1)]
        opts+=['-i','/input','-map','0:v:0','-an','-sn','-dn','-threads','1']
        if mode=='play':
            # Downsample in the child and stream only a screen-sized silent preview.
            h=(size*9//16)//2*2
            vf='fps=24,scale=%d:%d:force_original_aspect_ratio=decrease:flags=bilinear,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=0x101421'%(size,h,size,h)
            opts+=['-vf',vf,'-pix_fmt','rgb24','-f','rawvideo','pipe:1']
        else:
            vf="scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease:flags=bilinear"%(size,size)
            opts+=['-frames:v','1','-vf',vf]
            if rgb:opts+=['-pix_fmt','rgb24','-c:v','ppm']
            else:opts+=['-compression_level','1','-c:v','png']
            opts+=['-f','image2pipe','pipe:1']
        media('ffmpeg',opts)
    raise ValueError('unsupported')

if __name__=='__main__':
    try:main(*sys.argv[1:])
    except Exception:sys.exit(3)
