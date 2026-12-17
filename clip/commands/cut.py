import os
from clip.core.streams import lang, pick_audio, stitle
from clip.core.text import hms
from clip.errors import ClipError
from clip.publish.flow import Publication, Video
from clip import settings
from clip.io import media
from clip.publish import gallery
from clip.publish import service
from clip.render import encode
from clip.sources import subtitles


def cut_and_publish(a, path, streams, v, hdr, auto_title, title, slug, mp4, gif, gif_slug):
    """Library: encode and publish the GIF (range gif, as gif_slug) and/or the MP4 (range mp4, as slug), each with
    captions sliced to its own range; the MP4 links the GIF to itself once published (pair_gifs)."""
    audio = pick_audio(streams, a.audio_track)
    # subtitles are on by default for the MP4 too; --no-subs turns both off. Sources and
    # their order: lib_sources / lib_subs. Without any, the MP4 goes out without them (with a note) unless --subs asked
    # for them; the GIF stops.
    burn_gif, burn_mp4 = bool(gif) and not a.no_subs, bool(mp4) and not a.no_subs
    span = (min(r[0] for r in (mp4, gif) if r), max(r[1] for r in (mp4, gif) if r))
    text_src, image_src = subtitles.lib_sources(path, streams, a.sub_track, span, image=burn_gif or burn_mp4)
    work = f"{settings.WORK}/{slug}"; os.makedirs(work, exist_ok=True)

    def captions(rng, name, burn, cover=False):
        """(subtitle input for video_graph or None, the quote in range) for one range."""
        result = subtitles.lib_subs(path, audio, text_src, image_src, rng, work, name, gif=cover, burn=burn)
        subs, how = result.track, result.label
        if burn:
            print(f"subtitles ({name}): {how}", flush=True)
            if not subs and (cover or a.subs):
                raise ClipError("no English subtitles for this range (no English text or image track, whisper heard nothing). "
                         f"Add a matching .en.srt file, or pass --no-subs.")
            if not subs:
                print("NOTE: the MP4 has no subtitles. Fetch English ones, then re-cut it with --resub.",
                      flush=True)
        return result

    if audio and mp4:
        print(f"audio: #{audio['index']} {audio.get('codec_name')} {lang(audio) or '?'} {audio.get('channels')} ch "
              f"{stitle(audio)}".rstrip() + " -> stereo AAC", flush=True)
    video, entry, links = None, None, []
    if gif:
        start, end = gif
        gout = f"{gif_slug}.gif"
        caption = captions(gif, gif_slug, burn_gif, cover=True)
        subs, quote = caption.track, caption.quote
        encode.encode_gif(path, v, hdr, subs, start, end, work, gout, a.gif_width, a.gif_fps, a.gif_max_mb)
        if a.no_publish:
            print(f"not published (--no-publish): {work}/{gout}")
        else:
            entry = {"slug": gif_slug, "title": title, "movie": auto_title, "quote": quote, "range": f"{hms(start)}-{hms(end)}",
                     "start_s": round(start, 3), "end_s": round(end, 3), "source": path[len(settings.MEDIA) + 1:]}
            # the video of the same scene: --clip, else (re-encode) the one it had, else a published clip cut from the
            # same file with an overlapping range. A run that also makes the MP4 links it once that is published.
            clip = None
            if a.clip:
                clip = gallery.clip_info(a.clip)[0] if a.clip != "none" else None
            elif not mp4:
                old = next((g for g in gallery.gif_index()["gifs"] if g.get("slug") == gif_slug), {}) if a.replace else {}
                clip = old.get("clip") or gallery.find_clip(entry["source"], start, end)
            if clip:
                entry["clip"] = clip
            links.append(settings.gif_link(gif_slug))
    if mp4:
        start, end = mp4
        out = f"{slug}.mp4"
        caption = captions(mp4, slug, burn_mp4)
        subs = caption.track
        if a.no_subs:
            print("subtitles (MP4): none (--no-subs)", flush=True)
        encode.encode_mp4(path, v, hdr, audio, subs, start, end, work, out)
        p2 = media.probe(work, out)
        print(f"clip: {float(p2['format']['duration']):.2f} s, {int(p2['format']['size']) / 1e6:.1f} MB", flush=True)
        if a.no_publish:
            print(f"not published (--no-publish): {work}/{out}")
        else:
            note = f"library: {title} (clip {hms(start)}-{hms(end)})"
            lib_rng = {"source": path[len(settings.MEDIA) + 1:], "start_s": round(start, 3), "end_s": round(end, 3)}
            video = Video(slug, out, title, note, a.no_wait, lib_rng, float(p2["format"]["duration"]), caption.origin)
            links.insert(0, settings.video_link(slug))
    ok = True if a.no_publish else service.finish(Publication(work, video, entry, a.replace))
    if links:
        print("\n" + "\n".join(links) + (f"\ngallery: {settings.GALLERY}" if gif and not a.no_publish
                                          else ""))
    return ok
