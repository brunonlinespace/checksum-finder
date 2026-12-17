"""Reproducible 50,000-file small-file benchmark; not a disk speed guarantee."""
import tempfile,time,json,hashlib,tracemalloc
from pathlib import Path
from checksum_finder import catalogue as cat,config
from checksum_finder.search import Criteria

def main():
    with tempfile.TemporaryDirectory() as td:
        base=Path(td); root=base/'data'; root.mkdir(); n=50000
        for i in range(100):
            d=root/str(i); d.mkdir()
            for j in range(500): (d/str(j)).write_bytes(f'{i}:{j}'.encode())
        p=cat.initialize(base/'db.sqlite'); cfg=config.DEFAULTS|{'database':str(p)}
        with cat.connect(p) as (db,_):
            cat.add_root(db,root,'bench'); row=cat.roots(db)[0]; results={}
            for name in ('initial','refresh'):
                start=time.perf_counter(); r=cat.index_root(db,row,cfg); results[name]=r|{'seconds':round(time.perf_counter()-start,3)}
            assert results['initial']['hashed']==n and not results['initial']['errors']
            assert results['refresh']['reused']==n and not results['refresh']['errors']
            start=time.perf_counter(); found=cat.search(db,Criteria(sha=hashlib.sha256(b'1:1').hexdigest())); results['lookup_seconds']=round(time.perf_counter()-start,6)
            assert len(found)==1
            tracemalloc.start(); start=time.perf_counter(); all_rows=cat.search(db,Criteria()); results['all_results_seconds']=round(time.perf_counter()-start,3); results['all_results_peak_bytes']=tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
            assert len(all_rows)==n; print(json.dumps(results,indent=2))
if __name__=='__main__': main()
