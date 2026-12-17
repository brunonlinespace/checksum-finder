"""Optional Qt presentation layer; importing this package requires no Qt."""

def launch():
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        print('Checksum Finder GUI requires optional PyQt6. Use main.py for TUI/CLI.', file=__import__('sys').stderr)
        return 2
    from .window import Window
    app = QApplication([])
    app.setApplicationName('Checksum Finder')
    app.setOrganizationName('brunonlinespace')
    window = Window(); window.show()
    return app.exec()
