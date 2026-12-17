import argparse
import json
import os
import re
import shutil
import time
from clip.core.captions import cover_cues, slice_cues
from clip.core.edges import montage_ranges
from clip.core.quote import quote_slug
from clip.core.rules import GIF_CAP, MP4_CAP
from clip.core.srt import clean
from clip.core.streams import pick_audio
from clip.core.text import hms, secs
from clip.errors import ClipError
from clip.model import Cut, Reason, Segment
from clip.publish.flow import Publication, Video
from clip.publish.store import write_atomic
from clip import settings
from clip.commands import quote as quotes
from clip.io import aligner
from clip.io import locks
from clip.io import media
from clip.publish import gallery
from clip.publish import service
from clip.render import encode
from clip.render import preview as previews
from clip.sources import subtitles


def backup_montage(slug):
    """Keep the old media and records before replacing either public file."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,34}", slug) or not gallery.clip_info(slug):
        raise ClipError("--replace --montage requires an existing video slug (at most 35 characters)")
    service.check_slug(slug + "-gif", replace_gif=True)
    dest = f"{settings.WORK.rsplit('/', 1)[0]}/backup-{time.strftime('%Y-%m-%d')}-{slug}"
    os.makedirs(dest, exist_ok=True)
    for src in (f"{settings.PUB}/{slug}.mp4", f"{settings.PUB}/{slug}.json", f"{settings.PUB}/{slug}-gif.gif",
                f"{settings.LITE}/{slug}.mp4", f"{settings.PUB}/{slug}.vtt", settings.STATE, settings.GIF_INDEX, f"{settings.GIF_PUB}/gifs.json",
                f"{settings.GIF_PUB}/thumbs/{slug}-gif.jpg"):
        if os.path.isfile(src):
            name = ("lite-" if src.startswith(settings.LITE + "/") else
                    "public-" if src == f"{settings.GIF_PUB}/gifs.json" else "") + os.path.basename(src)
            target = f"{dest}/{name}"
            if not os.path.exists(target):
                shutil.copy2(src, target)
    print(f"original files and records backed up: {dest}", flush=True)


def montage_mode(a, path, streams, length, v, hdr, auto_title):
    src = subtitles.sub_source(path, streams, a.sub_track, image_ok=False)
    if not src:
        raise ClipError("montage requires searchable English subtitles; fetch them first")
    cues = subtitles.load_cues(path, src)
    if a.quotes:
        if a.starts or a.ends or (a.matches and len(a.matches) != len(a.quotes)):
            raise ClipError("give quotes with one --match per quote, or start/end pairs")
        chosen = [quotes.pick_hit(cues, q, m) for q, m in zip(a.quotes, a.matches or [None] * len(a.quotes))]
    else:
        try:
            ranges = montage_ranges(a.starts, a.ends, length)
        except ValueError as e:
            raise ClipError(str(e))
        chosen = []
        for s, e in ranges:
            hits = [i for i, c in enumerate(cues) if c[1] > s and c[0] < e]
            if not hits:
                raise ClipError(f"no utterance in {hms(s)}-{hms(e)}")
            chosen.append((hits[0], hits[-1]))
    plans, timed_cues = [], []
    for i, j in chosen:
        # Start with only the requested utterances. Audio alignment can extend to a whole sentence.
        opts = argparse.Namespace(**vars(a))
        opts.quote = clean(cues[i][2])
        try:
            au = aligner.audio_edges(path, streams, opts, cues, i, j, i, j, length)
        except (RuntimeError, ValueError, KeyError, OSError) as e:
            raise ClipError(f"montage audio alignment failed: {e}; no files published")
        # The quote range uses the same whole-utterance and speech-gap checks, without
        # walking across extra dialogue merely to get a longer pause for a standalone clip.
        s, e = au[4]
        why, words = au[5], au[6]
        aligned = []
        for x, y, text in cues[i:j+1]:
            first, last = words.line(text, x, True), words.line(text, y, False)
            if first is None or last is None or first > last:
                raise ClipError(f"cannot align montage subtitle: {clean(text)}")
            aligned.append((max(s, words.w[first][0] - 0.10), min(e, words.w[last][1] + 0.15), text))
        # A held pause must not include the opening frames of the next scene.
        last_word = words.w[last][1]
        quiet = words.after(last)
        if quiet:
            e = min(e, max(last_word, quiet[0]) + 0.15)
            aligned = [(x, min(y, e), text) for x, y, text in aligned]
        cuts = previews.shot_changes(path, v["index"], max(s, e-1), min(length, e+0.2), threshold=0.1)
        speech_end = max(last_word, quiet[0]) if quiet else last_word
        before_next_shot = [c-0.05 for c in cuts if speech_end+0.05 <= c < e]
        if before_next_shot:
            e = min(before_next_shot)
            aligned = [(x, min(y, e), text) for x, y, text in aligned]
            why.append(Reason("end", "shot", f"end before next shot: {hms(e)}"))
        if not a.no_subs and not quotes.check_captions(aligned, words, a.accept_captions):
            raise ClipError("montage CAPTION CHECK failed; no files published")
        timed_cues += aligned
        plans.append((s, e))
        print(f"segment: {hms(s)}-{hms(e)} | " + " / ".join(clean(c[2]) for c in cues[i:j+1]), flush=True)
        for note in why:
            print(f"  {note}", flush=True)
    try:
        plans = montage_ranges([s for s, _ in plans], [e for _, e in plans], length)
    except ValueError as e:
        raise ClipError(str(e))
    if not 1 <= a.gif_segment <= len(plans):
        raise ClipError("--gif-segment is outside the montage")
    gs, ge = plans[a.gif_segment - 1]
    gs, ge = secs(a.gif_start) if a.gif_start else gs, secs(a.gif_end) if a.gif_end else ge
    if not (0 <= gs < ge <= length) or ge - gs > GIF_CAP:
        raise ClipError("GIF range must fit the source and the 15 second cap")
    montage = Cut(path, tuple(Segment(*pair) for pair in plans))
    duration = montage.duration
    if duration > (a.max_length or MP4_CAP):
        raise ClipError("montage exceeds --max-length")
    print(f"montage: {len(plans)} segments, {duration:.2f} s; hard cuts with 15 ms audio ramps; GIF {hms(gs)}-{hms(ge)}")
    if a.dry_run or a.preview:
        for n, (s, e) in enumerate(plans, 1):
            print(previews.preview(path, v, hdr, s, e, [], f"montage-{n}"), flush=True)
        return True
    slug = (a.slug or quote_slug(a.quote or auto_title) + "-montage").strip().lower()
    gif_slug = slug + "-gif"
    if a.replace:
        # Validate now, back up only after all rendering has succeeded.
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,34}", slug) or not gallery.clip_info(slug):
            raise ClipError("--replace --montage requires an existing video slug")
        service.check_slug(gif_slug, replace_gif=True)
    else:
        for name in (slug, gif_slug):
            service.check_slug(name)
    work = f"{settings.WORK}/{slug}"
    os.makedirs(work, exist_ok=True)
    audio = pick_audio(streams, a.audio_track)
    transcript, offset = [], 0.0
    def montage_subs(s, e, name, gif=False):
        selected = slice_cues(timed_cues, s, e)
        if gif:
            selected = cover_cues(selected, e-s)
        subtitles.write_srt(selected, f"{work}/{name}.srt")
        return None if a.no_subs else ("srt", f"/out/{name}.srt")

    for n, (s, e) in enumerate(montage.segments):
        subs = montage_subs(s, e, f"segment-{n}")
        encode.encode_mp4(path, v, hdr, audio, subs, s, e, work, f"segment-{n}.mp4", soften=True)
        # Use encoded durations: a cut can round to the next video frame.
        d = float(media.probe(work, f"segment-{n}.mp4")["format"]["duration"])
        transcript += [{"t": round(x+offset, 3), "end": round(min(y, d)+offset, 3), "text": clean(t)}
                       for x, y, t in slice_cues(timed_cues, s, e)]
        offset += d
    open(f"{work}/concat.txt", "w").write("".join(f"file 'segment-{n}.mp4'\n" for n in range(len(plans))))
    out = slug + ".mp4"
    with locks.encode_slot():
        media.lib("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "/out/concat.txt",
            "-c", "copy", "-movflags", "+faststart", f"/out/{out}", out=work)
    subs = montage_subs(gs, ge, gif_slug, gif=True)
    quote = " ".join(clean(t) for _, _, t in slice_cues(timed_cues, gs, ge))
    encode.encode_gif(path, v, hdr, subs, gs, ge, work, gif_slug + ".gif",
               a.gif_width, a.gif_fps, a.gif_max_mb)
    manifest = {"source": path[len(settings.MEDIA)+1:], "start_s": plans[0][0], "end_s": plans[-1][1],
                "segments": [{"start_s": s, "end_s": e} for s, e in plans]}
    write_atomic(f"{work}/montage.json", json.dumps(manifest, indent=1))
    if a.no_publish:
        print(f"not published: {work}/{out} and {work}/{gif_slug}.gif")
        return True
    if a.replace:
        backup_montage(slug)
    title = a.title or auto_title + ": montage"
    entry = {"slug": gif_slug, "title": title, "movie": auto_title, "quote": quote,
             "source": manifest["source"], "start_s": gs, "end_s": ge,
             "range": f"{hms(gs)}-{hms(ge)}"}
    video = Video(slug, out, title, "library montage: " + title, True, manifest,
                  float(media.probe(work, out)["format"]["duration"]), src[2] if not a.no_subs else None, transcript)
    ok = service.finish(Publication(work, video, entry, a.replace))
    print(f"{settings.video_link(slug)}\n{settings.gif_link(gif_slug)}\n{settings.GALLERY}")
    return ok
