"""PS Vita LiveArea artwork, composed from Crow Country's Steam store art (vitakit.downgrade.livearea, with
port.toml's [livearea] table: the crops are there).

    uv run tools/downgrade/livearea.py [--force]
"""

from vitakit.downgrade.livearea import main

if __name__ == '__main__':
    main()
