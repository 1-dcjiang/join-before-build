/* Original Multi-Workbench Studio controller for reuse-before-build.
 * Integrates:
 *   - RBBStudioCore (ZIP, SHA-256, ConfigStore, AI Bridge snippets)
 *   - RBBSkillWorkbench (54 hosts, 7-step sandbox, autoFix)
 *   - RBBUIWorkbench (live sandboxed iframe preview, single-HTML & ZIP export)
 *   - RBBPluginWorkbench (6 ecosystems, manifest lint, install guide & ZIP export)
 *   - RBBAiClient (BYOK AI generation + 1-round structured auto-repair)
 */
(function () {
  "use strict";

  var Core = window.RBBStudioCore;
  var SkillWB = window.RBBSkillWorkbench;
  var UIWB = window.RBBUIWorkbench;
  var PluginWB = window.RBBPluginWorkbench;
  var AiClient = window.RBBAiClient;

  var el = function (id) { return document.getElementById(id); };

  var RADAR_HOSTS = [
    { slug: "deepseek-harness", label: "DSH", field: "description", limit: 500 },
    { slug: "claude-code", label: "Claude Code", field: "description", limit: 500 },
    { slug: "codex", label: "Codex CLI", field: "file", limit: 4000 },
    { slug: "cursor", label: "Cursor .mdc", field: "description", limit: 500 },
    { slug: "chatgpt", label: "ChatGPT", field: "file", limit: 1500 },
    { slug: "deepseek", label: "DeepSeek", field: "file", limit: 1500 },
    { slug: "gemini", label: "Gemini Gems", field: "file", limit: 4000 },
    { slug: "dify", label: "Dify Agent", field: "file", limit: 8000 }
  ];

  var WORKBENCH_META = {
    skill: {
      hint: "面向 DSH / Claude / Codex / Cursor / ChatGPT / Dify 等 54 宿主",
      primaryTab: "54 宿主编译打包",
      defaultFile: "SKILL.md",
      defaultName: "my-ai-skill",
      defaultGoal: "Verify existing open-source solutions and run structured checks before generating new code."
    },
    ui: {
      hint: "零外部 CDN 依赖 · 右侧实时沙箱预览与单文件 HTML / .zip 导出",
      primaryTab: "实时沙箱预览",
      defaultFile: "index.html",
      defaultName: "my-ui-app",
      defaultGoal: "Build an interactive zero-dependency web tool that opens directly offline."
    },
    plugin: {
      hint: "覆盖 DSH / MCP / VS Code / Obsidian / Chrome MV3 / Dify 六大生态",
      primaryTab: "生态部署与文件树",
      defaultFile: "SKILL.md",
      defaultName: "my-plugin",
      defaultGoal: "Create a minimal zero-dependency plugin ready for instant local installation."
    }
  };

  var cfg = Core ? Core.ConfigStore.load() : {
    provider: "deepseek",
    protocol: "openai",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    apiKey: "",
    apiKeys: {},
    githubToken: "",
    sessionOnly: false,
    theme: "dark",
    activeWorkbench: "skill"
  };
  cfg.apiKeys = cfg.apiKeys && typeof cfg.apiKeys === "object" ? cfg.apiKeys : {};

  var activeWb = WORKBENCH_META[cfg.activeWorkbench] ? cfg.activeWorkbench : "skill";
  var activeTab = "primary";
  var uiViewport = "desktop";
  var previewTimer = null;
  var lastFixBrief = "";
  var lastPacked = null;

  var wbState = {
    skill: createInitialState("skill"),
    ui: createInitialState("ui"),
    plugin: createInitialState("plugin")
  };

  function getEngine(wbId) {
    if (wbId === "ui") return UIWB;
    if (wbId === "plugin") return PluginWB;
    return SkillWB;
  }

  function createInitialState(wbId) {
    var eng = getEngine(wbId);
    var meta = WORKBENCH_META[wbId];
    var arch = (eng && eng.ARCHETYPES && eng.ARCHETYPES[0]) ? eng.ARCHETYPES[0].id : "default";
    var sc = eng ? eng.scaffold({ name: meta.defaultName, archetype: arch, goal: meta.defaultGoal, license: "MIT" }) : { slug: meta.defaultName, files: {} };
    var keys = Object.keys(sc.files || {});
    var firstFile = (sc.files && sc.files[meta.defaultFile]) ? meta.defaultFile : (keys[0] || meta.defaultFile);
    return {
      archetype: arch,
      name: meta.defaultName,
      license: "MIT",
      goal: meta.defaultGoal,
      files: sc.files || {},
      activeFile: firstFile,
      targetPath: sc.targetPath || "",
      installHint: sc.installHint || "",
      lastCheck: null,
      lastSandbox: null
    };
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  var liveServerReady = false;

  function isLocalHostname() {
    var proto = window.location.protocol;
    var host = String(window.location.hostname || "").toLowerCase();
    return (proto === "http:" || proto === "https:") &&
      (host === "127.0.0.1" || host === "localhost" || host === "[::1]" || host === "::1");
  }

  function isLiveServer() {
    return liveServerReady && isLocalHostname();
  }

  function probeLiveServer() {
    if (!isLocalHostname() || typeof fetch !== "function") {
      liveServerReady = false;
      return Promise.resolve(false);
    }
    return fetch("/api/health", { method: "GET" })
      .then(function (r) { return r && r.ok ? r.json() : null; })
      .then(function (data) {
        liveServerReady = Boolean(data && data.ok === true);
        var pill = el("ws-mode-pill");
        if (pill) {
          pill.textContent = liveServerReady ? "本机服务已连接" : "离线静态模式";
          pill.classList.toggle("live", liveServerReady);
        }
        renderBridgeSnippets();
        return liveServerReady;
      })
      .catch(function () {
        liveServerReady = false;
        return false;
      });
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
      if (!r.ok) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          throw new Error((d && d.error) || ("HTTP " + r.status));
        });
      }
      return r.json();
    });
  }

  function slugify(raw, fallback) {
    if (Core && typeof Core.slugify === "function") {
      return Core.slugify(raw, fallback || "my-ai-artifact");
    }
    return String(raw || "").trim().toLowerCase()
      .replace(/[^a-z0-9-]+/g, "-")
      .replace(/-{2,}/g, "-")
      .replace(/^-|-$/g, "") || (fallback || "my-ai-artifact");
  }

  function setStatus(msg, kind) {
    var node = el("ws-status");
    if (!node) return;
    node.textContent = msg || "";
    node.className = "status-line" + (kind ? (" " + kind) : "");
  }

  function applyTheme(theme) {
    var next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    cfg.theme = next;
    if (el("ws-theme-btn")) {
      el("ws-theme-btn").textContent = next === "dark" ? "浅色" : "深色";
    }
    if (Core) Core.ConfigStore.save(cfg);
  }

  function updateAiIndicator() {
    var dot = el("ws-ai-dot");
    if (!dot || !Core) return;
    dot.classList.toggle("ready", Core.ConfigStore.isReady(cfg));
  }

  function syncActiveEditorToState() {
    var st = wbState[activeWb];
    var ed = el("ws-editor");
    if (!st || !ed) return;
    if (st.activeFile) {
      st.files[st.activeFile] = ed.value;
    }
    st.name = el("ws-name").value;
    st.license = el("ws-license").value;
    st.goal = el("ws-goal").value;
  }

  function activateRightTab(tabName) {
    activeTab = tabName;
    document.querySelectorAll(".right-inspector .tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-tab") === tabName);
    });
    document.querySelectorAll(".right-inspector .tab-panel").forEach(function (p) {
      p.classList.toggle("active", p.id === "tab-" + tabName);
    });
  }

  function renderArchetypes() {
    var eng = getEngine(activeWb);
    var st = wbState[activeWb];
    var list = (eng && eng.ARCHETYPES) ? eng.ARCHETYPES : [];
    if (!list.some(function (a) { return a.id === st.archetype; }) && list.length) {
      st.archetype = list[0].id;
    }
    el("ws-template").value = st.archetype;
    el("ws-archetypes").innerHTML = list.map(function (a) {
      var activeCls = a.id === st.archetype ? " active" : "";
      return '<button type="button" class="tpl-card' + activeCls + '" data-tpl="' + esc(a.id) + '">' +
        '<div class="tpl-head"><span class="tpl-title">' + esc(a.label) + '</span>' +
        (a.badge ? '<span class="tpl-badge">' + esc(a.badge) + '</span>' : '') +
        '</div>' +
        '<span class="tpl-desc">' + esc(a.summary) + '</span>' +
      '</button>';
    }).join("");
  }

  function renderFileTabs() {
    var st = wbState[activeWb];
    var keys = Object.keys(st.files);
    if (!keys.length) {
      var def = WORKBENCH_META[activeWb].defaultFile;
      st.files[def] = "";
      st.activeFile = def;
      keys = [def];
    }
    if (!Object.prototype.hasOwnProperty.call(st.files, st.activeFile)) {
      st.activeFile = keys[0];
    }
    el("ws-file-tabs").innerHTML = keys.map(function (rel) {
      var activeCls = rel === st.activeFile ? " active" : "";
      var canDel = keys.length > 1;
      return '<button type="button" class="file-tab' + activeCls + '" data-file="' + esc(rel) + '" role="tab">' +
        '<span>' + esc(rel) + '</span>' +
        (canDel ? '<span class="file-del" data-del-file="' + esc(rel) + '" title="移除文件">×</span>' : '') +
      '</button>';
    }).join("");
    el("ws-editor").value = st.files[st.activeFile] || "";
  }

  function updateMetersAndLiveViews() {
    var st = wbState[activeWb];
    var text = el("ws-editor").value || "";
    if (st.activeFile) st.files[st.activeFile] = text;

    var bar = el("ws-desc-bar");
    var labelEl = el("ws-meter-label");
    var descCountEl = el("ws-desc-count");
    var totalCountEl = el("ws-total-count");
    var fileCount = Object.keys(st.files).length;
    var totalChars = Object.keys(st.files).reduce(function (acc, k) { return acc + (st.files[k] || "").length; }, 0);

    if (activeWb === "skill") {
      var skillText = st.files["SKILL.md"] || "";
      var fm = SkillWB ? SkillWB.parseFrontmatter(skillText) : null;
      var descLen = fm && fm.description ? fm.description.length : 0;
      var nameOk = fm && fm.name && /^[a-z0-9]+(-[a-z0-9]+)*$/.test(fm.name);
      var pct = Math.min(100, Math.round(descLen / 500 * 100));

      labelEl.textContent = "DSH 描述预算";
      bar.style.width = pct + "%";
      bar.className = descLen > 500 ? "fail" : (descLen > 420 ? "warn" : "");
      descCountEl.textContent = descLen + " / 500 chars";
      totalCountEl.textContent = fileCount + " 个文件 · " + text.length + " chars · " + (text ? text.split("\n").length : 0) + " lines";

      el("ws-radar").innerHTML = RADAR_HOSTS.map(function (h) {
        var used = h.field === "description" ? descLen : skillText.length;
        var status = "ok";
        if (!skillText.trim()) {
          status = "warn";
        } else if (h.field === "description" && (!fm || !nameOk || !descLen || descLen > h.limit)) {
          status = "fail";
        } else if (used > h.limit) {
          status = "warn";
        }
        return '<div class="radar-cell" data-pick-host="' + esc(h.slug) + '">' +
          '<div class="r-head"><span>' + esc(h.label) + '</span><span class="radar-dot ' + status + '"></span></div>' +
          '<div class="r-sub">' + esc(used) + ' / ' + esc(h.limit) + '</div>' +
        '</div>';
      }).join("");
    } else if (activeWb === "ui") {
      var hasCdn = UIWB ? !UIWB.lint(st.files, { strict: false }).issues.some(function (i) { return i.code === "EXTERNAL_CDN_ASSET"; }) : true;
      labelEl.textContent = "零 CDN 纯度";
      bar.style.width = hasCdn ? "100%" : "40%";
      bar.className = hasCdn ? "" : "fail";
      descCountEl.textContent = hasCdn ? "100% 离线纯净" : "含外部外链";
      totalCountEl.textContent = fileCount + " 个文件 · 总计 " + totalChars + " chars";
      scheduleUiPreview();
    } else {
      var bytes = Core ? Core.utf8Bytes(text).length : text.length;
      labelEl.textContent = "插件工程规模";
      bar.style.width = Math.min(100, Math.max(12, fileCount * 20)) + "%";
      bar.className = "";
      descCountEl.textContent = fileCount + " 个文件";
      totalCountEl.textContent = (st.activeFile || "") + " (" + bytes + " bytes) · 总计 " + totalChars + " chars";
      renderPluginOverview();
    }
  }

  function refreshUiPreview() {
    if (!UIWB || activeWb !== "ui") return;
    var iframe = el("ws-ui-iframe");
    if (!iframe) return;
    var html = UIWB.buildPreviewHtml(wbState.ui.files);
    iframe.srcdoc = html;
  }

  function scheduleUiPreview() {
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(refreshUiPreview, 180);
  }

  function renderPluginOverview() {
    var st = wbState.plugin;
    var slug = slugify(st.name, "my-plugin");
    var archMeta = null;
    if (PluginWB && PluginWB.ARCHETYPES) {
      for (var i = 0; i < PluginWB.ARCHETYPES.length; i++) {
        if (PluginWB.ARCHETYPES[i].id === st.archetype) {
          archMeta = PluginWB.ARCHETYPES[i];
          break;
        }
      }
    }
    var targetPath = (archMeta && archMeta.targetPath ? archMeta.targetPath : "~/.config/plugins/<slug>/").replace(/<slug>/g, slug);
    var installHint = (archMeta && archMeta.installHint ? archMeta.installHint : "解压 .zip 到目标目录后启用。").replace(/<slug>/g, slug);
    st.targetPath = targetPath;
    st.installHint = installHint;

    el("ws-plugin-meta").innerHTML =
      '<div class="verify-row"><span class="k">目标生态</span><span class="tag ok">' + esc(archMeta ? archMeta.label : st.archetype) + '</span>' +
      (archMeta && archMeta.badge ? '<span class="tag">' + esc(archMeta.badge) + '</span>' : '') + '</div>' +
      '<div class="verify-row"><span class="k">安装路径</span><span class="v">' + esc(targetPath) + '</span></div>' +
      '<div class="verify-row"><span class="k">安装指引</span><span>' + esc(installHint) + '</span></div>';

    var keys = Object.keys(st.files).sort();
    el("ws-plugin-file-count").textContent = keys.length + " files";
    el("ws-plugin-files").innerHTML = keys.map(function (rel) {
      var content = st.files[rel] || "";
      var bytes = Core ? Core.utf8Bytes(content).length : content.length;
      var sha = Core ? Core.sha256Hex(content).slice(0, 10) : "";
      return '<div class="plugin-file-row" data-jump-file="' + esc(rel) + '">' +
        '<span class="pf-name">' + esc(rel) + '</span>' +
        '<span class="pf-meta">' + esc(bytes) + ' bytes' + (sha ? (' · sha256:' + esc(sha)) : '') + '</span>' +
      '</div>';
    }).join("");
  }

  function renderCheck(rep) {
    wbState[activeWb].lastCheck = rep;
    activateRightTab("check");
    lastFixBrief = (rep && rep.ai_fix_brief) || "";
    el("ws-copy-fix").disabled = !rep || !rep.issues || !rep.issues.length;
    var cls = rep.ok ? "ok" : "warn";
    var cards = (rep.issues || []).map(function (i) {
      return '<div class="issue-card ' + (i.severity === "error" ? "error" : "") + '">' +
        '<div><strong>' + esc(i.severity.toUpperCase() + " · " + i.code) + '</strong> <span style="color:var(--ink-dim)">' + esc(i.file + ":" + i.line) + '</span></div>' +
        '<div style="margin-top:3px">' + esc(i.message) + '</div>' +
        '<div class="i-fix">修法：' + esc(i.fix_hint) + '</div>' +
      '</div>';
    }).join("");
    el("ws-check-output").innerHTML =
      '<div class="verify-row"><span class="k">校验结果</span><span class="tag ' + cls + '">' + (rep.ok ? "PASS" : "FAIL") + '</span>' +
      '<span class="v">errors=' + esc(rep.error_count) + ' · warnings=' + esc(rep.warning_count) + ' · strict=' + esc(rep.strict) + '</span></div>' +
      (cards || '<p style="margin:6px 0 0;font-size:12px;color:var(--emerald)">零问题，已达到发布与交付标准。</p>');
  }

  function renderSandbox(rep) {
    wbState[activeWb].lastSandbox = rep;
    activateRightTab("sandbox");
    var rows = (rep.steps || []).map(function (s) {
      var cls = s.status === "pass" ? "ok" : (s.status === "fail" ? "warn" : "");
      return '<div class="step-item">' +
        '<span class="step-num">' + esc(s.step) + '</span>' +
        '<span>' + esc(s.label) + '</span>' +
        '<span class="tag ' + cls + '">' + esc(String(s.status || "").toUpperCase()) + '</span>' +
        '<span style="color:var(--ink-dim);font-family:ui-monospace,Consolas,monospace;font-size:11.5px">' + esc(s.detail) + '</span>' +
      '</div>';
    }).join("");
    var scopeInfo = (rep.target_hosts && rep.target_hosts.length)
      ? ("目标宿主：" + rep.target_hosts.join(", "))
      : (rep.targetPath ? ("部署路径：" + rep.targetPath) : ("预览体积：" + (rep.preview_bytes || 0) + " bytes"));
    el("ws-sandbox-output").innerHTML =
      '<div class="verify-row"><span class="k">沙箱结论</span><span class="tag ' + (rep.ok ? "ok" : "warn") + '">' + (rep.ok ? "PASS" : "FAIL") + '</span>' +
      '<span class="v">' + esc(scopeInfo) + '</span></div>' + rows;
  }

  function switchWorkbench(nextWb, skipSync) {
    if (!WORKBENCH_META[nextWb]) return;
    if (!skipSync) syncActiveEditorToState();

    activeWb = nextWb;
    cfg.activeWorkbench = nextWb;
    if (Core) Core.ConfigStore.save(cfg);

    document.querySelectorAll("#ws-wb-switcher .wb-btn").forEach(function (btn) {
      var on = btn.getAttribute("data-wb") === nextWb;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });

    var meta = WORKBENCH_META[nextWb];
    var st = wbState[nextWb];
    el("ws-archetype-hint").textContent = meta.hint;
    el("ws-primary-tab-btn").textContent = meta.primaryTab;
    el("ws-name").value = st.name;
    el("ws-license").value = st.license;
    el("ws-goal").value = st.goal;
    el("ws-slug-preview").textContent = "slug: " + slugify(st.name, meta.defaultName);

    el("ws-skill-radar-section").hidden = nextWb !== "skill";
    el("ws-view-skill").hidden = nextWb !== "skill";
    el("ws-view-ui").hidden = nextWb !== "ui";
    el("ws-view-plugin").hidden = nextWb !== "plugin";

    renderArchetypes();
    renderFileTabs();
    updateMetersAndLiveViews();
    activateRightTab("primary");

    if (st.lastCheck) renderCheck(st.lastCheck);
    if (st.lastSandbox) renderSandbox(st.lastSandbox);
    if (st.lastCheck || st.lastSandbox) activateRightTab("primary");
    if (nextWb === "ui") refreshUiPreview();
    setStatus("");
  }

  function runLintForCurrent(strict) {
    syncActiveEditorToState();
    var st = wbState[activeWb];
    if (activeWb === "skill") {
      if (isLiveServer() && Object.keys(st.files).length === 1 && st.files["SKILL.md"] != null) {
        return postJson("/api/workshop/check", { skill_md: st.files["SKILL.md"], strict: strict }).catch(function () {
          return SkillWB.lint(st.files, { strict: strict });
        });
      }
      return Promise.resolve(SkillWB.lint(st.files, { strict: strict }));
    }
    if (activeWb === "ui") {
      return Promise.resolve(UIWB.lint(st.files, { strict: strict }));
    }
    return Promise.resolve(PluginWB.lint(st.files, { strict: strict, archetype: st.archetype }));
  }

  function runSandboxForCurrent(strict) {
    syncActiveEditorToState();
    var st = wbState[activeWb];
    if (activeWb === "skill") {
      if (isLiveServer() && Object.keys(st.files).length === 1 && st.files["SKILL.md"] != null) {
        return postJson("/api/workshop/sandbox", { skill_md: st.files["SKILL.md"], strict: strict }).catch(function () {
          return SkillWB.runSandbox(st.files, { strict: strict });
        });
      }
      return Promise.resolve(SkillWB.runSandbox(st.files, { strict: strict }));
    }
    if (activeWb === "ui") {
      return Promise.resolve(UIWB.runSandbox(st.files, { strict: strict }));
    }
    return Promise.resolve(PluginWB.runSandbox(st.files, { strict: strict, archetype: st.archetype }));
  }

  function runLocalGenerate() {
    syncActiveEditorToState();
    var st = wbState[activeWb];
    var eng = getEngine(activeWb);
    var meta = WORKBENCH_META[activeWb];
    var sc = eng.scaffold({
      name: st.name || meta.defaultName,
      goal: st.goal || meta.defaultGoal,
      archetype: st.archetype,
      license: st.license || "MIT"
    });
    st.files = sc.files;
    st.activeFile = sc.files[meta.defaultFile] ? meta.defaultFile : (Object.keys(sc.files)[0] || meta.defaultFile);
    st.targetPath = sc.targetPath || "";
    st.installHint = sc.installHint || "";
    renderFileTabs();
    updateMetersAndLiveViews();
    setStatus("已按「" + st.archetype + "」生成 " + Object.keys(st.files).length + " 个文件。", "ok");
  }

  function runAutoFix() {
    syncActiveEditorToState();
    var st = wbState[activeWb];
    var res;
    if (activeWb === "skill") {
      res = SkillWB.autoFix(st.files, st.name);
    } else if (activeWb === "ui") {
      res = UIWB.autoFix(st.files);
    } else {
      res = PluginWB.autoFix(st.files, { archetype: st.archetype });
    }
    st.files = res.files;
    renderFileTabs();
    updateMetersAndLiveViews();
    runLintForCurrent(!!el("ws-strict").checked).then(function (rep) {
      renderCheck(rep);
      setStatus(res.actions.length ? ("已自动修复 " + res.actions.length + " 项：" + res.actions.join("；")) : "文件已符合规范，无需修复。", "ok");
    });
  }

  function openConfigDrawer(tabId, notice) {
    el("ws-drawer-backdrop").hidden = false;
    el("ws-config-drawer").hidden = false;
    activateDrawerTab(tabId || "byok");
    if (notice) {
      var stEl = el("cfg-status");
      stEl.textContent = notice;
      stEl.className = "cfg-status err";
    }
  }

  function closeConfigDrawer() {
    el("ws-drawer-backdrop").hidden = true;
    el("ws-config-drawer").hidden = true;
  }

  function activateDrawerTab(tabId) {
    document.querySelectorAll(".drawer-tab").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-cfg-tab") === tabId);
    });
    document.querySelectorAll(".drawer-panel").forEach(function (p) {
      p.classList.toggle("active", p.id === "cfg-panel-" + tabId);
    });
  }

  function renderPresetPills() {
    if (!Core) return;
    el("cfg-presets").innerHTML = Core.PROVIDER_PRESETS.map(function (p) {
      var on = p.id === cfg.provider ? " active" : "";
      return '<button type="button" class="preset-pill' + on + '" data-preset="' + esc(p.id) + '">' + esc(p.label) + '</button>';
    }).join("");
    var cur = Core.getPreset(cfg.provider);
    el("cfg-preset-note").textContent = cur ? cur.note : "";
  }

  function syncConfigForm() {
    renderPresetPills();
    cfg.apiKeys = cfg.apiKeys && typeof cfg.apiKeys === "object" ? cfg.apiKeys : {};
    var activeKey = cfg.apiKeys[cfg.provider] !== undefined ? cfg.apiKeys[cfg.provider] : (cfg.apiKey || "");
    cfg.apiKey = activeKey;
    el("cfg-base-url").value = cfg.baseUrl || "";
    el("cfg-model").value = cfg.model || "";
    el("cfg-api-key").value = activeKey;
    el("cfg-github-token").value = cfg.githubToken || "";
    el("cfg-session-only").checked = Boolean(cfg.sessionOnly);
  }

  function readConfigForm() {
    var preset = Core ? Core.getPreset(cfg.provider) : null;
    cfg.protocol = (preset && preset.protocol) || cfg.protocol || "openai";
    cfg.baseUrl = el("cfg-base-url").value.trim();
    cfg.model = el("cfg-model").value.trim();
    cfg.apiKeys = cfg.apiKeys && typeof cfg.apiKeys === "object" ? cfg.apiKeys : {};
    cfg.apiKey = el("cfg-api-key").value.trim();
    if (cfg.provider) {
      if (cfg.apiKey) {
        cfg.apiKeys[cfg.provider] = cfg.apiKey;
      } else {
        delete cfg.apiKeys[cfg.provider];
      }
    }
    cfg.githubToken = el("cfg-github-token").value.trim();
    cfg.sessionOnly = Boolean(el("cfg-session-only").checked);
    return cfg;
  }

  function renderBridgeSnippets() {
    if (!Core) return;
    var snippets = Core.buildAiIntegrationSnippets({
      serverUrl: isLiveServer() ? window.location.origin : "http://127.0.0.1:8787"
    });
    el("cfg-snippets").innerHTML = snippets.map(function (s, idx) {
      return '<article class="snippet-card">' +
        '<div class="snippet-head">' +
          '<span class="snippet-title">' + esc(s.title) + '</span>' +
          '<div style="display:flex;align-items:center;gap:6px">' +
            '<span class="tag">' + esc(s.badge) + '</span>' +
            '<button type="button" class="btn-ghost" data-copy-snippet="' + idx + '">复制</button>' +
          '</div>' +
        '</div>' +
        '<p class="snippet-summary">' + esc(s.summary) + '</p>' +
        '<pre class="snippet-code">' + esc(s.code) + '</pre>' +
      '</article>';
    }).join("");
    el("cfg-snippets")._snippets = snippets;
  }

  function copyText(text, btnEl, resetLabel) {
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        if (btnEl) {
          btnEl.textContent = "已复制";
          setTimeout(function () { btnEl.textContent = resetLabel; }, 1400);
        }
      });
    }
  }

  function runAiGenerate() {
    syncActiveEditorToState();
    if (!Core || !AiClient || !Core.ConfigStore.isReady(cfg)) {
      openConfigDrawer("byok", "请先配置并保存模型 API（或选择本地 Ollama），然后即可一键 AI 生成。");
      return;
    }
    var st = wbState[activeWb];
    var strict = !!el("ws-strict").checked;
    var btn = el("ws-ai-generate");
    btn.disabled = true;
    btn.textContent = "AI 生成中…";
    setStatus("正在调用 " + cfg.model + " 生成并运行自动校验闭环…");

    AiClient.generateArtifact(cfg, {
      workbenchId: activeWb,
      archetypeId: st.archetype,
      name: st.name || WORKBENCH_META[activeWb].defaultName,
      goal: st.goal || WORKBENCH_META[activeWb].defaultGoal,
      currentFiles: st.files,
      strict: strict,
      lintFn: function (files, lintOpts) {
        if (activeWb === "skill") return SkillWB.lint(files, lintOpts);
        if (activeWb === "ui") return UIWB.lint(files, lintOpts);
        return PluginWB.lint(files, { strict: lintOpts && lintOpts.strict, archetype: st.archetype });
      }
    }).then(function (res) {
      if (res.files && Object.keys(res.files).length > 0) {
        st.files = res.files;
        var def = WORKBENCH_META[activeWb].defaultFile;
        st.activeFile = res.files[def] ? def : Object.keys(res.files)[0];
        renderFileTabs();
        updateMetersAndLiveViews();
      }
      if (res.report) renderCheck(res.report);
      if (res.ok) {
        setStatus(res.repaired ? "AI 已生成并通过 1 轮自动修复，全部门禁 PASS。" : "AI 生成成功，全部门禁 PASS。", "ok");
      } else {
        var msg = res.error || "生成产物仍有待修复项，可点击「AI 修复」或「自动修复」。";
        if (res.corsHint) msg += " " + res.corsHint;
        setStatus(msg, "err");
      }
    }).finally(function () {
      btn.disabled = false;
      btn.textContent = "AI 一句话生成";
    });
  }

  function runAiFix() {
    syncActiveEditorToState();
    if (!Core || !AiClient || !Core.ConfigStore.isReady(cfg)) {
      openConfigDrawer("byok", "请先配置并保存模型 API 才能使用 AI 修复（或使用左侧「自动修复」零 API 修复基础格式）。");
      return;
    }
    var st = wbState[activeWb];
    var strict = !!el("ws-strict").checked;
    var btn = el("ws-ai-fix");
    btn.disabled = true;
    btn.textContent = "AI 修复中…";
    setStatus("正在运行校验并将诊断报告发送给 " + cfg.model + "…");

    runLintForCurrent(strict).then(function (rep) {
      if (rep.ok) {
        renderCheck(rep);
        setStatus("当前产物已通过校验，无需 AI 修复。", "ok");
        return null;
      }
      return AiClient.repairArtifact(cfg, {
        workbenchId: activeWb,
        archetypeId: st.archetype,
        files: st.files,
        report: rep
      });
    }).then(function (fixRes) {
      if (!fixRes) return;
      if (!fixRes.ok) {
        var errMsg = fixRes.error || "AI 修复失败";
        if (fixRes.corsHint) errMsg += " " + fixRes.corsHint;
        setStatus(errMsg, "err");
        return;
      }
      st.files = fixRes.files;
      renderFileTabs();
      updateMetersAndLiveViews();
      return runLintForCurrent(strict).then(function (afterRep) {
        renderCheck(afterRep);
        setStatus(afterRep.ok ? "AI 修复完成，校验 PASS。" : "AI 已完成一轮修复，请查看剩余诊断项。", afterRep.ok ? "ok" : "err");
      });
    }).finally(function () {
      btn.disabled = false;
      btn.textContent = "AI 修复";
    });
  }

  function findHost(slug) {
    if (typeof HOSTS === "undefined") return null;
    for (var i = 0; i < HOSTS.length; i++) {
      if (HOSTS[i].slug === slug) return HOSTS[i];
    }
    return null;
  }

  function fillHosts() {
    var sel = el("ws-target-host");
    if (!sel || typeof HOSTS === "undefined") return;
    sel.innerHTML = HOSTS.map(function (h) {
      return '<option value="' + esc(h.slug) + '">' + esc(h.name) + '（' + esc(h.class) + ' 类 · ' + esc(h.variant) + '）</option>';
    }).join("");
  }

  function renderPackEntryHtml(entry, content, pathLabel) {
    var budgetOk = !(entry && entry.budget && entry.budget.ok === false);
    var guardrailOverflow = Boolean(entry && (entry.guardrail_overflow || entry.guardrailOverflow));
    var truncated = Boolean(entry && (entry.truncated || entry.trimmed === true || (Array.isArray(entry.trimmed) && entry.trimmed.length > 0)));
    var hasIssue = !budgetOk || guardrailOverflow || truncated;
    var badges = '<span class="tag ' + (hasIssue ? "warn" : "ok") + '">' + esc(entry && entry.bytes) + ' bytes</span>';
    if (guardrailOverflow) badges += ' <span class="tag warn">护栏超限</span>';
    if (!budgetOk) badges += ' <span class="tag warn">OVER BUDGET</span>';
    if (truncated) badges += ' <span class="tag warn">TRUNCATED</span>';
    return '<div class="verify-row"><span class="k">' + esc(pathLabel) + '</span><span class="v">' + esc(entry && entry.target) + '</span>' +
      badges + '</div>' +
      '<div class="verify-row"><span class="k">sha256</span><span class="v">' + esc((entry && entry.sha256) || "") + '</span></div>' +
      '<pre class="code"><div class="ln"><span>' + esc(content) + '</span></div></pre>';
  }

  function runPackPreview() {
    syncActiveEditorToState();
    activateRightTab("primary");
    var st = wbState.skill;
    var text = st.files["SKILL.md"] || "";
    var hostSlug = el("ws-target-host").value;
    if (!text.trim() || !hostSlug) return;

    var hostObj = findHost(hostSlug) || { slug: hostSlug, name: hostSlug, variant: "skill_dir", target: hostSlug };
    var compiled = SkillWB.compileForHost(text, hostObj, st.files);
    lastPacked = { filename: compiled.filename, content: compiled.content, zipFiles: compiled.zipFiles, hostSlug: hostSlug };
    el("ws-download-packed").disabled = false;

    if (!isLiveServer()) {
      el("ws-pack-output").innerHTML = renderPackEntryHtml(compiled, compiled.content, "目标路径");
      return;
    }

    fetch("/api/workshop/pack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ skill_md: text, hosts: [hostSlug] })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        return { ok: r.ok, status: r.status, data: data };
      });
    }).then(function (resp) {
      var res = resp.data || {};
      if (!resp.ok || res.error) {
        lastPacked = null;
        el("ws-download-packed").disabled = true;
        var errMsg = res.error || ("HTTP " + resp.status);
        el("ws-pack-output").innerHTML =
          '<div class="verify-row"><span class="tag warn">PACK ERROR</span><span class="v">' + esc(errMsg) + '</span></div>';
        return;
      }
      var entry = (res.manifest && res.manifest.entries && res.manifest.entries[0]) || null;
      if (!entry) {
        lastPacked = null;
        el("ws-download-packed").disabled = true;
        el("ws-pack-output").innerHTML =
          '<div class="verify-row"><span class="tag warn">PACK ERROR</span><span class="v">服务端未返回有效的打包清单条目。</span></div>';
        return;
      }
      var content = (res.files && res.files[entry.path]) || compiled.content;
      lastPacked.filename = entry.path.split("/").pop();
      lastPacked.content = content;
      el("ws-pack-output").innerHTML = renderPackEntryHtml(entry, content, "落位路径");
    }).catch(function () {
      el("ws-pack-output").innerHTML = renderPackEntryHtml(compiled, compiled.content, "目标路径");
    });
  }

  function downloadCurrentZip() {
    if (!Core) return;
    syncActiveEditorToState();
    var st = wbState[activeWb];
    var slug = slugify(st.name, WORKBENCH_META[activeWb].defaultName);
    var zipMap = {};
    if (activeWb === "ui") {
      zipMap = UIWB.buildZipFiles(slug, st.files);
    } else if (activeWb === "plugin") {
      zipMap = PluginWB.buildZipFiles(slug, st.files);
    } else {
      Object.keys(st.files).forEach(function (rel) {
        zipMap[slug + "/" + rel] = st.files[rel];
      });
    }
    var blob = Core.createZipBlob(zipMap);
    Core.downloadBlob(slug + "-" + activeWb + ".zip", blob);
    setStatus("已打包下载 " + slug + "-" + activeWb + ".zip（共 " + Object.keys(zipMap).length + " 个文件）。", "ok");
  }

  /* ── Delegated Click Handlers ── */
  document.addEventListener("click", function (e) {
    var wbBtn = e.target.closest ? e.target.closest("#ws-wb-switcher .wb-btn") : null;
    if (wbBtn) {
      switchWorkbench(wbBtn.getAttribute("data-wb"));
      return;
    }

    var tplBtn = e.target.closest ? e.target.closest(".tpl-card") : null;
    if (tplBtn) {
      var tid = tplBtn.getAttribute("data-tpl");
      wbState[activeWb].archetype = tid;
      el("ws-template").value = tid;
      document.querySelectorAll(".tpl-card").forEach(function (c) {
        c.classList.toggle("active", c === tplBtn);
      });
      return;
    }

    var delFileBtn = e.target.closest ? e.target.closest("[data-del-file]") : null;
    if (delFileBtn) {
      e.stopPropagation();
      var delName = delFileBtn.getAttribute("data-del-file");
      var st = wbState[activeWb];
      if (Object.keys(st.files).length > 1) {
        delete st.files[delName];
        if (st.activeFile === delName) {
          st.activeFile = Object.keys(st.files)[0];
        }
        renderFileTabs();
        updateMetersAndLiveViews();
      }
      return;
    }

    var fileTab = e.target.closest ? e.target.closest(".file-tab") : null;
    if (fileTab) {
      syncActiveEditorToState();
      wbState[activeWb].activeFile = fileTab.getAttribute("data-file");
      renderFileTabs();
      updateMetersAndLiveViews();
      return;
    }

    var jumpRow = e.target.closest ? e.target.closest("[data-jump-file]") : null;
    if (jumpRow) {
      syncActiveEditorToState();
      wbState[activeWb].activeFile = jumpRow.getAttribute("data-jump-file");
      renderFileTabs();
      updateMetersAndLiveViews();
      return;
    }

    var tabBtn = e.target.closest ? e.target.closest(".right-inspector .tab-btn") : null;
    if (tabBtn) {
      activateRightTab(tabBtn.getAttribute("data-tab"));
      return;
    }

    var vpBtn = e.target.closest ? e.target.closest(".vp-btn") : null;
    if (vpBtn) {
      uiViewport = vpBtn.getAttribute("data-viewport") || "desktop";
      document.querySelectorAll(".vp-btn").forEach(function (b) {
        b.classList.toggle("active", b === vpBtn);
      });
      el("ws-ui-stage").className = "ui-stage " + uiViewport;
      return;
    }

    var radarCell = e.target.closest ? e.target.closest("[data-pick-host]") : null;
    if (radarCell) {
      el("ws-target-host").value = radarCell.getAttribute("data-pick-host");
      runPackPreview();
      return;
    }

    var drawerTab = e.target.closest ? e.target.closest(".drawer-tab") : null;
    if (drawerTab) {
      activateDrawerTab(drawerTab.getAttribute("data-cfg-tab"));
      return;
    }

    var presetBtn = e.target.closest ? e.target.closest("[data-preset]") : null;
    if (presetBtn && Core) {
      cfg.apiKeys = cfg.apiKeys && typeof cfg.apiKeys === "object" ? cfg.apiKeys : {};
      var currentInputKey = el("cfg-api-key") ? el("cfg-api-key").value.trim() : "";
      if (cfg.provider) {
        if (currentInputKey) {
          cfg.apiKeys[cfg.provider] = currentInputKey;
        } else {
          delete cfg.apiKeys[cfg.provider];
        }
      }
      var pid = presetBtn.getAttribute("data-preset");
      var preset = Core.getPreset(pid);
      cfg.provider = preset.id;
      cfg.protocol = preset.protocol;
      cfg.baseUrl = preset.baseUrl;
      cfg.model = preset.model;
      cfg.apiKey = cfg.apiKeys[preset.id] || "";
      syncConfigForm();
      updateAiIndicator();
      return;
    }

    var copySnippetBtn = e.target.closest ? e.target.closest("[data-copy-snippet]") : null;
    if (copySnippetBtn) {
      var idx = Number(copySnippetBtn.getAttribute("data-copy-snippet"));
      var list = el("cfg-snippets")._snippets || [];
      if (list[idx]) copyText(list[idx].code, copySnippetBtn, "复制");
    }
  });

  /* ── Direct Element Bindings ── */
  el("ws-name").addEventListener("input", function () {
    wbState[activeWb].name = el("ws-name").value;
    el("ws-slug-preview").textContent = "slug: " + slugify(el("ws-name").value, WORKBENCH_META[activeWb].defaultName);
    if (activeWb === "plugin") renderPluginOverview();
  });

  el("ws-license").addEventListener("input", function () {
    wbState[activeWb].license = el("ws-license").value;
  });

  el("ws-goal").addEventListener("input", function () {
    wbState[activeWb].goal = el("ws-goal").value;
  });

  el("ws-editor").addEventListener("input", updateMetersAndLiveViews);

  el("ws-add-file").addEventListener("click", function () {
    var bar = el("ws-new-file-bar");
    bar.hidden = !bar.hidden;
    if (!bar.hidden) {
      el("ws-new-file-input").value = "";
      el("ws-new-file-input").focus();
    }
  });

  el("ws-new-file-cancel").addEventListener("click", function () {
    el("ws-new-file-bar").hidden = true;
  });

  el("ws-new-file-confirm").addEventListener("click", function () {
    var raw = el("ws-new-file-input").value;
    var safe = AiClient ? AiClient.sanitizeRelativePath(raw) : raw.trim().replace(/^\/+/, "");
    if (!safe) {
      setStatus("请输入合法的相对文件路径（禁止包含 .. 或绝对路径）。", "err");
      return;
    }
    syncActiveEditorToState();
    var st = wbState[activeWb];
    if (!Object.prototype.hasOwnProperty.call(st.files, safe)) {
      st.files[safe] = "";
    }
    st.activeFile = safe;
    el("ws-new-file-bar").hidden = true;
    renderFileTabs();
    updateMetersAndLiveViews();
  });

  el("ws-generate").addEventListener("click", runLocalGenerate);
  el("ws-ai-generate").addEventListener("click", runAiGenerate);
  el("ws-autofix").addEventListener("click", runAutoFix);
  el("ws-ai-fix").addEventListener("click", runAiFix);

  el("ws-check").addEventListener("click", function () {
    runLintForCurrent(!!el("ws-strict").checked).then(renderCheck);
  });

  el("ws-sandbox").addEventListener("click", function () {
    runSandboxForCurrent(!!el("ws-strict").checked).then(renderSandbox);
  });

  el("ws-copy-fix").addEventListener("click", function () {
    copyText(lastFixBrief, el("ws-copy-fix"), "复制 AI 修复包");
  });

  el("ws-download-skill").addEventListener("click", function () {
    syncActiveEditorToState();
    var st = wbState[activeWb];
    var text = st.files[st.activeFile] || "";
    if (!text.trim() || !Core) return;
    var fname = (st.activeFile || "artifact.txt").split("/").pop();
    Core.downloadText(fname, text, "text/plain;charset=utf-8");
  });

  el("ws-download-zip").addEventListener("click", downloadCurrentZip);
  el("ws-pack").addEventListener("click", runPackPreview);

  el("ws-download-packed").addEventListener("click", function () {
    if (!lastPacked || !Core) return;
    Core.downloadText(lastPacked.filename, lastPacked.content, "text/plain;charset=utf-8");
  });

  el("ws-pack-zip").addEventListener("click", function () {
    if (!Core) return;
    syncActiveEditorToState();
    var st = wbState.skill;
    var hostSlug = el("ws-target-host").value || "deepseek-harness";
    var hostObj = findHost(hostSlug) || { slug: hostSlug, name: hostSlug, variant: "skill_dir", target: hostSlug };
    var compiled = SkillWB.compileForHost(st.files["SKILL.md"] || "", hostObj, st.files);
    var slug = slugify(st.name, "my-ai-skill");
    Core.downloadBlob(slug + "-" + hostSlug + ".zip", Core.createZipBlob(compiled.zipFiles));
  });

  el("ws-ui-refresh").addEventListener("click", refreshUiPreview);

  el("ws-ui-download-html").addEventListener("click", function () {
    if (!Core || !UIWB) return;
    syncActiveEditorToState();
    var slug = slugify(wbState.ui.name, "my-ui-app");
    var html = UIWB.buildPreviewHtml(wbState.ui.files);
    Core.downloadText(slug + ".html", html, "text/html;charset=utf-8");
  });

  el("ws-ui-download-zip").addEventListener("click", downloadCurrentZip);
  el("ws-plugin-download-zip").addEventListener("click", downloadCurrentZip);

  el("ws-plugin-copy-path").addEventListener("click", function () {
    copyText(wbState.plugin.targetPath, el("ws-plugin-copy-path"), "复制安装路径");
  });

  el("ws-theme-btn").addEventListener("click", function () {
    applyTheme(cfg.theme === "dark" ? "light" : "dark");
  });

  el("ws-config-btn").addEventListener("click", function () {
    syncConfigForm();
    openConfigDrawer("byok");
  });

  el("ws-config-close").addEventListener("click", closeConfigDrawer);
  el("ws-drawer-backdrop").addEventListener("click", closeConfigDrawer);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closeConfigDrawer();
  });

  el("cfg-save").addEventListener("click", function () {
    if (!Core) return;
    readConfigForm();
    cfg = Core.ConfigStore.save(cfg);
    updateAiIndicator();
    var stEl = el("cfg-status");
    stEl.textContent = Core.ConfigStore.isReady(cfg)
      ? ("配置已保存到" + (cfg.sessionOnly ? "当前会话 (sessionStorage)" : "本机浏览器 (localStorage)") + "。")
      : "配置已保存，但尚未填写 API Key（除 Ollama 外需要 API Key）。";
    stEl.className = "cfg-status ok";
  });

  el("cfg-test").addEventListener("click", function () {
    if (!AiClient) return;
    readConfigForm();
    var stEl = el("cfg-status");
    var btn = el("cfg-test");
    btn.disabled = true;
    stEl.textContent = "正在发送连通性测试请求…";
    stEl.className = "cfg-status";

    AiClient.testConnection(cfg).then(function (res) {
      if (res.ok) {
        stEl.textContent = "连接成功！延迟 " + res.latencyMs + " ms · 响应：" + (res.preview || "OK");
        stEl.className = "cfg-status ok";
      } else {
        stEl.textContent = "连接失败：" + res.error + (res.corsHint ? ("\n" + res.corsHint) : "");
        stEl.className = "cfg-status err";
      }
    }).finally(function () {
      btn.disabled = false;
    });
  });

  el("cfg-clear").addEventListener("click", function () {
    if (!Core) return;
    cfg = Core.ConfigStore.clearSecrets();
    syncConfigForm();
    updateAiIndicator();
    var stEl = el("cfg-status");
    stEl.textContent = "已清空本机保存的 API Key 与 GitHub PAT。";
    stEl.className = "cfg-status ok";
  });

  /* ── Init ── */
  applyTheme(cfg.theme || "dark");
  updateAiIndicator();
  fillHosts();
  renderBridgeSnippets();
  syncConfigForm();
  switchWorkbench(activeWb, true);
  probeLiveServer();
})();
