from clip.publish import catalog
import os
import re
from clip.core.gallery import library_overlap
from clip.core.text import secs
from clip.publish import index
from clip import settings
from clip.io import locks
from clip.io import media


def gif_index():
    return index.read(settings.GIF_INDEX)


def update_index(change):
    return index.update(settings.GIF_INDEX, settings.GIF_PUB, change, locks.exclusive_lock)


def clip_info(slug):
    """A published MP4 clip -> (record for a GIF's "clip" field, its library range {source?, start_s, end_s} or {}),
    or None. The range comes from the private state ("lib", written since 2026-11-27), else from the "(clip A-B)" in
    the player page's source note (older library clips; no file path there)."""
    meta = f"{settings.PUB}/{slug}.json"
    if not os.path.exists(meta):
        return None
    d = catalog.read_state(meta)
    if not os.path.exists(full_mp4(slug)):
        return None
    st = catalog.read_state(settings.STATE)
    rng = (st.get(d.get("file") or f"{slug}.mp4") or {}).get("lib") or {}
    m = re.search(r"\(clip ([\d:.]+)-([\d:.]+)\)$", d.get("source") or "")
    if not rng and m:
        rng = {"start_s": secs(m.group(1)), "end_s": secs(m.group(2))}
    length = d.get("duration") or (rng["end_s"] - rng["start_s"] if rng else None)
    rec = {"slug": slug, "link": settings.video_link(slug), "url": settings.WATCH + slug}
    if length:
        rec["length"] = round(float(length), 1)
    if (st.get(d.get("file") or f"{slug}.mp4") or {}).get("subs"):
        rec["subs"] = True
    rec.update(clip_files(slug))
    return rec, rng


def full_mp4(slug):
    """The path of a clip's full MP4: the file its player page names (older link clips), else <slug>.mp4."""
    meta = f"{settings.PUB}/{slug}.json"
    return f"{settings.PUB}/{(catalog.read_state(meta).get('file')) or slug + '.mp4'}"


def clip_files(slug):
    """What the gallery knows about a clip's files: v (clip_version), full (the MP4 of the player page and the links)
    and lite (the light copy that Send video and Save offline use). Missing files are left out."""
    files = {"v": clip_version(slug), "full": media.media_info(full_mp4(slug)), "lite": media.media_info(f"{settings.LITE}/{slug}.mp4")}
    return {k: x for k, x in files.items() if x}


def clip_version(slug):
    """'<mtime>-<size>' of the file the gallery saves: the light copy, else the full MP4; '' if neither exists."""
    for f in (f"{settings.LITE}/{slug}.mp4", f"{settings.PUB}/{slug}.mp4"):
        if os.path.isfile(f):
            x = os.stat(f)
            return f"{int(x.st_mtime)}-{x.st_size}"
    return ""


def stamp_clip(slug):
    """Write clip_files(slug) into every GIF record paired with this clip (after any change to its MP4 or light copy:
    publish, --resub, --lite after a hand swap, --sizes). A new v makes the app re-save its copy. Returns the files."""
    paired = [g["clip"] for g in gif_index()["gifs"] if (g.get("clip") or {}).get("slug") == slug]
    files = clip_files(slug) if paired else {}
    if not files.get("v") or all(all(c.get(k) == x for k, x in files.items()) for c in paired):
        return files
    new_v = any(c.get("v") != files["v"] for c in paired)

    def ch(idx):
        for g in idx["gifs"]:
            if (g.get("clip") or {}).get("slug") == slug:
                g["clip"].update(files)
    update_index(ch)
    print(f"gallery: clip {slug} " + (f"version {files['v']} (saved copies update on the next open)" if new_v else
                                      "file sizes updated"), flush=True)
    return files


def find_clip(source, start, end):
    """The published clip cut from the same library file whose range overlaps start-end most, or None."""
    st = catalog.read_state(settings.STATE)
    best = max(((library_overlap(e["lib"], start, end), e["slug"]) for e in st.values()
                if (e.get("lib") or {}).get("source") == source), default=(0, None))
    info = clip_info(best[1]) if best[0] > 0 else None
    return info[0] if info else None


def pair_gifs(clip, lib):
    """After an MP4 is published: link every GIF of the collection cut from the same file with an overlapping range
    and no clip yet (the GIF of the same --gif run, or an older one) to it."""
    paired = []

    def link(idx):
        for g in idx["gifs"]:
            if (not g.get("clip") and g.get("source") == lib["source"] and "start_s" in g
                    and library_overlap(lib, g["start_s"], g["end_s"]) > 0):
                g["clip"] = clip; paired.append(g["slug"])
    if any(g.get("source") == lib["source"] and not g.get("clip") for g in gif_index()["gifs"]):
        update_index(link)
    for s in paired:
        print(f"clip: GIF {s} -> {clip['link']} (gallery card links the player page)", flush=True)


def mark_subs(slug):
    """Set subs=true on the 'clip' of every GIF paired with this clip (the gallery's caption maker reads it)."""
    def ch(idx):
        for g in idx["gifs"]:
            if (g.get("clip") or {}).get("slug") == slug:
                g["clip"]["subs"] = True
    if any((g.get("clip") or {}).get("slug") == slug for g in gif_index()["gifs"]):
        update_index(ch)
