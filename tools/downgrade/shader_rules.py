"""Shaders: AssetRipper exports placeholders; the game's shaders are decompiled from their DX11
programs (USCSandbox, patched for Unity 2022's serialization) and rewritten by the kit's rules
(vitakit.downgrade.rules.shaders: linear fog, Unity's uniforms, 3D samplers, the CROW_ macros), with
Crow Country's own fixes here. The pipeline's asset_rules() runs shader_overlay first."""

import sys
from pathlib import Path

from vitakit.downgrade.rules import shaders

# Instructions the decompiler lost, per shader: (the decompiled text, with the instruction restored).
# - SFB/CC02RedDitherPoster's fragment program indexes a 4x4 ordered dither table by
#   (row << 2 & 12) + (column & 3), from texcoord1, the vertex program's uv times the source size
#   in texels (which nothing else reads). The float-to-uint conversion of texcoord1 that fills tmp0
#   came out missing, so tmp0 was read uninitialized (DX11's compiler rejects it; psp2cgc compiled
#   garbage dither). Row y, column x: if the original took them the other way, the pattern is
#   transposed, which an ordered dither shows the same.
DECOMPILER_FIXES = {
    'SFB/CC02RedDitherPoster': [
        (
            '                tmp0.x = float1(int1(tmp0.x) << 2);\n',
            '                tmp0.xy = floor(inp.texcoord1.yx);\n                tmp0.x = float1(int1(tmp0.x) << 2);\n',
        )
    ]
}


# Vertex inputs the target lays out differently, per shader: (the decompiled text, the target's).
# - Unlit/UIPixelate snaps its image to the screen's 416x234 grid (com.sfbgames UIPixelate): the
#   grid's offset in uv1.xy, the image's size in grid cells in uv1.zw, a Vector4 uv1 SFB's uGUI has.
#   2018.2's UIVertex.uv1 is a Vector2, so CrowCompat's VertexHelper.SetUV1 puts zw in uv2
#   (compat/ApiShims.cs), which the canvases pass (asset_rules.canvas_channel_overlay). Unread, zw
#   were 0 and the shader drew the image unsnapped.
VERTEX_INPUT_FIXES = {
    'Unlit/UIPixelate': [
        (
            '                float4 texcoord1 : TEXCOORD1;\n            };\n            struct v2f\n',
            (
                '                float4 texcoord1 : TEXCOORD1;\n                float2 texcoord2 : TEXCOORD2;\n'
                '            };\n            struct v2f\n'
            ),
        ),
        ('o.texcoord1 = v.texcoord1;', 'o.texcoord1 = float4(v.texcoord1.xy, v.texcoord2.xy);'),
    ]
}


def fix_decompiler(name, text):
    """The kit's fix hook: text with DECOMPILER_FIXES and VERTEX_INPUT_FIXES applied, and no note."""
    for old, new in DECOMPILER_FIXES.get(name, []) + VERTEX_INPUT_FIXES.get(name, []):
        if text.count(old) != 1:
            sys.exit(f'{name}: the decompiled text for a DECOMPILER_FIXES or VERTEX_INPUT_FIXES rule is not there once')
        text = text.replace(old, new)
    return text, ''


def shader_overlay(exported: Path, game: Path, version: str):
    """Replace AssetRipper's dummy shaders with decompiled source, keeping their .meta GUIDs. Shaders
    with the same name in several files (the Addressables bundle's copies) get the same source."""
    return shaders.shader_overlay(exported, game, version, fix=fix_decompiler)
