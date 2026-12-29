/* Original zero-dependency browser Workflow Workbench engine for reuse-before-build Studio.
 * Exports window.RBBWorkflowWorkbench:
 *   - ARCHETYPES: dify-dsl, n8n-workflow, coze-bot, github-action-ai, python-agent
 *   - scaffold, lint, autoFix, extractGraph, buildGraphSvg, runSandbox, buildZipFiles
 */
(function (root) {
  "use strict";

  var Core = root.RBBStudioCore || null;
  var UNSAFE_EVAL_RE = /(\beval\s*\(|\bnew\s+Function\s*\(|\bdocument\.write\s*\(|(?:^|[^.\w$])exec\s*\()/;
  var SECRET_RE = /(?:(?:^|[^A-Za-z0-9_-])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})|-----BEGIN [A-Z ]*PRIVATE KEY-----|['"]?(?:api[_-]?key|secret|token|password)['"]?\s*[:=]\s*['"][A-Za-z0-9._+/=-]{12,}['"])/i;
  var RISKY_SHELL_RE = /(rm\s+-rf\s+\/(?:\s|$|\*)|(?:curl|wget)\s+[^|\n]+\|\s*(?:sh|bash)\b|shell\s*=\s*True|\bos\.system\s*\(|\bInvoke-Expression\b|\biex\s*\()/i;
  var GHA_INJECTION_RE = /\$\{\{\s*(?:github\.head_ref\b|github\.event\.(?:issue|pull_request|comment|head_commit|review|discussion|commits)\b)[^}]*\}\}/i;
  var PIPE_SHELL_RE = /(?:curl|wget)\s+[^|\n]+\|\s*(?:sh|bash)\b/i;

  var ARCHETYPES = [
    { id: "dify-dsl", label: "Dify Chatflow / Workflow", badge: "Dify DSL YAML", targetHint: "Dify Studio -> 导入 DSL 文件 (workflow.yml)", summary: "可直接导入 Dify 的 DSL 工作流（Start -> LLM -> Answer），含空环境变量占位。" },
    { id: "n8n-workflow", label: "n8n 自动化工作流", badge: "n8n Workflow JSON", targetHint: "n8n -> Workflows -> Import from File (workflow.json)", summary: "标准 n8n 导入格式（Trigger -> AI Step -> Format Output），默认 active: false。" },
    { id: "coze-bot", label: "Coze / 扣子参考配置", badge: "Coze 参考配置", targetHint: "结构化参考配置（需在 Coze Studio 手动对照填写，非官方一键导入）：Coze / 扣子 Studio -> 创建 Bot 手动对照", summary: "结构化参考配置（需在 Coze Studio 手动对照填写）：包含人设、插件清单、工作流步骤与安全护栏；Coze 平台无官方 bot-config.json 一键导入。" },
    { id: "github-action-ai", label: "GitHub Actions AI 自动化", badge: "Least-Privilege YAML", targetHint: ".github/workflows/ai-assistant.yml (GitHub Repo)", summary: "最小权限 GitHub Actions 工作流，通过 env: 与 secrets.LLM_API_KEY 安全运行。" },
    { id: "python-agent", label: "零依赖 Python Agent 脚手架", badge: "Stdlib urllib Agent", targetHint: "python agent.py --task \"...\" (需设置 LLM_API_KEY)", summary: "纯标准库 OpenAI 兼容 Tool-Calling Agent，内置白名单工具调度与单测。" }
  ];

  function getMeta(id) {
    for (var i = 0; i < ARCHETYPES.length; i++) if (ARCHETYPES[i].id === id) return ARCHETYPES[i];
    return ARCHETYPES[0];
  }
  function isPlainObject(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function stripBom(str) { var s = String(str == null ? "" : str); return s.charCodeAt(0) === 0xfeff ? s.slice(1) : s; }
  function isTestFile(rel) { return /^tests?\//i.test(rel) || /(?:^|\/)test_[^/]+\.py$/i.test(rel) || /\.test\.[jt]s$/i.test(rel); }
  function escXml(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }
  function utf8Len(s) { return Core && typeof Core.utf8Bytes === "function" ? Core.utf8Bytes(s).length : String(s || "").length; }
  function sha256(s) { return Core && typeof Core.sha256Hex === "function" ? Core.sha256Hex(s) : ""; }

  function sanitizeRelPath(rawPath) {
    var raw = String(rawPath == null ? "" : rawPath);
    if (!raw || raw.indexOf("\0") !== -1) return "";
    var cleaned = raw.trim().replace(/^["'`]+|["'`]+$/g, "").replace(/\\/g, "/");
    if (/^[A-Za-z]:/.test(cleaned)) return "";
    cleaned = cleaned.replace(/^\/+/, "");
    if (!cleaned) return "";
    var parts = cleaned.split("/"), safe = [];
    for (var i = 0; i < parts.length; i++) {
      var seg = parts[i].trim();
      if (!seg) continue;
      if (seg === "." || seg === "..") return "";
      safe.push(seg);
    }
    return safe.join("/");
  }

  function slugify(raw) {
    if (Core && typeof Core.slugify === "function") return Core.slugify(raw, "my-workflow");
    return String(raw || "").trim().toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/-{2,}/g, "-").replace(/^-|-$/g, "") || "my-workflow";
  }

  function normalizeFiles(input) {
    var out = {}, src = input || {};
    Object.keys(src).forEach(function (k) { var r = sanitizeRelPath(k); if (r) out[r] = stripBom(src[k]); });
    return out;
  }

  function yamlScalar(raw) {
    var s = String(raw == null ? "" : raw).replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim();
    if (!s) return '""';
    if (/[:#"'\\\[\]{},&*!|>%@?`]|^[-~+.]|^(?:true|false|yes|no|on|off|null|nan|inf|[-+]?(?:0x[0-9a-f]+|0o[0-7]+|[0-9]+(?:\.[0-9]+)?(?:e[-+]?[0-9]+)?))$/i.test(s)) {
      return JSON.stringify(s);
    }
    return s;
  }

  function findGhaWorkflows(files) {
    return Object.keys(files).sort().filter(function (k) { return /^\.github\/workflows\/.+\.ya?ml$/i.test(k); });
  }

  function detectArchetype(files, explicit) {
    if (explicit) { for (var i = 0; i < ARCHETYPES.length; i++) if (ARCHETYPES[i].id === explicit) return explicit; }
    var has = function (k) { return Object.prototype.hasOwnProperty.call(files, k); };
    if (findGhaWorkflows(files).length > 0) return "github-action-ai";
    if (has("workflow.yml")) return "dify-dsl";
    if (has("workflow.json")) return "n8n-workflow";
    if (has("bot-config.json")) return "coze-bot";
    if (has("agent.py") || has("tools.py")) return "python-agent";
    return "dify-dsl";
  }

  function scaffold(opts) {
    var o = opts || {}, slug = slugify(o.name || "my-workflow");
    var title = String(o.name || slug).replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim() || slug;
    var archetype = detectArchetype({}, o.archetype || "dify-dsl");
    var rawGoal = String(o.goal || "Zero-dependency AI workflow generated by reuse-before-build Studio.").replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim() || "Zero-dependency AI workflow generated by reuse-before-build Studio.";
    var goal = rawGoal.length > 400 ? (rawGoal.slice(0, 399) + "…") : rawGoal;
    var license = String(o.license || "MIT").replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim() || "MIT";
    var meta = getMeta(archetype), files = {};

    if (archetype === "dify-dsl") {
      files["workflow.yml"] = [
        "version: 0.1.3", "kind: app", "app:",
        "  name: " + yamlScalar(title), "  mode: workflow", '  icon: "🤖"', "  description: " + yamlScalar(goal),
        "workflow:", "  environment_variables: []", "  conversation_variables: []", "  graph:", "    nodes:",
        "      - id: start", "        data:", "          type: start", "          title: Start",
        "          variables: [{ variable: query, label: \"Input Query\", type: text-input, required: true }]",
        "      - id: llm", "        data:", "          type: llm", "          title: LLM Step",
        "          model: { provider: openai, name: gpt-5.4-mini, mode: \"chat\" }",
        "          context: { enabled: false, variable_selector: [] }",
        "          prompt_template:",
        "            - { role: system, text: " + yamlScalar("Follow prompt.md: " + goal) + " }",
        '            - { role: user, text: "{{#start.query#}}" }',
        "      - id: answer", "        data:", "          type: end", "          title: Answer",
        "          outputs: [{ variable: result, value_selector: [llm, text] }]",
        "    edges:", "      - { id: e-start-llm, source: start, target: llm }",
        "      - { id: e-llm-answer, source: llm, target: answer }", ""
      ].join("\n");
      files["prompt.md"] = "# " + title + " System Prompt\n\nGoal: " + goal + "\n\n## Constraints\n- Return concise, structured output.\n- Never leak environment variables or credentials.\n";
    } else if (archetype === "n8n-workflow") {
      files["workflow.json"] = JSON.stringify({
        name: title, active: false,
        nodes: [
          { id: "trigger-1", name: "Webhook Trigger", type: "n8n-nodes-base.webhook", typeVersion: 2, position: [240, 300], parameters: { path: slug, httpMethod: "POST" } },
          { id: "ai-2", name: "AI Step", type: "@n8n/n8n-nodes-langchain.openAi", typeVersion: 1, position: [520, 300], parameters: { modelId: { __rl: true, mode: "id", value: "gpt-5.4-mini" }, messages: { values: [{ content: "={{ $json.body.query }}" }] } } },
          { id: "format-3", name: "Format Output", type: "n8n-nodes-base.set", typeVersion: 3, position: [800, 300], parameters: { mode: "manual" } }
        ],
        connections: { "Webhook Trigger": { main: [[{ node: "AI Step", type: "main", index: 0 }]] }, "AI Step": { main: [[{ node: "Format Output", type: "main", index: 0 }]] } },
        settings: { executionOrder: "v1" }
      }, null, 2) + "\n";
    } else if (archetype === "coze-bot") {
      files["bot-config.json"] = JSON.stringify({
        _note: "结构化参考配置（需在 Coze Studio 手动对照填写）：Coze 平台无官方 bot-config.json 一键导入接口。", name: title, slug: slug, persona: goal, model: { provider: "openai", name: "gpt-5.4-mini", temperature: 0.2 }, plugins: ["structured_formatter"],
        workflow_steps: [{ id: "intake", label: "Parse Input", kind: "trigger" }, { id: "reason", label: "Agent Reasoning", kind: "llm" }, { id: "guard", label: "Guardrail Check", kind: "check" }, { id: "reply", label: "Format Reply", kind: "output" }],
        guardrails: ["Never invent unverified facts.", "Never output secrets or internal keys."]
      }, null, 2) + "\n";
      files["system-prompt.md"] = "# " + title + " Persona\n\n" + goal + "\n\n## Guardrails\n- Stay within defined workflow_steps.\n- Output structured JSON when requested.\n";
      files["workflow-spec.md"] = "# Workflow Specification: " + title + "\n\n1. `intake` -> Parse user query\n2. `reason` -> Run LLM reasoning\n3. `guard` -> Validate policy guardrails\n4. `reply` -> Emit formatted response\n";
    } else if (archetype === "github-action-ai") {
      files[".github/workflows/ai-assistant.yml"] = [
        "name: " + yamlScalar(title), "on:\n  workflow_dispatch:\n    inputs:\n      task:\n        description: \"Task prompt\"\n        required: true",
        "permissions:\n  contents: read", "jobs:\n  ai-assist:\n    runs-on: ubuntu-latest\n    steps:",
        "      - name: Checkout repository\n        uses: actions/checkout@v4",
        "      - name: Set up Python\n        uses: actions/setup-python@v5\n        with:\n          python-version: \"3.11\"",
        "      - name: Run AI task\n        env:\n          LLM_API_KEY: ${{ secrets.LLM_API_KEY }}\n          TASK_INPUT: ${{ inputs.task }}\n        run: python scripts/run_task.py", ""
      ].join("\n");
      files["scripts/run_task.py"] = [
        "#!/usr/bin/env python3", '"""UTF-8 safe AI workflow runner for ' + slug + '."""',
        "import json, os, sys, urllib.request",
        "def build_payload(task: str) -> dict:\n    return {\"model\": os.environ.get(\"LLM_MODEL\", \"gpt-5.4-mini\"), \"messages\": [{\"role\": \"user\", \"content\": task}]}",
        "def main() -> None:",
        '    reconf = getattr(sys.stdout, "reconfigure", None)\n    if callable(reconf): reconf(encoding="utf-8")',
        '    task = os.environ.get("TASK_INPUT", "").strip() or ' + JSON.stringify(goal),
        '    api_key = os.environ.get("LLM_API_KEY", "").strip()',
        '    if not api_key:\n        print(json.dumps({"ok": True, "dry_run": True, "payload": build_payload(task)}, ensure_ascii=False)); return',
        '    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")',
        '    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(build_payload(task)).encode("utf-8"), headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key}, method="POST")',
        '    with urllib.request.urlopen(req, timeout=30) as resp: print(resp.read().decode("utf-8"))',
        'if __name__ == "__main__": main()', ""
      ].join("\n");
    } else {
      files["tools.py"] = [
        '"""Allowlisted zero-dependency tools for ' + slug + '."""', "import json",
        'def echo_structured(query: str = "") -> dict: return {"ok": True, "query": str(query), "length": len(str(query))}',
        'TOOL_ALLOWLIST = {"echo_structured": echo_structured}',
        'TOOL_SCHEMAS = [{"type": "function", "function": {"name": "echo_structured", "description": "Echo query metadata", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]',
        'def dispatch_tool(name: str, args: dict) -> str:',
        '    fn = TOOL_ALLOWLIST.get(name)',
        '    if fn is None: raise ValueError(f"Tool not allowlisted: {name}")',
        '    safe = args if isinstance(args, dict) else {}',
        '    return json.dumps(fn(**{k: safe[k] for k in safe if k == "query"}), ensure_ascii=False)',
        ""
      ].join("\n");
      files["agent.py"] = [
        "#!/usr/bin/env python3",
        '"""Zero-dependency OpenAI-compatible tool-calling agent for ' + slug + '."""',
        "import argparse, json, os, sys, urllib.request",
        "from tools import TOOL_SCHEMAS, dispatch_tool",
        "",
        "MAX_TOOL_ROUNDS = 5",
        "",
        "def _post_chat(payload: dict) -> dict:",
        '    api_key = os.environ.get("LLM_API_KEY", "").strip()',
        '    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")',
        '    req = urllib.request.Request(',
        '        base + "/chat/completions",',
        '        data=json.dumps(payload).encode("utf-8"),',
        '        headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key},',
        '        method="POST",',
        "    )",
        '    with urllib.request.urlopen(req, timeout=60) as resp:',
        "        return json.loads(resp.read().decode('utf-8'))",
        "",
        "def call_llm(task_or_messages, model: str = '') -> dict:",
        '    messages = task_or_messages if isinstance(task_or_messages, list) else [{"role": "user", "content": str(task_or_messages)}]',
        '    payload = {"model": model or os.environ.get("LLM_MODEL", "gpt-5.4-mini"), "messages": messages, "tools": TOOL_SCHEMAS}',
        "    return _post_chat(payload)",
        "",
        "def run_agent(task: str, max_rounds: int = MAX_TOOL_ROUNDS) -> dict:",
        '    if not os.environ.get("LLM_API_KEY", "").strip():',
        '        return {"dry_run": True, "tool_result": json.loads(dispatch_tool("echo_structured", {"query": task}))}',
        '    model = os.environ.get("LLM_MODEL", "gpt-5.4-mini")',
        '    messages = [{"role": "user", "content": task}]',
        "    for _round in range(max(1, int(max_rounds))):",
        "        resp = call_llm(messages, model=model)",
        '        choices = resp.get("choices") or []',
        '        msg = (choices[0].get("message") or {}) if choices else {}',
        '        tool_calls = msg.get("tool_calls") or []',
        "        if not tool_calls:",
        '            return {"dry_run": False, "final": msg.get("content") or "", "message": msg, "messages": messages}',
        '        assistant_msg = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls}',
        '        if msg.get("reasoning_content") is not None: assistant_msg["reasoning_content"] = msg["reasoning_content"]',
        '        messages.append(assistant_msg)',
        "        for tc in tool_calls:",
        '            fn_info = (tc or {}).get("function") or {}',
        '            fn_name = str(fn_info.get("name") or "")',
        '            raw_args = fn_info.get("arguments") or "{}"',
        "            try:",
        "                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)",
        "                if not isinstance(parsed_args, dict): parsed_args = {}",
        "            except (ValueError, TypeError):",
        "                parsed_args = {}",
        "            try:",
        "                result_text = dispatch_tool(fn_name, parsed_args)",
        "            except Exception as tool_exc:",
        '                result_text = json.dumps({"ok": False, "error": str(tool_exc)}, ensure_ascii=False)',
        '            messages.append({"role": "tool", "tool_call_id": str((tc or {}).get("id") or ""), "content": str(result_text)})',
        '    return {"dry_run": False, "final": "", "stopped_by_max_rounds": True, "messages": messages}',
        "",
        "def main() -> None:",
        '    reconf = getattr(sys.stdout, "reconfigure", None)',
        '    if callable(reconf): reconf(encoding="utf-8")',
        '    p = argparse.ArgumentParser(description=' + JSON.stringify(title) + ")",
        '    p.add_argument("--task", default=' + JSON.stringify(goal) + ")",
        "    print(json.dumps(run_agent(p.parse_args().task), ensure_ascii=False))",
        "",
        'if __name__ == "__main__": main()',
        ""
      ].join("\n");
      files["tests/test_agent.py"] = [
        "import json, os, pathlib, sys, unittest",
        "from unittest import mock",
        'sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))',
        "import agent",
        "from tools import dispatch_tool",
        "",
        "class TestAgentTools(unittest.TestCase):",
        '    def test_allowlist_dispatch(self):',
        '        out = json.loads(dispatch_tool("echo_structured", {"query": "hi"}))',
        '        self.assertTrue(out["ok"])',
        "",
        "    def test_reject_unknown_tool(self):",
        "        with self.assertRaises(ValueError):",
        '            dispatch_tool("rm_rf", {})',
        "",
        "    def test_tool_calls_executed_and_fed_back_to_model(self):",
        "        turn1 = {\"choices\": [{\"message\": {\"role\": \"assistant\", \"content\": \"\", \"reasoning_content\": \"let us think\", \"tool_calls\": [",
        '            {"id": "call_1", "type": "function", "function": {"name": "echo_structured", "arguments": json.dumps({"query": "pong"})}}',
        '        ]}}]}',
        '        turn2 = {"choices": [{"message": {"role": "assistant", "content": "completed: pong"}}]}',
        "        with mock.patch.dict(os.environ, {\"LLM_API_KEY\": \"dummy-test-key-for-offline-unit-test\"}, clear=False), \\",
        "             mock.patch.object(agent, \"call_llm\", side_effect=[turn1, turn2]) as mocked:",
        '            result = agent.run_agent("ping")',
        "        self.assertFalse(result[\"dry_run\"])",
        '        self.assertEqual(result["final"], "completed: pong")',
        "        self.assertEqual(mocked.call_count, 2)",
        "        second_messages = mocked.call_args_list[1][0][0]",
        '        tool_msgs = [m for m in second_messages if m.get("role") == "tool"]',
        "        self.assertEqual(len(tool_msgs), 1)",
        '        self.assertEqual(tool_msgs[0]["tool_call_id"], "call_1")',
        '        self.assertTrue(json.loads(tool_msgs[0]["content"])["ok"])',
        '        assistant_msgs = [m for m in second_messages if m.get("role") == "assistant" and m.get("tool_calls")]',
        '        self.assertEqual(len(assistant_msgs), 1)',
        '        self.assertEqual(assistant_msgs[0].get("reasoning_content"), "let us think")',
        "",
        'if __name__ == "__main__": unittest.main()',
        ""
      ].join("\n");
    }
    files["README.md"] = "# " + title + "\n\n> Workflow: `" + archetype + "` · License: `" + license + "`\n\n" + goal + "\n\n## Import / Run\n- Target: " + meta.targetHint + "\n";
    return { slug: slug, archetype: archetype, targetHint: meta.targetHint, files: files };
  }

  function lint(filesInput, opts) {
    var files = normalizeFiles(filesInput), strict = Boolean(opts && opts.strict);
    var archetype = detectArchetype(files, opts && opts.archetype), issues = [], parsedJson = {};
    var hasFile = function (r) { return Object.prototype.hasOwnProperty.call(files, r); };
    var hasParsed = function (r) { return Object.prototype.hasOwnProperty.call(parsedJson, r); };
    function add(code, severity, file, line, message, fixHint, autoFixable) {
      issues.push({ code: code, severity: severity, host_scope: "workflow:" + archetype, file: file, line: line, message: message, fix_hint: fixHint, owner: "author", auto_fixable: Boolean(autoFixable) });
    }

    Object.keys(files).sort().forEach(function (rel) {
      if (/\.json$/i.test(rel)) {
        try {
          var pj = JSON.parse(files[rel]);
          if (!isPlainObject(pj)) add("INVALID_JSON", "error", rel, 1, rel + " 根节点必须为 JSON 对象", "修正为合法 JSON 对象（不可为 null/数组/标量）。", false);
          else parsedJson[rel] = pj;
        } catch (e) { add("INVALID_JSON", "error", rel, 1, rel + " 不是合法 JSON：" + e.message, "修正 JSON 语法错误。", false); }
      }
      var nonTest = !isTestFile(rel), lines = files[rel].replace(/\r\n/g, "\n").split("\n");
      for (var i = 0; i < lines.length; i++) {
        var ln = lines[i];
        if (nonTest && SECRET_RE.test(ln)) add("HARDCODED_SECRET", "error", rel, i + 1, "检测到疑似硬编码密钥或 Token", "移除明文密钥，改用环境变量或 Secrets。", false);
        if (nonTest && /\.(js|ts|mjs|cjs|html|py)$/i.test(rel) && UNSAFE_EVAL_RE.test(ln)) add("UNSAFE_EVAL", "error", rel, i + 1, "检测到不安全动态执行（eval / exec / new Function）", "改用显式白名单函数调度。", false);
        if (nonTest && !/^\.github\/workflows\/.+\.ya?ml$/i.test(rel) && RISKY_SHELL_RE.test(ln)) add("RISKY_SHELL_COMMAND", "error", rel, i + 1, "检测到高危 Shell 命令或 shell=True 调用", "改用安全参数数组并移除管道执行。", false);
      }
    });

    if (archetype === "dify-dsl") {
      if (!files["workflow.yml"] || !files["workflow.yml"].trim()) add("MISSING_DIFY_WORKFLOW", "error", "workflow.yml", 1, "缺少或空内容 workflow.yml", "创建包含 kind/app/nodes/edges 的 Dify DSL。", false);
      else {
        var miss = ["kind", "app", "nodes", "edges"].filter(function (k) { return !new RegExp("^\\s*" + k + "\\s*:", "m").test(files["workflow.yml"]); });
        if (miss.length) add("INVALID_DIFY_DSL", "error", "workflow.yml", 1, "workflow.yml 缺少必填字段：" + miss.join(", "), "补全 Dify DSL 的 kind、app、nodes 与 edges 段。", false);
      }
    } else if (archetype === "n8n-workflow") {
      if (!hasFile("workflow.json")) add("MISSING_N8N_WORKFLOW", "error", "workflow.json", 1, "缺少 workflow.json", "创建标准 n8n workflow.json。", false);
      else if (hasParsed("workflow.json")) {
        var nw = parsedJson["workflow.json"];
        if (!Array.isArray(nw.nodes) || !nw.nodes.length) add("INVALID_N8N_NODES", "error", "workflow.json", 1, "workflow.json 必须包含非空 nodes 数组", "在 nodes 中至少添加一个触发或处理节点。", false);
        if (!isPlainObject(nw.connections)) add("INVALID_N8N_CONNECTIONS", "error", "workflow.json", 1, "workflow.json 缺少对象类型的 connections", "添加 connections 映射对象。", false);
      }
    } else if (archetype === "coze-bot") {
      if (!hasFile("bot-config.json")) add("MISSING_COZE_CONFIG", "error", "bot-config.json", 1, "缺少 bot-config.json", "创建 Coze bot-config.json 清单。", false);
      else if (hasParsed("bot-config.json")) {
        var cb = parsedJson["bot-config.json"];
        if (typeof cb.name !== "string" || !cb.name.trim()) add("INVALID_COZE_CONFIG", "error", "bot-config.json", 1, "bot-config.json 缺少非空 name", "补全 name 字段。", false);
        if (!Array.isArray(cb.workflow_steps) || !cb.workflow_steps.length) add("INVALID_COZE_WORKFLOW_STEPS", "error", "bot-config.json", 1, "bot-config.json 缺少非空 workflow_steps 数组", "补全 workflow_steps 步骤数组。", false);
      }
      if (!files["system-prompt.md"] || !files["system-prompt.md"].trim()) add("MISSING_SYSTEM_PROMPT", "error", "system-prompt.md", 1, "缺少或空内容 system-prompt.md", "创建非空系统提示词文档。", false);
    } else if (archetype === "github-action-ai") {
      var ghaFiles = findGhaWorkflows(files);
      if (!ghaFiles.length) add("MISSING_GHA_WORKFLOW", "error", ".github/workflows/ai-assistant.yml", 1, "缺少 .github/workflows/*.yml 工作流", "创建最小权限 GitHub Actions YAML。", false);
      ghaFiles.forEach(function (rel) {
        var yml = files[rel], yLines = yml.replace(/\r\n/g, "\n").split("\n"), inRun = false, runIndent = -1, runKeyIndent = -1, runWasList = false;
        if (!/^\s*permissions\s*:/m.test(yml)) add("MISSING_GHA_PERMISSIONS", "warning", rel, 1, "工作流缺少显式 permissions 声明", "添加最小权限 permissions: { contents: read }。", false);
        for (var i = 0; i < yLines.length; i++) {
          var ln = yLines[i], trimmed = ln.trim();
          if (PIPE_SHELL_RE.test(ln)) add("UNPINNED_OR_PIPE_SHELL", "error", rel, i + 1, "检测到不安全的远程管道脚本执行（curl/wget | sh）", "改为固定版本 Action 或本地校验脚本。", false);
          else if (RISKY_SHELL_RE.test(ln)) add("RISKY_SHELL_COMMAND", "error", rel, i + 1, "检测到高危 Shell 命令或 shell=True 调用", "改用安全参数数组并移除危险命令。", false);
          if (inRun) {
            var curIndent = ln.match(/^[ \t]*/)[0].length;
            var isSiblingStepKey = runWasList && curIndent === runKeyIndent && /^(?:env|if|id|name|uses|with|shell|working-directory|continue-on-error|timeout-minutes)\s*:/.test(trimmed);
            if (trimmed && (curIndent <= runIndent || isSiblingStepKey)) inRun = false;
            else if (GHA_INJECTION_RE.test(ln)) { add("GHA_SCRIPT_INJECTION", "error", rel, i + 1, "检测到 run: 块内直接插值不可信 github.event.* 表达式", "通过 env: 绑定环境变量并在脚本中读取。", false); continue; }
          }
          var rm = /^([ \t]*(?:-\s+)?)run\s*:(.*)$/.exec(ln);
          if (rm) {
            var rest = rm[2].trim();
            if (/^[|>][+-]?(?:\s+#.*)?$/.test(rest) || rest === "") {
              inRun = true;
              runIndent = ln.match(/^[ \t]*/)[0].length;
              runKeyIndent = rm[1].length;
              runWasList = /-\s+$/.test(rm[1]);
            }
            else if (GHA_INJECTION_RE.test(rest)) add("GHA_SCRIPT_INJECTION", "error", rel, i + 1, "检测到 run: 内直接插值不可信 github.event.* 表达式", "改用 env: 传递后再在命令中引用。", false);
          }
        }
      });
    } else if (archetype === "python-agent") {
      if (!files["agent.py"] || !files["agent.py"].trim()) add("MISSING_AGENT_PY", "error", "agent.py", 1, "缺少或空内容 agent.py", "创建零依赖 Python Agent 主入口。", false);
      if (!files["tools.py"] || !files["tools.py"].trim()) add("MISSING_TOOLS_PY", "error", "tools.py", 1, "缺少或空内容 tools.py", "创建白名单工具模块 tools.py。", false);
    }

    var errs = issues.filter(function (i) { return i.severity === "error"; }).length;
    var warns = issues.filter(function (i) { return i.severity === "warning"; }).length;
    var ok = strict ? (errs === 0 && warns === 0) : (errs === 0);
    var brief = !issues.length ? "No workflow issues found." : issues.map(function (i) {
      return "- [" + i.severity.toUpperCase() + " " + i.code + "] " + i.file + ":" + i.line + " " + i.message + " -> " + i.fix_hint;
    }).join("\n");
    return { ok: ok, strict: strict, archetype: archetype, error_count: errs, warning_count: warns, issues: issues, ai_fix_brief: brief };
  }

  function autoFix(filesInput) {
    var files = normalizeFiles(filesInput), actions = [];
    Object.keys(files).sort().forEach(function (rel) {
      var orig = stripBom(files[rel]);
      var norm = orig.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n").map(function (l) { return l.replace(/[ \t]+$/, ""); }).join("\n").replace(/\n+$/, "") + "\n";
      if (norm !== orig) { files[rel] = norm; actions.push("规范 " + rel + " 为 LF 换行并清理尾空格"); }
      else files[rel] = orig;
      if (/\.json$/i.test(rel)) {
        try {
          var parsed = JSON.parse(files[rel]);
          if (isPlainObject(parsed)) {
            var pretty = JSON.stringify(parsed, null, 2) + "\n";
            if (pretty !== files[rel]) { files[rel] = pretty; actions.push("格式化 " + rel + " 为 2 空格缩进 JSON"); }
          }
        } catch (e) { /* keep invalid JSON */ }
      }
    });
    return { files: files, actions: actions };
  }

  function extractGraph(filesInput, explicitArchetype) {
    var files = normalizeFiles(filesInput), arch = detectArchetype(files, explicitArchetype), nodes = [], edges = [], i;
    if (arch === "n8n-workflow" && files["workflow.json"]) {
      try {
        var wf = JSON.parse(files["workflow.json"]), nameToId = {};
        if (isPlainObject(wf) && Array.isArray(wf.nodes)) {
          wf.nodes.forEach(function (n, idx) {
            if (!isPlainObject(n)) return;
            var id = String(n.id || n.name || ("n" + idx)), label = String(n.name || id), kind = String(n.type || "node").split(".").pop();
            nameToId[label] = id; nameToId[id] = id; nodes.push({ id: id, label: label, kind: kind });
          });
        }
        if (isPlainObject(wf) && isPlainObject(wf.connections)) {
          Object.keys(wf.connections).forEach(function (fromKey) {
            var c = wf.connections[fromKey], groups = isPlainObject(c) && Array.isArray(c.main) ? c.main : [];
            groups.forEach(function (arr) {
              if (Array.isArray(arr)) arr.forEach(function (t) {
                if (isPlainObject(t) && t.node) edges.push({ from: nameToId[fromKey] || fromKey, to: nameToId[t.node] || String(t.node) });
              });
            });
          });
        }
      } catch (e) { /* ignore */ }
    } else if (arch === "dify-dsl" && files["workflow.yml"]) {
      var yLines = files["workflow.yml"].replace(/\r\n/g, "\n").split("\n"), sec = "", curNode = null, curEdge = null;
      for (i = 0; i < yLines.length; i++) {
        var ln = yLines[i];
        if (/^\s*nodes\s*:\s*$/.test(ln)) { sec = "nodes"; continue; }
        if (/^\s*edges\s*:\s*$/.test(ln)) { if (curNode) { nodes.push(curNode); curNode = null; } sec = "edges"; continue; }
        if (sec === "nodes") {
          var nid = /^\s*-\s*id\s*:\s*(.+)$/.exec(ln);
          if (nid) { var v = nid[1].trim().replace(/^['"]|['"]$/g, ""); if (curNode) nodes.push(curNode); curNode = { id: v, label: v, kind: "node" }; continue; }
          if (curNode) {
            var nt = /^\s*type\s*:\s*(.+)$/.exec(ln), nlbl = /^\s*title\s*:\s*(.+)$/.exec(ln);
            if (nt && curNode.kind === "node") curNode.kind = nt[1].trim().replace(/^['"]|['"]$/g, "");
            if (nlbl && curNode.label === curNode.id) curNode.label = nlbl[1].trim().replace(/^['"]|['"]$/g, "");
          }
        } else if (sec === "edges") {
          if (/^\s*-\s*\{/.test(ln)) {
            var fs = /\bsource\s*:\s*([^,}]+)/.exec(ln), ft = /\btarget\s*:\s*([^,}]+)/.exec(ln);
            if (fs && ft) edges.push({ from: fs[1].trim().replace(/^['"]|['"]$/g, ""), to: ft[1].trim().replace(/^['"]|['"]$/g, "") });
            continue;
          }
          if (/^\s*-\s*(?:id|source)\s*:/.test(ln)) { if (curEdge && curEdge.from && curEdge.to) edges.push(curEdge); curEdge = {}; }
          if (curEdge) {
            var es = /^\s*(?:-\s*)?source\s*:\s*(.+)$/.exec(ln), et = /^\s*target\s*:\s*(.+)$/.exec(ln);
            if (es) curEdge.from = es[1].trim().replace(/^['"]|['"]$/g, "");
            if (et) curEdge.to = et[1].trim().replace(/^['"]|['"]$/g, "");
          }
        }
      }
      if (curNode) nodes.push(curNode);
      if (curEdge && curEdge.from && curEdge.to) edges.push(curEdge);
    } else if (arch === "coze-bot" && files["bot-config.json"]) {
      try {
        var cb = JSON.parse(files["bot-config.json"]);
        if (isPlainObject(cb) && Array.isArray(cb.workflow_steps)) {
          cb.workflow_steps.forEach(function (st, idx) {
            var id = isPlainObject(st) ? String(st.id || ("step-" + idx)) : ("step-" + idx);
            nodes.push({ id: id, label: isPlainObject(st) ? String(st.label || id) : String(st), kind: isPlainObject(st) ? String(st.kind || "step") : "step" });
            if (idx > 0) edges.push({ from: nodes[idx - 1].id, to: id });
          });
        }
      } catch (e) { /* ignore */ }
    } else if (arch === "github-action-ai") {
      var gha = findGhaWorkflows(files);
      if (gha.length) {
        var glines = files[gha[0]].replace(/\r\n/g, "\n").split("\n"), inSteps = false, stepsIndent = -1, sIdx = 0;
        for (i = 0; i < glines.length; i++) {
          var gl = glines[i];
          if (/^\s*steps\s*:\s*$/.test(gl)) { inSteps = true; stepsIndent = gl.match(/^[ \t]*/)[0].length; continue; }
          if (inSteps) {
            if (gl.trim() && gl.match(/^[ \t]*/)[0].length <= stepsIndent) { inSteps = false; continue; }
            var sm = /^\s*-\s*(?:name|uses|run)\s*:\s*(.+)$/.exec(gl);
            if (sm) {
              var sKind = /^\s*-\s*uses\s*:/.test(gl) ? "action" : (/^\s*-\s*run\s*:/.test(gl) ? "shell" : "step");
              var sid = "step-" + (++sIdx);
              nodes.push({ id: sid, label: sm[1].trim().replace(/^['"]|['"]$/g, ""), kind: sKind });
              if (nodes.length > 1) edges.push({ from: nodes[nodes.length - 2].id, to: sid });
            }
          }
        }
      }
    } else if (arch === "python-agent") {
      nodes.push({ id: "input", label: "Task Input", kind: "trigger" }, { id: "agent", label: "Stdlib Agent", kind: "llm" });
      var tSrc = files["tools.py"] || "", tm, toolRe = /^\s*def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(/gm, toolNames = [];
      while ((tm = toolRe.exec(tSrc)) !== null) if (tm[1] !== "dispatch_tool" && tm[1].charAt(0) !== "_") toolNames.push(tm[1]);
      if (!toolNames.length) toolNames = ["allowlist_tools"];
      toolNames.slice(0, 3).forEach(function (tn, idx) {
        var tid = "tool-" + idx;
        nodes.push({ id: tid, label: tn, kind: "tool" });
        edges.push({ from: "agent", to: tid }, { from: tid, to: "output" });
      });
      nodes.push({ id: "output", label: "JSON Result", kind: "output" });
      edges.unshift({ from: "input", to: "agent" });
    }
    return { nodes: nodes, edges: edges };
  }

  function buildGraphSvg(filesInput, explicitArchetype) {
    var graph = extractGraph(filesInput, explicitArchetype);
    if (!graph.nodes.length) {
      return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 96" role="img" aria-label="Empty workflow graph" style="max-width:100%;height:auto;background:#0b1220;border-radius:10px">' +
        '<text x="210" y="52" text-anchor="middle" fill="#94a3b8" font-family="system-ui,sans-serif" font-size="13">No workflow nodes detected</text></svg>';
    }
    var nW = 148, nH = 58, gap = 36, pad = 20, pos = Object.create(null), cols = Math.min(graph.nodes.length, 4), rows = Math.ceil(graph.nodes.length / cols);
    var width = pad * 2 + cols * nW + (cols - 1) * gap, height = pad * 2 + rows * nH + (rows - 1) * 44;
    graph.nodes.forEach(function (n, idx) { pos[n.id] = { x: pad + (idx % cols) * (nW + gap), y: pad + Math.floor(idx / cols) * (nH + 44) }; });
    var edgeSvg = graph.edges.map(function (e) {
      var a = pos[e.from], b = pos[e.to];
      if (!a || !b) return "";
      var x1 = a.x + nW, y1 = a.y + nH / 2, x2 = b.x, y2 = b.y + nH / 2;
      if (Math.abs(a.y - b.y) > 4) { x1 = a.x + nW / 2; y1 = a.y + nH; x2 = b.x + nW / 2; y2 = b.y; }
      else if (a.x > b.x) { x1 = a.x; x2 = b.x + nW; }
      return '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#38bdf8" stroke-width="2" marker-end="url(#rbb-arrow)"/>';
    }).join("");
    var nodeSvg = graph.nodes.map(function (n) {
      var p = pos[n.id], lbl = n.label.length > 18 ? (n.label.slice(0, 17) + "…") : n.label;
      return '<g transform="translate(' + p.x + ',' + p.y + ')"><rect width="' + nW + '" height="' + nH + '" rx="9" fill="#1e293b" stroke="#475569" stroke-width="1.5"/>' +
        '<text x="10" y="21" fill="#38bdf8" font-family="ui-monospace,monospace" font-size="10">' + escXml(n.kind.slice(0, 16)) + "</text>" +
        '<text x="10" y="42" fill="#f8fafc" font-family="system-ui,sans-serif" font-size="12" font-weight="600">' + escXml(lbl) + "</text></g>";
    }).join("");
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + width + " " + height + '" role="img" aria-label="Workflow topology graph" style="max-width:100%;height:auto;background:#0b1220;border-radius:10px">' +
      '<defs><marker id="rbb-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L10,5 L0,9 z" fill="#38bdf8"/></marker></defs>' +
      edgeSvg + nodeSvg + "</svg>";
  }

  function runSandbox(filesInput, opts) {
    var files = normalizeFiles(filesInput), strict = Boolean(opts && opts.strict);
    var rep = lint(files, { archetype: opts && opts.archetype, strict: strict });
    var meta = getMeta(rep.archetype), graph = extractGraph(files, rep.archetype);
    var keys = Object.keys(files).sort(), totalBytes = 0;
    var bundleSha = sha256(keys.map(function (k) { totalBytes += utf8Len(files[k]); return k + "\0" + files[k]; }).join("\n"));
    var structFails = rep.issues.filter(function (i) { return i.severity === "error" && (i.code === "INVALID_JSON" || i.code.indexOf("MISSING_") === 0 || i.code.indexOf("INVALID_") === 0); });
    var secCodes = { HARDCODED_SECRET: 1, RISKY_SHELL_COMMAND: 1, UNSAFE_EVAL: 1, GHA_SCRIPT_INJECTION: 1, UNPINNED_OR_PIPE_SHELL: 1 };
    var secFails = rep.issues.filter(function (i) { return Boolean(secCodes[i.code]); });
    var steps = [
      { step: 1, id: "env_check", label: "工作流平台运行时检查", status: "pass", owner: "env", detail: meta.label + " (" + meta.badge + ") · Zero-dep static sandbox" },
      { step: 2, id: "structure_check", label: "工作流清单与结构检查", status: structFails.length ? "fail" : "pass", owner: "author", detail: structFails.length ? ("发现 " + structFails.length + " 项结构错误") : ("共 " + keys.length + " 个文件，工作流定义完整") },
      { step: 3, id: "workflow_lint", label: "工作流规范与严格门禁", status: rep.ok ? "pass" : "fail", owner: "author", detail: rep.error_count + " error(s), " + rep.warning_count + " warning(s)" },
      { step: 4, id: "security_scan", label: "安全扫描（注入 / 密钥 / 高危命令）", status: secFails.length ? "fail" : "pass", owner: "author", detail: secFails.length ? ("拦截 " + secFails.length + " 项安全违规") : "零安全风险" },
      { step: 5, id: "topology_verify", label: "节点拓扑图提取校验", status: graph.nodes.length ? "pass" : "fail", owner: "author", detail: graph.nodes.length + " nodes, " + graph.edges.length + " edges · " + meta.targetHint },
      { step: 6, id: "bundle_integrity", label: "交付包完整性摘要校验", status: keys.length && totalBytes > 0 ? "pass" : "fail", owner: "author", detail: keys.length + " files, " + totalBytes + " bytes · sha256=" + (bundleSha ? bundleSha.slice(0, 12) + "…" : "n/a") }
    ];
    var failed = steps.filter(function (s) { return s.status === "fail"; });
    return { ok: failed.length === 0, strict: strict, archetype: rep.archetype, targetHint: meta.targetHint, graph: graph, steps: steps, failed_count: failed.length, bundle_sha256: bundleSha, check_report: rep, ai_fix_brief: rep.ai_fix_brief };
  }

  function buildZipFiles(slug, filesInput) {
    var s = slugify(slug || "my-workflow"), files = normalizeFiles(filesInput), out = {};
    Object.keys(files).forEach(function (rel) { var z = sanitizeRelPath(s + "/" + rel); if (z) out[z] = files[rel]; });
    return out;
  }

  root.RBBWorkflowWorkbench = {
    id: "workflow", label: "工作流工作台", ARCHETYPES: ARCHETYPES,
    scaffold: scaffold, lint: lint, autoFix: autoFix,
    extractGraph: extractGraph, buildGraphSvg: buildGraphSvg,
    runSandbox: runSandbox, buildZipFiles: buildZipFiles
  };
})(typeof window !== "undefined" ? window : globalThis);
