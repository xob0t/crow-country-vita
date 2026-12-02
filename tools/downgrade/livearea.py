"""PS Vita LiveArea artwork, composed from Crow Country's Steam store art (vitakit.downgrade.livearea, with
port.toml's [livearea] table: the crops are there).

    uv run tools/downgrade/livearea.py [--force]

This file is also the table's [livearea] module: it composes the table's crops as the kit does, except that the
8-bit palette gets k-means refinement. The kit's plain median cut turned Mara's pink hair beige in bg0 and pic0.
"""

from PIL import Image

from vitakit import port
from vitakit.downgrade import livearea as kit
from vitakit.downgrade.livearea import main

SOURCES = {name: (kit.cdn() + file, digest) for name, (file, digest) in kit.table()['sources'].items()}
KMEANS = 8  # refinement passes over the median-cut palette


def inputs():
    """port.toml, whose crops compose reads (the kit's stamp covers only this file for a port module)."""
    return [port.current().root / port.FILE]


def indexed(image):
    return image.convert('RGB').quantize(
        kit.PALETTE_COLORS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE, kmeans=KMEANS
    )


def compose(paths):
    composed = {}
    for name, spec in kit.table()['images'].items():
        size = kit.SIZES[name]
        if 'logo' in spec:
            logo = Image.open(paths[spec['source']]).convert('RGBA')
            composed[name] = kit.logo_gate(logo, size, spec['logo'])
        else:
            image = Image.open(paths[spec['source']]).convert('RGB')
            composed[name] = indexed(kit.cover(image, size, spec.get('crop')))
    return composed


if __name__ == '__main__':
    main()
