"""Offline tests for the command line, renderer and local catalog."""
import contextlib
from clip import cli
from clip import settings
from clip.core import captions as caption_rules
from clip.core import ffgraph as filters
from clip.core import layout
from clip.core import quote as quote_rules
from clip.core import rules
from clip.core import srt as srt_text
from clip.core import streams as stream_rules
from clip.io import aligner
from clip.io import media
from clip.publish import gallery
from clip.publish import service
from clip.render import encode
from clip.render import lite as lite_render
from clip.sources import subtitles
import urllib.request
import time
import subprocess
import io
import json
from validate_records import validate
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from clip.errors import ClipError
from unittest.mock import patch


def load(path):
    return json.loads(Path(path).read_text())


class Scenes(unittest.TestCase):
    def test_subtitles(self):
        srt = "\ufeff1\r\n00:00:01,2 --> 00:00:02,34\r\n<i>Hello</i>\r\n"
        self.assertEqual(srt_text.parse_srt(srt), [(1.2, 2.34, "<i>Hello</i>")])
        self.assertEqual(srt_text.clean("<i>Hello</i>"), "Hello")
        cues = [(0, 1.59, "old"), (1, 2, "keep"), (3.51, 5, "new")]
        self.assertEqual(caption_rules.slice_cues(cues, 1, 4, tail=rules.TAIL_FLASH), [(0, 1, "keep")])
        self.assertEqual(caption_rules.words_to_cues([(0, .4, "Hi."), (2, 2.5, "Bye.")], 3),
                         [(0, 1, "Hi."), (1.9, 2.98, "Bye.")])

    def test_repeats_over_gif_cap(self):
        words = [(t, t + 1, "Again.") for t in range(1, 21, 3)]
        al = dict(words=words, a0=0, a1=30, db=[], vad=[], cached=True, model="fixture")
        with patch.object(aligner, "align_audio", return_value=al):
            result = aligner.audio_edges("", [dict(codec_type="audio", index=1)],
                                    SimpleNamespace(quote="again", audio_track=None), words[:1], 0, 0, 0, 0, 30)
        self.assertGreaterEqual(result[1], 20)
        self.assertEqual(result[4], (.75, 14.5))
        self.assertIn("dropped the repeat", " ".join(map(str, result[5])))


