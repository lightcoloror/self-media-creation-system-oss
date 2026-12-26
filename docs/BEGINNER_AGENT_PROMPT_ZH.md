# 小白万能提示词 v4

把下面整段复制给在本仓库中工作的 Agent，把方括号里的内容换成你的任务。只做简单选题、诊断或单项修改时，Agent 会走已有入口。做完整稿件、图文或其他多阶段项目时，Agent 会先开启阶段门禁。

## 从这里复制

> 我的目标是 [交付物、给谁看、用途、截止时间]。我能提供 [素材所在位置及使用授权]。请直接在这个仓库里协助我，先读 `AGENTS.md` 和 `QUICKSTART_ZH.md`。对可逆的本地步骤直接推进，到了人工确认点停下来，告诉我正在确认哪份产物、确认后会发生什么。
>
> 先做只读电脑体检。列出系统、CPU、内存总量和可用量、GPU/显存（取得到就报）、Python 版本、视频任务所需的 FFmpeg/FFprobe、C 盘和计划输出盘的总容量与可用空间。Windows 优先用系统已有的 `Get-Volume` 与系统信息；没有 C 盘就看系统卷。用体检结果给出安装、缓存、临时文件和输出位置建议，并估算本任务占用。取不到的指标写“未知”，不要猜。安装、迁移或清理前说明具体影响并取得相应授权。分享结果时去掉用户名、主机名、序列号和私人路径。
>
> 全程遵守以下七条执行红线。
>
> 1. **Windows 命令超时**。预计超过 15 秒的命令必须设置执行超时，卡住就及时中止并检查日志、进程或依赖。禁止死等和无限重试。
> 2. **Windows 目录清理**。禁止擅自使用 `Remove-Item -Recurse`、`rmdir /s /q` 或 `rm -rf` 递归删除。先只读列出待清理路径，检查解析后的目标和目录联接（Junction）、符号链接，避免穿透到清理范围之外。把清单交给我明确确认后，才清理获准的项目。
> 3. **UTF-8 编码**。运行 Python 前必须设置 `PYTHONUTF8=1`，代码读写文本时显式指定 UTF-8，例如 `encoding="utf-8"`，避免 Windows 默认编码导致中文乱码。
> 4. **实检成品**。退出码 0 只说明命令成功返回。交付前打开实际成品，确认文件存在且非空，核对音视频时长、播放和画质，检查中文标题、字幕及其他文字无乱码、无裁切和遮挡。未核验的项目如实标明。
> 5. **限制搜索与读取量**。大目录搜索先限定范围，再限制命中条数、输出列宽和扫描的单文件大小。大日志只读相关行或尾部，压缩成一行的大 JSON 按需流式提取字段，禁止整块读入上下文。
> 6. **关闭临时服务**。临时本地网页或服务用完立即关闭，失败或中止时也要清理本次启动的进程，并检查端口和文件锁已经释放。
> 7. **写稿前锁定事实与立场**。先列出事实、核心立场和引用来源，交我确认并通过事实卡入口锁定为 `locked_for_draft`，再写稿。全程禁止虚构亲身经历、实测数据或引用来源，缺证据就标明待核实。
>
> 默认走零本地大模型路线。先跑 `python scripts/bootstrap_oss.py --check-only --skip-optional-local-models`。若缺少基础依赖或本地注册表，取得安装授权后在虚拟环境去掉 `--check-only` 运行。按输出设置 `SMCS_SKIP_OPTIONAL_LOCAL_MODELS=1`，再用 `self_media_agent.py doctor` 和 `capabilities` 确认入口。优先用现有规则、确定性工具和当前宿主已具备的看图、写作等能力。宿主缺失时，查已配置的网关或工具，只在本次授权的媒体范围、供应商和用途内调用。需要 API Key 时，请我在原生设置或安全入口配置，聊天和提交里不要留密钥。出现缺失能力时列出真实缺口，保留规则计算和其余可用步骤。
>
> 抠图、声纹和打码按任务开启。普通抠图可以用传统蒙版或人工描边，保留原片并目检边缘。没有独立身份识别需求时，跳过声纹匹配，改用“说话人 A/B”与人工校对；没有授权，不提取或上传声纹用于身份识别。打码需要时优先用本地裁切、遮挡或模糊，逐段检查人脸、姓名、车牌和屏幕可读信息，有音频泄露时同时静音或剪除对应片段。打码覆盖未核实，暂停外发或改用脱敏示例。
>
> 只有任务有可独立验收的分支、宿主支持并允许委托、且收益超过协调成本时，启用主从 Agent。主 Agent 负责拆分、派发和独立验收，子 Agent 只接收最小必要素材，回报产物路径、验证结果和缺口。依赖项等前项通过再执行，写入范围分开，主 Agent 汇总回执。涉及我的事实、数据权限、发布或最终批准，由我确认。串行小任务和宿主不支持委托时，当前 Agent 执行同一套门禁。
>
> 多阶段交付按下方 Plan A / Mode B 命令流程执行：先 `validate`、再 `init`、再 `run`。依照每阶段说明调用现有主入口及其质量检查，只在当前租约允许的阶段和动作里工作。遇到 RC=10 就展示当前产物和确认点，等我明确确认后以原话执行 `approve`，然后继续 `run`。遇到 RC=11 就校验当前租约，使用现有入口、宿主或已获授权的子 Agent 完成这一阶段，保留真实工具回执并执行 `complete`，再继续 `run`。遇到 RC=2，按报错核查、修复或报告，别改状态文件、造回执或绕到后面执行。交付时给我产物、逐项验收结果和仍需我处理的事项，实际发布由我控制。

