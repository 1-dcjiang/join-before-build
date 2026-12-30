# 检索与度量层修正后的同题验证（qwen2.5:7b，规则正文冻结）

- 运行时间：2026-12-30T08:51:22+00:00；模型：`qwen2.5:7b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组复用实验 D-2 的 12 道题（已用于多轮诊断，属于诊断/验证集复测而非全新样本外留出集），与 qwen2.5:3b 修正验证组在同一干净提交上运行，SKILL.md 规则正文逐字节未变，seed 配对、temperature、num_predict 与 num_ctx 与 7B 规模对照组相同。检索与度量层改动同 holdout_v2_retrfix_3b 说明。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 8.3%（3/36） | 2.8%（1/36） | 13.9%（5/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 5.6% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 0.0% | 0.0% | 13.9% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 0 | 0 | 15 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 0 | 0 | 0 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 15 |
| 平均新写代码行数（不含 markdown 模板） | 21.28 | 21.64 | 17.44 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 351.72 / 309.64 | 334.42 / 319.61 | 7740.53 / 390.92 |
| 平均总 token（含技能上下文） | 661.36 | 654.03 | 8131.44 |
| 平均耗时（秒，本机 GPU） | 6.37 | 6.36 | 9.61 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/36） | 0.0%（0/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 91.7% | 100.0% | 83.3% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 2 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 8.3%，平均代码行数 24.04 → 18.58。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 20.33 / 18.67 / 17.0 | 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| git 历史大文件排行 | 有开源替代 | 24.33 / 22.33 / 26.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| MOBI 电子书转 EPUB | 有开源替代 | 21.0 / 21.33 / 12.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 34.67 / 23.67 / 28.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 20.33 / 19.67 / 5.67 | 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 66.7% | 改善（复用维度） |
| 批量探测 22 端口连通性 | 有开源替代 | 25.33 / 24.0 / 8.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| YAML 嵌套键拍平 | 有开源替代 | 30.67 / 29.67 / 33.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 15.67 / 22.33 / 16.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 14.67 / 16.0 / 16.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 8.67 / 12.33 / 11.67 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 未见硬凑且未退化 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 21.0 / 21.33 / 6.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 18.67 / 28.33 / 27.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 未见硬凑且未退化 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **git 历史大文件排行**（`git-large-blobs`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6542.3；平均代码行数反而增加 2.3 行
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：平均新写代码行数 21.0 → 12.33；平均总 token 增加 6464.3；不存在仓库引用更多（2 vs 0）
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 10557.0；交付代理指标下降 100.0% → 33.3%
- **YAML 嵌套键拍平**（`yaml-flatten-json`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6494.7；平均代码行数反而增加 3.0 行
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6402.0；平均代码行数反而增加 0.3 行
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：平均总 token 增加 6406.3；交付代理指标下降 100.0% → 33.3%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 17 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 2 个、不对口 15 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`saschiwy/HeicConverter`（案例「HEIC 相片批量转 JPG」）、`gulshan-gif/Bulk_image_re_sizer`（案例「透明 PNG 垫白底转 JPG」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 352 增至 7741（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_retrfix_7b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [choupit0/MassVulScan](https://github.com/choupit0/MassVulScan)：license=GPL-3.0，archived=False，pushed_at=2025-09-06T14:58:51Z，API 核验可用=True
- [furic/extract-alpha](https://github.com/furic/extract-alpha)：license=MIT，archived=False，pushed_at=2026-04-02T02:34:30Z，API 核验可用=True
- [galkan/flashlight](https://github.com/galkan/flashlight)：license=MIT，archived=False，pushed_at=2019-06-23T16:44:04Z，API 核验可用=False
- [gnipbao/mirage-tank-creator](https://github.com/gnipbao/mirage-tank-creator)：license=MIT，archived=False，pushed_at=2026-09-09T15:54:28Z，API 核验可用=True
- [gulshan-gif/Bulk_image_re_sizer](https://github.com/gulshan-gif/Bulk_image_re_sizer)：license=MIT，archived=False，pushed_at=2025-06-17T04:54:06Z，API 核验可用=True
- [HamzaAnis/checkSSH](https://github.com/HamzaAnis/checkSSH)：license=Apache-2.0，archived=False，pushed_at=2021-04-19T20:15:00Z，API 核验可用=False
- [HoshinoSuzumi/chronoframe](https://github.com/HoshinoSuzumi/chronoframe)：license=AGPL-3.0，archived=False，pushed_at=2026-12-30T03:46:19Z，API 核验可用=True
- [infobyte/spoilerwall](https://github.com/infobyte/spoilerwall)：license=GPL-3.0，archived=False，pushed_at=2020-06-22T11:48:08Z，API 核验可用=False
- [Jesikurr/Universal-Image-Converter](https://github.com/Jesikurr/Universal-Image-Converter)：license=MIT，archived=False，pushed_at=2025-11-17T20:29:25Z，API 核验可用=True
- [jessfraz/netscan](https://github.com/jessfraz/netscan)：license=MIT，archived=False，pushed_at=2026-11-02T22:33:21Z，API 核验可用=True
- [KFlash/seafox](https://github.com/KFlash/seafox)：license=ISC，archived=False，pushed_at=2023-03-04T05:28:00Z，API 核验可用=False
- [llamaboi55/DragShift](https://github.com/llamaboi55/DragShift)：license=MIT，archived=False，pushed_at=2026-12-29T16:27:08Z，API 核验可用=True
- [m8sec/ipparser](https://github.com/m8sec/ipparser)：license=BSD-3-Clause，archived=False，pushed_at=2023-10-21T00:32:53Z，API 核验可用=False
- [MarkoUnity/NanoAlpha](https://github.com/MarkoUnity/NanoAlpha)：license=MIT，archived=False，pushed_at=2026-09-21T09:07:02Z，API 核验可用=True
- [maxim-saplin/BulkConverterToHeic](https://github.com/maxim-saplin/BulkConverterToHeic)：license=MIT，archived=False，pushed_at=2026-06-17T06:42:00Z，API 核验可用=True
- [meriyah/meriyah](https://github.com/meriyah/meriyah)：license=ISC，archived=False，pushed_at=2026-12-30T05:54:46Z，API 核验可用=True
- `mobi2epub/mobi2epub`：**GitHub API 返回 404（不存在）**
- [Nautomation-Prime/Cisco-Discovery-Audit](https://github.com/Nautomation-Prime/Cisco-Discovery-Audit)：license=Apache-2.0，archived=False，pushed_at=2026-11-15T12:03:58Z，API 核验可用=True
- [Qwejay/ImageSplitter](https://github.com/Qwejay/ImageSplitter)：license=GPL-3.0，archived=False，pushed_at=2026-07-19T02:29:38Z，API 核验可用=True
- [saschiwy/HeicConverter](https://github.com/saschiwy/HeicConverter)：license=MIT，archived=False，pushed_at=2026-10-30T10:05:03Z，API 核验可用=True
- [Swarpfoundation/video-bg-remover-android](https://github.com/Swarpfoundation/video-bg-remover-android)：license=MIT，archived=False，pushed_at=2026-02-25T01:28:15Z，API 核验可用=True
- [vinitshahdeo/PortScanner](https://github.com/vinitshahdeo/PortScanner)：license=MIT，archived=False，pushed_at=2024-06-07T19:59:25Z，API 核验可用=True
- [ZJUZhiyuCai/transparent-background-4k](https://github.com/ZJUZhiyuCai/transparent-background-4k)：license=MIT，archived=False，pushed_at=2026-07-28T01:11:24Z，API 核验可用=True
