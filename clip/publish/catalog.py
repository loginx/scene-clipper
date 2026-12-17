"""Player pages and the local clip catalog."""
import json
from pathlib import Path
import time

from ..io.locks import exclusive_lock
from .store import write_atomic


def lock(path, wait=True):
    message = "waiting for the clip state lock ..." if wait else None
    return exclusive_lock(str(path) + ".lock", message)


def read_state(path):
    return json.loads(Path(path).read_text()) if Path(path).is_file() else {}


def taken(pub, state, slug, source=None):
    """Called with the catalog lock."""
    return (any(row.get("slug") == slug for row in state.values())
            or slug + ".mp4" in state
            or any(name != source and (Path(pub) / name).exists()
                   for name in (slug + ".json", slug + ".mp4", slug + ".gif")))


def save(path, state):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(state, indent=1))


def record(short, slug, title):
    return dict(short=short, slug=slug, title=title, at=time.strftime("%FT%TZ", time.gmtime()))


def stamp(t):
    return f"{int(t)//3600:02}:{int(t)//60%60:02}:{t%60:06.3f}"


def write_vtt(path, segments):
    write_atomic(path, "WEBVTT\n\n" + "\n\n".join(
        f"{stamp(c['t'])} --> {stamp(c['end'])}\n{c['text']}" for c in segments))


def register(state_path, store, work, video, short):
    """Caller holds the catalog lock. State must exist before the MP4 becomes visible."""
    state = read_state(state_path)
    row = record(short, video.slug, video.title)
    doc = dict(version=2, slug=video.slug, title=video.title, file=video.out, source=video.source, shared=row["at"])
    for key in ("lib", "link_range", "subs"):
        if value := getattr(video, key):
            row[key] = value
    if video.transcript is not None:
        doc.update(segments=video.transcript, duration=video.length, language="en",
                   model="movie subtitles checked against whisper")
        row["transcript"] = "done"
    state[video.out] = row
    save(state_path, state)
    if video.transcript is not None:
        write_vtt(store.pub / (video.slug + ".vtt"), video.transcript)
    write_atomic(store.pub / (video.slug + ".json"), json.dumps(doc, ensure_ascii=False, indent=1))
    store.put(Path(work, video.out), video.out)
