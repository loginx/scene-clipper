import os
import time
from clip.core.ffgraph import subtitles_filter, video_graph
from clip.core.gifplan import gif_steps, next_step
from clip.core.layout import fit, sub_style
from clip.core.rules import GIF_DENOISE, GIF_PALETTE
from clip import settings
from clip.io import locks
from clip.io import media
from clip.sources import subtitles


def encode_mp4(path, v, hdr, audio, subs, start, end, work, out, soften=False):
    w, h = fit(v, 1920, 1080)
    cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", path,
           "-filter_complex", video_graph(v, v["index"], w, h, hdr, subs, style=sub_style(w, h)), "-map", "[vo]",
           *(["-map", f"0:{audio['index']}", "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-ar", "48000"] if audio else []),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "high", "-maxrate", "10M", "-bufsize", "20M",
           "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-color_range", "tv", "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", f"/out/{out}"]
    if soften and audio:
        cmd[-1:-1] = ["-af", f"afade=t=in:d=0.015,afade=t=out:st={max(0, end-start-0.015):.3f}:d=0.015"]
    t0 = time.time()
    with locks.encode_slot():
        media.lib(*cmd, out=work)
    print(f"encoded {out}: {end - start:.1f} s of video in {time.time() - t0:.0f} s ({w}x{h}"
          f"{', HDR tone-mapped' if hdr else ''})", flush=True)


def encode_gif(path, v, hdr, subs, start, end, work, out, width, fps, max_mb):
    """Encode at width x fps; if over max_mb (0 = no limit), step down GIF_LADDER and keep the first that fits. Each
    step jumps straight to the first rung whose estimate fits (size ~ width^2 x fps^0.6, measured), then checks."""
    steps = gif_steps(width, fps)
    tried, i, t0 = [], 0, time.time()
    with locks.encode_slot():
        while True:
            sw, sf = steps[i]
            w, h = fit(v, sw, 10000)
            graph = (video_graph(v, v["index"], w, h, hdr, subs, pre=f"fps={sf},", post=GIF_DENOISE) +
                     f";[vo]{GIF_PALETTE}[g]")
            media.lib("ffmpeg", "-hide_banner", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
                "-i", path, "-filter_complex", graph, "-map", "[g]", "-an", "-loop", "0", f"/out/{out}", out=work)
            mb = os.path.getsize(f"{work}/{out}") / 1e6
            tried.append(f"{w}x{h}@{sf} = {mb:.1f} MB")
            if not max_mb or mb <= max_mb or i == len(steps) - 1:
                break
            i = next_step(steps, i, mb, max_mb)
    print(f"encoded {out}: {end - start:.1f} s, {w}x{h} @ {sf} fps, {mb:.1f} MB in {time.time() - t0:.0f} s"
          + (f" (target {max_mb:g} MB; tried {' -> '.join(tried)})" if len(tried) > 1 else ""), flush=True)
    if max_mb and mb > max_mb:
        print(f"WARNING: still {mb:.1f} MB at the smallest step (target {max_mb:g} MB). Use a shorter range, or "
              "--gif-max-mb to accept it.", flush=True)


def prepare_gif(work, entry):
    slug = entry["slug"]
    out = slug + ".gif"
    thumb = slug + ".jpg"
    media.lib("ffmpeg", "-v", "error", "-y", "-ss", f"{(entry['end_s'] - entry['start_s']) / 2:.2f}", "-i", f"/out/{out}",
        "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "4", f"/out/.{thumb}", out=work)
    entry.update(thumb=f"/gifs/thumbs/{thumb}", gif_file=media.media_info(f"{work}/{out}"),
                 link=settings.gif_link(slug), gif=settings.FILES + out, date=time.strftime("%F"),
                 created=time.strftime("%FT%TZ", time.gmtime()))


def link_encode(work, name, out, start, dur, cues, w, h):
    """Link mode encode: libx264 crf 18 slow + AAC 128k, frame-exact from start for dur s (None = whole), with the
    cues burned in (work/<out>.srt). Under the encode lock, offline."""
    vf = []
    if cues:
        subtitles.write_srt(cues, f"{work}/{out[:-4]}.srt")
        vf = ["-vf", subtitles_filter(f"/out/{out[:-4]}.srt", w, h)]
    t0 = time.time()
    with locks.encode_slot():
        media.runner().run("ffmpeg", "-v", "error", "-y",
            *(["-ss", f"{start}"] if start else []), "-i", name, *(["-t", f"{dur}"] if dur else []), *vf,
            "-c:v", "libx264", "-crf", "18", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", out, mounts=[f"{work}:/out", f"{settings.FONTS}:/fonts:ro"],
            cwd="/out")
    print(f"encoded {out}{' with subtitles' if cues else ''} in {time.time() - t0:.0f} s", flush=True)
