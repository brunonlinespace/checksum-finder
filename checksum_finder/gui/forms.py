"""Qt controls over existing workspace form definitions, not new search rules."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QScrollArea, QWidget,
    QLabel, QLineEdit, QComboBox, QCheckBox, QListWidget, QListWidgetItem,
    QPlainTextEdit, QDialogButtonBox, QHBoxLayout, QPushButton, QFileDialog)
from ..hashing import LABELS

class FormDialog(QDialog):
    def __init__(self, form, parent=None):
        super().__init__(parent); self.form = form; self.setWindowTitle(form.title); self.resize(650, 520)
        outer = QVBoxLayout(self)
        desc = QLabel(form.description); desc.setWordWrap(True); outer.addWidget(desc)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); outer.addWidget(scroll, 1)
        panel = QWidget(); scroll.setWidget(panel); self.layout_form = QFormLayout(panel)
        self.fields = {}
        for f in form.fields: self.add_field(f)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(form.action)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); outer.addWidget(buttons)
        self.visibility()

    def add_field(self, f):
        if f.multiple and f.options:
            w = QListWidget(); w.setMaximumHeight(120)
            for value in f.options:
                item = QListWidgetItem(LABELS.get(value, str(value))); item.setData(Qt.ItemDataRole.UserRole, value)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if value in f.value else Qt.CheckState.Unchecked); w.addItem(item)
            w.itemChanged.connect(lambda _=None, f=f,w=w: self.update(f,w))
        elif f.multiple:
            w = QPlainTextEdit('\n'.join(f.value)); w.setMaximumHeight(100); w.setPlaceholderText('One entry per line')
            w.textChanged.connect(lambda f=f,w=w: self.update(f,w))
        elif isinstance(f.value, bool):
            w = QCheckBox(); w.setChecked(f.value); w.toggled.connect(lambda _,f=f,w=w: self.update(f,w))
        elif f.options:
            w = QComboBox()
            for value in f.options: w.addItem(LABELS.get(value,str(value)), value)
            w.setCurrentIndex(max(0, w.findData(f.value))); w.currentIndexChanged.connect(lambda _,f=f,w=w: self.update(f,w))
        else:
            w = QLineEdit(str(f.value)); w.textChanged.connect(lambda _,f=f,w=w: self.update(f,w))
        widget = w
        if isinstance(w,QLineEdit) and f.key in ('path','source','file'):
            widget = QWidget(); row = QHBoxLayout(widget); row.setContentsMargins(0,0,0,0); row.addWidget(w,1)
            b = QPushButton('Browse…'); row.addWidget(b); b.clicked.connect(lambda _,f=f,w=w: self.browse(f,w))
        if f.help: widget.setToolTip(f.help)
        self.layout_form.addRow(f.label, widget); self.fields[f.key] = (f,w,widget)

    def browse(self,f,w):
        if 'directory' in f.label.lower(): value = QFileDialog.getExistingDirectory(self, f.label, w.text())
        elif 'new' in f.label.lower() or 'destination' in f.label.lower(): value,_ = QFileDialog.getSaveFileName(self,f.label,w.text())
        else: value,_ = QFileDialog.getOpenFileName(self,f.label,w.text())
        if value: w.setText(value)

    def update(self,f,w):
        if isinstance(w,QListWidget): f.value = [w.item(i).data(Qt.ItemDataRole.UserRole) for i in range(w.count()) if w.item(i).checkState()==Qt.CheckState.Checked]
        elif isinstance(w,QPlainTextEdit): f.value = [x.strip() for x in w.toPlainText().splitlines() if x.strip()]
        elif isinstance(w,QCheckBox): f.value = w.isChecked()
        elif isinstance(w,QComboBox): f.value = w.currentData()
        else: f.value = w.text()
        self.visibility()

    def visibility(self):
        keys = {f.key for f in self.form.visible()}
        for key,(_,_,widget) in self.fields.items():
            widget.setVisible(key in keys)
            label = self.layout_form.labelForField(widget)
            if label: label.setVisible(key in keys)
