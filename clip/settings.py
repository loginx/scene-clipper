import hashlib
import os
from clip.config import Profile, ROOT

profile = Profile.load()

WORK, PUB, STATE = profile.work, profile.pub, profile.state

WATCH, FILES, GALLERY = profile.watch, profile.files, profile.gallery
MEDIA, FONTS = profile.media, profile.fonts
GIF_INDEX = profile.gif_index
GIF_PUB = os.path.join(os.path.dirname(PUB), "gifs")
LITE = f"{PUB}/lite"
BACKUP = profile.backup
ALIGN_MODEL, ALIGN_CPUS = "small.en", profile.align_cpus
CAPTION_MODEL = "distil-large-v3"
ALIGN_VERSION = hashlib.sha256((ROOT / "clip/io/local.py").read_bytes()).hexdigest()


def video_link(slug):
    return WATCH + slug


def gif_link(slug):
    return FILES + slug + ".gif"
