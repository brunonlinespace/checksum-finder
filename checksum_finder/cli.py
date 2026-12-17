import argparse
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path
from . import VERSION
from . import catalogue as cat, config, duplicates, exports
from .filetypes import MODES, scope, extensions
from .search import Criteria, live, reference, sort_results, verify
from .hashing import hash_file, Cancelled, hash_many, ALGORITHMS, LABELS, validate_algorithms

def warn(s): print(s,file=sys.stderr)
def export_args(p):
    p.add_argument('--export'); p.add_argument('--format',choices=exports.FORMATS,default='json')

def criteria_args(p):
    export_args(p)
    g=p.add_mutually_exclusive_group(); g.add_argument('--sha','--checksum',dest='sha'); g.add_argument('--file')
    p.add_argument('--name'); p.add_argument('--exact',action='store_true'); p.add_argument('--glob'); p.add_argument('--ext')
    for key in ('size','min-size','max-size'): p.add_argument('--'+key,type=int)
    p.add_argument('--after'); p.add_argument('--before'); p.add_argument('--path-contains')
    g=p.add_mutually_exclusive_group(); g.add_argument('--case-sensitive',action='store_true',default=None); g.add_argument('--ignore-case',dest='case_sensitive',action='store_false')
    p.add_argument('--order',choices=['path','name','size','date']); p.add_argument('--details',action='store_true'); p.add_argument('--verify',action='store_true')

def parser():
    p=argparse.ArgumentParser(description='Checksum Finder — checksum file discovery')
    p.epilog='Use --tui for full-screen operation, --terminal for the numbered menu, or --guide for the user guide.'
    p.add_argument('--version',action='version',version='Checksum Finder '+VERSION)
    sp=p.add_subparsers(dest='command',required=True)
    s=sp.add_parser('search'); criteria_args(s); s.add_argument('--root',action='append'); s.add_argument('--workers',type=int); s.add_argument('--progress',action='store_true')
    types=s.add_mutually_exclusive_group(); types.add_argument('--file-types'); types.add_argument('--all-types',action='store_true')
    g=s.add_mutually_exclusive_group(); g.add_argument('--non-recursive',dest='recursive',action='store_false',default=None); g.add_argument('--recursive',action='store_true'); s.add_argument('--exclude',action='append',default=[])
    c=sp.add_parser('catalogue').add_subparsers(dest='action',required=True); s=c.add_parser('search'); criteria_args(s); s.add_argument('--location',action='append'); s.add_argument('--include-missing',action='store_true'); c.add_parser('info')
    e=c.add_parser('export',help='Export indexed file records without rehashing'); e.add_argument('--export',required=True); e.add_argument('--format',choices=('csv','json','txt'),default='csv'); e.add_argument('--location',action='append'); e.add_argument('--exclude-missing',action='store_true'); e.add_argument('--exclude-offline',action='store_true')
    h=sp.add_parser('hash'); h.add_argument('files',nargs='+'); h.add_argument('--algorithm',choices=(*ALGORITHMS,'all'),default='sha256')
    i=sp.add_parser('index'); g=i.add_mutually_exclusive_group(required=True); g.add_argument('--all',action='store_true'); g.add_argument('--location',action='append'); i.add_argument('--force',action='store_true'); i.add_argument('--progress',action='store_true')
    i.add_argument('--file-scope',choices=MODES); i.add_argument('--file-types')
    r=sp.add_parser('roots').add_subparsers(dest='action',required=True); a=r.add_parser('add'); a.add_argument('path'); a.add_argument('--label'); r.add_parser('list'); a=r.add_parser('remove'); a.add_argument('label'); a.add_argument('--yes',action='store_true')
    d=sp.add_parser('db').add_subparsers(dest='action',required=True); a=d.add_parser('init'); a.add_argument('--path',required=True); a.add_argument('--yes',action='store_true'); a=d.add_parser('select'); a.add_argument('--path',required=True); d.add_parser('info')
    r.add_parser('status'); a=r.add_parser('reconnect'); a.add_argument('label'); a.add_argument('path'); a.add_argument('--yes',action='store_true')
    a=d.add_parser('backup'); a.add_argument('--path',required=True)
    a=d.add_parser('restore'); a.add_argument('--source',required=True); a.add_argument('--path',required=True); a.add_argument('--yes',action='store_true')
    d.add_parser('check'); d.add_parser('optimise')
    a=sp.add_parser('duplicates'); a.add_argument('--location',action='append'); a.add_argument('--order',choices=['sha','copies','size','total'],default='copies'); a.add_argument('--verify',action='store_true'); export_args(a)
    c=sp.add_parser('config').add_subparsers(dest='action',required=True); c.add_parser('show'); a=c.add_parser('set'); a.add_argument('key',choices=['workers','roots','recursive','case_sensitive','exclude','order','algorithms','file_scope','file_extensions']); a.add_argument('value',help='JSON value')
    return p

