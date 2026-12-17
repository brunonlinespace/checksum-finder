"""Common search predicates and filesystem traversal."""
import datetime as dt
import fnmatch
import os
import stat
from dataclasses import dataclass, asdict
from pathlib import Path
from threading import Event
from .config import absolute
from .filetypes import extensions, matches as type_matches
from .hashing import check_path, is_link, hash_file, bounded_map, Cancelled, signature, hash_many, detect, ALGORITHMS

@dataclass
class Result:
    path: str
    size: int
    mtime_ns: int
    sha256: str | None = None
    status: str = 'not hashed'
    location: str | None = None
    last_hashed: str | None = None
    root: str | None = None
    root_identity: str | None = None
    dev: str | None = None
    ino: str | None = None
    availability: str | None = None
    md5: str | None = None
    sha1: str | None = None
    sha512: str | None = None
    def as_dict(self):
        return asdict(self)

@dataclass
class Criteria:
    sha: str | None = None
    name: str | None = None
    exact: bool = False
    glob: str | None = None
    ext: str | None = None
    size: int | None = None
    min_size: int | None = None
    max_size: int | None = None
    after: str | None = None
    before: str | None = None
    path_contains: str | None = None
    case_sensitive: bool = False
    def __post_init__(self):
        if self.sha is not None:
            detect(self.sha)
            self.sha = self.sha.lower()
        for v in (self.size,self.min_size,self.max_size):
            if v is not None and v < 0:
                raise ValueError('Size cannot be negative')
        if self.min_size is not None and self.max_size is not None and self.min_size > self.max_size:
            raise ValueError('Invalid size range')
        self.start = day_ns(self.after) if self.after else None
        self.end = day_ns(self.before, True) if self.before else None
        if self.start is not None and self.end is not None and self.start >= self.end:
            raise ValueError('Invalid date range')
    @property
    def algorithm(self): return detect(self.sha) if self.sha is not None else "sha256"
    def matches(self, r):
        norm = (lambda s:s) if self.case_sensitive else str.casefold
        name = norm(Path(r.path).name)
        if self.name is not None:
            val = norm(self.name)
            if (name != val if self.exact else val not in name): return False
        if self.glob is not None and not fnmatch.fnmatchcase(name,norm(self.glob)): return False
        if self.ext is not None and norm(Path(r.path).suffix) != norm('.'+self.ext.lstrip('.')): return False
        if self.path_contains is not None and norm(self.path_contains) not in norm(r.path): return False
        if self.size is not None and r.size != self.size: return False
        if self.min_size is not None and r.size < self.min_size: return False
        if self.max_size is not None and r.size > self.max_size: return False
        if self.start is not None and r.mtime_ns < self.start: return False
        if self.end is not None and r.mtime_ns >= self.end: return False
        return True

def day_ns(value, end=False):
    date = dt.date.fromisoformat(value)
    if end: date += dt.timedelta(days=1)
    return int(dt.datetime.combine(date,dt.time()).timestamp()) * 10**9

def reference(criteria,path):
    p = absolute(path); s = check_path(p)
    if not stat.S_ISREG(s.st_mode): raise ValueError('Reference must be a regular file')
    if criteria.sha is not None or criteria.size is not None:
        raise ValueError('Reference file cannot be combined with --sha or --size')
    criteria.sha = hash_file(p,s); criteria.size = s.st_size
    return criteria

