import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from scripts import bootstrap_oss


@pytest.mark.parametrize("backend", ["standalone", "model_provider_gateway"])
def test_check_only_never_installs_or_starts_console(backend, capsys):
    which = Mock(side_effect=lambda command: "/bin/ffmpeg" if command == "ffmpeg" else None)
    runner = Mock()
    status = Mock(return_value={"backend": backend, "missing_slots": ["asr"]})

    assert bootstrap_oss.main(
        ["--check-only", "--install-mpg", "--skip-optional-local-models"],
        which=which, runner=runner, status=status,
    ) == 0
    runner.assert_not_called()
    status.assert_called_once_with()
    assert [call.args[0] for call in which.call_args_list] == ["ffmpeg", "ffprobe"]
    output = capsys.readouterr().out
    assert "ffprobe: missing" in output
    assert "SMCS_SKIP_OPTIONAL_LOCAL_MODELS" in output
    assert "model-provider-gateway ui" in output
    assert ("rerun bootstrap with --install-mpg" in output) == (backend == "standalone")


@pytest.mark.parametrize("install_mpg", [False, True])
def test_install_uses_core_requirements_and_opt_in_pin(install_mpg, tmp_path, monkeypatch):
    calls = []
    repo, pin = bootstrap_oss._mpg_pin()
    owner_requirements = bootstrap_oss.ROOT / "requirements-owners.txt"
    (tmp_path / "tools").mkdir()
    shutil.copy(bootstrap_oss.ROOT / "tools" / "public_toolchain.lock.json", tmp_path / "tools")
    monkeypatch.setattr(bootstrap_oss, "ROOT", tmp_path)

    def runner(command, *, check):
        assert check
        calls.append(command)

    def status():
        assert len(calls) == 2 + install_mpg
        backend = "model_provider_gateway" if install_mpg else "standalone"
        return {"backend": backend, "missing_slots": []}

    assert bootstrap_oss.main(
        ["--install-mpg"] if install_mpg else [],
        which=lambda command: command, runner=runner, status=status,
    ) == 0
    pip = [sys.executable, "-m", "pip", "install"]
    assert calls[0] == [*pip, "-r", str(bootstrap_oss.ROOT / "requirements.txt")]
    assert calls[-1] == [sys.executable, "-B", str(tmp_path / "tools" / "public_toolchain.py"), "init"]
    if install_mpg:
        requirement = f"model-provider-gateway @ git+{repo.removesuffix('.git')}.git@{pin}"
        assert calls[1] == [*pip, requirement]
        assert f"# {requirement}" in owner_requirements.read_text(encoding="utf-8").splitlines()


def test_failed_install_stops_before_bridge_check():
    runner = Mock(side_effect=subprocess.CalledProcessError(1, "pip"))
    status = Mock()
    assert bootstrap_oss.main(
        ["--install-mpg"], which=lambda command: command, runner=runner, status=status,
    ) == 1
    runner.assert_called_once()
    status.assert_not_called()


def test_cold_start_initializes_registry_once(tmp_path, monkeypatch):
    root = bootstrap_oss.ROOT
    for relative_path in (
        "tools/public_toolchain.py",
        "tools/public_toolchain.lock.json",
        "docs/public-owner-boundaries.md",
    ):
        target = tmp_path / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative_path, target)
    (tmp_path / "self-media-creation-system").mkdir()
    monkeypatch.setattr(bootstrap_oss, "ROOT", tmp_path)
    registry = tmp_path / "tool-registry.json"
    init_calls = []

    def runner(command, *, check):
        if command[-1] == "init":
            subprocess.run(command, check=check, capture_output=True)
            init_calls.append(command)

    def status():
        return {"backend": "standalone", "missing_slots": []}

    options = {"which": lambda command: command, "runner": runner, "status": status}
    assert bootstrap_oss.main(["--check-only"], **options) == 0
    assert not registry.exists()
    assert bootstrap_oss.main([], **options) == 0
    assert registry.is_file()
    original = registry.read_bytes()
    assert bootstrap_oss.main([], **options) == 0
    assert registry.read_bytes() == original
    assert len(init_calls) == 1
