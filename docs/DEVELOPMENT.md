# Developer guide

Everything here is optional for **users** who just want the skill installed and reuse rules enforced — see the main [README](../README.md#install) for the 30-second install. This page collects the Studio, compiler, local evidence server, MCP bridge, release bundle packaging, and the full host-placement / localization verification details.

## Turnkey Multi-Workbench Studio & Rule Console

`web/` is a static, zero-dependency, zero-CDN frontend (`file://` and GitHub Pages ready) backed by the compiled 54-host placement template registry (`hosts.registry.json`) and 6 browser-native engines:

- `web/workshop.html` — **Multi-Workbench AI Studio** (switch across 4 workbenches: **Skill · 54 hosts**, **Frontend UI · live sandboxed `<iframe>` preview**, **Plugin · 8 ecosystems: DSH / MCP / VS Code / Obsidian / Chrome MV3 / Dify / Raycast / Claude Desktop `.mcpb`**, and **Workflow · 5 platforms: Dify DSL / n8n / Coze / GitHub Actions AI / Python Agent with live pure-SVG topology preview**; local-only BYOK API configuration, 1-click AI Bridge snippets, drag-and-drop / `.zip` project import, inline **Reuse Check**, 12 showcase presets, persistent local Project Library, auto-fix, dry-run sandbox, and 1-click `.zip` install bundles). Live online at [GitHub Pages](https://1-dcjiang.github.io/reuse-before-build/).
- `web/index.html` — all 54 hosts: OS install paths, line-numbered preview, budget highlights, 1-click `.zip` install bundle download, real SHA-256 self-check, and quick C-class paste drawer.
- `web/compare.html` — segment-aligned diff across hosts. A green banner means the rule body is verbatim-identical everywhere and only packaging differs; a red banner means a rule body was edited.
- `web/evidence.html` — offline verification evidence board + browser-direct 3-round research (GitHub / npm / HN + `verdict.md` export & staleness recheck even under `file://`) + optional local server mode via `python start.py`.

Open directly in a browser (zero backend needed) or launch the local turnkey Studio (`127.0.0.1:8787`):

```bash
# Option 1: Zero-backend static open
open web/workshop.html     # macOS
start web\workshop.html    # Windows

# Option 2: Turnkey local server + auto-open Studio + MCP configs
start.cmd                  # Windows (double-click or CLI)
./start.sh                 # macOS / Linux
python start.py --print-mcp  # Print ready-to-paste Claude / Cursor / Codex / DSH MCP configs
```

## Compiler, local evidence workbench & MCP

Requires **Python 3.10+** with zero third-party runtime dependencies (pure Python standard library):

```bash
# 1. Compile all 54 hosts into dist/<slug>/ + dist/manifest.json (and verify invariants/budgets)
python -m compiler.compile
python -m compiler.compile --check

# 2. Run the 3-round research + deep modifiability audit + local evidence server (127.0.0.1 only)
python -m server.app                    # opens http://127.0.0.1:8787/evidence.html

# 3. Expose 8 tools over stdio MCP (rbb_candidates, rbb_verdict, rbb_pack, rbb_check, rbb_audit, rbb_workshop_check, rbb_workshop_sandbox, rbb_workshop_pack)
python -m mcp.server

# 4. Run the full end-to-end verification gate
python scripts/full_verify.py
```

> **Upgrading from an older version:** if you have a pre-existing `dist/` directory lacking the `.rbb-compiled-dist` marker, delete `dist/` once before re-running `python -m compiler.compile` (the compiler refuses to overwrite an unmarked non-empty directory by design).

**Note on `file://`:** mobile browsers block script loading from `file://`, so a phone opening a copied file renders styles but no host list. Serve over http(s) for mobile checks.

## Vendored release assets
Each tag publishes a verifiable bundle for downstream vendors:

- `reuse-before-build-v<version>.zip` — lean end-user runtime skill bundle (compiled `skill_dir` files + `QUICK_PROMPT.md` + `LICENSE` + short `README.md`, <400 KB uncompressed; no `evals/`, tests or servers. For full source use GitHub's built-in *Source code* archives).
- `reuse-before-build-dist-v<version>.zip` — the compiled full `dist/` bundle (54 host outputs + `manifest.json`).
- `manifest.json` — compiled host artifact index (for static web / downstream consumers).
- `integration-seam.md` — the stable-entrypoint / thin-adapter guide.
- `SHA256SUMS` — SHA-256 for all four files above.

Verify before unpacking:

```bash
sha256sum -c SHA256SUMS
```

Rebuild the same bundle from a checkout:

```bash
python scripts/make_release_bundle.py --version <version> --out-dir dist
```

The builder refuses to run unless `--version` matches `SKILL.md`, `v<version>` exists and points at `HEAD`, and the worktree is clean; it archives the **tag**, not `HEAD`, and will not overwrite an existing zip / `integration-seam.md` / `SHA256SUMS`.

## Install options & localization checks

Four placements — pick by host. Exact platform list, rule-file names and character budgets are in [`references/host-adapters.md`](references/host-adapters.md).

**① Skill directory** (Claude / any Agent Skills host / DeepSeek Harness)
Drop the lean skill folder (extracted from the Release `reuse-before-build-v<version>.zip` or `dist/agent-skills/skill/`, not the whole dev repo) into the skills directory. `SKILL.md` frontmatter is read automatically; `references/` loads on demand. In DSH: `~/.dsh/skills/reuse-before-build/` (user), `<repo>/.dsh/skills/` (project, root = nearest `.git` ancestor), or `~/.agents/skills/` (shared with Codex). DSH discovers only one level — keep the folder bundle, don't flatten to `reuse-before-build.md` — and renders at most 500 characters of `description` into the catalog, which is why this skill's description is kept to 217.

**② Repo rule file** (coding agents)
Put the full compiled host file from `dist/<host>/` (generated via `python -m compiler.compile`, or copied/downloaded from `web/index.html`) into `AGENTS.md` at the repo root — the cross-tool standard (note: the `strict-gate` / `严格版` block in `references/host-adapters.md` is an addendum only, not the full ruleset). Claude Code uses `CLAUDE.md`, Copilot `.github/copilot-instructions.md`, Cursor `.cursor/rules/*.mdc`, Windsurf `.windsurf/rules/*.md`, Cline `.clinerules/`, Kiro `.kiro/steering/*.md`.

**③ Custom instructions** (chat AIs)
Paste the condensed prompt (English or Chinese) into settings. Where project knowledge files exist (ChatGPT Projects, Claude Projects, Gemini Gems), upload the full edition too.

A pasted prompt is the easiest way to end up with "a different skill": one edited word and nobody knows which version is installed six months later. Every paste-ready block is anchored in `references/host-adapters.md` and hashed in `prompt-digests.json`, so the copy can be identified afterwards:

```bash
python scripts/prompt_digest.py --check my-pasted-prompt.txt   # MATCH id=zh-condensed version=p1, or NO MATCH
python scripts/prompt_digest.py --verify                       # registry vs markdown, run before every release
```

The digest normalizes CRLF, trailing spaces and outer blank lines, so ordinary copy-paste noise does not produce a false alarm — an actual wording change always does.

**④ Self-hosted agents**
First block of the system prompt, plus tool notes for `web_search` / `fetch` / `gh`. Without tools, follow the capability-degradation table in the skill.

**⑤ Let it localize itself**
The skill carries a self-localization section: an agent loading it in a host with different conventions (other frontmatter keys, a flat prompt, a different language, a plugin manifest, a smaller budget) rewrites the packaging to match its own format — and keeps the rules fixed. Useful when you drop it somewhere this README never listed: it adapts instead of failing.

**⑥ Check that the localization did not gut the rules**
The parts that must survive are frozen in a delimited block (`RBB:INVARIANTS`), its SHA-256 is stored in `localization.contract.json`, and one command decides:

```bash
python scripts/verify_localized.py <localized-copy>
```

`PASS` means the block is intact — either verbatim (hash matches, so any edit is caught) or, for a
translated copy carrying a `RBB:INVARIANTS:LANG:` marker, that the block still holds exactly 1..6
numbered rules (only column-0 numbering counts, so indented sub-items don't confuse it), each rule's
anchor survives, all nine skill-level anchors survive, and the copy ends with the
`localized: host=… | kept=… | changed=… | unsupported=…` line (tolerating up to 8 trailing non-empty
lines for a copyright footer). The block is located outside code fences, so a fenced demo of the
markers earlier in the file cannot hijack it. Exit `1` lists exactly what went missing.

Run acceptance **without any flag**: `--canonical` only works on the two reference files listed in
the contract, and is refused (`rc 2`) for any other path — a localized copy cannot exempt itself from
the declaration check. `--contract` likewise only accepts the bundled contract; pointing it at an
empty contract no longer bypasses the checks. The checker sits outside the model on purpose: a model's own "I kept all the
rules" is not evidence.

Honest limit: it catches deletion, renumbering, a dropped rule, a missing declaration, and a hash
mismatch disguised as verbatim. It does **not** catch a rewrite that keeps every rule title and anchor
but softens the wording ("should consider" for "must"). Read the `kept` / `changed` line for that.
