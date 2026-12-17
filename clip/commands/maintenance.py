import os
from clip.core.gallery import library_overlap
from clip.core.rules import MP4_CAP
from clip.core.text import hms
from clip.errors import ClipError
from clip.io.probe import DURATION, probe_media
from clip import settings
from clip.io import media
from clip.publish import gallery
from clip.render import lite as lite_render


def sizes_cmd():
    """--sizes: (re)write gif_file and every clip's full/lite facts in the collection from the files on disk (the
    backfill of 2026-12-06, or after a hand swap of a GIF)."""
    idx = gallery.gif_index()
    gifs = {g["slug"]: media.media_info(f"{settings.PUB}/{g['gif'][len(settings.FILES):]}") for g in idx["gifs"]
            if (g.get("gif") or "").startswith(settings.FILES)}

    def ch(idx):
        for g in idx["gifs"]:
            if gifs.get(g["slug"]):
                g["gif_file"] = gifs[g["slug"]]
    gallery.update_index(ch)
    for s in sorted({g["clip"]["slug"] for g in idx["gifs"] if g.get("clip")}):
        gallery.stamp_clip(s)
    mb = lambda f: f"{f['bytes'] / 1e6:.1f} MB {f['w']}x{f['h']} {f['s']} s" if f else "-"
    for g in sorted(gallery.gif_index()["gifs"], key=lambda g: g["slug"]):
        c = g.get("clip") or {}
        print(f"{g['slug']}: GIF {mb(g.get('gif_file'))} | clip {c.get('slug', '-')}: light {mb(c.get('lite'))}, "
              f"full {mb(c.get('full'))}", flush=True)
    return all(gifs.values())


def link_clip(gif_slug, clip_slug):
    """--slug <gif> --clip <clip> with no source: link (or with 'none' unlink) a GIF of the collection by hand."""
    g = next((g for g in gallery.gif_index()["gifs"] if g.get("slug") == gif_slug), None)
    if not g:
        raise ClipError(f"'{gif_slug}' is not a GIF in the collection")
    clip = None
    if clip_slug != "none":
        info = gallery.clip_info(clip_slug)
        if not info:
            raise ClipError(f"no published clip '{clip_slug}' (needs {settings.PUB}/{clip_slug}.json and its MP4)")
        clip, rng = info
        if rng.get("source") and g.get("source") and rng["source"] != g["source"]:
            print(f"warning: the clip was cut from another file ({rng['source']})", flush=True)
        if rng and "start_s" in g:
            ov = library_overlap(rng, g["start_s"], g["end_s"])
            print(f"ranges: GIF {g.get('range')} / clip {hms(rng['start_s'])}-{hms(rng['end_s'])}: overlap {ov:.2f} s of "
                  f"the GIF's {g['end_s'] - g['start_s']:.2f} s" + ("" if ov > 0 else "  WARNING: no overlap"), flush=True)
        elif not rng:
            print("the clip has no library range (link-mode clip?): overlap not checked", flush=True)

    def change(idx):
        for x in idx["gifs"]:
            if x.get("slug") == gif_slug:
                if clip: x["clip"] = clip
                else: x.pop("clip", None)
    gallery.update_index(change)
    print(f"{gif_slug}: " + (f"clip {clip['link']} -> {clip['url']} ({clip.get('length', '?')} s)" if clip else "clip removed")
          + f"; gallery {settings.GALLERY}", flush=True)
    return True


def lite_cmd(slugs):
    """--lite: named clips are always remade; 'all' = every published MP4 whose copy is missing or older than it
    (a hand re-cut), up to MP4_CAP long (a long talk is no gallery clip). One at a time, like every encode."""
    if slugs == ["all"]:
        todo = []
        for f in sorted(os.listdir(settings.PUB)):
            s, full = f[:-4], f"{settings.PUB}/{f}"
            if not f.endswith(".mp4") or f.startswith(".") or not os.path.isfile(full):
                continue
            if os.path.exists(f"{settings.LITE}/{s}.mp4") and os.path.getmtime(f"{settings.LITE}/{s}.mp4") >= os.path.getmtime(full):
                continue
            info = probe_media(media.runner(), f"/in/{f}", DURATION, mounts=[f"{settings.PUB}:/in:ro"])
            dur = float(info["format"].get("duration") or 0)
            if dur > MP4_CAP:
                print(f"skipped {s}: {dur / 60:.0f} min (over {MP4_CAP / 60:.0f} min; name it to make one anyway)")
                continue
            todo.append(s)
        print(f"{len(todo)} offline copies to make: {' '.join(todo) or '-'}", flush=True)
    else:
        todo = [s.strip().lower() for s in slugs]
    tf = tl = 0; ok = True
    for s in todo:
        res = lite_render.make_lite(s)
        ok &= res is not None
        if res:
            tf += res[0]; tl += res[1]
    if len(todo) > 1:
        print(f"total: {tf / 1e6:.1f} MB full -> {tl / 1e6:.1f} MB offline copies", flush=True)
    return ok
