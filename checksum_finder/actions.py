"""Explicit, user-initiated file and clipboard actions."""
import os, shutil, subprocess, sys
from pathlib import Path
from .search import checked_result

def open_result(result,folder=False):
    checked_result(result)
    p=Path(result.path); p=p.parent if folder else p
    if os.name=='nt': os.startfile(str(p))
    else:
        opener='open' if sys.platform=='darwin' else 'xdg-open'
        if not shutil.which(opener): raise OSError('No desktop opener available')
        subprocess.Popen([opener,str(p)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def copy_text(value):
    candidates=([['clip']] if os.name=='nt' else [['wl-copy'],['xclip','-selection','clipboard'],['xsel','--clipboard','--input'],['pbcopy']])
    for cmd in candidates:
        if not shutil.which(cmd[0]): continue
        try:
            if subprocess.run(cmd,input=value,text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3).returncode==0: return True
        except (OSError,subprocess.SubprocessError): pass
    return False
