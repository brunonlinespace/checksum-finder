"""Repeatable large-file workload; no guarantee of real-disk throughput."""
import hashlib, json, tempfile, time
from pathlib import Path
from checksum_finder.hashing import hash_file
from checksum_finder.search import Criteria, live

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); block=b'0123456789abcdef'*65536; count=64; expected=hashlib.sha256()
        for _ in range(count): expected.update(block)
        for i in range(4):
            with (root/str(i)).open('wb') as f:
                for _ in range(count): f.write(block)
        out={}
        for workers in (1,4):
            start=time.perf_counter(); results,errors=live([root],Criteria(sha=expected.hexdigest()),workers=workers); elapsed=time.perf_counter()-start
            assert len(results)==4 and not errors and all(r.sha256==expected.hexdigest() for r in results)
            out[str(workers)]={'files':len(results),'bytes':4*len(block)*count,'seconds':round(elapsed,3),'MiB_per_second':round(256/elapsed,2)}
        print(json.dumps(out,indent=2))
if __name__=='__main__': main()
