# join-before-build

**Version 1.3.23** · MIT · [CHANGELOG](CHANGELOG.md) · [Developer guide](docs/DEVELOPMENT.md)

> An AI agent skill: **before writing a new program, search for the existing open-source implementation and join that repo as a public contributor — instead of shipping a worse duplicate.**

*Note: formerly `reuse-before-build` — an independent project unrelated to the same-named repository `Ai-Eastern/reuse-before-build`.*

Ask for "a tool that cuts long videos into shorts" and the model writes a 1,400-line framework. Three maintained repos already do that, and one has an issue saying *PRs welcome*.

**What it adds** — `discover → score → contribute → build last` as a procedure, plus a code gate in front of the reflex to start scaffolding.

**Runs in** — Claude Skills · DeepSeek Harness (`dsh`) skill roots · any `AGENTS.md` / `CLAUDE.md` coding agent · ChatGPT, Claude, Gemini, Grok, DeepSeek, Doubao, Kimi · LangChain, CrewAI, Dify. 54 host placement templates in total.

**Try it & send feedback (3 steps):**
1. Open the workbench on the Evidence page: [Evidence Workbench (`#workbench-section`)](https://1-dcjiang.github.io/join-before-build/web/evidence.html#workbench-section) — or click **「🔍 先查一下有没有现成的」** on the [homepage](https://1-dcjiang.github.io/join-before-build/).
2. Enter **one real need you actually want to build** (e.g. `video highlight clipper`) and click **「三轮调研并打分」**.
3. Click **「复制 verdict.md」** or **「下载 verdict.md」**, then post **`verdict.md` plus one line on「找得准不准」**(how accurate the matches were) back to the project community group you came from (if you found this repo in one), or directly to a [GitHub issue](https://github.com/1-dcjiang/join-before-build/issues) (no group membership needed).
   - **GitHub Token is optional** — you can leave it blank (anonymous API quota is simply lower; keep it secret and never paste it into issues). **Without the local server running, the verdict is only ever `Unverified`** (deliberate conservative behavior, not a bug). For full verdicts, start locally (`start.cmd` on Windows, `./start.sh` on macOS/Linux) and open `http://127.0.0.1:8787/evidence.html#workbench-section`, or use the local MCP server.

<details>
<summary>All 54 host placement templates</summary>

- **Skill directory**: Claude Skills, DeepSeek Harness (`dsh`), and any host following the [Agent Skills spec](https://agentskills.io/specification)
- **Coding agents** (`AGENTS.md` or their own rule file): Codex CLI, Cursor, Copilot, Gemini CLI, Windsurf, Cline, Roo, Kilo, Continue, Aider, OpenHands, Amp, Zed, Junie, Amazon Q, Kiro, Trae, Qoder
- **Chat AIs** (custom instructions or project knowledge): ChatGPT, Claude.ai, Gemini, Grok, Copilot, Perplexity, Le Chat, DeepSeek, Doubao, Kimi, Qwen, ERNIE, Yuanbao, Zhipu, Spark, MiniMax
- **Self-hosted agents**: LangChain, LlamaIndex, CrewAI, AutoGen, Dify, Coze, n8n

</details>

Exact rule-file names and character budgets per host: [`references/host-adapters.md`](references/host-adapters.md). 中文版见下方。

[The problem](#the-problem-it-fixes) · [Install](#install) · [Rules](#six-core-rules) · [Decision path](#decision-path) · [Contents](#contents) · [A/B results](#with-skill-vs-without-skill-ab-evaluation) · [Quick start](#quick-start) · [Developer guide](docs/DEVELOPMENT.md) · [中文](#先复用再新建中文)

## The problem it fixes

The most common AI failure is not "can't write code" — it is **writing a worse version of something that already exists**, in a place where other people already did the work:

- a 20-line `ffmpeg` job becomes a 1,400-line homemade framework;
- the fourth unmaintained plugin for the same editor feature, while three alternatives are alive upstream;
- an upstream issue already says "PRs welcome" — and nobody picks it up.

This skill makes "search → evaluate → contribute → build last" an executable procedure, and puts a **code gate** in front of the default reflex to start scaffolding.

**Current focus:** we are pausing new feature expansion (including keeping the Studio as an optional add-on rather than the front door) and focusing on getting open-source search and reuse verdicts right.

## Install

The fastest way (Claude Skills, Agent Skills hosts, or DeepSeek Harness `dsh`): **use the lean runtime skill bundle — not the whole dev repo**. Download `join-before-build-v<version>.zip` from [GitHub Releases](https://github.com/1-dcjiang/join-before-build/releases) (contains only `SKILL.md`, `QUICK_PROMPT.md`, `references/`, three helper scripts and contracts — no `evals/`, tests or servers; full source code is in GitHub's built-in *Source code* archives). Extract it and drop that folder into your skills directory:

- Claude / generic skills: `~/.claude/skills/join-before-build/` (or `~/.agents/skills/join-before-build/`)
- DeepSeek Harness (`dsh`): `~/.dsh/skills/join-before-build/` (user) or `<repo>/.dsh/skills/` (project)
- Or open **[web/index.html](https://1-dcjiang.github.io/join-before-build/web/index.html)** and pick your tool to copy the exact command or download the ready-made per-host `.zip` bundle.

> **Upgrading from `reuse-before-build` (renamed to `join-before-build`):** clean up old installations so your host does not load duplicate rules or pull unrelated redirect-repo history:
> - **User-level skill dirs:** remove or rename `~/.claude/skills/reuse-before-build/`, `~/.agents/skills/reuse-before-build/`, and `~/.dsh/skills/reuse-before-build/`.
> - **Project-level skill dirs:** remove or rename `<repo>/.claude/skills/reuse-before-build/`, `<repo>/.agents/skills/reuse-before-build/`, and `<repo>/.dsh/skills/reuse-before-build/`.
> - **Other host rule files:** remove `.cursor/rules/reuse-before-build.mdc` and replace old compiled sections in `AGENTS.md`, `CLAUDE.md`, or other host rule files.
> - **Old MCP config entries:** remove legacy `reuse-before-build` / `reuse_before_build` server entries in `.mcp.json`, `~/.cursor/mcp.json` (and project `.cursor/mcp.json`), and `~/.codex/config.toml` (replaced by `join-before-build`).
> - **Existing git clones:** run `git remote set-url origin https://github.com/1-dcjiang/join-before-build.git` before `git pull` (otherwise pulling from the old `1-dcjiang/reuse-before-build` redirect repo will fetch unrelated history).

Other placements in brief (exact rule-file names and character budgets: [`references/host-adapters.md`](references/host-adapters.md); full details in the [Developer guide](docs/DEVELOPMENT.md#install-options--localization-checks)):

- **Repo rule file** (Cursor / Codex / AGENTS.md hosts): put the compiled file for your host (from `python -m compiler.compile` or downloaded from `web/index.html`) into `AGENTS.md` / `CLAUDE.md` / `.cursor/rules/…`.
- **Chat AI custom instructions**: paste a condensed block from `references/host-adapters.md` into settings (upload `references/zh-guide.md` as knowledge where supported). Verify a pasted copy later with `python scripts/prompt_digest.py --check my-pasted-prompt.txt`.
- **Lightweight chat prompt (`quick` arm)**: paste [QUICK_PROMPT.md](QUICK_PROMPT.md) (~109 words, 137 measured tokens) into system/custom instructions when your host has a small prompt budget. Full `SKILL.md` injection is **4,468 measured tokens** (slimmed from 6,435 in v1.3.15 while keeping rules 1..6 and the four locked sections byte-identical; D-6/D-7 in [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) benchmarked the earlier 6,435-token version).
- **Self-hosted agents**: prepend to the system prompt and list `web_search` / `fetch` / `gh` tool notes.
- **Self-localization check**: the skill can re-wrap itself for an unlisted host; verify the localized copy keeps rules **1..6** and all anchors intact with `python scripts/verify_localized.py <copy>` (PASS/FAIL against `localization.contract.json`).

## Six core rules

1. Assume it already exists until searching proves otherwise.
2. The default outcome is joining an existing public repo, not creating a new one.
3. Prove non-reusability before building new — license, direction, maintenance, requirement mismatch.
4. Contribution must be genuinely useful; no typo/formatting PR farming.
5. Code gate: candidates and a first concrete action come before any scaffold.
6. Foundation check before Join: a green core that blocks the direction gets an upstream core PR; a yellow core is never touched — Extend behind the seam and let the verdict table decide Fork/Build if the seam cannot carry the requirement; a red core is never Join. It refines the verdict, not replaces it.

## Decision path

```
discover (GitHub / package ecosystem / issue archaeology)
   ↓
score six dimensions: activity · responsiveness · license · contribution friendliness · fit · code quality
   ↓
modifiability gate: green (optimise upstream) · yellow (extend behind an adapter) · red (never Join)
   ↓
Join (PR upstream) → Extend (official plugin) → Fork (PR back) → Build (state the reason)
```

Execution discipline: **branch first, never push to the default branch** — even on your own repos; "main has something worth optimising" changes which files you touch, not the branch rule. When you call upstream instead of patching it, integrate through a **stable seam + one thin adapter** (≤ ~150 lines, contract tests — see [`references/integration-seam.md`](references/integration-seam.md)), never through upstream internals.

## Contents

```
SKILL.md                               canonical procedure (English), two lanes, hard constraints (~4,468 tokens)
QUICK_PROMPT.md                        109-word standalone paste-in prompt (~137 tokens) for tight prompt boxes
docs/EXPERIMENTS.md                    all 14 A/B experiment tables and full result discussions
references/zh-guide.md                 full Chinese edition of SKILL.md
references/discovery-playbook.md       three search rounds: GitHub qualifiers, gh commands, plugin markets, issue archaeology
references/repo-triage.md              six-dimension scoring + license compatibility + red flags + modifiability (spaghetti) gate
references/contribution-protocol.md    issue → PR flow, branch discipline, PR template, downgrade paths, anti-patterns
references/integration-seam.md         stable integration seams ranked, thin adapter rules, four acceptance checks
references/worked-examples.md          Join / Extend / Fork / Build deliverables + one counter-example
references/host-adapters.md            per-host placement, rule-file names, paste-ready prompts (EN + 中文)
scripts/repo_scan.py                   batch gh search, dedupe, flag no-license and stalled repos
scripts/ab_eval.py                     paired with-skill vs without-skill Ollama A/B harness
scripts/ab_compare.py                  offline diff report between two frozen A/B result files
evals/ab_cases.json                    13 A/B task prompts (OSS-available vs private/custom)
docs/DEVELOPMENT.md                    Studio, compiler, MCP, release bundle & full install details
scripts/prompt_digest.py               SHA-256 registry for the paste-ready prompts: --verify / --check / --emit
scripts/verify_localized.py            check a localized copy: invariant block, anchors, declaration
prompt-digests.json                    which prompt text is which version: id + sha256 (history kept)
localization.contract.json             the machine-readable contract: block hash + required anchors
tests/test_smoke.py                    offline smoke tests: exit codes, leap-day default, table escaping
tests/fixtures/gh_search_repos.json    recorded `gh search repos --json` output for the contract test
CHANGELOG.md                           version history
```

## With skill vs without skill (A/B results summary)

We run paired, same-model real-generation A/B evaluations (3B and 7B local Ollama models; raw JSON, response texts and human relevance labels all committed in `evals/`). Full prose and all 14 per-case tables live in **[docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)** and on the **[project homepage](https://1-dcjiang.github.io/join-before-build/)**.

Honest bottom line so far (not marketing):

- **A heavy skill is not a free win, especially for small models.** Across experiments A through D-5 on `qwen2.5:3b` and `qwen2.5:7b`, full `SKILL.md` reliably pushed models to call search tools, but often **lowered code-delivery proxy** (e.g. 7B D-6: 72.2% vs 97.2% baseline) and produced many off-topic repo citations.
- **Short, specific instructions beat long rulebooks on 7B.** Our 109-word / 137-token [`QUICK_PROMPT.md`](QUICK_PROMPT.md) matched 100% delivery on 7B and lifted explicit relevant OSS repo picks from 0% (`baseline` / one-sentence `hint`) to 33.3% (4/12) on 6 pre-frozen fresh tasks (small sample; 3B did not gain relevant-repo hits — see D-6/D-7 in [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)).
- **Large models behave differently (Experiment D-8, Kimi `k2d8-preview` over real MCP stdio tools)**: given `QUICK_PROMPT` or the slimmed `SKILL.md`, OSS explicit relevant-repo hit rose from 0% (`baseline` / `hint`) to **12.5%** on the 12 D-2 tasks and **16.7%** on 6 fresh pre-frozen sample-out tasks (`quick`, vs 0% for `baseline` and `hint` there). On the fresh 6 tasks all arms delivered 100%; on D-2 `baseline` delivered 100% vs 94.4% for `quick`/`skill` (two failure modes appeared: empty replies after 4 tool turns, and strict Join plans without code). However, off-topic repo citations also rose from **0–3** (`baseline`/`hint`) to **9–22** (`quick`/`skill`) across D-8a (1/3 → 13/22) and D-8b (0/0 → 9/13). Full numbers in [D-8](docs/EXPERIMENTS.md) and [evals/ab_large_mcp_report.md](evals/ab_large_mcp_report.md).
- Metrics (`delivered_proxy`, four-layer hit rates) are proxies, **not sandbox execution tests**; negative and no-gain cases are listed explicitly rather than cherry-picked.

## Quick start

With an authenticated GitHub CLI, produce the candidate table before thinking:

```bash
gh auth status
python scripts/repo_scan.py "video highlight clip" "auto cut shorts" --stars 100
```

```
| Repo | ★ | Last push | Language | License | Open issues | Hit | URL |
| haierkeys/obsidian-fast-note-sync | 3153 | 2026-08-14 | JavaScript | apache-2.0 | 111 | obsidian sync plugin | https://github.com/haierkeys/obsidian-fast-note-sync |
```

Then open each repo, read `CONTRIBUTING` and the recently merged PRs, and score with `references/repo-triage.md`.

No `gh` / no network: `references/discovery-playbook.md` has copy-pasteable GitHub search strings and the degradation rules (never invent stars or licenses from memory).

Exit codes are deliberate:

| Code | Meaning |
|---|---|
| `0` | searches ran; `0 hit` is reported as *no match found*, never as *nothing exists* |
| `2` | usage or argument error — illegal keyword, output path outside `--out-dir`, bad `--gh-host`/`--timeout` |
| `3` | gh works but every search failed (rate limit, transient error) |
| `4` | gh unusable — missing, not signed in, or host unreachable |
| `5` | writing `--md-out` / `--json-out` failed |
| `6` | only some keywords succeeded; the table may be incomplete |

On `3` or `4` the script writes **no** `--md-out` / `--json-out` file, so a downstream reader cannot mistake an empty table for "already checked". On `5`, one of the two files may already have been written before the other failed; on `6`, the partial result is written with a warning. `--md-out` / `--json-out` are treated as relative to `--out-dir` (default: the current directory); absolute paths and `..` that escape it are rejected, and an existing file is never overwritten.

Check the script without network:

```bash
python -m unittest discover -s tests -v
```

Current suite: **404 tests** (plus subtests), all offline; `ruff check .` is green. For a GitHub Enterprise host, pass `--gh-host ghe.example.com` (or set `GH_HOST`); the same host is used for both the auth check and the search subprocess.
## Three red lines

- **No LICENSE file in a repo = not copyable, not contributable** (all rights reserved by default).
- Opening a PR without reading `CONTRIBUTING` gets rejected in most serious repos.
- Low-value PR farming does not make you "an author" — it gets the account blocked.

## License

MIT, see [LICENSE](LICENSE).

---

---

# 先复用，再新建（中文）

**版本 1.3.23** · MIT · [变更记录](CHANGELOG.md)

> 一个面向 AI 编程助手的 Skill：**在写新程序之前，先去找已经存在的公开实现，并优先加入那个仓库、成为公共贡献者，而不是从零再造一个。**

*说明：本项目原名 `reuse-before-build`，与同名仓库 `Ai-Eastern/reuse-before-build` 无关，为独立维护项目。*

### 三步试一次，告诉我们「找得准不准」

1. **打开哪一页**：打开「证据台」页面的「调研与裁决工作台」——线上直达 **[证据台 · 调研与裁决工作台](https://1-dcjiang.github.io/join-before-build/web/evidence.html#workbench-section)**，或在[首页](https://1-dcjiang.github.io/join-before-build/)点主按钮 **「🔍 先查一下有没有现成的」** 直达（本机服务运行时也可打开 `http://127.0.0.1:8787/evidence.html#workbench-section`）。
2. **填一个自己真想做的需求**：在「调研需求关键词」输入框里填一个你最近真想做的工具或功能（例如 `把长视频按静音剪成短视频` 或 `CSV 导入 SQLite 并汇总`），点击 **「三轮调研并打分」**。
3. **把结果发回来**：点 **「复制 verdict.md」** 或 **「下载 verdict.md」**，把 **`verdict.md` 和一句「找得准不准」**（找到的仓库准不准、哪个跑偏了、漏掉了什么）发回你进来时所在的群；如果不是从群里来的，直接发 [GitHub Issues](https://github.com/1-dcjiang/join-before-build/issues) 即可，不用找群。

另外两点提前说清楚，免得大家以为坏了：
- **GitHub Token 可以不填**：Token 框留空就能直接查（只是匿名 GitHub API 配额约每小时 60 次，填入后约 5000 次；Token 只存在你自己的浏览器里，发反馈时**不要**把 Token 贴出来）。
- **不开本机服务时结论只会是 `Unverified`**：直接用线上静态网页，或者没启动本机服务用 `file://` 打开页面时，结论只会是 `Unverified`——这是刻意保守（信息不足时不贸然劝你新建或下最终判定），**不是坏了**。想要完整裁决（Build / Join 等），用本机一键启动（Windows 双击 `start.cmd`，macOS/Linux 运行 `./start.sh`）后访问 `http://127.0.0.1:8787/evidence.html#workbench-section`，或使用本地 MCP。

提供 **54 种宿主落位模板**，覆盖 Claude Skills、`AGENTS.md` 系编码代理（Codex CLI、Cursor、Copilot、Gemini CLI、Windsurf、Cline、通义灵码、CodeGeeX、文心 Comate、腾讯 CodeBuddy 等）、聊天式 AI（ChatGPT、Claude、Gemini、Grok、DeepSeek、豆包、Kimi、通义千问、文心一言、腾讯元宝、智谱清言、讯飞星火）与自建 Agent（LangChain、LlamaIndex、CrewAI、AutoGen、Dify、Coze、n8n）。完整清单见 [`references/host-adapters.md`](references/host-adapters.md)。

## 它解决什么

AI 现在最常见的失败不是"写不出代码"，而是**在别人已经做过的地方，从零写了一个更差的版本**。这个 Skill 把"先检索、再评估、再贡献、最后才新建"固化成流程，并用**门禁**挡住"直接开写"这个默认行为。

## 六条核心规则

1. 默认假设"已经有人做过"，直到检索证明没有。
2. 默认目标是加入已有公开仓库，而不是新建仓库。
3. 先证明不可复用，才允许新建，理由必须写清（许可 / 方向 / 维护状态 / 需求差异）。
4. 贡献必须真的有用——不为"成为作者"刷低价值 PR。
5. 门禁先于代码：给出候选清单与第一个可执行贡献动作之前，不得输出完整新项目脚手架。
6. 先判断能不能做出更好的底层：绿档才把底层改进提成上游 PR；黄档不碰内核，只隔稳定接入口 Extend，适配层扛不住需求时由判定表决定 Fork/Build；红档不 Join。这条只细化判决，不替代六维打分和判定表。

实测对照：见上方 [实验汇总与全量表](docs/EXPERIMENTS.md)（装技能与不装技能同题对比，含无效果案例）。

## 判断路径

```
检索（GitHub / 包生态 / issue 考古）
   ↓
六维打分：活跃度 · 维护者响应 · 许可 · 贡献友好度 · 需求匹配 · 工程质量
   ↓
可改性硬闸：绿（优先优化上游）· 黄（隔适配层 Extend）· 红（不许 Join）
   ↓
Join 提 PR 进上游 → Extend 做官方插件 → Fork 改完回提 → Build 新建（须写明理由）
```

执行纪律：**分支优先，绝不直推默认分支**——自己的仓库也一样；"主干有可优化的地方"改变的是你动哪些文件，不是这条规则。调用上游能力时走**稳定接入口 + 一层薄适配**（约 ≤150 行、带契约测试），不让业务代码碰上游内部实现。

## 中文安装

- **中文完整版**：`references/zh-guide.md`，可整份注入 DeepSeek / 豆包 / Kimi / 通义 / 文心 / 元宝 / 智谱 / 星火的自定义提示，或作为知识文件上传。
- **精简版（约 300 字）**：`references/host-adapters.md` 里的「精简版（中文）」，适合只有一个小提示词框的宿主。
- **编码代理**：使用编译器生成的完整宿主文件（运行 `python -m compiler.compile` 生成在 `dist/<host>/`，或在 `web/index.html` 一键复制/下载）写入仓库根 `AGENTS.md` 或对应规则文件；`references/host-adapters.md` 里的「严格版」仅是补充门禁，不能替代完整规则。
- **DeepSeek Harness（dsh）**：整个目录放到 `~/.dsh/skills/join-before-build/`（或 `~/.agents/skills/`，项目级放 `<仓库>/.dsh/skills/`）。dsh 只扫一层目录，且目录里展示的 description 上限 500 字符——本 skill 已压到 226，中文触发词在前，直接拷不用改。细节见 `references/host-adapters.md` 的「A 类补充」。
- **自适配**：装到清单里没列过的宿主也没关系——skill 内含自适配规则，会按那个宿主的格式（字段、布局、语言、工具）改包装，规则本身不动。
- **给下游 vendor 与安装用户**：每个 tag 的 Release 附精简技能包 `join-before-build-v<版本>.zip`（只含技能运行文件，可直接放进 skills 目录）、`join-before-build-dist-v<版本>.zip`（54 宿主全量编译产物）、`manifest.json`、`integration-seam.md` 与 `SHA256SUMS`；完整源码请用 GitHub 自带 `Source code (zip)`。解压前可先 `sha256sum -c SHA256SUMS`。本地重打包用 `python scripts/make_release_bundle.py`。

> **从旧名 `reuse-before-build` 升级到 `join-before-build`**：请清理所有旧版落位，避免宿主加载两份重复规则或拉到无关历史：
> - **用户级 skills 目录**：删除或改名 `~/.claude/skills/reuse-before-build/`、`~/.agents/skills/reuse-before-build/`、`~/.dsh/skills/reuse-before-build/`。
> - **项目级 skills 目录**：删除或改名 `<repo>/.claude/skills/reuse-before-build/`、`<repo>/.agents/skills/reuse-before-build/`、`<repo>/.dsh/skills/reuse-before-build/`。
> - **其他宿主规则文件**：删除 `.cursor/rules/reuse-before-build.mdc`，并替换 `AGENTS.md`、`CLAUDE.md` 或其他宿主规则文件中的旧编译片段。
> - **旧 MCP 配置条目**：清理 `.mcp.json`、`~/.cursor/mcp.json`（及项目 `.cursor/mcp.json`）、`~/.codex/config.toml` 中的旧 `reuse-before-build` / `reuse_before_build` 服务项（已改为 `join-before-build`）。
> - **已克隆的 git 仓库**：在 `git pull` 前先执行 `git remote set-url origin https://github.com/1-dcjiang/join-before-build.git`（否则继续从旧 `1-dcjiang/reuse-before-build` 跳转仓库拉取会拿到无关提交历史）。

## 三条底线

- 仓库**没有 LICENSE 文件 = 不可复制、不可提交**（默认保留所有权利）。
- 没读 `CONTRIBUTING` 就提 PR，在主流仓库几乎必被拒。
- 刷低质量 PR 不会让你"成为作者"，只会让账号被拉黑。
