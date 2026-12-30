# Self-media creation system: public workspace

> 中文用户请直接阅读：[中文快速上手指南（QUICKSTART_ZH.md）](QUICKSTART_ZH.md)
>
> 新手可直接复制给 AI Agent：[小白万能提示词 v4（含 Plan A / Mode B）](docs/BEGINNER_AGENT_PROMPT_ZH.md)
> [国内生图方案与公开封面交接](docs/cn-image-providers-quickstart.md)

This is the existing self-media framework in a portable workspace layout. It
selects a deliverable, audience and purpose, carries sourced feedback through
the applicable stages, and keeps research, author decisions and manual
publication boundaries distinct. No second router, database or renderer is added.

This is the reviewed first-party source edition, with private originals and
histories excluded. Its offline public-workspace suite passed 811 tests and
284 subtests, with 44 explicit skips. The complete contract checker also passed.
Read ACCEPTANCE.md for unavailable integrations and evidence boundaries; this
selected edition is not completion of the original full-project review.

## Layout

- `self-media-creation-system/`: framework scripts, schemas, templates and tests.
- `docs/content-creation-system/routing/`: the single 1.9.1 routing authority.
- `skills/`: generic first-party craft/editor contracts, without personal corpora.
- `tools/`: local metadata registry configuration and fixed public owner pins.
- `scripts/pipeline_orchestrator.py` and `config/pipelines/`: opt-in local
  stage gates for multi-step workflows, with human approvals and host receipts.

The shared `scripts/validate-content-operations.py` and
`docs/content-creation-system/operations-contract-set.v1.json` retain the existing
14-component operations contract mechanism. Public examples are explicitly
synthetic; see the operations README and PUBLIC-PROVENANCE.json. From the outer
workspace, `python scripts/validate-content-operations.py` validates only the
local synthetic contract set, without platform access or execution authority.

Legacy account/brand IDs in contracts are symbolic compatibility names, not
account identifiers or permission to impersonate an author. Use your own evidence,
identity, author confirmation and separately configured channel portfolio.

## Three steps with a host AI agent and zero local model weights

1. Open this repository in WorkBuddy, Cursor, Claude Code, or Codex. Create a
   Python 3.11+ virtual environment with `python -m venv .venv` and activate it.
   Use Python 3.12+ for the video owners that require it.
2. Run `python scripts/bootstrap_oss.py --skip-optional-local-models`. Add
   `--check-only` for a read-only preflight. Bootstrap initializes the local
   routing registry if needed and prints the shell
   command to set `SMCS_SKIP_OPTIONAL_LOCAL_MODELS=1` for subsequent commands.
   Add `--install-mpg` to opt in to the locked gateway package, then run
   `model-provider-gateway ui` to open the local Web console and onboard a provider.
3. Ask your agent to read `AGENTS.md` and start from your actual deliverable via
   `python -B self-media-creation-system/scripts/self_media_agent.py`. For a first
   run, append `capabilities` or try the synthetic `resolve` example below.
   For an `RC=11` handoff, use the current host agent's available capabilities.
   WorkBuddy can drive the same CLI as a host. Use an available route preset and
   bind a configured provider for capabilities the host cannot supply.

### Zero-local-model features and optional local components

| Route | What to install or configure |
| --- | --- |
| Topic selection, fact confirmation, draft/review contracts, local layout and manual publication desk | Core Python requirements and your host agent for editorial work. |
| Text, vision, OCR, image generation, ASR, TTS and embeddings | Use supported host capabilities or a configured online provider with the applicable approval. |
| Local media operations and cover layout | FFmpeg/FFprobe for video delivery. Classical cover matting uses NumPy/OpenCV, and layout uses local fonts. These components require zero model weights. |
| Neural matting and strict local inference | Add BiRefNet ONNX weights and runtime, RVM checkpoint and PyTorch, or the local ASR/OCR/TTS/embedding/model runtime required by the selected owner. |

The environment switch skips neural matting. BiRefNet returns a `skipped` receipt
without writing a cutout. Cover depth fusion records the skipped neural backend
and uses its classical studio matte. Review the result before using it as an
approved background-stripped reference. Sensitive routes continue to follow
their local privacy policy and explicit cloud opt-in.

