# scene-clipper

Turn a line of dialogue into a subtitled MP4 and a GIF.
The tool finds the line in the subtitles and uses the audio to pick the cut.
One command makes both files and starts a local player and gallery.

<p>
  <img src="docs/images/few-word.gif" width="32%" alt="Kevin from The Office says, “So me think, why waste time say lot word when few word do trick?”">
  <img src="docs/images/les-incompetents.gif" width="32%" alt="Linnie from Home Alone says, “You're what the French call les incompetents.”">
  <img src="docs/images/blame-canada.gif" width="32%" alt="Sheila Broflovski points at a Blame Canada sign at a South Park PTA meeting and says, “No! Blame Canada!”">
</p>

The screenshots and GIFs show short excerpts from *The Office (US)*,
*Home Alone* and *South Park: Bigger, Longer & Uncut*.
All rights remain with their owners.

## Requirements

Use Docker with Compose v2 or later and Linux containers.
The build and first run need internet access.
Whisper runs on the CPU. Its models use about 2 GB of disk space.
Allow more space for the image, your media and the output.

## Quick start with Sintel

Start in the `scene-clipper` directory. In a POSIX shell, run

```sh
mkdir -p media data/pub models
export CLIP_USER="$(id -u):$(id -g)"
docker compose build clip
```

Download [Sintel by the Blender Foundation](https://download.blender.org/durian/movies/Sintel.2010.720p.mkv.zip)
([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).
Extract `Sintel.2010.720p.mkv` into `media/`.

```sh
docker compose run --rm clip --file Sintel.2010.720p.mkv \
  --quote "This blade has a dark past" --slug dark-past
```

Open the [player](http://127.0.0.1:8080/w/dark-past) or the
[gallery](http://127.0.0.1:8080/gifs/).
Find the MP4 and GIF in `data/pub/v/`.
Run `docker compose down` to stop the server.
Run `docker compose up -d web` to start it again.

## Play and share clips

In the player, search the transcript. Select a timestamp to play that line.

![The player highlights the current line in the transcript as Kevin says “when few word do trick?” in The Office.](docs/images/player.webp)

In the gallery, search by title or quote. Select a preview to play the video.

![Gallery cards for South Park, Home Alone and The Office show a quote, clip length and Share button.](docs/images/gallery.webp)

Select **Share** on a card to download the MP4 or GIF, add a caption, or copy a link.
The links work on this computer. To share with someone else, send the file.

<p>
  <img src="docs/images/share.webp" width="68%" alt="A search for “incompetents” finds Home Alone. The desktop Share menu offers downloads, captions, links, the player and offline storage.">
  <img src="docs/images/share-phone.webp" width="30%" alt="On a phone, the Share menu opens at the bottom of the gallery for Kevin’s “few word” clip.">
</p>

## Clip your own media

Put your video in `media/` or set `CLIP_MEDIA` to an absolute directory.
The tool mounts it read-only. Use a new slug for each clip.
For quote search, use embedded English text subtitles or a matching
file such as `Home.Alone.1990.en.srt` next to `Home.Alone.1990.mkv`.

In *Home Alone*, the line “les incompetents” comes up twice.
This example cuts the first one. Check the times for your edition.

```sh
docker compose run --rm clip --file Home.Alone.1990.mkv --find "les incompetents"
docker compose run --rm clip --file Home.Alone.1990.mkv \
  --start 4:26.45 --end 4:29.98 --slug les-incompetents --gif
docker compose run --rm clip --help
```

Add `--dry-run` to a quote command to preview the timing before cutting.
Use `--match 2` to choose the second match.
Use `--no-publish` to keep the render in `data/work/` only.
Repeat an interrupted command to resume it. Keep `data/` and `models/` between runs.

## Use it with an AI agent

The [Scene Clipper skill](skills/scene-clipper/SKILL.md) helps an agent turn a
scene description into a subtitle search. The agent checks the cut before
it makes the clip and GIF.

Run the commands for your agent from the repository root.

For [Claude Code](https://code.claude.com/docs/en/skills), install the skill for your account.

```sh
mkdir -p ~/.claude/skills
ln -s "$PWD/skills/scene-clipper" ~/.claude/skills/scene-clipper
```

For [Codex](https://developers.openai.com/codex/skills/), install it in this repository.

```sh
mkdir -p .agents/skills
ln -s ../../skills/scene-clipper .agents/skills/scene-clipper
```

Start a session in this repository and try this request.

> In The Office (US), season 8, episode 2, find the part where Kevin explains why he uses fewer words. Make a short clip and a GIF.

## Limits

- Quote search cannot read image subtitles. Default limits are 10 minutes per MP4 and 15 seconds per GIF.
- Whisper can mishear words. Check the player transcript against the video.
  Use `--no-wait` to skip the transcript. Quote timing still uses Whisper.
- The server reads only `data/pub/` and the bundled player assets.
  It listens on loopback and has no login. Links work on this computer.
  To use another port, set both `CLIP_PORT=8081` and
  `CLIP_ORIGIN=http://127.0.0.1:8081` in your shell before creating clips.
  Gallery cards store absolute links.

## Tests and licenses

Run `docker compose build --no-cache` to rebuild and run the offline tests.
They use synthetic dialogue. The full videos and models are separate downloads.

Only clip media you have the right to use.

The code uses the [MIT license](LICENSE).
The bundled [mp4-muxer](player/gifs-mp4-muxer.js) uses the same license
and is copyright 2023 Vanilagy.
The [caption fonts](player/gifs-font-LICENSE.txt) use the SIL Open Font License 1.1.
