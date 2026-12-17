"""Exclusive-create exports, with explicit provenance for cached observations."""
import csv, json, datetime as dt
from pathlib import Path
from .config import absolute
from .hashing import check_path, ALGORITHMS

FORMATS=("txt","csv","json","manifest","manifest-md5","manifest-sha1","manifest-sha512")

def record(r):
    return dict(filename=Path(r.path).name,path=r.path,size=r.size,modified=dt.datetime.fromtimestamp(r.mtime_ns/1e9,dt.timezone.utc).isoformat(),sha256=r.sha256,md5=r.md5,sha1=r.sha1,sha512=r.sha512,location=r.location,status=r.status,last_hashed=r.last_hashed,availability=r.availability)

SUFFIXES=dict(txt='.txt',csv='.csv',json='.json',manifest='.sha256',**{'manifest-md5':'.md5','manifest-sha1':'.sha1','manifest-sha512':'.sha512'})

class ExtensionConflict(ValueError):
    def __init__(self,path,suggested):
        self.suggested=suggested
        super().__init__(f'Extension conflicts with selected format: {path.name!r}; use {str(suggested)!r}')

def destination(path,fmt):
    if fmt not in SUFFIXES: raise ValueError('Invalid export format')
    if not str(path).strip(): raise ValueError('Enter a destination file')
    p=absolute(path); suffix=SUFFIXES[fmt]
    if p.suffix.casefold()==suffix: return p
    if p.suffix: raise ExtensionConflict(p,p.with_suffix(suffix))
    return p.with_name(p.name+suffix)

def export(path,fmt,results,groups=None):
    p=destination(path,fmt); check_path(p.parent)
    records=[record(r) for r in results]
    # Do not emit a checksum manifest for paths that cannot be represented
    # unambiguously with conventional GNU checksum escaping.
    if fmt.startswith('manifest'):
        algorithm="sha256" if fmt=="manifest" else fmt.removeprefix("manifest-")
        if fmt not in FORMATS: raise ValueError("Invalid manifest format")
        lines=[]
        for r in results:
            digest=getattr(r,algorithm)
            if not digest: continue
            name=r.path; escaped=any(c in name for c in '\\\n\r')
            name=name.replace('\\','\\\\').replace('\n','\\n').replace('\r','\\r')
            lines.append(('\\' if escaped else '')+digest+'  '+name+'\n')
    with p.open('x',encoding='utf-8',newline='') as f:
        try:
            if fmt=='json':
                data=records if groups is None else [{**{k:v for k,v in g.items() if k!='files'},'files':[record(r) for r in g['files']]} for g in groups]
                json.dump(data,f,indent=2,ensure_ascii=True); f.write('\n')
            elif fmt=='csv':
                writer=csv.DictWriter(f,fieldnames=list(record_dummy())); writer.writeheader(); writer.writerows(records)
            elif fmt=='txt':
                for r in records: f.write(json.dumps(r,ensure_ascii=True)+'\n')
            elif fmt.startswith('manifest'): f.writelines(lines)
            else: raise ValueError('Invalid export format')
        except BaseException:
            f.close(); p.unlink(missing_ok=True); raise
    return p

def record_dummy(): return ('filename','path','size','modified','sha256','md5','sha1','sha512','location','status','last_hashed','availability')
