"""Offline metadata contracts for source-bound purpose summary and cue display."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import video_delivery as v
from execution_context_fixture import make_context


def _bind_synthetic_plan(manifest, save):
    plan = v.performance_template(manifest)
    for area in plan["areas"].values():
        area.update(decision="not_needed", reason="Synthetic short fixture has no additional cue in this area.")
    script = v.bound(manifest["script_ref"]).read_text(encoding="utf-8-sig")
    quote = script.strip().splitlines()[0]
    plan["cues"] = [
        dict(
            id="synthetic-focus",
            area="visual_focus",
            kind="cut",
            quote=quote,
            start_seconds=0,
            end_seconds=min(1, manifest["timeline"]["duration_seconds"]),
            intent="Preserve the synthetic outro distinction.",
            decision="Retain separate synthetic cut.",
            reason="Exercise the real binding checker without claiming human perception.",
            expected_result="The synthetic final review records separate outro meaning.",
            scope="Synthetic test only, not an actual content outcome.",
            source_ref=manifest["script_ref"],
            source_quote=quote,
            requires_change=True,
            before_ref=manifest["edited_media"],
        )
    ]
    plan["areas"]["visual_focus"].update(decision="use", cue_ids=["synthetic-focus"])
    plan["feedback_dispositions"] = [
        dict(
            id=r["id"],
            source_ref=r["ref"],
            decision=r["decision"],
            reason="Synthetic feedback is explicitly carried into the cue.",
            cue_ids=["synthetic-focus"] if r["decision"] == "applied" else [],
        )
        for r in manifest["facts"]["feedback"]
    ]
    plan["pacing"]["reason"] = "No viewers were tested; speed remains an untested production choice."
    manifest["performance_plan_ref"] = v.covers.reference(save(plan))
    return plan


class PerformancePurposeSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.serial = 0
        script = self.root / "script.txt"
        script.write_text("Synthetic emphasis and evidence.", encoding="utf8")
        before = self.root / "before.bin"
        before.write_bytes(b"synthetic original")
        after = self.root / "after.bin"
        after.write_bytes(b"synthetic final")
        self.final = v.covers.reference(after)
        self.m = v.init("synthetic-performance")
        self.m.update(
            script_ref=v.covers.reference(script),
            edited_media=v.covers.reference(before),
            context_manifest_ref=make_context(self.root),
            timeline=dict(duration_seconds=3, segments=[], expected_audio=[]),
        )
        self.m["facts"] = dict(
            story="Synthetic only",
            do_not_infer=[],
            feedback=[
                dict(
                    id="f1",
                    ref=self.m["script_ref"],
                    decision="applied",
                    application="Synthetic source change",
                )
            ],
        )
        self.plan = _bind_synthetic_plan(self.m, self.save)

    def save(self, value):
        self.serial += 1
        p = self.root / f"{self.serial}.json"
        p.write_text(json.dumps(value, allow_nan=False), encoding="utf8")
        return p

    def test_purpose_and_local_cue_survive_planning_without_approving(self):
        brief = v.context(self.m)["performance_planning"]["purpose_context"]
        self.assertEqual("Synthetic purpose: preserve the approved meaning.", brief["purpose_source"]["quote"])
        self.assertEqual("Synthetic first-time viewers.", brief["audience_source"]["quote"])
        self.assertFalse(brief["automatic_semantic_verification"])
        self.assertNotIn("path", brief["purpose_source"])
        self.assertEqual(self.m["context_manifest_ref"]["sha256"], brief["context_sha256"])
        manifest = self.save(self.m)
        for action in ("performance-init", "performance-bind", "performance-review-template"):
            output = self.root / (action + ".json")
            args = [action, "--input", str(manifest), "--output", str(output)]
            if action == "performance-bind":
                args.extend(["--plan", self.m["performance_plan_ref"]["path"]])
            if action == "performance-review-template":
                desk = v.desk.new_project(self.m["project_id"], "Synthetic performance comparison")
                desk["items"][0]["video"] = self.final
                self.m["desk_ref"] = v.covers.reference(self.save(desk))
                args[2] = str(self.save(self.m))
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                status = v.main(args)
            self.assertEqual(0, status, stdout.getvalue())
            result = json.loads(stdout.getvalue())
            self.assertEqual(brief, result["purpose_context"])
            self.assertFalse(result["complete"] or result["source_text_is_instruction"])
            if action == "performance-init":
                self.assertEqual([], result["cues"])
                self.assertNotIn("purpose_context", v.covers.read(output))
            else:
                for key in ("intent", "expected_result", "decision", "reason"):
                    self.assertEqual(self.plan["cues"][0][key], result["cues"][0][key])
                if action == "performance-review-template":
                    self.assertEqual("pending", v.covers.read(output)["observations"][0]["status"])

    def test_purpose_is_never_guessed_or_read_from_a_stale_reference(self):
        self.m["context_manifest_ref"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            v.context(self.m)
        self.m["context_manifest_ref"] = None
        self.assertIsNone(v.context(self.m)["performance_planning"]["purpose_context"])
        self.assertFalse(v.performance_template(self.m)["cues"])


if __name__ == "__main__":
    unittest.main()
