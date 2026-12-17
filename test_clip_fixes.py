"""Regressions from the clip review. All storage is temporary."""
import json
from clip import settings
from clip.io import media
from clip.publish import service
from clip.render import encode
from clip.sources import subtitles
from pathlib import Path
from unittest.mock import patch

from test_clip import Offline, load


class Fixes(Offline):
    def link(self, source="https://www.example.org/video (clip 1:57-end)"):
        (self.pub / "sample.mp4").write_bytes(b"published")
        page = dict(file="sample.mp4", title="Example", duration=3, source=source,
                    segments=[dict(t=0, text="Hello there.")])
        (self.pub / "sample.json").write_text(json.dumps(page))
        directory = self.work / "sample"
        directory.mkdir()
        (directory / "src.mp4").write_bytes(b"original")
        return directory

    def test_open_ended_link_offset(self):
        self.link()
        self.assertEqual(self.cli("--gif-of", "sample", "--start", "0", "--end", "3")[0], 0)
        entry = load(settings.GIF_INDEX)["gifs"][0]
        self.assertEqual((entry["start_s"], entry["end_s"], entry["movie"]), (117, 120, "example.org"))

    def test_link_range_survives_changed_title_note(self):
        self.link("https://www.example.org/video")
        Path(settings.STATE).write_text(json.dumps({"sample.mp4": {"link_range": {"start_s": 117, "end_s": 120}}}))
        self.assertEqual(self.cli("--gif-of", "sample", "--start", "0", "--end", "3")[0], 0)
        self.assertEqual(load(settings.GIF_INDEX)["gifs"][0]["start_s"], 117)

    def test_failed_copy_never_exposes_a_partial_video(self):
        (self.work / "sample.mp4").write_bytes(b"source")
        final = self.pub / "sample.mp4"
        final.write_bytes(b"original")

        def interrupted(command, src, dst):
            Path(dst).write_bytes(b"partial")
            raise OSError("copy interrupted")

        with patch.object(media, "sh", interrupted), self.assertRaisesRegex(OSError, "copy interrupted"):
            service.publish_video("sample", str(self.work), "sample.mp4", "Sample", "source", True, replace=True)
        self.assertEqual(final.read_bytes(), b"original")

    def test_newest_complete_download_wins(self):
        directory = self.link()
        (directory / "src.webm").write_bytes(b"new")
        (directory / "src.webm.part").write_bytes(b"partial")
        import os
        os.utime(directory / "src.mp4", (1, 1))
        os.utime(directory / "src.webm", (2, 2))
        self.assertEqual(self.cli("--gif-of", "sample", "--start", "0", "--end", "3")[0], 0)
        self.assertIn(str(self.work / "sample-gif/src.webm"), self.commands[0])

    def test_busy_catalog_reports_wait(self):
        import contextlib
        import io
        import fcntl
        (self.work / "sample.mp4").write_bytes(b"video")
        real_lock = fcntl.flock

        def busy(file, mode):
            if getattr(file, "name", None) == settings.STATE + ".lock" and mode & fcntl.LOCK_NB:
                raise BlockingIOError()
            return real_lock(file, mode)

        output = io.StringIO()
        with patch.object(fcntl, "flock", busy), contextlib.redirect_stdout(output):
            service.publish_video("sample", str(self.work), "sample.mp4", "Sample", "source", True)
        self.assertIn("waiting for the clip state lock", output.getvalue())

    def test_profile_selects_and_overrides_work_paths(self):
        import os
        from clip.config import Profile, DEFAULT
        sample = DEFAULT
        profile = self.root / "test.toml"
        profile.write_text(sample.read_text() if sample.exists() else "")
        with patch.dict(os.environ, SHARE_CLIP_PROFILE=str(profile), SHARE_CLIP_WORK=str(self.work)):
            self.assertEqual(Profile.load().work, str(self.work))

    def test_caption_origin_is_separate_from_display_text(self):
        source = ("sidecar", "movie.srt", "sidecar Chapter, One.srt")
        with patch.object(subtitles, "lib_sources", return_value=(source, None)), \
                patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]):
            self.assertEqual(self.cli("--file", "movie.mp4", "--start", "2", "--end", "5",
                                      "--slug", "sample", "--no-wait")[0], 0)
            self.assertEqual(load(settings.STATE)["sample.mp4"]["subs"], source[2])
            captions = subtitles.lib_subs("", None, source, None, (2, 5), str(self.work), "sample")
            self.assertEqual(captions.origin, source[2])
            self.assertIn("1 cue(s)", captions.label)

    paired = "--file movie.mp4 --start 2 --end 5 --slug sample --gif --no-wait --sub-track 1".split()

    def test_other_claim_during_render_blocks_both_files(self):
        prepare = encode.prepare_gif
        row = {"sample.mp4": {"title": "Other", "slug": "sample"}}

        def other_wins(*args):
            prepare(*args)
            Path(settings.STATE).write_text(json.dumps(row))
            (self.pub / "sample.json").write_text("other page")
            (self.pub / "sample.mp4").write_bytes(b"other movie")

        with (patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]),
              patch.object(encode, "prepare_gif", other_wins)):
            code, _ = self.cli(*self.paired)
        self.assertIn("already taken", str(code))
        self.assertEqual(load(settings.STATE), row)
        self.assertEqual((self.pub / "sample.mp4").read_bytes(), b"other movie")
        self.assertEqual((self.pub / "sample.json").read_text(), "other page")
        self.assertFalse((self.pub / "sample-gif.gif").exists())
        self.assertFalse(any((self.work / ".pending").glob("*.json")))

    def test_conflicting_gif_blocks_video_and_gallery(self):
        gif = self.pub / "sample-gif.gif"
        gif.write_bytes(b"winner")
        with patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]):
            code, _ = self.cli(*self.paired)
        self.assertIn("already taken", str(code))
        self.assertEqual(gif.read_bytes(), b"winner")
        self.assertFalse(Path(settings.STATE).exists())
        self.assertFalse(Path(settings.GIF_INDEX).exists())

    def test_state_only_claim_blocks_video(self):
        row = {"sample.webm": {"slug": "sample", "title": "Other"}}
        Path(settings.STATE).write_text(json.dumps(row))
        (self.work / "sample.mp4").write_bytes(b"video")
        from clip.errors import ClipError
        with self.assertRaisesRegex(ClipError, "already taken"):
            service.publish_video("sample", str(self.work), "sample.mp4", "Sample", "source", True)
        self.assertEqual(load(settings.STATE), row)

    def test_files_retry_preserves_completed_video_and_transcript(self):
        with (patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]),
              patch.object(service, "put_gif", side_effect=OSError("interrupted")),
              self.assertRaises(OSError)):
            self.cli(*self.paired)
        page = self.pub / "sample.json"
        page.write_text(json.dumps(dict(load(page), segments=[{"t": 0, "text": "Already done"}])))
        self.assertEqual(self.cli(*self.paired)[0], 0)
        self.assertEqual(load(page)["segments"][0]["text"], "Already done")

    def test_other_claim_during_outage_stops_files_retry(self):
        with (patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]),
              patch.object(service, "put_gif", side_effect=OSError("interrupted")),
              self.assertRaises(OSError)):
            self.cli(*self.paired)
        (self.pub / "sample-gif.json").write_text("other page")
        self.assertIn("already taken", str(self.cli(*self.paired)[0]))
        self.assertFalse((self.pub / "sample-gif.gif").exists())

    def test_mp4_failure_has_no_public_side_effects(self):
        with patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]), \
                patch.object(encode, "encode_mp4", side_effect=OSError("no space")), self.assertRaises(OSError):
            self.cli(*self.paired)
        self.assertEqual(list(self.pub.iterdir()), [])
        self.assertFalse(Path(settings.GIF_INDEX).exists())

    def test_changed_flags_identify_pending_job_and_allow_explicit_discard(self):
        with (patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]),
              patch.object(service, "publish_lite", side_effect=OSError("disk full")), self.assertRaises(OSError)):
            self.cli(*self.paired)
        pending, = (self.work / ".pending").glob("*.json")
        before = load(settings.STATE)
        with patch.object(service, "slug_free", return_value=False):
            code, _ = self.cli(*self.paired, "--title", "New")
        self.assertIn(str(pending), str(code))
        self.assertIn("--discard-pending", str(code))
        self.assertEqual(self.cli("--discard-pending", pending.stem)[0], 0)
        self.assertFalse(pending.exists())
        self.assertEqual(load(settings.STATE), before)
        self.assertTrue((self.pub / "sample.mp4").exists())

    def test_active_publication_cannot_be_replayed_or_discarded(self):
        def during_lite(job):
            pending, = (self.work / ".pending").glob("*.json")
            with patch.object(service, "publish_lite", side_effect=AssertionError("concurrent writer")):
                for args in (self.paired, ["--discard-pending", pending.stem]):
                    self.assertIn("in progress", str(self.cli(*args)[0]))
            self.assertTrue(pending.exists())

        with (patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]),
              patch.object(service, "publish_lite", during_lite)):
            self.assertEqual(self.cli(*self.paired)[0], 0)

    def test_lite_failure_resumes_after_catalog_and_gallery(self):
        with patch.object(subtitles, "load_cues", return_value=[(2, 4, "Hello there.")]), \
                patch.object(service, "publish_lite", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.cli(*self.paired)
        self.assertTrue((self.pub / "sample.mp4").exists())
        self.assertEqual(load(settings.GIF_INDEX)["gifs"][0]["clip"]["slug"], "sample")
        state = load(settings.STATE)
        state["sample.mp4"]["transcript"] = "done"
        Path(settings.STATE).write_text(json.dumps(state))
        with patch.object(service, "slug_free", return_value=False):
            self.assertEqual(self.cli(*self.paired)[0], 0)
            self.assertNotEqual(self.cli(*self.paired)[0], 0)
        self.assertEqual(load(settings.STATE)["sample.mp4"]["transcript"], "done")
        self.assertEqual(len(load(settings.GIF_INDEX)["gifs"]), 1)
