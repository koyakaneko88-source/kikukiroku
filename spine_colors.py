"""表紙の画像から、背表紙の色を決める。"""
from __future__ import annotations

import colorsys
import io


def dominant_color(img) -> tuple[int, int, int]:
    """表紙でいちばん面積の大きい色（白っぽい余白は除く）。"""
    from PIL import Image

    im = img.convert("RGB").resize((48, 48))
    q = im.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors() or [], reverse=True)
    first = None
    for _, idx in counts:
        rgb = tuple(pal[idx * 3 : idx * 3 + 3])
        first = first or rgb
        if min(rgb) > 215:  # ほぼ白は背表紙に向かない
            continue
        return rgb
    return first or (90, 70, 50)


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c))) for c in rgb)


def spine_style(rgb) -> dict:
    """背表紙の地の色・文字の色・箔の色。明るすぎ・暗すぎを本棚向きに整える。"""
    r, g, b = (c / 255 for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = min(max(l, 0.16), 0.62)
    s = min(s, 0.75)
    bg = [c * 255 for c in colorsys.hls_to_rgb(h, l, s)]
    lum = 0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]
    light = lum > 140
    return {
        "bg": _hex(bg),
        "fg": "#2a1d12" if light else "#f3e7cc",
        "foil": "#6e4f17" if light else "#d9b46a",
    }


def spine_from_bytes(data: bytes) -> dict:
    from PIL import Image

    return spine_style(dominant_color(Image.open(io.BytesIO(data))))
