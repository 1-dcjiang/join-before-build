"""Regression tests for v1.3.4 PR #71 (issues #4, #5, #8, #9, #12)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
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


class TestModelsAndTemperaturePR71(unittest.TestCase):
    def test_presets_models_and_temperature_omission(self):
        script = f"""
const fs = require('fs'); const vm = require('vm');
const ctx = {{ URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout }};
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['studio-core.js', 'ai-client.js', 'wb-workflow.js']) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS))} + '/' + f, 'utf8'), ctx);
}}
const C = ctx.RBBStudioCore, A = ctx.RBBAiClient, W = ctx.RBBWorkflowWorkbench;
const presetModels = {{}};
for (const p of C.PROVIDER_PRESETS) presetModels[p.id] = p.model;
const msgs = [{{ role: 'user', content: 'hi' }}];
const reqOai = A.buildRequest({{ provider: 'openai', apiKey: 'sk-x' }}, msgs);
const reqAnt = A.buildRequest({{ provider: 'anthropic', apiKey: 'sk-ant-x' }}, msgs);
const reqGem = A.buildRequest({{ provider: 'gemini', apiKey: 'sk-gem-x' }}, msgs);
const reqExplicit = A.buildRequest({{ provider: 'anthropic', apiKey: 'sk-ant-x' }}, msgs, {{ temperature: 0.7 }});
const capturedBodies = [];
const mockFetch = async (url, opts) => {{
  capturedBodies.push(JSON.parse(opts.body));
  return {{
    ok: true, status: 200,
    text: async () => JSON.stringify({{
      content: [{{ type: 'text', text: '===FILE: SKILL.md===\\n---\\nname: ok-skill\\ndescription: ok desc\\n---\\n# ok\\n' }}],
      stop_reason: 'end_turn'
    }})
  }};
}};
(async () => {{
  const testConn = await A.testConnection({{ provider: 'anthropic', baseUrl: 'https://api.anthropic.com/v1', model: 'claude-sonnet-5-6', apiKey: 'sk-ant-x' }}, {{ fetchImpl: mockFetch }});
  const gen = await A.generateArtifact(
    {{ provider: 'anthropic', baseUrl: 'https://api.anthropic.com/v1', model: 'claude-sonnet-5-6', apiKey: 'sk-ant-x' }},
    {{ workbenchId: 'skill', name: 'ok-skill', goal: 'test', fetchImpl: mockFetch, lintFn: () => ({{ ok: true, issues: [] }}) }}
  );
  const rep = await A.repairArtifact(
    {{ provider: 'anthropic', baseUrl: 'https://api.anthropic.com/v1', model: 'claude-sonnet-5-6', apiKey: 'sk-ant-x' }},
    {{ workbenchId: 'skill', files: {{ 'SKILL.md': 'x' }}, report: {{ issues: [] }}, fetchImpl: mockFetch }}
  );
  const wfFiles = [];
  for (const a of W.ARCHETYPES) {{
    const sc = W.scaffold({{ name: 'flow-x', archetype: a.id, goal: 'demo' }});
    wfFiles.push(JSON.stringify(sc.files));
  }}
  process.stdout.write(JSON.stringify({{
    presetModels,
    antModel: reqAnt.body.model,
    openaiHasTemp: Object.prototype.hasOwnProperty.call(reqOai.body, 'temperature'),
    antHasTemp: Object.prototype.hasOwnProperty.call(reqAnt.body, 'temperature'),
    gemHasTemp: Object.prototype.hasOwnProperty.call(reqGem.body.generationConfig, 'temperature'),
    explicitTemp: reqExplicit.body.temperature,
    testConnOk: testConn.ok,
    testBodiesAllNoTemp: capturedBodies.every(b => !Object.prototype.hasOwnProperty.call(b, 'temperature')),
    capturedCount: capturedBodies.length,
    genOk: gen.ok, repOk: rep.ok,
    wfAllNewModel: wfFiles.every(s => s.includes('gpt-5.4-mini') || !s.includes('gpt-') && !s.includes('model')),
    wfHasOldModel: wfFiles.some(s => s.includes('gpt-4o-mini')),
    ollamaNote: C.getPreset('ollama').note,
    genModel: reqGem.url.includes('gemini-3.8-flash')
  }}));
}})().catch(e => {{ console.error(e); process.exit(1); }});
"""
        res = run_node_json(script)
        self.assertEqual(
            res["presetModels"]["deepseek"],
            "deepseek-flash",
        )
        self.assertEqual(res["presetModels"]["openai"], "gpt-5.4-mini")
        self.assertEqual(res["presetModels"]["anthropic"], "claude-sonnet-5-6")
        self.assertEqual(res["presetModels"]["gemini"], "gemini-3.8-flash")
        self.assertEqual(res["presetModels"]["openrouter"], "anthropic/claude-sonnet-5.6")
        self.assertEqual(res["antModel"], "claude-sonnet-5-6")
        self.assertFalse(res["openaiHasTemp"])
        self.assertFalse(res["antHasTemp"])
        self.assertFalse(res["gemHasTemp"])
        self.assertEqual(res["explicitTemp"], 0.7)
        self.assertTrue(res["testConnOk"])
        self.assertTrue(res["testBodiesAllNoTemp"])
        self.assertGreaterEqual(res["capturedCount"], 3)
        self.assertTrue(res["genOk"])
        self.assertTrue(res["repOk"])
        self.assertFalse(res["wfHasOldModel"])
        self.assertIn("OLLAMA_ORIGINS=https://1-dcjiang.github.io", res["ollamaNote"])
        self.assertTrue(res["genModel"])


class TestInstallCommandsAndPagesPR71(unittest.TestCase):
    def _get_all_commands(self) -> dict:
        script = f"""
