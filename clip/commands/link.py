import os
from clip.core.layout import shown_dims
from clip.core.rules import MP4_CAP
from clip.core.srt import clean
from clip.core.streams import video_stream
from clip.core.text import secs
from clip.errors import ClipError
from clip import settings
from clip.io import media
from clip.publish import service
from clip.render import encode
from clip.sources import files
from clip.sources import link as link_source


def link_mode(a):
    slug = a.slug.strip().lower()
    service.check_slug(slug)
    work = f"{settings.WORK}/{slug}"; os.makedirs(work, exist_ok=True)
    info, fmt, best_h = link_source.pick_format(work, a.url)
    title = a.title or info.get("title") or slug
    print(f"source: {info.get('uploader') or info.get('channel') or '?'} | {info.get('title', '')[:80]} | "
          f"{info.get('duration') or '?'} s | best height {best_h}p | format {fmt}", flush=True)
    media.tool(work, "yt-dlp", "--no-warnings", "--no-progress", "--force-overwrites", "--no-mtime", "-f", fmt, "--merge-output-format", "mp4",
         "-o", "src.%(ext)s", a.url)
    src = files.newest_source(work)
    if not src:
        raise ClipError("yt-dlp produced no source video")

    start, end = secs(a.start), secs(a.end)
    out = f"{slug}.mp4"
    p0 = media.probe_src(f"/out/{src}", out=work)
    length = float(p0["format"].get("duration") or 0)
    s0 = start or 0.0
    e0 = end if end is not None else length
    if e0 <= s0:
        raise ClipError("--end must be after --start")
    w0, h0 = shown_dims(video_stream(p0["streams"]))
    # burned-in subtitles by default (2026-12-01): the uploader's English subtitles, else whisper
    cues, how = None, "off (--no-subs)"
    if not a.no_subs:
        if e0 - s0 > MP4_CAP and not a.subs:
            how = f"off: {(e0 - s0) / 60:.0f} min is over {MP4_CAP / 60:.0f} min (--subs burns them anyway)"
        else:
            cues, how = link_source.link_cues(work, info, a.url, src, s0, e0, w0, h0)
            if not cues and a.subs:
                raise ClipError(f"--subs: no subtitles for this clip ({how})")
    print(f"subtitles: {how}" + (f", {len(cues)} cue(s): " + " | ".join(clean(t) for _, _, t in cues)[:300] if cues
                                 else " -> published WITHOUT subtitles" if not a.no_subs else ""), flush=True)
    if start is not None or end is not None or cues:
        encode.link_encode(work, src, out, start, (end - s0) if end is not None else None, cues, w0, h0)
    else:
        media.tool(work, "ffmpeg", "-v", "error", "-y", "-i", src, "-c", "copy", "-movflags", "+faststart", out)
    p = media.probe(work, out)
    v = next((s for s in p["streams"] if s["codec_type"] == "video"), {})
    print(f"clip: {float(p['format']['duration']):.2f} s, {v.get('width')}x{v.get('height')}, "
          f"{int(p['format']['size']) / 1e6:.1f} MB", flush=True)
    if a.no_publish:
        print(f"not published (--no-publish): {work}/{out}"); return True
    src_note = a.url + (f" (clip {a.start or '0'}-{a.end or 'end'})" if (a.start or a.end) else "")
    ok = service.publish_video(slug, work, out, title, src_note, a.no_wait, subs=how if cues else None,
                       link_range={"start_s": s0, "end_s": e0})
    print(f"\n{settings.video_link(slug)}")
    return ok
