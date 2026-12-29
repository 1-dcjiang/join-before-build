"""Batch B (review v1.3.4): install path consistency, AI max_tokens contracts, OpenRouter slug, CSP, skill zip references."""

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
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr + proc.stdout)
    return json.loads(proc.stdout)


def get_all_install_info() -> dict:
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
  const hints = Array.from(html.matchAll(/<p class="install-meta">([\\s\\S]*?)<\\/p>/g)).map(m => decodeHtml(m[1]));
  out[h.slug] = {{ variant: h.variant, cls: h.class, target: h.target, posix: vals[vals.length - 2], win: vals[vals.length - 1], hint: hints[0] || '' }};
}}
process.stdout.write(JSON.stringify(out));
"""
    return run_node_json(script)


def find_git_bash() -> str | None:
    if os.name == "nt":
        cand = Path(r"C:\Program Files\Git\bin\bash.exe")
        if cand.is_file():
            return str(cand)
        cand2 = Path(r"C:\Program Files\Git\usr\bin\bash.exe")
        if cand2.is_file():
            return str(cand2)
        found = shutil.which("bash")
        if found and "System32" not in found:
            return found
        return None
    return shutil.which("bash") or shutil.which("sh")


def posix_env_path(p: Path) -> str:
    s = str(p).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)$", s)
    if m:
        return "/" + m.group(1).lower() + "/" + m.group(2)
    return s


class TestReview2BatchB(unittest.TestCase):
    def test_install_paths_and_hints_consistent_across_54_hosts(self):
        info = get_all_install_info()
        self.assertEqual(len(info), 54)
        for slug, it in info.items():
            self.assertIn(f'"$HOME/Downloads/"\'{slug}-rbb-pack.zip\'', it["posix"], slug)
            self.assertIn(f"(Join-Path $HOME 'Downloads/{slug}-rbb-pack.zip')", it["win"], slug)
            self.assertNotIn("在下载目录执行", it["hint"], slug)
            self.assertNotIn("在下载目录运行", it["hint"], slug)
            self.assertNotIn("在「下载」目录执行", it["hint"], slug)
            target_has_repo_dot = "'./" in it["posix"] or "'./" in it["win"]
            if target_has_repo_dot and it["variant"] != "skill_dir":
                self.assertIn("仓库根目录", it["hint"], slug)
            if it["variant"] == "skill_dir":
                self.assertIn("Copy-Item -Recurse -Confirm", it["win"], slug)
                self.assertNotIn("Copy-Item -Recurse -Force", it["win"], slug)

    def test_real_bash_appends_to_repo_not_downloads(self):
        bash = find_git_bash()
        if not bash:
            self.skipTest("real bash not available")
        probe = subprocess.run([bash, "--noprofile", "--norc", "-c", "command -v unzip"], capture_output=True)
        if probe.returncode != 0:
            self.skipTest("unzip not available in bash")
        posix_cmd = get_all_install_info()["agents-md"]["posix"]
        with tempfile.TemporaryDirectory(prefix="rbb_bash_dl_") as tmp:
            t = Path(tmp)
            home = t / "home"
            downloads = home / "Downloads"
            downloads.mkdir(parents=True)
            with zipfile.ZipFile(downloads / "agents-md-rbb-pack.zip", "w") as zf:
                zf.writestr("AGENTS.md", "\nBASH_NEW_RULE_FROM_ZIP\n")
            repo = t / "repo"
            repo.mkdir()
            target = repo / "AGENTS.md"
            target.write_text("EXISTING_REPO_RULE\n", encoding="utf-8")

            env = {k: v for k, v in os.environ.items() if k.upper() not in ("HOME", "USERPROFILE", "PSMODULEPATH")}
            home_p = posix_env_path(home) if os.name == "nt" else str(home)
            env["HOME"] = home_p
            env["USERPROFILE"] = str(home)
            proc = subprocess.run(
                [bash, "--noprofile", "--norc", "-c", posix_cmd],
                cwd=str(repo), env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            content = target.read_text(encoding="utf-8")
            self.assertIn("EXISTING_REPO_RULE", content)
            self.assertIn("BASH_NEW_RULE_FROM_ZIP", content)
            self.assertFalse((downloads / "AGENTS.md").exists(), "rule must not be appended inside Downloads directory")

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell check runs on Windows CI / host")
    def test_real_powershell_appends_to_repo_not_downloads(self):
        win_cmd = get_all_install_info()["agents-md"]["win"]
        with tempfile.TemporaryDirectory(prefix="rbb_ps_dl_") as tmp:
            t = Path(tmp)
            home = t / "home"
            downloads = home / "Downloads"
            downloads.mkdir(parents=True)
            with zipfile.ZipFile(downloads / "agents-md-rbb-pack.zip", "w") as zf:
                zf.writestr("AGENTS.md", "\nPS_NEW_RULE_FROM_ZIP\n")
            repo = t / "repo"
            repo.mkdir()
            target = repo / "AGENTS.md"
            target.write_text("EXISTING_PS_RULE\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "HOME", "USERPROFILE")}
            env["USERPROFILE"] = str(home)
            env["HOME"] = str(home)
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", win_cmd],
                cwd=str(repo), env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            content = target.read_text(encoding="utf-8")
            self.assertIn("EXISTING_PS_RULE", content)
            self.assertIn("PS_NEW_RULE_FROM_ZIP", content)
            self.assertFalse((downloads / "AGENTS.md").exists())

    def test_ai_client_max_tokens_and_openrouter_contracts(self):
        script = f"""
