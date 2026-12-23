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


def _palette(img, n=6):
    from PIL import Image

    im = img.convert("RGB").resize((60, 60))
    q = im.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    return [tuple(pal[i * 3 : i * 3 + 3]) for _, i in sorted(q.getcolors() or [], reverse=True)]


def _dist(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _tame(rgb, lmin, lmax, smax):
    r, g, b = (c / 255 for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return [c * 255 for c in colorsys.hls_to_rgb(h, min(max(l, lmin), lmax), min(s, smax))]


def spine_palette(img) -> dict:
    """背表紙の装丁用の色：地の色・文字・箔に加えて、上下の帯の色と差し色。"""
    base = spine_style(dominant_color(img))
    bg = tuple(int(base["bg"][i : i + 2], 16) for i in (1, 3, 5))
    cols = [c for c in _palette(img) if min(c) <= 225] or [bg]
    second = next((c for c in cols if _dist(c, bg) > 70), None)
    if second is None:  # 1色だけの表紙は、地の色を濃く（明るい地なら暗く）して帯にする
        h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in bg))
        second = tuple(c * 255 for c in colorsys.hls_to_rgb(h, l - .12 if l > .3 else l + .14, s))
    sat = lambda c: colorsys.rgb_to_hls(*(x / 255 for x in c))[2]
    accent = max(cols, key=lambda c: sat(c) * (1 if _dist(c, bg) > 60 else .2))
    band = _hex(_tame(second, .12, .55, .7))
    if band == base["bg"]:
        band = _hex(_tame(tuple(max(0, c - 40) for c in bg), .08, .5, .7))
    return {**base, "band": band, "accent": _hex(_tame(accent, .3, .65, .85))}


def spine_from_bytes(data: bytes) -> dict:
    from PIL import Image

    return spine_palette(Image.open(io.BytesIO(data)))
