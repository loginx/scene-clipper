from pathlib import Path
import hashlib
import os
from clip.core.captions import cover_cues, slice_cues, words_to_cues
from clip.core.rules import ENG, IMAGE, TAIL_FLASH, TEXT
from clip.core.srt import clean, format_srt, looks_english, parse_srt
from clip.core.streams import eng_subs, lang, stitle
from clip.errors import ClipError
from clip.model import Captions
from clip import settings
from clip.io import aligner
from clip.io import media


def sidecars(path):
    """English .srt files next to the video (<stem>.en.srt), non-forced, plain before SDH/HI."""
    d, stem = os.path.split(os.path.splitext(path)[0])
    out = media.lib("find", d, "-maxdepth", "1", "-type", "f", "-iname", "*.srt", check=False).stdout
    found = []
    for f in out.splitlines():
        b = os.path.basename(f)
        if not b.startswith(stem):
            continue
        tags = [t for t in b[len(stem):-4].lower().split(".") if t]
        if "forced" in tags or (tags and tags[0] not in ENG):
            continue
        found.append((any(t in ("hi", "sdh", "cc") for t in tags), not tags, f))
    return [f for *_, f in sorted(found)]


def sub_source(path, streams, track=None, image_ok=True):
    """(kind, ref, label): kind 'sidecar' (ref = file), 'text' or 'image' (ref = stream index); None if none."""
    if track is not None:
        s = next((s for s in streams if s["index"] == track and s["codec_type"] == "subtitle"), None)
        if not s:
            raise ClipError(f"stream {track} is not a subtitle stream")
        kind = "text" if s.get("codec_name") in TEXT else "image"
        if kind == "image" and not image_ok:
            raise ClipError(f"stream {track} is an image subtitle ({s.get('codec_name')}): it has no text to search")
        return kind, track, f"embedded #{track} {s.get('codec_name')} {lang(s)} {stitle(s)}".strip()
    for f in sidecars(path):
        if looks_english(media.lib("cat", f).stdout):
            return "sidecar", f, f"sidecar {os.path.basename(f)}"
        print(f"WARNING: {os.path.basename(f)} is not English text (mislabelled): skipped", flush=True)
    for kinds, kind in ((TEXT, "text"),) + (((IMAGE, "image"),) if image_ok else ()):
        found = eng_subs(streams, kinds)
        if found:
            s = found[0]
            return kind, s["index"], f"embedded #{s['index']} {s.get('codec_name')} {lang(s)} {stitle(s)}".strip()
    return None


def load_cues(path, src, start=None, end=None):
    """All cues of a text source (start=None), or the ones around [start, end] in absolute time. An embedded track is
    cached in work/.subs/ after one full read; a range alone is read with input seeking (no full read)."""
    kind, ref, _ = src
    if kind == "sidecar":
        return parse_srt(media.lib("cat", ref).stdout)
    cache = f"{settings.WORK}/.subs/{hashlib.sha1(f'{path}#{ref}'.encode()).hexdigest()[:16]}.srt"
    if os.path.exists(cache):
        return parse_srt(Path(cache).read_text(encoding="utf-8", errors="replace"))
    if start is None:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        print("reading the embedded subtitle track ...", flush=True)
        name = os.path.basename(cache)
        media.lib("ffmpeg", "-v", "error", "-y", "-i", path, "-map", f"0:{ref}", "-c:s", "srt", f"/out/.{name}",
            out=os.path.dirname(cache))
        os.replace(f"{os.path.dirname(cache)}/.{name}", cache)
        return parse_srt(Path(cache).read_text(encoding="utf-8", errors="replace"))
    pad = 10.0
    s0 = max(0.0, start - pad)
    txt = media.lib("ffmpeg", "-v", "error", "-ss", f"{s0:.3f}", "-i", path, "-t", f"{end - s0 + pad:.3f}",
              "-map", f"0:{ref}", "-c:s", "srt", "-f", "srt", "-").stdout
    return [(a + s0, b + s0, t) for a, b, t in parse_srt(txt)]


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(format_srt(cues))


