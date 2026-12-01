"""Crow Country's names for its pipeline (pipeline.py), its rule modules (asset_rules.py, material_rules.py,
shader_rules.py, video_rules.py, code_trim.py) and the other tools, over the shared ones in vitakit.common: its build
switches, and the pieces of Unity's YAML its rules read and write.

`from common import X` finds every name of vitakit.common too, the port's paths (ROOT, WORK, TARGET, ...) among them:
those come from port.toml when first used."""

import re

import vitakit.common as _kit
from vitakit.common import *  # noqa: F403
from vitakit.common import Switch, add_switches


def __getattr__(name):
    """vitakit.common's names that `import *` leaves out: those read from port.toml when used (ROOT, WORK, ...)."""
    return getattr(_kit, name)


# Pieces of Unity's YAML the rules read and write. A number as the export writes it, for float(): the
# particle materials' _CameraFadeParams is {r: 0, g: Infinity, ...}, and a pattern without Infinity
# matched no such material, so the Fade particles lost _ALPHABLEND_ON (drawn opaque).
NUMBER = r'([-+\d.eE]+|-?Infinity|NaN)'
VECTOR = rf'\{{r: {NUMBER}, g: {NUMBER}, b: {NUMBER}, a: {NUMBER}\}}'  # a colour (Vector4 alike)
SHADER_LINE = re.compile(r'^  m_Shader: (\{.*\})$', re.MULTILINE)  # a material's shader reference
NAME_LINE = re.compile(r'^  m_Name: ?(.*)$', re.MULTILINE)  # the first is the main object's name


def builtin_shader(file_id):
    """A reference to a built-in shader: Standard 46, Legacy Shaders/Diffuse 7, Particles/Standard Surface 210."""
    return f'{{fileID: {file_id}, guid: 0000000000000000f000000000000000, type: 0}}'


BUILTIN_STANDARD = builtin_shader(46)
BUILTIN_LEGACY_DIFFUSE = builtin_shader(7)
BUILTIN_PARTICLES_SURFACE = builtin_shader(210)


# ---------------------------------------------------------------- build switches

# Crow Country's build switches (Switch: stage, values, default with the PS Vita's scene data, without, platforms),
# in the order the stages log them; the kit's CROW_GFX_JOBS (the pipeline's boot_config) comes between the code
# switches and CROW_ALLOW_SCENE_FAILURES, where it always was. Each is checked and resolved by build_switches, logged
# by the stages and recorded with the project and the PS Vita build's code stage, so that build and quickcode warn
# when one differs from what the project or the build had. The editor gets each build switch's value explicitly
# (unity/BuildUtil.cs: Switch). docs/build.md describes them.
add_switches(
    {
        # 1: a Windows player with the PS Vita's scene data (the defaults below as on the PS Vita), for measurements.
        'CROW_VITA_DATA': Switch('build', '0 1', '0', '0'),
        # Enemies' random looks (RandomVariant) picked at build time, every enemy's in every scene
        # (unity/VariantBake.cs).
        'CROW_VARIANT_BAKE': Switch('build', 'on off', 'on', 'off'),
        # The player's ProBuilder meshes built at build time (unity/ProBuilderMeshes.cs); bake keeps the components.
        'CROW_PROBUILDER': Switch('build', 'on bake off', 'on', 'off'),
        # The static merge (unity/MergeScenes.cs, compat/Merge.cs); ab keeps the parts' meshes for -crow-merge off.
        'CROW_MERGE': Switch('build', 'on ab off', 'on', 'off'),
        # The merge's largest part in vertices and its budget per scene in KB; unset: Merge's own.
        'CROW_MERGE_MAX_VERTICES': Switch('build', '', '', ''),
        'CROW_MERGE_MAX_KB': Switch('build', '', '', ''),
        # The scene split after the merge (Merge.Split): on, the still parts; movers, also those that move on their
        # own.
        'CROW_SPLIT': Switch('build', 'movers on off', 'movers', 'off'),
        # The player merge (unity/PlayerMerge.cs); ab keeps the parts for -crow-player-merge off. PARTIAL=1 merges
        # with the uses of the scenes there are (a test build before any full one).
        'CROW_PLAYER_MERGE': Switch('build', 'on ab off', 'on', 'off'),
        'CROW_PLAYER_MERGE_PARTIAL': Switch('build', '0 1', '0', '0'),
        # MeshCombineStudio's run-time combining done at build time, and the combined sources' renderers left out
        # (unity/MeshCombineBake.cs).
        'CROW_MCS_BAKE': Switch('build', 'on off', 'on', 'off'),
        'CROW_MCS_STRIP': Switch('build', 'on off', 'CROW_MCS_BAKE', 'CROW_MCS_BAKE'),
        # The inert scripts left out of the scenes (unity/StripScenes.cs).
        'CROW_STRIP': Switch('build', 'on off', 'on', 'off'),
        # See-through layers stacked at one place drawn once, with the stack's alpha (unity/StackedLayers.cs).
        'CROW_STACK_FOLD': Switch('build', 'on off', 'on', 'off'),
        # Opaque faces of the game's other shaders just behind a depth-layered wall moved further back
        # (unity/BackingFaces.cs).
        'CROW_BACKING': Switch('build', 'on off', 'on', 'off'),
        # The materials saved with CrowVita/Lit (asset_rules.vita_lit_overlay); off leaves the swap to run time.
        'CROW_LIT_BAKE': Switch('project', 'on off', 'on', 'on', ('vita',)),
        # on: the FSMs' compiled bodies only (rewriter/FsmCompile.cs); off keeps the originals beside them.
        'CROW_FSM_COMPILE': Switch('code', 'on off', 'off', 'off'),
        # 1: PlayMaker's actions and the behaviours timed, for -crow-action-profile (rewriter/ActionProfile.cs).
        'CROW_ACTION_PROFILE': Switch('code', '0 1', '0', '0'),
    },
    before='CROW_GFX_JOBS',  # the kit's: the PS Vita player's graphics jobs, in Media/boot.config (docs/vita.md)
)
add_switches(
    {
        # 1: a build whose editor scripts failed in a scene, or with errors, goes through, for experiments.
        'CROW_ALLOW_SCENE_FAILURES': Switch('check', '0 1', '0', '0'),
    }
)
