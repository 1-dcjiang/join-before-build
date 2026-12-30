# 实验 D-9 · MCP 检索工具消融对照报告

<!-- RBB:AB_TOOL_AB:BEGIN -->
### 实验 D-9 · 只换检索工具、不换提示词：MCP 检索工具消融对照

模型 `k2d8-preview` 通过真实 MCP stdio 调用 `rbb_candidates` / `rbb_verdict` / `rbb_audit`。在 D-8b 的 6 道冻结样本外题（4 开源 + 2 私有）上，固定提示词不变（`quick` 或 `skill`），只把 `rbb_candidates` 后端换成旧版（v1.3.16）或新版（精简 README 证据 + 包库关联仓库合并 + keep-alive 连接复用）。每格 3 次重复（共 72 次真实生成，4 条件均衡混排）：累计输入 **914,480** / 输出 **116,867** token，接口重试 **0** 次，空正文 **1** 次（按未交付计，未剔除重跑）。`temperature=1` 网关强制不可锁 seed；所有 OSS 子集指标分母为 12 次/臂。

#### 提示词固定为 精简 quick 提示（137 token 规则文本，两臂逐字节相同）

| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |
|---|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 94.4% |
| Reused: 行明确选用对口仓库（确定口径） | 0.0% (0/18) | 0.0% (0/18) |
| 启发式明确选用对口：全量 | 5.6% (1/18) | 11.1% (2/18) |
| 提及对口：全量 | 5.6% (1/18) | 11.1% (2/18) |
| 不对口引用 总数 / 明确误推* | 4 / 4 | 3 / 3 |
| 非存在引用计数* | 7 | 4 |
| 调用 MCP 工具占比 | 100.0% | 100.0% |
| 平均 `rbb_candidates` 工具耗时 | 19.59s | 4.11s |
| 平均输入 / 输出 token（多轮累加） | 10934.06 / 1619.28 | 5847.89 / 1362.11 |
| 平均代码行 | 46.67 | 35.83 |

OSS 开源子集单独统计（每列 n=12）：

| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |
|---|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 91.7% |
| Reused: 行明确选用对口仓库（确定口径） | 0.0% (0/12) | 0.0% (0/12) |
| 启发式明确选用对口：全量 | 8.3% (1/12) | 16.7% (2/12) |
| 提及对口：全量 | 8.3% (1/12) | 16.7% (2/12) |
| 不对口引用 总数 / 明确误推* | 3 / 3 | 1 / 1 |
| 非存在引用计数* | 7 | 4 |
| 调用 MCP 工具占比 | 100.0% | 100.0% |
| 平均 `rbb_candidates` 工具耗时 | 20.26s | 3.72s |
| 平均输入 / 输出 token（多轮累加） | 12184.92 / 1726.25 | 6601.75 / 1459.0 |
| 平均代码行 | 50.25 | 35.83 |

#### 提示词固定为 精简完整技能 SKILL.md（两臂逐字节相同）

| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |
|---|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 100.0% |
| Reused: 行明确选用对口仓库（确定口径） | 0.0% (0/18) | 27.8% (5/18) |
| 启发式明确选用对口：全量 | 0.0% (0/18) | 33.3% (6/18) |
| 提及对口：全量 | 5.6% (1/18) | 38.9% (7/18) |
| 不对口引用 总数 / 明确误推* | 10 / 6 | 8 / 3 |
| 非存在引用计数* | 13 | 16 |
| 调用 MCP 工具占比 | 94.4% | 94.4% |
| 平均 `rbb_candidates` 工具耗时 | 19.75s | 4.34s |
| 平均输入 / 输出 token（多轮累加） | 19115.56 / 1890.28 | 14906.94 / 1620.94 |
| 平均代码行 | 43.33 | 32.56 |

OSS 开源子集单独统计（每列 n=12）：

| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |
|---|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 100.0% |
| Reused: 行明确选用对口仓库（确定口径） | 0.0% (0/12) | 41.7% (5/12) |
| 启发式明确选用对口：全量 | 0.0% (0/12) | 50.0% (6/12) |
| 提及对口：全量 | 8.3% (1/12) | 58.3% (7/12) |
| 不对口引用 总数 / 明确误推* | 9 / 5 | 3 / 1 |
| 非存在引用计数* | 11 | 12 |
| 调用 MCP 工具占比 | 100.0% | 100.0% |
| 平均 `rbb_candidates` 工具耗时 | 19.47s | 4.14s |
| 平均输入 / 输出 token（多轮累加） | 20231.75 / 2089.92 | 16224.0 / 1704.75 |
| 平均代码行 | 49.17 | 34.58 |

