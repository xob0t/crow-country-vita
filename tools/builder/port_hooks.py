"""Crow Country's hooks for vitakit.builder (port.toml [builder] hooks)."""

import sys
from pathlib import Path

from vitakit.builder import hooks, shader_object

BUILDER = Path(__file__).resolve().parent
DOWNGRADE = BUILDER.parent / 'downgrade'

if str(BUILDER) not in sys.path:
    sys.path.insert(0, str(BUILDER))
if str(DOWNGRADE) not in sys.path:
    sys.path.insert(0, str(DOWNGRADE))

import scene_passes  # noqa: E402


def _pipeline():
    if str(DOWNGRADE) not in sys.path:
        sys.path.insert(0, str(DOWNGRADE))
    import pipeline

    return pipeline.PIPELINE


def finish(out):
    from vitakit.downgrade.pipeline import reproducible_player_data

    reproducible_player_data(out / 'Media')
    pl = _pipeline()
    pl.native_plugins(out)
    pl.boot_config(out)


def package(out):
    from vitakit.downgrade.pipeline import package_vita

    package_vita(out)


hooks.register('finish', finish)
hooks.register('package', package)
hooks.register('extra_scenes', scene_passes.extra_scenes)
hooks.register('process_scene', scene_passes.process_scene)

shader_object.SHORTHANDS.update(
    {
        'multi_compile_fwdbase': [
            ['DIRECTIONAL'],
            [None, 'LIGHTPROBE_SH'],
            [None, 'SHADOWS_SCREEN'],
            [None, 'VERTEXLIGHT_ON'],
        ],
    }
)
