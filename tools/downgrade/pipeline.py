"""Translate the installed PC build of Crow Country (Unity 2022.3) into a Unity 2018.2 project and a
PS Vita player.

    uv run tools/downgrade/pipeline.py rip

Stages, each runnable alone:
  rip      AssetRipper exports the game as a project serialized for the target version.
  code     Rewrite the game's assemblies for the target (DowngradeAssemblies.cs, CrowCompat) into
           work/assemblies-<version>[-vita], from the game's Managed folder; prints what does not resolve.
  link     Run Unity's linker on the rewritten assemblies (after code), as the editor's IL2CPP build
           would, without the editor: reports in seconds what the build reports after every scene.
  loadcheck  Load every type of the rewritten assemblies and compile every method on the target's Mono
           (needs a Windows player): what Mono 2018 rejects, in seconds.
  project  Assemble work/crow-<version>[-vita]: the export with the rewritten assemblies, decompiled
           shaders over AssetRipper's dummies, the asset rules (asset_rules.py) and the build script.
  build    Import the project and build the player with the Unity editor in batch mode, into
           builds/crow-<version>[-vita].
  package  PS Vita: turn the build into builds/crow-<version>-vita.vpk, with the LiveArea art
           (port.toml's [livearea]).
  quickcode  PS Vita, after a full build: rewrite the assemblies and rebuild only the IL2CPP module and
           metadata in builds/crow-<version>-vita, replaying the build's linker and IL2CPP steps
           (minutes, not the editor's half hour). For code changes; then vita.py sync.

CROW_* environment variables switch parts of the stages on and off: common.py lists them with their
values, and docs/build.md describes them.

The game installation is only read. Outputs go to work/, builds/ and artifacts/. The stages are the shared
engine's (vitakit.downgrade.pipeline, github.com/xob0t/vita-port-kit); this file names Crow Country's parts
and rules (CrowCountry below).
"""

import re
import sys
from pathlib import Path

from asset_rules import (
    addressables_overlay,
    audio_overlay,
    canvas_channel_overlay,
    compat_component_overlay,
    i2_font_overlay,
    mesh_duplicates,
    mesh_hull_overlay,
    mesh_readable_overlay,
    mesh_uv_weld_overlay,
    mesh_weld_overlay,
    mipmap_overlay,
    name_overlay,
    npot_texture_overlay,
    render_texture_overlay,
    rewired_vita_overlay,
    scene_dedup_overlay,
    scene_reference_overlay,
    settings_overlay,
    streamed_mesh_overlay,
    texture_cap_overlay,
    texture_dedup_overlay,
    texture_overlay,
    vita_lit_overlay,
)
from asset_rules import link_xml as crow_link_xml
from code_trim import TRIMMED_ON, trim_assemblies
from common import CECIL, CSC, build_switches, log, stable_meta
from material_rules import material_keyword_overlay
from shader_rules import shader_overlay
from video_rules import video_overlay
from vitakit.downgrade.pipeline import (
    RIP_SETTINGS,
    SUMMARY_WIDTH,
    Pipeline,
    Rule,
    compile_csharp,
    editor_paths,
    source,
)
from vitakit.downgrade.rules import project

# The editor scripts' per-scene steps catch their exceptions, log them and go on, and Unity then
# reports success: a merge or split that threw halfway leaves its scene as far as it got, and an
# area whose MeshCombineStudio bake failed combines at run time again (Station Square -> Pool ran out
# of memory that way). check_build_output prints their failure lines and stops: MergeScenes.cs and
# PlayerMerge.cs write "<step> <scene> failed: <exception>"; an enemy type's or the player's atlas
# (compat/MergeEnemies.cs, compat/PlayerMerge.cs) "CROW_ENEMY_ATLAS scene=<scene> type=<type> failed: <exception>";
# MeshCombineBake.cs (the bake's and the strip's), ProBuilderMeshes.cs and VariantBake.cs a summary with
# failed=N. Any other error (a script without a failure line) counts in DOWNGRADE_BUILD's errors.
SCENE_STEP_FAILED = re.compile(
    r'^DOWNGRADE_(?:SPLIT|MERGE|PLAYER_MERGE|CROW_ENEMY_ATLAS) .* failed: .*$'
    r'|^DOWNGRADE_(?:MCS|PROBUILDER|VARIANT_BAKE) .*\bfailed=[1-9].*$',
    re.MULTILINE,
)