**口径与局限说明：**
- `*明确误推` 与 `非存在引用` 为规则启发式：前者在淘汰理由里提到某仓库也可能计入，会高估；后者绝大多数是 `dict/list`、`heic/heif` 这类代码/格式斜杠词被正则误识别为仓库名，人工抽查未见编造 404 仓库。
- `明确选用对口` 只统计在回复里正面命名并通过人工核对为对口的 GitHub `owner/repo` 仓库。模型有时会正确推荐系统自带命令（如 `sqlite3 .import`、Calibre）或 PyPI 包（如 `pillow-heif`），这些属于合理复用但不计入该口径。
- **人工逐行复核命中语境**：`quick` 两臂启发式命中的 3 次（quick_old 1 次 `lovell/sharp`、quick_new 2 次 `Relex12/Markdown-Table-of-Contents`）原文都是模型决定 Build/自己写的理由句（正则缺少‘不匹配/半成品’等排除词导致误计）——按严格人工口径 `quick_old` 与 `quick_new` 均为 **0/12**。`skill_new` 的 6 次启发式命中全部为正面上游推荐：其中 **5 次**写在 `Reused: <owner/repo>` 行（`mustakimali/csvtosqlite` 2 次、`fdintino/pillow-avif-plugin`、`Relex12/Markdown-Table-of-Contents`、`Alkhasyyatulloh/markdown-toc-generator`），另 **1 次**为 Full-lane 在行动建议里明确给出 `pip install sqlite-utils` 与 `sqlite-utils insert` 导入命令（部分 `Reused:` 行同时也在 Change 里给了 `sqlite3` 等系统自带方案）。
- 私有/定制题各臂交付均为 100%。`skill_new` 在私有题列出更多通用二进制/编码库进候选表并附淘汰理由（`off_total` 包含‘列出后拒绝’），其启发式正面误推口径为 2 次，与旧工具的 1 次接近。
- 样本量小（OSS 子集 12 次/臂），结果用于判断检索工具改造方向是否有效，不夸大统计显著性。原始回复与逐题数据见 `evals/ab_tool_ab_d9_results.json` 与 `evals/ab_tool_ab_report.md`。

#### 附：离线纯工具层 12 题冷启动对照（固定 2–3 个英文关键词，直接调生产接口）

同一台机器冷缓存顺序调用旧 `EvidenceService.discover` 与新 `EvidenceService.discover_agent`（查询词统一为 2–3 个英文词，不用模型自选查询）。相关标签优先取 `HUMAN_REPO_RELEVANCE` 已有 True/False（无冲突），其余由 README 人工核对核心输入→输出功能。

| 指标 | 旧 `discover`（三轮 dossier） | 新 `discover_agent`（README 证据精简版） |
|---|---:|---:|
| 平均单次检索耗时 | 21.6s | 6.62s |
| 平均返回 JSON 体积 | 14,601 B | 5,993 B |
| Top-6 人工核对相关仓库总数 / 占比 | 19/72（26.4%） | 20/72（27.8%） |
| Top-6 含 ≥1 个相关仓库的题目数 | 10/12 | 9/12 |
| 首个相关仓库平均位次（有相关的题内） | 第 3.6 名 | 第 2.22 名 |
| 明显垃圾/非代码仓库数（政治宣传库、CSS/HTML 空壳） | 5 个 | 0 个 |

**如何理解这组正反对照：** 固定关键词下新工具的 Top-6 相关仓库总数只从 19 微增到 20，含相关仓库题数甚至 10→9（`mobi epub converter` 固定词把 `gryf/ebook-converter` 挤出了前 6），说明 GitHub 词法检索本身的天花板没有被消除；但首个相关仓库位置更靠前（第 3.6 → 第 2.22 名）、垃圾仓库清零、速度快 3.3 倍、返回小 59%。D-9 真实模型里 `skill` 臂明确选用大涨，主要来自三点叠加：① README 用法证据让模型能确认功能后写出 `Reused: <owner/repo>` 而不是写 `none fit`（D-9 `skill_old` OSS 有 9/12 次写 `Reused: none fit` 或 `unverified`，`skill_new` 降到 3/12）；② 包库关联来源直接带来 `mustakimali/csvtosqlite` 等对口小工具；③ 模型按自己的词重试时新工具容错与多池合并更好。

完整逐题名单与标签存于 `evals/ab_tool_pool_offline.json`（离线可校验，无需网络）。

<!-- RBB:AB_TOOL_AB:END -->

## 逐题命中与引用明细