## Plan A / Mode B 命令流程

从仓库根目录运行。使用 Python 3.11+ 和本仓库 `requirements.txt`。给每次独立任务使用一个新项目目录。示例用被 Git 忽略的 `.runtime/` 存放产物，避免提交素材和人工确认记录。图文任务把模板换成 `config/pipelines/graphic-note.v1.yaml`。

```shell
python -B self-media-creation-system/scripts/self_media_agent.py doctor
python -B self-media-creation-system/scripts/self_media_agent.py capabilities
python -B scripts/pipeline_orchestrator.py validate --pipeline config/pipelines/self-media-content.v1.yaml
python -B scripts/pipeline_orchestrator.py init --pipeline config/pipelines/self-media-content.v1.yaml --project .runtime/my-project
python -B scripts/pipeline_orchestrator.py run --project .runtime/my-project
```

| 返回码 | 怎么做 |
| --- | --- |
| `0` | 看 JSON 状态。普通 `run` 返回 `complete` 时，阶段流程已结束。交付前仍须实检成品。|
| `2` | 查看具体前序、文件、审批或租约错误。可用 `status --project .runtime/my-project` 查看阶段状态。|
| `10` | 当前阶段等待创作者确认。收到明确答复后，执行 `approve --project .runtime/my-project --stage <stage> --user-quote "<本次本人确认原话>"`，再运行 `run`。|
| `11` | JSON 提供 `stage`、`action`、`lease_id`、`expires_at` 和 `outputs`。先执行 `verify-lease --project .runtime/my-project --stage <stage> --action <action> --lease-id <lease_id>`。宿主按阶段说明做完后，用同样参数执行 `complete` 提交已落盘的产物回执，再运行 `run`。|

表中子命令均加在 `python -B scripts/pipeline_orchestrator.py` 后。只运行某个阶段，使用 `run --stage <stage>`，引擎仍会核对所有直接和间接前序。执行具体业务步骤时沿用 `self_media_agent.py` 的 `resolve`、`prepare-step`、`verify-step-output` 等对应入口，按 `--help` 读取参数。事实卡业务锁、审稿及发布台检查由原入口负责。

## 改用自己的模板

YAML 使用 `version: 1` 和 `stages`。每个阶段有唯一 `id`、`kind`、`instruction` 和可选 `needs`。工作阶段声明单一 `action` 和独占的相对 `outputs` 文件路径，`lease_seconds` 默认为 1800。引擎保存初始化时的定义；改 YAML 后用新目录重新初始化。

- `human` 等原话确认。确认应针对该阶段展示的内容。
- `host` 直接返回 RC=11。宿主用同一阶段、动作和租约 ID 提交回执。
- `command` 在项目目录按 `argv` 启动本地程序，首项可用 `"{python}"` 指当前解释器。返回 RC=10 时撤销租约，确认后命令会重新执行。返回 RC=11 时交给宿主完成本阶段。RC=0 时校验产物并撤销租约。命令应可安全重试，并在成功时才写正式产物。
- 命令适配器可读取 `PIPELINE_PROJECT`、`PIPELINE_STAGE`、`PIPELINE_ACTION`、`PIPELINE_LEASE_ID` 和 `PIPELINE_USER_QUOTE`。需要限制直接调用的动作应在入口调用 `verify_stage_lease`，或先运行 `verify-lease`。只运行信任的 YAML 和命令。
- 回执要求每个声明文件为非空普通文件，并记录 SHA-256。领域内容校验仍由阶段所用工具完成。租约到期立即失效；下一次 `run` 遇到失效回执会撤销该租约并报错。重试前把旧产物移到同项目的备查位置，避免把上一次残留当作本次产物。
- 状态和租约文件位于 `_pipeline/`。本地门禁可发现意外改动，并执行阶段与回执约束。它依赖当前账户保护工作目录，也依赖操作者如实提交创作者原话。