class CrowCountry(Pipeline):
    __doc__ = __doc__

    # The C# sources, each list in compile order: CrowCompat and the UnityEngine modules it uses, and the assembly
    # rewriter. 'kit:<path>' is the kit's file (vitakit.assets, rendered with port.toml's names); a bare path is this
    # port's. A path listed twice is the kit's file and this port's remainder of it.
    compat_parts = [  # noqa: RUF012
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
        # Crow Country's own clock keeper and its sleep and resume guard (settled readings, Unity's events), not the
        # kit's: the kit's Clock.cs and PowerWatch.cs are another design (a wall-clock gap counts as a wake).
        'compat/PowerWatch.cs',
        'compat/Clock.cs',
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
    compat_modules = [  # noqa: RUF012
        'ParticleSystemModule',
        'UIModule',
        'AssetBundleModule',
        'TextRenderingModule',
        'AudioModule',
        'VideoModule',
        'ScreenCaptureModule',
        'PhysicsModule',  # compat/Memory.cs: MeshCollider.sharedMesh
        'AnimationModule',  # compat/Decor.cs: Animator, Animation
        'ImageConversionModule',  # compat/PlayerMerge.cs: the player merge's look-check PNGs
    ]
    rewriter_parts = [  # noqa: RUF012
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
    # unity/BuildUtil.cs and unity/DowngradeBuild.cs here are the remainders of the kit's partial classes.
    kit_editor_scripts = ['unity/BuildUtil.cs', 'unity/DowngradeBuild.cs']  # noqa: RUF012
    # The roots: the game's code, and the plugins its assets reference (scenes, prefabs and assets name
    # their scripts' assemblies by GUID; counted in the export of the Steam release).
    roots = [  # noqa: RUF012
        'Assembly-CSharp',
        'Assembly-CSharp-firstpass',
        'PlayMaker',
        'MeshCombineStudio.Runtime',
        'Unity.TextMeshPro',
        'Unity.ProBuilder',
        'Rewired_Core',
        'DOTween',
        # Replaced by CrowCompat's Addressables (compat/Addressables.cs), which loads from Resources.
        '-Unity.Addressables',
        '-Unity.ResourceManager',
    ]
    # Managed wrappers of native libraries a platform lacks; their methods become no-ops
    # returning defaults, so the game's own "not available" paths run instead. The Windows players are
    # test players: with the real wrappers they signed in to the user's Steam account (achievements,
    # play time), so they get the stubs too and never call steam_api or Galaxy.
    stubbed_on = {  # noqa: RUF012
        'vita': ['Facepunch.Steamworks.Win64', 'GalaxyCSharp'],
        'windows': ['Facepunch.Steamworks.Win64', 'GalaxyCSharp'],
    }
    # The renamed game assemblies keep their originals' .meta, so the scripts' references stay valid. The
    # rewriter (DowngradeAssemblies.cs) and CrowCompat (Compat2018.cs) name them too: keep them in step.
    assembly_names = {  # noqa: RUF012
        'Recovered.CrowCountry': 'Assembly-CSharp',
        'Recovered.Firstpass': 'Assembly-CSharp-firstpass',
    }
    # The clock plugin, CrowClock.suprx and its bootstrap (the kit's native/clock with port.toml's names).
    native_plugins_built = {'clock': []}  # noqa: RUF012
    # Sprites as asset files of their own, as Crow Country's rules read them.
    rip_settings = {**RIP_SETTINGS, 'SpriteExportMode': 'Yaml'}  # noqa: RUF012
    # What quickcode compares with the last full PS Vita build: the rule sources as project read them (the rules,
    # common.py's asset lists, the PS Vita shaders vita_lit_overlay copies in, the decompiler's patches), and the
    # build script as build wrote it.
    project_sources = ('*_rules.py', 'common.py', 'vita_shaders/*', 'patches/*')

    # ------------------------------------------------------------ code

    def after_rewrite(self, out: Path, version, platform, code):
        """TrimAssemblies (code_trim.py: unused PlayMaker actions and more) on the PS Vita's rewritten assemblies,
        once they all resolve."""
        bin_dir = self.work / 'bin'
        tool = bin_dir / 'TrimAssemblies.exe'
        compile_csharp([CSC, '/nologo', f'/r:{bin_dir / CECIL.name}', f'/out:{tool}', source('TrimAssemblies.cs')])
        if platform in TRIMMED_ON and not code:
            paths = editor_paths(version, platform)
            trim_assemblies(out, version, [paths.bcl, paths.target_engine, paths.gui])

    # ------------------------------------------------------------ link.xml

    def link_check(self, version: str, platform: str):
        self.link_version = version
        return super().link_check(version, platform)

    def link_xml(self, assemblies, platform):
        """asset_rules.link_xml: the export's FSM property types, kept in the engine's modules."""
        version = getattr(self, 'link_version', None) or self.port.target_unity
        return self.crow_link_xml(version, assemblies, platform)

    def crow_link_xml(self, version, assemblies, platform):
        exported = self.work / f'rip-{version}' / 'ExportedProject'
        return crow_link_xml(exported, editor_paths(version, platform).target_engine, assemblies, platform)

    # ------------------------------------------------------------ project

    def asset_rules(self):
        """The rules for the exported assets and settings (shader_rules.py, asset_rules.py, material_rules.py,
        video_rules.py), in order: a rule reads the files the rules before it changed (current_bytes). Some hand
        what they found to later ones (found)."""
        found = {}

        def keep(name, value):
            found[name] = value
            return {}

        def link_xml(c):
            return {
                Path('Assets') / 'link.xml': self.crow_link_xml(c.version, c.assemblies, c.platform).encode(),
                Path('Assets') / 'link.xml.meta': stable_meta('asset', 'link.xml', 'TextScriptImporter').encode(),
            }

        def hulls(c):  # an overlay, and what mesh_uv_weld_overlay leaves alone
            found['hulls'] = mesh_hull_overlay(c.exported, c.overlay, c.platform, found['duplicates'])
            return found['hulls']

        def texture_dedup(c):
            found['texture copies'], renamed_references = texture_dedup_overlay(c.exported, c.overlay)
            return renamed_references

        def video(c):
            video_overlay(c.exported, c.overlay, c.excluded, c.platform)  # changes the overlay and exclusions itself

        return [
            Rule('shader', lambda c: shader_overlay(c.exported, c.game, c.version)),
            Rule('settings', lambda c: settings_overlay(c.exported, c.platform)),
            Rule(
                'native plugin',
                # Every native plugin, steam_api64 too (the kit's default leaves Steam's out).
                lambda c: project.native_plugin_overlay(c.game, skipped=()),
                platforms=('windows',),
            ),
            Rule('render texture', lambda c: render_texture_overlay(c.exported)),
            Rule('audio', lambda c: audio_overlay(c.exported, c.platform)),
            Rule('compat component', lambda c: compat_component_overlay(c.exported, c.overlay, c.platform)),
            Rule('scene reference', lambda c: scene_reference_overlay(c.exported, c.overlay)),
            Rule('canvas channel', lambda c: canvas_channel_overlay(c.exported, c.overlay)),
            Rule('rewired vita', lambda c: rewired_vita_overlay(c.exported, c.overlay, c.platform)),
            Rule('material keyword', lambda c: material_keyword_overlay(c.exported, c.game, c.overlay)),
            Rule('vita lit', lambda c: vita_lit_overlay(c.exported, c.overlay, c.platform)),
            Rule('link xml', link_xml),
            Rule('texture', lambda c: texture_overlay(c.exported, c.game, c.platform)),
            Rule('npot texture', lambda c: npot_texture_overlay(c.exported, c.overlay, c.platform)),
            Rule('texture cap', lambda c: texture_cap_overlay(c.exported, c.overlay, c.platform)),
            Rule('mipmap', lambda c: mipmap_overlay(c.exported, c.overlay, c.platform)),
            Rule('streamed mesh', lambda c: streamed_mesh_overlay(c.exported, c.game)),
            Rule('mesh duplicates', lambda c: keep('duplicates', mesh_duplicates(c.exported, c.overlay))),
            Rule(
                'mesh readable',
                lambda c: mesh_readable_overlay(c.exported, c.overlay, c.platform, found['duplicates']),
            ),
            Rule('mesh weld', lambda c: mesh_weld_overlay(c.exported, c.overlay, c.platform)),
            Rule('mesh hull', hulls),
            Rule(
                'mesh uv weld',
                lambda c: mesh_uv_weld_overlay(c.exported, c.overlay, c.platform, found['duplicates'], found['hulls']),
            ),
            Rule('texture dedup', texture_dedup),
            Rule('addressables', lambda c: addressables_overlay(c.exported)),
            Rule('name', lambda c: name_overlay(c.exported, c.game, c.overlay)),
            Rule('i2 font', lambda c: i2_font_overlay(c.exported, c.overlay, c.excluded)),
            Rule('video', video),
            Rule(
                'scene dedup',
                lambda c: scene_dedup_overlay(
                    c.exported, c.overlay, {**found['duplicates'], **found['texture copies']}, c.platform
                ),
            ),
        ]

    # ------------------------------------------------------------ build

    def check_build_output(self, output: Path, platform: str, started: float, log_path: Path):
        """Stop when a build the editor reported as a success is not one: Unity can report success after a
        failed IL2CPP step (a failed link leaves the previous build's game module), with errors in its
        report, or after scene steps of the editor scripts failed (SCENE_STEP_FAILED). A good build has no
        error; CROW_ALLOW_SCENE_FAILURES=1 lets one through with a warning."""
        player = next(output.glob('*.self'), None) if platform == 'vita' else (output if output.exists() else None)
        if player is None:
            sys.exit(f'Unity reported success but wrote no player at {output}')
        written = (
            output / 'Media' / 'globalgamemanagers'
            if platform == 'vita'
            else output.parent / f'{output.stem}_Data' / 'globalgamemanagers'
        )
        if not written.exists() or written.stat().st_mtime < started:
            sys.exit(f'Unity reported success but did not write {written}')
        log_text = log_path.read_text(encoding='utf-8', errors='replace')
        if 'BuilderFailedException' in log_text:
            sys.exit(f'Unity reported success but IL2CPP failed; see {log_path}')
        summary = re.findall(r'^DOWNGRADE_BUILD \w+ errors=(\d+)', log_text, re.MULTILINE)
        if not summary:
            sys.exit(f'The editor log has no DOWNGRADE_BUILD summary; see {log_path}')
        errors = int(summary[-1])
        failed = [line[:SUMMARY_WIDTH] for line in SCENE_STEP_FAILED.findall(log_text)]
        if errors:
            # The build report's errors, which DowngradeBuild writes beside the player.
            messages = output.with_name(output.name + '.messages.txt')
            reported = messages.read_text(encoding='utf-8', errors='replace').splitlines() if messages.exists() else []
            failed += [line[:SUMMARY_WIDTH] for line in reported if line.startswith(('Error\t', 'Exception\t'))]
        if not errors and not failed:
            return
        for line in failed[:20]:
            log(f'  {line}')
        message = (
            f'The build reports {errors} errors, and {len(failed)} lines above say what failed ({log_path}, '
            f'{output.name}.messages.txt beside the player); a good build has none'
        )
        if build_switches(platform, ('check',))['CROW_ALLOW_SCENE_FAILURES'] != '1':
            sys.exit(f'{message}. CROW_ALLOW_SCENE_FAILURES=1 lets it through')
        log(f'WARNING (CROW_ALLOW_SCENE_FAILURES=1): {message}')


PIPELINE = CrowCountry()

if __name__ == '__main__':
    PIPELINE.main()
