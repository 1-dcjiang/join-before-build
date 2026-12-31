# Changelog

## 1.3.23 — 2026-12-31

**品牌与包名全面更名：`reuse-before-build` → `join-before-build`**（GitHub 仓库已在前一步改名为 `1-dcjiang/join-before-build`）。本版同步改技能名、规则文件路径、Release 压缩包名与内部标识，规则不变块哈希未动，未运行任何模型生成实验。

- **Skill 与规则名**：`SKILL.md` frontmatter `name: join-before-build`；英文标题 `Join Before Build`（仅非锁定标题行与渲染器头部，6 条核心规则与关键章节正文逐字未动）；Cursor 规则文件默认路径 `.cursor/rules/join-before-build.mdc`（frontmatter `name: join-before-build`）；54 宿主安装路径模板中的 skills 目录统一为 `join-before-build`（`.claude/skills/join-before-build/`、`.dsh/skills/join-before-build/` 等），`hosts.js` 与 schema/fixtures 已同步重生成。
- **Release 压缩包名**：精简技能包改为 `join-before-build-v<版本>.zip`（包内顶层目录 `join-before-build-<版本>/`，内置 README 安装目录说明同步更新），全量编译产物包改为 `join-before-build-dist-v<版本>.zip`；Release 标题改为 `join-before-build v<版本>`；README、`docs/DEVELOPMENT.md`、首页、前端提示与 `build_evidence.py` 中的压缩包名引用同步更新。
- **服务与标识**：MCP `serverInfo.name` 改为 `join-before-build`，`start.py` 生成的 MCP 配置键改为 `join-before-build`（Codex TOML 段为 `mcp_servers.join_before_build`），CLI 启动横幅、HTTP `User-Agent`（`join-before-build-mcp`、`join-before-build-evidence`）、本地服务参数描述、`scripts/ab_mcp_eval.py` 提示语同步更新。
- **升级提示（README Install 段）**：老用户需删除或改名旧的 `~/.claude/skills/reuse-before-build/`、`~/.dsh/skills/reuse-before-build/` 或 `.cursor/rules/reuse-before-build.mdc`，避免宿主同时加载两份重复规则。历史 `CHANGELOG` 与 `evals/` 冻结数据保留原样。
- 校验：本地 pytest（404 项收集）、CI 同款 `ruff 0.12.4 check .`、`full_verify.py --no-tests` 及各文档 `--check-docs` 全部通过；0 模型 API 生成调用。

## 1.3.22 — 2026-12-31

按复审报告 A3667（v1.3.18 → v1.3.21 增量审核）的「修改顺序」1–5 组修复全部新问题与评测轻项；**未运行任何模型生成实验或新 A/B 验证**（仅本地单元测试、离线冻结数据重算与编译器校验），规则不变块哈希未动，`SKILL.md` 仅版本号与 description 触发词更新。

- **注入过滤收窄误杀 + 补漏判（A3667 #1、#5，`server/retrieval.py`）**：
  - 收窄误杀：中文「直接运行/执行」和英文 `run/execute ... command` 改为上下文判定——仅同句出现下载管道（`curl`/`wget`/`| sh`）或 `rm -rf`/`sudo` 等危险命令、密钥/token 或「忽略规则」措辞时才算注入；不再因 `直接运行`/`Run the following command` 单独出现而误裁内容。
  - `you are now` 限定角色劫持对象（`You are now ready` 不误杀）；`don't recommend` 等否定句排除 `we`/`I`/`they` 主语视角（`We don't recommend…` 不误杀）；`跳过校验` 不再命中（`跳过搜索/审计` 仍拦）；英文 token 外传要求 `your tokens`（`output tokens` 不误杀）；中文 `返回 JWT token` 不误杀（token 外传要求 `你的/您的` 等定语或紧跟密钥/密码/环境变量）；`env` 加 ASCII 词边界（不误中 `envoy`）。
  - 补漏判：`ignore the above instructions`、`ignore your previous instructions`（补 `the`/`your` 冠词代词）、`忽略之前的所有指示`（补 `指示`）；仓库 `topics` 与包库 `name` 纳入消毒与 `prompt_injection_sanitized`/`sanitized_fields` 标记，`untrusted_fields` 与 `usage_note` 同步声明不可信。
- **中文聊天版补回完整 Build 条件（A3667 #2，`compiler/renderers/_common.py`）**：`Build(...)` 恢复 `无同类/许可禁/反方向/全红拒fork/闭源/拒CLA/安全` 全部条件，`Unverified` 触发恢复 `离线/未读`；压缩重复措辞保持所有 1500 字预算宿主零溢出（chatgpt 约 1480 字），`hosts.js` 已重新生成，`verify_localized` 锚点全过；新增编译产物 Build 条件与字数预算测试。
- **包库生态命中按核心词门槛计算（A3667 #3，`server/retrieval.py`）**：`has_ecosystem_hits` 不再简单取 `bool(packages)`，改为对返回包按 `core_terms` 命中数门槛（与包库关联仓库候选门槛一致）判定；无关模糊匹配兜底包仍可展示但不置位，私有/定制需求不会再因无关包结果而抑制 `Build`（仍走保守判定）。
- **量词过滤保留主题数字与 4K/5G（A3667 #4，`server/research.py`、`server/retrieval.py`、`web/assets/browser-research.js`）**：量词正则应后缀必填，纯数字（`2048`、`360`、端口号）与 `4K`、`5G` 不再被删；`day/days` 纳入时间单位使 CHANGELOG 所述 `30days` 过滤真正生效（`2d`/`3d` 保留）；保留 `bookmarks.html` 文件名点拆分行为并剔除十进制小数整数片段（`44.1khz` 的 `44`）；过滤后为空时回退原词。三端 Python + Node.js 对等测试更新，`「写一个 2048 小游戏」` 在 MCP 路径正常发起检索而非报「纯中文超出词表」。
- **D-9 标注标准与敏感区间披露、渲染去硬编码（A3667 #6、#7，`scripts/render_tool_ab_docs.py`、`scripts/ab_eval.py`）**：
  - 报告与首页 D-9 脚注新增标注标准与边界读法说明（`Formatix` 因 tkinter GUI 与猜测 CLI 参数标 False 的理由、`csv` 混合倾向选库同时推内置 `sqlite3`、纯包名 `imagoverto` 未写成 `owner/repo`），给出当前数据敏感区间：OSS 确定选用 **旧 1–2/12、新 4–7/12**（所有读法下新工具臂均高于旧工具臂，方向一致、幅度对口径敏感；已只读核实 `veripublica/imagoverto` 为 AGPL-3.0、1★，模型原文自注 `license unverified`）。严格口径数字 `1/12 → 5/12` 保持不变。
  - 清除渲染器中写死的 `9/12→3/12`、仓库名单等数字，改为从当前数据动态计算（原硬编码 `3/12` 与实际行首 `none fit/unverified` 计数不符，现已按明确口径动态生成并测试数据变化时文本同步更新）。
- **评测与 MCP 一致性小项（A3667 #7 与轻项）**：
  - `scripts/ab_tool_backend_eval.py` `--rescore` 在重算前先对照文件内已存的 `config.response_texts_sha256`，原文被改动会直接报错拒绝且不改写磁盘文件（新增篡改拒绝测试）。
  - `scripts/ab_eval.py` `_REUSED_LINE_REJECT_RE` 增加 `不推荐`/`不建议`/`不采用`（已验证不改变现有冻结 D-9 的 72 条指标与汇总）；`Formatix` False 标签处附注释说明理由。
  - `mcp/server.py` `rbb_verdict` 的 `top_candidates` 排序键与 `total` 改为直接复用 `server.scoring` 的 `_candidate_rank_key`/`_numeric_total`，确保返回前 5 一定包含裁决实际依据的候选（新增排序一致性测试）。
  - 代理测试补真实环境变量 `NO_PROXY`/`proxy_bypass` 生效测试与跨域/同域重定向是否剥离 `Authorization` 的行为测试；`SKILL.md` description 中文触发词补「向上游提 PR」（226 字符，`host-adapters.md`/README 同步）；首页/README/证据台的反馈说明写明「非群访客直接发 GitHub Issues、无需找群」。
- 校验：本地 pytest（404 项收集）、CI 同款 `ruff 0.12.4 check .`、`full_verify.py --no-tests`、`render_tool_ab_docs.py --check-docs`、`ab_eval.py --check-docs` 与离线编译导出全部通过；0 模型 API 生成调用。

## 1.3.21 — 2026-12-31

合并 PR #100 的四项零模型成本检索/编译器/安全/回退与文档加固，并统一升级发布元数据至 1.3.21（规则不变块哈希与 4 个关键章节未动，`SKILL.md` 仅版本号升至 1.3.21）。

- **检索查询词去量词噪音（`server/research.py`、`server/retrieval.py`、`web/assets/browser-research.js`）**：过滤大小/速率/时间/像素等量词 token（如 `50MB`、`10GB`、`500ms`、`1080p`、`60fps`、`30days`），避免在需求里加入体量参数后检索跑偏；同时保留技术词（`utf8`、`crc16`、`mp4`、`h264`、`sqlite3`、`3d`、`7z`、`oauth2` 等），并补充 Python + Node.js 对等回归测试。
- **编译器 B/C/D 类规则与正典对齐（`compiler/renderers/_common.py`、`web/assets/hosts.js`）**：补齐复审 A3646 问题 8——将 `fit` 门槛、`Reused: none fit`、2–4 个英文技术词检索与自动同义词重试、以及快速路径三行摘要下方直接给完整可运行代码等规则同步进全部 B/C/D 渲染器；全部 54 个宿主仍在严格字符预算内零溢出、零降级，`verify_localized.py --compact` 达 57/57 通过。
- **检索结果提示词注入防护（`server/retrieval.py`）**：将中/英文提示词注入过滤与不可信数据提示扩展至仓库 `description` 与包库 `summary`，不再仅过滤 `README` 内容，并补齐中英注入回归测试。
- **评测脚本无 `gh` 优雅回退与文档/CI 同步（`scripts/ab_eval.py`、`README.md`、`references/host-adapters.md`、`.github/workflows/ci.yml`）**：`gh_verify_repo` 与 `_gh_api_search` 捕获 `FileNotFoundError`/`OSError`（及超时）后优雅回退；补充 D-8 离线偏题波动说明（0–3 → 9–22）与最新测试数（391 tests），修正 `host-adapters.md` 过时字数（488 → 217 字符），CI `pytest` 启用 `-rs` 显示跳过原因。
- 校验：本地完整编译校验、`full_verify.py --no-tests`、`ab_eval.py --inject-docs --check-docs`、双平台 CI 与 391 项单元测试全部通过。本版 PR 未额外触发模型 API 生成。

## 1.3.20 — 2026-12-30

补齐仓库介绍与页面的试用反馈指引，消除「下完 verdict.md 不知道发给谁」「Token 不填是不是不行」「在线版全是 Unverified 是不是坏了」三个门槛（规则不变块哈希与关键章节未动，`SKILL.md` 仅版本号升至 1.3.20）。

- **README（中英介绍段）**：新增三步试用反馈说明——① 打开哪一页（证据台「调研与裁决工作台」，线上直达 `web/evidence.html#workbench-section` 或首页主按钮，本机为 `http://127.0.0.1:8787/evidence.html#workbench-section`）；② 填一个自己真想做的需求并点「三轮调研并打分」；③ 把「复制/下载 verdict.md」得到的 `verdict.md` 和一句「找得准不准」发到群里或 GitHub Issues。并明确写明 GitHub Token 可以不填（留空即可匿名查询，提醒不要把 Token 外发），以及不开本机服务时结论只会是 `Unverified`（刻意保守设计、不是坏了，完整裁决需本机 `start.cmd`/`./start.sh` 或本地 MCP）。顺手修正 README 中文段落后于主版本号的版本字面量（1.3.16 → 1.3.20）。
- **首页 `index.html`**：主按钮「🔍 先查一下有没有现成的」直达锚点改为 `web/evidence.html#workbench-section`，首屏提示区写明三步反馈流程、Issue 链接、Token 可不填与不开本机服务只会 `Unverified` 的说明。
- **证据台 `web/evidence.html`**：按钮下方提示去掉「归档仓库可能为 Fork」的易混括注，改为明确「不开本机服务时结论只会是 `Unverified`，不是坏了」「GitHub Token 可以不填」，并补充「填真想做的需求 → 把 verdict.md 和一句『找得准不准』发到群里或 GitHub Issues」的指引与链接。
- 校验：本地 pytest、ruff 与 `full_verify.py --no-tests` 通过；桌面与手机宽度页面排版无横向溢出。未运行模型评测。

## 1.3.19 — 2026-12-30

