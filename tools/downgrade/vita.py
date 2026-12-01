"""The console tools: sync, install, launch and quit the app on the PS Vita, its log, flags, screenshots and crash
dumps (vitakit.downgrade.vita; docs/vita.md).

    uv run tools/downgrade/vita.py --help
"""

from vitakit.downgrade.vita import main

if __name__ == '__main__':
    main()