class Offline(unittest.TestCase):
    def setUp(self):
        enter = self.enterContext
        self.root = Path(enter(tempfile.TemporaryDirectory()))
        self.pub = self.root / "v"
        self.pub.mkdir()
        self.work = self.root / "work"
        self.work.mkdir()
        self.video = dict(codec_type="video", index=0, width=1920, height=1080)
        self.commands = []
        self.gif_size = 10
        self.renamed = []
        rename_file = os.replace

        def rename(src, dst):
            self.renamed.append(Path(dst))
            rename_file(src, dst)

        enter(patch.object(os, "replace", rename))
        enter(patch.object(sys.modules["__main__"], "__spec__", None))
        enter(contextlib.redirect_stdout(io.StringIO()))
        enter(patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")))
        enter(patch.object(subprocess, "run", side_effect=AssertionError("subprocess")))
        from dataclasses import replace
        profile = replace(settings.profile, work=str(self.work), pub=str(self.pub), state=str(self.root / "state.json"),
                          gif_index=str(self.root / "private.json"), backup=str(self.root / "backup-"))
        enter(patch.multiple(settings, profile=profile, WORK=profile.work, PUB=profile.pub, LITE=str(self.pub / "lite"),
                             STATE=profile.state, GIF_INDEX=profile.gif_index, GIF_PUB=str(self.root / "gifs")))
        enter(patch.object(media, "run", self.run_tool))
        enter(patch.object(time, "strftime", return_value="2026-01-01T00:00:00Z"))

    def run_tool(self, *args, **kwargs):
        stdout = ""
        if args[0] == "cp":
            src, dst = map(Path, args[1:])
            if dst.parent == self.pub and src.suffix == ".mp4":
                self.assertIn(src.name, load(settings.STATE))
            shutil.copyfile(src, dst)

        elif args[0] == "ffprobe":
            track = dict(codec_type="subtitle", index=1, codec_name="subrip")
            duration = "900" if args[-1].startswith(settings.MEDIA) else "3"
            stdout = json.dumps(dict(streams=[self.video, track], format=dict(duration=duration, size="9")))
        elif args[0] == "ffmpeg":
            self.commands.append(args[1:])
            dest = Path(kwargs.get("cwd") or ".", args[-1])
            with dest.open("wb") as out:
                out.truncate(self.gif_size if dest.suffix == ".gif" else 9)
            os.utime(dest, (100, 100))
        else:
            self.fail(args)
        return SimpleNamespace(stdout=stdout, stderr="", returncode=0)

    def cli(self, *args):
        err = io.StringIO()
        with patch.object(sys, "argv", ["share-clip.py", *args]), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                cli.main()
        return caught.exception.code, err.getvalue()


class CommandLine(Offline):
    def test_montage_dry_run(self):
        from clip.render import preview

        cues = [(2, 3, "Rain."), (10, 11, "Sunshine.")]
        scene = dict(probe=dict(streams=[self.video, dict(codec_type="audio", index=1)],
                                format=dict(duration=30)),
                     alignment=dict(words=cues, a0=0, a1=30, db=[], vad=[], cached=True, model="fixture"),
                     cuts=[], cues=cues)
        output = io.StringIO()
        with (patch.object(media, "probe_src", return_value=scene["probe"]),
              patch.object(aligner, "align_audio", return_value=scene["alignment"]),
              patch.object(subtitles, "sub_source", return_value=("text", 1, "fixture")),
              patch.object(subtitles, "load_cues", return_value=scene["cues"]),
              patch.object(preview, "shot_changes", return_value=scene["cuts"]),
              patch.object(preview, "preview", lambda *args: args[-1] + ".png"),
              contextlib.redirect_stdout(output)):
            code, err = self.cli("--file", "movie.mp4", "--montage", "--quote", "Rain",
                                 "--quote", "Sunshine", "--dry-run")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("montage: 2 segments", output.getvalue())
        self.assertLess(output.getvalue().index("Rain."), output.getvalue().index("Sunshine."))
        self.assertEqual(list(self.pub.iterdir()), [])

    def test_errors(self):
        cases = {
            "--quote a --quote b": "repeated ranges/quotes require --montage",
            "--montage url": "--montage needs one library source and makes both MP4 and GIF",
            "--fix-caption a": "--fix-caption works with --resub <slug>",
            "--movie a --resub b": "--resub takes its source from the published clip: give no URL/--movie/--file",
            "--movie a --lite b": "--lite reads the published MP4: give no URL/--movie/--file",
            "--movie a --gif-of b": "--gif-of takes its source from the clip: give no URL/--movie/--file",
            "--file a --movie b": "give exactly one source: a URL, --movie or --file",
            "url": "--slug is required",
        }
        for flag in "find preview snap gif gif-only replace clip quote match dry-run gif-start gif-end sub-track audio-track accept-captions".split():
            value = " 1" if flag in "find clip quote match gif-start gif-end sub-track audio-track".split() else ""
            cases[f"url --{flag}{value}"] = f"--{flag} works in library mode only"
        for args, message in cases.items():
            with self.subTest(args=args):
                code, err = self.cli(*args.split())
                self.assertEqual(code, 2)
                self.assertEqual(err.splitlines()[-1], "share-clip.py: error: " + message)

    def test_limits(self):
        args = "--file sample.mp4 --start 0 --end".split()
        for seconds, flags, reason in [(601, [], "the cap is 600 s"), (15.1, ["--gif"], "capped at 15 s"),
                                       (600, [], "--slug is required"), (15, ["--gif"], "--slug is required")]:
            self.assertIn(reason, self.cli(*args, str(seconds), *flags)[0])

    def test_slugs(self):
        for slug in ["ab", "0-9", "x" * 39]:
            service.check_slug(slug)
        for slug in ["a", "-a", "Wrong", "ab/c", "x" * 40, "café"]:
            with self.assertRaises(ClipError):
                service.check_slug(slug)
        self.assertEqual(quote_rules.quote_slug("Café, voilà! 東京"), "café-voilà-東京")
        for n in range(36, 40):
            code, _ = self.cli("--file", "sample.mp4", "--start", "0", "--end", "1", "--gif", "--slug", "x"*n)
            self.assertIn("x"*n + "-gif", code)

    def test_replace_requires_gallery_gif_only(self):
        Path(settings.GIF_INDEX).write_text('{"gifs":[{"slug":"sample"}]}')
        with self.assertRaises(ClipError):
            service.check_slug("sample", True)
        (self.pub / "sample.gif").touch()
        service.check_slug("sample", True)
        (self.pub / "sample.json").touch()
        with self.assertRaises(ClipError):
            service.check_slug("sample", True)


class Rendering(Offline):
    def renders(self):
        results = {}
        for w, h in [(1920, 1080), (1080, 1920), (1080, 1080)]:
            self.video.update(width=w, height=h)
            for transfer in ["bt709", "smpte2084", "arib-std-b67"]:
                self.video.update(color_transfer=transfer)
                hdr = stream_rules.hdr_kind(self.video)
                args = ("movie", self.video, hdr)
                subs = ("srt", "/out/sample.srt")
                self.commands.clear()
                encode.encode_mp4(*args, {"index": 1}, subs, 2, 5, str(self.work), "sample.mp4")
                encode.encode_gif(*args, subs, 2, 5, str(self.work), "sample.gif", 480, 12, 8)
                lite_render.make_lite("sample", str(self.work / "sample.mp4"))
                results[f"{w}x{h}-{transfer}"] = dict(commands=list(self.commands), chars=layout.cue_chars(w, h),
                                                     overlay=filters.video_graph(self.video, 0, w, h, hdr, ("image", 3)))
        return results

    def test_render_commands(self):
        for case, result in self.renders().items():
            with self.subTest(case=case):
                mp4, gif, lite = result["commands"]
                self.assertIn("libx264", mp4)
                self.assertIn("libx264", lite)
                self.assertIn("palettegen", " ".join(gif))
                self.assertIn("subtitles=", " ".join(mp4))
                self.assertEqual("tonemap" in " ".join(mp4), not case.endswith("bt709"))
                self.assertIn("overlay", str(result["overlay"]))
                self.assertGreater(result["chars"], 0)

    def test_ladder(self):
        for width, fps, mb, expected in [
            (480, 12, 8.01, "480x270@12 432x244@12 400x224@12 400x224@8 360x202@8 320x180@8"),
            (432, 8, 8.01, "432x244@8 400x224@8 360x202@8 320x180@8"),
            (400, 10, 8.01, "400x224@10 360x202@8 320x180@8"),
            (360, 6, 8.01, "360x202@6"), (320, 8, 8.01, "320x180@8"),
            (480, 12, 16, "480x270@12 360x202@8 320x180@8"),
            (480, 12, 8, "480x270@12")]:
            with self.subTest(width=width, fps=fps, mb=mb):
                self.gif_size = int(mb * 1e6)
                self.commands.clear()
                encode.encode_gif("movie", self.video, None, None, 0, 2, str(self.work),
                              "sample.gif", width, fps, 8)
                steps = []
                for command in self.commands:
                    graph = command[command.index("-filter_complex") + 1]
                    rate, scale = graph.split(",")[:2]
                    steps.append(scale[6:].split(":flags")[0].replace(":", "x") + "@" + rate.split("=")[1])
                self.assertEqual(" ".join(steps), expected)


class Publication(Offline):
    def published(self):
        with patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]):
            code, _ = self.cli("--file", "movie.mp4", "--start", "2", "--end", "5", "--slug", "sample",
                               "--gif", "--no-wait", "--sub-track", "1")
            self.assertEqual(code, 0)
        return dict(page=load(self.pub / "sample.json"), state=load(settings.STATE), private=load(settings.GIF_INDEX),
                    public=load(self.root / "gifs/gifs.json"),
                    files=sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()))

    def test_state_is_visible_before_any_paired_file(self):
        self.published()
        state = self.renamed.index(Path(settings.STATE))
        for name in ("sample.mp4", "sample.json", "sample-gif.gif"):
            with self.subTest(name=name):
                self.assertLess(state, self.renamed.index(self.pub / name))

    def test_publish_and_replace(self):
        first = self.published()
        validate("player", first["page"])
        validate("gallery", first["public"])
        card, = first["public"]["gifs"]
        self.assertEqual(card["clip"]["url"], settings.WATCH + "sample")
        self.assertEqual(card["gif"], settings.FILES + "sample-gif.gif")
        for path in (settings.STATE, settings.GIF_INDEX, self.pub / "sample.json", self.pub / "sample-gif.gif",
                     self.root / "gifs/gifs.json", self.pub / "lite/sample.mp4"):
            self.assertIn(Path(path), self.renamed)
        self.assertEqual(set(first["public"]["gifs"][0]),
                         set("slug title movie quote link gif thumb date created gif_file clip".split()))
        (self.pub / "lite/sample.mp4").write_bytes(b"new")
        gallery.stamp_clip("sample")
        self.assertEqual(load(settings.GIF_INDEX)["gifs"][0]["clip"]["lite"]["bytes"], 3)
        with patch.object(time, "strftime", return_value="later"), patch.object(
                subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]):
            code, _ = self.cli("--gif-of", "sample", "--replace", "--start", "0", "--end", "3", "--sub-track", "1")
            self.assertEqual(code, 0)
        new = load(settings.GIF_INDEX)["gifs"][0]
        old = first["private"]["gifs"][0]
        self.assertEqual(new["updated"], "later")
        for key in "date created slug quote movie range start_s end_s source gif link title".split():
            self.assertEqual(new[key], old[key])

    def test_montage(self):
        lib = dict(source="movie", start_s=1, end_s=20,
                   segments=[dict(start_s=1, end_s=4), dict(start_s=17, end_s=20)])
        transcript = [dict(t=0, end=2, text="First."), dict(t=3, end=5, text="Last.")]
        (self.work / "sample.mp4").write_bytes(b"video")
        service.publish_video("sample", str(self.work), "sample.mp4", "Montage", "from movie", True,
                         lib, 6, transcript=transcript)
        validate("player", load(self.pub / "sample.json"))
        self.assertEqual(load(self.pub / "sample.json")["segments"], transcript)
        self.assertEqual(load(settings.STATE)["sample.mp4"]["transcript"], "done")
        self.assertEqual(gallery.clip_info("sample")[1], lib)
        self.assertIsNone(gallery.find_clip("movie", 5, 10))
        self.assertEqual(gallery.find_clip("movie", 16, 19)["slug"], "sample")
        self.assertIn("00:00:03.000 --> 00:00:05.000\nLast.", (self.pub / "sample.vtt").read_text())

    def test_overlap_and_legacy_notes(self):
        self.published()
        state = load(settings.STATE)
        state["long.mp4"] = dict(slug="long", lib=dict(source="movie.mp4", start_s=3, end_s=10))
        Path(settings.STATE).write_text(json.dumps(state))
        (self.pub / "long.mp4").touch()
        page = self.pub / "long.json"
        page.write_text('{"source":"library (clip 1:57-2:00)"}')
        self.assertEqual(gallery.find_clip("movie.mp4", 1, 4)["slug"], "sample")
        self.assertEqual(gallery.find_clip("movie.mp4", 3, 9)["slug"], "long")
        Path(settings.STATE).write_text("{}")
        self.assertEqual(gallery.clip_info("long")[1], dict(start_s=117, end_s=120))
        page.write_text('{"source":"https://example.org/movie"}')
        self.assertEqual(gallery.clip_info("long")[1], {})
