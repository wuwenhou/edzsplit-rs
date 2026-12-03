# 7z Copy layout adapted from edzsplit-rs src/archive/writer.rs (MIT).
# Corpus-specific research prototype. Do not run with -O or untrusted inputs.
import io,zipfile,struct,zlib,hashlib,csv,collections,argparse
from pathlib import Path
from lxml import etree as E
from read7 import read7
parser=argparse.ArgumentParser(description='Convert EUCHNER MGB PN manufacturer ZIP to EDZ')
parser.add_argument('source',type=Path);parser.add_argument('--out',type=Path,required=True)
args=parser.parse_args();source=args.source.resolve();base=args.out.resolve();base.mkdir(parents=True,exist_ok=True);out=base/'euc_edz_work';out.mkdir(exist_ok=False)
if not source.is_file():raise FileNotFoundError(source)
crc=lambda b:zlib.crc32(b)&0xffffffff
u32=lambda n:struct.pack('<I',n)
def num(n):
 for i in range(8):
  if n<1<<(7*(i+1)):
   return bytes([((0xff<<(8-i))&0xff)|(n>>(8*i))])+ (n&((1<<(8*i))-1)).to_bytes(i,'little')
 return b'\xff'+n.to_bytes(8,'little')
def seven(entries):
 b=b''.join(entries.values()); names=b'\0'+b''.join(n.encode('utf-16le')+b'\0\0' for n in entries)
 h=b'\x01\x04\x06\x00\x01\x09'+num(len(b))+b'\x00\x07\x0b\x01\x00\x01\x01\x00\x0c'+num(len(b))+b'\x0a\x01'+u32(crc(b))+b'\x00\x08'
 if len(entries)>1:h+=b'\x0d'+num(len(entries))+b'\x09'+b''.join(num(len(v)) for v in list(entries.values())[:-1])
 h+=b'\x00\x00\x05'+num(len(entries))+b'\x11'+num(len(names))+names+b'\x00\x00'
 sh=struct.pack('<QQI',len(b),len(h),crc(h));return b'7z\xbc\xaf\x27\x1c\x00\x04'+u32(crc(sh))+sh+b+h
def xml(r):
 return b'<?xml version="1.0" encoding="utf-8"?>\r\n'+E.tostring(r,encoding='UTF-8',pretty_print=True).replace(b'\n',b'\r\n')
def manifest(pkgs):
 r=E.Element('manifest',version='2.0');ps=E.SubElement(r,'packages');ps.extend(pkgs);return xml(r)
def verify(path, expected, count):
 d=read7(path);assert d==expected, path
 m=E.fromstring(d['manifest.xml']);p=m.findall('./packages/package');assert len(p)==count and m.get('version')=='2.0'
 refs=set()
 for pkg in p:
  key=pkg.get('key'); assert pkg.get('type')=='part' and pkg.get('name')==key
  for it in pkg.findall('./items/item'):
   loc=it.get('locator'); n='items/'+it.get('type')+'/'+loc.replace('\\','/');assert n in d and '..' not in n.split('/');refs.add(n)
  root=E.fromstring(d['items/partxml/'+key+'.part.xml']); parts=root.findall('part');assert len(parts)==1 and parts[0].get('P_ARTICLE_PARTNR')==key
  for el in root.iter():
   for k,v in el.attrib.items():
    for token,typ in [('$(MD_MACROS)','macro'),('$(MD_IMG)','picture'),('$(MD_DOCUMENTS)','document')]:
     if v.startswith(token):
      name='items/'+typ+'/'+v.split('\n')[0][len(token):].lstrip('\\/').replace('\\','/');assert name in d,(key,k,name)
 assert refs|{'manifest.xml'}==set(d)
z=zipfile.ZipFile(source); records=[]; macro_hashes=collections.defaultdict(set)
for n in z.namelist():
 p=zipfile.ZipFile(io.BytesIO(z.read(n)));assert p.testzip() is None
 r=E.fromstring(p.read(next(x for x in p.namelist() if x.endswith('.xml'))));part=r.find('part'); key=part.get('P_ARTICLE_PARTNR'); files={x:p.read(x) for x in p.namelist() if not x.endswith('.xml')}; records.append((key,r,files))
 for x,b in files.items():
  if x.lower().endswith('.ema'):macro_hashes[x.lower()].add(hashlib.sha256(b).hexdigest())
