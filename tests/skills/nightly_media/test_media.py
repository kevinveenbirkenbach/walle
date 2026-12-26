import hashlib
import json
import os
import subprocess
import sys
import unittest
import unittest.mock
from contextlib import contextmanager

import media_check
import render
import run_folder

from ._support import BODY, DAY, NEEDS_FFMPEG, SECONDS, TEMPLATE, TITLE, NightCase, tone


def spoil(path):
    """Args:
        path: path of a file that gets a private line.

    Returns:
        The number of written bytes.
    """
    with path.open("ab") as stream:
        return stream.write(b"Tamsin called.\n")


@contextmanager
def after_the_tool(module, turn, change, path):
    """Args:
        module: name of the module that runs ffmpeg or ffprobe.
        turn: number of the call after which the change happens.
        change: function that changes a file.
        path: path of that file.

    Returns:
        A context in which the change happens once.
    """
    tool = sys.modules[module].run_tool
    calls = []

    def run_tool(command):
        answer = tool(command)
        calls.append(command)
        if len(calls) == turn:
            change(path)
        return answer

    with unittest.mock.patch(f"{module}.run_tool", run_tool):
        yield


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
        expected = names - {".run", ".sealed", "scratch", f"{DAY}-manifest.json"}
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

    def test_an_old_video_put_back_after_a_failed_render_is_refused(self):
        self.finish()
        old = {path: path.read_bytes() for path in map(self.result, (".png", ".mp4"))}
        self.speak(3.2)
        self.assertEqual(1, self.render("cellar", TEMPLATE)[0])
        for path, content in old.items():
            path.write_bytes(content)
        self.assert_no_video(self.check(SECONDS))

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
        self.assertEqual(0, self.check(SECONDS)[0])
        self.assertEqual([], list(self.run_path.glob("*manifest.json")))

    def finish(self):
        self.speak(3)
        codes = [self.render("sofa", TEMPLATE)[0], self.check(SECONDS)[0]]
        self.assertEqual([0, 0], codes)

    def test_a_result_changed_after_its_step_gets_no_manifest(self):
        for suffix in (".md", ".png", ".ogg", ".mp4"):
            for judge in (self.check, self.manifest):
                with self.subTest(suffix=suffix, step=judge.__name__):
                    self.assertEqual(0, self.text(TITLE, BODY)[0])
                    self.finish()
                    with self.result(suffix).open("ab") as stream:
                        stream.write(b"\n")
                    self.assert_no_video(judge(SECONDS))

    def test_another_sound_of_the_same_length_gets_no_manifest(self):
        self.finish()
        sound = self.result(".ogg")
        louder = self.base / "louder.ogg"
        command = ["ffmpeg", "-v", "error", "-i", str(sound), "-af", "volume=2"]
        encoding = ["-ar", "48000", "-c:a", "libopus", str(louder)]
        subprocess.run([*command, *encoding], check=True)
        louder.replace(sound)
        self.assert_no_video(self.manifest(SECONDS))

    def test_a_text_changed_after_its_step_never_becomes_a_video(self):
        self.speak(3)
        self.result(".md").write_text(f"Another\n\n{BODY}\n", encoding="utf-8")
        self.assert_no_video(self.render("sofa", TEMPLATE))

    def test_a_change_while_the_video_is_made_leaves_no_video(self):
        for suffix, change in (
            (".ogg", lambda path: self.speak(3.2)),
            (".ogg", lambda path: path.unlink()),
            (".md", lambda path: path.write_text(f"{TITLE}\n\nTamsin.\n")),
            (".md", lambda path: path.rename(path.with_name(f"{DAY}-other-en.md"))),
        ):
            with self.subTest(suffix=suffix):
                self.assertEqual(0, self.text(TITLE, BODY)[0])
                self.speak(3)
                path = self.result(suffix)
                with after_the_tool("render", 2, change, path):
                    self.assert_no_video(self.render("sofa", TEMPLATE))
                rest = os.listdir(self.run_path / "scratch")
                self.assertNotIn("video.mp4", rest)

    def test_a_change_while_the_video_is_finished_gets_no_manifest(self):
        self.speak(3)
        text = self.result(".md")
        real = render.make_video

        def late(*arguments):
            video = real(*arguments)
            text.write_text(f"{TITLE}\n\nTamsin.\n", encoding="utf-8")
            return video

        with unittest.mock.patch("render.make_video", late):
            self.render("sofa", TEMPLATE)
        self.assert_no_video(self.manifest(SECONDS))

    def test_a_change_while_the_manifest_is_made_gets_none(self):
        facts = self.run_path / f"{DAY}-facts.txt"
        for suffix in (".md", ".ogg", "facts.txt"):
            with self.subTest(suffix=suffix):
                self.assertEqual(0, self.text(TITLE, BODY)[0])
                facts.write_text("A quiet day.\n", encoding="utf-8")
                self.finish()
                path = self.result(suffix)
                with after_the_tool("media_check", 1, spoil, path):
                    self.assert_no_video(self.manifest(SECONDS))

    def test_a_broken_name_list_takes_the_old_manifest_away(self):
        self.finish()
        self.assertEqual(0, self.manifest(SECONDS)[0])
        self.names.write_text("", encoding="utf-8")
        self.assert_no_video(self.check(SECONDS))

    def test_private_facts_get_no_manifest(self):
        facts = self.run_path / f"{DAY}-facts.txt"
        for line in (
            "Tamsin called.",
            "Mail from lamp@example.org.",
            "Ring 030 123 45.",
        ):
            for judge in (self.check, self.manifest):
                with self.subTest(line=line, step=judge.__name__):
                    facts.write_text("A quiet day.\n", encoding="utf-8")
                    self.finish()
                    facts.write_text(f"A quiet day.\n{line}\n", encoding="utf-8")
                    answer = judge(SECONDS)
                    self.assert_no_video(answer)
                    self.assertRegex(answer[2], r"\b2\b")
                    self.assertNotIn("Tamsin", answer[2])

    def test_neutral_facts_are_in_the_manifest(self):
        facts = self.run_path / f"{DAY}-facts.txt"
        facts.write_text("A quiet day.\n", encoding="utf-8")
        self.finish()
        self.assertEqual(0, self.manifest(SECONDS)[0])
        manifest = json.loads(self.result("manifest.json").read_text(encoding="utf-8"))
        self.assertIn(facts.name, manifest["files"])

    def test_a_broken_encoder_leaves_no_video(self):
        self.speak(3)
        run = run_folder.load(self.run_path)
        (run.scratch / "video.mp4").write_text("half", encoding="utf-8")
        with self.assertRaises(run_folder.Failure):
            render.make_video(run, self.base / "absent.png", self.result(".ogg"), 3)
        self.assertEqual([], self.videos())

    def test_a_file_that_is_no_result_is_refused_without_its_name(self):
        for name in ("tamsin.wav", f"{DAY}-tamsin.txt"):
            with self.subTest(name=name):
                self.finish()
                (self.run_path / name).write_text("mine", encoding="utf-8")
                answer = self.check(SECONDS)
                self.assert_no_video(answer)
                self.assertNotIn("tamsin", answer[2])
                (self.run_path / name).unlink()

    def test_a_missing_ffmpeg_ends_with_one(self):
        self.speak(3)
        with unittest.mock.patch.dict(os.environ, {"PATH": str(self.base)}):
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
        self.assertTrue(scenes)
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
