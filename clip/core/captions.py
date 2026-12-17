import difflib
import re
from clip.core.rules import (
    CAPTION_SLACK, CAPTION_TOL, LEAD_TAIL, LINK_SUB_GAP, LINK_SUB_HOLD, LINK_SUB_MAX, LINK_SUB_MIN
)
from clip.core.srt import clean
from clip.core.text import norm
from clip.errors import ClipError


def slice_cues(cues, start, end, tail=0.0):
    """Cues overlapping [start, end], re-timed to the clip (input seeking restarts timestamps at 0). The tail of a cue
    that began before the range is dropped when it ends within LEAD_TAIL s of the start (a flash of the previous line).
    tail (MP4 subtitles: TAIL_FLASH): a cue that starts within tail s of the end and runs past it is dropped too."""
    return [(max(0.0, a - start), min(end, b) - start, t) for a, b, t in cues
            if b > start and a < end and not (a < start and b - start < LEAD_TAIL)
            and not (b > end and end - a < tail)]


def cover_cues(clip, length, gap=1.5, edge=1.2):
    """GIF captions that cover the range: a cue runs on to the next one when the gap is < gap s, the first starts at 0
    and the last runs to the end when they are within edge s of it (subtitle timing is loose; the audio set the range).
    A cue that began before the range is dropped when the next one starts within edge s (the line before's tail)."""
    out = [list(c) for c in clip]
    if len(out) > 1 and out[0][0] == 0 and out[1][0] <= edge:
        out = out[1:]
    for x in range(len(out) - 1):
        if 0 < out[x + 1][0] - out[x][1] < gap:
            out[x][1] = out[x + 1][0]
    if out and 0 < out[0][0] <= edge:
        out[0][0] = 0.0
    if out and 0 < length - out[-1][1] <= edge + 0.3:
        out[-1][1] = length
    return [tuple(c) for c in out]


def caption_check(cues, words, tol=CAPTION_TOL):
    """Lines of cues [(start, end, text)] whose words differ from whisper's words [(start, end, word)] (same clock) by
    more than tol: [(start, end, line, words heard during it, differing words)]."""
    sub = [(k, t) for k, c in enumerate(cues) for t in norm(clean(c[2])).split()]
    heard = [(n, t) for n, w in enumerate(words) for t in norm(w[2]).split()]
    mid = [(w[0] + w[1]) / 2 for w in words]
    near = lambda k, n: cues[k][0] - CAPTION_SLACK <= mid[n] <= cues[k][1] + CAPTION_SLACK
    sm = difflib.SequenceMatcher(None, [t for _, t in sub], [t for _, t in heard], autojunk=False)
    owner, hits = {}, [0] * len(cues)
    for blk in sm.get_matching_blocks():
        for d in range(blk.size):
            k, x = sub[blk.a + d][0], blk.b + d
            if near(k, heard[x][0]):
                owner[x] = k; hits[k] += 1
    for x, (n, _) in enumerate(heard):
        if x not in owner:
            owner[x] = next((k for k, c in enumerate(cues) if c[0] <= mid[n] <= c[1]), None)
    out = []
    for k, (a, b, text) in enumerate(cues):
        mine = [x for x in range(len(heard)) if owner[x] == k]
        diff = max(sum(kk == k for kk, _ in sub), len(mine)) - hits[k]
        if diff > tol:
            said = " ".join(w[2] for n, w in enumerate(words) if a <= mid[n] <= b)      # heard during the line
            out.append((a, b, clean(text).replace(" / ", " "), said or "(nothing)", diff))
    return out


def words_to_cues(words, length, maxc=84):
    """[(start, end, word)] -> [(start, end, text)]: a cue closes at a pause >= LINK_SUB_GAP s, at maxc characters, at
    LINK_SUB_MAX s, or at a sentence end once it holds ~30 characters. Each cue shows from 0.1 s before its first word
    to LINK_SUB_HOLD s after its last (>= LINK_SUB_MIN s), never into the next cue or past the clip."""
    groups, cur = [], []
    for wd in words:
        if cur:
            text = " ".join(x[2] for x in cur + [wd])
            if (wd[0] - cur[-1][1] >= LINK_SUB_GAP or len(text) > maxc or wd[1] - cur[0][0] > LINK_SUB_MAX
                    or (re.search(r"[.?!…]['\")\]]*$", cur[-1][2]) and len(" ".join(x[2] for x in cur)) >= 30)):
                groups.append(cur); cur = []
        cur.append(wd)
    if cur:
        groups.append(cur)
    cues = []
    for n, g in enumerate(groups):
        a = max(0.0, g[0][0] - 0.1, cues[-1][1] if cues else 0.0)
        nxt = groups[n + 1][0][0] - 0.1 if n + 1 < len(groups) else length
        b = min(max(g[-1][1] + LINK_SUB_HOLD, a + LINK_SUB_MIN), nxt - 0.02, length)
        if b - a >= 0.2:
            cues.append((round(a, 3), round(b, 3), " ".join(x[2] for x in g)))
    return cues


def pick_sub_lang(tracks):
    """The English track key: en / en-US / en-GB / en-CA, else any en-*."""
    keys = [k for k in tracks if re.match(r"en($|[-_])", k, re.I) and "live_chat" not in k]
    pref = ("en", "en-us", "en-gb", "en-ca")
    return min(keys, key=lambda k: (pref.index(k.lower()) if k.lower() in pref else len(pref), k), default=None)


def parse_fixes(specs):
    """--fix-caption 'old text=>new text' -> [(spec, regex, new)]: case-sensitive, whole words, any whitespace (a cue's
    line break) between the words."""
    out = []
    for spec in specs or []:
        old, sep, new = spec.partition("=>")
        if not sep or not old.split():
            raise ClipError(f"--fix-caption wants 'old text=>new text', got {spec!r}")
        out.append((spec, re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, old.split())) + r"(?!\w)"), new.strip()))
    return out


def fix_text(text, fixes, hit):
    """text with every fix applied; adds the spec of each fix that changed something to hit."""
    for spec, rx, new in fixes:
        text, n = rx.subn(lambda _: new, text)
        if n:
            hit.add(spec)
    return text


def transcript_cues(d):
    """The player transcript of a clip as cues [(start, end, text)] in clip time (end = next line)."""
    seg = [x for x in d.get("segments") or [] if x.get("text")]
    dur = float(d.get("duration") or (seg[-1]["t"] + 5 if seg else 0))
    return [(float(x["t"]), float(seg[n + 1]["t"]) if n + 1 < len(seg) else dur, x["text"]) for n, x in enumerate(seg)]
