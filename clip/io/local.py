"""Run Whisper and voice activity detection on mono 16 kHz PCM."""
import time

from clip import settings

SR = 16000


def transcribe(raw, name, threads):
    import numpy as np
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions, get_speech_timestamps, get_vad_model

    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    t0 = time.time()
    model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=threads, download_root=settings.profile.models)
    t1 = time.time()
    # no VAD filter on the transcription: it can drop short words at the edges of a speech chunk; no conditioning on the
    # previous text: it makes whisper skip repeated phrases
    segs, info = model.transcribe(audio, language="en", beam_size=5, word_timestamps=True,
                                  condition_on_previous_text=False, vad_filter=False)
    words = [[round(w.start, 3), round(w.end, 3), w.word.strip(), round(w.probability, 3)]
             for s in segs for w in (s.words or []) if w.word.strip()]
    t2 = time.time()
    speech = [[round(x["start"] / SR, 3), round(x["end"] / SR, 3)] for x in
              get_speech_timestamps(audio, VadOptions(threshold=0.5, min_speech_duration_ms=120,
                                                      min_silence_duration_ms=80, speech_pad_ms=0))]
    pad = np.pad(audio, (0, 512 - len(audio) % 512))
    probs = [round(float(x), 2) for x in np.asarray(get_vad_model()(pad)).reshape(-1)]
    t3 = time.time()
    return {"model": name, "duration": round(len(audio) / SR, 3), "words": words,
            "speech": speech, "vad": probs,
            "seconds": {"load": round(t1 - t0, 2), "transcribe": round(t2 - t1, 2), "vad": round(t3 - t2, 2)}}
