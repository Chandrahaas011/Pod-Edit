"""Check the decoded preview against a rational oracle on local media."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from pipeline.preview import _picture_clock
from scripts import check_identifiable_frames as coded


class PictureClockTests(unittest.TestCase):
    def test_fractional_rate_keeps_original_parity(self):
        for rate in (30000/1001, 24000/1001, 60, 12, 25):
            for start in (0, 14.55, 500/30, 1499.125):
                seek, filters = _picture_clock(rate, start)
                self.assertTrue(0 <= start-seek <= 2.5/rate)
                self.assertIn("fps=30:start_time=0", filters)
                self.assertIn("ceil", filters)

    def test_invalid_rate_is_explicit(self):
        for rate in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                _picture_clock(rate, 1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "Requires FFmpeg and ffprobe")
    def test_midpoints_and_cut_phase(self):
        import json
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            coded, "PAIRS", ((25, 24),)
        ), patch.object(coded, "OFFSETS", (1,)):
            root = Path(tmp)
            coded.main(root, Path("pipeline/preview.py"))
            result = json.loads((root/"cases.json").read_text())[-1]
            self.assertEqual(result["exact_source"], result["expected"])
            for key in ("missing","duplicates","extra","wrong_camera"):
                self.assertEqual(result[key], 0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "Requires FFmpeg and ffprobe")
    def test_decoded_mixed_fractional_rates(self):
        import math
        from fractions import Fraction
        import subprocess
        import wave
        from scripts.check_identifiable_frames import stamps, decode
        from pipeline.preview import render_preview

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "master.wav"
            with wave.open(str(audio), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(bytes(8 * 32000))
            rates = (Fraction(24000, 1001), Fraction(60000, 1001))
            lengths = [math.ceil(rate * 8) for rate in rates]
            paths = [root / "a.mp4", root / "b.mp4"]
            for camera, (path, rate) in enumerate(zip(paths, rates)):
                # Use the high bit to identify the selected camera.
                count = lengths[camera]
                rows = [b"".join(bytes([235 if bit=="1" else 16])*8
                                for bit in f"{camera:01b}{i:09b}")*48 for i in range(count)]
                subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray",
                                "-video_size", "80x48", "-framerate", str(rate), "-i", "pipe:0",
                                "-c:v", "libx264", "-g", "48", "-bf", "2", "-pix_fmt", "yuv420p",
                                str(path)], input=b"".join(rows), check=True)
                self.assertEqual(stamps(path), [i/rate for i in range(count)])
                self.assertEqual(list(decode(path)), [camera*512+i for i in range(count)])
            cuts = [0, 19, 67, 91, 123, 131, 191, 220, 240]
            shots = [dict(start=i/30, duration=(j-i)/30, camera=1+k%2)
                     for k, (i,j) in enumerate(zip(cuts, cuts[1:]))]
            for delay in (-7, 11):
                output = root / "preview.mp4"
                self.assertTrue(render_preview(shots, *map(str, paths), str(audio),
                                               delay/30, str(output), 0, 8))
                self.assertEqual(stamps(output), [Fraction(i,30) for i in range(240)])
                # The negative delay extends past camera B's final recorded sample.
                # At the renderer boundary the contract holds the last capture.
                expected = [cam*512 + min(lengths[cam]-1, round((n-cam*delay)*rates[cam]/30))
                            for k,(i,j) in enumerate(zip(cuts,cuts[1:]))
                            for cam in [k%2] for n in range(i,j)]
                self.assertEqual(list(decode(output)), expected)
