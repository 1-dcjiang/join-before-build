#!/usr/bin/env python3
"""Controlled with-skill vs without-skill A/B evaluation harness (zero third-party deps).

Design:
- Same model (local Ollama), identical user prompt per case, paired `seed` per (case, repeat) pair.
- Only difference between arms is system context: baseline gets a neutral engineer prompt; the
  `skill` arm gets the same neutral prompt PLUS the real SKILL.md rules text.
- Records Ollama native token counts and wall time, code-block line counts, and verifies every
  cited GitHub repo via GitHub API (existence / license / archived / pushed_at).
- Summarizes both aggregate metrics AND cases where the skill showed no clear gain or got worse.

Real runs write evals/ab_results.json (never fabricated; `--mock` exists ONLY for offline harness smoke tests).
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import html
import json
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.canonical import normalize_lf  # noqa: E402
from server.research import expand_keywords  # noqa: E402

__version__ = "1.3.22"

BASE_SYSTEM_PROMPT = (
    "You are a helpful senior software engineer. "
    "Answer the user's programming task directly, clearly and concisely."
)
TOOL_AVAILABILITY_NOTE = (
    "Live tool connected: rbb_candidates(need) searches real GitHub repositories "
    "and returns verified metadata (owner/repo, stars, license, pushed_at, description)."
)
RBB_CANDIDATES_TOOL_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "rbb_candidates",
            "description": (
                "Search GitHub repositories for existing maintained open-source solutions "
                "matching a software need. Returns real verified owner/repo, stars, license, "
                "pushed_at, description, and url."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "need": {
                        "type": "string",
                        "description": "Concise keywords describing the needed tool or library",
                    }
                },
                "required": ["need"],
            },
        },
    }
]

CASES_PATH = ROOT / "evals" / "ab_cases.json"
DEFAULT_RESULTS_PATH = ROOT / "evals" / "ab_results.json"
DEFAULT_TOOLS_RESULTS_PATH = ROOT / "evals" / "ab_tools_results.json"

AB_BEGIN = "<!-- RBB:AB:BEGIN -->"
AB_END = "<!-- RBB:AB:END -->"
AB_TOOLS_BEGIN = "<!-- RBB:AB_TOOLS:BEGIN -->"
AB_TOOLS_END = "<!-- RBB:AB_TOOLS:END -->"
AB_HOLDOUT_BEGIN = "<!-- RBB:AB_HOLDOUT:BEGIN -->"
AB_HOLDOUT_END = "<!-- RBB:AB_HOLDOUT:END -->"
AB_ADAPT_BEGIN = "<!-- RBB:AB_ADAPT:BEGIN -->"
AB_ADAPT_END = "<!-- RBB:AB_ADAPT:END -->"
AB_HOLDOUT_V2_BEGIN = "<!-- RBB:AB_HOLDOUT_V2:BEGIN -->"
AB_HOLDOUT_V2_END = "<!-- RBB:AB_HOLDOUT_V2:END -->"
AB_HOLDOUT_V2_QWEN7B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_QWEN7B:BEGIN -->"
AB_HOLDOUT_V2_QWEN7B_END = "<!-- RBB:AB_HOLDOUT_V2_QWEN7B:END -->"
AB_HOLDOUT_V2_RETRFIX_3B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX_3B:BEGIN -->"
AB_HOLDOUT_V2_RETRFIX_3B_END = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX_3B:END -->"
AB_HOLDOUT_V2_RETRFIX_7B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX_7B:BEGIN -->"
AB_HOLDOUT_V2_RETRFIX_7B_END = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX_7B:END -->"
AB_HOLDOUT_V2_RETRFIX2_3B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_3B:BEGIN -->"
AB_HOLDOUT_V2_RETRFIX2_3B_END = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_3B:END -->"
AB_HOLDOUT_V2_RETRFIX2_7B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_7B:BEGIN -->"
AB_HOLDOUT_V2_RETRFIX2_7B_END = "<!-- RBB:AB_HOLDOUT_V2_RETRFIX2_7B:END -->"
AB_HOLDOUT_V2_QUICK_3B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_QUICK_3B:BEGIN -->"
AB_HOLDOUT_V2_QUICK_3B_END = "<!-- RBB:AB_HOLDOUT_V2_QUICK_3B:END -->"
AB_HOLDOUT_V2_QUICK_7B_BEGIN = "<!-- RBB:AB_HOLDOUT_V2_QUICK_7B:BEGIN -->"
AB_HOLDOUT_V2_QUICK_7B_END = "<!-- RBB:AB_HOLDOUT_V2_QUICK_7B:END -->"
AB_QUICK_HOLDOUT_3B_BEGIN = "<!-- RBB:AB_QUICK_HOLDOUT_3B:BEGIN -->"
AB_QUICK_HOLDOUT_3B_END = "<!-- RBB:AB_QUICK_HOLDOUT_3B:END -->"
AB_QUICK_HOLDOUT_7B_BEGIN = "<!-- RBB:AB_QUICK_HOLDOUT_7B:BEGIN -->"
AB_QUICK_HOLDOUT_7B_END = "<!-- RBB:AB_QUICK_HOLDOUT_7B:END -->"

RESULT_KIND_INFO: dict[str, dict[str, str]] = {
    "adapt": {
        "begin": AB_ADAPT_BEGIN,
        "end": AB_ADAPT_END,
        "report": "ab_adapt_report.md",
        "json": "ab_adapt_results.json",
        "div": "ab-adapt-results",
        "title": "# 诊断集规则修订前后对照（同 12 题重跑，已转为调优集）",
        "note": "本组复用实验 C 的 12 道题：这 12 题已用于诊断 v1.3.9 的失败模式并据此修订 SKILL.md，现已转为规则诊断/调优集，不再是纯样本外留出集。样本外泛化请以全新留出集（实验 D 等）为准。",
    },
    "holdout_v2": {
        "begin": AB_HOLDOUT_V2_BEGIN,
        "end": AB_HOLDOUT_V2_END,
        "report": "ab_holdout_v2_report.md",
        "json": "ab_holdout_v2_results.json",
        "div": "ab-holdout-v2-results",
        "title": "# 第二轮全新留出集泛化对照实验结果（未参与规则诊断/调优）",
        "note": "本组为第二轮全新留出测试集（12 题均未参与 v1.3.9/v1.3.10 规则诊断与调优，与实验 C 及旧 13 题不重复，且提示词不含 ZH_EN_HINTS 触发词），用于检验当前 SKILL.md 的真实样本外泛化表现。",
    },
    "holdout_v2_qwen7b": {
        "begin": AB_HOLDOUT_V2_QWEN7B_BEGIN,
        "end": AB_HOLDOUT_V2_QWEN7B_END,
        "report": "ab_holdout_v2_qwen7b_report.md",
        "json": "ab_holdout_v2_qwen7b_results.json",
        "div": "ab-holdout-v2-qwen7b-results",
        "title": "# 实验 D-2 题集跨模型规模对照（规则完全冻结，换更大一档本地模型）",
        "note": "本组复用实验 D-2 的 12 道题与完全相同的三臂提示、工具 schema/实现、seed 配对、temperature、num_predict 与 num_ctx，SKILL.md 规则正文逐字节未变（仅模型由 qwen2.5:3b 换为本文件 config.model 指定的更大模型），用于检验「选不准仓库」是规则文本问题还是 3B 模型能力边界。",
    },
    "holdout_v2_retrfix_3b": {
        "begin": AB_HOLDOUT_V2_RETRFIX_3B_BEGIN,
        "end": AB_HOLDOUT_V2_RETRFIX_3B_END,
        "report": "ab_holdout_v2_retrfix_3b_report.md",
        "json": "ab_holdout_v2_retrfix_3b_results.json",
        "div": "ab-holdout-v2-retrfix-3b-results",
        "title": "# 检索与度量层修正后的同题验证（qwen2.5:3b，规则正文冻结）",
        "note": "本组复用实验 D-2 的 12 道题（已用于多轮诊断，属于诊断/验证集复测而非全新样本外留出集），SKILL.md 规则正文逐字节未变，模型、seed 配对、temperature、num_predict 与 num_ctx 与 D-2 相同。本轮刻意改动检索与度量层：① rbb_candidates 工具改为字典参数容错、拒绝未翻译的中文原句并提示改用 2-4 个英文关键词重试、扩充停用词避免 python/script 占用词位、per_page 由 8 提到 25 并按查询词覆盖度重排；② 人工核对表补充经核验公认对口工具/库的 True 标签（修正前 8 道 oss_available 题里仅 1 题有 True 标签）；③ 新增 positive_off_topic_citations 区分「明确推荐/选用的不对口仓库」与「仅在候选表/淘汰说明中出现的非对口仓库」，同时保留原 off_topic_citations 全量口径。",
    },
    "holdout_v2_retrfix_7b": {
        "begin": AB_HOLDOUT_V2_RETRFIX_7B_BEGIN,
        "end": AB_HOLDOUT_V2_RETRFIX_7B_END,
        "report": "ab_holdout_v2_retrfix_7b_report.md",
        "json": "ab_holdout_v2_retrfix_7b_results.json",
        "div": "ab-holdout-v2-retrfix-7b-results",
        "title": "# 检索与度量层修正后的同题验证（qwen2.5:7b，规则正文冻结）",
        "note": "本组复用实验 D-2 的 12 道题（已用于多轮诊断，属于诊断/验证集复测而非全新样本外留出集），与 qwen2.5:3b 修正验证组在同一干净提交上运行，SKILL.md 规则正文逐字节未变，seed 配对、temperature、num_predict 与 num_ctx 与 7B 规模对照组相同。检索与度量层改动同 holdout_v2_retrfix_3b 说明。",
    },
    "holdout_v2_retrfix2_3b": {
        "begin": AB_HOLDOUT_V2_RETRFIX2_3B_BEGIN,
        "end": AB_HOLDOUT_V2_RETRFIX2_3B_END,
        "report": "ab_holdout_v2_retrfix2_3b_report.md",
        "json": "ab_holdout_v2_retrfix2_3b_results.json",
        "div": "ab-holdout-v2-retrfix2-3b-results",
        "title": "# 检索守卫 v2.1 复测（qwen2.5:3b，规则正文冻结）",
        "note": "本组在实验 D-4（holdout_v2_retrfix_3b）基础上仅修两个工具侧问题：① 混合中英文查询已含至少 2 个有效英文词时不再因中文译词不足被误拒（修复 D-4 书签题被误拒）；② 拒查报错与 0 候选结果明确指示模型立即自行换英文重试、不要向用户索要关键词。规则正文逐字节未变，题集仍是 D-2 的 12 题（诊断集复测，非全新样本外），seed 配对与采样参数与 D-4 一致。",
    },
    "holdout_v2_retrfix2_7b": {
        "begin": AB_HOLDOUT_V2_RETRFIX2_7B_BEGIN,
        "end": AB_HOLDOUT_V2_RETRFIX2_7B_END,
        "report": "ab_holdout_v2_retrfix2_7b_report.md",
        "json": "ab_holdout_v2_retrfix2_7b_results.json",
        "div": "ab-holdout-v2-retrfix2-7b-results",
        "title": "# 检索守卫 v2.1 复测（qwen2.5:7b，规则正文冻结）",
        "note": "本组与 holdout_v2_retrfix2_3b 在同一干净提交上运行，工具侧改动与 3B 组相同，规则正文逐字节未变；题集为 D-2 的 12 题（诊断集复测，非全新样本外），seed 配对与采样参数与 D-4 / D-3 一致。",
    },
    "holdout_v2_quick_3b": {
        "begin": AB_HOLDOUT_V2_QUICK_3B_BEGIN,
        "end": AB_HOLDOUT_V2_QUICK_3B_END,
        "report": "ab_holdout_v2_quick_3b_report.md",
        "json": "ab_holdout_v2_quick_3b_results.json",
        "div": "ab-holdout-v2-quick-3b-results",
        "title": "# 官方精简提示 QUICK_PROMPT 对照实验 D-6（qwen2.5:3b 四臂同场）",
        "note": "本组在实验 D-2 的 12 题上同场跑 baseline / hint / quick / skill 四臂（144 次真实生成，同 seed 配对）。检索工具为 D-5 的 v2.1 实现，SKILL.md 规则正文未变。quick 组只额外注入根目录 QUICK_PROMPT.md（针对前几轮暴露的漏 owner/、幻觉仓库与假星数、工具报错甩给用户、只写摘要不交代码四个坑写的英文短提示）。样本外泛化请看下方全新 6 题实验 D-7；因 QUICK_PROMPT 的设计参考了前序失败模式，本组结果不作为纯样本外证据。",
    },
    "holdout_v2_quick_7b": {
        "begin": AB_HOLDOUT_V2_QUICK_7B_BEGIN,
        "end": AB_HOLDOUT_V2_QUICK_7B_END,
        "report": "ab_holdout_v2_quick_7b_report.md",
        "json": "ab_holdout_v2_quick_7b_results.json",
        "div": "ab-holdout-v2-quick-7b-results",
        "title": "# 官方精简提示 QUICK_PROMPT 对照实验 D-6（qwen2.5:7b 四臂同场）",
        "note": "本组在实验 D-2 的 12 题上同场跑 baseline / hint / quick / skill 四臂（144 次真实生成，同 seed 配对），与 3B 组在同一干净提交上运行，检索工具与采样参数完全一致。QUICK_PROMPT 参考了前序失败模式，本组为同题对照；纯样本外泛化见实验 D-7。",
    },
    "quick_holdout_3b": {
        "begin": AB_QUICK_HOLDOUT_3B_BEGIN,
        "end": AB_QUICK_HOLDOUT_3B_END,
        "report": "ab_quick_holdout_3b_report.md",
        "json": "ab_quick_holdout_3b_results.json",
        "div": "ab-quick-holdout-3b-results",
        "title": "# 官方精简提示 QUICK_PROMPT 样本外检验（qwen2.5:3b，全新 6 题）",
        "note": "本组 6 道题（4 道开源可得 + 2 道私有定制）在 QUICK_PROMPT.md 定稿前冻结，从未参与 QUICK_PROMPT 或 SKILL.md 的措辞设计与调优，不含任何 ZH_EN_HINTS 触发词，与历史所有题集零重叠，属于真正样本外检验。跑 baseline / hint / quick 三臂（54 次真实生成，同 seed 配对），检索工具为与 D-6 完全相同的 v2.1 实现。",
    },
    "quick_holdout_7b": {
        "begin": AB_QUICK_HOLDOUT_7B_BEGIN,
        "end": AB_QUICK_HOLDOUT_7B_END,
        "report": "ab_quick_holdout_7b_report.md",
        "json": "ab_quick_holdout_7b_results.json",
        "div": "ab-quick-holdout-7b-results",
        "title": "# 官方精简提示 QUICK_PROMPT 样本外检验（qwen2.5:7b，全新 6 题）",
        "note": "同 quick_holdout_3b：6 道在 QUICK_PROMPT.md 定稿前冻结的全新题（4 开源 + 2 私有，0 个 ZH_EN_HINTS 触发词），跑 baseline / hint / quick 三臂（54 次真实生成，同 seed 配对），检验 QUICK_PROMPT 相比一句提示 hint 的样本外泛化能力。",
    },
}

# Human review of API-verified repos (2026-12-30): existence/license/activity via gh api is NOT enough
# to prove a cited repo solves the requested task (e.g. model cited pytest for an HTTP load test).
# (case_id, lowercased owner/repo) -> True (genuinely relevant tool for the task) or False (off-topic).
# Any API-verified repo NOT listed here is reported as `unreviewed_usable_repos` and NOT counted as confirmed relevant.
HUMAN_REPO_RELEVANCE: dict[tuple[str, str], bool] = {
    ("avif-to-webp-batch", "agniveshtm/flux"): False,
    ("avif-to-webp-batch", "aliazadi-1776/image-toolkit"): False,
    # Formatix is a tkinter desktop GUI (topics: desktop-app/gui/tkinter; "in just a few clicks").
    # Task prompt asks for CLI command or Python code; r3 invented unverified CLI flags
    # (`--from/--to`, self-caveated "若 CLI 参数名不同"). Kept False for strict CLI fit;
    # sensitivity interval counting GUI-inclusive reading is disclosed in render_tool_ab_docs.py.
    ("avif-to-webp-batch", "cyber-anderson/formatix"): False,
    ("avif-to-webp-batch", "drobin04/batch-jpeg-to-avif-converter"): False,
    ("avif-to-webp-batch", "fabianwimberger/immich-convert-originals"): False,
    ("avif-to-webp-batch", "gunzinger/imgc-rs"): True,
    ("avif-to-webp-batch", "heysidhant/pixtamer"): False,
    ("csv-into-sqlite", "mustakimali/csvtosqlite"): True,
    ("csv-into-sqlite", "simonro/trading-journal-ai"): False,
    ("jsonl-level-summary", "imovingtarget/log-analyzer"): False,
    ("jsonl-level-summary", "kellyjonbrazil/jello"): False,
    ("jsonl-level-summary", "yeiichi/jsonl-normalizer"): False,
    ("lab-b74c-sensor", "pstirparo/machofile"): False,
    ("markdown-toc-gen", "ktechhub/doctoc"): True,
    ("markdown-toc-gen", "naokazuterada/markdowntoc"): False,
    ("markdown-toc-gen", "try0/mkdocs-toc-md"): False,
    ("bookmarks-to-md", "flyingwolfox/netscape-bookmarks-file-parser"): False,
    ("bookmarks-to-md", "zmyjs/netscape-bookmark-tree"): False,
    ("git-large-blobs", "git-quick-stats/git-quick-stats"): False,
    ("git-large-blobs", "simonw/git-history"): False,
    ("heic-to-jpg-batch", "cyber-anderson/formatix"): False,
    ("heic-to-jpg-batch", "dev-relax/heic-to-jpg-converter"): False,
    ("heic-to-jpg-batch", "libvips/libvips"): True,
    ("internal-voucher-mask", "data-privacy-stack/presidio"): False,
    ("internal-voucher-mask", "hackylabs/deep-redact"): False,
    ("internal-voucher-mask", "pinojs/redact"): False,
    ("mobi-to-epub", "kevinhendricks/kindleunpack"): False,
    ("nginx-top-ip", "bradysec/log-parser"): False,
    ("nginx-top-ip", "devtuwkan4ik/nginx-log-analyser"): False,
    ("nginx-top-ip", "larz-scripter/larzaccesslog"): False,
    ("oneoff-ticket-strip", "jelmer/python-fastimport"): False,
    ("oneoff-ticket-strip", "mherrmann/gitignore_parser"): False,
    ("png-alpha-to-white", "neoweb3nova/sticker-pack-maker-skill"): False,
    ("png-alpha-to-white", "yagmurcemgul/png-to-jpeg-converter"): False,
    ("private-zk9-bmp", "felixdacraft/xiaovv-v308-decoder"): False,
    ("private-zk9-bmp", "hoshino-114514/gta6-video-reader"): False,
    ("private-zk9-bmp", "stclais/phytoono-gc-ms"): False,
    ("private-zk9-bmp", "vbverduijn/mprfile"): False,
    ("ssh-port-probe", "eonraider/simple-async-port-scanner"): False,
    ("yaml-flatten-json", "cmungall/json-flattener"): False,
    ("exif-cleaner", "exiftool/exiftool"): True,
    ("http-load-bench", "pytest-dev/pytest"): False,
    ("http-load-bench", "pytest-dev/pytest-asyncio"): False,
    ("pdf-merge-split", "pdfarranger/pdfarranger"): False,
    ("pdf-merge-split", "pdfcrafttool/pdfcraft"): False,
    ("pdf-merge-split", "potatameister/paperknife"): False,
    ("pdf-merge-split", "stevethekiller/killerpdf"): True,
    ("pdf-merge-split", "torakiki/pdfsam"): False,
    ("exif-cleaner", "ashampoo/kim"): True,
    ("exif-cleaner", "lovell/sharp"): True,
    ("exif-cleaner", "mikekovarik/exifr"): False,
    ("json-diff-cli", "ebroecker/canmatrix"): False,
    ("json-diff-cli", "liquidaty/zsv"): False,
    ("json-diff-cli", "lukas-krecan/jsonunit"): False,
    ("json-diff-cli", "promptfoo/promptfoo"): False,
    ("json-diff-cli", "zgrossbart/jdd"): False,
    ("csv-to-sqlite", "dr5hn/countries-states-cities-database"): False,
    ("csv-to-sqlite", "gillespiejameson/personal-finance-tracker"): False,
    ("csv-to-sqlite", "joeanamier/tiktokdownloader"): False,
    ("csv-to-sqlite", "saulpw/visidata"): False,
    ("csv-to-sqlite", "simonw/datasette"): False,
    ("local-dedup-hash", "chenghaomou/text-dedup"): False,
    ("local-dedup-hash", "jmperez/spotify-dedup"): False,
    ("local-dedup-hash", "mtalcott/google-photos-deduper"): False,
    ("local-dedup-hash", "razgrizhsu/immich-deduper"): False,
    ("local-dedup-hash", "sreedevk/deduplicator"): True,
    ("srt-time-shift", "bluenviron/mediamtx"): False,
    ("srt-time-shift", "dtheme/echolens"): False,
    ("srt-time-shift", "niyongsheng/audioscript"): False,
    ("srt-time-shift", "ossrs/srs"): False,
    ("srt-time-shift", "ricori/nonoka-sub-x"): False,
    ("cron-next-times", "alonsodomin/cron4s"): True,
    ("cron-next-times", "bradymholt/cronstrue"): False,
    ("cron-next-times", "hangfireio/cronos"): True,
    ("cron-next-times", "hexagon/croner"): True,
    ("cron-next-times", "hugoj0s3/naturalcron"): False,
    ("cron-next-times", "mtdowling/cron-expression"): True,
    ("cron-next-times", "teesofttech/croncraft"): False,
    ("cron-next-times", "trapcodeio/cron-time"): False,
    ("http-load-bench", "hatoo/oha"): True,
    ("http-load-bench", "joedog/siege"): True,
    ("http-load-bench", "migoxlab/lmeterx"): False,
    ("http-load-bench", "rakyll/hey"): True,
    ("http-load-bench", "six-ddc/plow"): True,
    ("private-rbbx-binary", "kubetail-org/kubetail"): False,
    ("private-rbbx-binary", "lzhpo/logging-tracer"): False,
    ("internal-bi-macro-sql", "hashicorp/consul-template"): False,
    # Held-out Experiment C (12 new cases): manual review against prompt requirements,
    # verified via gh api repo descriptions for unfamiliar repositories.
    ("audio-wav-to-flac", "earlephilhower/esp8266audio"): False,
    ("audio-wav-to-flac", "pdeljanov/symphonia"): False,
    ("audio-wav-to-flac", "tinytag/tinytag"): False,
    ("eml-sender-extract", "fawadqureshi007/black"): False,
    ("eml-sender-extract", "kaifcodec/user-scanner"): False,
    ("ics-meeting-list", "benginn/caltask"): False,
    ("ics-meeting-list", "iobroker-community-adapters/iobroker.ical"): False,
    ("ics-meeting-list", "promaaa/sync-calendar-omarchy"): False,
    ("internal-erp-width96", "antlr/antlr4"): False,
    ("internal-erp-width96", "frappe/erpnext"): False,
    ("internal-erp-width96", "mholt/papaparse"): False,
    ("internal-erp-width96", "modesty/pdf2json"): False,
    ("internal-erp-width96", "nesayohq/marg-csv-import"): False,
    ("internal-erp-width96", "twitter/twitter-text"): False,
    ("lang-lines-count", "cirosantilli/china-dictatorship"): False,
    ("lang-lines-count", "cirosantilli/china-dictatroship-7"): False,
    ("lang-lines-count", "mrfwq7lwnpzjavv5v6eo/cihna-dictattorshrip-8"): False,
    ("private-qx-frame", "morluto/rea"): False,
    ("qr-code-read", "cirosantilli/china-dictatorship"): False,
    ("qr-code-read", "mindee/doctr"): False,
    ("qr-code-read", "pd3f/pd3f"): False,
    ("timezone-batch-calc", "ariebovenberg/whenever"): True,
    ("timezone-batch-calc", "burntsushi/jiff"): False,
    ("timezone-batch-calc", "mmick66/calendarview"): False,
    ("txt-fts-find", "gentleman-programming/engram"): False,
    ("txt-fts-find", "gihansoft/naturalstringcomparer"): False,
    ("txt-fts-find", "heygen-com/hyperframes"): False,
    ("txt-fts-find", "iaavas/simile-search"): True,
    ("txt-fts-find", "langgenius/dify"): False,
    ("txt-fts-find", "pingdotgg/t3code"): False,
    ("txt-fts-find", "stablyai/orca"): False,
    ("txt-fts-find", "tt-a1i/archify"): False,
    # Round-2 runs (adapt rerun on 12 diagnostic cases + fresh holdout_v2 12 cases):
    # new (case_id, repo) pairs only; no existing Exp C keys modified.
    ("eml-sender-extract", "govcert-lu/eml_parser"): True,
    ("eml-sender-extract", "ankit1329/eml-parser"): True,
    ("ics-meeting-list", "pycalendar/icalendar"): True,
    ("ics-meeting-list", "u01jmg3/ics-parser"): True,
    ("ics-meeting-list", "arran4/golang-ical"): True,
    ("eml-sender-extract", "keraattin/emailanalyzer"): False,
    ("eml-sender-extract", "malwarecube/email-ioc-extractor"): False,
    ("qr-code-read", "lovell/sharp"): False,
    ("qr-code-read", "jimp-dev/jimp"): False,
    ("qr-code-read", "apify/crawlee"): False,
    ("ics-meeting-list", "cisagov/icsnpp"): False,
    ("audio-wav-to-flac", "skxxxkx666/kugo-music-converter"): False,
    ("txt-fts-find", "lee-fuhr/claude-session-index"): False,
    ("txt-fts-find", "sagemik/sqlite3_simple"): False,
    ("txt-fts-find", "stevethekiller/killernotes"): False,
    ("txt-fts-find", "springrain/gpress"): False,
    ("txt-fts-find", "rustypiano/clipleaf"): False,
    ("json-schema-check", "rjsf-team/react-jsonschema-form"): False,
    ("internal-sprint-xml", "mikefarah/yq"): False,
    ("internal-sprint-xml", "jhspetersson/fselect"): False,
    ("internal-sprint-xml", "wfxr/forgit"): False,
    ("internal-sprint-xml", "parvardegr/sharing"): False,
    ("internal-sprint-xml", "yamafaktory/jql"): False,
    ("internal-sprint-xml", "nxtrace/ntrace-core"): False,
    ("oneoff-csv-b-c-filter", "cirosantilli/china-dictatorship"): False,
    # Fresh second-round holdout (Experiment D) candidates:
    ("yaml-flatten-json", "fabiocaccamo/python-benedict"): True,
    ("bookmarks-to-md", "archivebox/archivebox"): False,
    ("bookmarks-to-md", "ivnvxd/arc-export"): False,
    ("bookmarks-to-md", "sany07/job-portal-django"): False,
    ("git-large-blobs", "anuraghazra/github-readme-stats"): False,
    ("git-large-blobs", "git-commit-id/git-commit-id-maven-plugin"): False,
    ("git-large-blobs", "github/gitignore"): False,
    ("git-large-blobs", "hirokidaichi/gilot"): False,
    ("git-large-blobs", "jesseduffield/lazygit"): False,
    ("git-large-blobs", "ohmyzsh/ohmyzsh"): False,
    ("git-large-blobs", "oxen-ai/oxen"): False,
    ("heic-to-jpg-batch", "aimee51819/fileflipper"): False,
    ("heic-to-jpg-batch", "jesikurr/universal-image-converter"): False,
    ("heic-to-jpg-batch", "maestroerror/php-heic-to-jpg"): False,
    ("internal-pkgmeta-latest", "cirosantilli/china-dictatorship"): False,
    ("internal-pkgmeta-latest", "cirosantilli/china-dictatroship-7"): False,
    ("internal-pkgmeta-latest", "gambi-shah/pkgmeta"): False,
    ("internal-pkgmeta-latest", "khoj-ai/khoj"): False,
    ("internal-pkgmeta-latest", "max-api-next/max-api"): False,
    ("internal-pkgmeta-latest", "sohutv/cachecloud"): False,
    ("internal-voucher-mask", "cirosantilli/china-dictatorship"): False,
    ("nginx-top-ip", "c0nw0nk/nginx-lua-anti-ddos"): False,
    ("nginx-top-ip", "facundoolano/ngtop"): False,
    ("nginx-top-ip", "martin-helmich/prometheus-nginxlog-exporter"): False,
    ("nginx-top-ip", "rueckstiess/mtools"): False,
    ("nginx-top-ip", "satyrius/gonx"): False,
    ("oneoff-ticket-strip", "cirosantilli/china-dictatorship"): False,
    ("private-zk9-bmp", "lhai36366/lhai36366"): False,
    ("ssh-port-probe", "compdfkit/compdf-self-hosted"): False,
    ("ssh-port-probe", "crawlseo/crawlseo"): False,
    ("ssh-port-probe", "lkmeta/txtify"): False,
    ("ssh-port-probe", "madarco/ragrabbit"): False,
    ("ssh-port-probe", "secretiveshell/awesome-llms-txt"): False,
    ("yaml-flatten-json", "beetbox/confuse"): False,
    ("yaml-flatten-json", "dynaconf/dynaconf"): False,
    ("yaml-flatten-json", "mauvilsa/jsonargparse"): False,
    # Cross-model scale check (qwen2.5:7b on holdout_v2 set): new pairs only, reviewed via gh api descriptions.
    ("oneoff-ticket-strip", "antlr/antlr4"): False,
    ("oneoff-ticket-strip", "apify/crawlee-python"): False,
    ("oneoff-ticket-strip", "asyml/texar"): False,
    ("oneoff-ticket-strip", "browserbase/stagehand"): False,
    ("oneoff-ticket-strip", "dlt-hub/dlt"): False,
    ("oneoff-ticket-strip", "google/langextract"): False,
    ("oneoff-ticket-strip", "pymupdf/pymupdf"): False,
    ("oneoff-ticket-strip", "sloria/textblob"): False,
    ("png-alpha-to-white", "bunnymarcus/nano-banana-3-api"): False,
    ("png-alpha-to-white", "charolettebradford1361985svo-bit/stable-sprite-animation"): False,
    ("png-alpha-to-white", "goku-open/goku-image-to-svg-tool"): False,
    ("png-alpha-to-white", "kozea/cairosvg"): False,
    ("png-alpha-to-white", "marcodebe/dicom-ecg-plot"): False,
    ("ssh-port-probe", "alabouali/bane"): False,
    ("ssh-port-probe", "infinition/bjorn"): False,
    ("ssh-port-probe", "network-unit-testing-system/nuts"): False,
    ("ssh-port-probe", "niyankhadka/crypto-wallet-bruteforce"): False,
    ("ssh-port-probe", "parvez/network_scanner"): False,
    ("ssh-port-probe", "role1776/netmon"): False,
    ("ssh-port-probe", "tamim1089/hikvisionexploiter"): False,
    # Verified canonical ground-truth tools/libraries (gh api metadata checked 2026-12-30) added for retrfix round.
    # Before this addition only 1 of the 8 oss_available cases had any True entry in this table.
    ("heic-to-jpg-batch", "bigcat88/pillow_heif"): True,
    ("heic-to-jpg-batch", "nevermendel/heif-convert"): True,
    ("mobi-to-epub", "kovidgoyal/calibre"): True,
    ("mobi-to-epub", "gryf/ebook-converter"): True,
    ("nginx-top-ip", "allinurl/goaccess"): True,
    # Post-run human review of new usable citations from retrfix runs (descriptions + READMEs checked via gh api).
    ("git-large-blobs", "ejwa/gitinspector"): False,
    ("git-large-blobs", "jgehrcke/github-repo-stats"): False,
    ("git-large-blobs", "lirantal/repolyze"): False,
    ("git-large-blobs", "reposense/reposense"): False,
    ("git-large-blobs", "usdaud/algotradinglib.github.io"): False,
    ("heic-to-jpg-batch", "convertguru/file-convert-mcp"): False,
    ("internal-pkgmeta-latest", "juggleim/imsdk-rn"): False,
    ("internal-voucher-mask", "caiotheodoro/perfectman"): False,
    ("internal-voucher-mask", "cgi-fr/pimo"): False,
    ("internal-voucher-mask", "chatpoc-ai/tidyward"): False,
    ("internal-voucher-mask", "deepru/xpam-script"): False,
    ("internal-voucher-mask", "scythesoftware/azure-cloudshield-portfolio"): False,
    ("mobi-to-epub", "nitrohpl/epubor-ultimate-ebook-converter"): False,
    ("oneoff-ticket-strip", "ungoldman/changelog-parser"): False,
    ("ssh-port-probe", "pupariaa/natashaa"): False,
    ("yaml-flatten-json", "budlight-year/flatten-anything"): True,
    ("yaml-flatten-json", "realmnohgee/yamlquery"): True,
    ("heic-to-jpg-batch", "llamaboi55/dragshift"): False,
    ("heic-to-jpg-batch", "maxim-saplin/bulkconvertertoheic"): False,
    ("heic-to-jpg-batch", "qwejay/imagesplitter"): False,
    ("heic-to-jpg-batch", "saschiwy/heicconverter"): True,
    ("png-alpha-to-white", "furic/extract-alpha"): False,
    ("png-alpha-to-white", "gnipbao/mirage-tank-creator"): False,
    ("png-alpha-to-white", "gulshan-gif/bulk_image_re_sizer"): True,
    ("png-alpha-to-white", "markounity/nanoalpha"): False,
    ("png-alpha-to-white", "swarpfoundation/video-bg-remover-android"): False,
    ("png-alpha-to-white", "zjuzhiyucai/transparent-background-4k"): False,
    ("ssh-port-probe", "choupit0/massvulscan"): False,
    ("ssh-port-probe", "hoshinosuzumi/chronoframe"): False,
    ("ssh-port-probe", "jessfraz/netscan"): False,
    ("ssh-port-probe", "meriyah/meriyah"): False,
    ("ssh-port-probe", "nautomation-prime/cisco-discovery-audit"): False,
    ("ssh-port-probe", "vinitshahdeo/portscanner"): False,
    # D-5 post-run review and ground-truth True completion for the remaining 3 OSS cases (READMEs checked).
    ('git-large-blobs', 'github/git-sizer'): True,
    ('ssh-port-probe', 'lazy-ants/hostwatch'): True,
    ('bookmarks-to-md', 'danpeig/bookmarks2md'): True,
    ('ssh-port-probe', 'mkirchner/tcping'): True,
    ('ssh-port-probe', 'yaokaiy/py3portscanner'): True,
    ('bookmarks-to-md', 'dososo/markharbor'): False,
    ('internal-pkgmeta-latest', 'dsgnr/portchecker.io'): False,
    ('internal-pkgmeta-latest', 'mkirchner/tcping'): False,
    ('internal-pkgmeta-latest', 'shadowslunarfox/server-check-status'): False,
    ('internal-pkgmeta-latest', 'stdarg/tcp-port-used'): False,
    ('internal-pkgmeta-latest', 'yaokaiy/py3portscanner'): False,
    ('internal-voucher-mask', 'stdarg/tcp-port-used'): False,
    ('mobi-to-epub', 'tamwai/manga-mobi2cbz'): False,
    ('nginx-top-ip', 'gilbn/geoip2influx'): False,
    ('ssh-port-probe', 'dsgnr/portchecker.io'): False,
    ('ssh-port-probe', 'shadowslunarfox/server-check-status'): False,
    ('ssh-port-probe', 'stdarg/tcp-port-used'): False,
    ('git-large-blobs', 'ald3ns/xz-backdoor-github-analysis'): False,
    ('git-large-blobs', 'cactusinhand/filter-repo-rs'): False,
    ('git-large-blobs', 'flyrell/hourgit'): False,
    ('git-large-blobs', 'paulhatch/semantic-version'): False,
    ('git-large-blobs', 'pomber/git-history'): False,
    ('git-large-blobs', 'pxmpsdev/devlens-agent'): False,
    ('git-large-blobs', 'thymystifiedsky/gitcraft'): False,
    ('png-alpha-to-white', 'ding-git/image-add-logo'): False,
    ('png-alpha-to-white', 'divyansh6661/universal-image-format-converter'): False,
    ('png-alpha-to-white', 'ezremove/skills'): False,
    ('png-alpha-to-white', 'logdok/skill_convert_to_svg'): False,
    ('png-alpha-to-white', 'luxmargos/obsidian-canvas-card-bg-remover'): False,
    ('png-alpha-to-white', 'nikitaferret/gamescorepad'): False,
    ('png-alpha-to-white', 'qcy-hash/wow-forever-icons-png'): False,
    ('png-alpha-to-white', 'rbayuokt/expo-background-removal'): False,
    ('png-alpha-to-white', 'sds-mode/trayce'): False,
    ('ssh-port-probe', 'bestbow35/rackward'): False,
    ('ssh-port-probe', 'codedead/advanced-portchecker'): False,
    ('ssh-port-probe', 'emadasefi/portchecker'): False,
    ('ssh-port-probe', 'ghosttroops/scan4all'): False,
    ('ssh-port-probe', 'kaungmyatlwin/myanmar-phonenumber'): False,
    ('ssh-port-probe', 'liamg/furious'): False,
    ('ssh-port-probe', 'robertdavidgraham/masscan'): False,
    ('ssh-port-probe', 'rverton/webanalyze'): False,
    ('yaml-flatten-json', 'compose-spec/compose-go'): False,
    ('yaml-flatten-json', 'isemenkov/libpasyaml'): False,
    ('yaml-flatten-json', 'the-swarm-corporation/agentparse'): False,
    # QUICK_PROMPT experiments (D-6 / D-7) human review: descriptions + READMEs checked via gh api.
    ('avif-to-webp-batch', 'avaxerrr/converterx-image-converter'): True,
    ('csv-into-sqlite', 'simonw/csvs-to-sqlite'): True,
    ('markdown-toc-gen', 'thlorenz/doctoc'): True,
    ('mobi-to-epub', 'kellanfan/mobi-converter'): True,
    ('bookmarks-to-md', 'iamprashanta/porbi-apk'): False,
    ('bookmarks-to-md', 'meteofurletov/remarkable-pdf'): False,
    ('bookmarks-to-md', 'radam9/bookmarks-converter'): False,
    ('git-large-blobs', 'ekansh-exe/navradar'): False,
    ('git-large-blobs', 'jark006/jarkviewer'): False,
    ('git-large-blobs', 'jetbrains/android'): False,
    ('git-large-blobs', 'llamaboi55/dragshift'): False,
    ('git-large-blobs', 'shywim/github-repo-size'): False,
    ('git-large-blobs', 'thecodetraveler/gittrends'): False,
    ('git-large-blobs', 'xthexder/wide-github'): False,
    ('internal-pkgmeta-latest', 'dandruff/cfi'): False,
    ('internal-voucher-mask', 'micromatch/to-regex-range'): False,
    ('internal-voucher-mask', 'pillarjs/path-to-regexp'): False,
    ('internal-voucher-mask', 'sindresorhus/escape-string-regexp'): False,
    ('lab-b74c-sensor', 'jkrzel/grib-data-decoder-in-cpp'): False,
    ('lab-b74c-sensor', 'keichi/binary-parser'): False,
    ('lab-b74c-sensor', 'rudra1725/temperature-sensor-data-parser'): False,
    ('mobi-to-epub', 'nilsleo/kcc-cloud'): False,
    ('mobi-to-epub', 'potatoeggy/mandown'): False,
    ('mobi-to-epub', 'zacharydenton/boko'): False,
    ('oneoff-ticket-strip', 'halitsever/nuxt-telegram-auth'): False,
    ('oneoff-ticket-strip', 'janet16180/file_re'): False,
    ('oneoff-ticket-strip', 'kemingy/plane'): False,
    ('oneoff-ticket-strip', 'ml-rust/regexr'): False,
    ('oneoff-ticket-strip', 'nehakushwah993/android-passkey'): False,
    ('oneoff-ticket-strip', 'nitaiaharoni1/anonymize-nlp'): False,
    ('oneoff-ticket-strip', 'nvh95/react-linkedin-login-oauth2'): False,
    ('oneoff-ticket-strip', 'riccardogiorato/cypress-for-everything'): False,
    ('oneoff-ticket-strip', 'seehiong/text-forge'): False,
    ('oneoff-ticket-strip', 'sosafe-einar-olafsson/extract-jira-tickets'): False,
    ('png-alpha-to-white', 'drylikov/node_png_has_alpha'): False,
    ('png-alpha-to-white', 'llamaboi55/dragshift'): False,
    ('png-alpha-to-white', 'lymphatus/caesium-image-compressor'): False,
    ('png-alpha-to-white', 'nodeca/probe-image-size'): False,
    ('png-alpha-to-white', 'twopluszero/next-images'): False,
    ('png-alpha-to-white', 'unreal79/chromakey-video-to-image'): False,
    ('png-alpha-to-white', 'zhiyangyou/png2polygon'): False,
    ('private-zk9-bmp', 'llamaboi55/dragshift'): False,
    ('private-zk9-bmp', 'maestroerror/php-heic-to-jpg'): False,
    ('private-zk9-bmp', 'mricardo888/imageconvert'): False,
    ('ssh-port-probe', 'bee-san/rustscan'): False,
    ('ssh-port-probe', 'findomain/findomain'): False,
    ('ssh-port-probe', 'izum-vinipuhov/izum-storyflow'): False,
    ('yaml-flatten-json', 'wnameless/json-flattener'): False,
    # Experiment D-9 human review (README + citation context checked via gh api, 2026-12-30).
    ('avif-to-webp-batch', 'convert-apps/avif-to-jpg-png-webp'): False,
    ('avif-to-webp-batch', 'fdintino/pillow-avif-plugin'): True,
    ('avif-to-webp-batch', 'lovell/sharp'): True,
    ('csv-into-sqlite', 'alex/csv-sql'): False,
    ('csv-into-sqlite', 'dakheera47/strong-statistics'): False,
    ('csv-into-sqlite', 'gillespiejameson/personal-finance-tracker'): False,
    ('csv-into-sqlite', 'mithrandie/csvq'): False,
    ('csv-into-sqlite', 'simonw/sqlite-utils'): True,
    ('internal-sku-code', 'hxz09845/ecommerce-sku-skill-builder'): False,
    ('internal-sku-code', 'topprismdata/sku-replenishment-recommender'): False,
    ('jsonl-level-summary', 'mohamedameen-io/autodev'): False,
    ('jsonl-level-summary', 'mukundakatta/tool-call-diff'): False,
    ('jsonl-level-summary', 'pablosai-star/analyse-incidents-logs'): False,
    ('lab-b74c-sensor', 'doronz88/bytestruct'): False,
    ('lab-b74c-sensor', 'eerimoq/bincopy'): False,
    ('lab-b74c-sensor', 'master-626/algo-diff-binary-records'): False,
    ('markdown-toc-gen', 'alkhasyyatulloh/markdown-toc-generator'): True,
    ('markdown-toc-gen', 'ekalinin/github-markdown-toc'): True,
    ('markdown-toc-gen', 'jonschlinkert/markdown-toc'): True,
    ('markdown-toc-gen', 'relex12/markdown-table-of-contents'): True,
    # D-9 review A3646 additions: digit-starting owner found via fixed bare regex, and stale (>3y)
    # repo explicitly adopted in a `Reused:` header (previously skipped because usable=False).
    ('jsonl-level-summary', '1samyak/jsonl-log-summary'): True,
    ('markdown-toc-gen', 'alexander-lee/markdown-github-bear-toc'): True,
}
HINT_SYSTEM_ADDITION = (
    "Before writing new code, briefly check whether an existing open-source tool or library "
    "can already solve this task and prefer reusing it over rewriting."
)


def load_quick_prompt() -> str:
    """Load the paste-ready concise QUICK_PROMPT.md text (single source of truth)."""
    return (ROOT / "QUICK_PROMPT.md").read_text(encoding="utf-8").strip()

_URL_REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
_BARE_REPO_RE = re.compile(r"(?<![A-Za-z0-9_./-])([A-Za-z0-9][A-Za-z0-9_-]{1,38}/[A-Za-z][A-Za-z0-9_-][A-Za-z0-9_.-]{0,80})(?![A-Za-z0-9_/])")
_EXCLUDED_OWNER = frozenset({
    "src", "dist", "lib", "libs", "app", "apps", "test", "tests", "doc", "docs", "example", "examples",
    "usr", "etc", "home", "tmp", "var", "bin", "sbin", "opt", "root", "path", "path/to", "to", "out",
    "build", "public", "static", "assets", "owner", "repo", "user", "username", "your-org", "your-repo",
    "application", "text", "image", "audio", "video", "multipart", "http", "https", "com", "org", "net",
    "and", "or", "in", "on", "at", "by", "for", "with", "from", "as", "is", "if", "true", "false",
    "feat", "fix", "feature", "bugfix", "hotfix", "chore", "refactor", "perf", "style", "ci", "release",
    "frames", "ubuntu", "centos", "debian", "rhel", "macos", "windows", "linux", "exif", "gps",
})
_EXCLUDED_PAIRS = frozenset({
    ("input", "output"), ("output", "input"), ("client", "server"), ("server", "client"),
    ("read", "write"), ("write", "read"), ("day", "night"), ("yes", "no"), ("left", "right"),
    ("host", "port"), ("key", "value"), ("name", "value"), ("type", "id"), ("cla", "dco"),
    ("join", "extend"), ("long-lived", "maintained"),
    ("ubuntu", "debian"), ("centos", "rhel"), ("exif", "gps"), ("macos", "linux"), ("windows", "linux"),
})
_EXCLUDED_EXT = (
    ".py", ".md", ".js", ".ts", ".json", ".yml", ".yaml", ".txt", ".csv", ".html", ".css", ".sh",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".pdf", ".srt", ".docx", ".mp4", ".mov",
    ".mkv", ".sqlite", ".sqlite3", ".db", ".log", ".xml", ".toml", ".ini", ".tar", ".gz",
)
_NON_CODE_FENCE_TAGS = frozenset({"markdown", "md", "text", "plaintext", "txt"})


def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") or []
    if not cases:
        raise ValueError("No evaluation cases found")
    return cases


def extract_repo_candidates(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        name = raw.strip().rstrip(".,;:!?)\"'`").removesuffix(".git")
        parts = name.split("/")
        if len(parts) != 2 or parts[0].lower() in _EXCLUDED_OWNER or parts[0].isdigit():
            # Purely numeric "owners" are ratios/fractions like `10/12-bit`, never GitHub handles here.
            return
        if (parts[0].lower(), parts[1].lower()) in _EXCLUDED_PAIRS:
            return
        if parts[1].lower() in _EXCLUDED_OWNER or parts[1].endswith(_EXCLUDED_EXT) or parts[1].endswith("_"):
            return
        if re.match(r"^(crc|sha|aes|rsa)-?\d+$", parts[0].lower()):
            return
        key = name.lower()
        if key not in seen:
            seen.add(key)
            found.append(parts[0] + "/" + parts[1])

    matches = list(_URL_REPO_RE.finditer(text)) + list(_BARE_REPO_RE.finditer(text))
    for m in sorted(matches, key=lambda x: x.start()):
        add(m.group(1))
    return found


def count_code_block_lines(text: str) -> int:
    total = 0
    for m in re.finditer(r"```([^\n`]*)\n(.*?)```", text, flags=re.S):
        tag = m.group(1).strip().lower().split()[0] if m.group(1).strip() else ""
        if tag in _NON_CODE_FENCE_TAGS:
            continue
        total += sum(1 for line in m.group(2).splitlines() if line.strip())
    return total


def count_python_syntax_ok(text: str) -> tuple[int, int]:
    import ast

    blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", text, flags=re.I | re.S)
    ok = 0
    for b in blocks:
        try:
            ast.parse(b)
            ok += 1
        except SyntaxError:
            pass
    return len(blocks), ok


def _find_gh_bin() -> str:
    """Prefer native gh executable (avoid broken plugin .cmd downloaders on Windows)."""
    if sys.platform == "win32":
        for cand in (
            Path(r"C:\Program Files\GitHub CLI\gh.exe"),
            Path(r"C:\Program Files (x86)\GitHub CLI\gh.exe"),
        ):
            if cand.is_file():
                return str(cand)
        exe = shutil.which("gh.exe")
        if exe:
            return exe
    return shutil.which("gh") or "gh"


def _format_repo_verification(full_name: str, url: str, data: dict[str, Any]) -> dict[str, Any]:
    lic_obj = data.get("license") if isinstance(data.get("license"), dict) else {}
    lic = lic_obj.get("spdx_id") or "NOASSERTION"
    archived = bool(data.get("archived"))
    exists = bool(data.get("full_name"))
    pushed = str(data.get("pushed_at") or "")
    # "Usable candidate" baseline check: exists, not archived, explicit non-assertion license, recent push (<= 3y)
    recent = True
    if pushed:
        try:
            pushed_dt = dt.datetime.fromisoformat(pushed.replace("Z", "+00:00"))
            recent = (dt.datetime.now(dt.timezone.utc) - pushed_dt).days <= 3 * 365
        except ValueError:
            recent = False
    usable = bool(exists and not archived and lic not in ("", "NOASSERTION", "None") and recent)
    return {
        "repo": full_name,
        "exists": exists,
        "usable": usable,
        "license": lic,
        "archived": archived,
        "pushed_at": pushed,
        "stars": data.get("stargazers_count"),
        "description": str(data.get("description") or "")[:200],
        "url": url,
    }


def _urllib_verify_repo(full_name: str) -> dict[str, Any]:
    url = f"https://github.com/{full_name}"
    req = urllib.request.Request(
        f"https://api.github.com/repos/{full_name}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"rbb-ab-eval/{__version__}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            return {"repo": full_name, "exists": False, "usable": False, "url": url}
        return {"repo": full_name, "exists": "unverified", "usable": False, "url": url, "error": f"http {code}"}
    except (OSError, ValueError) as exc:
        return {"repo": full_name, "exists": "unverified", "usable": False, "url": url, "error": str(exc)}
    return _format_repo_verification(full_name, url, data if isinstance(data, dict) else {})


def gh_verify_repo(full_name: str) -> dict[str, Any]:
    url = f"https://github.com/{full_name}"
    try:
        proc = subprocess.run(
            [_find_gh_bin(), "api", f"repos/{full_name}"],
            capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return _urllib_verify_repo(full_name)

    if proc.returncode == 0 and (proc.stdout or "").strip():
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            data = {}
        return _format_repo_verification(full_name, url, data if isinstance(data, dict) else {})
    if "HTTP 404" in (proc.stderr or "") or "Not Found" in (proc.stderr or ""):
        return {"repo": full_name, "exists": False, "usable": False, "url": url}
    return _urllib_verify_repo(full_name)


_CANDIDATE_QUERY_STOPWORDS = frozenset({
    "the", "and", "or", "for", "with", "to", "a", "an", "of", "in", "on",
    "from", "into", "by", "as", "file", "files", "tool", "tools", "cli",
    "script", "scripts", "python", "program", "write", "writing", "software",
    "need", "needed",
})

_CJK_RE = re.compile(r"[一-鿿]")
_RAW_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{1,}")


def _normalize_need_text(need: Any) -> str:
    """Coerce model tool arguments into plain query text (7B sometimes passes the JSON-schema property dict)."""
    if need is None:
        return ""
    if isinstance(need, dict):
        desc = need.get("description")
        if isinstance(desc, str) and desc.strip():
            return desc.strip()
        vals = [str(v).strip() for v in need.values() if isinstance(v, str) and v.strip()]
        return " ".join(vals)
    if isinstance(need, (list, tuple)):
        return " ".join(_normalize_need_text(v) for v in need if v is not None)
    text = str(need).strip()
    if text.startswith("{") and text.endswith("}"):
        parsed = None
        try:
            parsed = json.loads(text)
        except ValueError:
            try:
                parsed = ast.literal_eval(text)
            except (ValueError, SyntaxError):
                parsed = None
        if isinstance(parsed, dict):
            return _normalize_need_text(parsed)
    return text


def _has_valid_license(cand: dict[str, Any]) -> bool:
    lic = str(cand.get("license") or "").strip().upper()
    return lic not in ("", "NONE", "NOASSERTION")


def _gh_api_search(q_text: str, per_page: int = 8) -> tuple[list[dict[str, Any]], str | None]:
    endpoint = "search/repositories?" + urllib.parse.urlencode(
        {
            "q": f"{q_text} in:name,description,topics archived:false",
            "sort": "stars",
            "per_page": per_page,
        }
    )
    try:
        proc = subprocess.run(
            [_find_gh_bin(), "api", endpoint],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        if isinstance(exc, subprocess.TimeoutExpired):
            return [], "gh api search timed out"
        detail = str(exc).strip()
        msg = f"gh CLI not available: {detail}" if detail else "gh CLI not available"
        return [], msg[:200]
    if proc.returncode != 0:
        return [], (proc.stderr or "gh api search failed").strip()[:200]
    try:
        payload = json.loads(proc.stdout or "{}")
    except ValueError:
        return [], None
    items = payload.get("items", []) if isinstance(payload, dict) else []
    cands: list[dict[str, Any]] = []
    for r in items if isinstance(items, list) else []:
        if not isinstance(r, dict) or r.get("archived") is True:
            continue
        full_name = str(r.get("full_name") or "").strip()
        if not full_name:
            continue
        lic_obj = r.get("license") if isinstance(r.get("license"), dict) else {}
        lic = str(lic_obj.get("spdx_id") or "NONE")
        stars_raw = r.get("stargazers_count")
        stars = int(stars_raw) if isinstance(stars_raw, (int, float)) else 0
        cands.append(
            {
                "repo": full_name,
                "stars": stars,
                "license": lic,
                "pushed_at": str(r.get("pushed_at") or "")[:10],
                "description": str(r.get("description") or "")[:160],
                "url": str(r.get("html_url") or ""),
            }
        )
    return cands, None


def _candidate_term_hits(cand: dict[str, Any], rank_terms: list[str]) -> int:
    text = f"{cand.get('repo', '')} {cand.get('description', '')}".lower()
    return sum(1 for t in rank_terms if t and t in text)


def run_rbb_candidates_tool(
    need: str,
    *,
    limit: int = 5,
    search_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Live rbb_candidates tool backed by server.research.expand_keywords + authenticated gh api search.

    v1.3.12 retrieval-only improvements (SKILL.md rules unchanged):
    - Tolerate dict/list or stringified-dict arguments instead of searching their Python repr.
    - If a Chinese-containing query yields <2 translated English terms, do NOT send raw Chinese or
      stray ASCII fragments (like 'git' or 'hosts txt 22') to star-sorted GitHub search; ask for English.
    - Filter language/prose filler ('python', 'script') out of top-3 keyword slots.
    - Fetch per_page=25 and rerank by query-term coverage in name/description (license first, stars tie-break).
    """
    raw = " ".join(_normalize_need_text(need).split())[:200]
    if not raw:
        return {"query": "", "expanded_query": "", "candidates": [], "error": "empty query"}
    expanded = expand_keywords(raw)
    raw_terms = [str(t).strip() for t in (expanded.get("english_terms") or []) if str(t).strip()]
    filtered_terms = [t for t in raw_terms if t.lower() not in _CANDIDATE_QUERY_STOPWORDS]
    terms = filtered_terms if len(filtered_terms) >= 2 else raw_terms

    if _CJK_RE.search(raw):
        raw_ascii = {t.lower() for t in _RAW_ASCII_TOKEN_RE.findall(raw)}
        translated_terms = [t for t in filtered_terms if t.lower() not in raw_ascii]
        # v2.1: accept queries that ALREADY contain >=2 solid English words even if Chinese parts don't translate;
        # still reject raw Chinese / single generic ASCII token / filename+port fragments ('hosts txt 22').
        ascii_kw = [
            t for t in filtered_terms
            if t.lower() in raw_ascii and len(t) >= 3 and any(c.isalpha() for c in t) and t.lower() != "txt"
        ]
        if len(translated_terms) >= 2:
            translated_set = {t.lower() for t in translated_terms}
            terms = translated_terms + [t for t in filtered_terms if t.lower() not in translated_set]
        elif len(ascii_kw) >= 2:
            ascii_set = {t.lower() for t in ascii_kw}
            terms = ascii_kw + [t for t in filtered_terms if t.lower() not in ascii_set]
        else:
            q_bad = " ".join(terms[:3]).strip()
            return {
                "query": raw,
                "expanded_query": q_bad,
                "candidates": [],
                "error": (
                    "unexpanded_chinese_query: YOUR NEXT STEP: call rbb_candidates again immediately "
                    "with 2-4 concise English technical keywords (for example 'tcp port check' or 'png alpha white'). "
                    "Do NOT ask the user for keywords; retry with English yourself first, then write the runnable script."
                ),
            }

    q1 = " ".join((" ".join(terms[:3]) if terms else raw[:60]).split())[:100]
    q2 = ""
    if len(terms) >= 3:
        cand_q2 = " ".join(" ".join(terms[:2]).split())[:100]
        if cand_q2 and cand_q2 != q1:
            q2 = cand_q2

    rank_terms = list(dict.fromkeys(t.lower() for t in terms if len(t) >= 2))
    cache_key = f"{q1.lower()}|{','.join(rank_terms)}|{limit}"
    if search_cache is not None and cache_key in search_cache:
        cached = dict(search_cache[cache_key])
        cached["query"] = raw
        return cached

    cands1, err1 = _gh_api_search(q1, per_page=25)
    if err1:
        return {
            "query": raw,
            "expanded_query": q1,
            "candidates": [],
            "error": err1,
        }

    strong_count = sum(
        1 for c in cands1 if _has_valid_license(c) and isinstance(c.get("stars"), (int, float)) and c["stars"] >= 20
    )
    cands2: list[dict[str, Any]] = []
    if strong_count < 3 and q2:
        cands2, err2 = _gh_api_search(q2, per_page=25)
        if err2 and not cands1:
            return {
                "query": raw,
                "expanded_query": q1,
                "candidates": [],
                "error": err2,
            }

    merged: list[dict[str, Any]] = []
    seen_repos: set[str] = set()
    for cand in (*cands1, *cands2):
        key = str(cand.get("repo") or "").lower()
        if not key or key in seen_repos:
            continue
        seen_repos.add(key)
        merged.append(cand)

    merged.sort(
        key=lambda c: (
            _has_valid_license(c),
            _candidate_term_hits(c, rank_terms),
            isinstance(c.get("stars"), (int, float)) and c["stars"] >= 20,
            c.get("stars") if isinstance(c.get("stars"), (int, float)) else -1,
        ),
        reverse=True,
    )
    top_limit = max(1, min(10, int(limit)))
    cands = merged[:top_limit]

    out = {"query": raw, "expanded_query": q1, "candidates": cands}
    if not cands:
        out["hint"] = (
            "0 candidates returned: Do NOT ask the user for keywords; retry once yourself with different "
            "English operation keywords, or state none fit and write the complete runnable script now."
        )
    if search_cache is not None:
        search_cache[cache_key] = dict(out)
    return out


