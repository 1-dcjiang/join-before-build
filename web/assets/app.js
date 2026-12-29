(function () {
  "use strict";

  var el = function (id) { return document.getElementById(id); };
  var current = null;
  var STALE_DAYS = 180;

  var UI_MODE_STORAGE_KEY = "rbb_ui_mode";

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function safeHttpUrl(u) {
    var s = String(u == null ? "" : u).trim();
    return /^https?:\/\//i.test(s) ? s : "";
  }

  function shQuote(p) {
    var s = String(p == null ? "" : p);
    if (s.indexOf("~/") === 0) {
      return "~/" + "'" + s.slice(2).replace(/'/g, "'\\''") + "'";
    }
    return "'" + s.replace(/'/g, "'\\''") + "'";
  }

  function psQuote(p) {
    var s = String(p == null ? "" : p);
    var m = /^%([A-Za-z0-9_]+)%(?:[\\/](.*))?$/.exec(s);
    if (m) {
      var envExpr = "$env:" + m[1];
      return m[2] ? "(Join-Path " + envExpr + " '" + m[2].replace(/'/g, "''") + "')" : envExpr;
    }
    if (s.indexOf("~/") === 0 || s.indexOf("~\\") === 0) {
      return "(Join-Path $HOME '" + s.slice(2).replace(/'/g, "''") + "')";
    }
    return "'" + s.replace(/'/g, "''") + "'";
  }

  function isStaleDate(isoDate) {
    if (!isoDate) return false;
    var s = String(isoDate).trim();
    if (!s) return false;
    var parsed;
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (m) {
      var y = parseInt(m[1], 10);
      var mo = parseInt(m[2], 10);
      var d = parseInt(m[3], 10);
      var dt = new Date(Date.UTC(y, mo - 1, d));
      if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return false;
      parsed = dt.getTime();
    } else {
      parsed = Date.parse(s);
      if (isNaN(parsed)) return false;
    }
    var now = new Date();
    var todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
    return Math.floor((todayUtc - parsed) / 86400000) > STALE_DAYS;
  }

  function resolveInitialUiMode() {
    try {
      if (window.location && window.location.search) {
        var m = /[?&]mode=(simple|detail)(?:&|$)/i.exec(window.location.search);
        if (m) return m[1].toLowerCase();
      }
    } catch (_e) { /* noop */ }
    try {
      if (window.localStorage) {
        var saved = window.localStorage.getItem(UI_MODE_STORAGE_KEY);
        if (saved === "simple" || saved === "detail") return saved;
      }
    } catch (_e2) { /* noop */ }
    return "simple";
  }

  function applyUiMode(mode, persist) {
    var next = mode === "detail" ? "detail" : "simple";
    if (document.body) {
      document.body.setAttribute("data-ui-mode", next);
    }
    var btns = document.querySelectorAll ? document.querySelectorAll("#ui-mode-switch [data-ui-mode]") : [];
    for (var i = 0; i < btns.length; i += 1) {
      var isAct = btns[i].getAttribute("data-ui-mode") === next;
      if (btns[i].classList) btns[i].classList.toggle("active", isAct);
      btns[i].setAttribute("aria-pressed", isAct ? "true" : "false");
    }
    if (persist) {
      try {
        if (window.localStorage) window.localStorage.setItem(UI_MODE_STORAGE_KEY, next);
      } catch (_e) { /* noop */ }
    }
  }

  function getHostsList() {
    return (typeof HOSTS !== "undefined" && Array.isArray(HOSTS)) ? HOSTS : [];
  }

  function getPreviewLines(slug) {
    return (typeof PREVIEW_LINES !== "undefined" && PREVIEW_LINES && Array.isArray(PREVIEW_LINES[slug]))
      ? PREVIEW_LINES[slug]
      : [];
  }

  /* ── 左侧列表 ── */
  function renderList(keyword) {
    var kw = String(keyword || "").trim().toLowerCase();
    var classMatch = /^([abcd])(?:\s*类)?$/i.exec(kw);
    var list = getHostsList().filter(function (h) {
      if (!kw) return true;
      if (classMatch) {
        return String(h.class || "").toLowerCase() === classMatch[1].toLowerCase();
      }
      var hay = [h.name, h.slug, h.class, h.variant, h.target].filter(Boolean).join(" ").toLowerCase();
      return hay.indexOf(kw) !== -1;
    });

    var ul = el("host-list");
    if (!ul) return;
    if (!list.length) {
      ul.innerHTML = '<li class="empty">没有匹配的宿主</li>';
      return;
    }

    ul.innerHTML = list.map(function (h) {
      var isAct = Boolean(current && current.slug === h.slug);
      var active = isAct ? " active" : "";
      var stale = isStaleDate(h.verified_at) ? ' <span class="tag warn">待复核</span>' : "";
      return '<li class="host-item' + active + '" data-slug="' + esc(h.slug) + '" tabindex="0" role="button" aria-current="' + (isAct ? "true" : "false") + '">' +
               '<span class="nm">' + esc(h.name) + stale + '</span>' +
               '<span class="meta">' + esc(h.class) + ' 类 · ' + esc(h.target) + '</span>' +
             '</li>';
    }).join("");
  }

  /* ── 装法块 ── */
  function renderInstall(h) {
    var os = [
      { key: "win", label: "Windows" },
      { key: "mac", label: "macOS" },
      { key: "linux", label: "Linux" }
    ];

    var rows = os.map(function (o) {
      var p = (h.paths && h.paths[o.key]) || h.target;
      return '<div class="path-row">' +
               '<span class="path-os">' + o.label + '</span>' +
               '<span class="path-val">' + esc(p) + '</span>' +
               '<button class="btn" type="button" data-copy="' + esc(p) + '">复制</button>' +
             '</div>';
    }).join("");

    var zipName = h.slug + "-rbb-pack.zip";
    var dlName = String(h.path || "").split("/").pop() || (h.slug + ".md");
    var rawPosixTarget = (h.paths && (h.paths.mac || h.paths.linux)) || h.target;
    var rawWinTarget = (h.paths && h.paths.win) || h.target;
    var hasRepoPlaceholder = /<repo>/i.test(rawPosixTarget) || /<repo>/i.test(rawWinTarget);
    var posixTarget = rawPosixTarget.replace(/<repo>/gi, ".");
    var winTarget = rawWinTarget.replace(/<repo>/gi, ".");
    var isClassCD = h.class === "C" || h.class === "D";
    var isSharedRule = h.variant === "agents_md" || h.variant === "claude_md";
    var zipPosix = '"$HOME/Downloads/"' + shQuote(zipName);
    var zipWin = "(Join-Path $HOME " + psQuote("Downloads/" + zipName) + ")";
    var dlPosix = shQuote(dlName);
    var dlWin = psQuote(dlName);
    var cmdPosix = "";
    var cmdWin = "";
    var installHint = "";

    if (isClassCD) {
      cmdPosix = "unzip -p " + zipPosix + " " + dlPosix;
      cmdWin = "$tmp = Join-Path $env:TEMP ('rbb-' + [guid]::NewGuid().ToString('N')); Expand-Archive -LiteralPath " + zipWin +
        " -DestinationPath $tmp -Force; Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmp " + dlWin + ")";
      installHint = "先点击右侧「下载 .zip 安装包」得到 " + zipName + "（默认保存到 Downloads，命令已引用该默认下载目录），然后在任意终端目录运行命令即可把提示词打印到终端（需系统自带 unzip / Expand-Archive），再手动粘贴到对应平台设置页。若浏览器下载目录不是默认位置，请把命令中的 zip 路径改为实际路径。";
    } else if (h.variant === "skill_dir") {
      var pTarget = shQuote(posixTarget);
      var wTarget = psQuote(winTarget);
      cmdPosix = "tmpdir=$(mktemp -d) && unzip -q " + zipPosix + " -d \"$tmpdir\" && mkdir -p " + pTarget +
        " && cp -i -r \"$tmpdir\"/. " + pTarget + "/ && rm -rf \"$tmpdir\"";
      cmdWin = "$tmp = Join-Path $env:TEMP ('rbb-' + [guid]::NewGuid().ToString('N')); Expand-Archive -LiteralPath " + zipWin +
        " -DestinationPath $tmp -Force; New-Item -ItemType Directory -Force -Path " + wTarget + " | Out-Null; Copy-Item -Recurse -Confirm -Path (Join-Path $tmp '*') -Destination " + wTarget;
      installHint = "先点击右侧「下载 .zip 安装包」得到 " + zipName + "（默认保存到 Downloads，命令已引用该默认路径）。zip 已包含编译产物与 references/ 参考文件，执行命令会自动解压并复制到技能目录：macOS/Linux 用 cp -i、Windows PowerShell 用 -Confirm，遇到同名文件均先询问，不静默覆盖。";
    } else if (isSharedRule) {
      var psDirTarget = psQuote(winTarget);
      cmdPosix = "mkdir -p \"$(dirname " + shQuote(posixTarget) + ")\" && unzip -p " + zipPosix + " " + dlPosix + " >> " + shQuote(posixTarget);
      cmdWin = "$tmp = Join-Path $env:TEMP ('rbb-' + [guid]::NewGuid().ToString('N')); Expand-Archive -LiteralPath " + zipWin +
        " -DestinationPath $tmp -Force; $dest = " + psDirTarget + "; $parent = Split-Path -Parent $dest; if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }; Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmp " + dlWin + ") | Add-Content -LiteralPath $dest -Encoding UTF8";
      installHint = "防覆盖追加模式（>> / Add-Content）：先下载本页 .zip 安装包（" + zipName + "）到默认下载目录（命令已引用 Downloads 下的该 zip），执行命令会把规则追加到目标文件末尾而不会静默覆盖已有内容（切勿把 >> 改成覆盖式 > 或强覆写）。重复执行会重复追加；如需替换请先手动备份原文件。";
    } else {
      cmdPosix = "tmpdir=$(mktemp -d) && unzip -q " + zipPosix + " -d \"$tmpdir\" && mkdir -p \"$(dirname " + shQuote(posixTarget) + ")\" && cp -i \"$tmpdir/" + dlName + "\" " + shQuote(posixTarget) + " && rm -rf \"$tmpdir\"";
      cmdWin = "$tmp = Join-Path $env:TEMP ('rbb-' + [guid]::NewGuid().ToString('N')); Expand-Archive -LiteralPath " + zipWin +
        " -DestinationPath $tmp -Force; $dest = " + psQuote(winTarget) + "; $parent = Split-Path -Parent $dest; if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }; Copy-Item -LiteralPath (Join-Path $tmp " + dlWin + ") -Destination $dest -Force";
      installHint = "先点击「下载 .zip 安装包」得到 " + zipName + "（默认保存到 Downloads，命令已引用默认路径）后执行命令解压落位：macOS/Linux 用 cp -i 覆盖前询问；Windows PowerShell 会覆写这一个规则文件（不影响其他文件，如需保留旧版本请先备份）。";
    }
    if (hasRepoPlaceholder && !isClassCD) {
      installHint = "目标路径已在命令中使用当前目录（.），请先在终端 cd 到你的项目仓库根目录再执行（不要在 Downloads 目录执行命令，以免规则写进 Downloads）；zip 安装包本身从默认下载目录读取。 " + installHint;
    }

    var staleBadge = isStaleDate(h.verified_at)
      ? ' · <span class="tag warn">超过 180 天待复核</span>'
      : "";
    var docsHref = safeHttpUrl(h.source_url);
    var docsHtml = docsHref
      ? '<a href="' + esc(docsHref) + '" target="_blank" rel="noopener noreferrer" style="color:var(--accent)">官方文档</a>'
      : '官方文档：—';

    var card = el("install-card");
    if (!card) return;
    card.innerHTML =
      rows +
      '<div class="path-row" style="margin-top:12px">' +
        '<span class="path-os">macOS/Linux</span>' +
        '<span class="path-val">' + esc(cmdPosix) + '</span>' +
        '<button class="btn" type="button" data-copy="' + esc(cmdPosix) + '">复制</button>' +
      '</div>' +
      '<div class="path-row">' +
        '<span class="path-os">PowerShell</span>' +
        '<span class="path-val">' + esc(cmdWin) + '</span>' +
        '<button class="btn" type="button" data-copy="' + esc(cmdWin) + '">复制</button>' +
        '<button id="download-host-zip" class="btn btn-accent" type="button" data-action="download-zip">下载 .zip 安装包</button>' +
      '</div>' +
      '<p class="install-meta">' + esc(installHint) + '</p>' +
      '<p class="install-meta">' +
        '核对日期 ' + esc(h.verified_at || "—") + staleBadge + ' · ' + docsHtml + ' · GitHub Releases 可下载全量 dist 压缩包' +
      '</p>';
  }

  /* ── 内容预览（按 budget.field 区分字段级 vs 全文级红标） ── */
  function renderContent(h) {
    var rawLines = getPreviewLines(h.slug);
    var lines = rawLines.length ? rawLines : ["（暂无预览）"];
    var fullText = rawLines.length ? (rawLines.join("\n") + "\n") : "";
    var budget = h.budget || { limit: 0, field: "file", unit: "chars", used: 0 };
    var limit = typeof budget.limit === "number" ? budget.limit : 0;
    var field = budget.field || "file";
    var count = 0;

    var html = lines.map(function (line, i) {
      var isOver = false;
      if (limit > 0) {
        if (field === "description") {
          if (line.indexOf("description:") === 0) {
            isOver = line.slice("description:".length).trim().length > limit;
          }
        } else {
          count += line.length + 1;
          isOver = count > limit;
        }
      }
      return '<div class="ln' + (isOver ? " over" : "") + '">' +
               '<span class="no">' + (i + 1) + '</span>' +
               '<span>' + esc(line) + '</span>' +
             '</div>';
    }).join("");

    var trimmedHtml = "";
    if (h.trimmed && h.trimmed.length) {
      var originals = (typeof TRIMMED_ORIGINALS !== "undefined") ? TRIMMED_ORIGINALS : {};
      var detailBlocks = h.trimmed.map(function (key) {
        var orig = originals[key];
        return orig
          ? '<pre class="code" style="margin-top:8px"><div class="ln"><span>' + esc(orig) + '</span></div></pre>'
          : '<p style="margin:6px 0">已裁剪段：' + esc(key) + '</p>';
      }).join("");
      trimmedHtml = '<details class="trimmed"><summary>为满足预算（' + esc(limit) + ' ' + esc(budget.unit || "") +
        '），编译器自动裁剪：' + esc(h.trimmed.join(", ")) + '（点击展开查看原文）</summary>' +
        '<p style="margin:6px 0">仅裁剪示例/次要备注，六条核心不变式（RBB:INVARIANTS）与硬约束逐字节保留。</p>' +
        detailBlocks + '</details>';
    }

    var dlName = String(h.path || "").split("/").pop() || (h.slug + ".md");
    var card = el("content-card");
    if (!card) return;
    card.innerHTML =
      '<div style="display:flex;justify-content:flex-end;gap:8px;margin-bottom:8px;flex-wrap:wrap">' +
        '<button class="btn" type="button" data-copy="' + esc(fullText) + '">复制完整产物</button>' +
        '<button class="btn" type="button" data-download="' + esc(dlName) + '">下载产物</button>' +
        '<button class="btn" type="button" data-action="download-zip">下载 .zip 安装包</button>' +
      '</div>' +
      '<pre class="code">' + html + '</pre>' + trimmedHtml;
  }

  function computeInvariantsDigest(text) {
    if (typeof RBBStudioCore === "undefined" || typeof RBBStudioCore.sha256Hex !== "function") return "";
    var lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    var bIdx = -1, eIdx = -1;
    for (var i = 0; i < lines.length; i++) {
      var s = lines[i].trim();
      if (bIdx === -1 && /^<!--\s*RBB:INVARIANTS:BEGIN\s*-->$/.test(s)) bIdx = i;
      else if (bIdx !== -1 && /^<!--\s*RBB:INVARIANTS:END\s*-->$/.test(s)) { eIdx = i; break; }
    }
    if (bIdx === -1 || eIdx === -1) return "";
    var inner = lines.slice(bIdx + 1, eIdx).join("\n").trim();
    var norm = inner.split("\n").map(function (ln) { return ln.replace(/\s+$/, ""); }).join("\n");
    return "sha256:" + RBBStudioCore.sha256Hex(norm);
  }

  /* ── 自检块（真实 SHA-256 核验，拒绝假绿） ── */
  function renderVerify(h) {
    var budget = h.budget || { used: 0, limit: 0, field: "—", unit: "" };
    var used = typeof budget.used === "number" ? budget.used : 0;
    var limit = typeof budget.limit === "number" ? budget.limit : 0;
    var pct = limit > 0 ? Math.max(0, Math.min(100, Math.round(used / limit * 100))) : 0;
    var over = limit > 0 && used > limit;
    var manifestSha = h.sha256 || "";
    var manifestBytes = typeof h.bytes === "number" ? h.bytes : 0;
    var previewLines = getPreviewLines(h.slug);
    var previewText = previewLines.length ? (previewLines.join("\n") + "\n") : "";
    var hasCore = typeof RBBStudioCore !== "undefined" && typeof RBBStudioCore.sha256Hex === "function";
    var actualSha = (hasCore && previewText) ? RBBStudioCore.sha256Hex(previewText) : "";
    var actualBytes = (typeof RBBStudioCore !== "undefined" && typeof RBBStudioCore.utf8Bytes === "function")
      ? RBBStudioCore.utf8Bytes(previewText).length
      : previewText.length;

    var shaStatusTag = !actualSha || !manifestSha
      ? '<span class="tag">UNVERIFIED</span>'
      : (actualSha === manifestSha
        ? '<span class="tag ok">PASS</span>'
        : '<span class="tag warn">MISMATCH (' + esc(actualSha.slice(0, 12)) + '…)</span>');
    var bytesStatusTag = !previewText
      ? '<span class="tag">UNVERIFIED</span>'
      : (actualBytes === manifestBytes
        ? '<span class="tag ok">PASS</span>'
        : '<span class="tag warn">MISMATCH (' + esc(actualBytes) + ')</span>');

    var actualInv = previewText ? computeInvariantsDigest(previewText) : "";
    var invStatusTag = !actualInv || !h.invariants_digest
      ? '<span class="tag">UNVERIFIED</span>'
      : (actualInv === h.invariants_digest
        ? '<span class="tag ok">PASS · 逐字节一致</span>'
        : '<span class="tag warn">MISMATCH</span>');

    var fmLabel = h.frontmatter_valid === true
      ? "name / description / 合法"
      : (h.frontmatter_valid === false ? "frontmatter 不合法" : "无需 frontmatter（纯 Markdown/Prompt）");
    var fmClass = h.frontmatter_valid === false ? "warn" : "ok";

    var panel = el("verify-panel");
    if (!panel) return;
    panel.innerHTML =
      '<div class="verify-row">' +
        '<span class="k">字节数</span>' +
        '<span class="v">' + esc(manifestBytes) + ' (实测 ' + esc(actualBytes) + ')</span>' +
        bytesStatusTag +
      '</div>' +
      '<div class="verify-row">' +
        '<span class="k">sha256</span>' +
        '<span class="v">' + esc(manifestSha || "unavailable") + '</span>' +
        shaStatusTag +
        '<button class="btn" type="button" data-copy="' + esc(actualSha || manifestSha) + '">复制</button>' +
      '</div>' +
      '<div class="verify-row">' +
        '<span class="k">invariants</span>' +
        '<span class="v">' + esc(h.invariants_digest || "—") + '</span>' +
        invStatusTag +
      '</div>' +
      '<div class="verify-row">' +
        '<span class="k">' + esc(budget.field || "—") + '</span>' +
        '<span class="bar"><i class="' + (over ? "over" : "") + '" style="width:' + esc(pct) + '%"></i></span>' +
        '<span class="v">' + esc(used) + ' / ' + esc(limit) + ' ' + esc(budget.unit || "") + '</span>' +
        '<span class="tag ' + (over ? "warn" : "ok") + '">' + (over ? "超预算" : "PASS") + '</span>' +
      '</div>' +
      '<div class="verify-row">' +
        '<span class="k">frontmatter</span>' +
        '<span class="v">' + esc(fmLabel) + '</span>' +
        '<span class="tag ' + fmClass + '">' + (h.frontmatter_valid === false ? "FAIL" : "PASS") + '</span>' +
      '</div>';
  }

  /* ── 选中一个宿主 ── */
  function select(slug) {
    var h = getHostsList().filter(function (x) { return x.slug === slug; })[0];
    if (!h) return;
    current = h;
    var searchInput = el("search");
    renderList(searchInput ? searchInput.value : "");
    renderInstall(h);
    renderContent(h);
    renderVerify(h);
    if (typeof window.scrollTo === "function") {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  /* ── 复制（三层兜底，file:// 下也要能用） ── */
  function copyText(text, btn) {
    var safeText = String(text == null ? "" : text);
    var label = btn.getAttribute("data-label") || btn.textContent;
    btn.setAttribute("data-label", label);

    function ok(msg) {
      btn.textContent = msg || "已复制";
      btn.classList.add("copied");
      setTimeout(function () {
        btn.textContent = label;
        btn.classList.remove("copied");
      }, 1400);
    }

    function manual() {
      var cell = btn.parentNode ? btn.parentNode.querySelector(".path-val") : null;
      if (cell && cell.textContent === safeText) {
        var r = document.createRange();
        r.selectNodeContents(cell);
        var sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(r);
        btn.textContent = "已选中，按 Ctrl+C";
        setTimeout(function () { btn.textContent = label; }, 2600);
        return;
      }
      if (typeof window.prompt === "function") {
        window.prompt("请按 Ctrl+C / Cmd+C 复制：", safeText);
        return;
      }
      btn.textContent = "复制失败";
      setTimeout(function () { btn.textContent = label; }, 1400);
    }

    function legacy() {
      var ok2 = false;
      try {
        var ta = document.createElement("textarea");
        ta.value = safeText;
        ta.setAttribute("readonly", "");
        ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;pointer-events:none";
        document.body.appendChild(ta);
        if (typeof ta.focus === "function") {
          try { ta.focus({ preventScroll: true }); } catch (_fe) { ta.focus(); }
        }
        ta.select();
        ta.setSelectionRange(0, safeText.length);
        ok2 = document.execCommand("copy");
        document.body.removeChild(ta);
      } catch (e) {
        ok2 = false;
      }
      if (ok2) { ok(); } else { manual(); }
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(safeText).then(function () {
        ok();
      }).catch(legacy);
    } else {
      legacy();
    }
  }

  /* ── 打包当前宿主产物为离线 .zip ── */
  function downloadHostZip(h, btn) {
    if (!h) return;
    if (typeof RBBStudioCore === "undefined" || !RBBStudioCore.createZipBlob || !RBBStudioCore.downloadBlob) {
      return;
    }
    var lines = getPreviewLines(h.slug);
    var content = lines.length ? (lines.join("\n") + "\n") : "";
    var dlName = String(h.path || "").split("/").pop() || (h.slug + ".md");
    var sha = h.sha256 || RBBStudioCore.sha256Hex(content);
    var previewSha = RBBStudioCore.sha256Hex(content);
    var winPath = (h.paths && h.paths.win) || h.target;
    var macPath = (h.paths && h.paths.mac) || h.target;
    var linuxPath = (h.paths && h.paths.linux) || h.target;

    var installLines = [
      "reuse-before-build Offline Host Pack",
      "====================================",
      "Host: " + h.name + " (" + h.slug + ")",
      "Class / Variant: " + h.class + " / " + h.variant,
      "Artifact File: " + dlName,
      "Target Path: " + h.target,
      "  - Windows: " + winPath,
      "  - macOS:   " + macPath,
      "  - Linux:   " + linuxPath,
      "Compiled SHA-256: " + sha,
      "Preview SHA-256:  " + previewSha,
      "Verified At: " + (h.verified_at || "—"),
      "Source Docs: " + (h.source_url || "—")
    ];
    var files = {};
    files[dlName] = content;
    if (h.variant === "skill_dir") {
      var refKeys = (typeof SKILL_REFERENCES !== "undefined" && SKILL_REFERENCES) ? Object.keys(SKILL_REFERENCES).sort() : [];
      if (refKeys.length) {
        refKeys.forEach(function (relPath) { files[relPath] = SKILL_REFERENCES[relPath]; });
        installLines.push(
          "",
          "Included references/ (" + refKeys.length + " files):",
          "  " + refKeys.join("\n  "),
          "The compiled rule file and its references/ files are all bundled in this offline ZIP."
        );
      } else {
        installLines.push(
          "",
          "NOTE: references/ data not loaded; download GitHub Release `reuse-before-build-dist-v*.zip` for full references/."
        );
      }
    }
    installLines.push("");
    var installTxt = installLines.join("\n");
    files["INSTALL.txt"] = installTxt;

    var blob = RBBStudioCore.createZipBlob(files);
    RBBStudioCore.downloadBlob(h.slug + "-rbb-pack.zip", blob);

    if (btn) {
      var label = btn.getAttribute("data-label") || btn.textContent;
      btn.setAttribute("data-label", label);
      btn.textContent = "已下载 .zip";
      btn.classList.add("copied");
      setTimeout(function () {
        btn.textContent = label;
        btn.classList.remove("copied");
      }, 1400);
    }
  }

  /* ── 事件绑定 ── */
  document.addEventListener("click", function (e) {
    var modeBtn = e.target.closest ? e.target.closest("#ui-mode-switch [data-ui-mode], [data-switch-ui-mode]") : null;
    if (modeBtn) {
      var nextMode = modeBtn.getAttribute("data-ui-mode") || modeBtn.getAttribute("data-switch-ui-mode");
      applyUiMode(nextMode, true);
      return;
    }

    var item = e.target.closest ? e.target.closest(".host-item") : null;
    if (item) { select(item.getAttribute("data-slug")); return; }

    var zipBtn = e.target.closest ? e.target.closest("[data-action='download-zip'], #download-host-zip") : null;
    if (zipBtn && current) {
      downloadHostZip(current, zipBtn);
      return;
    }

    var btn = e.target.closest ? e.target.closest("[data-copy]") : null;
    if (btn) { copyText(btn.getAttribute("data-copy"), btn); return; }

    var dl = e.target.closest ? e.target.closest("[data-download]") : null;
    if (dl && current) {
      var raw = getPreviewLines(current.slug);
      var content = raw.length ? (raw.join("\n") + "\n") : "";
      var fileName = dl.getAttribute("data-download") || (current.slug + ".md");
      var blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
      if (typeof RBBStudioCore !== "undefined" && typeof RBBStudioCore.downloadBlob === "function") {
        RBBStudioCore.downloadBlob(fileName, blob);
      } else {
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = fileName;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
      }
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" && e.key !== " ") return;
    var item = e.target.closest ? e.target.closest(".host-item") : null;
    if (item) {
      e.preventDefault();
      select(item.getAttribute("data-slug"));
    }
  });

  var searchInput = el("search");
  if (searchInput) {
    searchInput.addEventListener("input", function (e) {
      renderList(e.target.value);
    });
  }

  var quickBtn = el("quick-paste-btn");
  var quickDrawer = el("quick-paste-drawer");
  if (quickBtn && quickDrawer) {
    quickBtn.addEventListener("click", function () {
      var willOpen = quickDrawer.style.display === "none";
      quickDrawer.style.display = willOpen ? "block" : "none";
      quickBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
  }
  if (typeof QUICK_PROMPTS !== "undefined") {
    var btnZh = el("copy-quick-zh");
    var btnEn = el("copy-quick-en");
    if (btnZh) btnZh.addEventListener("click", function () { copyText(QUICK_PROMPTS.zh, btnZh); });
    if (btnEn) btnEn.addEventListener("click", function () { copyText(QUICK_PROMPTS.en, btnEn); });
  }

  /* ── 初始化 ── */
  applyUiMode(resolveInitialUiMode(), false);
  var hostsList = getHostsList();
  renderList("");
  if (hostsList.length) select(hostsList[0].slug);
})();
