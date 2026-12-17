from clip.core.rules import LITE_BOX, SUB_H, SUB_STYLE, SUB_W
from clip.core.text import even


def display_w(v):
    try:
        n, d = (int(x) for x in (v.get("sample_aspect_ratio") or "1:1").split(":"))
    except ValueError:
        n = d = 1
    return v["width"] * (n / d if n and d else 1)


def fit(v, max_w, max_h):
    dw, h = display_w(v), v["height"]
    k = min(1.0, max_w / dw, max_h / h)
    return even(dw * k), even(h * k)


def sub_style(w, h):
    """SUB_STYLE for a w x h MP4: the same look; on a frame narrower than ~4:3 the size follows the width (SUB_W)."""
    k = min(1.0, SUB_W * w / (SUB_H * h))
    if k >= 0.999:
        return SUB_STYLE
    return (f"FontName=DejaVu Sans,Bold=1,FontSize={20 * k:.1f},Outline={max(0.8, 2 * k):.1f},Shadow=0,"
            f"MarginV={12 * k:.1f}")


def shown_dims(v):
    """Display size (sample aspect and rotation applied): what ffmpeg's filters see after autorotate."""
    dw, h = display_w(v), v["height"]
    rot = next((abs(int(float(sd.get("rotation", 0)))) for sd in v.get("side_data_list") or [] if "rotation" in sd), 0)
    return (h, dw) if rot in (90, 270) else (dw, h)


def lite_dims(v):
    """Display size after rotation, fitted into LITE_BOX (by orientation), aspect kept, never upscaled, even."""
    dw, h = shown_dims(v)
    mw, mh = LITE_BOX if dw >= h else LITE_BOX[::-1]
    k = min(1.0, mw / dw, mh / h)
    return even(dw * k), even(h * k)


def cue_chars(w, h):
    """Characters a cue may hold: about two lines at the sub_style size (DejaVu Sans Bold ~0.6 em per character)."""
    px = SUB_H * h * min(1.0, SUB_W * w / (SUB_H * h))
    return max(40, min(90, int(2 * w / (0.6 * px))))
