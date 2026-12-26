import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from scripts import pipeline_lease_guard as guard
from scripts import pipeline_orchestrator as engine

ROOT = Path(__file__).resolve().parents[1]


def stage(stage_id, *, kind="host", needs=(), argv=None):
    result = {"id": stage_id, "kind": kind, "instruction": f"Complete {stage_id}", "needs": list(needs)}
    if kind != "human":
        result.update(action=f"do_{stage_id}", outputs=[f"{stage_id}.txt"])
    if argv:
        result["argv"] = argv
    return result


@pytest.fixture
def workflow(tmp_path, capfd):
    project = tmp_path / "project"
    config = tmp_path / "pipeline.yaml"

    def make(stages):
        config.write_text(yaml.safe_dump({"version": 1, "stages": stages}), encoding="utf-8")
        assert call("init", "--pipeline", str(config))[0] == 0

    def call(command, *args):
        rc = engine.main([command, "--project", str(project), *args])
        return rc, json.loads(capfd.readouterr().out)

    return project, make, call


def host_submit(call, handoff):
    return call("complete", "--stage", handoff["stage"], "--action", handoff["action"],
                "--lease-id", handoff["lease_id"])


def put(project, name, contents="fixture content"):
    (project / name).write_text(contents, encoding="utf-8")


def approval(call, name, quote="I confirm this revision"):
    return call("approve", "--stage", name, "--user-quote", quote)


def test_hard_skip_and_transitive_artifact_integrity(workflow):
    project, make, call = workflow
    make([stage("deliver", needs=["review"]), stage("review", needs=["draft"]), stage("draft")])
    put(project, "draft.txt", "Pre-existing file")
    assert call("run", "--stage", "review")[0] == 2
    assert call("run", "--stage", "draft")[0] == 2
    (project / "draft.txt").unlink()
    for step in ["draft", "review"]:
        rc, handoff = call("run")
        assert (rc, handoff["stage"]) == (11, step)
        put(project, f"{step}.txt")
        assert host_submit(call, handoff)[0] == 0
    put(project, "draft.txt", "Changed behind its receipt")
    assert call("run", "--stage", "deliver")[0] == 2
    assert not (project / guard.CONTROL / guard.LEASE).exists()


def test_human_gate_stops_and_resumes(workflow):
    project, make, call = workflow
    make([stage("facts", kind="human"), stage("draft", needs=["facts"])])
    assert approval(call, "facts")[0] == 2
    assert call("run", "--stage", "draft")[0] == 2
    assert call("run")[0] == 10
    assert call("run")[0] == 10
    assert approval(call, "facts", "   ")[0] == 2
    assert not (project / guard.CONTROL / guard.LEASE).exists()
    assert approval(call, "facts")[0] == 0
    assert call("run", "--stage", "draft")[0] == 2
    rc, handoff = call("run")
    assert (rc, handoff["stage"]) == (11, "draft")


@pytest.mark.parametrize("fault", ["wrong_id", "wrong_action", "expired", "tampered", "missing"])
def test_invalid_stage_leases_fail_closed(workflow, fault):
    project, make, call = workflow
    make([stage("draft")])
    rc, handoff = call("run")
    assert rc == 11
    path = project / guard.CONTROL / guard.LEASE
    if fault == "wrong_id":
        handoff["lease_id"] = "different"
    elif fault == "wrong_action":
        handoff["action"] = "different"
    elif fault == "expired":
        payload = guard.read_record(path)
        payload.update(issued_at=time.time() - 10, expires_at=time.time() - 1)
        guard.write_record(path, payload)
    elif fault == "tampered":
        record = json.loads(path.read_text(encoding="utf-8"))
        record["payload"]["expires_at"] += 1000
        path.write_text(json.dumps(record), encoding="utf-8")
    else:
        path.unlink()
    put(project, "draft.txt")
    assert host_submit(call, handoff)[0] == 2
    assert call("status")[1]["stages"]["draft"] == "awaiting_host"
    if fault in {"expired", "tampered", "missing"}:
        assert call("run")[0] == 2
        assert call("status")[1]["stages"]["draft"] == "failed"
        assert not path.exists()


