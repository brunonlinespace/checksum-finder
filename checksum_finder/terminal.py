"""Interactive interface backed by the same CLI and engine."""
import json
import sqlite3
from . import VERSION, config, actions, exports, duplicates, help_content
from .filetypes import MODES
from .cli import open_db, show_group
from .search import checked_result
from .cli import parser, execute, run_search, display, warn
from .search import verify, sort_results
from .hashing import Cancelled, ALGORITHMS, LABELS

def ask(prompt): return input(prompt).strip()
def yes(prompt): return ask(prompt+' [y/N] ').lower()=='y'

def search_menu(choice,cfg,reference_path=None):
    mode=ask('1. Live search  2. Catalogue search  0. Back: ')
    if mode not in ('1','2'): return
    args=['search'] if mode=='1' else ['catalogue','search']
    if mode=='1':
        print('Enter one directory per line; blank finishes (configured defaults if none).')
        while (root:=ask('Directory: ')): args+=['--root',root]
        if not yes('Recursive search?'): args+=['--non-recursive']
        else: args+=['--recursive']
        args+=['--progress']
    else:
        while (label:=ask('Location label (blank for all/finish): ')): args+=['--location',label]
    if choice=='1': args+=['--sha',ask('Checksum (32/40/64/128 hex): ')]
    elif choice=='2': args+=['--file',reference_path or ask('Reference file: ')]
    elif choice=='3':
        kind=ask('1. Partial name  2. Exact name  3. Wildcard  4. Extension: ')
        if kind not in ('1','2','3','4'): return
        args += [{'1':'--name','2':'--name','3':'--glob','4':'--ext'}[kind],ask('Search term: ')]
        if kind=='2': args+=['--exact']
    else:
        for flag,prompt in [('--sha','Checksum'),('--name','Filename contains'),('--glob','Wildcard'),('--ext','Extension'),('--size','Exact bytes'),('--min-size','Minimum bytes'),('--max-size','Maximum bytes'),('--after','From date YYYY-MM-DD'),('--before','Through date YYYY-MM-DD'),('--path-contains','Path contains')]:
            if (value:=ask(prompt+' (optional): ')): args += [flag,value]
    args+=['--case-sensitive' if yes('Case-sensitive names?') else '--ignore-case']
    if mode=='1' and (choice in ('1','2') or '--sha' in args):
        types=ask('File extensions (comma-separated; blank uses defaults; * = all): ')
        if types=='*': args+=['--all-types']
        elif types: args+=['--file-types',types]
    a=parser().parse_args(args); results,errors=run_search(a,cfg)
    for p,e in errors: warn(f'WARNING: {p!r}: {e}')
    print(f'{len(results)} matches; {len(errors)} errors'+(' (incomplete)' if errors else ''))
    result_list(results,cfg)

def export_destination(path,fmt):
    try: return str(exports.destination(path,fmt))
    except exports.ExtensionConflict as exc:
        return str(exc.suggested) if yes(f'Use {exc.suggested.name} instead?') else None

def export_menu(results,groups=None):
    fmt=ask("Format txt/csv/json/manifest/manifest-md5/manifest-sha1/manifest-sha512: ")
    if fmt not in exports.FORMATS: return
    if fmt.startswith("manifest"): print("Cached digests are not fresh verification; unhashed entries omitted.")
    path=export_destination(ask("New destination file: "),fmt)
    if path: print(exports.export(path,fmt,results,groups))

