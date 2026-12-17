from unittest import TestCase
from unittest.mock import patch

import numpy as np

from pipeline.sync_engine import estimate_offset


class SynchronizationTests(TestCase):
    def test_silent_camera_is_reported_instead_of_returning_an_offset(self):
        a = np.array([0.25, -0.25, 0.5], dtype=np.float32)
        b = np.zeros_like(a)
        with patch("pipeline.sync_engine.load_mono", side_effect=[(a, 11025), (b, 11025)]):
            with self.assertRaisesRegex(ValueError, "cam2:.*--sync-offset"):
                estimate_offset("a.wav", "b.wav")
