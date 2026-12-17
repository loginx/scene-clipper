from pathlib import Path
import time

from ..errors import ClipError
from . import catalog
from .catalog import read_state


class LocalWhisper:
    def __init__(self, state, pub):
        self.state = state
        self.pub = Path(pub)

    def transcribe(self, video):
        from .. import settings
        from ..io import media
        from ..sources.link import whisper_cues

        if video.transcript is not None:
            return  # Montage already supplied timed lines.
        duration = video.length
        if not duration:
            info = media.media_info(self.pub / video.out)
            if not info:
                raise ClipError(f"could not read {video.out} for transcription")
            duration = info["s"]
        cues, why = whisper_cues(self.pub, video.out, 0, duration, 80, pad=False)
        if cues is None and not why.startswith(("no speech heard", "no audio track")):
            raise ClipError(why)
        segments = [dict(t=start, end=end, text=text) for start, end, text in cues or []]
        with catalog.lock(self.state):
            page = self.pub / (video.slug + ".json")
            doc = read_state(page)
            doc.update(model=settings.CAPTION_MODEL, duration=duration, language="en", segments=segments,
                       generated=time.strftime("%FT%TZ", time.gmtime()))
            catalog.write_vtt(self.pub / (video.slug + ".vtt"), segments)
            catalog.save(page, doc)
            state = read_state(self.state)
            state[video.out]["transcript"] = "done"
            catalog.save(self.state, state)
        print(f"transcript: {len(segments)} cue(s) ({why})", flush=True)
