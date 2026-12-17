import contextlib
import os
import time
from clip.core.layout import display_w, lite_dims
from clip.core.rules import LITE_ENC
from clip.core.streams import disp
from clip.core.text import even
from clip.errors import ClipError
from clip.io.probe import probe_media
from clip import settings
from clip.io import locks
from clip.io import media
from clip.publish import gallery


def make_lite(slug, src=None):
    """_make_lite, then the new version and sizes into the gallery's clip records (stamp_clip), whatever the outcome."""
    res = _make_lite(slug, src)
    if os.path.isfile(f"{settings.PUB}/{slug}.mp4"):
        gallery.stamp_clip(slug)
    return res


def _make_lite(slug, src=None):
    """(Re)make pub/v/lite/<slug>.mp4 from the full MP4 (src, default the published one): H.264 + AAC stereo, at most
    1280x720, faststart. Under the encode lock. Written to a temp
    name, then renamed, so the gallery never sees half a file. If the encode is not smaller and the full file already
    fits (H.264, AAC stereo, inside the box), the lite copy is the full file. Returns (full, lite) bytes, or None (the
    gallery then saves the full MP4)."""
    src = src or f"{settings.PUB}/{slug}.mp4"
    if not os.path.isfile(src):
        print(f"offline copy {slug}: no {src}", flush=True); return None
    os.makedirs(settings.LITE, exist_ok=True)
    d, base, tmp = os.path.dirname(os.path.abspath(src)), os.path.basename(src), f".{slug}.mp4.tmp"
    mounts = [f"{d}:/in:ro", f"{settings.LITE}:/out"]
    try:
        p = probe_media(media.runner(), f"/in/{base}", mounts=mounts)
    except ClipError as error:
        print(f"offline copy {slug}: FAILED to read {src}: {error}", flush=True)
        return None
    v = next((s for s in p["streams"] if s["codec_type"] == "video" and not disp(s, "attached_pic")), None)
    aud = [s for s in p["streams"] if s["codec_type"] == "audio"]
    if not v:
        print(f"offline copy {slug}: no video stream", flush=True); return None
    w, h = lite_dims(v)
    t0 = time.time()
    with locks.encode_slot():
        r = media.runner().run("ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", f"/in/{base}",
                "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"scale={w}:{h}:flags=lanczos,setsar=1", *LITE_ENC,
                "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", "-f", "mp4", f"/out/{tmp}",
                mounts=mounts, check=False)
    if r.returncode:
        with contextlib.suppress(FileNotFoundError):
            os.remove(f"{settings.LITE}/{tmp}")
        print(f"offline copy {slug}: FAILED: {r.stderr[-300:]}", flush=True); return None
    full, lite = os.path.getsize(src), os.path.getsize(f"{settings.LITE}/{tmp}")
    fits = (v.get("codec_name") == "h264" and (w, h) == (even(display_w(v)), even(v["height"])) and
            all(s.get("codec_name") == "aac" and (s.get("channels") or 2) <= 2 for s in aud))
    note = f"{w}x{h}"
    if lite >= full and fits:                    # already light (a small 360p link clip): keep its bytes
        with open(src, "rb") as fi, open(f"{settings.LITE}/{tmp}", "wb") as fo:
            fo.write(fi.read())
        lite, note = full, f"{v['width']}x{v['height']}, the full file (the encode was not smaller)"
    os.replace(f"{settings.LITE}/{tmp}", f"{settings.LITE}/{slug}.mp4")
    print(f"offline copy lite/{slug}.mp4: {note}, {lite / 1e6:.1f} MB (full {full / 1e6:.1f} MB) in "
          f"{time.time() - t0:.0f} s", flush=True)
    return full, lite
