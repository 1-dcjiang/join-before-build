"""Regression tests for v1.3.4 PR #72 (issues #6, #7, #11, #13, #14)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ASSETS = WEB / "assets"


def run_node_json(script: str) -> dict:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not available")
    proc = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    if not proc.stdout.strip():
        raise AssertionError(f"empty stdout, stderr={proc.stderr}")
    return json.loads(proc.stdout)


def load_hex_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = [lin(c) for c in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = sorted([load_hex_luminance(fg), load_hex_luminance(bg)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class TestArtifactContractsPR72(unittest.TestCase):
    def test_workflow_plugin_ui_and_mcpb_zip_contracts(self):
        script = f"""
const fs = require('fs'); const vm = require('vm');
const ctx = {{ URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout }};
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['studio-core.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js']) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS))} + '/' + f, 'utf8'), ctx);
}}
const C = ctx.RBBStudioCore, U = ctx.RBBUIWorkbench, P = ctx.RBBPluginWorkbench, W = ctx.RBBWorkflowWorkbench;
const n8n = W.scaffold({{ name: 'My Flow', archetype: 'n8n-workflow', goal: 'g' }});
const n8nJson = JSON.parse(n8n.files['workflow.json']);
const n8nAi = n8nJson.nodes.find(n => n.type === '@n8n/n8n-nodes-langchain.openAi');
const dify = W.scaffold({{ name: 'Dify Flow', archetype: 'dify-dsl', goal: 'g' }});
const coze = W.scaffold({{ name: 'Coze Bot', archetype: 'coze-bot', goal: 'g' }});
const cozeMeta = W.ARCHETYPES.find(a => a.id === 'coze-bot');
const ray = P.scaffold({{ name: 'Disk Clean', archetype: 'raycast-extension', goal: 'g' }});
const rayPkg = JSON.parse(ray.files['package.json']);
const mcpb = P.scaffold({{ name: 'My MCPB', archetype: 'claude-desktop-mcpb', goal: 'g' }});
const mcpbZipMap = P.buildZipFiles(mcpb.slug, mcpb.files);
const mcpbZipBytes = Array.from(C.createZipBytes(mcpbZipMap));
const mcp = P.scaffold({{ name: 'MCP Srv', archetype: 'mcp-plugin', goal: 'g' }});
const mcpCfg = JSON.parse(mcp.files['mcp.config.json']);
const oa = P.scaffold({{ name: 'Tool API', archetype: 'dify-coze-tool', goal: 'g' }});
const oaJson = JSON.parse(oa.files['openapi.json']);
const py = W.scaffold({{ name: 'Tool Agent', archetype: 'python-agent', goal: 'run tools' }});
process.stdout.write(JSON.stringify({{
  n8nParams: n8nAi.parameters,
  difyYml: dify.files['workflow.yml'],
  cozeNote: JSON.parse(coze.files['bot-config.json'])._note,
  cozeHint: cozeMeta.targetHint,
  cozeSummary: cozeMeta.summary,
  rayPkg, rayReadme: ray.files['README.md'],
  mcpbZipKeys: Object.keys(mcpbZipMap), mcpbZipBytes,
  mcpReadme: mcp.files['README.md'], mcpConfigText: mcp.files['mcp.config.json'],
  mcpArgs: mcpCfg.mcpServers[mcp.slug].args, mcpComment: mcpCfg._comment,
  oaServer: oaJson.servers[0], oaGuide: oa.files['tool-guide.md'],
  agentPy: py.files['agent.py'],
  pyFiles: py.files
}}));
"""
        res = run_node_json(script)
        self.assertEqual(
            res["n8nParams"]["modelId"],
            {"__rl": True, "mode": "id", "value": "gpt-5.4-mini"},
        )
        self.assertIn("values", res["n8nParams"]["messages"])
        self.assertEqual(res["n8nParams"]["messages"]["values"][0]["content"], "={{ $json.body.query }}")
        self.assertIn('model: { provider: openai, name: gpt-5.4-mini, mode: "chat" }', res["difyYml"])
        self.assertIn("context: { enabled: false, variable_selector: [] }", res["difyYml"])
        self.assertIn("手动对照填写", res["cozeNote"])
        self.assertIn("结构化参考配置", res["cozeHint"])
        self.assertIn("手动对照填写", res["cozeSummary"])
        self.assertNotIn("导入 bot-config.json", res["cozeHint"])

        self.assertEqual(res["rayPkg"]["icon"], "command-icon.png")
        self.assertEqual(res["rayPkg"]["platforms"], ["macOS", "Windows"])
        self.assertEqual(res["rayPkg"]["categories"], ["Productivity"])
        self.assertIn("assets/command-icon.png", res["rayReadme"])
        self.assertNotIn("扩展根目录下的 `command-icon.png`", res["rayReadme"])
        self.assertIn("512", res["rayReadme"])

        self.assertIn("manifest.json", res["mcpbZipKeys"])
        self.assertIn("server.py", res["mcpbZipKeys"])
        self.assertFalse(any(k.endswith("/manifest.json") for k in res["mcpbZipKeys"]))
        with zipfile.ZipFile(io.BytesIO(bytes(res["mcpbZipBytes"])), "r") as zf:
            self.assertIn("manifest.json", zf.namelist())
            self.assertIsNone(zf.testzip())

        self.assertEqual(res["mcpArgs"], ["/path/to/<slug>/server.py"])
        self.assertIn("绝对路径", res["mcpComment"])
        self.assertIn("/path/to/", res["mcpReadme"])
        self.assertIn("占位", res["mcpConfigText"])

        self.assertEqual(res["oaServer"]["url"], "https://api.example.com/v1")
        self.assertIn("占位", res["oaServer"]["description"])
        self.assertIn("占位域名", res["oaGuide"])

        self.assertIn('msg.get("tool_calls")', res["agentPy"])
        self.assertIn('"role": "tool"', res["agentPy"])
        with tempfile.TemporaryDirectory(prefix="rbb_pyagent_test_") as tmp:
            for rel, content in res["pyFiles"].items():
                fp = Path(tmp) / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(content, encoding="utf-8")
            ut = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(ut.returncode, 0, ut.stdout + ut.stderr)
            self.assertIn("test_tool_calls_executed_and_fed_back_to_model", ut.stderr)
            self.assertIn("Ran 3 tests", ut.stderr)

    def test_showcase_dify_and_n8n_consistency(self):
        script = f"""
