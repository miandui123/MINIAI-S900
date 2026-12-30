"""Create a local DOCX using installed font families. Only on explicit request."""
from pathlib import Path
from io import BytesIO
import os
import stat
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile
from lxml import etree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
FAMILIES = {
    'Noto Serif CJK SC': ('宋体','宋体-简','新宋体','华文宋体','SimSun','NSimSun','STSong'),
    'Noto Sans CJK SC': ('黑体','微软雅黑','等线','等线 Light','SimHei','Microsoft YaHei','DengXian','DengXian Light'),
    'Liberation Serif': ('Times New Roman',),
    'Liberation Sans': ('Arial',),
    'Liberation Mono': ('Courier New','Courier'),
    'Carlito': ('Calibri',),
    'Caladea': ('Cambria',),
    'AR PL UKai CN': ('楷体','楷体_GB2312','KaiTi'),
    'FandolFang': ('仿宋','仿宋_GB2312','FangSong'),
    'Noto Serif CJK JP': ('ＭＳ 明朝','MS Mincho'),
    'Noto Sans CJK JP': ('ＭＳ ゴシック','MS Gothic'),
}
CJK = {'Noto Serif CJK SC':'Liberation Serif','Noto Sans CJK SC':'Liberation Sans'}
LIMIT = 32*1024*1024


def mapping(installed):
    available={s.casefold() for s in installed}
    return {alias.casefold():dest for dest,names in FAMILIES.items()
            if dest.casefold() in available for alias in names if alias.casefold() not in available}


def xml(data):
    if len(data)>8*1024*1024:raise ValueError()
    root=ET.fromstring(data,parser=ET.XMLParser(no_network=True,resolve_entities=False,load_dtd=False))
    if root.getroottree().docinfo.doctype:raise ValueError()
    return root


def simple_text(src):
    # Restrict the Latin default for empty complex-script slots to documents
    # containing only Latin, CJK and common punctuation. Preserve script choices
    # in other documents, including headers, notes, annotations and fields.
    import re
    outside=re.compile('[^\u0000-\u02ff\u2000-\u206f\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]')
    for name in src.namelist():
        if not name.startswith('word/') or not name.endswith('.xml'):continue
        if name.startswith(('word/theme/','word/styles','word/fontTable','word/settings','word/numbering')):continue
        for n in xml(src.read(name)).iter():
            if n.tag in (W+'rtl',W+'bidi',W+'cs'):return False
            if n.tag in (W+'t',A+'t',W+'delText',W+'instrText') and outside.search(n.text or ''):
                return False
    return True


def theme_fonts(src,names,available):
    # Only materialize references to a missing family that has a real local match.
    # Reading the theme first also handles styles stored before it in the ZIP.
    if 'word/theme/theme1.xml' not in src.namelist():return {}
    scheme=xml(src.read('word/theme/theme1.xml')).find('.//'+A+'fontScheme')
    if scheme is None:return {}
    lang=''
    if 'word/settings.xml' in src.namelist():
        pref=xml(src.read('word/settings.xml')).find(W+'themeFontLang')
        if pref is not None:lang=pref.get(W+'eastAsia','')
    langs={n.get(W+'eastAsia') for n in xml(src.read('word/document.xml')).iter(W+'lang') if n.get(W+'eastAsia')}
    # A Chinese document saved from a Japanese Word starter may still have
    # ja-JP in the theme. Respect actual run language when it is unambiguous.
    if len(langs)==1:lang=next(iter(langs))
    script={'zh-cn':'Hans','zh-hans':'Hans','zh-sg':'Hans','zh-tw':'Hant','zh-hk':'Hant',
            'zh-hant':'Hant','ja-jp':'Jpan','ko-kr':'Hang'}.get(lang.lower())
    result={}
    plain=None
    for kind in ('minor','major'):
        group=scheme.find(A+kind+'Font')
        if group is None:continue
        def face(key):
            n=group.find(A+key)
            return n.get('typeface','') if n is not None else ''
        latin=face('latin')
        east=face('ea')
        if not east and script:
            east=next((f.get('typeface','') for f in group.findall(A+'font') if f.get('script')==script),'')
        for suffix,old in [('HAnsi',latin),('Ascii',latin),('EastAsia',east),('Bidi',face('cs'))]:
            replacement=names.get(old.casefold())
            if suffix=='Bidi' and not old and latin.casefold() in names:
                if plain is None:plain=simple_text(src)
                if plain:
                    old=latin
                    replacement=names[latin.casefold()]
            if replacement in available:result[kind+suffix]=(old,replacement)
    return result


