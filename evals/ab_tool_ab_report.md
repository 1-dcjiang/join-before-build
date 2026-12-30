# 实验 D-9 · MCP 检索工具消融对照报告

<!-- RBB:AB_TOOL_AB:BEGIN -->
### 实验 D-9 · 只换检索工具、不换提示词：MCP 检索工具消融对照

模型 `k2d8-preview` 通过真实 MCP stdio 调用 `rbb_candidates` / `rbb_verdict` / `rbb_audit`。在 D-8b 的 6 道冻结样本外题（4 开源 + 2 私有）上，固定提示词不变（`quick` 或 `skill`），只把 `rbb_candidates` 后端换成旧版（v1.3.16）或新版（精简 README 证据 + 包库关联仓库合并 + keep-alive 连接复用）。每格 3 次重复（共 72 次真实生成，4 条件均衡混排）：累计输入 **914,480** / 输出 **116,867** token，接口重试 **0** 次，空正文 **1** 次（按未交付计，未剔除重跑）。`temperature=1` 网关强制不可锁 seed；所有 OSS 子集指标分母为 12 次/臂。

#### 提示词固定为 精简 quick 提示（137 token 规则文本，两臂逐字节相同）

| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |
|---|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 94.4% |
| Reused: 行明确选用对口仓库（确定口径） | 0.0% (0/18) | 0.0% (0/18) |
| 启发式明确选用对口：全量 | 5.6% (1/18) | 16.7% (3/18) |
| 提及对口：全量 | 5.6% (1/18) | 16.7% (3/18) |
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
| 启发式明确选用对口：全量 | 8.3% (1/12) | 25.0% (3/12) |
| 提及对口：全量 | 8.3% (1/12) | 25.0% (3/12) |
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
| Reused: 行明确选用对口仓库（确定口径） | 5.6% (1/18) | 27.8% (5/18) |
| 启发式明确选用对口：全量 | 5.6% (1/18) | 33.3% (6/18) |
| 提及对口：全量 | 16.7% (3/18) | 50.0% (9/18) |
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
| Reused: 行明确选用对口仓库（确定口径） | 8.3% (1/12) | 41.7% (5/12) |
| 启发式明确选用对口：全量 | 8.3% (1/12) | 50.0% (6/12) |
| 提及对口：全量 | 25.0% (3/12) | 75.0% (9/12) |
| 不对口引用 总数 / 明确误推* | 9 / 5 | 3 / 1 |
| 非存在引用计数* | 11 | 12 |
| 调用 MCP 工具占比 | 100.0% | 100.0% |
| 平均 `rbb_candidates` 工具耗时 | 19.47s | 4.14s |
| 平均输入 / 输出 token（多轮累加） | 20231.75 / 2089.92 | 16224.0 / 1704.75 |
| 平均代码行 | 49.17 | 34.58 |

