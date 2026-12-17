"""GUI preferences only; operational configuration stays in config.json."""
from PyQt6.QtCore import QSettings
from ..config import config_path

def settings():
    return QSettings(str(config_path().with_name('gui.conf')), QSettings.Format.IniFormat)
