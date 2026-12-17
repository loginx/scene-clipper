from pathlib import Path
import json
import os
import re
import time
from clip.core.captions import pick_sub_lang, slice_cues, words_to_cues
from clip.core.layout import cue_chars
from clip.core.rules import TAIL_FLASH, WHISPER_PAD
from clip.core.srt import parse_srt
from clip import settings
from clip.io import aligner
from clip.io import media


def source_subs(work, info, url, start, end):
    """The uploader's own English subtitles as cues in clip time ([start, end] of the source): (cues, label) or
    (None, why). Auto-captions are not read; X serves its speech recognition as 'subtitles' (<X-word-ms> tags):
    machine-made too, not used."""
    tracks = (info or {}).get("subtitles") or {}
    key = pick_sub_lang(tracks)
    if not key:
        return None, "no English subtitles from the uploader"
    exts = [f.get("ext") for f in tracks[key]]
    fmt = next((x for x in ("srt", "vtt") if x in exts), None)
    if not fmt:
        return None, f"English subtitles '{key}' only as {', '.join(map(str, exts))}"
    for f in os.listdir(work):
        if f.startswith("subs."):
            os.remove(f"{work}/{f}")
    media.tool(work, "yt-dlp", "--no-warnings", "--no-progress", "--skip-download", "--write-subs", "--sub-langs", key,
         "--sub-format", fmt, "-o", "subs.%(ext)s", url, check=False)
    got = sorted(f for f in os.listdir(work) if f.startswith("subs.") and f.endswith("." + fmt))
    if not got:
        return None, f"English subtitles '{key}' did not download"
    text = Path(f"{work}/{got[0]}").read_text(encoding="utf-8", errors="replace")
    if "<X-word-ms" in text:
        return None, "the post's 'subtitles' are X speech recognition (machine-made): not used"
    cues = slice_cues(parse_srt(text), start, end, TAIL_FLASH)
    cues = [(a, b, re.sub(r"^\s*(>>|-)\s*", "", re.sub(r"<[^>]+>|\{[^}]*\}", "", t)).strip()) for a, b, t in cues]
    cues = [c for c in cues if c[2]]
    if not cues:
        return None, f"English subtitles '{key}' have no line in the clip"
    return cues, f"the uploader's English subtitles '{key}' ({fmt}, yt-dlp)"


def whisper_cues(work, name, start, dur, maxc, pad=True):
    """Whisper word times on the clip's audio (source time start .. start+dur) -> cues in clip time: (cues, label) or
    (None, why). Whisper hears up to WHISPER_PAD s more on each side when the source has it (a 3 s clip alone misheard
    "like" as "want"); only words inside the clip are kept. Words outside the VAD's speech (whisper hallucinates over
    music) are dropped."""
    a0 = max(0.0, start - WHISPER_PAD[0]) if pad else start
    r = media.runner().run("ffmpeg", "-v", "error", "-ss", f"{a0:.3f}", "-i",
            f"/out/{name}", "-t", f"{start - a0 + dur + (WHISPER_PAD[1] if pad else 0):.3f}", "-map", "0:a:0", "-ac", "1", "-ar", "16000",
            "-f", "s16le", "-", mounts=[f"{work}:/out:ro"], check=False, text=False)
    if r.returncode or len(r.stdout) < 16000:
        return None, "no audio track"
    t0 = time.time()
    try:
        d = aligner.whisper(r.stdout[:len(r.stdout) // 2 * 2], settings.CAPTION_MODEL)
    except (RuntimeError, ValueError) as e:
        return None, f"whisper failed ({e})"
    speech = d.get("speech") or []
    off = start - a0                               # whisper time -> clip time
    words = [(max(0.0, s - off), min(dur, e - off), w) for s, e, w, *_ in d["words"]
             if any(a - 0.3 < e and s < b + 0.3 for a, b in speech) and e - off > 0.1 and s - off < dur - 0.1]
    if not words and off > 0:                      # context can make whisper skip a line it hears alone: retry
        return whisper_cues(work, name, start, dur, maxc, pad=False)
    if not words:
        return None, f"no speech heard (whisper {settings.CAPTION_MODEL}, {time.time() - t0:.0f} s)"
    cues = [(a, b, t[:1].upper() + t[1:]) for a, b, t in words_to_cues(words, dur, maxc)]   # a cue mid-sentence
    return cues, f"whisper {settings.CAPTION_MODEL} word times ({len(words)} words, {time.time() - t0:.0f} s)"


def link_cues(work, info, url, name, start, end, w, h):
    """Burn-in cues for a link clip cut from work/<name> at [start, end] (source time), in clip time: the uploader's
    English subtitles, else whisper CAPTION_MODEL. (cues or None, label)."""
    cues, how = source_subs(work, info, url, start, end) if url else (None, "no source link")
    if cues:
        return cues, how
    print(f"subtitles: {how}; transcribing the clip's audio with whisper {settings.CAPTION_MODEL} ...", flush=True)
    return whisper_cues(work, name, start, end - start, cue_chars(w, h))


def pick_format(work, url):
    """Highest-bitrate progressive (single-file) format if it isn't lower-res than the best split pair; else bv*+ba."""
    info = json.loads(media.tool(work, "yt-dlp", "--no-warnings", "-J", url))
    fmts = info.get("formats") or []
    vid = [f for f in fmts if f.get("vcodec") not in (None, "none")]
    best_h = max((f.get("height") or 0 for f in vid), default=0)
    prog = [f for f in vid if f.get("acodec") not in (None, "none") and (f.get("height") or 0) >= best_h]
    prog = [f for f in prog if (f.get("tbr") or 0) > 0]
    choice = max(prog, key=lambda f: f.get("tbr") or 0)["format_id"] if prog else "bv*+ba/b"
    return info, choice, best_h
