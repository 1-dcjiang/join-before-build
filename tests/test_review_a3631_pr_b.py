"""Regression tests for review v1.3.8 (A3631) PR B: workbench, research, compiler, docs.

Runs real JS shipped in web/assets inside Node's vm (no mocks of workbench internals)
and real Python compile / research functions offline.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from compiler.compile import compile_all, write_output
from compiler.renderers._common import (
    EN_SECONDARY_TABLE_NOTES,
    EN_WORKFLOW_AND_CONSTRAINTS,
)
from server.research import expand_keywords, run_three_round_research

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "web" / "assets"


def run_node_json(script: str) -> dict:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not available")
    proc = subprocess.run(
        [node, "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=90,
    )
    if proc.returncode != 0:
        raise AssertionError(f"node failed: {proc.stderr}\n{proc.stdout}")
    return json.loads(proc.stdout)


def load_js_setup(rel_names: list[str], extra_ctx: str = "") -> str:
    ctx_init = (
        "const fs = require('fs'); const vm = require('vm');\n"
        "const path = require('path');\n"
        f"const base = {json.dumps(str(ASSETS).replace(chr(92), '/'))};\n"
        f"const ctx = {{ TextEncoder, TextDecoder, URL, encodeURIComponent, setTimeout, clearTimeout, console, {extra_ctx} }};\n"
        "ctx.window = ctx; ctx.globalThis = ctx;\n"
    )
    loads = "".join(
        f"vm.runInNewContext(fs.readFileSync(path.join(base, {json.dumps(n)}), 'utf8'), ctx);\n"
        for n in rel_names
    )
    return ctx_init + loads


class TestSkillAutoFixAndLintParity(unittest.TestCase):
    def test_autofix_keeps_unindented_list_comments_and_lint_parity(self):
        setup = load_js_setup(["wb-skill.js"])
        script = setup + r"""
const W = ctx.RBBSkillWorkbench;
const src = [
  '---',
  'name: Bad Name',
  'allowed-tools:',
  '- Read',
  '- Write',
  '',
  '# keep this comment',
  'description: Keep existing description',
  '---',
  '',
  '# Body heading',
  'body text unchanged',
  ''
].join('\n');
const fixed = W.autoFix({ 'SKILL.md': src }, 'fallback-name');
const out = fixed.files['SKILL.md'];

const riskyLines = [
  'key1 = "-----BEGIN OPENSSH PRIVATE KEY-----"',
  'const a = "sk-live-1234567890abcdefghijklmnopqrstuvwxyz";',
  'const b = "sk-test-1234567890abcdefghijklmnopqrstuvwxyz";',
  'cmd1 | iex',
  'subprocess.run(["x"], shell=True)',
  'os.system("echo hi")'
].join('\n');
const rep = W.lint({
  'SKILL.md': '---\nname: ok-name\ndescription: ok desc\nlicense: MIT\n---\n# ok\n',
  'script.py': riskyLines
});
const cleanRep = W.lint({
  'SKILL.md': '---\nname: ok-name\ndescription: ok desc\nlicense: MIT\n---\n# ok\n',
  'clean.py': 'value = "sk-short"\nprint("hello world")\n'
});
process.stdout.write(JSON.stringify({
  out,
  actions: fixed.actions,
  secretCount: rep.issues.filter(i => i.code === 'HARDCODED_SECRET').length,
  riskyCount: rep.issues.filter(i => i.code === 'RISKY_SHELL_COMMAND').length,
  cleanIssues: cleanRep.issues.filter(i => i.code === 'HARDCODED_SECRET' || i.code === 'RISKY_SHELL_COMMAND').map(i => i.code)
}));
"""
        res = run_node_json(script)
        out = res["out"]
        self.assertIn("allowed-tools:\n- Read\n- Write\n\n# keep this comment", out)
        self.assertIn("license: MIT", out)
        self.assertIn("name: bad-name", out)
        self.assertIn("description: Keep existing description", out)
        self.assertIn("# Body heading\nbody text unchanged", out)
        self.assertGreaterEqual(res["secretCount"], 3, "PEM + sk-live + sk-test must all be flagged")
        self.assertGreaterEqual(res["riskyCount"], 3, "| iex, shell=True, os.system must be flagged")
        self.assertEqual(res["cleanIssues"], [])


class TestPreviewStrictCsp(unittest.TestCase):
    def test_existing_permissive_csp_still_gets_strict_policy_injected(self):
        setup = load_js_setup(["wb-ui.js"])
        script = setup + r"""
