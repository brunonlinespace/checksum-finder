"""Search-first Qt frontend; all operational work is delegated to the shared engine."""
import base64
import datetime as dt
import json
import html
import os
import signal
import sys
from pathlib import Path
from PyQt6.QtCore import Qt, QProcess, QByteArray
from PyQt6.QtGui import QAction, QIcon, QKeySequence
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QComboBox, QLineEdit, QPushButton, QLabel, QSplitter, QTreeWidget, QTreeWidgetItem,
    QHeaderView, QTextBrowser, QPlainTextEdit, QDockWidget, QProgressBar, QMessageBox,
    QFileDialog, QInputDialog, QDialog, QDialogButtonBox, QGroupBox)
from .. import VERSION, config, catalogue, workspace as ws, exports, help_content
from ..cli import open_db
from ..hashing import ALGORITHMS, LABELS, detect
from ..filetypes import scope
from .forms import FormDialog
from .settings import settings
from .themes import apply

ROOT = Path(__file__).resolve().parents[2]
KINDS = ('Checksum', 'Manual', 'Reference file', 'Duplicates')
ADMIN = [('locations','Storage locations'),('add','Register location'),('remove','Remove registration'),('reconnect','Reconnect location'),('index','Index / refresh'),('info','Catalogue information'),('export','Export catalogue'),('init','Initialise database'),('select','Select database'),('backup','Backup database'),('restore','Restore database'),('check','Check database'),('optimise','Optimise database')]