def apply_theme(node,theme,used):
    changed=False
    for attr in ('ascii','hAnsi','eastAsia','cs'):
        key=W+attr+('theme' if attr=='cs' else 'Theme')
        pair=theme.get(node.get(key))
        if not pair or (attr=='cs' and node.get(W+'cs') and node.get(W+'cs')!=pair[0]):continue
        old,target=pair
        del node.attrib[key]
        node.set(W+attr,target)
        used.add(old)
        changed=True
    return changed


def bullet(node,available):
    # Symbol F0B7 has a direct Unicode mapping. Do not remap Symbol generally,
    # math fonts, Wingdings, or any other private-use character.
    if 'DejaVu Sans' not in available or 'Symbol' in available:return False
    fmt=node.find(W+'numFmt')
    text=node.find(W+'lvlText')
    fonts=node.find(W+'rPr/'+W+'rFonts')
    if (fmt is None or fmt.get(W+'val')!='bullet' or text is None or
        text.get(W+'val') not in ('\uf0b7','•') or fonts is None or
        fonts.get(W+'ascii')!='Symbol'):return False
    text.set(W+'val','•')
    for attr in ('ascii','hAnsi','cs','eastAsia'):
        if fonts.get(W+attr)=='Symbol':fonts.set(W+attr,'DejaVu Sans')
    return True


def transform(data,names,used,available,theme=None):
    root=xml(data)
    edits=False
    # Clearing or removing the current parent in a live lxml iterator used to
    # skip all following font records. Snapshot only these direct children.
    for node in (root.findall(W+'font') if root.tag==W+'fonts' else root.iter()):
        if node.tag==W+'lvl' and bullet(node,available):
            used.add('Symbol bullet')
            edits=True
        if node.tag==W+'rFonts':
            if theme and apply_theme(node,theme,used):edits=True
            east=node.get(W+'eastAsia')
            for a in ('ascii','hAnsi','eastAsia','cs'):
                key=W+a
                old=node.get(key,'')
                target=names.get(old.casefold())
                if not target:continue
                western=CJK.get(target)
                if a!='eastAsia' and western in available and east==old:
                    target=western
                node.set(key,target)
                used.add(old)
                edits=True
        elif node.tag==W+'font' and node.getparent() is root and root.tag==W+'fonts':
            old=node.get(W+'name','')
            target=names.get(old.casefold())
            if target and not any(str(child.tag).startswith(W+'embed') for child in node):
                used.add(old)
                if any(x is not node and x.get(W+'name')==target for x in root.findall(W+'font')):
                    root.remove(node)
                else:
                    node.clear()
                    node.set(W+'name',target)
                edits=True
        elif node.tag in (A+'latin',A+'ea',A+'cs',A+'font',A+'buFont'):
            old=node.get('typeface','')
            target=names.get(old.casefold())
            if target:
                used.add(old)
                node.set('typeface',target)
                edits=True
    return ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True) if edits else data