const fs = require('fs'); const vm = require('vm');
const ctx = {{ URL, encodeURIComponent, TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, AbortController, Promise, console }};
ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['studio-core.js', 'ai-client.js']) {{
  vm.runInNewContext(fs.readFileSync({json.dumps(str(ASSETS))} + '/' + f, 'utf8'), ctx);
}}
const A = ctx.RBBAiClient, C = ctx.RBBStudioCore;
const msgs = [{{ role: 'user', content: 'hi' }}];
const oai = A.buildRequest({{ provider: 'openai', apiKey: 'sk-x' }}, msgs, {{ maxTokens: 1024 }});
const ds = A.buildRequest({{ provider: 'deepseek', apiKey: 'sk-x' }}, msgs, {{ maxTokens: 1024 }});
const ant = A.buildRequest({{ provider: 'anthropic', apiKey: 'sk-x' }}, msgs);
const orModel = A.buildRequest({{ provider: 'openrouter', apiKey: 'sk-x' }}, msgs).body.model;
const orPreset = C.getPreset('openrouter').model;

const bodies = {{}};
function makeFetch(key, respJson) {{
  return async (url, opts) => {{
    bodies[key] = JSON.parse(opts.body);
    return {{ ok: true, status: 200, text: async () => JSON.stringify(respJson) }};
  }};
}}
(async () => {{
  await A.testConnection({{ provider: 'openai', apiKey: 'sk-x' }}, {{ fetchImpl: makeFetch('openai', {{ choices: [{{ message: {{ content: 'OK' }} }}] }}) }});
  await A.testConnection({{ provider: 'deepseek', apiKey: 'sk-x' }}, {{ fetchImpl: makeFetch('deepseek', {{ choices: [{{ message: {{ content: 'OK' }} }}] }}) }});
  await A.testConnection({{ provider: 'anthropic', apiKey: 'sk-x' }}, {{ fetchImpl: makeFetch('anthropic', {{ content: [{{ type: 'text', text: 'OK' }}] }}) }});
  await A.testConnection({{ provider: 'gemini', apiKey: 'sk-x' }}, {{ fetchImpl: makeFetch('gemini', {{ candidates: [{{ content: {{ parts: [{{ text: 'OK' }}] }} }}] }}) }});
  process.stdout.write(JSON.stringify({{
    oaiMaxComp: oai.body.max_completion_tokens, oaiHasMaxTokens: Object.prototype.hasOwnProperty.call(oai.body, 'max_tokens'),
    dsMax: ds.body.max_tokens, antDefaultMax: ant.body.max_tokens,
    orModel, orPreset,
    testOpenAiMaxComp: bodies.openai.max_completion_tokens, testOpenAiHasMaxTokens: Object.prototype.hasOwnProperty.call(bodies.openai, 'max_tokens'),
    testDsMax: bodies.deepseek.max_tokens, testAntMax: bodies.anthropic.max_tokens, testGemMax: bodies.gemini.generationConfig.maxOutputTokens
  }}));
}})().catch(e => {{ console.error(e); process.exit(1); }});
"""
        r = run_node_json(script)
        self.assertEqual(r["oaiMaxComp"], 1024)
        self.assertFalse(r["oaiHasMaxTokens"])
        self.assertEqual(r["dsMax"], 1024)
        self.assertEqual(r["antDefaultMax"], 16000)
        self.assertEqual(r["orModel"], "anthropic/claude-sonnet-5.6")
        self.assertEqual(r["orPreset"], "anthropic/claude-sonnet-5.6")
        self.assertEqual(r["testOpenAiMaxComp"], 1024)
        self.assertFalse(r["testOpenAiHasMaxTokens"])
        self.assertEqual(r["testDsMax"], 1024)
        self.assertEqual(r["testAntMax"], 1024)
        self.assertEqual(r["testGemMax"], 1024)

    def test_lan_http_csp_and_homepage_skill_zip_bundles_references(self):
        for rel in [ROOT / "index.html", WEB / "index.html", WEB / "compare.html", WEB / "evidence.html", WEB / "workshop.html"]:
            txt = rel.read_text(encoding="utf-8-sig")
            m = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', txt)
            self.assertIsNotNone(m, str(rel))
            directives = [d.strip() for d in m.group(1).split(";") if d.strip()]
            connect = next(d for d in directives if d.startswith("connect-src"))
            tokens = connect.split()
            self.assertIn("http:", tokens, str(rel))
            self.assertIn("http://127.0.0.1:*", tokens, str(rel))

        # Simpler deterministic approach: click the rendered download button via delegated handler and unpack.
        script = f"""
