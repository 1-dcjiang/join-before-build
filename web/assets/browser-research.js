/* Zero-dependency browser research, scoring, verdict & recheck engine for reuse-before-build.
 * Exports window.RBBBrowserResearch (zero network calls on load):
 *   buildManualChecklist, scoreCandidate, decideVerdict, buildVerdictMarkdown,
 *   parseVerdictMarkdown, runResearch, recheckVerdictMarkdown
 */
(function (root) {
  "use strict";

  var MARKER_RE = /<!--\s*RBB:VERDICT:JSON\s*([\s\S]*?)\s*-->/;
  var PERMISSIVE = { MIT: 2, "Apache-2.0": 2, "BSD-2-Clause": 2, "BSD-3-Clause": 2, ISC: 2, Unlicense: 2, "0BSD": 2, "CC0-1.0": 2 };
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
    if (!lic || lic === "unavailable" || lic === "NOASSERTION") return 0;
    if (PERMISSIVE[lic]) return PERMISSIVE[lic];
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
    var activity = (archived || ageDays == null || ageDays > 365) ? 0 : (ageDays <= 90 ? 2 : 1);
    var responsiveness = 0;
    if (archived || r.has_issues === false) {
      responsiveness = 0;
    } else if (prsWelcome === true && activity === 2) {
      responsiveness = 2;
    } else if (openIssues != null && stars != null) {
      var ratio = openIssues / Math.max(stars, 10);
      responsiveness = (ageDays != null && ageDays <= 90 && ratio < 0.15) ? 2 : ((ratio < 0.5 || (ageDays != null && ageDays <= 180)) ? 1 : 0);
    } else if (openIssues != null) {
      responsiveness = (openIssues <= 200 && (ageDays == null || ageDays <= 180)) ? 1 : 0;
    } else if (ageDays != null && ageDays <= 180) {
      responsiveness = 1;
    }

    var licenseScore = scoreLicenseVal(license);
    var contribution = archived ? 0 : ((prsWelcome === true && r.has_issues === true && !r.fork) ? 2 : ((prsWelcome === true || (r.has_issues === true && !r.fork)) ? 1 : 0));
    var needTokens = tokenize(need);
    var hay = [fullName, cleanStr(r.description), cleanStr(r.language), Array.isArray(r.topics) ? r.topics.join(" ") : ""].join(" ").toLowerCase();
    var hits = 0;
    needTokens.forEach(function (t) { if (hay.indexOf(t) !== -1) hits += 1; });
    var fit = !needTokens.length ? 1 : ((hits / needTokens.length) >= 0.5 ? 2 : (hits > 0 ? 1 : 0));
    var quality = (archived || stars == null) ? 0 : ((stars >= 200 && ageDays != null && ageDays <= 180 && cleanStr(r.description)) ? 2 : ((stars >= 20 || cleanStr(r.description)) ? 1 : 0));

    var scores = { activity: activity, responsiveness: responsiveness, license: licenseScore, contribution: contribution, fit: fit, quality: quality };
    var gate = (r.code_inspected === true && /^(green|yellow|red)$/.test(cleanStr(r.gate))) ? cleanStr(r.gate) : "unavailable";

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
    var order = { green: 4, yellow: 3, unavailable: 2, red: 1 };
    return (list || []).slice().sort(function (a, b) {
      var aLic = (a && a.scores && (a.scores.license || 0) >= 1) ? 1 : 0;
      var bLic = (b && b.scores && (b.scores.license || 0) >= 1) ? 1 : 0;
      return (bLic - aLic) || ((order[b.gate] || 0) - (order[a.gate] || 0)) || (sumScores(b.scores) - sumScores(a.scores)) || ((b.stars || 0) - (a.stars || 0));
    });
  }

  function hasPluginHint(c) {
    var hay = [cleanStr(c && c.repo), cleanStr(c && c.evidence)].join(" ").toLowerCase();
    return /\b(plugin|plugins|extension|extensions|addon|theme|sdk|hooks)\b/.test(hay);
  }

  function decideVerdict(candidates, need, opts) {
    var ranked = rankCandidates(candidates);
    var label = cleanStr(need, "the requested capability");
    var o = opts || {};
    var rounds = o.rounds || {};
    var r1Failed = o.round1Ok === false ||
      (rounds.github && rounds.github.status !== "ok") ||
      (rounds.round1_github_repos && rounds.round1_github_repos.status !== "ok");

    if (!ranked.length) {
      if (r1Failed) {
        var r1Err = cleanStr(o.round1Error || (rounds.github && rounds.github.error) || (rounds.round1_github_repos && rounds.round1_github_repos.error), "rate-limited or unavailable");
        return {
          verdict: "Unverified",
          reason: "Round 1 GitHub search failed (" + r1Err + "); cannot conclude Build without verified search results.",
          next_action: { kind: "manual_search", text: "Run the manual 3-round checklist (GitHub / npm / PyPI / HN) or configure a GitHub Token and retry before writing new code." }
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
    var lic = s.license || 0;
    var fit = s.fit || 0;
    var gate = cleanStr(top.gate, "unavailable");

    if (lic < 1) {
      return {
        verdict: "Build",
        reason: "不可复用原因 / Not reusable because: license — top candidate " + top.repo + " has missing or incompatible license (" + top.license + ").",
        next_action: { kind: "scaffold", text: "Record license blocker for " + top.repo + " and build clean-room implementation." }
      };
    }
    if (fit < 1) {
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

    if (gate === "unavailable" && total >= 8) {
      return {
        verdict: "Unverified",
        reason: top.repo + " scored " + total + "/12 (" + top.license + "), but code modifiability gate is unavailable without code inspection; audit before Join.",
        next_action: { kind: "modifiability_audit", text: "Inspect " + top.repo + " code/tests (or run local /api/audit) to confirm green/yellow/red modifiability before deciding Join vs Extend/Fork." }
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
        reason: top.repo + " failed modifiability gate=red (" + top.evidence + "); license " + top.license + " permits fork instead of Join.",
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
    var payload = {
      version: v.version || 1, need: cleanStr(v.need), generated_at: cleanStr(v.generated_at, new Date().toISOString()),
      verdict: cleanStr(v.verdict, "Unverified"), reason: cleanStr(v.reason), next_action: na,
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
    var decision = decideVerdict(candidates, cleanNeed, { rounds: rounds });
    var out = {
      version: 1, need: cleanNeed, queries: queries, generated_at: new Date().toISOString(),
      candidates: candidates, verdict: decision.verdict, reason: decision.reason, next_action: decision.next_action,
      rounds: rounds, warnings: warnings, packages: packages, discussions: discussions, manual_checklist: buildManualChecklist(cleanNeed), verdict_md: ""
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
