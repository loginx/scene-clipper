---
name: scene-clipper
description: Turn a remembered line or scene description into a subtitled MP4 and GIF with Scene Clipper. Use for local movie clips, quote searches and montages from one video.
---

# Scene Clipper

Only clip media the user has the right to use. If rights are unclear, ask first.

## Find the line

Follow the README setup in the checkout. Match the title and year in
`media/` or `CLIP_MEDIA`. Resolve ambiguous editions with the user.
Pass the relative path to `--file`. Replace the example filename with yours.

Interpret the request yourself. Scene Clipper searches English subtitle text.
Whisper times the speech. Start with distinctive words.

```sh
docker compose run --rm clip --file The.Office.US.S08E02.mkv --find "few word do trick"
```

Read the nearby lines. Try shorter phrases if needed. If English text
subtitles are missing, ask for a matching `.en.srt` file. Use the exact
line with `--quote`. For repeated lines, use `--match N` to select a result
from a search for that same phrase.

## Check the cut

Choose a short, unused slug with lowercase words separated by hyphens.
Check both the slug and its `-gif` companion in `data/pub/v/`.

```sh
docker compose run --rm clip --file The.Office.US.S08E02.mkv \
  --quote "So me think, why waste time say lot word when few word do trick?" \
  --slug few-word --dry-run
```

Compare the words heard with the captions and times. Inspect the printed
frame strip in `data/work/.preview/`. Compare the last frame with `end+1s`
to spot an unwanted scene change. Keep whole sentences and requested repeats.
Keep only essential setup. End on the punchline or its immediate reaction.

If alignment or captions fail, check the audio and subtitles. For a GIF
over 15 seconds, set `--gif-start` and `--gif-end` in movie time.
Preview again after changes.

## Join several moments

For “every time they sing Blame Canada,” search for “Blame Canada”
and check each result against the audio. Select at least two distinct
moments from one file. Avoid overlaps.

This example joins two lines from Kevin’s explanation in *The Office*.

```sh
docker compose run --rm clip --file The.Office.US.S08E02.mkv --montage \
  --quote "Me mechanic not speak English" \
  --quote "So me think, why waste time say lot word when few word do trick?" \
  --gif-segment 2 --slug kevin-montage --dry-run
```

If you use `--match`, give one number per quote. Alternatively, repeat
`--start` and `--end` pairs to select subtitle lines. Speech determines the
final cuts. Check every strip. Segments play in story order.
`--gif-segment` selects one moment for the GIF, counting from 1.

## Render and recover

Remove `--dry-run` to make the MP4 and GIF. Check playback and captions.
Return the printed local player and GIF links. For private renders,
use `--no-publish` and return the paths under `data/work/`.

If publication stops, keep `data/` and repeat the exact command to resume.
Only if the user abandons that attempt, use the reported ID with
`docker compose run --rm clip --discard-pending ID`.
This archives the retry record and leaves the media in place.
