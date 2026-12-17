import re
from clip.core.rules import CLIP_FIELDS, GIF_PUBLIC_FIELDS
from clip.core.text import secs


def public_gif(g):
    pub = {k: g.get(k, "") for k in GIF_PUBLIC_FIELDS}
    if g.get("clip"):
        pub["clip"] = {k: g["clip"][k] for k in CLIP_FIELDS if k in g["clip"]}
    return pub


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def library_overlap(rng, start, end):
    """Only the selected source ranges belong to a montage; the gaps do not."""
    return sum(overlap(start, end, r["start_s"], r["end_s"]) for r in rng.get("segments") or [rng])


def link_origin(page, entry):
    """New link clips store exact times. Old pages may end with '(clip 1:57-end)'."""
    match = re.fullmatch(r"(https?://\S+)(?: \(clip ([\d:.]+)\s*[-–]\s*(?:[\d:.]+|end)\))?",
                         page.get("source") or "")
    url = match[1] if match else None
    saved = entry.get("link_range")
    return url, saved["start_s"] if saved else secs(match[2]) if match and match[2] else 0.0
