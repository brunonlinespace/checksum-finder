"""Cached content groups; logical sizes are not disk usage estimates."""
from . import catalogue as cat
from .search import Criteria, verify

def groups(db,labels=None,order='copies',fresh=False):
    ids=[r['id'] for r in cat.select_roots(db,labels)]
    if not ids: return [],[]
    keys=db.execute('SELECT sha256,size FROM files WHERE location_id IN ('+','.join('?' for _ in ids)+") AND status!='missing' AND sha256 IS NOT NULL GROUP BY sha256,size HAVING count(*)>1",ids).fetchall()
    # One result pass, not a root-status probe for every group.
    wanted={(r[0],r[1]) for r in keys}; grouped={k:[] for k in wanted}; errors=[]
    missing=cat.unhashed_count(db,"sha256",labels)
    if missing: errors.append(("catalogue",f"{missing} records lack SHA-256; duplicate search is incomplete"))
    if not wanted: return [],errors
    for r in cat.search(db,Criteria(),labels):
        key=(r.sha256,r.size)
        if key not in wanted: continue
        if fresh:
            try: r=verify(r,("sha256",))
            except OSError as e: errors.append((r.path,str(e))); continue
            if (r.sha256,r.size)!=key:
                errors.append((r.path,'Cached content changed; refresh catalogue')); continue
        grouped[key].append(r)
    out=[]
    for (sha,size),rows in grouped.items():
        if len(rows)<2: continue
        known={(r.dev,r.ino) for r in rows if r.dev and r.ino and r.ino!='0' and r.availability=='available' and 'uncertain' not in r.status}
        unknown=sum(not(r.dev and r.ino and r.ino!='0' and r.availability=='available' and 'uncertain' not in r.status) for r in rows)
        out.append(dict(sha256=sha,size=size,copies=len(rows),logical_bytes=size*len(rows),redundant_logical_bytes=size*(len(rows)-1),known_identity_count=len(known),unknown_identity_count=unknown,files=rows,verification='fresh observations' if fresh else 'cached observations'))
    keys={'sha':lambda g:g['sha256'],'copies':lambda g:-g['copies'],'size':lambda g:-g['size'],'total':lambda g:-g['logical_bytes']}
    return sorted(out,key=lambda g:(keys[order](g),g['sha256'])),errors