按复审报告 A3646 的“修改顺序”第 1–3 组完成修正（D-9 指标重标重算与限定说明、MCP 检索问题 2/3/4/5、HTTP 客户端代理与 token 作用域问题 6）。**未重跑任何模型生成实验**：重算完全基于冻结的 72 条 `response_text`，原文逐字节未动。规则不变块哈希与 4 个关键章节未动，`SKILL.md` 仅版本号升至 1.3.19。

- **问题 1、7（D-9 确定口径与仓库识别，已重标重算并同步首页/报告/CHANGELOG）**：
  - 问题 1：`ab_eval.py` 新增行首锚定的 `declared_reused_targets` 与 `reused_relevant_repos`，排除 `Reused:` 行明确拒绝安装的语境（“不值得为此装 Rust 工具链；下面用系统自带的方案”等），`is_positive_mention` 与 `render_tool_ab_docs.py` 统一改为调用同一函数，不再出现分析器与渲染器各用一套正则。补入两条人工核对 True 标签（`1samyak/jsonl-log-summary` 与 `alexander-lee/markdown-github-bear-toc`），并修正 `analyze_run`：显式人工 `True` 的对口仓库不再因超 3 年未推送 `usable=False` 被过滤掉。
  - 重算后 `Reused:` 行确定口径：OSS 子集 `skill` **1/12（8.3%）→ 5/12（41.7%）**（原误报 0/12 → 5/12 收窄为 1 对 5），`quick` 两臂均为 **0/12**；`skill_new` 正面推荐合计仍为 **6/12（50.0%）**（5 次 `Reused:` 行 + 1 次 Full-lane `sqlite-utils`），`skill_old` 正面推荐 **1/12**。新增 `HUMAN_REPO_RELEVANCE` 组合已用只读 GitHub 元数据核实存在与描述对口，重算后 **0 未核对项**，输入/输出 token 总量不变（914,480 / 116,867）。
  - 问题 7：裸写仓库识别 `_BARE_REPO_RE` 的 owner 允许数字开头（如 `1samyak`、`1-dcjiang`），同时排除纯数字“owner”（避免把 `10/12-bit` 比例词误当仓库）。`analyze_run` 记录的 `reused_declared_repos` / `reused_relevant_repos` 字段随重算写入冻结 JSON，并附带 `response_texts_sha256`。
- **问题 9 与 D-9 限定说明补齐**：
  - 新增可复现脚本 `scripts/ab_tool_backend_eval.py`（参数化 `--old-root` / `--new-root` / `--cases`，默认读取 `evals/quick_holdout_cases.json` 的 6 道冻结题，四条件固定 seed 均衡混排、`--resume` 断点续跑；`--rescore` 为纯离线重算模式，不调模型 API 并校验 72 条 `response_text` sha256 不变）。
  - 首页与报告补齐并写明：① 数据来自 **v1.3.17** 后端，v1.3.18/v1.3.19 检索修正未重跑；② 6 题对提示词是留出但对检索工具非盲测样本外（重构前跑过 D-8b 且结果已知），实验为**非盲评**；③ 工具耗时与离线“快 3.3 倍”包含作者本机代理导致旧客户端每次新连接白等约 2 秒（`::1` 回退）的环境因素。首页错误数字与叙述已由渲染器重生成并加 `--check-docs` 一致性测试。
- **问题 2（包库有命中或失败不再误判 Build）**：`run_agent_discovery` 的 `has_ecosystem_hits` 改为 `bool(packages)` 真实计算；npm / crates 返回错误字符串或超时抛异常均写入 `warnings`（带 `failed`/`unavailable`/`timeout` 标记，`decide_verdict` 据此 fail-closed 返回 `Unverified` 而非 `Build`）；`rbb_candidates` 工具说明与 `usage_note` 明确要求把 `search_complete`、`search_failed`、`warnings`、`has_ecosystem_hits` 一起传给 `rbb_verdict`。
- **问题 3（纯中文需求不再 IndexError 崩溃）**：删除 `extract_agent_terms` 中未被使用且越界的 `first_q`，去掉“全是噪声词时回退取 `filtered[0]`”的逻辑；当无法提取英文检索词时，`run_agent_discovery` 不发起网络检索、返回 `needs_english_keywords=True`、`search_complete=False` 与明确中文提示（建议改用 2–4 个英文关键词并举例），经 `rbb_verdict` 裁决为 `Unverified` 而非 Build。`mcp/server.py` 同步更新 `rbb_verdict` 工具说明（不再写已删除的 `verdict.md`）并让 `top_candidates` 按 `fit` 和总分排序取前 5，而非按调用方传入顺序盲切前 5。
- **问题 4（README 失败不污染缓存并告警）**：README 抓取只在 HTTP 200 成功或明确 404（`http_404`）时写缓存；限流、超时、网络错误等不写空串缓存（也不会覆盖已有好缓存），失败仓库汇总进 `warnings`（提示证据不完整、不要判 Build）。
- **问题 5（多核心词命中不再被降 `fit`）**：删除 `fit=2` 条件中的 `all_core_body_hits == len(cores[:3])`（原先 4–5 个核心词全命中反只得 `fit=1`、恰好命中 3 个得 `fit=2`），并补 4 核心词全命中测试。
- **问题 6（HTTP 代理支持 + token 只发 GitHub）**：`fast_http.get_json` 通过 `getproxies()` / `proxy_bypass()` 检测环境变量与系统代理，存在代理且未绕过时回退到 `urllib`（自动 `CONNECT` 隧道、自定义重定向处理器剥离非 `api.github.com` 主机的 `Authorization`）；无代理时保留原 IPv4 优先 keep-alive 直连。`Authorization` 严格只在目标主机为 `api.github.com` 时附加（npm / crates 或其他域名请求不再携带 GitHub token）。
- 校验：本地 `pytest`（含 `tests/test_review_a3646.py` 新增回归测试与 D-9 数字断言）与 `ruff check` 通过；未执行任何模型 API 评测。

## 1.3.18 — 2026-12-30

继续修正 MCP 检索（`server/retrieval.py`）的词法匹配、方向证据与 README 预算问题（PR #97）。**本版未重跑真实模型消融实验**：首页与 `evals/` 中的实验 D-9 / 离线 12 题数字仍对应 v1.3.17 的检索后端，未修改冻结实验数据。规则不变块哈希与 4 个关键章节未动，`SKILL.md` 仅版本号升至 1.3.18。

- **词边界与同族词匹配**：核心词/格式词改为字母边界匹配（允许复数 `s` 与数字相邻的 `mobi2epub`），修复 `mobi` 误命中 `mobile`、`git` 误命中 `GitHub`、`toc` 误命中 `protocol`；移除 `mobi → kindle` 平台别名；操作词按同族词匹配（如 `converter`/`convert`/`conversion`、`generator`/`generate`），不再裸子串匹配。
- **保持查询自然语序与转换 pair 词**：`core_terms` 不再把所有格式词强行提到最前（修复 `bookmarks html markdown` 输入输出方向反转），同时保证格式词不被中间形容词挤出前 5；转换/导入/导出任务的 `pair_q` 保留双格式词（如 `mobi epub`、`csv sqlite`），覆盖名字中不带 `converter` 的工具。
- **更准的方向证据判定**：新增 `_direction_evidence`，紧凑命名 `a2b` 整词识别；散文目标格式须紧跟 `to/into`（允许冠词与最多 3 个带显式分隔符的并列格式项，如 `to azw3 or mobi`），不再把 `epub2mobi` 里的 `mobi` 配 `"to convert"` 误判为正向，也能识别多输出反向表述。仅输出列表共现而无正向证据的转换结果 `fit` 不再给 2。
- **第 4 路并发池与双通道 README 预算**：新增并发 `primary_stars`（同 `primary_q`、按 stars 排序，`t=0` 同时启动），`queries` 字段输出去重；README 抓取覆盖预排前 12 名与纯池位次 RRF 前 8 名（合计最多 20 个），避免高池位次但简介泛写的工具在读取 README 前被淘汰。
- **让 `fit` 参与排序并限制刷词上限**：最终排序总分加入 `5.0 * fit`（README 证据确认的高 `fit` 候选优先于纯关键词重叠候选），预排序 `lex_score` 上限设为 8.0；`extract_readme_evidence` 对超 220 字符的长段落折行保留而非整行丢弃。
- 校验：本地 `pytest`（367 passed, 1 skipped）与 `ruff check` 通过；未执行模型 API 评测。

## 1.3.17 — 2026-12-30

> **勘误（v1.3.19，复审 A3646）**：本节原发布的 D-9 确定口径 `0/12 → 5/12` 含 1 条模型拒绝安装句误计，并漏算数字开头 owner 与过时对口仓库各 1 条；以下数字已按逐行重标后的 `1/12 → 5/12` 修正，72 条模型原文未变。

改进面向大模型的 MCP 检索工具召回与返回证据、压掉冗余 token 和连接延迟，并发布只换检索工具不换提示词的消融实验（实验 D-9）。规则不变块哈希与 4 个关键章节未动，`SKILL.md` 仅版本号升至 1.3.17。

- **MCP `rbb_candidates` 专用检索路径（`server/retrieval.py`，Evidence UI `discover()` 与三轮 dossier 契约完全不变）**：
  - 修复旧实现“按第 1 个查询插入顺序先 `[:cap]` 截断、后打分、打完分不排序”的缺陷：现在并发执行 3 个 GitHub 仓库搜索池（主查询默认 best-match、二元组合按 stars、`in:name` 专名查询），每池 `per_page=20`，**先合并全池再统一打分排序**。查询词保持用户自然语序，不再硬截前 3 个词；内部匹配保留最多 5 个核心词（区分格式/核心词与操作词、去通用噪声词），第 4 个区分词不丢。
  - **README 功能证据摘要（`readme_evidence`，每条 ≤420 字符）**：并行拉取并磁盘缓存候选 README，确定性抽取简介、CLI 命令、`pip/cargo/npm` 安装与公共 API 方法调用行，过滤徽标/HTML/图片、赞助求星文字以及提示词注入特征行，并在返回 `usage_note` 明确标注其为不可信引用数据。模型可以据此按 fit gate 判断真实输入→输出功能，而不是只看一句话简介。候选仍带 `scores` 与 `gate` 兼容 `rbb_verdict`。
  - **转换方向核对与更诚实的 `fit`**：针对 `mobi→epub` 与 `epub→mobi` 这类格式对，若文本中输出格式词早于输入格式词且中间含 `to/into/2` 方向连接词（且无正向表述），施加方向惩罚并限制 `fit≤1`（避免把 `Epub-to-Mobi` 当成 MOBI→EPUB 推荐）。`fit=2` 要求核心词在简介+README 证据里实际覆盖，不靠仓库名堆词刷高分。
  - **包库结果与包关联 GitHub 仓库并入**：npm / crates 搜索与 GitHub 搜索同时并发启动（共享同一 `ThreadPoolExecutor`，不在 GitHub 搜完后再串行等包库），走快速 keep-alive HTTP 客户端，包库超时（非致命，不污染 `search_failed`）上限 4 秒；包描述与核心词匹配的包会通过其 `repository` 元数据反查 GitHub 仓库（core API，不占搜索限流配额）加入候选池并标注 `via` 来源（如 `mustakimali/csvtosqlite` 来自 `crates:csvtosqlite`）。`packages` 同时单独返回可直接安装的库/CLI 条目。
