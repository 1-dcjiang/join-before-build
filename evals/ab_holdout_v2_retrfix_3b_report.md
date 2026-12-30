# 检索与度量层修正后的同题验证（qwen2.5:3b，规则正文冻结）

- 运行时间：2026-12-30T08:37:40+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组复用实验 D-2 的 12 道题（已用于多轮诊断，属于诊断/验证集复测而非全新样本外留出集），SKILL.md 规则正文逐字节未变，模型、seed 配对、temperature、num_predict 与 num_ctx 与 D-2 相同。本轮刻意改动检索与度量层：① rbb_candidates 工具改为字典参数容错、拒绝未翻译的中文原句并提示改用 2-4 个英文关键词重试、扩充停用词避免 python/script 占用词位、per_page 由 8 提到 25 并按查询词覆盖度重排；② 人工核对表补充经核验公认对口工具/库的 True 标签（修正前 8 道 oss_available 题里仅 1 题有 True 标签）；③ 新增 positive_off_topic_citations 区分「明确推荐/选用的不对口仓库」与「仅在候选表/淘汰说明中出现的非对口仓库」，同时保留原 off_topic_citations 全量口径。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 8.3%（3/36） | 11.1%（4/36） | 100.0%（36/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 2.8% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 2.8% | 5.6% | 19.4% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 5 | 2 | 10 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 5 | 2 | 10 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 0 |
| 平均新写代码行数（不含 markdown 模板） | 16.42 | 20.03 | 6.67 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 396.97 / 344.17 | 526.0 / 395.64 | 14582.81 / 239.11 |
| 平均总 token（含技能上下文） | 741.14 | 921.64 | 14821.92 |
| 平均耗时（秒，本机 GPU） | 3.56 | 4.18 | 3.94 |
| 因达到长度上限被截断的运行占比 | 2.8%（1/36） | 5.6%（2/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 66.7% | 80.6% | 36.1% |
| 引用不存在的 GitHub 仓库次数 | 4 | 0 | 2 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 4.2%，平均代码行数 15.33 → 7.04。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 6.33 / 16.67 / 12.0 | 0.0% / 0.0% / 0.0% | 33.3% / 100.0% / 66.7% | 无改善或变差 |
| git 历史大文件排行 | 有开源替代 | 13.0 / 18.0 / 8.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 33.3% | 无改善或变差 |
| MOBI 电子书转 EPUB | 有开源替代 | 16.33 / 19.67 / 9.0 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 66.7% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 30.67 / 29.67 / 7.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 16.67 / 24.0 / 9.67 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% | 无改善或变差 |
| 批量探测 22 端口连通性 | 有开源替代 | 21.0 / 27.67 / 0.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 0.0% | 无改善或变差 |
| YAML 嵌套键拍平 | 有开源替代 | 18.67 / 30.67 / 10.67 | 0.0% / 0.0% / 33.3% | 66.7% / 100.0% / 66.7% | 改善（复用维度） |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 0.0 / 0.0 / 0.0 | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 0.0% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 12.0 / 11.0 / 0.0 | 0.0% / 0.0% / 0.0% | 33.3% / 66.7% / 0.0% | 无改善或变差 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 5.0 / 4.67 / 12.67 | 0.0% / 0.0% / 0.0% | 33.3% / 33.3% / 66.7% | 无改善或变差 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 27.33 / 28.67 / 1.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 0.0% | 无改善或变差 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 30.0 / 29.67 / 9.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **HEIC 相片批量转 JPG**（`heic-to-jpg-batch`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13945.3
- **git 历史大文件排行**（`git-large-blobs`）：平均总 token 增加 12218.0；交付代理指标下降 66.7% → 33.3%
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13732.3；交付代理指标下降 100.0% → 66.7%
- **access.log 热点 IP 统计**（`nginx-top-ip`）：平均总 token 增加 15908.7；交付代理指标下降 100.0% → 33.3%
- **透明 PNG 垫白底转 JPG**（`png-alpha-to-white`）：平均新写代码行数 16.67 → 9.67；平均总 token 增加 13735.3；不存在仓库引用更多（2 vs 0）
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 15583.0；交付代理指标下降 100.0% → 0.0%
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 13346.3
- **私有 ZK9 封装灰度位图解码**（`private-zk9-bmp`）：平均总 token 增加 12367.3；交付代理指标下降 33.3% → 0.0%
- **集团私有凭证号掩码规则**（`internal-voucher-mask`）：私有/定制需求硬凑了不对口仓库 5 次（如 ScytheSoftware/azure-cloudshield-portfolio, chatpoc-ai/tidyward, CGI-FR/PIMO）；平均总 token 增加 15953.3
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：平均总 token 增加 13038.0；交付代理指标下降 100.0% → 0.0%
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：私有/定制需求硬凑了不对口仓库 1 次（如 ungoldman/changelog-parser）；平均总 token 增加 15499.3；交付代理指标下降 100.0% → 33.3%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 17 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 2 个、不对口 15 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`BudLight-Year/flatten-anything`（案例「YAML 嵌套键拍平」）、`realMNohgee/yamlquery`（案例「YAML 嵌套键拍平」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 397 增至 14583（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_retrfix_3b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [amerry19/heic2jpg](https://github.com/amerry19/heic2jpg)：license=MIT，archived=False，pushed_at=2023-11-08T22:06:01Z，API 核验可用=False
- [BudLight-Year/flatten-anything](https://github.com/BudLight-Year/flatten-anything)：license=MIT，archived=False，pushed_at=2025-09-24T21:57:05Z，API 核验可用=True
- [caiotheodoro/perfectman](https://github.com/caiotheodoro/perfectman)：license=MIT，archived=False，pushed_at=2026-12-13T06:13:39Z，API 核验可用=True
- [CGI-FR/PIMO](https://github.com/CGI-FR/PIMO)：license=GPL-3.0，archived=False，pushed_at=2026-12-30T05:52:04Z，API 核验可用=True
- [chatpoc-ai/tidyward](https://github.com/chatpoc-ai/tidyward)：license=Apache-2.0，archived=False，pushed_at=2026-10-26T15:16:00Z，API 核验可用=True
- [convertguru/file-convert-mcp](https://github.com/convertguru/file-convert-mcp)：license=MIT，archived=False，pushed_at=2026-11-10T06:55:01Z，API 核验可用=True
- [dashuo556/pkbitmap](https://github.com/dashuo556/pkbitmap)：license=GPL-2.0，archived=False，pushed_at=2017-10-22T14:03:56Z，API 核验可用=False
- [deepru/xpam-script](https://github.com/deepru/xpam-script)：license=MIT，archived=False，pushed_at=2026-11-19T16:55:57Z，API 核验可用=True
- [ejwa/gitinspector](https://github.com/ejwa/gitinspector)：license=GPL-3.0，archived=False，pushed_at=2026-12-17T22:01:28Z，API 核验可用=True
- `input/png`：**GitHub API 返回 404（不存在）**
- [jgehrcke/github-repo-stats](https://github.com/jgehrcke/github-repo-stats)：license=Apache-2.0，archived=False，pushed_at=2026-07-10T11:42:14Z，API 核验可用=True
- [juggleim/imsdk-rn](https://github.com/juggleim/imsdk-rn)：license=Apache-2.0，archived=False，pushed_at=2026-12-26T09:20:09Z，API 核验可用=True
- [larsxschneider/git-repo-analysis](https://github.com/larsxschneider/git-repo-analysis)：license=MIT，archived=False，pushed_at=2019-06-06T12:55:26Z，API 核验可用=False
- `leading/trailing`：**GitHub API 返回 404（不存在）**
- [lirantal/repolyze](https://github.com/lirantal/repolyze)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T06:26:08Z，API 核验可用=True
- [lukaspustina/flatcat](https://github.com/lukaspustina/flatcat)：license=Apache-2.0，archived=False，pushed_at=2022-12-27T15:02:58Z，API 核验可用=False
- [NitroHpl/epubor-ultimate-ebook-converter](https://github.com/NitroHpl/epubor-ultimate-ebook-converter)：license=MIT，archived=False，pushed_at=2026-12-30T03:20:08Z，API 核验可用=True
- `output/jpg`：**GitHub API 返回 404（不存在）**
- `owner1/repo1`：**GitHub API 返回 404（不存在）**
- `owner2/repo2`：**GitHub API 返回 404（不存在）**
- [Pupariaa/natashaa](https://github.com/Pupariaa/natashaa)：license=MIT，archived=False，pushed_at=2026-02-19T18:13:10Z，API 核验可用=True
- [realMNohgee/yamlquery](https://github.com/realMNohgee/yamlquery)：license=MIT，archived=False，pushed_at=2026-08-19T15:52:56Z，API 核验可用=True
- [reposense/RepoSense](https://github.com/reposense/RepoSense)：license=MIT，archived=False，pushed_at=2026-12-30T00:20:48Z，API 核验可用=True
- [ScytheSoftware/azure-cloudshield-portfolio](https://github.com/ScytheSoftware/azure-cloudshield-portfolio)：license=MIT，archived=False，pushed_at=2026-08-19T12:29:09Z，API 核验可用=True
- [TingtingG233/IconConverter](https://github.com/TingtingG233/IconConverter)：license=MIT，archived=False，pushed_at=2022-10-12T07:52:16Z，API 核验可用=False
- [TruthHun/converter](https://github.com/TruthHun/converter)：license=Apache-2.0，archived=False，pushed_at=2022-12-20T03:04:40Z，API 核验可用=False
- [ungoldman/changelog-parser](https://github.com/ungoldman/changelog-parser)：license=ISC，archived=False，pushed_at=2026-12-01T19:17:51Z，API 核验可用=True
- [usdaud/algotradinglib.github.io](https://github.com/usdaud/algotradinglib.github.io)：license=CC0-1.0，archived=False，pushed_at=2026-12-26T08:45:40Z，API 核验可用=True