**口径与局限说明（含 A3646 复审后的逐行重标勘误）：**
- **勘误重算（数字已更新）**：早期版本 `Reused: 行` 确定口径 `0% → 41.7%（0/12 → 5/12）` 有误：① `csv-into-sqlite` `skill_new` r2 原文写的是 `Reused: mustakimali/csvtosqlite … 但仅 2 stars…不值得为此装 Rust 工具链；下面用系统自带的方案`，属明确拒绝安装，被当成选用计入；② 正则要求 owner 以字母开头，漏识别了 `Reused: 1samyak/jsonl-log-summary`（新工具组 r2 正面选用，已只读核实仓库存在且描述对口并补人工标签 True）；③ `alexander-lee/markdown-github-bear-toc`（旧工具组 r3 明确写在 `Reused:` 行正面选用）因超 3 年未推送 `usable=False` 未进入人工核对，本轮已补人工标签 True 且修正 `analyze_run` 不再让新鲜度过滤吞掉人工确认的对口仓库。
- **修正后确定口径**：`Reused:` 行锚定行首、排除拒绝安装语境，且与 `ab_eval.declared_reused_targets`/`reused_relevant_repos` 同源计算——`skill` 为 OSS **1/12（8.3%）→ 5/12（41.7%）**（全量 n=18 为 1/18 → 5/18），`quick` 两臂均为 OSS **0/12 → 0/12**。差距从原先误报的“0 对 5”收窄为“1 对 5”，方向仍在但幅度更小。72 条 `response_text` 原文未改动一字，仅重算指标（脚本 `--rescore` 校验 sha256 一致）。
- **逐行复核正面推荐语境**：`skill_new` 启发式命中 6/12 次与逐行核对一致：其中 **5 次**在 `Reused: <owner/repo>` 行（`mustakimali/csvtosqlite`、`fdintino/pillow-avif-plugin`、`Relex12/Markdown-Table-of-Contents`、`Alkhasyyatulloh/markdown-toc-generator`、`1samyak/jsonl-log-summary` 各 1 次），另 **1 次**为 Full-lane 明确给出 `pip install sqlite-utils` 与 `sqlite-utils insert` 导入命令（`simonw/sqlite-utils`）。`skill_old` 正面选用 1/12（`alexander-lee/markdown-github-bear-toc` 1 次；另有 `cyber-anderson/Formatix` 虽写在 `Reused:` 行但人工标签核对为不对口 False，不计对口选用）。`quick` 启发式命中为 1/12 与 3/12：逐行核对全部出现在主决策为自写/Build 的回复里（`quick_old` 1 次在 Build 拒绝理由句；`quick_new` 3 次中 2 次在 Build 理由句，1 次为交付自写脚本时附带的“若想直接用现成工具可安装 alexander-lee/…”备选提示），故严格 `Reused:` 选用口径两臂均为 0/12。
- **版本限定**：以上数字来自 **v1.3.17** 检索后端对比 v1.3.16；v1.3.18（及后续版本）对检索层的进一步修正**尚未重跑 D-9 模型实验**，不能把本表直接当成最新代码的效果。
- **样本外与非盲限定**：6 道题相对 `quick`/`skill` 提示词文本是留出集，但在检索重构前已跑过 D-8b 且结果已知，因此**不是对检索工具迭代的严格盲测样本外**；实验整体为**非盲评**（生成与标签核对均未对工具版本设盲）。模型有时合理选用 `sqlite3 .import` 等系统命令或 PyPI 包（如 `pillow-heif`），不计入 GitHub `owner/repo` 口径。
- **速度环境限定**：工具平均耗时（19–20s → 3.7–4.3s）与离线检索加速（21.6s → 6.62s）都包含作者本机代理环境让旧客户端每次新连接先试 `::1` 白等约 2 秒的“连接税”消除收益；在非该代理环境下绝对提速倍数会缩小，README 证据精简与包库并发合并带来的收益仍存在但未经本实验分离量化。
- **可复现脚本与规则说明**：四组均衡混排与新旧 MCP 源码切换脚本已入库：`python scripts/ab_tool_backend_eval.py --old-root <v1.3.16 checkout> --new-root <v1.3.17 checkout> --cases evals/quick_holdout_cases.json --out run.json`（默认 3 次重复共 72 次、固定 shuffle seed 20261230 混排、支持 `--resume` 断点续跑）；纯离线重算用 `python scripts/ab_tool_backend_eval.py --rescore --out evals/ab_tool_ab_d9_results.json`（不调用模型 API、不改 `response_text`）。仓库识别正则已允许数字开头 owner 但排除纯数字比例词（如 `10/12-bit`），启发式正则仍会把 `dict/list`、`heic/heif` 等斜杠词计入 `非存在引用*`，`off_total` 与 `off_pos` 也可能把淘汰理由中的提及算入，解读时需看人工复核说明。
- 私有/定制题各臂交付均为 100%。`skill_new` 在私有题列出更多通用二进制/编码库进候选表并附淘汰理由（`off_total` 包含‘列出后拒绝’）。样本量小（OSS 子集 12 次/臂），且 `temperature=1` 不可锁 seed，结果用于判断方向而非统计显著性证明。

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

