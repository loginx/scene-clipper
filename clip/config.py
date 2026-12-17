"""Load local paths and public URLs."""
from dataclasses import dataclass, fields
import os
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "profiles/default.toml"


@dataclass(frozen=True)
class Profile:
    work: str
    pub: str
    state: str
    gif_index: str
    backup: str
    media: str
    fonts: str
    models: str
    watch: str
    files: str
    gallery: str
    folders: tuple = ()
    align_cpus: int = 4

    @classmethod
    def load(cls, path=None):
        path = Path(path or os.getenv("SHARE_CLIP_PROFILE") or DEFAULT)
        with path.open("rb") as stream:
            values = tomllib.load(stream)
        for field in fields(cls):
            key = "SHARE_CLIP_" + field.name.upper()
            if key in os.environ:
                raw = os.environ[key]
                values[field.name] = raw.split(os.pathsep) if field.type is tuple else field.type(raw)
        if "folders" in values:
            if not isinstance(values["folders"], list):
                raise ValueError("folders must be an array")
            values["folders"] = tuple(values["folders"])
        profile = cls(**values)
        for key in ("work", "pub", "state", "gif_index", "backup", "media", "fonts", "models"):
            if not Path(getattr(profile, key)).is_absolute():
                raise ValueError(f"{key} needs an absolute path")
        if profile.align_cpus < 1:
            raise ValueError("CPU count must be positive")
        return profile
