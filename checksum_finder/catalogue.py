"""Three-table catalogue; one transaction per location refresh."""
import datetime as dt
import os
import sqlite3
import stat
import uuid
from pathlib import Path
from threading import Event
from contextlib import contextmanager
from .config import absolute, protected
from .filetypes import scope, matches as type_matches
from .hashing import check_path, hash_file, signature, bounded_map, hash_many, ALGORITHMS, validate_algorithms
from .search import Result, walk, sort_results, Criteria

SCHEMA = '''
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE locations (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, label TEXT NOT NULL UNIQUE,
 identity TEXT NOT NULL, last_indexed TEXT, status TEXT NOT NULL DEFAULT 'not indexed');
CREATE TABLE files (location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
 relative_path TEXT NOT NULL, filename TEXT NOT NULL, extension TEXT NOT NULL, size INTEGER NOT NULL,
 mtime_ns INTEGER NOT NULL, ctime_ns INTEGER NOT NULL, dev TEXT NOT NULL, ino TEXT NOT NULL,
 sha256 TEXT, last_indexed TEXT NOT NULL, last_hashed TEXT, status TEXT NOT NULL,
 PRIMARY KEY(location_id, relative_path));
CREATE INDEX files_sha ON files(sha256);
CREATE INDEX files_name ON files(filename COLLATE NOCASE);
CREATE INDEX files_ext ON files(extension COLLATE NOCASE);
CREATE INDEX files_size ON files(size);
CREATE INDEX files_date ON files(mtime_ns);
'''

def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def root_identity(s): return f'{s.st_dev}:{s.st_ino}'

def initialize(path):
    p=absolute(path)
    if not stat.S_ISDIR(check_path(p.parent).st_mode): raise ValueError("Database parent must be a directory")
    # Refuse to overwrite even an empty file.
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        with sqlite3.connect(p) as db:
            db.executescript(SCHEMA)
            for alg in ("md5","sha1","sha512"):
                db.execute(f"ALTER TABLE files ADD COLUMN {alg} TEXT")
                db.execute(f"CREATE INDEX files_{alg} ON files({alg})")
            db.executemany('INSERT INTO metadata VALUES (?,?)', [('uuid',str(uuid.uuid4())),('schema','2'),('created',now())])
    except BaseException:
        p.unlink(missing_ok=True); raise
    finally:
        if 'db' in locals(): db.close()
    return p

@contextmanager
def connect(path, expected=None, readonly=False):
    p=absolute(path); s=check_path(p)
    if not stat.S_ISREG(s.st_mode): raise ValueError('Database is not a regular file')
    db=sqlite3.connect(p.as_uri()+('?mode=ro' if readonly else '?mode=rw'),uri=True,timeout=2)
    db.row_factory=sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('schema') not in ('1','2') or str(uuid.UUID(meta['uuid']))!=meta['uuid'] or (expected and expected!=meta['uuid']):
            raise ValueError('Incompatible database or identity mismatch')
        # Validate column layout rather than relying solely on the metadata label.
        for table,cols in {'locations':'id,path,label,identity,last_indexed,status','files':'location_id,relative_path,filename,extension,size,mtime_ns,ctime_ns,dev,ino,sha256,last_indexed,last_hashed,status'}.items():
            if table=='files' and meta['schema']=='2': cols+=',md5,sha1,sha512'
            if [r['name'] for r in db.execute(f'PRAGMA table_info({table})')]!=cols.split(','):
                raise ValueError('Incompatible database layout')
        if meta["schema"]=="1" and not readonly:
            migrate(db,p,meta)
        yield db,meta
    finally: db.close()

def migrate(db,p,meta):
    # Serialize migration and take a consistent pre-change backup using a
    # separate read connection while the writer reservation prevents changes.
    with transaction(db):
        version=db.execute("SELECT value FROM metadata WHERE key='schema'").fetchone()[0]
        if version=='2': meta['schema']='2'; return
        if version!='1': raise ValueError('Unknown schema during migration')
        if integrity(db): raise ValueError('Legacy catalogue integrity check failed')
        dest=p.with_name(p.name+'.schema1-'+uuid.uuid4().hex+'.bak')
        source=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
        try: backup(source,dest)
        finally: source.close()
        for alg in ('md5','sha1','sha512'):
            db.execute(f'ALTER TABLE files ADD COLUMN {alg} TEXT')
            db.execute(f'CREATE INDEX files_{alg} ON files({alg})')
        db.execute("UPDATE metadata SET value='2' WHERE key='schema'")
    meta['schema']='2'

def digest_columns(db):
    return {r['name'] for r in db.execute('PRAGMA table_info(files)')} & set(ALGORITHMS)

@contextmanager
def transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback(); raise

