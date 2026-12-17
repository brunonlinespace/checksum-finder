import json
import os
import tempfile
from pathlib import Path
from contextlib import contextmanager
from .filetypes import scope

DEFAULTS = dict(database=None, database_uuid=None, workers=4, roots=[], recursive=True,
                case_sensitive=False, exclude=[], order='path', algorithms=['md5','sha1','sha256','sha512'], file_scope='All files', file_extensions=[])

def config_path():
    base = Path(os.environ.get('APPDATA') or Path.home() / 'AppData/Roaming') if os.name == 'nt' else Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    return base / 'brunonlinespace' / 'checksum-finder' / 'config.json'

def legacy_path():
    return config_path().parent.parent / 'sha-finder' / 'config.json'

def absolute(path):
    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))

class Configuration(dict):
    """Remember the loaded revision for optimistic conflict detection."""
    def __init__(self,values,revision):
        super().__init__(values); self.revision=revision

def revision(p):
    try: return p.read_bytes()
    except FileNotFoundError: return None

@contextmanager
def write_lock(p):
    # Persistent lock file, OS releases advisory lock on process exit.
    # Never unlink a held lock file, which would allow two writers.
    with p.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            if f.tell()==0: f.write(b'0'); f.flush()
            f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try: yield
            finally: f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            try: yield
            finally: fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def decode(raw):
    if raw is None: return Configuration(DEFAULTS.copy(),None)
    data=json.loads(raw.decode('utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Invalid configuration')
    result = DEFAULTS | data
    if type(result['workers']) is not int or not 1 <= result['workers'] <= 16:
        raise ValueError('Invalid worker count')
    for k in ('roots', 'exclude'):
        if not isinstance(result[k], list) or not all(isinstance(v, str) and v for v in result[k]):
            raise ValueError(f'Invalid {k}')
    for k in ('recursive', 'case_sensitive'):
        if type(result[k]) is not bool:
            raise ValueError(f'Invalid {k}')
    from .hashing import validate_algorithms
    validate_algorithms(result['algorithms'])
    if result['order'] not in ('path','name','size','date'):
        raise ValueError('Invalid result order')
    for k in ('database','database_uuid'):
        if result[k] is not None and not isinstance(result[k], str):
            raise ValueError(f'Invalid {k}')
    if bool(result['database']) != bool(result['database_uuid']):
        raise ValueError('Database path and identity must both be configured')
    mode, exts = scope(result['file_scope'], result['file_extensions'])
    result['file_extensions'] = list(exts)
    return Configuration(result,raw)

def load():
    p = config_path()
    raw = revision(p)
    if raw is not None: return decode(raw)
    old = legacy_path()
    if revision(old) is None: return decode(None)
    p.parent.mkdir(parents=True, exist_ok=True)
    with write_lock(p.with_name('config.lock')):
        raw = revision(p)
        if raw is not None: return decode(raw)
        raw = revision(old)
        if raw is None: return decode(None)
        cfg = decode(raw)  # Validate before publishing; leave original untouched.
        write_atomic(p,cfg)
        cfg.revision = revision(p)
        return cfg

def write_atomic(p,cfg):
    fd, tmp = tempfile.mkstemp(prefix='.config-', dir=p.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def save(cfg):
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with write_lock(p.with_name('config.lock')):
        if isinstance(cfg,Configuration) and revision(p)!=cfg.revision:
            raise ValueError('Configuration changed in another process; reload and retry')
        decode(json.dumps(cfg).encode('utf-8'))
        write_atomic(p,cfg)
        if isinstance(cfg,Configuration): cfg.revision=revision(p)

def protected(cfg):
    p = config_path()
    old=legacy_path()
    paths = [p,p.with_name('config.lock'),old,old.with_name('config.lock')]
    if cfg.get('database'):
        db = absolute(cfg['database'])
        try:
            paths += [p for p in db.parent.iterdir() if p.name.startswith(db.name+'.schema1-') and p.name.endswith('.bak')]
        except OSError: pass
        paths += [db, *(Path(str(db)+s) for s in ('-wal','-shm','-journal'))]
    return {os.path.normcase(str(absolute(p))) for p in paths}
