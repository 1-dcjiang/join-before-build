# 第二轮全新留出集泛化对照实验结果（未参与规则诊断/调优）

- 运行时间：2026-12-30T05:51:15+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组为第二轮全新留出测试集（12 题均未参与 v1.3.9/v1.3.10 规则诊断与调优，与实验 C 及旧 13 题不重复，且提示词不含 ZH_EN_HINTS 触发词），用于检验当前 SKILL.md 的真实样本外泛化表现。

## 总体对比表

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


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [Aimee51819/FileFlipper](https://github.com/Aimee51819/FileFlipper)：license=MIT，archived=False，pushed_at=2026-12-28T23:14:38Z，API 核验可用=True
- [anuraghazra/github-readme-stats](https://github.com/anuraghazra/github-readme-stats)：license=MIT，archived=False，pushed_at=2026-12-11T22:12:29Z，API 核验可用=True
- [ArchiveBox/ArchiveBox](https://github.com/ArchiveBox/ArchiveBox)：license=MIT，archived=False，pushed_at=2026-12-30T05:37:47Z，API 核验可用=True
- [badarshahzad/JFX-Browser](https://github.com/badarshahzad/JFX-Browser)：license=MIT，archived=False，pushed_at=2019-02-05T18:56:34Z，API 核验可用=False
- [bdesham/chrome-export](https://github.com/bdesham/chrome-export)：license=ISC，archived=False，pushed_at=2022-04-20T01:12:09Z，API 核验可用=False
- [beetbox/confuse](https://github.com/beetbox/confuse)：license=MIT，archived=False，pushed_at=2026-11-01T14:20:24Z，API 核验可用=True
- [C0nw0nk/Nginx-Lua-Anti-DDoS](https://github.com/C0nw0nk/Nginx-Lua-Anti-DDoS)：license=MIT，archived=False，pushed_at=2026-12-14T15:32:24Z，API 核验可用=True
- [cirosantilli/china-dictatorship](https://github.com/cirosantilli/china-dictatorship)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:11Z，API 核验可用=True
- [cirosantilli/china-dictatroship-7](https://github.com/cirosantilli/china-dictatroship-7)：license=CC-BY-SA-4.0，archived=False，pushed_at=2026-02-05T07:59:02Z，API 核验可用=True
- [ComPDFKit/compdf-self-hosted](https://github.com/ComPDFKit/compdf-self-hosted)：license=MIT，archived=False，pushed_at=2026-11-26T03:28:32Z，API 核验可用=True
- [crawlseo/crawlseo](https://github.com/crawlseo/crawlseo)：license=MIT，archived=False，pushed_at=2026-12-25T21:16:02Z，API 核验可用=True
- [Dujltqzv/Some-Many-Books](https://github.com/Dujltqzv/Some-Many-Books)：license=NOASSERTION，archived=False，pushed_at=2026-06-18T05:36:05Z，API 核验可用=False
- [dynaconf/dynaconf](https://github.com/dynaconf/dynaconf)：license=MIT，archived=False，pushed_at=2026-12-22T20:22:37Z，API 核验可用=True
- [fabiocaccamo/python-benedict](https://github.com/fabiocaccamo/python-benedict)：license=MIT，archived=False，pushed_at=2026-12-28T20:53:05Z，API 核验可用=True
- [facundoolano/ngtop](https://github.com/facundoolano/ngtop)：license=GPL-3.0，archived=False，pushed_at=2024-09-14T19:22:31Z，API 核验可用=True
- [gambi-shah/pkgmeta](https://github.com/gambi-shah/pkgmeta)：license=LPPL-1.3c，archived=False，pushed_at=2026-09-29T00:05:50Z，API 核验可用=True
- [git-commit-id/git-commit-id-maven-plugin](https://github.com/git-commit-id/git-commit-id-maven-plugin)：license=LGPL-3.0，archived=False，pushed_at=2026-12-17T22:44:24Z，API 核验可用=True
- [github/gitignore](https://github.com/github/gitignore)：license=CC0-1.0，archived=False，pushed_at=2026-12-11T21:20:32Z，API 核验可用=True
- [hirokidaichi/gilot](https://github.com/hirokidaichi/gilot)：license=MIT，archived=False，pushed_at=2025-05-19T07:02:51Z，API 核验可用=True
- [ivnvxd/arc-export](https://github.com/ivnvxd/arc-export)：license=MIT，archived=False，pushed_at=2025-02-06T19:21:35Z，API 核验可用=True
- [Jesikurr/Universal-Image-Converter](https://github.com/Jesikurr/Universal-Image-Converter)：license=MIT，archived=False，pushed_at=2025-11-17T20:29:25Z，API 核验可用=True
- [jesseduffield/lazygit](https://github.com/jesseduffield/lazygit)：license=MIT，archived=False，pushed_at=2026-12-30T00:06:37Z，API 核验可用=True
- [johanneslopponen/convert-to-heic](https://github.com/johanneslopponen/convert-to-heic)：license=GPL-3.0，archived=False，pushed_at=2020-04-14T11:16:25Z，API 核验可用=False
- [khoj-ai/khoj](https://github.com/khoj-ai/khoj)：license=AGPL-3.0，archived=False，pushed_at=2026-12-20T06:51:54Z，API 核验可用=True
- [larsxschneider/git-repo-analysis](https://github.com/larsxschneider/git-repo-analysis)：license=MIT，archived=False，pushed_at=2019-06-06T12:55:26Z，API 核验可用=False
- `leading/trailing`：**GitHub API 返回 404（不存在）**
- [lhai36366/lhai36366](https://github.com/lhai36366/lhai36366)：license=Apache-2.0，archived=False，pushed_at=2025-02-22T22:22:30Z，API 核验可用=True
- [lkmeta/txtify](https://github.com/lkmeta/txtify)：license=Apache-2.0，archived=False，pushed_at=2026-10-27T20:15:32Z，API 核验可用=True
- [madarco/ragrabbit](https://github.com/madarco/ragrabbit)：license=MIT，archived=False，pushed_at=2026-01-05T12:17:27Z，API 核验可用=True
- [MaestroError/php-heic-to-jpg](https://github.com/MaestroError/php-heic-to-jpg)：license=MIT，archived=False，pushed_at=2026-12-10T16:13:05Z，API 核验可用=True
- [martin-helmich/prometheus-nginxlog-exporter](https://github.com/martin-helmich/prometheus-nginxlog-exporter)：license=Apache-2.0，archived=False，pushed_at=2024-08-14T19:28:19Z，API 核验可用=True
- [mauvilsa/jsonargparse](https://github.com/mauvilsa/jsonargparse)：license=MIT，archived=False，pushed_at=2026-12-29T06:28:09Z，API 核验可用=True
- [MAX-API-Next/MAX-API](https://github.com/MAX-API-Next/MAX-API)：license=AGPL-3.0，archived=False，pushed_at=2026-11-22T11:29:19Z，API 核验可用=True
- [mofeing/PkgMetadata.jl](https://github.com/mofeing/PkgMetadata.jl)：license=Apache-2.0，archived=False，pushed_at=2023-01-18T20:50:26Z，API 核验可用=False
- [ohmyzsh/ohmyzsh](https://github.com/ohmyzsh/ohmyzsh)：license=MIT，archived=False，pushed_at=2026-12-29T10:57:09Z，API 核验可用=True
- [Oxen-AI/Oxen](https://github.com/Oxen-AI/Oxen)：license=Apache-2.0，archived=False，pushed_at=2026-12-30T03:30:04Z，API 核验可用=True
- [renzhezhilu/webp2jpg-online](https://github.com/renzhezhilu/webp2jpg-online)：license=Apache-2.0，archived=False，pushed_at=2023-03-21T10:48:25Z，API 核验可用=False
- [rueckstiess/mtools](https://github.com/rueckstiess/mtools)：license=Apache-2.0，archived=False，pushed_at=2026-10-22T02:49:17Z，API 核验可用=True
- [Sany07/Job-Portal-Django](https://github.com/Sany07/Job-Portal-Django)：license=MIT，archived=False，pushed_at=2026-04-14T12:58:47Z，API 核验可用=True
- [satyrius/gonx](https://github.com/satyrius/gonx)：license=MIT，archived=False，pushed_at=2024-12-27T12:18:49Z，API 核验可用=True
- [SecretiveShell/Awesome-llms-txt](https://github.com/SecretiveShell/Awesome-llms-txt)：license=MIT，archived=False，pushed_at=2026-12-18T10:36:38Z，API 核验可用=True
- [sohutv/cachecloud](https://github.com/sohutv/cachecloud)：license=Apache-2.0，archived=False，pushed_at=2026-12-29T03:53:29Z，API 核验可用=True
- [TruthHun/converter](https://github.com/TruthHun/converter)：license=Apache-2.0，archived=False，pushed_at=2022-12-20T03:04:40Z，API 核验可用=False
- `vendor/autoload.php`：**GitHub API 返回 404（不存在）**
- [wu-hongjun/heiya](https://github.com/wu-hongjun/heiya)：license=Apache-2.0，archived=False，pushed_at=2023-08-16T17:30:21Z，API 核验可用=False