def english_track(path, src, start, end):
    """An embedded text track tagged English must read as English too (looks_english on its cues 45 s around the
    range; one seek read). A sidecar was checked by sub_source."""
    if src[0] != "text":
        return True
    cues = load_cues(path, src, max(0.0, start - 45), end + 45)
    return looks_english("\n".join(t for _, _, t in cues))


def lib_sources(path, streams, track, rng, image=True):
    """(English text source or None, English image track or None) for a library range. A text track that does not
    read as English is skipped with a warning (2026-12-01: GIF captions and MP4 subtitles get the same check);
    --sub-track is taken as given."""
    text = sub_source(path, streams, track, image_ok=False) if track is None or \
        next((x for x in streams if x["index"] == track), {}).get("codec_name") in TEXT else None
    if text and track is None and not english_track(path, text, *rng):
        print(f"WARNING: {text[2]} is not English text (mislabelled): skipped", flush=True)
        text = None
    pic = None
    if image:
        if track is not None and not text:
            pic = sub_source(path, streams, track, image_ok=True)
        else:
            found = eng_subs(streams, IMAGE)
            if found:
                x = found[0]
                pic = ("image", x["index"], f"embedded #{x['index']} {x.get('codec_name')} {lang(x)} {stitle(x)}".strip())
    return text, pic


def whisper_lib_cues(path, audio, start, end, maxc=84):
    """Cues in clip time from faster-whisper word times on the movie's dialogue channel (align_audio, cached). Two
    runs: with 5 s / 2 s of context, and the range alone; the one with more words inside the range wins. None if
    nothing was heard."""
    if not audio:
        return None
    best = []
    for a0, a1 in ((max(0.0, start - 5.0), end + 2.0), (max(0.0, start - 0.3), end + 0.3)):
        try:
            al = aligner.align_audio(path, audio, a0, a1)
        except (RuntimeError, ValueError, KeyError, OSError) as e:
            print(f"whisper failed ({e})", flush=True); continue
        words = [(max(0.0, ws - start), min(end, we) - start, w) for ws, we, w in al["words"]
                 if we > start + 0.1 and ws < end - 0.1]
        if len(words) > len(best):
            best = words
    words = best
    cues = words_to_cues(words, end - start, maxc)
    return [(x, y, t[:1].upper() + t[1:]) for x, y, t in cues] or None


def lib_subs(path, audio, text_src, image_src, rng, work, name, gif=False, burn=True):
    """Captions for one library range: (subs for video_graph or None, quote, label). Order: English text subtitles;
    then, for a GIF, whisper words (house style and a searchable quote); then the English image track (PGS, as on the disc); then, for an MP4, whisper."""
    s0, e0 = rng
    if text_src:
        clip = slice_cues(load_cues(path, text_src, s0, e0), s0, e0, tail=0.0 if gif else TAIL_FLASH)
        if gif:                                    # a GIF has no sound: no caption gaps over the speech
            clip = cover_cues(clip, e0 - s0)
        quote = " ".join(clean(t).replace(" / ", " ") for _, _, t in clip)
        if burn and clip:
            write_srt(clip, f"{work}/{name}.srt")
            return Captions(("srt", f"/out/{name}.srt"), quote, (f"{text_src[2]}, {len(clip)} cue(s) in range: "
                                                        + " | ".join(clean(t) for _, _, t in clip)[:300]), text_src[2])
        if not burn or quote:
            return Captions(None, quote, "none")
    if not burn:
        return Captions(None, "", "none")
    order = ("whisper", "image") if gif else ("image", "whisper")
    for kind in order:
        if kind == "image" and image_src:
            origin = f"{image_src[2]} (overlaid)"
            return Captions(("image", image_src[1]), "", origin, origin)
        if kind == "whisper":
            cues = whisper_lib_cues(path, audio, s0, e0)
            if cues:
                if gif:
                    cues = cover_cues(cues, e0 - s0)
                write_srt(cues, f"{work}/{name}.srt")
                quote = " ".join(t for _, _, t in cues)
                origin = f"whisper {settings.ALIGN_MODEL} word times"
                return Captions(("srt", f"/out/{name}.srt"), quote, f"{origin}, {len(cues)} cue(s): {quote[:300]}", origin)
    return Captions(None, "", "none found")