def result_list(results,cfg):
    if not results: return
    page=0; size=30
    while True:
        for i,r in enumerate(results[page*size:(page+1)*size],page*size+1): print(f'{i}. {r.path!r} [{r.status}]')
        action=ask('Result number / n next / p previous / s sort / e export / blank back: ')
        if not action: return
        if action=='n': page=min(page+1,(len(results)-1)//size)
        elif action=='p': page=max(0,page-1)
        elif action=='e': export_menu(results)
        elif action=='s':
            order=ask('path/name/size/date: ')
            if order in ('path','name','size','date'): results=sort_results(results,order); page=0
        elif action.isdecimal() and 1<=int(action)<=len(results):
            idx=int(action)-1
            results[idx]=result_actions(results[idx],cfg)

def result_actions(r,cfg):
    while True:
        display(r,True)
        action=ask('1 Properties  2 Verify checksums  3 Find other copies  4 Copy path  5 Copy checksum  6 Open file  7 Open folder  8 Export  0 Back: ')
        if action in ('0',''): return r
        if action=='1': display(r,True)
        elif action=='2': r=verify(r)
        elif action=='3':
            checked_result(r); search_menu('2',cfg,r.path)
        elif action in ('4','5'):
            alg=(ask('Algorithm md5/sha1/sha256/sha512 [sha256]: ') or 'sha256') if action=='5' else 'sha256'
            if alg not in ALGORITHMS: raise ValueError('Invalid algorithm')
            value=r.path if action=='4' else getattr(r,alg)
            if not value: print('Checksum not calculated')
            elif actions.copy_text(value): print('Copied')
            else: print(value)
        elif action in ('6','7'): actions.open_result(r,action=='7')
        elif action=='8': export_menu([r])

def duplicate_menu(cfg):
    labels=[]
    while (label:=ask('Location label (blank for all/finish): ')): labels.append(label)
    order=ask('Order copies/sha/size/total (blank copies): ') or 'copies'
    if order not in ('copies','sha','size','total'): raise ValueError('Invalid order')
    fresh=yes('Freshly verify candidate copies?')
    with open_db(cfg,True) as (db,_):
        db.execute('BEGIN'); groups,errors=duplicates.groups(db,labels,order,fresh)
    for p,e in errors: warn(f'WARNING: {p!r}: {e}')
    print(f'{len(groups)} groups; {len(errors)} errors')
    while groups:
        for i,g in enumerate(groups,1): print(f'{i}. {g["sha256"]} | {g["copies"]} paths | {g["logical_bytes"]} logical bytes')
        a=ask('Group number / e export all / blank back: ')
        if not a: return
        if a=='e': export_menu([r for g in groups for r in g['files']],groups)
        elif a.isdecimal() and 1<=int(a)<=len(groups):
            g=groups[int(a)-1]; show_group(g); result_list(list(g['files']),cfg)

def interactive():
    while True:
        print(f'\nChecksum Finder {VERSION} — Checksum File Discovery\n'
              ' 1. Find by Checksum\n 2. Find by Reference File\n 3. Manual File Search\n 4. Advanced Search\n 5. Find Duplicates\n 6. Calculate checksums\n'
              ' 7. Index / Refresh Locations\n 8. Manage Storage Locations\n 9. Catalogue Information\n10. Database Management\n11. Configuration\n12. About\n13. Export catalogue\n14. Help\n 0. Exit')
        try:
            choice=ask('Selection: ')
            if choice=='0': return 0
            if choice=='14':
                topics=help_content.chapters()
                while True:
                    print('\nUser guide — chapters')
                    for i,(title,_) in enumerate(topics,1): print(f'{i}. {title}')
                    number=ask('Chapter (0 = Back): ')
                    if number=='0': break
                    if number.isdecimal() and 1<=int(number)<=len(topics):
                        title,lines=topics[int(number)-1]; print('\n'+title+'\n'+'\n'.join(lines)); ask('Enter to return to chapters: ')
                continue
            cfg=config.load(); args=None
            if choice in ('1','2','3','4'): search_menu(choice,cfg)
            elif choice=='5': duplicate_menu(cfg)
            elif choice=='6': args=['hash',ask('File: '),'--algorithm',ask('md5/sha1/sha256/sha512/all [all]: ') or 'all']
            elif choice=='7':
                label=ask('Location label (blank for all): '); args=['index','--location',label] if label else ['index','--all']; args+=['--progress']
                if yes('Full checksum recalculation instead of incremental refresh?'): args+=['--force']
                selected=ask('File scope: 1 All files / 2 Selective hashing / 3 Selective indexing (blank = defaults): ')
                if selected in ('1','2','3'):
                    args+=['--file-scope',MODES[int(selected)-1]]
                    if selected!='1': args+=['--file-types',ask('Comma-separated extensions: ')]
                elif selected: raise ValueError('Invalid file scope')
            elif choice=='8':
                sub=ask('1. List/status  2. Register  3. Remove  4. Reconnect  0. Back: ')
                if sub=='1': args=['roots','list']
                elif sub=='2':
                    path=ask('Directory: '); label=ask('Label (optional): '); args=['roots','add',path]+(['--label',label] if label else [])
                elif sub=='3':
                    label=ask('Label: ')
                    if yes('Remove registration and its catalogue records (not files)?'): args=['roots','remove',label,'--yes']
                elif sub=='4':
                    label=ask('Existing label: '); path=ask('New path: ')
                    if yes('Confirm this is the intended storage location (cached records retained)?'): args=['roots','reconnect',label,path,'--yes']
            elif choice=='9': args=['catalogue','info']
            elif choice=='10':
                sub=ask('1. Information  2. Initialise DB  3. Select DB  4. Backup  5. Restore  6. Check  7. Optimise  0. Back: ')
                if sub=='1': args=['db','info']
                elif sub=='2':
                    path=ask('New database path: ')
                    if yes('Create new database?'): args=['db','init','--path',path,'--yes']
                elif sub=='3': args=['db','select','--path',ask('Existing database path: ')]
                elif sub=='4': args=['db','backup','--path',ask('New backup path: ')]
                elif sub=='5':
                    source=ask('Backup path: '); path=ask('New database path: ')
                    if yes('Restore to new path without changing active database?'): args=['db','restore','--source',source,'--path',path,'--yes']
                elif sub=='6': args=['db','check']
                elif sub=='7' and yes('Compact database?'): args=['db','optimise']
            elif choice=='11':
                sub=ask('1. Show configuration  2. Set preference  0. Back: ')
                if sub=='1': args=['config','show']
                elif sub=='2': args=['config','set',ask('workers/roots/recursive/case_sensitive/exclude/order/algorithms/file_scope/file_extensions: '),ask('JSON value: ')]
            elif choice=='12': print(help_content.about())
            elif choice=='13':
                fmt=ask('Format csv/json/txt [csv]: ') or 'csv'
                args=['catalogue','export','--format',fmt]
                while (label:=ask('Location label (blank for all/finish): ')): args+=['--location',label]
                if yes('Exclude offline locations?'): args+=['--exclude-offline']
                if yes('Exclude missing records?'): args+=['--exclude-missing']
                destination=ask('New destination file (blank cancels): ')
                if destination: destination=export_destination(destination,fmt)
                if destination: args+=['--export',destination]
                else: args=None
            if args: execute(parser().parse_args(args),cfg)
        except EOFError: return 0
        except (KeyboardInterrupt,Cancelled): warn('\nInterrupted; operation incomplete.')
        except SystemExit: pass
        except (OSError,ValueError,sqlite3.Error,KeyError,OverflowError) as e: warn(f'ERROR: {e}')
