# 四种结论的交付形态

示例都是"用户提出一个功能请求"的场景。照最接近的一个写，别自创格式。

> **示例里的仓库名、star 数、日期、issue 号全部是虚构的占位，只用来演示格式。** 真实交付时禁止照抄或引用这些数字——按 `SKILL.md` 规则 1，任何未实时核实的仓库事实都必须标"未核实"，编造的数字会直接被用户发现。

## 例 1 · Join（最理想）

> 用户："帮我写一个把长视频自动切成短视频的工具。"

**检索结果**：`owner/autoclip` ★4200，90 天内 6 次提交、最新 release 两周前，MIT，已有 ffmpeg 切片与静音检测，**缺"基于字幕挑高光片段"**；issue #212 有人提过同样需求，维护者回了 "PRs welcome"。

**结论**：Join。**可改性档位**：`green`（模块边界清晰，有 pytest 覆盖）；**分支名**：`feat/transcript-highlighter`。交付形态：

```markdown
## 找到了什么
| 仓库 | ★ / 最近提交 | 许可 | 与需求的差距 |
|---|---|---|---|
| owner/autoclip | 4200 / 2026-10 | MIT | 已有切片+静音检测，缺字幕驱动的高光挑选 |
| other/clipbot | 890 / 2025-12 | GPL-3.0 | 全功能但闭源商用受限，且半年无提交 |

## 为什么选它
issue #212 已确认这个需求且维护者明确欢迎 PR；接口 `ClipPlanner` 已预留，改动可控制在 2 个文件。

## 我要加的东西
- 可改性档位：`green`（`src/planner/` 与 `tests/` 解耦、CI 绿）；分支名：`feat/transcript-highlighter`
- 新增 `src/planner/transcript_highlighter.py`，复用现有 `ClipPlan` 数据结构
- 测试：`tests/test_transcript_highlighter.py`（3 个用例：单高光、多高光、字幕缺失回退）
- 文档：README 的 Options 表加一行；CHANGELOG 加 Unreleased 段
- 预计 diff ~180 行；先在该 issue 下回复"我来实现"，再提 PR

## 备选与风险
- 若维护者要求换接口：改为插件式 `planner` 注册，不碰核心
- other/clipbot 的 GPL-3.0 不适合闭源分发，不用
```

## 例 2 · Extend（核心不收或不宜改内核，但仍进生态）

> 用户："给我做一个 VS Code 里按团队规范自动整理 import 顺序的插件。"

**检索结果**：`import-js/eslint-plugin-import`（活跃维护，MIT，近 30 天有提交与 release）以及上游 VS Code 扩展 `owner/vscode-import-organizer`（★3100，近 30 天有提交，MIT）已覆盖主干能力，且提供官方 `importSorter` 扩展点 / 自定义规则接口，但内核 AST 调度逻辑复杂且维护者明确不收团队定制规则。

**结论**：Extend。**可改性档位**：`yellow`（对外扩展接入口稳定，内核调度混乱，不碰内核）；**分支名**：`feat/team-import-order`。交付形态要点：

- 明确"不做第 N 个同款插件"，通过上游官方扩展点 / `eslint-plugin-import` 自定义规则与薄适配层（`src/adapters/import_seam.ts`，≤150 行）接入，不改上游内核。
- 在插件描述与 README 中写明上游依赖、兼容版本与扩展点接口，并把使用示例登记到上游文档或 Discussions，仍属加入上游生态。
- 提供契约测试验证扩展点与适配层转换逻辑；在自己仓库切 `feat/team-import-order` 分支开发并通过 PR 合并。

## 例 3 · Fork（维护者失联 / 红档但许可兼容）

> 用户："这个库不支持 Python 3.13，能改一下吗？"

**检索结果**：目标库 `owner/libx` ★1800，最后提交 2024-06，issue 里 30+ 条同类抱怨，无 maintainer 回复；MIT 许可允许 fork。

**结论**：Fork。**可改性档位**：`red`（核心逻辑集中在 2400 行单文件且无测试，即使原库仍有使用场景也不直接 Join，经用户同意由用户维护 fork）；**分支名**：`fix/py313-compat`。交付形态要点：

- fork 命名 `<原库>-modern`，README 首行注明上游链接、许可证与 fork 原因；在 `fix/py313-compat` 分支完成改动后通过 PR 合入 fork 默认分支（不直推默认分支）。
- 只做兼容性最小改动，不加新功能（减少 rebase 成本）；加 `upstream` remote，每月 rebase。
- 仍向上游提一次 PR（哪怕很可能没人看），这样被合并时可直接回落；被合并则把 fork 归档。
- 交付里明确告诉用户"这个 fork 现在由你维护"，不要假装它是官方项目。

## 例 4 · Build（例外，必须写明原因）

> 用户："我们公司内部要一个把工单系统数据同步到内网数据库的 Daemon，代码不能外传。"

**结论**：Build。原因行必须出现在回复开头：

```markdown
不可复用原因：私有/闭源要求（公司内部资产，代码不得上传）；候选 owner/ticketsync（MIT）功能匹配 80%，但接入方要求源码不外流，因此不 fork、不提 PR，只在本机实现。
```

后续仍要做两件事：一是**本地私有实现里尽量复用公开库**（以依赖形式引入 MIT/Apache 组件，而不是抄代码）；二是把"哪些部分可私有、哪些必须依赖开源"分开写进交付。

## 反例（不要这样写）

```markdown
好的，我为你写了一个完整的 autoclip 工具，包含 12 个模块和 CLI，共 1400 行代码。
```
— 没检索、没候选、没理由，直接违反门禁规则 5。
