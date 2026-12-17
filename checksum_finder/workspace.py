"""UI-only form definitions. The CLI remains the authority for operations."""
from dataclasses import dataclass, field
from .hashing import ALGORITHMS, LABELS, detect
from .filetypes import MODES, scope, extensions

@dataclass
class Field:
    key: str
    label: str
    value: object = ''
    options: tuple = ()
    multiple: bool = False
    help: str = ''
    def display(self):
        if self.multiple: return ', '.join(LABELS.get(v,v) for v in self.value) or ('(select at least one)' if self.key=='algorithms' else '(all / defaults)')
        if isinstance(self.value,bool): return 'Yes' if self.value else 'No'
        return str(self.value) or '(not set)'

@dataclass
class Form:
    title: str
    fields: list = field(default_factory=list)
    action: str = 'Run'
    description: str = ''
    row: int = 0
    top: int = 0
    def values(self): return {f.key:f.value for f in self.fields}
    def visible(self):
        v=self.values(); out=[]
        for f in self.fields:
            if f.key in ('locations','missing') and v.get('mode')=='Live': continue
            if f.key in ('roots','recursive','live_types') and v.get('mode')=='Catalogue': continue
            if f.key=='term' and v.get('kind')=='Advanced filters': continue
            if f.key.startswith('advanced:') and v.get('kind')!='Advanced filters': continue
            if f.key=='file_extensions' and v.get('file_scope')=='All files': continue
            out.append(f)
        return out
    def selected(self):
        fields=self.visible(); self.row=max(0,min(self.row,len(fields)))
        return fields[self.row] if self.row<len(fields) else None


def search_form(tab,cfg,labels):
    if tab==3:
        return Form('Duplicate discovery',[Field('locations','Storage locations',[],tuple(labels),True),Field('order','Group order','copies',('copies','sha','size','total')),Field('verify','Freshly verify candidates',False,(False,True))], 'Find duplicates','Group recorded SHA-256 and size. Cached groups are not fresh verification.')
    fields=[]
    if tab==0: fields.append(Field('checksum','Checksum',help='32, 40, 64 or 128 hexadecimal characters.'))
    elif tab==2: fields.append(Field('file','Reference file',help='Find copies by SHA-256 and size.'))
    else:
        fields += [Field('kind','Search type','Partial name',('Partial name','Exact name','Wildcard','Extension','Advanced filters')),Field('term','Search term')]
        for key,label in [('sha','Checksum'),('name','Filename contains'),('glob','Wildcard'),('ext','Extension'),('size','Exact bytes'),('min-size','Minimum bytes'),('max-size','Maximum bytes'),('after','From YYYY-MM-DD'),('before','Through YYYY-MM-DD'),('path-contains','Path contains')]:
            fields.append(Field('advanced:'+key,label))
        fields.append(Field('case','Case sensitive',cfg['case_sensitive'],(False,True)))
    fields += [Field('mode','Search mode','Catalogue' if cfg['database'] else 'Live',('Catalogue','Live')),Field('locations','Storage locations',[],tuple(labels),True),Field('missing','Include missing records',False,(False,True)),Field('roots','Directories',list(cfg['roots']),multiple=True,help='Blank uses configured defaults.'),Field('recursive','Recursive',cfg['recursive'],(False,True)),Field('live_types','File extensions (blank = all)',', '.join(cfg.get('file_extensions',[])) if tab in (0,2) and cfg.get('file_scope','All files')!='All files' else '',help='Comma-separated extensions; case-insensitive, e.g. .zip, .tar.gz.'),Field('order','Result order',cfg['order'],('path','name','size','date'))]
    return Form(('Checksum search','Manual search','Reference-file search')[tab],fields,'Search','Edit criteria, then F5 or select Search. Existing results remain until a search succeeds.')


def search_args(tab,form):
    v=form.values()
    if tab==3:
        args=['duplicates','--order',v['order']]
        for label in v['locations']: args+=['--location',label]
        if v['verify']: args+=['--verify']
        return args
    live=v['mode']=='Live'; args=['search','--progress'] if live else ['catalogue','search']
    for val in v['roots' if live else 'locations']: args+=['--root' if live else '--location',val]
    if live:
        args+=['--recursive' if v['recursive'] else '--non-recursive']
        if v['live_types'].strip():
            scope('Selective hashing',v['live_types']); args+=['--file-types',v['live_types']]
        else: args+=['--all-types']
    elif v['missing']: args+=['--include-missing']
    if tab==0:
        digest=v['checksum'].strip(); detect(digest); args+=['--sha',digest]
    elif tab==2:
        if not v['file'].strip(): raise ValueError('Enter a reference file path')
        args+=['--file',v['file']]
    else:
        kind=v['kind']; term=v['term']
        if kind=='Advanced filters':
            for key,val in v.items():
                if key.startswith('advanced:') and val.strip(): args+=['--'+key[9:],val]
        else:
            if not term.strip(): raise ValueError('Enter a search term')
            args += [{'Partial name':'--name','Exact name':'--name','Wildcard':'--glob','Extension':'--ext'}[kind],term]
            if kind=='Exact name': args+=['--exact']
        args+=['--case-sensitive' if v['case'] else '--ignore-case']
    return args+['--order',v['order']]

