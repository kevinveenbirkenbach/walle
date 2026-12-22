import hashlib
import json
import os
import unittest
from unittest import mock

import media_check
import render
import run_folder

from .support import BODY, DAY, NEEDS_FFMPEG, SECONDS, TEMPLATE, TITLE, NightCase, tone


@NEEDS_FFMPEG
class MediaTest(NightCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(0, self.start(DAY)[0])
        self.assertEqual(0, self.text("Salt & Pepper", BODY)[0])

    def assert_no_video(self, answer):
        code, output, errors = answer
        self.assertEqual((1, ""), (code, output))
        self.assertTrue(errors.strip())
        self.assertEqual([], self.videos())
        self.assertEqual(1, self.manifest(SECONDS)[0])
        self.assertEqual([], list(self.run_path.glob("*manifest.json")))

    def test_a_night_goes_from_start_to_manifest(self):
        self.speak(3)
        for answer in (
            self.render("bookcase", TEMPLATE),
            self.check(SECONDS),
            self.manifest(SECONDS),
        ):
            self.assertEqual((0, ""), (answer[0], answer[2]))
        manifest = json.loads(self.result("manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((DAY, "Salt & Pepper"), (manifest["date"], manifest["title"]))
        names = {path.name for path in self.run_path.iterdir()}
        expected = names - {".run", "scratch", f"{DAY}-manifest.json"}
        self.assertEqual(expected, set(manifest["files"]))
        self.assertEqual(4, len(expected))
        for name, entry in manifest["files"].items():
            content = (self.run_path / name).read_bytes()
            self.assertEqual(len(content), entry["bytes"])
            self.assertEqual(hashlib.sha256(content).hexdigest(), entry["sha256"])

    def test_the_video_is_as_long_as_an_uneven_sound(self):
        sound = self.speak(3.37)
        self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
        heard, seen = map(media_check.probe, (sound, self.result(".mp4")))
        lengths = [media_check.seconds_of(found["format"]) for found in (heard, seen)]
        self.assertAlmostEqual(*lengths, delta=0.3)
        colours = [part.get("pix_fmt") for part in seen["streams"]]
        self.assertIn("yuv420p", colours)

    def test_the_picture_depends_on_the_scene_and_the_title(self):
        pictures = set()
        for title, scene in (
            ("Salt & Pepper", "sofa"),
            ("Salt & Pepper", "bookcase"),
            ("Pepper & Salt", "sofa"),
        ):
            self.assertEqual(0, self.text(title, BODY)[0])
            self.speak(3)
            self.assertEqual(0, self.render(scene, TEMPLATE)[0])
            pictures.add(self.result(".png").read_bytes())
        self.assertEqual(3, len(pictures))

    def test_a_sound_of_the_wrong_length_never_becomes_a_video(self):
        for seconds in (1, 5):
            with self.subTest(seconds=seconds):
                self.speak(seconds)
                self.assert_no_video(self.render("sofa", TEMPLATE))

    def test_a_sound_of_the_wrong_kind_never_becomes_a_video(self):
        tone(self.result(".md").with_suffix(".ogg"), 3, 2)
        self.assert_no_video(self.render("sofa", TEMPLATE))
        self.result(".ogg").write_text("no sound", encoding="utf-8")
        self.assert_no_video(self.render("sofa", TEMPLATE))
        self.result(".ogg").write_bytes(b"")
        self.assert_no_video(self.render("sofa", TEMPLATE))
        self.result(".ogg").unlink()
        self.assert_no_video(self.render("sofa", TEMPLATE))

    def test_an_unknown_scene_or_a_missing_template_leaves_no_video(self):
        self.speak(3)
        self.assert_no_video(self.render("cellar", TEMPLATE))
        self.assert_no_video(self.render("sofa", self.base / "absent.svg"))

    def test_a_failed_second_render_removes_the_first_video(self):
        self.speak(3)
        self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
        self.assert_no_video(self.render("cellar", TEMPLATE))

    def test_a_failed_check_removes_the_video(self):
        self.speak(3)
        self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
        self.assertEqual(0, self.check(SECONDS)[0])
        self.speak(1.5)
        self.assert_no_video(self.check(("1", "4")))

    def test_the_check_has_its_own_limits(self):
        for limits in (("1", "2"), ("4", "5")):
            with self.subTest(limits=limits):
                self.speak(3)
                self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
                self.assert_no_video(self.check(limits))

    def test_a_new_check_takes_the_old_manifest_away(self):
        self.speak(3)
        self.assertEqual(
            (0, 0), (self.render("sofa", TEMPLATE)[0], self.manifest(SECONDS)[0])
        )
        self.speak(3.5)
        self.assertEqual(0, self.check(SECONDS)[0])
        self.assertEqual([], list(self.run_path.glob("*manifest.json")))

    def test_results_changed_after_the_check_get_no_manifest(self):
        self.speak(3)
        self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
        self.assertEqual((0, 0), (self.check(SECONDS)[0], self.manifest(SECONDS)[0]))
        self.speak(4)
        self.assert_no_video(self.manifest(("1", "9")))

    def test_a_broken_encoder_leaves_no_video(self):
        self.speak(3)
        run = run_folder.load(self.run_path)
        (run.scratch / "video.mp4").write_text("half", encoding="utf-8")
        with self.assertRaises(run_folder.Failure):
            render.make_video(run, self.base / "absent.png", self.result(".ogg"), 3)
        self.assertEqual([], self.videos())

    def test_a_file_without_the_day_fails_the_check(self):
        self.speak(3)
        self.assertEqual(0, self.render("sofa", TEMPLATE)[0])
        (self.run_path / "speech.wav").write_text("raw", encoding="utf-8")
        code, _output, errors = self.check(SECONDS)
        self.assertEqual(1, code)
        self.assertIn("speech.wav", errors)

    def test_a_missing_ffmpeg_ends_with_one(self):
        self.speak(3)
        with mock.patch.dict(os.environ, {"PATH": str(self.base)}):
            self.assert_no_video(self.render("sofa", TEMPLATE))


def described(name, seconds, *streams):
    """Args:
        name: format name as ffprobe writes it.
        seconds: length of the format and of every stream.
        streams: one dict for each stream.

    Returns:
        A description of a media file like the one of ffprobe.
    """
    parts = [{"duration": seconds, **stream} for stream in streams]
    return {"format": {"format_name": name, "duration": seconds}, "streams": parts}


class FormatTest(unittest.TestCase):
    LIMITS = tuple(float(value) for value in SECONDS)
    OPUS = {"codec_name": "opus", "channels": 1, "sample_rate": "48000"}
    H264 = {"codec_name": "h264", "width": 1280, "height": 720}
    AAC = {"codec_name": "aac"}
    MP4 = "mov,mp4,m4a,3gp,3g2,mj2"

    def test_only_one_mono_opus_track_with_48_khz_is_a_sound(self):
        good = described("ogg", "3.0", self.OPUS)
        self.assertEqual(3.0, media_check.check_sound(good, self.LIMITS))
        for bad in (
            described("ogg", "3.0", self.OPUS | {"channels": 2}),
            described("ogg", "3.0", self.OPUS | {"sample_rate": "44100"}),
            described("ogg", "3.0", self.OPUS | {"codec_name": "vorbis"}),
            described("ogg", "3.0", self.OPUS, self.OPUS),
            described("ogg", "3.0"),
            described("matroska,webm", "3.0", self.OPUS),
            described("ogg", "1.9", self.OPUS),
            described("ogg", "4.1", self.OPUS),
            described("ogg", "N/A", self.OPUS),
        ):
            with self.subTest(bad=bad), self.assertRaises(media_check.Failure):
                media_check.check_sound(bad, self.LIMITS)

    def test_only_h264_with_aac_in_the_right_size_is_a_video(self):
        good = described(self.MP4, "3.0", self.H264, self.AAC)
        self.assertEqual(3.0, media_check.check_video(good, 3.9))
        for bad in (
            described(self.MP4, "3.0", self.H264 | {"height": 1080}, self.AAC),
            described(self.MP4, "3.0", self.H264 | {"codec_name": "hevc"}, self.AAC),
            described(self.MP4, "3.0", self.H264, self.AAC | {"codec_name": "mp3"}),
            described(self.MP4, "3.0", self.H264),
            described(self.MP4, "3.0", self.H264, self.AAC, self.AAC),
            described("matroska,webm", "3.0", self.H264, self.AAC),
            described(self.MP4, "3.0", self.H264, self.AAC | {"duration": "1.0"}),
            described(self.MP4, "5.0", self.H264, self.AAC),
        ):
            with self.subTest(bad=bad), self.assertRaises(media_check.Failure):
                media_check.check_video(bad, 3.0)


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def read(self, scene, title):
        svg = render.fill_template(self.template, scene, title)
        root = render.ElementTree.fromstring(svg)
        space = "{http://www.w3.org/2000/svg}"
        shown = [part.get("href") for part in root.findall(f"{space}use")]
        parts = list(root.iter(f"{space}tspan"))
        for part in parts[1:]:
            self.assertGreaterEqual(float(part.get("dy").removesuffix("em")), 1)
        return shown, [part.text for part in parts]

    def test_every_scene_shows_itself_and_the_title(self):
        scenes = render.scenes_of(self.template)
        self.assertEqual({"sofa", "bookcase"}, scenes)
        for scene in scenes:
            with self.subTest(scene=scene):
                self.assertEqual(([f"#{scene}"], [TITLE]), self.read(scene, TITLE))

    def test_a_title_cannot_change_the_picture(self):
        for title in ("Salt & Pepper <3", "</text><g/>", "{{SCENE}} &amp; \"'"):
            with self.subTest(title=title):
                self.assertEqual((["#sofa"], [title]), self.read("sofa", title))

    def test_the_longest_title_keeps_all_words_in_three_short_lines(self):
        title = " ".join(["W" * 19] * 3)
        _shown, lines = self.read("sofa", title)
        self.assertEqual(title, " ".join(lines))
        self.assertLessEqual(len(lines), 3)

    def test_a_template_without_a_placeholder_or_with_bad_xml_is_refused(self):
        for broken in (
            self.template.replace("{{SCENE}}", "sofa"),
            self.template.replace("{{TITLE}}", "Night"),
            self.template.replace("</svg>", ""),
        ):
            with self.subTest(), self.assertRaises(render.Failure):
                render.fill_template(broken, "sofa", TITLE)


if __name__ == "__main__":
    unittest.main()