## Configure an isolated local workspace

Use an existing Python 3.12+ interpreter and an independent virtual environment.
Install `requirements.txt` into that environment. From the outer workspace:

```text
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe tools/public_toolchain.py init
.venv/Scripts/python.exe tools/public_toolchain.py discover content-creation-system
```

On non-Windows systems use `.venv/bin/python`. The configuration helper creates
only an ignored local `tool-registry.json`, refuses to overwrite one, and never
clones, installs, runs owners or copies an approved channel strategy.

The fixed public owner commits are in `tools/public_toolchain.lock.json`. Obtain
only the owners needed for your chosen route, in the indicated sibling directories.
For the current synthetic cold-start tests, the QRP schema owner is needed under
`question-research-poc/`; ContentStudio core is needed under `content-studio-poc/`
for case/timing fixture bindings. Check each owner's own installation instructions.
For case/source-contract acceptance, install the fixed public owner packages in
`requirements-owners.txt` into the same venv; ContentStudio's declared Markdown
and QRP dependencies are required even when its validator is loaded from source.
The helper reports absent/unverified owners honestly. The complete pinned Git
installation path has not been tested on this Windows host; acceptance uses the
same reviewed public wheels and separately materialized public source trees.

## Existing entry points

From `self-media-creation-system/`, using the same environment:

```text
python scripts/self_media_agent.py capabilities
python scripts/self_media_agent.py doctor
python scripts/self_media_agent.py resolve --request fixtures/agent-entry/moments-short-post.request.json
python scripts/self_media_agent.py operations
```

These commands inspect metadata or resolve a synthetic route. `routing_ready` and
`metadata_contracts_ready` do not mean that content was written, evidence verified,
an external owner ran, or a human approved publication. With the indicated public
source owners configured, `python scripts/check_self_media_contracts.py --no-tests`
runs the existing complete public contract checker. `python -m pytest
self-media-creation-system/tests tests tools/test_public_toolchain.py` from the
outer workspace runs the public suite; explicitly missing owners remain skipped
or blocked, rather than being replaced by fabricated implementations.

Use purpose/audience/current-body references and stage duties from the current
context manifest. Carry the same sourced feedback into stage reviews. Choose the
applicable route; the canonical order is not a universal checklist. A transport
receipt cannot establish prose quality, emotion, author agreement or audience effect.

## Public scope and limitations

Private manuscripts, recordings, customer/health data, personal voice corpora,
real account portfolios, STATE, private inventories and operational receipts are
excluded. Two newly invented fixtures replace excluded working examples; their
confirmed/verified enum values are artificial unit-test states only.

Read [public owner boundaries](docs/public-owner-boundaries.md). The complete first-party MVP owner is separately published and pinned; it is
not bundled into this workspace. local-rough-cut P0 is not a substitute.
Missing owner code or evidence blocks the corresponding route. No live model,
service, UI, real media, customer contact or platform publication was validated.

First-party public edition: Apache-2.0. Retained MIT notices are in `licenses/` and
`NOTICE`. Third-party Skills, gallery assets, fonts, music, models and binaries are
not distributed. See `SCAN-FINDINGS.json` for exact synthetic scanner exceptions;
default secret rules remain enabled. A clean scan is not proof of complete review.

The ContentStudio pin includes the source/installed WeChat formatter adapter.
Its separate external renderer is optional and not cloned or installed by
this framework. Main source, shared operations, selected source contracts and
synthetic feedback handoffs reuse the existing mechanisms. Platform publishing
is manual; actual content, evidence, authorship and channel authorization
must be supplied and reviewed for each use.

## Public video owner connection (0.1.1)

The existing lock now selects Studio v0.1.3, VKP v0.1.2 and full first-party MVP
v0.8.1. Keep the indicated owner directory names; MVP installs as
`video-creation-pipeline`, not as a package called `mvp-video-pipeline`. The
optional requirements file pins those same public source commits. Its Git
installation route remains unverified on this Windows host; local acceptance
uses reviewed wheels and actual public Git objects/bytes.