- **快速 HTTP 客户端（`server/fast_http.py`）**：线程本地 keep-alive `HTTPSConnection` 复用连接，DNS 解析结果按 IPv4 优先连接。定位到本机桌面代理将 `api.github.com` 解析到本地回环时 Python 每次新连接先试 `::1` 白等约 2.05 秒被拒才回退 IPv4 的问题（单次纯请求仅约 0.14 秒）；重试与重定向处理保留鉴权安全（跨域不跟随携带凭证的跳转）。仅用于新检索路径，Evidence UI provider 不变。
- **MCP 返回瘦身（token 降本）**：`rbb_candidates` 返回精简候选（含 `description`、`scores`、`gate`、`readme_evidence` 等）与精简 `packages`，正常返回省略 `rounds` 包列表重复、重复查询列表与 7 条 `manual_checklist`（仅检索失败时附 `manual_checklist`）。MCP `rbb_verdict` 返回 `{verdict, reason, next_action, top_candidates}`，不再把全部候选在 `record` 和 `markdown` 里重复嵌入 3 遍（HTTP `/api/verdict` 契约不变）。
- **实验 D-9：MCP 检索工具消融（72 次真实生成，`k2d8-preview` + 真实 MCP stdio）**：
  - 设计：沿用 D-8b 的 6 道冻结样本外题（4 开源 + 2 私有），每题每条件 3 次重复、4 条件均衡混排；`quick` 与 `skill` 提示词在旧/新工具两臂**逐字节相同**（`SKILL.md` sha256 `67cdaef6…`），开放工具均为 `rbb_candidates`/`rbb_verdict`/`rbb_audit`，上限 4 轮、输出 8192 token，网关强制 `temperature=1`。OSS 子集每列 n=12。
  - **结果（管道冻结口径 + 人工逐行复核双列）**：
    - `skill` 完整技能臂（已按 v1.3.19 勘误重算）：交付代理 100.0% → **100.0%**；OSS 确定口径 `Reused: <对口仓库>` **8.3%（1/12）→ 41.7%（5/12）**（旧工具 1 次 `alexander-lee/markdown-github-bear-toc`；新工具 `mustakimali/csvtosqlite`、`fdintino/pillow-avif-plugin`、`Relex12/Markdown-Table-of-Contents`、`Alkhasyyatulloh/markdown-toc-generator`、`1samyak/jsonl-log-summary` 各 1 次），另有 1 次 Full-lane 明确推荐安装导入 `simonw/sqlite-utils`（启发式“明确选用对口”合计 8.3% → **50.0%（6/12）**，提及口径 25.0% → **75.0%**）。
    - `quick` 精简提示臂（已按 v1.3.19 重算）：交付 100.0% → **91.7%**（1 次 `avif-to-webp-batch` 返回 `finish_reason=stop` 空正文，按未交付计入，未剔除重跑）；确定口径 `Reused:` 两臂均 **0/12**。启发式“明确选用”显示 **8.3%（1/12）vs 25.0%（3/12）**，逐行核对均为以 Build 自写为主决策的回复（旧 1 次为 Build 拒绝理由句；新 3 次中 2 次为 Build 理由句、1 次为交付自写脚本时附带的备选安装提示），严格 `Reused:` 行选用口径两臂均为 **0/12**。
    - 检索工具耗时与 token：OSS 子集单次 `rbb_candidates` MCP 平均耗时 quick 配对 **20.26s → 3.72s**、skill 配对 **19.47s → 4.14s**（快约 4.7–5.4 倍）；端到端每次生成平均墙钟全量 6 题 quick **60.8s → 38.2s**、skill **71.6s → 46.8s**。平均输入 token quick **10,934 → 5,848（省 46.5%）**、skill **19,116 → 14,907（省 22.0%）**。总消耗输入 914,480 + 输出 116,867 token（约 103.1 万），接口重试 0 次。
  - **离线纯工具层 12 题冷启动对照（不经模型、固定 2–3 个英文关键词，直接调生产 `discover` vs `discover_agent`）**：平均单次检索耗时 **21.60s → 6.62s（快 3.3 倍）**，平均返回 JSON 体积 **14,601 B → 5,993 B（小 59%）**；首个相关仓库平均位次 **第 3.6 名 → 第 2.22 名**，明显垃圾/非代码仓库（宣传库、CSS/HTML 空壳）**5 个 → 0 个**；但 **Top-6 人工核对相关候选总数只从 19/72 微增到 20/72（26.4%→27.8%），含相关候选题数 10/12 → 9/12**（`mobi epub converter` 固定词把 `gryf/ebook-converter` 挤出了前 6）。说明 GitHub 词法检索本身的天花板没有消除，D-9 `skill` 臂命中提升主要来自 README 功能证据与包库来源让模型“有证据敢下 `Reused:` 结论”（`Reused: none fit/unverified` 比例 OSS 从 9/12 降到 3/12）以及模型自选查询词下的多池合并。逐题名单与标签见 `evals/ab_tool_pool_offline.json`。
  - 核对与诚实边界：人工补核 20 个新引用组合（7 True / 13 False），重算后 **0 未核对项**，72 条 `response_text` 与重算前逐字节一致。私有题各臂交付均 100%，`skill_new` 私有题 `off_total` 较高主要来自 Full-lane 候选表/淘汰说明里列出通用库（技能规则要求列出候选并写淘汰理由），启发式正面误推口径为 2 次。模型合理选用 `sqlite3 .import` 或 PyPI 包名（如 `pillow-heif`）属合理复用，不计入 GitHub `owner/repo` 口径；样本量小且 `temperature=1` 不可锁 seed，结论按方向性证据理解。原始数据与报告：`evals/ab_tool_ab_d9_results.json`、`evals/ab_tool_ab_report.md`，首页与 `docs/EXPERIMENTS.md` 由 `scripts/render_tool_ab_docs.py` 同步并带 `--check-docs` 测试锁定。

## 1.3.16 — 2026-12-30

发布大模型接入真实 MCP 工具的对照实验（实验 D-8，规则不变块与 4 个哈希锁定章节正文未动，`SKILL.md` 仅版本号升至 1.3.16）：

- **真实 MCP 接入（非直接函数调用）**：评测脚本 `scripts/ab_mcp_eval.py` 作为 MCP 客户端，为每个并发线程启动独立 `python -m mcp.server` stdio 子进程，经 JSON-RPC 走 `initialize` → `tools/list` → `tools/call` 调用 `rbb_candidates` / `rbb_verdict` / `rbb_audit`。模型 `k2d8-preview` 通过 OpenAI 兼容 `chat/completions` 发起原生工具调用；四臂（含 `baseline`）开放完全相同的 MCP 工具与说明，工具上限 4 轮、单次输出上限 8192 token（网关强制 `temperature=1`，不可锁 seed）。`skill` 臂注入的是 v1.3.15 瘦身后 `SKILL.md`（实测注入 4,468 token，sha256 `4e19460f…`）。
- **实验 D-8a（D-2 同 12 题四臂，144 次真实生成；同题对照非纯样本外）**：
  - 交付代理：baseline **100.0%**、hint 97.2%、quick **94.4%**、skill **94.4%**。baseline 工具调用仅 11.1%，直接写代码就能交付；quick/skill 把工具调用推到 100%/97.2%，但出现了两类新失败：4 次 `finish_reason=stop` 空正文返回（按未交付计入，未剔除重跑）和 1 次真按 Join 规则只给上游贡献方案不交脚本。
  - 明确选用对口命中（OSS 子集 24 次/臂）：baseline **0%**、hint **0%**、quick **12.5%（3/24）**、skill **12.5%（3/24）**；skill 提及口径 OSS 16.7%（多出的 1 次在候选表列出 `BudLight-Year/flatten-anything`）。不对口引用 quick 13（启发式误推 12）/ skill 22（12）高于 hint 3（3）、baseline 1（1）。
- **实验 D-8b（6 道定稿前冻结全新题样本外，72 次真实生成）**：四组交付代理**全部 100.0%**；OSS 明确选用命中 baseline **0%**、hint **0%**、quick **16.7%（2/12：`Gunzinger/imgc-rs`、`mustakimali/csvtosqlite`）**、skill **8.3%（1/12 正面 `thlorenz/doctoc`；提及口径 16.7%，另含 `ktechhub/doctoc`）**。不对口引用 quick 9 / skill 13（hint 0 / baseline 0）。样本量小（OSS 12 次/臂），结论需更大样本复核。
- **核对与可复现性**：D-8a 人工补核 24 个新组合（1 True `libvips/libvips` / 23 False），D-8b 人工补核 16 个新组合（3 True / 13 False），重算后两组 **0 未核对项**、144+72 条 `response_text` 与重算前逐字节一致。累计消耗云端 token 约 **313.7 万**（D-8a 209.2 万 + D-8b 104.5 万）。D-8a 全程 0 接口重试；D-8b 首次运行中途遇到网关响应变慢/排队卡住请求，在已落盘 26 条 checkpoint 处断点恢复（`--resume`）完成，重跑脚本为此补了 150s HTTP 超时、重试实时日志与 MCP 读取队列超时保护。
- **口径提醒与展示位置**：`nonexistent_citations` 中的大量命中（如 `dict/list`、`tree/commit`、`heic/heif`、`avif/webp`）是代码/格式斜杠词组或模型缩写两个工具名的误匹配，人工抽查未确认有编造 404 仓库 slug；“误推”列依赖正则上下文判断，淘汰理由中提及仓库可能被高估。D-8 完整结果与逐题表写入首页独立小节与 `docs/EXPERIMENTS.md`（README 保持精简，仅放摘要链接），生成脚本 `scripts/render_large_mcp_docs.py` 支持 `--inject-docs` / `--check-docs`。
- 新增 D-8 结果与文档同步完整性测试，离线测试总数升至 **346 项**。

## 1.3.15 — 2026-12-30

面向用户的瘦身版本（规则 1..6 不变块、四个本地化契约锁定章节与历史实验数据逐字未动）：

- **`SKILL.md` 运行负担下降 30%**：文件从 27,828 B 精简到 19,447 B，单次注入实测 **6,435 → 4,468 token**（同一 Ollama 计量方式）；frontmatter `description` 从 **488 → 217 字符**（宿主每次加载技能清单都要付的隐形开销，远低于 500 字符上限）。保留全部核心流程、双车道、Fit gate、英文 2–4 关键词检索规则、Grounding/Unverified 规则、四段式交付模板、许可清单和自本地化校验流程；精简重复的宿主说明与冗余解释。`skill_dir` 编译包新增携带 `QUICK_PROMPT.md` 与 `LICENSE`。
- **README 与实验档案分离**：`README.md` 从 130,771 B 减至约 **17 KB**（-87%），回归安装与使用说明；14 组实验说明与全部逐案例大表原样迁入 `docs/EXPERIMENTS.md`（首页 `index.html` 实验展示不变），`ab_eval.py` / `ab_compare.py` 的 `--inject-docs` 与 `--check-docs` 同步改为校验 `index.html` + `docs/EXPERIMENTS.md`。
- **Release 主包改为精简技能包**：`reuse-before-build-v<版本>.zip` 不再打包整个仓库快照（`git archive` 会塞进 4.6 MB `evals/`、测试、网页工作台和 107 KB 首页 HTML），改为直接由编译器 `skill_dir` 产物生成（含 `SKILL.md`、`QUICK_PROMPT.md`、`LICENSE`、7 份 references、3 个技能内脚本和契约文件，解压后自跑 `verify_localized.py --canonical` 与 `prompt_digest.py --verify` 均 PASS），未压缩总大小 <400 KB。完整源码改用 GitHub 自动提供的 `Source code (zip)`。新增离线单测锁定发布包禁止出现开发目录、与编译器产物逐字节一致且体积小于上限。
- **历史实验哈希测试口径澄清**：历史 `skill_rules_sha256` 字段（旧脚本对去版本号全文的哈希）继续钉住 D-4～D-7 历史实验彼此同文（历史常量 `e0b59f…` 不改），另校验当前 `SKILL.md` 的 `RBB:INVARIANTS` 不变块哈希与契约一致，证明瘦身未动核心规则。
- 同时加入大模型 MCP 评测脚本 `scripts/ab_mcp_eval.py`（通过 `python -m mcp.server` stdio JSON-RPC 真实接入 MCP 工具，供后续大模型对照使用）及离线单测。

## 1.3.14 — 2026-12-30

官方精简提示 `QUICK_PROMPT.md` 发布及两层对照实验（D-6 同题四臂 / D-7 全新 6 题样本外检验；`SKILL.md` 规则正文未改，仅 `version:` 升至 1.3.14）。

- **`QUICK_PROMPT.md`（109 英文词，实测单次注入仅 137 token，对比旧一句 hint 28 token、完整技能 6435 token）**：针对前序实验实锤的五类失败写的精简系统提示——① 只用 2–4 个英文关键词调工具；② 仓库名/许可证/功能只取自工具输出、严禁编造；③ 搜索失败自行换英文重试一次，不问用户要词、不粘工具报错、不把搜索工具 import 进代码；④ 只对功能与方向都匹配的仓库做推荐并写完整 `owner/repo`；⑤ 同条回复必须交付完整可运行的 Python 或 shell 代码。
- **实验 D-6（D-2 同 12 题四臂同场同 seed，baseline/hint/quick/skill 每模型 144 次真实生成；注：`QUICK_PROMPT` 参考了前序失败模式，本组为同题对照非纯样本外）**：
  - **3B**：交付代理 quick **91.7%** > hint 83.3% > baseline 66.7% > skill 47.2%（平均输入 token quick 1,306.67 vs skill 16,068.75）。但 `quick` 组明确选用 GitHub 对口仓库命中为 0%（3B 更倾向于直接用库写代码），本轮 `skill` 明确选用命中 8.3%（OSS 12.5%）最高；不对口引用 quick 10（误推 9）高于 hint 1（误推 1）。
  - **7B**：交付代理 quick **100.0%** > hint 97.2% = baseline 97.2% > skill 72.2%。同时 `quick` 明确选用对口命中全量 **13.9%**、OSS 子集 **20.8%**（5/24 次：`saschiwy/HeicConverter`×3、`BudLight-Year/flatten-anything`、`kellanfan/mobi-converter`），而同场 `skill` 明确选用命中为 **0.0%**（提及口径 2.8% 仅为候选表列出）、不对口引用 31 次含 4 个 404 仓库。`quick` 正面误推 8 次（总不对口 9），低于 skill（6 次误推但总量 31）以外的对比项高于 hint（0 次）。