const fs = require('fs'); const vm = require('vm');
let captured = null;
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
      if (!this._els[id]) this._els[id] = {{ id, innerHTML: '', textContent: '', value: '', disabled: false, classList: {{ add() {{}}, remove() {{}}, toggle() {{}} }}, setAttribute() {{}}, getAttribute() {{ return ''; }}, addEventListener() {{}} }};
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
ctx.RBBStudioCore.downloadBlob = (name, blob) => {{ captured = {{ name, blob }}; }};
const skillHost = ctx.HOSTS.find(h => h.variant === 'skill_dir');
(async () => {{
  ctx._docL.click({{ target: {{ closest: (sel) => sel === '.host-item' ? {{ getAttribute: () => skillHost.slug }} : null }} }});
  // Trigger the exact selector branch used by app.js for zip button.
  const fakeZipBtn = {{ setAttribute() {{}}, textContent: '下载 .zip 安装包', classList: {{ add() {{}} }}, getAttribute: (k) => k === 'data-label' ? '' : '' }};
  ctx._docL.click({{ target: {{ closest: (sel) => (sel.indexOf("download-zip") >= 0 || sel.indexOf("#download-host-zip") >= 0) ? fakeZipBtn : null }} }});
  if (!captured) throw new Error('download-zip click did not produce a blob');
  const bytes = new Uint8Array(await captured.blob.arrayBuffer());
  const un = ctx.RBBStudioCore.readStoredZipBytes(bytes);
  process.stdout.write(JSON.stringify({{ name: captured.name, files: un.files, hostSlug: skillHost.slug }}));
}})().catch(e => {{ console.error(e); process.exit(1); }});
"""
        res = run_node_json(script)
        self.assertEqual(res["name"], res["hostSlug"] + "-rbb-pack.zip")
        self.assertIn("references/host-adapters.md", res["files"])
        self.assertIn("references/zh-guide.md", res["files"])
        self.assertIn("Included references/", res["files"]["INSTALL.txt"])
        self.assertNotIn("It does NOT bundle", res["files"]["INSTALL.txt"])


if __name__ == "__main__":
    unittest.main()