const U = ctx.RBBUIWorkbench;
const withHead = U.buildPreviewHtml({
  'index.html': '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src * \'unsafe-inline\' data: blob:;"></head><body><p>hi</p></body></html>',
  'styles.css': 'body { color: #111; }',
  'app.js': 'console.log(1);'
});
const withoutHead = U.buildPreviewHtml({
  'index.html': '<p>bare fragment</p>',
  'app.js': 'console.log(2);'
});
const metas = withHead.match(/<meta http-equiv="Content-Security-Policy"[^>]*>/g) || [];
process.stdout.write(JSON.stringify({
  metaCount: metas.length,
  firstIsStrict: Boolean(metas[0] && metas[0].includes("default-src 'none'") && metas[0].includes("base-uri 'none'")),
  immediatelyAfterHead: withHead.indexOf(metas[0]) < withHead.indexOf("http-equiv=\"Content-Security-Policy\" content=\"default-src *"),
  bareHasStrict: withoutHead.includes("default-src 'none'")
}));
"""
        res = run_node_json(script)
        self.assertEqual(res["metaCount"], 2)
        self.assertTrue(res["firstIsStrict"])
        self.assertTrue(res["immediatelyAfterHead"])
        self.assertTrue(res["bareHasStrict"])


class TestEvidenceUiRaceGuard(unittest.TestCase):
    def test_stale_browser_research_cannot_overwrite_newer_result(self):
        script = (
            "const fs = require('fs'); const vm = require('vm'); const path = require('path');\n"
            f"const base = {json.dumps(str(ASSETS).replace(chr(92), '/'))};\n"
            "const code = fs.readFileSync(path.join(base, 'evidence-ui.js'), 'utf8');\n"
            "const els = {}; const lsMap = {};\n"
            "function getEl(id) {\n"
            "  if (!els[id]) {\n"
            "    const ls = {}; lsMap[id] = ls;\n"
            "    els[id] = { id, value: '', textContent: '', innerHTML: '', disabled: false, style: {},\n"
            "      classList: { add: () => {}, remove: () => {} }, setAttribute: () => {}, getAttribute: () => '',\n"
            "      addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },\n"
            "      click: () => Promise.all((ls.click || []).map(fn => fn({ target: els[id] }))) };\n"
            "  }\n  return els[id];\n}\n"
            "const pending = {};\n"
            "const ctx = {\n"
            "  TextEncoder, TextDecoder, URL, encodeURIComponent, setTimeout, clearTimeout, console, Blob, Promise,\n"
            "  RBBBrowserResearch: {\n"
            "    buildManualChecklist: () => [],\n"
            "    runResearch: (need) => new Promise((resolve, reject) => { pending[need] = { resolve, reject }; })\n"
            "  },\n"
            "  document: { getElementById: getEl, createElement: () => getEl('tmp'), body: { appendChild: () => {}, removeChild: () => {} } },\n"
            "  navigator: {}, location: { protocol: 'https:', hostname: '1-dcjiang.github.io' }\n"
            "};\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            "vm.runInNewContext(code, ctx);\n"
            r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  getEl('need-input').value = 'query A';
  await getEl('btn-discover').click();
  getEl('need-input').value = 'query B';
  await getEl('btn-discover').click();
  pending['query B'].resolve({
    need: 'query B', verdict: 'Join', reason: 'fresh B', markdown: 'B_VERDICT_MD_TOKEN',
    next_action: { kind: 'pr', text: 'do B' }, candidates: []
  });
  await sleep(25);
  pending['query A'].resolve({
    need: 'query A', verdict: 'Build', reason: 'stale A', markdown: 'A_STALE_MD_TOKEN',
    next_action: { kind: 'build', text: 'do A' }, candidates: []
  });
  await sleep(25);
  const html = getEl('workbench-output').innerHTML;
  const status = getEl('workbench-status').textContent;
  process.stdout.write(JSON.stringify({
    hasB: html.includes('B_VERDICT_MD_TOKEN'),
    hasA: html.includes('A_STALE_MD_TOKEN'),
    status
  }));
})().catch(e => { console.error(e); process.exit(1); });
"""
        )
        res = run_node_json(script)
        self.assertTrue(res["hasB"], f"expected B in output, got: {res}")
        self.assertFalse(res["hasA"], f"stale A overwrote B: {res}")
        self.assertIn("Join", res["status"])


