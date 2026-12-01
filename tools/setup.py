"""Set up the PC for the build, or check it (doctor): the shared tools (vitakit.setup), with this port's port.toml.

uv run tools/setup.py --vita
uv run tools/setup.py doctor
"""

from vitakit.setup import main

if __name__ == '__main__':
    main()
