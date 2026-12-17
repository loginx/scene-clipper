import os
import re
from clip.core.ffgraph import picture
from clip.core.layout import display_w
from clip.core.text import even, hms
from clip import settings
from clip.io import media


def shot_changes(path, vi, a, b, threshold=0.3):
    """Shot changes (scene score > 0.3) between a and b, in absolute seconds. With -ss before -i the pts restart
    at 0, so the seek offset is added back."""
    a = max(0.0, a)
    r = media.lib("ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-ss", f"{a:.3f}", "-i", path, "-t", f"{b - a:.3f}",
            "-map", f"0:{vi}", "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-", check=False)
    return [round(a + float(x), 3) for x in re.findall(r"pts_time:\s*([\d.]+)", r.stderr)]


def preview(path, v, hdr, start, end, cuts, name):
    """Six frames (start, 25/50/75 %, end, 1 s past the end) in a 3x2 strip, 480 px tall; returns the PNG path."""
    d = f"{settings.WORK}/.preview"; os.makedirs(d, exist_ok=True)
    dur = end - start
    pts = [("start", start), ("25%", start + dur * .25), ("50%", start + dur * .5), ("75%", start + dur * .75),
           ("end", max(start, end - 0.04)), ("end+1s", end + 1.0)]
    w, h = even(display_w(v) * 240 / v["height"]), 240
    args, graph = [], []
    for i, (label, t) in enumerate(pts):
        with open(f"{d}/.label{i}.txt", "w") as fh:
            fh.write(f"{label} {hms(t)}")
        args += ["-ss", f"{t:.3f}", "-i", path]
        graph.append(f"[{i}:{v['index']}]{picture(v, w, h, hdr)},drawtext=fontfile=/fonts/DejaVuSans-Bold.ttf:"
                     f"textfile=/out/.label{i}.txt:expansion=none:x=6:y=6:fontsize=16:fontcolor=white:box=1:boxcolor=black@0.6:"
                     f"boxborderw=4,trim=end_frame=1,setpts=PTS-STARTPTS[f{i}]")
    graph.append("[f0][f1][f2]hstack=3[r1];[f3][f4][f5]hstack=3[r2];[r1][r2]vstack=2[out]")
    png = f"{name}-{start:.1f}-{end:.1f}.png"
    media.lib("ffmpeg", "-hide_banner", "-v", "error", "-y", *args, "-filter_complex", ";".join(graph), "-map", "[out]",
        "-frames:v", "1", f"/out/{png}", out=d)
    return f"{d}/{png}"
