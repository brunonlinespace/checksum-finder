"""Qt-free process adapter: delegate operations to the existing shared API.

One request per process. JSON lines carry progress and structured results;
SIGINT on POSIX lets the original transaction rollback paths run normally.
No SQL, hashing, or file discovery implementation lives here.
"""
import base64
import contextlib
import io
import json
import sys
from .. import config, catalogue, duplicates, exports
from ..cli import parser, run_search, execute, open_db
from ..hashing import Cancelled
from ..search import Result, verify, checked_result
from .. import actions


def dispatch(request):
    operation = request['operation']
    cfg = config.load()
    if operation == 'labels':
        if not cfg['database']: return {'labels': []}
        with open_db(cfg, True) as (db, _):
            return {'labels': [r['label'] for r in catalogue.roots(db)]}
    if operation == 'preferences':
        expected = request.get('revision')
        current = base64.b64encode(cfg.revision).decode('ascii') if cfg.revision is not None else None
        if current != expected: raise ValueError('Configuration changed in another process; reopen preferences and retry')
        cfg.update(request['values']); config.save(cfg)
        return {'message': 'Preferences saved.'}
    if operation in ('search', 'duplicates', 'command'):
        args = parser().parse_args(request['args'])
        if operation == 'search':
            rows, errors = run_search(args, cfg)
            return {'rows': [r.as_dict() for r in rows], 'errors': errors}
        if operation == 'duplicates':
            with open_db(cfg, True) as (db, _):
                db.execute('BEGIN')
                groups, errors = duplicates.groups(db, args.location, args.order, args.verify)
            return {'groups': [dict(g, files=[r.as_dict() for r in g['files']]) for g in groups], 'errors': errors}
        if 'algorithms' in request: cfg['algorithms'] = request['algorithms']
        return {'exit_code': execute(args, cfg)}
    if operation == 'export':
        rows = [Result(**r) for r in request['rows']]
        groups = request.get('groups')
        if groups is not None:
            groups = [dict(g, files=[Result(**r) for r in g['files']]) for g in groups]
        return {'message': str(exports.export(request['path'], request['format'], rows, groups))}
    r = Result(**request['row'])
    if operation == 'verify': return {'row': verify(r).as_dict()}
    if operation == 'reference':
        checked_result(r); return {'path': r.path}
    if operation == 'open':
        actions.open_result(r, request.get('folder', False)); return {'message': 'Open request sent to desktop.'}
    raise ValueError('Unknown GUI operation')


class Log(io.TextIOBase):
    def __init__(self, emit): self.emit = emit
    def write(self, value):
        if value and value.strip(): self.emit({'event': 'log', 'text': value})
        return len(value)


def main():
    output = sys.stdout
    def emit(value):
        output.write(json.dumps(value, ensure_ascii=True) + '\n'); output.flush()
    try:
        request = json.loads(sys.stdin.readline())
        with contextlib.redirect_stdout(Log(emit)), contextlib.redirect_stderr(Log(emit)):
            result = dispatch(request)
        emit({'event': 'result', 'data': result}); return 0
    except (KeyboardInterrupt, Cancelled):
        emit({'event': 'interrupted', 'text': 'Interrupted; active operation incomplete. Earlier committed locations may remain indexed.'}); return 130
    except SystemExit as exc:
        emit({'event': 'error', 'text': f'Invalid command (exit {exc.code})'}); return 2
    except Exception as exc:
        emit({'event': 'error', 'text': str(exc)}); return 2


if __name__ == '__main__': raise SystemExit(main())
