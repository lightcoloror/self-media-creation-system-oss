"""Shared checks for local pipeline stage leases and artifact receipts."""

import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path, PurePosixPath

CONTROL = "_pipeline"
LOCK = "pipeline.lock.json"
STATE = "run_state.json"
LEASE = "stage_lease.json"


class PipelineError(ValueError):
    """A workflow prerequisite or integrity check failed."""


def require(condition, message):
    if not condition:
        raise PipelineError(message)


def digest(payload):
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def write_record(path, payload):
    # Replace atomically so read-only guards never see a partially written record.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(json.dumps(
                {"payload": payload, "sha256": digest(payload)}, ensure_ascii=False, indent=2
            ).encode("utf-8"))
            stream.close()
            os.replace(temporary, path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def read_record(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(record, dict) and isinstance(record.get("payload"), dict),
            f"Invalid record: {path.name}")
    payload = record["payload"]
    require(digest(payload) == record.get("sha256"), f"Record changed: {path.name}")
    return payload


def control_dir(project):
    project = Path(project).resolve()
    control = project / CONTROL
    require(control.resolve() == control, "Control directory must be inside the project")
    return control


def load_run(project):
    control = control_dir(project)
    lock = read_record(control / LOCK)
    state = read_record(control / STATE)
    require(lock.get("project") == digest(str(control.parent)), "Wrong project for lock")
    require(state.get("lock") == digest(lock), "State does not belong to this lock")
    return lock, state


def validate_artifact_name(name):
    require(isinstance(name, str) and name, "Artifact path must be a nonempty string")
    path = PurePosixPath(name)
    require(not path.is_absolute() and path.as_posix() == name and "\\" not in name,
            f"Artifact must be a normalized relative path: {name}")
    require(path.parts and path.parts[0].casefold() != CONTROL and all(
        part not in {".", ".."} and not part.endswith((".", " ")) and
        not any(char in part for char in '<>:"|?*') for part in path.parts
    ), f"Invalid artifact path: {name}")


def artifact_path(project, name):
    validate_artifact_name(name)
    project = Path(project).resolve()
    path = project / name
    require(path.resolve() == path, f"Artifact path redirects: {name}")
    return path


def fingerprint_artifacts(project, names):
    fingerprints = {}
    for name in names:
        path = artifact_path(project, name)
        require(path.is_file() and not path.is_symlink(), f"Missing regular artifact: {name}")
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size > 0, f"Empty artifact: {name}")
            fingerprints[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return fingerprints


def verify_dependencies(project, lock, state, stage):
    stages = {item["id"]: item for item in lock["stages"]}
    pending = list(stage["needs"])
    checked = set()
    while pending:
        predecessor = pending.pop()
        if predecessor in checked:
            continue
        record = state["stages"][predecessor]
        definition = stages[predecessor]
        require(record["status"] == "passed", f"Prerequisite has not passed: {predecessor}")
        if definition["kind"] == "human" or record.get("human_required"):
            require(isinstance(record.get("user_quote"), str) and record["user_quote"].strip(),
                    f"Missing human confirmation: {predecessor}")
        require(fingerprint_artifacts(project, definition["outputs"]) == record.get("artifacts"),
                f"Prerequisite artifacts changed: {predecessor}")
        checked.add(predecessor)
        pending.extend(definition["needs"])


def verify_stage_lease(project, stage_id, action, lease_id, *, now=None):
    """Verify a worker's active lease before a protected local action."""
    lock, state = load_run(project)
    lease = read_record(control_dir(project) / LEASE)
    stage = next((item for item in lock["stages"] if item["id"] == stage_id), None)
    require(stage is not None, "Unknown stage")
    record = state["stages"][stage_id]
    require(record["status"] in {"running", "awaiting_host"}, "Stage has no active lease")
    require(lease.get("lock") == digest(lock) and lease.get("stage") == stage_id
            and lease.get("id") == lease_id == record.get("lease_id") and bool(lease_id),
            "Lease does not match the active stage and attempt")
    require(lease.get("action") == action == stage.get("action"), "Action is outside the lease")
    instant = time.time() if now is None else now
    require(lease["issued_at"] <= instant < lease["expires_at"], "Stage lease expired or not yet valid")
    if record.get("human_required"):
        require(record.get("user_quote"), "Missing human confirmation")
    verify_dependencies(project, lock, state, stage)
    return lease
