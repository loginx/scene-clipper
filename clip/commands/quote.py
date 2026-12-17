from clip.core.captions import caption_check, cover_cues, slice_cues
from clip.core.edges import natural_edges, quietest, quote_edges, snap
from clip.core.quote import match_quote, quote_slug
from clip.core.rules import AUDIO_WIN, CAPTION_TOL, GIF_CAP, GIF_HOLD, GIF_LEAD, MP4_CAP
from clip.core.srt import clean
from clip.core.streams import pick_audio
from clip.core.text import hms, norm, secs
from clip.errors import ClipError
from clip.model import Cut, EdgePlan, Reason, Segment
from clip import settings
from clip.commands import cut as cut_command
from clip.io import aligner
from clip.publish import service
from clip.render import preview as previews
from clip.sources import subtitles


def find_quote(cues, quote, ctx=2):
    hits, close = match_quote(cues, quote)
    if not hits:
        print(f"no subtitle line matches {quote!r}. Try fewer or other words."); return hits
    print(f"{len(hits)} {'close match(es) (not exact)' if close else 'match(es)'} for {quote!r}:")
    for k, (i, j) in enumerate(hits[:20], 1):
        print(f"\n[{k}] {hms(cues[i][0])} --> {hms(cues[j][1])}")
        for n in range(max(0, i - ctx), min(len(cues), j + ctx + 1)):
            a, b, raw = cues[n]
            print(f"  {'>>' if i <= n <= j else '  '} {hms(a)} - {hms(b)}  {clean(raw)}")
        lo, hi, why, _, _ = natural_edges(cues, i, j)
        print(f"     natural cut (setup, button, sentence and pause edges; no shot snap or audio check): --start {hms(lo)} --end {hms(hi)}")
        for w in why[3:]:
            print(f"       {w}")
    if len(hits) > 20:
        print(f"\n... and {len(hits) - 20} more; use more words.")
    return hits


def pick_hit(cues, quote, match):
    """The one match of the quote, or exit: none, or several without --match N (they are listed)."""
    hits, close = match_quote(cues, quote)
    if not hits:
        raise ClipError(f"no line matches {quote!r}. Try fewer or other words (--find shows close matches).")
    if match:
        if not 1 <= match <= len(hits):
            raise ClipError(f"--match {match}: there are {len(hits)} match(es)")
        return hits[match - 1]
    if len(hits) > 1:
        find_quote(cues, quote)
        raise ClipError(f"\n{len(hits)} matches for {quote!r}: pick one with --match N (or use more words)")
    if close:
        print(f"note: no exact match for {quote!r}; using the close match", flush=True)
    return hits[0]


