import copy
import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import editorial_integrity as editorial
import plain_language_gate as gate


def conflict_card():
    fixture = ROOT / "fixtures/plain-language-gate-v1/locked-fact-card.json"
    card = json.loads(fixture.read_text(encoding="utf-8"))
    base = card["facts"][0]
    card["facts"] = []
    for index, date in enumerate(("2030-01-01", "2030-02-01")):
        card["facts"].append(dict(
            base,
            text="Synthetic opening date: " + date,
            fact_id=f"date-{index}",
            evidence_refs=[
                {"ref_type": "source", "ref_id": f"source-{index}"},
                {"ref_type": "contradiction", "ref_id": "date-conflict", "usage_status": "active"},
            ],
        ))
    return card


class FactCardConflictTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / ".test-runtime"
        root.mkdir(exist_ok=True)
        self.case_dir = root / ("fact-conflicts-" + uuid4().hex)
        self.case_dir.mkdir()
        self.path = self.case_dir / "fact-card.json"
        self.addCleanup(self.case_dir.rmdir)
        self.addCleanup(self.path.unlink, missing_ok=True)

    def write_card(self, card):
        self.path.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")

    def test_checklist_groups_source_bound_options_without_deciding(self):
        card = conflict_card()
        card["facts"][0]["evidence_refs"].append({
            "ref_type": "source", "ref_id": "old-source",
            "usage_status": "retired", "retirement_reason": "Synthetic archived entry",
        })
        prior = copy.deepcopy(card)
        checklist = gate.build_fact_confirmation_checklist(
            content_id=card["content_id"], topic="Synthetic dates", audience="Fixture",
            purpose="Compare sources", fact_card=card,
        )
        [group] = checklist["contradictions_to_resolve"]
        self.assertEqual(checklist["status"], "awaiting_human_confirmation")
        self.assertEqual(group["contradiction_id"], "date-conflict")
        self.assertEqual(group["status"], "awaiting_human_resolution")
        self.assertEqual([option["fact_id"] for option in group["options"]], ["date-0", "date-1"])
        self.assertEqual([option["evidence_refs"] for option in group["options"]], [
            [{"ref_type": "source", "ref_id": "source-0"}],
            [{"ref_type": "source", "ref_id": "source-1"}],
        ])
        self.assertEqual(card, prior)

    def test_active_conflict_blocks_both_locks_until_disposition_is_recorded(self):
        card = conflict_card()
        self.write_card(card)
        with self.assertRaises(gate.PlainLanguageError) as plain:
            gate.validate_fact_card_lock(self.path)
        self.assertEqual(plain.exception.code, "fact_card_unresolved_conflicts")
        with self.assertRaises(editorial.author.AuthorWritingError) as editor:
            editorial.check_fact_card(self.path)
        self.assertEqual(editor.exception.code, "editorial_fact_card_unresolved_conflicts")

        card["facts"][0]["evidence_refs"][1].update(
            usage_status="retired", retirement_reason="Synthetic reviewer checked the source",
        )
        card["facts"][1]["status"] = "excluded"
        self.write_card(card)
        self.assertEqual(gate.validate_fact_card_lock(self.path)[1]["confirmed_fact_ids"], ["date-0"])
        self.assertTrue(editorial.check_fact_card(self.path)["locked"])

        card["canonical_status"] = "draft"
        self.write_card(card)
        with self.assertRaises(gate.PlainLanguageError) as plain:
            gate.validate_fact_card_lock(self.path)
        self.assertEqual(plain.exception.code, "fact_card_not_locked_for_draft")
        with self.assertRaises(editorial.author.AuthorWritingError) as editor:
            editorial.check_fact_card(self.path)
        self.assertEqual(editor.exception.code, "editorial_fact_card_not_locked")


if __name__ == "__main__":
    unittest.main()