def convert(raw,available):
    if len(raw)>LIMIT:raise ValueError()
    names=mapping(available)
    used=set()
    buf=BytesIO()
    with ZipFile(BytesIO(raw)) as src,ZipFile(buf,'w',ZIP_DEFLATED) as out:
        paths=src.namelist()
        if (not {'[Content_Types].xml','word/document.xml','_rels/.rels'}.issubset(paths)
            or len(paths)!=len(set(paths)) or len(paths)>1600
            or sum(e.file_size for e in src.infolist())>3*LIMIT):raise ValueError()
        for e in src.infolist():
            name=e.filename
            if (e.compress_type not in (ZIP_STORED,ZIP_DEFLATED) or e.flag_bits&1
                or (e.file_size>8*1024*1024 and name.startswith('word/') and name.endswith('.xml'))
                or name.startswith('/') or '\\' in name or '..' in name.split('/')
                or name.lower().startswith(('_xmlsignatures/','word/fonts/'))
                or name.lower().endswith(('vbaproject.bin','.odttf'))):raise ValueError()
        theme=theme_fonts(src,names,available)
        for e in sorted(src.infolist(),key=lambda item:item.filename=='word/styles.xml'):
            name=e.filename
            data=src.read(e)
            if name=='[Content_Types].xml' and b'macroenabled' in data.lower():raise ValueError()
            if name.startswith('word/') and name.endswith('.xml'):
                if len(data)>8*1024*1024:raise ValueError()
                data=transform(data,names,used,available,theme)
                if (name=='word/styles.xml' and not theme and {'SimSun','SimHei'}.issubset(used) and
                    {'Noto Serif CJK SC','Liberation Serif'}.issubset(available)):
                    styles=ET.fromstring(data)
                    default=styles.find(f'{W}docDefaults/{W}rPrDefault/{W}rPr/{W}rFonts')
                    if default is not None and default.get(W+'eastAsiaTheme')=='minorEastAsia':
                        for attr,target in [('ascii','Liberation Serif'),('hAnsi','Liberation Serif'),
                                            ('eastAsia','Noto Serif CJK SC'),('cs','Liberation Serif')]:
                            key=W+attr+('theme' if attr=='cs' else 'Theme')
                            if key in default.attrib and default.get(key).startswith('minor'):
                                default.attrib.pop(key)
                                if not default.get(W+attr):default.set(W+attr,target)
                        data=ET.tostring(styles,encoding='UTF-8',xml_declaration=True,standalone=True)
            out.writestr(name,data)
    if not used:return None
    return buf.getvalue()


def create(path,available):
    if path.suffix.lower()!='.docx' or not path.is_absolute() or path.is_symlink():raise ValueError()
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>LIMIT:raise ValueError()
        result=convert(f.read(LIMIT+1),available)
    if result is None:return None
    fd,stage=tempfile.mkstemp(prefix='.m6-copy-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(result)
            f.flush()
            os.fsync(f.fileno())
        for i in range(1,100):
            tag='' if i==1 else ' '+str(i)
            target=path.with_name(path.stem+'（兼容字体）'+tag+'.docx')
            try:os.link(stage,target)
            except FileExistsError:continue
            return target
        raise FileExistsError()
    finally:os.unlink(stage)


def show(text):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import Gtk
    dlg=Gtk.MessageDialog(text=text,buttons=Gtk.ButtonsType.OK)
    dlg.set_title('兼容字体副本')
    dlg.run()
    dlg.destroy()


def main():
    try:
        if len(sys.argv)!=2:raise ValueError()
        fonts=subprocess.check_output(['/usr/bin/fc-list','-f','%{family}\\n'],timeout=10).decode()
        result=create(Path(sys.argv[1]),set(fonts.replace(',',chr(10)).splitlines()))
    except PermissionError:
        show('无法在原文件夹写入，请把文档复制到“文档”后再试。')
        return
    except Exception:
        show('无法生成副本。请使用普通、未加密且不超过 32 MB 的 DOCX 文档。')
        return
    if result is None:
        show('没有可替换的常用字体。')
        return
    show('已在原文件夹创建副本，分页可能有变化。'+chr(10)+result.name)


if __name__=='__main__':
    main()
