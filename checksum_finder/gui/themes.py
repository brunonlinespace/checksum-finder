"""Independent Qt styling using the Repolina 0.1.4 chrome colour values."""
from PyQt6.QtGui import QPalette, QColor

PALETTES = {
    'Dark': dict(window='#171a1d', surface='#1f2327', alternate='#252a2f', hover='#2c3238', border='#363d44', strong='#4b5660', text='#edf1f4', muted='#9aa6b2', accent='#4aa3df', accent_hover='#62b2e8', soft='#20394b', selection='#28577a'),
    'Light': dict(window='#eef2f5', surface='#ffffff', alternate='#f6f8fa', hover='#edf3f7', border='#d1d8df', strong='#aeb9c3', text='#202830', muted='#667480', accent='#2b7fb8', accent_hover='#1f6f9f', soft='#e5f2fa', selection='#cfe8f7'),
}

def apply(app, choice, system_palette):
    if choice == 'System':
        choice = 'Dark' if system_palette.color(QPalette.ColorRole.Window).lightness() < 128 else 'Light'
    c = PALETTES[choice]
    palette = QPalette(system_palette)
    for role, name in [('Window','window'),('WindowText','text'),('Base','surface'),('AlternateBase','alternate'),('Text','text'),('Button','alternate'),('ButtonText','text'),('Highlight','selection'),('HighlightedText','text'),('Link','accent'),('ToolTipBase','surface'),('ToolTipText','text')]:
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(c[name]))
    app.setPalette(palette)
    app.setStyleSheet(f'''
    QWidget {{ color: {c['text']}; }}
    QMainWindow, QDialog {{ background: {c['window']}; }}
    QMenuBar, QMenu, QStatusBar, QHeaderView::section {{ background: {c['surface']}; color: {c['text']}; }}
    QMenu::item:selected, QMenuBar::item:selected {{ background: {c['selection']}; }}
    QLineEdit, QPlainTextEdit, QTextBrowser, QTreeView, QListWidget, QComboBox {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 3px; padding: 4px; selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
    QTreeView {{ alternate-background-color: {c['alternate']}; }}
    QHeaderView::section {{ border: 0; border-bottom: 1px solid {c['border']}; padding: 6px; }}
    QPushButton, QToolButton {{ background: {c['alternate']}; border: 1px solid {c['strong']}; border-radius: 4px; padding: 6px 10px; }}
    QPushButton:hover, QToolButton:hover {{ background: {c['hover']}; }}
    QPushButton:disabled, QToolButton:disabled {{ color: {c['muted']}; border-color: {c['border']}; }}
    QPushButton#primary {{ background: {c['selection']}; border-color: {c['accent']}; }}
    QLineEdit:focus, QComboBox:focus, QPushButton:focus {{ border: 1px solid {c['accent']}; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#heading {{ font-size: 16px; font-weight: 600; }}
    QSplitter::handle {{ background: {c['border']}; }}
    QGroupBox {{ border: 1px solid {c['border']}; border-radius: 4px; margin-top: 10px; padding-top: 12px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; color: {c['accent']}; }}
    QProgressBar {{ border: 1px solid {c['border']}; background: {c['surface']}; }}
    QProgressBar::chunk {{ background: {c['accent']}; }}
    ''')
