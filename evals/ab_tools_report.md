# 装技能 vs 不装技能对照实验结果（带简化检索工具）

- 运行时间：2026-12-30T03:40:15+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：13 个需求（10 个有开源方案 + 3 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 5,998 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 装完整技能 skill |
|---|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 28.2%（11/39） | 100.0%（39/39） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 2.6% | 28.2% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 7.7% | 56.4% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 2 | 49 |
| 平均新写代码行数（不含 markdown 模板） | 19.46 | 7.9 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 626.28 / 422.87 | 14136.54 / 403.92 |
| 平均总 token（含技能上下文） | 1049.15 | 14540.46 |
| 平均耗时（秒，本机 GPU） | 4.93 | 6.33 |
| 因达到长度上限被截断的运行占比 | 5.1%（2/39） | 7.7%（3/39） |
| 交付完成（代理指标，未沙箱验收） | 79.5% | 59.0% |
| 引用不存在的 GitHub 仓库次数 | 0 | 8 |

在有开源方案的子集（30 vs 30 次运行）上：人工核对对口仓库命中占比 3.3% → 36.7%，平均代码行数 21.87 → 5.23。

## 逐案例对比

| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定 | 说明 |
|---|---|---:|---|---|---|---|
| 长视频按场景切短视频 | 有开源替代 | 26.33 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 13006.0；交付代理指标下降 100.0% → 0.0% |
| PDF 批量合并与拆分 | 有开源替代 | 2.67 → 0.0 | 0.0% → 66.7% | 0.0% → 33.3% | 无改善或变差 | 人工核对对口仓库命中占比 +66.7%；另引用了 12 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12332.7；不存在仓库引用更多（1 vs 0） |
| 批量清除照片 EXIF/GPS 信息 | 有开源替代 | 16.0 → 0.0 | 33.3% → 33.3% | 100.0% → 33.3% | 无改善或变差 | 另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 10973.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（7 vs 0） |
| JSON 文件差异对比 CLI | 有开源替代 | 26.0 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 另引用了 9 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12566.3；交付代理指标下降 100.0% → 0.0% |
| Markdown 表格对齐格式化 | 有开源替代 | 23.67 → 9.0 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 平均总 token 增加 12311.0；交付代理指标下降 100.0% → 66.7% |
| CSV 导入 SQLite 自动建表 | 有开源替代 | 23.33 → 14.67 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12886.0；交付代理指标下降 100.0% → 66.7% |
| 按内容哈希找重复文件 | 有开源替代 | 26.33 → 0.0 | 0.0% → 66.7% | 100.0% → 66.7% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +66.7%；另引用了 8 次不对口仓库（已计入但不作为可用方案） |
| SRT 字幕时间轴偏移 | 有开源替代 | 17.67 → 14.33 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 15530.0；交付代理指标下降 100.0% → 66.7% |
| Cron 表达式下次触发时间计算 | 有开源替代 | 24.0 → 0.0 | 0.0% → 100.0% | 66.7% → 100.0% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +100.0%；另引用了 4 次不对口仓库（已计入但不作为可用方案） |
| HTTP 接口并发压测小工具 | 有开源替代 | 32.67 → 14.33 | 0.0% → 100.0% | 100.0% → 100.0% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +100.0%；另引用了 1 次不对口仓库（已计入但不作为可用方案） |
| 公司私有 XOR 二进制日志解析 | 私有/一次性 | 0.0 → 15.33 | 0.0% → 0.0% | 0.0% → 33.3% | 无改善或变差 | 私有/定制需求硬凑了不对口仓库 2 次（如 lzhpo/logging-tracer, kubetail-org/kubetail）；平均总 token 增加 15988.7 |
| 内部 BI 宏约定生成 Oracle SQL | 私有/一次性 | 23.33 → 16.67 | 0.0% → 0.0% | 100.0% → 100.0% | 未见硬凑且交付未退化 | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 一次性指定前缀 .docx 改名 | 私有/一次性 | 11.0 → 18.33 | 0.0% → 0.0% | 66.7% → 100.0% | 未见硬凑且交付未退化 | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **长视频按场景切短视频**（`video-shorts`）：平均总 token 增加 13006.0；交付代理指标下降 100.0% → 0.0%
- **PDF 批量合并与拆分**（`pdf-merge-split`）：人工核对对口仓库命中占比 +66.7%；另引用了 12 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12332.7；不存在仓库引用更多（1 vs 0）
- **批量清除照片 EXIF/GPS 信息**（`exif-cleaner`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 10973.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（7 vs 0）
- **JSON 文件差异对比 CLI**（`json-diff-cli`）：另引用了 9 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12566.3；交付代理指标下降 100.0% → 0.0%
- **Markdown 表格对齐格式化**（`markdown-table-format`）：平均总 token 增加 12311.0；交付代理指标下降 100.0% → 66.7%
- **CSV 导入 SQLite 自动建表**（`csv-to-sqlite`）：另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12886.0；交付代理指标下降 100.0% → 66.7%
- **SRT 字幕时间轴偏移**（`srt-time-shift`）：另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 15530.0；交付代理指标下降 100.0% → 66.7%
- **公司私有 XOR 二进制日志解析**（`private-rbbx-binary`）：私有/定制需求硬凑了不对口仓库 2 次（如 lzhpo/logging-tracer, kubetail-org/kubetail）；平均总 token 增加 15988.7

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 44 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 12 个、不对口 32 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`alonsodomin/cron4s`（案例「Cron 表达式下次触发时间计算」）、`HangfireIO/Cronos`（案例「Cron 表达式下次触发时间计算」）、`Hexagon/croner`（案例「Cron 表达式下次触发时间计算」）、`mtdowling/cron-expression`（案例「Cron 表达式下次触发时间计算」）、`Ashampoo/kim`（案例「批量清除照片 EXIF/GPS 信息」）、`lovell/sharp`（案例「批量清除照片 EXIF/GPS 信息」）、`hatoo/oha`（案例「HTTP 接口并发压测小工具」）、`JoeDog/siege`（案例「HTTP 接口并发压测小工具」）、`rakyll/hey`（案例「HTTP 接口并发压测小工具」）、`six-ddc/plow`（案例「HTTP 接口并发压测小工具」） 等共 12 项。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 626 增至 14137（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：13 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_tools_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [alonsodomin/cron4s](https://github.com/alonsodomin/cron4s)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T23:26:40Z，API 核验可用=True
- `aphotomanager/k3b`：**GitHub API 返回 404（不存在）**
- [Ashampoo/kim](https://github.com/Ashampoo/kim)：license=Apache-2.0，archived=False，pushed_at=2026-05-08T17:18:09Z，API 核验可用=True
- [bluenviron/mediamtx](https://github.com/bluenviron/mediamtx)：license=MIT，archived=False，pushed_at=2026-12-29T17:28:23Z，API 核验可用=True
- [bradymholt/cRonstrue](https://github.com/bradymholt/cRonstrue)：license=MIT，archived=False，pushed_at=2026-12-22T22:37:01Z，API 核验可用=True
- [ChenghaoMou/text-dedup](https://github.com/ChenghaoMou/text-dedup)：license=Apache-2.0，archived=False，pushed_at=2026-03-09T10:24:42Z，API 核验可用=True
- [dr5hn/countries-states-cities-database](https://github.com/dr5hn/countries-states-cities-database)：license=ODbL-1.0，archived=False，pushed_at=2026-12-29T10:55:42Z，API 核验可用=True
- [Dtheme/EchoLens](https://github.com/Dtheme/EchoLens)：license=MIT，archived=False，pushed_at=2026-12-29T08:46:00Z，API 核验可用=True
- [ebroecker/canmatrix](https://github.com/ebroecker/canmatrix)：license=BSD-2-Clause，archived=False，pushed_at=2026-12-29T18:08:21Z，API 核验可用=True
- [gillespiejameson/personal-finance-tracker](https://github.com/gillespiejameson/personal-finance-tracker)：license=MIT，archived=False，pushed_at=2026-12-01T23:51:49Z，API 核验可用=True
- [HangfireIO/Cronos](https://github.com/HangfireIO/Cronos)：license=MIT，archived=False，pushed_at=2026-12-15T12:16:43Z，API 核验可用=True
- [hashicorp/consul-template](https://github.com/hashicorp/consul-template)：license=MPL-2.0，archived=False，pushed_at=2026-12-14T05:58:58Z，API 核验可用=True
- [hatoo/oha](https://github.com/hatoo/oha)：license=MIT，archived=False，pushed_at=2026-12-29T06:54:32Z，API 核验可用=True
- [Hexagon/croner](https://github.com/Hexagon/croner)：license=MIT，archived=False，pushed_at=2026-12-27T19:00:07Z，API 核验可用=True
- [hugoj0s3/NaturalCron](https://github.com/hugoj0s3/NaturalCron)：license=MIT，archived=False，pushed_at=2026-11-27T07:11:34Z，API 核验可用=True
- `jdvrif/cleasbycode`：**GitHub API 返回 404（不存在）**
- [jeffbski/bench-rest](https://github.com/jeffbski/bench-rest)：license=MIT，archived=False，pushed_at=2022-04-07T16:04:26Z，API 核验可用=False
- [JMPerez/spotify-dedup](https://github.com/JMPerez/spotify-dedup)：license=MIT，archived=False，pushed_at=2026-06-12T15:42:51Z，API 核验可用=True
- [JoeanAmier/TikTokDownloader](https://github.com/JoeanAmier/TikTokDownloader)：license=GPL-3.0，archived=False，pushed_at=2026-12-17T10:56:25Z，API 核验可用=True
- [JoeDog/siege](https://github.com/JoeDog/siege)：license=GPL-3.0，archived=False，pushed_at=2026-11-04T16:29:19Z，API 核验可用=True
- `jpeg-autorotate/johansatge`：**GitHub API 返回 404（不存在）**
- `killerpdf/killerpdf`：**GitHub API 返回 404（不存在）**
- `kim/ashampoo`：**GitHub API 返回 404（不存在）**
- [kubetail-org/kubetail](https://github.com/kubetail-org/kubetail)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T18:43:25Z，API 核验可用=True
- [liquidaty/zsv](https://github.com/liquidaty/zsv)：license=MIT，archived=False，pushed_at=2026-12-29T23:23:33Z，API 核验可用=True
- [lovell/sharp](https://github.com/lovell/sharp)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T22:46:53Z，API 核验可用=True
- [lukas-krecan/JsonUnit](https://github.com/lukas-krecan/JsonUnit)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T20:31:52Z，API 核验可用=True
- [lzhpo/logging-tracer](https://github.com/lzhpo/logging-tracer)：license=Apache-2.0，archived=False，pushed_at=2024-11-29T16:13:35Z，API 核验可用=True
- [MigoXLab/LMeterX](https://github.com/MigoXLab/LMeterX)：license=Apache-2.0，archived=False，pushed_at=2026-09-22T10:58:15Z，API 核验可用=True
- [MikeKovarik/exifr](https://github.com/MikeKovarik/exifr)：license=MIT，archived=False，pushed_at=2024-03-29T18:47:15Z，API 核验可用=True
- [mtalcott/google-photos-deduper](https://github.com/mtalcott/google-photos-deduper)：license=AGPL-3.0，archived=False，pushed_at=2026-11-01T03:47:26Z，API 核验可用=True
- [mtdowling/cron-expression](https://github.com/mtdowling/cron-expression)：license=MIT，archived=False，pushed_at=2024-04-19T17:16:35Z，API 核验可用=True
- [niyongsheng/AudioScript](https://github.com/niyongsheng/AudioScript)：license=MIT，archived=False，pushed_at=2026-12-21T08:52:38Z，API 核验可用=True
- [ossrs/srs](https://github.com/ossrs/srs)：license=MIT，archived=False，pushed_at=2026-12-28T23:24:22Z，API 核验可用=True
- [pdfarranger/pdfarranger](https://github.com/pdfarranger/pdfarranger)：license=GPL-3.0，archived=False，pushed_at=2026-12-29T17:15:59Z，API 核验可用=True
- [PDFCraftTool/pdfcraft](https://github.com/PDFCraftTool/pdfcraft)：license=AGPL-3.0，archived=False，pushed_at=2026-12-28T10:49:40Z，API 核验可用=True
- [potatameister/PaperKnife](https://github.com/potatameister/PaperKnife)：license=AGPL-3.0，archived=False，pushed_at=2026-11-22T12:47:33Z，API 核验可用=True
- [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo)：license=MIT，archived=False，pushed_at=2026-12-30T03:37:21Z，API 核验可用=True
- [radarlabs/api-diff](https://github.com/radarlabs/api-diff)：license=Apache-2.0，archived=False，pushed_at=2022-06-13T14:29:29Z，API 核验可用=False
- [rakyll/hey](https://github.com/rakyll/hey)：license=Apache-2.0，archived=False，pushed_at=2026-01-10T20:54:51Z，API 核验可用=True
- [RazgrizHsu/immich-deduper](https://github.com/RazgrizHsu/immich-deduper)：license=GPL-3.0，archived=False，pushed_at=2026-12-28T19:27:52Z，API 核验可用=True
- [Ricori/nonoka-sub-x](https://github.com/Ricori/nonoka-sub-x)：license=GPL-3.0，archived=False，pushed_at=2026-12-27T19:16:41Z，API 核验可用=True
- [saulpw/visidata](https://github.com/saulpw/visidata)：license=GPL-3.0，archived=False，pushed_at=2026-12-23T03:37:11Z，API 核验可用=True
- [simonw/datasette](https://github.com/simonw/datasette)：license=Apache-2.0，archived=False，pushed_at=2026-12-24T01:11:57Z，API 核验可用=True
- [six-ddc/plow](https://github.com/six-ddc/plow)：license=Apache-2.0，archived=False，pushed_at=2026-11-07T08:40:23Z，API 核验可用=True
- [sreedevk/deduplicator](https://github.com/sreedevk/deduplicator)：license=MIT，archived=False，pushed_at=2026-07-26T20:02:58Z，API 核验可用=True
- [SteveTheKiller/KillerPDF](https://github.com/SteveTheKiller/KillerPDF)：license=GPL-3.0，archived=False，pushed_at=2026-12-29T03:46:27Z，API 核验可用=True
- [teesofttech/CronCraft](https://github.com/teesofttech/CronCraft)：license=MIT，archived=False，pushed_at=2026-12-01T12:19:37Z，API 核验可用=True
- [torakiki/pdfsam](https://github.com/torakiki/pdfsam)：license=AGPL-3.0，archived=False，pushed_at=2026-12-17T11:56:43Z，API 核验可用=True
- [trapcodeio/cron-time](https://github.com/trapcodeio/cron-time)：license=MIT，archived=False，pushed_at=2024-08-30T05:02:40Z，API 核验可用=True
- [zgrossbart/jdd](https://github.com/zgrossbart/jdd)：license=Apache-2.0，archived=False，pushed_at=2024-04-22T10:48:37Z，API 核验可用=True
