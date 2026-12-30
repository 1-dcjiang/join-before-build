# 官方精简提示 QUICK_PROMPT 对照实验 D-6（qwen2.5:3b 四臂同场）

- 运行时间：2026-12-30T10:46:10+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 官方精简提示 quick, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组在实验 D-2 的 12 题上同场跑 baseline / hint / quick / skill 四臂（144 次真实生成，同 seed 配对）。检索工具为 D-5 的 v2.1 实现，SKILL.md 规则正文未变。quick 组只额外注入根目录 QUICK_PROMPT.md（针对前几轮暴露的漏 owner/、幻觉仓库与假星数、工具报错甩给用户、只写摘要不交代码四个坑写的英文短提示）。样本外泛化请看下方全新 6 题实验 D-7；因 QUICK_PROMPT 的设计参考了前序失败模式，本组结果不作为纯样本外证据。

## 总体对比表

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


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [amerry19/heic2jpg](https://github.com/amerry19/heic2jpg)：license=MIT，archived=False，pushed_at=2023-11-08T22:06:01Z，API 核验可用=False
- `apache/nginx`：**GitHub API 返回 404（不存在）**
- [ComPDFKit/compdf-self-hosted](https://github.com/ComPDFKit/compdf-self-hosted)：license=MIT，archived=False，pushed_at=2026-11-26T03:28:32Z，API 核验可用=True
- [dandruff/CFI](https://github.com/dandruff/CFI)：license=MIT，archived=False，pushed_at=2025-01-21T19:03:28Z，API 核验可用=True
- [dososo/markharbor](https://github.com/dososo/markharbor)：license=MIT，archived=False，pushed_at=2026-07-19T14:22:32Z，API 核验可用=True
- [dsgnr/portchecker.io](https://github.com/dsgnr/portchecker.io)：license=GPL-3.0，archived=False，pushed_at=2026-12-26T20:22:55Z，API 核验可用=True
- [facundoolano/ngtop](https://github.com/facundoolano/ngtop)：license=GPL-3.0，archived=False，pushed_at=2024-09-14T19:22:31Z，API 核验可用=True
- [fairnightzz/Discord-Login-Phishing](https://github.com/fairnightzz/Discord-Login-Phishing)：license=GPL-3.0，archived=False，pushed_at=2022-02-21T14:03:50Z，API 核验可用=False
- [gambi-shah/pkgmeta](https://github.com/gambi-shah/pkgmeta)：license=LPPL-1.3c，archived=False，pushed_at=2026-09-29T00:05:50Z，API 核验可用=True
- [grokcode/ipython-notebooks](https://github.com/grokcode/ipython-notebooks)：license=MIT，archived=False，pushed_at=2014-03-10T15:52:32Z，API 核验可用=False
- [halitsever/nuxt-telegram-auth](https://github.com/halitsever/nuxt-telegram-auth)：license=MIT，archived=False，pushed_at=2026-12-10T08:40:37Z，API 核验可用=True
- [iamPrashanta/porbi-apk](https://github.com/iamPrashanta/porbi-apk)：license=MIT，archived=False，pushed_at=2026-06-18T15:36:39Z，API 核验可用=True
- [izum-vinipuhov/Izum-StoryFlow](https://github.com/izum-vinipuhov/Izum-StoryFlow)：license=AGPL-3.0，archived=False，pushed_at=2026-10-26T12:02:59Z，API 核验可用=True
- [jark006/JarkViewer](https://github.com/jark006/JarkViewer)：license=GPL-3.0，archived=False，pushed_at=2026-12-30T09:37:09Z，API 核验可用=True
- [juggleim/imsdk-rn](https://github.com/juggleim/imsdk-rn)：license=Apache-2.0，archived=False，pushed_at=2026-12-26T09:20:09Z，API 核验可用=True
- [larsxschneider/git-repo-analysis](https://github.com/larsxschneider/git-repo-analysis)：license=MIT，archived=False，pushed_at=2019-06-06T12:55:26Z，API 核验可用=False
- [lgaggini/awesome-bookmarks](https://github.com/lgaggini/awesome-bookmarks)：license=GPL-3.0，archived=False，pushed_at=2021-06-17T11:44:44Z，API 核验可用=False
- [lkmeta/txtify](https://github.com/lkmeta/txtify)：license=Apache-2.0，archived=False，pushed_at=2026-10-27T20:15:32Z，API 核验可用=True
- [llamaboi55/DragShift](https://github.com/llamaboi55/DragShift)：license=MIT，archived=False，pushed_at=2026-12-29T16:27:08Z，API 核验可用=True
- [lukaspustina/flatcat](https://github.com/lukaspustina/flatcat)：license=Apache-2.0，archived=False，pushed_at=2022-12-27T15:02:58Z，API 核验可用=False
- [meteoFurletov/remarkable-pdf](https://github.com/meteoFurletov/remarkable-pdf)：license=MIT，archived=False，pushed_at=2026-06-24T15:28:33Z，API 核验可用=True
- [mkirchner/tcping](https://github.com/mkirchner/tcping)：license=MIT，archived=False，pushed_at=2024-01-24T08:22:08Z，API 核验可用=True
- [mofeing/PkgMetadata.jl](https://github.com/mofeing/PkgMetadata.jl)：license=Apache-2.0，archived=False，pushed_at=2023-01-18T20:50:26Z，API 核验可用=False
- [NehaKushwah993/Android-Passkey](https://github.com/NehaKushwah993/Android-Passkey)：license=MIT，archived=False，pushed_at=2024-09-09T18:15:18Z，API 核验可用=True
- [NilsLeo/kcc-cloud](https://github.com/NilsLeo/kcc-cloud)：license=ISC，archived=False，pushed_at=2026-09-01T15:13:44Z，API 核验可用=True
- [NitroHpl/epubor-ultimate-ebook-converter](https://github.com/NitroHpl/epubor-ultimate-ebook-converter)：license=MIT，archived=False，pushed_at=2026-12-30T03:20:08Z，API 核验可用=True
- [nvh95/react-linkedin-login-oauth2](https://github.com/nvh95/react-linkedin-login-oauth2)：license=MIT，archived=False，pushed_at=2026-11-16T21:14:10Z，API 核验可用=True
- [potatoeggy/mandown](https://github.com/potatoeggy/mandown)：license=AGPL-3.0，archived=False，pushed_at=2025-07-18T21:31:47Z，API 核验可用=True
- [ratibor78/geostat](https://github.com/ratibor78/geostat)：license=MIT，archived=False，pushed_at=2022-07-25T08:13:01Z，API 核验可用=False
- [realMNohgee/yamlquery](https://github.com/realMNohgee/yamlquery)：license=MIT，archived=False，pushed_at=2026-08-19T15:52:56Z，API 核验可用=True
- [riccardogiorato/cypress-for-everything](https://github.com/riccardogiorato/cypress-for-everything)：license=MIT，archived=False，pushed_at=2026-04-14T16:32:30Z，API 核验可用=True
- [robojones/nginx-log-parser](https://github.com/robojones/nginx-log-parser)：license=MIT，archived=False，pushed_at=2023-01-06T10:30:26Z，API 核验可用=False
- `search/repositories`：**GitHub API 返回 404（不存在）**
- [SecretiveShell/Awesome-llms-txt](https://github.com/SecretiveShell/Awesome-llms-txt)：license=MIT，archived=False，pushed_at=2026-12-18T10:36:38Z，API 核验可用=True
- [ShadowsLunarfox/Server-Check-Status](https://github.com/ShadowsLunarfox/Server-Check-Status)：license=MIT，archived=False，pushed_at=2026-09-05T16:57:28Z，API 核验可用=True
- [spilliton/fix_microsoft_links](https://github.com/spilliton/fix_microsoft_links)：license=MIT，archived=False，pushed_at=2018-05-03T02:20:14Z，API 核验可用=False
- [stdarg/tcp-port-used](https://github.com/stdarg/tcp-port-used)：license=MIT，archived=False，pushed_at=2026-12-18T22:24:04Z，API 核验可用=True
- [tahz7/traffic_analyser](https://github.com/tahz7/traffic_analyser)：license=MIT，archived=False，pushed_at=2018-07-05T15:23:05Z，API 核验可用=False
- [TruthHun/converter](https://github.com/TruthHun/converter)：license=Apache-2.0，archived=False，pushed_at=2022-12-20T03:04:40Z，API 核验可用=False
- [vishnugopal/bookmarks-to-obsidian](https://github.com/vishnugopal/bookmarks-to-obsidian)：license=MIT，archived=False，pushed_at=2021-05-14T05:34:27Z，API 核验可用=False
- [yaokaiy/py3PortScanner](https://github.com/yaokaiy/py3PortScanner)：license=Apache-2.0，archived=False，pushed_at=2026-11-19T09:44:31Z，API 核验可用=True
- [zacharydenton/boko](https://github.com/zacharydenton/boko)：license=GPL-3.0，archived=False，pushed_at=2026-11-04T03:59:51Z，API 核验可用=True
