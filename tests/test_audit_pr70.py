"""Regression tests for v1.3.4 PR #70 (issues #1, #2, #3, #10)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from server.app import EvidenceService
from server.research import expand_keywords
from server.scoring import decide_verdict, score_candidate

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "assets"
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


class TestBackendVerdictGatingPR70(unittest.TestCase):
    def test_expand_keywords_chinese_and_long_prose(self):
        zh = expand_keywords("帮我做一个番茄钟")
        self.assertIn("pomodoro", zh["english_terms"])
        self.assertIn("pomodoro", zh["queries"][0])
        self.assertNotIn("番茄钟", zh["queries"][0])

        long_en = expand_keywords(
            "Build a local first open source markdown table formatter with export to CSV and JSON support"
        )
        core_q = long_en["queries"][0]
        self.assertIn("markdown", core_q)
        self.assertIn("table", core_q)
        self.assertNotIn("first", core_q.split())

    def test_fail_closed_verdict_paths(self):
        short_need = "pomodoro timer"
        self.assertEqual(
            decide_verdict([], need=short_need, search_complete=True)["verdict"],
            "Build",
        )
        self.assertEqual(
            decide_verdict([], need="帮我做一个番茄钟", search_complete=True)["verdict"],
            "Unverified",
        )
        self.assertEqual(
            decide_verdict(
                [],
                need="Build an interactive zero-dependency web tool that opens directly offline.",
                search_complete=True,
            )["verdict"],
            "Unverified",
        )
        self.assertEqual(
            decide_verdict(
                [], need=short_need, search_complete=True, has_ecosystem_hits=True
            )["verdict"],
            "Unverified",
        )

        now_cand = {
            "full_name": "x/nolicense",
            "description": "unrelated",
            "stargazers_count": 10,
            "license": None,
        }
        from datetime import datetime, timezone

        row = dict(now_cand)
        scored = score_candidate(
            {
                **row,
                "pushed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            need="pomodoro timer",
        )
        self.assertEqual(
            decide_verdict(
                [scored], need="pomodoro timer", search_complete=True, has_ecosystem_hits=True
            )["verdict"],
            "Unverified",
        )
        self.assertEqual(
            decide_verdict([scored], need="帮我做一个番茄钟", search_complete=True)["verdict"],
            "Unverified",
        )
        self.assertEqual(
            decide_verdict([scored], need=short_need, search_complete=True)["verdict"],
            "Build",
        )

    def test_evidence_service_verdict_accepts_ecosystem_hits(self):
        svc = EvidenceService()
        out = svc.verdict(
            [],
            need="pomodoro timer",
            search_complete=True,
            has_ecosystem_hits=True,
        )
        self.assertEqual(out["verdict"], "Unverified")


class TestBrowserVerdictAndStorePR70(unittest.TestCase):
    def run_node(self, script: str) -> dict:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        proc = subprocess.run(
            [node, "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip(), f"empty stdout, stderr={proc.stderr}")
        return json.loads(proc.stdout)

    def test_browser_research_gating_and_keyword_expansion(self):
        br_path = json.dumps(str(WEB / "browser-research.js"))
        script = (
            "const fs = require('fs'); const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({br_path}, 'utf8'), ctx);\n"
            "const R = ctx.RBBBrowserResearch;\n"
            "const zh = R.expandNeedKeywords('帮我做一个番茄钟');\n"
            "const goals = [\n"
            "  'Verify existing open-source solutions and run structured checks before generating new code.',\n"
            "  'Build an interactive zero-dependency web tool that opens directly offline.',\n"
            "  'Create a minimal zero-dependency plugin ready for instant local installation.',\n"
            "  'Automate multi-step AI workflows with zero hardcoded secrets and clear node topology.'\n"
            "];\n"
            "const goalResults = goals.map(g => ({\n"
            "  q: R.buildSearchQuery(g, 64),\n"
            "  vStatic: R.decideVerdict([], g, { searchComplete: true, searchFailed: false }).verdict,\n"
            "  vBrowser: R.decideVerdict([], g, { searchComplete: true, searchFailed: false, browserMode: true }).verdict\n"
            "}));\n"
            "const unlic = R.scoreCandidate({ full_name: 'x/nolicense', description: 'unrelated', stargazers_count: 100, pushed_at: new Date().toISOString(), license: null }, 'pomodoro timer');\n"
            "process.stdout.write(JSON.stringify({\n"
            "  zhCore: zh.coreQuery, zhHasCjk: zh.hasCjk,\n"
            "  zhBuild: R.decideVerdict([], '帮我做一个番茄钟', { searchComplete: true }).verdict,\n"
            "  shortBuild: R.decideVerdict([], 'pomodoro timer', { searchComplete: true, searchFailed: false }).verdict,\n"
            "  browserEmptyBuild: R.decideVerdict([], 'pomodoro timer', { searchComplete: true, browserMode: true }).verdict,\n"
            "  ecoUnlic: R.decideVerdict([unlic], 'pomodoro timer', { searchComplete: true, packages: [{ name: 'pomodoro' }] }).verdict,\n"
            "  roundCountsEco: R.decideVerdict([], 'pomodoro timer', { searchComplete: true, rounds: { round2_npm: { status: 'ok', count: 3 } } }).verdict,\n"
            "  goalResults\n"
            "}));\n"
        )
        res = self.run_node(script)
        self.assertTrue(res["zhHasCjk"])
        self.assertIn("pomodoro", res["zhCore"])
        self.assertEqual(res["zhBuild"], "Unverified")
        self.assertEqual(res["shortBuild"], "Build")
        self.assertEqual(res["browserEmptyBuild"], "Unverified")
        self.assertEqual(res["ecoUnlic"], "Unverified")
        self.assertEqual(res["roundCountsEco"], "Unverified")
        for item in res["goalResults"]:
            self.assertEqual(item["vStatic"], "Unverified")
            self.assertEqual(item["vBrowser"], "Unverified")
            self.assertLessEqual(len(item["q"]), 64)
            self.assertFalse(item["q"].startswith("Verify existing"))

    def test_browser_research_chinese_cli_keyword_expansion(self):
        cases = [
            ("视频按场景切片", {"video", "scene", "split"}, {"video", "scene", "split"}),
            ("批量清除照片 EXIF GPS", {"exif", "gps", "strip", "photo"}, {"strip", "photo", "exif"}),
            ("按内容哈希找重复文件", {"duplicate", "dedup"}, {"duplicate", "dedup"}),
            ("HTTP 接口并发压测", {"http", "load", "benchmark", "concurrent"}, {"http", "load", "benchmark"}),
            ("SRT 字幕时间轴偏移", {"srt", "subtitle"}, {"srt", "subtitle"}),
            ("Markdown 表格对齐格式化", {"markdown", "table", "format"}, {"markdown", "table", "format"}),
            ("长视频切分", {"video", "scene", "split"}, {"video", "scene", "split"}),
            ("图片去重清理", {"image", "dedup", "duplicate", "clean", "strip"}, {"image", "dedup"}),
            ("PDF 合并拆分", {"pdf", "merge", "split"}, {"pdf", "merge", "split"}),
            ("JSON 差异对比", {"json", "diff", "compare"}, {"json", "diff", "compare"}),
            ("CSV 导入并批量重命名", {"csv", "import", "rename"}, {"csv", "import", "rename"}),
            ("批量改名", {"rename"}, {"rename"}),
            ("定时同步备份", {"cron", "schedule", "sync"}, {"cron", "schedule", "sync"}),
        ]
        br_path = json.dumps(str(WEB / "browser-research.js"))
        needs_json = json.dumps([need for need, _, _ in cases], ensure_ascii=False)
        script = (
            "const fs = require('fs'); const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({br_path}, 'utf8'), ctx);\n"
            "const R = ctx.RBBBrowserResearch;\n"
            f"const needs = {needs_json};\n"
            "const results = needs.map(n => {\n"
            "  const exp = R.expandNeedKeywords(n);\n"
            "  return {\n"
            "    need: n,\n"
            "    hasCjk: exp.hasCjk,\n"
            "    englishTerms: exp.englishTerms,\n"
            "    coreQuery: exp.coreQuery,\n"
            "    searchQuery: R.buildSearchQuery(n, 64)\n"
            "  };\n"
            "});\n"
            "process.stdout.write(JSON.stringify({ results }));\n"
        )
        res = self.run_node(script)
        self.assertEqual(len(res["results"]), len(cases))
        for item, (need, expected_terms, expected_query_terms) in zip(res["results"], cases):
            with self.subTest(need=need):
                self.assertTrue(item["hasCjk"])
                lower_terms = {t.lower() for t in item["englishTerms"]}
                self.assertTrue(
                    expected_terms.issubset(lower_terms),
                    f"{need!r}: expected {expected_terms} in {item['englishTerms']}",
                )
                core_tokens = set(item["coreQuery"].lower().split())
                search_tokens = set(item["searchQuery"].lower().split())
                self.assertTrue(
                    expected_query_terms.issubset(core_tokens),
                    f"{need!r}: expected {expected_query_terms} in coreQuery {item['coreQuery']!r}",
                )
                self.assertTrue(
                    expected_query_terms.issubset(search_tokens),
                    f"{need!r}: expected {expected_query_terms} in searchQuery {item['searchQuery']!r}",
                )
                self.assertIsNone(
                    _CJK_RE.search(item["coreQuery"]),
                    f"{need!r}: raw CJK left in coreQuery {item['coreQuery']!r}",
                )
                self.assertIsNone(
                    _CJK_RE.search(item["searchQuery"]),
                    f"{need!r}: raw CJK left in searchQuery {item['searchQuery']!r}",
                )
                self.assertTrue(item["searchQuery"])
                self.assertLessEqual(len(item["searchQuery"]), 64)
                self.assertLessEqual(len(item["coreQuery"].split()), 5)

    def test_project_store_and_draft_store_core(self):
        core_path = json.dumps(str(WEB / "studio-core.js"))
        script = (
            "const fs = require('fs'); const vm = require('vm');\n"
            "const storeData = {};\n"
            "let failWrites = false;\n"
            "const localStorage = {\n"
            "  getItem: k => Object.prototype.hasOwnProperty.call(storeData, k) ? storeData[k] : null,\n"
            "  setItem: (k, v) => { if (failWrites) throw new Error('QuotaExceededError'); storeData[k] = String(v); },\n"
            "  removeItem: k => { delete storeData[k]; }\n"
            "};\n"
            "const ctx = { TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, localStorage, crypto: require('crypto').webcrypto, Date, Math };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({core_path}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const p1 = C.ProjectStore.save({ name: '喝水提醒', workbench: 'skill', files: { 'SKILL.md': 'water' } });\n"
            "const p2 = C.ProjectStore.save({ name: '周报助手', workbench: 'skill', files: { 'SKILL.md': 'weekly' } });\n"
            "const bothDistinct = p1 && p2 && p1.id !== p2.id && C.ProjectStore.list().length === 2;\n"
            "const beforeImport = C.ProjectStore.list().length;\n"
            "const imp = C.ProjectStore.importAllJson(JSON.stringify({ version: 1, projects: [{ id: p1.id, name: '喝水提醒副本', workbench: 'skill', files: { 'SKILL.md': 'copy' } }] }));\n"
            "const afterImport = C.ProjectStore.list();\n"
            "const origKept = C.ProjectStore.get(p1.id).files['SKILL.md'] === 'water';\n"
            "const beforeFailedSaveJson = storeData['rbb_studio_projects_v1'];\n"
            "failWrites = true;\n"
            "const failedSave = C.ProjectStore.save({ name: '写不进去', workbench: 'skill', files: { 'SKILL.md': 'z'.repeat(50000) } });\n"
            "const failedMeta = C.ProjectStore.getLastMeta();\n"
            "failWrites = false;\n"
            "const storeUntouched = storeData['rbb_studio_projects_v1'] === beforeFailedSaveJson;\n"
            "const draftOk = C.DraftStore.save('skill', { name: '草稿一', activeFile: 'SKILL.md', files: { 'SKILL.md': 'draft body', '../bad': 'no' } });\n"
            "const draftLoaded = C.DraftStore.load().skill;\n"
            "process.stdout.write(JSON.stringify({\n"
            "  bothDistinct, id1: p1.id, id2: p2.id, beforeImport, afterCount: afterImport.length,\n"
            "  impImported: imp.imported, impRenamed: imp.renamed, origKept, loadedImp: imp.imported === 1,\n"
            "  failedIsNull: failedSave === null, failedMeta, storeUntouched, draftOk,\n"
            "  draftLoadedName: draftLoaded && draftLoaded.name,\n"
            "  draftHasBad: Boolean(draftLoaded && draftLoaded.files['../bad'])\n"
            "}));\n"
        )
        res = self.run_node(script)
        self.assertTrue(res["bothDistinct"])
        self.assertEqual(res["afterCount"], res["beforeImport"] + 1)
        self.assertEqual(res["impImported"], 1)
        self.assertEqual(res["impRenamed"], 1)
        self.assertTrue(res["origKept"])
        self.assertTrue(res["failedIsNull"])
        self.assertFalse(res["failedMeta"]["persisted"])
        self.assertTrue(res["failedMeta"]["storageFull"])
        self.assertTrue(res["storeUntouched"])
        self.assertTrue(res["draftOk"])
        self.assertEqual(res["draftLoadedName"], "草稿一")
        self.assertFalse(res["draftHasBad"])


class TestWorkshopUiPR70(unittest.TestCase):
    def test_workshop_project_draft_import_and_ai_guards(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        script = r"""