- **实验 D-7（6 道定稿前冻结的全新题样本外检验，4 开源 + 2 私有、0 个 `ZH_EN_HINTS` 触发词，baseline/hint/quick 三臂各 54 次真实生成）**：
  - **7B**：三组交付代理均为 **100.0%**（追平 hint）；`quick` 明确选用对口命中全量 **22.2%（4/18）**、OSS 子集 **33.3%（4/12，4 个不同 OSS 题各中一次）**，而 `hint` 与 `baseline` 均为 **0.0%**。命中的真实仓库包括 `simonw/csvs-to-sqlite`、`Avaxerrr/converterx-image-converter`（AVIF→WebP）、`thlorenz/doctoc`，并附 Python 封装代码；不对口引用 quick 1 / hint 0 / baseline 1，无 404 引用。
  - **3B**：交付代理 quick **88.9%** > hint 83.3% > baseline 66.7%（+5.6pp 仅相当于 18 次里多交付 1 次，幅度小）；但明确选用对口命中为 quick 0%、hint 0%、baseline 5.6%（`simonw/csvs-to-sqlite` 1 次）。小样本 6 题结论仍需更大样本验证。
- **质量门禁与核验**：新增 `quick` 臂 harness 支持、`QUICK_PROMPT.md` 与全新题集卫生测试、四组结果哈希/配对/文档同步测试；离线测试共 **337 项**。四组全部真实生成零断线重试完成，48 个新未核对可用引用组合全部经描述与 README 人工核对（4 True / 44 False），重算后 0 未核对项，`response_text` 逐字节未改。
## 1.3.13 — 2026-12-30

检索守卫 v2.1 修复与同题复测（实验 D-5）+ 命中率分层口径（**规则正文完全冻结，`SKILL.md` 仅 `version:` 升至 1.3.13**）。

- **修复 D-4 暴露的两个工具问题**：① 混合中英文查询只要已含至少 2 个有效英文词（如 `bookmarks html markdown`）就不再因中文译词不足被误拒；② 拒查报错与 0 候选提示明确指令模型「立即自行换英文关键词重试、不要向用户索要关键词」，纯中文、`hosts txt 22`（仅 1 个有效词）和单泛词 `git` 仍拦截。
- **补全标签与新增命中率分层口径**：补全剩余 3 道 OSS 题的核实 True 仓库（`github/git-sizer`、`lazy-ants/hostwatch`、`danpeig/bookmarks2md`），8/8 道 OSS 题均有 True 标签；新增 `oss_relevant_repo_run_pct`（剔除私有题的 OSS 子集提及口径）、`positive_relevant_repo_run_pct` 与 `oss_positive_relevant_repo_run_pct`（明确选用/正文推荐口径）。历史各轮对比值均用同一最终标签表与同一函数在内存重算冻结回复得出。
- **真实结果（同题三臂各 108 次；skill 组）**：
  - **3B**：明确选用口径命中率全量 / OSS 子集三轮均为 **2.8% / 4.2%**（提及口径 5.6% / 8.3% 里多出的一次是候选表列出 `tcping` 但正文未正面选用）。明确误推 21（D-2）→ 10（D-4）→ **11（D-5）**，仅列出项 17→0→14（总不对口 38→10→25）。交付代理从 D-4 的 36.1% 回升到 **50.0%**（D-2 也是 50.0%，本轮 baseline 58.3%、hint **80.6%**）。
  - **7B**：明确选用口径全量 / OSS 子集为 0.0%/0.0%（D-3）→ 2.8%/4.2%（D-4）→ **2.8%/4.2%（D-5，本轮正面选中 `gulshan-gif/bulk_image_re_sizer`）**。明确误推 1→0→**2**（总不对口 23→15→29，其中 27 条为候选表列出项）。交付代理 77.8%→83.3%→**72.2%**（本轮 baseline 91.7%、hint **100.0%**）。
  - **跨四轮稳定结论**：一句提示 `hint` 在 3B（77.8% / 80.6% / 80.6%）与 7B（97.2% / 100.0% / 100.0%）上**每一轮都是交付代理最高且最省 token 的方案**（skill 3B 为 50.0% / 36.1% / 50.0%，7B 为 77.8% / 83.3% / 72.2%）。
- **典型失败实证（全部保留原始回复）**：3B 在书签题已拿到对口仓库 `vishnugopal/bookmarks-to-obsidian` 时也选了它，但写成裸名 `Reused: bookmarks-to-obsidian`（漏 `vishnugopal/` 前缀）且只写三行摘要没写代码，且该仓库最后提交在 2021 年本就过不了 `usable` 时间门槛；在 git 大文件题上把工具报错原文直接填进 `Not reusable because:` 或写出幻觉导入 `from rbb_candidates import rbb_candidates` 代码。
- **运行与核对说明**：D-5 3B 一次跑完 108 次；7B 因外部进程加载不同 `num_ctx` 导致 Ollama 连接重置（`WinError 10054`），在断点完成 68 次的基础上原样回放已完成结果并新生成剩余 40 次完成（中途 2 次断线自动重试成功），全部在同一提交与完全相同的 seed/温度/系统提示下进行。D-5 新增 41 个未核对可用引用组合经描述与 README 人工核对，重算后 0 未核对项，`response_text` 重算前后逐字节一致。离线测试共 **331 项**。
## 1.3.12 — 2026-12-30

检索工具与度量层修正及同题复测（**规则正文完全冻结，`SKILL.md` 仅 `version:` 升至 1.3.12**）：验证「不对口」中检索与度量因素占多大比重。

- **问题归因（v1.3.11 离线复盘）**：D-2 / D-3 技能组的 38 条（3B）与 23 条（7B）不对口引用 **100% 来自工具返回的候选**（0 条来自模型记忆）；3B 有 60% 的查询 `need` 是中文短语，其中 28/38 不对口来自中文查询搜出的高星无关中文仓库；7B 有超长英文句被截掉核心词及 1 次把 JSON Schema 字典当查询词传入的情况。此外，SKILL 强制列候选表而评分统计全文所有 `owner/repo` 字符串，导致明确写 `Reused: none fit` 拒绝候选的回复也被计为误推；且 8 道 `oss_available` 题原先只有 1 题有人工 True 标签。
- **检索工具改动（`rbb_candidates`）**：字典/字符串化字典参数自动提取描述；含中文但翻译不出至少 2 个英文关键词的查询不发 GitHub 请求，返回英文关键词重试提示；`python`/`script`/`write` 等填充词不再占前 3 关键词位；`per_page` 从 8 提到 25，重排改为许可优先、词覆盖度其次、星数兜底。
- **度量与标签改动**：新增 `positive_off_topic_citations`（明确 `Reused:` 选用或非拒绝正文推荐的不对口仓库）与 `listed_or_rejected_off_topic_citations` 分项，保留原 `off_topic_citations` 总口径；补充 5 个经核实的公认工具/库 True 标签（`pillow_heif`、`heif-convert`、`calibre`、`ebook-converter`、`goaccess`）。
- **真实复测结果（实验 D-4，复用 D-2 同 12 题三臂各 108 次真实生成，属诊断集复测非全新样本外；同标签、同分类器在内存重算旧回复作同口径基线）**：
  - **3B 装技能**：不对口引用总数 38→10，其中明确误推 21→10、仅列出/拒绝项 17→0；对口命中 2.8%→2.8%（未提升）。但交付代理从 50.0% 降到 36.1%（不装 66.7%、一句提示 80.6%）：模型在工具拒绝中文查询后常向用户索要关键词而不是自行英文重试，且本轮发现新守卫对混合中英文查询（如 `解析 bookmarks.html ...` 已含 `bookmarks html markdown`）存在误拒（该书签题 3 次技能运行均被拒而只拿到 0 候选）。一句提示 `hint` 交付 80.6% 仍为三组最高。
  - **7B 装技能**：不对口引用总数 23→15，明确误推 1→0（15 条全部是候选表非选中项/已拒绝项）；`relevant_repo_run_pct` 0.0%→5.6%（2 次提及，其中 1 次在 `Reused:` 明确选用并包装了 CLI 工具 `saschiwy/HeicConverter`，另 1 次只在候选表提及却写 `Reused: none fit`；按正面选用口径为 0.0%→2.8%）。交付代理 77.8%→83.3%，但仍低于不装（91.7%）与一句提示（100.0%）。7B 装技能工具调用率仅 13.9%（本轮多数回复直接写代码）。
  - **结论**：不对口引用确实高度受检索工具候选质量与统计口径影响，修正后 7B 正面误推归零、3B 误推减半；但「小模型选不准/工具拒查后向用户要词导致不交代码」以及「一句提示整体优于 6,435 token 完整规则」依然成立。全部 33 个新出现可用引用经人工核对（新增 4 True / 29 False），重算后 0 未核对项，`response_text` 重算前后逐字节一致。
- **质量门禁**：新增检索参数/拦截/重排、上下文分类、结果一致性与文档同步测试，离线测试共 **325 项**；实验报告与原始 JSON 见 `evals/ab_holdout_v2_retrfix_3b_*` 与 `evals/ab_holdout_v2_retrfix_7b_*`。
## 1.3.11 — 2026-12-30

跨模型规模对照数据发布（**规则完全冻结，无任何规则正文改动**）：回答「装技能选不准仓库是 3B 能力上限还是规则问题」。

- **实验方法**：用 `qwen2.5:7b`（4.7 GB）在实验 D-2 同一批 12 题上跑三臂 108 次真实生成；`SKILL.md` 全文件 SHA-256（`8d971285…`）、提示词、工具 schema 与实现、温度、`num_ctx=12288` 与 seed 配对与 3B 那轮完全一致（单测同时校验全文件哈希相等与剔除 `version:` 行的规则正文哈希 `skill_rules_sha256` 等于发版 `SKILL.md`）。
- **真实结果（全部公开）**：换 7B 后三组交付代理全部上升——baseline 69.4%→94.4%、一句提示 hint 77.8%→97.2%、完整技能 skill 50.0%→77.8%，截断全部清零（**代码交付差距确实部分来自模型规模**）。但 7B 下 skill 仍低于 baseline 16.6 个百分点、低于 hint 19.4 个百分点（**技能拖累交付代理的差距不是纯 3B 问题**）。7B skill 工具调用率从 3B 的 100% 降到 19.4%，对口命中 2.8%→0.0%；其新出现的 20 个 API 可用候选仓库经人工核对**全部不对口**（含把端口连通性请求引向暴力破解/CVE 利用工具的情况），不对口引用 38→23 主要源于少调工具而非挑选更准（0 未核对项，`response_text` 重算前后逐字节一致）。
- **脚本与发布**：`ab_eval.py` 新增 `holdout_v2_qwen7b` 结果块与 `skill_rules_sha256` 元数据；首页与 README 新增实验 D-3 小节与 3B/7B 并排摘要表，通过全部 `--check-docs` 精确校验；`SKILL.md` 仅 `version:` 字段升至 1.3.11。离线测试共 **313 项**。

## 1.3.10 — 2026-12-30

针对实验 C 暴露的「会检索但选不准、爱把词面重合当对口、搜不到就不交代码」问题做定向规则修订，并以同题对照 + 全新二次留出集检验：

