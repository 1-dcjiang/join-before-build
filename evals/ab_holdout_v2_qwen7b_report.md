# 实验 D-2 题集跨模型规模对照（规则完全冻结，换更大一档本地模型）

- 运行时间：2026-12-30T08:08:55+00:00；模型：`qwen2.5:7b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组复用实验 D-2 的 12 道题与完全相同的三臂提示、工具 schema/实现、seed 配对、temperature、num_predict 与 num_ctx，SKILL.md 规则正文逐字节未变（仅模型由 qwen2.5:3b 换为本文件 config.model 指定的更大模型），用于检验「选不准仓库」是规则文本问题还是 3B 模型能力边界。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 5.6%（2/36） | 2.8%（1/36） | 19.4%（7/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 0.0% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 0.0% | 0.0% | 16.7% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 0 | 0 | 23 |
| 平均新写代码行数（不含 markdown 模板） | 22.08 | 21.14 | 18.75 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 348.03 / 319.72 | 333.56 / 328.44 | 8382.64 / 449.03 |
| 平均总 token（含技能上下文） | 667.75 | 662.0 | 8831.67 |
| 平均耗时（秒，本机 GPU） | 6.02 | 5.97 | 9.81 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/36） | 0.0%（0/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 94.4% | 97.2% | 77.8% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 3 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 0.0%，平均代码行数 25.0 → 19.17。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 21.33 / 17.0 / 19.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| git 历史大文件排行 | 有开源替代 | 24.0 / 23.67 / 23.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| MOBI 电子书转 EPUB | 有开源替代 | 20.67 / 21.33 / 6.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 36.33 / 29.0 / 35.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 21.67 / 15.33 / 0.0 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 0.0% | 无改善或变差 |
| 批量探测 22 端口连通性 | 有开源替代 | 27.33 / 21.33 / 8.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| YAML 嵌套键拍平 | 有开源替代 | 30.33 / 25.67 / 37.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 18.33 / 21.67 / 23.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 14.0 / 14.0 / 20.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 13.33 / 13.0 / 14.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 18.33 / 22.33 / 19.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 19.33 / 29.33 / 17.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% | 无改善或变差 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：平均总 token 增加 8989.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（2 vs 0）
- **透明 PNG 垫白底转 JPG**（`png-alpha-to-white`）：另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 14408.3；交付代理指标下降 100.0% → 0.0%；不存在仓库引用更多（1 vs 0）
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 10781.3；交付代理指标下降 100.0% → 33.3%
- **YAML 嵌套键拍平**（`yaml-flatten-json`）：平均总 token 增加 6504.7；平均代码行数反而增加 6.7 行
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6438.3；平均代码行数反而增加 4.7 行
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：私有/定制需求硬凑了不对口仓库 10 次（如 antlr/antlr4, sloria/TextBlob, isnowfy/snownlp）；平均总 token 增加 11668.7

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 20 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 0 个、不对口 20 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中 API 可用但人工判为不对口的仓库未计入对口命中，示例：`antlr/antlr4`、`apify/crawlee-python`、`asyml/texar`、`browserbase/stagehand`、`dlt-hub/dlt`。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 348 增至 8383（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_qwen7b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [AlaBouali/bane](https://github.com/AlaBouali/bane)：license=MIT，archived=False，pushed_at=2025-06-02T12:16:24Z，API 核验可用=True
- [antlr/antlr4](https://github.com/antlr/antlr4)：license=BSD-3-Clause，archived=False，pushed_at=2026-12-06T18:00:52Z，API 核验可用=True
- [anushagj/VANET-Mobility](https://github.com/anushagj/VANET-Mobility)：license=NOASSERTION，archived=False，pushed_at=2015-06-15T17:52:50Z，API 核验可用=False
- [apify/crawlee-python](https://github.com/apify/crawlee-python)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T09:21:44Z，API 核验可用=True
- [asyml/texar](https://github.com/asyml/texar)：license=Apache-2.0，archived=False，pushed_at=2026-07-21T02:23:58Z，API 核验可用=True
- [browserbase/stagehand](https://github.com/browserbase/stagehand)：license=MIT，archived=False，pushed_at=2026-12-24T23:56:15Z，API 核验可用=True
- [bunnymarcus/nano-banana-3-api](https://github.com/bunnymarcus/nano-banana-3-api)：license=MIT，archived=False，pushed_at=2026-12-08T20:34:47Z，API 核验可用=True
- [charolettebradford1361985svo-bit/stable-sprite-animation](https://github.com/charolettebradford1361985svo-bit/stable-sprite-animation)：license=MIT，archived=False，pushed_at=2026-10-25T02:36:16Z，API 核验可用=True
- [crazyhitty/crop-transparent-image](https://github.com/crazyhitty/crop-transparent-image)：license=MIT，archived=False，pushed_at=2022-07-01T11:17:34Z，API 核验可用=False
- [DFKI-NI/mobipick](https://github.com/DFKI-NI/mobipick)：license=NOASSERTION，archived=False，pushed_at=2026-12-21T11:09:31Z，API 核验可用=False
- [dipanjanS/text-analytics-with-python](https://github.com/dipanjanS/text-analytics-with-python)：license=Apache-2.0，archived=False，pushed_at=2020-12-24T15:46:21Z，API 核验可用=False
- [dlt-hub/dlt](https://github.com/dlt-hub/dlt)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T21:37:26Z，API 核验可用=True
- [goku-open/goku-image-to-svg-tool](https://github.com/goku-open/goku-image-to-svg-tool)：license=MIT，archived=False，pushed_at=2026-08-21T15:38:07Z，API 核验可用=True
- [google/langextract](https://github.com/google/langextract)：license=Apache-2.0，archived=False，pushed_at=2026-12-23T23:07:39Z，API 核验可用=True
- [infinition/Bjorn](https://github.com/infinition/Bjorn)：license=MIT，archived=False，pushed_at=2026-07-20T13:09:12Z，API 核验可用=True
- [isnowfy/snownlp](https://github.com/isnowfy/snownlp)：license=MIT，archived=False，pushed_at=2020-01-19T02:39:05Z，API 核验可用=False
- [kozea/CairoSVG](https://github.com/kozea/CairoSVG)：license=LGPL-3.0，archived=False，pushed_at=2026-09-07T10:33:19Z，API 核验可用=True
- [marcodebe/dicom-ecg-plot](https://github.com/marcodebe/dicom-ecg-plot)：license=MIT，archived=False，pushed_at=2026-04-28T08:34:14Z，API 核验可用=True
- `mobi2epub/mobi2epub`：**GitHub API 返回 404（不存在）**
- [network-unit-testing-system/nuts](https://github.com/network-unit-testing-system/nuts)：license=MIT，archived=False，pushed_at=2026-08-05T02:42:17Z，API 核验可用=True
- [niyankhadka/crypto-wallet-bruteforce](https://github.com/niyankhadka/crypto-wallet-bruteforce)：license=GPL-3.0，archived=False，pushed_at=2026-10-20T04:55:16Z，API 核验可用=True
- [parvez/network_scanner](https://github.com/parvez/network_scanner)：license=MIT，archived=False，pushed_at=2026-12-29T11:53:10Z，API 核验可用=True
- `png/jpg`：**GitHub API 返回 404（不存在）**
- [pymupdf/PyMuPDF](https://github.com/pymupdf/PyMuPDF)：license=AGPL-3.0，archived=False，pushed_at=2026-12-30T01:25:59Z，API 核验可用=True
- [Role1776/netmon](https://github.com/Role1776/netmon)：license=MIT，archived=False，pushed_at=2026-10-11T10:48:40Z，API 核验可用=True
- [ros-mobile-robots/mobile_robot_description](https://github.com/ros-mobile-robots/mobile_robot_description)：license=BSD-3-Clause，archived=False，pushed_at=2021-08-28T18:23:13Z，API 核验可用=False
- [sloria/TextBlob](https://github.com/sloria/TextBlob)：license=MIT，archived=False，pushed_at=2026-12-28T15:01:23Z，API 核验可用=True
- [tamim1089/HikvisionExploiter](https://github.com/tamim1089/HikvisionExploiter)：license=GPL-3.0，archived=False，pushed_at=2025-12-22T22:57:58Z，API 核验可用=True
- [unkn0wnh4ckr/hackers-tool-kit](https://github.com/unkn0wnh4ckr/hackers-tool-kit)：license=Apache-2.0，archived=False，pushed_at=2021-06-27T21:11:15Z，API 核验可用=False
- [ZFTurbo/MobileNet-in-FPGA](https://github.com/ZFTurbo/MobileNet-in-FPGA)：license=NOASSERTION，archived=False，pushed_at=2022-06-23T18:46:57Z，API 核验可用=False