`tools/public_toolchain.py init` still only writes the existing local registry,
refuses an existing one and does not clone/install/launch an Owner. `discover`
checks checkout identity separately from runtime. A source checkout matching its
pin is not approval to render, call models, handle private data or publish.

The public Governance v0.1.1 contract distribution is at
`https://github.com/lightcoloror/codex-local-governance-oss`, commit
`ba0bca6632979a35881583d531f4637593e2e66c`; its root bundle digest is
`cf97adbb27a97bee1fb846954721f671e1a922a2a2f3b7e130f234cdac652994`.
It is an optional metadata reference, not a newly registered execution Owner.
Its native review-packet integrations remain undistributed. P1 of
local-rough-cut remains outside this release and requires separate user review.

The pinned VKP also supplies the existing subtitle coverage consumer required
by the main video delivery path. The bounded synthetic composition passed
95 tests and 58 subtests; one explicit browser regression was not run. This
does not prove the separate VKP context-manifest script integration or any
real-media/author/platform outcome. Those limits remain visible in the Owner
boundaries and acceptance record.

## Native context and draft/cue owner pins (0.1.2)

The existing lock now selects VKP v0.1.3 and ContentStudio v0.1.4, alongside
full MVP v0.8.1. VKP's installed context decision API has eight native synthetic
handoff tests; Studio's four draft/cue adapters have66 Python checks and a
bounded2-second MP4/ASS native test. These separate Owner results are not a
claim that every command or complete private workflow has run here. The main
registry still reports runtime_verified=false until actual per-use evidence.
No Owner is cloned/installed/launched by discovery. The existing prerequisites,
purpose/fact/privacy/author gates and separate rough-cut P1 review remain.

For video routes, use Python >=3.12 and install the selected Owners' declared dependencies into the chosen environment. A clean pinned source checkout does not supply packages such as psutil by itself; the toolchain initializer performs no dependency installation.

## Current Studio Owner pin (0.1.4)

The existing lock selects released Studio0.1.8, including the existing synthetic
feedback intake, offline CMS/diagram contracts and explicit-runtime handdraw
planning adapters. Studio's scoped source/native/install receipts are separate
Owner evidence. No upstream gallery/image/style-index payload is bundled there;
the attribution license and unverified legacy rights remain explicit.

Main resolver/runtime source is unchanged. Discovery remains
runtime_verified=false; no command, browser, model, image generation, cleanup or
publication is launched/authorized by a source pin. Original research/author/
privacy/platform boundaries and separately review-gated rough-cutP1 remain.

## Historical provenance and unbundled references

`PROVENANCE.json` preserves 508 selected-file hashes from public snapshot
`34f6c1322391bc92253d763b9e03677402a2b869`; all 508 match that snapshot.
It is historical source provenance, not a current-tree integrity manifest.
For later revisions, use the chosen Git commit and tree. Original source hashes
and attribution are retained; they do not prove later runtime or rights approval.

Some historical validation/research records, operator brand/editing contracts,
and operator-dependent instructions are not distributed. The named
commercial-medical-insurance topic discovery card and the local grill-me
upstream/adaptation notes are now provided as public method references, adapted
from current first-party working Markdown with explicit source and adaptation
qualifications. The topic card keeps its commercial-medical-insurance scope,
search expressions and filter conditions, but replaces a private hardcoded
research-ledger path with an operator-provided authorized research
workspace/ledger. The grill-me note corrects the current upstream wording and
records that the exact historical local adoption revision is unverified; the
current MIT license does not prove an older adoption pin. Neither reference is
a claimed historical Git blob, and neither was verified as a live research or
interview run. Historical validation/research reports and operator-dependent
instructions remain unbundled and require the applicable external material.
The public adaptation was prepared on 2026-11-08 with DeepSeek Harness
(observed runtime ID deepseek-flash; precise internal version unverified);
original method authorship and the 2026-07-22 review date are unchanged.
Fewer broken links do not mean those methods, historical checks or real content
workflows were verified.