def add_root(db,path,label=None):
    p=absolute(path); s=check_path(p)
    if not stat.S_ISDIR(s.st_mode): raise ValueError('Location must be a directory')
    with transaction(db):
        for row in db.execute('SELECT path FROM locations'):
            other=Path(row[0]); a=os.path.normcase(str(p)); b=os.path.normcase(str(other))
            try: common=os.path.commonpath([a,b])
            except ValueError: continue
            if common in (a,b): raise ValueError('Overlapping registered locations are not supported; register their common parent')
        db.execute('INSERT INTO locations(path,label,identity) VALUES (?,?,?)',(str(p),label or str(p),root_identity(s)))

def availability(row):
    try:
        s=check_path(Path(row['path']))
        if not stat.S_ISDIR(s.st_mode) or root_identity(s)!=row['identity']:
            return 'identity mismatch'
        return 'available'
    except OSError:
        return 'unavailable'

def reconnect(db,label,path,confirm=False):
    if not confirm: raise ValueError('Reassociation requires explicit confirmation (--yes)')
    p=absolute(path); s=check_path(p)
    if not stat.S_ISDIR(s.st_mode): raise ValueError('Location must be a directory')
    with transaction(db):
        row=db.execute('SELECT * FROM locations WHERE label=?',(label,)).fetchone()
        if row is None: raise ValueError('Unknown location')
        for other in roots(db):
            if other['id']==row['id']: continue
            a,b=map(os.path.normcase,(str(p),other['path']))
            try: common=os.path.commonpath([a,b])
            except ValueError: continue
            if common in (a,b): raise ValueError('Overlapping registered locations')
        changed=root_identity(s)!=row['identity']
        db.execute('UPDATE locations SET path=?,identity=?,status=? WHERE id=?',
                   (str(p),root_identity(s),'reassociated' if changed else row['status'],row['id']))
        if changed:
            db.execute("UPDATE files SET status=CASE WHEN status='missing' THEN status ELSE 'uncertain' END,dev='',ino='' WHERE location_id=?",(row['id'],))

def roots(db): return list(db.execute('SELECT * FROM locations ORDER BY label'))

def select_roots(db, labels):
    all_roots=roots(db)
    if not labels: return all_roots
    rows=[r for r in all_roots if r['label'] in labels or r['path'] in labels]
    if any(not any(x in (r['label'],r['path']) for r in rows) for x in labels): raise ValueError('Unknown registered location')
    return rows

def remove_root(db,label):
    with transaction(db):
        if not db.execute('DELETE FROM locations WHERE label=?',(label,)).rowcount: raise ValueError('Unknown label')

