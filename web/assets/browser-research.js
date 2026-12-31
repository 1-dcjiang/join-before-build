/* Zero-dependency browser research, scoring, verdict & recheck engine for join-before-build.
 * Exports window.RBBBrowserResearch (zero network calls on load):
 *   expandNeedKeywords, buildSearchQuery, buildManualChecklist, scoreCandidate,
 *   decideVerdict, buildVerdictMarkdown, parseVerdictMarkdown, runResearch, recheckVerdictMarkdown
 */
(function (root) {
  "use strict";

  var MARKER_FENCE_RE = /<!--\s*RBB:VERDICT:BEGIN\s*-->\s*```(?:json)?\s*([\s\S]*?)\s*```\s*<!--\s*RBB:VERDICT:END\s*-->/g;
  var MARKER_SERVER_RE = /<!--\s*RBB:VERDICT:JSON:BEGIN\s*([\s\S]*?)\s*RBB:VERDICT:JSON:END\s*-->/g;
  var MARKER_RE = /<!--\s*RBB:VERDICT:JSON\s+([\s\S]*?)\s*-->/g;
  var PERMISSIVE_LC = Object.create(null);
  ["mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "unlicense", "0bsd", "cc0-1.0"].forEach(function (k) {
    PERMISSIVE_LC[k] = 2;
  });
  var INVALID_LICENSE_LC = Object.create(null);
  ["unavailable", "noassertion", "none", "unlicensed", "other", "proprietary"].forEach(function (k) {
    INVALID_LICENSE_LC[k] = 1;
  });
  var DAY_MS = 86400000;
  var CJK_SEG_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+/g;
  var CJK_CHAR_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
  var STOPWORDS = Object.create(null);
  [
    "the", "and", "for", "with", "that", "this", "from", "into",
    "to", "a", "an", "of", "in", "on", "is", "are", "be", "by",
    "as", "or", "my", "me", "make", "build", "create", "write",
    "tool", "app", "want", "need", "help"
  ].forEach(function (w) { STOPWORDS[w] = 1; });
  var QUERY_STOPWORDS = Object.create(null);
  [
    "verify", "existing", "solutions", "structured", "checks", "before",
    "generating", "new", "interactive", "zero", "dependency", "opens",
    "directly", "minimal", "ready", "instant", "local", "installation",
    "automate", "multi", "step", "clear", "please", "using", "simple",
    "quick", "super", "long", "run", "use", "without"
  ].forEach(function (w) { QUERY_STOPWORDS[w] = 1; });
  var CONNECTOR_STOPWORDS = Object.create(null);
  [
    "the", "and", "or", "for", "with", "to", "a", "an",
    "of", "in", "on", "from", "into", "by", "as"
  ].forEach(function (w) { CONNECTOR_STOPWORDS[w] = 1; });
  var SECONDARY_TOOL_HINTS = Object.create(null);
  ["ffmpeg", "obsidian"].forEach(function (w) { SECONDARY_TOOL_HINTS[w] = 1; });
  var ZH_EN_HINTS = Object.create(null);
  [
    ["番茄钟", ["pomodoro", "timer"]],
    ["喝水", ["water", "reminder"]],
    ["提醒", ["reminder", "notification"]],
    ["周报", ["weekly", "report"]],
    ["日报", ["daily", "report"]],
    ["记账", ["budget", "finance", "expense"]],
    ["笔记", ["notes", "markdown", "obsidian"]],
    ["视频", ["video", "ffmpeg"]],
    ["剪辑", ["clip", "editor"]],
    ["同步", ["sync", "backup"]],
    ["插件", ["plugin", "extension"]],
    ["爬虫", ["crawler", "scraper"]],
    ["翻译", ["translate", "i18n"]],
    ["搜索", ["search", "index"]],
    ["日程", ["calendar", "schedule"]],
    ["待办", ["todo", "task"]],
    ["表格", ["table", "spreadsheet"]],
    ["图表", ["chart", "dashboard"]],
    ["表单", ["form", "builder"]],
    ["聊天", ["chat", "bot"]],
    ["监控", ["monitor", "metrics"]],
    ["代理", ["proxy", "gateway"]],
    ["压缩", ["compress", "optimizer"]],
    ["自动化", ["automation", "workflow"]],
    ["审计", ["audit", "review"]],
    ["安全", ["security", "scanner"]],
    ["许可", ["license", "spdx"]],
    ["工作流", ["workflow", "pipeline"]],
    ["密码", ["password", "vault"]],
    ["天气", ["weather"]],
    ["计算器", ["calculator"]],
    ["倒计时", ["countdown", "timer"]],
    ["时钟", ["clock", "timer"]],
    ["文档", ["docs", "documentation"]],
    ["图片", ["image", "photo"]],
    ["照片", ["photo", "image"]],
    ["切片", ["scene", "split"]],
    ["切分", ["scene", "split"]],
    ["场景", ["scene", "detect"]],
    ["字幕", ["subtitle", "srt"]],
    ["去重", ["dedup", "duplicate"]],
    ["重复", ["duplicate", "dedup"]],
    ["压测", ["load", "benchmark", "http"]],
    ["并发", ["concurrent", "benchmark"]],
    ["清除", ["strip", "remove"]],
    ["清理", ["clean", "strip"]],
    ["合并", ["merge"]],
    ["拆分", ["split"]],
    ["对比", ["diff", "compare"]],
    ["差异", ["diff", "compare"]],
    ["导入", ["import", "loader"]],
    ["对齐", ["format", "align"]],
    ["格式化", ["format", "formatter"]],
    ["重命名", ["rename"]],
    ["改名", ["rename"]],
    ["定时", ["cron", "schedule"]],
    ["触发", ["cron", "schedule"]],
    ["音频", ["audio", "music"]],
    ["下载", ["downloader"]],
    ["书签", ["bookmark"]]
  ].forEach(function (pair) { ZH_EN_HINTS[pair[0]] = pair[1]; });
  var GITHUB_REPO_RE = /^([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))\/((?!\.{1,2}$)[A-Za-z0-9._-]+)$/;

  function cleanStr(v, fallback) {
    var s = v == null ? "" : String(v).trim();
    return s || (fallback !== undefined ? fallback : "");
  }

  function safeHttpUrl(u) {
    var s = cleanStr(u);
    if (!s || !/^https?:\/\//i.test(s)) return "";
    try {
      var parsed = new URL(s);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
      return parsed.href.replace(/\(/g, "%28").replace(/\)/g, "%29");
    } catch (_e) {
      return "";
    }
  }

  function sanitizeMdText(v) {
    return cleanStr(v)
      .replace(/[\r\n]+/g, " ")
      .replace(/<!--/g, "&lt;!--")
      .replace(/-->/g, "--&gt;");
  }

  function sanitizeMdCell(v) {
    return sanitizeMdText(v).replace(/\|/g, "/");
  }

  function cleanQueryText(need) {
    return cleanStr(need)
      .replace(/[\r\n\t]+/g, " ")
      .replace(/[:'"()[\]{}<>/\\;,!?|&*~^=+`@#$%]+/g, " ")
      .replace(/[\u3000-\u303f\uff00-\uffef]+/g, " ")
      .replace(/(?:^|\s)[.-]+|[.-]+(?=\s|$)/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function isQueryStopToken(tok, useQueryStopwords) {
    var lc = cleanStr(tok).toLowerCase();
    if (!lc) return true;
    if (STOPWORDS[lc] || (useQueryStopwords && QUERY_STOPWORDS[lc])) return true;
    if (lc.indexOf("-") !== -1 || lc.indexOf("_") !== -1) {
      var parts = lc.split(/[_-]+/).filter(Boolean);
      if (parts.length > 1 && parts.every(function (p) {
        return Boolean(STOPWORDS[p] || (useQueryStopwords && QUERY_STOPWORDS[p]));
      })) {
        return true;
      }
    }
    return false;
  }

  // Suffix required so pure numbers (2048/360) and domain terms 4K/5G are kept; parity with research.py/retrieval.py.
  var QUANTIFIER_TOKEN_RE = /^\d+(?:\.\d+)?(?:b|kb|mb|gb|tb|pb|kib|mib|gib|tib|ms|us|ns|s|sec|secs|min|mins|hr|hrs|day|days|px|pt|dp|dpi|ppi|hz|khz|mhz|ghz|fps|bps|kbps|mbps|gbps|p)\+?$/i;
  var SPACED_QUANTIFIER_RE = /(^|[^A-Za-z0-9_.-])\d+(?:\.\d+)?\s+(?:b|byte|bytes|kb|mb|gb|tb|pb|kib|mib|gib|tib|ms|us|ns|s|sec|secs|second|seconds|min|mins|minute|minutes|hr|hrs|hour|hours|day|days|week|weeks|month|months|year|years|px|pt|dp|dpi|ppi|hz|khz|mhz|ghz|fps|bps|kbps|mbps|gbps|p)\+?(?![A-Za-z0-9_-])/gi;
  var DOMAIN_NUMERIC_TOKENS = Object.create(null);
  ["2048", "360"].forEach(function (w) { DOMAIN_NUMERIC_TOKENS[w] = 1; });
  var PURE_DIGITS_RE = /^[0-9]+$/;

  function isConnectorStopToken(tok) {
    var lc = cleanStr(tok).toLowerCase();
    if (!lc) return true;
    return Boolean(CONNECTOR_STOPWORDS[lc]);
  }

  function isQuantifierToken(tok) {
    var lc = cleanStr(tok).toLowerCase();
    return Boolean(lc) && QUANTIFIER_TOKEN_RE.test(lc);
  }

  function isBareCountToken(tok) {
    var lc = cleanStr(tok).toLowerCase();
    return Boolean(lc) && PURE_DIGITS_RE.test(lc) && !DOMAIN_NUMERIC_TOKENS[lc];
  }

  function stripSpacedQuantifiers(text) {
    return cleanStr(text)
      .replace(SPACED_QUANTIFIER_RE, "$1 ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function selectConciseTerms(entryValidTerms, termFreq, englishTerms, maxTerms) {
    var picked = [];
    var pickedSet = Object.create(null);
    for (var i = 0; i < entryValidTerms.length && picked.length < maxTerms; i += 1) {
      var group = entryValidTerms[i];
      var best = "";
      var bestFreq = -1;
      for (var j = 0; j < group.length; j += 1) {
        var cand = group[j];
        if (pickedSet[cand]) continue;
        var freq = termFreq[cand] || 0;
        if (freq > bestFreq) {
          best = cand;
          bestFreq = freq;
        }
      }
      if (best) {
        pickedSet[best] = 1;
        picked.push(best);
      }
    }
    if (picked.length < maxTerms) {
      for (var pass = 0; pass < 2 && picked.length < maxTerms; pass += 1) {
        for (var k = 0; k < englishTerms.length && picked.length < maxTerms; k += 1) {
          var t = englishTerms[k];
          if (pickedSet[t]) continue;
          if (pass === 0 && SECONDARY_TOOL_HINTS[t]) continue;
          pickedSet[t] = 1;
          picked.push(t);
        }
      }
    }
    return picked;
  }

  function expandNeedKeywords(need) {
    var rawNeed = cleanStr(need);
    var cleaned = cleanQueryText(rawNeed);
    var stripped = stripSpacedQuantifiers(cleaned);
    var hasCjk = CJK_CHAR_RE.test(cleaned);
    var words = cleaned ? cleaned.split(" ").filter(Boolean) : [];
    var strippedWords = stripped ? stripped.split(" ").filter(Boolean) : [];
    var wordCount = words.length;
    var isLongSentence = wordCount > 6 || cleaned.length > 60;
    var useQueryStop = isLongSentence;

    var positioned = [];
    var asciiRe = /[A-Za-z0-9][A-Za-z0-9_+-]*/g;
    var m;
    while ((m = asciiRe.exec(stripped)) !== null) {
      // Keep dot-splitting for filenames (bookmarks.html -> bookmarks + html); skip pure-digit
      // integer parts of decimals ("44" in "44.1khz") to match server/research.py.
      if (PURE_DIGITS_RE.test(m[0]) && /^\.\d+/.test(stripped.slice(m.index + m[0].length))) continue;
      positioned.push({ index: m.index, priority: 0, terms: [m[0]], isAscii: true });
    }
    if (hasCjk) {
      var zhKeys = Object.keys(ZH_EN_HINTS);
      for (var i = 0; i < zhKeys.length; i += 1) {
        var zk = zhKeys[i];
        var pos = stripped.indexOf(zk);
        if (pos !== -1) {
          positioned.push({ index: pos, priority: -zk.length, terms: ZH_EN_HINTS[zk], isAscii: false });
        }
      }
    }
    positioned.sort(function (a, b) {
      if (a.index !== b.index) return a.index - b.index;
      return a.priority - b.priority;
    });

    var seen = Object.create(null);
    var englishTerms = [];
    var nonQuantAsciiTerms = [];
    var nonQuantAsciiSeen = Object.create(null);
    var termFreq = Object.create(null);
    var entryValidTerms = [];
    for (var j = 0; j < positioned.length; j += 1) {
      var entry = positioned[j];
      var validForEntry = [];
      var entrySeen = Object.create(null);
      for (var k = 0; k < entry.terms.length; k += 1) {
        var term = entry.terms[k];
        var lc = term.toLowerCase();
        if (entry.isAscii) {
          if (isQuantifierToken(term) || isBareCountToken(term)) continue;
          if (!nonQuantAsciiSeen[lc]) {
            nonQuantAsciiSeen[lc] = 1;
            nonQuantAsciiTerms.push(lc);
          }
          if (isConnectorStopToken(term)) continue;
          if (isLongSentence || hasCjk) {
            if (term.length < 2 || isQueryStopToken(term, useQueryStop)) continue;
          }
        }
        if (!entrySeen[lc]) {
          entrySeen[lc] = 1;
          termFreq[lc] = (termFreq[lc] || 0) + 1;
          validForEntry.push(lc);
        }
        if (seen[lc]) continue;
        seen[lc] = 1;
        englishTerms.push(lc);
      }
      if (validForEntry.length > 0) {
        entryValidTerms.push(validForEntry);
      }
    }
    if (!hasCjk && !isLongSentence && englishTerms.length === 0) {
      if (nonQuantAsciiTerms.length > 0) {
        englishTerms = nonQuantAsciiTerms.slice();
      } else {
        var origAsciiSeen = Object.create(null);
        var origAsciiRe = /[A-Za-z0-9][A-Za-z0-9_+-]*/g;
        var om;
        while ((om = origAsciiRe.exec(cleaned)) !== null) {
          if (PURE_DIGITS_RE.test(om[0]) && /^\.\d+/.test(cleaned.slice(om.index + om[0].length))) continue;
          var olc = om[0].toLowerCase();
          if (!origAsciiSeen[olc]) {
            origAsciiSeen[olc] = 1;
            englishTerms.push(olc);
          }
        }
      }
    }

    var MAX_CORE_TERMS = 5;
    var MAX_CONCISE_TERMS = 3;
    var coreQuery = cleaned;
    if (hasCjk && englishTerms.length > 0) {
      if (englishTerms.length >= 4) {
        coreQuery = selectConciseTerms(entryValidTerms, termFreq, englishTerms, MAX_CONCISE_TERMS).join(" ");
      } else {
        coreQuery = englishTerms.join(" ");
      }
    } else if (isLongSentence) {
      if (englishTerms.length > 0) {
        coreQuery = englishTerms.slice(0, MAX_CORE_TERMS).join(" ");
      } else {
        var fallbackParts = strippedWords.filter(function (w) { return !isQuantifierToken(w) && !isBareCountToken(w) && !isQueryStopToken(w, false); });
        if (!fallbackParts.length) fallbackParts = strippedWords.filter(function (w) { return !isQuantifierToken(w) && !isBareCountToken(w); });
        if (!fallbackParts.length) fallbackParts = words;
        coreQuery = fallbackParts.slice(0, MAX_CORE_TERMS).join(" ");
      }
    } else if (!hasCjk && words.length > 0) {
      var shortTerms = strippedWords.map(function (w) { return w.toLowerCase(); });
      var origShortTerms = words.map(function (w) { return w.toLowerCase(); });
      var nonQuantShort = shortTerms.filter(function (w) { return !isQuantifierToken(w) && !isBareCountToken(w); });
      var strippedShort = nonQuantShort.filter(function (w) { return !isConnectorStopToken(w); });
      var chosenShort = strippedShort.length ? strippedShort : (nonQuantShort.length ? nonQuantShort : (shortTerms.length ? shortTerms : origShortTerms));
      if (chosenShort.length >= 4) {
        coreQuery = chosenShort.slice(0, MAX_CONCISE_TERMS).join(" ");
      } else {
        coreQuery = chosenShort.join(" ");
      }
    }

    return {
      rawNeed: rawNeed,
      coreQuery: coreQuery,
      englishTerms: englishTerms,
      hasCjk: hasCjk,
      isLongSentence: isLongSentence,
      wordCount: wordCount
    };
  }

  function buildSearchQuery(need, maxLen) {
    var limit = maxLen || 64;
    var info = expandNeedKeywords(need);
    var base = info.coreQuery;
    if (!base) return "reuse";
    if (base.length <= limit) return base;

    var parts = base.split(" ").filter(Boolean);
    var filtered = parts.filter(function (tok) {
      return !isQueryStopToken(tok, info.isLongSentence);
    });
    var chosen = filtered.length ? filtered : parts;
    var acc = [];
    var len = 0;
    for (var i = 0; i < chosen.length; i += 1) {
      var piece = chosen[i];
      if (!acc.length && piece.length > limit) {
        return piece.slice(0, limit).trim() || "reuse";
      }
      var addLen = (acc.length ? 1 : 0) + piece.length;
      if (len + addLen > limit) break;
      acc.push(piece);
      len += addLen;
    }
    return acc.join(" ").trim() || base.slice(0, limit).trim() || "reuse";
  }

  function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }

  function extractNeedTokens(text) {
    var rawLower = cleanStr(text).toLowerCase();
    var lower = stripSpacedQuantifiers(rawLower);
    var seen = Object.create(null);
    var ascii = [];
    var cjk = [];
    var tokRe = /[a-z0-9][a-z0-9_-]*/g;
    var m;
    while ((m = tokRe.exec(lower)) !== null) {
      var tok = m[0];
      if (PURE_DIGITS_RE.test(tok) && /^\.\d+/.test(lower.slice(m.index + tok.length))) continue;
      var sub = tok.split(/[_-]+/).filter(Boolean);
      var candidates = sub.length > 1 ? [tok].concat(sub) : [tok];
      candidates.forEach(function (piece) {
        if (STOPWORDS[piece] || isQuantifierToken(piece) || isBareCountToken(piece) || piece.length < 2 || seen["a:" + piece]) return;
        seen["a:" + piece] = 1;
        ascii.push(piece);
      });
    }
    var cjkSegs = rawLower.match(CJK_SEG_RE) || [];
    cjkSegs.forEach(function (seg) {
      if (seg.length === 1) {
        if (!seen["c:" + seg]) { seen["c:" + seg] = 1; cjk.push(seg); }
      } else {
        for (var i = 0; i < seg.length - 1; i += 1) {
          var bg = seg.slice(i, i + 2);
          if (!seen["c:" + bg]) { seen["c:" + bg] = 1; cjk.push(bg); }
        }
      }
    });
    return {
      ascii: ascii,
      cjk: cjk,
      all: ascii.concat(cjk),
      hasCjk: CJK_CHAR_RE.test(rawLower)
    };
  }

  function daysSince(iso) {
    if (!iso || iso === "unavailable") return null;
    var ms = Date.parse(iso);
    return isNaN(ms) ? null : Math.max(0, Math.floor((Date.now() - ms) / DAY_MS));
  }

  function pickLicense(raw) {
    if (!raw) return "unavailable";
    if (typeof raw === "string") return cleanStr(raw, "unavailable");
    return cleanStr(raw.spdx_id || raw.key || raw.name, "unavailable");
  }

  function scoreLicenseVal(lic) {
    var key = cleanStr(lic).toLowerCase();
    if (!key || INVALID_LICENSE_LC[key]) return 0;
    if (PERMISSIVE_LC[key]) return PERMISSIVE_LC[key];
    return 1;
  }

  function resolveFetch(opts) {
    if (opts && typeof opts.fetchImpl === "function") return opts.fetchImpl;
    return typeof root.fetch === "function" ? root.fetch.bind(root) : null;
  }

  function ghHeaders(token) {
    var h = { Accept: "application/vnd.github+json" };
    if (cleanStr(token)) h.Authorization = "Bearer " + cleanStr(token);
    return h;
  }

  function getHeader(res, name) {
    if (!res || !res.headers) return "";
    if (typeof res.headers.get === "function") return String(res.headers.get(name) || "");
    var target = name.toLowerCase();
    var keys = Object.keys(res.headers);
    for (var i = 0; i < keys.length; i += 1) {
      if (keys[i].toLowerCase() === target) return String(res.headers[keys[i]] || "");
    }
    return "";
  }

  async function fetchJson(fetchFn, url, headers, opts) {
    if (!fetchFn) throw new Error("fetch unavailable");
    var o = opts || {};
    var timeoutMs = (typeof o.timeoutMs === "number" && o.timeoutMs > 0) ? o.timeoutMs : 10000;
    var fetchInit = { method: "GET", headers: headers || {} };
    var controller = null;
    var timer = null;
    var onAbort = null;
    if (typeof AbortController !== "undefined") {
      controller = new AbortController();
      fetchInit.signal = controller.signal;
      if (o.signal) {
        if (o.signal.aborted) {
          controller.abort();
        } else if (typeof o.signal.addEventListener === "function") {
          onAbort = function () { controller.abort(); };
          o.signal.addEventListener("abort", onAbort, { once: true });
        }
      }
      if (typeof setTimeout === "function") {
        timer = setTimeout(function () { controller.abort(); }, timeoutMs);
      }
    }
    var res;
    try {
      res = await fetchFn(url, fetchInit);
    } finally {
      if (timer != null && typeof clearTimeout === "function") clearTimeout(timer);
      if (onAbort && o.signal && typeof o.signal.removeEventListener === "function") {
        o.signal.removeEventListener("abort", onAbort);
      }
    }
    if (!res || !res.ok) {
      var status = res ? res.status : "error";
      var rem = getHeader(res, "x-ratelimit-remaining");
      var isRateLimited = status === 429 || (status === 403 && rem === "0");
      var err = new Error(isRateLimited ? ("rate-limited (HTTP " + status + ")") : ("HTTP " + status));
      err.status = status;
      err.rateLimited = isRateLimited;
      throw err;
    }
    try {
      return await res.json();
    } catch (_e) {
      throw new Error("Invalid JSON response");
    }
  }

  function buildManualChecklist(need) {
    var raw = cleanStr(need, "open source library").replace(/[\r\n]+/g, " ").slice(0, 200).trim() || "open source library";
    var q = encodeURIComponent(raw);
    return [
      { id: "github-repos", label: "GitHub Repos", url: "https://github.com/search?q=" + q + "&type=repositories" },
      { id: "github-code", label: "GitHub Code", url: "https://github.com/search?q=" + q + "&type=code" },
      { id: "github-issues", label: "GitHub Issues", url: "https://github.com/search?q=" + q + "&type=issues" },
      { id: "npm", label: "npm", url: "https://www.npmjs.com/search?q=" + q },
      { id: "pypi", label: "PyPI", url: "https://pypi.org/search/?q=" + q },
      { id: "hacker-news", label: "Hacker News", url: "https://hn.algolia.com/?q=" + q },
      { id: "official-docs", label: "Official Docs", url: "https://duckduckgo.com/?q=" + encodeURIComponent(raw + " official documentation") }
    ];
  }

  function scoreCandidate(repo, need) {
    var r = repo || {};
    var fullName = cleanStr(r.full_name || r.repo || r.name, "unavailable");
    var url = safeHttpUrl(r.html_url || r.url);
    var starsNum = typeof r.stargazers_count === "number" ? r.stargazers_count : (typeof r.stars === "number" ? r.stars : null);
    var stars = starsNum != null ? starsNum : "unavailable";
    var pushedAt = cleanStr(r.pushed_at || r.updated_at, "unavailable");
    var license = pickLicense(r.license);
    var openIssuesNum = typeof r.open_issues_count === "number" ? r.open_issues_count : (typeof r.open_issues === "number" ? r.open_issues : null);
    var openIssues = openIssuesNum != null ? openIssuesNum : "unavailable";
    var archived = r.archived === true;
    var prsWelcome = typeof r.prs_welcome === "boolean" ? r.prs_welcome : "unavailable";

    var ageDays = daysSince(pushedAt);
    var activity = (archived || ageDays == null || ageDays > 365) ? 0 : (ageDays <= 90 ? 2 : 1);
    var responsiveness = 0;
    if (archived || r.has_issues === false) {
      responsiveness = 0;
    } else if (prsWelcome === true && activity === 2) {
      responsiveness = 2;
    } else if (openIssuesNum != null && starsNum != null) {
      var ratio = openIssuesNum / Math.max(starsNum, 10);
      responsiveness = (ageDays != null && ageDays <= 90 && ratio < 0.15) ? 2 : ((ratio < 0.5 || (ageDays != null && ageDays <= 180)) ? 1 : 0);
    } else if (openIssuesNum != null) {
      responsiveness = (openIssuesNum <= 200 && (ageDays == null || ageDays <= 180)) ? 1 : 0;
    } else if (ageDays != null && ageDays <= 180) {
      responsiveness = 1;
    }

    var licenseScore = scoreLicenseVal(license);
    var hasContrib = r.has_contributing === true;
    var contribution = archived ? 0
      : ((prsWelcome === true && (hasContrib || r.has_issues === true) && !r.fork) ? 2
        : ((prsWelcome === true || hasContrib) ? 1 : 0));

    var repoTextRaw = [fullName, cleanStr(r.description), Array.isArray(r.topics) ? r.topics.join(" ") : ""].join(" ");
    var hay = [repoTextRaw, cleanStr(r.language)].join(" ").toLowerCase();
    var hayAsciiSet = Object.create(null);
    (hay.match(/[a-z0-9][a-z0-9_-]*/g) || []).forEach(function (w) { hayAsciiSet[w] = 1; });
    (hay.match(/[a-z0-9]+/g) || []).forEach(function (w) { hayAsciiSet[w] = 1; });

    var needInfo = extractNeedTokens(need);
    var cleanedNeed = cleanStr(need);
    var asciiHits = 0;
    var cjkHits = 0;
    needInfo.ascii.forEach(function (t) { if (hayAsciiSet[t]) asciiHits += 1; });
    needInfo.cjk.forEach(function (t) { if (hay.indexOf(t) !== -1) cjkHits += 1; });
    var hits = asciiHits + cjkHits;
    var needHasCjk = needInfo.hasCjk;
    var haystackHasCjk = CJK_CHAR_RE.test(repoTextRaw);

    var fitStatus = "ok";
    var fit;
    var fitEvidence = "";
    if (!cleanedNeed) {
      fit = 1;
      fitEvidence = "no need keywords supplied; baseline fit=1";
    } else if (needHasCjk && !haystackHasCjk && hits === 0) {
      fitStatus = "unavailable";
      fit = "unavailable";
      fitEvidence = "unavailable: 中文需求对比纯英文仓库，请人工核对匹配度";
    } else if (needHasCjk && !haystackHasCjk && asciiHits > 0) {
      fit = (asciiHits / needInfo.ascii.length) >= 0.5 ? 2 : 1;
      fitEvidence = "matched " + asciiHits + "/" + needInfo.ascii.length + " ascii terms";
    } else if (!needInfo.all.length) {
      fit = 0;
      fitEvidence = "matched 0/0 meaningful terms (stopwords only)";
    } else {
      fit = (hits / needInfo.all.length) >= 0.5 ? 2 : (hits > 0 ? 1 : 0);
      fitEvidence = "matched " + hits + "/" + needInfo.all.length + " terms";
    }

    var quality = (archived || starsNum == null) ? 0 : ((starsNum >= 200 && ageDays != null && ageDays <= 180 && cleanStr(r.description)) ? 2 : ((starsNum >= 20 || cleanStr(r.description)) ? 1 : 0));

    var scores = { activity: activity, responsiveness: responsiveness, license: licenseScore, contribution: contribution, fit: fit, quality: quality };
    var gate = (r.code_inspected === true && /^(green|yellow|red)$/.test(cleanStr(r.gate)))
      ? cleanStr(r.gate)
      : (archived ? "red" : "unavailable");

    var evidence = {
      activity: archived ? ("archived=true, pushed_at=" + pushedAt) : (ageDays == null ? "pushed_at=unavailable" : ("pushed_at=" + pushedAt + " (" + ageDays + "d ago)")),
      responsiveness: archived ? "archived repository" : (r.has_issues === false ? "has_issues=false" : ("open_issues=" + String(openIssues) + ", prs_welcome=" + String(prsWelcome))),
      license: license === "unavailable" ? "license=unavailable" : (license + " (score=" + licenseScore + ")"),
      contribution: archived ? "archived=true" : ("has_contributing=" + String(hasContrib) + ", prs_welcome=" + String(prsWelcome)),
      fit: fitEvidence,
      quality: "stars=" + String(stars) + (archived ? ", archived=true" : "") + (r.language ? (", lang=" + r.language) : "")
    };

    return {
      repo: fullName, url: url, stars: stars, pushed_at: pushedAt, license: license,
      open_issues: openIssues, prs_welcome: prsWelcome, fit_status: fitStatus, scores: scores, gate: gate, evidence: evidence
    };
  }

  function numVal(v) {
    return typeof v === "number" && !isNaN(v) ? v : 0;
  }

  function sumScores(s) {
    return !s ? 0 : numVal(s.activity) + numVal(s.responsiveness) + numVal(s.license) + numVal(s.contribution) + numVal(s.fit) + numVal(s.quality);
  }

  function getFitTier(c, s) {
    var f = s && s.fit;
    if (typeof f === "number" && f >= 1) return 2;
    if ((c && c.fit_status === "unavailable") || f === "unavailable") return 1;
    return 0;
  }

  function formatEvidenceText(ev) {
    if (!ev) return "";
    if (typeof ev === "string") return ev;
    if (typeof ev === "object") {
      return Object.keys(ev).map(function (k) {
        return k + ": " + cleanStr(ev[k]);
      }).join("; ");
    }
    return cleanStr(ev);
  }

  function rankCandidates(list) {
    var order = { green: 3, yellow: 2, unavailable: 1, red: 0 };
    return (list || []).slice().sort(function (a, b) {
      var aScores = (a && a.scores) || {};
      var bScores = (b && b.scores) || {};
      var aLic = (typeof aScores.license === "number" && aScores.license >= 1) ? 1 : 0;
      var bLic = (typeof bScores.license === "number" && bScores.license >= 1) ? 1 : 0;
      if (bLic !== aLic) return bLic - aLic;

      var aFitTier = getFitTier(a, aScores);
      var bFitTier = getFitTier(b, bScores);
      if (bFitTier !== aFitTier) return bFitTier - aFitTier;

      var aGate = Object.prototype.hasOwnProperty.call(order, a && a.gate) ? order[a.gate] : 0;
      var bGate = Object.prototype.hasOwnProperty.call(order, b && b.gate) ? order[b.gate] : 0;
      if (bGate !== aGate) return bGate - aGate;

      var diffTotal = sumScores(bScores) - sumScores(aScores);
      if (diffTotal !== 0) return diffTotal;

      var aFitNum = typeof aScores.fit === "number" ? aScores.fit : -1;
      var bFitNum = typeof bScores.fit === "number" ? bScores.fit : -1;
      if (bFitNum !== aFitNum) return bFitNum - aFitNum;

      var aStars = typeof (a && a.stars) === "number" ? a.stars : -1;
      var bStars = typeof (b && b.stars) === "number" ? b.stars : -1;
      return bStars - aStars;
    });
  }

  function hasPluginHint(c) {
    var hay = [cleanStr(c && c.repo), formatEvidenceText(c && c.evidence)].join(" ").toLowerCase();
    return /\b(plugin|plugins|extension|extensions|addon|theme|sdk|hooks)\b/.test(hay);
  }

  function decideVerdict(candidates, need, opts) {
    var ranked = rankCandidates(candidates);
    var cleanedNeed = cleanStr(need);
    var label = cleanedNeed || "the requested capability";
    var o = opts || {};
    var rounds = o.rounds || {};
    var hasRoundError = Object.keys(rounds).some(function (k) {
      return rounds[k] && rounds[k].status && rounds[k].status !== "ok";
    });
    var hasWarnings = Array.isArray(o.warnings) && o.warnings.length > 0;
    var r1Failed = o.round1Ok === false || Boolean(o.searchFailed) ||
      (rounds.github && rounds.github.status !== "ok") ||
      (rounds.round1_github_repos && rounds.round1_github_repos.status !== "ok");
    var searchPartialOrFailed = Boolean(o.searchFailed) || hasWarnings || r1Failed || hasRoundError || (o.searchComplete === false);
    var isCjkNeed = CJK_CHAR_RE.test(cleanedNeed);
    var isLongSentenceNeed = cleanedNeed.split(/\s+/).filter(Boolean).length > 6;
    var hasEcosystemHits =
      Number(o.ecosystemHits || 0) > 0 ||
      Number(o.packageCount || 0) > 0 ||
      Number(o.discussionCount || 0) > 0 ||
      (Array.isArray(o.packages) && o.packages.length > 0) ||
      (Array.isArray(o.discussions) && o.discussions.length > 0) ||
      Boolean(rounds.round2_npm && Number(rounds.round2_npm.count || 0) > 0) ||
      Boolean(rounds.round3_hn && Number(rounds.round3_hn.count || 0) > 0) ||
      Boolean(rounds.round3_github_issues && Number(rounds.round3_github_issues.count || 0) > 0);
    var isBrowserMode = Boolean(o.browserMode);

    if (!ranked.length) {
      var canConcludeBuild = Boolean(o.searchComplete === true && !o.searchFailed && !r1Failed && !hasRoundError && !hasWarnings);
      if (!canConcludeBuild) {
        var r1Err = cleanStr(
          o.round1Error || (rounds.github && rounds.github.error) || (rounds.round1_github_repos && rounds.round1_github_repos.error) || (hasWarnings ? o.warnings[0] : ""),
          "search incomplete, rate-limited, or unverified"
        );
        return {
          verdict: "Unverified",
          reason: "Search incomplete or failed (" + r1Err + "); cannot conclude Build without verified complete search results.",
          next_action: { kind: "manual_search", text: "Run the manual 3-round checklist (GitHub / npm / PyPI / HN) or configure a GitHub Token and retry before writing new code." }
        };
      }
      if (hasEcosystemHits) {
        return {
          verdict: "Unverified",
          reason: "GitHub repository search returned 0 candidates, but Round 2/3 ecosystem search (npm / Hacker News / GitHub Issues) returned hits for \"" + label + "\"; cannot conclude Build without inspecting those leads.",
          next_action: { kind: "manual_search", text: "Inspect the Round 2/3 npm/HN/Issues hits or retry with 2-4 concise English keywords before concluding Build." }
        };
      }
      if (isCjkNeed || isLongSentenceNeed || isBrowserMode) {
        var zeroReasons = [];
        if (isBrowserMode) zeroReasons.push("browser-only single-query search cannot prove exhaustiveness");
        if (isCjkNeed) zeroReasons.push("Chinese/CJK prompt may miss English open-source repositories");
        if (isLongSentenceNeed) zeroReasons.push("long prose description (>6 words) narrows GitHub search too aggressively");
        return {
          verdict: "Unverified",
          reason: "0 GitHub repository candidates matched \"" + label + "\", but cannot certify Build because " + zeroReasons.join("; ") + ".",
          next_action: { kind: "manual_search", text: "Retry with 2-4 concise English keywords, run the manual 3-round checklist, or run the local server before writing new code." }
        };
      }
      return {
        verdict: "Build",
        reason: "不可复用原因 / Not reusable because: requirement mismatch — no verified repository candidates matched \"" + label + "\".",
        next_action: { kind: "manual_search", text: "Run the manual checklist first; if nothing fits, document non-reusability and build minimal scope." }
      };
    }

    var top = ranked[0];
    var s = top.scores || {};
    var total = sumScores(s);
    var lic = numVal(s.license);
    var fitUnavailable = top.fit_status === "unavailable" || s.fit === "unavailable";
    var fit = numVal(s.fit);
    var gate = cleanStr(top.gate, "unavailable");

    if (lic < 1) {
      if (searchPartialOrFailed || hasEcosystemHits || isCjkNeed || isLongSentenceNeed || isBrowserMode) {
        var licFactors = [];
        if (searchPartialOrFailed) licFactors.push("search reported errors/warnings or was incomplete");
        if (hasEcosystemHits) licFactors.push("Round 2/3 ecosystem search (npm / HN / Issues) returned hits");
        if (isBrowserMode) licFactors.push("browser-only mode cannot inspect code or prove search exhaustiveness");
        if (isCjkNeed) licFactors.push("Chinese/CJK prompt may miss licensed English repositories");
        if (isLongSentenceNeed) licFactors.push("long prose description (>6 words) may miss licensed repositories");
        return {
          verdict: "Unverified",
          reason: "Top candidate " + top.repo + " has license=" + top.license + ", and cannot conclude Build because " + licFactors.join("; ") + ".",
          next_action: { kind: "manual_search", text: "Retry with 2-4 concise English keywords and inspect the manual checklist or Round 2/3 ecosystem leads before concluding Build." }
        };
      }
      return {
        verdict: "Build",
        reason: "不可复用原因 / Not reusable because: license — top candidate " + top.repo + " has missing or incompatible license (" + top.license + ").",
        next_action: { kind: "scaffold", text: "Record license blocker for " + top.repo + " and build clean-room implementation." }
      };
    }

    if (fitUnavailable) {
      return {
        verdict: "Unverified",
        reason: "Top candidate " + top.repo + " has unverified requirement fit (unavailable: 中文需求对比纯英文仓库，请人工核对匹配度); verify manually before Join/Extend/Fork/Build.",
        next_action: { kind: "manual_verify", text: "Translate query to English or manually inspect " + top.repo + " README before deciding." }
      };
    }

    if (fit < 1) {
      if (searchPartialOrFailed || hasEcosystemHits || isCjkNeed || isLongSentenceNeed || isBrowserMode) {
        var fitFactors = [];
        if (searchPartialOrFailed) fitFactors.push("search reported errors/warnings or was incomplete");
        if (hasEcosystemHits) fitFactors.push("Round 2/3 ecosystem search (npm / HN / Issues) returned hits");
        if (isBrowserMode) fitFactors.push("browser-only mode cannot inspect code or prove search exhaustiveness");
        if (isCjkNeed) fitFactors.push("Chinese/CJK prompt may miss matching English repositories");
        if (isLongSentenceNeed) fitFactors.push("long prose description (>6 words) may miss matching repositories");
        return {
          verdict: "Unverified",
          reason: "Top candidate " + top.repo + " scored fit=" + fit + "/2 for \"" + label + "\", and cannot conclude Build because " + fitFactors.join("; ") + ".",
          next_action: { kind: "manual_search", text: "Retry with 2-4 concise English keywords and run the manual checklist before concluding Build." }
        };
      }
      return {
        verdict: "Build",
        reason: "不可复用原因 / Not reusable because: requirement mismatch — top candidate " + top.repo + " scored fit=" + fit + "/2 for \"" + label + "\".",
        next_action: { kind: "scaffold", text: "State requirement mismatch reason and design a minimal implementation for " + label + "." }
      };
    }

    if (gate === "green" && total >= 8) {
      return {
        verdict: "Join",
        reason: top.repo + " scored " + total + "/12 (fit=" + fit + "/2, license=" + top.license + ") and passed modifiability gate=green; contribute upstream.",
        next_action: { kind: "contribute", text: "Read CONTRIBUTING.md and open a focused issue or feature-branch PR on " + top.repo + "." }
      };
    }

    if (!/^(green|yellow|red)$/.test(gate)) {
      return {
        verdict: "Unverified",
        reason: top.repo + " scored " + total + "/12 (" + top.license + "), but code modifiability gate is " + gate + " without verified code inspection; audit before Join/Extend/Fork/Build.",
        next_action: { kind: "modifiability_audit", text: "Inspect " + top.repo + " code/tests (or run local /api/audit) to confirm green/yellow/red modifiability before deciding Join/Extend/Fork/Build." }
      };
    }

    if (gate === "yellow") {
      return {
        verdict: "Extend",
        reason: top.repo + " scored " + total + "/12 with modifiability gate=yellow; do not touch core — extend behind a stable seam and thin adapter.",
        next_action: { kind: "extend", text: "Wrap " + top.repo + "'s stable public seam behind a <=150-line adapter with contract tests." }
      };
    }

    if (gate === "red") {
      return {
        verdict: "Fork",
        reason: top.repo + " failed modifiability gate=red (" + formatEvidenceText(top.evidence) + "); license " + top.license + " permits fork instead of Join.",
        next_action: { kind: "fork", text: "Fork " + top.repo + ", keep upstream remote, apply targeted patch with tests, and PR improvements back." }
      };
    }

    if (total >= 6 && hasPluginHint(top)) {
      return {
        verdict: "Extend",
        reason: top.repo + " scored " + total + "/12 with extension/plugin seam hints (" + top.license + "); extend via official seam.",
        next_action: { kind: "extend", text: "Build an official plugin/extension for " + top.repo + " behind its public seam." }
      };
    }

    return {
      verdict: "Fork",
      reason: top.repo + " scored " + total + "/12 (gate=" + gate + ", license=" + top.license + "); fork or adapt while syncing upstream.",
      next_action: { kind: "fork", text: "Fork or wrap " + top.repo + " with contract tests and upstream fix PRs where feasible." }
    };
  }

  function buildVerdictMarkdown(verdictObj) {
    var v = verdictObj || {};
    var cands = Array.isArray(v.candidates) ? v.candidates : [];
    var na = v.next_action || { kind: "none", text: "unavailable" };
    var queries = Array.isArray(v.queries)
      ? v.queries.map(function (q) { return cleanStr(q); }).filter(Boolean)
      : (cleanStr(v.need) ? [cleanStr(v.need)] : []);
    var payload = {
      version: v.version || 1,
      need: cleanStr(v.need),
      queries: queries,
      generated_at: cleanStr(v.generated_at, new Date().toISOString()),
      verdict: cleanStr(v.verdict, "Unverified"),
      reason: cleanStr(v.reason),
      next_action: na,
      candidates: cands.map(function (c) {
        return {
          repo: c.repo,
          url: safeHttpUrl(c.url),
          stars: typeof c.stars === "number" ? c.stars : "unavailable",
          pushed_at: cleanStr(c.pushed_at, "unavailable"),
          license: cleanStr(c.license, "unavailable"),
          open_issues: typeof c.open_issues === "number" ? c.open_issues : "unavailable",
          prs_welcome: typeof c.prs_welcome === "boolean" ? c.prs_welcome : "unavailable",
          scores: c.scores,
          gate: cleanStr(c.gate, "unavailable"),
          evidence: (c.evidence && typeof c.evidence === "object" && !Array.isArray(c.evidence))
            ? c.evidence
            : { summary: cleanStr(c.evidence, "unavailable") }
        };
      })
    };
    var lines = [
      "# Join-Before-Build Verdict", "",
      "- **Need**: " + (sanitizeMdText(payload.need) || "unavailable"),
      "- **Verdict**: **" + sanitizeMdText(payload.verdict) + "**",
      "- **Reason**: " + (sanitizeMdText(payload.reason) || "unavailable"),
      "- **Next Action (`" + sanitizeMdText(na.kind || "action").replace(/`/g, "'") + "`)**: " + (sanitizeMdText(na.text) || "unavailable"), "",
      "## Candidates", "",
      "| Repo | Stars | Pushed | License | Scores (A/R/L/C/F/Q) | Gate | Evidence |",
      "|---|---:|---|---|---|---|---|"
    ];
    if (!cands.length) lines.push("| _none_ | - | - | - | - | - | No candidates retrieved |");
    else cands.forEach(function (c) {
      var s = c.scores || {};
      var sc = [s.activity != null ? s.activity : 0, s.responsiveness != null ? s.responsiveness : 0, s.license != null ? s.license : 0, s.contribution != null ? s.contribution : 0, s.fit != null ? s.fit : 0, s.quality != null ? s.quality : 0].join("/");
      var safeRepo = sanitizeMdCell(c.repo).replace(/[\[\]]/g, "");
      var safeUrl = safeHttpUrl(c.url);
      lines.push("| " + (safeUrl ? "[" + safeRepo + "](" + safeUrl + ")" : safeRepo) + " | " + (typeof c.stars === "number" ? c.stars : "unavailable") + " | " + sanitizeMdCell(c.pushed_at) + " | " + sanitizeMdCell(c.license) + " | " + sanitizeMdCell(sc) + " | `" + sanitizeMdCell(c.gate).replace(/`/g, "'") + "` | " + sanitizeMdCell(formatEvidenceText(c.evidence)) + " |");
    });
    lines.push("", "<!-- RBB:VERDICT:JSON", JSON.stringify(payload, null, 2).replace(/-->/g, "--\\u003e"), "-->");
    return lines.join("\n");
  }

  function parseVerdictMarkdown(mdText) {
    if (typeof mdText !== "string") return null;
    var patterns = [MARKER_FENCE_RE, MARKER_SERVER_RE, MARKER_RE];
    var matches = [];
    for (var i = 0; i < patterns.length; i += 1) {
      var re = patterns[i];
      re.lastIndex = 0;
      var m;
      while ((m = re.exec(mdText)) !== null) {
        if (m[1]) matches.push({ index: m.index, raw: m[1], prio: i });
      }
      re.lastIndex = 0;
    }
    matches.sort(function (a, b) {
      if (b.index !== a.index) return b.index - a.index;
      return a.prio - b.prio;
    });
    for (var j = 0; j < matches.length; j += 1) {
      try {
        var parsed = JSON.parse(matches[j].raw);
        if (parsed && typeof parsed === "object") return parsed;
      } catch (_e) { /* try earlier valid block */ }
    }
    return null;
  }

  async function safeRound(fn) {
    try { return { ok: true, data: await fn() }; }
    catch (err) {
      return {
        ok: false,
        rateLimited: Boolean(err && err.rateLimited),
        error: err && err.message ? err.message : "unavailable"
      };
    }
  }

  async function runResearch(need, opts) {
    var o = opts || {};
    var cleanNeed = cleanStr(need);
    var limit = clamp(parseInt(o.limit, 10) || 5, 1, 20);
    var fetchFn = resolveFetch(o);
    var headers = ghHeaders(o.githubToken);
    var searchQuery = buildSearchQuery(cleanNeed, 64);
    var ghQuery = searchQuery;
    var npmQuery = searchQuery;
    var hnQuery = searchQuery;
    var queries = [ghQuery];
    if (npmQuery && npmQuery !== ghQuery) queries.push(npmQuery);
    var qGhRepo = encodeURIComponent(ghQuery + " in:name,description,topics archived:false");
    var qGh = encodeURIComponent(ghQuery);
    var qNpm = encodeURIComponent(npmQuery);
    var qHn = encodeURIComponent(hnQuery);
    var reqOpts = { timeoutMs: o.timeoutMs, signal: o.signal };

    var roundResults = await Promise.all([
      safeRound(function () { return fetchJson(fetchFn, "https://api.github.com/search/repositories?q=" + qGhRepo + "&sort=stars&per_page=" + limit, headers, reqOpts); }),
      safeRound(function () { return fetchJson(fetchFn, "https://registry.npmjs.org/-/v1/search?text=" + qNpm + "&size=5", null, reqOpts); }),
      safeRound(function () { return fetchJson(fetchFn, "https://hn.algolia.com/api/v1/search?query=" + qHn + "&hitsPerPage=5", null, reqOpts); }),
      safeRound(function () { return fetchJson(fetchFn, "https://api.github.com/search/issues?q=" + qGh + "&per_page=5", headers, reqOpts); })
    ]);
    var r1 = roundResults[0];
    var r2 = roundResults[1];
    var r3h = roundResults[2];
    var r3i = roundResults[3];

    var rawRepos = r1.ok && Array.isArray(r1.data && r1.data.items) ? r1.data.items.slice(0, limit) : [];
    var packages = (r2.ok && Array.isArray(r2.data && r2.data.objects) ? r2.data.objects : []).map(function (entry) {
      var p = entry && entry.package ? entry.package : {};
      return { name: cleanStr(p.name, "unavailable"), version: cleanStr(p.version, "unavailable"), description: cleanStr(p.description), url: safeHttpUrl(p.links && (p.links.repository || p.links.npm)) };
    });
    var discussions = [];
    if (r3h.ok && Array.isArray(r3h.data && r3h.data.hits)) {
      r3h.data.hits.forEach(function (h) {
        discussions.push({ source: "hacker-news", title: cleanStr(h.title || h.story_title, "unavailable"), url: safeHttpUrl(h.url || h.story_url || (h.objectID ? "https://news.ycombinator.com/item?id=" + encodeURIComponent(String(h.objectID)) : "")), points: typeof h.points === "number" ? h.points : null });
      });
    }
    if (r3i.ok && Array.isArray(r3i.data && r3i.data.items)) {
      r3i.data.items.forEach(function (it) {
        discussions.push({ source: "github-issues", title: cleanStr(it.title, "unavailable"), url: safeHttpUrl(it.html_url), state: cleanStr(it.state, "unavailable") });
      });
    }

    var ghRound = r1.ok ? { status: "ok", count: rawRepos.length } : { status: "unavailable", count: 0, error: r1.error };
    var rounds = {
      github: ghRound,
      round1_github_repos: ghRound,
      round2_npm: r2.ok ? { status: "ok", count: packages.length } : { status: "unavailable", count: 0, error: r2.error },
      round3_hn: r3h.ok ? { status: "ok", count: r3h.data && Array.isArray(r3h.data.hits) ? r3h.data.hits.length : 0 } : { status: "unavailable", count: 0, error: r3h.error },
      round3_github_issues: r3i.ok ? { status: "ok", count: r3i.data && Array.isArray(r3i.data.items) ? r3i.data.items.length : 0 } : { status: "unavailable", count: 0, error: r3i.error }
    };
    var warnings = [];
    if (!r1.ok) warnings.push("round1:github: " + r1.error);
    if (!r2.ok) warnings.push("round2:npm: " + r2.error);
    if (!r3h.ok) warnings.push("round3:hacker_news: " + r3h.error);
    if (!r3i.ok) warnings.push("round3:github_issues: " + r3i.error);

    var candidates = rankCandidates(rawRepos.map(function (r) { return scoreCandidate(r, cleanNeed); }));
    var searchComplete = r1.ok && r2.ok && r3h.ok && r3i.ok;
    var searchFailed = !r1.ok;
    var decision = decideVerdict(candidates, cleanNeed, {
      rounds: rounds,
      searchComplete: searchComplete,
      searchFailed: searchFailed,
      warnings: warnings,
      browserMode: true,
      packageCount: packages.length,
      discussionCount: discussions.length,
      ecosystemHits: packages.length + discussions.length
    });
    var out = {
      version: 1, need: cleanNeed, queries: queries, generated_at: new Date().toISOString(),
      candidates: candidates, verdict: decision.verdict, reason: decision.reason, next_action: decision.next_action,
      rounds: rounds, warnings: warnings, search_complete: searchComplete, search_failed: searchFailed,
      packages: packages, discussions: discussions, manual_checklist: buildManualChecklist(cleanNeed), verdict_md: ""
    };
    out.verdict_md = buildVerdictMarkdown(out);
    return out;
  }

  async function recheckVerdictMarkdown(mdText, opts) {
    var o = opts || {};
    var fetchFn = resolveFetch(o);
    var headers = ghHeaders(o.githubToken);
    var reqOpts = { timeoutMs: o.timeoutMs, signal: o.signal };
    var generatedAt = new Date().toISOString();
    var parsed = parseVerdictMarkdown(mdText);
    if (!parsed || !Array.isArray(parsed.candidates)) return { ok: false, generated_at: generatedAt, unavailable: false, items: [] };

    var items = [];
    var rateLimitedHit = false;
    for (var i = 0; i < parsed.candidates.length; i += 1) {
      var c = parsed.candidates[i] || {};
      var repoName = cleanStr(c.repo, "unavailable");
      var starsBefore = typeof c.stars === "number" ? c.stars : null;
      var pushedBefore = cleanStr(c.pushed_at, "unavailable");
      var slugMatch = GITHUB_REPO_RE.exec(repoName);
      if (!slugMatch) {
        items.push({ repo: repoName, status: "unavailable", stars_before: starsBefore, stars_now: null, pushed_at_before: pushedBefore, pushed_at_now: null, archived: null, note: "Invalid or missing owner/repo slug" });
        continue;
      }
      if (rateLimitedHit) {
        items.push({ repo: repoName, status: "unavailable", stars_before: starsBefore, stars_now: null, pushed_at_before: pushedBefore, pushed_at_now: null, archived: null, note: "Skipped after GitHub rate limit" });
        continue;
      }
      var safeApiUrl = "https://api.github.com/repos/" + encodeURIComponent(slugMatch[1]) + "/" + encodeURIComponent(slugMatch[2]);
      var res = await safeRound(function () { return fetchJson(fetchFn, safeApiUrl, headers, reqOpts); });
      if (!res.ok) {
        if (res.rateLimited) rateLimitedHit = true;
        items.push({ repo: repoName, status: "unavailable", stars_before: starsBefore, stars_now: null, pushed_at_before: pushedBefore, pushed_at_now: null, archived: null, note: res.error });
        continue;
      }
      var d = res.data || {};
      var starsNow = typeof d.stargazers_count === "number" ? d.stargazers_count : null;
      var pushedNow = cleanStr(d.pushed_at, "unavailable");
      var isArchived = typeof d.archived === "boolean" ? d.archived : null;
      var age = daysSince(pushedNow);
      var status = isArchived === true ? "stale" : (age == null ? "unavailable" : (age > 180 ? "stale" : "fresh"));
      var note = isArchived === true
        ? "Repository is archived"
        : (age == null
          ? "pushed_at unavailable"
          : (pushedNow !== pushedBefore ? "Updated since snapshot" : (status === "fresh" ? "Active within 180 days" : "No push in >180 days")));
      items.push({ repo: repoName, status: status, stars_before: starsBefore, stars_now: starsNow, pushed_at_before: pushedBefore, pushed_at_now: pushedNow, archived: isArchived, note: note });
    }
    var unavailable = items.some(function (it) { return it && it.status === "unavailable"; });
    return { ok: true, generated_at: generatedAt, unavailable: unavailable, items: items };
  }

  root.RBBBrowserResearch = {
    expandNeedKeywords: expandNeedKeywords,
    buildSearchQuery: buildSearchQuery,
    buildManualChecklist: buildManualChecklist,
    scoreCandidate: scoreCandidate,
    decideVerdict: decideVerdict,
    buildVerdictMarkdown: buildVerdictMarkdown,
    parseVerdictMarkdown: parseVerdictMarkdown,
    runResearch: runResearch,
    recheckVerdictMarkdown: recheckVerdictMarkdown
  };
})(typeof window !== "undefined" ? window : globalThis);