def quote_mode(a, path, streams, length, v, hdr, auto_title):
    """--quote: find the line, pick natural edges for the clip and tight ones for the GIF, snap the clip to shot
    changes, then (unless --dry-run) cut and publish both, paired."""
    if a.clip or a.gif or a.gif_only or a.replace:
        raise ClipError("--quote makes the MP4 and the GIF and pairs them: drop --clip/--gif/--gif-only/--replace")
    src = subtitles.sub_source(path, streams, a.sub_track, image_ok=False)
    if not src:
        raise ClipError("no English text subtitles for this file (image-only PGS can't be searched). Add a matching .en.srt file.")
    print(f"subtitles: {src[2]}", flush=True)
    cues = subtitles.load_cues(path, src)
    i, j = pick_hit(cues, a.quote, a.match)
    print(f"quote: {hms(cues[i][0])} --> {hms(cues[j][1])}  " + " | ".join(clean(c[2]) for c in cues[i:j + 1])[:200],
          flush=True)

    au = W = None
    if a.start or a.end:                           # clip range override (either edge)
        auto_s, auto_e, _, _, _ = natural_edges(cues, i, j)
        cs, ce = secs(a.start) if a.start else auto_s, secs(a.end) if a.end else auto_e
        why = [Reason("both", "override", "clip range: from --start/--end")]
    else:
        cs, ce, why, (prev_end, next_start, first_start, last_end), (k, n) = natural_edges(cues, i, j)
        try:                                       # the audio sets the cut times (subtitles picked the lines)
            au = aligner.audio_edges(path, streams, a, cues, i, j, k, n, length)
        except (RuntimeError, ValueError, KeyError, OSError) as e:
            why.append(Reason("both", "fallback", f"AUDIO ALIGNMENT FAILED ({e}): the edges come from the subtitles + the RMS check"))
        if au:
            cs, ce, awhy, (prev_end, next_start, first_start, last_end), _, _, W = au
            why += awhy
    cuts = previews.shot_changes(path, v["index"], cs - 3, min(ce + 3, length or ce + 3))
    if not (a.start or a.end):
        ns, ne = snap(cs, ce, cuts)
        kept = []
        if ns < prev_end or ns > first_start:      # a shot change in the line before, or past the first line's start
            kept.append(f"start kept at {hms(cs)} (shot change at {hms(ns)} is "
                        + ("in the line before" if ns < prev_end else "past the first line's start") + ")")
            ns = cs
        if ne > next_start or ne < last_end:       # a shot change past the next line or inside the last one
            kept.append(f"end kept at {hms(ce)} (shot change at {hms(ne + 0.05)} is "
                        + ("past the next line" if ne > next_start else "inside the last line") + ")")
            ne = ce
        moved = [f"{k} {hms(x)} -> {hms(y)}" for k, x, y in (("start", cs, ns), ("end", ce, ne)) if x != y] + kept
        why.append(Reason("both", "snap", "snap (shot changes): " + (", ".join(moved) if moved else "nothing near the edges")))
        # audio check (subtitle edges only): an edge the snap left alone moves to the quietest point near it, inside
        # the subtitle gap
        audio = pick_audio(streams, a.audio_track)
        edges = [(nm, t, max(lo, t - AUDIO_WIN), min(hi, t + AUDIO_WIN)) for nm, t, x, lo, hi in
                 (("start", ns, cs, prev_end, first_start - 0.02), ("end", ne, ce, last_end + 0.02, next_start))
                 if t == x and not au]
        edges = [e for e in edges if e[3] - e[2] >= 0.1]
        lv = aligner.dialogue_levels(path, audio, [(max(0.0, e[2] - 0.06), e[3] + 0.06) for e in edges]) \
            if audio and edges else None
        notes = []
        for n, (nm, t, lo, hi) in enumerate(edges):
            q = quietest(lv[n], max(0.0, lo - 0.06), t, lo, hi) if lv else None
            if not q:
                notes.append(f"{nm}: no reading"); continue
            nt, db0, db1, floor = q
            if nt == t:
                notes.append(f"{nm} {hms(t)} kept, quiet ({db0:.0f} dB; quietest within {AUDIO_WIN:g} s {floor:.0f} dB)")
            else:
                notes.append(f"{nm} {hms(t)} -> {hms(nt)} ({db0:.0f} dB -> {db1:.0f} dB; quietest {floor:.0f} dB)")
                ns, ne = (nt, ne) if nm == "start" else (ns, nt)
        if not au:
            why.append(Reason("both", "rms", "audio (dialogue level, inside the gap): " + ("; ".join(notes) if notes else
                       "skipped (edges on shot changes, or no gap)" if audio else "no audio stream")))
        cs, ce = ns, ne
    q0, q1 = au[4] if au else quote_edges(cues, i, j)
    gwhy = au[5] if au else [Reason("both", "subtitles", f"the quote's line(s) from the subtitles, {GIF_LEAD:g} s before, up to {GIF_HOLD:g} s after")]
    gs, ge = secs(a.gif_start) if a.gif_start else q0, secs(a.gif_end) if a.gif_end else q1
    if a.gif_start or a.gif_end:
        gwhy = [Reason("both", "override", "from --gif-start/--gif-end")] + gwhy
    if length:
        ce, ge = min(ce, length), min(ge, length)
    if not (0 <= cs < ce and 0 <= gs < ge):
        raise ClipError(f"bad range: clip {hms(cs)}-{hms(ce)}, GIF {hms(gs)}-{hms(ge)}")

    selected = [c for c in cues if c[1] > cs and c[0] < ce]
    issues = tuple(caption_check(selected, W.w)) if W and not a.no_subs else ()
    plan = EdgePlan(Cut(path, (Segment(cs, ce),)), Cut(path, (Segment(gs, ge),)),
                    tuple(why), tuple(gwhy), tuple(cuts), issues)
    show_plan(plan, cues, W)
    stop = not a.no_subs and not check_captions(selected, W, a.accept_captions, plan.caption_issues)
    if a.dry_run:
        strip = previews.preview(path, v, hdr, cs, ce, plan.shots, norm(auto_title).replace(" ", "-")[:40] or "clip")
        print(f"frame strip of the clip (start, 25/50/75 %, end, end+1s): {strip}\n(--dry-run: nothing cut or published)")
        return True

    if stop:
        raise ClipError("CAPTION CHECK: not published. Look at the lines above; publish with --accept-captions if the "
                 "subtitles are right.")
    if ce - cs > (a.max_length or MP4_CAP):
        raise ClipError(f"clip is {ce - cs:.0f} s; the cap is {a.max_length or MP4_CAP:.0f} s")
    if ge - gs > GIF_CAP:
        raise ClipError(f"the quote's GIF range is {ge - gs:.1f} s; GIFs are capped at {GIF_CAP:.0f} s. Give a shorter one with "
                 "--gif-start/--gif-end.")
    slug = (a.slug or quote_slug(a.quote)).strip().lower()
    gif_slug = f"{slug}-gif"
    for x in (slug, gif_slug):
        service.check_slug(x)
    title = a.title or f"{auto_title}: {a.quote.strip()}"
    return cut_command.cut_and_publish(a, path, streams, v, hdr, auto_title, title, slug, plan.clip.segments[0], plan.gif.segments[0], gif_slug)


