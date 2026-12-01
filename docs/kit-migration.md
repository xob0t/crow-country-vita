# Crow Country (crow-country-vita)

### port.toml

```toml
[game]
name = "Crow Country"
slug = "crow"
exe = "Crow Country.exe"
steam_folder = "Crow Country"
steam_app_id = "1996010"
gog_folder = "Crow Country"
env_prefix = "CROW"
source_unity = "2022.3.49f1"

[target]
unity = "2018.2.19f1"

[assets]
prefix = "Crow"
game_assembly = "Recovered.CrowCountry"

# [builder]: none; the editor builds the PS Vita player ([setup] vita = "editor")

[downgrade]
player_exe = "CrowCountry.exe"
vita_data_switch = "CROW_VITA_DATA"
desktop = "crow-country-runs"

[vita]
title_id = "CROW00001"
saves_folder = "CrowCountry"
host_fallbacks = ["DRIFTER_VITA_HOST"]

[setup]
vita = "editor"

[paths]
longest = { vita = 114, il2cpp = 150 }   # max roots 144 (the link result) and 108 (the IL2CPP Windows player)
long_paths_off = 188                     # 70 with Windows' long paths off

[doctor]
gog_id = "1109825617"
extra_python_modules = { av = "PyAV" }

[doctor.game_code]
"cc90ced94d880c2d3b2e4defa8e150c726cd4f65d02e541f23c48c864d756997" = "Steam build 18838972"
"c2583cb7a896399a022af5928156f6dd5dd23d1be6007b04f8be7beb6283ff3f" = "GOG build 58711154377035024"

[livearea.sources]
"capsule.jpg" = ["capsule_616x353.jpg", "7aa5b45abc4dda4565ef05a0095aa935fa14136bf5c732b9b07e3a18b89fd315"]
"library.jpg" = ["library_600x900_2x.jpg", "ac3b255c0470fb08b1191f7e8da06534a24f20a9d91778387a23ccb7c6165d6c"]
"hero.jpg" = ["library_hero.jpg", "9669615f6cc728bf238b7a6b3257918a3a09b5b957306e2c402025ee2d2e1877"]

[livearea.images]
"icon0.png" = { source = "library.jpg", crop = [225, 360, 385, 520] }
"bg0.png" = { source = "hero.jpg" }
"gate.png" = { source = "capsule.jpg" }
"pic0.png" = { source = "capsule.jpg" }
```

### pyproject.toml

Pins `vitakit` to `https://github.com/xob0t/vita-port-kit` at commit `59ac8d784e1dab85876b0cf9f699247646ab3952` under `[tool.uv.sources]`, keeping only the packages Crow Country's own modules import directly (`av`, `dnfile`, `numpy`, `pillow`, `pycryptodome`, `unitypy`).

### Shims and modules

