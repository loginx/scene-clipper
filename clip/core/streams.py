import re
from clip.core.rules import ENG
from clip.errors import ClipError


def lang(s): return (s.get("tags") or {}).get("language", "").lower()


def stitle(s): return (s.get("tags") or {}).get("title", "")


def disp(s, k): return bool((s.get("disposition") or {}).get(k))


def is_hi(s): return disp(s, "hearing_impaired") or bool(re.search(r"\b(sdh|cc|hi)\b", stitle(s).lower()))


def pick_audio(streams, idx):
    aud = [s for s in streams if s["codec_type"] == "audio"]
    if idx is not None:
        chosen = next((s for s in aud if s["index"] == idx), None)
        if not chosen:
            raise ClipError(f"stream {idx} is not an audio stream")
        return chosen
    rank = lambda s: (lang(s) not in ENG, disp(s, "comment") or "comment" in stitle(s).lower(), not disp(s, "default"), s["index"])
    return min(aud, key=rank) if aud else None


def eng_subs(streams, kinds):
    subs = [s for s in streams if s["codec_type"] == "subtitle" and s.get("codec_name") in kinds and lang(s) in ENG
            and not disp(s, "forced") and "forced" not in stitle(s).lower()]
    return sorted(subs, key=lambda s: (is_hi(s), not disp(s, "default"), s["index"]))


def video_stream(streams):
    v = next((s for s in streams if s["codec_type"] == "video" and not disp(s, "attached_pic")), None)
    if not v:
        raise ClipError("no video stream")
    return v


def hdr_kind(v):
    """'pq'/'hlg' for HDR, None for SDR. Exits on Dolby Vision without a compatible base layer (profile 5)."""
    dv = next((x for x in v.get("side_data_list") or [] if "dv_profile" in x), None)
    if dv and dv.get("dv_bl_signal_compatibility_id") == 0:
        raise ClipError(f"this file is Dolby Vision profile {dv.get('dv_profile')} with no HDR10/SDR base layer: ffmpeg here "
                 "cannot tone-map it (needs libplacebo on a GPU). Use another version of the movie (--file).")
    return {"smpte2084": "pq", "arib-std-b67": "hlg"}.get(v.get("color_transfer"))
