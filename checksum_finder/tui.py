"""Full-screen front end. Visual reference: LinSpectacles TUI; no imported host code."""
import curses
import datetime as dt
import io
import time
import json
import os
import sqlite3
import textwrap
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import dataclass, field
from pathlib import Path
from . import VERSION, actions, config, duplicates, exports, help_content
from .filetypes import scope, extensions
from .cli import parser, execute, run_search, open_db
from .hashing import Cancelled, ALGORITHMS, LABELS, detect
from .search import checked_result, sort_results, verify
from . import workspace as ws, catalogue as cat
from .hashing import validate_algorithms

TABS = ('Checksum', 'Manual', 'Reference', 'Duplicates', 'Catalogue', 'Configuration')
ERRORS = (OSError, ValueError, sqlite3.Error, KeyError, OverflowError)
ENTER = (10, 13, curses.KEY_ENTER)

class Back(Exception): pass

class ProgressLog(io.StringIO):
    def __init__(self, notify):
        super().__init__(); self.notify=notify; self.pending=''
    def write(self, text):
        count=super().write(text); self.pending+=text
        while '\n' in self.pending:
            line,self.pending=self.pending.split('\n',1)
            if line: self.notify(line)
        return count


def clean(value):
    """Do not send terminal control characters from filesystem names to curses."""
    return ''.join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))


def tab_layout(width):
    rows = [[]]; x = 0
    for i, name in enumerate(TABS):
        label = f' [{i+1}] {name} '
        if rows[-1] and x + len(label) > width:
            rows.append([]); x = 0
        rows[-1].append((i, x, label)); x += len(label) + 1
    return rows


@dataclass
class Item:
    label: str
    detail: str = ''
    result: object = None
    group: object = None
    command: str = ''


@dataclass
class View:
    items: list = field(default_factory=list)
    row: int = 0
    top: int = 0
    detail_top: int = 0
    status: str = 'Press S to edit criteria; F5 to run.'
    query: list | None = None
    errors: list = field(default_factory=list)
    parent: object = None

    def move(self, delta):
        self.row = max(0, min(len(self.items)-1, self.row + delta))
        self.detail_top = 0

    def visible(self, height):
        self.top = max(0, min(self.top, max(0, len(self.items)-height)))
        if self.row < self.top: self.top = self.row
        if self.row >= self.top + height: self.top = self.row-height+1
        return range(self.top, min(len(self.items), self.top+height))


def result_detail(r):
    date = dt.datetime.fromtimestamp(r.mtime_ns/1e9, dt.timezone.utc).isoformat()
    return '\n'.join((f'Name: {clean(Path(r.path).name)}', f'Path: {clean(r.path)}',
        f'Size: {r.size:,} bytes', f'Modified (UTC): {date}',
        f'Location: {clean(r.location or "Live filesystem")}', f'Availability: {r.availability or "unknown"}',
        f'Status: {r.status}', f'Last hashed: {r.last_hashed or "not recorded"}', '',
        *(line for a in ALGORITHMS for line in (LABELS[a]+':',getattr(r,a) or 'Not calculated')), '', 'Cached values are not fresh verification.'))


