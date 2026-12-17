from clip.core.rules import VIDEO_EXT
from clip.core.text import norm
from clip.io import media
import os
import re
from clip.errors import ClipError
from clip import settings


def title_from_path(p):
    stem = os.path.splitext(os.path.basename(p))[0]
    m = re.match(r"(.+?)[\s._\[(]+((?:19|20)\d\d)(?=[\s._\])]|$)", stem)
    return f"{m.group(1).replace('.', ' ').replace('_', ' ').strip()} ({m.group(2)})" if m else stem.replace(".", " ")


def resolve_file(arg):
    p = arg.strip()
    for pre in (settings.MEDIA + "/", "/"):
        if p.startswith(pre):
            p = p[len(pre):]; break
    if ".." in p.split("/"):
        raise ClipError("--file must stay inside the library")
    return f"{settings.MEDIA}/{p}"


def newest_source(directory):
    """Only completed src.<extension> files, excluding download fragments and sidecars."""
    if not os.path.isdir(directory):
        return None
    with os.scandir(directory) as entries:
        files = (entry for entry in entries if re.fullmatch(r"src\.[a-zA-Z0-9]+", entry.name)
                 and entry.name not in {"src.part", "src.ytdl"} and entry.is_file())
        newest = max(files, key=lambda entry: (entry.stat().st_mtime_ns, entry.name), default=None)
        return newest.name if newest else None


def find_movie(query):
    roots = [f"{settings.MEDIA}/{d}" for d in settings.profile.folders]
    words = norm(query).split()
    out = media.lib("find", *roots, "-maxdepth", "2", "-type", "f", check=False).stdout
    files = [f for f in out.splitlines() if f.lower().endswith(VIDEO_EXT) and set(words) <= set(norm(f[len(settings.MEDIA):]).split())]
    if len(files) > 1:
        print(f"{len(files)} files match. Use --file with one of them:"); print("\n".join("  " + f for f in files[:25]))
        raise ClipError(code=2)
    if not files:
        raise ClipError(f"no movie matching {query!r} in the library folders")
    return files[0], title_from_path(files[0])