class TestProjectStoreNoSilentEviction(unittest.TestCase):
    def test_core_save_and_import_with_allow_evict_false_never_write_or_evict(self):
        script = r"""
const fs = require('fs'); const vm = require('vm');
const code = fs.readFileSync('web/assets/studio-core.js', 'utf8');
const quotaMap = {};
let limit = 1100;
const quotaStorage = {
  getItem: (k) => (Object.prototype.hasOwnProperty.call(quotaMap, k) ? quotaMap[k] : null),
  setItem: (k, v) => { if (String(v).length > limit) { const e = new Error('QuotaExceededError'); throw e; } quotaMap[k] = String(v); },
  removeItem: (k) => { delete quotaMap[k]; }
};
const ctx = { TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, localStorage: quotaStorage, Math, Date, JSON };
ctx.window = ctx; ctx.globalThis = ctx;
vm.runInNewContext(code, ctx);
const C = ctx.RBBStudioCore;
const first = C.ProjectStore.save({ id: 'keep-me', name: 'Keep', workbench: 'skill', files: { 'a.txt': 'x'.repeat(500) }, updatedAt: '2026-01-01T00:00:00Z' });
const beforeJson = quotaMap['rbb_studio_projects_v1'];
const blockedSave = C.ProjectStore.save({ id: 'new-big', name: 'NewBig', workbench: 'skill', files: { 'b.txt': 'y'.repeat(500) }, updatedAt: '2026-12-30T00:00:00Z' }, { allowEvict: false });
const metaAfterBlocked = C.ProjectStore.getLastMeta();
const storageUnchangedAfterSave = quotaMap['rbb_studio_projects_v1'] === beforeJson;
const idsUnchangedAfterSave = C.ProjectStore.list().map(p => p.id).join(',') === 'keep-me';

// Same project with allowEvict:true succeeds by evicting.
const allowedSave = C.ProjectStore.save({ id: 'new-big', name: 'NewBig', workbench: 'skill', files: { 'b.txt': 'y'.repeat(500) }, updatedAt: '2026-12-30T00:00:00Z' }, { allowEvict: true });

// Now test importAllJson with allowEvict:false at low limit.
const beforeImportJson = quotaMap['rbb_studio_projects_v1'];
const beforeImportIds = C.ProjectStore.list().map(p => p.id).sort().join(',');
const bundle = JSON.stringify({ version: 1, projects: [
  { id: 'imp-1', name: 'Imp1', workbench: 'skill', files: { 'c.txt': 'z'.repeat(600) } },
  { id: 'imp-2', name: 'Imp2', workbench: 'skill', files: { 'd.txt': 'w'.repeat(600) } }
] });
const blockedImp = C.ProjectStore.importAllJson(bundle, { allowEvict: false });
const storageUnchangedAfterImport = quotaMap['rbb_studio_projects_v1'] === beforeImportJson;
const idsUnchangedAfterImport = C.ProjectStore.list().map(p => p.id).sort().join(',') === beforeImportIds;

process.stdout.write(JSON.stringify({
  firstSaved: Boolean(first), blockedIsNull: blockedSave === null, metaAfterBlocked,
  storageUnchangedAfterSave, idsUnchangedAfterSave,
  allowedSavedId: allowedSave && allowedSave.id,
  impOk: blockedImp.ok, impNeedsEvict: Boolean(blockedImp.needsEvict),
  storageUnchangedAfterImport, idsUnchangedAfterImport
}));
"""
        res = run_node_json(script)
        self.assertTrue(res["firstSaved"])
        self.assertTrue(res["blockedIsNull"])
        self.assertTrue(res["metaAfterBlocked"]["needsEvict"])
        self.assertEqual(res["metaAfterBlocked"]["evicted"], 0)
        self.assertTrue(res["storageUnchangedAfterSave"])
        self.assertTrue(res["idsUnchangedAfterSave"])
        self.assertEqual(res["allowedSavedId"], "new-big")
        self.assertFalse(res["impOk"])
        self.assertTrue(res["impNeedsEvict"])
        self.assertTrue(res["storageUnchangedAfterImport"])
        self.assertTrue(res["idsUnchangedAfterImport"])