def make_criteria(a,cfg):
    vals={k:getattr(a,k) for k in Criteria.__dataclass_fields__ if k!='case_sensitive'}
    vals['case_sensitive']=cfg['case_sensitive'] if a.case_sensitive is None else a.case_sensitive
    c=Criteria(**vals)
    if a.file: reference(c,a.file)
    return c

def display(r,details=False):
    if not details: print(r.path); return
    date=dt.datetime.fromtimestamp(r.mtime_ns/1e9,dt.timezone.utc).isoformat()
    print(f'{r.path!r} | {r.size} bytes | {date} | {r.sha256 or "not calculated"} | {r.status}' + (f' | last hashed {r.last_hashed}' if r.last_hashed else '') + ''.join(f' | {LABELS[a]}: {getattr(r,a)}' for a in ALGORITHMS if a!='sha256' and getattr(r,a)))

def open_db(cfg,readonly=False):
    if not cfg['database']: raise ValueError('No database configured; use db init or db select')
    return cat.connect(cfg['database'],cfg['database_uuid'],readonly)

def run_search(a,cfg):
    c=make_criteria(a,cfg)
    if a.command=='search':
        roots=a.root or cfg['roots']
        if not roots: raise ValueError('Specify --root or configure default roots')
        workers=cfg['workers'] if a.workers is None else a.workers
        types=() if a.all_types else extensions(a.file_types) if a.file_types is not None else extensions(cfg.get('file_extensions',[])) if c.sha is not None and cfg.get('file_scope','All files')!='All files' else ()
        if a.file_types is not None and not types: raise ValueError('Enter at least one file extension')
        results,errors=live(roots,c,file_extensions=types,workers=workers,recursive=cfg['recursive'] if a.recursive is None else a.recursive,exclude=cfg['exclude']+a.exclude,protected=config.protected(cfg),progress=warn if a.progress else None)
        results=sort_results(results,a.order or cfg['order'])
    else:
        with open_db(cfg,True) as (db,_):
            db.execute('BEGIN'); results=cat.search(db,c,a.location,a.order or cfg['order'],a.include_missing)
            missing=cat.unhashed_count(db,c.algorithm,a.location,a.include_missing) if c.sha is not None else 0
        errors=[('catalogue',f'{missing} records lack {LABELS[c.algorithm]}; refresh with that algorithm enabled')] if missing else []
    if a.verify:
        checked=[]
        for r in results:
            try: checked.append(verify(r))
            except OSError as e: errors.append((r.path,str(e))); r.status+='; fresh verification failed'; checked.append(r)
        results=checked
    return results,errors

def export_results(a,results,groups=None):
    if a.export:
        warn(f'Exported to {exports.export(a.export,a.format,results,groups)}')
        if a.format.startswith('manifest'): warn('Manifest records observed digests only; cached digests are not fresh verification. Entries without digests omitted.')

def show_group(g):
    print(f'{g["sha256"]} | {g["copies"]} paths | {g["size"]} bytes each | {g["logical_bytes"]} logical bytes | {g["redundant_logical_bytes"]} redundant logical bytes | {g["verification"]}')
    print(f'  {g["known_identity_count"]} distinct recorded filesystem identities; {g["unknown_identity_count"]} paths with unknown/unconfirmed identity (not physical disk usage)')
    for r in g['files']: display(r,True)

