"""Values shared by selection, rendering and publication."""
from dataclasses import dataclass
from typing import NamedTuple


class Segment(NamedTuple):
    start: float
    end: float

    @property
    def duration(self):
        return self.end - self.start


@dataclass(frozen=True)
class Cut:
    source: str
    segments: tuple[Segment, ...]

    @property
    def duration(self):
        return sum(s.duration for s in self.segments)


@dataclass(frozen=True)
class Reason:
    edge: str
    rule: str
    detail: str

    def __str__(self):
        return self.detail


@dataclass(frozen=True)
class EdgePlan:
    clip: Cut
    gif: Cut
    reasons: tuple[Reason, ...]
    gif_reasons: tuple[Reason, ...]
    shots: tuple[float, ...]
    caption_issues: tuple


@dataclass(frozen=True)
class Captions:
    track: tuple[str, str | int] | None
    quote: str
    label: str
    origin: str | None = None