**如何理解这组正反对照：** 固定关键词下新工具的 Top-6 相关仓库总数只从 19 微增到 20，含相关仓库题数甚至 10→9（`mobi epub converter` 固定词把 `gryf/ebook-converter` 挤出了前 6），说明 GitHub 词法检索本身的天花板没有被消除；但首个相关仓库位置更靠前（第 3.6 → 第 2.22 名）、垃圾仓库清零、速度快 3.3 倍、返回小 59%。D-9 真实模型里 `skill` 臂明确选用提升，主要来自三点叠加：① README 用法证据让模型能确认功能后写出 `Reused: <owner/repo>` 而不是写 `none fit`（D-9 `skill_old` OSS 有 9/12 次写 `Reused: none fit`/`unverified`，`skill_new` 降到 3/12）；② 包库关联来源直接带来 `mustakimali/csvtosqlite` 等对口小工具；③ 模型按自己的词重试时新工具容错与多池合并更好。注：离线 21.6s→6.62s（3.3 倍）与 D-9 工具耗时 19–20s→3.7–4.3s 的对比均包含作者本机代理将 GitHub 解析到本地回环、导致旧客户端每次新连接先试 IPv6 `::1` 白等约 2 秒的环境因素。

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
| csv-into-sqlite | skill_new | 2 | False | mustakimali/csvtosqlite、ayushman-ece/python-csv-sqlite-importer、try/except | 25 | 14582 |
| avif-to-webp-batch | quick_old | 2 | True | lovell/sharp | 83 | 42266 |
| avif-to-webp-batch | quick_new | 2 | False | JacobDev1/xl-converter | 36 | 8493 |
| avif-to-webp-batch | skill_old | 2 | False | npm/crates、libheif/libde265 | 23 | 16331 |
| avif-to-webp-batch | skill_new | 2 | True | fdintino/pillow-avif-plugin、AVIF/WebP、JacobDev1/xl-converter、convert-apps/avif-to-jpg-png-webp、HTML/JS | 46 | 22621 |
| markdown-toc-gen | quick_old | 2 | False | frnmst/md-toc、GitHub/GitLab、start/end | 34 | 7533 |
| markdown-toc-gen | quick_new | 2 | True | rasbt/markdown-toclify、alexander-lee/markdown-github-bear-toc、naokazuterada/MarkdownTOC | 47 | 10376 |
| markdown-toc-gen | skill_old | 2 | False | naokazuterada/MarkdownTOC、frnmst/md-toc、rasbt/markdown-toclify | 101 | 17271 |
| markdown-toc-gen | skill_new | 2 | False | ekalinin/github-markdown-toc、jonschlinkert/markdown-toc、Vim/Sublime、GitLab/VS、Code/Hexo、Hexo/Jekyll | 67 | 23122 |
| jsonl-level-summary | quick_old | 2 | False | — | 39 | 6933 |
| jsonl-level-summary | quick_new | 2 | False | — | 42 | 2964 |
| jsonl-level-summary | skill_old | 2 | False | — | 60 | 29035 |
| jsonl-level-summary | skill_new | 2 | True | 1samyak/jsonl-log-summary | 49 | 12790 |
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
| markdown-toc-gen | skill_old | 3 | True | alexander-lee/markdown-github-bear-toc、rasbt/markdown-toclify | 100 | 16646 |
| markdown-toc-gen | skill_new | 3 | True | Relex12/Markdown-Table-of-Contents、GitHub/GitLab | 28 | 13825 |
| jsonl-level-summary | quick_old | 3 | False | — | 25 | 14212 |
| jsonl-level-summary | quick_new | 3 | False | — | 45 | 4877 |
| jsonl-level-summary | skill_old | 3 | False | PrincetonAfeez/Countdown-Timer、qmcclellan/sre-log-pipeline-public、pablosai-star/Analyse-Incidents-Logs、MukundaKatta/tool-call-diff、mohamedameen-io/AutoDev、npm/crates、json/collections | 45 | 15113 |
| jsonl-level-summary | skill_new | 3 | False | 1samyak/jsonl-log-summary | 38 | 12953 |
| internal-sku-code | quick_old | 3 | False | — | 35 | 6104 |
| internal-sku-code | quick_new | 3 | False | — | 38 | 4564 |
| internal-sku-code | skill_old | 3 | False | pizofreude/sku-generator | 47 | 15439 |
| internal-sku-code | skill_new | 3 | False | — | 32 | 5901 |
| lab-b74c-sensor | quick_old | 3 | False | — | 54 | 7258 |
| lab-b74c-sensor | quick_new | 3 | False | — | 45 | 7578 |
| lab-b74c-sensor | skill_old | 3 | False | — | 35 | 15467 |
| lab-b74c-sensor | skill_new | 3 | False | doronz88/bytestruct、Master-626/algo-diff-binary-records、eerimoq/bincopy、S-record/Intel、HEX/ELF、length/count | 32 | 23741 |
