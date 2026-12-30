# 官方精简提示 QUICK_PROMPT 对照实验 D-6（qwen2.5:7b 四臂同场）

- 运行时间：2026-12-30T11:14:44+00:00；模型：`qwen2.5:7b`（本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现））；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：12 个需求（8 个有开源方案 + 4 个私有/定制需求），每个跑 3 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 不装技能 baseline, 只加一句提示 hint, 官方精简提示 quick, 装完整技能 skill。`skill` 组注入完整 `SKILL.md`（SKILL.md 单次注入实测约 6,435 token），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。
- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。
- 样本属性：本组在实验 D-2 的 12 题上同场跑 baseline / hint / quick / skill 四臂（144 次真实生成，同 seed 配对），与 3B 组在同一干净提交上运行，检索工具与采样参数完全一致。QUICK_PROMPT 参考了前序失败模式，本组为同题对照；纯样本外泛化见实验 D-7。

## 总体对比表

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


## 被引用仓库的 GitHub API 核验记录（可点击核对）

- [adamserafini/zaml](https://github.com/adamserafini/zaml)：license=BSD-3-Clause，archived=False，pushed_at=2023-12-12T18:24:52Z，API 核验可用=False
- [bee-san/RustScan](https://github.com/bee-san/RustScan)：license=GPL-3.0，archived=False，pushed_at=2026-12-28T09:59:13Z，API 核验可用=True
- [BudLight-Year/flatten-anything](https://github.com/BudLight-Year/flatten-anything)：license=MIT，archived=False，pushed_at=2025-09-24T21:57:05Z，API 核验可用=True
- [Cactusinhand/filter-repo-rs](https://github.com/Cactusinhand/filter-repo-rs)：license=MIT，archived=False，pushed_at=2026-12-27T03:28:56Z，API 核验可用=True
- [compose-spec/compose-go](https://github.com/compose-spec/compose-go)：license=Apache-2.0，archived=False，pushed_at=2026-12-28T06:10:23Z，API 核验可用=True
- `container/vm`：**GitHub API 返回 404（不存在）**
- [DataJuggler/TransparencyMaker](https://github.com/DataJuggler/TransparencyMaker)：license=MIT，archived=False，pushed_at=2020-03-06T15:42:32Z，API 核验可用=False
- [Divyansh6661/Universal-Image-Format-Converter](https://github.com/Divyansh6661/Universal-Image-Format-Converter)：license=MIT，archived=False，pushed_at=2026-02-03T12:29:57Z，API 核验可用=True
- [drylikov/Node_PNG_has_alpha](https://github.com/drylikov/Node_PNG_has_alpha)：license=MIT，archived=False，pushed_at=2026-02-01T19:13:48Z，API 核验可用=True
- [ekansh-exe/NavRadar](https://github.com/ekansh-exe/NavRadar)：license=MIT，archived=False，pushed_at=2026-12-29T18:27:28Z，API 核验可用=True
- [facundoolano/ngtop](https://github.com/facundoolano/ngtop)：license=GPL-3.0，archived=False，pushed_at=2024-09-14T19:22:31Z，API 核验可用=True
- [Findomain/Findomain](https://github.com/Findomain/Findomain)：license=GPL-3.0，archived=False，pushed_at=2026-12-23T23:12:19Z，API 核验可用=True
- [flawiddsouza/html-parser-lite](https://github.com/flawiddsouza/html-parser-lite)：license=MIT，archived=False，pushed_at=2021-09-11T07:53:26Z，API 核验可用=False
- [GhostTroops/scan4all](https://github.com/GhostTroops/scan4all)：license=BSD-3-Clause，archived=False，pushed_at=2026-11-21T04:09:32Z，API 核验可用=True
- [github/git-sizer](https://github.com/github/git-sizer)：license=MIT，archived=False，pushed_at=2026-11-27T12:16:13Z，API 核验可用=True
- [hannob/alphasecret](https://github.com/hannob/alphasecret)：license=Unlicense，archived=False，pushed_at=2020-02-15T09:57:51Z，API 核验可用=False
- [hold-baby/bookmark-file-parser](https://github.com/hold-baby/bookmark-file-parser)：license=MIT，archived=False，pushed_at=2023-01-06T15:27:36Z，API 核验可用=False
- [HoshinoSuzumi/chronoframe](https://github.com/HoshinoSuzumi/chronoframe)：license=AGPL-3.0，archived=False，pushed_at=2026-12-30T03:46:19Z，API 核验可用=True
- [initialcommit-com/git-story](https://github.com/initialcommit-com/git-story)：license=MIT，archived=False，pushed_at=2023-11-21T20:28:26Z，API 核验可用=False
- [isemenkov/libpasyaml](https://github.com/isemenkov/libpasyaml)：license=GPL-3.0，archived=False，pushed_at=2026-12-15T04:59:25Z，API 核验可用=True
- [Janet16180/file_re](https://github.com/Janet16180/file_re)：license=Apache-2.0，archived=False，pushed_at=2026-11-30T20:09:54Z，API 核验可用=True
- [JetBrains/android](https://github.com/JetBrains/android)：license=Apache-2.0，archived=False，pushed_at=2026-12-28T11:42:15Z，API 核验可用=True
- [joeyagreco/ranger-reloaded](https://github.com/joeyagreco/ranger-reloaded)：license=MIT，archived=False，pushed_at=2023-01-09T14:14:43Z，API 核验可用=False
- [jonschlinkert/is-number](https://github.com/jonschlinkert/is-number)：license=MIT，archived=False，pushed_at=2022-09-15T14:46:56Z，API 核验可用=False
- [kellanfan/mobi-converter](https://github.com/kellanfan/mobi-converter)：license=MIT，archived=False，pushed_at=2026-05-09T15:17:20Z，API 核验可用=True
- [kemingy/Plane](https://github.com/kemingy/Plane)：license=MIT，archived=False，pushed_at=2024-12-17T08:20:38Z，API 核验可用=True
- [KFlash/seafox](https://github.com/KFlash/seafox)：license=ISC，archived=False，pushed_at=2023-03-04T05:28:00Z，API 核验可用=False
- `live/motion`：**GitHub API 返回 404（不存在）**
- [Lymphatus/caesium-image-compressor](https://github.com/Lymphatus/caesium-image-compressor)：license=GPL-3.0，archived=False，pushed_at=2026-12-22T08:03:28Z，API 核验可用=True
- [m8sec/ipparser](https://github.com/m8sec/ipparser)：license=BSD-3-Clause，archived=False，pushed_at=2023-10-21T00:32:53Z，API 核验可用=False
- [MaestroError/php-heic-to-jpg](https://github.com/MaestroError/php-heic-to-jpg)：license=MIT，archived=False，pushed_at=2026-12-10T16:13:05Z，API 核验可用=True
- [make-github-pseudonymous-again/pixels](https://github.com/make-github-pseudonymous-again/pixels)：license=CC0-1.0，archived=False，pushed_at=2021-10-15T23:07:42Z，API 核验可用=False
- [martin-helmich/prometheus-nginxlog-exporter](https://github.com/martin-helmich/prometheus-nginxlog-exporter)：license=Apache-2.0，archived=False，pushed_at=2024-08-14T19:28:19Z，API 核验可用=True
- [meriyah/meriyah](https://github.com/meriyah/meriyah)：license=ISC，archived=False，pushed_at=2026-12-30T10:57:08Z，API 核验可用=True
- [micromatch/to-regex-range](https://github.com/micromatch/to-regex-range)：license=MIT，archived=False，pushed_at=2024-08-01T09:45:24Z，API 核验可用=True
- [mikematic/delicious-parser](https://github.com/mikematic/delicious-parser)：license=Apache-2.0，archived=False，pushed_at=2021-10-28T23:59:42Z，API 核验可用=False
- [ml-rust/regexr](https://github.com/ml-rust/regexr)：license=Apache-2.0，archived=False，pushed_at=2026-12-27T19:56:06Z，API 核验可用=True
- `mobi2epub/mobi2epub`：**GitHub API 返回 404（不存在）**
- [mricardo888/ImageConvert](https://github.com/mricardo888/ImageConvert)：license=MIT，archived=False，pushed_at=2026-12-25T22:16:08Z，API 核验可用=True
- [Nautomation-Prime/Cisco-Discovery-Audit](https://github.com/Nautomation-Prime/Cisco-Discovery-Audit)：license=Apache-2.0，archived=False，pushed_at=2026-11-15T12:03:58Z，API 核验可用=True
- [nitaiaharoni1/anonymize-nlp](https://github.com/nitaiaharoni1/anonymize-nlp)：license=MIT，archived=False，pushed_at=2026-08-12T13:23:34Z，API 核验可用=True
- [nodeca/probe-image-size](https://github.com/nodeca/probe-image-size)：license=MIT，archived=False，pushed_at=2026-12-29T23:29:21Z，API 核验可用=True
- [pdsanchez/bmparser](https://github.com/pdsanchez/bmparser)：license=MIT，archived=False，pushed_at=2015-02-13T11:24:37Z，API 核验可用=False
- [pillarjs/path-to-regexp](https://github.com/pillarjs/path-to-regexp)：license=MIT，archived=False，pushed_at=2026-12-14T18:39:09Z，API 核验可用=True
- [radam9/bookmarks-converter](https://github.com/radam9/bookmarks-converter)：license=MIT，archived=False，pushed_at=2026-02-16T16:47:22Z，API 核验可用=True
- [rangerscience/maptionary](https://github.com/rangerscience/maptionary)：license=MIT，archived=False，pushed_at=2017-09-13T06:44:27Z，API 核验可用=False
- [robertdavidgraham/masscan](https://github.com/robertdavidgraham/masscan)：license=AGPL-3.0，archived=False，pushed_at=2026-10-05T19:51:27Z，API 核验可用=True
- [robinst/git-merge-repos](https://github.com/robinst/git-merge-repos)：license=Apache-2.0，archived=False，pushed_at=2023-06-16T11:04:41Z，API 核验可用=False
- [saschiwy/HeicConverter](https://github.com/saschiwy/HeicConverter)：license=MIT，archived=False，pushed_at=2026-10-30T10:05:03Z，API 核验可用=True
- [seehiong/text-forge](https://github.com/seehiong/text-forge)：license=MIT，archived=False，pushed_at=2026-09-19T05:47:58Z，API 核验可用=True
- [Shywim/github-repo-size](https://github.com/Shywim/github-repo-size)：license=MIT，archived=False，pushed_at=2024-07-16T21:23:57Z，API 核验可用=True
- [sindresorhus/escape-string-regexp](https://github.com/sindresorhus/escape-string-regexp)：license=MIT，archived=False，pushed_at=2026-09-18T19:05:32Z，API 核验可用=True
- [snd/url-pattern](https://github.com/snd/url-pattern)：license=MIT，archived=False，pushed_at=2020-08-06T08:43:14Z，API 核验可用=False
- [sosafe-einar-olafsson/extract-jira-tickets](https://github.com/sosafe-einar-olafsson/extract-jira-tickets)：license=GPL-3.0，archived=False，pushed_at=2024-11-15T09:50:55Z，API 核验可用=True
- [tanaikech/Creating-PNG-Image-with-Alpha-Channel-using-Google-Apps-Script](https://github.com/tanaikech/Creating-PNG-Image-with-Alpha-Channel-using-Google-Apps-Script)：license=MIT，archived=False，pushed_at=2021-04-19T06:39:51Z，API 核验可用=False
- [The-Swarm-Corporation/AgentParse](https://github.com/The-Swarm-Corporation/AgentParse)：license=MIT，archived=False，pushed_at=2025-10-13T04:15:28Z，API 核验可用=True
- [TheCodeTraveler/GitTrends](https://github.com/TheCodeTraveler/GitTrends)：license=MIT，archived=False，pushed_at=2026-12-30T01:25:16Z，API 核验可用=True
- [twopluszero/next-images](https://github.com/twopluszero/next-images)：license=MIT，archived=False，pushed_at=2026-02-21T16:40:01Z，API 核验可用=True
- [unreal79/Chromakey-video-to-image](https://github.com/unreal79/Chromakey-video-to-image)：license=MIT，archived=False，pushed_at=2026-05-21T03:56:44Z，API 核验可用=True
- [veo/vscan](https://github.com/veo/vscan)：license=BSD-3-Clause，archived=False，pushed_at=2023-10-10T09:44:49Z，API 核验可用=False
- [wnameless/json-flattener](https://github.com/wnameless/json-flattener)：license=Apache-2.0，archived=False，pushed_at=2026-12-27T15:20:11Z，API 核验可用=True
- [xthexder/wide-github](https://github.com/xthexder/wide-github)：license=MIT，archived=False，pushed_at=2026-12-06T06:54:15Z，API 核验可用=True
- [zhiyangyou/PNG2Polygon](https://github.com/zhiyangyou/PNG2Polygon)：license=MIT，archived=False，pushed_at=2026-08-08T15:06:14Z，API 核验可用=True
