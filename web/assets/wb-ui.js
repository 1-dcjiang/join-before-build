/* Original zero-dependency browser Frontend UI Workbench engine for reuse-before-build Studio.
 * Exports window.RBBUIWorkbench:
 *   - ARCHETYPES: single-file-app, dashboard-widget, web-component, chrome-sidepanel, form-workflow
 *   - scaffold(opts): interactive multi-file zero-CDN UI project generator
 *   - buildPreviewHtml(filesMap): inlines CSS/JS for <iframe sandbox="allow-scripts"> or standalone download
 *   - lint(filesMap, opts): zero-CDN, HTML meta hygiene, security (eval/secrets), MV3 manifest checks
 *   - autoFix(filesMap): deterministic LF + charset/viewport/title injection
 *   - runSandbox(filesMap, opts): 6-step browser dry-run verification pipeline
 *   - buildZipFiles(slug, filesMap): ZIP-ready project + standalone-preview.html
 */
(function (root) {
  "use strict";

  var Core = root.RBBStudioCore || null;

  var EXTERNAL_CDN_RE = /(<(?:script|img|iframe)\b[^>]*[\s"'/]src\s*=\s*["']?\s*(?:https?:)?\/\/|<link\b[^>]*[\s"'/]href\s*=\s*["']?\s*(?:https?:)?\/\/|@import\s+(?:url\s*\(\s*)?["']?\s*(?:https?:)?\/\/|\burl\s*\(\s*["']?\s*(?:https?:)?\/\/|\bimport\b\s*(?:\(\s*["'`]|["'`]|[A-Za-z0-9_$*,\s{}]+\bfrom\s*["'`])\s*(?:https?:)?\/\/)/gi;
  var UNSAFE_EVAL_RE = /(\beval\s*\(|\bFunction\s*\(|\bdocument\.write(?:ln)?\s*\(|\bset(?:Timeout|Interval)\s*\(\s*["'`])/;
  var SECRET_TOKEN_RE = /(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:^|[^A-Za-z0-9_-])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:(?:proj|svcacct|ant(?:-api\d+)?|live|test)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{20,})|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})(?![A-Za-z0-9_-]))/;
  var SECRET_ASSIGN_RE = /\b(?:api[_-]?key|secret|token|password)\s*[:=]\s*['"][A-Za-z0-9._-]{12,}['"]/i;

  var ARCHETYPES = [
    {
      id: "single-file-app",
      label: "单文件微应用",
      badge: "HTML + CSS + JS",
      summary: "零构建、双击浏览器即开的交互式单页工具（含状态持久化与实时过滤）。"
    },
    {
      id: "dashboard-widget",
      label: "数据看板组件",
      badge: "KPI + 趋势柱图",
      summary: "零第三方图表库的响应式指标卡片与纯 CSS/SVG 可视化面板。"
    },
    {
      id: "web-component",
      label: "原生 Web Component",
      badge: "Shadow DOM",
      summary: "标准 Custom Element 封装，不依赖任何框架，可嵌入任意网页。"
    },
    {
      id: "chrome-sidepanel",
      label: "浏览器侧边栏面板",
      badge: "MV3 Side Panel",
      summary: "含 manifest.json 的 Chrome / Edge MV3 侧边栏 AI 助手界面。"
    },
    {
      id: "form-workflow",
      label: "AI 交互表单流",
      badge: "分步表单 + JSON 导出",
      summary: "结构化参数采集、实时校验与 JSON / Markdown 一键导出工作流。"
    }
  ];

  function slugify(raw) {
    if (Core && typeof Core.slugify === "function") return Core.slugify(raw, "my-ui-app");
    return String(raw || "").trim().toLowerCase()
      .replace(/[^a-z0-9-]+/g, "-").replace(/-{2,}/g, "-").replace(/^-|-$/g, "") || "my-ui-app";
  }

  function utf8Len(str) {
    var s = String(str || "");
    if (Core && typeof Core.utf8Bytes === "function") return Core.utf8Bytes(s).length;
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(s).length;
    var n = 0;
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 0x80) n += 1;
      else if (c < 0x800) n += 2;
      else if (c >= 0xD800 && c <= 0xDBFF && i + 1 < s.length) {
        var c2 = s.charCodeAt(i + 1);
        if (c2 >= 0xDC00 && c2 <= 0xDFFF) { n += 4; i += 1; } else { n += 3; }
      } else n += 3;
    }
    return n;
  }

  function sha256(str) {
    return Core && typeof Core.sha256Hex === "function" ? Core.sha256Hex(str) : "";
  }

  function escHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function normalizeFiles(input) {
    var out = {};
    var src = input || {};
    Object.keys(src).forEach(function (k) {
      out[k.replace(/\\/g, "/")] = String(src[k] == null ? "" : src[k]);
    });
    return out;
  }

  function baseCss() {
    return [
      ":root { --bg: #0f172a; --card: #1e293b; --line: #334155; --ink: #f8fafc; --muted: #94a3b8; --accent: #38bdf8; --ok: #34d399; }",
      "* { box-sizing: border-box; }",
      "body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--ink); padding: 20px; }",
      ".shell { max-width: 780px; margin: 0 auto; background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 20px; }",
      "h1 { margin: 0 0 6px; font-size: 20px; }",
      ".sub { margin: 0 0 16px; color: var(--muted); font-size: 13px; }",
      ".row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }",
      "input, textarea, select { background: #0b1220; color: var(--ink); border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font: inherit; flex: 1; }",
      "button { background: var(--accent); color: #082f49; border: 0; border-radius: 8px; padding: 8px 14px; font-weight: 600; cursor: pointer; }",
      "button:hover { filter: brightness(1.08); }",
      ".grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }",
      ".kpi { background: #0b1220; border: 1px solid var(--line); border-radius: 10px; padding: 12px; }",
      ".kpi .k { font-size: 12px; color: var(--muted); } .kpi .v { font-size: 22px; font-weight: 700; color: var(--ok); margin-top: 4px; }",
      ".list { display: flex; flex-direction: column; gap: 8px; }",
      ".item { display: flex; justify-content: space-between; align-items: center; background: #0b1220; border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; font-size: 13px; }",
      ".bar-row { display: flex; align-items: center; gap: 8px; font-size: 12px; }",
      ".bar-track { flex: 1; height: 10px; background: #0b1220; border-radius: 99px; overflow: hidden; }",
      ".bar-fill { height: 100%; background: var(--accent); }",
      "pre { background: #0b1220; border: 1px solid var(--line); border-radius: 8px; padding: 12px; overflow: auto; font-size: 12px; color: #cbd5e1; }",
      ""
    ].join("\n");
  }

  function scaffold(opts) {
    var o = opts || {};
    var slug = slugify(o.name || "my-ui-app");
    var title = String(o.name || slug).trim() || slug;
    var archetype = o.archetype || "single-file-app";
    var goal = String(o.goal || "Interactive zero-dependency frontend UI built with reuse-before-build Studio.").trim();

    var bodyHtml = "";
    var appJs = "";
    var files = {};

    if (archetype === "dashboard-widget") {
      bodyHtml = [
        '  <main class="shell">',
        "    <h1>" + escHtml(title) + "</h1>",
        '    <p class="sub">' + escHtml(goal) + "</p>",
        '    <div class="row"><button id="refresh-btn" type="button">刷新模拟指标</button></div>',
        '    <section class="grid" id="kpi-grid"></section>',
        '    <section class="list" id="bar-list"></section>',
        "  </main>"
      ].join("\n");
      appJs = [
        "(function () {",
        '  "use strict";',
        '  var metrics = [{ label: "命中复用率", val: 84 }, { label: "校验通过率", val: 96 }, { label: "平均耗时(ms)", val: 42 }];',
        "  function render() {",
        '    var grid = document.getElementById("kpi-grid");',
        '    var bars = document.getElementById("bar-list");',
        "    grid.innerHTML = metrics.map(function (m) {",
        '      return "<div class=\\"kpi\\"><div class=\\"k\\">" + m.label + "</div><div class=\\"v\\">" + m.val + "</div></div>";',
        '    }).join("");',
        "    bars.innerHTML = metrics.map(function (m) {",
        "      var w = Math.min(100, Math.max(8, m.val));",
        '      return "<div class=\\"bar-row\\"><span>" + m.label + "</span><div class=\\"bar-track\\"><div class=\\"bar-fill\\" style=\\"width:" + w + "%\\"></div></div><span>" + m.val + "</span></div>";',
        '    }).join("");',
        "  }",
        '  document.getElementById("refresh-btn").addEventListener("click", function () {',
        "    metrics = metrics.map(function (m, i) { return { label: m.label, val: Math.max(12, Math.min(100, m.val + ((i % 2 ? 7 : -5)))) }; });",
        "    render();",
        "  });",
        "  render();",
        "})();",
        ""
      ].join("\n");
    } else if (archetype === "web-component") {
      var tag = (!/^[a-z]/.test(slug) || slug.indexOf("-") === -1) ? ("rbb-" + slug) : slug;
      bodyHtml = [
        '  <main class="shell">',
        "    <h1>" + escHtml(title) + "</h1>",
        '    <p class="sub">' + escHtml(goal) + "</p>",
        "    <" + tag + ' heading="' + escHtml(title) + '"></' + tag + ">",
        "  </main>"
      ].join("\n");
      appJs = [
        "(function () {",
        '  "use strict";',
        "  class StudioCard extends HTMLElement {",
        "    connectedCallback() {",
        "      var count = 0;",
        '      var root = this.attachShadow({ mode: "open" });',
        '      var title = this.getAttribute("heading") || "Web Component";',
        '      root.innerHTML = "<style>.box{padding:14px;border:1px solid #334155;border-radius:10px;background:#0b1220;color:#f8fafc;display:flex;justify-content:space-between;align-items:center}button{background:#38bdf8;color:#082f49;border:0;border-radius:8px;padding:6px 12px;font-weight:600;cursor:pointer}</style>" +',
        '        "<div class=\\"box\\"><span><span id=\\"t\\"></span> · clicks: <strong id=\\"c\\">0</strong></span><button id=\\"b\\" type=\\"button\\">+1</button></div>";',
        '      root.getElementById("t").textContent = title;',
        '      root.getElementById("b").addEventListener("click", function () {',
        '        count += 1; root.getElementById("c").textContent = String(count);',
        "      });",
        "    }",
        "  }",
        '  if (!customElements.get("' + tag + '")) customElements.define("' + tag + '", StudioCard);',
        "})();",
        ""
      ].join("\n");
    } else if (archetype === "form-workflow") {
      bodyHtml = [
        '  <main class="shell">',
        "    <h1>" + escHtml(title) + "</h1>",
        '    <p class="sub">' + escHtml(goal) + "</p>",
        '    <form id="wf-form">',
        '      <div class="row"><input id="f-task" placeholder="输入目标任务…" required><select id="f-mode"><option value="fast">快速模式</option><option value="strict">严格审计模式</option></select></div>',
        '      <div class="row"><textarea id="f-notes" rows="3" placeholder="补充约束条件…"></textarea></div>',
        '      <div class="row"><button type="submit">生成结构化 JSON</button></div>',
        "    </form>",
        '    <pre id="wf-out">{}</pre>',
        "  </main>"
      ].join("\n");
      appJs = [
        "(function () {",
        '  "use strict";',
        '  document.getElementById("wf-form").addEventListener("submit", function (e) {',
        "    e.preventDefault();",
        "    var payload = {",
        '      task: document.getElementById("f-task").value.trim(),',
        '      mode: document.getElementById("f-mode").value,',
        '      notes: document.getElementById("f-notes").value.trim(),',
        "      generated_at: new Date().toISOString()",
        "    };",
        '    document.getElementById("wf-out").textContent = JSON.stringify(payload, null, 2);',
        "  });",
        "})();",
        ""
      ].join("\n");
    } else if (archetype === "single-file-app") {
      var storageKey = "rbb_ui_items_" + slug;
      bodyHtml = [
        '  <main class="shell">',
        "    <h1>" + escHtml(title) + "</h1>",
        '    <p class="sub">' + escHtml(goal) + "</p>",
        '    <div class="row">',
        '      <input id="item-input" placeholder="输入一条新任务或待办，回车或点添加…">',
        '      <button id="add-btn" type="button">添加</button>',
        "    </div>",
        '    <div class="row">',
        '      <input id="search-input" type="search" placeholder="搜索 / 筛选条目…" aria-label="搜索筛选">',
        "    </div>",
        '    <p class="sub" id="item-count">0 项</p>',
        '    <div class="list" id="item-list"></div>',
        "  </main>"
      ].join("\n");
      appJs = [
        "(function () {",
        '  "use strict";',
        '  var KEY = ' + JSON.stringify(storageKey) + ';',
        "  var defaults = ['检查现有开源方案', '运行严格模式校验', '导出离线安装包'];",
        "  function loadItems() {",
        "    try {",
        "      var raw = window.localStorage.getItem(KEY);",
        "      if (raw) { var parsed = JSON.parse(raw); if (Array.isArray(parsed)) return parsed.filter(function (x) { return typeof x === 'string'; }); }",
        "    } catch (e) { /* sandboxed preview may deny storage; fall back to memory */ }",
        "    return defaults.slice();",
        "  }",
        "  function saveItems() {",
        "    try { window.localStorage.setItem(KEY, JSON.stringify(items)); } catch (e) { /* in-memory fallback */ }",
        "  }",
        "  var items = loadItems();",
        "  var query = '';",
        "  var listEl = document.getElementById('item-list');",
        "  var inputEl = document.getElementById('item-input');",
        "  var searchEl = document.getElementById('search-input');",
        "  function render() {",
        "    listEl.innerHTML = '';",
        "    var shown = 0;",
        "    items.forEach(function (txt, idx) {",
        "      if (query && txt.toLowerCase().indexOf(query.toLowerCase()) === -1) return;",
        "      shown += 1;",
        "      var row = document.createElement('div'); row.className = 'item';",
        "      var span = document.createElement('span'); span.textContent = txt;",
        "      var del = document.createElement('button'); del.type = 'button'; del.textContent = '删除';",
        "      del.setAttribute('data-idx', String(idx));",
        "      del.addEventListener('click', function () { items.splice(idx, 1); saveItems(); render(); });",
        "      row.appendChild(span); row.appendChild(del); listEl.appendChild(row);",
        "    });",
        "    var countEl = document.getElementById('item-count');",
        "    if (countEl) countEl.textContent = '显示 ' + shown + ' / 共 ' + items.length + ' 项（自动本地保存）';",
        "  }",
        "  function addCurrent() {",
        "    var v = inputEl.value.trim(); if (!v) return;",
        "    items.unshift(v); inputEl.value = ''; saveItems(); render();",
        "  }",
        "  document.getElementById('add-btn').addEventListener('click', addCurrent);",
        "  inputEl.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); addCurrent(); } });",
        "  searchEl.addEventListener('input', function () { query = searchEl.value.trim(); render(); });",
        "  render();",
        "})();",
        ""
      ].join("\n");
    } else {
      // chrome-sidepanel
      bodyHtml = [
        '  <main class="shell">',
        "    <h1>" + escHtml(title) + "</h1>",
        '    <p class="sub">' + escHtml(goal) + "</p>",
        '    <div class="row">',
        '      <input id="item-input" placeholder="输入一条新任务或提示词…">',
        '      <button id="add-btn" type="button">添加</button>',
        "    </div>",
        '    <div class="list" id="item-list"></div>',
        "  </main>"
      ].join("\n");
      appJs = [
        "(function () {",
        '  "use strict";',
        '  var items = ["检查现有开源方案", "运行严格模式校验", "导出离线安装包"];',
        '  var listEl = document.getElementById("item-list");',
        '  var inputEl = document.getElementById("item-input");',
        "  function render() {",
        "    listEl.innerHTML = \"\";",
        "    items.forEach(function (txt, idx) {",
        '      var row = document.createElement("div"); row.className = "item";',
        '      var span = document.createElement("span"); span.textContent = txt;',
        '      var del = document.createElement("button"); del.type = "button"; del.textContent = "完成";',
        '      del.addEventListener("click", function () { items.splice(idx, 1); render(); });',
        "      row.appendChild(span); row.appendChild(del); listEl.appendChild(row);",
        "    });",
        "  }",
        '  document.getElementById("add-btn").addEventListener("click", function () {',
        "    var v = inputEl.value.trim(); if (!v) return; items.unshift(v); inputEl.value = \"\"; render();",
        "  });",
        "  render();",
        "})();",
        ""
      ].join("\n");
    }

    files["index.html"] = [
      "<!doctype html>",
      '<html lang="zh-CN">',
      "<head>",
      '  <meta charset="utf-8">',
      '  <meta name="viewport" content="width=device-width, initial-scale=1">',
      "  <title>" + escHtml(title) + "</title>",
      '  <link rel="stylesheet" href="styles.css">',
      "</head>",
      "<body>",
      bodyHtml,
      '  <script src="app.js"></script>',
      "</body>",
      "</html>",
      ""
    ].join("\n");
    files["styles.css"] = baseCss();
    files["app.js"] = appJs;
    files["README.md"] = [
      "# " + title,
      "",
      "> Archetype: `" + archetype + "` · Zero external CDN dependencies.",
      "",
      goal,
      "",
      "## Quick Start",
      "- Open `index.html` directly in any modern browser, or load the folder as an unpacked side-panel extension.",
      archetype === "single-file-app" ? "- 添加/删除的条目自动保存在浏览器 `localStorage`，刷新页面不丢失；顶部搜索框支持实时过滤。" : "",
      ""
    ].join("\n");

    if (archetype === "chrome-sidepanel") {
      files["manifest.json"] = JSON.stringify({
        manifest_version: 3,
        name: title,
        version: "0.1.0",
        description: goal.slice(0, 130),
        permissions: ["sidePanel"],
        side_panel: { default_path: "index.html" }
      }, null, 2) + "\n";
    }

    return { slug: slug, archetype: archetype, files: files };
  }

  function prependPreservingDoctype(doc, snippet) {
    var m = /^(\s*<!doctype\b[^>]*>\s*)/i.exec(doc);
    if (m) {
      var sep = /\n$/.test(m[1]) ? "" : "\n";
      return m[1] + sep + snippet + doc.slice(m[1].length);
    }
    return snippet + doc;
  }

  function insertBeforeLastMatch(str, re, insertBefore) {
    var lastIdx = -1;
    var lastText = "";
    re.lastIndex = 0;
    var m;
    while ((m = re.exec(str)) !== null) {
      lastIdx = m.index;
      lastText = m[0];
    }
    if (lastIdx === -1) return null;
    return str.slice(0, lastIdx) + insertBefore + lastText + str.slice(lastIdx + lastText.length);
  }

  function buildPreviewHtml(filesInput) {
    var files = normalizeFiles(filesInput);
    var html = files["index.html"] || "<!doctype html><html><head><meta charset=\"utf-8\"><title>Preview</title></head><body><p>Missing index.html</p></body></html>";
    var css = files["styles.css"] || "";
    var js = files["app.js"] || "";

    html = html.replace(/<link\b[^>]*\bhref\s*=\s*(?:["'](?:\.\/)?styles\.css["']|(?:\.\/)?styles\.css(?=[\s/>]))[^>]*>\s*/gi, "");
    html = html.replace(/<script\b[^>]*\bsrc\s*=\s*(?:["'](?:\.\/)?app\.js["']|(?:\.\/)?app\.js(?=[\s/>]))[^>]*>[\s\S]*?<\/script\s*>\s*/gi, "");

    var cspMeta = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data: blob:; font-src data:; connect-src \'none\'; object-src \'none\'; base-uri \'none\';">';
    var hasHeadOpen = /<head\b[^>]*>/i.test(html);
    var hasHeadClose = /<\/head\s*>/i.test(html);
    var hasBodyClose = /<\/body\s*>/i.test(html);

    // Always inject our strict CSP: multiple CSP policies are intersected by browsers,
    // so a permissive CSP shipped by the generated HTML cannot weaken sandbox isolation.
    if (hasHeadOpen) {
      html = html.replace(/<head\b[^>]*>/i, function (m) { return m + "\n  " + cspMeta; });
    }

    if (css.trim()) {
      var safeCss = css
        .replace(/<\/style(?=[\s/>]|$)/gi, "<\\/style")
        .replace(/<!--/g, "<\\!--");
      var styleBlock = "<style>\n" + safeCss + "\n</style>\n";
      var withStyle = hasHeadClose ? insertBeforeLastMatch(html, /<\/head\s*>/gi, styleBlock) : null;
      html = withStyle !== null ? withStyle : prependPreservingDoctype(html, styleBlock);
    }

    if (!hasHeadOpen) {
      html = prependPreservingDoctype(html, cspMeta + "\n");
    }

    if (js.trim()) {
      var safeJs = js
        .replace(/<\/script(?=[\s/>]|$)/gi, "<\\/script")
        .replace(/<!--/g, "<\\!--");
      var scriptBlock = "<script>\n" + safeJs + "\n</script>\n";
      var withScript = hasBodyClose ? insertBeforeLastMatch(html, /<\/body\s*>/gi, scriptBlock) : null;
      html = withScript !== null ? withScript : (html + scriptBlock);
    }
    return html;
  }

  function lint(filesInput, opts) {
    var files = normalizeFiles(filesInput);
    var strict = Boolean(opts && opts.strict);
    var issues = [];

    function add(code, severity, file, line, message, fixHint, autoFixable) {
      issues.push({
        code: code,
        severity: severity,
        host_scope: "web:zero-cdn",
        file: file,
        line: line,
        message: message,
        fix_hint: fixHint,
        owner: "author",
        auto_fixable: Boolean(autoFixable)
      });
    }

    var html = files["index.html"];
    if (!html || !html.trim()) {
      add("MISSING_INDEX_HTML", "error", "index.html", 1, "缺少入口文件 index.html", "创建包含完整 HTML5 结构的 index.html。", false);
    } else {
      if (!/<meta\b[^>]+charset/i.test(html)) {
        add("MISSING_CHARSET", "warning", "index.html", 1, "index.html 缺少 <meta charset=\"utf-8\">", "在 <head> 内添加 UTF-8 声明。", true);
      }
      if (!/<meta\b[^>]+name\s*=\s*["']viewport["']/i.test(html)) {
        add("MISSING_VIEWPORT", "warning", "index.html", 1, "index.html 缺少响应式 viewport meta 标签", "添加 <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">。", true);
      }
      if (!/<title\b[^>]*>[\s\S]*?<\/title>/i.test(html)) {
        add("MISSING_TITLE", "warning", "index.html", 1, "index.html 缺少 <title> 标签", "在 <head> 内添加页面标题。", true);
      }
    }

    if (Object.prototype.hasOwnProperty.call(files, "manifest.json")) {
      try {
        var mf = JSON.parse(files["manifest.json"]);
        if (!mf || mf.manifest_version !== 3) {
          add("INVALID_MANIFEST_JSON", "error", "manifest.json", 1, "manifest.json 的 manifest_version 必须为 3", "设置 \"manifest_version\": 3。", false);
        }
      } catch (e) {
        add("INVALID_MANIFEST_JSON", "error", "manifest.json", 1, "manifest.json 不是合法 JSON：" + e.message, "修正 JSON 语法错误。", false);
      }
    }

    Object.keys(files).sort().forEach(function (rel) {
      var text = files[rel].replace(/\r\n/g, "\n");
      if (/\.(html|css|js)$/i.test(rel)) {
        EXTERNAL_CDN_RE.lastIndex = 0;
        var cm;
        while ((cm = EXTERNAL_CDN_RE.exec(text)) !== null) {
          var lineNo = text.slice(0, cm.index).split("\n").length;
          add("EXTERNAL_CDN_ASSET", "error", rel, lineNo, "检测到外部 CDN 资源引用（违反零外部请求约束）", "移除外部 CDN URL，改为本地内联或纯 CSS/JS 实现。", false);
        }
      }
      var lines = text.split("\n");
      for (var i = 0; i < lines.length; i++) {
        var ln = lines[i];
        if (/\.(html|js)$/i.test(rel) && UNSAFE_EVAL_RE.test(ln)) {
          add("UNSAFE_EVAL", "error", rel, i + 1, "检测到不安全动态代码执行（eval / Function / document.write / 字符串定时执行）", "改用安全 DOM API、函数回调或 JSON.parse。", false);
        }
        if (SECRET_TOKEN_RE.test(ln) || SECRET_ASSIGN_RE.test(ln)) {
          add("HARDCODED_SECRET", "error", rel, i + 1, "检测到疑似硬编码 API Key / Token", "移除明文密钥，改为在运行时由用户配置输入。", false);
        }
      }
    });

    var errs = issues.filter(function (i) { return i.severity === "error"; }).length;
    var warns = issues.filter(function (i) { return i.severity === "warning"; }).length;
    var ok = strict ? (errs === 0 && warns === 0) : (errs === 0);
    var brief = !issues.length
      ? "No UI issues found."
      : issues.map(function (i) { return "- [" + i.severity.toUpperCase() + " " + i.code + "] " + i.file + ":" + i.line + " " + i.message + " -> " + i.fix_hint; }).join("\n");

    return { ok: ok, strict: strict, error_count: errs, warning_count: warns, issues: issues, ai_fix_brief: brief };
  }

  function autoFix(filesInput) {
    var files = normalizeFiles(filesInput);
    var actions = [];
    Object.keys(files).forEach(function (rel) {
      var norm = files[rel].replace(/\r\n/g, "\n").replace(/\r/g, "\n")
        .split("\n").map(function (l) { return l.replace(/[ \t]+$/, ""); }).join("\n").replace(/\n+$/, "") + "\n";
      if (norm !== files[rel]) actions.push("规范 " + rel + " 换行与尾空格");
      files[rel] = norm;
    });

    if (files["index.html"]) {
      var html = files["index.html"];
      var inject = [];
      if (!/<meta\b[^>]+charset/i.test(html)) { inject.push('  <meta charset="utf-8">'); actions.push("注入 UTF-8 charset meta"); }
      if (!/<meta\b[^>]+name\s*=\s*["']viewport["']/i.test(html)) { inject.push('  <meta name="viewport" content="width=device-width, initial-scale=1">'); actions.push("注入响应式 viewport meta"); }
      if (!/<title\b[^>]*>[\s\S]*?<\/title>/i.test(html)) { inject.push("  <title>UI Studio App</title>"); actions.push("注入默认 <title>"); }
      if (inject.length) {
        if (/<head\b[^>]*>/i.test(html)) {
          html = html.replace(/<head\b[^>]*>/i, function (m) { return m + "\n" + inject.join("\n"); });
        } else if (/<html\b[^>]*>/i.test(html)) {
          html = html.replace(/<html\b[^>]*>/i, function (m) { return m + "\n<head>\n" + inject.join("\n") + "\n</head>"; });
        } else {
          html = "<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n" + inject.join("\n") + "\n</head>\n<body>\n" + html + "\n</body>\n</html>\n";
        }
        files["index.html"] = html;
      }
    }
    return { files: files, actions: actions };
  }

  function buildZipFiles(slug, filesInput) {
    var s = slugify(slug || "my-ui-app");
    var files = normalizeFiles(filesInput);
    var out = {};
    Object.keys(files).forEach(function (rel) {
      out[s + "/" + rel] = files[rel];
    });
    out[s + "/standalone-preview.html"] = buildPreviewHtml(files);
    return out;
  }

  function runSandbox(filesInput, opts) {
    var files = normalizeFiles(filesInput);
    var strict = Boolean(opts && opts.strict);
    var rep = lint(files, { strict: strict });
    var preview = buildPreviewHtml(files);
    var previewBytes = utf8Len(preview);
    var previewSha = sha256(preview);
    var hasHtml = Boolean(files["index.html"] && files["index.html"].trim());
    var secFails = rep.issues.filter(function (i) {
      return i.code === "HARDCODED_SECRET" || i.code === "UNSAFE_EVAL" || i.code === "EXTERNAL_CDN_ASSET";
    });

    var steps = [
      { step: 1, id: "env_check", label: "浏览器离线环境就绪检查", status: "pass", owner: "env", detail: "Zero-dep browser sandbox · iframe allow-scripts ready" },
      { step: 2, id: "structure_check", label: "前端工程结构检查", status: hasHtml ? "pass" : "fail", owner: "author", detail: hasHtml ? ("共 " + Object.keys(files).length + " 个文件，入口 index.html 就绪") : "缺少 index.html" },
      { step: 3, id: "lint_gate", label: "零 CDN 与 HTML 规范门禁", status: rep.ok ? "pass" : "fail", owner: "author", detail: rep.error_count + " error(s), " + rep.warning_count + " warning(s)" },
      { step: 4, id: "security_scan", label: "安全扫描（禁用 eval / 外链 / 明文密钥）", status: secFails.length ? "fail" : "pass", owner: "author", detail: secFails.length ? ("拦截 " + secFails.length + " 项安全违规") : "零安全风险" },
      { step: 5, id: "preview_bundle", label: "单文件沙箱预览构建", status: (hasHtml && previewBytes > 0) ? "pass" : "fail", owner: "author", detail: hasHtml ? (previewBytes + " bytes · sha256=" + (previewSha ? previewSha.slice(0, 12) + "…" : "n/a")) : "缺少 index.html，无法构建有效预览" },
      { step: 6, id: "zip_readiness", label: "离线 ZIP 交付包核验", status: hasHtml ? "pass" : "fail", owner: "author", detail: "含源码 + standalone-preview.html，支持双击打开" }
    ];

    var failed = steps.filter(function (s) { return s.status === "fail"; });
    return {
      ok: failed.length === 0,
      strict: strict,
      steps: steps,
      failed_count: failed.length,
      preview_bytes: previewBytes,
      preview_sha256: previewSha,
      check_report: rep,
      ai_fix_brief: rep.ai_fix_brief
    };
  }

  root.RBBUIWorkbench = {
    id: "ui",
    label: "前端 UI 工作台",
    ARCHETYPES: ARCHETYPES,
    scaffold: scaffold,
    buildPreviewHtml: buildPreviewHtml,
    lint: lint,
    autoFix: autoFix,
    runSandbox: runSandbox,
    buildZipFiles: buildZipFiles
  };
})(typeof window !== "undefined" ? window : globalThis);
