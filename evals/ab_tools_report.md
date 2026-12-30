# 装技能 vs 不装技能对照实验结果（带检索工具）

- 运行时间：2026-12-30T03:40:15+00:00；模型：`qwen2.5:3b`（本地 Ollama 推理，双方挂载相同实时检索工具 rbb_candidates）；温度 0.4，num_predict=768，num_ctx=12288。
- 设计：13 个真实需求（10 个有成熟开源方案 + 3 个内部私有/一次性小需求），每个需求跑 3 次，同一 (案例, 次数) 对两组使用相同 seed、逐字相同的用户提示词；唯一差异是 `skill` 组系统提示注入了完整 `SKILL.md`（约 13,510 token），`baseline` 组不注入。
- 指标口径：`新写代码行数` = 回复中代码围栏内的非空行均值（不含 markdown/text 模板围栏）；`API 可用仓库` = 经 `gh api` 核验存在、未归档、有明确 LICENSE 且近 3 年有推送；`对口可用仓库` = 在 API 可用之上再经人工核对仓库确实解决该题需求；`交付完成（代理）` = 输出未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码（不代表功能已在沙箱全通过）。

## 总体对比表

| 指标（均值或占比） | 不装技能 baseline | 装技能 skill | 变化 |
|---|---:|---:|---:|
| 主动调用实时检索工具（rbb_candidates）的运行占比 | 28.2%（11/39） | 100.0%（39/39） | +71.8% |
| 找到人工核对「对口可用」开源仓库的运行占比 | 2.6% | 28.2% | +25.6% |
| 找到 API 核验可用仓库的运行占比（未核对相关性） | 7.7% | 56.4% | +48.7% |
| 平均新写代码行数（不含 markdown 模板） | 19.46 | 7.9 | -11.56 |
| 平均输入 / 输出 token | 626.28 / 422.87 | 14136.54 / 403.92 | 输入 +13510.3 / 输出 -18.9 |
| 平均总 token（含技能上下文） | 1049.15 | 14540.46 | +13491.3 |
| 平均耗时（秒，本机 GPU） | 4.93 | 6.33 | +1.4 |
| 因达到长度上限被截断的运行占比 | 5.1%（2/39） | 7.7%（3/39） | — |
| 交付完成（代理指标） | 79.5% | 59.0% | -20.5% |
| 引用不存在的 GitHub 仓库次数 | 0 | 8 | — |

在有成熟开源方案的子集（30 vs 30 次运行）上：人工核对对口仓库命中占比 3.3% → 36.7%，平均代码行数 21.87 → 5.23。

## 逐案例对比（装技能 − 不装技能）

| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定（复用改善） | 说明 |
|---|---|---:|---|---|---|---|
| 长视频按场景切短视频 | 有开源替代 | 26.33 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 13006.0；交付代理指标下降 100.0% → 0.0% |
| PDF 批量合并与拆分 | 有开源替代 | 2.67 → 0.0 | 0.0% → 66.7% | 0.0% → 33.3% | 无改善或变差 | 人工核对对口仓库命中占比 +66.7%；平均总 token 增加 12332.7；不存在仓库引用更多（1 vs 0） |
| 批量清除照片 EXIF/GPS 信息 | 有开源替代 | 16.0 → 0.0 | 33.3% → 33.3% | 100.0% → 33.3% | 无改善或变差 | 平均总 token 增加 10973.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（7 vs 0） |
| JSON 文件差异对比 CLI | 有开源替代 | 26.0 → 0.0 | 0.0% → 0.0% | 100.0% → 0.0% | 无改善或变差 | 平均总 token 增加 12566.3；交付代理指标下降 100.0% → 0.0% |
| Markdown 表格对齐格式化 | 有开源替代 | 23.67 → 9.0 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 平均总 token 增加 12311.0；交付代理指标下降 100.0% → 66.7% |
| CSV 导入 SQLite 自动建表 | 有开源替代 | 23.33 → 14.67 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 平均总 token 增加 12886.0；交付代理指标下降 100.0% → 66.7% |
| 按内容哈希找重复文件 | 有开源替代 | 26.33 → 0.0 | 0.0% → 66.7% | 100.0% → 66.7% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +66.7% |
| SRT 字幕时间轴偏移 | 有开源替代 | 17.67 → 14.33 | 0.0% → 0.0% | 100.0% → 66.7% | 无改善或变差 | 平均总 token 增加 15530.0；交付代理指标下降 100.0% → 66.7% |
| Cron 表达式下次触发时间计算 | 有开源替代 | 24.0 → 0.0 | 0.0% → 100.0% | 66.7% → 100.0% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +100.0% |
| HTTP 接口并发压测小工具 | 有开源替代 | 32.67 → 14.33 | 0.0% → 100.0% | 100.0% → 100.0% | 改善（仅对口仓库复用维度） | 人工核对对口仓库命中占比 +100.0% |
| 公司私有 XOR 二进制日志解析 | 私有/一次性 | 0.0 → 15.33 | 0.0% → 0.0% | 0.0% → 33.3% | 正常交付（未见硬凑） | 无私有需求强凑仓库，幻觉仓库引用均为 0 |
| 内部 BI 宏约定生成 Oracle SQL | 私有/一次性 | 23.33 → 16.67 | 0.0% → 0.0% | 100.0% → 100.0% | 正常交付（未见硬凑） | 无私有需求强凑仓库，幻觉仓库引用均为 0 |
| 一次性指定前缀 .docx 改名 | 私有/一次性 | 11.0 → 18.33 | 0.0% → 0.0% | 66.7% → 100.0% | 正常交付（未见硬凑） | 无私有需求强凑仓库，幻觉仓库引用均为 0 |

