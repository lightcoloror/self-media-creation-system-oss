import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import cover_workbench as covers
import publication_desk as desk


class ReaderReplayTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / ".test-runtime"
        root.mkdir(exist_ok=True)
        self.case = root / ("reader-replay-" + uuid4().hex)
        self.case.mkdir()
        self.addCleanup(self.case.rmdir)
        self.author = self.case / "author"
        self.reader = self.case / "reader"
        for directory in (self.author, self.reader):
            directory.mkdir()
            self.addCleanup(directory.rmdir)

        self.receipt = self.case / "receipt.json"
        self.result = self.reader / "first-result.txt"
        self.addCleanup(self.receipt.unlink, missing_ok=True)
        self.addCleanup(self.result.unlink, missing_ok=True)
        self.platform = desk.DESK_PLATFORMS[0]  # Existing preset, local synthetic data only.
        self.data = desk.new_project("synthetic-replay", "Synthetic tutorial", [self.platform])
        self.item = self.data["items"][0]

    def check(self, stage="preparation"):
        return desk.check_platforms(self.data, stage)

    def problems(self, stage="preparation"):
        return [row["detail"] for row in self.check(stage)["issues"] if row["code"] == "reader_replay_incomplete"]

    def sample_receipt(self):
        self.result.write_text("synthetic hello", encoding="utf-8")
        self.item["reader_replay_required"] = True
        scope = self.check()["reader_replays"][0]["scope_sha256"]
        return {
            "schema_version": "self-media.reader-replay.v1",
            "scope_sha256": scope,
            "reader_start": "From an empty directory with Python available",
            "operation": "Write synthetic hello to first-result.txt",
            "environment_version": sys.version.split()[0],
            "first_result_observation": "Opened first-result.txt and read synthetic hello",
            "author_project_dir": str(self.author.resolve()),
            "test_dir": str(self.reader.resolve()),
            "first_result_ref": covers.reference(self.result),
            "uncovered_conditions": ["Other Python versions"],
        }

    def bind(self, evidence):
        self.receipt.write_text(json.dumps(evidence, ensure_ascii=False), encoding="utf-8")
        self.item["reader_replay_ref"] = covers.reference(self.receipt)

    def test_optional_replay_does_not_change_old_items(self):
        self.assertNotIn("reader_replays", self.check())
        self.item["reader_replay_required"] = True
        self.assertFalse(self.check()["reader_replays"][0]["complete"])
        self.assertEqual(self.problems(), ["reader_replay_required"])
        self.item["reader_replay_required"] = "yes"
        with self.assertRaisesRegex(ValueError, "invalid_reader_replay_required"):
            desk.validate(self.data)

    def test_current_replay_is_accepted_without_advancing_publication(self):
        self.bind(self.sample_receipt())
        self.assertTrue(self.check()["reader_replays"][0]["complete"])
        self.assertTrue(self.check("submission")["reader_replays"][0]["complete"])
        self.assertTrue(desk.check_platforms(desk.upgrade(self.data), "preparation")["reader_replays"][0]["complete"])
        platform = self.item["platforms"][self.platform]
        self.assertEqual(platform["record"]["status"], "prepared")
        self.assertTrue(all(check["status"] == "pending" for check in platform["platform_checks"].values()))

    def test_changed_copy_and_result_invalidate_replay(self):
        self.bind(self.sample_receipt())
        fields = self.item["platforms"][self.platform]["fields"]
        old_body = fields["body"]
        fields["body"] = "Different synthetic instructions"
        self.assertEqual(self.problems(), ["reader_replay_scope_changed"])
        fields["body"] = old_body
        self.result.write_text("changed bytes", encoding="utf-8")
        self.assertFalse(self.check("submission")["reader_replays"][0]["complete"])
        self.assertTrue(self.problems("submission")[0].startswith("missing_or_changed_artifact: "))

    def test_nonindependent_directory_and_placeholder_observation_rejected(self):
        evidence = self.sample_receipt()
        evidence["first_result_observation"] = "ok"
        self.bind(evidence)
        self.assertEqual(self.problems(), ["reader_replay_execution_details_required"])
        evidence["first_result_observation"] = "Opened first-result.txt and read its contents"
        evidence["test_dir"] = str(self.author)
        self.bind(evidence)
        self.assertEqual(self.problems(), ["reader_replay_independent_test_dir_required"])


if __name__ == "__main__":
    unittest.main()