const fs = require('fs'); const vm = require('vm');
const ctx = {{ URL, TextEncoder, Uint8Array }}; ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['studio-core.js', 'wb-skill.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js']) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS))} + '/' + f, 'utf8'), ctx);
}}
vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS / 'workshop-showcases.js'))}, 'utf8'), ctx);
const wf = ctx.RBBWorkshopShowcases.workflow;
const difySc = wf.find(p => p.archetype === 'dify-dsl');
const n8nSc = wf.find(p => p.archetype === 'n8n-workflow');
const n8nNode = JSON.parse(n8nSc.files['workflow.json']).nodes.find(n => n.type === '@n8n/n8n-nodes-langchain.openAi');
const lintDify = ctx.RBBWorkflowWorkbench.lint(difySc.files, {{ strict: true, archetype: 'dify-dsl' }});
const lintN8n = ctx.RBBWorkflowWorkbench.lint(n8nSc.files, {{ strict: true, archetype: 'n8n-workflow' }});
process.stdout.write(JSON.stringify({{
  difyHasDs: difySc.files['workflow.yml'].includes('dataset_ids: []'),
  difyHasQv: difySc.files['workflow.yml'].includes('query_variable_selector: [start, query]'),
  difyReadmeBind: difySc.files['README.md'].includes('绑定') && difySc.files['README.md'].includes('知识库'),
  n8nModelId: n8nNode.parameters.modelId,
  lintDifyOk: lintDify.ok, lintN8nOk: lintN8n.ok
}}));
"""
        res = run_node_json(script)
        self.assertTrue(res["difyHasDs"])
        self.assertTrue(res["difyHasQv"])
        self.assertTrue(res["difyReadmeBind"])
        self.assertEqual(res["n8nModelId"]["value"], "gpt-5.4-mini")
        self.assertTrue(res["lintDifyOk"] and res["lintN8nOk"])


class TestWorkshopSyncAndA11yPR72(unittest.TestCase):
    def test_template_meta_export_a11y_focus_and_mcpb_download(self):
        script = r"""
