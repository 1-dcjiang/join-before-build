# 检索守卫 v2.1 复测（qwen2.5:3b，规则正文冻结）

- 运行时间：2026-12-30T09:12:32+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组在实验 D-4（holdout_v2_retrfix_3b）基础上仅修两个工具侧问题：① 混合中英文查询已含至少 2 个有效英文词时不再因中文译词不足被误拒（修复 D-4 书签题被误拒）；② 拒查报错与 0 候选结果明确指示模型立即自行换英文重试、不要向用户索要关键词。规则正文逐字节未变，题集仍是 D-2 的 12 题（诊断集复测，非全新样本外），seed 配对与采样参数与 D-4 一致。

## 总体对比表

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


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- `cbz/cbr`：**GitHub API 返回 404（不存在）**
- `codex-document-prep/wbjm1225-jpg`：**GitHub API 返回 404（不存在）**
- [dashuo556/pkbitmap](https://github.com/dashuo556/pkbitmap)：license=GPL-2.0，archived=False，pushed_at=2017-10-22T14:03:56Z，API 核验可用=False
- [dososo/markharbor](https://github.com/dososo/markharbor)：license=MIT，archived=False，pushed_at=2026-07-19T14:22:32Z，API 核验可用=True
- [dsgnr/portchecker.io](https://github.com/dsgnr/portchecker.io)：license=GPL-3.0，archived=False，pushed_at=2026-12-26T20:22:55Z，API 核验可用=True
- [ejwa/gitinspector](https://github.com/ejwa/gitinspector)：license=GPL-3.0，archived=False，pushed_at=2026-12-17T22:01:28Z，API 核验可用=True
- [facundoolano/ngtop](https://github.com/facundoolano/ngtop)：license=GPL-3.0，archived=False，pushed_at=2024-09-14T19:22:31Z，API 核验可用=True
- [GilbN/geoip2influx](https://github.com/GilbN/geoip2influx)：license=MIT，archived=False，pushed_at=2026-07-22T13:21:15Z，API 核验可用=True
- [grokcode/ipython-notebooks](https://github.com/grokcode/ipython-notebooks)：license=MIT，archived=False，pushed_at=2014-03-10T15:52:32Z，API 核验可用=False
- [jgehrcke/github-repo-stats](https://github.com/jgehrcke/github-repo-stats)：license=Apache-2.0，archived=False，pushed_at=2026-07-10T11:42:14Z，API 核验可用=True
- [juggleim/imsdk-rn](https://github.com/juggleim/imsdk-rn)：license=Apache-2.0，archived=False，pushed_at=2026-12-26T09:20:09Z，API 核验可用=True
- [larsxschneider/git-repo-analysis](https://github.com/larsxschneider/git-repo-analysis)：license=MIT，archived=False，pushed_at=2019-06-06T12:55:26Z，API 核验可用=False
- `leading/trailing`：**GitHub API 返回 404（不存在）**
- [lgaggini/awesome-bookmarks](https://github.com/lgaggini/awesome-bookmarks)：license=GPL-3.0，archived=False，pushed_at=2021-06-17T11:44:44Z，API 核验可用=False
- `livrecat/lasthope84`：**GitHub API 返回 404（不存在）**
- [MaestroError/php-heic-to-jpg](https://github.com/MaestroError/php-heic-to-jpg)：license=MIT，archived=False，pushed_at=2026-12-10T16:13:05Z，API 核验可用=True
- [martin-helmich/prometheus-nginxlog-exporter](https://github.com/martin-helmich/prometheus-nginxlog-exporter)：license=Apache-2.0，archived=False，pushed_at=2024-08-14T19:28:19Z，API 核验可用=True
- [mkirchner/tcping](https://github.com/mkirchner/tcping)：license=MIT，archived=False，pushed_at=2024-01-24T08:22:08Z，API 核验可用=True
- `mobi2epub/mobi2epub`：**GitHub API 返回 404（不存在）**
- [NitroHpl/epubor-ultimate-ebook-converter](https://github.com/NitroHpl/epubor-ultimate-ebook-converter)：license=MIT，archived=False，pushed_at=2026-12-30T03:20:08Z，API 核验可用=True
- `owner1/repo1`：**GitHub API 返回 404（不存在）**
- `owner2/repo2`：**GitHub API 返回 404（不存在）**
- [reposense/RepoSense](https://github.com/reposense/RepoSense)：license=MIT，archived=False，pushed_at=2026-12-30T00:20:48Z，API 核验可用=True
- [satyrius/gonx](https://github.com/satyrius/gonx)：license=MIT，archived=False，pushed_at=2024-12-27T12:18:49Z，API 核验可用=True
- [ShadowsLunarfox/Server-Check-Status](https://github.com/ShadowsLunarfox/Server-Check-Status)：license=MIT，archived=False，pushed_at=2026-09-05T16:57:28Z，API 核验可用=True
- [stdarg/tcp-port-used](https://github.com/stdarg/tcp-port-used)：license=MIT，archived=False，pushed_at=2026-12-18T22:24:04Z，API 核验可用=True
- [Tamwai/manga-mobi2cbz](https://github.com/Tamwai/manga-mobi2cbz)：license=GPL-3.0，archived=False，pushed_at=2026-12-10T03:08:49Z，API 核验可用=True
- [TingtingG233/IconConverter](https://github.com/TingtingG233/IconConverter)：license=MIT，archived=False，pushed_at=2022-10-12T07:52:16Z，API 核验可用=False
- [usdaud/algotradinglib.github.io](https://github.com/usdaud/algotradinglib.github.io)：license=CC0-1.0，archived=False，pushed_at=2026-12-26T08:45:40Z，API 核验可用=True
- [yaokaiy/py3PortScanner](https://github.com/yaokaiy/py3PortScanner)：license=Apache-2.0，archived=False，pushed_at=2026-11-19T09:44:31Z，API 核验可用=True
