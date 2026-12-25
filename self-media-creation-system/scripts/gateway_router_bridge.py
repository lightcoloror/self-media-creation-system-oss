#!/usr/bin/env python3
"""Sanitized universal 7-capability router & key-reuse bridge for SMCS OSS.

Works in two modes:
  1. Standalone mode (no extra package): resolves the 6 host-agent-first presets
     against standard single-provider environment variables.
  2. MPG-backed mode: when `model-provider-gateway` is installed, delegates
     routing, keyring key reuse (`provider/<id>`), and `RC=11` handoffs to MPG.

Privacy redlines:
  - Raw `canonical-unmirrored` portraits are blocked before routing or upload.
  - Portrait background stripping and cover typography remain locked local.
  - API keys are never printed, logged, or persisted in output JSON.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from importlib import import_module
from pathlib import Path
from typing import Any

SMCS_BRIDGE_SCHEMA = "self-media.gateway-router-bridge.v1"
EXIT_AWAITING_HOST_AGENT = 11

SMCS_TO_MPG_PROVIDER: dict[str, str] = {
    "nano_banana_3": "gemini",
    "openai_gpt_image": "openai",
    "dashscope_qwen_image": "dashscope",
    "volcengine_seedream": "ark",
}

STANDALONE_ENV_VARS: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "dashscope": "DASHSCOPE_API_KEY",
    "ark": "ARK_API_KEY",
    "siliconflow": "SILICONFLOW_API_KEY",
    "minimax": "MINIMAX_API_KEY",
}

_SMCS_CAPABILITIES = ("text", "vision", "asr", "ocr", "tts", "embedding", "image_gen")

_STANDALONE_HOST_SLOTS: dict[str, dict[str, str]] = {
    "antigravity": {
        "text": "host_agent",
        "vision": "host_agent",
        "ocr": "host_agent",
        "image_gen": "host_agent",
        "asr": "online_api",
        "tts": "online_api",
        "embedding": "online_api",
    },
    "codex": {
        "text": "host_agent",
        "vision": "host_agent",
        "ocr": "host_agent",
        "image_gen": "host_agent",
        "asr": "online_api",
        "tts": "online_api",
        "embedding": "online_api",
    },
    "claude_code": {
        "text": "host_agent",
        "vision": "host_agent",
        "ocr": "host_agent",
        "image_gen": "online_api",
        "asr": "online_api",
        "tts": "online_api",
        "embedding": "online_api",
    },
    "cursor": {
        "text": "host_agent",
        "vision": "host_agent",
        "ocr": "host_agent",
        "image_gen": "online_api",
        "asr": "online_api",
        "tts": "online_api",
        "embedding": "online_api",
    },
    "headless_online": {cap: "online_api" for cap in _SMCS_CAPABILITIES},
    "strict_local": {cap: "local" for cap in _SMCS_CAPABILITIES},
}


class GatewayRouterUnavailable(RuntimeError):
    """Raised when `model-provider-gateway` is not installed."""


def _shared(module: str) -> Any:
    try:
        return import_module(f"model_provider_gateway.{module}")
    except ImportError as exc:
        raise GatewayRouterUnavailable(
            "model-provider-gateway is not installed or on PYTHONPATH"
        ) from exc


def _default_secret_store() -> Any | None:
    try:
        return _shared("secrets").KeyringSecretStore()
    except (ImportError, OSError, RuntimeError, ValueError, KeyError, AttributeError):
        return None


def validate_privacy_refs(
    ref_paths: list[str | Path] | tuple[str | Path, ...],
    *,
    background_stripped_attested: bool = False,
) -> list[str]:
    """Fail closed if a raw `canonical-unmirrored` portrait is passed for upload."""
    checked: list[str] = []
    for raw in ref_paths:
        p = Path(raw)
        norm = str(p).replace("\\", "/").casefold()
        if "canonical-unmirrored" in norm and background_stripped_attested is not True:
            raise ValueError(
                f"cover_unstripped_private_reference: {p.name}: strip background locally first"
            )
        if background_stripped_attested is not True and not any(
            tok in norm for tok in ("nobg", "stripped", "cutout", "matting")
        ):
            raise ValueError(
                f"cover_unstripped_private_reference: {p.name}: supply background_stripped attestation"
            )
        checked.append(str(p))
    return checked


def resolve_cover_api_key(
    smcs_provider_id: str,
    *,
    env_names: tuple[str, ...] | list[str] = (),
    state_dir: str | Path | None = None,
    secret_store: Any | None = None,
) -> tuple[str, str]:
    """Resolve `(api_key, source_label)` checking env vars first, then MPG keyring."""
    mpg_id = SMCS_TO_MPG_PROVIDER.get(smcs_provider_id, smcs_provider_id)
    candidates = list(env_names)
    std_env = STANDALONE_ENV_VARS.get(mpg_id)
    if std_env and std_env not in candidates:
        candidates.append(std_env)
    for env_name in candidates:
        val = os.environ.get(str(env_name), "").strip()
        if val:
            return val, f"env:{env_name}"

    try:
        catalog_mod = _shared("universal_catalog")
        s_store = secret_store if secret_store is not None else _default_secret_store()
        if s_store is None:
            return "", "missing"
        stored = s_store.get(catalog_mod.provider_secret_name(mpg_id))
    except (GatewayRouterUnavailable, ImportError, OSError, RuntimeError, ValueError, KeyError, AttributeError):
        return "", "missing"
    cleaned = str(stored or "").strip()
    if cleaned:
        return cleaned, f"gateway_keyring:{mpg_id}"
    return "", "missing"


def is_cover_provider_key_ready(
    smcs_provider_id: str,
    *,
    env_names: tuple[str, ...] | list[str] = (),
    state_dir: str | Path | None = None,
    secret_store: Any | None = None,
) -> tuple[bool, str]:
    """Check whether a cover provider key is available without exposing it."""
    key, source = resolve_cover_api_key(
        smcs_provider_id,
        env_names=env_names,
        state_dir=state_dir,
        secret_store=secret_store,
    )
    return bool(key), source


def _override_mode_for_host(
    capability: str,
    *,
    host_runtime: str | None,
    strict_local: bool,
    privacy_tier: str,
    allow_cloud_override: bool = False,
) -> tuple[str | None, bool, bool]:
    if strict_local or (privacy_tier == "sensitive" and not allow_cloud_override):
        return "local", True, False
    if not host_runtime:
        return None, False, True
    runtime_key = str(host_runtime).strip().lower()
    if runtime_key not in _STANDALONE_HOST_SLOTS:
        raise ValueError(f"unsupported host_runtime preset: {host_runtime}")
    if runtime_key == "strict_local":
        return "local", True, False
    mode = _STANDALONE_HOST_SLOTS[runtime_key][capability]
    return mode, False, runtime_key != "headless_online"


def resolve_smcs_capability(
    capability: str,
    *,
    state_dir: str | Path | None = None,
    host_runtime: str | None = None,
    strict_local: bool = False,
    privacy_tier: str = "public",
    allow_cloud_override: bool = False,
    secret_store: Any | None = None,
) -> dict[str, Any]:
    """Resolve any of the 7 capabilities via MPG when installed, else standalone."""
    cap = str(capability or "").strip().lower()
    if cap not in _SMCS_CAPABILITIES:
        raise ValueError(f"unsupported SMCS capability: {capability}")
    if strict_local or (privacy_tier == "sensitive" and not allow_cloud_override):
        return {
            "schema": SMCS_BRIDGE_SCHEMA,
            "capability": cap,
            "mode": "local",
            "dispatch_target": "local",
            "status": "ready",
            "reason": "privacy_requires_local",
            "exit_code": 0,
            "host_agent_can_take_over": False,
            "backend": "standalone",
            "gateway_decision": None,
        }
    try:
        router_mod = _shared("capability_router")
        catalog_mod = _shared("universal_catalog")
    except GatewayRouterUnavailable:
        preset = str(host_runtime or "antigravity").strip().lower()
        if preset not in _STANDALONE_HOST_SLOTS:
            raise ValueError(f"unsupported host_runtime preset: {host_runtime}") from None
        mode = _STANDALONE_HOST_SLOTS[preset][cap]
        env_providers = [
            pid for pid, env_name in STANDALONE_ENV_VARS.items() if os.environ.get(env_name, "").strip()
        ]
        if mode == "host_agent":
            status, target, reason, rc = "ready", "host_agent", None, EXIT_AWAITING_HOST_AGENT
        elif mode == "local":
            status, target, reason, rc = "ready", "local", None, 0
        elif env_providers:
            status, target, reason, rc = "ready", "online_api", None, 0
        else:
            status, target, reason, rc = "needs_configuration", None, "credential_missing", 2
        return {
            "schema": SMCS_BRIDGE_SCHEMA,
            "capability": cap,
            "mode": mode,
            "dispatch_target": target,
            "status": status,
            "reason": reason,
            "exit_code": rc,
            "host_agent_can_take_over": target == "host_agent",
            "backend": "standalone",
            "available_env_providers": env_providers,
            "gateway_decision": None,
        }

    override_mode, eff_strict, host_available = _override_mode_for_host(
        cap,
        host_runtime=host_runtime,
        strict_local=strict_local,
        privacy_tier=privacy_tier,
        allow_cloud_override=allow_cloud_override,
    )
    resolved_dir = Path(state_dir) if state_dir is not None else None
    r_store = router_mod.CapabilityRoutingStore(resolved_dir)
    p_store = catalog_mod.UniversalProfileStore(r_store.state_dir)
    s_store = secret_store if secret_store is not None else _default_secret_store()
    decision = router_mod.resolve_capability_route(
        cap,
        routing_store=r_store,
        profile_store=p_store,
        secret_store=s_store,
        privacy_tier=privacy_tier,
        host_agent_available=host_available,
        strict_local=eff_strict,
        allow_cloud_override=allow_cloud_override,
        override_mode=override_mode,
    )
    return {
        "schema": SMCS_BRIDGE_SCHEMA,
        "capability": cap,
        "mode": decision.get("effective_mode"),
        "dispatch_target": decision.get("dispatch_target"),
        "status": decision.get("status"),
        "reason": decision.get("reason"),
        "exit_code": int(decision.get("exit_code", 2)),
        "host_agent_can_take_over": decision.get("dispatch_target") == "host_agent",
        "backend": "model_provider_gateway",
        "gateway_decision": decision,
    }


def smcs_routing_status(
    *,
    state_dir: str | Path | None = None,
    host_runtime: str | None = None,
    secret_store: Any | None = None,
) -> dict[str, Any]:
    """Return 7-capability routing status plus SMCS local-only redlines."""
    try:
        router_mod = _shared("capability_router")
        catalog_mod = _shared("universal_catalog")
    except GatewayRouterUnavailable:
        capabilities = {
            cap: resolve_smcs_capability(cap, host_runtime=host_runtime)
            for cap in _SMCS_CAPABILITIES
        }
        return {
            "schema": SMCS_BRIDGE_SCHEMA,
            "backend": "standalone",
            "host_agent_preset": host_runtime or "antigravity",
            "capabilities": capabilities,
            "missing_slots": [cap for cap, row in capabilities.items() if row["status"] != "ready"],
            "locked_local_redlines": {
                "portrait_background_strip": "locked_local",
                "cover_typography": "locked_local",
            },
            "default_local_policies": {
                "portrait_background_strip": "default_local",
                "cover_typography": "default_local",
                "sensitive_privacy_tier": "default_local",
                "cloud_override_opt_in": True,
            },
            "provider_key_aliases": dict(SMCS_TO_MPG_PROVIDER),
        }

    resolved_dir = Path(state_dir) if state_dir is not None else None
    r_store = router_mod.CapabilityRoutingStore(resolved_dir)
    p_store = catalog_mod.UniversalProfileStore(r_store.state_dir)
    s_store = secret_store if secret_store is not None else _default_secret_store()
    summary = router_mod.routing_status_summary(
        routing_store=r_store,
        profile_store=p_store,
        secret_store=s_store,
    )
    return {
        "schema": SMCS_BRIDGE_SCHEMA,
        "backend": "model_provider_gateway",
        "host_agent_preset": summary["host_agent_preset"],
        "routing_revision": summary["routing_revision"],
        "capabilities": {cap: summary["slots"][cap] for cap in _SMCS_CAPABILITIES},
        "missing_slots": list(summary["missing_slots"]),
        "locked_local_redlines": {
            "portrait_background_strip": "locked_local",
            "cover_typography": "locked_local",
        },
        "default_local_policies": {
            "portrait_background_strip": "default_local",
            "cover_typography": "default_local",
            "sensitive_privacy_tier": "default_local",
            "cloud_override_opt_in": True,
        },
        "provider_key_aliases": dict(SMCS_TO_MPG_PROVIDER),
    }


def execute_smcs_cover_via_gateway(
    *,
    prompt_text: str,
    out_path: str | Path,
    ref_paths: list[str | Path] | tuple[str | Path, ...] = (),
    background_stripped: bool = False,
    state_dir: str | Path | None = None,
    host_runtime: str | None = None,
    strict_local: bool = False,
    privacy_tier: str = "public",
    allow_cloud_override: bool = False,
    authorized: bool = False,
    max_cost_usd: float = 0.0,
    transport: Any | None = None,
    ledger_path: str | Path | None = None,
    secret_store: Any | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Generate a cover master through MPG `image_gen` after privacy checks."""
    if ref_paths and (strict_local or not allow_cloud_override):
        validate_privacy_refs(ref_paths, background_stripped_attested=background_stripped)

    router_mod = _shared("capability_router")
    catalog_mod = _shared("universal_catalog")
    exec_mod = _shared("multimodal_execution")
    override_mode, eff_strict, host_available = _override_mode_for_host(
        "image_gen",
        host_runtime=host_runtime,
        strict_local=strict_local,
        privacy_tier=privacy_tier,
        allow_cloud_override=allow_cloud_override,
    )
    out_p = Path(out_path).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    resolved_dir = Path(state_dir) if state_dir is not None else None
    r_store = router_mod.CapabilityRoutingStore(resolved_dir)
    p_store = catalog_mod.UniversalProfileStore(r_store.state_dir)
    s_store = secret_store if secret_store is not None else _default_secret_store()
    result = exec_mod.execute_capability_via_router(
        capability="image_gen",
        consumer_id="content_studio",
        task="cover_image_gen",
        instruction=prompt_text,
        artifacts=tuple(ref_paths),
        output_dir=out_p.parent,
        routing_store=r_store,
        profile_store=p_store,
        secret_store=s_store,
        data_type="cover_prompt",
        privacy_tier=privacy_tier,
        host_agent_available=host_available,
        strict_local=eff_strict,
        allow_cloud_override=allow_cloud_override,
        override_mode=override_mode,
        authorized=authorized,
        max_cost_usd=float(max_cost_usd) if max_cost_usd and max_cost_usd > 0 else 0.0,
        request_id=request_id,
        transport=transport,
        ledger_path=ledger_path,
    )
    if result.get("ok") and result.get("status") == "completed":
        artifacts = list(result.get("output_artifacts") or [])
        if artifacts and artifacts[0].get("path"):
            src = Path(artifacts[0]["path"])
            if src.is_file() and src.resolve() != out_p:
                out_p.write_bytes(src.read_bytes())
                result["cover_output_path"] = str(out_p)
        elif result.get("output_text"):
            raw = str(result["output_text"]).strip()
            if raw.startswith("data:image/") and ";base64," in raw:
                _, _, b64 = raw.partition(";base64,")
                out_p.write_bytes(base64.b64decode(b64, validate=True))
                result["cover_output_path"] = str(out_p)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_status = sub.add_parser("status", help="Show 7-capability routing status and local redlines.")
    p_status.add_argument("--host-runtime", default=None)
    p_status.add_argument("--state-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.cmd == "status":
        print(
            json.dumps(
                smcs_routing_status(state_dir=args.state_dir, host_runtime=args.host_runtime),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    return 2


__all__ = [
    "EXIT_AWAITING_HOST_AGENT",
    "SMCS_BRIDGE_SCHEMA",
    "SMCS_TO_MPG_PROVIDER",
    "STANDALONE_ENV_VARS",
    "GatewayRouterUnavailable",
    "execute_smcs_cover_via_gateway",
    "is_cover_provider_key_ready",
    "resolve_cover_api_key",
    "resolve_smcs_capability",
    "smcs_routing_status",
    "validate_privacy_refs",
]

if __name__ == "__main__":
    raise SystemExit(main())
