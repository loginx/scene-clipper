from clip.publish import catalog
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from clip.core.captions import slice_cues, transcript_cues
from clip.core.edges import quote_edges
from clip.core.gallery import link_origin
from clip.core.rules import GIF_CAP
from clip.core.srt import clean
from clip.core.streams import hdr_kind, video_stream
from clip.core.text import hms, secs
from clip.errors import ClipError
from clip.publish.flow import Publication
from clip import settings
from clip.commands import quote as quotes
from clip.io import media
from clip.publish import gallery
from clip.publish import service
from clip.render import encode
from clip.sources import files
from clip.sources import subtitles


def gif_of_clip(a):
    """--gif-of <clip>: a captioned GIF of the key line of a published MP4 clip, published as <clip>-gif and paired
    with it. Library clips (a 'lib' range in the state): the movie file and its subtitles. Link clips: the cut-from
    source in work/<clip>/ if it is still there (else the published MP4) and the player transcript. The
    line: --quote, else the “quote” in the clip's title; --start/--end (clip time) override it."""
    cs = a.gif_of.strip().lower()
    info = gallery.clip_info(cs)
    if not info:
        raise ClipError(f"--gif-of: no published clip '{cs}'")
    clip, rng = info
    d = catalog.read_state(f"{settings.PUB}/{cs}.json")
    gif_slug = (a.slug or f"{cs}-gif").strip().lower()
    work = f"{settings.WORK}/{gif_slug}"; os.makedirs(work, exist_ok=True)
    if rng.get("source"):                          # library clip: the movie, its subtitles, the clip's window
        path, lo, hi = f"{settings.MEDIA}/{rng['source']}", rng["start_s"], rng["end_s"]
        p = media.probe_src(path)
        src = subtitles.sub_source(path, p["streams"], a.sub_track, image_ok=False)
        if not src:
            raise ClipError("no English text subtitles for this file: fetch one, or use --start/--end")
        cues = [c for c in subtitles.load_cues(path, src, lo, hi) if c[1] > lo and c[0] < hi]
        source, srcnote = rng["source"], src[2]
        movie = next((g.get("movie") for g in gallery.gif_index()["gifs"] if g.get("source") == source and g.get("movie")), "")
    else:                                          # link clip: the work-dir source if kept, else the published MP4
        state = catalog.read_state(settings.STATE)
        url, off = link_origin(d, state.get(d["file"], {}))
        kept = name = files.newest_source(f"{settings.WORK}/{cs}")
        if name:
            media.sh("cp", f"{settings.WORK}/{cs}/{name}", f"{work}/{name}")
        else:
            name, off = f"clip{os.path.splitext(d['file'])[1]}", 0.0
            media.sh("cp", f"{settings.PUB}/{d['file']}", f"{work}/{name}")
        path = f"/out/{name}"
        p = media.probe_src(path, out=work)
        cues = [(x + off, y + off, t) for x, y, t in transcript_cues(d)]
        if not cues:
            raise ClipError(f"'{cs}' has no transcript yet. Use --start/--end")
        lo, hi = off, off + float(d.get("duration") or p["format"].get("duration") or 0)
        host = urllib.parse.urlparse(url).hostname if url else ""
        movie, source = (host or "").removeprefix("www."), f"clip:{cs}"
        where = f"work-dir source {name} (the clip starts at {hms(off)})" if kept else "the published MP4"
        srcnote = f"{where}, player transcript"
    v = video_stream(p["streams"]); hdr = hdr_kind(v)
    print(f"clip: {cs} | {d.get('title')} | {hms(hi - lo)} | {srcnote}", flush=True)

    if a.start or a.end:
        gs, ge = lo + (secs(a.start) or 0.0), (lo + secs(a.end)) if a.end else hi
        how = "--start/--end"
    else:
        quote = a.quote or next(iter(re.findall(r"[“\"]([^”\"]{3,})[”\"]", d.get("title") or "")), None)
        if not quote:
            raise ClipError("no “quote” in the clip's title: give the line with --quote (or --start/--end in clip time)")
        i, j = quotes.pick_hit(cues, quote, a.match)
        gs, ge = quote_edges(cues, i, j, lo, hi)
        how = f"the line matching {quote!r}"
    gs, ge = max(gs, lo), min(ge, hi)
    print(f"GIF: {hms(gs - lo)} -> {hms(ge - lo)} in the clip ({ge - gs:.2f} s), {how}:")
    clipcues = slice_cues(cues, gs, ge)
    for c in clipcues:                             # printed in clip time
        print(f"  {hms(c[0] + gs - lo)}-{hms(c[1] + gs - lo)}  {clean(c[2])}")
    if ge - gs > (a.max_length or GIF_CAP) or ge <= gs:
        raise ClipError(f"GIF range is {ge - gs:.1f} s (cap {a.max_length or GIF_CAP:.0f} s): give --start/--end")
    if a.dry_run:
        print("(--dry-run: nothing cut or published)"); return True
    service.check_slug(gif_slug, replace_gif=a.replace)
    subs = None
    if clipcues and not a.no_subs:
        subtitles.write_srt(clipcues, f"{work}/{gif_slug}.srt"); subs = ("srt", f"/out/{gif_slug}.srt")
    gout = f"{gif_slug}.gif"
    encode.encode_gif(path, v, hdr, subs, gs, ge, work, gout, a.gif_width, a.gif_fps, a.gif_max_mb)
    if a.no_publish:
        print(f"not published (--no-publish): {work}/{gout}"); return True
    quote = " ".join(clean(t).replace(" / ", " ") for _, _, t in clipcues)
    entry = {"slug": gif_slug, "title": d.get("title") or cs, "movie": movie, "quote": quote,
             "range": f"{hms(gs)}-{hms(ge)}", "start_s": round(gs, 3), "end_s": round(ge, 3), "source": source,
             "clip": clip}
    ok = service.finish(Publication(work, gif=entry, replace=a.replace))
    print(f"\n{settings.gif_link(gif_slug)}\nclip: {clip['link']}\ngallery: {settings.GALLERY}")
    return ok
