from pathlib import Path
import array
import hashlib
import json
import math
import os
import sys
import time
from clip.core.rules import ALIGN_PAD, FRAME
from clip.core.streams import pick_audio
from clip.core.words import aligned_edges
from clip.publish.store import write_atomic
from clip import settings
from clip.io import locks
from clip.io import media


def dialogue_levels(path, audio, windows, rate=8000):
    """Dialogue level in dB per 20 ms frame over each (a, b) window of the movie: one ffmpeg run, input-seeked, the
    centre channel of 5.1/7.1 (where films put the dialogue), else a mono mix."""
    layout = audio.get("channel_layout") or ""
    pan = "pan=mono|c0=FC," if ("5.1" in layout or "7.1" in layout) else ""
    args, chains = [], []
    for n, (a, b) in enumerate(windows):
        ns = int(round((b - a) * rate))
        args += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", path]
        chains.append(f"[{n}:{audio['index']}]{pan}aresample={rate},aformat=sample_fmts=s16:channel_layouts=mono,"
                      f"apad=whole_len={ns},atrim=end_sample={ns}[a{n}]")
    graph = ";".join(chains) + ";" + "".join(f"[a{n}]" for n in range(len(windows))) + \
        f"concat=n={len(windows)}:v=0:a=1[out]"
    r = media.lib("ffmpeg", "-v", "error", *args, "-filter_complex", graph, "-map", "[out]", "-f", "s16le", "-",
            check=False, text=False)
    if r.returncode:
        return None
    pcm = array.array("h", r.stdout[:len(r.stdout) // 2 * 2])
    if sys.byteorder == "big":
        pcm.byteswap()
    out, pos, fr = [], 0, rate // 50
    for a, b in windows:
        ns = int(round((b - a) * rate))
        seg = pcm[pos:pos + ns]; pos += ns
        out.append([10 * math.log10(max(sum(x * x for x in seg[k:k + fr]) / fr, 1.0) / 32768 ** 2)
                    for k in range(0, len(seg) - fr + 1, fr)])
    return out


def align_audio(path, audio, a0, a1):
    """Words and per-frame speech probability + level of the dialogue channel over [a0, a1] (movie time), cached in
    work/.align/: {"a0", "words": [[start, end, word]], "vad": [p], "db": [dB], "seconds"}. Raises RuntimeError."""
    key = hashlib.sha1(f"{path}#{audio['index']}#{a0:.3f}#{a1:.3f}#{settings.ALIGN_MODEL}#{settings.ALIGN_VERSION}".encode()).hexdigest()[:16]
    cache = f"{settings.WORK}/.align/{key}.json"
    if os.path.exists(cache):
        return dict(json.loads(Path(cache).read_text()), cached=True)
    layout = audio.get("channel_layout") or ""
    pan = "pan=mono|c0=FC," if ("5.1" in layout or "7.1" in layout) else ""
    t0 = time.time()
    r = media.lib("ffmpeg", "-v", "error", "-ss", f"{a0:.3f}", "-t", f"{a1 - a0:.3f}", "-i", path, "-map",
            f"0:{audio['index']}", "-af", f"{pan}aresample=16000", "-ac", "1", "-f", "s16le", "-", check=False, text=False)
    if r.returncode or len(r.stdout) < 32000:
        raise RuntimeError("could not read the audio: " + r.stderr.decode(errors="replace").strip()[-200:])
    pcm = r.stdout[:len(r.stdout) // 2 * 2]
    d = whisper(pcm)
    pcm = array.array("h", pcm)
    if sys.byteorder == "big":
        pcm.byteswap()
    fr = int(FRAME * 16000)
    db = [round(10 * math.log10(max(sum(x * x for x in pcm[k:k + fr]) / fr, 1.0) / 32768 ** 2), 1)
          for k in range(0, len(pcm) - fr + 1, fr)]
    out = {"a0": a0, "a1": a1, "model": settings.ALIGN_MODEL, "seconds": round(time.time() - t0, 1),
           "words": [[round(a0 + s, 3), round(a0 + e, 3), w] for s, e, w, *_ in d["words"]], "vad": d["vad"], "db": db}
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    write_atomic(cache, json.dumps(out))
    return out


def whisper(pcm, model=settings.ALIGN_MODEL):
    from .local import transcribe
    with locks.encode_slot():
        return transcribe(pcm, model, settings.ALIGN_CPUS)


def audio_edges(path, streams, a, cues, i, j, k, n, length):
    """Clip and GIF ranges from the words and the quiet runs of the audio around subtitle lines k..n (quote i..j).
    Returns (clip start, clip end, why, (speech before ends, next speech starts, first onset, last word end),
    (GIF start, GIF end), GIF why, Words). Raises RuntimeError when the audio does not fit the subtitles."""
    audio = pick_audio(streams, a.audio_track)
    if not audio:
        raise RuntimeError("no audio stream")
    a0, a1 = max(0.0, cues[k][0] - ALIGN_PAD), cues[n][1] + ALIGN_PAD
    if length:
        a1 = min(a1, length)
    al = align_audio(path, audio, a0, a1)
    return aligned_edges(al, a0, a1, a.quote, cues, i, j, k, n)