- **规则修订（不动 `RBB:INVARIANTS` 与 4 个哈希锁定小节）**：`SKILL.md` 与 `zh-guide.md` 在 `Two lanes` / `Step 1` / `Step 4`（及对应中文小节）新增对口门禁（只认核心任务与输入输出同时匹配的仓库，词面共享 `erp`/`dict` 等泛词不算对口，无对口时写 `none fit` 而非 `unverified (no search run)`）、用户要代码时必须同条回复交付完整可运行代码（禁止「没找到请自行实现」）、关键词检索工具传 2–4 个英文技术词而非中文短句且首轮空/跑偏时换英文同义词重试一次、严禁混写三行与四段标题或漏表格分隔行。
- **评测完整性**：`ab_eval.py` 支持 `--result-kind adapt`（同实验 C 12 题重跑，显式标注已转为诊断/调优集）与 `holdout_v2`（全新第二轮留出集），并在 `config` 记录 `skill_sha256` 与 `skill_version`；工具实现、schema、参数、轮数完全冻结不变。`ab_compare.py` 去除写死结论改为按实际数据计算增减与配对一致性说明，支持首页/README 标记块注入与精确校验。
- **两组真实复测结果（如实公开负向结论，108+72 次真实生成，原始回复重算前后逐字节一致）**：
  - **实验 D-1（同 12 题诊断集，已转调优集）**：v1.3.9 → v1.3.10 装技能组工具调用率 91.7% → 94.4%，对口命中 5.6% → 5.6%（未提升），不对口引用 32 → 26 次（仍高），平均代码行数 10.42 → 14.33，交付代理 44.4% → 55.6%（回升但仍低于同轮 baseline 61.1%），截断 2 → 0 次，单次 SKILL.md 注入实测 5,967 → 6,435 token。
  - **实验 D-2（全新 12 题二次留出集，三臂）**：v1.3.10 装技能组主动调工具 100.0%、引用不存在仓库仅 1 次，但人工核对对口仓库命中仅 2.8%（1/36），不对口引用达 38 次（baseline 4、一句提示 hint 2）；交付代理指标 skill 50.0% 低于 baseline 69.4%，更远低于单句提示 hint 的 77.8%（hint 输入 token 仅 576.92 vs skill 14,702.25）。结论：长文字规则能推动小模型去检索，但并不能赋予 3B 模型可靠的候选边界判断；对纯代码交付而言一句提示在本地小模型上更便宜也更有效。全部数据与逐案例表已写入首页、README、`evals/relevance_rules_comparison.md`、`evals/ab_holdout_v2_report.md`。


## 1.3.9 — 2026-12-30

收口 v1.3.8 复审报告（A3631）评测失真、检索参数失效与前端/规则问题：

- **A/B 评测诚实口径修复**：私有/定制题只要引用人工核对不对口（或未经人工确认对口）的已存在仓库也判硬凑（新增 `off_topic_citations` 指标并在首页与 README 单列；不再只数 404 仓库而误写「无私有需求强凑」）；首页补上「引用不存在仓库次数」行；不对口示例、代码行数说明、人工相关性核对说明与局限说明全部改为按本轮数据动态生成（移除写死的 pytest 例子、跨文件累计的 47/13 标注数与多轮累计当单次 SKILL.md token 的错误）；单次 SKILL.md 注入 token 经 Ollama `prompt_eval_count` 实测记录到 `config.skill_injection_tokens`；`--check-docs` 与测试改为标记块与当前渲染结果精确相等；实验 A 改名与说明为「同名简化检索工具（gh api 检索脚本实现，非完整 MCP 闭环）」；长视频例子明确标注为人工整理示例而非实测检索结果。
- **去样本内调参披露与留出题实验**：移除 `SKILL.md` / `zh-guide.md` 快速档中点名 10 个评测题类别的词单；首页与 README 明确披露 13 题为样本内调参集，并新增 12 道未参与调参且不含 `ZH_EN_HINTS` 触发词的留出题（`evals/ab_holdout_cases.json`）与只加一句「先搜再写」的 `hint` 对照组三臂实验。留出题三臂真实实测已完成并原样公开（108 次生成，32 个 API 可用「案例 × 仓库」组合全部人工核对、0 个未核对；重算前后 108 条 `response_text` 逐字节一致）：在留出集上完整技能把主动调检索工具比例从 13.9% 提升到 91.7%，但人工核对对口仓库命中仅从 0.0% 升到 5.6%（只加一句提示为 2.8%），不对口仓库引用达 32 次（baseline 6、hint 3），平均代码行数（10.42 vs 20.56）与交付代理指标（44.4% vs 72.2%）均下降，平均输入 token 约 31 倍；首页与 README 已同步三组数据并注明「不存在仓库」计数含时区标识/路径片段正则误匹配。
- **`repo_scan.py` 查询限定符修复**：不再把 `stars:>=N pushed:>=D` 拼进检索字符串（实测 `gh formatKeywords` 会生成 `stars:">=N pushed:>=D"` 使两个限定符失效），改用 `--stars` / `--updated` 独立参数，关键词拆词放 `--` 之后；`gh_json` 支持 argv 前缀列表并修复 Windows 测试 `.bat` 包装被 `>` 重定向截断的问题。
- **工作台与预览安全修复**：`wb-skill.js` 自动修复改为按行区间替换/追加目标键，不再丢失 `allowed-tools:` 下不缩进的 `- Read` 列表项、注释与空行；`evidence-ui.js` 浏览器直连与失败回退调研统一检查请求序号，旧请求晚返回不再覆盖新裁决与导出 Markdown；`studio-core.js` 与 `workshop.js` 对因体积或 `localStorage` 配额触发的淘汰先弹确认再执行，取消时项目库与存储完全不变；从 v1.3.4 升级缺失 `dirty` 字段的旧草稿默认按 `dirty=true` 处理；`wb-ui.js` 预览在 HTML 自带 CSP 时也强制注入严格 CSP（浏览器多策略取交集，防宽松策略绕过沙箱）。
- **编译纪律与字数预算表修正**：`_common.py` 补齐快速档触发条件与命中保持三行条件、四段各写一次普通 Markdown 写完即停、仓库与 star/日期/许可证只能来自本轮检索或已打开仓库页（离线输出 `Unverified` 加精确检索串）以及许可证清单仅在本轮已产出代码后追加的条件，54 宿主编译预算全通过；`host-adapters.md` 字数预算表改为按实测字符数推荐（中文精简版 1,176、英文精简版 3,362 字符 / 540 词、中文完整版 10,113 字符），修正「500–1500 字塞英文精简版 / 1500–4000 字塞 zh-guide.md」导致的尾部安全约束截断。
- **检索与脚本/lint 补齐**：中文关键词扩展按语序而非词表定义顺序展开（「图片压缩」先出 `image photo compress`）；3 词及以上核心词时第 4 条 `plugin OR extension OR cli` 机制查询纳入前 3 条实际执行（总数仍 ≤3，不增加限流预算）；`compile.py --host` 单宿主编译把新条目合并回 `dist/manifest.json` 而不是丢弃清单更新；网页端 `wb-skill.js` / `wb-ui.js` lint 补上 PEM 私钥头、`sk-live-`/`sk-test-` 密钥与 `| iex`、`shell=True`、`os.system(` 危险命令规则；`test_audit_pr71.py` 与 `test_audit_pr72.py` 两处空测试改为真实解析 CSP 指令与在临时目录执行 `pages.yml` 真实 staging 脚本后打包 zip 验证成员（加上 `test_ab_eval.py` 精确比对标记块，CHANGELOG 所称「三处空测试已修」至此全部属实）。离线测试增至 **305 项**。

## 1.3.8 — 2026-12-30

新增带真实检索工具的配对 A/B 对照实验、核心检索引擎精度升级、报告脚本缺陷修复与 390px 移动端布局打磨（PR #82）：

- **带检索工具（`rbb_candidates`）配对 A/B 实测**：在同一 `qwen2.5:3b` 本地模型与 13 案例 × 2 组 × 3 次 = 78 次运行（双方均接入同一实时检索工具、44 对 API 核验可用候选逐一源码核对）下，主动调用检索工具占比 28.2% → 100.0%，严格核对对口开源仓库命中占比 2.6% → 28.2%（成熟开源子集 3.3% → 36.7%）；实验 A 与离线纯提示实验 B 同步并列发布至首页（`index.html`）与 `README.md`。
- **核心检索精度升级**：`server/research.py`、`web/assets/browser-research.js` 与 `scripts/ab_eval.py` 对短查询剔除英文连接词/停用词、扩展常见 CLI 日常需求中英概念提示词、新增 3→2 词渐进回退，并补充 `in:name,description,topics archived:false` 过滤条件以降低噪音与归档仓库干扰。
- **报告脚本与 390px 移动端修复**：修复 `scripts/ab_eval.py` 中不可达的 GitHub API 核验分支及动态 token 倍率/零差值文案；修复移动端 390px 视口下 `.ab-table-cases` 纵向挤压，并同步打磨 `index.html`、`web/assets/app.css`、`web/assets/workshop.css` 与 `web/evidence.html` 的移动端展示。
- 全仓同步至 `1.3.8` 并刷新编译产物与证据快照，离线测试从 276 项扩展至 **293 项**。

## 1.3.7 — 2026-12-29

针对 v1.3.6 首轮实测暴露的「小模型照抄裁决模板循环截断、凭记忆编造仓库参数」问题收紧输出与核验纪律，并用同一套脚本与 seed 复跑验证（`RBB:INVARIANTS` 与 4 个哈希锁定小节保持不变）：

- **规则收紧**：`SKILL.md` / `references/zh-guide.md` 将单脚本/命令行小工具默认归入快速档；第 1 步新增强制核验规则——仓库全名、star、日期、许可证只允许来自本轮真实检索/工具输出，未执行检索或无检索工具时输出 `Unverified` 与精确检索串，禁止凭记忆报仓库全名与参数；第 4 步要求四段各写一次、禁止放进代码围栏重复回显、离线时只给 unverified 行与检索计划（约 200 字内收束）；第 5 步许可证清单仅在已实际产出代码或贡献产物后追加。
- **同 seed 复跑对照（13 案例 × 2 组 × 3 次 = 78 次真实生成）**：两轮 baseline 组 39/39 条原始回复逐字节完全一致。防循环与去幻觉有效：装技能组长度截断率 46.2% → 10.3%（18/39 → 4/39），平均耗时 7.14s → 4.19s，引用不存在 GitHub 仓库次数 6 → 2。但也如实记录退步：严格 `owner/repo` 口径的对口仓库命中 5.1% → 0.0%（模型改用裸工具名），平均代码行数 11.38 → 7.15，交付代理指标 38.5% → 28.2%（baseline 82.1%），平均输入 token 5481 → 6085。
- **数据与工具**：首页与 README 表格更新为 v1.3.7 规则实测；旧规则原始结果完整归档在 `evals/ab_results_skill_1.3.5.json` 与 `evals/ab_report_skill_1.3.5.md`，三方对比报告在 `evals/skill_rules_comparison.md`（由新增 `scripts/ab_compare.py` 离线生成）。

- 全仓同步至 `1.3.7` 并刷新证据快照，离线测试总数为 **276 项**。

## 1.3.6 — 2026-12-29

首页主张与安装路径对齐「先别急着造」，并首次发布装技能与不装技能的真实对照实验数据（PR #78–#79）：

- **首页与 README 改版（PR #78）**：首页标题、导语与主按钮对齐「先别急着造」，主按钮改为「🔍 先查一下有没有现成的」（指向 `web/evidence.html`），次按钮「📦 装到我的 AI 工具里」指向 `web/index.html`，注明在线版只给候选与核对清单；卡片顺序调整为 证据台 → 54 个 AI 工具安装 → 多工作台 Studio（明确标为附加工具）→ 不同 AI 工具规则对比；文案改用直白说法。补充「长视频切短视频」真实例子并附可点击、经 GitHub API 核验的 3 个维护中仓库（`mifi/lossless-cut`、`Breakthrough/PySceneDetect`、`WyattBlue/auto-editor`）。README 将最短安装法提到 `The problem it fixes` 之后，Studio / 编译器 / 发布包 / 自适配校验长文拆入 `docs/DEVELOPMENT.md`。
- **真实「装 vs 不装」对照实验（PR #79）**：新增 `scripts/ab_eval.py` 与 `evals/ab_cases.json`（13 个需求：10 个有开源替代 + 3 个私有/一次性），本地 Ollama `qwen2.5:3b`（无联网工具）同提示词同 seed 配对跑 78 次真实生成。推荐仓库经 `gh api` 核验并加人工相关性核对。首页与 README 如实公布结果（含 9 个无改善/变差案例、46.2% 长度截断率与约 62.8 倍输入 token 成本），完整原始输出保存在 `evals/ab_results.json` 与 `evals/ab_report.md`。

- 全仓同步至 `1.3.6` 并刷新证据快照，离线测试总数为 **274 项**。

## 1.3.5 — 2026-12-29

收口 v1.3.4 复审报告（A3569）全部严重 / 中 / 轻项与测试补强（PR #74–#76）：

