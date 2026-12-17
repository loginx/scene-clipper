import re
from clip.core.rules import BUTTON_GAP
from clip.core.srt import clean
from clip.core.text import norm
from clip.errors import ClipError


def match_quote(cues, quote):
    """[(first cue, last cue)] holding the quote (case/punctuation-insensitive), and whether they are close matches."""
    want = norm(quote)
    if not want:
        raise ClipError("the quote needs words")
    parts, owner = [], []
    for i, (_, _, raw) in enumerate(cues):
        n = norm(clean(raw)) + " "
        parts.append(n); owner += [i] * len(n)
    joined = "".join(parts)
    hits, pos = [], joined.find(want)
    while pos >= 0:
        hits.append((owner[pos], owner[pos + len(want) - 1])); pos = joined.find(want, pos + 1)
    close = False
    if not hits:                                   # no exact text: cues (or cue pairs) holding most of the words
        words = set(want.split()); need = max(1, -(-len(words) * 4 // 5))
        for i in range(len(cues)):
            for j in (i, i + 1):
                if j < len(cues) and len(words & set(" ".join(parts[i:j + 1]).split())) >= need:
                    if not hits or hits[-1][1] < i:
                        hits.append((i, j))
                    break
        close = bool(hits)
    merged = []                                    # the line repeated back-to-back (greeters, chants): one hit
    for h in dict.fromkeys(hits):
        if merged and h[0] <= merged[-1][1] + 1 and cues[h[0]][0] - cues[merged[-1][1]][1] <= BUTTON_GAP:
            merged[-1] = (merged[-1][0], max(merged[-1][1], h[1]))
        else:
            merged.append(h)
    return merged, close


def validate_slug(slug):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,38}", slug):
        raise ClipError(f"slug {slug!r} must be 2-39 chars of a-z, 0-9, '-' (it is also the /w/<slug> path)")


def quote_slug(quote):
    words = norm(quote).split()
    slug = ""
    for w in words:
        if len(slug) + len(w) + 1 > 30:
            break
        slug = f"{slug}-{w}" if slug else w
    return slug or "clip"
