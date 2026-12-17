from clip.model import Reason
import math
import re
from clip.core.rules import (
    AUDIO_DB, CONJ, GIF_HOLD, GIF_LEAD, HOLD, LEAD_IN, PAUSE_MARGIN, PAUSE_MIN, SENTENCE_END_MAX,
    SENTENCE_MAX, SETUP_GAP
)
from clip.core.srt import clean, spoken
from clip.core.text import hms, secs


def ends_sentence(raw):
    """The cue's last line ends a sentence (. ? ! … or a cut-off -- / —, closing quotes allowed), or it has no words."""
    ls = spoken(raw)
    return not ls or bool(re.search(r"([.?!…]|--|—)[\"'”’)\]]*$", ls[-1]))


def continues(cues, k):
    """Why cue k continues the sentence of cue k-1 ('' when a clip can open on it). A new speaker's dash opens a turn;
    a missing full stop on the line before counts only when the gap is under SETUP_GAP s."""
    ls = spoken(cues[k][2])
    if not ls or ls[0][0] in "-–":
        return ""
    if ls[0].startswith(("...", "…")):
        return "it starts with '...'"
    w = re.search(r"[A-Za-z][A-Za-z']*", ls[0])
    if w and w.group()[0].islower():
        return f"it starts lowercase ({w.group()!r})"
    if w and w.group().lower() in CONJ:
        return f"it starts with {w.group()!r}"
    if k > 0 and not ends_sentence(cues[k - 1][2]) and cues[k][0] - cues[k - 1][1] <= SETUP_GAP:
        return "the line before it has no sentence end"
    return ""


def natural_edges(cues, i, j):
    """Keep the quote's whole sentence and just enough setup to open in a pause.
    Return start, end, reasons, the gaps for snapping, and the first and last cue indexes."""
    line = lambda x: clean(cues[x][2])[:60]
    gap_before = lambda x: cues[x][0] - cues[x - 1][1] if x > 0 else 99.0
    gap_after = lambda x: cues[x + 1][0] - cues[x][1] if x + 1 < len(cues) else 99.0
    edge = []
    k = i
    while k > 0 and continues(cues, k) and cues[i][0] - cues[k - 1][0] <= SENTENCE_MAX:
        k -= 1
    if k != i:
        edge.append(Reason("start", "sentence", f"start moved back to sentence start: {line(k)!r} at {hms(cues[k][0])}"))
    if gap_before(k) < PAUSE_MIN:
        for m in range(k - 1, -1, -1):
            if cues[i][0] - cues[m][0] > SENTENCE_MAX or not spoken(cues[m][2]):
                break
            if gap_before(m) >= PAUSE_MIN and not continues(cues, m):
                edge.append(Reason("start", "pause", f"start moved back to a pause: {line(m)!r} at {hms(cues[m][0])}"))
                k = m
                break
        if gap_before(k) < PAUSE_MIN:
            edge.append(Reason("start", "pause", "start: no earlier pause, the audio check picks the cut"))
    n = j
    while n + 1 < len(cues) and not ends_sentence(cues[n][2]) and continues(cues, n + 1):
        if cues[n + 1][1] - cues[j][1] > SENTENCE_END_MAX:
            edge.append(Reason("end", "sentence", f"end: mid-sentence, no sentence end within {SENTENCE_END_MAX:g} s"))
            break
        n += 1
    if n != j:
        edge.append(Reason("end", "sentence", f"end moved on to sentence end: {line(n)!r} ends at {hms(cues[n][1])}"))
    prev_end = cues[k - 1][1] if k > 0 else 0.0
    next_start = cues[n + 1][0] if n + 1 < len(cues) else cues[n][1] + 10
    start = max(prev_end + min(PAUSE_MARGIN, gap_before(k) / 2), cues[k][0] - LEAD_IN, 0.0)
    end = max(cues[n][1], min(cues[n][1] + HOLD, next_start - min(PAUSE_MARGIN, gap_after(n) / 2)))
    why = [Reason("start", "setup", f"setup: {i - k} line(s) before the quote" + (f" ({line(k)!r})" if k < i else "")),
           Reason("end", "punchline", f"punchline: {line(n)!r}"),
           Reason("end", "hold", f"pause: holds {end - cues[n][1]:.1f} s after the last line; next line at {hms(next_start)}")] + edge
    return start, end, why, (prev_end, next_start, cues[k][0], cues[n][1]), (k, n)


def quietest(levels, a, t, lo, hi):
    """The frame centre in [lo, hi] (window starting at a) within AUDIO_DB dB of the quietest there, nearest t (a 100 ms
    average, so one quiet frame between two words does not count). Returns (time, dB at t, dB there, quietest dB) or
    None; time is t when t's own frame qualifies."""
    if not levels:
        return None
    sm = [10 * math.log10(sum(10 ** (levels[x] / 10) for x in range(max(0, k - 2), min(len(levels), k + 3)))
                          / (min(len(levels), k + 3) - max(0, k - 2))) for k in range(len(levels))]
    ts = [a + (k + 0.5) * 0.02 for k in range(len(sm))]
    ok = [k for k in range(len(sm)) if lo <= ts[k] <= hi]
    if not ok:
        return None
    floor = min(sm[k] for k in ok)
    near = lambda x: min(range(len(ts)), key=lambda k: abs(ts[k] - x))
    at, best = near(t), min((k for k in ok if sm[k] <= floor + AUDIO_DB), key=lambda k: abs(ts[k] - t))
    return (t if best == at else round(ts[best], 3)), sm[at], sm[best], floor


def quote_edges(cues, i, j, lo=0.0, hi=None):
    """GIF range: just quote cues i..j, GIF_LEAD before and GIF_HOLD after, not into the lines around them."""
    prev_end = cues[i - 1][1] if i > 0 else lo
    next_start = cues[j + 1][0] if j + 1 < len(cues) else (hi if hi is not None else cues[j][1] + 10)
    start = max(lo, prev_end, cues[i][0] - GIF_LEAD)
    end = max(cues[j][1], min(cues[j][1] + GIF_HOLD, next_start - 0.05))
    return round(start, 3), round(min(end, hi) if hi is not None else end, 3)


def snap(start, end, cuts):
    """Start on a shot change up to 1 s before (or 0.5 s after) --start; end 0.05 s before the shot change that
    --end overshoots by under 1 s, else before one up to 2 s after it."""
    ns, ne = start, end
    before = [c for c in cuts if start - 1.0 <= c <= start]
    after_s = [c for c in cuts if start < c <= start + 0.5]
    if before: ns = max(before)
    elif after_s: ns = min(after_s)
    over = [c for c in cuts if end - 1.0 < c <= end and c > ns + 0.5]
    after = [c for c in cuts if end < c <= end + 2.0]
    if over: ne = min(over) - 0.05
    elif after: ne = min(after) - 0.05
    return round(ns, 3), round(ne, 3)


def montage_ranges(starts, ends, length=0):
    """Validate and sort disjoint source ranges before any encode or publication."""
    if len(starts) != len(ends) or len(starts) < 2:
        raise ValueError("montage needs at least two matching --start/--end pairs")
    ranges = sorted((secs(s), secs(e)) for s, e in zip(starts, ends))
    if any(not (math.isfinite(s) and math.isfinite(e) and 0 <= s < e)
           or (length and e > length) for s, e in ranges):
        raise ValueError("invalid montage range (or beyond source duration)")
    if any(e > ns for (_, e), (ns, _) in zip(ranges, ranges[1:])):
        raise ValueError("montage ranges overlap; combine them into one range")
    return ranges
