from pathlib import Path
import json
import tempfile
import unittest

from release_qa import ROOT, _pending_gates, _tree_size
from pipeline.reproducibility import compare_fingerprints, fingerprint_manifest
from pipeline.validator import validate_xml


class ReleaseQaTests(unittest.TestCase):
    def test_tree_size_counts_nested_files_exactly(self):
        with tempfile.TemporaryDirectory(dir=".") as temporary:
            root = Path(temporary)
            (root / "nested").mkdir()
            (root / "one.bin").write_bytes(b"123")
            (root / "nested" / "two.bin").write_bytes(b"4567")
            self.assertEqual(_tree_size(root), 7)

    @unittest.skipUnless((ROOT / "results" / "variable_speaker_25min" / "podedit_timeline.xml").is_file(),
                         "Requires the local reference edit")
    def test_canonical_xml_validator_reports_locked_frame_count(self):
        result = validate_xml("results/variable_speaker_25min/podedit_timeline.xml")
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["duration_frames"], 45000)

    @unittest.skipUnless((ROOT / "results" / "variable_speaker_25min" / "reproducibility_fingerprint.json").is_file(),
                         "Requires the local reference edit")
    def test_canonical_fingerprint_matches_current_artifacts(self):
        canonical = ROOT / "results" / "variable_speaker_25min"
        baseline = json.loads(
            (canonical / "reproducibility_fingerprint.json").read_text(encoding="utf-8"))
        current = fingerprint_manifest(canonical / "run_manifest.json")
        self.assertTrue(compare_fingerprints(baseline, current)["matches"])

    def test_pending_external_gates_are_not_release_ready(self):
        statuses = {"clean_vm": "passed", "human_review": "pending-human-study"}
        self.assertEqual(_pending_gates(statuses), ["human_review"])
