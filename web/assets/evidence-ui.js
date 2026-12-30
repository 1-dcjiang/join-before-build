(function () {
  "use strict";

  var el = function (id) { return document.getElementById(id); };
  var lastVerdict = null;
  var discoverReqId = 0;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtDate(val, fallback) {
    if (val == null || val === "") return fallback;
    var s = String(val).trim();
    if (!s) return fallback;
    return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : s;
  }

  function safeHref(url) {
    var s = String(url == null ? "" : url).trim();
    return /^https?:\/\//i.test(s) ? s : "";
  }

  function statusTag(status) {
    if (status === "pass") return '<span class="tag ok">PASS</span>';
    if (status === "fail") return '<span class="tag warn">FAIL</span>';
    return '<span class="tag">UNVERIFIED</span>';
  }

  function renderDetails(details) {
    if (!details || typeof details !== "object") return "";
    var keys = Object.keys(details);
    if (!keys.length) return "";
    return keys.map(function (k) {
      var val = details[k];
      var str = typeof val === "object" && val !== null ? JSON.stringify(val) : String(val);
      return '<div class="verify-row"><span class="k">' + esc(k) + '</span><span class="v">' + esc(str) + '</span></div>';
    }).join("");
  }

  function renderStaticEvidence(data) {
    if (!data || typeof data !== "object") {
      el("checks").innerHTML = '<p class="empty">未加载到 EVIDENCE 数据。</p>';
      return;
    }

    el("generated-at").textContent = data.generated_at || "—";
    el("sample-banner").style.display = data.sample ? "block" : "none";

    var repo = data.repo || {};
    var vc = repo.version_consistency || {};
    var commitShort = repo.commit != null ? String(repo.commit).trim().slice(0, 12) : "";
    el("repo-version").innerHTML =
      esc(repo.version || "—") +
      " (" + esc(repo.tag || "—") + (commitShort ? " · " + esc(commitShort) : "") + ") " +
      statusTag(vc.status || "unverified");

    var checks = data.checks || [];
    el("checks").innerHTML = checks.map(function (c) {
      return '<div class="card check-card" data-check-id="' + esc(c.id) + '">' +
        '<div class="verify-row">' +
          '<span class="k">' + esc(c.label) + '</span>' +
          statusTag(c.status) +
          '<span class="v check-summary">' + esc(c.summary) + '</span>' +
        '</div>' +
        '<div class="verify-row">' +
          '<span class="k">命令</span>' +
          '<span class="v check-cmd">' + esc(c.command) + '</span>' +
        '</div>' +
        renderDetails(c.details) +
      '</div>';
    }).join("");

    var prompts = data.prompts || [];
    if (!prompts.length) {
      el("prompts-table").innerHTML = '<p class="empty">暂无提示词指纹数据。</p>';
    } else {
      el("prompts-table").innerHTML = prompts.map(function (p) {
        var tag = p.match === true
          ? '<span class="tag ok">MATCH</span>'
          : (p.match === false ? '<span class="tag warn">MISMATCH</span>' : '<span class="tag">UNVERIFIED</span>');
        return '<div class="verify-row">' +
          '<span class="k">' + esc(p.id) + ' (' + esc(p.version) + ')</span>' +
          tag +
          '<span class="v">' + esc(p.sha256) + '</span>' +
          '<span class="tag">' + esc(p.chars) + ' chars</span>' +
        '</div>';
      }).join("");
    }
  }

  /* ── 工作台：优先本机 /api/*，不可用时无缝切换浏览器直连三轮调研 ── */
  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
      if (!r.ok) {
        throw new Error("HTTP " + r.status);
      }
      return r.json();
    });
  }

  function shouldPreferLocalApi() {
    var proto = window.location.protocol;
    var host = String(window.location.hostname || "").toLowerCase();
    return proto !== "file:" && (host === "127.0.0.1" || host === "localhost" || host === "[::1]" || host === "::1");
  }

  function getGithubToken() {
    if (typeof RBBStudioCore !== "undefined" && RBBStudioCore.ConfigStore) {
      return RBBStudioCore.ConfigStore.load().githubToken || "";
    }
    return "";
  }

  function copyText(text, btn) {
    if (!text) return;
    var label = btn ? (btn.getAttribute("data-label") || btn.textContent) : "";
    if (btn) btn.setAttribute("data-label", label);

    function ok() {
      if (!btn) return;
      btn.textContent = "已复制";
      btn.classList.add("copied");
      setTimeout(function () {
        btn.textContent = label;
        btn.classList.remove("copied");
      }, 1400);
    }

    function legacy() {
      var copied = false;
      try {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;pointer-events:none";
        document.body.appendChild(ta);
        ta.select();
        ta.setSelectionRange(0, text.length);
        copied = document.execCommand("copy");
        document.body.removeChild(ta);
      } catch (e) {
        copied = false;
      }
      if (copied) {
        ok();
      } else if (btn) {
        btn.textContent = "复制失败";
        setTimeout(function () { btn.textContent = label; }, 1400);
      }
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(ok).catch(legacy);
    } else {
      legacy();
    }
  }

  function gateTag(gate) {
    var g = String(gate || "unavailable").toLowerCase();
    if (g === "green") return '<span class="tag ok">GREEN</span>';
    if (g === "red") return '<span class="tag warn">RED</span>';
    if (g === "yellow") return '<span class="tag" style="color:#ffd36b;border-color:#ffd36b">YELLOW</span>';
    return '<span class="tag">UNAVAILABLE</span>';
  }

  function roundBadge(info) {
    if (!info) return '<span class="tag warn">UNAVAILABLE</span>';
    if (info.status === "ok") {
      return '<span class="tag ok">' + esc("OK (" + (info.count || 0) + ")") + '</span>';
    }
    if (info.status === "unavailable") {
      return '<span class="tag warn">' + esc("UNAVAILABLE: " + (info.error || "unavailable")) + '</span>';
    }
    if (info.status === "degraded") {
      return '<span class="tag warn">' + esc("DEGRADED (" + (info.count || 0) + "): " + (info.error || "partial failure")) + '</span>';
    }
    return '<span class="tag warn">' + esc(String(info.status || "unavailable").toUpperCase() + (info.error ? ": " + info.error : "")) + '</span>';
  }

  function filterWarnings(warnings, prefixes) {
    return (warnings || []).filter(function (w) {
      var text = String(w || "");
      return prefixes.some(function (p) { return text.indexOf(p) === 0; });
    });
  }

  function numScore(val) {
    return typeof val === "number" && !isNaN(val) ? val : 0;
  }

  function fmtScore(val) {
    return typeof val === "number" && !isNaN(val) ? String(val) : "unavailable";
  }

  function formatEvidence(ev) {
    if (!ev) return "";
    if (typeof ev === "string") return ev;
    if (typeof ev === "object" && !Array.isArray(ev)) {
      return Object.keys(ev).map(function (k) {
        return k + ": " + String(ev[k] == null ? "" : ev[k]);
      }).join(" · ");
    }
    return JSON.stringify(ev);
  }

  function renderCandidatesHtml(candidates) {
    if (!candidates || !candidates.length) {
      return '<p class="empty" style="padding:8px 0">未检索到匹配的 GitHub 仓库候选（请核对下方 7 项离线人工清单或配置 GitHub Token 重试）。</p>';
    }
    return candidates.map(function (c) {
      var s = c.scores || {};
      var dims = [s.activity, s.responsiveness, s.license, s.contribution, s.fit, s.quality];
      var known = dims.filter(function (v) { return typeof v === "number" && !isNaN(v); });
      var total = known.reduce(function (acc, v) { return acc + v; }, 0);
      var totalText = known.length === 0
        ? " (总分 unavailable)"
        : (" (总分 " + total + "/" + (known.length * 2) + (known.length < 6 ? "，部分不可用" : "") + ")");
      var repoHref = safeHref(c.url);
      var repoLabel = repoHref
        ? '<a href="' + esc(repoHref) + '" target="_blank" rel="noopener noreferrer" style="color:var(--accent);font-weight:600">' + esc(c.repo) + '</a>'
        : '<strong>' + esc(c.repo) + '</strong>';
      var starsText = c.stars != null ? String(c.stars) : "unavailable";
      var scoreLine = "A:" + fmtScore(s.activity) + " R:" + fmtScore(s.responsiveness) +
        " L:" + fmtScore(s.license) + " C:" + fmtScore(s.contribution) +
        " F:" + fmtScore(s.fit) + " Q:" + fmtScore(s.quality) + totalText;

      return '<div class="card" style="margin-bottom:8px;background:var(--panel-2)">' +
        '<div class="verify-row" style="margin-bottom:6px">' +
          gateTag(c.gate) +
          '<span>' + repoLabel + '</span>' +
          '<span class="tag">★ ' + esc(starsText) + '</span>' +
          '<span class="tag">' + esc(c.license || "unavailable") + '</span>' +
          '<span class="tag">pushed ' + esc(fmtDate(c.pushed_at, "—")) + '</span>' +
        '</div>' +
        '<div class="verify-row" style="margin-bottom:4px">' +
          '<span class="k">六维评分</span>' +
          '<span class="v">' + esc(scoreLine) + '</span>' +
        '</div>' +
        '<div class="verify-row" style="margin-bottom:0">' +
          '<span class="k">客观证据</span>' +
          '<span class="v">' + esc(formatEvidence(c.evidence)) + '</span>' +
        '</div>' +
      '</div>';
    }).join("");
  }

  function renderPackagesHtml(packages) {
    if (!packages || !packages.length) {
      return '<p class="empty" style="padding:6px 0">第 2 轮包生态未返回匹配 npm 包。</p>';
    }
    return packages.map(function (p) {
      var pkgHref = safeHref(p.url);
      var title = pkgHref
        ? '<a href="' + esc(pkgHref) + '" target="_blank" rel="noopener noreferrer" style="color:var(--accent)">' + esc(p.name) + '</a>'
        : esc(p.name);
      return '<div class="verify-row" style="margin-bottom:6px">' +
        '<span class="tag">' + esc(p.version || "latest") + '</span>' +
        '<span>' + title + '</span>' +
        '<span class="v" style="color:var(--muted)">' + esc(p.description || "") + '</span>' +
      '</div>';
    }).join("");
  }

  function renderDiscussionsHtml(discussions) {
    if (!discussions || !discussions.length) {
      return '<p class="empty" style="padding:6px 0">第 3 轮 HN / GitHub Issues 未返回相关讨论。</p>';
    }
    return discussions.map(function (d) {
      var meta = d.source === "hacker-news"
        ? ("HN" + (d.points != null ? (" · " + d.points + " pts") : ""))
        : ("Issue" + (d.state ? (" · " + d.state) : ""));
      var discHref = safeHref(d.url);
      var title = discHref
        ? '<a href="' + esc(discHref) + '" target="_blank" rel="noopener noreferrer" style="color:var(--accent)">' + esc(d.title) + '</a>'
        : esc(d.title);
      return '<div class="verify-row" style="margin-bottom:6px">' +
        '<span class="tag">' + esc(meta) + '</span>' +
        '<span>' + title + '</span>' +
      '</div>';
    }).join("");
  }

  function renderChecklistHtml(list) {
    if (!list || !list.length) return "";
    return '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:6px">' +
      list.map(function (item) {
        var href = safeHref(item && item.url);
        if (!href) {
          return '<span class="tag">' + esc(item && item.label) + '</span>';
        }
        return '<a class="btn" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" style="text-decoration:none;display:inline-flex;align-items:center">' +
          esc(item.label) + ' ↗</a>';
      }).join("") +
    '</div>';
  }

  function renderResearchResult(result, modeLabel) {
    var md = result.verdict_md || result.markdown || "";
    lastVerdict = { verdict: result.verdict, markdown: md };

    var btnExport = el("btn-export-md");
    var btnCopy = el("btn-copy-md");
    if (btnExport) btnExport.disabled = !md;
    if (btnCopy) btnCopy.disabled = !md;

    var rounds = result.rounds || {};
    var warnings = Array.isArray(result.warnings) ? result.warnings : [];
    var r1Warn = filterWarnings(warnings, ["round1:github"]);
    var r2Warn = filterWarnings(warnings, ["round2:"]);
    var r3HnWarn = filterWarnings(warnings, ["round3:hacker_news"]);
    var r3IssWarn = filterWarnings(warnings, ["round3:github_issues"]);

    var r1Info = rounds.round1_github_repos || rounds.github || (rounds.round1_github ? {
      status: r1Warn.length ? ((rounds.round1_github.count || 0) > 0 ? "degraded" : "unavailable") : "ok",
      count: rounds.round1_github.count || 0,
      error: r1Warn.join("; ")
    } : null);
    var r2Count = rounds.round2_ecosystem
      ? (rounds.round2_ecosystem.npm || []).length + (rounds.round2_ecosystem.crates || []).length + (rounds.round2_ecosystem.pypi || []).length
      : 0;
    var r2Info = rounds.round2_npm || (rounds.round2_ecosystem ? {
      status: r2Warn.length ? (r2Count > 0 ? "degraded" : "unavailable") : "ok",
      count: r2Count,
      error: r2Warn.join("; ")
    } : null);
    var r3HnCount = rounds.round3_people ? (rounds.round3_people.discussions || []).length : 0;
    var r3HnInfo = rounds.round3_hn || (rounds.round3_people ? {
      status: r3HnWarn.length ? (r3HnCount > 0 ? "degraded" : "unavailable") : "ok",
      count: r3HnCount,
      error: r3HnWarn.join("; ")
    } : null);
    var r3IssCount = rounds.round3_people ? (rounds.round3_people.github_issues || []).length : 0;
    var r3IssInfo = rounds.round3_github_issues || (rounds.round3_people ? {
      status: r3IssWarn.length ? (r3IssCount > 0 ? "degraded" : "unavailable") : "ok",
      count: r3IssCount,
      error: r3IssWarn.join("; ")
    } : null);

    var eco = rounds.round2_ecosystem || {};
    var packages = result.packages || [].concat(eco.npm || [], eco.crates || [], eco.pypi || []);
    var discussions = result.discussions || [];
    if (!discussions.length && rounds.round3_people) {
      discussions = (rounds.round3_people.discussions || []).concat(rounds.round3_people.github_issues || []);
    }

    var checklist = result.manual_checklist ||
      (typeof RBBBrowserResearch !== "undefined" ? RBBBrowserResearch.buildManualChecklist(result.need || "") : []);

    var verdictCls = result.verdict === "Join"
      ? "ok"
      : ((result.verdict === "Build" || result.verdict === "Unverified") ? "warn" : "");

    var warningsBanner = warnings.length
      ? ('<div class="card" style="margin:8px 0;border-color:#ffd36b;background:var(--panel-2)">' +
          '<div class="verify-row" style="margin-bottom:4px">' +
            '<span class="tag warn">UNAVAILABLE / DEGRADED (' + esc(warnings.length) + ')</span>' +
            '<span class="v">部分检索源受限或失败，已按真实状态降级显示</span>' +
          '</div>' +
          warnings.map(function (w) {
            return '<div style="font-size:12px;color:var(--muted);margin-top:2px">• ' + esc(w) + '</div>';
          }).join("") +
        '</div>')
      : "";

    el("workbench-output").innerHTML =
      '<div style="margin-top:10px">' +
        '<div class="verify-row">' +
          '<span class="k">裁决结论</span>' +
          '<span class="tag ' + verdictCls + '">' + esc(result.verdict || "Unverified") + '</span>' +
          '<span class="tag">' + esc(modeLabel) + '</span>' +
          '<span class="v">' + esc(result.reason || "") + '</span>' +
        '</div>' +
        '<div class="verify-row">' +
          '<span class="k">首条行动</span>' +
          '<span class="tag">' + esc((result.next_action && result.next_action.kind) || "action") + '</span>' +
          '<span class="v">' + esc((result.next_action && result.next_action.text) || "") + '</span>' +
        '</div>' +
        '<div class="verify-row">' +
          '<span class="k">三轮调研</span>' +
          '<span class="v">轮1 GitHub: ' + roundBadge(r1Info) + ' · 轮2 生态: ' + roundBadge(r2Info) +
            ' · 轮3 HN: ' + roundBadge(r3HnInfo) + ' · Issues: ' + roundBadge(r3IssInfo) + '</span>' +
        '</div>' +
        warningsBanner +
        '<h3 style="font-size:12px;color:var(--muted);margin:14px 0 8px">轮 1 · GitHub 候选仓库（0–2 六维评分与可改性闸门）</h3>' +
        renderCandidatesHtml(result.candidates || []) +
        '<h3 style="font-size:12px;color:var(--muted);margin:14px 0 8px">轮 2 · npm 包生态匹配</h3>' +
        renderPackagesHtml(packages) +
        '<h3 style="font-size:12px;color:var(--muted);margin:14px 0 8px">轮 3 · Hacker News 与 GitHub Issues 讨论</h3>' +
        renderDiscussionsHtml(discussions) +
        '<h3 style="font-size:12px;color:var(--muted);margin:14px 0 8px">7 项离线人工核对清单（零网络请求生成直达检索链接）</h3>' +
        renderChecklistHtml(checklist) +
        (md ? ('<details class="trimmed" style="margin-top:12px"><summary>预览可审计 verdict.md（含 RBB:VERDICT:JSON 块）</summary>' +
          '<pre class="code" style="margin-top:8px"><div class="ln"><span>' + esc(md) + '</span></div></pre></details>') : '') +
      '</div>';
  }

  function runBrowserResearch(need, reqId) {
    if (reqId == null) reqId = ++discoverReqId;
    if (typeof RBBBrowserResearch === "undefined") {
      if (reqId !== discoverReqId) return Promise.resolve();
      el("workbench-status").textContent = "未加载 browser-research.js，无法在浏览器中执行调研。";
      return Promise.resolve();
    }
    el("workbench-status").textContent = "浏览器直连三轮调研与六维打分中（GitHub / npm / HN）…";
    return RBBBrowserResearch.runResearch(need, {
      limit: 6,
      githubToken: getGithubToken()
    }).then(function (res) {
      if (reqId !== discoverReqId) return;
      el("workbench-status").textContent = "浏览器直连调研完成：" + (res.verdict || "—");
      renderResearchResult(res, "浏览器直连模式");
    }).catch(function (err) {
      if (reqId !== discoverReqId) return;
      el("workbench-status").textContent = "浏览器直连调研失败：" + String(err);
    });
  }

  function renderRecheckResult(res, modeLabel) {
    if (!res || res.ok === false) {
      el("recheck-output").innerHTML = '<span class="tag warn">解析失败</span> ' +
        (res && res.error ? esc(res.error) : '未检测到合法的 <code>RBB:VERDICT:JSON</code> 块。');
      return;
    }
    if (Array.isArray(res.items)) {
      var validItems = res.items.filter(Boolean);
      var itemsUnavailable = Boolean(res.unavailable) || (validItems.length > 0 && validItems.some(function (it) { return it.status === "unavailable"; }));
      var rows = validItems.map(function (it) {
        var cls = it.status === "fresh" ? "ok" : ((it.status === "stale" || it.status === "unavailable") ? "warn" : "");
        var starsDiff = (it.stars_before != null ? it.stars_before : "?") + " → " + (it.stars_now != null ? it.stars_now : "?");
        var pushDiff = fmtDate(it.pushed_at_before, "?") + " → " + fmtDate(it.pushed_at_now, "?");
        return '<div class="verify-row" style="margin-bottom:6px">' +
          '<span class="tag ' + cls + '">' + esc(it.status) + '</span>' +
          '<strong>' + esc(it.repo) + '</strong>' +
          '<span class="v">★ ' + esc(starsDiff) + ' · push ' + esc(pushDiff) +
            (it.archived === true ? ' · ARCHIVED' : '') + (it.note ? ' · ' + esc(it.note) : '') + '</span>' +
        '</div>';
      }).join("");
      el("recheck-output").innerHTML =
        '<div style="margin-bottom:6px">' +
          (validItems.length === 0 ? '<span class="tag">无候选可复核</span> ' : '') +
          (itemsUnavailable ? '<span class="tag warn">无法复核（限流或网络不可用）</span> ' : '') +
          '<span class="tag">' + esc(modeLabel) + '</span> 核查时间：' + esc(res.generated_at || "—") +
        '</div>' +
        (rows || '<p class="empty">无候选条目。</p>');
      return;
    }

    var cands = Array.isArray(res && res.candidates) ? res.candidates : [];
    var allUnavailable = cands.length > 0 && cands.every(function (it) { return it && it.status === "unavailable"; });
    var anyUnavailable = Boolean(res && res.unavailable) || cands.some(function (it) { return it && it.status === "unavailable"; });
    var statusBadge;
    if (res && res.stale) {
      statusBadge = '<span class="tag warn">已过期</span>' +
        (anyUnavailable ? ' <span class="tag warn">无法复核（限流或网络不可用）</span>' : '');
    } else if (anyUnavailable || allUnavailable) {
      statusBadge = '<span class="tag warn">无法复核（限流或网络不可用）</span>';
    } else if (cands.length === 0) {
      statusBadge = '<span class="tag">无候选可复核</span>';
    } else {
      statusBadge = '<span class="tag ok">仍为最新</span>';
    }
    el("recheck-output").innerHTML =
      statusBadge + ' ' +
      '<span class="tag">' + esc(modeLabel) + '</span> ' +
      esc(JSON.stringify(cands));
  }

  function bindWorkbench() {
    var btnDiscover = el("btn-discover");
    var btnExport = el("btn-export-md");
    var btnCopy = el("btn-copy-md");
    var btnRecheck = el("btn-recheck");
    var tokenInput = el("gh-token-input");
    var btnSaveToken = el("btn-save-token");
    var btnClearToken = el("btn-clear-token");

    var recheckReqId = 0;

    if (tokenInput && typeof RBBStudioCore !== "undefined" && RBBStudioCore.ConfigStore) {
      tokenInput.value = RBBStudioCore.ConfigStore.load().githubToken || "";
    }
    if (btnSaveToken && tokenInput && typeof RBBStudioCore !== "undefined" && RBBStudioCore.ConfigStore) {
      btnSaveToken.addEventListener("click", function () {
        var cfg = RBBStudioCore.ConfigStore.load();
        cfg.githubToken = (tokenInput.value || "").trim();
        RBBStudioCore.ConfigStore.save(cfg);
        btnSaveToken.textContent = "已保存";
        setTimeout(function () { btnSaveToken.textContent = "保存 Token"; }, 1400);
      });
    }
    if (btnClearToken && tokenInput && typeof RBBStudioCore !== "undefined" && RBBStudioCore.ConfigStore) {
      btnClearToken.addEventListener("click", function () {
        var cfg = RBBStudioCore.ConfigStore.load();
        cfg.githubToken = "";
        RBBStudioCore.ConfigStore.save(cfg);
        tokenInput.value = "";
        btnClearToken.textContent = "已清除";
        setTimeout(function () { btnClearToken.textContent = "清除"; }, 1400);
      });
    }

    if (!btnDiscover) return;

    btnDiscover.addEventListener("click", function () {
      var need = (el("need-input").value || "").trim();
      if (!need) {
        el("workbench-status").textContent = "请先输入调研需求关键词（例如：video highlight clipper）。";
        return;
      }

      var myReq = ++discoverReqId;
      if (!shouldPreferLocalApi()) {
        runBrowserResearch(need, myReq);
        return;
      }

      el("workbench-status").textContent = "本机服务三轮调研与六维打分中…";
      var latestResearch = null;
      postJson("/api/research", { need: need, limit: 6 }).then(function (disc) {
        if (myReq !== discoverReqId) return null;
        disc = disc || {};
        latestResearch = disc;
        var discWarnings = Array.isArray(disc.warnings) ? disc.warnings : [];
        var discFailed = Boolean(disc.search_failed);
        var discComplete = disc.search_complete != null
          ? Boolean(disc.search_complete)
          : (!discFailed && discWarnings.length === 0);
        var r2 = (disc.rounds && disc.rounds.round2_ecosystem) || {};
        var r3 = (disc.rounds && disc.rounds.round3_people) || {};
        var ecoCount = (Array.isArray(disc.packages) ? disc.packages.length : 0) +
          (Array.isArray(disc.discussions) ? disc.discussions.length : 0) +
          (Array.isArray(r2.npm) ? r2.npm.length : 0) +
          (Array.isArray(r2.crates) ? r2.crates.length : 0) +
          (Array.isArray(r2.pypi) ? r2.pypi.length : 0) +
          (Array.isArray(r3.discussions) ? r3.discussions.length : 0) +
          (Array.isArray(r3.github_issues) ? r3.github_issues.length : 0);
        return postJson("/api/verdict", {
          candidates: disc.candidates || [],
          need: need,
          queries: disc.queries || [],
          search_complete: discComplete,
          search_failed: discFailed,
          warnings: discWarnings,
          has_ecosystem_hits: ecoCount > 0
        });
      }).then(function (res) {
        if (!res || myReq !== discoverReqId) return;
        el("workbench-status").textContent = "本机三轮调研与裁决完成：" + (res.verdict || "—");
        var mergedWarnings = ((latestResearch && latestResearch.warnings) || [])
          .concat(Array.isArray(res.warnings) ? res.warnings : []);
        var merged = {
          need: need,
          verdict: res.verdict,
          reason: res.reason,
          next_action: res.next_action,
          markdown: res.verdict_md || res.markdown || "",
          candidates: (latestResearch && latestResearch.candidates) || [],
          rounds: (latestResearch && latestResearch.rounds) || {},
          warnings: mergedWarnings,
          packages: (latestResearch && latestResearch.packages) || undefined,
          discussions: (latestResearch && latestResearch.discussions) || undefined,
          manual_checklist: (latestResearch && latestResearch.manual_checklist) || undefined
        };
        renderResearchResult(merged, "本机服务 /api/research");
      }).catch(function () {
        if (myReq !== discoverReqId) return;
        runBrowserResearch(need, myReq);
      });
    });

    if (btnCopy) {
      btnCopy.addEventListener("click", function () {
        if (!lastVerdict || !lastVerdict.markdown) return;
        copyText(lastVerdict.markdown, btnCopy);
      });
    }

    if (btnExport) {
      btnExport.addEventListener("click", function () {
        if (!lastVerdict || !lastVerdict.markdown) return;
        if (typeof RBBStudioCore !== "undefined" && RBBStudioCore.downloadText) {
          RBBStudioCore.downloadText("verdict.md", lastVerdict.markdown, "text/markdown;charset=utf-8");
          return;
        }
        var blob = new Blob([lastVerdict.markdown], { type: "text/markdown;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "verdict.md";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
      });
    }

    var btnAudit = el("btn-audit");
    if (btnAudit) {
      btnAudit.addEventListener("click", function () {
        var target = (el("audit-repo-input").value || "").trim();
        if (!target) return;
        if (!shouldPreferLocalApi()) {
          el("audit-output").textContent = "深度本地代码审计需启动本机服务（python -m server.app）并通过 http://127.0.0.1:8787/evidence.html 访问。";
          return;
        }
        var ghMatch = target.match(/^(?:https?:\/\/)?(?:www\.)?github\.com\/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)\/([A-Za-z0-9_.-]+?)(?:\.git)?(?:\/.*)?$/i);
        var slug = ghMatch ? (ghMatch[1] + "/" + ghMatch[2]) : target;
        var isRepo = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\/(?!\.{1,2}$)[A-Za-z0-9_.-]+$/.test(slug);
        var body = isRepo ? { repo: slug } : { path: target };
        el("audit-output").textContent = "深度审计中…";
        postJson("/api/audit", body).then(function (res) {
          var cls = res.gate === "green" ? "ok" : (res.gate === "red" ? "warn" : "");
          var flags = (res.red_flags || []).length;
          var sigs = ((res.local && res.local.signals) || []).length;
          el("audit-output").innerHTML =
            '<div class="verify-row"><span class="k">可改性闸</span><span class="tag ' + cls + '">' + esc(res.gate) + '</span>' +
            '<span class="v">红旗: ' + esc(flags) + ' · 信号: ' + esc(sigs) + '</span></div>' +
            '<pre class="code"><div class="ln"><span>' + esc(JSON.stringify(res, null, 2)) + '</span></div></pre>';
        }).catch(function (err) {
          el("audit-output").textContent = "审计失败：" + String(err);
        });
      });
    }

    if (btnRecheck) {
      btnRecheck.addEventListener("click", function () {
        var md = (el("recheck-input").value || "").trim();
        if (!md) return;
        var myReq = ++recheckReqId;

        function runBrowserRecheck() {
          if (typeof RBBBrowserResearch === "undefined") {
            el("recheck-output").textContent = "未加载 browser-research.js，无法执行回填复核。";
            return;
          }
          el("recheck-output").textContent = "浏览器直连复核中…";
          RBBBrowserResearch.recheckVerdictMarkdown(md, {
            githubToken: getGithubToken()
          }).then(function (res) {
            if (myReq !== recheckReqId) return;
            renderRecheckResult(res, "浏览器直连复核");
          }).catch(function (err) {
            if (myReq !== recheckReqId) return;
            el("recheck-output").textContent = "浏览器复核失败：" + String(err);
          });
        }

        if (!shouldPreferLocalApi()) {
          runBrowserRecheck();
          return;
        }

        el("recheck-output").textContent = "本机服务复核中…";
        postJson("/api/recheck", { markdown: md }).then(function (res) {
          if (myReq !== recheckReqId) return;
          renderRecheckResult(res, "本机服务 /api/recheck");
        }).catch(function () {
          if (myReq !== recheckReqId) return;
          runBrowserRecheck();
        });
      });
    }
  }

  if (typeof EVIDENCE !== "undefined") {
    renderStaticEvidence(EVIDENCE);
  }
  bindWorkbench();
})();
