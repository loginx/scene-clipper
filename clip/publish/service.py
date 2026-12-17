import filecmp
import os
import sys
from clip.core.quote import validate_slug
from clip.errors import ClipError
from clip.publish import catalog, flow, index
from clip.publish.flow import Publication, Video
from clip.publish.store import Store
from clip.publish.transcript import LocalWhisper
from clip import settings
from clip.io import media
from clip.publish import gallery
from clip.render import encode
from clip.render import lite as lite_render


def slug_free(slug):
    return not any(os.path.exists(f"{settings.PUB}/{slug}{ext}") for ext in (".json", ".mp4", ".gif"))


def check_slug(slug, replace_gif=False):
    validate_slug(slug)
    flow.check_pending(settings.WORK, slug)
    if replace_gif:                                # --replace: only an existing GIF of the collection may be overwritten
        if not (os.path.exists(f"{settings.PUB}/{slug}.gif") and any(g["slug"] == slug for g in gallery.gif_index()["gifs"])):
            raise ClipError(f"--replace: '{slug}' is not a GIF in the collection")
        if any(os.path.exists(f"{settings.PUB}/{slug}{ext}") for ext in (".json", ".mp4")):
            raise ClipError(f"--replace: '{slug}' is also a video; refusing")
        return
    if not slug_free(slug):
        raise ClipError(f"slug '{slug}' is already taken. Pick another slug.")


def check_claims(job, store, resuming):
    """Under the catalog lock, check the whole pair before writing either member."""
    state = catalog.read_state(settings.STATE)
    completed = set()
    for slug in flow.slugs(job):
        if not catalog.taken(store.pub, state, slug):
            continue
        video = job.video if job.video and slug == job.video.slug else None
        name = video.out if video else slug + ".gif"
        if resuming:
            # A retry may own an unfinished state row, or a file copied before
            # the interruption. Never replay that copy over a new publication.
            row = state.get(name, {})
            if video:
                ours = row.get("slug") == slug and row.get("title") == video.title
            else:
                ours = not catalog.taken(store.pub, state, slug, source=name)
            if ours and not (store.pub / name).exists():
                continue
            if ours and filecmp.cmp(store.pub / name, os.path.join(job.work, name), shallow=False):
                completed.add(slug)
                continue
        raise ClipError(f"slug '{slug}' is already taken (claimed during render)")
    return completed


def publish_files(job, pending=None, resuming=False):
    store = Store(settings.PUB, media.sh)
    os.makedirs(settings.PUB, exist_ok=True)
    with catalog.lock(settings.STATE):
        if not resuming:
            for slug in flow.slugs(job):
                flow.check_pending(settings.WORK, slug)
        completed = set() if job.replace else check_claims(job, store, resuming)
        # A rejected claim must never leave a resumable files checkpoint.
        if pending:
            flow.checkpoint(pending, job, "files")
        if job.video and job.video.slug not in completed:
            catalog.register(settings.STATE, store, job.work, job.video, settings.video_link(job.video.slug))
        if job.gif:
            put_gif(store, job, job.gif["slug"] in completed)


def put_gif(store, job, copied):
    name = job.gif["slug"] + ".gif"
    if not copied:
        store.put(f"{job.work}/{name}", name)
    thumb = job.gif["slug"] + ".jpg"
    target = f"{settings.GIF_PUB}/thumbs/{thumb}"
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.exists(f"{job.work}/.{thumb}"):
        os.replace(f"{job.work}/.{thumb}", target)


def publish_gallery(job):
    video = job.video
    if video and video.lib:
        clip = dict(slug=video.slug, link=settings.video_link(video.slug), url=settings.WATCH + video.slug)
        if video.length:
            clip["length"] = round(video.length, 1)
        if video.subs:
            clip["subs"] = True
        clip.update(gallery.clip_files(video.slug))
        if job.gif:
            job.gif["clip"] = clip
        gallery.pair_gifs(clip, video.lib)
    if job.gif:
        idx = gallery.update_index(lambda data: index.upsert(data, job.gif))
        print(f"collection: {len(idx['gifs'])} GIF(s) in {settings.GALLERY}", flush=True)


def publish_lite(job):
    if job.video:
        lite_render.make_lite(job.video.slug, f"{job.work}/{job.video.out}")


def publish_transcript(job):
    if not job.video or job.video.no_wait:
        return
    LocalWhisper(settings.STATE, settings.PUB).transcribe(job.video)


def finish(job, stage=None):
    path = flow.journal(settings.WORK, settings.profile, sys.argv[1:])
    with flow.writer(job):
        if stage and (not path.is_file() or flow.resume(path) != (job, stage)):
            raise ClipError("publication changed while resuming. Repeat the command.")
        if not stage and job.gif:
            encode.prepare_gif(job.work, job.gif)
        if stage in (None, "files"):
            publish_files(job, path, resuming=stage == "files")
            stage = "gallery"
        steps = dict(gallery=publish_gallery, lite=publish_lite, transcript=publish_transcript)
        return flow.publish(path, job, steps, stage)


def publish_video(slug, work, out, title, src_note, no_wait, lib=None, length=None, subs=None, replace=False,
                  transcript=None, link_range=None):
    video = Video(slug, out, title, src_note, no_wait, lib, length, subs, transcript, link_range)
    return finish(Publication(work, video=video, replace=replace))
