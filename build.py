"""Build Crow Country for the PS Vita and/or Windows from your copy of the game (vitakit.build).

    uv run build.py                      # the VPK: builds/crow-2018.2.19f1-vita.vpk
    uv run build.py --windows            # a Windows (Mono) player: builds/crow-2018.2.19f1/CrowCountry.exe
    uv run build.py --vita --il2cpp      # the VPK and a Windows IL2CPP player
    uv run build.py --dry-run            # list the stages, run nothing

docs/build.md describes the requirements, the times and the other options.
"""

from vitakit.build import entry

if __name__ == '__main__':
    entry()