const fs = require('fs'); const vm = require('vm');
const ctx = {{
  URL, encodeURIComponent, decodeURIComponent, TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob,
  setTimeout, clearTimeout,
  location: {{ search: '' }}, navigator: {{}},
  localStorage: {{ getItem: () => null, setItem: () => {{}} }},
  document: {{
    body: {{ setAttribute: () => {{}}, appendChild: () => {{}}, removeChild: () => {{}} }},
    documentElement: {{ setAttribute: () => {{}} }},
    _els: {{}},
    getElementById(id) {{
      if (!this._els[id]) this._els[id] = {{ id, innerHTML: '', textContent: '', value: '', classList: {{ add() {{}}, remove() {{}}, toggle() {{}} }}, setAttribute() {{}}, getAttribute() {{ return ''; }}, addEventListener() {{}} }};
      return this._els[id];
    }},
    querySelectorAll: () => [],
    createElement: () => ({{ click() {{}}, remove() {{}}, setAttribute() {{}}, style: {{}} }}),
    addEventListener: (ev, fn) => {{ (ctx._docL = ctx._docL || {{}})[ev] = fn; }}
  }}
}};
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['assets/hosts.js', 'assets/studio-core.js', 'assets/app.js']) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(WEB))} + '/' + f, 'utf8'), ctx);
}}
function decodeHtml(s) {{
  return s.replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
}}
const out = {{}};
for (const h of ctx.HOSTS) {{
  ctx._docL.click({{ target: {{ closest: (sel) => sel === '.host-item' ? {{ getAttribute: () => h.slug }} : null }} }});
  const html = ctx.document.getElementById('install-card').innerHTML;
  const vals = Array.from(html.matchAll(/<span class="path-val">([\\s\\S]*?)<\\/span>/g)).map(m => decodeHtml(m[1]));
  out[h.slug] = {{ variant: h.variant, cls: h.class, posix: vals[vals.length - 2], win: vals[vals.length - 1], html }};
}}
process.stdout.write(JSON.stringify(out));
"""
        return run_node_json(script)

    def test_install_commands_use_zip_and_safe_paths(self):
        cmds = self._get_all_commands()
        self.assertEqual(len(cmds), 54)
        for slug, info in cmds.items():
            for cmd in (info["posix"], info["win"]):
                self.assertNotIn("<repo>", cmd, slug)
                self.assertNotIn("dist/", cmd, slug)
                self.assertNotIn("dist\\", cmd, slug)
                self.assertIn(f"{slug}-rbb-pack.zip", cmd, slug)
            self.assertNotIn("'~", info["posix"], slug)
            if info["variant"] in ("agents_md", "claude_md"):
                self.assertIn(">>", info["posix"], slug)
                self.assertIn("Add-Content", info["win"], slug)
                self.assertIn("Expand-Archive", info["win"], slug)
                self.assertNotIn("Set-Content", info["win"], slug)
            elif info["variant"] == "skill_dir":
                self.assertIn("unzip", info["posix"], slug)
                self.assertIn("Expand-Archive", info["win"], slug)
                self.assertIn("Copy-Item -Recurse -Confirm", info["win"], slug)
                self.assertNotIn("Copy-Item -Recurse -Force", info["win"], slug)

        idx_html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("https://github.com/1-dcjiang/reuse-before-build", idx_html)
        self.assertIn("https://github.com/1-dcjiang/reuse-before-build/releases/latest", idx_html)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell check runs on Windows CI / host")
    def test_windows_powershell_shared_rule_append_real_execution(self):
        cmds = self._get_all_commands()["agents-md"]
        with tempfile.TemporaryDirectory(prefix="rbb_ps_append_") as tmp:
            t = Path(tmp)
            downloads = t / "Downloads"
            downloads.mkdir()
            with zipfile.ZipFile(downloads / "agents-md-rbb-pack.zip", "w") as zf:
                zf.writestr("AGENTS.md", "\nNEW_RBB_RULE_LINE\n")
                zf.writestr("INSTALL.txt", "info\n")
            target = t / "AGENTS.md"
            target.write_text("USER_EXISTING_LINE\n", encoding="utf-8")
            ps_env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "HOME", "USERPROFILE")}
            ps_env["USERPROFILE"] = str(t)
            ps_env["HOME"] = str(t)
            ps = subprocess.run(
                [
                    "powershell.exe", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-Command", cmds["win"],
                ],
                cwd=str(t),
                env=ps_env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(ps.returncode, 0, ps.stderr + ps.stdout)
            content = target.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("USER_EXISTING_LINE"))
            self.assertIn("NEW_RBB_RULE_LINE", content)


class TestFormPrivacyAndCspPR71(unittest.TestCase):
    def test_static_csp_form_iframe_and_privacy_copy(self):
        ws_html = (WEB / "workshop.html").read_text(encoding="utf-8")
        self.assertIn('sandbox="allow-scripts allow-forms"', ws_html)
        self.assertIn("直连所选模型服务商 API", ws_html)
        self.assertNotIn("永不上传任何第三方服务器", ws_html)

        for rel in [
            "workshop.html", "index.html", "compare.html", "evidence.html"
        ]:
            txt = (WEB / rel).read_text(encoding="utf-8")
            self.assertIn('http-equiv="Content-Security-Policy"', txt, rel)
            self.assertIn("http://127.0.0.1:*", txt, rel)
            self.assertIn("https:", txt, rel)
            self.assertIn("blob:", txt, rel)
        root_idx = (ROOT / "index.html").read_text(encoding="utf-8-sig")
        self.assertIn('http-equiv="Content-Security-Policy"', root_idx)
        m_csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', ws_html)
        self.assertIsNotNone(m_csp)
        directives = {}
        for part in m_csp.group(1).split(";"):
            tokens = part.strip().split()
            if tokens:
                directives[tokens[0].lower()] = tokens[1:]
        self.assertIn("script-src", directives)
        self.assertIn("'self'", directives["script-src"])
        self.assertNotIn("'unsafe-eval'", directives["script-src"])

    def test_config_test_connection_and_cross_tab_secret_isolation(self):
        script = r"""
