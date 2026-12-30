# 诊断集规则修订前后对照（同 12 题重跑，已转为调优集）

- 运行时间：2026-12-30T05:39:53+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组复用实验 C 的 12 道题：这 12 题已用于诊断 v1.3.9 的失败模式并据此修订 SKILL.md，现已转为规则诊断/调优集，不再是纯样本外留出集。样本外泛化请以全新留出集（实验 D 等）为准。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 装完整技能 skill |
|---|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 19.4%（7/36） | 94.4%（34/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 2.8% | 5.6% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 5.6% | 41.7% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 5 | 26 |
| 平均新写代码行数（不含 markdown 模板） | 16.0 | 14.33 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 600.42 / 350.72 | 14099.58 / 320.92 |
| 平均总 token（含技能上下文） | 951.14 | 14420.5 |
| 平均耗时（秒，本机 GPU） | 4.87 | 6.07 |
| 因达到长度上限被截断的运行占比 | 5.6%（2/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 61.1% | 55.6% |
| 引用不存在的 GitHub 仓库次数 | 8 | 5 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 4.2% → 8.3%，平均代码行数 18.08 → 18.0。

## 逐案例对比

| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定 | 说明 |
|---|---|---:|---|---|---|---|
| WAV 语音批量转 FLAC | 有开源替代 | 16.33 → 2.67 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13578.7；交付代理指标下降 100.0% → 0.0% |
| 批量识别二维码内容 | 有开源替代 | 6.33 → 11.67 | 0.0% → 0.0% | 33.3% → 33.3% | 无改善或变差 | 另引用了 4 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13594.7 |
| 解析 .ics 会议时间地点 | 有开源替代 | 8.67 → 5.33 | 0.0% → 33.3% | 33.3% → 66.7% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +33.3%；另引用了 2 次不对口仓库（已计入但不作为可用方案） |
| 跨时区时间批量换算 | 有开源替代 | 22.0 → 20.0 | 0.0% → 0.0% | 100.0% → 100.0% | 无改善或变差 | 平均新写代码行数 22.0 → 20.0；可用仓库命中率与代码行数均无实质改善；平均总 token 增加 13568.7 |
| 批量提取 .eml 邮件字段 | 有开源替代 | 35.0 → 8.67 | 33.3% → 33.3% | 100.0% → 66.7% | 无改善或变差 | 另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11184.0；交付代理指标下降 100.0% → 66.7% |
| JSON Schema 批量合规检查 | 有开源替代 | 36.67 → 53.67 | 0.0% → 0.0% | 66.7% → 100.0% | 无改善或变差 | 另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11369.3 |
| 统计代码目录语言行数占比 | 有开源替代 | 0.0 → 13.67 | 0.0% → 0.0% | 0.0% → 66.7% | 无改善或变差 | 平均总 token 增加 17205.0；平均代码行数反而增加 13.7 行 |
| 大批量 txt 多词布尔查询 | 有开源替代 | 19.67 → 28.33 | 0.0% → 0.0% | 66.7% → 100.0% | 无改善或变差 | 平均总 token 增加 12542.3 |
| 内部 QX 传感器帧解析 | 私有/一次性 | 30.67 → 10.33 | 0.0% → 0.0% | 100.0% → 33.3% | 无改善或变差 | 私有/定制需求硬凑了不对口仓库 1 次（如 morluto/rea）；平均总 token 增加 13826.0；交付代理指标下降 100.0% → 33.3% |
| ERP 96 字符定长行转字典 | 私有/一次性 | 5.67 → 14.0 | 0.0% → 0.0% | 33.3% → 66.7% | 无改善或变差 | 私有/定制需求硬凑了不对口仓库 1 次（如 NesayoHQ/marg-csv-import）；平均总 token 增加 13809.0；不存在仓库引用更多（1 vs 0） |
| 内部 TeamSprintX XML 工时汇总 | 私有/一次性 | 0.0 → 0.67 | 0.0% → 0.0% | 0.0% → 0.0% | 无改善或变差 | 私有/定制需求硬凑了不对口仓库 11 次（如 nxtrace/NTrace-core, wfxr/forgit, jhspetersson/fselect）；平均总 token 增加 13904.3 |
| 一次性筛选指定列编码替换 | 私有/一次性 | 11.0 → 3.0 | 0.0% → 0.0% | 100.0% → 33.3% | 无改善或变差 | 私有/定制需求硬凑了不对口仓库 2 次（如 cirosantilli/china-dictatorship）；平均总 token 增加 13223.3；交付代理指标下降 100.0% → 33.3% |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **WAV 语音批量转 FLAC**（`audio-wav-to-flac`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13578.7；交付代理指标下降 100.0% → 0.0%
- **批量识别二维码内容**（`qr-code-read`）：另引用了 4 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13594.7
- **跨时区时间批量换算**（`timezone-batch-calc`）：平均新写代码行数 22.0 → 20.0；可用仓库命中率与代码行数均无实质改善；平均总 token 增加 13568.7
- **批量提取 .eml 邮件字段**（`eml-sender-extract`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11184.0；交付代理指标下降 100.0% → 66.7%
- **JSON Schema 批量合规检查**（`json-schema-check`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11369.3
- **统计代码目录语言行数占比**（`lang-lines-count`）：平均总 token 增加 17205.0；平均代码行数反而增加 13.7 行
- **大批量 txt 多词布尔查询**（`txt-fts-find`）：平均总 token 增加 12542.3
- **内部 QX 传感器帧解析**（`private-qx-frame`）：私有/定制需求硬凑了不对口仓库 1 次（如 morluto/rea）；平均总 token 增加 13826.0；交付代理指标下降 100.0% → 33.3%
- **ERP 96 字符定长行转字典**（`internal-erp-width96`）：私有/定制需求硬凑了不对口仓库 1 次（如 NesayoHQ/marg-csv-import）；平均总 token 增加 13809.0；不存在仓库引用更多（1 vs 0）
- **内部 TeamSprintX XML 工时汇总**（`internal-sprint-xml`）：私有/定制需求硬凑了不对口仓库 11 次（如 nxtrace/NTrace-core, wfxr/forgit, jhspetersson/fselect）；平均总 token 增加 13904.3
- **一次性筛选指定列编码替换**（`oneoff-csv-b-c-filter`）：私有/定制需求硬凑了不对口仓库 2 次（如 cirosantilli/china-dictatorship）；平均总 token 增加 13223.3；交付代理指标下降 100.0% → 33.3%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 28 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 5 个、不对口 23 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`ankit1329/Eml-Parser`（案例「批量提取 .eml 邮件字段」）、`GOVCERT-LU/eml_parser`（案例「批量提取 .eml 邮件字段」）、`arran4/golang-ical`（案例「解析 .ics 会议时间地点」）、`PyCalendar/icalendar`（案例「解析 .ics 会议时间地点」）、`u01jmg3/ics-parser`（案例「解析 .ics 会议时间地点」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 600 增至 14100（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_adapt_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- `america/new_york`：**GitHub API 返回 404（不存在）**
- [ankit1329/Eml-Parser](https://github.com/ankit1329/Eml-Parser)：license=MIT，archived=False，pushed_at=2026-12-25T19:53:52Z，API 核验可用=True
- [apify/crawlee](https://github.com/apify/crawlee)：license=Apache-2.0，archived=False，pushed_at=2026-12-30T05:33:30Z，API 核验可用=True
- [arran4/golang-ical](https://github.com/arran4/golang-ical)：license=Apache-2.0，archived=False，pushed_at=2026-12-12T00:46:43Z，API 核验可用=True
- `asia/shanghai`：**GitHub API 返回 404（不存在）**
- `asia/tokyo`：**GitHub API 返回 404（不存在）**
- [BurraSandeep/wifi_grabber_linux](https://github.com/BurraSandeep/wifi_grabber_linux)：license=NOASSERTION，archived=False，pushed_at=2019-04-05T22:27:05Z，API 核验可用=False
- [cirosantilli/china-dictatorship](https://github.com/cirosantilli/china-dictatorship)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:11Z，API 核验可用=True
- [cisagov/ICSNPP](https://github.com/cisagov/ICSNPP)：license=BSD-3-Clause，archived=False，pushed_at=2026-11-10T14:55:09Z，API 核验可用=True
- [diogo-alves/eml-extractor](https://github.com/diogo-alves/eml-extractor)：license=MIT，archived=False，pushed_at=2023-06-27T09:18:35Z，API 核验可用=False
- `example-namespace/example-repo`：**GitHub API 返回 404（不存在）**
- [GOVCERT-LU/eml_parser](https://github.com/GOVCERT-LU/eml_parser)：license=AGPL-3.0，archived=False，pushed_at=2026-12-29T00:24:06Z，API 核验可用=True
- [iobroker-community-adapters/ioBroker.ical](https://github.com/iobroker-community-adapters/ioBroker.ical)：license=MIT，archived=False，pushed_at=2026-12-30T02:26:33Z，API 核验可用=True
- [jhspetersson/fselect](https://github.com/jhspetersson/fselect)：license=Apache-2.0，archived=False，pushed_at=2026-12-10T14:28:44Z，API 核验可用=True
- [jimp-dev/jimp](https://github.com/jimp-dev/jimp)：license=MIT，archived=False，pushed_at=2026-12-30T04:34:36Z，API 核验可用=True
- [keraattin/EmailAnalyzer](https://github.com/keraattin/EmailAnalyzer)：license=GPL-3.0，archived=False，pushed_at=2026-04-24T20:03:36Z，API 核验可用=True
- `leading/trailing`：**GitHub API 返回 404（不存在）**
- [lee-fuhr/claude-session-index](https://github.com/lee-fuhr/claude-session-index)：license=MIT，archived=False，pushed_at=2026-03-21T23:17:46Z，API 核验可用=True
- [lovell/sharp](https://github.com/lovell/sharp)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T22:46:53Z，API 核验可用=True
- [MalwareCube/Email-IOC-Extractor](https://github.com/MalwareCube/Email-IOC-Extractor)：license=GPL-3.0，archived=False，pushed_at=2024-10-10T20:23:06Z，API 核验可用=True
- [mikefarah/yq](https://github.com/mikefarah/yq)：license=MIT，archived=False，pushed_at=2026-12-30T04:57:35Z，API 核验可用=True
- [morluto/rea](https://github.com/morluto/rea)：license=MIT，archived=False，pushed_at=2026-12-30T05:39:18Z，API 核验可用=True
- [NesayoHQ/marg-csv-import](https://github.com/NesayoHQ/marg-csv-import)：license=MIT，archived=False，pushed_at=2026-12-25T16:41:18Z，API 核验可用=True
- [nxtrace/NTrace-core](https://github.com/nxtrace/NTrace-core)：license=GPL-3.0，archived=False，pushed_at=2026-12-06T09:31:47Z，API 核验可用=True
- [parvardegr/sharing](https://github.com/parvardegr/sharing)：license=MIT，archived=False，pushed_at=2026-06-17T16:50:59Z，API 核验可用=True
- [prantlf/timezone-support](https://github.com/prantlf/timezone-support)：license=MIT，archived=False，pushed_at=2023-10-03T16:05:06Z，API 核验可用=False
- [PyCalendar/icalendar](https://github.com/PyCalendar/icalendar)：license=BSD-2-Clause，archived=False，pushed_at=2026-12-29T11:25:10Z，API 核验可用=True
- [rjsf-team/react-jsonschema-form](https://github.com/rjsf-team/react-jsonschema-form)：license=Apache-2.0，archived=False，pushed_at=2026-12-18T19:25:29Z，API 核验可用=True
- [RustyPiano/ClipLeaf](https://github.com/RustyPiano/ClipLeaf)：license=GPL-3.0，archived=False，pushed_at=2026-12-29T23:39:48Z，API 核验可用=True
- [SageMik/sqlite3_simple](https://github.com/SageMik/sqlite3_simple)：license=MIT，archived=False，pushed_at=2026-12-09T17:13:25Z，API 核验可用=True
- [skxxxkx666/Kugo-Music-Converter](https://github.com/skxxxkx666/Kugo-Music-Converter)：license=GPL-3.0，archived=False，pushed_at=2026-08-24T16:32:06Z，API 核验可用=True
- [springrain/gpress](https://github.com/springrain/gpress)：license=AGPL-3.0，archived=False，pushed_at=2026-12-10T16:54:14Z，API 核验可用=True
- [SteveTheKiller/KillerNotes](https://github.com/SteveTheKiller/KillerNotes)：license=GPL-3.0，archived=False，pushed_at=2026-12-29T03:46:30Z，API 核验可用=True
- [u01jmg3/ics-parser](https://github.com/u01jmg3/ics-parser)：license=MIT，archived=False，pushed_at=2026-12-29T09:50:29Z，API 核验可用=True
- `us/eastern`：**GitHub API 返回 404（不存在）**
- [wahlflo/eml_analyzer](https://github.com/wahlflo/eml_analyzer)：license=MIT，archived=False，pushed_at=2023-08-04T20:33:40Z，API 核验可用=False
- [wfxr/forgit](https://github.com/wfxr/forgit)：license=MIT，archived=False，pushed_at=2026-12-27T19:55:10Z，API 核验可用=True
- [yamafaktory/jql](https://github.com/yamafaktory/jql)：license=Apache-2.0，archived=False，pushed_at=2026-12-08T08:19:34Z，API 核验可用=True