def index_root(db, row, cfg, force=False, progress=None, stop=None):
    stop=stop if stop is not None else Event()
    root=Path(row['path']); errors=[]; count=hashed=reused=unhashed=skipped=0
    mode, exts=scope(cfg.get('file_scope','All files'),cfg.get('file_extensions',[]))
    algorithms=validate_algorithms(cfg.get('algorithms',list(ALGORITHMS)))
    def error(p,e): errors.append((str(p),str(e)))
    with transaction(db):
        # Re-read under writer lock; do not act on stale registration.
        current=db.execute('SELECT * FROM locations WHERE id=?',(row['id'],)).fetchone()
        if current is None or current['path']!=row['path'] or current['identity']!=row['identity']:
            raise ValueError('Location changed before indexing')
        try:
            s=check_path(root)
            if not stat.S_ISDIR(s.st_mode) or root_identity(s)!=row['identity']:
                raise OSError('Location identity changed; refusing to scan a different directory')
        except OSError as e:
            error(root,e)
            db.execute("UPDATE locations SET status='unavailable' WHERE id=?",(row['id'],))
            return dict(examined=0,hashed=0,reused=0,unhashed=0,skipped=0,errors=errors)
        stamp=now(); old={r['relative_path']:r for r in db.execute('SELECT * FROM files WHERE location_id=?',(row['id'],))}
        observed=set()
        def candidates():
            nonlocal count, skipped
            for p,s in walk(root,True,cfg['exclude'],protected(cfg),error,stop):
                rel=p.relative_to(root).as_posix(); observed.add(rel); count+=1
                prev=old.get(rel)
                sig=(str(s.st_dev),str(s.st_ino),s.st_size,s.st_mtime_ns,s.st_ctime_ns)
                eligible=mode=='All files' or type_matches(p.name,exts)
                if not eligible and mode=='Selective indexing' and prev is None:
                    skipped+=1; continue
                cached=not force and prev is not None and prev['status']=='indexed' and all(prev[a] is not None for a in algorithms) and (prev['dev'],prev['ino'],prev['size'],prev['mtime_ns'],prev['ctime_ns'])==sig
                yield p,s,rel,prev,cached,eligible
        def worker(item):
            p,s,rel,prev,cached,eligible=item
            if not eligible:
                unchanged=prev is not None and prev['status']=='indexed' and (prev['dev'],prev['ino'],prev['size'],prev['mtime_ns'],prev['ctime_ns'])==(str(s.st_dev),str(s.st_ino),s.st_size,s.st_mtime_ns,s.st_ctime_ns)
                return item,({a:prev[a] for a in ALGORITHMS} if unchanged else {}),(prev['last_hashed'] if unchanged else None),None
            if cached: return item,{a:prev[a] for a in ALGORITHMS},prev['last_hashed'],None
            # Recompute any prior digests on an unchanged file when backfilling.
            selected=algorithms
            if prev is not None and prev['status']=='indexed' and (prev['dev'],prev['ino'],prev['size'],prev['mtime_ns'],prev['ctime_ns'])==(str(s.st_dev),str(s.st_ino),s.st_size,s.st_mtime_ns,s.st_ctime_ns):
                selected=tuple(a for a in ALGORITHMS if a in algorithms or prev[a] is not None)
            try:
                digests={'sha256':hash_file(p,s,stop)} if selected==('sha256',) else hash_many(p,s,stop,selected)
                return item,digests,now(),None
            except OSError as e: return item,None,None,str(e)
        gen=bounded_map(worker,candidates(),cfg['workers'],stop)
        try:
            for item,digest,last_hashed,err in gen:
                p,s,rel,prev,cached,eligible=item
                if err:
                    error(p,err)
                    # Retain the last observation only when attributes still match.
                    if prev is not None and (prev['dev'],prev['ino'],prev['size'],prev['mtime_ns'],prev['ctime_ns'])==(str(s.st_dev),str(s.st_ino),s.st_size,s.st_mtime_ns,s.st_ctime_ns):
                        db.execute("UPDATE files SET status='uncertain' WHERE location_id=? AND relative_path=?",(row['id'],rel)); continue
                    digest=None; last_hashed=None
                elif not eligible: unhashed+=1
                elif cached: reused+=1
                else: hashed+=1
                db.execute('''INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                  ON CONFLICT(location_id,relative_path) DO UPDATE SET filename=excluded.filename,extension=excluded.extension,
                  size=excluded.size,mtime_ns=excluded.mtime_ns,ctime_ns=excluded.ctime_ns,dev=excluded.dev,ino=excluded.ino,
                  sha256=excluded.sha256,md5=excluded.md5,sha1=excluded.sha1,sha512=excluded.sha512,last_indexed=excluded.last_indexed,last_hashed=excluded.last_hashed,status=excluded.status''',
                  (row['id'],rel,p.name,p.suffix,s.st_size,s.st_mtime_ns,s.st_ctime_ns,str(s.st_dev),str(s.st_ino),(digest or {}).get('sha256'),stamp,last_hashed,'uncertain' if err else 'indexed',*( (digest or {}).get(a) for a in ('md5','sha1','sha512'))))
                if progress and (hashed+reused+unhashed)%1000==0 and hashed+reused+unhashed: progress(f'{hashed+reused+unhashed} processed ({hashed} hashed, {reused} reused, {unhashed} not hashed this run)')
        finally: gen.close()
        # Root may disappear during a scan. Never mark missing in that case.
        try:
            if root_identity(check_path(root))!=row['identity']: raise OSError('Root identity changed during scan')
        except OSError as e: raise OSError(f'Location changed during scan; refresh rolled back: {e}') from e
        # Exclusion rules can hide previously indexed paths; conservatively mark
        # unobserved rows uncertain whenever exclusions or scan errors exist.
        status='uncertain' if errors or cfg['exclude'] else 'missing'
        blocked=protected(cfg)
        def unobserved_status(rel):
            p=root/rel
            if status=='uncertain' or os.path.normcase(str(p)) in blocked: return 'uncertain'
            if mode=='Selective indexing' and not type_matches(p.name,exts): return 'uncertain' if old[rel]['status']!='missing' else 'missing'
            # An omitted link, special entry or protected hard-link alias may
            # still exist. Only absence counts as missing.
            try: check_path(p)
            except FileNotFoundError: return 'missing'
            except OSError: return 'uncertain'
            return 'uncertain'
        db.executemany('UPDATE files SET status=? WHERE location_id=? AND relative_path=?',((unobserved_status(rel),row['id'],rel) for rel in old.keys()-observed))
        db.execute('UPDATE locations SET last_indexed=?,status=? WHERE id=?',(stamp,'incomplete' if errors else 'indexed',row['id']))
    return dict(examined=count,hashed=hashed,reused=reused,unhashed=unhashed,skipped=skipped,errors=errors)

