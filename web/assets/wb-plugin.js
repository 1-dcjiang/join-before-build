/* Original zero-dependency browser Plugin Workbench engine for reuse-before-build Studio.
 * Exports window.RBBPluginWorkbench:
 *   - ARCHETYPES: dsh-plugin, mcp-plugin, vscode-extension, obsidian-plugin, chrome-mv3, dify-coze-tool, raycast-extension, claude-desktop-mcpb
 *   - scaffold, lint, autoFix, runSandbox, buildZipFiles
 */
(function (root) {
  "use strict";

  var Core = root.RBBStudioCore || null;
  var NAME_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
  var UNSAFE_EVAL_RE = /(\beval\s*\(|\bnew\s+Function\s*\(|\bdocument\.write\s*\(|(?:^|[^.\w$])exec\s*\()/;
  var SECRET_RE = /(?:(?:^|[^A-Za-z0-9_-])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})|-----BEGIN [A-Z ]*PRIVATE KEY-----|['"]?(?:api[_-]?key|secret|token|password)['"]?\s*[:=]\s*['"][A-Za-z0-9._+/=-]{12,}['"])/i;
  var RISKY_SHELL_RE = /(rm\s+-rf\s+\/(?:\s|$|\*)|(?:curl|wget)\s+[^|\n]+\|\s*(?:sh|bash)\b|shell\s*=\s*True|\bos\.system\s*\(|\bInvoke-Expression\b|\biex\s*\()/i;

  var ARCHETYPES = [
    { id: "dsh-plugin", label: "AI Skill / DSH 插件", badge: "SKILL.md + Python", targetPath: "~/.dsh/skills/<slug>/", installHint: "复制目录到 ~/.dsh/skills/<slug>/ 后即可被 DSH / Agent 发现或运行 scripts/main.py。", summary: "遵循 Agent Skills 规范的零依赖技能插件，含 SKILL.md、Python 脚本与单测。" },
    { id: "mcp-plugin", label: "MCP Server 工具", badge: "JSON-RPC 2.0 stdio", targetPath: "~/.config/mcp/<slug>/", installHint: "将 mcp.config.json 合并到客户端 MCP 配置，并以 python server.py 启动 stdio 服务。", summary: "纯 Python 标准库实现的零依赖 JSON-RPC 2.0 MCP 服务端。" },
    { id: "vscode-extension", label: "VS Code 扩展", badge: "package.json + JS", targetPath: "~/.vscode/extensions/<slug>-0.1.0/", installHint: "复制到 ~/.vscode/extensions/<slug>-0.1.0/ 后重载 VS Code 窗口。", summary: "无打包依赖的轻量 VS Code 命令扩展，注册命令并触发通知。" },
    { id: "obsidian-plugin", label: "Obsidian 插件", badge: "manifest.json + main.js", targetPath: "<Vault>/.obsidian/plugins/<slug>/", installHint: "放入笔记库 .obsidian/plugins/<slug>/ 并在 Obsidian 第三方插件设置中启用。", summary: "标准 CommonJS 结构的 Obsidian 插件，含命令注册与样式表。" },
    { id: "chrome-mv3", label: "Chrome MV3 扩展", badge: "Manifest V3 Popup", targetPath: "chrome://extensions (<slug>)", installHint: "打开 chrome://extensions 开启开发者模式，点击「加载已解压的扩展程序」。", summary: "最小权限 Chrome / Edge Manifest V3 弹窗扩展，零外链、零构建。" },
    { id: "dify-coze-tool", label: "Dify / Coze 自定义工具", badge: "OpenAPI 3.0 Schema", targetPath: "Dify / Coze Custom Tool (<slug>)", installHint: "在 Dify 自定义工具或 Coze 插件页面导入 openapi.json 内容即可使用。", summary: "符合 OpenAPI 3.0.3 规范的自定义工具 Schema 与接入指南。" },
    { id: "raycast-extension", label: "Raycast 效率扩展", badge: "package.json + TSX", targetPath: "raycast-extensions/<slug>/", installHint: "在 raycast-extensions/<slug>/ 目录运行 npm install && npm run dev 导入 Raycast。", summary: "符合 Raycast 扩展清单规范的 React/TSX 命令组件，含 package.json 与 src/index.tsx。" },
    { id: "claude-desktop-mcpb", label: "Claude Desktop / MCP Bundle (.mcpb)", badge: "DXT / MCPB Python", targetPath: "claude-desktop-extensions/<slug>/", installHint: "打包为 .mcpb 或在 Claude Desktop Extensions 中加载目录，自动启动 UTF-8 Python stdio MCP 服务。", summary: "遵循 Desktop Extension (DXT / .mcpb) 规范的一键安装 MCP 扩展包，含 manifest.json 与 stdlib server.py。" }
  ];

  function getMeta(id) {
    for (var i = 0; i < ARCHETYPES.length; i++) if (ARCHETYPES[i].id === id) return ARCHETYPES[i];
    return ARCHETYPES[0];
  }

  function isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function stripBom(str) {
    var s = String(str == null ? "" : str);
    return s.charCodeAt(0) === 0xfeff ? s.slice(1) : s;
  }

  function sanitizeRelPath(rawPath) {
    var raw = String(rawPath == null ? "" : rawPath);
    if (!raw || raw.indexOf("\0") !== -1) return "";
    var cleaned = raw.trim().replace(/^["'`]+|["'`]+$/g, "").replace(/\\/g, "/");
    if (/^[A-Za-z]:/.test(cleaned)) return "";
    cleaned = cleaned.replace(/^\/+/, "");
    if (!cleaned) return "";
    var parts = cleaned.split("/");
    var safe = [];
    for (var i = 0; i < parts.length; i++) {
      var seg = parts[i].trim();
      if (!seg) continue;
      if (seg === "." || seg === "..") return "";
      safe.push(seg);
    }
    return safe.join("/");
  }

  function slugify(raw) {
    var base = (Core && typeof Core.slugify === "function")
      ? Core.slugify(raw, "my-plugin")
      : (String(raw || "").trim().toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/-{2,}/g, "-").replace(/^-|-$/g, "") || "my-plugin");
    return base.slice(0, 64).replace(/-+$/, "") || "my-plugin";
  }

  function utf8Len(str) {
    return Core && typeof Core.utf8Bytes === "function" ? Core.utf8Bytes(str).length : String(str || "").length;
  }

  function sha256(str) {
    return Core && typeof Core.sha256Hex === "function" ? Core.sha256Hex(str) : "";
  }

  function normalizeFiles(input) {
    var out = {};
    var src = input || {};
    Object.keys(src).forEach(function (k) {
      var rel = sanitizeRelPath(k);
      if (!rel) return;
      out[rel] = stripBom(src[k]);
    });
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

  function unquoteScalar(val) {
    if (val.length >= 2 && val[0] === '"' && val[val.length - 1] === '"') {
      try {
        var parsed = JSON.parse(val);
        if (typeof parsed === "string") return parsed;
      } catch (e) { /* fallback */ }
      return val.slice(1, -1);
    }
    if (val.length >= 2 && val[0] === "'" && val[val.length - 1] === "'") {
      return val.slice(1, -1).replace(/''/g, "'");
    }
    return val;
  }

  function parseFrontmatter(text) {
    var norm = stripBom(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    if (/^---\n---(?:\n|$)/.test(norm)) return {};
    var m = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(norm);
    if (!m) return null;
    var lines = m[1].split("\n");
    var fm = {};
    var i = 0;
    while (i < lines.length) {
      var ln = lines[i];
      if (!ln.trim() || ln.trim()[0] === "#") {
        i += 1;
        continue;
      }
      var idx = ln.indexOf(":");
      if (idx > 0 && ln[0] !== " " && ln[0] !== "\t") {
        var key = ln.slice(0, idx).trim();
        var rest = ln.slice(idx + 1).replace(/^[ \t]+|[ \t]+$/g, "");
        var contLines = [];
        var j = i + 1;
        while (j < lines.length) {
          var nxt = lines[j];
          if (nxt.trim() === "") {
            var k = j + 1;
            while (k < lines.length && lines[k].trim() === "") k += 1;
            if (k < lines.length && (lines[k][0] === " " || lines[k][0] === "\t")) {
              contLines.push("");
              j += 1;
              continue;
            }
            break;
          }
          if (nxt[0] === " " || nxt[0] === "\t") {
            contLines.push(nxt);
            j += 1;
          } else {
            break;
          }
        }
        var val = rest;
        if (/^[>|][+-]?$/.test(rest)) {
          var minIndent = Infinity;
          contLines.forEach(function (cl) {
            if (cl.trim()) {
              var sp = cl.match(/^[ \t]*/)[0].length;
              if (sp < minIndent) minIndent = sp;
            }
          });
          if (!isFinite(minIndent)) minIndent = 0;
          var stripped = contLines.map(function (cl) {
            return cl.trim() ? cl.slice(minIndent) : "";
          });
          if (rest[0] === "|") {
            val = stripped.join("\n").trim();
          } else {
            var paras = [];
            var cur = [];
            stripped.forEach(function (sl) {
              if (!sl.trim()) {
                if (cur.length) { paras.push(cur.join(" ")); cur = []; }
              } else {
                cur.push(sl.trim());
              }
            });
            if (cur.length) paras.push(cur.join(" "));
            val = paras.join("\n").trim();
          }
        } else if (contLines.length > 0) {
          var parts = rest ? [rest] : [];
          contLines.forEach(function (cl) {
            if (cl.trim()) parts.push(cl.trim());
          });
          val = unquoteScalar(parts.join(" ").trim());
        } else {
          val = unquoteScalar(val);
        }
        fm[key] = val;
        i = j;
      } else {
        i += 1;
      }
    }
    return fm;
  }

  function detectArchetype(files, explicit) {
    if (explicit) {
      for (var i = 0; i < ARCHETYPES.length; i++) if (ARCHETYPES[i].id === explicit) return explicit;
    }
    var has = function (k) { return Object.prototype.hasOwnProperty.call(files, k); };
    if (has("SKILL.md")) return "dsh-plugin";
    if (has("manifest.json")) {
      try {
        var mf = JSON.parse(files["manifest.json"]);
        if (isPlainObject(mf)) {
          if (Object.prototype.hasOwnProperty.call(mf, "dxt_version") || isPlainObject(mf.server)) {
            return "claude-desktop-mcpb";
          }
          if (Object.prototype.hasOwnProperty.call(mf, "minAppVersion")) return "obsidian-plugin";
          if (typeof mf.manifest_version === "number" || (Object.prototype.hasOwnProperty.call(mf, "manifest_version") && !isPlainObject(mf.server))) return "chrome-mv3";
        }
      } catch (e) { /* fallback */ }
      if (has("server.py") && !has("mcp.config.json") && !has("main.js")) return "claude-desktop-mcpb";
      if (!has("mcp.config.json") && !has("server.py")) {
        return has("main.js") ? "obsidian-plugin" : "chrome-mv3";
      }
    }
    if (has("mcp.config.json") || has("server.py")) return "mcp-plugin";
    if (has("openapi.json")) return "dify-coze-tool";
    if (has("package.json")) {
      try {
        var pkg = JSON.parse(files["package.json"]);
        if (isPlainObject(pkg) && Array.isArray(pkg.commands) && (has("src/index.tsx") || !(isPlainObject(pkg.engines) && pkg.engines.vscode))) {
          return "raycast-extension";
        }
      } catch (e) { /* fallback */ }
      if (has("src/index.tsx") && !has("extension.js")) return "raycast-extension";
      return "vscode-extension";
    }
    if (has("src/index.tsx")) return "raycast-extension";
    if (has("extension.js")) return "vscode-extension";
    return "dsh-plugin";
  }

  function resolveMeta(meta, slug) {
    var s = slug || "my-plugin";
    return { targetPath: meta.targetPath.replace(/<slug>/g, s), installHint: meta.installHint.replace(/<slug>/g, s) };
  }

  function inferSlug(files, opts) {
    if (opts && (opts.slug || opts.name)) {
      return slugify(opts.slug || opts.name);
    }
    if (files["SKILL.md"]) {
      var fm = parseFrontmatter(files["SKILL.md"]);
      if (fm && typeof fm.name === "string" && fm.name.trim()) return slugify(fm.name);
    }
    if (files["manifest.json"]) {
      try {
        var mf = JSON.parse(files["manifest.json"]);
        if (isPlainObject(mf)) {
          if (typeof mf.id === "string" && mf.id.trim()) return slugify(mf.id);
          if (typeof mf.name === "string" && mf.name.trim()) return slugify(mf.name);
        }
      } catch (e) { /* ignore */ }
    }
    if (files["package.json"]) {
      try {
        var pkg = JSON.parse(files["package.json"]);
        if (isPlainObject(pkg) && typeof pkg.name === "string" && pkg.name.trim()) return slugify(pkg.name);
      } catch (e) { /* ignore */ }
    }
    if (files["mcp.config.json"]) {
      try {
        var mcp = JSON.parse(files["mcp.config.json"]);
        if (isPlainObject(mcp) && isPlainObject(mcp.mcpServers)) {
          var keys = Object.keys(mcp.mcpServers);
          if (keys.length && keys[0].trim()) return slugify(keys[0]);
        }
      } catch (e) { /* ignore */ }
    }
    if (files["openapi.json"]) {
      try {
        var oa = JSON.parse(files["openapi.json"]);
        if (isPlainObject(oa) && isPlainObject(oa.info) && typeof oa.info.title === "string" && oa.info.title.trim()) {
          return slugify(oa.info.title);
        }
      } catch (e) { /* ignore */ }
    }
    return "my-plugin";
  }

  function buildStdioMcpServerPy(slug, toolName, goal) {
    return [
      "#!/usr/bin/env python3", '"""Zero-dependency JSON-RPC 2.0 stdio MCP server for ' + slug + '."""',
      "import json", "import sys", "",
      'TOOL_NAME = "' + toolName + '"', "",
      "def _err(mid, code: int, message: str) -> dict:",
      '    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}', "",
      "def handle(req):",
      "    if not isinstance(req, dict):",
      '        return _err(None, -32600, "Invalid Request: expected JSON object")',
      '    mid = req.get("id")',
      '    method = req.get("method", "")',
      "    if not isinstance(method, str) or not method:",
      '        return _err(mid, -32600, "Invalid Request: missing method")',
      '    params = req.get("params")',
      "    if params is None:",
      "        params = {}",
      "    if not isinstance(params, dict):",
      '        return _err(mid, -32600, "Invalid params: expected object")',
      '    if method == "initialize":',
      '        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "' + slug + '", "version": "0.1.0"}}}',
      '    if method == "tools/list":',
      '        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": [{"name": TOOL_NAME, "description": ' + JSON.stringify(goal) + ', "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}]}}',
      '    if method == "tools/call":',
      '        if params.get("name") != TOOL_NAME:',
      '            return _err(mid, -32602, f"Unknown tool: {params.get(\'name\')}")',
      '        args = params.get("arguments")',
      "        if args is None:",
      "            args = {}",
      "        if not isinstance(args, dict):",
      '            return _err(mid, -32602, "Invalid tool arguments: expected object")',
      '        q = str(args.get("query", ""))',
      '        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps({"tool": TOOL_NAME, "query": q}, ensure_ascii=False)}]}}',
      "    if mid is None:",
      "        return None",
      '    return _err(mid, -32601, f"Method not found: {method}")', "",
      "def main() -> None:",
      "    for stream in (sys.stdin, sys.stdout):",
      '        reconf = getattr(stream, "reconfigure", None)',
      "        if callable(reconf):",
      '            reconf(encoding="utf-8")',
      "    for raw in sys.stdin:",
      "        line = raw.strip()",
      "        if not line:",
      "            continue",
      "        try:",
      "            msg = json.loads(line)",
      "        except Exception as exc:",
      '            resp = _err(None, -32700, f"Parse error: {exc}")',
      "        else:",
      "            if not isinstance(msg, dict):",
      '                resp = _err(None, -32600, "Invalid Request: expected JSON object")',
      "            else:",
      "                try:",
      "                    resp = handle(msg)",
      "                except Exception as exc:",
      '                    resp = _err(msg.get("id"), -32603, f"Internal error: {exc}")',
      "        if resp is not None:",
      '            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\\n")',
      "            sys.stdout.flush()", "",
      'if __name__ == "__main__":', "    main()", ""
    ].join("\n");
  }

  function scaffold(opts) {
    var o = opts || {};
    var slug = slugify(o.name || "my-plugin");
    var title = String(o.name || slug).replace(/[\r\n]+/g, " ").trim() || slug;
    var archetype = detectArchetype({}, o.archetype || "dsh-plugin");
    var rawGoal = String(o.goal || "Zero-dependency plugin generated by reuse-before-build Studio.").replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim() || "Zero-dependency plugin generated by reuse-before-build Studio.";
    var goal = rawGoal.length > 500 ? (rawGoal.slice(0, 499) + "…") : rawGoal;
    var license = String(o.license || "MIT").replace(/[\r\n]+/g, " ").replace(/\s{2,}/g, " ").trim() || "MIT";
    var resolved = resolveMeta(getMeta(archetype), slug);
    var files = {};

    if (archetype === "dsh-plugin") {
      files["SKILL.md"] = "---\nname: " + slug + "\ndescription: " + yamlScalar(goal) + "\nlicense: " + yamlScalar(license) + "\n---\n\n# " + title + "\n\n" + goal + "\n\n## Usage\n```bash\npython scripts/main.py --input \"hello\"\n```\n";
      files["scripts/main.py"] = [
        "#!/usr/bin/env python3", '"""Zero-dependency entrypoint for ' + slug + '."""',
        "import argparse", "import json", "",
        "def run(text: str) -> dict:",
        '    return {"plugin": "' + slug + '", "ok": True, "input": text, "length": len(text)}', "",
        "def main() -> None:",
        '    parser = argparse.ArgumentParser(description=' + JSON.stringify(slug + " skill CLI") + ")",
        '    parser.add_argument("--input", default="ping", help="Input payload")',
        "    args = parser.parse_args()",
        "    print(json.dumps(run(args.input), ensure_ascii=False))", "",
        'if __name__ == "__main__":', "    main()", ""
      ].join("\n");
      files["tests/test_main.py"] = [
        "import pathlib", "import sys", "import unittest", "",
        'sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))',
        "from main import run", "",
        "class TestMain(unittest.TestCase):",
        "    def test_run(self):",
        '        res = run("demo")',
        '        self.assertTrue(res["ok"])',
        '        self.assertEqual(res["length"], 4)', "",
        'if __name__ == "__main__":', "    unittest.main()", ""
      ].join("\n");
    } else if (archetype === "mcp-plugin") {
      var toolName = slug.replace(/-/g, "_") + "_run";
      files["server.py"] = buildStdioMcpServerPy(slug, toolName, goal);
      var mcpCfg = {
        _comment: "占位说明：请将 mcpServers." + slug + ".args[0] 中的 /path/to/<slug>/server.py 替换为本机 server.py 的绝对路径后，再将 mcpServers 对象合并进客户端 MCP 配置。",
        mcpServers: {}
      };
      mcpCfg.mcpServers[slug] = { command: "python", args: ["/path/to/<slug>/server.py"], env: {} };
      files["mcp.config.json"] = JSON.stringify(mcpCfg, null, 2) + "\n";
    } else if (archetype === "vscode-extension") {
      files["package.json"] = JSON.stringify({
        name: slug, displayName: title, description: goal, version: "0.1.0",
        publisher: "rbb-studio", license: license,
        engines: { vscode: "^1.85.0" }, categories: ["Other"],
        activationEvents: ["onCommand:" + slug + ".run"], main: "./extension.js",
        contributes: { commands: [{ command: slug + ".run", title: title + ": Run" }] }
      }, null, 2) + "\n";
      files["extension.js"] = [
        'const vscode = require("vscode");', "",
        "function activate(context) {",
        '  const disposable = vscode.commands.registerCommand("' + slug + '.run", function () {',
        '    vscode.window.showInformationMessage(' + JSON.stringify(title + " ready") + ");",
        "  });", "  context.subscriptions.push(disposable);", "}", "",
        "function deactivate() {}", "",
        "module.exports = { activate: activate, deactivate: deactivate };", ""
      ].join("\n");
    } else if (archetype === "obsidian-plugin") {
      files["manifest.json"] = JSON.stringify({
        id: slug, name: title, version: "0.1.0", minAppVersion: "1.4.0",
        description: goal, author: "RBB Studio", isDesktopOnly: false
      }, null, 2) + "\n";
      files["main.js"] = [
        'const { Plugin, Notice } = require("obsidian");', "",
        "class GeneratedPlugin extends Plugin {",
        "  onload() {",
        '    this.addCommand({ id: "' + slug + '-run", name: ' + JSON.stringify("Run " + title) + ', callback: () => new Notice(' + JSON.stringify(title + " triggered") + ") });",
        "  }", "  onunload() {}", "}", "",
        "module.exports = GeneratedPlugin;", ""
      ].join("\n");
      files["styles.css"] = ".rbb-" + slug + "-badge { padding: 4px 8px; border-radius: 6px; font-size: 12px; }\n";
    } else if (archetype === "chrome-mv3") {
      var safeTitle = title
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
      files["manifest.json"] = JSON.stringify({
        manifest_version: 3, name: title, version: "0.1.0",
        description: goal.slice(0, 130), permissions: ["activeTab"],
        action: { default_popup: "popup.html", default_title: title }
      }, null, 2) + "\n";
      files["popup.html"] = [
        "<!doctype html>", '<html lang="zh-CN">', "<head>", '  <meta charset="utf-8">',
        "  <title>" + safeTitle + "</title>", "</head>",
        "<body>", "  <h3>" + safeTitle + "</h3>",
        '  <button id="run-btn" type="button">Execute</button>',
        '  <pre id="out">Ready</pre>',
        '  <script src="popup.js"></script>', "</body>", "</html>", ""
      ].join("\n");
      files["popup.js"] = [
        "(function () {", '  "use strict";',
        '  document.addEventListener("DOMContentLoaded", function () {',
        '    var btn = document.getElementById("run-btn");',
        '    var out = document.getElementById("out");',
        '    if (btn && out) btn.addEventListener("click", function () { out.textContent = "OK: " + new Date().toISOString(); });',
        "  });", "})();", ""
      ].join("\n");
    } else if (archetype === "raycast-extension") {
      files["package.json"] = JSON.stringify({
        $schema: "https://www.raycast.com/schemas/extension.json",
        name: slug,
        title: title,
        description: goal,
        author: "rbb-studio",
        license: license,
        icon: "command-icon.png",
        platforms: ["macOS", "Windows"],
        categories: ["Productivity"],
        scripts: {
          dev: "ray develop",
          build: "ray build -e dist",
          lint: "ray lint"
        },
        commands: [
          { name: "index", title: title, description: goal, mode: "view" }
        ],
        dependencies: { "@raycast/api": "^1.80.0" }
      }, null, 2) + "\n";
      files["src/index.tsx"] = [
        'import { Action, ActionPanel, Detail, List } from "@raycast/api";',
        'import { useState } from "react";',
        "",
        "interface CommandItem {",
        "  id: string;",
        "  title: string;",
        "  subtitle: string;",
        "}",
        "",
        "export default function Command() {",
        '  const [query, setQuery] = useState("");',
        "  const items: CommandItem[] = [",
        "    {",
        '      id: "primary",',
        "      title: " + JSON.stringify(title) + ",",
        "      subtitle: " + JSON.stringify(goal),
        "    }",
        "  ].filter((item) => !query || item.title.toLowerCase().includes(query.toLowerCase()));",
        "",
        "  return (",
        '    <List searchBarPlaceholder="Search commands..." onSearchTextChange={setQuery}>',
        "      {items.map((item) => (",
        "        <List.Item",
        "          key={item.id}",
        "          title={item.title}",
        "          subtitle={item.subtitle}",
        "          actions={",
        "            <ActionPanel>",
        "              <Action.Push",
        '                title="Open Details"',
        '                target={<Detail markdown={"# " + item.title + "\\n\\n" + item.subtitle} />}',
        "              />",
        '              <Action.CopyToClipboard title="Copy Title" content={item.title} />',
        "            </ActionPanel>",
        "          }",
        "        />",
        "      ))}",
        "    </List>",
        "  );",
        "}",
        ""
      ].join("\n");
    } else if (archetype === "claude-desktop-mcpb") {
      var mcpbToolName = slug.replace(/-/g, "_") + "_run";
      files["manifest.json"] = JSON.stringify({
        dxt_version: "0.1",
        name: slug,
        display_name: title,
        version: "0.1.0",
        description: goal,
        author: { name: "RBB Studio" },
        license: license,
        server: {
          type: "python",
          entry_point: "server.py",
          mcp_config: {
            command: "python",
            args: ["${__dirname}/server.py"]
          }
        },
        tools: [
          { name: mcpbToolName, description: goal }
        ]
      }, null, 2) + "\n";
      files["server.py"] = buildStdioMcpServerPy(slug, mcpbToolName, goal);
    } else {
      files["openapi.json"] = JSON.stringify({
        openapi: "3.0.3", info: { title: title, version: "0.1.0", description: goal },
        servers: [{ url: "https://api.example.com/v1", description: "占位域名（示例地址，非真实服务）：部署或导入前请替换为你的真实后端 API 根地址" }],
        paths: {
          "/run": {
            post: {
              operationId: slug.replace(/-/g, "_") + "_run", summary: goal,
              requestBody: { required: true, content: { "application/json": { schema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] } } } },
              responses: { "200": { description: "Success", content: { "application/json": { schema: { type: "object", properties: { result: { type: "string" } } } } } } }
            }
          }
        }
      }, null, 2) + "\n";
      files["tool-guide.md"] = "# " + title + " (Dify / Coze Tool Guide)\n\n1. **替换占位域名**：`openapi.json` 中 `servers[0].url` 的 `https://api.example.com/v1` 为占位域名（非真实接口），请先改为你的真实后端服务根地址。\n2. 复制修改后的 `openapi.json` 内容。\n3. 在 Dify「自定义工具」或 Coze「新建插件」导入 Schema。\n4. 在后端服务运行且网络可达后调用 `/run` 端点测试。\n";
    }

    var extraReadme = "";
    if (archetype === "raycast-extension") {
      extraReadme = "\n## 图标文件要求 (icon)\n- `package.json` 已声明 `icon: \"command-icon.png\"`（Raycast 会从扩展的 `assets/` 目录解析该图标文件）、`platforms` 与 `categories`。\n- 本脚手架不包含二进制图片；请在运行 `npm run dev` / `ray develop` 或打包发布前，将一张有效的 512×512 PNG 图标保存为 `assets/command-icon.png`（位于 `assets/` 目录内，不要放在扩展根目录），否则 Raycast 会报缺图标警告或商店校验失败。\n";
    } else if (archetype === "claude-desktop-mcpb") {
      extraReadme = "\n## .mcpb 打包说明（避免双层嵌套）\n- `.mcpb` 是 ZIP 格式的 MCP Bundle，要求 `manifest.json` 与 `server.py` 直接位于压缩包根目录（不能多套一层 `<slug>/` 文件夹）。\n- 使用本工作台「下载」按钮导出的 `<slug>.mcpb` 已按根目录平铺结构生成，可直接在 Claude Desktop 中安装。\n- 若你手动解压修改后想重新打包，请在包含 `manifest.json` 的目录中运行官方打包命令：`npx @anthropic-ai/mcpb pack . <slug>.mcpb`（或 `mcpb pack .`），不要压缩外层 `<slug>/` 文件夹。\n";
    } else if (archetype === "mcp-plugin") {
      extraReadme = "\n## 配置路径占位提醒\n- `mcp.config.json` 中 `args[0]` 的 `/path/to/<slug>/server.py` 是显式占位路径，`_comment` 字段也说明了这一点；合并到客户端配置前请务必替换为本机 `server.py` 的绝对路径（否则客户端会报找不到文件）。\n";
    } else if (archetype === "dify-coze-tool") {
      extraReadme = "\n## 占位服务地址提醒\n- `openapi.json` 的 `servers[0].url` 为 `https://api.example.com/v1`（**示例占位域名**，不会返回真实结果），导入平台前请先替换为你的真实 API 服务地址。\n";
    }
    files["README.md"] = "# " + title + "\n\n> Ecosystem: `" + archetype + "` · License: `" + license + "`\n\n" + goal + "\n\n## Install\n- Target: `" + resolved.targetPath + "`\n- Hint: " + resolved.installHint + "\n" + extraReadme;
    return { slug: slug, archetype: archetype, targetPath: resolved.targetPath, installHint: resolved.installHint, files: files };
  }

  function lint(filesInput, opts) {
    var files = normalizeFiles(filesInput);
    var strict = Boolean(opts && opts.strict);
    var archetype = detectArchetype(files, opts && opts.archetype);
    var issues = [];
    var parsedJson = {};
    var hasFile = function (rel) { return Object.prototype.hasOwnProperty.call(files, rel); };
    var hasParsed = function (rel) { return Object.prototype.hasOwnProperty.call(parsedJson, rel); };

    function add(code, severity, file, line, message, fixHint, autoFixable) {
      issues.push({
        code: code, severity: severity, host_scope: "plugin:" + archetype,
        file: file, line: line, message: message, fix_hint: fixHint,
        owner: "author", auto_fixable: Boolean(autoFixable)
      });
    }

    Object.keys(files).sort().forEach(function (rel) {
      if (/\.json$/i.test(rel)) {
        try { parsedJson[rel] = JSON.parse(files[rel]); }
        catch (e) { add("INVALID_JSON", "error", rel, 1, rel + " 不是合法 JSON：" + e.message, "修正 JSON 语法错误。", false); }
      }
      var lines = files[rel].replace(/\r\n/g, "\n").split("\n");
      for (var i = 0; i < lines.length; i++) {
        var ln = lines[i];
        if (/\.(js|jsx|ts|tsx|mjs|cjs|html|py)$/i.test(rel) && UNSAFE_EVAL_RE.test(ln)) {
          add("UNSAFE_EVAL", "error", rel, i + 1, "检测到不安全动态执行（eval / exec / new Function）", "改用安全解析或显式函数调用。", false);
        }
        if (SECRET_RE.test(ln)) {
          add("HARDCODED_SECRET", "error", rel, i + 1, "检测到疑似硬编码密钥或 Token", "移除明文密钥，改为环境变量或运行时配置。", false);
        }
        if (RISKY_SHELL_RE.test(ln)) {
          add("RISKY_SHELL_COMMAND", "error", rel, i + 1, "检测到高危 Shell 命令或 shell=True 调用", "使用参数数组并避免危险管道命令。", false);
        }
      }
    });

    if (archetype === "dsh-plugin") {
      var skill = files["SKILL.md"];
      if (!skill || !skill.trim()) {
        add("MISSING_SKILL_MD", "error", "SKILL.md", 1, "缺少 SKILL.md", "创建包含 YAML frontmatter 的 SKILL.md。", false);
      } else {
        var fm = parseFrontmatter(skill);
        if (!fm) {
          add("MISSING_SKILL_FRONTMATTER", "error", "SKILL.md", 1, "SKILL.md 缺少 YAML frontmatter", "在顶部添加 --- name/description ---。", false);
        } else {
          var fmName = typeof fm.name === "string" ? fm.name.trim() : "";
          var fmDesc = typeof fm.description === "string" ? fm.description.trim() : "";
          if (!fmName) {
            add("MISSING_SKILL_NAME", "error", "SKILL.md", 2, "SKILL.md frontmatter 缺少非空 name", "设置 kebab-case 格式的 name。", false);
          } else if (fmName.length > 64 || !NAME_RE.test(fmName)) {
            add("INVALID_SKILL_NAME", "error", "SKILL.md", 2, "SKILL.md name（" + fmName + "）必须为 <=64 字符 kebab-case", "改为小写字母、数字与单连字符。", false);
          }
          if (!fmDesc) {
            add("MISSING_SKILL_DESCRIPTION", "error", "SKILL.md", 3, "SKILL.md frontmatter 缺少非空 description", "补全 <=500 字符的 description 字段。", false);
          } else if (fmDesc.length > 1024) {
            add("DESCRIPTION_OVER_SPEC_LIMIT", "error", "SKILL.md", 3, "description 长度 " + fmDesc.length + " 超过 1024 字符硬上限", "压缩 description 至 500 字符以内。", false);
          } else if (fmDesc.length > 500) {
            add("DESCRIPTION_OVER_DSH_LIMIT", "warning", "SKILL.md", 3, "description 长度 " + fmDesc.length + " 超过 DSH 500 字符预算", "压缩 description 至 500 字符以内。", false);
          }
        }
      }
      if (!files["scripts/main.py"] || !files["scripts/main.py"].trim()) {
        add("MISSING_SCRIPT_ENTRY", "error", "scripts/main.py", 1, "缺少或空内容 scripts/main.py", "创建非空 Python 入口脚本 scripts/main.py。", false);
      }
    } else if (archetype === "mcp-plugin") {
      if (!hasFile("mcp.config.json")) {
        add("MISSING_MCP_CONFIG", "error", "mcp.config.json", 1, "缺少 mcp.config.json", "创建包含 mcpServers 的配置。", false);
      } else if (hasParsed("mcp.config.json")) {
        var mcp = parsedJson["mcp.config.json"];
        var srvKeys = isPlainObject(mcp) && isPlainObject(mcp.mcpServers) ? Object.keys(mcp.mcpServers) : [];
        if (!srvKeys.length) {
          add("INVALID_MCP_CONFIG", "error", "mcp.config.json", 1, "mcp.config.json 必须为包含非空 mcpServers 对象的 JSON", "添加 mcpServers.<name> 启动配置对象。", false);
        } else {
          srvKeys.forEach(function (k) {
            var entry = mcp.mcpServers[k];
            if (!isPlainObject(entry) || typeof entry.command !== "string" || !entry.command.trim()) {
              add("INVALID_MCP_SERVER_ENTRY", "error", "mcp.config.json", 1, "mcpServers." + k + " 缺少非空 command 字段", "为每个 MCP 服务条目设置 command 字符串。", false);
            }
          });
        }
      }
      if (!files["server.py"] || !files["server.py"].trim()) {
        add("MISSING_MCP_SERVER", "error", "server.py", 1, "缺少或空内容 server.py", "创建非空 JSON-RPC 2.0 stdio server.py。", false);
      }
    } else if (archetype === "vscode-extension") {
      var vscodeEntry = "extension.js";
      if (!hasFile("package.json")) {
        add("MISSING_PACKAGE_JSON", "error", "package.json", 1, "缺少 package.json", "创建 VS Code 扩展清单 package.json。", false);
      } else if (hasParsed("package.json")) {
        var pkg = parsedJson["package.json"];
        if (!isPlainObject(pkg)) {
          add("INVALID_PACKAGE_JSON", "error", "package.json", 1, "package.json 根节点必须为 JSON 对象", "修正 package.json 为合法对象。", false);
        } else {
          if (typeof pkg.name !== "string" || !pkg.name.trim()) {
            add("MISSING_PACKAGE_NAME", "error", "package.json", 1, "package.json 缺少非空 name", "添加扩展 name 字段。", false);
          }
          if (typeof pkg.version !== "string" || !pkg.version.trim()) {
            add("MISSING_PACKAGE_VERSION", "error", "package.json", 1, "package.json 缺少非空 version", "添加语义化 version 字段。", false);
          }
          if (!isPlainObject(pkg.engines) || typeof pkg.engines.vscode !== "string" || !pkg.engines.vscode.trim()) {
            add("MISSING_VSCODE_ENGINE", "error", "package.json", 1, "package.json 缺少 engines.vscode", "添加 engines.vscode 版本约束。", false);
          }
          if (typeof pkg.main === "string" && pkg.main.trim()) {
            var cleanMain = sanitizeRelPath(pkg.main.trim().replace(/^\.\//, ""));
            if (cleanMain) vscodeEntry = cleanMain;
          }
        }
      }
      if (!files[vscodeEntry] || !files[vscodeEntry].trim()) {
        add("MISSING_EXTENSION_JS", "error", vscodeEntry, 1, "缺少或空内容 " + vscodeEntry, "创建导出 activate/deactivate 的入口脚本 " + vscodeEntry + "。", false);
      }
    } else if (archetype === "obsidian-plugin") {
      if (!hasFile("manifest.json")) {
        add("MISSING_OBSIDIAN_MANIFEST", "error", "manifest.json", 1, "缺少 manifest.json", "创建 Obsidian 插件清单。", false);
      } else if (hasParsed("manifest.json")) {
        var obs = parsedJson["manifest.json"];
        if (!isPlainObject(obs)) {
          add("INVALID_OBSIDIAN_MANIFEST", "error", "manifest.json", 1, "manifest.json 根节点必须为 JSON 对象", "修正 manifest.json 为合法对象。", false);
        } else {
          if (typeof obs.id !== "string" || !obs.id.trim()) {
            add("MISSING_OBSIDIAN_ID", "error", "manifest.json", 1, "manifest.json 缺少 id", "添加非空 id 字段。", false);
          }
          if (typeof obs.name !== "string" || !obs.name.trim()) {
            add("MISSING_OBSIDIAN_NAME", "error", "manifest.json", 1, "manifest.json 缺少 name", "添加非空 name 字段。", false);
          }
          if (typeof obs.version !== "string" || !obs.version.trim()) {
            add("MISSING_OBSIDIAN_VERSION", "error", "manifest.json", 1, "manifest.json 缺少 version", "添加非空 version 字段。", false);
          }
          if (typeof obs.minAppVersion !== "string" || !obs.minAppVersion.trim()) {
            add("MISSING_MIN_APP_VERSION", "error", "manifest.json", 1, "manifest.json 缺少 minAppVersion", "添加 minAppVersion 字段。", false);
          }
        }
      }
      if (!files["main.js"] || !files["main.js"].trim()) {
        add("MISSING_OBSIDIAN_MAIN", "error", "main.js", 1, "缺少或空内容 main.js", "创建导出 Plugin 子类的 main.js。", false);
      }
    } else if (archetype === "chrome-mv3") {
      if (!hasFile("manifest.json")) {
        add("MISSING_MV3_MANIFEST", "error", "manifest.json", 1, "缺少 manifest.json", "创建 manifest_version: 3 的清单。", false);
      } else if (hasParsed("manifest.json")) {
        var mv3 = parsedJson["manifest.json"];
        if (!isPlainObject(mv3)) {
          add("INVALID_MV3_MANIFEST", "error", "manifest.json", 1, "manifest.json 根节点必须为 JSON 对象", "修正 manifest.json 为合法对象。", false);
        } else {
          if (mv3.manifest_version !== 3) add("INVALID_MANIFEST_VERSION", "error", "manifest.json", 1, "manifest_version 必须为 3", "设置 manifest_version: 3。", true);
          if (typeof mv3.name !== "string" || !mv3.name.trim()) add("MISSING_MV3_NAME", "error", "manifest.json", 1, "manifest.json 缺少 name", "添加非空 name 字段。", false);
          if (typeof mv3.version !== "string" || !mv3.version.trim()) add("MISSING_MV3_VERSION", "error", "manifest.json", 1, "manifest.json 缺少 version", "添加非空 version 字段。", false);
          if (Array.isArray(mv3.host_permissions)) {
            var overbroad = mv3.host_permissions.some(function (hp) {
              return hp === "<all_urls>" || hp === "*://*/*" || hp === "https://*/*" || hp === "http://*/*";
            });
            if (overbroad) {
              add("OVERBROAD_HOST_PERMISSION", "warning", "manifest.json", 1, "检测到过宽主机权限（<all_urls> / *://*/* / https://*/*）", "收窄权限至具体域名或使用 activeTab。", false);
            }
          }
          if (isPlainObject(mv3.action) && typeof mv3.action.default_popup === "string" && mv3.action.default_popup.trim()) {
            var popupPath = sanitizeRelPath(mv3.action.default_popup.trim().replace(/^\.\//, ""));
            if (!popupPath || !files[popupPath] || !files[popupPath].trim()) {
              add("MISSING_MV3_POPUP", "error", popupPath || "manifest.json", 1, "action.default_popup 指向的弹窗文件不存在或为空：" + mv3.action.default_popup, "补全对应 HTML 文件或修正 action.default_popup 路径。", false);
            }
          }
        }
      }
      Object.keys(files).sort().forEach(function (htmlRel) {
        if (!/\.html?$/i.test(htmlRel)) return;
        var htmlLines = files[htmlRel].replace(/\r\n/g, "\n").split("\n");
        for (var pi = 0; pi < htmlLines.length; pi++) {
          if (/<script\b(?![^>]*\s+src\s*=)[^>]*>/i.test(htmlLines[pi])) {
            add("INLINE_SCRIPT_CSP", "warning", htmlRel, pi + 1, "检测到内联 <script>（Chrome MV3 默认 CSP 禁止）", "将脚本移至外部 JS 文件并通过 <script src=\"...\"></script> 引入。", false);
          }
        }
      });
    } else if (archetype === "dify-coze-tool") {
      if (!hasFile("openapi.json")) {
        add("MISSING_OPENAPI_JSON", "error", "openapi.json", 1, "缺少 openapi.json", "创建 OpenAPI 3.x 规范文件。", false);
      } else if (hasParsed("openapi.json")) {
        var oa = parsedJson["openapi.json"];
        if (!isPlainObject(oa)) {
          add("INVALID_OPENAPI_JSON", "error", "openapi.json", 1, "openapi.json 根节点必须为 JSON 对象", "修正 openapi.json 为合法对象。", false);
        } else {
          if (typeof oa.openapi !== "string" || oa.openapi.indexOf("3.") !== 0) add("INVALID_OPENAPI_VERSION", "error", "openapi.json", 1, "openapi 版本必须以 3. 开头", "设置 openapi: 3.0.3。", false);
          if (!isPlainObject(oa.info) || typeof oa.info.title !== "string" || !oa.info.title.trim() || typeof oa.info.version !== "string" || !oa.info.version.trim()) {
            add("INVALID_OPENAPI_INFO", "error", "openapi.json", 1, "openapi.json 缺少 info.title 或 info.version", "补全 info.title 与 info.version 字段。", false);
          }
          if (!isPlainObject(oa.paths) || !Object.keys(oa.paths).length) add("MISSING_OPENAPI_PATHS", "error", "openapi.json", 1, "openapi.json 缺少非空 paths 对象", "在 paths 下至少定义一个端点。", false);
        }
      }
    } else if (archetype === "raycast-extension") {
      var rayCmdNames = [];
      if (!hasFile("package.json")) {
        add("MISSING_PACKAGE_JSON", "error", "package.json", 1, "缺少 package.json", "创建 Raycast 扩展清单 package.json。", false);
      } else if (hasParsed("package.json")) {
        var rayPkg = parsedJson["package.json"];
        if (!isPlainObject(rayPkg)) {
          add("INVALID_PACKAGE_JSON", "error", "package.json", 1, "package.json 根节点必须为 JSON 对象", "修正 package.json 为合法对象。", false);
        } else {
          if (typeof rayPkg.name !== "string" || !rayPkg.name.trim()) {
            add("MISSING_PACKAGE_NAME", "error", "package.json", 1, "package.json 缺少非空 name", "添加扩展 name 字段。", false);
          }
          if (typeof rayPkg.title !== "string" || !rayPkg.title.trim()) {
            add("MISSING_RAYCAST_TITLE", "error", "package.json", 1, "package.json 缺少非空 title", "添加 Raycast 扩展 title 字段。", false);
          }
          if (!Array.isArray(rayPkg.commands) || !rayPkg.commands.length) {
            add("MISSING_RAYCAST_COMMANDS", "error", "package.json", 1, "package.json 缺少非空 commands 数组", "至少添加一个 Raycast command 声明。", false);
          } else {
            rayPkg.commands.forEach(function (cmd, idx) {
              if (!isPlainObject(cmd) || typeof cmd.name !== "string" || !cmd.name.trim() || typeof cmd.title !== "string" || !cmd.title.trim() || ["view", "no-view", "menu-bar"].indexOf(cmd.mode) === -1) {
                add("INVALID_RAYCAST_COMMAND", "error", "package.json", 1, "commands[" + idx + "] 必须包含合法 name、title 与 mode（view/no-view/menu-bar）", "补全每条 Raycast command 的 name、title、mode 字段。", false);
              } else {
                var cleanCmd = sanitizeRelPath(cmd.name.trim());
                if (cleanCmd && cleanCmd.indexOf("/") === -1) rayCmdNames.push(cleanCmd);
              }
            });
          }
        }
      }
      if (rayCmdNames.length) {
        rayCmdNames.forEach(function (cname) {
          var tsx = "src/" + cname + ".tsx";
          var ts = "src/" + cname + ".ts";
          if ((!files[tsx] || !files[tsx].trim()) && (!files[ts] || !files[ts].trim())) {
            add("MISSING_RAYCAST_ENTRY", "error", tsx, 1, "缺少或空内容命令入口 " + tsx + "（或 " + ts + "）", "为 command `" + cname + "` 创建非空源码入口文件。", false);
          }
        });
      } else if (!files["src/index.tsx"] || !files["src/index.tsx"].trim()) {
        add("MISSING_RAYCAST_ENTRY", "error", "src/index.tsx", 1, "缺少或空内容 src/index.tsx", "创建导出 Raycast React 组件的 src/index.tsx。", false);
      }
    } else if (archetype === "claude-desktop-mcpb") {
      var mcpbEntry = "server.py";
      if (!hasFile("manifest.json")) {
        add("MISSING_MCPB_MANIFEST", "error", "manifest.json", 1, "缺少 manifest.json", "创建 MCP Bundle (.mcpb / DXT) 清单 manifest.json。", false);
      } else if (hasParsed("manifest.json")) {
        var mcpb = parsedJson["manifest.json"];
        if (!isPlainObject(mcpb)) {
          add("INVALID_MCPB_MANIFEST", "error", "manifest.json", 1, "manifest.json 根节点必须为 JSON 对象", "修正 manifest.json 为合法对象。", false);
        } else {
          var hasDxtVer = typeof mcpb.dxt_version === "string" && Boolean(mcpb.dxt_version.trim());
          var hasManifestVer = typeof mcpb.manifest_version === "string" && Boolean(mcpb.manifest_version.trim());
          if (!hasDxtVer && !hasManifestVer) {
            add("MISSING_MCPB_DXT_VERSION", "error", "manifest.json", 1, "manifest.json 缺少非空 dxt_version 或字符串型 manifest_version", "设置 dxt_version: \"0.1\" 或 manifest_version: \"0.3\"。", false);
          }
          if (typeof mcpb.name !== "string" || !mcpb.name.trim()) {
            add("MISSING_MCPB_NAME", "error", "manifest.json", 1, "manifest.json 缺少非空 name", "添加扩展 name 字段。", false);
          }
          if (typeof mcpb.version !== "string" || !mcpb.version.trim()) {
            add("MISSING_MCPB_VERSION", "error", "manifest.json", 1, "manifest.json 缺少非空 version", "添加语义化 version 字段。", false);
          }
          if (!isPlainObject(mcpb.server)) {
            add("MISSING_MCPB_SERVER", "error", "manifest.json", 1, "manifest.json 缺少 server 对象", "添加 server 配置对象（含 type、entry_point 与 mcp_config）。", false);
          } else {
            if (typeof mcpb.server.type !== "string" || !mcpb.server.type.trim()) {
              add("INVALID_MCPB_SERVER", "error", "manifest.json", 1, "manifest.json server 缺少非空 type", "设置 server.type（例如 python / node）。", false);
            }
            if (typeof mcpb.server.entry_point !== "string" || !mcpb.server.entry_point.trim()) {
              add("INVALID_MCPB_SERVER", "error", "manifest.json", 1, "manifest.json server 缺少非空 entry_point", "设置 server.entry_point（例如 server.py）。", false);
            } else {
              var cleanEntry = sanitizeRelPath(mcpb.server.entry_point.trim().replace(/^\.\//, ""));
              if (cleanEntry) mcpbEntry = cleanEntry;
            }
            if (!isPlainObject(mcpb.server.mcp_config) || typeof mcpb.server.mcp_config.command !== "string" || !mcpb.server.mcp_config.command.trim()) {
              add("INVALID_MCPB_SERVER", "error", "manifest.json", 1, "manifest.json server 缺少合法 mcp_config.command", "在 server.mcp_config 中设置非空 command 字段。", false);
            }
          }
        }
      }
      if (!files[mcpbEntry] || !files[mcpbEntry].trim()) {
        add("MISSING_MCPB_SERVER_PY", "error", mcpbEntry, 1, "缺少或空内容入口文件 " + mcpbEntry, "创建非空 MCP 服务端入口文件 " + mcpbEntry + "。", false);
      }
    }

    var errs = issues.filter(function (i) { return i.severity === "error"; }).length;
    var warns = issues.filter(function (i) { return i.severity === "warning"; }).length;
    var ok = strict ? (errs === 0 && warns === 0) : (errs === 0);
    var brief = !issues.length
      ? "No plugin issues found."
      : issues.map(function (i) { return "- [" + i.severity.toUpperCase() + " " + i.code + "] " + i.file + ":" + i.line + " " + i.message + " -> " + i.fix_hint; }).join("\n");

    return { ok: ok, strict: strict, archetype: archetype, error_count: errs, warning_count: warns, issues: issues, ai_fix_brief: brief };
  }

  function autoFix(filesInput, opts) {
    var files = normalizeFiles(filesInput);
    var archetype = detectArchetype(files, opts && opts.archetype);
    var actions = [];
    Object.keys(files).sort().forEach(function (rel) {
      var orig = stripBom(files[rel]);
      var hasCr = orig.indexOf("\r") !== -1;
      var norm = orig.replace(/\r\n/g, "\n").replace(/\r/g, "\n")
        .split("\n").map(function (l) { return l.replace(/[ \t]+$/, ""); }).join("\n").replace(/\n+$/, "") + "\n";
      if (norm !== orig) {
        files[rel] = norm;
        if (hasCr) actions.push("规范 " + rel + " 为 LF 换行");
      } else {
        files[rel] = orig;
      }
      if (/\.json$/i.test(rel)) {
        try {
          var parsed = JSON.parse(files[rel]);
          if (rel === "manifest.json" && archetype === "chrome-mv3" && isPlainObject(parsed) && parsed.manifest_version !== 3) {
            parsed.manifest_version = 3;
            actions.push("修复 manifest.json manifest_version 为 3");
          }
          var pretty = JSON.stringify(parsed, null, 2) + "\n";
          if (pretty !== files[rel]) { files[rel] = pretty; actions.push("格式化 " + rel + " 为 2 空格缩进 JSON"); }
        } catch (e) { /* keep invalid JSON as-is */ }
      }
    });
    return { files: files, actions: actions };
  }

  function runSandbox(filesInput, opts) {
    var files = normalizeFiles(filesInput);
    var strict = Boolean(opts && opts.strict);
    var rep = lint(files, { archetype: opts && opts.archetype, strict: strict });
    var meta = getMeta(rep.archetype);
    var resolved = resolveMeta(meta, inferSlug(files, opts));
    var keys = Object.keys(files).sort();
    var totalBytes = 0;
    var bundleSha = sha256(keys.map(function (k) { totalBytes += utf8Len(files[k]); return k + "\0" + files[k]; }).join("\n"));
    var manifestFails = rep.issues.filter(function (i) { return i.severity === "error" && (i.code === "INVALID_JSON" || i.code.indexOf("MISSING_") === 0 || i.code.indexOf("INVALID_") === 0); });
    var secFails = rep.issues.filter(function (i) { return i.code === "HARDCODED_SECRET" || i.code === "UNSAFE_EVAL" || i.code === "RISKY_SHELL_COMMAND"; });

    var steps = [
      { step: 1, id: "env_check", label: "生态运行时与零依赖检查", status: "pass", owner: "env", detail: meta.label + " (" + meta.badge + ") · Zero-dep sandbox" },
      { step: 2, id: "manifest_check", label: "清单解析与关键入口检查", status: manifestFails.length ? "fail" : "pass", owner: "author", detail: manifestFails.length ? ("发现 " + manifestFails.length + " 项清单或结构错误") : ("共 " + keys.length + " 个文件，清单与入口完备") },
      { step: 3, id: "ecosystem_lint", label: "生态规范与严格门禁", status: rep.ok ? "pass" : "fail", owner: "author", detail: rep.error_count + " error(s), " + rep.warning_count + " warning(s)" },
      { step: 4, id: "security_scan", label: "安全扫描（密钥 / eval / 高危命令）", status: secFails.length ? "fail" : "pass", owner: "author", detail: secFails.length ? ("拦截 " + secFails.length + " 项安全违规") : "零安全风险" },
      { step: 5, id: "install_plan", label: "安装路径与部署指引核验", status: keys.length ? "pass" : "fail", owner: "env", detail: resolved.targetPath + " · " + resolved.installHint },
      { step: 6, id: "bundle_integrity", label: "交付包完整性摘要校验", status: keys.length && totalBytes > 0 ? "pass" : "fail", owner: "author", detail: keys.length + " files, " + totalBytes + " bytes · sha256=" + (bundleSha ? bundleSha.slice(0, 12) + "…" : "n/a") }
    ];

    var failed = steps.filter(function (s) { return s.status === "fail"; });
    return {
      ok: failed.length === 0, strict: strict, archetype: rep.archetype,
      targetPath: resolved.targetPath, installHint: resolved.installHint,
      steps: steps, failed_count: failed.length, bundle_sha256: bundleSha,
      check_report: rep, ai_fix_brief: rep.ai_fix_brief
    };
  }

  function buildZipFiles(slug, filesInput) {
    var s = slugify(slug || "my-plugin");
    var files = normalizeFiles(filesInput);
    var arch = detectArchetype(files);
    var out = {};
    Object.keys(files).forEach(function (rel) {
      // .mcpb bundles require manifest.json at archive root (no extra <slug>/ nesting).
      var targetRel = arch === "claude-desktop-mcpb" ? rel : (s + "/" + rel);
      var zipPath = sanitizeRelPath(targetRel);
      if (!zipPath) return;
      out[zipPath] = files[rel];
    });
    return out;
  }

  root.RBBPluginWorkbench = {
    id: "plugin",
    label: "插件工作台",
    ARCHETYPES: ARCHETYPES,
    scaffold: scaffold,
    lint: lint,
    autoFix: autoFix,
    runSandbox: runSandbox,
    buildZipFiles: buildZipFiles
  };
})(typeof window !== "undefined" ? window : globalThis);