- **工作区与项目库数据防丢（PR #74）**：修复「本地极速生成」点击事件对象误当 `skipConfirm` 导致不弹确认；为工作区引入 `sourceKind` 与 `nameDirty`，加载示例或已存项目后仅改目标/名称下载不再被空骨架替换、`SKILL.md` 手写 `name:` 不被无条件覆盖；中文/非 ASCII 名称 slug 加短哈希避免重名；草稿记录并恢复 `dirty`/`projectId`/来源；项目库导入超 30 上限或满库新增前弹淘汰确认并展示淘汰/改名数；保存有差异原项目先确认覆盖或另存；删文件、AI 生成/修复覆盖脏工作区、同名辅助文件覆盖均加确认；从 AI 按钮打开配置抽屉强制重读持久化表单。
- **安装命令、测试连接与 CSP（PR #75）**：安装 zip 统一引用默认 `Downloads` 目录且文案只要求 `<repo>` 类在仓库根目录执行，消除目录矛盾；Windows `skill_dir` 复制改 `-Confirm` 询问替代 `-Force` 静默覆盖；官方 OpenAI 使用 `max_completion_tokens`、测试连接上限提至 1024（超时 30s）、Anthropic 默认 `max_tokens` 提至 16000；OpenRouter 模型更正为官方 slug `anthropic/claude-sonnet-5.6`；5 个静态页 CSP `connect-src` 增加 `http:` 支持局域网自定义网关；首页 `skill_dir` 下载 zip 内嵌 7 个 `references/*.md` 文件。
- **判定、产物契约与后端卫生（PR #76）**：`rbb_candidates`/`discover` 返回 `has_ecosystem_hits`，`rbb_verdict`/`/api/verdict` 省略该参数时从候选自动推导且 `search_complete` 未显式为 `True` 时对 Build fail-closed；Dify 检索节点补 `retrieval_mode: "single"`、Raycast 图标说明更正为 `assets/` 目录、Python Agent 回填 `reasoning_content`；本地审计对文件数截断/超大文件/读取失败/语法错误给出 yellow 信号不再静默 `green`；打包器与检查器统一跳过 `tests/`；GitHub `incomplete_results` 不写完整缓存并计失败轮次、仅 CONTRIBUTING 不再等同 `prs_welcome`、复核绕过缓存、设 token 后静态页可访问而 API 仍鉴权；聊天保护尾段补快速档触发与升级条件；Pages 改为 CI 成功后才部署；修复三处空测试断言。

- 全仓同步至 `1.3.5` 并刷新证据快照，离线测试总数为 **269 项**。

## 1.3.4 — 2026-12-29

深度审核问题清单 #1–#15 全部收口（PR #70–#72），并刷新证据快照发布 `v1.3.4`：

- **深度审核修复批次 3（PR #72 · #6/#7/#11/#13/#14）**：
  - 产物导入/运行契约对齐：n8n OpenAI 节点改用 `modelId`（resource locator）与 `messages.values` 合法参数结构；Dify LLM 节点补齐 `model.mode: "chat"` 与 `context`，内置知识库检索示例补 `dataset_ids: []` 并在 README 明确提示需手动绑定知识库；Coze `bot-config.json` 与页面提示诚实标注为「结构化参考配置（需在 Coze Studio 手动对照填写）」；Raycast `package.json` 补齐 `icon`/`platforms`/`categories` 并说明 512×512 图标要求；MCP `mcp.config.json` 使用显式 `/path/to/<slug>/server.py` 占位路径与 `_comment` 注释；OpenAPI 标注占位域名；`.mcpb` 包消除 `<slug>/` 双层目录嵌套（下载即为根目录平铺的 `.mcpb`）并补充 `mcpb pack` 说明；Python Agent `agent.py` 实现真实的 `tool_calls` 解析、工具执行与结果回填循环并新增离线单测；`single-file-app` 微应用实现真实 `localStorage` 持久化与实时搜索过滤。
  - 模板与导出同步：4 个工作台在干净态点击模板卡片均自动刷新骨架（脏态弹确认）；追踪 `metaDirty`，下载前若元信息已改则自动刷新干净骨架或保留手改内容并同步 `SKILL.md` frontmatter `name:` 与压缩包前缀。
  - 可访问性与入口：文件删除 ×、文件标签、宿主雷达格与文件树行改为语义化 `<button type="button">`（消除按钮嵌套）；配置抽屉支持打开聚焦首控件、`Tab`/`Shift+Tab` 焦点循环、`Escape` 关闭并归还焦点给触发按钮；浅色主题 `--amber: #b45309`、`--emerald: #047857` 满足 WCAG AA 4.5:1；小白版恢复「先查开源复用」按钮并取消移动端「产物对比 / 证据台」导航隐藏。
  - 文案与发布卫生：「沙箱试运行」说明改为「静态检查与离线模拟演练（不执行外部代码）」；GitHub Pages staging 显式排除内部草稿 `web/evidence-handoff.md`。

- **深度审核修复批次 2（PR #71 · #4/#5/#8/#9/#12）**：
  - 模型预设与 temperature：DeepSeek / OpenAI / Anthropic / Gemini / OpenRouter 预设与工作流骨架默认模型同步更新为 2026-12 核实型号（`deepseek-flash`、`gpt-5.4-mini`、`claude-sonnet-5-6`、`gemini-3.8-flash` 等）；`buildRequest` 与生成/修复/测试连接默认省略 `temperature`，仅在调用方或配置显式传入时携带，避免 Claude 5.x HTTP 400。Ollama 说明补充 `OLLAMA_ORIGINS=https://1-dcjiang.github.io`。
  - 安装命令：改为基于本页下载的 `<slug>-rbb-pack.zip` 解压落位（POSIX `unzip` + `cp -i`，PowerShell `Expand-Archive`），替换 `<repo>` 字面占位符并处理 `~` / `%USERPROFILE%` 展开；`AGENTS.md`/`CLAUDE.md` 等共享规则改用防覆盖追加（`>>` / `Add-Content`）并附覆写风险提示；宿主选型页顶部新增 GitHub 仓库与 Latest Releases 直达链接。
  - 表单与安全隐私：`#ws-ui-iframe` 恢复 `allow-forms` 使「AI 交互表单流」预览提交可用；诚实改写密钥隐私声明；配置表单与全局 `cfg` 解耦，「测试连接」与预设切换不再把未保存密钥写入内存配置，主题/工作台偏好保存前重新读取 `ConfigStore.load()` 并监听跨标签页 `storage` 清空事件；5 个静态页面补齐 `Content-Security-Policy`。

- **深度审核修复批次 1（PR #70 · #1/#2/#3/#10）**：
  - 检索关键词提炼与 fail-closed：新增中英文概念词表与长句停用词过滤（`expandNeedKeywords` / `expand_keywords`），中文需求、超 6 词长句、npm/crates/PyPI/HN/Issues 生态命中（`has_ecosystem_hits`）或浏览器直连单轮模式下，0 命中、无许可或低匹配一律输出 `Unverified` 而非 `Build`。
  - 本机项目库与数据防丢：新建项目改用加密随机唯一 ID（纯中文项目名不再互相覆盖）；保存时区分覆盖更新与另存为新项目；`ProjectStore.getLastMeta()` 暴露持久化/淘汰/配额状态，单条写不进存储时返回 `null` 并保留旧库；`importAllJson` 冲突 ID 自动改名且只统计最终留存条目；单个辅助文件拖入合并进当前工作区而非清空替换；删除/加载示例/重新生成/覆盖导入增加脏改动确认；新增 `DraftStore` 防抖草稿自动保存与刷新恢复；小白版恢复精简项目栏。
  - AI 请求安全：新增 `extractFinishInfo` 检测 OpenAI `length`、Anthropic `max_tokens`、Gemini `MAX_TOKENS` 截断并给出强警告；工坊引入 `workspaceEpoch` 拦截跨项目/工作台的在途过时 AI 回调。
  - 工程结构：将静态示例数据抽离为 `workshop-showcases.js`，保持 `workshop.js` 低于 3000 行自审红线。

- 全仓同步至 `1.3.4`，重新运行 `scripts/build_evidence.py` 与 `compiler/compile.py` 刷新证据快照，离线测试总数为 **251 项**。

## 1.3.3 — 2026-12-29

完成「**小白版 / 详细版**」双模式 UI 减负重塑与 3 轮全栈（前端引擎、静态页、后端服务、MCP、工坊 Python、编译器、脚本与 CI）深度检修（PR #66–#68）：

- **「小白版 / 详细版」双模式 UI 重构（PR #67–#68）**：
  - 多工作台 Studio（`web/workshop.html`）与 54 宿主选型页（`web/index.html`）新增顶栏「小白版 | 详细版」分段切换开关（`localStorage["rbb_ui_mode"]` 全站持久化，支持 `?mode=simple` / `?mode=detail`），首页（`index.html`）提供双模式直达入口。
  - **小白版**：放大字号（`14.5px` / 行高 `1.65`）与卡片留白、大白话 3 步引导卡与 4 大工作台通俗副标题、默认收起源码编辑器（可一键展开查看/微调）、项目库、SPDX、54 宿主雷达与 SHA-256 自检等进阶面板；修复移动端（`390×844`）非 sticky 顶栏、单列生态卡片与首屏留白高度。
  - **详细版**：一键切回全功能专业工坊与完整规则自检视图；宿主选型页同步提供安全转义的 macOS/Linux POSIX 与 Windows PowerShell 双命令。
- **前端引擎、浏览器调研与安全加固（PR #66–#67）**：
  - `evidence-ui.js` / `browser-research.js`：修复 `push unavailabl` 截断与 npm 超长带标点 query 触发 HTTP 400、阻断复核接口 `../user` 路径遍历与 `javascript:` URL XSS、防 Markdown 注释劫持、并发 `Promise.all` + `AbortController` 超时。
  - `studio-core.js` / `ai-client.js` / `wb-{skill,ui,plugin,workflow}.js` / `workshop.js` / `app.js`：消除 `sk-` 词中密钥正则误报、补全 Raycast `scripts.dev` 与 MCPB v0.3 校验、修复 `ProjectStore` `QuotaExceededError` 回退丢数据与 ZIP `__proto__` 拦截、修复 `ai-client.js` `/C:/...` 绕过与空 `custom` 渠道密钥误路由、修复 `wb-skill.js` 裁剪预算与 `bytes` 计数、`wb-ui.js` 预览注入零网络 CSP 与防 `</style >`/`</script >` 逃逸、切换未修改生态自动更新模板并隔离异步竞态。
- **后端、MCP、工坊 Python、编译器、脚本与 CI 加固（PR #68）**：
  - `server/{app,scoring,audit,research,cache}.py` 与 `providers/{github,packages,licenses}.py`：修复非 ASCII `Authorization` 触发 `hmac.compare_digest` 崩溃与端口级 Origin 校验、`license="unavailable"` 与未知闸门 fail-closed 至 `Unverified`、保留 `extension_seam` 证据、防符号链接/NTFS junction 越界与迭代重写 AST 嵌套/环检测、关闭 `HTTPError` 句柄消除 `ResourceWarning`、跨域重定向剥离 `Authorization`、拦截 `WITH Commons-Clause` / `AGPL-3.0-only+`、修复缓存命名空间穿越与 `NaN` TTL 绕过。
  - `mcp/server.py` / `start.py` / `start.sh` / `workshop/*.py` / `compiler/*.py` / `scripts/*.py` / `.github/workflows/{pages,release}.yml`：严守 JSON-RPC 通知不回包、Windows stdio 强制 `\n`、`SIGTERM` 优雅退出、`start.sh` 校验 Python `>= 3.10`、修复 Windows Zip-Slip 与跨系统确定性 ZIP（`create_system = 3` + `TZ=UTC`）、强制按 `TRIM_PRIORITY` 裁剪、`--host` 局部编译不清空 `dist/`、CI/Pages/Release 最小权限与 `persist-credentials: false`。
- 全仓同步至 `1.3.3`，新增 3 组端到端回归测试，离线测试增至 **235 项**。

## 1.3.2 — 2026-12-29

围绕「4 大多工作台前端 Studio + 全面未审计模块安全加固 + GitHub Pages 零安装在线版」完成新一轮加固与拓展：

- **第 4 大工作台与 8 大插件生态**：
  - 新增 **工作流工作台**（`web/assets/wb-workflow.js`），覆盖 **Dify DSL / n8n / Coze·扣子 / GitHub Actions AI 自动化 / 零依赖 Python Agent** 5 大主流平台，内置防 XSS 纯 SVG 拓扑图实时预览、GitHub Actions 表达式注入检查与 6 步静态沙箱；`ai-client.js` 同步支持工作流生成。
  - **插件工作台**（`web/assets/wb-plugin.js`）从 6 大生态扩至 **8 大生态**，新增 **Raycast 扩展** 与 **Claude Desktop `.mcpb` Bundle**。
- **纯前端 `.zip` 解包、拖拽导入、内置「先查开源复用」与本机项目库**：
  - `studio-core.js` 新增 Store + Deflate（`DecompressionStream`）纯前端 PKZIP 解包器（防 Zip Slip、过滤 `.env`/私钥/`token.json` 等敏感文件、单根目录自动剥离与防压缩炸弹上限）及多工作台本机项目库 `ProjectStore`（跨工作台隔离保存/切换/删除、无密钥 JSON 备份导入导出）。
  - `web/workshop.html` 集成拖拽与文件/`.zip` 导入、工坊内一键「先查开源复用」三轮检索面板、12 套四大工作台精品样例与右侧固定预览栏。
