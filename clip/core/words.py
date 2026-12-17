from clip.model import Reason
import difflib
import re
from clip.core.rules import (
    FRAME, GIF_CAP, GIF_HOLD, GIF_LEAD, HOLD, NO_SPEECH, ONSET_DB, PAUSE_MIN, QUIET_DB, QUIET_VAD,
    REPEAT_GAP, RUN_MIN, SENTENCE_END_MAX, SENTENCE_MAX, WORD_LEAD
)
from clip.core.srt import clean, spoken
from clip.core.text import hms, norm


def tok_eq(a, b):
    return a == b or (len(a) >= 4 and len(b) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def local_align(eq, used):
    """Best local alignment of a token list (rows of eq) against the words' tokens (columns; used ones are barred):
    match +2, mismatch or gap -1. Returns (score, first col, last matched col, matches, first row, last row) or None."""
    zero, best = (0, -1, -1, 0, -1, -1), None
    prev = [zero] * (len(used) + 1)
    for i in range(1, len(eq) + 1):
        cur = [zero] * (len(used) + 1)
        for j in range(1, len(used) + 1):
            if used[j - 1]:
                continue
            d, u, l = prev[j - 1], prev[j], cur[j - 1]
            c = [zero]
            if eq[i - 1][j - 1]:
                c.append((d[0] + 2, d[1], j - 1, d[3] + 1, d[4], i - 1) if d[0] > 0 else (2, j - 1, j - 1, 1, i - 1, i - 1))
            elif d[0] > 1:
                c.append((d[0] - 1,) + d[1:])
            if u[0] > 1:
                c.append((u[0] - 1,) + u[1:])
            if l[0] > 1:
                c.append((l[0] - 1,) + l[1:])
            cur[j] = max(c, key=lambda x: x[0])
            if cur[j][0] and (best is None or cur[j][0] > best[0]):
                best = cur[j]
        prev = cur
    return best


class Words:
    """The aligned words of a window, their tokens, and the quiet runs between them."""

    def __init__(self, al):
        self.al, self.w = al, al["words"]
        self.toks, self.own = [], []
        for n, (_, _, w) in enumerate(self.w):
            for t in norm(w).split():
                self.toks.append(t); self.own.append(n)
        db, vad = al["db"], al["vad"]
        m = min(len(db), len(vad))
        self.floor = sorted(db[:m])[m * 15 // 100] if m else -90.0
        q = [vad[f] < NO_SPEECH or vad[f] < QUIET_VAD and db[f] <= self.floor + QUIET_DB for f in range(m)]
        self.runs, f = [], 0
        while f < m:
            g = f
            while g < m and q[g]:
                g += 1
            e = g
            while e > f and db[e - 1] >= self.floor + ONSET_DB:      # the onset the VAD has not caught up with yet
                e -= 1
            if (e - f) * FRAME >= RUN_MIN:
                self.runs.append((round(al["a0"] + f * FRAME, 3), round(al["a0"] + e * FRAME, 3)))
            f = max(g, f + 1)

    def find(self, T, lo, hi, cover=0.6):
        """Where the token list T is said (fuzzy, in order), starting between lo and hi s: [(first word, last word,
        matched share, first T index matched, last T index matched)] in time order, not overlapping."""
        idx = [j for j in range(len(self.toks)) if lo <= self.w[self.own[j]][0] <= hi + 2 + 0.6 * len(T)]
        if not T or not idx:
            return []
        eq = [[tok_eq(t, self.toks[j]) for j in idx] for t in T]
        used, out = [False] * len(idx), []
        for _ in range(60):
            b = local_align(eq, used)
            if not b or b[3] < min(2, len(T)) or b[3] / len(T) < cover:
                break
            for x in range(b[1], b[2] + 1):
                used[x] = True
            w0, w1 = self.own[idx[b[1]]], self.own[idx[b[2]]]
            if lo <= self.w[w0][0] <= hi:
                out.append((w0, w1, b[3] / len(T), b[4], b[5]))
        return sorted(out)

    def line(self, raw, t, first=True):
        """The first (or last) word of a subtitle line said near t (the cue's start, or its end)."""
        T = norm(" ".join(spoken(raw))).split()
        T = T[:6] if first else T[-6:]
        occ = self.find(T, t - 3.0 - (0 if first else 0.5 * len(T)), t + 2.5)
        if not occ:
            return None
        if first:
            w0, _, _, i0, _ = min(occ, key=lambda o: abs(self.w[o[0]][0] - t))
            while i0 > 0 and w0 > 0 and self.w[w0][0] - self.w[w0 - 1][1] < 0.3:   # whisper missed the first word(s)
                w0 -= 1; i0 -= 1
            return w0
        _, w1, _, _, i1 = min(occ, key=lambda o: abs(self.w[o[1]][1] - t))
        while i1 < len(T) - 1 and w1 + 1 < len(self.w) and self.w[w1 + 1][0] - self.w[w1][1] < 0.3:
            w1 += 1; i1 += 1
        return w1

    def ends(self, w):
        return bool(re.search(r"[.?!…][\"'”’)]*$", self.w[w][2]))

    def sentence_start(self, w, floor):
        while (w > 0 and not self.ends(w - 1) and self.w[w][0] - self.w[w - 1][1] < 1.0
               and self.w[w - 1][0] >= floor):
            w -= 1
        return w

    def sentence_end(self, w, ceil):
        while (w + 1 < len(self.w) and not self.ends(w) and self.w[w + 1][0] - self.w[w][1] < 1.0
               and self.w[w + 1][1] <= ceil):
            w += 1
        return w

    def before(self, w):
        """The quiet run before word w (ending near w's start, after the word before; nearest and longest), or None."""
        s, pe = self.w[w][0], self.w[w - 1][1] if w else self.al["a0"]
        hi = max(s + 0.4, min(self.w[w][1] - 0.1, s + 1.0))   # whisper's start can be early by most of a long word
        c = [r for r in self.runs if s - 0.8 <= r[1] <= hi and r[1] > pe - 0.1]
        return min(c, key=lambda r: abs(r[1] - s) - min(r[1] - r[0], 1.0) / 2) if c else None

    def after(self, w):
        """The quiet run after word w (starting near w's end, before the next word; nearest and longest), or None."""
        e, ns = self.w[w][1], self.w[w + 1][0] if w + 1 < len(self.w) else self.al["a1"]
        lo = min(e - 0.4, max(self.w[w][0] + 0.1, e - 1.0))   # and its end late
        c = [r for r in self.runs if lo <= r[0] <= e + 0.8 and r[0] < ns + 0.1]
        return min(c, key=lambda r: abs(r[0] - e) - min(r[1] - r[0], 1.0) / 2) if c else None

    def quietest(self, lo, hi):
        """The quietest 100 ms (3 frames) between lo and hi s: its centre, or None."""
        a0, db = self.al["a0"], self.al["db"]
        fs = [f for f in range(1, len(db) - 1) if lo <= a0 + (f + 0.5) * FRAME <= hi]
        return round(a0 + (min(fs, key=lambda f: sum(db[f - 1:f + 2])) + 0.5) * FRAME, 3) if fs else None

    def tight(self, run, word, before=True):
        """A run too short to hide the speech on its other side (a word within PAUSE_MIN s there)."""
        if run and run[1] - run[0] >= PAUSE_MIN / 2:
            return False
        if before:
            return word > 0 and self.w[word][0] - self.w[word - 1][1] < PAUSE_MIN
        return word + 1 < len(self.w) and self.w[word + 1][0] - self.w[word][1] < PAUSE_MIN

    def text(self, w0, w1, n=50):
        t = " ".join(x[2] for x in self.w[w0:w1 + 1])
        return t if len(t) <= n else t[:n - 3] + "..."

    def bursts(self, a, b):
        """Lines of the words said between a and b, split at gaps >= 0.3 s, with their times."""
        out, cur = [], []
        for x in self.w:
            if x[1] < a or x[0] > b:
                continue
            if cur and x[0] - cur[-1][1] >= 0.3:
                out.append(cur); cur = []
            cur.append(x)
        return [f"{hms(c[0][0])}-{hms(c[-1][1])}  " + " ".join(f"{x[2]}" for x in c) for c in out + [cur] if c]


def cut_before(run, lead):
    """A start inside a quiet run: lead s before the speech onset (the run's end), at most half the run, and >= 0.3 s
    after the speech before when the run is long enough."""
    n = run[1] - run[0]
    return round(run[1] - min(lead, max(n / 2, n - 0.3)), 3)


def cut_after(run, hold):
    n = run[1] - run[0]
    return round(run[0] + min(hold, max(n / 2, n - 0.3)), 3)


def aligned_edges(al, a0, a1, quote, cues, i, j, k, n):
    W = Words(al)
    if not W.w:
        raise RuntimeError("whisper heard no words")
    why = [Reason("both", "alignment", f"audio: whisper {al['model']} + Silero VAD on the dialogue channel {hms(a0)}-{hms(a1)}: {len(W.w)} words, "
           f"{len(W.runs)} quiet runs (noise floor {W.floor:.0f} dB; "
           + ("cached" if al.get("cached") else f"{al['seconds']:.0f} s") + ")")]
    q0, q1 = cues[i][0], cues[j][1]

    # the quote in the words, and every back-to-back repeat of it
    T = norm(quote).split()
    occ = W.find(T, a0, a1)
    hit = [x for x, o in enumerate(occ) if q0 - 1.5 <= W.w[o[0]][0] <= q1 + 1.0]
    chain = None
    if hit:
        f, l = hit[0], hit[-1]
        near = lambda x, y: (W.w[occ[y][0]][0] - W.w[occ[x][1]][1] <= REPEAT_GAP
                             and occ[y][0] - occ[x][1] - 1 <= max(6, len(T)))
        while f > 0 and near(f - 1, f):
            f -= 1
        while l + 1 < len(occ) and near(l, l + 1):
            l += 1
        chain = (f, l)
        subs_n = sum(norm(clean(cues[c][2])).count(" ".join(T)) for c in range(i, j + 1)) or j - i + 1
        reps = l - f + 1
        why.append(Reason("both", "repeats", f"quote heard {reps} time(s)" + (" back-to-back" if reps > 1 else "")
                   + (f" (the subtitles show {subs_n})" if reps != subs_n else "") + ": "
                   + ", ".join(hms(W.w[o[0]][0]) for o in occ[f:l + 1])))
    else:
        why.append(Reason("both", "repeats", f"quote: not found in the words near {hms(q0)} (whisper heard it otherwise); no repeat check"))

    def span(c0, c1, f=None, l=None):
        """First and last word of lines c0..c1 (and of repeats f..l of the quote, whole sentences)."""
        s, e = W.line(cues[c0][2], cues[c0][0], True), W.line(cues[c1][2], cues[c1][1], False)
        if f is not None:
            cs = W.sentence_start(occ[f][0], q0 - SENTENCE_MAX)
            ce = W.sentence_end(occ[l][1], q1 + SENTENCE_END_MAX)
            s, e = (cs if s is None else min(s, cs)), (ce if e is None else max(e, ce))
        if s is None or e is None or s > e:
            raise RuntimeError("the " + ("first" if s is None else "last") + " line is not in the words")
        return s, e

    ws, we = span(k, n, *(chain or (None, None)))
    notes = []
    rs, re_ = W.before(ws), W.after(we)
    if W.tight(rs, ws):                            # too tight: the speech before is audible; walk back
        for x in range(ws - 1, -1, -1):
            if W.w[x][0] < q0 - SENTENCE_MAX:
                break
            r = W.before(x)
            if (x == 0 or W.ends(x - 1)) and not W.tight(r, x):
                notes.append(Reason("start", "pause", f"start moved back to a pause: {W.text(x, x + 5, 40)!r} at {hms(W.w[x][0])} (before "
                             f"{W.w[ws][2]!r}: " + (f"only {rs[1] - rs[0]:.2f} s quiet" if rs else "no quiet run") + ")"))
                ws, rs = x, r
                break
        else:
            notes.append(Reason("start", "pause", f"start: no pause >= {PAUSE_MIN / 2:g} s at a sentence start within {SENTENCE_MAX:g} s; "
                         f"cut in the tightest gap before {W.w[ws][2]!r}"))
    # A short gap after the punchline is still the end. Do not walk into another sentence.
    if W.tight(re_, we, before=False):
        re_ = None
        notes.append(Reason("end", "punchline", f"end: tight gap after {W.w[we][2]!r}, keep the punchline"))

    def edges(s, e, rs, re_, lead, hold):
        if rs:
            st = cut_before(rs, lead)
            sw = (f"start {hms(st)}: {rs[1] - st:.2f} s before the speech onset at {hms(rs[1])} ({W.w[s][2]!r}, whisper "
                  f"{hms(W.w[s][0])}), in a {rs[1] - rs[0]:.2f} s quiet gap from {hms(rs[0])}")
        else:                                      # no quiet run: the quietest point of the word gap
            pe = W.w[s - 1][1] if s else a0
            st = W.quietest(min(pe, W.w[s][0] - 0.1), W.w[s][0] + 0.1) or W.w[s][0] - min(lead, max(0.0, W.w[s][0] - pe) / 2)
            sw = f"start {hms(st)}: no quiet run before {W.w[s][2]!r} ({hms(W.w[s][0])}); the quietest point of the word gap"
            rs = (min(pe, st), max(st, W.w[s][0]))
        if re_:
            en = cut_after(re_, hold)
            ew = (f"end {hms(en)}: {en - re_[0]:.2f} s after the speech ends at {hms(re_[0])} ({W.w[e][2]!r}, whisper "
                  f"{hms(W.w[e][1])}), in a {re_[1] - re_[0]:.2f} s quiet gap to {hms(re_[1])}")
        else:
            ne = W.w[e + 1][0] if e + 1 < len(W.w) else a1
            if 0 < ne - W.w[e][1] < PAUSE_MIN / 2:
                en = round((W.w[e][1] + ne) / 2, 3)
            else:
                en = W.quietest(W.w[e][1] - 0.1, max(ne, W.w[e][1] + 0.1) + 0.1) or W.w[e][1] + min(hold, max(0.0, ne - W.w[e][1]) / 2)
            ew = f"end {hms(en)}: no quiet run after {W.w[e][2]!r} ({hms(W.w[e][1])}); cut inside the word gap"
            re_ = (min(en, W.w[e][1]), max(ne, en))
        return st, en, [Reason("start", "speech", sw), Reason("end", "speech", ew)], (rs[0], re_[1], rs[1], re_[0])

    cs, ce, ew, bounds = edges(ws, we, rs, re_, WORD_LEAD, HOLD)
    why += notes + ew + [Reason("both", "words", f"first words: {W.text(ws, ws + 7)!r}; last words: {W.text(max(ws, we - 7), we)!r}")]

    # GIF: the quote's line(s) and every repeat, word-accurate, under the GIF cap (drop repeats from the end)
    gw = []
    gl = chain[1] if chain else None
    while True:
        gs_w, ge_w = span(i, j, *((chain[0], gl) if chain else (None, None)))
        gs, ge, gwhy, _ = edges(gs_w, ge_w, W.before(gs_w), W.after(ge_w), GIF_LEAD, GIF_HOLD)
        if ge - gs <= GIF_CAP or not chain or gl <= max(hit[-1], chain[0]):
            break
        gw.append(Reason("end", "cap", f"dropped the repeat at {hms(W.w[occ[gl][0]][0])}: the GIF would be {ge - gs:.1f} s (cap {GIF_CAP:g} s)"))
        gl -= 1
    gw = [Reason("both", "words", f"words {W.text(gs_w, ge_w, 70)!r}")] + gwhy + gw
    return cs, ce, why, bounds, (gs, ge), gw, W
