from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

from pipeline.timeline import conform_timeline
from pipeline.validator import validate_xml
from pipeline.xml_builder import generate_resolve_xml


class TimelineExportTests(unittest.TestCase):
    def test_absolute_boundaries_cover_exact_duration(self):
        segments = [{"start": index * .51, "duration": .51, "camera": index % 2 + 1}
                    for index in range(100)]
        conformed = conform_timeline(segments, 30, 0, 60, 60)
        self.assertAlmostEqual(conformed[-1]["start"] + conformed[-1]["duration"], 51)
        self.assertAlmostEqual(conformed[2]["start"], 31 / 30)
        self.assertEqual(conform_timeline(conformed, 30, 0, 60, 60), conformed)

    def test_subframe_shot_collapses_and_neighbors_join(self):
        segments = [
            {"start": 0, "duration": 1, "camera": 1},
            {"start": 1, "duration": .01, "camera": 2},
            {"start": 1.01, "duration": .99, "camera": 1},
        ]
        self.assertEqual(conform_timeline(segments, 30, 0, 2, 2),
                         [{"start": 0, "duration": 2, "camera": 1}])

    def test_probed_duration_recovers_an_exact_native_frame_count(self):
        duration = 16 / 30
        segments = [{"start": 0, "duration": duration, "camera": 2}]
        self.assertEqual(conform_timeline(segments, 30, 0, 0, duration), segments)

    def test_late_short_angle_uses_only_available_source_frames(self):
        metadata = [
            {"fps": 25, "frames": 125, "duration_seconds": 5},
            {"fps": 30, "frames": 60, "duration_seconds": 2},
        ]
        segments = [{"start": 0, "duration": 5, "camera": 2}]
        with tempfile.TemporaryDirectory(dir=".") as temporary:
            path = Path(temporary) / "timeline.xml"
            generate_resolve_xml(segments, "cam1.mp4", "cam2.mp4", "master.wav", 1, path,
                                 camera_metadata=metadata)
            self.assertTrue(validate_xml(path)["valid"])
            tree = ET.parse(path)
            clips = tree.findall(".//video/track/clipitem")
            spans = sorted(tuple(int(clip.findtext(field)) for field in ("start", "end", "in", "out"))
                           for clip in clips)
            self.assertEqual(spans, [(0, 30, 0, 30), (30, 90, 0, 60), (90, 150, 90, 150)])
            self.assertEqual(tree.findtext(".//sequence/duration"), "150")
            self.assertEqual(clips[0].findtext("./file/rate/timebase"), "25")
            self.assertEqual(clips[2].findtext("./file/rate/timebase"), "30")

    def test_uncovered_frames_leave_an_existing_export_intact(self):
        metadata = [{"fps": 25, "frames": 25, "duration_seconds": 1}] * 2
        segments = [{"start": 0, "duration": 2, "camera": 1}]
        with tempfile.TemporaryDirectory(dir=".") as temporary:
            path = Path(temporary) / "existing.xml"
            path.write_text("previous export", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "No synchronized video"):
                generate_resolve_xml(segments, "one.mp4", "two.mp4", "master.wav", 0, path,
                                     camera_metadata=metadata)
            self.assertEqual(path.read_text(encoding="utf-8"), "previous export")
