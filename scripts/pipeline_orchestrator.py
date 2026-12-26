"""Run a local YAML DAG with human gates and scoped host handoffs."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

if __package__:
    from . import pipeline_lease_guard as guard
else:
    import pipeline_lease_guard as guard

BLOCKED = 2
AWAITING_HUMAN = 10
AWAITING_HOST = 11
IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,63}")


class PipelineLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        guard.require(len(mapping) == len(node.value), "Duplicate YAML mapping key")
        return mapping


def identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def read_pipeline(path):
    config = yaml.load(path.read_text(encoding="utf-8"), Loader=PipelineLoader)
    guard.require(isinstance(config, dict) and set(config) == {"version", "stages"}
                  and type(config["version"]) is int and config["version"] == 1,
                  "Expected a version 1 pipeline with stages")
    guard.require(isinstance(config["stages"], list) and config["stages"], "A pipeline needs stages")
    stages = {}
    output_paths = set()
    for item in config["stages"]:
        guard.require(isinstance(item, dict) and identifier(item.get("id")), "Invalid stage id")
        stage = {"needs": [], "outputs": [], **item}
        stage_id = stage["id"]
        kind = stage.get("kind")
        guard.require(stage_id not in stages and kind in ("human", "host", "command"),
                      f"Duplicate stage or invalid kind: {stage_id}")
        allowed = {"id", "kind", "needs", "outputs", "instruction"}
        if kind != "human":
            allowed.update({"action", "lease_seconds"})
        if kind == "command":
            allowed.add("argv")
        guard.require(set(stage) <= allowed, f"Unknown stage fields: {stage_id}")
        guard.require(strings(stage["needs"]) and len(set(stage["needs"])) == len(stage["needs"])
                      and strings(stage["outputs"]), f"Invalid dependencies or artifacts: {stage_id}")
        guard.require(isinstance(stage.get("instruction"), str) and stage["instruction"].strip(),
                      f"Missing instruction: {stage_id}")
        if kind == "human":
            guard.require(not stage["outputs"], "Human stages record approval instead of output files")
        else:
            stage.setdefault("lease_seconds", 1800)
            seconds = stage["lease_seconds"]
            guard.require(identifier(stage.get("action")) and type(seconds) is int
                          and 1 <= seconds <= 86400 and stage["outputs"],
                          f"Invalid action, lease duration, or outputs: {stage_id}")
        if kind == "command":
            guard.require(strings(stage.get("argv")) and stage["argv"],
                          f"Command requires a nonempty argv list: {stage_id}")
        for name in stage["outputs"]:
            guard.validate_artifact_name(name)
            parts = tuple(part.casefold() for part in name.split("/"))
            guard.require(not any(
                parts[:len(existing)] == existing or existing[:len(parts)] == parts
                for existing in output_paths
            ), f"Artifact paths overlap: {name}")
            output_paths.add(parts)
        stages[stage_id] = stage
    graph = {stage_id: stage["needs"] for stage_id, stage in stages.items()}
    for stage_id, needs in graph.items():
        guard.require(all(dependency in stages for dependency in needs),
                      f"Unknown dependency: {stage_id}")
    order = TopologicalSorter(graph).static_order()
    return [stages[stage_id] for stage_id in order]


@contextmanager
def mutation_lock(control):
    """Separate the process lock from replaceable state and receipt files."""
    with (control / "run.lock").open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise guard.PipelineError("Project is busy") from exc
        yield


def initialize(project, control, manifest):
    stages = read_pipeline(manifest)
    guard.require(not any((control / name).exists() for name in (guard.LOCK, guard.STATE, guard.LEASE)),
                  "Project already has pipeline records")
    lock = {"project": guard.digest(str(project)), "run_id": uuid.uuid4().hex, "stages": stages}
    state = {"lock": guard.digest(lock), "stages": {
        stage["id"]: {"status": "pending"} for stage in stages
    }}
    guard.write_record(control / guard.LOCK, lock)
    guard.write_record(control / guard.STATE, state)
    return report("initialized")


def report(status, rc=0, **details):
    print(json.dumps({"status": status, **details}, ensure_ascii=True))
    return rc


def issue_lease(control, lock, state, stage):
    issued = time.time()
    lease_id = uuid.uuid4().hex
    record = state["stages"][stage["id"]]
    record.update(status="running", lease_id=lease_id)
    guard.write_record(control / guard.STATE, state)
    lease = {
        "id": lease_id, "lock": guard.digest(lock), "stage": stage["id"], "action": stage["action"],
        "issued_at": issued, "expires_at": issued + stage["lease_seconds"],
    }
    guard.write_record(control / guard.LEASE, lease)
    return lease


def revoke_and_save(control, state, record, status):
    # Invalidate authorization before any completed/paused state becomes visible.
    (control / guard.LEASE).unlink(missing_ok=True)
    record.pop("lease_id", None)
    record["status"] = status
    guard.write_record(control / guard.STATE, state)


def human_pause(stage):
    return report("awaiting_human", AWAITING_HUMAN, stage=stage["id"],
                  instruction=stage["instruction"])


def host_pause(stage, lease):
    return report("awaiting_host", AWAITING_HOST, stage=stage["id"], action=lease["action"],
                  lease_id=lease["id"], expires_at=lease["expires_at"],
                  outputs=stage["outputs"], instruction=stage["instruction"])


def finish(project, control, state, stage, action, lease_id):
    stage_id = stage["id"]
    active = guard.verify_stage_lease(project, stage_id, action, lease_id)
    record = state["stages"][stage_id]
    record["artifacts"] = guard.fingerprint_artifacts(project, stage["outputs"])
    guard.require(time.time() < active["expires_at"], "Stage lease expired while checking outputs")
    revoke_and_save(control, state, record, "passed")


def execute_worker(project, control, lock, state, stage):
    record = state["stages"][stage["id"]]
    for name in stage["outputs"]:
        path = guard.artifact_path(project, name)
        guard.require(not path.exists() and not path.is_symlink(), f"Output already exists: {name}")
    lease = issue_lease(control, lock, state, stage)
    keep_lease = False
    try:
        rc = AWAITING_HOST
        if stage["kind"] == "command":
            guard.verify_stage_lease(project, stage["id"], stage["action"], lease["id"])
            env = dict(os.environ, PIPELINE_STAGE=stage["id"], PIPELINE_ACTION=stage["action"],
                       PIPELINE_LEASE_ID=lease["id"], PIPELINE_PROJECT=str(project),
                       PIPELINE_USER_QUOTE=record.get("user_quote", ""))
            argv = list(stage["argv"])
            if argv[0] == "{python}":
                argv[0] = sys.executable
            remaining = lease["expires_at"] - time.time()
            guard.require(remaining > 0, "Stage lease expired before worker start")
            rc = subprocess.run(argv, cwd=project, env=env, stdout=sys.stderr,
                                timeout=remaining, check=False).returncode
        if rc == AWAITING_HOST:
            guard.verify_stage_lease(project, stage["id"], stage["action"], lease["id"])
            record["status"] = "awaiting_host"
            guard.write_record(control / guard.STATE, state)
            keep_lease = True
            return host_pause(stage, lease)
        if rc == AWAITING_HUMAN:
            record.pop("user_quote", None)
            record["human_required"] = True
            revoke_and_save(control, state, record, "awaiting_human")
            return human_pause(stage)
        guard.require(rc == 0, f"Stage {stage['id']} exited with {rc}")
        finish(project, control, state, stage, stage["action"], lease["id"])
        return 0
    finally:
        if not keep_lease and record["status"] == "running":
            revoke_and_save(control, state, record, "failed")


def run(project, control, lock, state, target):
    stages = {stage["id"]: stage for stage in lock["stages"]}
    guard.require(target is None or target in stages, "Unknown target stage")
    if target:
        guard.verify_dependencies(project, lock, state, stages[target])
    active = [stage_id for stage_id, record in state["stages"].items()
              if record["status"] in {"running", "awaiting_host", "awaiting_human", "approved"}]
    guard.require(not active or target is None or target == active[0],
                  "Another stage is awaiting completion")

    order = [target] if target else active + [stage_id for stage_id in stages if stage_id not in active]
    for stage_id in order:
        stage = stages[stage_id]
        record = state["stages"][stage_id]
        status = record["status"]
        guard.verify_dependencies(project, lock, state, stage)
        if status == "passed":
            guard.require(guard.fingerprint_artifacts(project, stage["outputs"]) == record["artifacts"],
                          f"Stage artifacts changed: {stage_id}")
            continue
        if status in {"running", "awaiting_host"}:
            try:
                lease = guard.verify_stage_lease(project, stage_id, stage["action"], record["lease_id"])
            except (OSError, ValueError, KeyError, TypeError):
                revoke_and_save(control, state, record, "failed")
                raise
            guard.require(status == "awaiting_host", "Worker was interrupted; wait for its lease to expire")
            return host_pause(stage, lease)
        if status == "awaiting_human":
            return human_pause(stage)
        if stage["kind"] == "human":
            if status != "approved":
                record["human_required"] = True
                record["status"] = "awaiting_human"
                guard.write_record(control / guard.STATE, state)
                return human_pause(stage)
            guard.require(record.get("user_quote"), "Missing human confirmation")
            record.update(status="passed", artifacts={})
            guard.write_record(control / guard.STATE, state)
            continue
        rc = execute_worker(project, control, lock, state, stage)
        if rc:
            return rc
    return report("stage_passed" if target else "complete", **({"stage": target} if target else {}))


def mutate(args, project, control):
    if args.command == "init":
        return initialize(project, control, args.pipeline)
    lock, state = guard.load_run(project)
    if args.command == "run":
        return run(project, control, lock, state, args.stage)
    stage = next((item for item in lock["stages"] if item["id"] == args.stage), None)
    guard.require(stage is not None, "Unknown stage")
    guard.verify_dependencies(project, lock, state, stage)
    record = state["stages"][args.stage]
    if args.command == "approve":
        guard.require(record["status"] == "awaiting_human", "Stage is not awaiting human approval")
        guard.require(bool(args.user_quote.strip()), "An explicit human quote is required")
        record.update(status="approved", user_quote=args.user_quote)
        guard.write_record(control / guard.STATE, state)
        return report("approved", stage=args.stage)
    guard.require(record["status"] == "awaiting_host", "Stage is not awaiting a host receipt")
    finish(project, control, state, stage, args.action, args.lease_id)
    return report("stage_passed", stage=args.stage)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate").add_argument("--pipeline", required=True, type=Path)
    for name in ("init", "status", "run", "approve", "complete", "verify-lease"):
        command = commands.add_parser(name)
        command.add_argument("--project", required=True, type=Path)
        if name == "init":
            command.add_argument("--pipeline", required=True, type=Path)
        if name in {"run", "approve", "complete", "verify-lease"}:
            command.add_argument("--stage", required=name != "run")
        if name == "approve":
            command.add_argument("--user-quote", required=True)
        if name in {"complete", "verify-lease"}:
            command.add_argument("--action", required=True)
            command.add_argument("--lease-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return report("valid", stages=[stage["id"] for stage in read_pipeline(args.pipeline)])
        project = args.project.resolve()
        control = guard.control_dir(project)
        if args.command == "status":
            _, state = guard.load_run(project)
            return report("status", stages={key: entry["status"] for key, entry in state["stages"].items()})
        if args.command == "verify-lease":
            guard.verify_stage_lease(project, args.stage, args.action, args.lease_id)
            return report("authorized", stage=args.stage, action=args.action)
        if args.command == "init":
            control.mkdir(parents=True, exist_ok=True)
        with mutation_lock(control):
            return mutate(args, project, control)
    except (OSError, ValueError, KeyError, TypeError, CycleError, yaml.YAMLError,
            subprocess.SubprocessError) as exc:
        return report("blocked", BLOCKED, error=str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
