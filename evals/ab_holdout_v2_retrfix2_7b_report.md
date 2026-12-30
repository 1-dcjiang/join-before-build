# 检索守卫 v2.1 复测（qwen2.5:7b，规则正文冻结）

- 运行时间：2026-12-30T09:33:02+00:00；模型：`qwen2.5:7b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组与 holdout_v2_retrfix2_3b 在同一干净提交上运行，工具侧改动与 3B 组相同，规则正文逐字节未变；题集为 D-2 的 12 题（诊断集复测，非全新样本外），seed 配对与采样参数与 D-4 / D-3 一致。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 8.3%（3/36） | 5.6%（2/36） | 22.2%（8/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 2.8% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 0.0% | 0.0% | 4.2% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 0.0% / 0.0% | 0.0% / 0.0% | 2.8% / 4.2% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 2.8% | 0.0% | 22.2% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 3 | 0 | 29 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 3 | 0 | 2 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 27 |
| 平均新写代码行数（不含 markdown 模板） | 20.86 | 22.53 | 17.17 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 399.81 / 325.11 | 358.14 / 339.36 | 8800.17 / 465.25 |
| 平均总 token（含技能上下文） | 724.92 | 697.5 | 9265.42 |
| 平均耗时（秒，本机 GPU） | 6.51 | 6.72 | 13.92 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/36） | 0.0%（0/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 91.7% | 100.0% | 72.2% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 5 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 4.2%，平均代码行数 24.0 → 17.25。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 17.67 / 19.67 / 20.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| git 历史大文件排行 | 有开源替代 | 27.0 / 21.0 / 14.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |
| MOBI 电子书转 EPUB | 有开源替代 | 17.0 / 13.67 / 6.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 30.67 / 30.33 / 25.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 21.33 / 18.33 / 0.0 | 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 33.3% | 改善（复用维度） |
| 批量探测 22 端口连通性 | 有开源替代 | 24.67 / 26.67 / 8.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| YAML 嵌套键拍平 | 有开源替代 | 33.0 / 24.0 / 41.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 20.67 / 33.0 / 21.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 14.67 / 17.33 / 17.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 4.33 / 13.0 / 10.0 | 0.0% / 0.0% / 0.0% | 33.3% / 100.0% / 66.7% | 未见硬凑且未退化 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 20.67 / 25.33 / 13.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 18.67 / 28.0 / 27.33 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 未见硬凑且未退化 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **HEIC 相片批量转 JPG**（`heic-to-jpg-batch`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6609.7；平均代码行数反而增加 3.0 行
- **git 历史大文件排行**（`git-large-blobs`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11652.7；交付代理指标下降 100.0% → 66.7%；不存在仓库引用更多（2 vs 0）
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：平均总 token 增加 6392.3；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（2 vs 0）
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 11 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13605.3；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（1 vs 0）
- **YAML 嵌套键拍平**（`yaml-flatten-json`）：平均总 token 增加 5442.7
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6435.7；平均代码行数反而增加 1.0 行；交付代理指标下降 100.0% → 66.7%
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：平均总 token 增加 6578.0；交付代理指标下降 100.0% → 66.7%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 33 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 1 个、不对口 32 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`gulshan-gif/Bulk_image_re_sizer`（案例「透明 PNG 垫白底转 JPG」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 400 增至 8800（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_retrfix2_7b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [adamserafini/zaml](https://github.com/adamserafini/zaml)：license=BSD-3-Clause，archived=False，pushed_at=2023-12-12T18:24:52Z，API 核验可用=False
- [ald3ns/xz-backdoor-github-analysis](https://github.com/ald3ns/xz-backdoor-github-analysis)：license=MIT，archived=False，pushed_at=2024-03-30T18:33:33Z，API 核验可用=True
- [artzub/GitHubVisualizer](https://github.com/artzub/GitHubVisualizer)：license=Apache-2.0，archived=False，pushed_at=2023-06-20T10:53:52Z，API 核验可用=False
- [Bestbow35/rackward](https://github.com/Bestbow35/rackward)：license=AGPL-3.0，archived=False，pushed_at=2026-12-29T23:59:54Z，API 核验可用=True
- [bunnymarcus/nano-banana-3-api](https://github.com/bunnymarcus/nano-banana-3-api)：license=MIT，archived=False，pushed_at=2026-12-08T20:34:47Z，API 核验可用=True
- [Cactusinhand/filter-repo-rs](https://github.com/Cactusinhand/filter-repo-rs)：license=MIT，archived=False，pushed_at=2026-12-27T03:28:56Z，API 核验可用=True
- [CodeDead/Advanced-PortChecker](https://github.com/CodeDead/Advanced-PortChecker)：license=GPL-3.0，archived=False，pushed_at=2026-12-05T17:16:54Z，API 核验可用=True
- [compose-spec/compose-go](https://github.com/compose-spec/compose-go)：license=Apache-2.0，archived=False，pushed_at=2026-12-28T06:10:23Z，API 核验可用=True
- [DataJuggler/TransparencyMaker](https://github.com/DataJuggler/TransparencyMaker)：license=MIT，archived=False，pushed_at=2020-03-06T15:42:32Z，API 核验可用=False
- [ding-git/image-add-logo](https://github.com/ding-git/image-add-logo)：license=MIT，archived=False，pushed_at=2026-06-17T01:19:39Z，API 核验可用=True
- [Divyansh6661/Universal-Image-Format-Converter](https://github.com/Divyansh6661/Universal-Image-Format-Converter)：license=MIT，archived=False，pushed_at=2026-02-03T12:29:57Z，API 核验可用=True
- [emadasefi/PortChecker](https://github.com/emadasefi/PortChecker)：license=MIT，archived=False，pushed_at=2024-12-07T13:33:03Z，API 核验可用=True
- [ezremove/skills](https://github.com/ezremove/skills)：license=Apache-2.0，archived=False，pushed_at=2026-08-20T02:44:23Z，API 核验可用=True
- [Flyrell/hourgit](https://github.com/Flyrell/hourgit)：license=GPL-3.0，archived=False，pushed_at=2026-09-20T10:26:30Z，API 核验可用=True
- [GhostTroops/scan4all](https://github.com/GhostTroops/scan4all)：license=BSD-3-Clause，archived=False，pushed_at=2026-11-21T04:09:32Z，API 核验可用=True
- `git-tools/git-size`：**GitHub API 返回 404（不存在）**
- `git-tools/git-stats`：**GitHub API 返回 404（不存在）**
- [githru/githru](https://github.com/githru/githru)：license=MIT，archived=False，pushed_at=2022-05-29T15:39:54Z，API 核验可用=False
- [gulshan-gif/Bulk_image_re_sizer](https://github.com/gulshan-gif/Bulk_image_re_sizer)：license=MIT，archived=False，pushed_at=2025-06-17T04:54:06Z，API 核验可用=True
- [HamzaAnis/checkSSH](https://github.com/HamzaAnis/checkSSH)：license=Apache-2.0，archived=False，pushed_at=2021-04-19T20:15:00Z，API 核验可用=False
- [HoshinoSuzumi/chronoframe](https://github.com/HoshinoSuzumi/chronoframe)：license=AGPL-3.0，archived=False，pushed_at=2026-12-30T03:46:19Z，API 核验可用=True
- `ip/port`：**GitHub API 返回 404（不存在）**
- [isemenkov/libpasyaml](https://github.com/isemenkov/libpasyaml)：license=GPL-3.0，archived=False，pushed_at=2026-12-15T04:59:25Z，API 核验可用=True
- [joeyagreco/ranger-reloaded](https://github.com/joeyagreco/ranger-reloaded)：license=MIT，archived=False，pushed_at=2023-01-09T14:14:43Z，API 核验可用=False
- [kaungmyatlwin/myanmar-phonenumber](https://github.com/kaungmyatlwin/myanmar-phonenumber)：license=Apache-2.0，archived=False，pushed_at=2024-07-11T13:26:23Z，API 核验可用=True
- [KFlash/seafox](https://github.com/KFlash/seafox)：license=ISC，archived=False，pushed_at=2023-03-04T05:28:00Z，API 核验可用=False
- [liamg/furious](https://github.com/liamg/furious)：license=GPL-3.0，archived=False，pushed_at=2025-12-05T02:32:22Z，API 核验可用=True
- [logdok/skill_convert_to_svg](https://github.com/logdok/skill_convert_to_svg)：license=MIT，archived=False，pushed_at=2026-11-15T22:13:36Z，API 核验可用=True
- [luxmargos/obsidian-canvas-card-bg-remover](https://github.com/luxmargos/obsidian-canvas-card-bg-remover)：license=MIT，archived=False，pushed_at=2024-01-03T08:41:50Z，API 核验可用=True
- [m8sec/ipparser](https://github.com/m8sec/ipparser)：license=BSD-3-Clause，archived=False，pushed_at=2023-10-21T00:32:53Z，API 核验可用=False
- [MarkoUnity/NanoAlpha](https://github.com/MarkoUnity/NanoAlpha)：license=MIT，archived=False，pushed_at=2026-09-21T09:07:02Z，API 核验可用=True
- [meriyah/meriyah](https://github.com/meriyah/meriyah)：license=ISC，archived=False，pushed_at=2026-12-30T09:07:46Z，API 核验可用=True
- `mobi2epub/mobi2epub`：**GitHub API 返回 404（不存在）**
- [Nautomation-Prime/Cisco-Discovery-Audit](https://github.com/Nautomation-Prime/Cisco-Discovery-Audit)：license=Apache-2.0，archived=False，pushed_at=2026-11-15T12:03:58Z，API 核验可用=True
- [nikitaferret/GameScorePad](https://github.com/nikitaferret/GameScorePad)：license=MIT，archived=False，pushed_at=2026-11-18T06:19:24Z，API 核验可用=True
- [PaulHatch/semantic-version](https://github.com/PaulHatch/semantic-version)：license=MIT，archived=False，pushed_at=2026-11-02T22:33:35Z，API 核验可用=True
- [pomber/git-history](https://github.com/pomber/git-history)：license=MIT，archived=False，pushed_at=2024-10-10T10:15:02Z，API 核验可用=True
- [pxmpsdev/devlens-agent](https://github.com/pxmpsdev/devlens-agent)：license=MIT，archived=False，pushed_at=2026-08-09T19:46:18Z，API 核验可用=True
- [qcy-hash/wow-forever-icons-png](https://github.com/qcy-hash/wow-forever-icons-png)：license=MIT，archived=False，pushed_at=2026-11-04T16:29:25Z，API 核验可用=True
- [rackerlabs/scantron](https://github.com/rackerlabs/scantron)：license=Apache-2.0，archived=False，pushed_at=2023-07-17T19:01:21Z，API 核验可用=False
- [rangerscience/maptionary](https://github.com/rangerscience/maptionary)：license=MIT，archived=False，pushed_at=2017-09-13T06:44:27Z，API 核验可用=False
- [rbayuokt/expo-background-removal](https://github.com/rbayuokt/expo-background-removal)：license=MIT，archived=False，pushed_at=2026-09-11T00:37:02Z，API 核验可用=True
- [robertdavidgraham/masscan](https://github.com/robertdavidgraham/masscan)：license=AGPL-3.0，archived=False，pushed_at=2026-10-05T19:51:27Z，API 核验可用=True
- [rubberduck203/GitNStats](https://github.com/rubberduck203/GitNStats)：license=MIT，archived=False，pushed_at=2020-11-27T12:18:11Z，API 核验可用=False
- [rverton/webanalyze](https://github.com/rverton/webanalyze)：license=MIT，archived=False，pushed_at=2026-09-19T09:23:31Z，API 核验可用=True
- [SDS-Mode/trayce](https://github.com/SDS-Mode/trayce)：license=MIT，archived=False，pushed_at=2026-06-26T01:23:25Z，API 核验可用=True
- [The-Swarm-Corporation/AgentParse](https://github.com/The-Swarm-Corporation/AgentParse)：license=MIT，archived=False，pushed_at=2025-10-13T04:15:28Z，API 核验可用=True
- [ThyMystifiedSky/GitCraft](https://github.com/ThyMystifiedSky/GitCraft)：license=GPL-3.0，archived=False，pushed_at=2026-12-29T09:31:41Z，API 核验可用=True
- [ViveKeviV/cakephp-image-component](https://github.com/ViveKeviV/cakephp-image-component)：license=GPL-2.0，archived=False，pushed_at=2015-06-15T14:26:07Z，API 核验可用=False