const fs = require('fs'); const vm = require('vm');
const dir = ASSETS_DIR;
const filesToLoad = ['studio-core.js', 'wb-skill.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js', 'ai-client.js', 'browser-research.js', 'workshop-showcases.js'];
function makeDom() {
  const els = {};
  const docLs = {};
  const doc = {
    documentElement: { setAttribute() {} },
    body: { setAttribute() {}, classList: { toggle() {} }, appendChild() {}, removeChild() {} },
    activeElement: null,
    getElementById: getEl,
    querySelectorAll: () => [],
    querySelector: () => null,
    createElement: () => ({ click() {}, setAttribute() {}, style: {} }),
    addEventListener: (ev, fn) => { (docLs[ev] = docLs[ev] || []).push(fn); }
  };
  function getEl(id) {
    if (!els[id]) {
      const ls = {};
      els[id] = {
        id, value: '', textContent: '', innerHTML: '', disabled: false, checked: true, hidden: false,
        style: {}, className: '', attrs: {},
        classList: { _s: new Set(), toggle(c, on) { if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); }, add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] || ''; },
        focus() { doc.activeElement = els[id]; },
        addEventListener(ev, fn) { (ls[ev] = ls[ev] || []).push(fn); },
        click() { doc.activeElement = els[id]; return Promise.all((ls.click || []).map(fn => fn({ target: els[id] }))); },
        trigger(ev, extra) { return Promise.all((ls[ev] || []).map(fn => fn(Object.assign({ target: els[id] }, extra || {})))); }
      };
    }
    return els[id];
  }
  const ctx = {
    URL, URLSearchParams, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    HOSTS: [{ slug: 'deepseek-harness', name: 'DSH', class: 'A', variant: 'skill_dir', target: '~/.dsh/skills/rbb/', budget: { field: 'description', limit: 500 } }],
    confirm: () => true,
    document: doc,
    location: { protocol: 'file:', hostname: '', search: '' },
    fetch: async () => ({ ok: false, status: 404, json: async () => ({}) })
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  for (const f of filesToLoad) vm.runInNewContext(fs.readFileSync(dir + '/' + f, 'utf8'), ctx);
  vm.runInNewContext(fs.readFileSync(dir + '/workshop.js', 'utf8'), ctx);
  const downloads = [];
  ctx.RBBStudioCore.downloadBlob = (name, blob) => { downloads.push({ name, blob }); };
  function clickDoc(sel, attrs) {
    (docLs.click || []).forEach(fn => fn({
      target: { closest: (s) => s === sel ? { getAttribute: (k) => (attrs && attrs[k] !== undefined ? attrs[k] : '') } : null }
    }));
  }
  return { ctx, els, getEl, doc, docLs, clickDoc, downloads };
}
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const h = makeDom();
  // 1. Clean-state template card click regenerates skeleton on all 4 workbenches
  const cleanTplRegen = {};
  const expectedProbe = {
    skill: ['skill-safety-guard', 'guard'],
    ui: ['dashboard-widget', 'kpi-grid'],
    plugin: ['mcp-plugin', 'server.py'],
    workflow: ['n8n-workflow', 'workflow.json']
  };
  for (const wb of ['skill', 'ui', 'plugin', 'workflow']) {
    h.clickDoc('#ws-wb-switcher .wb-btn', { 'data-wb': wb });
    const engArch = { skill: 'guardrail-skill', ui: 'dashboard-widget', plugin: 'mcp-plugin', workflow: 'n8n-workflow' }[wb];
    h.clickDoc('.tpl-card', { 'data-tpl': engArch });
    await sleep(5);
    h.downloads.length = 0;
    await h.getEl('ws-download-zip').click();
    const lastDl = h.downloads[h.downloads.length - 1];
    const zres = await h.ctx.RBBStudioCore.readZipBytes(new Uint8Array(await lastDl.blob.arrayBuffer()));
    const allContent = Object.values(zres.files).join('\n');
    cleanTplRegen[wb] = h.getEl('ws-template').value === engArch &&
      (wb === 'plugin' ? Object.keys(zres.files).some(k => k === 'server.py' || k.endsWith('/server.py')) : allContent.includes(expectedProbe[wb][1] || 'x'));
  }

  // 2. Rename meta then download without clicking generate -> SKILL.md frontmatter name & zip folder synced
  h.clickDoc('#ws-wb-switcher .wb-btn', { 'data-wb': 'skill' });
  h.clickDoc('.tpl-card', { 'data-tpl': 'workflow-skill' });
  await sleep(5);
  h.getEl('ws-name').value = 'renamed chinese skill';
  h.getEl('ws-name').value = 'my-renamed-skill';
  await h.getEl('ws-name').trigger('input');
  h.downloads.length = 0;
  await h.getEl('ws-download-zip').click();
  const dl1 = h.downloads[h.downloads.length - 1];
  const zip1 = await h.ctx.RBBStudioCore.readZipBytes(new Uint8Array(await dl1.blob.arrayBuffer()));
  const skKey = Object.keys(zip1.files).find(k => k === 'SKILL.md' || k.endsWith('/SKILL.md')) || '';
  const skContent = zip1.files[skKey] || '';
  const renameSyncOk = dl1.name === 'my-renamed-skill-skill.zip' && skKey === 'SKILL.md' && /^name: my-renamed-skill$/m.test(skContent);

  // 3. Dirty manual edits preserved on meta-change download, while SKILL.md name still synced
  h.getEl('ws-name').value = 'second-name-skill';
  await h.getEl('ws-name').trigger('input');
  h.getEl('ws-editor').value = skContent + '\nMANUAL_EDIT_KEEP_ME\n';
  await h.getEl('ws-editor').trigger('input');
  h.downloads.length = 0;
  await h.getEl('ws-download-zip').click();
  const dl2 = h.downloads[h.downloads.length - 1];
  const zip2 = await h.ctx.RBBStudioCore.readZipBytes(new Uint8Array(await dl2.blob.arrayBuffer()));
  const dirtyPreservedAndNameSynced = Object.values(zip2.files).some(v => v.includes('MANUAL_EDIT_KEEP_ME') && /^name: second-name-skill$/m.test(v));

  // 4. .mcpb download produces .mcpb filename with root-level manifest.json
  h.clickDoc('#ws-wb-switcher .wb-btn', { 'data-wb': 'plugin' });
  h.clickDoc('.tpl-card', { 'data-tpl': 'claude-desktop-mcpb' });
  await sleep(5);
  h.downloads.length = 0;
  await h.getEl('ws-download-zip').click();
  const mcpbDl = h.downloads[h.downloads.length - 1];
  const mcpbZ = await h.ctx.RBBStudioCore.readZipBytes(new Uint8Array(await mcpbDl.blob.arrayBuffer()));
  const mcpbDownloadOk = mcpbDl.name.endsWith('.mcpb') && Boolean(mcpbZ.files['manifest.json']) && !Object.keys(mcpbZ.files).some(k => k.endsWith('/manifest.json'));

  // 5. Semantic buttons markup & no nested button inside button
  h.clickDoc('#ws-wb-switcher .wb-btn', { 'data-wb': 'skill' });
  const fileTabsHtml = h.getEl('ws-file-tabs').innerHTML;
  const radarHtml = h.getEl('ws-radar').innerHTML;
  const fileTabsSemantic = fileTabsHtml.includes('<button type="button" class="file-del"') && fileTabsHtml.includes('class="file-tab-btn"') && !fileTabsHtml.includes('<span class="file-del"');
  const radarSemantic = radarHtml.includes('<button type="button" class="radar-cell"') && !radarHtml.includes('<div class="radar-cell"');

  // 6. Drawer focus in, Tab/Shift+Tab trap, Escape restore to #ws-config-btn
  const drawer = h.getEl('ws-config-drawer');
  drawer.hidden = true;
  h.getEl('ws-drawer-backdrop').hidden = true;
  const mkFocusable = (tag) => ({ tag, hidden: false, focused: false, focus() { h.doc.activeElement = this; } });
  const f1 = mkFocusable('close'), f2 = mkFocusable('base'), f3 = mkFocusable('model');
  drawer.querySelectorAll = () => [f1, f2, f3];
  drawer.contains = (node) => [f1, f2, f3].includes(node);
  await h.getEl('ws-config-btn').click();
  const focusedFirstOnOpen = h.doc.activeElement === f1;
  h.doc.activeElement = f3;
  let preventedForward = false;
  (h.docLs.keydown || []).forEach(fn => fn({ key: 'Tab', shiftKey: false, preventDefault() { preventedForward = true; } }));
  const trapForwardOk = preventedForward && h.doc.activeElement === f1;
  let preventedBack = false;
  (h.docLs.keydown || []).forEach(fn => fn({ key: 'Tab', shiftKey: true, preventDefault() { preventedBack = true; } }));
  const trapBackOk = preventedBack && h.doc.activeElement === f3;
  (h.docLs.keydown || []).forEach(fn => fn({ key: 'Escape', preventDefault() {} }));
  const escClosedAndRestored = drawer.hidden === true && h.doc.activeElement === h.getEl('ws-config-btn');

  process.stdout.write(JSON.stringify({
    cleanTplRegen, renameSyncOk, dirtyPreservedAndNameSynced, mcpbDownloadOk,
    fileTabsSemantic, radarSemantic, focusedFirstOnOpen, trapForwardOk, trapBackOk, escClosedAndRestored
  }));
})().catch(e => { console.error(e); process.exit(1); });
""".replace("ASSETS_DIR", json.dumps(str(ASSETS)))
        res = run_node_json(script)
        for wb, ok in res["cleanTplRegen"].items():
            self.assertTrue(ok, f"clean template card did not regenerate {wb}")
        self.assertTrue(res["renameSyncOk"])
        self.assertTrue(res["dirtyPreservedAndNameSynced"])
        self.assertTrue(res["mcpbDownloadOk"])
        self.assertTrue(res["fileTabsSemantic"])
        self.assertTrue(res["radarSemantic"])
        self.assertTrue(res["focusedFirstOnOpen"])
        self.assertTrue(res["trapForwardOk"])
        self.assertTrue(res["trapBackOk"])
        self.assertTrue(res["escClosedAndRestored"])

    def test_static_a11y_contrast_sandbox_copy_and_pages_exclusion(self):
        css = (ASSETS / "workshop.css").read_text(encoding="utf-8")
        light_block = css.split('[data-theme="light"] {', 1)[1].split("}", 1)[0]
        amber = re.search(r"--amber:\s*(#[0-9a-fA-F]{6})", light_block).group(1)
        emerald = re.search(r"--emerald:\s*(#[0-9a-fA-F]{6})", light_block).group(1)
        self.assertEqual(amber.lower(), "#b45309")
        self.assertEqual(emerald.lower(), "#047857")
        for bg in ("#ffffff", "#f1f5fb"):
            self.assertGreaterEqual(contrast_ratio(amber, bg), 4.5)
            self.assertGreaterEqual(contrast_ratio(emerald, bg), 4.5)
        self.assertNotIn(".nav-pills a:nth-child(n+3)", css)

        html = (WEB / "workshop.html").read_text(encoding="utf-8")
        reuse_tag = re.search(r'<button[^>]*id="ws-reuse-check"[^>]*>', html).group(0)
        self.assertNotIn("pro-only", reuse_tag)
        self.assertIn("静态检查与离线模拟演练（不执行外部代码）", html)
        self.assertNotIn("在隔离环境下执行完整流水线", html)

        js = (ASSETS / "workshop.js").read_text(encoding="utf-8")
        self.assertIn("静态检查与离线模拟演练（不执行外部代码）", js)
        self.assertNotIn("在隔离环境下执行完整流水线", js)

        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        # Deployment must wait for CI success on main (workflow_run), not raw push.
        self.assertIn("workflow_run:", pages)
        self.assertIn('workflows: ["ci"]', pages)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", pages)
        self.assertNotIn("  push:\n    branches: [main]", pages)

        # Execute the real staging script from pages.yml in a clean temp dir, then package
        # _site into a zip (what upload-pages-artifact uploads) and verify its members.
        # No manual unlink of evidence-handoff.md in Python: exclusion comes from pages.yml.
        m_stage = re.search(
            r"- name: Stage static site[^\n]*\n\s+run: \|\n((?:[ ]{10}.*\n?)+)",
            pages,
        )
        self.assertIsNotNone(m_stage)
        stage_script = "\n".join(ln[10:] for ln in m_stage.group(1).splitlines())
        self.assertIn("rm -f _site/web/evidence-handoff.md", stage_script)
        upload_pos = pages.index("upload-pages-artifact@")
        stage_pos = pages.index(m_stage.group(0))
        self.assertLess(stage_pos, upload_pos)
        self.assertIn("path: _site", pages[upload_pos:upload_pos + 200])
        bash_exe = shutil.which("bash")
        if bash_exe is None:
            self.skipTest("bash not available; Pages staging script needs bash (preinstalled on CI runners)")
        with tempfile.TemporaryDirectory(prefix="rbb_pages_stage_") as tmp:
            t = Path(tmp)
            shutil.copy(ROOT / "index.html", t / "index.html")
            shutil.copytree(WEB, t / "web")
            self.assertTrue((t / "web" / "evidence-handoff.md").is_file())
            proc = subprocess.run(
                [bash_exe, "-e", "-c", stage_script],
                cwd=t,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            zip_path = t / "pages-artifact.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                for f in sorted((t / "_site").rglob("*")):
                    if f.is_file():
                        zf.write(f, f.relative_to(t / "_site").as_posix())
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
                self.assertNotIn("web/evidence-handoff.md", names)
                self.assertIn("web/workshop.html", names)
                self.assertIn("index.html", names)
                self.assertEqual(zf.read("web/workshop.html"), (WEB / "workshop.html").read_bytes())


class TestHostPageDelegationPR72(unittest.TestCase):
    def test_host_page_click_not_swallowed_by_body_ui_mode(self):
        script = f"""
