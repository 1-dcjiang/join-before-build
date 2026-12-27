/* Zero-dependency browser research, scoring, verdict & recheck engine for reuse-before-build.
 * Exports window.RBBBrowserResearch (zero network calls on load):
 *   buildManualChecklist, scoreCandidate, decideVerdict, buildVerdictMarkdown,
 *   parseVerdictMarkdown, runResearch, recheckVerdictMarkdown
 */
(function (root) {
  "use strict";

  var MARKER_RE = /<!--\s*RBB:VERDICT:JSON\s*([\s\S]*?)\s*-->/;
  var PERMISSIVE = { MIT: 5, "Apache-2.0": 5, "BSD-2-Clause": 5, "BSD-3-Clause": 5, ISC: 5, Unlicense: 5, "0BSD": 5, "CC0-1.0": 5 };
  var WEAK_COPYLEFT = { "MPL-2.0": 4, "LGPL-2.1": 4, "LGPL-3.0": 4, "EPL-2.0": 4 };
  var DAY_MS = 86400000;

  function cleanStr(v, fallback) {
    var s = v == null ? "" : String(v).trim();
    return s || (fallback !== undefined ? fallback : "");
  }

  function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }

  function tokenize(text) {
    return cleanStr(text).toLowerCase().split(/[^a-z0-9\u4e00-\u9fff_-]+/).filter(function (t) { return t.length >= 2; });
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
    if (!lic || lic === "unavailable") return 1;
    if (PERMISSIVE[lic]) return PERMISSIVE[lic];
    if (WEAK_COPYLEFT[lic]) return WEAK_COPYLEFT[lic];
    return (/^(GPL|AGPL)/i.test(lic) || lic === "NOASSERTION") ? 2 : 3;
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

  async function fetchJson(fetchFn, url, headers) {
    if (!fetchFn) throw new Error("fetch unavailable");
    var res = await fetchFn(url, { method: "GET", headers: headers || {} });
    if (!res || !res.ok) throw new Error("HTTP " + (res ? res.status : "error"));
    return await res.json();
  }

  function buildManualChecklist(need) {
    var raw = cleanStr(need, "open source library");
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
    var url = cleanStr(r.html_url || r.url, "");
    var stars = typeof r.stargazers_count === "number" ? r.stargazers_count : (typeof r.stars === "number" ? r.stars : null);
    var pushedAt = cleanStr(r.pushed_at || r.updated_at, "unavailable");
    var license = pickLicense(r.license);
    var openIssues = typeof r.open_issues_count === "number" ? r.open_issues_count : (typeof r.open_issues === "number" ? r.open_issues : null);
    var archived = r.archived === true;
    var prsWelcome = typeof r.prs_welcome === "boolean" ? r.prs_welcome
      : (archived ? false : (typeof r.has_issues === "boolean" && typeof r.allow_forking === "boolean" ? (r.has_issues && r.allow_forking) : "unavailable"));

    var ageDays = daysSince(pushedAt);
    var activity = archived || ageDays == null ? 1 : (ageDays <= 30 ? 5 : ageDays <= 90 ? 4 : ageDays <= 180 ? 3 : ageDays <= 365 ? 2 : 1);
    var responsiveness = 2;
    if (archived || r.has_issues === false) responsiveness = 1;
    else if (openIssues != null && stars != null) {
      var ratio = openIssues / Math.max(stars, 10);
      responsiveness = ageDays != null && ageDays <= 90 && ratio < 0.15 ? 5 : (ratio < 0.25 ? 4 : (ratio < 0.5 ? 3 : 2));
    } else if (openIssues != null) {
      responsiveness = openIssues <= 50 ? 4 : (openIssues <= 200 ? 3 : 2);
    }

    var licenseScore = scoreLicenseVal(license);
    var contribution = archived ? 1 : clamp((prsWelcome === true ? 4 : prsWelcome === false ? 1 : 2) + (r.has_issues === true && !r.fork ? 1 : 0), 1, 5);
    var needTokens = tokenize(need);
    var hay = [fullName, cleanStr(r.description), cleanStr(r.language), Array.isArray(r.topics) ? r.topics.join(" ") : ""].join(" ").toLowerCase();
    var hits = 0;
    needTokens.forEach(function (t) { if (hay.indexOf(t) !== -1) hits += 1; });
    var fit = !needTokens.length ? 3 : clamp(1 + Math.round((hits / needTokens.length) * 4), 1, 5);
    var quality = archived ? 1 : (stars == null ? 2 : clamp((stars >= 1000 ? 4 : stars >= 200 ? 3 : stars >= 30 ? 2 : 1) + (cleanStr(r.description) ? 1 : 0), 1, 5));

    var scores = { activity: activity, responsiveness: responsiveness, license: licenseScore, contribution: contribution, fit: fit, quality: quality };
    var avg = (activity + responsiveness + licenseScore + contribution + fit + quality) / 6;
    var gate = "yellow";
    if (archived || license === "unavailable" || (activity <= 1 && stars == null) || avg < 2.3 || (fit <= 1 && activity <= 2)) gate = "red";
    else if (licenseScore >= 4 && activity >= 3 && quality >= 3 && fit >= 3 && avg >= 3.5) gate = "green";

    var ev = [
      "stars=" + (stars != null ? stars : "unavailable"), "pushed_at=" + pushedAt,
      "license=" + license, "open_issues=" + (openIssues != null ? openIssues : "unavailable"),
      "prs_welcome=" + String(prsWelcome)
    ];
    if (archived) ev.push("archived=true");
    if (r.language) ev.push("lang=" + r.language);

    return {
      repo: fullName, url: url, stars: stars, pushed_at: pushedAt, license: license,
      open_issues: openIssues, prs_welcome: prsWelcome, scores: scores, gate: gate, evidence: ev.join(", ")
    };
  }

  function sumScores(s) {
    return !s ? 0 : (s.activity || 0) + (s.responsiveness || 0) + (s.license || 0) + (s.contribution || 0) + (s.fit || 0) + (s.quality || 0);
  }

  function rankCandidates(list) {
    var order = { green: 3, yellow: 2, red: 1 };
    return (list || []).slice().sort(function (a, b) {
      return ((order[b.gate] || 0) - (order[a.gate] || 0)) || (sumScores(b.scores) - sumScores(a.scores)) || ((b.stars || 0) - (a.stars || 0));
    });
  }

  function decideVerdict(candidates, need) {
    var ranked = rankCandidates(candidates);
    var label = cleanStr(need, "the requested capability");
    if (!ranked.length) {
      return {
        verdict: "Build",
        reason: "No verified repository candidates matched \"" + label + "\".",
        next_action: { kind: "manual_search", text: "Run the manual checklist first; if nothing fits, document non-reusability and build minimal scope." }
      };
    }
    var top = ranked[0];
    if (top.gate === "red") {
      return {
        verdict: "Build",
        reason: "Top candidate " + top.repo + " failed the quality/maintenance gate (" + top.evidence + ").",
        next_action: { kind: "scaffold", text: "State non-reusability reason (maintenance/license/fit) and design a minimal implementation for " + label + "." }
      };
    }
    if (top.gate === "green") {
      if (top.scores.fit >= 4 && top.scores.quality >= 4 && top.scores.license >= 4) {
        return {
          verdict: "Use",
          reason: top.repo + " passed green gate with high fit (" + top.scores.fit + "/5), quality (" + top.scores.quality + "/5), and " + top.license + " license.",
          next_action: { kind: "adopt", text: "Integrate " + top.repo + " via its stable public interface behind a thin local adapter." }
        };
      }
      return {
        verdict: "Join",
        reason: top.repo + " passed green gate (" + top.license + ", score " + sumScores(top.scores) + "/30) and fits incremental upstream contribution.",
        next_action: { kind: "contribute", text: "Open a focused issue or feature-branch PR on " + top.repo + " after checking CONTRIBUTING." }
      };
    }
    if (top.scores.license >= 3) {
      return {
        verdict: "Fork",
        reason: top.repo + " is yellow-gated (" + top.evidence + "); license " + top.license + " permits adaptation without mutating upstream core blindly.",
        next_action: { kind: "fork", text: "Fork or wrap " + top.repo + " with contract tests and upstream fix PRs where feasible." }
      };
    }
    return {
      verdict: "Build",
      reason: top.repo + " is yellow-gated with incompatible or unverified license (" + top.license + ").",
      next_action: { kind: "scaffold", text: "Record license blocker for " + top.repo + " and build clean-room implementation." }
    };
  }

  function buildVerdictMarkdown(verdictObj) {
    var v = verdictObj || {};
    var cands = Array.isArray(v.candidates) ? v.candidates : [];
    var na = v.next_action || { kind: "none", text: "unavailable" };
    var payload = {
      version: v.version || 1, need: cleanStr(v.need), generated_at: cleanStr(v.generated_at, new Date().toISOString()),
      verdict: cleanStr(v.verdict, "Build"), reason: cleanStr(v.reason), next_action: na,
      candidates: cands.map(function (c) {
        return { repo: c.repo, url: c.url, stars: c.stars, pushed_at: c.pushed_at, license: c.license, open_issues: c.open_issues, prs_welcome: c.prs_welcome, scores: c.scores, gate: c.gate, evidence: c.evidence };
      })
    };
    var lines = [
      "# Reuse-Before-Build Verdict", "",
      "- **Need**: " + (payload.need || "unavailable"),
      "- **Verdict**: **" + payload.verdict + "**",
      "- **Reason**: " + (payload.reason || "unavailable"),
      "- **Next Action (`" + cleanStr(na.kind, "action") + "`)**: " + cleanStr(na.text, "unavailable"), "",
      "## Candidates", "",
      "| Repo | Stars | Pushed | License | Scores (A/R/L/C/F/Q) | Gate | Evidence |",
      "|---|---:|---|---|---|---|---|"
    ];
    if (!cands.length) lines.push("| _none_ | - | - | - | - | - | No candidates retrieved |");
    else cands.forEach(function (c) {
      var s = c.scores || {};
      var sc = [s.activity || 0, s.responsiveness || 0, s.license || 0, s.contribution || 0, s.fit || 0, s.quality || 0].join("/");
      lines.push("| " + (c.url ? "[" + c.repo + "](" + c.url + ")" : c.repo) + " | " + (c.stars != null ? c.stars : "unavailable") + " | " + c.pushed_at + " | " + c.license + " | " + sc + " | `" + c.gate + "` | " + cleanStr(c.evidence).replace(/\|/g, "/") + " |");
    });
    lines.push("", "<!-- RBB:VERDICT:JSON", JSON.stringify(payload, null, 2).replace(/-->/g, "--\\u003e"), "-->");
    return lines.join("\n");
  }

  function parseVerdictMarkdown(mdText) {
    if (typeof mdText !== "string") return null;
    var m = MARKER_RE.exec(mdText);
    if (!m || !m[1]) return null;
    try {
      var parsed = JSON.parse(m[1]);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_e) { return null; }
  }

  async function safeRound(fn) {
    try { return { ok: true, data: await fn() }; }
    catch (err) { return { ok: false, error: err && err.message ? err.message : "unavailable" }; }
  }

  async function runResearch(need, opts) {
    var o = opts || {};
    var cleanNeed = cleanStr(need);
    var limit = clamp(parseInt(o.limit, 10) || 5, 1, 20);
    var fetchFn = resolveFetch(o);
    var headers = ghHeaders(o.githubToken);
    var queries = [cleanNeed, cleanNeed + " alternative"].filter(Boolean);
    var q = encodeURIComponent(cleanNeed || "reuse");

    var r1 = await safeRound(function () { return fetchJson(fetchFn, "https://api.github.com/search/repositories?q=" + q + "&sort=stars&per_page=" + limit, headers); });
    var r2 = await safeRound(function () { return fetchJson(fetchFn, "https://registry.npmjs.org/-/v1/search?text=" + q + "&size=5"); });
    var r3h = await safeRound(function () { return fetchJson(fetchFn, "https://hn.algolia.com/api/v1/search?query=" + q + "&hitsPerPage=5"); });
    var r3i = await safeRound(function () { return fetchJson(fetchFn, "https://api.github.com/search/issues?q=" + q + "&per_page=5", headers); });

    var rawRepos = r1.ok && Array.isArray(r1.data && r1.data.items) ? r1.data.items.slice(0, limit) : [];
    var packages = (r2.ok && Array.isArray(r2.data && r2.data.objects) ? r2.data.objects : []).map(function (entry) {
      var p = entry && entry.package ? entry.package : {};
      return { name: cleanStr(p.name, "unavailable"), version: cleanStr(p.version, "unavailable"), description: cleanStr(p.description), url: cleanStr(p.links && (p.links.repository || p.links.npm)) };
    });
    var discussions = [];
    if (r3h.ok && Array.isArray(r3h.data && r3h.data.hits)) {
      r3h.data.hits.forEach(function (h) {
        discussions.push({ source: "hacker-news", title: cleanStr(h.title || h.story_title, "unavailable"), url: cleanStr(h.url || h.story_url || (h.objectID ? "https://news.ycombinator.com/item?id=" + h.objectID : "")), points: typeof h.points === "number" ? h.points : null });
      });
    }
    if (r3i.ok && Array.isArray(r3i.data && r3i.data.items)) {
      r3i.data.items.forEach(function (it) {
        discussions.push({ source: "github-issues", title: cleanStr(it.title, "unavailable"), url: cleanStr(it.html_url), state: cleanStr(it.state, "unavailable") });
      });
    }

    var rounds = {
      round1_github_repos: r1.ok ? { status: "ok", count: rawRepos.length } : { status: "unavailable", count: 0, error: r1.error },
      round2_npm: r2.ok ? { status: "ok", count: packages.length } : { status: "unavailable", count: 0, error: r2.error },
      round3_hn: r3h.ok ? { status: "ok", count: r3h.data && Array.isArray(r3h.data.hits) ? r3h.data.hits.length : 0 } : { status: "unavailable", count: 0, error: r3h.error },
      round3_github_issues: r3i.ok ? { status: "ok", count: r3i.data && Array.isArray(r3i.data.items) ? r3i.data.items.length : 0 } : { status: "unavailable", count: 0, error: r3i.error }
    };

    var candidates = rankCandidates(rawRepos.map(function (r) { return scoreCandidate(r, cleanNeed); }));
    var decision = decideVerdict(candidates, cleanNeed);
    var out = {
      version: 1, need: cleanNeed, queries: queries, generated_at: new Date().toISOString(),
      candidates: candidates, verdict: decision.verdict, reason: decision.reason, next_action: decision.next_action,
      rounds: rounds, packages: packages, discussions: discussions, manual_checklist: buildManualChecklist(cleanNeed), verdict_md: ""
    };
    out.verdict_md = buildVerdictMarkdown(out);
    return out;
  }

  async function recheckVerdictMarkdown(mdText, opts) {
    var o = opts || {};
    var fetchFn = resolveFetch(o);
    var headers = ghHeaders(o.githubToken);
    var generatedAt = new Date().toISOString();
    var parsed = parseVerdictMarkdown(mdText);
    if (!parsed || !Array.isArray(parsed.candidates)) return { ok: false, generated_at: generatedAt, items: [] };

    var items = [];
    for (var i = 0; i < parsed.candidates.length; i += 1) {
      var c = parsed.candidates[i] || {};
      var repoName = cleanStr(c.repo, "unavailable");
      var starsBefore = typeof c.stars === "number" ? c.stars : null;
      var pushedBefore = cleanStr(c.pushed_at, "unavailable");
      if (!/^[^/\s]+\/[^/\s]+$/.test(repoName)) {
        items.push({ repo: repoName, status: "unavailable", stars_before: starsBefore, stars_now: null, pushed_at_before: pushedBefore, pushed_at_now: null, archived: null, note: "Invalid or missing owner/repo slug" });
        continue;
      }
      var res = await safeRound(function () { return fetchJson(fetchFn, "https://api.github.com/repos/" + repoName, headers); });
      if (!res.ok) {
        items.push({ repo: repoName, status: "unavailable", stars_before: starsBefore, stars_now: null, pushed_at_before: pushedBefore, pushed_at_now: null, archived: null, note: res.error });
        continue;
      }
      var d = res.data || {};
      var starsNow = typeof d.stargazers_count === "number" ? d.stargazers_count : null;
      var pushedNow = cleanStr(d.pushed_at, "unavailable");
      var isArchived = typeof d.archived === "boolean" ? d.archived : null;
      var age = daysSince(pushedNow);
      var status = (isArchived === true || age == null || age > 180) ? "stale" : "fresh";
      var note = isArchived === true ? "Repository is archived" : (pushedNow !== pushedBefore ? "Updated since snapshot" : (status === "fresh" ? "Active within 180 days" : "No push in >180 days"));
      items.push({ repo: repoName, status: status, stars_before: starsBefore, stars_now: starsNow, pushed_at_before: pushedBefore, pushed_at_now: pushedNow, archived: isArchived, note: note });
    }
    return { ok: true, generated_at: generatedAt, items: items };
  }

  root.RBBBrowserResearch = {
    buildManualChecklist: buildManualChecklist,
    scoreCandidate: scoreCandidate,
    decideVerdict: decideVerdict,
    buildVerdictMarkdown: buildVerdictMarkdown,
    parseVerdictMarkdown: parseVerdictMarkdown,
    runResearch: runResearch,
    recheckVerdictMarkdown: recheckVerdictMarkdown
  };
})(typeof window !== "undefined" ? window : globalThis);
