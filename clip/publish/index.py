import json
from pathlib import Path
import time

from ..core.gallery import public_gif
from .catalog import read_state
from .store import write_atomic


def read(path):
    return read_state(path) or {"gifs": []}


def update(path, public, change, lock):
    with lock(path + ".lock", "waiting for the gallery index ..."):
        index = read(path)
        change(index)
        index["updated"] = time.strftime("%FT%TZ", time.gmtime())
        write_atomic(path, json.dumps(index, ensure_ascii=False, indent=1))
        projection = dict(gifs=[public_gif(g) for g in index["gifs"]], updated=index["updated"])
        write_atomic(Path(public, "gifs.json"), json.dumps(projection, ensure_ascii=False))
        return index


def upsert(index, entry):
    old = next((g for g in index["gifs"] if g["slug"] == entry["slug"]), None)
    if old:
        entry = dict(entry, date=old.get("date", entry["date"]), created=old.get("created", ""),
                     updated=entry["date"])
    index["gifs"] = [g for g in index["gifs"] if g["slug"] != entry["slug"]] + [entry]