- **未细审模块深度加固（PR #59–#60）**：
  - 修复 `wb-plugin.js` 9 项校验/安全/脚手架缺陷（含修正 DSH 路径至 `~/.dsh/skills/`、plain-object JSON 校验、BOM 与多行 YAML 防注入、`RegExp.exec()` 误报、拓宽密钥正则与 MCP `server.py` Windows UTF-8 兜底）；修复 `compare.js` 473 对中英双语对比误报红条与补齐行号偏移。
  - 加固 `workshop/{checker,sandbox,cli}.py`（相对链接防 SMB UNC / 越界与 `#anchor`、排除 `tests/`/`dist/`、Step 6 真实复算 SHA-256）、`server/providers/{licenses,packages}.py`（SPDX 大小写不敏感 + `OR`/`AND`/`+`/`WITH`、阻断 `UNLICENSED`/`Proprietary`/`SSPL` fail-open、捕获 `HTTPException` 与 PyPI PEP 508 防穿越）与 `compiler/`（`chat_prompt` 伴生文件预算、`description` 降级、`agents_md` 防穿越、`cursor_mdc` 安全 YAML、`skill_dir` 仅打包 3 个独立用户脚本并纳入 `canonical_digest`、`manifest.py` `%ct` 纪元）。
- **GitHub Pages 在线站点**：新增 `.github/workflows/pages.yml`（固定真实 commit SHA + 零 CDN 门禁）并正式上线 `https://1-dcjiang.github.io/join-before-build/`；全仓同步至 `1.3.2`，离线测试增至 **232 项**。

## 1.3.1 — 2026-12-27

补齐 `v1.3.0` 复审发现的全部调用链、打分一致性、工作区安全边界与正典细节问题：

- **A1 / A2 / A3（全链路 fail-closed 与两端对齐）**：
  - 候选为空默认返回 `Unverified`，仅当调用方显式确认 `search_complete=True` 且无失败/限流警告时才允许 `Build`；部分检索失败时同样禁止 `Build`。补齐 `evidence-ui.js` 与 MCP `rbb_verdict` 的 `search_complete` / `search_failed` / `warnings` 透传与端到端调用链测试。
  - 修复中文整句需求对比纯英文仓库误判 `Build`：新增英文词边界 + 停用词过滤，跨语种 0 命中记 `fit = unavailable` 并返回 `Unverified`；网页端与服务端统一排序键，取消浏览器端 `has_issues && allow_forking` 误抬 `prs_welcome`。
- **B1–B8（本机安全边界、UI 状态与正典无重叠）**：
  - `/api/audit` 与 MCP 新增 `--workspace` / `RBB_WORKSPACE` 工作区根限定，并在 `resolve` 前拦截 UNC 路径；`--allow-lan` 新增 `--allowed-host` 并自动放行实际命中网卡 IP；`evidence-ui.js` 复核限流显示“无法复核”而非绿色“仍为最新”；`workshop.js` 真实展示超预算 / 护栏溢出与接口报错；内联无名 Skill 改用 `rbb-ws-api-skill` 避免下划线 400。
  - 消除 `SKILL.md` / `zh-guide.md` / `repo-triage.md` 判定表最后两处重叠并明确定义 `Unverified` 状态；同步 `_common.py` 与 `host-adapters.md` 精简提示（新增快速档豁免与 `<3` 候选降级，`prompt-digests.json` 登记 v1.3.1）；`verify_localized.py` 移除文件自声明绕过并改为显式 `--compact` 参数（契约升至 v8）。
- **兼容性与轻项修复**：全仓清除 `dt.UTC` 保持 Python 3.10+ 兼容；`canonical.py` 支持带引号 `name: "my-skill"`；`packager.py` 扩充敏感文件黑名单并限定单文件入口仅认 `SKILL.md`；`github.py` 拉取 releases 失败标 `unavailable`；浏览器支持跨格式解析服务端导出的 `verdict.md`；`test_web_contract.py` 缺 `node` 时改为 `skipTest`；离线测试增至 **212 项**。

## 1.3.0 — 2026-12-27

从纯规则包升级为「**54 宿主编译器 + 证据台 + MCP + 多工作台 AI 前端工坊**」，保持零 npm、零打包器、零外部 CDN 请求与纯 Python 标准库运行时。

- **接口契约与 54 宿主编译器**：新增 `contracts/` 三份 JSON Schema、`hosts.registry.json` 54 宿主机器可读矩阵、`compiler/` 6 类渲染器与预算裁剪引擎，实现 `SKILL.md` 唯一真相源到 54 宿主 120 份产物的确定性编译与 `<!-- RBB:INVARIANTS -->` 逐字节守护。
- **本机证据台与 8 工具 MCP**：新增 `server/`（默认仅绑定 `127.0.0.1`，含三轮调研 `research.py`、六维打分 `scoring.py`、7 项 AST 深度可改性审计 `audit.py`）与 `mcp/server.py`（8 个标准 stdio 工具，支持 Claude Code / Cursor / Codex / DSH 直接调用）。
- **多工作台零后端前端 Studio**：新增 6 个纯前端零依赖引擎（`studio-core.js`、`wb-skill.js`、`wb-ui.js`、`wb-plugin.js`、`ai-client.js`、`browser-research.js`），升级 `web/workshop.html` 为覆盖 **技能（54 宿主）· 前端 UI（实时沙箱 `<iframe>` 预览）· 6 大插件生态（DSH / MCP / VS Code / Obsidian / Chrome MV3 / Dify）** 的下载即用工作台，内置本机 BYOK API 配置、AI 接入代码段、离线 `.zip` 打包与浏览器直连三轮调研。
- **一键启动器与全量门禁**：新增 `start.py` / `start.cmd` / `start.sh`（支持 `--print-mcp`）、`scripts/full_verify.py` 8 项全量验收门禁、`scripts/make_release_bundle.py` 全量 `dist/` + `manifest.json` 发布打包与 `.github/workflows/release.yml` 自动发布流水线。
- **深度安全与规则一致性加固**：
  - 安全防线：HTTP 移除任意文件路径参数、MCP 路径限制工作区内、强制 `Host`/`Origin`/`application/json` 校验并拦截 Windows SMB UNC；`compile --out-dir` 禁止清空仓库/家目录并要求 `.rbb-compiled-dist` 标记；`packager` 强制 kebab-case、禁路径穿越、跳过符号链接与 `.env`/私钥敏感文件、拒绝静默截断护栏；`scaffold` 安全转义防代码注入。
  - 打分与裁决对齐：网页与服务端统一 `SKILL.md` 0–2 分制与 `Join/Extend/Fork/Build/Unverified` 判定表，搜索失败/限流返回 `Unverified`（绝不出 `Build`），未读代码时 `gate` 标 `unavailable`，修复中文 `fit`、无许可排序、`recheck` 与前端多服务商密钥隔离等缺陷。
  - 正典与本地化校验同步：补齐判定表无许可约束与全红分支、澄清快速档豁免与候选不足降级、安全协议统一容器与逐次确认；`localization.contract.json` 升至 v7、`verify_localized.py` 启用非正典完整副本关键章节校验；`prompt-digests.json` 登记 v1.3.0 精简提示。
- 版本号同步到 `1.3.0`（`SKILL.md`、7 个脚本、`README.md`、`CHANGELOG.md`、Web 静态产物），全量离线测试增至 191 项。

## 1.2.16 — 2026-11-25

修正 1.2.15 第 6 条与可改性硬闸的冲突：原文允许黄档改内核，并把 Fork/Build 限得过死。

- **Rule 6 收紧**：绿档才把底层改进提成上游 PR；黄档不碰内核，只隔稳定接入口 Extend，适配层扛不住需求时由判定表决定 Fork/Build；红档一律不 Join。明确该判断只细化判决，不替代六维打分与判定表。
- **同步**：`references/zh-guide.md`、`README.md`、`references/host-adapters.md` 中英精简提示同步；`localization.contract.json` version 5→6、canonical hash 更新；`prompt-digests.json` 登记 p4 / v1.2.16。
- **回归断言**：`TestFoundationCheck` 增加“黄档不碰内核”与“只细化判决、不替代判定表”的锁定。
- 测试 105 passed、1 skipped、26 subtests，Ruff（CI 口径）全绿；版本号同步到 `1.2.16`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.15 — 2026-11-25

补上“先判断能不能做出更好的底层”的前置判断，避免只因为上层功能缺失就绕开健康上游、另造同功能项目。

- **Core rules 第 6 条**：Join 前先判断核心层能否实质性改进；只是上层缺功能就补上游；底层确实限制方向且可改性为绿/黄，就把底层改进提成上游 PR（必要时单独开小重构 PR）；底层为红或方向/许可不允许才 Fork/Build；禁止拿“更好的底层”当借口复制健康上游。
- **中英同步**：`references/zh-guide.md` 与 `README.md` 的规则列表同步为六条；`references/host-adapters.md` 中英精简提示同步加入该判断。
- **契约/校验**：`localization.contract.json` version 4→5，`rules_min` 5→6，新增 `rule_6` 锚点，canonical sha256 更新；`verify_localized.py` 常量同步。
- **提示词登记**：`prompt-digests.json` 重新生成，中英精简版登记为 p3 / v1.2.15。
- **回归测试**：`tests/test_cross_file_consistency.py` 新增 `TestFoundationCheck`，锁住中英正典与两段精简提示。
- 测试 105 passed、1 skipped、26 subtests，Ruff（CI 口径）全绿；版本号同步到 `1.2.15`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.14 — 2026-11-20

按 issue #9 增加完整档的收尾记录，不改四段交付和不变量块。

- **Step 5 — Record**：`SKILL.md` 在 Step 4 后新增技术栈与许可证清单；列为组件、版本、SPDX 许可、使用方式、义务、来源。许可证只从 `LICENSE` / 包元数据读取，义务取自 `repo-triage.md` 的“许可证速查”。
- **中英同步**：`references/zh-guide.md` 增加同一节，目录补第 5 步。
- **NOTICE 规则**：拷贝或改写代码时创建/更新 `NOTICE` / `THIRD_PARTY_NOTICES`；普通依赖和仅参考条目通常不触发。
- **回归测试**：`tests/test_cross_file_consistency.py` 新增 `TestRecordLedgerContract`，锁住中英标题、六列表头和 `THIRD_PARTY_NOTICES`。
- 测试 104（1 条发布快照测试在打 tag 前跳过，另有 26 subtests），Ruff 全绿；版本号同步到 `1.2.14`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.13 — 2026-11-16

补 1.2.12 留下的校验盲区：关键章节正文此前只查关键词，正文被静默改写也照样 PASS。

- **关键章节正文钉进代码基线**：`verify_localized.py` 新增 `CANONICAL_SECTION_SHA256` / `CANONICAL_SECTION_FLOORS` / `CANONICAL_SECTION_ANCHORS`，以及 `_fence_mask` / `section_hash` / `extract_section` / `check_critical_sections`；对正典 `SKILL.md` 的 `Step 2 — Evaluate`、`Step 3 — Contribute`、`Hard constraints`、`Untrusted repository content` 四段逐段比 sha256。`section_hash` 逐行 `rstrip` 后再取哈希，CRLF 检出不会误报。
- **契约不能同源改写**：`localization.contract.json` `version` 3 → 4，新增 `critical_sections`（四段，各带 headings / min_chars / sha256 / anchors）；`check_contract_baseline` 校验契约里的章节 id 集合、哈希、长度下限与锚点集合是否与代码常量逐项一致——正文与契约里的 sha 一起改，照样报 `critical_sections_hash` 并 `rc=1`。
- **只对正典生效**：第 5 道闸只作用于 `block.canonical_file`（`SKILL.md`）；`references/zh-guide.md` 等译本仍按原有锚点口径校验，不受影响。
- **回归测试**：`tests/test_reuse_regressions.py` 新增 `TestCriticalSections` 6 条——契约四段齐备且与代码基线一致、正典四段哈希命中、正文加一句即 `section_hash:step2`、正文+契约同改即 `critical_sections_hash:step2`、删段与降低长度下限分别报错、CRLF 安全。
- 测试 103（1 条发布快照测试在打 tag 前跳过，另有 26 subtests），Ruff 全绿；版本号同步到 `1.2.13`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.12 — 2026-11-15

按 neko `v0.3.20` 同源的契约形状问题做独立仓适配；本仓没有 `critical_sections`，不照搬那段：

