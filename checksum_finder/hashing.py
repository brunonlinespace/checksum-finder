"""Read-only hashing, retaining the original SHA Finder stability checks."""
import hashlib
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from threading import Event

ALGORITHMS = ('md5','sha1','sha256','sha512')
LENGTHS = dict(md5=32,sha1=40,sha256=64,sha512=128)
LABELS = dict(md5='MD5',sha1='SHA-1',sha256='SHA-256',sha512='SHA-512')

def detect(digest):
    import re
    if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-fA-F]+',digest):
        raise ValueError('Checksum must be hexadecimal')
    for alg,n in LENGTHS.items():
        if len(digest)==n: return alg
    raise ValueError('Checksum must have 32, 40, 64 or 128 hexadecimal characters')

def validate_algorithms(values):
    if not isinstance(values,(tuple,list)) or not values or any(not isinstance(v,str) or v not in ALGORITHMS for v in values) or len(set(values))!=len(values):
        raise ValueError('Select one or more unique algorithms: md5, sha1, sha256, sha512')
    return tuple(values)

CHUNK = 1024 * 1024

class Cancelled(Exception):
    pass

def signature(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

def is_link(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, 'st_file_attributes', 0) & 0x400)

def check_path(path):
    # Reject links in ancestor components as well as the final component.
    for parent in reversed(path.parents):
        s = parent.lstat()
        if is_link(s) or not stat.S_ISDIR(s.st_mode):
            raise OSError(f'Unsafe directory: {parent}')
    s = path.lstat()
    if is_link(s):
        raise OSError(f'Link/reparse point: {path}')
    return s

def hash_many(path, expected=None, stop=None, algorithms=ALGORITHMS):
    algorithms=validate_algorithms(algorithms)
    try: hashes={a:hashlib.new(a,usedforsecurity=a not in ("md5","sha1")) for a in algorithms}
    except ValueError as e: raise OSError(f"Checksum algorithm unavailable: {e}") from e
    current = check_path(path)
    if expected is None:
        expected = current
    if not stat.S_ISREG(current.st_mode) or signature(current) != signature(expected):
        raise OSError('File changed before reading or is not regular')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as handle:
        before = os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode) or signature(before) != signature(expected):
            raise OSError('File changed before reading or is not regular')
        while True:
            if stop is not None and stop.is_set():
                raise Cancelled()
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            for h in hashes.values(): h.update(chunk)
        after = os.fstat(handle.fileno())
        current = check_path(path)
        if signature(before) != signature(after) or signature(after) != signature(current):
            raise OSError('File changed during reading')
        return {a:h.hexdigest() for a,h in hashes.items()}

def hash_file(path, expected=None, stop=None):
    return hash_many(path,expected,stop,("sha256",))["sha256"]

def bounded_map(fn, items, workers=4, stop=None):
    """Bound pending work; cancel workers promptly on Ctrl-C or consumer failure."""
    if not 1 <= workers <= 16:
        raise ValueError('Workers must be between 1 and 16')
    stop = stop if stop is not None else Event()
    iterator = iter(items)
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        while not stop.is_set():
            batch = list(islice(iterator, workers * 8))
            if not batch:
                return
            yield from pool.map(fn, batch)
        raise Cancelled()
    finally:
        stop.set()
        pool.shutdown(wait=True, cancel_futures=True)