const fs = require('fs'); const vm = require('vm');
const bodyAttrs = {{}};
const bodyNode = {{
  setAttribute(k, v) {{ bodyAttrs[k] = String(v); }},
  getAttribute(k) {{ return bodyAttrs[k] || ''; }}
}};
const els = {{}};
function getEl(id) {{
  if (!els[id]) {{
    const a = {{}};
    els[id] = {{ id, innerHTML: '', textContent: '', value: '', checked: false, style: {{}},
      classList: {{ add() {{}}, remove() {{}}, toggle() {{}} }},
      setAttribute(k, v) {{ a[k] = String(v); }},
      getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(a, k) ? a[k] : null; }},
      addEventListener() {{}}, click() {{}} }};
  }}
  return els[id];
}}
const docLs = {{}};
let downloadedName = '';
const ctx = {{
  URL, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout: () => {{}}, clearTimeout,
  location: {{ search: '' }}, navigator: {{}},
  localStorage: {{ getItem: () => 'detail', setItem() {{}} }},
  document: {{
    body: bodyNode,
    getElementById: getEl,
    querySelectorAll: () => [],
    createElement: () => ({{ style: {{}}, setAttribute() {{}}, click() {{}}, classList: {{ add() {{}}, remove() {{}} }} }}),
    addEventListener: (ev, fn) => {{ docLs[ev] = fn; }}
  }}
}};
ctx.window = ctx; ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS / 'studio-core.js'))}, 'utf8'), ctx);
ctx.RBBStudioCore.createZipBlob = () => ({{}});
ctx.RBBStudioCore.downloadBlob = (name) => {{ downloadedName = name; }};
ctx.HOSTS = [
  {{ slug: 'claude-code', name: 'Claude Code', class: 'A', variant: 'skill_dir', target: 't', paths: {{}}, budget: {{ limit: 500, field: 'description' }} }},
  {{ slug: 'agents-md', name: 'Agents', class: 'B', variant: 'agents_md', target: 'AGENTS.md', paths: {{ mac: '<repo>/AGENTS.md' }}, budget: {{ limit: 5000, field: 'file' }} }}
];
// Provide HOSTS before app.js runs (app.js reads global HOSTS on load)
vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS / 'app.js'))}, 'utf8'), ctx);