def search(db,criteria,labels=None,order='path',include_missing=False):
    locations=select_roots(db,labels); ids={r['id']:r for r in locations}
    if not ids: return []
    where=['location_id IN ('+','.join('?' for _ in ids)+')']; params=list(ids)
    if not include_missing: where.append("status!='missing'")
    if criteria.sha is not None and criteria.algorithm not in digest_columns(db): return []
    for col,value,op in [(criteria.algorithm,criteria.sha,'='),('size',criteria.size,'='),('size',criteria.min_size,'>='),('size',criteria.max_size,'<='),('mtime_ns',criteria.start,'>='),('mtime_ns',criteria.end,'<')]:
        if value is not None: where.append(f'{col}{op}?'); params.append(value)
    # Exact case-sensitive names use SQL; Unicode-insensitive/wildcard matching
    # shares the Python predicate with live search to avoid SQLite ASCII limits.
    if criteria.name is not None and criteria.exact and criteria.case_sensitive:
        where.append('filename=? COLLATE BINARY'); params.append(criteria.name)
    states={i:availability(loc) for i,loc in ids.items()}
    results=[]
    for r in db.execute('SELECT * FROM files WHERE '+' AND '.join(where),params):
        loc=ids[r['location_id']]
        status='cached checksum' if any(r[a] for a in ALGORITHMS if a in r.keys()) else 'not hashed (catalogue)'
        if r['status']!='indexed': status+=f'; {r["status"]}'
        if loc['status'] in ('unavailable','incomplete'): status+=f'; location {loc["status"]} at last scan'
        if states[loc['id']]!='available': status+=f'; location {states[loc["id"]]} now'
        rel=Path(r['relative_path'])
        if rel.is_absolute() or rel.anchor or '..' in rel.parts or not rel.parts: raise ValueError('Unsafe catalogue path')
        result=Result(str(Path(loc['path'])/rel),r['size'],r['mtime_ns'],r['sha256'],status,loc['label'],r['last_hashed'],loc['path'],loc['identity'],r['dev'],r['ino'],states[loc['id']],**{a:r[a] for a in ('md5','sha1','sha512') if a in r.keys()})
        if criteria.matches(result): results.append(result)
    return sort_results(results,order)

def unhashed_count(db,algorithm,labels=None,include_missing=False):
    if algorithm not in ALGORITHMS: raise ValueError('Invalid algorithm')
    ids=[r['id'] for r in select_roots(db,labels)]
    if not ids: return 0
    where='location_id IN ('+','.join('?' for _ in ids)+')'
    if not include_missing: where+=" AND status!='missing'"
    if algorithm in digest_columns(db): where+=f' AND {algorithm} IS NULL'
    return db.execute('SELECT count(*) FROM files WHERE '+where,ids).fetchone()[0]

def info(db):
    counts={a:db.execute(f'SELECT count(*) FROM files WHERE {a} IS NOT NULL').fetchone()[0] if a in digest_columns(db) else 0 for a in ALGORITHMS}
    return dict(algorithm_counts=counts,locations=db.execute('SELECT count(*) FROM locations').fetchone()[0],files=db.execute('SELECT count(*) FROM files').fetchone()[0],hashed=db.execute('SELECT count(*) FROM files WHERE sha256 IS NOT NULL').fetchone()[0],missing=db.execute("SELECT count(*) FROM files WHERE status='missing'").fetchone()[0],uncertain=db.execute("SELECT count(*) FROM files WHERE status='uncertain'").fetchone()[0])


def integrity(db):
    issues=[r[0] for r in db.execute('PRAGMA integrity_check') if r[0]!='ok']
    issues.extend(str(tuple(r)) for r in db.execute('PRAGMA foreign_key_check'))
    return issues

def backup(db,path):
    p=absolute(path)
    if not stat.S_ISDIR(check_path(p.parent).st_mode): raise ValueError('Destination parent must be a directory')
    if any(os.path.lexists(str(p)+suffix) for suffix in ('-wal','-shm','-journal')): raise ValueError('Destination has existing SQLite sidecars')
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        target=sqlite3.connect(p)
        try: db.backup(target)
        finally: target.close()
        with connect(p,readonly=True) as (check,_):
            if integrity(check): raise ValueError('Backup integrity check failed')
    except BaseException:
        p.unlink(missing_ok=True); raise
    return p

def restore(source,destination,confirm=False):
    if not confirm: raise ValueError('Restore requires --yes; active database will not be changed')
    with connect(source,readonly=True) as (db,_):
        if integrity(db): raise ValueError('Source integrity check failed')
        return backup(db,destination)