const fs = require('fs');
const vm = require('vm');
const crypto = require('crypto').webcrypto;
const paths = [
  'studio-core.js', 'wb-skill.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js',
  'ai-client.js', 'browser-research.js', 'workshop-showcases.js'
].map(f => 'WEBDIR/' + f);
const wsCode = fs.readFileSync('WEBDIR/workshop.js', 'utf8');

function makeStudio(sharedMem, opts) {
  opts = opts || {};
  const els = {};
  const listeners = {};
  function getEl(id) {
    if (!els[id]) {
      const ls = {};
      els[id] = {
        id, value: '', textContent: '', innerHTML: '', disabled: false, checked: true, hidden: false,
        style: {}, className: '',
        attrs: {},
        classList: { _s: new Set(), toggle(c, on) { if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); }, add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] || ''; },
        removeAttribute(k) { delete this.attrs[k]; },
        focus() { this.focused = true; },
        addEventListener(ev, fn) { (ls[ev] = ls[ev] || []).push(fn); },
        trigger(ev, extra) { return Promise.all((ls[ev] || []).map(fn => fn(Object.assign({ target: els[id] }, extra || {})))); },
        click() { return Promise.all((ls.click || []).map(fn => fn({ target: els[id] }))); }
      };
    }
    return els[id];
  }
  const docListeners = {};
  const winListeners = {};
  const storage = {
    getItem: k => Object.prototype.hasOwnProperty.call(sharedMem, k) ? sharedMem[k] : null,
    setItem: (k, v) => {
      if (opts.failWrites) throw new Error('QuotaExceededError');
      if (opts.failProjectWrites && k === 'rbb_studio_projects_v1') throw new Error('QuotaExceededError');
      sharedMem[k] = String(v);
    },
    removeItem: k => { delete sharedMem[k]; }
  };
  const leftListeners = {};
  const leftPane = {
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener: (ev, fn) => { (leftListeners[ev] = leftListeners[ev] || []).push(fn); }
  };
  function FileReaderMock() { this.onload = null; this.result = ''; }
  FileReaderMock.prototype.readAsText = function (file) {
    const self = this;
    setTimeout(() => { self.result = file._content || ''; if (self.onload) self.onload(); }, 0);
  };
  FileReaderMock.prototype.readAsArrayBuffer = function (file) {
    const self = this;
    setTimeout(() => { self.result = new Uint8Array(Buffer.from(file._content || '')).buffer; if (self.onload) self.onload(); }, 0);
  };
  const ctx = {
    URL, URLSearchParams, encodeURIComponent, decodeURIComponent, TextEncoder, TextDecoder,
    Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, Promise, JSON, Math, Date,
    crypto, FileReader: FileReaderMock, console,
    localStorage: storage, sessionStorage: storage,
    HOSTS: [{ slug: 'deepseek-harness', name: 'DSH', class: 'A', variant: 'skill_dir', target: '~/.dsh/skills/<slug>/', budget: { unit: 'chars', field: 'description', limit: 500 } }],
    confirm: (msg) => { ctx.__confirmCalls.push(String(msg)); return ctx.__confirmAnswer; },
    __confirmCalls: [], __confirmAnswer: true,
    document: {
      documentElement: { setAttribute: () => {} },
      body: { appendChild: () => {}, removeChild: () => {}, setAttribute: () => {}, classList: { toggle: () => {} } },
      getElementById: getEl,
      createElement: () => getEl('__tmp_' + Math.random()),
      querySelector: (sel) => sel === '.studio-pane.left' ? leftPane : null,
      querySelectorAll: () => [],
      addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); }
    },
    location: { protocol: 'file:', hostname: '', search: '' },
    addEventListener: (ev, fn) => { (winListeners[ev] = winListeners[ev] || []).push(fn); },
    fetch: async (url) => ({ ok: false, status: 404, json: async () => ({}) })
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  for (const p of paths) vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx);
  vm.runInNewContext(wsCode, ctx);
  return {
    ctx, els, getEl, docListeners, winListeners, leftListeners, leftPane,
    clickDoc: (sel, attrs) => {
      (docListeners.click || []).forEach(fn => fn({
        target: { closest: (s) => s === sel ? { getAttribute: (k) => (attrs && attrs[k] !== undefined ? attrs[k] : '') } : null }
      }));
    }
  };
}

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const shared = {};
  shared['rbb_studio_config_v1'] = JSON.stringify({
    provider: 'openai', protocol: 'openai', baseUrl: 'https://api.openai.com/v1',
    model: 'test-model', apiKey: 'sk-test-123', theme: 'dark', activeWorkbench: 'skill'
  });
  let s = makeStudio(shared);

  // 1. Two Chinese-named new projects coexist without overwriting.
  s.getEl('ws-name').value = '喝水提醒';
  await s.getEl('ws-name').trigger('input');
  await s.getEl('ws-project-save').click();
  const firstId = s.getEl('ws-project-select').value;
  s.getEl('ws-name').value = '周报助手';
  await s.getEl('ws-name').trigger('input');
  // Name changed on a linked project -> confirm=false means "save as new"
  s.ctx.__confirmAnswer = false;
  await s.getEl('ws-project-save').click();
  s.ctx.__confirmAnswer = true;
  const secondId = s.getEl('ws-project-select').value;
  const libList = s.ctx.RBBStudioCore.ProjectStore.list();
  const chineseIdsDistinct = Boolean(firstId && secondId && firstId !== secondId && libList.length === 2);

  // 2. Load first project cleanly, dirty-edit, confirm=false blocks showcase load.
  s.getEl('ws-project-select').value = firstId;
  await s.getEl('ws-project-select').trigger('change');
  await sleep(20);
  s.getEl('ws-editor').value = 'DIRTY UNSAVED EDIT';
  await s.getEl('ws-editor').trigger('input');
  s.ctx.__confirmAnswer = false;
  s.clickDoc('[data-showcase]', { 'data-showcase': '0' });
  await sleep(10);
  const dirtyBlockedShowcase = s.getEl('ws-editor').value === 'DIRTY UNSAVED EDIT';
  s.ctx.__confirmAnswer = true;

  // 3. Auxiliary file drop merges without replacing existing files.
  s.leftListeners.drop.forEach(fn => fn({
    preventDefault() {},
    dataTransfer: { files: [{ name: 'guide.md', _content: 'GUIDE CONTENT 123' }] }
  }));
  await sleep(40);
  const afterAuxTabs = s.getEl('ws-file-tabs').innerHTML;
  const auxMergedKeepsFiles = afterAuxTabs.includes('guide.md') && afterAuxTabs.includes('SKILL.md');

  // 4. Draft auto-save via beforeunload flush and recovery in a brand-new context.
  s.getEl('ws-editor').value = 'DRAFT_BODY_RESTORE_ME';
  await s.getEl('ws-editor').trigger('input');
  (s.winListeners.beforeunload || []).forEach(fn => fn());
  const s2 = makeStudio(shared);
  await sleep(20);
  const draftRestored = Object.keys(JSON.parse(JSON.stringify(s2.ctx.RBBStudioCore.DraftStore.load()))).length > 0 &&
    s2.getEl('ws-editor').value.includes('DRAFT_BODY_RESTORE_ME');

  // 5. Stale AI response must not overwrite a newly loaded project (workspaceEpoch).
  let resolveStale = null;
  const stalePromise = new Promise(r => { resolveStale = r; });
  s.ctx.RBBAiClient.generateArtifact = () => stalePromise;
  // Ensure workspace clean by loading project 2 then start AI then load project 1
  s2.getEl('ws-project-select').value = secondId;
  s2.ctx.__confirmAnswer = true;
  await s2.getEl('ws-project-select').trigger('change');
  await sleep(20);
  s2.ctx.RBBAiClient.generateArtifact = () => stalePromise;
  await s2.getEl('ws-ai-generate').click();
  const otherId = firstId;
  s2.getEl('ws-project-select').value = otherId;
  await s2.getEl('ws-project-select').trigger('change');
  await sleep(10);
  const editorBeforeAiResolve = s2.getEl('ws-editor').value;
  resolveStale({ ok: true, files: { 'SKILL.md': 'STALE_AI_OVERWRITE' }, report: { ok: true, issues: [] } });
  await sleep(30);
  const staleBlocked = s2.getEl('ws-editor').value === editorBeforeAiResolve &&
    !s2.getEl('ws-editor').value.includes('STALE_AI_OVERWRITE') &&
    s2.getEl('ws-ai-generate').disabled === false;

  // 6. Truncated AI response surfaces strong warning in status bar.
  s2.ctx.RBBAiClient.generateArtifact = async () => ({
    ok: true,
    files: Object.assign({}, s2.ctx.RBBStudioCore.ProjectStore.get(firstId).files, { 'partial.txt': 'half' }),
    report: { ok: true, issues: [] },
    truncated: true,
    truncationWarning: '模型输出达到最大长度上限被截断（length），请检查文件末尾是否完整。'
  });
  await s2.getEl('ws-ai-generate').click();
  await sleep(30);
  const truncWarnShown = s2.getEl('ws-status').textContent.includes('截断') && s2.getEl('ws-status').className.includes('err');

  // 7. Quota failure in UI shows error status and preserves old projects in storage.
  const rawProjectsBeforeQuota = shared['rbb_studio_projects_v1'];
  const s3 = makeStudio(shared, { failProjectWrites: true });
  await sleep(10);
  s3.getEl('ws-name').value = '配额写入失败项目';
  await s3.getEl('ws-name').trigger('input');
  await s3.getEl('ws-project-save').click();
  await sleep(10);
  const quotaStatusText = s3.getEl('ws-status').textContent;
  const quotaErrShown = quotaStatusText.includes('保存失败') && s3.getEl('ws-status').className.includes('err');
  const quotaOldProjectsIntact = Boolean(rawProjectsBeforeQuota) &&
    shared['rbb_studio_projects_v1'] === rawProjectsBeforeQuota &&
    s.ctx.RBBStudioCore.ProjectStore.list().length >= 2;

  process.stdout.write(JSON.stringify({
    chineseIdsDistinct, dirtyBlockedShowcase, auxMergedKeepsFiles, draftRestored,
    staleBlocked, truncWarnShown, quotaErrShown, quotaOldProjectsIntact, quotaStatusText
  }));
})().catch(err => { console.error(err); process.exit(1); });
""".replace("WEBDIR", str(WEB).replace("\\", "/"))
        proc = subprocess.run(
            [node, "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)
        self.assertTrue(res["chineseIdsDistinct"])
        self.assertTrue(res["dirtyBlockedShowcase"])
        self.assertTrue(res["auxMergedKeepsFiles"])
        self.assertTrue(res["draftRestored"])
        self.assertTrue(res["staleBlocked"])
        self.assertTrue(res["truncWarnShown"])
        self.assertTrue(res["quotaErrShown"], res["quotaStatusText"])
        self.assertTrue(res["quotaOldProjectsIntact"])


if __name__ == "__main__":
    unittest.main()