class TestCompilerScopedManifestAndRules(unittest.TestCase):
    def test_scoped_host_compile_merges_manifest_entries(self):
        with tempfile.TemporaryDirectory(prefix="rbb_scoped_manifest_") as tmp:
            out_dir = Path(tmp) / "dist"
            full = compile_all(ROOT)
            self.assertEqual(full.failures, [])
            write_output(out_dir, full.files)
            manifest_path = out_dir / "manifest.json"
            original_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            original_codex = next(e for e in original_manifest["entries"] if e["slug"] == "codex")
            original_other = next(e for e in original_manifest["entries"] if e["slug"] != "codex")

            scoped = compile_all(ROOT, only_slugs={"codex"})
            write_output(out_dir, scoped.files, only_slugs={"codex"})
            merged_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(merged_manifest["entries"]), len(full.manifest["entries"]))
            merged_codex = next(e for e in merged_manifest["entries"] if e["slug"] == "codex")
            self.assertEqual(merged_codex, scoped.manifest["entries"][0])
            self.assertEqual(original_codex["sha256"], merged_codex["sha256"])
            # Unscoped entries remain intact; manifest.json is valid JSON and no other host files were removed.
            other = next(e for e in merged_manifest["entries"] if e["slug"] == original_other["slug"])
            self.assertEqual(other["sha256"], original_other["sha256"])

            # Simulate a stale manifest entry for codex to prove --host refreshes it.
            stale = json.loads(manifest_path.read_text(encoding="utf-8"))
            for e in stale["entries"]:
                if e["slug"] == "codex":
                    e["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(stale), encoding="utf-8", newline="\n")
            proc = subprocess.run(
                [sys.executable, "-m", "compiler.compile", "--host", "codex", "--out-dir", str(out_dir)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=90,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            refreshed = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(refreshed["entries"]), len(full.manifest["entries"]))
            self.assertEqual(
                next(e for e in refreshed["entries"] if e["slug"] == "codex")["sha256"],
                original_codex["sha256"],
            )

    def test_common_rules_include_v137_disciplines_and_all_hosts_compile(self):
        self.assertIn("one-off/single-file/throwaway", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("unless long-term", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("normal Markdown", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("each once", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("opened repo pages", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("never memory", EN_WORKFLOW_AND_CONSTRAINTS)
        self.assertIn("only after code/contribution produced in this session", EN_SECONDARY_TABLE_NOTES)
        result = compile_all(ROOT)
        self.assertEqual(result.failures, [])
        agents_entry = next(e for e in result.manifest["entries"] if e["slug"] == "agents-md")
        self.assertLessEqual(agents_entry["budget"]["used"], agents_entry["budget"]["limit"])


class TestResearchOrderAndFourthQuery(unittest.TestCase):
    def test_chinese_hint_order_and_fourth_query_execution(self):
        exp = expand_keywords("图片压缩")
        self.assertEqual(exp["english_terms"][:3], ["image", "photo", "compress"])
        self.assertIn("image", exp["queries"][0])

        called_queries: list[str] = []

        def fake_gh(q: str, *, limit: int = 6, cache=None):
            called_queries.append(q)
            return [], None

        run_three_round_research(
            "video ffmpeg clip",
            gh_search=fake_gh,
            gh_issues=lambda q, **kw: ([], None),
            npm_search=lambda q, **kw: ([], None),
            crates_search=lambda q, **kw: ([], None),
            pypi_lookup=lambda n, **kw: (None, "http_404"),
            hn_search=lambda q, **kw: ([], None),
        )
        self.assertEqual(len(called_queries), 3, called_queries)
        self.assertTrue(called_queries[-1].endswith("plugin OR extension OR cli"), called_queries)


class TestHostAdaptersBudgetTableMatchesMeasuredLength(unittest.TestCase):
    def test_budget_table_uses_real_measured_lengths(self):
        text = (ROOT / "references" / "host-adapters.md").read_text(encoding="utf-8")
        zh = re.search(r"id=zh-condensed -->\n```text\n(.*?)\n```", text, re.S).group(1)
        en = re.search(r"id=en-condensed -->\n```text\n(.*?)\n```", text, re.S).group(1)
        guide = (ROOT / "references" / "zh-guide.md").read_text(encoding="utf-8")
        self.assertIn(f"{len(zh):,} 字符", text)
        self.assertIn(f"{len(en):,} 字符", text)
        self.assertIn(f"{len(guide):,} 字符", text)
        self.assertNotIn("| 500–1500 字 | 「精简版（中文）」或「Condensed prompt (English)」 |", text)
        self.assertIn("~540 words", text)
