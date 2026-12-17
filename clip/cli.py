import argparse
import sys
from clip.core.rules import GIF_CAP, MP4_CAP
from clip.errors import ClipError
from clip.publish import flow
from clip import settings
from clip.commands import gif_of as gif_command
from clip.commands import library
from clip.commands import link as link_command
from clip.commands import maintenance
from clip.commands import resub
from clip.publish import service


def dispatch():
    description = ("Cut a subtitled movie under /media or a video link. --quote makes a paired MP4 and GIF.\n"
                   f"Open {settings.GALLERY} for the gallery.")
    ap = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", nargs="?", help="a video link (link mode)")
    g = ap.add_argument_group("library source (instead of a link)")
    g.add_argument("--movie", help="search file names by title and year")
    g.add_argument("--file", help=f"a file under the library ({settings.MEDIA}/... or a relative path)")
    ap.add_argument("--slug"); ap.add_argument("--start", action="append"); ap.add_argument("--end", action="append"); ap.add_argument("--title")
    ap.add_argument("--no-wait", action="store_true", help="skip local transcription")
    ap.add_argument("--no-publish", action="store_true", help="cut only; leave the result in work/<slug>/")
    g = ap.add_argument_group("library only")
    g.add_argument("--find", metavar="QUOTE", help="search the English subtitles; print matches with 2 cues of context")
    g.add_argument("--preview", action="store_true", help="frame strip + shot changes around the range; no cut")
    g.add_argument("--snap", action="store_true", help="move --start/--end onto nearby shot changes")
    ap.add_argument("--subs", action="store_true", help="MP4 subtitles are burned in by default; --subs makes missing "
                    "ones an error (link mode: also for a video over 10 min)")
    ap.add_argument("--no-subs", action="store_true", help="no burned-in subtitles in the MP4, no captions on the GIF")
    g.add_argument("--sub-track", type=int, help="embedded subtitle stream index to use (see ffprobe)")
    g.add_argument("--audio-track", type=int, help="audio stream index to use (default: English, else default)")
    g.add_argument("--max-length", type=float, help=f"length cap in seconds (default {MP4_CAP:.0f} MP4, {GIF_CAP:.0f} GIF)")
    g.add_argument("--gif", action="store_true", help="also make a captioned GIF, published as <slug>-gif")
    g.add_argument("--gif-only", action="store_true", help="make just the GIF, published as <slug>")
    g.add_argument("--gif-width", type=int, default=480, help="GIF width to start from (default 480)")
    g.add_argument("--gif-fps", type=int, default=10, help="GIF frame rate (default 10)")
    g.add_argument("--gif-max-mb", type=float, default=3.0,
                   help="size target: step down width, then fps, until the GIF fits (default 3; 0 = no limit)")
    g.add_argument("--replace", action="store_true", help="--gif-only: replace an existing GIF; --montage: back up and "
                   "replace an existing video plus GIF (same slugs and links)")
    g.add_argument("--montage", action="store_true", help="join repeated start/end pairs or quotes in story order; always MP4 plus best-moment GIF")
    g.add_argument("--gif-segment", type=int, default=1, help="montage: 1-based segment for the GIF (story order)")
    g.add_argument("--quote", action="append", help="one step: find this line, cut a natural clip around it and a GIF of it, publish "
                   "both paired (with --gif-of: the line to GIF)")
    g.add_argument("--match", action="append", type=int, metavar="N", help="--quote: use match N when the line occurs several times")
    g.add_argument("--accept-captions", action="store_true", help="--quote: publish although the CAPTION CHECK found "
                   "subtitle lines that differ from what whisper heard")
    g.add_argument("--dry-run", action="store_true", help="--quote/--gif-of: print the ranges (and a frame strip); no cut")
    g.add_argument("--gif-start", help="--quote: GIF range start (default: the quote's first line)")
    g.add_argument("--gif-end", help="--quote: GIF range end (default: just after the quote's last line)")
    g.add_argument("--gif-of", metavar="CLIP", help="make a GIF of the key line of this published clip (as <clip>-gif, "
                   "paired); --start/--end are in clip time")
    g.add_argument("--clip", metavar="SLUG", help="link the GIF to this published video clip (its gallery card links the "
                   "player page); with --slug <gif> and no source: link an existing GIF ('none' unlinks)")
    ap.add_argument("--resub", nargs="+", metavar="SLUG", help="burn subtitles in place and keep the original in /data")
    ap.add_argument("--fix-caption", action="append", metavar="'OLD=>NEW'", help="--resub: correct a caption line "
                    "(whole words, case-sensitive; repeatable) in the burned subtitles and the player transcript")
    ap.add_argument("--lite", nargs="+", metavar="SLUG", help="(re)make the GIF gallery's offline copy pub/v/lite/<slug>.mp4 "
                    "from the published MP4 (after a hand re-cut); 'all' = every clip whose copy is missing or older")
    ap.add_argument("--sizes", action="store_true", help="(re)write the GIF gallery's file sizes, display sizes and "
                    "lengths of every GIF and clip from the files on disk")
    ap.add_argument("--discard-pending", metavar="ID", help="discard only an interrupted publication's retry record")
    a = ap.parse_args()
    if a.discard_pending is not None:
        if sys.argv[1:] not in (["--discard-pending", a.discard_pending], ["--discard-pending=" + a.discard_pending]):
            ap.error("use --discard-pending ID by itself")
        flow.discard(settings.WORK, a.discard_pending)
        return True
    pending = flow.journal(settings.WORK, settings.profile, sys.argv[1:])
    if not (a.no_publish or a.dry_run or a.preview or a.find) and pending.is_file():
        job, stage = flow.resume(pending)
        print(f"resuming publication at {stage}", flush=True)
        return service.finish(job, stage)
    for name in ("start", "end", "quote", "match"):
        values = getattr(a, name) or []
        setattr(a, "matches" if name == "match" else name + "s", values)
        if not a.montage and len(values) > 1:
            ap.error("repeated ranges/quotes require --montage")
        setattr(a, name, values[0] if values else None)
    if a.montage and (a.url or a.gif_of or a.resub or a.gif_only or a.clip or a.lite or a.sizes):
        ap.error("--montage needs one library source and makes both MP4 and GIF")

    if a.fix_caption and not a.resub:
        ap.error("--fix-caption works with --resub <slug>")
    if a.resub:
        if any((a.url, a.movie, a.file)):
            ap.error("--resub takes its source from the published clip: give no URL/--movie/--file")
        return resub.resub_cmd(a.resub, a)
    if a.sizes:
        return maintenance.sizes_cmd()
    if a.lite:
        if any((a.url, a.movie, a.file)):
            ap.error("--lite reads the published MP4: give no URL/--movie/--file")
        return maintenance.lite_cmd(a.lite)
    if a.gif_of:
        if any((a.url, a.movie, a.file)):
            ap.error("--gif-of takes its source from the clip: give no URL/--movie/--file")
        return gif_command.gif_of_clip(a)
    if a.clip and a.slug and not any((a.url, a.movie, a.file)):
        return maintenance.link_clip(a.slug.strip().lower(), a.clip.strip().lower())
    if len([x for x in (a.url, a.movie, a.file) if x]) != 1:
        ap.error("give exactly one source: a URL, --movie or --file")
    if a.url:
        bad = [f for f in ("find", "preview", "snap", "gif", "gif_only", "replace", "clip", "quote", "match", "dry_run",
                           "gif_start", "gif_end", "sub_track", "audio_track", "accept_captions")
               if getattr(a, f)]
        if bad:
            ap.error(f"--{bad[0].replace('_', '-')} works in library mode only")
        if not a.slug:
            ap.error("--slug is required")
        ok = link_command.link_mode(a)
    else:
        ok = library.library_mode(a)
    return ok


def main():
    try:
        ok = dispatch()
    except ClipError as error:
        raise SystemExit(str(error) or error.code) from None
    raise SystemExit(0 if ok else 1)