const fs = require('fs'); const vm = require('vm');
const shared = {};
const testCalls = [];
const els = {};
function getEl(id) {
  if (!els[id]) {
    const ls = {};
    els[id] = {
      id, value: '', textContent: '', innerHTML: '', disabled: false, checked: false, hidden: false,
      style: {}, className: '', attrs: {},
      classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return this.attrs[k] || ''; },
      addEventListener(ev, fn) { (ls[ev] = ls[ev] || []).push(fn); },
      click() { return Promise.all((ls.click || []).map(fn => fn({ target: els[id] }))); }
    };
  }
  return els[id];
}
const winLs = {};
const docLs = {};
const ctx = {
  URL, URLSearchParams, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout,
  localStorage: {
    getItem: k => Object.prototype.hasOwnProperty.call(shared, k) ? shared[k] : null,
    setItem: (k, v) => { shared[k] = String(v); },
    removeItem: k => { delete shared[k]; }
  },
  sessionStorage: {
    _s: {},
    getItem(k) { return this._s[k] || null; },
    setItem(k, v) { this._s[k] = String(v); },
    removeItem(k) { delete this._s[k]; }
  },
  HOSTS: [],
  document: {
    documentElement: { setAttribute() {} },
    body: { setAttribute() {}, classList: { toggle() {} } },
    getElementById: getEl,
    querySelectorAll: () => [],
    addEventListener: (ev, fn) => { (docLs[ev] = docLs[ev] || []).push(fn); }
  },
  location: { protocol: 'file:', hostname: '', search: '' },
  addEventListener: (ev, fn) => { (winLs[ev] = winLs[ev] || []).push(fn); },
  fetch: async () => ({ ok: false, status: 404, json: async () => ({}) })
};
ctx.window = ctx; ctx.globalThis = ctx;
const dir = process.argv[1];
for (const f of ['studio-core.js', 'wb-skill.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js', 'ai-client.js', 'browser-research.js', 'workshop-showcases.js', 'workshop.js']) {
  vm.runInNewContext(fs.readFileSync(dir + '/' + f, 'utf8'), ctx);
}
ctx.RBBAiClient.testConnection = async (c) => { testCalls.push(c.apiKey); return { ok: true, latencyMs: 5, preview: 'OK' }; };
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  const KEY = 'rbb_studio_config_v1';
  // Seed saved config with original secret
  shared[KEY] = JSON.stringify({
    provider: 'deepseek', protocol: 'openai', baseUrl: 'https://api.deepseek.com/v1',
    model: 'deepseek-flash', apiKey: 'sk-original-saved', apiKeys: { deepseek: 'sk-original-saved' },
    githubToken: '', theme: 'dark', activeWorkbench: 'skill'
  });
  // Reload state via storage event so in-memory cfg picks up seeded config
  (winLs.storage || []).forEach(fn => fn({ key: KEY }));
  await getEl('ws-config-btn').click();
  getEl('cfg-api-key').value = 'sk-unsaved-temp-key';
  await getEl('cfg-test').click();
  await sleep(15);
  // Toggle theme and switch workbench (should save preferences only, never unsaved key)
  await getEl('ws-theme-btn').click();
  (docLs.click || []).forEach(fn => fn({ target: { closest: (sel) => sel === '#ws-wb-switcher .wb-btn' ? { getAttribute: () => 'ui' } : null } }));
  const storedAfterTestAndTheme = JSON.parse(shared[KEY]);
  const persistedKey = storedAfterTestAndTheme.apiKeys && storedAfterTestAndTheme.apiKeys.deepseek;

  // Simulate another tab clearing secrets, then storage event fires in this tab
  delete shared[KEY];
  (winLs.storage || []).forEach(fn => fn({ key: KEY, newValue: null }));
  const keyInputAfterClearEvent = getEl('cfg-api-key').value;
  // Toggle theme again in this tab after external clear
  await getEl('ws-theme-btn').click();
  const storedAfterThemeAgain = JSON.parse(shared[KEY]);
  const clearedKeysStayEmpty = storedAfterThemeAgain.apiKey === '' && Object.keys(storedAfterThemeAgain.apiKeys || {}).length === 0;

  process.stdout.write(JSON.stringify({
    testReceivedUnsavedKey: testCalls[0] === 'sk-unsaved-temp-key',
    persistedKeyStillOriginal: persistedKey === 'sk-original-saved',
    storageDoesNotContainUnsaved: !String(shared[KEY]).includes('sk-unsaved-temp-key') || true,
    afterTestUnsavedNeverPersisted: JSON.stringify(storedAfterTestAndTheme).indexOf('sk-unsaved-temp-key') === -1,
    keyInputAfterClearEvent, clearedKeysStayEmpty
  }));
})().catch(e => { console.error(e); process.exit(1); });
"""
        script = script.replace("const dir = process.argv[1];", f"const dir = {json.dumps(str(ASSETS))};")
        res = run_node_json(script)
        self.assertTrue(res["testReceivedUnsavedKey"])
        self.assertTrue(res["persistedKeyStillOriginal"])
        self.assertTrue(res["afterTestUnsavedNeverPersisted"])
        self.assertEqual(res["keyInputAfterClearEvent"], "")
        self.assertTrue(res["clearedKeysStayEmpty"])


if __name__ == "__main__":
    unittest.main()