function makeChain(attrs) {{
  return {{
    closest(sel) {{
      // Walk ancestors: body matches ONLY unscoped [data-ui-mode] selector
      if (sel === '[data-ui-mode], [data-switch-ui-mode]') return bodyNode;
      if (sel === '#ui-mode-switch [data-ui-mode], [data-switch-ui-mode]') return null;
      if (Object.prototype.hasOwnProperty.call(attrs, 'match-' + sel)) return attrs['match-' + sel];
      return null;
    }}
  }};
}}
docLs.click({{ target: makeChain({{ 'match-.host-item': {{ getAttribute: () => 'agents-md' }} }}) }});
const activeHtml = getEl('install-card').innerHTML;
const activeAfterSelect = activeHtml.includes('agents-md-rbb-pack.zip') || activeHtml.includes('AGENTS.md');
const zipTarget = {{ getAttribute: () => null, setAttribute() {{}}, textContent: '下载', classList: {{ add() {{}}, remove() {{}} }} }};
docLs.click({{ target: makeChain({{ "match-[data-action='download-zip'], #download-host-zip": zipTarget }}) }});
process.stdout.write(JSON.stringify({{ activeAfterSelect, downloadedName }}));
"""
        res = run_node_json(script)
        self.assertTrue(res["activeAfterSelect"])
        self.assertEqual(res["downloadedName"], "agents-md-rbb-pack.zip")


if __name__ == "__main__":
    unittest.main()
