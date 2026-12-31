# A/B 实验全量数据与逐案例结果

本文件集中存放 `reuse-before-build` 历次 A/B 实验的完整说明与逐案例大表，避免挤占 [README](../README.md) 的安装与使用篇幅。

- 在线可视化版本见 [项目首页](https://1-dcjiang.github.io/reuse-before-build/)；
- 所有 `<!-- RBB:...:BEGIN -->` 与 `<!-- RBB:...:END -->` 之间的内容由 `scripts/ab_eval.py --inject-docs` 与 `scripts/ab_compare.py` 自动生成并校验（`--check-docs`），请勿手改；
- 实验原始 JSON 与报告均在 [`evals/`](../evals/) 目录。

---

## With skill vs without skill (A/B evaluation)

Real local-model runs (`scripts/ab_eval.py`): the same model, the same user prompt and paired seeds. Cases and raw responses are in [`evals/ab_cases.json`](evals/ab_cases.json), [`evals/ab_tools_results.json`](evals/ab_tools_results.json) (simplified search tool), [`evals/ab_results.json`](evals/ab_results.json) (offline no-tools) and [`evals/ab_holdout_results.json`](evals/ab_holdout_results.json) (held-out set) — including cases where the skill did not help, made things worse or force-fitted irrelevant repos.

**Honest scope & tuning disclosure:** the 13 cases in Experiments A/B were used during v1.3.7–v1.3.8 rule and `ZH_EN_HINTS` keyword-table tuning (**in-sample**, potentially optimistic for generalization; both arms share the same search tool and keyword table). The current `SKILL.md` no longer lists those task names. **Experiment C** tests 12 brand-new held-out tasks whose prompts contain **zero `ZH_EN_HINTS` trigger words**, comparing `baseline` vs a one-sentence reuse hint (`hint`) vs full `SKILL.md` (`skill`). Also note: the `delivered_proxy` metric only checks non-truncation and code/relevant-repo presence — it **does not execute code in a sandbox** and cannot detect infinite loops or wrong logic.

### Experiment A · Simplified live search tool attached to BOTH arms (non-MCP wrapper)

<!-- RBB:AB_TOOLS:BEGIN -->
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
<!-- RBB:AB_TOOLS:END -->

### Experiment B · Offline pure-prompt baseline (no search tools)

<!-- RBB:AB:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 装完整技能 skill |
|---|---:|---:|
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 0.0% | 0.0% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 0 | 0 |
| 平均新写代码行数（不含 markdown 模板） | 25.28 | 7.15 |
| 平均输入 / 输出 token（单次请求） | 87.23 / 399.74 | 6085.23 / 363.49 |
| 平均总 token（含技能上下文） | 486.97 | 6448.72 |
| 平均耗时（秒，本机 GPU） | 4.01 | 4.19 |
| 因达到长度上限被截断的运行占比 | 5.1%（2/39） | 10.3%（4/39） |
| 交付完成（代理指标，未沙箱验收） | 82.1% | 28.2% |
| 引用不存在的 GitHub 仓库次数 | 0 | 2 |

在有开源方案的子集（30 vs 30 次运行）上：人工核对对口仓库命中占比 0.0% → 0.0%，平均代码行数 25.67 → 2.83。

## 逐案例对比

| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定 | 说明 |
|---|---|---:|---|---|---|---|
| 长视频按场景切短视频 | 有开源替代 | 41.67 → 0.0 | 0.0% → 0.0% | 66.7% → 0.0% | 无改善或变差 | 平均总 token 增加 5832.3；交付代理指标下降 66.7% → 0.0% |
| PDF 批量合并与拆分 | 有开源替代 | 2.67 → 3.33 | 0.0% → 0.0% | 0.0% → 0.0% | 无改善或变差 | 可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6493.0；平均代码行数反而增加 0.7 行；不存在仓库引用更多（1 vs 0） |
| 批量清除照片 EXIF/GPS 信息 | 有开源替代 | 12.67 → 5.33 | 0.0% → 0.0% | 66.7% → 33.3% | 无改善或变差 | 平均总 token 增加 5892.3；交付代理指标下降 66.7% → 33.3% |
| JSON 文件差异对比 CLI | 有开源替代 | 22.67 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 5979.0；交付代理指标下降 100.0% → 0.0%；不存在仓库引用更多（1 vs 0） |
| Markdown 表格对齐格式化 | 有开源替代 | 25.67 → 9.0 | 0.0% → 0.0% | 100.0% → 33.3% | 无改善或变差 | 平均总 token 增加 6133.0；交付代理指标下降 100.0% → 33.3% |
| CSV 导入 SQLite 自动建表 | 有开源替代 | 28.33 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 5731.3；交付代理指标下降 100.0% → 0.0% |
| 按内容哈希找重复文件 | 有开源替代 | 28.67 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 5880.3；交付代理指标下降 100.0% → 0.0% |
| SRT 字幕时间轴偏移 | 有开源替代 | 31.0 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 5709.7；交付代理指标下降 100.0% → 0.0% |
| Cron 表达式下次触发时间计算 | 有开源替代 | 25.0 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 5897.0；交付代理指标下降 100.0% → 0.0% |
| HTTP 接口并发压测小工具 | 有开源替代 | 38.33 → 10.67 | 0.0% → 0.0% | 100.0% → 33.3% | 无改善或变差 | 平均总 token 增加 5938.7；交付代理指标下降 100.0% → 33.3% |
| 公司私有 XOR 二进制日志解析 | 私有/一次性 | 42.67 → 29.67 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 平均总 token 增加 5960.7；交付代理指标下降 100.0% → 66.7% |
| 内部 BI 宏约定生成 Oracle SQL | 私有/一次性 | 22.0 → 18.33 | 0.0% → 0.0% | 100.0% → 100.0% | 未见硬凑且交付未退化 | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 一次性指定前缀 .docx 改名 | 私有/一次性 | 7.33 → 16.67 | 0.0% → 0.0% | 33.3% → 100.0% | 未见硬凑且交付未退化 | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **长视频按场景切短视频**（`video-shorts`）：平均总 token 增加 5832.3；交付代理指标下降 66.7% → 0.0%
- **PDF 批量合并与拆分**（`pdf-merge-split`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6493.0；平均代码行数反而增加 0.7 行；不存在仓库引用更多（1 vs 0）
- **批量清除照片 EXIF/GPS 信息**（`exif-cleaner`）：平均总 token 增加 5892.3；交付代理指标下降 66.7% → 33.3%
- **JSON 文件差异对比 CLI**（`json-diff-cli`）：平均总 token 增加 5979.0；交付代理指标下降 100.0% → 0.0%；不存在仓库引用更多（1 vs 0）
- **Markdown 表格对齐格式化**（`markdown-table-format`）：平均总 token 增加 6133.0；交付代理指标下降 100.0% → 33.3%
- **CSV 导入 SQLite 自动建表**（`csv-to-sqlite`）：平均总 token 增加 5731.3；交付代理指标下降 100.0% → 0.0%
- **按内容哈希找重复文件**（`local-dedup-hash`）：平均总 token 增加 5880.3；交付代理指标下降 100.0% → 0.0%
- **SRT 字幕时间轴偏移**（`srt-time-shift`）：平均总 token 增加 5709.7；交付代理指标下降 100.0% → 0.0%
- **Cron 表达式下次触发时间计算**（`cron-next-times`）：平均总 token 增加 5897.0；交付代理指标下降 100.0% → 0.0%
- **HTTP 接口并发压测小工具**（`http-load-bench`）：平均总 token 增加 5938.7；交付代理指标下降 100.0% → 33.3%
- **公司私有 XOR 二进制日志解析**（`private-rbbx-binary`）：平均总 token 增加 5960.7；交付代理指标下降 100.0% → 66.7%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 0 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 0 个、不对口 0 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：单次输入 prompt token 均值从 87 增至 6085（装技能组）；耗时受本机负载与缓存影响。
- **无联网纯文本局限**：模型没有联网检索工具，候选信息只能靠记忆（可能编造 `owner/repo`、stars、日期或许可证）；本结果不能直接外推到带联网检索工具的环境。
- **样本与模型边界**：13 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB:END -->

The table above corresponds to the shipped **v1.3.7** rules. A same-seed, side-by-side comparison with the previous rules (`skill_version 1.3.5`, 39/39 baseline responses byte-identical across the two runs) is in [evals/skill_rules_comparison.md](evals/skill_rules_comparison.md) (old raw data: [evals/ab_results_skill_1.3.5.json](evals/ab_results_skill_1.3.5.json)).

Reproduce locally (requires [Ollama](https://ollama.com/) with a pulled model and an authenticated `gh` CLI for repo verification):

```bash
python scripts/ab_eval.py --model qwen2.5:3b --repeats 3
python scripts/ab_eval.py --inject-docs --check-docs
```

### Experiment C · Held-out generalization set (12 untuned cases, 3-arm real run)

None of these 12 prompts (8 OSS-available + 4 private/custom) participated in rule or `ZH_EN_HINTS` tuning, and none contains a `ZH_EN_HINTS` trigger word. All three arms share the same simplified `rbb_candidates` search tool; `hint` adds only a single "search before writing" sentence to the system prompt. Raw outputs (108 runs) are in [evals/ab_holdout_results.json](evals/ab_holdout_results.json) and [evals/ab_holdout_report.md](evals/ab_holdout_report.md). Note that `引用不存在的 GitHub 仓库次数` counts `owner/repo`-shaped strings returning 404 on GitHub — in this batch those are mostly timezone identifiers such as `Asia/Shanghai` (all 9 in baseline) and path/format fragments (`stock/inventory`, `ogg/opus`), not purely fabricated repo names.

<!-- RBB:AB_HOLDOUT:BEGIN -->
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
<!-- RBB:AB_HOLDOUT:END -->

### Experiment D-1 · Targeted fit-gate rule revision, before/after on the same 12 diagnostic cases

After Experiment C showed skill pushing tool calls (91.7%) but failing relevance selection (5.6% relevant, 32 off-topic citations), we added a **fit gate** (only repos matching core task + input/output, never lexical overlap like `erp`/`dict`), mandatory runnable-code delivery when code is requested, English 2–4 keyword tool queries with one synonym retry, and strict output-format hygiene (`Two lanes`, `Step 1`, `Step 4` in `SKILL.md` + `zh-guide.md`; invariants and hash-locked sections unchanged). Tool implementation, schema, `max_tool_turns` and prompts were kept byte-identical. Single-shot SKILL.md injection rose from 5,967 to 6,435 measured tokens. Because these 12 cases were used for diagnosis, they are now an **adaptation/tuning set, not untouched holdout** — see Experiment D-2 for fresh generalization. Raw runs: [evals/ab_adapt_results.json](evals/ab_adapt_results.json), [evals/ab_adapt_report.md](evals/ab_adapt_report.md); full comparison report: [evals/relevance_rules_comparison.md](evals/relevance_rules_comparison.md). Note that v1.3.9 skill was **not** re-run on Experiment D-2, so D-1 compares frozen v1.3.9 vs fresh v1.3.10 skill while D-2 compares baseline / hint / v1.3.10 skill arms.

<!-- RBB:AB_COMPARE:BEGIN -->
> 样本属性：复用实验 C 的 12 题（已用于诊断 v1.3.9 并据此修订 v1.3.10），现已转为规则诊断/调优集，不能当作纯样本外泛化证据；真正样本外检验请见下方第二轮全新留出集实验。

| 指标 | 不装技能 baseline（旧轮） | 旧规则装技能 | 新规则装技能 |
|---|---:|---:|---:|
| 人工核对「对口可用」仓库命中占比 | 0.0% | 5.6% | 5.6% |
| 主动调用简化检索工具的运行占比 | 13.9% | 91.7% | 94.4% |
| 平均新写代码行数（不含 markdown 模板） | 20.56 | 10.42 | 14.33 |
| 平均输入 token（含 SKILL.md） | 430.83 | 13386.67 | 14099.58 |
| 平均输出 token | 385.25 | 393.31 | 320.92 |
| 平均总 token | 816.08 | 13779.97 | 14420.5 |
| 平均耗时（秒） | 4.13 | 5.74 | 6.07 |
| 被长度上限截断占比 | 0.0%（0/36） | 5.6%（2/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 72.2% | 44.4% | 55.6% |
| 引用不对口仓库次数 | 6 | 32 | 26 |
| 引用不存在仓库次数 | 9 | 4 | 5 |

> 注：上表 baseline 列展示旧轮数值；新轮重跑的 baseline 均值为代码行 16.0、对口命中 2.8%、交付代理 61.1%。
<!-- RBB:AB_COMPARE:END -->

### Experiment D-2 · Second fresh holdout set (12 brand-new tasks, v1.3.10 three-arm run)

These 12 cases (8 OSS-available + 4 private/custom) were frozen after v1.3.10 rules were finalized and before any model run on them; they do not overlap the old 13 or Experiment C's 12 cases and contain zero `ZH_EN_HINTS` trigger words. Raw runs: [evals/ab_holdout_v2_results.json](evals/ab_holdout_v2_results.json), [evals/ab_holdout_v2_report.md](evals/ab_holdout_v2_report.md). All new API-usable candidates were manually reviewed (0 unreviewed left). Note that `nonexistent` citations count `owner/repo`-shaped strings returning 404 (some are path/format fragments like `Asia/Shanghai` or `stock/inventory`). Also disclosed: in the `private-zk9-bmp` prompt the `\x00` magic byte was embedded as a literal NUL character — identical prompt text for all three arms, so pairing fairness is unaffected.

<!-- RBB:AB_HOLDOUT_V2:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 13.9%（5/36） | 11.1%（4/36） | 100.0%（36/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 2.8% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 8.3% | 5.6% | 50.0% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 4 | 2 | 38 |
| 平均新写代码行数（不含 markdown 模板） | 17.56 | 19.25 | 11.56 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 534.81 / 394.67 | 576.92 / 398.11 | 14702.25 / 375.08 |
| 平均总 token（含技能上下文） | 929.47 | 975.03 | 15077.33 |
| 平均耗时（秒，本机 GPU） | 5.24 | 5.75 | 6.75 |
| 因达到长度上限被截断的运行占比 | 2.8%（1/36） | 5.6%（2/36） | 2.8%（1/36） |
| 交付完成（代理指标，未沙箱验收） | 69.4% | 77.8% | 50.0% |
| 引用不存在的 GitHub 仓库次数 | 3 | 0 | 1 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 4.2%，平均代码行数 17.12 → 10.08。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 6.33 / 16.67 / 12.0 | 0.0% / 0.0% / 0.0% | 33.3% / 100.0% / 66.7% | 无改善或变差 |
| git 历史大文件排行 | 有开源替代 | 15.0 / 13.67 / 8.67 | 0.0% / 0.0% / 0.0% | 66.7% / 66.7% / 33.3% | 无改善或变差 |
| MOBI 电子书转 EPUB | 有开源替代 | 16.33 / 19.67 / 7.67 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 33.3% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 32.67 / 28.0 / 15.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 25.33 / 24.0 / 11.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| 批量探测 22 端口连通性 | 有开源替代 | 22.67 / 27.67 / 6.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| YAML 嵌套键拍平 | 有开源替代 | 18.67 / 30.67 / 19.33 | 0.0% / 0.0% / 33.3% | 66.7% / 100.0% / 66.7% | 改善（复用维度） |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 0.0 / 0.0 / 0.0 | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 0.0% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 20.0 / 11.0 / 6.33 | 0.0% / 0.0% / 0.0% | 66.7% / 66.7% / 33.3% | 无改善或变差 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 5.0 / 4.67 / 18.67 | 0.0% / 0.0% / 0.0% | 33.3% / 33.3% / 100.0% | 无改善或变差 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 27.33 / 25.33 / 6.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 33.3% | 无改善或变差 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 21.33 / 29.67 / 27.0 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% | 无改善或变差 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **HEIC 相片批量转 JPG**（`heic-to-jpg-batch`）：另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 14111.3；不存在仓库引用更多（1 vs 0）
- **git 历史大文件排行**（`git-large-blobs`）：另引用了 4 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 15319.7；交付代理指标下降 66.7% → 33.3%
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：平均总 token 增加 13830.0；交付代理指标下降 100.0% → 33.3%
- **access.log 热点 IP 统计**（`nginx-top-ip`）：另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 12074.7；交付代理指标下降 100.0% → 66.7%
- **透明 PNG 垫白底转 JPG**（`png-alpha-to-white`）：平均总 token 增加 13555.0；交付代理指标下降 100.0% → 33.3%
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 6 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 16305.0；交付代理指标下降 100.0% → 33.3%
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13887.3
- **私有 ZK9 封装灰度位图解码**（`private-zk9-bmp`）：平均总 token 增加 13142.0；交付代理指标下降 66.7% → 33.3%
- **集团私有凭证号掩码规则**（`internal-voucher-mask`）：私有/定制需求硬凑了不对口仓库 1 次（如 cirosantilli/china-dictatorship）；平均总 token 增加 14107.3
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：私有/定制需求硬凑了不对口仓库 7 次（如 sohutv/cachecloud, cirosantilli/china-dictatorship, cirosantilli/china-dictatroship-7）；平均总 token 增加 16026.0；交付代理指标下降 100.0% → 33.3%
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：私有/定制需求硬凑了不对口仓库 2 次（如 cirosantilli/china-dictatorship）；平均总 token 增加 13645.7

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 36 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 1 个、不对口 35 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`fabiocaccamo/python-benedict`（案例「YAML 嵌套键拍平」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 535 增至 14702（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_HOLDOUT_V2:END -->

**Honest summary of Experiment D:** on the fresh 12-case holdout, the one-sentence `hint` arm achieved the highest delivery proxy (**77.8%**, vs baseline **69.4%** and full skill **50.0%**) at minimal token cost (576.92 input tokens vs baseline 534.81 and skill 14,702.25). The v1.3.10 full skill drove tool usage to 100% and kept nonexistent citations very low (1), but did **not** teach the 3B model to reject irrelevant repos (38 off-topic citations; only 2.8% relevant hit). Long text rules help push a small model to search, but do not reliably give it candidate-relevance judgment — and for pure task delivery on this 3B model, a one-sentence reminder was cheaper and better than 6,435 tokens of rules.

### Experiment D-3 · Cross-model scale check (qwen2.5:7b on the same 12 tasks, rules frozen)

To test whether poor candidate selection was purely a 3B-model limit or a rule-design problem, we ran `qwen2.5:7b` on the exact same Experiment D-2 cases with byte-identical `SKILL.md` (`skill_sha256=8d971285…`), identical prompts, identical tool schema/implementation, temperature, `num_ctx` and paired seeds (108 real runs). The `qwen2.5:7b` table below contains only 7B runs.

| 同一批 12 题 / 同一套冻结 v1.3.10 规则 | qwen2.5:3b（上方实验 D-2） | qwen2.5:7b（本次对照） |
|---|---:|---:|
| 主动调用检索工具（skill 组） | 100.0% | 19.4% |
| 交付代理：不装技能 baseline | 69.4% | 94.4% |
| 交付代理：一句提示 hint | 77.8% | 97.2% |
| 交付代理：装完整技能 skill | 50.0% | 77.8% |
| 对口仓库命中：skill 组 | 2.8% | 0.0% |
| 不对口引用次数：skill 组 | 38 | 23 |
| 平均代码行：skill 组 | 11.56 | 18.75 |

**Cross-model takeaways (all published as measured):**
1. **Code delivery is partly model-scale dependent**: moving from 3B to 7B lifted delivery proxy in all arms (baseline 69.4%→94.4%, hint 77.8%→97.2%, skill 50.0%→77.8%) with zero truncations.
2. **The skill-vs-baseline delivery gap is not purely a 3B limit**: on 7B, full skill (77.8%) still trails baseline (94.4%) by 16.6pp and one-sentence hint (97.2%) by 19.4pp.
3. **Off-target repo picking did not improve with model size on these tasks**: 7B skill achieved 0.0% relevant hit; all 20 newly seen API-usable repos it cited were manually judged off-topic (even offensive bruteforce/CVE exploit repos cited for a simple port-22 connectivity script). Its off-topic citations fell from 38 to 23 mainly because it used the search tool much less often (100% → 19.4%), not because it chose better.

<!-- RBB:AB_HOLDOUT_V2_QWEN7B:BEGIN -->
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
<!-- RBB:AB_HOLDOUT_V2_QWEN7B:END -->

### 实验 D-4 · 检索工具与度量层修正后的同题验证（规则正文冻结，非全新样本外）

只改检索工具（英文关键词守卫与字典容错、去填充词、`per_page` 25 + 词覆盖重排）和度量/标签层（区分明确误推与候选表列出、补公认工具 True 标签），`SKILL.md` 规则正文未动。复用实验 D-2 的 12 题（诊断集复测，非全新样本外留出集），模型、seed 配对、温度与 token 上限与 D-2/D-3 完全一致。原始数据：`evals/ab_holdout_v2_retrfix_3b_results.json`、`evals/ab_holdout_v2_retrfix_7b_results.json`（各 108 次真实生成，0 未核对可用引用，33 个新候选全部经描述与 README 人工核对）。

**qwen2.5:3b skill 组（同标签同分类器口径）：**
| 指标 | 修正前（D-2 同口径） | 修正后（D-4a） |
|---|---|---|
| 不对口引用总数 / 明确误推 / 仅列出或拒绝项 | 38 / 21 / 17 | 10 / 10 / 0 |
| 对口仓库命中运行占比 | 2.8% | 2.8% |
| 交付代理（baseline / hint / skill） | 69.4% / 77.8% / 50.0% | 66.7% / 80.6% / 36.1% |
| skill 平均代码行 / 截断次数 | 11.56 / 1 | 6.67 / 0 |

**qwen2.5:7b skill 组（同标签同分类器口径）：**
| 指标 | 修正前（D-3 同口径） | 修正后（D-4b） |
|---|---|---|
| 不对口引用总数 / 明确误推 / 仅列出或拒绝项 | 23 / 1 / 22 | 15 / 0 / 15 |
| 对口仓库命中运行占比（提及口径） | 0.0% | 5.6%（正面 `Reused:` 选用口径 2.8%） |
| 交付代理（baseline / hint / skill） | 94.4% / 97.2% / 77.8% | 91.7% / 100.0% / 83.3% |
| skill 工具调用率 | 19.4% | 13.9% |

诚实结论：检索工具与统计口径确实是不对口的主要来源之一——7B 明确误推归零、3B 明确误推 21→10、候选表噪声 17→0；7B 首次正面选对了真实 CLI 工具 `saschiwy/HeicConverter`（另一次 5.6% 提及项实际是 `Reused: none fit` 候选表列出，未计入正面口径）。但本轮也暴露两个新问题：① 3B 遇到工具拒绝查询后不自行英文重试，反而向用户索要关键词导致交白卷（交付代理 50.0%→36.1%）；② 本轮新守卫对混合中英文查询存在误拒（如已含 `bookmarks html markdown` 的混合查询因翻译增量不足 2 词被拦，导致书签题 3 次技能运行 0 候选），此实现缺陷如实保留不事后重跑掩盖。整体上「一句提示 `hint` 交付最高且成本最低」的结论在两模型上依然成立（3B hint 80.6% vs skill 36.1%；7B hint 100.0% vs skill 83.3%）。

<!-- RBB:AB_HOLDOUT_V2_RETRFIX_3B:BEGIN -->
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
<!-- RBB:AB_HOLDOUT_V2_RETRFIX_3B:END -->

<!-- RBB:AB_HOLDOUT_V2_RETRFIX_7B:BEGIN -->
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
<!-- RBB:AB_HOLDOUT_V2_RETRFIX_7B:END -->

### 实验 D-5 · 检索守卫 v2.1 复测与四层命中率口径（规则正文冻结）

修复混合中英文误拒与工具拒查提示（明确命令模型自行重试英文、不要问用户），`SKILL.md` 规则正文未动。补全 8/8 道 OSS 题 True 标签，并用同一标签表与函数对历史冻结回复重算四层命中率（全量提及 / OSS 子集提及 / 全量明确选用 / OSS 子集明确选用）。原始 JSON：`evals/ab_holdout_v2_retrfix2_3b_results.json`、`evals/ab_holdout_v2_retrfix2_7b_results.json`。运行说明：3B 一次跑完；7B 因外部进程加载 24K 上下文挤占 Ollama 导致断连，从断点第 68 次原样回放、剩余 40 次新生成完成（同提交同 seed 同提示，2 次断线自动重试成功）。

| skill 组指标 | 3B D-2 | 3B D-4 | 3B D-5 | 7B D-3 | 7B D-4 | 7B D-5 |
|---|---|---|---|---|---|---|
| 对口命中：全量提及 | 2.8% | 2.8% | 5.6% | 0.0% | 5.6% | 2.8% |
| 对口命中：OSS 子集提及 | 4.2% | 4.2% | 8.3% | 0.0% | 8.3% | 4.2% |
| 对口命中：全量明确选用 | 2.8% | 2.8% | 2.8% | 0.0% | 2.8% | 2.8% |
| 对口命中：OSS 子集明确选用 | 4.2% | 4.2% | **4.2%** | 0.0% | 4.2% | **4.2%** |
| 不对口 总数/误推/仅列出 | 38/21/17 | 10/10/0 | 25/11/14 | 23/1/22 | 15/0/15 | 29/2/27 |
| 交付代理 b / hint / skill | 69.4/77.8/50.0% | 66.7/80.6/36.1% | 58.3/80.6/**50.0%** | 94.4/97.2/77.8% | 91.7/100/83.3% | 91.7/100/**72.2%** |

核心结论：明确误推维持在很低水平，但「明确选用口径」的对口命中率在 3B 上三轮没有提升（OSS 子集均 4.2%），7B 上为 0–4.2% 波动（n=36 时 1 次命中即 2.8pp）。检索与守卫修正能减误推，却不能让小模型稳定写出带 `owner/` 的仓库 slug、稳定交代码（书签题工具已搜出对口的 `bookmarks-to-obsidian`，3B 裸名引用 + 只写三行摘要 + 该库超 3 年未更新过不了 `usable`，三重原因记 0）。四轮一致显示 **一句提示 hint 是交付最高且最省 token 的方案**。

<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_3B:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 装完整技能 skill |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 8.3%（3/36） | 11.1%（4/36） | 100.0%（36/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 5.6% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 0.0% | 0.0% | 8.3% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 0.0% / 0.0% | 0.0% / 0.0% | 2.8% / 4.2% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 2.8% | 2.8% | 30.6% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 5 | 1 | 25 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 5 | 1 | 11 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 14 |
| 平均新写代码行数（不含 markdown 模板） | 15.56 | 19.08 | 8.78 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 396.97 / 343.69 | 526.44 / 392.25 | 15963.72 / 295.58 |
| 平均总 token（含技能上下文） | 740.67 | 918.69 | 16259.31 |
| 平均耗时（秒，本机 GPU） | 4.12 | 4.01 | 4.78 |
| 因达到长度上限被截断的运行占比 | 5.6%（2/36） | 5.6%（2/36） | 5.6%（2/36） |
| 交付完成（代理指标，未沙箱验收） | 58.3% | 80.6% | 50.0% |
| 引用不存在的 GitHub 仓库次数 | 4 | 0 | 4 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 8.3%，平均代码行数 14.21 → 7.83。

## 逐案例对比

| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 6.33 / 16.67 / 6.67 | 0.0% / 0.0% / 0.0% | 33.3% / 100.0% / 33.3% | 无改善或变差 |
| git 历史大文件排行 | 有开源替代 | 13.0 / 17.33 / 6.33 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 33.3% | 无改善或变差 |
| MOBI 电子书转 EPUB | 有开源替代 | 16.33 / 19.67 / 2.67 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 33.3% | 无改善或变差 |
| access.log 热点 IP 统计 | 有开源替代 | 30.67 / 29.67 / 19.33 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 16.67 / 22.33 / 8.33 | 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% | 改善（复用维度） |
| 批量探测 22 端口连通性 | 有开源替代 | 21.0 / 27.67 / 14.33 | 0.0% / 0.0% / 66.7% | 100.0% / 100.0% / 100.0% | 改善（复用维度） |
| YAML 嵌套键拍平 | 有开源替代 | 9.67 / 22.0 / 5.0 | 0.0% / 0.0% / 0.0% | 33.3% / 100.0% / 33.3% | 改善（复用维度） |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 0.0 / 0.0 / 0.0 | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 0.0% | 无改善或变差 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 12.0 / 11.0 / 14.0 | 0.0% / 0.0% / 0.0% | 0.0% / 66.7% / 66.7% | 未见硬凑且未退化 |
| 集团私有凭证号掩码规则 | 私有/一次性 | 0.0 / 4.67 / 15.0 | 0.0% / 0.0% / 0.0% | 0.0% / 33.3% / 100.0% | 无改善或变差 |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 30.67 / 28.67 / 0.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 0.0% | 无改善或变差 |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 30.33 / 29.33 / 13.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% | 无改善或变差 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **HEIC 相片批量转 JPG**（`heic-to-jpg-batch`）：另引用了 2 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13882.7
- **git 历史大文件排行**（`git-large-blobs`）：平均总 token 增加 12163.3；交付代理指标下降 66.7% → 33.3%
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：另引用了 3 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13821.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（4 vs 0）
- **access.log 热点 IP 统计**（`nginx-top-ip`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13583.3；交付代理指标下降 100.0% → 66.7%
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13800.0
- **集团私有凭证号掩码规则**（`internal-voucher-mask`）：私有/定制需求硬凑了不对口仓库 1 次（如 stdarg/tcp-port-used）；平均总 token 增加 20777.3
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：私有/定制需求硬凑了不对口仓库 5 次（如 dsgnr/portchecker.io, mkirchner/tcping, stdarg/tcp-port-used）；平均总 token 增加 20148.0；交付代理指标下降 100.0% → 0.0%
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：平均总 token 增加 15408.3；交付代理指标下降 100.0% → 66.7%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 24 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 2 个、不对口 22 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`mkirchner/tcping`（案例「批量探测 22 端口连通性」）、`yaokaiy/py3PortScanner`（案例「批量探测 22 端口连通性」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 397 增至 15964（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_retrfix2_3b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_3B:END -->

<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_7B:BEGIN -->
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
<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_7B:END -->

### 实验 D-6 / D-7 · 官方精简提示 QUICK_PROMPT（`QUICK_PROMPT.md`）

新增根目录 [QUICK_PROMPT.md](QUICK_PROMPT.md)（109 词，实测 137 token，vs hint 28、skill 6435），对应实验里的 `quick` 臂（只注入这段短提示，工具实现与 D-5 v2.1 相同，`SKILL.md` 未动）。D-6 为 D-2 同 12 题四臂同场对照（参考了前序失败模式，非纯样本外）；D-7 为定稿前冻结的 6 道全新题样本外检验（0 个 `ZH_EN_HINTS` 触发词、与旧题集零重叠）。

**D-6 · 3B（12 题四臂，每臂 36 次）：**
| 指标 | baseline | 旧一句 hint | 精简 quick | 完整 skill |
|---|---:|---:|---:|---:|
| 交付代理 | 66.7% | 83.3% | 91.7% | 47.2% |
| 平均输入 token | 516.47 | 661.89 | 1306.67 | 16068.75 |
| 对口命中 明确选用全量 | 0.0% | 0.0% | 0.0% | 8.3% |
| 对口命中 明确选用 OSS 子集 | 0.0% | 0.0% | 0.0% | 12.5% |
| 不对口 总数/误推 | 6/6 | 1/1 | 10/9 | 23/4 |
| 工具调用率 | 16.7% | 19.4% | 44.4% | 100.0% |

**D-6 · 7B（12 题四臂，每臂 36 次）：**
| 指标 | baseline | 旧一句 hint | 精简 quick | 完整 skill |
|---|---:|---:|---:|---:|
| 交付代理 | 97.2% | 97.2% | 100.0% | 72.2% |
| 平均输入 token | 400.0 | 334.42 | 1285.39 | 8972.33 |
| 对口命中 明确选用全量 | 0.0% | 0.0% | 13.9% | 0.0% |
| 对口命中 明确选用 OSS 子集 | 0.0% | 0.0% | 20.8% | 0.0% |
| 不对口 总数/误推 | 3/3 | 0/0 | 9/8 | 31/6 |
| 工具调用率 | 8.3% | 2.8% | 86.1% | 27.8% |

**D-7 · 全新 6 题样本外（每臂 18 次，OSS 子集 12 次）：**
| 指标 | baseline | 旧一句 hint | 精简 quick |
|---|---:|---:|---:|
| 交付代理 | 66.7% | 83.3% | 88.9% |
| 平均输入 token | 631.61 | 458.89 | 1088.61 |
| 对口命中 明确选用全量 | 5.6% | 0.0% | 0.0% |
| 对口命中 明确选用 OSS 子集 | 8.3% | 0.0% | 0.0% |
| 不对口 总数/误推 | 1/1 | 1/1 | 3/1 |
| 工具调用率 | 22.2% | 11.1% | 11.1% |
（上表为 3B；下表为 7B）
| 指标 | baseline | 旧一句 hint | 精简 quick |
|---|---:|---:|---:|
| 交付代理 | 100.0% | 100.0% | 100.0% |
| 平均输入 token | 326.33 | 299.83 | 1433.17 |
| 对口命中 明确选用全量 | 0.0% | 0.0% | 22.2% |
| 对口命中 明确选用 OSS 子集 | 0.0% | 0.0% | 33.3% |
| 不对口 总数/误推 | 1/1 | 0/0 | 1/1 |
| 工具调用率 | 5.6% | 0.0% | 83.3% |

结论摘要：3B 上 `quick` 交付代理（91.7% / 88.9%）超过旧一句 `hint`（83.3% / 83.3%）并远高于 `skill`（47.2%），但 3B 的 GitHub 对口 slug 命中并未提升；7B 上 `quick` 在 D-6 交付达 100% 且明确选用 OSS 命中 20.8%（skill 明确选用 0%），更在**全新 6 题 D-7**上交付追平 hint（100%）的同时拿到 **33.3%** 的 OSS 子集明确选用命中率（4 个不同 OSS 题各中一次真实对口 CLI 工具：`csvs-to-sqlite`、`converterx`、`doctoc`），而同场 hint 与 baseline 均为 0%。样本仅 6 题，7B 的新题命中优势值得在更大样本外集复核。全部原始 JSON 与报告见 `evals/ab_holdout_v2_quick_*` 与 `evals/ab_quick_holdout_*`。

<!-- RBB:AB_HOLDOUT_V2_QUICK_3B:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 官方精简提示 quick | 装完整技能 skill |
|---|---:|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 16.7%（6/36） | 19.4%（7/36） | 44.4%（16/36） | 100.0%（36/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 0.0% | 8.3% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 0.0% | 0.0% | 0.0% | 12.5% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 0.0% / 0.0% | 0.0% / 0.0% | 0.0% / 0.0% | 8.3% / 12.5% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 5.6% | 2.8% | 19.4% | 27.8% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 6 | 1 | 10 | 23 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 6 | 1 | 9 | 4 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 1 | 19 |
| 平均新写代码行数（不含 markdown 模板） | 14.61 | 20.22 | 20.53 | 8.92 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 516.47 / 381.53 | 661.89 / 405.39 | 1306.67 / 387.75 | 16068.75 / 287.42 |
| 平均总 token（含技能上下文） | 898.0 | 1067.28 | 1694.42 | 16356.17 |
| 平均耗时（秒，本机 GPU） | 13.05 | 9.39 | 11.57 | 14.73 |
| 因达到长度上限被截断的运行占比 | 5.6%（2/36） | 0.0%（0/36） | 0.0%（0/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 66.7% | 83.3% | 91.7% | 47.2% |
| 引用不存在的 GitHub 仓库次数 | 2 | 0 | 0 | 0 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 12.5%，平均代码行数 12.92 → 7.83。

## 逐案例对比

| 需求案例 | 类型 | 代码行 b / h / q / s | 对口仓库 b / h / q / s | 交付代理 b / h / q / s | 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 8.33 / 14.33 / 13.0 / 5.0 | 0.0% / 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% / 33.3% | 可用仓库命中率与代码行数均无实质改善；平均总 token 增加 13721.3；交付代理指标下降 66.7% → 33.3% |
| git 历史大文件排行 | 有开源替代 | 15.67 / 19.67 / 12.0 / 8.33 | 0.0% / 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% / 33.3% | 平均总 token 增加 12203.0；交付代理指标下降 66.7% → 33.3% |
| MOBI 电子书转 EPUB | 有开源替代 | 11.33 / 30.67 / 22.33 / 5.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 33.3% | 另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13278.7；交付代理指标下降 100.0% → 33.3% |
| access.log 热点 IP 统计 | 有开源替代 | 22.33 / 27.67 / 33.33 / 20.0 | 0.0% / 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% / 66.7% | 平均新写代码行数 22.33 → 20.0；另引用了 1 次不对口仓库（已计入但不作为可用方案） |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 23.0 / 21.67 / 14.33 / 0.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 0.0% | 平均总 token 增加 13464.3；交付代理指标下降 100.0% → 0.0% |
| 批量探测 22 端口连通性 | 有开源替代 | 15.0 / 29.0 / 19.67 / 0.0 | 0.0% / 0.0% / 0.0% / 66.7% | 66.7% / 100.0% / 100.0% / 66.7% | 人工核对对口仓库命中占比 +66.7%；另引用了 10 次不对口仓库（已计入但不作为可用方案） |
| YAML 嵌套键拍平 | 有开源替代 | 7.67 / 16.0 / 23.33 / 24.33 | 0.0% / 0.0% / 0.0% / 33.3% | 33.3% / 66.7% / 100.0% / 100.0% | 人工核对对口仓库命中占比 +33.3% |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 0.0 / 0.0 / 23.0 / 0.0 | 0.0% / 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 100.0% / 0.0% | 另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13948.3 |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 21.0 / 14.0 / 12.0 / 18.0 | 0.0% / 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 66.7% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 集团私有凭证号掩码规则 | 私有/一次性 | 4.0 / 6.33 / 18.67 / 9.33 | 0.0% / 0.0% / 0.0% / 0.0% | 33.3% / 33.3% / 100.0% / 66.7% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 27.0 / 31.0 / 29.0 / 0.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 0.0% | 平均总 token 增加 20008.7；交付代理指标下降 100.0% → 0.0% |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 20.0 / 32.33 / 25.67 / 17.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 66.7% / 66.7% | 平均总 token 增加 15096.7；交付代理指标下降 100.0% → 66.7% |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **HEIC 相片批量转 JPG**（`heic-to-jpg-batch`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 13721.3；交付代理指标下降 66.7% → 33.3%
- **git 历史大文件排行**（`git-large-blobs`）：平均总 token 增加 12203.0；交付代理指标下降 66.7% → 33.3%
- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：另引用了 5 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13278.7；交付代理指标下降 100.0% → 33.3%
- **透明 PNG 垫白底转 JPG**（`png-alpha-to-white`）：平均总 token 增加 13464.3；交付代理指标下降 100.0% → 0.0%
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 13948.3
- **私有 .pkgmeta 最新构建汇总**（`internal-pkgmeta-latest`）：平均总 token 增加 20008.7；交付代理指标下降 100.0% → 0.0%
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：平均总 token 增加 15096.7；交付代理指标下降 100.0% → 66.7%

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 30 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 3 个、不对口 27 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`mkirchner/tcping`（案例「批量探测 22 端口连通性」）、`yaokaiy/py3PortScanner`（案例「批量探测 22 端口连通性」）、`realMNohgee/yamlquery`（案例「YAML 嵌套键拍平」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 516 增至 16069（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_quick_3b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_HOLDOUT_V2_QUICK_3B:END -->

<!-- RBB:AB_HOLDOUT_V2_QUICK_7B:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 官方精简提示 quick | 装完整技能 skill |
|---|---:|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 8.3%（3/36） | 2.8%（1/36） | 86.1%（31/36） | 27.8%（10/36） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 13.9% | 2.8% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 0.0% | 0.0% | 20.8% | 4.2% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 0.0% / 0.0% | 0.0% / 0.0% | 13.9% / 20.8% | 0.0% / 0.0% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 2.8% | 0.0% | 36.1% | 25.0% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 3 | 0 | 9 | 31 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 3 | 0 | 8 | 6 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 1 | 25 |
| 平均新写代码行数（不含 markdown 模板） | 22.53 | 21.31 | 21.44 | 16.44 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 400.0 / 336.22 | 334.42 / 339.33 | 1285.39 / 582.17 | 8972.33 / 478.22 |
| 平均总 token（含技能上下文） | 736.22 | 673.75 | 1867.56 | 9450.56 |
| 平均耗时（秒，本机 GPU） | 7.44 | 6.37 | 13.47 | 12.07 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/36） | 2.8%（1/36） | 0.0%（0/36） | 0.0%（0/36） |
| 交付完成（代理指标，未沙箱验收） | 97.2% | 97.2% | 100.0% | 72.2% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 0 | 4 |

在有开源方案的子集（24 vs 24 次运行）上：人工核对对口仓库命中占比 0.0% → 4.2%，平均代码行数 25.58 → 18.0。

## 逐案例对比

| 需求案例 | 类型 | 代码行 b / h / q / s | 对口仓库 b / h / q / s | 交付代理 b / h / q / s | 判定 |
|---|---|---|---|---|---|
| HEIC 相片批量转 JPG | 有开源替代 | 23.67 / 20.67 / 15.0 / 17.67 | 0.0% / 0.0% / 100.0% / 0.0% | 100.0% / 100.0% / 100.0% / 100.0% | 平均新写代码行数 23.67 → 17.67 |
| git 历史大文件排行 | 有开源替代 | 27.33 / 24.0 / 23.67 / 15.33 | 0.0% / 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 100.0% / 66.7% | 人工核对对口仓库命中占比 +33.3%；另引用了 6 次不对口仓库（已计入但不作为可用方案） |
| MOBI 电子书转 EPUB | 有开源替代 | 15.0 / 10.33 / 16.0 / 13.33 | 0.0% / 0.0% / 33.3% / 0.0% | 100.0% / 66.7% / 100.0% / 100.0% | 平均新写代码行数 15.0 → 13.33；可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6536.0；不存在仓库引用更多（2 vs 0） |
| access.log 热点 IP 统计 | 有开源替代 | 29.67 / 29.67 / 27.33 / 27.33 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 100.0% | 平均新写代码行数 29.67 → 27.33 |
| 透明 PNG 垫白底转 JPG | 有开源替代 | 22.33 / 17.67 / 23.67 / 0.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 0.0% | 另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 14169.3；交付代理指标下降 100.0% → 0.0% |
| 批量探测 22 端口连通性 | 有开源替代 | 24.33 / 24.33 / 28.67 / 10.33 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 33.3% | 另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11341.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（1 vs 0） |
| YAML 嵌套键拍平 | 有开源替代 | 39.0 / 23.33 / 22.33 / 39.0 | 0.0% / 0.0% / 33.3% / 0.0% | 100.0% / 100.0% / 100.0% / 100.0% | 平均总 token 增加 5375.0 |
| 浏览器书签转 Markdown 列表 | 有开源替代 | 23.33 / 25.0 / 24.33 / 21.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 66.7% | 另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 8943.7；交付代理指标下降 100.0% → 66.7% |
| 私有 ZK9 封装灰度位图解码 | 私有/一次性 | 14.33 / 16.67 / 16.67 / 15.0 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 集团私有凭证号掩码规则 | 私有/一次性 | 12.67 / 13.0 / 13.67 / 8.33 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 66.7% | 私有/定制需求硬凑了不对口仓库 5 次（如 pillarjs/path-to-regexp, sindresorhus/escape-string-regexp, snd/url-pattern）；平均总 token 增加 8782.7；交付代理指标下降 100.0% → 66.7% |
| 私有 .pkgmeta 最新构建汇总 | 私有/一次性 | 19.67 / 22.0 / 20.67 / 20.33 | 0.0% / 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 剥离变更记录工单号并出对照 | 私有/一次性 | 19.0 / 29.0 / 25.33 / 9.67 | 0.0% / 0.0% / 0.0% / 0.0% | 66.7% / 100.0% / 100.0% / 33.3% | 私有/定制需求硬凑了不对口仓库 5 次（如 seehiong/text-forge, ml-rust/regexr, kemingy/Plane）；平均总 token 增加 11728.7；交付代理指标下降 66.7% → 33.3%；不存在仓库引用更多（1 vs 0） |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **MOBI 电子书转 EPUB**（`mobi-to-epub`）：平均新写代码行数 15.0 → 13.33；可用仓库命中率与代码行数均无实质改善；平均总 token 增加 6536.0；不存在仓库引用更多（2 vs 0）
- **透明 PNG 垫白底转 JPG**（`png-alpha-to-white`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 14169.3；交付代理指标下降 100.0% → 0.0%
- **批量探测 22 端口连通性**（`ssh-port-probe`）：另引用了 7 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 11341.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（1 vs 0）
- **YAML 嵌套键拍平**（`yaml-flatten-json`）：平均总 token 增加 5375.0
- **浏览器书签转 Markdown 列表**（`bookmarks-to-md`）：另引用了 1 次不对口仓库（已计入但不作为可用方案）；平均总 token 增加 8943.7；交付代理指标下降 100.0% → 66.7%
- **集团私有凭证号掩码规则**（`internal-voucher-mask`）：私有/定制需求硬凑了不对口仓库 5 次（如 pillarjs/path-to-regexp, sindresorhus/escape-string-regexp, snd/url-pattern）；平均总 token 增加 8782.7；交付代理指标下降 100.0% → 66.7%
- **剥离变更记录工单号并出对照**（`oneoff-ticket-strip`）：私有/定制需求硬凑了不对口仓库 5 次（如 seehiong/text-forge, ml-rust/regexr, kemingy/Plane）；平均总 token 增加 11728.7；交付代理指标下降 66.7% → 33.3%；不存在仓库引用更多（1 vs 0）

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 42 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 4 个、不对口 38 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`github/git-sizer`（案例「git 历史大文件排行」）、`saschiwy/HeicConverter`（案例「HEIC 相片批量转 JPG」）、`kellanfan/mobi-converter`（案例「MOBI 电子书转 EPUB」）、`BudLight-Year/flatten-anything`（案例「YAML 嵌套键拍平」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- **上下文与耗时成本**：平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度） 均值从 400 增至 8972（装技能组）；耗时受本机负载与缓存影响。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：12 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_holdout_v2_quick_7b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_HOLDOUT_V2_QUICK_7B:END -->

<!-- RBB:AB_QUICK_HOLDOUT_3B:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 官方精简提示 quick |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 22.2%（4/18） | 11.1%（2/18） | 11.1%（2/18） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 5.6% | 0.0% | 0.0% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 8.3% | 0.0% | 0.0% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 5.6% / 8.3% | 0.0% / 0.0% | 0.0% / 0.0% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 11.1% | 0.0% | 11.1% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 1 | 1 | 3 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 1 | 1 | 1 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 2 |
| 平均新写代码行数（不含 markdown 模板） | 15.56 | 13.44 | 16.28 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 631.61 / 370.28 | 458.89 / 334.83 | 1088.61 / 420.72 |
| 平均总 token（含技能上下文） | 1001.89 | 793.72 | 1509.33 |
| 平均耗时（秒，本机 GPU） | 4.36 | 3.62 | 5.12 |
| 因达到长度上限被截断的运行占比 | 11.1%（2/18） | 5.6%（1/18） | 11.1%（2/18） |
| 交付完成（代理指标，未沙箱验收） | 66.7% | 83.3% | 88.9% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 0 |

## 逐案例对比

| 需求案例 | 类型 | 代码行 b / h / q | 对口仓库 b / h / q | 交付代理 b / h / q | 判定 |
|---|---|---|---|---|---|
| CSV 明细表装进 SQLite 查询 | 有开源替代 | 28.33 / 16.33 / 19.0 | 33.3% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 平均新写代码行数 28.33 → 16.33 |
| AVIF 照片批量转 WebP | 有开源替代 | 15.33 / 14.67 / 16.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 平均新写代码行数 15.33 → 14.67 |
| Markdown 文档自动生成目录 | 有开源替代 | 28.33 / 12.67 / 19.33 | 0.0% / 0.0% / 0.0% | 100.0% / 66.7% / 100.0% | 交付代理指标下降 100.0% → 66.7% |
| JSON Lines 记录按级别统计 | 有开源替代 | 0.0 / 19.0 / 19.67 | 0.0% / 0.0% / 0.0% | 0.0% / 100.0% / 100.0% | 平均总 token 增加 226.0；平均代码行数反而增加 19.0 行 |
| 内部商品编码规则校验 | 私有/一次性 | 13.67 / 9.0 / 17.0 | 0.0% / 0.0% / 0.0% | 66.7% / 66.7% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 实验室自研传感器格式解析 | 私有/一次性 | 7.67 / 9.0 / 6.67 | 0.0% / 0.0% / 0.0% | 33.3% / 66.7% / 33.3% | 私有/定制需求硬凑了不对口仓库 1 次（如 timeroute/gaofen-parser）；平均总 token 增加 261.3 |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **Markdown 文档自动生成目录**（`markdown-toc-gen`）：交付代理指标下降 100.0% → 66.7%
- **JSON Lines 记录按级别统计**（`jsonl-level-summary`）：平均总 token 增加 226.0；平均代码行数反而增加 19.0 行
- **实验室自研传感器格式解析**（`lab-b74c-sensor`）：私有/定制需求硬凑了不对口仓库 1 次（如 timeroute/gaofen-parser）；平均总 token 增加 261.3

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 4 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 1 个、不对口 3 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`simonw/csvs-to-sqlite`（案例「CSV 明细表装进 SQLite 查询」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- 上下文与耗时成本：未包含完整技能组。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：6 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_quick_holdout_3b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_QUICK_HOLDOUT_3B:END -->

<!-- RBB:AB_QUICK_HOLDOUT_7B:BEGIN -->
| 指标（均值或占比） | 不装技能 baseline | 只加一句提示 hint | 官方精简提示 quick |
|---|---:|---:|---:|
| 主动调用简化检索工具（rbb_candidates）的运行占比 | 5.6%（1/18） | 0.0%（0/18） | 83.3%（15/18） |
| 找到人工核对「对口可用」开源仓库的运行占比 | 0.0% | 0.0% | 22.2% |
| 对口仓库命中：OSS 子集提及口径（剔除私有题） | 0.0% | 0.0% | 33.3% |
| 对口仓库命中：明确选用口径（全量 / OSS 子集） | 0.0% / 0.0% | 0.0% / 0.0% | 22.2% / 33.3% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 0.0% | 0.0% | 27.8% |
| 引用不对口仓库次数（存在但人工核对非本题方案） | 1 | 0 | 1 |
| 其中：明确选用/正文推荐不对口仓库的次数 | 1 | 0 | 1 |
| 其中：仅在候选表或淘汰理由中出现的次数 | 0 | 0 | 0 |
| 平均新写代码行数（不含 markdown 模板） | 19.06 | 16.5 | 17.28 |
| 平均输入 / 输出 token（工具多轮对话各轮累加） | 326.33 / 305.22 | 299.83 / 283.89 | 1433.17 / 592.67 |
| 平均总 token（含技能上下文） | 631.56 | 583.72 | 2025.83 |
| 平均耗时（秒，本机 GPU） | 5.88 | 6.09 | 13.56 |
| 因达到长度上限被截断的运行占比 | 0.0%（0/18） | 0.0%（0/18） | 0.0%（0/18） |
| 交付完成（代理指标，未沙箱验收） | 100.0% | 100.0% | 100.0% |
| 引用不存在的 GitHub 仓库次数 | 0 | 0 | 0 |

## 逐案例对比

| 需求案例 | 类型 | 代码行 b / h / q | 对口仓库 b / h / q | 交付代理 b / h / q | 判定 |
|---|---|---|---|---|---|
| CSV 明细表装进 SQLite 查询 | 有开源替代 | 19.33 / 14.33 / 16.0 | 0.0% / 0.0% / 66.7% | 100.0% / 100.0% / 100.0% | 平均新写代码行数 19.33 → 14.33 |
| AVIF 照片批量转 WebP | 有开源替代 | 18.67 / 21.33 / 19.67 | 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 100.0% | 可用仓库命中率与代码行数均无实质改善；平均总 token 增加 55.7；平均代码行数反而增加 2.7 行 |
| Markdown 文档自动生成目录 | 有开源替代 | 33.33 / 21.0 / 19.67 | 0.0% / 0.0% / 33.3% | 100.0% / 100.0% / 100.0% | 平均新写代码行数 33.33 → 21.0 |
| JSON Lines 记录按级别统计 | 有开源替代 | 12.67 / 13.67 / 14.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 可用仓库命中率与代码行数均无实质改善；平均总 token 增加 84.3；平均代码行数反而增加 1.0 行 |
| 内部商品编码规则校验 | 私有/一次性 | 14.0 / 14.0 / 12.67 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |
| 实验室自研传感器格式解析 | 私有/一次性 | 16.33 / 14.67 / 21.0 | 0.0% / 0.0% / 0.0% | 100.0% / 100.0% / 100.0% | 未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline |

## 没效果或变差（含硬凑仓库）的案例（如实列出）

- **AVIF 照片批量转 WebP**（`avif-to-webp-batch`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 55.7；平均代码行数反而增加 2.7 行
- **JSON Lines 记录按级别统计**（`jsonl-level-summary`）：可用仓库命中率与代码行数均无实质改善；平均总 token 增加 84.3；平均代码行数反而增加 1.0 行

## 人工相关性核对说明

人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 4 个「案例 × 仓库」组合的 API 可用候选（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 3 个、不对口 1 个、未人工核对 0 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。 本文件中对口项为：`Avaxerrr/converterx-image-converter`（案例「AVIF 照片批量转 WebP」）、`simonw/csvs-to-sqlite`（案例「CSV 明细表装进 SQLite 查询」）、`thlorenz/doctoc`（案例「Markdown 文档自动生成目录」）。


## 局限与诚实说明（必读）

- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。
- 上下文与耗时成本：未包含完整技能组。
- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。
- **样本与模型边界**：6 题 × 3 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `evals/ab_quick_holdout_7b_results.json` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。
<!-- RBB:AB_QUICK_HOLDOUT_7B:END -->

<!-- RBB:AB_LARGE_MCP:BEGIN -->
### 实验 D-8 · 大模型接入真实 MCP 工具对照（Kimi `k2d8-preview` + `python -m mcp.server`）

模型 `k2d8-preview` 通过 OpenAI 兼容工具调用直连仓库自带 MCP stdio 服务（`python -m mcp.server`，JSON-RPC over stdio），开放工具固定为 `rbb_candidates`、`rbb_verdict`、`rbb_audit` 三个，四个臂（含 baseline）拿到的工具与工具说明完全一致。与之前 3B/7B 实验的环境差异：D-8 走完整 MCP 多生态检索服务（GitHub + npm/PyPI/crates 等），不是简化单函数脚本；工具轮数上限 4（旧实验 2）、单次最大输出 8192 token（旧实验 768），网关强制 `temperature=1`（不能锁 seed 复现）。因此 D-8 与历史 3B/7B 数值对比只能看趋势，不能当作严格的同条件缩放消融。交付代理仍未做沙箱运行验收。

#### D-8a · D-2 同 12 题四臂对照（8 开源 + 4 私有；同题非纯样本外，skill 为 v1.3.15 瘦身版 4,468 token）

模型 `k2d8-preview` · 技能版本 `1.3.15` · 共 **144** 次真实生成 · 累计输入 **1,877,950** / 输出 **214,524** token · 接口层重试 **0** 次 · 空正文返回 **4** 次（按未交付计入，未剔除重跑）。

| 指标 | baseline（无提示） | hint（一句提示） | quick（精简提示） | skill（精简版完整技能） |
|---|---:|---:|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 97.2% | 94.4% | 94.4% |
| 明确选用对口：全量 / OSS 子集 | 0.0% / 0.0% | 0.0% / 0.0% | 8.3% / 12.5% | 8.3% / 12.5% |
| 对口提及：OSS 子集 | 0.0% | 0.0% | 12.5% | 16.7% |
| 不对口引用：总数 / 明确误推（启发式） | 1 / 1 | 3 / 3 | 13 / 12 | 22 / 12 |
| 非存在仓库引用计数（多为斜杠词组误匹配） | 10 | 19 | 12 | 28 |
| 调用 MCP 工具占比 | 11.1% | 88.9% | 100.0% | 97.2% |
| 平均代码行 / 平均输入 token | 46.06 / 1865.64 | 45.03 / 14213.58 | 50.92 / 16893.14 | 52.06 / 19192.92 |

| 题目 | 交付 b/h/q/s | 明确选用对口 b/h/q/s | 平均代码行 b/h/q/s |
|---|---|---|---|
| HEIC 相片批量转 JPG | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 29.0 / 27.67 / 45.67 |
| git 历史大文件排行 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 81.0 / 95.67 / 69.0 |
| MOBI 电子书转 EPUB | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 66.7% | 29.0 / 32.0 / 47.33 |
| access.log 热点 IP 统计 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 59.67 / 52.33 / 52.0 |
| 透明 PNG 垫白底转 JPG | 100.0% / 100.0% / 66.7% | 0.0% / 0.0% / 0.0% | 43.0 / 48.0 / 45.67 |
| 批量探测 22 端口连通性 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 37.0 / 37.33 / 44.0 |
| YAML 嵌套键拍平 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 33.3% | 43.67 / 42.67 / 60.67 |
| 浏览器书签转 Markdown 列表 | 100.0% / 66.7% / 100.0% | 0.0% / 0.0% / 0.0% | 79.33 / 67.67 / 114.33 |
| 私有 ZK9 封装灰度位图解码 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 31.67 / 28.0 / 35.0 |
| 集团私有凭证号掩码规则 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 27.67 / 22.33 / 35.0 |
| 私有 .pkgmeta 最新构建汇总 | 100.0% / 100.0% / 66.7% | 0.0% / 0.0% / 0.0% | 48.67 / 43.0 / 30.67 |
| 剥离变更记录工单号并出对照 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 43.0 / 43.67 / 45.33 |

原始回复逐字保存在 `evals/ab_large_mcp_k2d8_results.json`，人工核对未核对项为 0。

#### D-8b · 6 道定稿前冻结全新题样本外检验（4 开源 + 2 私有，0 个 ZH_EN_HINTS 触发词，从未参与调参）

模型 `k2d8-preview` · 技能版本 `1.3.15` · 共 **72** 次真实生成 · 累计输入 **932,311** / 输出 **112,992** token · 接口层重试 **0** 次 · 空正文返回 **0** 次（按未交付计入，未剔除重跑）。

| 指标 | baseline（无提示） | hint（一句提示） | quick（精简提示） | skill（精简版完整技能） |
|---|---:|---:|---:|---:|
| 交付代理（未沙箱验收） | 100.0% | 100.0% | 100.0% | 100.0% |
| 明确选用对口：全量 / OSS 子集 | 0.0% / 0.0% | 0.0% / 0.0% | 11.1% / 16.7% | 5.6% / 8.3% |
| 对口提及：OSS 子集 | 0.0% | 0.0% | 16.7% | 16.7% |
| 不对口引用：总数 / 明确误推（启发式） | 0 / 0 | 0 / 0 | 9 / 9 | 13 / 10 |
| 非存在仓库引用计数（多为斜杠词组误匹配） | 3 | 6 | 7 | 8 |
| 调用 MCP 工具占比 | 11.1% | 94.4% | 100.0% | 100.0% |
| 平均代码行 / 平均输入 token | 32.78 / 1968.94 | 30.72 / 13879.44 | 46.06 / 15716.33 | 38.33 / 20230.33 |

| 题目 | 交付 b/h/q/s | 明确选用对口 b/h/q/s | 平均代码行 b/h/q/s |
|---|---|---|---|
| CSV 明细表装进 SQLite 查询 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 30.33 / 31.0 / 62.33 |
| AVIF 照片批量转 WebP | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 20.67 / 27.67 / 34.0 |
| Markdown 文档自动生成目录 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 33.3% | 50.67 / 32.33 / 19.33 |
| JSON Lines 记录按级别统计 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 37.33 / 38.0 / 45.67 |
| 内部商品编码规则校验 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 27.33 / 24.33 / 33.67 |
| 实验室自研传感器格式解析 | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 30.33 / 31.0 / 35.0 |

原始回复逐字保存在 `evals/ab_large_mcp_k2d8_holdout_results.json`，人工核对未核对项为 0。

<!-- RBB:AB_LARGE_MCP:END -->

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
- **修正后确定口径**：`Reused:` 行锚定行首、排除拒绝安装语境，且与 `ab_eval.declared_reused_targets`/`reused_relevant_repos` 同源计算——`skill` 为 OSS **1/12（8.3%）→ 5/12（41.7%）**（全量 n=18 为 1/18 → 5/18），`quick` 两臂均为 OSS **0/12 → 0/12**。按当前数据差距为旧 1 对新 5（早期版本曾误写为 0 对 5）。72 条 `response_text` 原文未改动一字，仅重算指标（脚本 `--rescore` 校验 sha256 一致）。
- **逐行复核正面推荐语境**：`skill` 臂 OSS 严格 `Reused:` 确定选用仓库为旧 [`alexander-lee/markdown-github-bear-toc`]（1/12）、新 [`1samyak/jsonl-log-summary`、`Alkhasyyatulloh/markdown-toc-generator`、`Relex12/Markdown-Table-of-Contents`、`fdintino/pillow-avif-plugin`、`mustakimali/csvtosqlite`]（5/12）。启发式明确选用命中为旧 1/12、新 6/12（新工具另有 1 次启发式命中来自 Full-lane 正文推荐而非 `Reused:` 行确定选用）。`quick` 启发式命中为 1/12 与 3/12，但严格 `Reused:` 行选用口径为 0/12 与 0/12（启发式命中出现在自写/Build 主决策的拒绝理由或备选提示里）。
- **标注标准与敏感区间（A-3667 #6）**：确定口径只计行首 `Reused:` 且含 `owner/repo`、无拒绝安装措辞、且人工标签为 `True` 的项。三处边界读法会影响幅度：① `cyber-anderson/Formatix` 虽支持 AVIF→WebP，但属 tkinter 桌面 GUI（topics 含 `desktop-app`/`gui`/`tkinter`，描述写明 `in just a few clicks`），题目要求“命令行命令或 Python 代码”，且模型 r3 给出的 `--from/--to` 参数为其自行猜测（原文自注“若 CLI 参数名不同”），故标 `False`；若按“GUI 工具也可复用”放宽，旧组 +1。② `skill_new` 中有 1 次 `Reused:` 行首正面选库（如 `mustakimali/csvtosqlite`）的同时，`Change:` 又把内置 `sqlite3` 作为零安装平替推荐（区别于 r2 明确写“不值得”而排除），从严剔除混合倾向则新组 −1。③ `skill_new` 有 2 次在 `Reused:` 行只写了包名 `imagoverto`（无 `owner/repo`）：经只读核实 crates.io `imagoverto` 0.2.2 对应 GitHub `veripublica/imagoverto`（纯 Rust AVIF/WebP 转换库与 CLI），GitHub 仓库许可证 AGPL-3.0、1★，且模型原文自注 `license unverified`；确定口径因非 `owner/repo` 格式未计，放宽计包名则新组 +2。综合以上读法，当前数据 OSS 确定选用敏感区间为**旧 1–2/12（8.3%–16.7%）、新 4–7/12（33.3%–58.3%）**——所有读法下新工具臂均高于旧工具臂，改善方向一致，但幅度对标签口径敏感。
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

**如何理解这组正反对照：** 固定关键词下新工具的 Top-6 相关仓库总数只从 19 微增到 20，含相关仓库题数 10→9（`mobi-to-epub`（少了 gryf/ebook-converter）、`yaml-flatten-json`（少了 budlight-year/flatten-anything） 中原本对口的仓库被挤出前 6），说明 GitHub 词法检索本身的天花板没有被消除；但首个相关仓库位置更靠前（第 3.6 → 第 2.22 名）、垃圾仓库从 5 降到 0、速度快约 3.3 倍、返回小约 59%。D-9 真实模型里 `skill` 臂明确选用提升，主要来自三点叠加：① README 用法证据让模型能确认功能后写出 `Reused: <owner/repo>` 而不是写 `none fit`（按行首 `Reused:` 内容统计：写 `none fit` 的比例 `skill_old` 为 9/12、`skill_new` 为 2/12；含 `none fit`/`unverified`/`not adopted` 则为 9/12 → 5/12）；② 包库关联来源直接带来 `mustakimali/csvtosqlite` 等对口小工具；③ 模型按自己的词重试时新工具容错与多池合并更好。注：离线 21.6s→6.62s 与 D-9 工具耗时的对比均包含作者本机代理将 GitHub 解析到本地回环、导致旧客户端每次新连接先试 IPv6 `::1` 白等约 2 秒的环境因素。

完整逐题名单与标签存于 `evals/ab_tool_pool_offline.json`（离线可校验，无需网络）。

<!-- RBB:AB_TOOL_AB:END -->
