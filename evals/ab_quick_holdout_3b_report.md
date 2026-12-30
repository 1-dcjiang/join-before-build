# 官方精简提示 QUICK_PROMPT 样本外检验（qwen2.5:3b，全新 6 题）

- 运行时间：2026-12-30T10:50:13+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：6 个需求（4 个有开源方案 + 2 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 官方精简提示 quick。`skill` 组注入完整 `SKILL.md`（SKILL.md 全文注入（单次注入 token 未单独实测，下方输入 token 为多轮或单次实测均值）），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组 6 道题（4 道开源可得 + 2 道私有定制）在 QUICK_PROMPT.md 定稿前冻结，从未参与 QUICK_PROMPT 或 SKILL.md 的措辞设计与调优，不含任何 ZH_EN_HINTS 触发词，与历史所有题集零重叠，属于真正样本外检验。跑 baseline / hint / quick 三臂（54 次真实生成，同 seed 配对），检索工具为与 D-6 完全相同的 v2.1 实现。

## 总体对比表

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


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [jkrzel/GRIB-Data-Decoder-in-CPP](https://github.com/jkrzel/GRIB-Data-Decoder-in-CPP)：license=MIT，archived=False，pushed_at=2025-05-02T08:43:16Z，API 核验可用=True
- [keichi/binary-parser](https://github.com/keichi/binary-parser)：license=MIT，archived=False，pushed_at=2026-12-16T20:16:31Z，API 核验可用=True
- [maxng07/SG_Weather_GO](https://github.com/maxng07/SG_Weather_GO)：license=MIT，archived=False，pushed_at=2019-12-09T11:48:14Z，API 核验可用=False
- [Rudra1725/Temperature-Sensor-Data-Parser](https://github.com/Rudra1725/Temperature-Sensor-Data-Parser)：license=MIT，archived=False，pushed_at=2026-10-22T20:08:21Z，API 核验可用=True
- [simonw/csvs-to-sqlite](https://github.com/simonw/csvs-to-sqlite)：license=Apache-2.0，archived=False，pushed_at=2026-07-15T15:50:44Z，API 核验可用=True
- [timeroute/gaofen-parser](https://github.com/timeroute/gaofen-parser)：license=MIT，archived=False，pushed_at=2021-07-23T03:00:31Z，API 核验可用=False
