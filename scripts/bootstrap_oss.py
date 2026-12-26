#!/usr/bin/env python3
"""Check boot prerequisites and install the requested OSS Python packages."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 11)
MPG = "model-provider-gateway"
SKIP_MODELS = "SMCS_SKIP_OPTIONAL_LOCAL_MODELS"


def _routing_status():
    scripts = str(ROOT / "self-media-creation-system" / "scripts")
    previous_bytecode_setting = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, scripts)
    try:
        from gateway_router_bridge import smcs_routing_status

        return smcs_routing_status()
    finally:
        sys.path.remove(scripts)
        sys.dont_write_bytecode = previous_bytecode_setting


def _mpg_pin() -> tuple[str, str]:
    with (ROOT / "tools" / "public_toolchain.lock.json").open(encoding="utf-8") as stream:
        lock = json.load(stream)
    if lock["schema_version"] != "public-toolchain-lock.v1":
        raise ValueError("Unsupported public toolchain lock schema.")
    entry = lock["tools"][MPG]
    repo, commit = entry["repository"], entry["commit"]
    url = urlsplit(repo)
    if (
        url.scheme != "https"
        or url.netloc != "github.com"
        or not re.fullmatch(r"/[\w.-]+/[\w.-]+", url.path)
        or url.query
        or url.fragment
        or not re.fullmatch(r"[0-9a-f]{40}", commit)
    ):
        raise ValueError("Invalid MPG repository or commit in public toolchain lock.")
    return repo, commit


def main(
    argv: list[str] | None = None,
    *,
    which=shutil.which,
    runner=subprocess.run,
    status=_routing_status,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Check without installing packages.")
    parser.add_argument(
        "--skip-optional-local-models", action="store_true",
        help="Print the switch for skipping optional local inference in subsequent commands.",
    )
    parser.add_argument("--install-mpg", action="store_true", help="Install the pinned optional gateway.")
    args = parser.parse_args(argv)
    if sys.version_info[:2] < MIN_PYTHON:
        print("Python 3.11 or newer is required.", file=sys.stderr)
        return 1

    try:
        repo, commit = _mpg_pin()
    except (OSError, ValueError, KeyError, TypeError):
        print("Cannot read the MPG pin from tools/public_toolchain.lock.json.", file=sys.stderr)
        return 1

    print(f"Python {sys.version.split()[0]}")
    for command in ("ffmpeg", "ffprobe"):
        print(f"{command}: {'found on PATH' if which(command) else 'missing; required for video delivery'}")

    if not args.check_only:
        if args.install_mpg and not which("git"):
            print("Git is required on PATH for --install-mpg.", file=sys.stderr)
            return 1
        pip = [sys.executable, "-m", "pip", "install"]
        try:
            runner([*pip, "-r", str(ROOT / "requirements.txt")], check=True)
            if args.install_mpg:
                git_repo = repo.removesuffix(".git") + ".git"
                runner([*pip, f"{MPG} @ git+{git_repo}@{commit}"], check=True)
        except (OSError, subprocess.CalledProcessError):
            print("Package installation failed. See pip output above.", file=sys.stderr)
            return 1
        registry = ROOT / "tool-registry.json"
        if not registry.exists():
            try:
                runner([sys.executable, "-B", str(ROOT / "tools" / "public_toolchain.py"), "init"], check=True)
            except (OSError, subprocess.CalledProcessError):
                # Another bootstrap may have created the registry since the existence check.
                if not registry.is_file():
                    print("Could not initialize the local tool registry.", file=sys.stderr)
                    return 1
    elif not (ROOT / "tool-registry.json").is_file():
        print("Local tool registry is missing; run bootstrap without --check-only to initialize it.")

    try:
        bridge = status()
        backend = bridge["backend"]
        if backend not in {"standalone", "model_provider_gateway"}:
            raise ValueError("Unknown routing backend.")
        missing_slots = bridge["missing_slots"]
    except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError):
        print("Routing bridge status is unavailable. Check the local gateway configuration.", file=sys.stderr)
        return 1

    print(f"Routing bridge: {backend}; missing slots: {', '.join(missing_slots) or 'none'}")
    if args.install_mpg and not args.check_only and backend != "model_provider_gateway":
        print("The installed gateway could not be loaded by the routing bridge.", file=sys.stderr)
        return 1
    if args.skip_optional_local_models:
        if os.name == "nt":
            print(f"Skip optional matting models in this PowerShell session: $env:{SKIP_MODELS} = '1'")
        else:
            print(f"Skip optional matting models in this shell: export {SKIP_MODELS}=1")
    if backend == "standalone":
        print("For the optional Web console, first rerun bootstrap with --install-mpg.")
    print("Open the Web console and onboard a provider: model-provider-gateway ui")
    print("CLI onboarding: model-provider-gateway router onboard <provider>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