def show_plan(plan, cues, W):
    cs, ce = plan.clip.segments[0]
    gs, ge = plan.gif.segments[0]
    print(f"clip: {hms(cs)} -> {hms(ce)} ({ce - cs:.2f} s)")
    for w in plan.reasons:
        print(f"  {w}")
    if W:
        print("  words heard (whisper times; lines split at gaps >= 0.3 s):")
        for b in W.bursts(cs - 2, ce + 2):
            print(f"    {b}")
    print(f"GIF:  {hms(gs)} -> {hms(ge)} ({ge - gs:.2f} s)")
    for w in plan.gif_reasons:
        print(f"  {w}")
    print("  captions (subtitles, stretched over short gaps to cover the range):")
    for c in cover_cues(slice_cues(cues, gs, ge), ge - gs):   # printed in movie time
        print(f"    {hms(c[0] + gs)}-{hms(c[1] + gs)}  {clean(c[2])}")


def check_captions(cues, W, accept, issues=None):
    """Print the caption check of the lines to burn (movie time) against the aligned words; False = stop the publish."""
    if not W:
        print("caption check: skipped (no whisper words: --start/--end, or the audio alignment failed)")
        return True
    bad = caption_check(cues, W.w) if issues is None else issues
    if not bad:
        print(f"caption check: the {len(cues)} line(s) to burn in match what whisper heard (each within "
              f"{CAPTION_TOL} words)")
        return True
    print(f"CAPTION CHECK: {len(bad)} of {len(cues)} line(s) to burn in differ from what whisper heard by more than "
          f"{CAPTION_TOL} words:")
    for x, y, line, said, n in bad:
        print(f"  {hms(x)}-{hms(y)} ({n} words differ)\n    subtitles: {line}\n    whisper:   {said}")
    print("  " + ("--accept-captions: burned in as they are" if accept else
                  "the publish stops here: if the subtitles are right (whisper misheard), add --accept-captions; if "
                  "not, fetch others, or cut with --no-subs"))
    return accept