def test_command_closes_after_handoff_and_revokes_lease(workflow):
    project, make, call = workflow
    make([
        stage("draft", kind="command", argv=["{python}", "-c", "raise SystemExit(11)"]),
        stage("deliver", kind="command", needs=["draft"],
              argv=["{python}", "-c", "from pathlib import Path; Path('deliver.txt').write_text('ok')"]),
    ])
    rc, handoff = call("run")
    assert rc == 11
    assert call("run")[1]["lease_id"] == handoff["lease_id"]
    assert host_submit(call, handoff)[0] == 2
    put(project, "draft.txt", "")
    assert host_submit(call, handoff)[0] == 2
    put(project, "draft.txt")
    assert host_submit(call, handoff)[0] == 0
    assert not (project / guard.CONTROL / guard.LEASE).exists()
    assert host_submit(call, handoff)[0] == 2
    assert call("run") == (0, {"status": "complete"})
    assert call("run")[0] == 0
    assert not (project / guard.CONTROL / guard.LEASE).exists()


def test_command_human_pause_clears_lease_and_resumes(workflow):
    project, make, call = workflow
    worker = (
        "import os; from pathlib import Path\n"
        "if os.environ['PIPELINE_USER_QUOTE'] != 'Yes, continue': raise SystemExit(10)\n"
        "Path('draft.txt').write_text('approved')"
    )
    make([stage("draft", kind="command", argv=["{python}", "-c", worker])])
    assert call("run")[0] == 10
    assert not (project / guard.CONTROL / guard.LEASE).exists()
    assert approval(call, "draft", "Yes, continue")[0] == 0
    assert call("run")[0] == 0
    assert not (project / guard.CONTROL / guard.LEASE).exists()


def test_independent_target_lease_is_not_replaced(workflow):
    _, make, call = workflow
    make([stage("alpha"), stage("beta")])
    rc, handoff = call("run", "--stage", "beta")
    assert rc == 11
    assert call("run", "--stage", "alpha")[0] == 2
    assert call("run")[1]["lease_id"] == handoff["lease_id"]


def test_failed_command_revokes_lease_and_blocks_downstream(workflow):
    project, make, call = workflow
    make([stage("draft", kind="command", argv=["{python}", "-c", "raise SystemExit(7)"]),
          stage("deliver", needs=["draft"])])
    assert call("run")[0] == 2
    assert call("status")[1]["stages"] == {"draft": "failed", "deliver": "pending"}
    assert not (project / guard.CONTROL / guard.LEASE).exists()
    assert call("run", "--stage", "deliver")[0] == 2


@pytest.mark.parametrize("template", ["self-media-content.v1.yaml", "graphic-note.v1.yaml"])
def test_public_templates_complete_via_documented_cli(tmp_path, template):
    project = tmp_path / "sample project"
    script = ROOT / "scripts" / "pipeline_orchestrator.py"

    def cli(command, *args):
        proc = subprocess.run(
            [sys.executable, "-B", str(script), command, "--project", str(project), *args],
            capture_output=True, text=True, timeout=10, check=False,
        )
        return proc.returncode, json.loads(proc.stdout)

    assert cli("init", "--pipeline", str(ROOT / "config" / "pipelines" / template))[0] == 0
    for expected in [11, 10, 11, 11, 10, 0]:
        rc, receipt = cli("run")
        assert rc == expected
        if rc == 10:
            assert approval(cli, receipt["stage"])[0] == 0
        if rc == 11:
            assert cli("verify-lease", "--stage", receipt["stage"], "--action", receipt["action"],
                       "--lease-id", receipt["lease_id"])[0] == 0
            for name in receipt["outputs"]:
                put(project, name)
            assert host_submit(cli, receipt)[0] == 0
    assert not (project / guard.CONTROL / guard.LEASE).exists()


@pytest.mark.parametrize("stages", [
    [stage("first", needs=["second"]), stage("second", needs=["first"])],
    [stage("first", needs=["missing"])],
    [{**stage("first"), "outputs": ["../escape.txt"]}],
    [{**stage("first"), "outputs": ["_pipeline/run_state.json"]}],
    [stage("first"), {**stage("second"), "outputs": ["FIRST.TXT/nested"]}],
])
def test_invalid_definitions_rejected(tmp_path, stages):
    manifest = tmp_path / "bad.yaml"
    manifest.write_text(yaml.safe_dump({"version": 1, "stages": stages}), encoding="utf-8")
    assert engine.main(["validate", "--pipeline", str(manifest)]) == 2
