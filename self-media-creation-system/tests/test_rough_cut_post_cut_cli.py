"""Exercise public post-cut review using FFmpeg, VKP, and synthetic evidence only."""
from pathlib import Path
import json
import shutil
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import rough_cut_checks as checks
import video_review_delivery as delivery


def command(capsys, *arguments, expected=0):
    capsys.readouterr()
    result = delivery.main([str(item) for item in arguments])
    output = json.loads(capsys.readouterr().out)
    assert result == expected, output
    return output


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory):
    siblings = ROOT.parent
    if not (siblings / "video-knowledge-pipeline/src/video_knowledge_pipeline/targeted_review.py").is_file():
        pytest.skip("Explicit public VKP source checkout is required")
    if not (siblings / "ai-video-tools-20260708/mvp-video-pipeline/src/video_creation_pipeline/execution_receipts.py").is_file():
        pytest.skip("Explicit public MVP source checkout is required")
    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg and ffprobe are required")
    root = tmp_path_factory.mktemp("post-cut-synthetic")
    source = root / "fixture.json"
    checks.write_new(source, {"synthetic_only": True, "video": "FFmpeg test pattern", "audio": "FFmpeg tone"})
    clip = root / "fixture.mp4"
    checks._mvp().execute_ffmpeg_with_receipt(
        "render",
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x96:rate=25:duration=4",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4",
         "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip)],
        [{"role": "synthetic_fixture", "path": source}], [{"role": "candidate", "path": clip}],
        root / "synthetic-render-receipt.json", timeout_s=30,
    )
    return clip


@pytest.fixture
def inputs(tmp_path, synthetic_video, monkeypatch):
    def no_private_execution(*_args, **_kwargs):
        pytest.fail("Public post-cut must not call private ASR or automatically re-encode")

    monkeypatch.setattr(checks, "run_local_vkp", no_private_execution)
    monkeypatch.setattr(checks, "render_retake_repair", no_private_execution)
    clip = tmp_path / "synthetic.mp4"
    shutil.copyfile(synthetic_video, clip)
    clip_ref = checks.ref(clip)
    fixture = tmp_path / "simulated-local-vkp"
    fixture.mkdir()
    manifest, raw, transcript, run = (fixture / name for name in ("manifest.json", "raw.json", "transcript.json", "run.json"))
    text = "A synthetic test uses red cues."
    checks.write_new(manifest, {"synthetic_only": True, "source": clip_ref})
    checks.write_new(raw, {"synthetic_only": True, "canonical_complete": True, "chunk_manifest_path": str(manifest)})
    checks.write_new(transcript, {"synthetic_only": True, "source_path": str(raw),
                                  "segments": [{"text": text, "start": 0.1, "end": 3.8}]})
    # Simulate the existing receipt shape to test integration. The tone is not
    # speech, no actual ASR is run, and this fixture is never operational evidence.
    checks.write_new(run, {"synthetic_only": True, "schema": "video_knowledge_local_video_run.v1", "ok": True,
                           "asr_run": {"execute": True, "provider": "sensevoice", "raw_output_json": str(raw)},
                           "selected_media_path": str(clip), "transcript_path": str(transcript)})
    script = tmp_path / "synthetic-script.md"
    script.write_text(text, encoding="utf8")
    timeline, identity = (tmp_path / name for name in ("timeline.json", "identity.json"))
    checks.write_new(timeline, {"source_duration_seconds": 4.0, "segments": [
        {"source_ref": clip_ref, "source_start": 0, "source_end": 4, "target_start": 0, "target_end": 4},
    ]})
    checks.write_new(identity, {"topic_title": "Synthetic topic", "video_title": "Synthetic tone", "video_id": "fixture-01"})
    flags = ("--candidate", clip, "--script", script, "--timeline", timeline,
             "--identity", identity, "--output-dir", tmp_path / "post-cut")
    return flags, run, script, clip_ref


def accept(capsys, result, output, expected=0):
    refs = result["accept_inputs"]
    return command(capsys, "post-cut-accept", "--audit", refs["audit"], "--pack", refs["pack"],
                   "--decisions", refs["decisions"], "--output", output, expected=expected)


def test_post_cut_needs_explicit_vkp_evidence_and_preserves_candidate(capsys, tmp_path, inputs):
    flags, run, _, clip_ref = inputs
    with pytest.raises(SystemExit) as error:
        delivery.main(["post-cut", *map(str, flags)])
    assert error.value.code == 2
    assert "--vkp-run" in capsys.readouterr().err
    manifest = run.parent / "manifest.json"
    original_manifest = manifest.read_bytes()
    manifest.write_text(json.dumps({"source": {**clip_ref, "sha256": "0" * 64}}), encoding="utf8")
    rejected = command(capsys, "post-cut", *flags[:-1], tmp_path / "mismatched-run",
                       "--vkp-run", run, expected=2)
    assert "vkp_run_not_for_current_encoded_rough_cut" in rejected["error"]
    manifest.write_bytes(original_manifest)
    result = command(capsys, "post-cut", *flags, "--vkp-run", run)
    assert result["status"] == "machine_review_accepted"
    assert result["candidate"] == clip_ref == checks.ref(clip_ref["path"])
    assert result["media_copies_created"] == 0 and result["media_export_authorized"] is False
    assert result["human_review_completed"] is False and result["review_page"] is None
    audit = checks.load(result["audit"])
    decoder = checks.load(checks.bound(audit["technical"]["decoder"]))
    assert decoder["status"] == "completed" and decoder["operation"] == "technical_qa"
    assert len(audit["vkp"]) == 4 and all(checks.bound(ref) for ref in audit["vkp"])
    saved = checks.load(result["accept_inputs"]["decisions"])
    assert saved["status"] == "complete" and saved["reviewer"] == checks.AUTO_REVIEWER
    accepted_path = tmp_path / "reverify.json"
    accepted = accept(capsys, result, accepted_path)
    assert accepted["review_kind"] == "machine"
    original_acceptance = accepted_path.read_bytes()
    assert accept(capsys, result, accepted_path, expected=2)["status"] == "blocked"
    assert accepted_path.read_bytes() == original_acceptance
    with pytest.raises(ValueError, match="cannot_overwrite_saved_decision"):
        checks.save_automatic_review(Path(result["audit"]), Path(result["bundle_dir"]))
    assert checks.load(result["accept_inputs"]["decisions"]) == saved