assert len({x[0] for x in records})==len(records)==195
mr=E.Element('partsmanagement',count='1',type='EPLAN.PartsManagement',build='131',**{'length-unit':'mm'})
E.SubElement(mr,'address',{'class':'12','P_PART_ADDRESS_SHORTNAME':'Euchner','P_PART_ADDRESS_LONGNAME':'Euchner','P_PART_ADDRESS_NAME1':'EUCHNER'})
manufacturer=xml(mr); mloc='Euchner.manufacturer.xml'
allfiles={}; packages=[]; rows=[]
for key,r,files in records:
 part=r.find('part');r.attrib.pop('database',None)
 entries={};pkg=E.Element('package',type='part',key=key,name=key); its=E.SubElement(pkg,'items')
 def item(t,n,loc,b):
  E.SubElement(its,'item',type=t,name=n,locator=loc); p='items/'+t+'/'+loc.replace('\\','/');assert p not in entries or entries[p]==b;entries[p]=b
 ploc=key+'.part.xml';item('partxml','part',ploc,b'')
 m=next(x for x in files if x.lower().endswith('.ema')); old=part.get('P_ARTICLE_GROUPSYMBOLMACRO'); assert old.split('\\')[-1].lower()==m.lower()
 loc=old[len('$(MD_MACROS)'):].lstrip('\\')
 if len(macro_hashes[m.lower()])>1:loc='EUC\\MGB\\'+key+'\\'+m
 part.set('P_ARTICLE_GROUPSYMBOLMACRO','$(MD_MACROS)\\'+loc);item('macro','groupsymbolmacro',loc,files[m])
 pics=[x for x in files if x.lower().endswith(('.jpg','.gif'))]; assert len(pics)<=1
 if pics:
  pic=pics[0]; v=part.get('P_ARTICLE_PICTUREFILE');assert v.split('\\')[-1].lower()==pic.lower();loc=v[len('$(MD_IMG)'):].lstrip('\\'); loc=loc.rsplit('\\',1)[0]+'\\'+pic
  part.set('P_ARTICLE_PICTUREFILE','$(MD_IMG)\\'+loc);item('picture','picturefile',loc,files[pic])
 pdf=next(x for x in files if x.lower().endswith('.pdf'));i=next(i for i in range(1,11) if not part.get(f'P_ARTICLE_EXTERNAL_DOCUMENT_{i}')); loc='EUC\\MGB\\'+pdf
 part.set(f'P_ARTICLE_EXTERNAL_DOCUMENT_{i}','$(MD_DOCUMENTS)\\'+loc+'\nen_US@Product document;');item('document',f'externalDocument{i}',loc,files[pdf]);item('partxml','manufacturer',mloc,manufacturer)
 entries['items/partxml/'+ploc]=xml(r);entries['manifest.xml']=manifest([pkg]);path=out/(key+'.edz');path.write_bytes(seven(entries));verify(path,entries,1)
 for name,data in entries.items():
  if name=='manifest.xml':continue
  if name in allfiles:assert allfiles[name]==data,(key,name)
  else:allfiles[name]=data
 packages.append(pkg);rows.append({'part_number':key,'filename':path.name,'macro':m,'picture':pics[0] if pics else '', 'pdf':pdf,'function_templates':len(part.findall('.//functiontemplate')),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'verification':'PASS'})
allfiles['manifest.xml']=manifest(packages); combined=base/'EUCHNER_MGB_PN_195.edz';combined.write_bytes(seven(allfiles));verify(combined,allfiles,195)
report=out/'manifest.csv'
with report.open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
(out/'README.txt').write_text('Converted EUCHNER MGB PN EDZ. Structural verification only; EPLAN import not tested.\n',encoding='utf-8')
dest=base/'EUCHNER_MGB_PN_195_single_EDZ.zip'
with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as zz:
 for p in sorted(out.iterdir()):zz.write(p,p.name)
with zipfile.ZipFile(dest) as zz:assert zz.testzip() is None
sample=base/'105283.edz';sample.write_bytes((out/'105283.edz').read_bytes()); print('verified',len(rows),'parts, combined entries',len(allfiles),'pictures',sum(bool(r['picture']) for r in rows),'templates',sum(r['function_templates'] for r in rows));print([(p.name,p.stat().st_size) for p in [sample,combined,dest]])