## Synthetic 50590 Fixture Generator

A portable fixture generator reproduces the byte-stable synthetic 50590 owner-review fixtures:

- Script: [`self-media-creation-system/scripts/generate_content_contract_50590_fixtures.py`](self-media-creation-system/scripts/generate_content_contract_50590_fixtures.py)
- Test Suite: [`self-media-creation-system/tests/test_portable_50590_generator.py`](self-media-creation-system/tests/test_portable_50590_generator.py)
- Shipped Baseline: [`self-media-creation-system/fixtures/declared-synthetic-baseline.json`](self-media-creation-system/fixtures/declared-synthetic-baseline.json)
- Documentation: [`docs/content-creation-system/portable-50590-generator.md`](docs/content-creation-system/portable-50590-generator.md)
- Provenance: [`FIXTURE_GENERATOR_PROVENANCE.json`](FIXTURE_GENERATOR_PROVENANCE.json)

### Usage

Run the 12-test suite directly from the repository root:
```
python self-media-creation-system/tests/test_portable_50590_generator.py -f
```

Generate fixtures into a target directory:
```
python self-media-creation-system/scripts/generate_content_contract_50590_fixtures.py --baseline self-media-creation-system/fixtures/declared-synthetic-baseline.json --output-dir <output-directory>
```

Scope is strictly synthetic fixture reproduction under Apache-2.0; it confers no production publishing authority or live workflow approval.


### Local publication platform panel runner source

The unchanged local panel browser runner is available with an existing synthetic fixture builder and an [operator guide](self-media-creation-system/docs/publication-platform-panels-runner.md). This source edition has syntax and dependency checks only; browser assertions, media playback, actual accounts and publishing remain unverified.


### Current local publication-project regression source

[Runner and boundary guide](self-media-creation-system/docs/current-projects-browser-runner.md): existing page/data comparison and editing assertions, with full-manifest preflight before output/browser work. Requires caller-supplied synthetic pages/data and external Playwright/Edge. Source-only batch: syntax checked; Node test runner was blocked by spawn EPERM before test cases; browser and full context-chain behavior remain unverified.


### Archived CTA Review Browser Reference
Documentation for the legacy CTA review browser regression script is available in [cta-review-browser.md](self-media-creation-system/docs/cta-review-browser.md). This archived source reflects historical DOM contracts; neither browser runtimes nor compatible fixtures are bundled, and execution remains unverified.

## Browser regression source collection

Five existing browser-regression sources retain their current, legacy and optional
branches. See [the source collection guide](self-media-creation-system/docs/browser-regression-source-collection.md)
for exact arguments, synthetic scenario requirements and unverified runtime limits.
This addition does not claim browser acceptance or publication readiness.

### Legacy Browser Smoke Reference
Reference documentation for the legacy cover PK layout verification script is located at [cover-design-browser-source.md](self-media-creation-system/docs/cover-design-browser-source.md). This documentation covers a legacy, source-only script. Browser runtimes, fixtures, and execution environments remain unverified; no runtime installation, account credentials, or actual publication readiness is provided or claimed.

## Universal 7-capability routing

See [docs/UNIVERSAL-CAPABILITY-ROUTING.md](docs/UNIVERSAL-CAPABILITY-ROUTING.md).
Works standalone with host-agent presets and env vars, or optionally with
[`model-provider-gateway-oss`](https://github.com/lightcoloror/model-provider-gateway-oss)
(`70ca30dddf00f7dcbdf2103a27457f55d117e643`, AGPL-3.0-only) for the 23-provider
Web console and single-key OS keyring reuse. Sensitive inputs default to local
and accept explicit `allow_cloud_override=True` opt-in (`strict_local=True`
always forces local).

## About the Author

I’m [Bingcan (Lucas) Huang](https://tuyujia.com.cn/acan/), an insurance broker with a background in Chinese medicine who builds software with AI in his spare time.

You can also browse [my other tools](https://tuyujia.com.cn/acan/tools.html) or read [how I got here](https://tuyujia.com.cn/acan/cv/index.html).
