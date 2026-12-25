"""Offline tests for SMCS OSS universal gateway router bridge."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gateway_router_bridge as bridge


def test_standalone_routing_env_and_privacy_redlines(tmp_path: Path, monkeypatch) -> None:
    for env_name in bridge.STANDALONE_ENV_VARS.values():
        monkeypatch.delenv(env_name, raising=False)

    ready, source = bridge.is_cover_provider_key_ready("dashscope_qwen_image")
    assert ready is False
    assert source == "missing"

    monkeypatch.setenv("DASHSCOPE_API_KEY", "synthetic-dash-secret-never-print")
    ready, source = bridge.is_cover_provider_key_ready("dashscope_qwen_image")
    assert ready is True
    assert source == "env:DASHSCOPE_API_KEY"
    assert "synthetic-dash-secret-never-print" not in source

    ag = bridge.resolve_smcs_capability("image_gen", host_runtime="antigravity")
    assert ag["mode"] == "host_agent"
    assert ag["exit_code"] == bridge.EXIT_AWAITING_HOST_AGENT

    claude = bridge.resolve_smcs_capability("image_gen", host_runtime="claude_code")
    assert claude["mode"] == "online_api"

    strict = bridge.resolve_smcs_capability(
        "image_gen", host_runtime="antigravity", privacy_tier="sensitive"
    )
    assert strict["mode"] == "local"

    status = bridge.smcs_routing_status(host_runtime="antigravity")
    assert status["locked_local_redlines"]["portrait_background_strip"] == "locked_local"
    assert status["locked_local_redlines"]["cover_typography"] == "locked_local"
    assert status["default_local_policies"]["cloud_override_opt_in"] is True
    assert "synthetic-dash-secret-never-print" not in json.dumps(status)

    sens_override = bridge.resolve_smcs_capability(
        "image_gen",
        host_runtime="antigravity",
        privacy_tier="sensitive",
        allow_cloud_override=True,
    )
    assert sens_override["mode"] == "host_agent"

    strict_wins = bridge.resolve_smcs_capability(
        "image_gen",
        host_runtime="antigravity",
        privacy_tier="sensitive",
        strict_local=True,
        allow_cloud_override=True,
    )
    assert strict_wins["mode"] == "local"

    raw_portrait = tmp_path / "canonical-unmirrored" / "portrait.png"
    raw_portrait.parent.mkdir(parents=True)
    raw_portrait.write_bytes(b"synthetic")
    with pytest.raises(ValueError, match="cover_unstripped_private_reference"):
        bridge.validate_privacy_refs([raw_portrait], background_stripped_attested=False)


def test_mpg_backed_cover_offline_transport_and_key_reuse(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("model_provider_gateway")
    import base64

    from model_provider_gateway.capability_router import CapabilityRoutingStore
    from model_provider_gateway.universal_catalog import (
        UniversalOnboardingService,
        UniversalProfileStore,
    )

    class _MemorySecrets:
        def __init__(self) -> None:
            self.values: dict[str, str] = {}

        def get(self, name: str) -> str | None:
            return self.values.get(name)

        def set(self, name: str, value: str) -> None:
            self.values[name] = value

    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )

    class _OfflineImageTransport:
        def execute(self, *, output_dir: Path, request_id: str, **_kwargs):
            out = output_dir / f"{request_id}.png"
            out.write_bytes(png_1x1)
            return {
                "output_text": None,
                "output_artifacts": [
                    {
                        "path": str(out),
                        "sha256": __import__("hashlib").sha256(png_1x1).hexdigest(),
                        "bytes": len(png_1x1),
                        "mime_type": "image/png",
                    }
                ],
                "usage": {
                    "status": "unknown",
                    "prompt_tokens": None,
                    "completion_tokens": None,
                    "total_tokens": None,
                },
                "estimated_cost_usd": None,
                "metadata": {},
            }

    for env_name in bridge.STANDALONE_ENV_VARS.values():
        monkeypatch.delenv(env_name, raising=False)

    secrets = _MemorySecrets()
    r_store = CapabilityRoutingStore(tmp_path)
    svc = UniversalOnboardingService(UniversalProfileStore(tmp_path), secrets)
    svc.onboard_provider("dashscope", api_key="synthetic-dash-keyring")
    ready, source = bridge.is_cover_provider_key_ready(
        "dashscope_qwen_image", state_dir=tmp_path, secret_store=secrets
    )
    assert ready is True
    assert source == "gateway_keyring:dashscope"

    svc.onboard_provider("openai", preset_id="openai-gpt-image-1", api_key="synthetic-img-secret")
    r_store.bind_slot(
        "image_gen",
        mode="online_api",
        provider_id="openai",
        preset_id="openai-gpt-image-1",
        max_cost_usd_per_call=1.0,
        daily_budget_usd=5.0,
    )
    out_png = tmp_path / "cover.png"
    res = bridge.execute_smcs_cover_via_gateway(
        prompt_text="Clean studio backdrop",
        out_path=out_png,
        state_dir=tmp_path,
        host_runtime="headless_online",
        authorized=True,
        max_cost_usd=0.25,
        secret_store=secrets,
        transport=_OfflineImageTransport(),
    )
    assert res["ok"] is True
    assert res["status"] == "completed"
    assert out_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert "synthetic-img-secret" not in json.dumps(res)