def walk(root, recursive=True, exclude=(), protected=(), error=lambda p,e:None, stop=None):
    root = absolute(root)
    try:
        s = check_path(root)
        if not stat.S_ISDIR(s.st_mode): raise OSError('Not a directory')
    except OSError as e:
        error(root,e); return
    protected_ids=set()
    for path in protected:
        try:
            st=Path(path).stat()
            if st.st_ino: protected_ids.add((st.st_dev,st.st_ino))
        except OSError: pass
    def omitted(p):
        if os.path.normcase(str(p)) in protected: return True
        if p.name.startswith('.config-') and os.path.normcase(str(p.parent / 'config.json')) in protected: return True
        rel = p.relative_to(root).as_posix()
        return any(fnmatch.fnmatchcase(rel,pat) or fnmatch.fnmatchcase(p.name,pat) for pat in exclude)
    def onerror(e): error(Path(e.filename or root),e)
    for directory, dirs, names in os.walk(root, topdown=True, onerror=onerror, followlinks=False):
        if stop is not None and stop.is_set(): raise Cancelled()
        parent = Path(directory)
        try:
            if not stat.S_ISDIR(check_path(parent).st_mode): raise OSError('Not a directory')
        except OSError as e:
            error(parent,e); dirs[:] = []; continue
        keep = []
        for name in sorted(dirs) if recursive else []:
            p = parent / name
            if omitted(p): continue
            try:
                s = p.lstat()
                if not is_link(s) and stat.S_ISDIR(s.st_mode): keep.append(name)
            except OSError as e: error(p,e)
        dirs[:] = keep
        for name in sorted(names):
            if stop is not None and stop.is_set(): raise Cancelled()
            p = parent / name
            if omitted(p): continue
            try:
                s = p.lstat()
                if not is_link(s) and stat.S_ISREG(s.st_mode) and (s.st_dev,s.st_ino) not in protected_ids: yield p,s
            except OSError as e: error(p,e)

def sort_results(results,order='path'):
    keys = dict(path=lambda r:r.path.casefold(),name=lambda r:Path(r.path).name.casefold(),size=lambda r:r.size,date=lambda r:r.mtime_ns)
    return sorted(results,key=lambda r:(keys[order](r),r.path))

def live(roots, criteria, *, workers=4, recursive=True, exclude=(), protected=(), progress=None, stop=None, file_extensions=()):
    file_extensions=extensions(file_extensions)
    stop = stop if stop is not None else Event()
    errors=[]; results=[]; seen=set(); count=0
    def error(p,e): errors.append((str(p),str(e)))
    def candidates():
        nonlocal count
        for root in roots:
            for p,s in walk(root,recursive,exclude,protected,error,stop):
                key=os.path.normcase(str(p))
                if key in seen: continue
                seen.add(key); count+=1
                if progress and count%1000==0: progress(f'{count} examined')
                r=Result(str(p),s.st_size,s.st_mtime_ns,dev=str(s.st_dev),ino=str(s.st_ino),availability="available")
                if type_matches(p.name,file_extensions) and criteria.matches(r): yield p,s,r
    def worker(item):
        p,s,r=item
        if criteria.sha is None: return r,None
        try:
            alg=criteria.algorithm
            setattr(r,alg,hash_file(p,s,stop) if alg=='sha256' else hash_many(p,s,stop,(alg,))[alg]); r.status='freshly verified'
        except OSError as e: return r,str(e)
        return r,None
    gen=bounded_map(worker,candidates(),workers,stop)
    try:
        for r,err in gen:
            if err: error(r.path,err)
            elif criteria.sha is None or criteria.sha==getattr(r,criteria.algorithm): results.append(r)
    finally: gen.close()
    return results,errors

def checked_result(result):
    p=Path(result.path)
    if result.root is not None:
        root=Path(result.root); s=check_path(root)
        if not stat.S_ISDIR(s.st_mode) or f'{s.st_dev}:{s.st_ino}'!=result.root_identity:
            raise OSError('Registered location identity mismatch')
        if not p.is_relative_to(root): raise OSError('Path outside registered location')
    s=check_path(p)
    if not stat.S_ISREG(s.st_mode): raise OSError('Not a regular file')
    return s

def verify(result, algorithms=ALGORITHMS):
    from dataclasses import replace
    p=Path(result.path); s=checked_result(result); digests=hash_many(p,s,algorithms=algorithms)
    if signature(checked_result(result))!=signature(s): raise OSError('File changed during verification')
    changed=any(getattr(result,a) is not None and getattr(result,a)!=v for a,v in digests.items())
    status='freshly calculated; cached checksum differs' if changed else 'freshly verified'
    # Never attach old digests to a new file observation.
    values={a:digests.get(a) for a in ALGORITHMS}
    return replace(result,size=s.st_size,mtime_ns=s.st_mtime_ns,**values,status=status,dev=str(s.st_dev),ino=str(s.st_ino),availability='available',last_hashed=dt.datetime.now(dt.timezone.utc).isoformat())
