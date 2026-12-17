"""Defaults shared by all profiles."""
SUB_STYLE = "FontName=DejaVu Sans,Bold=1,FontSize=20,Outline=2,Shadow=0,MarginV=12"

# Burned-in subtitles use the GIF style
# (white DejaVu Sans Bold, black outline, bottom centre). libass sizes an SRT in a 288-line script space, so SUB_STYLE
# scales with the frame height: on 16:9 the text is 6.9 % of the height (75 px at 1080p, ~46 characters a line). A
# narrow frame (portrait 9:16, square) caps it at 5.2 % of the width instead (37 px on 720x1280, ~35 characters a
# line), with the outline and the margin scaled the same, so 2-line cues stay 2-3 lines on a phone. libass wraps long
# lines on its own.
SUB_H, SUB_W = 20 / 288, 0.052

ENG = {"en", "eng"}

TEXT = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}

IMAGE = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}

VIDEO_EXT = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".wmv", ".webm", ".mpg")

MP4_CAP, GIF_CAP = 600.0, 15.0

GIF_PUBLIC_FIELDS = ("slug", "title", "movie", "quote", "link", "gif", "thumb", "date", "created", "gif_file")

CLIP_FIELDS = ("slug", "link", "url", "length", "subs", "v", "full", "lite")   # a GIF's "clip": the MP4 of the same scene

# (player page), all public; subs = true when the MP4 has burned-in subtitles (the gallery's caption maker then adds none
# of its own); v = the version of the file the gallery saves (clip_version): a saved copy whose v differs is re-saved on
# the app's next online open (2026-12-01: a re-cut reached phones only after the hourly HEAD check).
# gif_file, clip.full, clip.lite = media_info() of the GIF, the full MP4 and the light copy: {bytes, w, h, s}. The
# gallery shows what each action sends and what a save costs.
TAIL_FLASH = 0.5      # MP4 subtitles: a line that starts this close to the clip's end (and runs past it) is not shown

LEAD_TAIL = 0.6        # a cue that started before the range and ends within this many seconds after its start is dropped

# End on the punchline. Leave room for an immediate reaction in the gap.
SETUP_GAP, BUTTON_GAP, LEAD_IN, HOLD = 2.0, 2.5, 0.5, 0.5

# Sentence edges: the clip never opens or closes
# inside a sentence. When the first setup line continues the line before it (that line has no . ? ! … -- at its end,
# or this one starts lowercase, with "..." or with a conjunction), the start walks back to the sentence start, up to
# SENTENCE_MAX s before the quote; out of reach, it moves forward to the first sentence start before the quote. The
# end does the same forward, up to SENTENCE_END_MAX s past the quote.
SENTENCE_MAX, SENTENCE_END_MAX = 20.0, 12.0

# subtitle edges are not speech edges, and back-to-back cues (gaps of 0.05-0.2 s) leave the tail of the line before
# audible. Walk back to a pause before the first sentence when possible. At the end, stay inside the
# gap even when it is short. Leave PAUSE_MARGIN s or half the gap, whichever is less. Last, check the
# dialogue level (centre channel of 5.1/7.1, else a mono mix) in 20 ms frames over AUDIO_WIN s each side of the edge,
# inside the gap; the edge moves to the frame within AUDIO_DB dB of the quietest that is nearest the subtitle edge.
PAUSE_MIN, PAUSE_MARGIN, AUDIO_WIN, AUDIO_DB = 0.6, 0.3, 0.6, 3.0

CONJ = {"and", "but", "or", "nor", "so", "yet", "because", "cause", "cos", "then", "than", "plus", "which", "whereas"}

GIF_LEAD, GIF_HOLD = 0.25, 0.5          # the GIF: just the quote's line(s), this much before and after

# GIF encoding: denoise before the palette
# (hqdn3d after scaling, before the captions, so they stay sharp), 10 fps, 128 colours, bayer dither scale 5. Over the
# size target, step down width then fps (GIF_LADDER) until it fits. gifsicle --lossy was tried and dropped: it smears
# dark scenes and speckles flat dark areas for 10-40 %, and its lossless -O3 saves only ~3 %.
GIF_DENOISE = "hqdn3d=4:3:6:4.5"

GIF_PALETTE = ("split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
               "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")

GIF_LADDER = ((432, None), (400, None), (400, 8), (360, 8), (320, 8))   # (width, fps; None = --gif-fps) below the start

ALIGN_PAD, FRAME, REPEAT_GAP, WORD_LEAD = 20.0, 0.032, 3.0, 0.4

NO_SPEECH, ONSET_DB, QUIET_VAD, QUIET_DB, RUN_MIN = 0.5, 10.0, 0.9, 8.0, 0.15

# Caption check (2026-12-11): a subtitle file can be wrong for this cut (another edition's timing, another language
# under an English tag, a mistranscribed line). --quote already has whisper's words for the clip window, so each line
# that will be burned in is compared with the words heard during it: one in-order alignment of all the lines' tokens
# against all heard tokens (difflib), a match counting only when the word is heard within CAPTION_SLACK s of its line
# (whisper's word times are off by up to 0.4 s, subtitle times by about as much). A heard word that matched nothing
# belongs to the line it is heard in. A line differs by max(its words, its heard words) - matches; over CAPTION_TOL
# the publish stops until --accept-captions.
CAPTION_TOL, CAPTION_SLACK = 3, 1.0

LITE_BOX = (1280, 720)            # long side x short side: 1280x720 landscape, 720x1280 portrait; never upscaled

LITE_ENC = ("-c:v", "libx264", "-preset", "slow", "-crf", "25", "-maxrate", "1800k", "-bufsize", "3600k",
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000")

LINK_SUB_GAP, LINK_SUB_MAX, LINK_SUB_HOLD, LINK_SUB_MIN = 0.8, 6.0, 0.5, 1.0

WHISPER_PAD = (5.0, 2.0)                # whisper context before / after a link clip (s), when the source has it
