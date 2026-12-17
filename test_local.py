"""Check the local adapters with no network, media tools, or model downloads."""
from unittest import TestCase
from unittest.mock import patch

from clip import settings
from clip.config import Profile, ROOT
from clip.io.runner import MediaRunner
from clip.publish import service
from clip.publish.flow import Publication, Video
from test_clip import Offline, load
from validate_records import validate


class LocalMedia(TestCase):
    def test_translate_only_media_paths(self):
        runner = MediaRunner(lambda *args, **options: (args, options["cwd"]))
        command, cwd = runner.run("ffmpeg", "-i", "/in/film.mkv", "-vf",
            "subtitles=/out/x.srt:fontsdir=/fonts:force_style='A'", "/out/x.mp4",
            "https://example.org/out/test", "/media/in/film.mkv",
            mounts=["/data/v:/in:ro", "/data/work:/out", "/font:/fonts:ro"], cwd="/out")
        self.assertEqual(cwd, "/data/work")
        self.assertEqual(command, ("ffmpeg", "-i", "/data/v/film.mkv", "-vf",
            "subtitles=/data/work/x.srt:fontsdir=/font:force_style='A'", "/data/work/x.mp4",
            "https://example.org/out/test", "/media/in/film.mkv"))


class LocalTranscript(Offline):
    def test_direct_publication(self):
        profile = Profile.load(ROOT / "profiles/default.toml")
        video = Video("sample", "sample.mp4", "Movie", "source", False, length=3)
        (self.work / video.out).write_bytes(b"video")
        job = Publication(str(self.work), video)
        with (patch.multiple(settings, profile=profile, WATCH=profile.watch, FILES=profile.files),
              patch("clip.sources.link.whisper_cues", return_value=([(0, 1.5, "Hello")], "whisper"))):
            service.publish_files(job)
            service.publish_transcript(job)
        page = load(self.pub / "sample.json")
        validate("player", page)
        self.assertEqual(page["segments"], [dict(t=0, end=1.5, text="Hello")])
        self.assertIn("00:00:01.500\nHello", (self.pub / "sample.vtt").read_text())
        row = load(settings.STATE)[video.out]
        self.assertEqual(row["short"], profile.watch + video.slug)
        self.assertEqual(row["transcript"], "done")


class Web(TestCase):
    def test_only_public_routes(self):
        from web import asset, PLAYER, PUBLIC
        for name in ("play.html", "play.css", "play.js", "gifs.html", "gifs-caption.js",
                     "gifs-mp4-muxer.js", "gifs-app.webmanifest", "gifs-sw.js"):
            self.assertTrue((PLAYER / name).is_file(), name)
        self.assertEqual(asset("/w/sample"), PLAYER / "play.html")
        self.assertEqual(asset("/gifs/sw.js"), PLAYER / "gifs-sw.js")
        self.assertEqual(asset("/v/lite/sample.mp4"), PUBLIC / "v/lite/sample.mp4")
        for path in ("/state.json", "/v/", "/v/../state.json", "/v/.sample.mp4.tmp", "/gifs/../state.json"):
            self.assertIsNone(asset(path))

    def test_single_ranges(self):
        from web import byte_range
        self.assertEqual(byte_range("bytes=1-4", 10), (1, 4))
        self.assertEqual(byte_range("bytes=3-", 10), (3, 9))
        self.assertEqual(byte_range("bytes=-3", 10), (7, 9))
        self.assertEqual(byte_range("bytes=1-100", 10), (1, 9))
        self.assertIsNone(byte_range("bytes=0-1,3-4", 10))