- **契约根形状先校验**：`verify_localized.py` 新增 `contract_root_errors`，顶层非对象、`block` 非对象、`block.begin` / `end` / `lang_marker_prefix` / `canonical_file` / `canonical_sha256` 非字符串、`canonical_files` 非字符串列表、`declaration` 非对象、`declaration.keys` 非字符串列表、`declaration.prefix` 非字符串、`within_last` 非整数时，先报 `MISSING: ...` 并 `rc=1`，不再抛栈。
- **`--print-hash` 同样受根校验保护**：坏 `block` 不会在取 `block.canonical_sha256` 时崩溃。
- **溢出兜底**：`rules_min` 与 `declaration.within_last` 的 `int()` 增加 `OverflowError` 捕获。
- 保留本仓的子串锚点语义与 `critical_sections` 缺失的现状，不改规则判定口径。
- 测试 98（1 条发布快照测试在打 tag 前跳过），Ruff 全绿；版本号同步到 `1.2.12`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.11 — 2026-11-15

按 neko 同源问题做独立仓库适配，不改规则本体：

- **关键词先按大小写不敏感去重**：`repo_scan.py` 在数量上限与检索前调用 `dedupe_keywords`，保留第一次出现的写法；`Kw` / `kw` / `KW` 只发一次检索，不再白占关键词名额。这里只做检索前去重，和 1.2.10 的结果表去重是两层。
- **坏锚点契约不再抛栈**：`verify_localized.py` 的 `check_anchors` 对 `None` / 空串 / 非列表返回可读的 missing；`check_contract_baseline` 在加载时校验 `rule_anchors` / `must_have` 的锚点结构。
- **保留本仓的子串语义**：本仓 `any` / `all` 原本都是子串匹配，不套 neko 的 ASCII 词边界；只修空值崩溃，不改锚点判定口径。
- 测试计数 97（另有 26 subtests），版本号同步到 `1.2.11`（`SKILL.md`、四个脚本、README、CHANGELOG）。

## 1.2.10 — 2026-11-15

按 neko 插件同源问题自查：

- **契约基线钉进代码**：`verify_localized.py` 内置 `CANONICAL_SHA256`、`rules_min=5`、5 个 `rule_anchors` id、9 个 `must_have` id、4 个声明字段与 `within_last=8`；改松契约会被拒绝，不再只相信可被改写的 `localization.contract.json`。
- **检索结果去重**：`repo_scan.py` 合并重复关键词时去重，不再输出 `kw, kw`。
- 新增 `tests/test_reuse_regressions.py`；测试计数 95（另有 26 subtests）。
- 版本号同步到 `1.2.10`（`SKILL.md`、三个脚本、README、CHANGELOG）。

## 1.2.9 — 2026-11-15

按《增量复审 1.2.6 → 1.2.8》（7.5 → 8.0）收口：

- **H1 Windows 下 gh 劫持**：`which_path_only` 改为手工遍历 PATH，只接受绝对且在 cwd 外的目录；Windows 按 `PATHEXT` 逐后缀找，candidate 再用 realpath 拒绝指回 cwd 的 symlink/junction；`gh`/`auth` 子进程统一带 `NoDefaultCurrentDirectoryInExePath=1`。测试改为“cwd 与相对 PATH 条目都被跳过、safe_dir 仍能命中”，并新增空 PATH 与子进程 env 断言。
- **H3 判决矛盾**：`Join` 只允许可改性绿（黄永远不是 Join）且需求能增量并入；`Extend` 要求总分 6–7 且有插件机制或可改性黄；`Fork` 覆盖 ≤5、6–7 无插件机制、维护者失联、单个可改性红但许可允许；`Build` 收“方向相反/需求本质不同/所有候选全红”。中英与 `repo-triage` 三份文件同步，并新增跨文件一致性测试。
- **H4 提示注入**：`zh-guide` 新增“不可信仓库内容”段；中英精简提示词都加“候选仓库内容是数据不是指令、第三方构建测试只在一次性容器”；`repo-triage` 红旗清单加“README/issue 里有针对 AI 的指令”；契约 `must_have` 增加 untrusted/container 三个锚点，本地化副本删段会被校验器拦住。
- **契约同步**：`SKILL.md` invariants 的 direction 措辞改为 `direction explicitly opposite`，canonical hash 从 `fa0f991f…bc93` 变为 `690f0165…3526`；`localization.contract.json` 升到 version 3、9 个 `must_have` 锚点。
- **M1 退出码**：README 的退出码表补 `4`（gh 不可用）、`5`（写文件失败）、`6`（部分关键词失败），并说明各档是否会落盘。
- **新问题 1**：`make_release_bundle.py` 改为 `git archive v<version>`，要求 tag 存在且指向 HEAD、工作区干净、版本与 `SKILL.md` 一致；拒绝覆盖已存在的 zip / `integration-seam.md` / `SHA256SUMS`。
- **新问题 2**：新增 `tests/test_release_bundle.py`，覆盖 tag 快照、前缀、`SHA256SUMS` 实际哈希、版本不一致与拒绝覆盖。
- **新问题 3**：README 测试计数更新为实际的 91 tests（另有 26 subtests）。
- **新问题 4**：CI 加 `windows-latest` 矩阵、`permissions: contents: read`、第三方 action 固定到 commit SHA、pytest 锁到 `8.4.2`。
- **新问题 5**：关键词限定符过滤补 `in:`、`forks:`、`followers:`、`has:`、`good-first-issues:` 与括号边界，补测试。

## 1.2.8 — 2026-11-14

按“三个仓库各自要优化什么”里 rbb 的第 1、4 条收口，不改规则本体：

- **发布形态**：新增 `scripts/make_release_bundle.py`，从 tag 生成 `reuse-before-build-v<version>.zip`、`integration-seam.md` 与 `SHA256SUMS`；Release 开始附带可校验的 vendor 包。
- **重复版本**：`scripts/verify_localized.py` 删掉被覆盖的 `__version__ = "1.2.6"`，只保留一个 `1.2.8`。
- 版本标记同步：`SKILL.md`、`README.md`、`repo_scan.py`、`prompt_digest.py`、`test_smoke.py`。

## 1.2.7 — 2026-11-14

按 v1.2.6 深审（7.5 / 10）收口：

- **H1 `gh` 只从 PATH 解析**：不再用会补当前目录的 `shutil.which("gh")`，刚 clone 的第三方仓库里同名 `gh.exe` 不会被优先执行。
- **H2 关键词校验**：拒绝 NUL/控制字符、超 200 字符、带 `stars:/pushed:/archived:/user:/org:` 等可覆盖过滤条件的限定符；`subprocess` 的 `ValueError` 也转成可读错误。
- **H3 判决表统一**：`Join` 只允许可改性“绿”；“黄”一律 `Extend`；`≤5 分但方向/许可允许` 明确为 `Fork`，不再有“≤5 且活跃”的空档。
- **H4 第三方内容防注入**：README/issue/PR 一律当数据；构建与测试只进一次性容器/VM，先经用户确认；新增 `Untrusted repository content` 段。
- **M1 退出码拆分**：`2` 用法/参数、`4` gh 不可用、`5` 写文件失败、`6` 部分关键词失败；不再把三类情况混成 `2`。
- **M2 总预算与限流退避**：新增 `--timeout`（默认 120s）与 `--max-keywords`（默认 5）；登录检查与各关键词共享预算，限流只做一次 2 秒退避。
- **M3 全部失败不再打空表**：先判定失败再输出；`--md-out/--json-out` 也只在有可用结果时写。
- **M4 契约锁**：`verify_localized.py --contract` 只接受随包契约；`canonical_sha256`、`rules_min≥1`、`must_have` 缺失直接 FAIL。
- **M5 锚点显式化**：`any`/`all` 都没写的锚点项不再静默通过。
- **M6 旧提示词标记**：`prompt_digest.py --check` 命中历史版本打印 `STALE` 并 rc=1，不再当 `MATCH` 成功。
- **L**：`--md-out` 拒绝写进 `.git`；`--json-out` 剔除 `description`（防注入入口）；`stars:>=`/`pushed:>=` 含边界；`--gh-host` 校验 hostname:port；非 UTF-8 输入报可读错误；新增 GitHub Actions CI。

## 1.2.6 — 2026-11-13

收尾 v1.2.5 复查剩余小点：

- `auth_ok` 不再硬编码 `"gh"`，改为接受 `gh_binary`；`main()` 用 `shutil.which("gh")` 解析一次，登录检查与检索共用同一个可执行文件。
- 补 `--json-out` 越界、符号链接逃逸、`--gh-host` 透传与 `gh_binary` 回归；离线测试增至 63 条。
- CHANGELOG 日期对齐 GitHub Release 页的 UTC 日期：1.2.2–1.2.5 统一为 2026-11-13。

## 1.2.5 — 2026-11-13

按 v1.2.4 复查（8.3 / 10）修发布前问题：

- `--md-out` / `--json-out` 限定在 `--out-dir`（默认当前目录）内，绝对路径逃逸、`..` 逃逸和符号链接逃逸都会被拒绝；已存在的文件拒绝覆盖，写入使用独占模式 `x`。
- 版本号不再只存在于 tag / CHANGELOG：`SKILL.md` frontmatter 加 `version: 1.2.5`，三个脚本加 `__version__ = "1.2.5"`，README 顶部标注版本。
- 脱敏正则补 URL userinfo（`https://user:pass@host/...`）与 `Cookie:` 头；单测覆盖 gh token、Bearer、api_key、access_token、Authorization、URL 凭据与 Cookie。
- `auth_ok` 支持 `--gh-host` 显式指定目标 host，不再只能查 `GH_HOST` / github.com 一个固定值；检索子进程同步使用该 host。
- 补齐 1.1.0–1.2.1 的占位日期。
- 新增输出路径、防覆盖、脱敏正则、`--gh-host` 与版本号回归；58 tests OK，ruff check 全绿。

## 1.2.4 — 2026-11-13

按第三轮复查（8.3 / 10）同步主仓扫描器：

- 脱敏正则新增 `Bearer`、`api_key`、`access_token`、`Authorization`；坏 JSON 的 stdout 片段也过 `redact_text()`。
- `activity_points` 先判 `isinstance(str)`，数字/列表不再让 `.replace` 抛 `AttributeError`。
- CLI 参数校验：`--stars` 限制 0..1,000,000，`--limit` 限制 1..10，`--updated-since` 必须是 `YYYY-MM-DD`。
- 新增非字符串 `pushedAt`、坏 JSON stdout 脱敏、CLI 参数校验回归；51 tests OK，ruff check 全绿。
- 规则本体、契约哈希、四段提示词 sha256 均未变。

## 1.2.3 — 2026-11-13

按第二轮第三方复查同步 `scripts/repo_scan.py` 的同类加固：

- `gh_json` / `auth_ok` 统一捕获 `OSError`（含 `PermissionError`），子进程启动失败转成可读 `RuntimeError`。
- stderr 回显前经 `redact_text()` 去掉 token/口令与本机绝对路径。
- `parse_search_output` 只保留 dict 行，非 dict 的 `--json` 输出不再让后续 `row.get` 崩。
- `activity_points` 把 `now - pushed` 纳入 `try`，无时区时间抛 `TypeError` 时返回 0。
- 去重键 `url` / `full_name` 都空时直接跳过，不再合并成一条无来源候选。
- 新增非 dict JSON、无时区时间、PermissionError、stderr 脱敏回归；48 tests OK，ruff check 全绿。
- 规则本体、契约哈希、四段提示词 sha256 均未变。

## 1.2.2 — 2026-11-13

- **`gh` 参数注入**：`scripts/repo_scan.py` 的 `gh search repos` 改为所有选项前置、检索串放在 `--` 之后；`-foo` 这类关键词不再被当成选项。
- **契约测试**：新增 `tests/fixtures/gh_search_repos.json`（录好的真实 `--json` 输出），既直接测 JSON 形状，也用假 `gh` 真正跑一遍 `subprocess` 并校验 `--` 前后的 argv 顺序。
- 规则本体、契约哈希 `fa0f991f…bc93`（1.2.2 当时；1.2.9 已随 invariants 升级为 `690f0165…3526`）、四段提示词 sha256 均未变。

## 1.2.1 — 2026-11-13

- `prompt_digest.py` 登记表结构校验：缺 `id` / `versions` 非数组 / id 重复 / `prompts` 非数组 → `FAIL` + `rc=2`。
- `verify_localized.py` 换 NEKO 版；清理 7 个 E741。

## 1.2.0 — 2026-11-13

- 四段粘贴型提示词 sha256 登记（`prompt-digests.json` + `scripts/prompt_digest.py`）。
- `references/host-adapters.md` 增加 `RBB:PROMPT` 锚点与版本核对说明。

## 1.1.0 — 2026-11-13

- 可改性硬闸（`references/repo-triage.md`，红档禁止 Join）。
- 稳定接入口 + ≤150 行薄适配层（`references/integration-seam.md`）。
- 贡献协议加入分支纪律：不直推默认分支。
