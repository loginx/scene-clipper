"""Resume the exact request after the last completed publication stage."""
from dataclasses import asdict, dataclass
import contextlib
import fcntl
import hashlib
import os
import re
import json
from pathlib import Path

from ..errors import ClipError
from .store import write_atomic


@dataclass(frozen=True)
class Video:
    slug: str
    out: str
    title: str
    source: str
    no_wait: bool
    lib: dict | None = None
    length: float | None = None
    subs: str | None = None
    transcript: list | None = None
    link_range: dict | None = None


@dataclass(frozen=True)
class Publication:
    work: str
    video: Video | None = None
    gif: dict | None = None
    replace: bool = False


def slugs(job):
    if job.video:
        yield job.video.slug
    if job.gif:
        yield job.gif["slug"]


def journal(root, profile, argv):
    key = hashlib.sha256(json.dumps([asdict(profile), argv], sort_keys=True).encode()).hexdigest()
    return Path(root, ".pending", key + ".json")


def resume(path):
    data = json.loads(path.read_text())
    job = data["job"]
    if job["video"]:
        job["video"] = Video(**job["video"])
    return Publication(**job), data["stage"]


@contextlib.contextmanager
def writer(job):
    """Only one process can advance or discard this job."""
    fd = os.open(job.work, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ClipError(f"publication in progress in {job.work}") from None
        yield
    finally:
        os.close(fd)


def check_pending(root, slug):
    for path in Path(root, ".pending").glob("*.json"):
        try:
            job, _ = resume(path)
        except FileNotFoundError:
            continue  # Completed after glob.
        if slug in slugs(job):
            raise ClipError(f"slug '{slug}' has a pending publication at {path}. Repeat the original command "
                            f"or discard only the retry record with --discard-pending {path.stem}")


def discard(root, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ClipError("--discard-pending requires the 64-character job ID")
    path = Path(root, ".pending", key + ".json")
    try:
        job, _ = resume(path)
        with writer(job):
            path.rename(path.with_suffix(".discarded"))
    except FileNotFoundError:
        raise ClipError(f"no pending publication or work folder for {key}") from None
    print(f"discarded retry record {key}. Published files and state are unchanged.")


def checkpoint(path, job, stage):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    write_atomic(path, json.dumps(dict(job=asdict(job), stage=stage)))


def publish(path, job, steps, stage=None):
    if stage and stage not in steps:
        raise ClipError(f"unknown publication stage {stage}")
    for name, action in steps.items():
        if stage and stage != name:
            continue
        stage = None
        checkpoint(path, job, name)
        if action(job) is False:
            return False
    path.unlink()
    return True