ADMIN_HELP={
 'locations':'Inspect registered paths, current availability and last scan. Enter to load.',
 'add':'Register a directory and optional friendly label. Registration does not index files.',
 'remove':'Remove the registration and its cached records only. Source files are untouched.',
 'reconnect':'Associate an existing catalogue location with its intended directory at a new path. Confirm identity yourself.',
 'index':'Incremental refresh reuses unchanged checksums. Full checksum recalculation reads all eligible files again.',
 'export':'Export cached file records without rehashing. Offline includes unavailable or identity-mismatched locations. All four checksum columns are retained.',
 'info':'Inspect catalogue identity, record counts and checksum coverage. Enter to load.',
 'init':'Create a new catalogue at a new path and select it. Existing files are not overwritten.',
 'select':'Select an existing compatible catalogue. Its identity is checked.',
 'backup':'Create a consistent SQLite backup at a new path.',
 'restore':'Restore to a new database path without replacing or selecting the active catalogue.',
 'check':'Check catalogue schema and SQLite integrity.',
 'optimise':'Compact the active catalogue with SQLite VACUUM.',
 'config':'Review current preferences. Use Edit preferences to change them.',
 'set':'Edit typed preferences directly. Changes are saved together.',
 'hash':'Calculate one or all supported checksums for a selected file.',
 'help':'Read the bundled user guide. F1 also opens help while browsing or editing a workspace.',
 'about':'Checksum Finder: offline checksum discovery. MD5 and SHA-1 are legacy lookup algorithms, not secure integrity proofs.'}


def admin_form(cmd,cfg,labels):
    location=lambda multiple=False: Field('location','Storage locations' if multiple else 'Storage location',[] if multiple else (labels[0] if labels else ''),tuple(labels),multiple)
    path=lambda key='path',label='Path': Field(key,label)
    type_fields=lambda: [Field('file_scope','File-type scope',cfg.get('file_scope','All files'),MODES,help='Selective hashing catalogues all files. Selective indexing adds only matching types.'),Field('file_extensions','Extensions',', '.join(cfg.get('file_extensions',[])),help='Comma-separated extensions, e.g. .zip, .tar.gz, .exe.')]
    fields={
        'add':[path(label='Directory path'),Field('label','Label (optional)')],
        'remove':[location()], 'reconnect':[location(),path(label='New directory path')],
        'index':[location(True),Field('method','Refresh method','Incremental refresh',('Incremental refresh','Full checksum recalculation')),Field('algorithms','Indexing algorithms',list(cfg['algorithms']),ALGORITHMS,True)]+type_fields(),
        'export':[Field('format','Format','CSV',('CSV','JSON','TXT')),location(True),Field('offline','Include offline locations',True,(False,True)),Field('missing','Include missing records',True,(False,True)),path(label='Destination file')],
        'init':[path(label='New database path')], 'select':[path(label='Existing database path')], 'backup':[path(label='New backup path')],
        'restore':[path('source','Backup path'),path(label='New database path')],
        'hash':[path(label='File path'),Field('algorithm','Algorithm','all',(*ALGORITHMS,'all'))],
        'set':[Field('workers','Hashing workers',str(cfg['workers']),tuple(str(n) for n in range(1,17))),Field('roots','Default search directories',list(cfg['roots']),multiple=True),Field('recursive','Recursive searches',cfg['recursive'],(False,True)),Field('case_sensitive','Case sensitive',cfg['case_sensitive'],(False,True)),Field('exclude','Exclusion patterns',list(cfg['exclude']),multiple=True),Field('order','Result order',cfg['order'],('path','name','size','date')),Field('algorithms','Indexing algorithms',list(cfg['algorithms']),ALGORITHMS,True)]+type_fields()
    }.get(cmd,[])
    return Form({'index':'Index / refresh','set':'Edit preferences','hash':'Calculate checksums','add':'Register location','remove':'Remove registration','reconnect':'Reconnect location','init':'Initialise database','select':'Select database','backup':'Backup database','restore':'Restore database','locations':'Storage locations','info':'Catalogue information','export':'Export catalogue','check':'Check database','optimise':'Optimise database'}.get(cmd,cmd.capitalize()),fields,{'index':'Start indexing','set':'Save preferences','export':'Export catalogue'}.get(cmd,'Run operation'),ADMIN_HELP[cmd])


def catalogue_export_args(form):
    v=form.values()
    if not v['path'].strip(): raise ValueError('Enter a destination file')
    args=['catalogue','export','--format',v['format'].lower(),'--export',v['path']]
    for label in v['location']: args+=['--location',label]
    if not v['offline']: args+=['--exclude-offline']
    if not v['missing']: args+=['--exclude-missing']
    return args
