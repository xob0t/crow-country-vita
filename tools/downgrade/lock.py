"""The build and console locks other jobs on this machine share (vitakit.downgrade.lock).

uv run tools/downgrade/lock.py status
uv run tools/downgrade/lock.py run vita-build "<you>: <purpose>" --wait 1800 -- <command...>
"""

import sys

from vitakit.downgrade.lock import main

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
