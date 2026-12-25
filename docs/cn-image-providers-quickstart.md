# 国内生图方案与公开封面交接

在现有工具中生成无字封面 PNG，或导出像素对齐的背景 PNG 和前景 RGBA。至少保留一张锁定母版。

| 路线 | 准备方式 |
| --- | --- |
| 火山方舟 Seedream | 用豆包 Seedream 生成母版，含参考图时选择支持图像输入的模型。 |
| 阿里百炼 Qwen-Image / 通义万相 | 在百炼生成留白画面，导出原始 PNG。 |
| 通用 OpenAI-compatible / ComfyUI | 用支持图像生成的国内接口或本地工作流出图，按实际模型和接口填写参数。 |
| 网页导出与离线导入 | 从即梦、豆包、可灵、通义万相、Gemini 或 ChatGPT 下载平面母版或像素对齐的分层 PNG，再导入本地编辑工具。此方式无需调用 API。 |

## 用交接清单核验封面文件

将 PNG 放入交接目录，记录相对于交接清单的文件路径和每个文件的 SHA-256。清单可同时保存来源、各比例与母版的对应关系以及已批准的文字。收到文件后重新计算哈希，并与清单逐项比对。

例如，在 Windows PowerShell 中进入交接目录后，可计算 `cover.png` 的哈希：

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath ./cover.png
```

## 本地拆层与排版

需要做人物遮挡效果时，可在本地抠出前景、修复背景，再将背景 PNG 和透明前景 PNG 按相同尺寸和坐标导出。在本地排版并无损导出，逐版检查平台安全区、标题可读性和遮挡位置。按交接清单离线核对文件、哈希及母版对应关系，由创作者确认选案与发布。

让模型生成无字、无标识、带留白的画面，使用 1–3 张已授权且去除私密背景的关键参考。把中文标题留给本地排版。用同一母版派生四比例，保留主体、服装、道具和光线，再逐版调整字区和遮挡。

文档记录 · 2026-12-16 17:59:01 · Codex（GPT-6.2 Sol）

## 统一 7 能力路由入口（2026-12-25）

如需跨 `text` / `vision` / `asr` / `ocr` / `tts` / `embedding` / `image_gen` 复用单一供应商 Key 或启用宿主 AI Agent 直替（`antigravity` / `codex` / `claude_code` / `cursor`），详见 [UNIVERSAL-CAPABILITY-ROUTING.md](UNIVERSAL-CAPABILITY-ROUTING.md)。
