from clip.core.edges import snap
from clip.core.rules import GIF_CAP, MP4_CAP
from clip.core.streams import hdr_kind, video_stream
from clip.core.text import hms, norm, secs
from clip.errors import ClipError
from clip import settings
from clip.commands import cut as cut_command
from clip.commands import montage as montages
from clip.commands import quote as quotes
from clip.io import media
from clip.publish import gallery
from clip.publish import service
from clip.render import preview as previews
from clip.sources import files
from clip.sources import subtitles


def library_mode(a):
    if a.movie:
        path, auto_title = files.find_movie(a.movie)
    else:
        path = files.resolve_file(a.file); auto_title = files.title_from_path(path)
    if not path.startswith(settings.MEDIA + "/"):
        raise ClipError(f"{path} is not under the library mount {settings.MEDIA}")
    p = media.probe_src(path)
    streams, length = p["streams"], float(p["format"].get("duration") or 0)
    v = video_stream(streams)
    hdr = hdr_kind(v)
    print(f"source: {auto_title} | {path[len(settings.MEDIA) + 1:]} | {v['width']}x{v['height']} {v.get('codec_name')}"
          f"{' ' + hdr.upper() if hdr else ' SDR'} | {hms(length)}", flush=True)

    if a.find:
        src = subtitles.sub_source(path, streams, a.sub_track, image_ok=False)
        if not src:
            raise ClipError("no English text subtitles for this file (no sidecar .srt, no embedded text track; image-only PGS "
                     f"can't be searched). Add a matching .en.srt file.")
        print(f"subtitles: {src[2]}", flush=True)
        quotes.find_quote(subtitles.load_cues(path, src), a.find)
        return True
    if a.montage:
        return montages.montage_mode(a, path, streams, length, v, hdr, auto_title)
    if a.quote:
        return quotes.quote_mode(a, path, streams, length, v, hdr, auto_title)

    start, end = secs(a.start), secs(a.end)
    if start is None or end is None:
        raise ClipError("library clips need both --start and --end (use --find to locate the moment)")
    if not 0 <= start < end:
        raise ClipError("--end must be after --start")
    if length and end > length + 0.5:
        raise ClipError(f"--end is past the end of the file ({hms(length)})")

    cuts = []
    if a.snap or a.preview:
        span = end - start
        windows = [(start - 3, end + 3)] if span <= 120 else [(start - 3, start + 5), (end - 5, end + 3)]
        for lo, hi in windows:
            cuts += previews.shot_changes(path, v["index"], lo, min(hi, length or hi))
    if a.snap:
        ns, ne = snap(start, end, cuts)
        print(f"snap: start {hms(start)} -> {hms(ns)}{'' if ns != start else ' (no shot change near)'}; "
              f"end {hms(end)} -> {hms(ne)}{'' if ne != end else ' (no shot change near)'}", flush=True)
        start, end = ns, ne

    if a.preview:
        strip = previews.preview(path, v, hdr, start, end, cuts, norm(auto_title).replace(" ", "-")[:40] or "clip")
        print(f"range: {hms(start)} -> {hms(end)} ({end - start:.2f} s)")
        print("shot changes:" + ("" if cuts else " none found near the range"))
        for c in sorted(set(cuts)):
            where = ("before start" if c < start else "after end" if c > end else "inside")
            print(f"  {hms(c)}  {where} ({c - start:+.2f} s from start, {c - end:+.2f} s from end)")
        print(f"frame strip (start, 25/50/75 %, end, end+1s): {strip}")
        return True

    gif = a.gif or a.gif_only
    dur = end - start
    if not a.gif_only and dur > (a.max_length or MP4_CAP):
        raise ClipError(f"clip is {dur:.0f} s; the cap is {a.max_length or MP4_CAP:.0f} s. Pass --max-length {int(dur) + 1} if you mean it.")
    if gif and dur > (a.max_length or GIF_CAP):
        raise ClipError(f"GIF range is {dur:.1f} s; GIFs are capped at {a.max_length or GIF_CAP:.0f} s (size). Use a shorter range "
                 "(--gif-only with its own --start/--end), or --max-length.")
    if not a.slug:
        raise ClipError("--slug is required to cut and publish")
    slug = a.slug.strip().lower()
    gif_slug = slug if a.gif_only else f"{slug}-gif"
    if a.replace and not a.gif_only:
        raise ClipError("--replace re-encodes an existing GIF: use it with --gif-only")
    for s in ([] if a.gif_only else [slug]) + ([gif_slug] if gif else []):
        service.check_slug(s, replace_gif=a.replace)
    if a.clip and not a.gif_only:
        raise ClipError("--clip links a GIF to an existing clip: use it with --gif-only (a --gif run links its own MP4)")
    a.clip = a.clip and a.clip.strip().lower()
    if a.clip and a.clip != "none" and not gallery.clip_info(a.clip):
        raise ClipError(f"--clip: no published clip '{a.clip}'")
    title = a.title or auto_title
    return cut_command.cut_and_publish(a, path, streams, v, hdr, auto_title, title, slug, None if a.gif_only else (start, end),
                           (start, end) if gif else None, gif_slug)