class Item(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        if column == 1:
            return (self.data(1,Qt.ItemDataRole.UserRole) or 0) < (other.data(1,Qt.ItemDataRole.UserRole) or 0)
        return super().__lt__(other)

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Checksum Finder '+VERSION); self.resize(1220,800)
        self.setWindowIcon(QIcon(str(ROOT/'checksum_finder/logo.webp')))
        self.prefs = settings(); self.system_palette = QApplication.instance().palette()
        self.process = None; self.forms = {}; self.views = {}; self.current_kind = 0; self.buffer = b''; self.payload = None
        self.cancel_requested = False; self.completion = None; self.error = None; self.menu_actions=[]
        self.build(); self.menus(); self.load_appearance(); self.switch_kind(0)
        self.statusBar().showMessage('Ready — choose a search method or register a catalogue location.')

    def button(self,text,slot,layout,primary=False):
        b=QPushButton(text); b.clicked.connect(lambda _=False: self.guard(slot)); layout.addWidget(b)
        if primary: b.setObjectName('primary')
        return b

    def label(self,text,role=None):
        w=QLabel(text); w.setTextFormat(Qt.TextFormat.PlainText)
        if role: w.setObjectName(role)
        return w

    def build(self):
        central=QWidget(); self.setCentralWidget(central); outer=QVBoxLayout(central); outer.setContentsMargins(12,10,12,10); outer.setSpacing(9)
        bar=QHBoxLayout(); outer.addLayout(bar)
        self.kind=QComboBox(); self.kind.addItems(KINDS); bar.addWidget(self.kind)
        self.query=QLineEdit(); self.query.setClearButtonEnabled(True); bar.addWidget(self.query,1)
        self.search_button=self.button('Search',self.search,bar,True); self.button('Filters…',self.filters,bar)
        self.browse_button=self.button('Browse…',self.browse_reference,bar)
        line=QHBoxLayout(); outer.addLayout(line); self.mode=QComboBox(); self.mode.addItems(['Catalogue','Live']); line.addWidget(self.mode)
        self.scope_label=self.label('', 'muted'); line.addWidget(self.scope_label,1); self.detect_label=self.label('', 'muted'); line.addWidget(self.detect_label)
        self.splitter=QSplitter(Qt.Orientation.Horizontal); self.splitter.setChildrenCollapsible(False); outer.addWidget(self.splitter,1)
        left=QWidget(); l=QVBoxLayout(left); l.setContentsMargins(0,0,4,0); self.heading=self.label('Matching files','heading'); l.addWidget(self.heading)
        self.tree=QTreeWidget(); self.tree.setHeaderLabels(['Filename / group','Bytes','Location','Status']); self.tree.setAlternatingRowColors(True); self.tree.setUniformRowHeights(True); self.tree.setSortingEnabled(True)
        self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch); self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents); self.tree.header().setStretchLastSection(True); l.addWidget(self.tree,1)
        self.splitter.addWidget(left)
        right=QWidget(); r=QVBoxLayout(right); r.setContentsMargins(4,0,0,0); self.detail_title=self.label('File identity','heading'); self.detail_title.setWordWrap(True); r.addWidget(self.detail_title)
        self.details=QTextBrowser(); self.details.setOpenLinks(False); r.addWidget(self.details,1)
        row=QHBoxLayout(); r.addLayout(row); self.button('Verify',self.verify_selected,row); self.button('Find copies',self.find_copies,row); self.button('Open folder',lambda:self.open_selected(True),row)
        row=QHBoxLayout(); r.addLayout(row); self.button('Copy path',self.copy_path,row); self.button('Copy checksum…',self.copy_checksum,row); self.button('Open file',lambda:self.open_selected(False),row)
        self.splitter.addWidget(right); self.splitter.setSizes([620,580]); self.splitter.setStretchFactor(0,1); self.splitter.setStretchFactor(1,1)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.document().setMaximumBlockCount(5000)
        self.dock=QDockWidget('Activity log',self); self.dock.setObjectName('activityLog'); self.dock.setWidget(self.log); self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea,self.dock); self.dock.hide()
        self.progress=QProgressBar(); self.progress.setRange(0,0); self.progress.setMaximumWidth(130); self.progress.hide(); self.statusBar().addPermanentWidget(self.progress)
        self.cancel=QPushButton('Cancel'); self.cancel.clicked.connect(self.cancel_operation); self.cancel.hide(); self.statusBar().addPermanentWidget(self.cancel)
        self.kind.currentIndexChanged.connect(self.switch_kind); self.mode.currentIndexChanged.connect(self.changed); self.query.textChanged.connect(self.changed); self.query.returnPressed.connect(lambda:self.guard(self.search)); self.tree.itemSelectionChanged.connect(self.show_details)
        # Double-click is for browsing only; opening files requires the explicit button.

    def action(self,menu,name,callback,shortcut=None):
        a=QAction(name,self); a.triggered.connect(lambda _=False:self.guard(callback)); menu.addAction(a); self.menu_actions.append(a)
        if shortcut: a.setShortcut(QKeySequence(shortcut))
        return a

    def menus(self):
        file=self.menuBar().addMenu('&File'); self.action(file,'Calculate checksums…',lambda:self.admin('hash')); self.action(file,'Select database…',lambda:self.admin('select')); self.action(file,'Exit',self.close,'Ctrl+Q')
        search=self.menuBar().addMenu('&Search')
        for i,k in enumerate(KINDS): self.action(search,k,lambda i=i:self.kind.setCurrentIndex(i))
        self.action(search,'Search',self.search,'F5'); self.action(search,'Filters…',self.filters,'Ctrl+F'); self.action(search,'Export results…',lambda:self.export_results(False),'Ctrl+E'); self.action(search,'Export selected…',lambda:self.export_results(True))
        cat=self.menuBar().addMenu('&Catalogue')
        for cmd,label in ADMIN: self.action(cat,label+'…',lambda cmd=cmd:self.admin(cmd))
        view=self.menuBar().addMenu('&View'); view.addAction(self.dock.toggleViewAction()); self.action(view,'Theme…',self.choose_theme)
        tools=self.menuBar().addMenu('&Tools'); self.action(tools,'Configuration…',lambda:self.admin('config')); self.action(tools,'Edit preferences…',lambda:self.admin('set'))
        help_menu=self.menuBar().addMenu('&Help'); self.action(help_menu,'User guide',self.help,'F1'); self.action(help_menu,'Keyboard shortcuts',self.shortcuts); self.action(help_menu,'About Checksum Finder',self.about)

    def load_appearance(self):
        theme=self.prefs.value('theme','System',type=str)
        apply(QApplication.instance(),theme if theme in ('System','Light','Dark') else 'System',self.system_palette)
        for key,restore in [('geometry',self.restoreGeometry),('state',self.restoreState),('splitter',self.splitter.restoreState)]:
            value=self.prefs.value(key)
            if isinstance(value,QByteArray): restore(value)

    def choose_theme(self):
        choices=['System','Light','Dark']; old=self.prefs.value('theme','System',type=str)
        v,ok=QInputDialog.getItem(self,'Theme','Appearance',choices,choices.index(old) if old in choices else 0,False)
        if ok: self.prefs.setValue('theme',v); apply(QApplication.instance(),v,self.system_palette)

    def guard(self,fn):
        if self.process is not None: return
        try: fn()
        except Exception as e: QMessageBox.warning(self,'Checksum Finder',str(e))
        except SystemExit: QMessageBox.warning(self,'Checksum Finder','Invalid operation arguments.')

    def labels(self,cfg):
        if not cfg['database']: return []
        try:
            with open_db(cfg,True) as (db,_): return [r['label'] for r in catalogue.roots(db)]
        except Exception as e:
            self.statusBar().showMessage('Catalogue unavailable: '+str(e)); return []

    def form(self):
        tab=self.current_kind
        if tab not in self.forms:
            cfg=config.load(); self.forms[tab]=ws.search_form(tab,cfg,self.labels(cfg))
        return self.forms[tab]

    def field(self,form,key): return next(x for x in form.fields if x.key==key)
    def query_key(self): return {0:'checksum',1:'term',2:'file'}.get(self.current_kind)
    def sync(self):
        f=self.form(); k=self.query_key()
        if k: self.field(f,k).value=self.query.text(); self.field(f,'mode').value=self.mode.currentText()
        return f

    def switch_kind(self,index):
        self.current_kind=index
        try:
            f=self.form(); values=f.values(); self.query.blockSignals(True); self.mode.blockSignals(True)
            self.query.setText(str(values.get(self.query_key(),''))); self.mode.setCurrentText(values.get('mode','Catalogue'))
            self.query.blockSignals(False); self.mode.blockSignals(False)
            self.query.setPlaceholderText(('Enter MD5, SHA-1, SHA-256 or SHA-512…','Enter filename or search term…','Choose a reference file…','')[index]); self.query.setEnabled(index!=3); self.mode.setEnabled(index!=3); self.browse_button.setVisible(index==2)
            self.changed(); self.populate(*self.views.get(index,([],[],[])))
        except Exception as e: self.statusBar().showMessage(str(e))

    def changed(self,*_):
        try:
            f=self.sync(); v=f.values()
            self.scope_label.setText('Scope: '+(', '.join(v.get('roots',[]) if v.get('mode')=='Live' else v.get('locations',[])) or ('Configured directories' if v.get('mode')=='Live' else 'All registered locations')))
            self.query.setEnabled(self.current_kind!=3 and not (self.current_kind==1 and v.get('kind')=='Advanced filters'))
            if self.current_kind==0:
                try: label=LABELS[detect(self.query.text().strip())]
                except ValueError: label='Enter a complete hexadecimal digest'
                self.detect_label.setText(label)
            else: self.detect_label.setText(v.get('kind','SHA-256 and size' if self.current_kind in (2,3) else ''))
        except Exception as e: self.statusBar().showMessage(str(e))

    def browse_reference(self):
        value,_=QFileDialog.getOpenFileName(self,'Reference file',self.query.text())
        if value: self.query.setText(value)

    def filters(self):
        import copy
        f=copy.deepcopy(self.sync())
        labels=self.labels(config.load())
        for field in f.fields:
            if field.key=='locations': field.options=tuple(labels)
        if FormDialog(f,self).exec()==QDialog.DialogCode.Accepted:
            self.forms[self.current_kind]=f; self.switch_kind(self.current_kind)

    def search(self):
        f=self.sync(); tab=self.current_kind; args=ws.search_args(tab,f)
        # argparse validates types before starting the subprocess.
        from ..cli import parser
        parser().parse_args(args)
        self.start({'operation':'duplicates' if tab==3 else 'search','args':args},lambda data:self.search_done(tab,data),'Searching…')

    def search_done(self,tab,data):
        rows=data.get('rows',[]); groups=data.get('groups',[]); errors=data.get('errors',[]); self.views[tab]=(rows,groups,errors)
        if self.current_kind==tab: self.populate(rows,groups,errors)
        for p,e in errors: self.log.appendPlainText(f'WARNING: {p!r}: {e}')
        self.statusBar().showMessage(f'{len(groups) if tab==3 else len(rows):,} {"groups" if tab==3 else "matches"} · {len(errors)} warnings/errors'+(' · incomplete' if errors else ''))
        if errors: self.dock.show()

    def populate(self,rows,groups,errors):
        self.tree.clear(); self.tree.setSortingEnabled(False)
        def file_item(r,parent=None):
            item=Item([Path(r['path']).name,str(r['size']),r.get('location') or 'Live',r['status']]); item.setData(0,Qt.ItemDataRole.UserRole,{'row':r}); item.setData(1,Qt.ItemDataRole.UserRole,r['size'])
            if parent: parent.addChild(item)
            else: self.tree.addTopLevelItem(item)
        for r in rows: file_item(r)
        for g in groups:
            item=Item([f'{g["copies"]} × {g["sha256"]}',str(g['size']),'Duplicate group',g['verification']]); item.setData(0,Qt.ItemDataRole.UserRole,{'group':g}); item.setData(1,Qt.ItemDataRole.UserRole,g['size']); self.tree.addTopLevelItem(item)
            for r in g['files']: file_item(r,item)
        self.tree.setSortingEnabled(True); self.heading.setText(f'{len(groups):,} duplicate groups' if self.current_kind==3 else f'{len(rows):,} matching files')
        if self.tree.topLevelItemCount(): self.tree.setCurrentItem(self.tree.topLevelItem(0))
        else: self.show_details()

    def selected(self):
        item=self.tree.currentItem(); return item.data(0,Qt.ItemDataRole.UserRole) if item else {}
    def selected_row(self):
        r=self.selected().get('row')
        if not r: raise ValueError('Select a file result first.')
        return r

    def show_details(self):
        data=self.selected(); r=data.get('row'); g=data.get('group')
        if r:
            self.detail_title.setText(Path(r['path']).name)
            date=dt.datetime.fromtimestamp(r['mtime_ns']/1e9,dt.timezone.utc).isoformat()
        elif g:
            self.detail_title.setText('Duplicate group'); text=g['sha256']+'\n\n'+'\n'.join(f'{k.replace("_"," ").title()}: {v}' for k,v in g.items() if k not in ('files','sha256'))+'\n\nLogical bytes are not physical disk usage. Expand the group to select a member.'
        else:
            self.detail_title.setText('File identity'); text='Select a matching file to inspect its properties and checksums.\n\nUse Catalogue → Initialise database, Register location and Index / refresh to build a searchable index.'
        if r:
            esc=lambda value: html.escape(str(value))
            rows=[('Path',r['path']),('Size',f"{r['size']:,} bytes"),('Modified (UTC)',date),('Location',r.get('location') or 'Live filesystem'),('Availability',r.get('availability') or 'unknown'),('Status',r['status']),('Last hashed',r.get('last_hashed') or 'not recorded')]
            # Preserve exact, selectable digests; QTextBrowser wraps to the pane.
            markup='<h3>File information</h3>'+''.join(f'<p><b>{esc(k)}</b><br>{esc(v)}</p>' for k,v in rows)
            markup+='<hr><h3>Checksums</h3>'+''.join(f'<p><b>{LABELS[a]}</b><br><span style="font-family:monospace">{esc(r.get(a) or "Not calculated")}</span></p>' for a in ALGORITHMS)
            self.details.setHtml(markup+'<hr><p>Cached values are not fresh verification.</p>')
        else: self.details.setPlainText(text)

    def verify_selected(self):
        r=self.selected_row(); item=self.tree.currentItem()
        def done(data):
            new=data['row']; r.update(new)
            rows,groups,_=self.views.get(self.current_kind,([],[],[]))
            for candidate in rows:
                if candidate['path']==new['path']: candidate.update(new)
            item.setData(0,Qt.ItemDataRole.UserRole,{'row':r}); item.setData(1,Qt.ItemDataRole.UserRole,r['size']); item.setText(1,str(r['size'])); item.setText(3,r['status']); self.show_details(); self.statusBar().showMessage(r['status']+' · group totals remain a snapshot')
        self.start({'operation':'verify','row':r},done,'Verifying…')

    def find_copies(self):
        r=self.selected_row()
        def done(data): self.kind.setCurrentIndex(2); self.query.setText(data['path']); self.search()
        self.start({'operation':'reference','row':r},done,'Checking reference…')

    def open_selected(self,folder): self.start({'operation':'open','row':self.selected_row(),'folder':folder},None,'Opening…')
    def copy_path(self): QApplication.clipboard().setText(self.selected_row()['path']); self.statusBar().showMessage('Path copied.')
    def copy_checksum(self):
        r=self.selected_row(); alg,ok=QInputDialog.getItem(self,'Copy checksum','Algorithm',[LABELS[a] for a in ALGORITHMS],2,False)
        if ok:
            value=r[next(a for a in ALGORITHMS if LABELS[a]==alg)]
            if not value: raise ValueError('Checksum not calculated.')
            QApplication.clipboard().setText(value); self.statusBar().showMessage('Checksum copied.')

    def confirm(self,text): return QMessageBox.question(self,'Confirm',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes
    def destination(self,path,fmt):
        try: return str(exports.destination(path,fmt))
        except exports.ExtensionConflict as e:
            if self.confirm(str(e)): return str(e.suggested)
            return None

    def export_results(self,selected):
        rows,groups,_=self.views.get(self.current_kind,([],[],[]))
        if selected:
            data=self.selected(); rows=[data['row']] if 'row' in data else []; groups=[data['group']] if 'group' in data else []
        if groups: rows=[r for g in groups for r in g['files']]
        if not rows: raise ValueError('No file results to export.')
        fmt,ok=QInputDialog.getItem(self,'Export results','Format',list(exports.FORMATS),1,False)
        if not ok: return
        if fmt.startswith('manifest') and not self.confirm('Cached digests are not fresh verification. Unhashed entries are omitted. Continue?'): return
        path,_=QFileDialog.getSaveFileName(self,'New export destination')
        if not path: return
        path=self.destination(path,fmt)
        if path: self.start({'operation':'export','path':path,'format':fmt,'rows':rows,'groups':groups or None},None,'Exporting…')

    def admin(self,cmd):
        cfg=config.load(); f=ws.admin_form(cmd,cfg,self.labels(cfg))
        if f.fields and FormDialog(f,self).exec()!=QDialog.DialogCode.Accepted: return
        v=f.values(); args=[]; request={'operation':'command'}
        if cmd=='locations': args=['roots','status']
        elif cmd=='info': args=['catalogue','info']
        elif cmd=='config': args=['config','show']
        elif cmd=='export':
            dest=self.destination(v['path'],v['format'].lower())
            if not dest: return
            self.field(f,'path').value=dest; args=ws.catalogue_export_args(f)
        elif cmd=='add':
            if not v['path'].strip(): raise ValueError('Enter a directory path.')
            args=['roots','add',v['path']]+(['--label',v['label']] if v['label'] else [])
        elif cmd in ('remove','reconnect'):
            if not v['location']: raise ValueError('Select a registered location.')
            if cmd=='reconnect' and not v['path'].strip(): raise ValueError('Enter the intended new path.')
            if not self.confirm(ws.ADMIN_HELP[cmd]): return
            args=['roots',cmd,v['location']]+([v['path']] if cmd=='reconnect' else [])+['--yes']
        elif cmd=='index':
            args=['index','--progress']; args+= [x for label in v['location'] for x in ('--location',label)] if v['location'] else ['--all']
            if v['method']=='Full checksum recalculation': args+=['--force']
            mode,exts=scope(v['file_scope'],v['file_extensions']); args+=['--file-scope',mode,'--file-types',','.join(exts)]; request['algorithms']=v['algorithms']
        elif cmd in ('init','select','backup','restore','hash'):
            if not v['path'].strip(): raise ValueError('Enter a path.')
            if cmd in ('init','restore') and not self.confirm(ws.ADMIN_HELP[cmd]): return
            args=['hash',v['path'],'--algorithm',v['algorithm']] if cmd=='hash' else ['db',cmd,'--path',v['path']]
            if cmd=='init': args+=['--yes']
            if cmd=='restore':
                if not v['source'].strip(): raise ValueError('Enter a backup path.')
                args+=['--source',v['source'],'--yes']
        elif cmd in ('check','optimise'):
            if cmd=='optimise' and not self.confirm(ws.ADMIN_HELP[cmd]): return
            args=['db',cmd]
        elif cmd=='set':
            v['workers']=int(v['workers']); _,exts=scope(v['file_scope'],v['file_extensions']); v['file_extensions']=list(exts)
            request={'operation':'preferences','values':v,'revision':base64.b64encode(cfg.revision).decode('ascii') if cfg.revision is not None else None}
        if cmd!='set': request['args']=args
        def done(data):
            rc=data.get('exit_code',0); self.statusBar().showMessage(data.get('message',f'Operation finished (exit {rc}).'))
            if rc==0 and cmd in ('init','select'):
                for form in self.forms.values():
                    for field in form.fields:
                        if field.key=='mode': field.value='Catalogue'
                        elif field.key=='locations': field.value=[]
                self.views.clear(); self.switch_kind(self.current_kind)
        self.dock.show(); self.start(request,done,f.title+'…')

    def start(self,request,completion,title):
        if self.process is not None: return
        self.log.appendPlainText('\n'+title); self.statusBar().showMessage(title); self.payload=None; self.error=None; self.buffer=b''; self.cancel_requested=False; self.completion=completion
        proc=QProcess(self); self.process=proc; proc.setWorkingDirectory(str(ROOT)); proc.setProgram(sys.executable); proc.setArguments(['-m','checksum_finder.gui.bridge'])
        proc.started.connect(lambda: (proc.write((json.dumps(request,ensure_ascii=True)+'\n').encode()),proc.closeWriteChannel()))
        proc.readyReadStandardOutput.connect(self.read_output); proc.readyReadStandardError.connect(lambda:self.log.appendPlainText(bytes(proc.readAllStandardError()).decode('utf-8','replace')))
        proc.finished.connect(self.finished); proc.errorOccurred.connect(self.process_error)
        self.centralWidget().setEnabled(False)
        for a in self.menu_actions: a.setEnabled(False)
        self.progress.show(); self.cancel.setVisible(os.name!='nt'); self.cancel.setEnabled(True); proc.start()

    def read_output(self):
        if not self.process: return
        self.buffer+=bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            raw,self.buffer=self.buffer.split(b'\n',1)
            try: event=json.loads(raw)
            except ValueError: self.log.appendPlainText(raw.decode('utf-8','replace')); continue
            if event['event']=='result': self.payload=event['data']
            elif event['event'] in ('error','interrupted'): self.error=event['text']; self.log.appendPlainText(self.error)
            else: self.log.appendPlainText(event['text'].rstrip()); self.statusBar().showMessage(event['text'].strip()[:240])

    def process_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.error=self.process.errorString(); self.finished(-1,QProcess.ExitStatus.CrashExit)

    def finished(self,code,status):
        if self.process is None: return
        self.read_output(); proc=self.process; self.process=None; proc.deleteLater(); self.centralWidget().setEnabled(True)
        for a in self.menu_actions: a.setEnabled(True)
        self.progress.hide(); self.cancel.hide(); result=self.payload; callback=self.completion
        if result is None or code!=0:
            self.dock.show(); self.statusBar().showMessage(self.error or f'Operation interrupted or failed (exit {code}).')
            if not self.cancel_requested: QMessageBox.warning(self,'Operation incomplete',self.error or f'Worker exit {code}. See activity log.')
        elif callback: self.guard(lambda:callback(result))
        else:
            rc=result.get('exit_code',0); message=result.get('message',f'Operation finished (exit {rc}).'); self.log.appendPlainText(message); self.statusBar().showMessage(message); self.dock.show()

    def cancel_operation(self):
        if self.process and os.name!='nt':
            pid=self.process.processId()
            if pid:
                self.cancel_requested=True; self.cancel.setEnabled(False)
                try: os.kill(pid,signal.SIGINT); self.statusBar().showMessage('Cancellation requested — waiting for safe rollback…')
                except OSError as e: self.statusBar().showMessage(str(e))

    def help(self):
        d=QDialog(self); d.setWindowTitle('Checksum Finder — User guide'); d.resize(900,680); l=QVBoxLayout(d)
        browser=QTextBrowser(); browser.setOpenLinks(False); browser.setMarkdown('# Graphical interface\n\nChoose a search method, enter a query, use Filters for criteria, and press Search or F5. Catalogue operations are available from the Catalogue menu; results can be exported from Search. The shared guide below describes the same engine and the unchanged terminal interface.\n\n'+help_content.guide()); l.addWidget(browser)
        b=QDialogButtonBox(QDialogButtonBox.StandardButton.Close); b.rejected.connect(d.reject); l.addWidget(b); d.exec()
    def shortcuts(self): QMessageBox.information(self,'Keyboard shortcuts','F5 — Search\nCtrl+F — Filters\nCtrl+E — Export results\nF1 — User guide\nCtrl+Q — Quit')
    def about(self): QMessageBox.about(self,'About Checksum Finder',help_content.about()+'\nGUI visual reference: Repolina 0.1.4 (independent implementation).')
    def closeEvent(self,event):
        if self.process is not None:
            self.statusBar().showMessage('Wait for the active operation or cancel it before closing.'); event.ignore(); return
        self.prefs.setValue('geometry',self.saveGeometry()); self.prefs.setValue('state',self.saveState()); self.prefs.setValue('splitter',self.splitter.saveState()); self.prefs.sync(); event.accept()
