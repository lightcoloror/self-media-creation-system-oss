# Universal 7-Capability Routing (Host-Agent-First + Single-Key Reuse)

`self-media-creation-system/scripts/gateway_router_bridge.py` connects SMCS to
unified 7-capability routing (`text`, `vision`, `asr`, `ocr`, `tts`, `embedding`,
`image_gen`) without modifying private local workflows or leaking secrets.

## Usage

```bash
python self-media-creation-system/scripts/gateway_router_bridge.py status --host-runtime antigravity
```

- **Standalone mode** (no extra package required): resolves host presets
  (`antigravity`, `codex`, `claude_code`, `cursor`, `headless_online`,
  `strict_local`) and checks single-provider environment variables
  (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `DASHSCOPE_API_KEY`, `ARK_API_KEY`,
  `SILICONFLOW_API_KEY`, `MINIMAX_API_KEY`).
- **Optional `model-provider-gateway` mode**: reuses provider keys stored once
  in the OS keyring (`provider/<provider_id>`), supports `RC=11`
  (`AWAITING_HOST_AGENT`) handoffs, and gates `online_api` calls with explicit
  `authorized=True` and cost ceilings.

## Privacy & Quality Redlines

- Raw `canonical-unmirrored` portraits are blocked before routing or upload.
- Portrait background stripping and cover typography remain locked local.
- API keys are never echoed, logged, or persisted in JSON outputs.
