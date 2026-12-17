#!/usr/bin/env python3
import sys
from checksum_finder.cli import main
if __name__ == '__main__':
    if sys.argv[1:] == ['--gui']:
        from checksum_finder.gui import launch
        raise SystemExit(launch())
    raise SystemExit(main())