def test_post_cut_triage_pending_and_saved_decisions_are_hash_bound(capsys, tmp_path, inputs):
    flags, run, script, clip_ref = inputs
    script.write_text("A synthetic test uses blue cues.", encoding="utf8")
    result = command(capsys, "post-cut", *flags, "--vkp-run", run)
    assert result["status"] == "needs_agent_triage" and result["author_review_ready"] is False
    triage = checks.load(result["triage_template"])
    triage["reviewer"] = "Synthetic triage fixture"
    for row in triage["decisions"]:
        row.update(state="needs_author_decision", basis="The synthetic recorded words differ from the test script.")
    triage_path = tmp_path / "triage.json"
    checks.write_new(triage_path, triage)
    pending = command(capsys, "post-cut-triage", "--audit", result["audit"], "--triage", triage_path,
                      "--output-dir", tmp_path / "author-review")
    assert pending["status"] == "needs_review" and pending["human_review_completed"] is False
    assert pending["media_copies_created"] == 0 and pending["media_export_authorized"] is False
    assert Path(pending["review_page"]).is_file()
    output = tmp_path / "acceptance.json"
    assert "pending_or_needs_rework" in accept(capsys, pending, output, expected=2)["error"]
    assert not output.exists()

    vkp = delivery._import_vkp_review()
    _, pack = vkp.load_targeted_review_bundle(pending["bundle_dir"])
    assert pack["sources"][0]["path"] == clip_ref["path"]
    assert pack["sources"][0]["sha256"] == clip_ref["sha256"]
    rows = [{"review_id": row["review_id"], "decision": "pass", "note": "Synthetic decision fixture."}
            for row in pack["requests"]]
    decision_path = Path(pending["accept_inputs"]["decisions"])
    vkp.write_json(decision_path, vkp.compose_review_receipt(pack, "Synthetic test reviewer", rows))
    assert accept(capsys, pending, output)["review_kind"] == "saved_review"
    saved = checks.load(output)
    assert saved["candidate"] == clip_ref
    assert all(checks.bound(saved[role]) for role in ("candidate", "audit", "pack", "review"))

    # Even a pack and matching decision with recomputed local hashes cannot
    # substitute different cut boundaries from the hash-bound source request.
    pack_path = Path(pending["accept_inputs"]["pack"])
    original_pack, original_decisions = pack_path.read_bytes(), decision_path.read_bytes()
    pack["requests"][0]["review_end_seconds"] -= 0.05
    pack["requests"][0]["issue_end_seconds"] -= 0.05
    pack["pack_payload_sha256"] = vkp._payload_sha256(pack, "pack_payload_sha256")
    vkp.write_json(pack_path, pack)
    vkp.write_json(decision_path, vkp.compose_review_receipt(pack, "Synthetic test reviewer", rows))
    assert "projection_mismatch" in accept(capsys, pending, tmp_path / "bad-pack.json", expected=2)["error"]
    pack_path.write_bytes(original_pack)
    decision_path.write_bytes(original_decisions)

    original_script = script.read_bytes()
    script.write_bytes(original_script + b"\n")
    assert "input_changed" in accept(capsys, pending, tmp_path / "bad-source.json", expected=2)["error"]
    script.write_bytes(original_script)
    with Path(clip_ref["path"]).open("ab") as media:
        media.write(b"synthetic drift fixture")
    assert "input_changed" in accept(capsys, pending, tmp_path / "bad-media.json", expected=2)["error"]
    assert not (tmp_path / "bad-media.json").exists()


def test_deferred_retake_requires_new_candidate_evidence(capsys, tmp_path, inputs, monkeypatch):
    flags, run, _, _ = inputs
    monkeypatch.setattr(checks, "safe_retake_cuts", lambda *_: [{"start": 1.0, "end": 1.2, "reason": "Synthetic gate test"}])
    result = command(capsys, "post-cut", *flags, "--vkp-run", run)
    assert result["status"] == "needs_new_candidate_evidence" and result["proposed_retake_cut_count"] == 1
    assert checks.load(result["audit"])["applied_cuts"] == []
    assert not (tmp_path / "post-cut" / "review").exists()
    triage = tmp_path / "irrelevant-triage.json"
    checks.write_new(triage, {"synthetic_only": True})
    blocked = command(capsys, "post-cut-triage", "--audit", result["audit"], "--triage", triage,
                      "--output-dir", tmp_path / "invalid-triage", expected=2)
    assert "requires_new_candidate_evidence" in blocked["error"]
