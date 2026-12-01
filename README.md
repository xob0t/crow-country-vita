# Crow Country Vita

[Crow Country](https://store.steampowered.com/app/1996010/) on a PS Vita. A pipeline takes the PC release (Unity 2022.3.49f1) and rebuilds it as a Unity 2018.2 project, since 2018.2 is the last Unity with a Vita build module, then builds that for the Vita. It builds on [vita-port-kit](https://github.com/xob0t/vita-port-kit) for the shared pipeline, setup and console tools, following [The Drifter's port](https://github.com/xob0t/the-drifter-vita).

There are no game files in this repository. You bring your own copy, and the pipeline only reads it.

## Where it stands

The game is fully playable from start to finish, at 30 fps nearly everywhere.

- Loading a large area takes a while, up to about 20 seconds.
- The biggest fights can drop a little below 30 fps.

Other than that there are no known issues. [docs/status.md](docs/status.md) has the measurements.

## Building

You need Windows 10 or 11, Crow Country from Steam or GOG, about 20 GB of free disk space, and a console on HENkaku or Ensō with VitaShell.

### What the build installs

`build.py` builds the PS Vita player with `vitakit.builder` without installing Unity or needing a Unity license (`uv run build.py --unity` builds with the Unity editor instead). The first time it runs, setup puts what the build needs into a shared tools folder (`%LOCALAPPDATA%\vita-port-kit`, reused across ports; `VITA_PORT_KIT_HOME` moves it):

- **Files extracted from Unity 2018.2.19f1's installers** (the PS Vita player, IL2CPP tools and shaders, without installing the editor).
- **Sony's PS Vita SDK 3.570**, from archive.org, in `%LOCALAPPDATA%\vita-port-kit\psp2-sdk` (0.6 GB, skipped if `SCE_PSP2_SDK_DIR` or an existing SDK is already on the machine). Setup sets the `SCE_PSP2_SDK_DIR` variable for your user. To use your own copy of the SDK instead, pass `--vita-sdk <archive or folder>`.
- **AssetRipper 2.0.0, the .NET 8 SDK, Mono.Cecil and USCSandbox**.
- **Python packages**, in `.venv` inside the extracted folder.

Every download is checked against a pinned hash, and the Unity installers must carry Unity's signature before anything is extracted from them. `uv run tools/setup.py --vita --dry-run` lists what setup would install, and changes nothing. To remove it all later, delete the extracted folder and `%LOCALAPPDATA%\vita-port-kit`.

### Steps

1. Install [uv](https://docs.astral.sh/uv/): open PowerShell from the Start menu and run

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Download [crow-country-vita.zip](https://github.com/xob0t/crow-country-vita/releases/latest/download/crow-country-vita.zip) and extract it (or clone this repository). Keep the folder path short if Windows long paths are off ([docs/build.md](docs/build.md#build)).

3. Open the extracted folder, right-click in it, choose **Open in Terminal** (on Windows 10: Shift + right-click, **Open PowerShell window here**), and run:

   ```powershell
   uv run build.py
   ```

   The VPK is `builds/crow-2018.2.19f1-vita.vpk`. Install it with VitaShell.

After the first run, `build.py` skips what is already installed. [docs/build.md](docs/build.md) has the details and what to do when something fails. [docs/vita.md](docs/vita.md) covers installing the VPK on the console.

## License

The pipeline is MIT-licensed ([LICENSE](LICENSE)). The USCSandbox patches it applies come from `vita-port-kit` under GPL-3.0, like the code they change ([THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES)).