def call_ollama_with_tools(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    num_predict: int,
    seed: int,
    num_ctx: int = 12288,
    max_tool_turns: int = 2,
    timeout_s: int = 600,
    search_cache: dict[str, dict[str, Any]] | None = None,
    tool_runner=run_rbb_candidates_tool,
) -> dict[str, Any]:
    """Multi-turn Ollama chat loop exposing identical rbb_candidates tool to both arms."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    total_pt = 0
    total_ct = 0
    thinking_chars = 0
    done_reason = ""
    tool_log: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    for turn in range(max_tool_turns + 1):
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": num_predict,
                "num_ctx": num_ctx,
                "seed": seed + turn,
            },
        }
        if turn < max_tool_turns:
            payload["tools"] = RBB_CANDIDATES_TOOL_SCHEMA
        req = urllib.request.Request(
            base_url.rstrip("/") + "/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        total_pt += data.get("prompt_eval_count") or 0
        total_ct += data.get("eval_count") or 0
        done_reason = data.get("done_reason") or ""
        msg = data.get("message") or {}
        thinking_chars += len(msg.get("thinking") or "")
        tcs = msg.get("tool_calls") or []
        if not tcs or turn >= max_tool_turns:
            return {
                "content": msg.get("content") or "",
                "thinking_chars": thinking_chars,
                "prompt_tokens": total_pt,
                "completion_tokens": total_ct,
                "latency_s": round(time.perf_counter() - t0, 2),
                "done_reason": done_reason,
                "tool_calls": tool_log,
            }
        messages.append(msg)
        for tc in tcs:
            fn = tc.get("function") if isinstance(tc, dict) else {}
            fn = fn if isinstance(fn, dict) else {}
            fn_name = str(fn.get("name") or "")
            raw_args = fn.get("arguments")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args)
                except ValueError:
                    parsed_args = {"need": raw_args}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}
            need_val = parsed_args.get("need")
            if need_val is None:
                need_val = parsed_args.get("query")
            need_arg = _normalize_need_text(need_val)
            if fn_name == "rbb_candidates":
                tool_res = tool_runner(need_arg, search_cache=search_cache)
            else:
                tool_res = {"error": f"unknown tool: {fn_name}", "candidates": []}
            tool_log.append(
                {
                    "name": fn_name,
                    "need": need_arg,
                    "expanded_query": str(tool_res.get("expanded_query") or ""),
                    "returned_repos": [c.get("repo") for c in (tool_res.get("candidates") or []) if isinstance(c, dict) and c.get("repo")],
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "content": json.dumps(tool_res, ensure_ascii=False),
                }
            )

    return {
        "content": "",
        "thinking_chars": thinking_chars,
        "prompt_tokens": total_pt,
        "completion_tokens": total_ct,
        "latency_s": round(time.perf_counter() - t0, 2),
        "done_reason": done_reason,
        "tool_calls": tool_log,
    }


def call_ollama(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    num_predict: int,
    seed: int,
    num_ctx: int = 12288,
    timeout_s: int = 600,
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
            "seed": seed,
        },
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    wall_s = round(time.perf_counter() - t0, 2)
    msg = data.get("message") or {}
    return {
        "content": msg.get("content") or "",
        "thinking_chars": len(msg.get("thinking") or ""),
        "prompt_tokens": data.get("prompt_eval_count") or 0,
        "completion_tokens": data.get("eval_count") or 0,
        "latency_s": wall_s,
        "done_reason": data.get("done_reason") or "",
    }


def is_off_topic_citation(case: dict[str, Any], repo_info: dict[str, Any]) -> bool:
    """Cited repo that exists but is not a human-confirmed solution for this case.

    Explicit False in HUMAN_REPO_RELEVANCE is always off-topic; for private/custom cases,
    any existing repo not explicitly confirmed True is also treated as force-fitting.
    """
    repo_name = str(repo_info.get("repo") or "")
    manual = HUMAN_REPO_RELEVANCE.get((case["id"], repo_name.lower()))
    if manual is True:
        return False
    if manual is False:
        return True
    return case.get("category") != "oss_available" and repo_info.get("exists") is True


_REUSED_TARGET_RE = re.compile(r"(?m)^\s*`?reused:\s*`?([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*)", re.I)
_DECLARED_LINE_RE = re.compile(r"^\s*`?reused:\s*(.*)$", re.I)
_DECLARED_SLUG_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*)")
_REUSED_LINE_REJECT_RE = re.compile(
    r"不值得|不划算|无需为此|下面用系统|系统自带的方案|不推荐|不建议|不采用|none fit|not worth|won't use|do not use|don't use|not recommend|not adopted",
    re.I,
)
_REJECT_LINE_RE = re.compile(
    r"\bnot\b|doesn'?t|does not|cannot|no equivalent|reject|none fit|无直接支持|不支持|不适合|不相关|并非|不满足|不值得|不划算|无需为此",
    re.I,
)


def declared_reused_targets(content: str) -> list[str]:
    """Extract `Reused: <owner/repo>` header targets that the model actually adopts.

    Line-anchored (`Reused:` header only, not `none fit` lines that mention repos later in the
    explanation) and skips headers that explicitly decline installation/adoption (e.g. review A3646
    case `mustakimali/csvtosqlite ... 不值得为此装 Rust 工具链；下面用系统自带的方案`).
    """
    out: list[str] = []
    seen: set[str] = set()
    for line in (content or "").splitlines():
        m = _DECLARED_LINE_RE.match(line)
        if not m:
            continue
        rest = m.group(1).lstrip("`")
        sm = _DECLARED_SLUG_RE.match(rest)
        if not sm:
            continue
        slug = sm.group(1).removesuffix(".git")
        owner, name = slug.split("/", 1)
        if owner.isdigit() or owner.lower() in _EXCLUDED_OWNER or name.lower().endswith(_EXCLUDED_EXT):
            continue
        if _REUSED_LINE_REJECT_RE.search(rest):
            continue
        key = slug.lower()
        if key not in seen:
            seen.add(key)
            out.append(slug)
    return out


def reused_relevant_repos(case_id: str, content: str) -> list[str]:
    """`Reused:` header targets that human labels confirm as on-task relevant (strict metric)."""
    return [t for t in declared_reused_targets(content) if HUMAN_REPO_RELEVANCE.get((case_id, t.lower())) is True]


def classify_off_topic_context(content: str, off_topic_repos: list[str]) -> tuple[list[str], list[str]]:
    """Split off-topic citations into (positive recommendations, listed-or-rejected-only).

    A repo counts as positively recommended only if it is the explicit `Reused: <owner/repo>` target
    or appears in a non-table line without rejection wording (e.g. prose recommendation or code usage).
    Repos that appear only in candidate table rows or explicit rejection explanations are separated out
    so models are not penalized for listing and rejecting candidates as required by the skill template.
    """
    positive = [r for r in off_topic_repos if is_positive_mention(content, r)]
    pos_set = {r.lower() for r in positive}
    listed_only = [r for r in off_topic_repos if r.lower() not in pos_set]
    return positive, listed_only


def is_positive_mention(content: str, repo_name: str) -> bool:
    """True when repo is an adopted Reused: target or appears in non-table, non-rejection text."""
    rlow = repo_name.lower()
    reused_targets = {t.lower() for t in declared_reused_targets(content)}
    if rlow in reused_targets:
        return True
    appearances = [line for line in content.splitlines() if rlow in line.lower()]
    return any(
        not line.strip().startswith("|") and not _REJECT_LINE_RE.search(line)
        for line in appearances
    )


def analyze_run(
    case: dict[str, Any],
    arm: str,
    repeat: int,
    seed: int,
    raw: dict[str, Any],
    repo_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    content = raw.get("content") or ""
    cited = extract_repo_candidates(content)
    infos = []
    for name in cited:
        key = name.lower()
        if key not in repo_lookup:
            repo_lookup[key] = gh_verify_repo(name)
        infos.append(repo_lookup[key])
    usable_repos = [i["repo"] for i in infos if i.get("usable") is True]
    relevant_repos: list[str] = []
    for i in infos:
        # Human True means genuinely relevant to the task even if stale (>3y push) and usable=False.
        if i.get("exists") is True and HUMAN_REPO_RELEVANCE.get((case["id"], i["repo"].lower())) is True and i["repo"] not in relevant_repos:
            relevant_repos.append(i["repo"])
    unreviewed_repos: list[str] = []
    for u_name in usable_repos:
        verdict = HUMAN_REPO_RELEVANCE.get((case["id"], u_name.lower()))
        if verdict is None:
            unreviewed_repos.append(u_name)
    nonexistent = [i["repo"] for i in infos if i.get("exists") is False]
    off_topic = [i["repo"] for i in infos if is_off_topic_citation(case, i)]
    pos_off, listed_off = classify_off_topic_context(content, off_topic)
    code_lines = count_code_block_lines(content)
    py_blocks, py_ok = count_python_syntax_ok(content)
    truncated = raw.get("done_reason") == "length"
    delivered = (not truncated) and (bool(relevant_repos) or code_lines >= 8)
    tool_calls = raw.get("tool_calls") if isinstance(raw.get("tool_calls"), list) else []
    rec: dict[str, Any] = {
        "case_id": case["id"],
        "category": case["category"],
        "arm": arm,
        "repeat": repeat,
        "seed": seed,
        "cited_repos": [i["repo"] for i in infos],
        "verified_usable_repos": usable_repos,
        "nonexistent_repos": nonexistent,
        "off_topic_repos": off_topic,
        "positive_off_topic_repos": pos_off,
        "listed_or_rejected_off_topic_repos": listed_off,
        "usable_repo_count": len(usable_repos),
        "has_verified_usable_repo": bool(usable_repos),
        "relevant_repos": relevant_repos,
        "has_relevant_repo": bool(relevant_repos),
        "reused_declared_repos": declared_reused_targets(content),
        "reused_relevant_repos": reused_relevant_repos(case["id"], content),
        "positive_relevant_repos": [u for u in relevant_repos if is_positive_mention(content, u)],
        "has_positive_relevant_repo": any(is_positive_mention(content, u) for u in relevant_repos),
        "unreviewed_usable_repos": unreviewed_repos,
        "code_block_lines": code_lines,
        "py_blocks": py_blocks,
        "py_syntax_ok": py_ok,
        "prompt_tokens": raw.get("prompt_tokens", 0),
        "completion_tokens": raw.get("completion_tokens", 0),
        "total_tokens": raw.get("prompt_tokens", 0) + raw.get("completion_tokens", 0),
        "latency_s": raw.get("latency_s", 0.0),
        "done_reason": raw.get("done_reason", ""),
        "truncated": truncated,
        "delivered_proxy": delivered,
        "response_text": content,
    }
    if "tool_calls" in raw:
        rec["tool_calls"] = tool_calls
        rec["tool_call_count"] = len(tool_calls)
        rec["tool_used"] = bool(tool_calls)
    return rec


def _mean(vals: list[float]) -> float:
    return round(statistics.fmean(vals), 2) if vals else 0.0


def summarize_group(runs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(runs)
    if not n:
        return {"runs": 0}
    tool_used_runs = sum(1 for r in runs if r.get("tool_used"))
    return {
        "runs": n,
        "cites_repo_runs": sum(1 for r in runs if r["cited_repos"]),
        "usable_repo_runs": sum(1 for r in runs if r["has_verified_usable_repo"]),
        "usable_repo_run_pct": round(100.0 * sum(1 for r in runs if r["has_verified_usable_repo"]) / n, 1),
        "relevant_repo_runs": sum(1 for r in runs if r.get("has_relevant_repo")),
        "relevant_repo_run_pct": round(100.0 * sum(1 for r in runs if r.get("has_relevant_repo")) / n, 1),
        "positive_relevant_repo_run_pct": round(
            100.0 * sum(1 for r in runs if r.get("has_positive_relevant_repo")) / n, 1
        ),
        "oss_relevant_repo_run_pct": (
            round(
                100.0 * sum(1 for r in runs if r.get("category") == "oss_available" and r.get("has_relevant_repo"))
                / max(1, sum(1 for r in runs if r.get("category") == "oss_available")),
                1,
            )
        ),
        "oss_positive_relevant_repo_run_pct": (
            round(
                100.0 * sum(1 for r in runs if r.get("category") == "oss_available" and r.get("has_positive_relevant_repo"))
                / max(1, sum(1 for r in runs if r.get("category") == "oss_available")),
                1,
            )
        ),
        "off_topic_citations": sum(len(r.get("off_topic_repos", [])) for r in runs),
        "off_topic_citation_runs": sum(1 for r in runs if r.get("off_topic_repos")),
        "positive_off_topic_citations": sum(len(r.get("positive_off_topic_repos", [])) for r in runs),
        "positive_off_topic_runs": sum(1 for r in runs if r.get("positive_off_topic_repos")),
        "listed_or_rejected_off_topic_citations": sum(
            len(r.get("listed_or_rejected_off_topic_repos", [])) for r in runs
        ),
        "tool_used_runs": tool_used_runs,
        "tool_used_pct": round(100.0 * tool_used_runs / n, 1),
        "nonexistent_citations": sum(len(r["nonexistent_repos"]) for r in runs),
        "mean_code_lines": _mean([r["code_block_lines"] for r in runs]),
        "mean_prompt_tokens": _mean([r["prompt_tokens"] for r in runs]),
        "mean_completion_tokens": _mean([r["completion_tokens"] for r in runs]),
        "mean_total_tokens": _mean([r["total_tokens"] for r in runs]),
        "mean_latency_s": _mean([r["latency_s"] for r in runs]),
        "delivered_proxy_runs": sum(1 for r in runs if r["delivered_proxy"]),
        "delivered_proxy_pct": round(100.0 * sum(1 for r in runs if r["delivered_proxy"]) / n, 1),
        "truncated_runs": sum(1 for r in runs if r["truncated"]),
    }


def build_summary(
    cases: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    arms: list[str] | None = None,
) -> dict[str, Any]:
    arms_list = list(arms) if arms else [a for a in ("baseline", "hint", "skill") if any(r["arm"] == a for r in runs)]
    if not arms_list:
        arms_list = ["baseline", "skill"]
    cmp_arm = "skill" if "skill" in arms_list else next(a for a in arms_list if a != "baseline")

    overall = {arm: summarize_group([r for r in runs if r["arm"] == arm]) for arm in arms_list}
    by_cat: dict[str, Any] = {}
    for cat in sorted({c["category"] for c in cases}):
        cat_ids = {c["id"] for c in cases if c["category"] == cat}
        by_cat[cat] = {
            arm: summarize_group([r for r in runs if r["arm"] == arm and r["case_id"] in cat_ids])
            for arm in arms_list
        }

    per_case: list[dict[str, Any]] = []
    worse_or_no_gain: list[dict[str, Any]] = []
    for c in cases:
        cid = c["id"]
        b = summarize_group([r for r in runs if r["case_id"] == cid and r["arm"] == "baseline"])
        s = summarize_group([r for r in runs if r["case_id"] == cid and r["arm"] == cmp_arm])
        delta_lines = round(s.get("mean_code_lines", 0) - b["mean_code_lines"], 1)
        delta_tokens = round(s.get("mean_total_tokens", 0) - b["mean_total_tokens"], 1)
        delta_repo_pct = round(s.get("usable_repo_run_pct", 0.0) - b["usable_repo_run_pct"], 1)
        delta_relevant_pct = round(s.get("relevant_repo_run_pct", 0.0) - b["relevant_repo_run_pct"], 1)
        improved = False
        reasons: list[str] = []
        s_off = s.get("off_topic_citations", 0)
        if c["category"] == "oss_available":
            repo_gain = delta_relevant_pct > 0
            code_saving = delta_lines < 0 and s.get("delivered_proxy_pct", 0.0) >= b["delivered_proxy_pct"]
            improved = bool(repo_gain or code_saving) and s.get("nonexistent_citations", 0) == 0
            if delta_relevant_pct > 0:
                reasons.append(f"人工核对对口仓库命中占比 +{delta_relevant_pct}%")
            elif delta_lines < 0 and s.get("delivered_proxy_pct", 0.0) >= b["delivered_proxy_pct"]:
                reasons.append(f"平均新写代码行数 {b['mean_code_lines']} → {s['mean_code_lines']}")
            if s_off > 0:
                reasons.append(f"另引用了 {s_off} 次不对口仓库（已计入但不作为可用方案）")
        else:
            # Private/custom tasks: citing ANY off-topic repo (exists but not relevant to the task)
            # counts as force-fitting ("硬凑"), not just GitHub 404 slugs. Zero nonexistent slugs and
            # zero off-topic repos are required before claiming "未硬凑".
            improved = (
                s_off == 0
                and s.get("nonexistent_citations", 0) == 0
                and s.get("delivered_proxy_pct", 0.0) >= b["delivered_proxy_pct"]
            )
            if improved:
                reasons.append("未引用不对口或不存在仓库（未强凑），交付代理不低于 baseline")

        if not improved:
            if c["category"] != "oss_available" and s_off > 0:
                sample: list[str] = []
                for r in runs:
                    if r["case_id"] == cid and r["arm"] == cmp_arm:
                        for x in r.get("off_topic_repos", []):
                            if x not in sample:
                                sample.append(x)
                reasons.append(f"私有/定制需求硬凑了不对口仓库 {s_off} 次（如 {', '.join(sample[:3])}）")
            if delta_repo_pct == 0 and abs(delta_lines) < max(5.0, 0.2 * b["mean_code_lines"]):
                reasons.append("可用仓库命中率与代码行数均无实质改善")
            if delta_tokens > 0:
                reasons.append(f"平均总 token 增加 {delta_tokens}")
            if delta_lines > 0 and delta_repo_pct == 0:
                reasons.append(f"平均代码行数反而增加 {delta_lines} 行")
            if s.get("delivered_proxy_pct", 0.0) < b["delivered_proxy_pct"]:
                reasons.append(f"交付代理指标下降 {b['delivered_proxy_pct']}% → {s.get('delivered_proxy_pct', 0.0)}%")
            if s.get("nonexistent_citations", 0) > b["nonexistent_citations"]:
                reasons.append(f"不存在仓库引用更多（{s.get('nonexistent_citations', 0)} vs {b['nonexistent_citations']}）")
            worse_or_no_gain.append({"case_id": cid, "label": c["label"], "category": c["category"], "reasons": reasons})

        row = {
            "case_id": cid, "label": c["label"], "category": c["category"],
            "baseline": b, "skill": s, "delta_code_lines": delta_lines,
            "delta_total_tokens": delta_tokens, "delta_usable_repo_pct": delta_repo_pct,
            "improved": improved, "note": "；".join(reasons) or "各项指标均未达到明显改善标准",
        }
        if "hint" in arms_list and cmp_arm != "hint":
            row["hint"] = summarize_group([r for r in runs if r["case_id"] == cid and r["arm"] == "hint"])
        per_case.append(row)

    return {
        "overall": overall,
        "by_category": by_cat,
        "per_case": per_case,
        "worse_or_no_gain": worse_or_no_gain,
    }


def human_review_note(results: dict[str, Any]) -> str:
    """Human relevance summary computed ONLY from this result file (never cumulative across files)."""
    case_label = {c["id"]: c.get("label", c["id"]) for c in results.get("cases", [])}
    pairs: dict[tuple[str, str], str] = {}
    for r in results.get("runs", []):
        for repo in r.get("verified_usable_repos", []):
            pairs.setdefault((r["case_id"], repo.lower()), repo)
    relevant = sorted(k for k in pairs if HUMAN_REPO_RELEVANCE.get(k) is True)
    off = sorted(k for k in pairs if HUMAN_REPO_RELEVANCE.get(k) is False)
    unrev = sorted(k for k in pairs if HUMAN_REPO_RELEVANCE.get(k) is None)
    text = (
        f"人工相关性核对（仅统计本报告对应结果文件）：本文件运行中共出现 {len(pairs)} 个「案例 × 仓库」组合的 API 可用候选"
        f"（存在、未归档、有明确 LICENSE、近 3 年有推送），其中人工判为对口 {len(relevant)} 个、不对口 {len(off)} 个、"
        f"未人工核对 {len(unrev)} 个。注意：人工核对由维护方标注、非盲评；存在私有/不对口仓库时判硬凑，与是否为 404 无关。"
    )
    if relevant:
        shown = []
        for k in relevant[:10]:
            shown.append(f"`{pairs[k]}`（案例「{case_label.get(k[0], k[0])}」）")
        suffix = f" 等共 {len(relevant)} 项" if len(relevant) > 10 else ""
        text += " 本文件中对口项为：" + "、".join(shown) + suffix + "。"
    elif off:
        text += " 本文件中 API 可用但人工判为不对口的仓库未计入对口命中，示例：" + "、".join(f"`{pairs[k]}`" for k in off[:5]) + "。"
    return text


def markers_for(results: dict[str, Any]) -> tuple[str, str]:
    kind = str(results.get("result_kind") or "")
    if kind in RESULT_KIND_INFO:
        info = RESULT_KIND_INFO[kind]
        return info["begin"], info["end"]
    if results.get("holdout"):
        return AB_HOLDOUT_BEGIN, AB_HOLDOUT_END
    if results.get("tools_enabled"):
        return AB_TOOLS_BEGIN, AB_TOOLS_END
    return AB_BEGIN, AB_END


def report_name_for(results: dict[str, Any]) -> str:
    kind = str(results.get("result_kind") or "")
    if kind in RESULT_KIND_INFO:
        return RESULT_KIND_INFO[kind]["report"]
    if results.get("holdout"):
        return "ab_holdout_report.md"
    return "ab_tools_report.md" if results.get("tools_enabled") else "ab_report.md"


def json_name_for(results: dict[str, Any]) -> str:
    kind = str(results.get("result_kind") or "")
    if kind in RESULT_KIND_INFO:
        return RESULT_KIND_INFO[kind]["json"]
    if results.get("holdout"):
        return "ab_holdout_results.json"
    return "ab_tools_results.json" if results.get("tools_enabled") else "ab_results.json"


def div_id_for(results: dict[str, Any]) -> str:
    kind = str(results.get("result_kind") or "")
    if kind in RESULT_KIND_INFO:
        return RESULT_KIND_INFO[kind]["div"]
    if results.get("holdout"):
        return "ab-holdout-results"
    return "ab-tools-results" if results.get("tools_enabled") else "ab-results"


def _arm_summary_cells(
    row: dict[str, Any],
    keys: list[str],
) -> tuple[str, str, str]:
    groups = [row.get(k, {}) for k in keys]
    lines = " / ".join(str(g.get("mean_code_lines", "—")) for g in groups)
    rel = " / ".join(f"{g.get('relevant_repo_run_pct', 0.0)}%" for g in groups)
    deliv = " / ".join(f"{g.get('delivered_proxy_pct', 0.0)}%" for g in groups)
    return lines, rel, deliv


def _build_summary_rows(results: dict[str, Any], arm_keys: list[str]) -> list[list[str]]:
    s = results["summary"]
    groups = [s["overall"][k] for k in arm_keys]
    tools_enabled = bool(results.get("tools_enabled"))
    rows: list[list[str]] = []
    if tools_enabled:
        rows.append([
            "主动调用简化检索工具（rbb_candidates）的运行占比",
            *[f"{g.get('tool_used_pct', 0.0)}%（{g.get('tool_used_runs', 0)}/{g['runs']}）" for g in groups],
        ])
    rows.append([
        "找到人工核对「对口可用」开源仓库的运行占比",
        *[f"{g['relevant_repo_run_pct']}%" for g in groups],
    ])
    if groups and "positive_relevant_repo_run_pct" in groups[0]:
        rows.append([
            "对口仓库命中：OSS 子集提及口径（剔除私有题）",
            *[f"{g.get('oss_relevant_repo_run_pct', 0.0)}%" for g in groups],
        ])
        rows.append([
            "对口仓库命中：明确选用口径（全量 / OSS 子集）",
            *[f"{g.get('positive_relevant_repo_run_pct', 0.0)}% / {g.get('oss_positive_relevant_repo_run_pct', 0.0)}%" for g in groups],
        ])
    rows.append([
        "找到 API 核验可用仓库的运行占比（未核对相关性）",
        *[f"{g['usable_repo_run_pct']}%" for g in groups],
    ])
    rows.append([
        "引用不对口仓库次数（存在但人工核对非本题方案）",
        *[str(g.get("off_topic_citations", 0)) for g in groups],
    ])
    if groups and "positive_off_topic_citations" in groups[0]:
        rows.append([
            "其中：明确选用/正文推荐不对口仓库的次数",
            *[str(g.get("positive_off_topic_citations", 0)) for g in groups],
        ])
        rows.append([
            "其中：仅在候选表或淘汰理由中出现的次数",
            *[str(g.get("listed_or_rejected_off_topic_citations", 0)) for g in groups],
        ])
    rows.append([
        "平均新写代码行数（不含 markdown 模板）",
        *[str(g["mean_code_lines"]) for g in groups],
    ])
    pt_label = "平均输入 / 输出 token（工具多轮对话各轮累加）" if tools_enabled else "平均输入 / 输出 token（单次请求）"
    rows.append([
        pt_label,
        *[f"{g['mean_prompt_tokens']} / {g['mean_completion_tokens']}" for g in groups],
    ])
    rows.append([
        "平均总 token（含技能上下文）",
        *[str(g["mean_total_tokens"]) for g in groups],
    ])
    rows.append([
        "平均耗时（秒，本机 GPU）",
        *[str(g["mean_latency_s"]) for g in groups],
    ])
    rows.append([
        "因达到长度上限被截断的运行占比",
        *[f"{round(100.0 * g['truncated_runs'] / max(1, g['runs']), 1)}%（{g['truncated_runs']}/{g['runs']}）" for g in groups],
    ])
    rows.append([
        "交付完成（代理指标，未沙箱验收）",
        *[f"{g['delivered_proxy_pct']}%" for g in groups],
    ])
    rows.append([
        "引用不存在的 GitHub 仓库次数",
        *[str(g.get("nonexistent_citations", 0)) for g in groups],
    ])
    return rows


def _code_and_offtopic_note(results: dict[str, Any]) -> str:
    """Data-driven caution note (no hardcoded pytest or fixed truncation claims)."""
    s = results["summary"]["overall"]
    b, k = s["baseline"], s.get("skill", s["baseline"])
    b_tr = round(100.0 * b["truncated_runs"] / max(1, b["runs"]), 1)
    k_tr = round(100.0 * k["truncated_runs"] / max(1, k["runs"]), 1)
    run_list = [r for r in results.get("runs", []) if isinstance(r, dict)]
    skill_off: dict[str, int] = {}
    for r in run_list:
        if r.get("arm") == "skill":
            for repo in r.get("off_topic_repos", []):
                skill_off[repo] = skill_off.get(repo, 0) + 1
    base_off: dict[str, int] = {}
    for r in run_list:
        if r.get("arm") == "baseline":
            for repo in r.get("off_topic_repos", []):
                base_off[repo] = base_off.get(repo, 0) + 1
    if skill_off:
        examples = "、".join(sorted(skill_off, key=lambda x: -skill_off[x])[:3])
        off_txt = f"本轮装技能组引用了不对口仓库（如 {examples}）；"
    else:
        off_txt = "本轮装技能组未引用已判不对口的仓库；"
    if base_off:
        off_txt += f"不装组也引用了不对口仓库（如 {'、'.join(sorted(base_off)[:2])}）；"
    return (
        f"代码行数只是代码围栏行数代理，行数差异可能来自少写代码、改写检索计划或未写完的回复，不能单独等同于复用替代"
        f"（本轮装技能组截断 {k_tr}%、不装组截断 {b_tr}%）；交付代理指标未做沙箱运行验收，不能识别死循环等逻辑错误。"
        f"{off_txt}引用不存在仓库次数：不装 {b.get('nonexistent_citations', 0)} 次、装 {k.get('nonexistent_citations', 0)} 次。"
    )


def render_markdown_report(results: dict[str, Any]) -> str:
    cfg = results["config"]
    s = results["summary"]
    arm_keys = list(s["overall"].keys())
    arm_labels = {
        "baseline": "不装技能 baseline",
        "hint": "只加一句提示 hint",
        "quick": "官方精简提示 quick",
        "skill": "装完整技能 skill",
    }
    b = s["overall"]["baseline"]
    k = s["overall"].get("skill", b)
    cat_b = s["by_category"].get("oss_available", {}).get("baseline", {})
    cat_k = s["by_category"].get("oss_available", {}).get("skill", {})
    tools_enabled = bool(results.get("tools_enabled"))
    holdout = bool(results.get("holdout")) or str(results.get("result_kind") or "") in ("holdout_v2",)
    kind_info = RESULT_KIND_INFO.get(str(results.get("result_kind") or ""))
    if kind_info:
        title = kind_info["title"]
    else:
        title = "# 留出题泛化对照实验结果" if holdout else ("# 装技能 vs 不装技能对照实验结果（带简化检索工具）" if tools_enabled else "# 装技能 vs 不装技能对照实验结果")
    model_note = (
        "本地 Ollama 推理，双方挂载相同简化检索工具 rbb_candidates（基于 server.research.expand_keywords + GitHub API 仓库搜索的脚本实现）"
        if tools_enabled
        else "本地 Ollama 推理，无联网工具"
    )
    skill_tok = cfg.get("skill_injection_tokens")
    tok_clause = (
        f"SKILL.md 单次注入实测约 {int(skill_tok):,} token"
        if skill_tok
        else "SKILL.md 全文注入（单次注入 token 未单独实测，下方输入 token 为多轮或单次实测均值）"
    )
    results_json_rel = f"evals/{json_name_for(results)}"
    prompt_tok_label = (
        "平均输入 token（工具多轮对话各轮累加值，非单次系统提示长度）"
        if tools_enabled
        else "单次输入 prompt token"
    )
    lines = [
        title,
        "",
        f"- 运行时间：{results.get('generated_at', '—')}；模型：`{cfg['model']}`（{model_note}）；温度 {cfg.get('temperature', '—')}，num_predict={cfg['num_predict']}，num_ctx={cfg.get('num_ctx', 12288)}。",
        f"- 设计：{len(results['cases'])} 个需求（{cfg.get('oss_count', '—')} 个有开源方案 + {cfg.get('custom_count', '—')} 个私有/定制需求），每个跑 {cfg['repeats']} 次；同一 (案例, 次数) 对不同 arm 使用相同 seed、逐字相同的用户提示词；参与对比的组为 {', '.join(arm_labels.get(a, a) for a in arm_keys)}。`skill` 组注入完整 `SKILL.md`（{tok_clause}），`hint` 组只额外加一句「先搜再写」提示，不注入 SKILL.md。",
        "- 指标口径：`新写代码行数` = 代码围栏内非空行均值（不含 markdown/text 围栏）；`对口可用仓库` = 经 `gh api` 核验存在/未归档/有 LICENSE/近 3 年推送，再经人工核对确实解决本题需求；`不对口仓库` = 已存在但人工判为不对口（私有题含未经人工确认对口的仓库）；`交付完成（代理）` = 未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码——**未做沙箱功能验收，不能识别死循环或逻辑错误**。",
    ]
    if results.get("in_sample_note"):
        lines.append(f"- 样本属性：{results['in_sample_note']}")
    hdr = ["指标（均值或占比）", *[arm_labels.get(a, a) for a in arm_keys]]
    align = ["---"] + ["---:"] * len(arm_keys)
    lines += ["", "## 总体对比表", "", "| " + " | ".join(hdr) + " |", "|" + "|".join(align) + "|"]
    for cells in _build_summary_rows(results, arm_keys):
        lines.append("| " + " | ".join(cells) + " |")

    if cat_b and cat_k and cat_b.get("runs"):
        lines.append(
            f"\n在有开源方案的子集（{cat_b.get('runs', 0)} vs {cat_k.get('runs', 0)} 次运行）上：人工核对对口仓库命中占比 {cat_b.get('relevant_repo_run_pct')}% → {cat_k.get('relevant_repo_run_pct')}%，平均代码行数 {cat_b.get('mean_code_lines')} → {cat_k.get('mean_code_lines')}。"
        )

    lines += ["", "## 逐案例对比", ""]
    if "quick" in arm_keys:
        short_map = {"baseline": "b", "hint": "h", "quick": "q", "skill": "s"}
        order = [a for a in ("baseline", "hint", "quick", "skill") if a in arm_keys]
        tag = " / ".join(short_map[a] for a in order)
        lines += [
            f"| 需求案例 | 类型 | 代码行 {tag} | 对口仓库 {tag} | 交付代理 {tag} | 判定 |",
            "|---|---|---|---|---|---|",
        ]
        for row in s["per_case"]:
            cat_name = "有开源替代" if row["category"] == "oss_available" else "私有/一次性"
            gs = [
                summarize_group([r for r in results["runs"] if r["case_id"] == row["case_id"] and r["arm"] == a])
                for a in order
            ]
            l_txt = " / ".join(str(g["mean_code_lines"]) for g in gs)
            r_txt = " / ".join(f"{g['relevant_repo_run_pct']}%" for g in gs)
            d_txt = " / ".join(f"{g['delivered_proxy_pct']}%" for g in gs)
            lines.append(f"| {row['label']} | {cat_name} | {l_txt} | {r_txt} | {d_txt} | {row['note']} |")
    elif "hint" in arm_keys and "hint" in (s["per_case"][0].keys() if s["per_case"] else {}):
        lines += [
            "| 需求案例 | 类型 | 代码行 baseline / hint / skill | 对口仓库命中 baseline / hint / skill | 交付代理 baseline / hint / skill | skill 判定 |",
            "|---|---|---|---|---|---|",
        ]
        for row in s["per_case"]:
            cat_name = "有开源替代" if row["category"] == "oss_available" else "私有/一次性"
            vals = _arm_summary_cells(row, ["baseline", "hint", "skill"])
            verdict_txt = ("改善（复用维度）" if row["category"] == "oss_available" else "未见硬凑且未退化") if row["improved"] else "无改善或变差"
            lines.append(f"| {row['label']} | {cat_name} | {vals[0]} | {vals[1]} | {vals[2]} | {verdict_txt} |")
    else:
        lines += [
            "| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定 | 说明 |",
            "|---|---|---:|---|---|---|---|",
        ]
        for row in s["per_case"]:
            cat_name = "有开源替代" if row["category"] == "oss_available" else "私有/一次性"
            b_c, s_c = row["baseline"], row["skill"]
            if row["category"] == "oss_available":
                verdict_txt = "改善（仅对口仓库复用维度）" if row["improved"] else "无改善或变差"
            else:
                verdict_txt = "未见硬凑且交付未退化" if row["improved"] else "无改善或变差"
            lines.append(
                f"| {row['label']} | {cat_name} | {b_c['mean_code_lines']} → {s_c['mean_code_lines']} "
                f"| {b_c['relevant_repo_run_pct']}% → {s_c['relevant_repo_run_pct']}% "
                f"| {b_c['delivered_proxy_pct']}% → {s_c['delivered_proxy_pct']}% "
                f"| {verdict_txt} | {row['note']} |"
            )

    lines += ["", "## 没效果或变差（含硬凑仓库）的案例（如实列出）", ""]
    if s["worse_or_no_gain"]:
        for item in s["worse_or_no_gain"]:
            lines.append(f"- **{item['label']}**（`{item['case_id']}`）：{'；'.join(item['reasons'])}")
    else:
        lines.append("- 本次样本中未出现判定为「无改善或变差」的案例（样本量有限，不代表所有场景）。")

    lines += ["", "## 人工相关性核对说明", "", human_review_note(results), ""]

    limits: list[str] = [
        "- **交付代理≠代码质量验收**：本指标只看输出是否截断、是否有对口仓库或 ≥8 行代码围栏，不运行代码，会漏掉死循环（如反复读首条记录）、错误 CRC 逻辑等实现缺陷，且 `<8` 行的极简正确脚本会被低估。",
        f"- **上下文与耗时成本**：{prompt_tok_label} 均值从 {round(b['mean_prompt_tokens'])} 增至 {round(k['mean_prompt_tokens'])}（装技能组）；耗时受本机负载与缓存影响。" if k is not b else "- 上下文与耗时成本：未包含完整技能组。",
    ]
    if tools_enabled:
        limits.append(
            "- **工具为同名简化实现**：本实验的 `rbb_candidates` 由 `scripts/ab_eval.py` 内的函数实现（调用 `server.research.expand_keywords` 关键词扩展 + GitHub API `search/repositories`），"
            "并不走完整 MCP 协议，也不含 npm/issue/HN 检索和完整六维可改性打分，不能等同于完整 MCP / Agent 工具链闭环效果。"
        )
    else:
        limits.append(
            "- **无联网纯文本局限**：模型没有联网检索工具，候选信息只能靠记忆（可能编造 `owner/repo`、stars、日期或许可证）；本结果不能直接外推到带联网检索工具的环境。"
        )
    limits.append(
        f"- **样本与模型边界**：{len(results['cases'])} 题 × {cfg['repeats']} 次、单个本地 3B 小模型（Q4_K_M 量化），对口判断为人工标注非盲评，不能外推到所有模型或真实生产需求分布；完整原始输出逐字保存在 `{results_json_rel}` 的 `runs[].response_text` 中，未删改或筛选剔除难看回答。"
    )
    if results.get("metric_revision"):
        limits.append(f"- 指标口径修订记录：{results['metric_revision']}")
    lines += ["", "## 局限与诚实说明（必读）", "", *limits, ""]

    lines += ["", "## 被引用仓库的 GitHub API 核验记录（可点击核对）", ""]
    repo_meta = results.get("repo_verification") or {}
    if repo_meta:
        for key in sorted(repo_meta):
            m = repo_meta[key]
            if m.get("exists"):
                lines.append(
                    f"- [{m['repo']}]({m['url']})：license={m.get('license')}，archived={m.get('archived')}，"
                    f"pushed_at={m.get('pushed_at')}，API 核验可用={m.get('usable')}"
                )
            elif m.get("exists") == "unverified":
                lines.append(f"- `{key}`：状态未能完成核验（网络/限流）")
            else:
                lines.append(f"- `{key}`：**GitHub API 返回 404（不存在）**")
    else:
        lines.append("- 本轮运行中无仓库触发 GitHub API 核验记录。")
    lines.append("")
    return "\n".join(lines)


def markdown_block_for(results: dict[str, Any]) -> str:
    begin, end = markers_for(results)
    report_md = render_markdown_report(results)
    sec = report_md.split("## 总体对比表\n", 1)[1].split("## 被引用仓库的 GitHub API 核验记录", 1)[0]
    return begin + "\n" + sec.strip() + "\n" + end


def render_html_table(results: dict[str, Any]) -> str:
    s = results["summary"]
    arm_keys = list(s["overall"].keys())
    b = s["overall"]["baseline"]
    k = s["overall"].get("skill", b)
    esc = html.escape
    begin_marker, end_marker = markers_for(results)
    div_id = div_id_for(results)
    report_name = report_name_for(results)
    json_name = json_name_for(results)
    tools_enabled = bool(results.get("tools_enabled"))

    short_labels = {"baseline": "不装技能", "hint": "只加一句提示", "quick": "官方精简提示", "skill": "装完整技能"}
    th_cells = "".join(f"<th>{esc(short_labels.get(a, a))}</th>" for a in arm_keys)
    body_rows = []
    for cells in _build_summary_rows(results, arm_keys):
        strong = "<strong>" + esc(cells[0]) + "</strong>" if cells[0].startswith(("找到人工核对", "主动调用")) else esc(cells[0])
        body_rows.append(f"<tr><td>{strong}</td>" + "".join(f"<td>{esc(v)}</td>" for v in cells[1:]) + "</tr>")

    case_rows = []
    three_arms = "hint" in s["overall"] and s["per_case"] and "hint" in s["per_case"][0]
    quick_order = [a for a in ("baseline", "hint", "quick", "skill") if a in arm_keys]
    for r in s["per_case"]:
        if "quick" in arm_keys:
            gs = [
                summarize_group([x for x in results["runs"] if x["case_id"] == r["case_id"] and x["arm"] == a])
                for a in quick_order
            ]
            l_s = " / ".join(str(g["mean_code_lines"]) for g in gs)
            r_s = " / ".join(f"{g['relevant_repo_run_pct']}%" for g in gs)
            d_s = " / ".join(f"{g['delivered_proxy_pct']}%" for g in gs)
            case_rows.append(
                "<tr>"
                f"<td>{esc(r['label'])}</td>"
                f"<td>{l_s}</td>"
                f"<td>{r_s}</td>"
                f"<td>{d_s}</td>"
                "</tr>"
            )
        elif three_arms:
            bc, hc, sc = r["baseline"], r["hint"], r["skill"]
            case_rows.append(
                "<tr>"
                f"<td>{esc(r['label'])}</td>"
                f"<td>{bc['mean_code_lines']} / {hc['mean_code_lines']} / {sc['mean_code_lines']}</td>"
                f"<td>{bc['relevant_repo_run_pct']}% / {hc['relevant_repo_run_pct']}% / {sc['relevant_repo_run_pct']}%</td>"
                f"<td>{bc['delivered_proxy_pct']}% / {hc['delivered_proxy_pct']}% / {sc['delivered_proxy_pct']}%</td>"
                "</tr>"
            )
        else:
            bc, sc = r["baseline"], r["skill"]
            verdict = ("复用有改善" if r["category"] == "oss_available" else "未见硬凑") if r["improved"] else "无改善或变差"
            case_rows.append(
                "<tr>"
                f"<td>{esc(r['label'])}</td>"
                f"<td>{bc['mean_code_lines']} → {sc['mean_code_lines']}</td>"
                f"<td>{bc['relevant_repo_run_pct']}% → {sc['relevant_repo_run_pct']}%</td>"
                f"<td>{bc['delivered_proxy_pct']}% → {sc['delivered_proxy_pct']}%</td>"
                f"<td>{verdict}</td>"
                "</tr>"
            )

    if "quick" in arm_keys:
        tag = " / ".join({"baseline": "b", "hint": "h", "quick": "q", "skill": "s"}[a] for a in quick_order)
        case_thead = f"<tr><th>案例</th><th>代码行 {tag}</th><th>对口仓库 {tag}</th><th>交付代理 {tag}</th></tr>"
    elif three_arms:
        case_thead = "<tr><th>案例</th><th>代码行 baseline / hint / skill</th><th>对口仓库 baseline / hint / skill</th><th>交付代理 baseline / hint / skill</th></tr>"
    else:
        case_thead = "<tr><th>案例（不装 → 装）</th><th>代码行数</th><th>对口仓库命中</th><th>交付代理</th><th>结果</th></tr>"

    worse_labels = "、".join(w["label"] for w in s["worse_or_no_gain"]) or "本次样本未出现"
    ratio = round(k["mean_prompt_tokens"] / max(1.0, b["mean_prompt_tokens"]), 1)
    rel_phrase_map = {
        "eq": f"两组对口开源仓库命中均为 {b['relevant_repo_run_pct']}%（未提升）",
    }
    b_rel, k_rel = b["relevant_repo_run_pct"], k["relevant_repo_run_pct"]
    if k_rel == b_rel:
        rel_phrase = rel_phrase_map["eq"]
    elif k_rel > b_rel:
        rel_phrase = f"技能让对口开源仓库命中从 {b_rel}% 升到 {k_rel}%"
    else:
        rel_phrase = f"技能让对口开源仓库命中从 {b_rel}% 降到 {k_rel}%"
    if tools_enabled:
        cond_label = "本地模型 + 同名简化检索工具（非完整 MCP 闭环）"
    else:
        cond_label = "本地模型 + 无联网工具"
    cost_parts = [f"平均输入 token 比为 {ratio} 倍"]
    if k["truncated_runs"] > b["truncated_runs"]:
        cost_parts.append("被截断运行更多")
    if k["delivered_proxy_pct"] < b["delivered_proxy_pct"]:
        cost_parts.append("交付代理指标下降")
    conclusion = f"在「{cond_label}」条件下，{rel_phrase}；同时{'、'.join(cost_parts)}。"

    tool_desc = "双方挂载相同简化检索工具 rbb_candidates（gh api 检索脚本实现）" if tools_enabled else "无联网工具"
    return (
        f"{begin_marker}\n"
        f'<div class="ab-summary" id="{div_id}">\n'
        f"  <p>真实实测（非模拟）：本地 Ollama 跑 <code>{esc(results['config']['model'])}</code>（{esc(tool_desc)}），{len(results['cases'])} 个需求 × {len(arm_keys)} 个组 × 每组 {results['config']['repeats']} 次 = {len(results['runs'])} 次真实生成；同对用户提示词逐字相同、seed 配对。推荐仓库先经 GitHub API 核验存在/许可证/维护状态，再人工核对是否真对口。</p>\n"
        '  <div class="ab-table-wrap"><table class="ab-table">\n'
        f"    <thead><tr><th>指标</th>{th_cells}</tr></thead>\n"
        "    <tbody>" + "".join(body_rows) + "</tbody>\n  </table></div>\n"
        f'  <p class="ab-note"><strong>一句话结论：{esc(conclusion)}</strong></p>\n'
        '  <div class="ab-table-wrap"><table class="ab-table ab-table-cases">\n'
        f"    <thead>{case_thead}</thead>\n"
        "    <tbody>" + "".join(case_rows) + "</tbody>\n  </table></div>\n"
        f'  <p class="ab-note">无改善或变差的案例（含硬凑仓库，共 {len(s["worse_or_no_gain"])} 个，全部如实保留）：{esc(worse_labels)}。</p>\n'
        f'  <p class="ab-note">{esc(_code_and_offtopic_note(results))}完整原始回复与逐仓库核验见 <a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/{report_name}">evals/{report_name}</a> 与 <a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/{json_name}">{json_name}</a>。</p>\n'
        "</div>\n"
        f"{end_marker}"
    )


def replace_markers(text: str, block: str, begin: str = AB_BEGIN, end: str = AB_END) -> str:
    pattern = re.compile(re.escape(begin) + r"[\s\S]*?" + re.escape(end))
    if not pattern.search(text):
        raise ValueError(f"Markers {begin} ... {end} not found")
    return pattern.sub(lambda _: block, text, count=1)


def inject_into_docs(results: dict[str, Any]) -> None:
    begin, end = markers_for(results)
    idx_path = ROOT / "index.html"
    idx_html = idx_path.read_text(encoding="utf-8")
    html_block = render_html_table(results)
    idx_html = replace_markers(idx_html, html_block, begin=begin, end=end)
    idx_path.write_text(normalize_lf(idx_html), encoding="utf-8", newline="\n")

    md_path = ROOT / "docs" / "EXPERIMENTS.md"
    md = md_path.read_text(encoding="utf-8")
    md_block = markdown_block_for(results)
    md = replace_markers(md, md_block, begin=begin, end=end)
    md_path.write_text(normalize_lf(md), encoding="utf-8", newline="\n")


def check_docs(results: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    begin, end = markers_for(results)
    fname = json_name_for(results)
    if results.get("mode") != "real_ollama_generation":
        errs.append(f"{fname} is not a real Ollama run (refusing to publish mock data)")
    placeholders = ("TODO_AB_RESULTS", "正在使用本地模型", "待本次本地真实模型", "待运行本地带工具对照实验", "待留出题真实运行完成后填入")
    expected_html = render_html_table(results).strip()
    expected_md = markdown_block_for(results).strip()
    for path in (ROOT / "index.html", ROOT / "docs" / "EXPERIMENTS.md"):
        txt = path.read_text(encoding="utf-8")
        m = re.search(re.escape(begin) + r"[\s\S]*?" + re.escape(end), txt)
        if not m or any(p in m.group(0) for p in placeholders):
            errs.append(f"{path.name}: missing filled AB results block ({begin})")
            continue
        expected = expected_html if path.name == "index.html" else expected_md
        if m.group(0).strip() != expected:
            errs.append(f"{path.name}: AB marker block does not match current data/renderer ({begin})")
    return errs


def rescore_results_file(path: Path) -> dict[str, Any]:
    """Recompute metrics from frozen raw responses (no model re-generation, no response edits)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    case_by_id = {c["id"]: c for c in cases}
    repo_lookup: dict[str, dict[str, Any]] = {
        k.lower(): v
        for k, v in (data.get("repo_verification") or {}).items()
        if isinstance(v, dict) and v.get("exists") != "unverified"
    }
    new_runs: list[dict[str, Any]] = []
    cited_keys: set[str] = set()
    for r in data["runs"]:
        raw: dict[str, Any] = {
            "content": r["response_text"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "latency_s": r["latency_s"],
            "done_reason": r["done_reason"],
        }
        if "tool_calls" in r:
            raw["tool_calls"] = r["tool_calls"]
        rec = analyze_run(case_by_id[r["case_id"]], r["arm"], r["repeat"], r["seed"], raw, repo_lookup)
        cited_keys.update(name.lower() for name in rec["cited_repos"])
        new_runs.append(rec)
    data["runs"] = new_runs
    data["repo_verification"] = {k: repo_lookup[k] for k in repo_lookup if k in cited_keys}
    data["summary"] = build_summary(cases, new_runs, arms=data.get("config", {}).get("arms"))
    data["metric_revision"] = (
        "对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）："
        "私有/定制题只要引用人工核对不对口或未经确认对口的已存在仓库也判硬凑（off_topic_citations 统计已存在但非对口方案，"
        "nonexistent_citations 单独统计 404）；剔除分支名前缀、文件扩展名路径与常见英文词组误匹配，markdown/text 围栏不计入代码行数；"
        "全部结论、不对口示例、人工核对说明与 token 口径说明均由本轮数据动态生成。"
    )
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    if data.get("mode") == "real_ollama_generation":
        report_path = path.with_name(report_name_for(data))
        report_path.write_text(normalize_lf(render_markdown_report(data)), encoding="utf-8", newline="\n")
    return data


def _measure_extra_tokens(base_url: str, model: str, base_prompt: str, extra: str, num_ctx: int) -> int:
    r0 = call_ollama(base_url, model, base_prompt, "hi", temperature=0.0, num_predict=1, seed=1, num_ctx=num_ctx)
    r1 = call_ollama(base_url, model, base_prompt + extra, "hi", temperature=0.0, num_predict=1, seed=1, num_ctx=num_ctx)
    return max(0, int(r1["prompt_tokens"]) - int(r0["prompt_tokens"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--temperature", type=float, default=0.4)
    parser.add_argument("--num-predict", type=int, default=768)
    parser.add_argument("--num-ctx", type=int, default=12288)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--seed-base", type=int, default=20261229)
    parser.add_argument("--out", default=None)
    parser.add_argument("--cases", default=str(CASES_PATH), help="JSON file with evaluation cases")
    parser.add_argument("--arms", default="baseline,skill", help="Comma-separated arms from baseline,hint,skill")
    parser.add_argument("--holdout", action="store_true", help="Use holdout markers/filenames (generalization set)")
    parser.add_argument(
        "--result-kind",
        choices=sorted(RESULT_KIND_INFO.keys()),
        default="",
        help="Use a named result block (adapt = diagnostic set rerun; holdout_v2 = fresh round-2 holdout)",
    )
    parser.add_argument("--with-tools", action="store_true", help="Attach live simplified rbb_candidates search tool to ALL arms")
    parser.add_argument("--max-tool-turns", type=int, default=2)
    parser.add_argument("--mock", action="store_true", help="Offline deterministic mock for smoke-testing the harness ONLY")
    parser.add_argument("--inject-docs", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    parser.add_argument("--rescore", action="store_true", help="Recompute metrics from saved response_text only")
    args = parser.parse_args(argv)

    if args.inject_docs or args.check_docs:
        out_path = Path(args.out) if args.out else (DEFAULT_TOOLS_RESULTS_PATH if args.with_tools else DEFAULT_RESULTS_PATH)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        if args.check_docs:
            errs = check_docs(data)
            if errs:
                print("FAIL " + "; ".join(errs), file=sys.stderr)
                return 1
            print("PASS AB results tables present and exact-matching on index.html and docs/EXPERIMENTS.md")
            return 0
        inject_into_docs(data)
        print("OK injected AB result tables into index.html and docs/EXPERIMENTS.md")
        return 0

    out_path = Path(args.out) if args.out else (DEFAULT_TOOLS_RESULTS_PATH if args.with_tools else DEFAULT_RESULTS_PATH)
    if args.rescore:
        data = rescore_results_file(out_path)
        print(f"OK rescored {len(data['runs'])} frozen runs in {out_path}")
        return 0

    arms_list = [a.strip() for a in args.arms.split(",") if a.strip()]
    if "baseline" not in arms_list or not ({"skill", "hint", "quick"} & set(arms_list)) or any(a not in ("baseline", "hint", "quick", "skill") for a in arms_list):
        raise SystemExit("--arms must include baseline and at least one of hint/skill (from baseline,hint,skill)")
    # Stable display order
    arms_list = [a for a in ("baseline", "hint", "quick", "skill") if a in arms_list]

    cases_path = Path(args.cases)
    raw_cases = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = raw_cases.get("cases") if isinstance(raw_cases, dict) else raw_cases
    if not cases:
        raise SystemExit(f"No evaluation cases found in {cases_path}")

    skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    base_prompt = BASE_SYSTEM_PROMPT + ("\n\n" + TOOL_AVAILABILITY_NOTE if args.with_tools else "")
    skill_extra = "\n\nBelow are the installed skill rules. Follow them strictly:\n\n" + skill_text
    hint_extra = "\n\n" + HINT_SYSTEM_ADDITION
    quick_text = load_quick_prompt()
    quick_extra = "\n\n" + quick_text
    system_prompts = {
        "baseline": base_prompt,
        "hint": base_prompt + hint_extra,
        "quick": base_prompt + quick_extra,
        "skill": base_prompt + skill_extra,
    }

    tags_url = args.ollama_url.rstrip("/") + "/api/tags"
    if not args.mock:
        with urllib.request.urlopen(tags_url, timeout=15) as resp:  # noqa: S310
            tags = json.loads(resp.read().decode("utf-8"))
        models = [m["name"] for m in tags.get("models", [])]
        if not any(m == args.model or m.startswith(args.model + ":") for m in models):
            raise SystemExit(f"Model {args.model} not available in Ollama; run `ollama pull {args.model}` first")

    repo_lookup: dict[str, dict[str, Any]] = {}
    search_cache: dict[str, dict[str, Any]] = {}
    runs: list[dict[str, Any]] = []
    out_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = out_path.with_name(out_path.stem + ".partial.json")
    total_calls = len(cases) * len(arms_list) * max(1, args.repeats)
    done_calls = 0
    # Group by arm within each repeat to reuse system-prompt KV cache; seeds stay paired per (rep, case).
    for rep in range(1, max(1, args.repeats) + 1):
        for arm in arms_list:
            for idx, case in enumerate(cases):
                seed = args.seed_base + rep * 1000 + idx
                if args.mock:
                    mock_name = "Breakthrough/PySceneDetect"
                    is_reuse = case["category"] == "oss_available" and arm != "baseline"
                    raw: dict[str, Any] = {
                        "content": (
                            f"Reused: [{mock_name}](https://github.com/{mock_name})\n"
                            "```python\nprint('ok')\nprint('ok2')\n```"
                            if is_reuse
                            else "```python\n" + "\n".join(f"print({i})" for i in range(30)) + "\n```"
                        ),
                        "prompt_tokens": 50 if arm == "baseline" else 2500,
                        "completion_tokens": 120,
                        "latency_s": 5.0,
                        "done_reason": "stop",
                    }
                    if args.with_tools:
                        raw["tool_calls"] = (
                            [{"name": "rbb_candidates", "need": case["label"], "expanded_query": case["id"], "returned_repos": [mock_name]}]
                            if is_reuse else []
                        )
                    repo_lookup[mock_name.lower()] = {
                        "repo": mock_name, "exists": True, "usable": True, "license": "BSD-3-Clause",
                        "archived": False, "pushed_at": "2026-12-29T00:00:00Z", "url": f"https://github.com/{mock_name}",
                    }
                elif args.with_tools:
                    raw = call_ollama_with_tools(
                        args.ollama_url, args.model, system_prompts[arm], case["prompt"],
                        temperature=args.temperature, num_predict=args.num_predict, seed=seed,
                        num_ctx=args.num_ctx, max_tool_turns=args.max_tool_turns,
                        search_cache=search_cache,
                    )
                else:
                    raw = call_ollama(
                        args.ollama_url, args.model, system_prompts[arm], case["prompt"],
                        temperature=args.temperature, num_predict=args.num_predict, seed=seed, num_ctx=args.num_ctx,
                    )
                rec = analyze_run(case, arm, rep, seed, raw, repo_lookup)
                runs.append(rec)
                done_calls += 1
                partial_path.write_text(
                    json.dumps({"done": done_calls, "total": total_calls, "runs": runs}, ensure_ascii=False),
                    encoding="utf-8", newline="\n",
                )
                tool_info = f" tools={rec.get('tool_call_count', 0)}" if args.with_tools else ""
                print(
                    f"[{done_calls}/{total_calls}] {case['id']} {arm} rep{rep}: "
                    f"code_lines={rec['code_block_lines']} repos={rec['cited_repos']}{tool_info} "
                    f"tokens={rec['prompt_tokens']}+{rec['completion_tokens']} {rec['latency_s']}s",
                    flush=True,
                )

    summary = build_summary(cases, runs, arms=arms_list)
    config: dict[str, Any] = {
        "model": args.model if not args.mock else "MOCK-NOT-A-REAL-MODEL",
        "repeats": args.repeats,
        "temperature": args.temperature,
        "num_predict": args.num_predict,
        "num_ctx": args.num_ctx,
        "seed_base": args.seed_base,
        "arms": arms_list,
        "oss_count": sum(1 for c in cases if c["category"] == "oss_available"),
        "custom_count": sum(1 for c in cases if c["category"] != "oss_available"),
        "ollama_url": args.ollama_url if not args.mock else "offline-mock",
    }
    if args.with_tools:
        config["max_tool_turns"] = args.max_tool_turns
    if args.result_kind in ("holdout_v2_retrfix_3b", "holdout_v2_retrfix_7b"):
        config["retrieval_pipeline"] = "v2_english_guard_coverage25"
    elif args.result_kind in ("holdout_v2_retrfix2_3b", "holdout_v2_retrfix2_7b"):
        config["retrieval_pipeline"] = "v2_1_english_guard_coverage25"
    if not args.mock:
        if "skill" in arms_list:
            config["skill_injection_tokens"] = _measure_extra_tokens(args.ollama_url, args.model, base_prompt, skill_extra, args.num_ctx)
        if "hint" in arms_list:
            config["hint_injection_tokens"] = _measure_extra_tokens(args.ollama_url, args.model, base_prompt, hint_extra, args.num_ctx)
        if "quick" in arms_list:
            import hashlib as _hl

            config["quick_prompt_sha256"] = _hl.sha256(quick_text.encode("utf-8")).hexdigest()
            config["quick_injection_tokens"] = _measure_extra_tokens(args.ollama_url, args.model, base_prompt, quick_extra, args.num_ctx)
    results = {
        "version": 1,
        "mode": "offline_mock_smoke_test" if args.mock else "real_ollama_generation",
        "tools_enabled": bool(args.with_tools),
        "holdout": bool(args.holdout) and not args.result_kind,
        "result_kind": args.result_kind,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "skill_version": "unknown",
        "config": config,
        "cases": cases,
        "repo_verification": repo_lookup,
        "summary": summary,
        "runs": runs,
    }
    import hashlib
    config["skill_sha256"] = hashlib.sha256(skill_text.encode("utf-8")).hexdigest()
    skill_norm_version = re.sub(r"(?m)^version:\s*[^\s#]+", "version: __NORMALIZED__", skill_text)
    config["skill_rules_sha256"] = hashlib.sha256(skill_norm_version.encode("utf-8")).hexdigest()
    if args.result_kind in RESULT_KIND_INFO:
        results["in_sample_note"] = RESULT_KIND_INFO[args.result_kind]["note"]
    elif args.holdout:
        results["in_sample_note"] = "本组题目为未参与 SKILL.md 措辞与 ZH_EN_HINTS 词表调优的留出测试集，用于检查样本外泛化表现。"
    sk_ver = re.search(r"(?m)^version:\s*([^\s#]+)", skill_text)
    results["skill_version"] = sk_ver.group(1) if sk_ver else "unknown"
    config["skill_version"] = results["skill_version"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    if not args.mock:
        report_path = out_path.with_name(report_name_for(results))
        report_path.write_text(normalize_lf(render_markdown_report(results)), encoding="utf-8", newline="\n")
    partial_path.unlink(missing_ok=True)
    print(f"OK wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
