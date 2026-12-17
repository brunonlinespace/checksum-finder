import tempfile,os,subprocess,sys,signal
from pathlib import Path
from checksum_finder import catalogue as cat,config
with tempfile.TemporaryDirectory() as td:
    base=Path(td); root=base/'data'; root.mkdir(); (root/'old').write_bytes(b'old')
    os.environ['XDG_CONFIG_HOME']=str(base/'config'); db=cat.initialize(base/'db.sqlite')
    with cat.connect(db) as (c,m):
        cfg=config.load(); cfg.update(database=str(db),database_uuid=m['uuid']); config.save(cfg); cat.add_root(c,root,'test'); cat.index_root(c,cat.roots(c)[0],cfg)
    (root/'old').unlink()
    for i in range(6000): (root/f'{i:05}').write_bytes(b'new')
    p=subprocess.Popen([sys.executable,'-B','main.py','index','--all','--progress'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    line=p.stderr.readline(); assert '1000 processed' in line,line
    p.send_signal(signal.SIGINT); out,err=p.communicate(timeout=10); assert p.returncode==130,(p.returncode,out,err)
    with cat.connect(db) as (c,m): assert cat.info(c)['files']==1 and cat.info(c)['missing']==0
    print('PASS: actual SIGINT after 1000 processed; active transaction rolled back, no false missing rows')