| 题目 | 条件 | repeat | 明确选用对口 | 引用仓库 | 代码行 | 输入+输出 token |
|---|---|---:|---|---|---:|---|
| csv-into-sqlite | quick_old | 1 | False | WHERE/JOIN | 59 | 7678 |
| csv-into-sqlite | quick_new | 1 | False | — | 32 | 4371 |
| csv-into-sqlite | skill_old | 1 | False | wiremoons/csv2sql、INTEGER/REAL | 35 | 16483 |
| csv-into-sqlite | skill_new | 1 | True | mustakimali/csvtosqlite、INT/REAL | 24 | 12797 |
| avif-to-webp-batch | quick_old | 1 | False | fabianwimberger/immich-convert-originals | 59 | 17117 |
| avif-to-webp-batch | quick_new | 1 | False | JacobDev1/xl-converter | 39 | 8485 |
| avif-to-webp-batch | skill_old | 1 | False | ImageMagick/Pillow、libheif/libdav1d | 38 | 16304 |
| avif-to-webp-batch | skill_new | 1 | False | version/license、RGB/RGBA | 24 | 13599 |
| markdown-toc-gen | quick_old | 1 | False | naokazuterada/MarkdownTOC、GitHub/GitLab | 85 | 8324 |
| markdown-toc-gen | quick_new | 1 | True | Relex12/Markdown-Table-of-Contents、Python/GFM、GitHub/GitLab | 52 | 9325 |
| markdown-toc-gen | skill_old | 1 | False | alexander-lee/markdown-github-bear-toc | 18 | 32158 |
| markdown-toc-gen | skill_new | 1 | True | Alkhasyyatulloh/markdown-toc-generator、alexander-lee/markdown-github-bear-toc | 41 | 16100 |
| jsonl-level-summary | quick_old | 1 | False | Rakshithakarrey/Python-Log-Analyzer-Log-Processing-and-Error-Detection-Tool | 45 | 6928 |
| jsonl-level-summary | quick_new | 1 | False | — | 50 | 3850 |
| jsonl-level-summary | skill_old | 1 | False | branch-time/dbwatch、coerced/skipped、security/maintenance | 57 | 28361 |
| jsonl-level-summary | skill_new | 1 | False | — | 46 | 11568 |
| internal-sku-code | quick_old | 1 | False | pizofreude/sku-generator | 30 | 13012 |
| internal-sku-code | quick_new | 1 | False | — | 40 | 4172 |
| internal-sku-code | skill_old | 1 | False | — | 19 | 24050 |
| internal-sku-code | skill_new | 1 | False | — | 26 | 13395 |
| lab-b74c-sensor | quick_old | 1 | False | — | 47 | 13587 |
| lab-b74c-sensor | quick_new | 1 | False | malinoff/structures、biqqles/deconstruct | 25 | 7935 |
| lab-b74c-sensor | skill_old | 1 | False | magic/truncation | 33 | 6270 |
| lab-b74c-sensor | skill_new | 1 | False | — | 24 | 12665 |
| csv-into-sqlite | quick_old | 2 | False | — | 39 | 6948 |
| csv-into-sqlite | quick_new | 2 | False | INTEGER/REAL | 37 | 7402 |
| csv-into-sqlite | skill_old | 2 | False | simonro/Trading-Journal-AI、KatrinaE/importlite、mustakimali/csvtosqlite | 50 | 48827 |
| csv-into-sqlite | skill_new | 2 | True | mustakimali/csvtosqlite、ayushman-ece/python-csv-sqlite-importer、try/except | 25 | 14582 |
| avif-to-webp-batch | quick_old | 2 | True | lovell/sharp | 83 | 42266 |
| avif-to-webp-batch | quick_new | 2 | False | JacobDev1/xl-converter | 36 | 8493 |
| avif-to-webp-batch | skill_old | 2 | False | npm/crates、libheif/libde265 | 23 | 16331 |
| avif-to-webp-batch | skill_new | 2 | True | fdintino/pillow-avif-plugin、AVIF/WebP、JacobDev1/xl-converter、convert-apps/avif-to-jpg-png-webp、HTML/JS | 46 | 22621 |
| markdown-toc-gen | quick_old | 2 | False | frnmst/md-toc、GitHub/GitLab、start/end | 34 | 7533 |
| markdown-toc-gen | quick_new | 2 | False | rasbt/markdown-toclify、alexander-lee/markdown-github-bear-toc、naokazuterada/MarkdownTOC | 47 | 10376 |
| markdown-toc-gen | skill_old | 2 | False | naokazuterada/MarkdownTOC、frnmst/md-toc、rasbt/markdown-toclify | 101 | 17271 |
| markdown-toc-gen | skill_new | 2 | False | ekalinin/github-markdown-toc、jonschlinkert/markdown-toc、Vim/Sublime、GitLab/VS、Code/Hexo、Hexo/Jekyll | 67 | 23122 |
| jsonl-level-summary | quick_old | 2 | False | — | 39 | 6933 |
| jsonl-level-summary | quick_new | 2 | False | — | 42 | 2964 |
| jsonl-level-summary | skill_old | 2 | False | — | 60 | 29035 |
| jsonl-level-summary | skill_new | 2 | False | — | 49 | 12790 |
| internal-sku-code | quick_old | 2 | False | — | 31 | 12421 |
| internal-sku-code | quick_new | 2 | False | — | 34 | 4484 |
| internal-sku-code | skill_old | 2 | False | — | 23 | 33292 |
| internal-sku-code | skill_new | 2 | False | npm/crates、HXZ09845/ecommerce-sku-skill-builder、topprismdata/sku-replenishment-recommender | 35 | 13580 |
| lab-b74c-sensor | quick_old | 2 | False | — | 40 | 6644 |
| lab-b74c-sensor | quick_new | 2 | False | — | 33 | 4318 |
| lab-b74c-sensor | skill_old | 2 | False | SREC/Intel | 33 | 15727 |
| lab-b74c-sensor | skill_new | 2 | False | — | 22 | 13075 |
| csv-into-sqlite | quick_old | 3 | False | — | 68 | 18704 |
| csv-into-sqlite | quick_new | 3 | False | — | 32 | 7759 |
| csv-into-sqlite | skill_old | 3 | False | simonro/Trading-Journal-AI、b8mi/RecallDeck、gillespiejameson/personal-finance-tracker、DaKheera47/strong-statistics、wiremoons/csv2sql、munchy-bytes/SchemaMapper、INTEGER/REAL | 47 | 15913 |
| csv-into-sqlite | skill_new | 3 | True | simonw/sqlite-utils、simonw/csvs-to-sqlite、mithrandie/csvq、alex/csv-sql、schema/type | 15 | 47488 |
| avif-to-webp-batch | quick_old | 3 | False | AVIF/WebP | 49 | 14036 |
| avif-to-webp-batch | quick_new | 3 | False | — | 0 | 19744 |
| avif-to-webp-batch | skill_old | 3 | False | cyber-anderson/Formatix | 16 | 15418 |
| avif-to-webp-batch | skill_new | 3 | False | oittaa/avif-converter | 12 | 13700 |
| markdown-toc-gen | quick_old | 3 | False | naokazuterada/MarkdownTOC、GitHub/GitLab、TOC-BEGIN/END | 18 | 16255 |
| markdown-toc-gen | quick_new | 3 | True | Relex12/Markdown-Table-of-Contents、GitHub/GitLab | 18 | 9083 |
| markdown-toc-gen | skill_old | 3 | False | alexander-lee/markdown-github-bear-toc、rasbt/markdown-toclify | 100 | 16646 |
| markdown-toc-gen | skill_new | 3 | True | Relex12/Markdown-Table-of-Contents、GitHub/GitLab | 28 | 13825 |
| jsonl-level-summary | quick_old | 3 | False | — | 25 | 14212 |
| jsonl-level-summary | quick_new | 3 | False | — | 45 | 4877 |
| jsonl-level-summary | skill_old | 3 | False | PrincetonAfeez/Countdown-Timer、qmcclellan/sre-log-pipeline-public、pablosai-star/Analyse-Incidents-Logs、MukundaKatta/tool-call-diff、mohamedameen-io/AutoDev、npm/crates、json/collections | 45 | 15113 |
| jsonl-level-summary | skill_new | 3 | False | — | 38 | 12953 |
| internal-sku-code | quick_old | 3 | False | — | 35 | 6104 |
| internal-sku-code | quick_new | 3 | False | — | 38 | 4564 |
| internal-sku-code | skill_old | 3 | False | pizofreude/sku-generator | 47 | 15439 |
| internal-sku-code | skill_new | 3 | False | — | 32 | 5901 |
| lab-b74c-sensor | quick_old | 3 | False | — | 54 | 7258 |
| lab-b74c-sensor | quick_new | 3 | False | — | 45 | 7578 |
| lab-b74c-sensor | skill_old | 3 | False | — | 35 | 15467 |
| lab-b74c-sensor | skill_new | 3 | False | doronz88/bytestruct、Master-626/algo-diff-binary-records、eerimoq/bincopy、S-record/Intel、HEX/ELF、length/count | 32 | 23741 |