def execute(a,cfg):
    if a.command=='search' or (a.command=='catalogue' and a.action=='search'):
        results,errors=run_search(a,cfg)
        export_results(a,results)
        for r in results: display(r,a.details or a.command=='catalogue' or a.verify)
        for p,e in errors: warn(f'WARNING: {p!r}: {e}')
        warn(f'{len(results)} matches | {len(errors)} errors'+(' | Search incomplete' if errors else ''))
        return 2 if errors else 0 if results else 1
    if a.command=='catalogue' and a.action=='export':
        # A consistent read-only snapshot; never verify or refresh source files.
        with open_db(cfg,True) as (db,_):
            db.execute('BEGIN')
            rows=cat.search(db,Criteria(),a.location,'path',not a.exclude_missing)
            if a.exclude_offline: rows=[r for r in rows if r.availability=='available']
        destination=exports.export(a.export,a.format,rows)
        print(f'Exported {len(rows):,} records to {str(destination)!r} ({a.format.upper()}).')
        return 0
    if a.command=='duplicates':
        with open_db(cfg,True) as (db,_):
            db.execute('BEGIN'); groups,errors=duplicates.groups(db,a.location,a.order,a.verify)
        export_results(a,[r for g in groups for r in g['files']],groups)
        for g in groups: show_group(g)
        for p,e in errors: warn(f'WARNING: {p!r}: {e}')
        warn(f'{len(groups)} groups | {len(errors)} errors')
        return 2 if errors else 0 if groups else 1
    if a.command=='db' and a.action=='restore':
        print(cat.restore(a.source,a.path,a.yes)); return 0
    if a.command=='hash':
        errors=0
        for f in a.files:
            try:
                p=config.absolute(f)
                if a.algorithm=='all':
                    for alg,digest in hash_many(p).items(): print(f'{LABELS[alg]}: {digest}  {p}')
                else: print(f'{hash_many(p,algorithms=(a.algorithm,))[a.algorithm]}  {p}')
            except OSError as e: warn(str(e)); errors+=1
        return 2 if errors else 0
    if a.command=='db' and a.action in ('init','select'):
        p=config.absolute(a.path)
        if a.action=='init':
            if not a.yes: raise ValueError('Database creation requires --yes')
            if p==config.config_path(): raise ValueError('Cannot use configuration path as database')
            cat.initialize(p)
        with cat.connect(p,readonly=True) as (_,meta): cfg.update(database=str(p),database_uuid=meta['uuid'])
        config.save(cfg); print(f'Selected {p} ({cfg["database_uuid"]})'); return 0
    if a.command=='config':
        if a.action=='show': print(json.dumps(cfg,indent=2)); return 0
        v=json.loads(a.value); k=a.key
        if k=='workers' and (type(v) is not int or not 1<=v<=16): raise ValueError('Workers 1–16')
        if k in ('roots','exclude') and (not isinstance(v,list) or not all(isinstance(x,str) and x for x in v)): raise ValueError('Expected JSON array of nonempty strings')
        if k in ('recursive','case_sensitive') and type(v) is not bool: raise ValueError('Expected JSON boolean')
        if k=='order' and v not in ('path','name','size','date'): raise ValueError('Invalid order')
        if k=='algorithms': validate_algorithms(v)
        cfg[k]=v; config.save(cfg); return 0
    readonly=(a.command=='catalogue' or (a.command=='db' and a.action!='optimise') or (a.command=='roots' and a.action in ('list','status')))
    with open_db(cfg,readonly) as (db,meta):
        if a.command=='roots':
            if a.action=='add': cat.add_root(db,a.path,a.label)
            elif a.action=='remove':
                if not a.yes: raise ValueError('Removing catalogue records requires --yes (files are not touched)')
                cat.remove_root(db,a.label)
            elif a.action=='reconnect': cat.reconnect(db,a.label,a.path,a.yes)
            else:
                for r in cat.roots(db): print(f'{r["label"]} | {r["path"]} | {cat.availability(r)} | last scan: {r["status"]} | {r["last_indexed"] or "never"}')
        elif a.command=='index':
            cfg=dict(cfg)
            if a.file_scope is not None: cfg['file_scope']=a.file_scope
            elif a.file_types is not None: cfg['file_scope']='Selective hashing'
            if a.file_types is not None: cfg['file_extensions']=list(extensions(a.file_types))
            scope(cfg.get('file_scope','All files'),cfg.get('file_extensions',[]))
            rows=cat.select_roots(db,a.location)
            if not rows: raise ValueError('No registered locations')
            errors=0
            for r in rows:
                summary=cat.index_root(db,r,cfg,a.force,warn if a.progress else None)
                for p,e in summary.pop('errors'): warn(f'WARNING: {p!r}: {e}'); errors+=1
                print(f'{r["label"]}: '+json.dumps(summary))
            return 2 if errors else 0
        elif a.command=='db' and a.action=='backup': print(cat.backup(db,a.path))
        elif a.command=='db' and a.action=='check':
            issues=cat.integrity(db); print('Integrity check passed' if not issues else '\n'.join(issues)); return 2 if issues else 0
        elif a.command=='db' and a.action=='optimise': db.execute('VACUUM'); print('Catalogue compacted')
        else: print(json.dumps(dict(meta,**cat.info(db),database_bytes=Path(cfg['database']).stat().st_size),indent=2))
    return 0

def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv == ['--guide']:
        from .help_content import guide
        print(guide(),end=''); return 0
    if argv and argv[0].startswith('--') and argv[0] not in ('--help','--version','--tui','--terminal'): argv.insert(0,'search')
    try:
        if not argv or argv in (['--tui'],['--terminal']):
            config.load()  # Validate and migrate preferences on first launch.
            from .terminal import interactive
            if argv != ['--terminal'] and sys.stdin.isatty() and sys.stdout.isatty():
                try:
                    from .tui import launch
                except ImportError:
                    pass
                else:
                    result=launch()
                    if result is not None: return result
                warn('Full-screen TUI unavailable; using numbered menu.')
            return interactive()
        a=parser().parse_args(argv)
        return execute(a,config.load())
    except (KeyboardInterrupt,Cancelled): warn('Interrupted; operation incomplete.'); return 130
    except (OSError,ValueError,sqlite3.Error,KeyError,OverflowError) as e: warn(f'ERROR: {e}'); return 2
