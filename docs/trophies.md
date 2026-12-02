# PS Vita Trophies

Crow Country on PS Vita ships a local PS Vita trophy set (`CROW00001_00`, `large` policy: 1 Platinum + 15 trophies, 960 points) powered by `vita-port-kit`'s trophy packer (`vitakit.trophies`), native plugin (`CrowTrophy.suprx`), and managed runtime (`kit:compat/Trophies.cs` + `kit:compat/PowerWatch.cs`).

## Requirements on PS Vita

- **PS Vita on retail firmware (HENkaku / Ensō)**: install the [NoTrpDrm](https://github.com/Rinnegatamante/NoTrpDrm) taiHEN plugin under `*main` in `ur0:tai/config.txt` and reboot.
  - NoTrpDrm disables the firmware's NP communication-signature check and `TROPHY.TRP` signature check so unsigned homebrew trophy packs work.
  - **NoNpDrm is not a substitute** — it does not patch trophy signature checks.
  - Without NoTrpDrm, trophy setup fails with `0x8055160c` or `0x80551617`; `CrowCompat.Trophies` logs one `CROW_TROPHY disabled: ...` line and disables trophies for the session so gameplay is unaffected.
- **Vita3K**: accepts unsigned trophy packs directly with no plugin required.
- **Local-only / PSN caution**: homebrew trophy sets are not registered on Sony's servers. Treat them as local-only and do not sync a console containing homebrew trophy databases with a live PlayStation Network account.

## What is mapped

All 15 Steam achievements for app `1996010` (whose Steam API names `SECRET_MAP`..`S_RANK` match `CrowCountryAchievements.steamIDs[1..15]`) are fetched at build time into `work/trophies/cache/` and paired with the Platinum trophy (`id = 0`, *Crow Country Platinum*, unlocked automatically by the PS Vita firmware when trophies `1..15` are unlocked).

- **`port.toml [trophies]`** sets `policy = "large"` and `[trophies.platinum]`. Trophy grades are fitted deterministically from Steam's global unlock percentages by `vitakit.trophies.fit_grades` into Sony's `large` point budget (950–1,050 points; 9 Gold + 4 Silver + 2 Bronze = 960 points).
- **`trophies.lock`** locks the key→ID order (`SECRET_MAP` = `1` through `S_RANK` = `15`, matching `CrowCountryAchievements.steamIDs`).
- Achievement names, descriptions, hidden flags, global unlock percentages, and icons are fetched from Steam on the user's machine at build time and are not committed or redistributed by this repository.

**Keep IDs stable once shipped:** the PS Vita trophy database indexes unlocks by integer `id` (`0..127`), not by key.

### Icons

No trophy PNGs are committed in this repository; resolved icons are written into `work/trophies/resolved/` at build time:

- **Trophies `1..15` (`TROP001.PNG`..`TROP015.PNG`, 240×240 RGBA)**: fetched from Steam's public achievement icon CDN and resized with Lanczos resampling.
- **Set banner (`ICON0.PNG`, 320×176 RGBA)**: composed from the game's LiveArea/store art (`work/livearea/store/capsule.jpg`) fetched at build time.
- **Platinum (`TROP000.PNG`, 240×240 RGBA) and offline fallbacks**: drawn deterministically at build time by `vitakit.trophy_icons`. Offline builds with no cache fall back to generated placeholders and `port.toml`/`trophies.lock` text with a clear log line instead of failing.

## How it is wired

1. **Rewriter pass (`RouteAchievements` in `tools/downgrade/rewriter/Patches.cs`, registered in `tools/downgrade/DowngradeAssemblies.cs`)**:
   - `CrowCountryAchievements.Update()` polls PlayMaker's global `TrophyArray[1..15]` every 31 frames and calls `UnlockIfNot(id)` for any set entry.
   - `RouteAchievements` removes `Update()`'s `PlatformAPI.api` readiness check and initial stubbed `IsAchievementComplete` loop so both Steam and GOG builds poll `TrophyArray` even with `Facepunch.Steamworks.Win64` and `GalaxyCSharp` stubbed.
   - `RouteAchievements` replaces `UnlockIfNot(int id)` with a local `_alreadyUnlocked[id]` check + `CrowCompat.Trophies.Unlock(GetIDString(id))`, avoiding stubbed store retries and allocations.
   - Because `TrophyArray` is saved in `SaveFilterSettingsAndUnlocks` and `SaveFilterProgress`, loading a save or booting with existing unlocks replays them into `CrowCompat.Trophies` (with already-unlocked trophies deduplicated against the PS Vita trophy database).
   - On Windows builds, `CrowCompat.Trophies.Unlock` is a no-op.
2. **Compat library (`CrowCompat.dll`)**:
   - Compiles `kit:compat/Trophies.cs` alongside `kit:compat/PowerWatch.cs` (rendered with `Crow` names from `port.toml [assets]`).
   - `Diag.Install()` (`tools/downgrade/compat/Diag.cs`) runs `Guard("Trophies", Trophies.Install)` after `PowerWatch` and `Clock`.
   - Passing `-crow-trophies off` in `ux0:data/crow/args.txt` disables trophy initialization and unlocks for a test run.
3. **Build outputs**:
   - `sce_sys/trophy/CROW00001_00/TROPHY.TRP` — v2 unencrypted trophy pack.
   - `Media/Plugins/trophies.tsv` — runtime key-to-ID map (`np_comm_id\tCROW00001_00`, then `<id>\t<key>`).
   - `Media/Plugins/CrowTrophy.suprx` and `CrowTrophy.suprx.b.suprx` — native PRX wrapping `SceNpTrophy` and `SceNpTrophySetupDialog`.
   - `ApplicationInfo.cpp` (`vitakit.builder`) / `PlayerSettings.PSVita` (`--unity` editor build) sets `CROW00001_00` and the trophy pack path. `NP_COMMUNICATION_ID` is intentionally omitted from `sce_sys/param.sfo`.

## Testing

### Local checks (no console)

```powershell
# Populate Steam cache (work/trophies/cache/), build TROPHY.TRP + trophies.tsv, and verify (including psp2pubcmd)
uv run python -m vitakit.trophies fetch
uv run python -m vitakit.trophies build
uv run python -m vitakit.trophies verify work/trophies/TROPHY.TRP

# Full PS Vita build (runs fetch+build automatically, plus CrowTrophy.suprx)
uv run build.py
```

### Vita3K and console verification checklist

1. **Setup dialog**: launch a freshly installed VPK; confirm the system trophy setup dialog runs once on first boot, logs `CROW_TROPHY setup started (CROW00001_00, 15 mapped)` followed by `CROW_TROPHY ready (CROW00001_00, <N> already unlocked)`, and registers **Crow Country** in the Trophies app with `icon0.png` and 16 entries.
2. **Unlock toast**: trigger an achievement in gameplay (e.g. `CHECKING_IN` — talk to Arthur at the car in Roadside); confirm the PS Vita trophy notification toast appears and `CROW_TROPHY unlocked #002 (CHECKING_IN)` is logged.
3. **Restore on load**: boot with a save/settings containing previously unlocked entries in `TrophyArray`; confirm missing trophies unlock once and already-unlocked ones do not re-toast on subsequent launches.
4. **Platinum**: unlock all 15 regular trophies (`1..15`) and confirm the firmware automatically awards trophy `#000` (*Crow Country Platinum*).
5. **Without NoTrpDrm (retail PS Vita only)**: launch with NoTrpDrm disabled; confirm setup fails gracefully with `0x8055160c` or `0x80551617`, logs one `CROW_TROPHY disabled: ... (install NoTrpDrm under *main for retail firmware)` line, and gameplay continues normally.
6. **Opt-out flag**: launch with `-crow-trophies off` in `ux0:data/crow/args.txt` and confirm `CROW_TROPHY disabled: -crow-trophies off` is logged.
