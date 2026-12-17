"""Synthetic dialogue for caption timing and correction tests."""
import unittest

from clip.core import captions as caption_rules
from clip.core import edges as edge_rules
from clip.core import gallery as gallery_rules
from clip.core.quote import match_quote
from clip.errors import ClipError


def scene(shift=0.0):
    lines = ["Please count all the green lanterns.", "We need a larger box for these.",
             "Can you open the red gate?", "The kite is above the hill.",
             "The summer rain has stopped.", "I will take the next train."]
    cues, words = [], []
    for i, text in enumerate(lines):
        start = 5 * i
        cues.append((start + shift, start + shift + 2, text))
        spoken = text.replace("green lanterns", "blue candles")
        words.extend((start + j / 4, start + (j + 1) / 4, word)
                     for j, word in enumerate(spoken.split()))
    return cues, words


class Punchline(unittest.TestCase):
    def test_join_split_line_and_repeats(self):
        cues = [(2, 3, "Turn the"), (3, 4, "wheel!"), (5, 6, "Turn the wheel."),
                (15, 17, "Turn the wheel.")]
        self.assertEqual(match_quote(cues, "turn the wheel"), ([(0, 2), (3, 3)], False))

    def test_close_match(self):
        self.assertEqual(match_quote([(0, 2, "Please take the red bus.")], "please take the blue bus"),
                         ([(0, 0)], True))

    def test_skip_unrelated_setup_and_finish_sentence(self):
        cues = [(1, 2, "Earlier."), (3, 4, "Here is"), (4.1, 5, "the joke."), (6, 7, "So what?")]
        self.assertEqual(edge_rules.natural_edges(cues, 1, 1)[-1], (1, 2))


class CaptionCheck(unittest.TestCase):
    def test_right_subtitles_pass_although_whisper_mishears(self):
        cues, words = scene()
        self.assertEqual(caption_rules.caption_check(cues, words), [])

    def test_mishearing_counts_two_words(self):
        cues, words = scene()
        rows = {r[2]: r[3:] for r in caption_rules.caption_check(cues, words, tol=0)}
        heard, diff = rows["Please count all the green lanterns."]
        self.assertIn("blue candles", heard)
        self.assertEqual(diff, 2)
        self.assertLessEqual(max(n for _, n in rows.values()), 2)    # every line of the scene within 2 words

    def test_subtitles_out_of_sync_are_flagged(self):
        cues, words = scene(shift=4.0)
        self.assertGreaterEqual(len(caption_rules.caption_check(cues, words)), 5)

    def test_wrong_language_is_flagged_with_what_was_said(self):
        cues, words = scene()
        cues = [(a, b, "Le ciel est tout bleu.") for a, b, _ in cues]
        rows = caption_rules.caption_check(cues, words)
        self.assertGreaterEqual(len(rows), len(cues) - 2)
        said = " ".join(r[3] for r in rows)
        self.assertIn("Please count all the blue candles", said)

    def test_line_with_no_speech(self):
        cues, words = scene()
        rows = caption_rules.caption_check(cues + [(400.0, 403.0, "A line nobody says out loud here.")], words)
        self.assertEqual([(r[2], r[3]) for r in rows], [("A line nobody says out loud here.", "(nothing)")])


class FixCaption(unittest.TestCase):
    def fix(self, text, *specs):
        hit = set()
        return caption_rules.fix_text(text, caption_rules.parse_fixes(specs), hit), hit

    def test_published_lines(self):
        out, hit = self.fix("The blue candles are here.", "blue candles=>green lanterns")
        self.assertEqual(out, "The green lanterns are here.")
        self.assertEqual(hit, {"blue candles=>green lanterns"})

    def test_whole_words_only(self):
        out, hit = self.fix("A row of candles.", "candle=>lantern")
        self.assertEqual((out, hit), ("A row of candles.", set()))

    def test_across_a_cue_line_break(self):
        out, _ = self.fix("The blue\ncandles.", "blue candles=>green lanterns")
        self.assertEqual(out, "The green lanterns.")

    def test_bad_spec_stops(self):
        with self.assertRaises(ClipError):
            caption_rules.parse_fixes(["no arrow here"])


class MontageRanges(unittest.TestCase):
    def test_a_gap_in_a_montage_is_not_the_same_scene(self):
        rng = {"start_s": 10, "end_s": 90,
               "segments": [{"start_s": 10, "end_s": 15}, {"start_s": 85, "end_s": 90}]}
        self.assertEqual(gallery_rules.library_overlap(rng, 40, 45), 0)
        self.assertEqual(gallery_rules.library_overlap(rng, 12, 14), 2)
        self.assertEqual(gallery_rules.library_overlap({"start_s": 10, "end_s": 15}, 12, 14), 2)

    def test_story_order_and_timestamp_formats(self):
        self.assertEqual(edge_rules.montage_ranges(["1:02", "0:10.5"], ["1:05", "14"], 100),
                         [(10.5, 14), (62, 65)])

    def test_reject_invalid_or_overlapping_selections(self):
        for starts, ends in [([1], [2]), ([1, 3], [2]), ([1, 3], [4, 5]),
                             ([-1, 3], [2, 4]), ([1, 3], [1, 4]),
                             ([1, 3], [2, 101]), ([1, float("nan")], [2, 4])]:
            with self.subTest(starts=starts, ends=ends), self.assertRaises(ValueError):
                edge_rules.montage_ranges(starts, ends, 100)