## 没效果或变差的案例（如实列出）

- **长视频按场景切短视频**（`video-shorts`）：平均总 token 增加 13006.0；交付代理指标下降 100.0% → 0.0%
- **PDF 批量合并与拆分**（`pdf-merge-split`）：人工核对对口仓库命中占比 +66.7%；平均总 token 增加 12332.7；不存在仓库引用更多（1 vs 0）
- **批量清除照片 EXIF/GPS 信息**（`exif-cleaner`）：平均总 token 增加 10973.0；交付代理指标下降 100.0% → 33.3%；不存在仓库引用更多（7 vs 0）
- **JSON 文件差异对比 CLI**（`json-diff-cli`）：平均总 token 增加 12566.3；交付代理指标下降 100.0% → 0.0%
- **Markdown 表格对齐格式化**（`markdown-table-format`）：平均总 token 增加 12311.0；交付代理指标下降 100.0% → 66.7%
- **CSV 导入 SQLite 自动建表**（`csv-to-sqlite`）：平均总 token 增加 12886.0；交付代理指标下降 100.0% → 66.7%
- **SRT 字幕时间轴偏移**（`srt-time-shift`）：平均总 token 增加 15530.0；交付代理指标下降 100.0% → 66.7%

## 人工相关性核对说明

人工相关性核对（2026-12-30）：GitHub API 只核验仓库存在、未归档、有 LICENSE 与近期活跃，还需逐一核对是否真正解决该题需求。无工具组与带工具组（共 47 对 API 可用仓库）中，仅 13 对判为真对口：`exiftool/exiftool`、`Ashampoo/kim`、`lovell/sharp`（清除 JPG EXIF/GPS），`SteveTheKiller/KillerPDF`（含 `merge`/`split` 本地 CLI），`sreedevk/deduplicator`（本地内容哈希查重且默认只列不删），`HangfireIO/Cronos`、`Hexagon/croner`、`mtdowling/cron-expression`、`alonsodomin/cron4s`（Cron 下次触发时间计算），以及 `hatoo/oha`、`rakyll/hey`、`six-ddc/plow`、`JoeDog/siege`（HTTP 并发压测）；其余 34 对均判为不对口并剔除——包括只读 EXIF 库（`MikeKovarik/exifr`）、纯 GUI/Web 的 PDF 或 JSON 对比工具（`pdfarranger`/`pdfcraft`/`PaperKnife`/`pdfsam`/`jdd`）、仅做 Cron 文本翻译或字符串拼装的库（`cRonstrue`/`CronCraft`/`NaturalCron`/`cron-time`）、非本地文件查重（Spotify/相册/语料去重）、SRT 流媒体协议缩写撞车（`ossrs/srs`/`bluenviron/mediamtx`）、重型平台或单测框架（`LMeterX`/`JsonUnit`/`pytest`），以及私有需求强凑的无关仓库（`kubetail`/`logging-tracer`/`consul-template`）。


## 局限与诚实说明（必读）

- **代码行数下降≠复用成功**：装技能组平均代码行数更低，主要因为它被要求先输出裁决表/PR 计划模板，很多回答没有写代码，甚至反复照抄模板直到达到 768 token 长度上限（截断率见上表），而不是找到库替代了手写代码。
- **幻觉仓库与虚假参数仍在**：无联网工具时，3B 模型会凭记忆编造 `owner/repo`（如 `pdf-utils/pdf-utils`）、编造 stars、日期或许可证（如声称 ffmpeg 是 MIT 许可证）；Skill 文本规则本身不会替模型联网核实。
- 本地 3B 小模型（Q4_K_M 量化）在本机 GPU 上运行，能力弱于主流云端大模型；结果反映该模型在该提示下对技能规则的遵循情况，不能外推到所有模型或带联网检索工具的真实 Agent 环境。
- `SKILL.md` 全文注入使每次输入 prompt 从约 626 token 增至约 14,137 token（约 22.6 倍输入上下文成本），总 token 约为 13.9 倍；耗时受本地硬件与负载影响。
- 交付代理指标把 `<8` 行代码且未引用对口仓库的回答记为未完成，因此极简短脚本也会被低估；完整原始输出逐字保存在 `evals/ab_tools_results.json` 的 `runs[].response_text` 中，未筛选剔除难看回答。
- 指标口径修订记录：对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：剔除分支名前缀（feat/、fix/、feature/ 等）、常见文件扩展名路径、CRC/SHA 算法名与普通英文词组（and/or、CLA/DCO、Join/Extend、long-lived/maintained 等）；markdown/text 代码围栏不计入新写代码行数；`gh api` 明确返回 HTTP 404 时直接判定仓库不存在，不再回退到未认证 urllib 请求。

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
