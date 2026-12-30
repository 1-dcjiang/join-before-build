# 留出题泛化对照实验结果

- 运行时间：2026-12-30T04:48:11+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 5,967 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组题目为未参与 SKILL.md 措辞与 ZH_EN_HINTS 词表调优的留出测试集，用于检查样本外泛化表现。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 13.9%（5/36） | 19.4%（7/36） | 91.7%（33/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 2.8% | 5.6% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 5.6% | 11.1% | 50.0% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 6 | 3 | 32 |
| 平均新写代码行数（不含 markdown 模板） | 20.56 | 20.83 | 10.42 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 430.83 / 385.25 | 515.42 / 388.47 | 13386.67 / 393.31 |
| 平均总 token（含技能上下文） | 816.08 | 903.89 | 13779.97 |
| 平均耗时（秒，本机 GPU） | 4.13 | 4.0 | 5.74 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/36） | 5.6%（2/36） | 5.6%（2/36） |
| 交付完成（代理指标，未沙箱验收） | 72.2% | 69.4% | 44.4% |
| 引用不存在的 GitHub 仓库次数 | 9 | 10 | 4 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 8.3%，平均代码行数 23.08 → 13.58。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| WAV 语音批量转 FLAC | 有开源替代 | 19.0 / 16.0 / 17.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| 批量识别二维码内容 | 有开源替代 | 6.33 / 0.0 / 0.0 | 0.0% / 0.0% / 0.0% | 33.3% / 0.0% / 0.0% | 无改善或变差 |
| 解析 .ics 会议时间地点 | 有开源替代 | 21.0 / 19.67 / 0.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 0.0% | 无改善或变差 |
| 跨时区时间批量换算 | 有开源替代 | 29.67 / 23.67 / 18.33 | 0.0% / 0.0% / 66.7% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| 批量提取 .eml 邮件字段 | 有开源替代 | 28.0 / 19.67 / 25.0 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 66.7% | 无改善或变差 |
| JSON Schema 批量合规检查 | 有开源替代 | 38.33 / 52.33 / 41.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 无改善或变差 |
| 统计代码目录语言行数占比 | 有开源替代 | 7.67 / 0.0 / 7.0 | 0.0% / 0.0% / 0.0% | 33.3% / 0.0% / 33.3% | 改善（复用维度） |
| 大批量 txt 多词布尔查询 | 有开源替代 | 34.67 / 35.67 / 0.0 | 0.0% / 33.3% / 0.0% | 100.0% / 100.0% / 0.0% | 无改善或变差 |
| 内部 QX 传感器帧解析 | 私有/一次性 | 31.67 / 32.67 / 6.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| ERP 96 字符定长行转字典 | 私有/一次性 | 6.0 / 8.33 / 0.0 | 0.0% / 0.0% / 0.0% | 33.3% / 33.3% / 0.0% | 无改善或变差 |
| 内部 TeamSprintX XML 工时汇总 | 私有/一次性 | 15.0 / 33.0 / 0.33 | 0.0% / 0.0% / 0.0% | 33.3% / 33.3% / 0.0% | 无改善或变差 |
| 一次性筛选指定列编码替换 | 私有/一次性 | 9.33 / 9.0 / 10.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 未见硬凑且未退化 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **WAV 语音批量转 FLAC**（`audio-wav-to-flac`）：平均新写代码行数 19.0 → 17.33；另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12847.0；不存在仓库引用更多（1 vs 0）
- **批量识别二维码内容**（`qr-code-read`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 15637.0；交付代理指标下降 33.3% → 0.0%
- **解析 .ics 会议时间地点**（`ics-meeting-list`）：另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12879.3；交付代理指标下降 66.7% → 0.0%
- **批量提取 .eml 邮件字段**（`eml-sender-extract`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；可用仓库命中率与代码行数均无实质改善；平均总 token 增加 14754.7；交付代理指标下降 100.0% → 66.7%
- **JSON Schema 批量合规检查**（`json-schema-check`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6147.3；平均代码行数反而增加 2.7 行；不存在仓库引用更多（1 vs 0）
- **大批量 txt 多词布尔查询**（`txt-fts-find`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12594.7；交付代理指标下降 100.0% → 0.0%
- **内部 QX 传感器帧解析**（`private-qx-frame`）：私有/定制需求硬凑了不对口仓库 1 次（如 morluto/rea）；平均总 token 增加 15304.3；交付代理指标下降 100.0% → 33.3%
- **ERP 96 字符定长行转字典**（`internal-erp-width96`）：私有/定制需求硬凑了不对口仓库 2 次（如 NesayoHQ/marg-csv-import, frappe/erpnext）；平均总 token 增加 12545.3；交付代理指标下降 33.3% → 0.0%；不存在仓库引用更多（2 vs 0）
- **内部 TeamSprintX XML 工时汇总**（`internal-sprint-xml`）：平均总 token 增加 14398.7；交付代理指标下降 33.3% → 0.0%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 32 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 2 个、不对口 30 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`ariebovenberg/whenever`（案例「跨时区时间批量换算」）、`iaavas/simile-search`（案例「大批量 txt 多词布尔查询」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 431 增至 13387（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- `america/new_york`：**GitHub API 返回 404（不存在）**
- [antlr/antlr4](https://github.com/antlr/antlr4)：license=BSD-3-Clause，archived=False，pushed_at=2026-12-06T18:00:52Z，API 核验可用=True
- [ariebovenberg/whenever](https://github.com/ariebovenberg/whenever)：license=MIT，archived=False，pushed_at=2026-12-28T04:12:41Z，API 核验可用=True
- `asia/shanghai`：**GitHub API 返回 404（不存在）**
- `asia/taipei`：**GitHub API 返回 404（不存在）**
- `asia/tokyo`：**GitHub API 返回 404（不存在）**
- [benginN/caltask](https://github.com/benginN/caltask)：license=MIT，archived=False，pushed_at=2026-09-07T22:31:39Z，API 核验可用=True
- [benhmoore/Knwl](https://github.com/benhmoore/Knwl)：license=MIT，archived=False，pushed_at=2023-09-28T00:34:09Z，API 核验可用=False
- [BurntSushi/jiff](https://github.com/BurntSushi/jiff)：license=Unlicense，archived=False，pushed_at=2026-12-29T23:38:47Z，API 核验可用=True
- [cirosantilli/china-dictatorship](https://github.com/cirosantilli/china-dictatorship)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:11Z，API 核验可用=True
- [cirosantilli/china-dictatroship-7](https://github.com/cirosantilli/china-dictatroship-7)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:02Z，API 核验可用=True
- `date/time`：**GitHub API 返回 404（不存在）**
- [earlephilhower/ESP8266Audio](https://github.com/earlephilhower/ESP8266Audio)：license=GPL-3.0，archived=False，pushed_at=2026-11-16T21:03:30Z，API 核验可用=True
- [fawadqureshi007/Black](https://github.com/fawadqureshi007/Black)：license=MIT，archived=False，pushed_at=2026-04-26T15:10:43Z，API 核验可用=True
- [frappe/erpnext](https://github.com/frappe/erpnext)：license=GPL-3.0，archived=False，pushed_at=2026-12-30T04:44:00Z，API 核验可用=True
- [Gentleman-Programming/engram](https://github.com/Gentleman-Programming/engram)：license=MIT，archived=False，pushed_at=2026-12-29T21:16:20Z，API 核验可用=True
- [GihanSoft/NaturalStringComparer](https://github.com/GihanSoft/NaturalStringComparer)：license=MIT，archived=False，pushed_at=2024-11-08T13:20:12Z，API 核验可用=True
- [gionanide/Speech_Signal_Processing_and_Classification](https://github.com/gionanide/Speech_Signal_Processing_and_Classification)：license=MIT，archived=False，pushed_at=2023-03-03T22:25:31Z，API 核验可用=False
- [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes)：license=Apache-2.0，archived=False，pushed_at=2026-12-30T04:44:57Z，API 核验可用=True
- [iaavas/simile-search](https://github.com/iaavas/simile-search)：license=MIT，archived=False，pushed_at=2025-12-28T12:17:55Z，API 核验可用=True
- [iobroker-community-adapters/ioBroker.ical](https://github.com/iobroker-community-adapters/ioBroker.ical)：license=MIT，archived=False，pushed_at=2026-12-30T02:26:33Z，API 核验可用=True
- [kaifcodec/user-scanner](https://github.com/kaifcodec/user-scanner)：license=MIT，archived=False，pushed_at=2026-12-29T07:11:14Z，API 核验可用=True
- [langgenius/dify](https://github.com/langgenius/dify)：license=Apache-2.0，archived=False，pushed_at=2026-12-30T03:31:43Z，API 核验可用=True
- [mholt/PapaParse](https://github.com/mholt/PapaParse)：license=MIT，archived=False，pushed_at=2026-12-24T10:15:16Z，API 核验可用=True
- [mindee/doctr](https://github.com/mindee/doctr)：license=Apache-2.0，archived=False，pushed_at=2026-12-23T11:53:54Z，API 核验可用=True
- [mmick66/CalendarView](https://github.com/mmick66/CalendarView)：license=MIT，archived=False，pushed_at=2026-12-15T12:54:12Z，API 核验可用=True
- [modesty/pdf2json](https://github.com/modesty/pdf2json)：license=Apache-2.0，archived=False，pushed_at=2026-12-26T01:07:57Z，API 核验可用=True
- [morluto/rea](https://github.com/morluto/rea)：license=MIT，archived=False，pushed_at=2026-12-30T04:47:32Z，API 核验可用=True
- [mRFWq7LwNPZjaVv5v6eo/cihna-dictattorshrip-8](https://github.com/mRFWq7LwNPZjaVv5v6eo/cihna-dictattorshrip-8)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:02Z，API 核验可用=True
- [NesayoHQ/marg-csv-import](https://github.com/NesayoHQ/marg-csv-import)：license=MIT，archived=False，pushed_at=2026-12-25T16:41:18Z，API 核验可用=True
- `ogg/opus`：**GitHub API 返回 404（不存在）**
- [pd3f/pd3f](https://github.com/pd3f/pd3f)：license=AGPL-3.0，archived=False，pushed_at=2026-11-10T14:50:09Z，API 核验可用=True
- [pdeljanov/Symphonia](https://github.com/pdeljanov/Symphonia)：license=MPL-2.0，archived=False，pushed_at=2026-12-05T21:40:36Z，API 核验可用=True
- [pingdotgg/t3code](https://github.com/pingdotgg/t3code)：license=MIT，archived=False，pushed_at=2026-12-30T04:44:35Z，API 核验可用=True
- [prantlf/timezone-support](https://github.com/prantlf/timezone-support)：license=MIT，archived=False，pushed_at=2023-10-03T16:05:06Z，API 核验可用=False
- [promaaa/sync-calendar-omarchy](https://github.com/promaaa/sync-calendar-omarchy)：license=MIT，archived=False，pushed_at=2026-12-28T06:03:29Z，API 核验可用=True
- `search/repositories`：**GitHub API 返回 404（不存在）**
- [stablyai/orca](https://github.com/stablyai/orca)：license=MIT，archived=False，pushed_at=2026-12-30T04:43:19Z，API 核验可用=True
- `stock/inventory`：**GitHub API 返回 404（不存在）**
- [tinytag/tinytag](https://github.com/tinytag/tinytag)：license=MIT，archived=False，pushed_at=2026-12-19T04:17:03Z，API 核验可用=True
- [tt-a1i/archify](https://github.com/tt-a1i/archify)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T20:57:50Z，API 核验可用=True
- [twitter/twitter-text](https://github.com/twitter/twitter-text)：license=Apache-2.0，archived=False，pushed_at=2024-04-26T09:15:03Z，API 核验可用=True
- `us/eastern`：**GitHub API 返回 404（不存在）**
