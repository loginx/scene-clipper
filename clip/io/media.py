import os
import subprocess
from clip.core.layout import shown_dims
from clip.core.streams import disp
from clip.errors import ClipError
from clip.io.probe import RENDER, SOURCE, probe_media
from clip.io.runner import MediaRunner
from clip import settings


def run(*a, check=True, text=True, input=None, cwd=None):
    r = subprocess.run(a, cwd=cwd, input=input, capture_output=True, **({"text": True, "errors": "replace"} if text else {}))
    if check and r.returncode:
        raise ClipError(f"FAILED: {' '.join(a[:6])}...\n{(r.stderr or r.stdout)[-800:]}")
    return r


def sh(*a, check=True):
    return run(*a, check=check).stdout


def runner():
    return MediaRunner(run)


def tool(work, *args, check=True):
    return runner().run(*args, mounts=[f"{work}:/out"], cwd="/out", check=check).stdout


def library_mounts(out):
    mounts = [f"{settings.FONTS}:/fonts:ro"]
    if out:
        mounts.append(f"{out}:/out")
    return mounts


def lib(*args, out=None, check=True, text=True):
    r = runner().run(*args, mounts=library_mounts(out), check=False, text=text)
    if check and r.returncode:
        err = r.stderr if text else r.stderr.decode(errors="replace")
        raise ClipError(f"FAILED: {args[0]}\n{err[-800:]}")
    return r


def probe_src(path, out=None):
    try:
        return probe_media(runner(), path, SOURCE, mounts=library_mounts(out))
    except ClipError as error:
        raise ClipError(f"cannot read {path}: {error}") from error


def probe(work, name):
    return probe_media(runner(), f"/out/{name}", RENDER, mounts=[f"{work}:/out"], cwd="/out")


def media_info(path):
    """{bytes, w, h, s} of a media file: its size, display size (sample aspect and rotation applied) and length in
    seconds (ffprobe), or None when it is missing or has no picture."""
    if not os.path.isfile(path):
        return None
    d, base = os.path.split(os.path.abspath(path))
    try:
        p = probe_media(runner(), f"/in/{base}", mounts=[f"{d}:/in:ro"])
    except ClipError as error:
        print(f"media info: could not read {path}: {error}", flush=True)
        return None
    v = next((x for x in p["streams"] if x["codec_type"] == "video" and not disp(x, "attached_pic")), None)
    if not v:
        return None
    w, h = shown_dims(v)
    return {"bytes": os.path.getsize(path), "w": round(w), "h": h, "s": round(float(p["format"].get("duration") or 0), 1)}
