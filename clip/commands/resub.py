from pathlib import Path
import contextlib
import json
import os
import time
from clip.core.captions import fix_text, parse_fixes
from clip.core.gallery import link_origin
from clip.core.layout import shown_dims
from clip.core.srt import parse_srt
from clip.core.streams import hdr_kind, pick_audio, video_stream
from clip.core.text import hms
from clip.publish.store import Store, write_atomic
from clip import settings
from clip.io import media
from clip.publish import catalog, gallery
from clip.render import encode
from clip.render import lite as lite_render
from clip.sources import files
from clip.sources import link as link_source
from clip.sources import subtitles


def resub_cmd(slugs, a):
    ok = True; rows = []
    for s in slugs:
        res = resub_one(s.strip().lower(), a)
        rows.append(res); ok &= bool(res[1])
    print("\nsummary:")
    for slug, done, note in rows:
        print(f"  {slug}: {'done' if done else 'NOT changed'} - {note}")
    return ok


def resub_one(slug, a):
    """Re-cut a published clip with burned-in subtitles and swap it in place (same file, same link, same length):
    library clips from their 'lib' range in the movie (its subtitles), link clips from work/<slug>/src.* if kept,
    else the original MP4 (the post's subtitles, else whisper). The original MP4 goes to BACKUP<date>/ first (kept;
    a re-run reads the backup, never a subtitled copy). Then the light copy and the internet check. --fix-caption
    corrects the burned lines and the player page's transcript (the state entry is left alone) and names the paired
    GIFs that still show the old text. Returns (slug, done, note)."""
    out = f"{slug}.mp4"; pub = f"{settings.PUB}/{out}"
    st = catalog.read_state(settings.STATE)
    e = st.get(out)
    if e and (e.get("lib") or {}).get("segments"):
        return slug, False, "montage: re-run --montage to preserve the edits"
    if not e or not os.path.isfile(pub):
        return slug, False, f"no published clip {out}"
    d = catalog.read_state(f"{settings.PUB}/{slug}.json")
    fixes, hit = parse_fixes(a.fix_caption), set()
    segs = [dict(x, text=fix_text(x["text"], fixes, hit)) if x.get("text") else x for x in d.get("segments") or []]
    bdir = settings.BACKUP + time.strftime("%Y-%m-%d")
    os.makedirs(bdir, exist_ok=True)
    backup = next((f"{x}/{out}" for x in sorted(glob_dirs(settings.BACKUP)) if os.path.isfile(f"{x}/{out}")), None)
    if not backup:
        backup = f"{bdir}/{out}"
        media.sh("cp", "-p", pub, backup + ".tmp"); os.replace(backup + ".tmp", backup)
        print(f"{slug}: original backed up to {backup}", flush=True)
    else:
        print(f"{slug}: original already backed up: {backup}", flush=True)
    old = media.probe_src(f"/out/{out}", out=os.path.dirname(backup))
    old_len = float(old["format"].get("duration") or 0)
    work = f"{settings.WORK}/{slug}-resub"; os.makedirs(work, exist_ok=True)
    lib_rng = e.get("lib")
    if lib_rng:
        path, start, end = f"{settings.MEDIA}/{lib_rng['source']}", lib_rng["start_s"], lib_rng["end_s"]
        p = media.probe_src(path)
        streams = p["streams"]; v = video_stream(streams); hdr = hdr_kind(v)
        audio = pick_audio(streams, a.audio_track)
        text_src, image_src = subtitles.lib_sources(path, streams, a.sub_track, (start, end))
        captions = subtitles.lib_subs(path, audio, text_src, image_src, (start, end), work, slug)
        subs, how, origin = captions.track, captions.label, captions.origin
        if not subs:
            return slug, False, "no English subtitles for this range (fetch them)"
        if fixes:
            if subs[0] != "srt":
                return slug, False, f"--fix-caption: the subtitles are images ({how}), not text"
            srt = f"{work}/{slug}.srt"
            subtitles.write_srt([(x, y, fix_text(t, fixes, hit)) for x, y, t in parse_srt(Path(srt).read_text())], srt)
        lo = start
        print(f"{slug}: library {lib_rng['source']} {hms(start)}-{hms(end)} | subtitles: {how}", flush=True)
        encode.encode_mp4(path, v, hdr, audio, subs, start, end, work, out)
    else:
        url, off = link_origin(d, e)
        name = files.newest_source(f"{settings.WORK}/{slug}")
        if name:
            media.sh("cp", f"{settings.WORK}/{slug}/{name}", f"{work}/{name}")
            where = f"work/{slug}/{name} from {hms(off)}"
        else:
            name, off = f"orig{os.path.splitext(out)[1]}", 0.0
            media.sh("cp", backup, f"{work}/{name}")
            where = "the original MP4"
        p = media.probe_src(f"/out/{name}", out=work)
        v = video_stream(p["streams"]); w, h = shown_dims(v)
        info = None
        if url:
            r = media.tool(work, "yt-dlp", "--no-warnings", "-J", url, check=False)
            with contextlib.suppress(ValueError):
                info = json.loads(r) if r.strip() else None
        cues, how = link_source.link_cues(work, info, url, name, off, off + old_len, w, h)
        print(f"{slug}: link clip, source {where} | subtitles: {how}", flush=True)
        if not cues:
            return slug, False, f"no subtitles ({how}): left as it was"
        cues = [(x, y, fix_text(t, fixes, hit)) for x, y, t in cues]
        origin = how
        how, lo = f"{how}, {len(cues)} cue(s)", off
        encode.link_encode(work, name, out, off, old_len, cues, w, h)
    new = media.probe(work, out)
    new_len = float(new["format"]["duration"])
    if abs(new_len - old_len) > 0.15:
        return slug, False, f"new cut is {new_len:.2f} s, the published one {old_len:.2f} s: not swapped ({work}/{out})"
    missed = [x[0] for x in fixes if x[0] not in hit]
    if missed:
        return slug, False, f"--fix-caption {missed[0]!r}: in neither the captions nor the transcript: not swapped"
    if fixes:
        how += f", {len(fixes)} caption fix(es)"
    if a.no_publish:
        return slug, False, f"--no-publish: {work}/{out} ({how})"
    with catalog.lock(settings.STATE):
        Store(settings.PUB, media.sh).put(f"{work}/{out}", out)
        st = catalog.read_state(settings.STATE)                   # the source of the burned-in subtitles; GIF cards learn it below
        st[out]["subs"] = origin
        catalog.save(settings.STATE, st)
        if segs != (d.get("segments") or []):
            write_atomic(f"{settings.PUB}/{slug}.json", json.dumps(dict(d, segments=segs), ensure_ascii=False, indent=1))
            print(f"{slug}: transcript corrected", flush=True)
    gallery.mark_subs(slug)
    for g in gallery.gif_index()["gifs"]:
        if (g.get("clip") or {}).get("slug") == slug and any(rx.search(g.get("quote") or "") for _, rx, _ in fixes):
            print(f"NOTE: the paired GIF {g['slug']} shows the old text. Remake it: share-clip.py --gif-of {slug} --slug "
                  f"{g['slug']} --replace --start {g['start_s'] - lo:.2f} --end {g['end_s'] - lo:.2f}", flush=True)
    print(f"{slug}: swapped in place ({os.path.getsize(backup) / 1e6:.1f} MB -> {os.path.getsize(pub) / 1e6:.1f} MB, "
          f"{new_len:.2f} s)", flush=True)
    lite_render.make_lite(slug)
    return slug, True, f"{how}; {old_len:.2f} s kept"


def glob_dirs(prefix):
    d, b = os.path.split(prefix)
    return [f"{d}/{x}" for x in os.listdir(d) if x.startswith(b) and os.path.isdir(f"{d}/{x}")] if os.path.isdir(d) else []