- Shims for `tools/setup.py`, `build.py`, `lock.py`, `vita.py`, `run_player.py` (its `player_copy` is in the kit's), `livearea.py`; `doctor.py`, `progress.py`, `winapi.py` (Crow Country's is the kit's) deleted.

### tools/downgrade: C#, C, patches and scripts

Counts: 20 deleted (a), 0 deleted with a define or opt-in (b), 70 kept (c), 8 split (d).

- Deleted, the kit's rendered copy replaces it: `Compat2018.cs`, `LoadCheck.cs`, `SerializedLayout.cs`, `StubAssembly.cs`, `compat/ApiShims.cs`, `compat/Clock.cs`, `compat/Helpers.cs`, `compat/PowerWatch.cs`, `compat/RewiredPlatform.cs`, `compat/RewriterRuntime.cs`, `compat/TextCore.cs`, `compat/Window.cs`, `mute_players.ps1`, `native/clock/build.py`, `native/clock/clock.c`, `native/clock/threads.c`, `patches/uscsandbox-staterefs.patch`, `patches/uscsandbox-swizzle.patch`, `patches/uscsandbox-tiers.patch`, `rewriter/Runtime.cs`.
- Kept: `TrimAssemblies.cs`, `compat/ActionProfile.cs`, `compat/Addressables.cs`, `compat/Alloc.cs`, `compat/Audio.cs`, `compat/AudioCensus.cs`, `compat/CamEffect.cs`, `compat/Cameras.cs`, `compat/CrowEvents.cs`, `compat/Cuts.cs`, `compat/Decor.cs`, `compat/Diag.cs`, `compat/Draws.cs`, `compat/EnemyCost.cs`, `compat/EnemyRebuild.cs`, `compat/EnemySplit.cs`, `compat/FastPaths.cs`, `compat/Fight.cs`, `compat/FixedStep.cs`, `compat/FsmCompile.cs`, `compat/FsmTrim.cs`, `compat/IdleAudio.cs`, `compat/InputProbe.cs`, `compat/Loading.cs`, `compat/LoopProfile.cs`, `compat/MapPan.cs`, `compat/Memory.cs`, `compat/Merge.cs`, `compat/MergeEnemies.cs`, `compat/MergeSplit.cs`, `compat/MeshRelease.cs`, `compat/Pad.cs`, `compat/Particles.cs`, `compat/Perf.cs`, `compat/PlayerMerge.cs`, `compat/ProbeFiles.cs`, `compat/Quality.cs`, `compat/ScaledColliders.cs`, `compat/SceneFlow.cs`, `compat/SceneSplit.cs`, `compat/ScriptCost.cs`, `compat/Threads.cs` (the loader and FMOD thread moves, through KitClock's thread functions), `compat/Tweens.cs`, `compat/UiPark.cs`, `compat/Video.cs`, `compat/VitaLit.cs`, `rewriter/ActionProfile.cs`, `rewriter/Alloc.cs`, `rewriter/Cuts.cs`, `rewriter/Decor.cs`, `rewriter/EnemySplit.cs`, `rewriter/FastPaths.cs`, `rewriter/FsmCompile.cs`, `rewriter/FsmTrim.cs`, `rewriter/IdleAudio.cs`, `rewriter/LoadStats.cs`, `rewriter/Pad.cs`, `rewriter/ScriptCost.cs`, `rewriter/Tweens.cs`, `unity/BackingFaces.cs`, `unity/MergeScenes.cs`, `unity/MeshCombineBake.cs`, `unity/PlayerMerge.cs`, `unity/ProBuilderMeshes.cs`, `unity/StackedLayers.cs`, `unity/StripScenes.cs`, `unity/VariantBake.cs`, `vita_shaders/CrowLit.shader`, `vita_shaders/CrowParticles.shader`, `vita_shaders/CrowPost.shader`.
- Split, the kit's file plus the port's remainder from `docs/port-remainders/crow-country-vita/tools/downgrade/` at the same path:
  - `DowngradeAssemblies.cs`: kit `DowngradeAssemblies.cs`, remainder [`DowngradeAssemblies.cs`](port-remainders/crow-country-vita/tools/downgrade/DowngradeAssemblies.cs)
  - `compat/Saves.cs`: kit `compat/Saves.cs`, remainder [`compat/Saves.cs`](port-remainders/crow-country-vita/tools/downgrade/compat/Saves.cs)
  - `compat/Settings.cs`: kit `compat/Settings.cs`, remainder [`compat/Settings.cs`](port-remainders/crow-country-vita/tools/downgrade/compat/Settings.cs)
  - `rewriter/Patches.cs`: kit `rewriter/Patches.cs`, remainder [`rewriter/Patches.cs`](port-remainders/crow-country-vita/tools/downgrade/rewriter/Patches.cs)
  - `rewriter/PlayMakerData.cs`: kit `rewriter/Stack.cs`, remainder [`rewriter/PlayMakerData.cs`](port-remainders/crow-country-vita/tools/downgrade/rewriter/PlayMakerData.cs)
  - `rewriter/Redirect.cs`: kit `rewriter/Redirect.cs`, remainder [`rewriter/Redirect.cs`](port-remainders/crow-country-vita/tools/downgrade/rewriter/Redirect.cs)
  - `unity/BuildUtil.cs`: kit `unity/BuildUtil.cs`, remainder [`unity/BuildUtil.cs`](port-remainders/crow-country-vita/tools/downgrade/unity/BuildUtil.cs)
  - `unity/DowngradeBuild.cs`: kit `unity/DowngradeBuild.cs`, remainder [`unity/DowngradeBuild.cs`](port-remainders/crow-country-vita/tools/downgrade/unity/DowngradeBuild.cs)
- StubAssembly, SerializedLayout and LoadCheck compile from the kit's files (`source()`), with no defines.

### tools/builder

- No builder: nothing to change.

### Pipeline subclass

```python
class CrowCountry(Pipeline):
    compat_parts = [
        'kit:Compat2018.cs',
        'kit:compat/ApiShims.cs',
        'kit:compat/TextCore.cs',
        'compat/Addressables.cs',
        'compat/Video.cs',
        'compat/ProbeFiles.cs',
        'kit:compat/Helpers.cs',
        'compat/Diag.cs',
        'compat/CrowEvents.cs',
        'compat/InputProbe.cs',
        'compat/CamEffect.cs',
        'compat/Quality.cs',
        'compat/LoopProfile.cs',
        'kit:compat/Window.cs',
        'kit:compat/Saves.cs',
        'compat/Saves.cs',
        'kit:compat/RewiredPlatform.cs',
        'compat/Memory.cs',
        'compat/MeshRelease.cs',
        'kit:compat/Settings.cs',
        'compat/Settings.cs',
        'compat/Loading.cs',
        'compat/SceneFlow.cs',
        'kit:compat/RewriterRuntime.cs',
        'compat/ScriptCost.cs',
        'compat/Draws.cs',
        'compat/Merge.cs',
        'compat/MergeSplit.cs',
        'compat/Perf.cs',
        'compat/Particles.cs',
        'compat/SceneSplit.cs',
        'compat/MapPan.cs',
        'kit:compat/PowerWatch.cs',
        'kit:compat/Clock.cs',
        'compat/Audio.cs',
        'compat/AudioCensus.cs',
        'compat/Threads.cs',
        'compat/Alloc.cs',
        'compat/IdleAudio.cs',
        'compat/VitaLit.cs',
        'compat/Fight.cs',
        'compat/EnemyCost.cs',
        'compat/ActionProfile.cs',
        'compat/FixedStep.cs',
        'compat/ScaledColliders.cs',
        'compat/EnemySplit.cs',
        'compat/FastPaths.cs',
        'compat/Cameras.cs',
        'compat/UiPark.cs',
        'compat/Decor.cs',
        'compat/Cuts.cs',
        'compat/EnemyRebuild.cs',
        'compat/MergeEnemies.cs',
        'compat/PlayerMerge.cs',
        'compat/FsmTrim.cs',
        'compat/FsmCompile.cs',
        'compat/Pad.cs',
        'compat/Tweens.cs',
    ]
    rewriter_parts = [
        'kit:DowngradeAssemblies.cs',
        'DowngradeAssemblies.cs',
        'kit:rewriter/Redirect.cs',
        'rewriter/Redirect.cs',
        'kit:rewriter/Runtime.cs',
        'kit:rewriter/Patches.cs',
        'rewriter/Patches.cs',
        'rewriter/ScriptCost.cs',
        'rewriter/IdleAudio.cs',
        'rewriter/Alloc.cs',
        'rewriter/LoadStats.cs',
        'kit:rewriter/Stack.cs',
        'rewriter/PlayMakerData.cs',
        'rewriter/ActionProfile.cs',
        'rewriter/EnemySplit.cs',
        'rewriter/FastPaths.cs',
        'rewriter/Decor.cs',
        'rewriter/Cuts.cs',
        'rewriter/FsmTrim.cs',
        'rewriter/FsmCompile.cs',
        'rewriter/Pad.cs',
        'rewriter/Tweens.cs',
    ]
    kit_editor_scripts = ['unity/BuildUtil.cs', 'unity/DowngradeBuild.cs']
    compat_modules = [...]  # its COMPAT_MODULES
    roots = [...]  # its ROOTS
    stubbed_on = {...}  # its STUBBED_ON
    assembly_names = {...}  # its ASSEMBLY_NAMES
    native_plugins_built = {'clock': []}
    rip_settings = {**RIP_SETTINGS, 'SpriteExportMode': 'Yaml'}

    def after_rewrite(self, out, version, platform, code): ...  # trim_assemblies (code_trim.py) for TRIMMED_ON

    def run_stage(self, args): ...  # its scene merge steps, if any are outside build
```

### Stays in the port

- Stays in the port: asset_rules (materials, textures, streamed meshes, video, Rewired maps), material_rules, video_rules, code_trim, shader_rules' game parts, cpuprofile, fightbench, vitalike, allocreport, buildcompare; its switches through `common.add_switches`.
- Rules: `settings_overlay(..., one_quality_level=True)` (quality settings must have one level).

### What behaves differently

- Its `run(command)` calls keep working; its root-depth check per target is `[paths]`; its rewriter output goes through `progress.run` (logged to the same file) instead of `subprocess.run`.
- Clock: `kit:compat/Clock.cs` starts from its own `[MethodImpl(MethodImplOptions.NoInlining)]` `Start()` method (with the `kit:compat/PowerWatch.cs` sleep/resume hold enabled, no `VITAKIT_CLOCK_NO_HOLD`), so Windows players no longer log the plugin's library-not-found lines.
- The rewriter: Broforce's forwarding of generic interface methods runs for it too; its own attribute retargeting and native callback fixes come with the kit's.

## Notes from applying the guide

- **Kit pin.** `pyproject.toml` pins `vitakit` to `https://github.com/xob0t/vita-port-kit` at `59ac8d784e1dab85876b0cf9f699247646ab3952` (replacing the initial local editable path). To develop against a local kit checkout without editing the pin, pass `--with-editable <kit-path>` to `uv run`.
- **Clock and PowerWatch (PR #34).** PR #34 (`t3/suspend-clock-hold`) added the Stopwatch-based `PowerWatch.cs` and updated `Clock.cs` with per-clock settle checks and failure counts. Both were merged into `vita-port-kit` (and `59ac8d7` adds the `sceRtcGetCurrentTick` RTC wake check and `Epoch` guard on top of the focus/pause hold), so Crow Country drops its own `tools/downgrade/compat/Clock.cs` and `PowerWatch.cs` and compiles `kit:compat/PowerWatch.cs` and `kit:compat/Clock.cs` with no `VITAKIT_CLOCK_NO_HOLD` define.
- **PyAV (`[doctor] extra_python_modules`).** `vita-port-kit`'s doctor no longer requires `av` by default; `port.toml` adds `[doctor] extra_python_modules = { av = "PyAV" }` for `video_rules.py`.
- **Shared console lock and `host_fallbacks`.** `vita-device` now uses the kit's shared lock file at `%LOCALAPPDATA%\vita-port-kit\vita-device.lock` (`VITA_DEVICE_LOCK` overrides it) through `tools/downgrade/lock.py`; nothing in this port reads `work/vita-device.lock` directly. `[vita] host_fallbacks = ["DRIFTER_VITA_HOST"]` preserves Crow Country's fallback after `CROW_VITA_HOST` and `VITA_HOST`.
- **Release ZIP version.** Added `VERSION` (`$Format:%(describe:tags=true,match=v[0-9]*)$`), `VERSION export-subst` in `.gitattributes`, and `fetch-depth: 0` in `.github/workflows/release.yml` so release ZIPs built with `git archive` expand the release tag for `vitakit.version`.
- **No `drive.py`.** Crow Country never had `tools/downgrade/drive.py`, so no shim was added for it.
- **`vita.keep_awake()`.** `tools/downgrade/fightbench.py` calls `vita.keep_awake()`, which is included in `vitakit.downgrade.vita` at the pinned commit.
- **Build checks.** `CrowCountry.check_build_output` keeps Crow Country's `SCENE_STEP_FAILED` check and `CROW_ALLOW_SCENE_FAILURES` switch.
- **Native plugins on Windows.** `CrowCountry.asset_rules()` passes `skipped=()` to `project.native_plugin_overlay` to match Crow Country's original rule (copying all x86_64 plugins; `run_player.player_copy` strips `steam_api*` for test runs).