class Screen:
    def __init__(self, win):
        self.win = win; self.tab = 0; self.views = [View() for _ in TABS]
        self.views[3].status = 'Press S to edit duplicate-discovery criteria.'
        self.views[4] = self.menu_view([
            ('Storage locations', 'locations'), ('Register location', 'add'), ('Remove registration', 'remove'),
            ('Reconnect location', 'reconnect'), ('Index / refresh', 'index'), ('Catalogue information', 'info'),
            ('Export catalogue', 'export'),
            ('Initialise database', 'init'), ('Select database', 'select'), ('Backup database', 'backup'),
            ('Restore database', 'restore'), ('Check database', 'check'), ('Optimise database', 'optimise')])
        self.views[5] = self.menu_view([('Show configuration', 'config'), ('Edit preferences', 'set'),
            ('Calculate checksums', 'hash'), ('Help', 'help'), ('About', 'about')])
        self.green = self.cyan = self.white = self.normal = 0
        self.help_accent = curses.A_BOLD
        self.notice = ''; self.page = 1
        self.forms = {}; self.admin_output = {}; self.active_form = None; self.operation = None
        self.progress_lines = []; self.progress_started = None; self.last_progress_draw=0

    @staticmethod
    def menu_view(entries):
        return View([Item(label, ws.ADMIN_HELP[cmd], command=cmd) for label,cmd in entries], status='Select an operation; Enter to run.')

    @property
    def view(self): return self.views[self.tab]

    def put(self, y, x, value, attr=None, limit=None):
        h,w = self.win.getmaxyx()
        if not (0 <= y < h and 0 <= x < w-1): return
        try: self.win.addnstr(y,x,clean(value),min(w-x-1, limit if limit is not None else w-x-1),self.normal if attr is None or attr==0 else attr)
        except curses.error: pass

    def setup(self):
        self.win.keypad(True)
        try: curses.curs_set(0)
        except curses.error: pass
        if curses.has_colors():
            try:
                curses.start_color()
                curses.init_pair(1,curses.COLOR_BLACK,curses.COLOR_CYAN)
                curses.init_pair(2,curses.COLOR_GREEN,curses.COLOR_BLACK)
                curses.init_pair(3,curses.COLOR_BLACK,curses.COLOR_WHITE)
                self.green=curses.color_pair(2); self.cyan=curses.color_pair(1); self.white=curses.color_pair(3)
                curses.init_pair(4,curses.COLOR_WHITE,curses.COLOR_BLACK)
                self.normal=curses.color_pair(4)
                self.win.bkgd(' ',self.normal)
                if curses.COLOR_PAIRS > 5:
                    curses.init_pair(5,curses.COLOR_CYAN,curses.COLOR_BLACK)
                    self.help_accent=curses.color_pair(5)
            except curses.error: pass
        self.green |= curses.A_BOLD
        self.cyan = self.cyan or curses.A_REVERSE
        self.white = (self.white or curses.A_REVERSE) | curses.A_BOLD

    def draw(self):
        self.win.erase(); h,w = self.win.getmaxyx()
        if h < 12 or w < 60:
            self.put(0,0,'Terminal too small (minimum 60 x 12). Resize or Q to quit.',self.green)
            self.win.refresh(); return False
        self.put(0,0,f' Checksum Finder {VERSION} — Checksum File Discovery',self.green)
        tabs=tab_layout(w-1)
        for y,row in enumerate(tabs,1):
            for i,x,label in row: self.put(y,x,label,self.white if i==self.tab else self.green)
        y=len(tabs)+1; v=self.view; split=int(w*.38)
        self.put(y,0,'─'*(w-1),self.green)
        self.put(y+1,0,v.status,self.green)
        start=y+3; self.page=max(1,h-start-3)
        self.put(y+2,0,f' {"Results" if self.tab<4 else TABS[self.tab]} ({len(v.items)})',self.green,split-1)
        heading = 'File details' if self.tab<3 else 'Duplicate details' if self.tab==3 else 'Operation workspace'
        self.put(y+2,split+2,heading,self.green)
        for line in range(y+2,h-3): self.put(line,split,'│',self.green)
        for pos,i in enumerate(v.visible(self.page),start):
            self.put(pos,0,v.items[i].label.ljust(split-1),self.cyan if i==v.row else 0,split-1)
        if v.items:
            item=v.items[v.row]; detail=result_detail(item.result) if item.result is not None else item.detail
        else: detail=('No matches.\nPress S to change criteria or R to repeat.' if v.query else 'Press S or Right to edit search criteria.\nUse F5 to run the search.') if self.tab<4 else ''
        if self.tab>=4 and v.items:
            cmd=v.items[v.row].command
            detail=(self.admin_output[cmd]+'\n\n'+v.items[v.row].detail) if cmd in self.admin_output else v.items[v.row].detail+'\n\nEnter or Right to open this workspace.'
            if cmd in ('index','set','config') and cmd not in self.admin_output:
                try:
                    cfg=config.load()
                    if cmd=='index': detail+='\n\nDefault algorithms: '+', '.join(LABELS[a] for a in cfg['algorithms'])+'\nDefault method: Incremental refresh'
                    else: detail+='\n\n'+'\n'.join(f'{k}: {value}' for k,value in cfg.items())
                except ERRORS as exc: detail+='\n'+str(exc)
        if self.tab<4 and v.query and v.parent is None:
            detail=self.criteria_summary(v.query)+'\n\n'+detail
        elif self.tab<4 and not v.items:
            form=self.forms.get(self.tab)
            if form is None:
                try: form=ws.search_form(self.tab,config.load(),[])
                except ERRORS: form=None
            if form: detail=form.title+'\n'+ '\n'.join(self.form_lines(form))+'\n\n'+detail
            self.put(y+2,split+2,'Search workspace',self.green)
        lines=[]
        for line in detail.split('\n'):
            lines.extend(textwrap.wrap(clean(line),max(1,w-split-4),replace_whitespace=False,drop_whitespace=False) or [''])
        v.detail_top=max(0,min(v.detail_top,max(0,len(lines)-self.page)))
        for pos,line in enumerate(lines[v.detail_top:v.detail_top+self.page],start): self.put(pos,split+2,line)
        self.put(h-3,0,self.notice or ('! = search errors; [ / ] scroll details' if v.errors else '[ / ] scroll details'),self.green)
        self.put(h-2,0,'Tab/Shift-Tab · 1-6 · Up/Down · Enter/Right · F1 Help · Q Quit',self.green)
        keys='S Criteria · F5 Run · R Repeat · V Verify · E Export · O Sort' if self.tab<3 else 'S Criteria · F5 Run · R Repeat · E Export · Enter Members' if self.tab==3 else 'Enter/Right Open workspace · R Index' if self.tab==4 else 'Enter/Right Open workspace'
        if v.parent is not None: keys='Esc Groups · Enter Actions · V Verify · E Export'
        self.put(h-1,0,keys,self.green)
        self.win.refresh(); return True

    @staticmethod
    def criteria_summary(args):
        a=parser().parse_args(args)
        if a.command=='duplicates': return 'Scope: '+', '.join(a.location or ['All locations'])+' | '+a.order
        parts=['Scope: '+', '.join((a.root if a.command=='search' else a.location) or ['Defaults / all'])]
        for key,label in [('sha','Checksum'),('file','Reference'),('name','Name'),('glob','Wildcard'),('ext','Extension'),('file_types','File types'),('size','Bytes'),('min_size','Min bytes'),('max_size','Max bytes'),('after','From'),('before','Through'),('path_contains','Path')]:
            val=getattr(a,key,None)
            if val is not None: parts.append(f'{label}: {val}')
        return '\n'.join(parts)

    def pane(self,title,lines,footer,offset=0,selected=None):
        # Keep title, tabs and left-hand context visible during every operation.
        ready=self.draw(); h,w=self.win.getmaxyx(); x=int(w*.38)+2
        if not ready: return 0,0,max(1,w-1),1
        y=len(tab_layout(w-1))+3; width=max(1,w-x-1); page=max(1,h-y-3)
        for pos in range(y,h-3): self.put(pos,x,' '*width)
        self.put(y,x,title,self.green,width)
        for pos,line in enumerate(lines[offset:offset+max(1,page-1)],y+1):
            self.put(pos,x,line.ljust(width),self.cyan if selected==offset+pos-y-1 else 0,width)
        for pos in (h-2,h-1): self.put(pos,0,' '*(w-1))
        self.put(h-2,0,footer,self.green); self.win.refresh()
        return y+1,x,width,max(1,page-1)

    def dialog(self,title,lines):
        offset=0
        while True:
            h,w=self.win.getmaxyx(); width=max(1,w-int(w*.38)-4); page=max(1,h-len(tab_layout(w-1))-7)
            wrapped=[]
            for line in lines: wrapped.extend(textwrap.wrap(clean(line),width,drop_whitespace=False) or [''])
            offset=min(max(0,offset),max(0,len(wrapped)-page))
            self.pane(title,wrapped,'Up/Down · PgUp/PgDn · Enter/Esc back',offset)
            k=self.win.getch()
            if k in (*ENTER,27,ord('q')): return
            if k==curses.KEY_DOWN: offset+=1
            elif k==curses.KEY_UP: offset-=1
            elif k==curses.KEY_NPAGE: offset+=page
            elif k==curses.KEY_PPAGE: offset-=page

    def prompt(self,title,default='',required=False):
        value=list(default); pos=len(value)
        try: curses.curs_set(1)
        except curses.error: pass
        try:
            while True:
                h,w=self.win.getmaxyx(); width=max(1,w-int(w*.38)-5)
                start=max(0,pos-width+1); shown=''.join(value[start:start+width])
                y,x,_,_=self.pane(title,[shown,'Enter confirms; Ctrl-U clears.'],'Edit value · Enter confirm · Esc cancel')
                try: self.win.move(min(y,h-1),min(w-2,x+pos-start))
                except curses.error: pass
                self.win.refresh(); k=self.win.get_wch()
                if k in ('\n','\r',curses.KEY_ENTER):
                    result=''.join(value).strip()
                    if result or not required: return result
                elif k=='\x1b': raise Back()
                elif k=='\x15': value=[]; pos=0
                elif k in ('\b','\x7f',curses.KEY_BACKSPACE):
                    if pos: pos-=1; value.pop(pos)
                elif k==curses.KEY_DC:
                    if pos<len(value): value.pop(pos)
                elif k==curses.KEY_LEFT: pos=max(0,pos-1)
                elif k==curses.KEY_RIGHT: pos=min(len(value),pos+1)
                elif k==curses.KEY_HOME: pos=0
                elif k==curses.KEY_END: pos=len(value)
                elif isinstance(k,str) and k.isprintable(): value.insert(pos,k); pos+=1
        finally:
            try: curses.curs_set(0)
            except curses.error: pass

    def choose(self,title,choices,default=0):
        if not choices: raise ValueError('No available choices')
        while True:
            h,w=self.win.getmaxyx(); page=max(1,h-len(tab_layout(w-1))-7)
            top=max(0,default-page+1)
            self.pane(title,[f'{i+1}. {v}' for i,v in enumerate(choices)],'Up/Down · Enter select · Esc cancel',top,default)
            k=self.win.getch()
            if k==27: raise Back()
            if k in ENTER: return default
            if k==curses.KEY_UP: default=(default-1)%len(choices)
            elif k==curses.KEY_DOWN: default=(default+1)%len(choices)
            elif ord('1')<=k<=ord('9') and k-ord('1')<len(choices): return k-ord('1')

    def confirm(self,title): return self.choose(title,('No','Yes'))==1

    def repeat(self,title):
        values=[]
        while True:
            v=self.prompt(title+' (blank finishes)')
            if not v: return values
            values.append(v)

    def progress(self,message):
        if self.progress_started is None: self.progress_started=time.monotonic(); self.progress_lines=[]
        self.progress_lines.append(message); self.progress_lines=self.progress_lines[-100:]
        elapsed=time.monotonic()-self.progress_started
        now=time.monotonic()
        if len(self.progress_lines)>1 and now-self.last_progress_draw<0.08: return
        self.last_progress_draw=now
        h,w=self.win.getmaxyx(); page=max(1,h-len(tab_layout(w-1))-9)
        self.pane(self.operation or 'Working', [f'Elapsed: {elapsed:.1f} s',*self.progress_lines[-page:]], 'Ctrl-C interrupts the active operation')

    def labels(self):
        cfg=config.load()
        if not cfg['database']: return []
        with open_db(cfg,True) as (db,_): return [r['label'] for r in cat.roots(db)]

    def get_search_form(self,tab):
        cfg=config.load()
        try: labels=self.labels()
        except ERRORS: labels=[]
        if tab not in self.forms: self.forms[tab]=ws.search_form(tab,cfg,labels)
        form=self.forms[tab]
        for f in form.fields:
            if f.key=='locations': f.options=tuple(labels)
        return form

    @staticmethod
    def form_lines(form):
        lines=[]
        for f in form.visible():
            label=f'{f.label}: {f.display()}'
            if (f.key=='checksum' or f.key=='advanced:sha') and f.value:
                try: label+=f' [{LABELS[detect(f.value.strip())]}]'
                except ValueError: label+=' [invalid or incomplete]'
            lines.append(label)
        return lines+['[ '+form.action+' ]']

    def edit_text(self,form,f):
        # Keep the other fields in view while editing this row.
        value=list(str(f.value)); pos=len(value)
        try: curses.curs_set(1)
        except curses.error: pass
        try:
            while True:
                h,w=self.win.getmaxyx(); width=max(1,w-int(w*.38)-3)
                lines=self.form_lines(form); prefix=f.label+': '
                if len(prefix)>width//2: prefix=prefix[:max(1,width//2-1)]+' '
                available=max(1,width-len(prefix)-1); start=max(0,pos-available+1)
                lines[form.row]=prefix+''.join(value[start:start+available])
                y,x,_,page=self.pane(form.title,lines,'Editing · Enter confirms · Esc cancels · Ctrl-U clears',form.top,form.row)
                if f.key in ('checksum','advanced:sha'):
                    digest=''.join(value).strip()
                    try: hint='Detected: '+LABELS[detect(digest)]
                    except ValueError: hint=f'{len(digest)} characters · 32 / 40 / 64 / 128 hexadecimal required'
                    self.put(h-1,0,hint,self.green)
                try: self.win.move(min(h-1,y+form.row-form.top),min(w-2,x+len(prefix)+pos-start))
                except curses.error: pass
                self.win.refresh(); k=self.win.get_wch()
                if k in ('\n','\r',curses.KEY_ENTER): f.value=''.join(value).strip(); return
                if k=='\x1b': raise Back()
                if k=='\x15': value=[]; pos=0
                elif k in ('\b','\x7f',curses.KEY_BACKSPACE):
                    if pos: pos-=1; value.pop(pos)
                elif k==curses.KEY_DC:
                    if pos<len(value): value.pop(pos)
                elif k==curses.KEY_LEFT: pos=max(0,pos-1)
                elif k==curses.KEY_RIGHT: pos=min(len(value),pos+1)
                elif k==curses.KEY_HOME: pos=0
                elif k==curses.KEY_END: pos=len(value)
                elif isinstance(k,str) and k.isprintable(): value.insert(pos,k); pos+=1
        finally:
            try: curses.curs_set(0)
            except curses.error: pass

    def edit_field(self,f,form=None):
        if f.multiple:
            values=list(f.value)
            if f.options:
                while True:
                    options=list(f.options)+[v for v in values if v not in f.options]
                    labels=[('[x] ' if v in values else '[ ] ')+LABELS.get(v,v) for v in options]+['Done']
                    i=self.choose(f.label,labels,len(labels)-1)
                    if i==len(options): break
                    val=options[i]
                    if val in values: values.remove(val)
                    else: values.append(val)
            else:
                if f.key in ('location','locations'): raise ValueError('No registered locations')
                while True:
                    options=['Add value',*['Remove: '+v for v in values],'Done']
                    i=self.choose(f.label,options,len(options)-1)
                    if i==len(options)-1: break
                    if i==0:
                        v=self.prompt('New value',required=True)
                        if v not in values: values.append(v)
                    else: values.pop(i-1)
            f.value=values
        elif f.options:
            f.value=f.options[self.choose(f.label,[('Yes' if x else 'No') if isinstance(x,bool) else LABELS.get(x,x) for x in f.options],f.options.index(f.value) if f.value in f.options else 0)]
        elif f.key=='location': raise ValueError('No registered locations')
        else:
            if form is not None: self.edit_text(form,f)
            else: f.value=self.prompt(f.label,str(f.value))

    def edit_form(self,form,submit):
        self.active_form=form; error=''
        try:
            while True:
                fields=form.visible(); form.selected(); h,w=self.win.getmaxyx(); page=max(1,h-len(tab_layout(w-1))-7)
                form.top=max(0,min(form.top,max(0,len(fields)+1-page)))
                if form.row<form.top: form.top=form.row
                if form.row>=form.top+page: form.top=form.row-page+1
                lines=self.form_lines(form)
                selected=form.selected()
                self.pane(form.title,lines,'Up/Down · Enter edit/run · F5 run · F1 Help · Esc back',form.top,form.row)
                self.put(h-1,0,(error or (selected.help if selected and selected.help else form.description)),self.green)
                self.win.refresh(); k=self.win.getch(); error=''
                if k==curses.KEY_F1: self.show_help(); continue
                if k in (27,curses.KEY_LEFT): return False
                if k==curses.KEY_UP: form.row=max(0,form.row-1)
                elif k==curses.KEY_DOWN: form.row=min(len(fields),form.row+1)
                elif k==curses.KEY_PPAGE: form.row=max(0,form.row-page)
                elif k==curses.KEY_NPAGE: form.row=min(len(fields),form.row+page)
                elif k==curses.KEY_HOME: form.row=0
                elif k==curses.KEY_END: form.row=len(fields)
                elif k in (*ENTER,curses.KEY_F5):
                    try:
                        if k==curses.KEY_F5 or selected is None:
                            submit(form); return True
                        self.edit_field(selected,form)
                    except Back: error='Edit cancelled.'
                    except ERRORS as exc: error=str(exc); self.notice=error
                    except SystemExit: error='Invalid parameters; review the fields.'
        finally: self.active_form=None

    def search_args(self,tab,reference=None):
        form=self.get_search_form(tab)
        if reference is not None:
            next(f for f in form.fields if f.key=='file').value=reference
        args=[]
        if not self.edit_form(form,lambda f: args.extend(ws.search_args(tab,f))): raise Back()
        return args

    def load_search(self,args):
        self.progress('Searching…'); cfg=config.load(); log=ProgressLog(self.progress)
        with redirect_stderr(log): results,errors=run_search(parser().parse_args(args),cfg)
        digest=parser().parse_args(args).sha
        algorithm=LABELS[detect(digest)]+' · ' if digest else ''
        self.views[self.tab]=View([Item(Path(r.path).name,result=r) for r in results],status=algorithm+f'{"Live" if args[0]=="search" else "Catalogue"} · {len(results)} matches · {len(errors)} errors'+(' · incomplete' if errors else ''),query=args,errors=errors)

    def load_duplicates(self,args):
        self.progress('Discovering duplicate content…'); a=parser().parse_args(args)
        with open_db(config.load(),True) as (db,_):
            db.execute('BEGIN'); groups,errors=duplicates.groups(db,a.location,a.order,a.verify)
        items=[]
        for g in groups:
            detail='\n'.join([g['sha256'],f"Paths: {g['copies']}",f"Each: {g['size']:,} bytes",f"Logical bytes: {g['logical_bytes']:,}",f"Redundant logical bytes: {g['redundant_logical_bytes']:,}",f"Known recorded identities: {g['known_identity_count']}",f"Unknown identity paths: {g['unknown_identity_count']}",g['verification'],'Not physical disk usage.','Enter to browse member files.'])
            items.append(Item(f"{g['copies']} × {g['sha256']}",detail,group=g))
        self.views[self.tab]=View(items,status=f'{len(items)} duplicate groups · {len(errors)} errors',query=args,errors=errors)

    def start_search(self,refresh=False):
        if self.tab>=4:
            if self.tab==4:
                cmd='index' if refresh else 'locations'; self.view.row=next(i for i,item in enumerate(self.view.items) if item.command==cmd); self.admin(cmd)
            else: self.admin('config')
            return
        v=self.view; loader=self.load_duplicates if self.tab==3 else self.load_search
        if refresh and v.query: loader(v.query); return
        form=self.get_search_form(self.tab)
        self.edit_form(form,lambda f: loader(ws.search_args(self.tab,f)))

    def export_destination(self,path,fmt):
        try: return str(exports.destination(path,fmt))
        except exports.ExtensionConflict as exc:
            if not self.confirm(f'Use {exc.suggested.name} instead?'): raise Back()
            return str(exc.suggested)

    def export(self,items):
        groups=[i.group for i in items if i.group is not None]
        rows=[i.result for i in items if i.result is not None] + [r for g in groups for r in g['files']]
        if not rows: raise ValueError('No file results to export')
        fmt=exports.FORMATS[self.choose('Export format',('TXT','CSV','JSON','SHA-256 manifest','MD5 manifest','SHA-1 manifest','SHA-512 manifest'))]
        if fmt.startswith('manifest') and not self.confirm('Cached digests are not fresh verification. Omit unhashed entries; continue?'): return
        path=self.export_destination(self.prompt('New export destination',required=True),fmt)
        self.progress('Exporting…'); self.notice=f'Exported: {exports.export(path,fmt,rows,groups or None)}'

    def selected(self):
        return self.view.items[self.view.row] if self.view.items else None

    def verify_item(self,item):
        if item is None or item.result is None: raise ValueError('Select a file first')
        self.progress('Calculating checksums…'); item.result=verify(item.result); self.notice=item.result.status
        if self.view.parent is not None: self.notice += ' · parent group remains a snapshot'

    def enter(self):
        item=self.selected()
        if item is None: return
        if item.command: self.admin(item.command); return
        if item.group is not None:
            old=self.view; self.views[self.tab]=View([Item(Path(r.path).name,result=r) for r in item.group['files']],status='Duplicate group members · Esc returns to groups',parent=old,query=old.query); return
        r=item.result
        if r is None: return
        choice=self.choose('Selected file actions',('Properties','Calculate / verify checksums','Find other copies','Copy full path','Copy checksum','Open file','Open containing folder','Export this result'))
        if choice==0: self.dialog('File properties',result_detail(r).splitlines())
        elif choice==1: self.verify_item(item)
        elif choice==2:
            checked_result(r); old=self.tab; self.tab=2
            try: self.load_search(self.search_args(2,r.path))
            except BaseException: self.tab=old; raise
        elif choice in (3,4):
            value=r.path if choice==3 else getattr(r,ALGORITHMS[self.choose('Checksum algorithm',tuple(LABELS[a] for a in ALGORITHMS),2)])
            if not value: raise ValueError('Checksum not calculated')
            if actions.copy_text(value): self.notice='Copied to clipboard'
            else: self.dialog('Clipboard unavailable — value', [value])
        elif choice in (5,6): actions.open_result(r,choice==6); self.notice='Open request sent to desktop'
        else: self.export([item])

    def help_panel(self, title, lines, offset, footer, selected=None):
        """Help-only reading area. Preserve the application state and top tabs."""
        h,w=self.win.getmaxyx()
        self.win.erase()
        if h < 12 or w < 60:
            self.put(0,0,'Terminal too small (minimum 60 x 12). Resize or Esc back.',self.green)
            self.win.refresh(); return
        self.put(0,0,f' Checksum Finder {VERSION} — User guide',self.green)
        tabs=tab_layout(w-1)
        for y,row in enumerate(tabs,1):
            for i,x,label in row: self.put(y,x,label,self.white if i==self.tab else self.green)
        y=len(tabs)+1
        self.put(y,0,'─'*(w-1),self.green)
        self.put(y+1,1,title,self.green | curses.A_BOLD)
        self.put(y+2,0,'─'*(w-1),self.green)
        page=max(1,h-y-5)
        attrs={'heading':self.green | curses.A_BOLD,
               'table_key':self.help_accent | curses.A_BOLD,
               'code':self.help_accent, 'step':self.normal | curses.A_BOLD,
               'emphasis':self.help_accent | curses.A_BOLD}
        for n,line in enumerate(lines[offset:offset+page],offset):
            attr=self.cyan if n==selected else attrs.get(line.role,self.normal)
            self.put(y+3+n-offset,2,line.text,attr,min(100,w-4))
        self.put(h-2,0,'─'*(w-1),self.green)
        self.put(h-1,0,footer,self.green)
        self.win.refresh()

    def help_choose(self, topics, selected):
        lines=[help_content.HelpLine(f'{i}. {title}') for i,(title,_) in enumerate(topics,1)]
        while True:
            h,w=self.win.getmaxyx(); page=max(1,h-len(tab_layout(w-1))-6)
            top=max(0,min(selected-page+1,len(lines)-page))
            self.help_panel('User guide — chapters',lines,top,
                            'Up/Down · Enter read · Esc back',selected)
            k=self.win.getch()
            if k in (27,ord('q')): raise Back()
            if k in ENTER: return selected
            if k==curses.KEY_UP: selected=(selected-1)%len(lines)
            elif k==curses.KEY_DOWN: selected=(selected+1)%len(lines)
            elif k==curses.KEY_HOME: selected=0
            elif k==curses.KEY_END: selected=len(lines)-1
            elif k==curses.KEY_NPAGE: selected=min(len(lines)-1,selected+page)
            elif k==curses.KEY_PPAGE: selected=max(0,selected-page)
            elif ord('1')<=k<=ord('9') and k-ord('1')<len(lines): return k-ord('1')

    def help_read(self,title,body):
        offset=0
        while True:
            h,w=self.win.getmaxyx(); width=max(12,min(100,w-4))
            page=max(1,h-len(tab_layout(w-1))-6)
            lines=help_content.render_chapter(body,width)
            offset=max(0,min(offset,max(0,len(lines)-page)))
            self.help_panel(title,lines,offset,
                f'Up/Down · PgUp/PgDn · Home/End · Esc back  {offset+1}/{max(1,len(lines))}')
            k=self.win.getch()
            if k in (*ENTER,27,ord('q')): return
            if k==curses.KEY_DOWN: offset+=1
            elif k==curses.KEY_UP: offset-=1
            elif k==curses.KEY_NPAGE: offset+=page
            elif k==curses.KEY_PPAGE: offset-=page
            elif k==curses.KEY_HOME: offset=0
            elif k==curses.KEY_END: offset=len(lines)

    def show_help(self):
        topics=help_content.sections()
        selected=0
        while True:
            try:
                selected=self.help_choose(topics,selected)
            except Back:
                return
            title,body=topics[selected]
            self.help_read(f'{selected+1}. {title}',body)

    def admin(self,cmd):
        if cmd=='help': self.show_help(); return
        if cmd=='about': self.admin_output[cmd]=help_content.about(); return
        cfg=config.load()
        try: labels=self.labels()
        except ERRORS: labels=[]
        if cmd=='config':
            self.admin_output[cmd]='\n'.join(f'{k}: {v}' for k,v in cfg.items()); return
        form=ws.admin_form(cmd,cfg,labels)
        def submit(f):
            v=f.values(); args=None
            if cmd=='locations': args=['roots','status']
            elif cmd=='info': args=['catalogue','info']
            elif cmd=='export':
                next(field for field in f.fields if field.key=='path').value=self.export_destination(v['path'],v['format'].lower())
                args=ws.catalogue_export_args(f)
            elif cmd=='add':
                if not v['path']: raise ValueError('Enter a directory path')
                args=['roots','add',v['path']]+(['--label',v['label']] if v['label'] else [])
            elif cmd in ('remove','reconnect'):
                if not v['location']: raise ValueError('Select a registered location')
                if cmd=='reconnect' and not v['path']: raise ValueError('Enter the intended new path')
                if not self.confirm(ws.ADMIN_HELP[cmd]): raise Back()
                args=['roots',cmd,v['location']]+([v['path']] if cmd=='reconnect' else [])+['--yes']
            elif cmd=='index':
                validate_algorithms(v['algorithms']); args=['index']
                if v['location']:
                    for label in v['location']: args+=['--location',label]
                else: args+=['--all']
                if v['method']=='Full checksum recalculation': args+=['--force']
                mode,exts=scope(v['file_scope'],v['file_extensions'])
                args+=['--progress','--file-scope',mode,'--file-types',','.join(exts)]
            elif cmd in ('init','select','backup','restore','hash'):
                if not v['path']: raise ValueError('Enter a path')
                if cmd=='restore' and not v['source']: raise ValueError('Enter a backup path')
                if cmd in ('init','restore') and not self.confirm(ws.ADMIN_HELP[cmd]): raise Back()
                args=['hash',v['path'],'--algorithm',v['algorithm']] if cmd=='hash' else ['db',cmd,'--path',v['path']]
                if cmd=='restore': args+=['--source',v['source'],'--yes']
                if cmd=='init': args+=['--yes']
            elif cmd=='check': args=['db','check']
            elif cmd=='optimise':
                if not self.confirm(ws.ADMIN_HELP[cmd]): raise Back()
                args=['db','optimise']
            elif cmd=='set':
                validate_algorithms(v['algorithms']); v['workers']=int(v['workers']); _,exts=scope(v['file_scope'],v['file_extensions']); v['file_extensions']=list(exts); cfg.update(v); config.save(cfg)
                self.admin_output[cmd]='Preferences saved. New searches use updated defaults; existing search criteria are retained.'; return
            if args:
                self.operation=f.title; self.progress_started=None; self.progress('Starting…'); out=ProgressLog(self.progress)
                try:
                    run_cfg=config.load()
                    if cmd=='index': run_cfg['algorithms']=v['algorithms']
                    with redirect_stdout(out),redirect_stderr(out): code=execute(parser().parse_args(args),run_cfg)
                    output=out.getvalue() or 'Completed.'
                    if cmd=='index':
                        summaries=[]
                        for line in output.splitlines():
                            label,sep,payload=line.partition(': {')
                            if sep:
                                try:
                                    summary=json.loads('{'+payload)
                                    summaries.append(f'{label}: {summary["examined"]:,} examined · {summary["hashed"]:,} hashed · {summary["reused"]:,} reused · {summary.get("unhashed",0):,} not hashed · {summary.get("skipped",0):,} skipped')
                                except (ValueError,KeyError,TypeError): pass
                        output='\n'.join(summaries)+'\n\nOperation log:\n'+output if summaries else output
                    self.admin_output[cmd]=f'Operation finished · exit {code} · {time.monotonic()-self.progress_started:.1f} s\n'+output
                    self.notice=f'{f.title}: finished (exit {code})'
                except (KeyboardInterrupt,Cancelled):
                    self.admin_output[cmd]='Interrupted; active operation incomplete. Earlier committed locations may remain indexed.'; raise
                except ERRORS as exc:
                    self.admin_output[cmd]=f'Operation failed: {exc}'; raise
                finally: self.operation=None; self.progress_started=None
        if form.fields or cmd=='optimise': self.edit_form(form,submit)
        else: submit(form)
        self.view.detail_top=0

    def run(self):
        self.setup()
        while True:
            ready=self.draw(); k=self.win.getch(); self.notice=''
            if k in (ord('q'),ord('Q')): return 0
            if not ready: continue
            try:
                if k==curses.KEY_F1: self.show_help()
                elif k==9: self.tab=(self.tab+1)%len(TABS); self.win.clear()
                elif k==curses.KEY_BTAB: self.tab=(self.tab-1)%len(TABS); self.win.clear()
                elif ord('1')<=k<=ord('6'): self.tab=k-ord('1'); self.win.clear()
                elif k==curses.KEY_UP: self.view.move(-1)
                elif k==curses.KEY_DOWN: self.view.move(1)
                elif k==curses.KEY_PPAGE: self.view.move(-self.page)
                elif k==curses.KEY_NPAGE: self.view.move(self.page)
                elif k==curses.KEY_HOME: self.view.move(-len(self.view.items))
                elif k==curses.KEY_END: self.view.move(len(self.view.items))
                elif k==ord('['): self.view.detail_top-=1
                elif k==ord(']'): self.view.detail_top+=1
                elif k in (ord('s'),ord('S')): self.start_search()
                elif k==curses.KEY_F5 and self.tab<4:
                    (self.load_duplicates if self.tab==3 else self.load_search)(ws.search_args(self.tab,self.get_search_form(self.tab)))
                elif k==curses.KEY_RIGHT:
                    if self.tab<4: self.start_search()
                    else: self.enter()
                elif k in (ord('r'),ord('R')): self.start_search(True)
                elif k in (ord('v'),ord('V')): self.verify_item(self.selected())
                elif k in (ord('e'),ord('E')): self.export(self.view.items)
                elif k in (ord('o'),ord('O')) and self.view.items and all(i.result is not None for i in self.view.items):
                    order=('path','name','size','date')[self.choose('Sort results',('Path','Name','Size','Date'))]; rows=sort_results([i.result for i in self.view.items],order); self.view.items=[Item(Path(r.path).name,result=r) for r in rows]; self.view.row=self.view.top=self.view.detail_top=0
                elif k==ord('!'): self.dialog('Search errors',[f'{p}: {e}' for p,e in self.view.errors] or ['No reported errors.'])
                elif k in ENTER: self.enter()
                elif k==27 and self.view.parent is not None: self.views[self.tab]=self.view.parent
            except Back: self.notice='Cancelled'
            except (KeyboardInterrupt,Cancelled): self.notice='Interrupted; operation incomplete.'
            except SystemExit: self.notice='Invalid command parameters.'
            except ERRORS as exc: self.notice='Operation failed: '+str(exc)
            finally: self.progress_started=None; self.operation=None


def launch():
    """Return None only if a curses session cannot start; don't hide runtime errors."""
    if os.environ.get('TERM') in ('dumb','unknown'): return None
    started=False
    def session(win):
        nonlocal started
        screen=Screen(win); started=True
        return screen.run()
    try: return curses.wrapper(session)
    except curses.error:
        if started: raise
        return None

