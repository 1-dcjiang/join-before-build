from __future__ import annotations

import datetime as dt
import http.client
import json
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from server.cache import DiskCache
from server.providers.github import (
    build_queries,
    fetch_repository,
    fetch_repository_deep,
    search_repositories,
)
from server.providers.licenses import assess_license
from server.providers.packages import lookup_pypi, search_npm
from server.scoring import (
    build_verdict_record,
    check_verdict_staleness,
    decide_verdict,
    export_verdict_markdown,
    extract_verdict_from_markdown,
    score_candidate,
)

ROOT = Path(__file__).resolve().parents[1]
VERDICT_SCHEMA = json.loads((ROOT / "contracts" / "verdict.schema.json").read_text(encoding="utf-8"))


class TestEvidenceProvidersAndScoring(unittest.TestCase):
    def test_license_assessment(self):
        self.assertEqual(assess_license("MIT").score, 2)
        self.assertEqual(assess_license("MPL-2.0").score, 2)
        self.assertEqual(assess_license("GPL-3.0").score, 1)
        self.assertEqual(assess_license("AGPL-3.0").score, 0)
        self.assertEqual(assess_license(None).score, 0)

    def test_github_provider_caches_and_degrades_to_unavailable_on_rate_limit(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_cache_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        cache = DiskCache(tmp, ttl_seconds=60)

        calls = []

        def ok_fetcher(url: str):
            calls.append(url)
            return {
                "items": [
                    {
                        "full_name": "acme/autoclip",
                        "html_url": "https://github.com/acme/autoclip",
                        "description": "video highlight clipper",
                        "stargazers_count": 1500,
                        "pushed_at": "2026-12-10T00:00:00Z",
                        "license": {"spdx_id": "MIT"},
                        "open_issues_count": 12,
                        "archived": False,
                        "topics": ["video", "cli"],
                    }
                ]
            }, None

        rows1, err1 = search_repositories("video clip", cache=cache, fetcher=ok_fetcher)
        rows2, err2 = search_repositories("video clip", cache=cache, fetcher=ok_fetcher)
        self.assertIsNone(err1)
        self.assertIsNone(err2)
        self.assertEqual(len(rows1), 1)
        self.assertEqual(rows1, rows2)
        self.assertEqual(len(calls), 1, "第二次同查询应命中磁盘缓存")

        def limited_fetcher(url: str):
            return None, "rate_limited(http 403)"

        repo_data, repo_err = fetch_repository("acme/autoclip", fetcher=limited_fetcher)
        self.assertEqual(repo_err, "rate_limited(http 403)")
        self.assertEqual(repo_data["stars"], "unavailable")
        self.assertEqual(repo_data["license"], "unavailable")
        self.assertEqual(repo_data["prs_welcome"], "unavailable")

    def test_packages_provider_offline_mock(self):
        npm_rows, err = search_npm(
            "autoclip",
            fetcher=lambda _u: (
                {"objects": [{"package": {"name": "autoclip", "version": "1.0.0", "links": {}}}]},
                None,
            ),
        )
        self.assertIsNone(err)
        self.assertEqual(npm_rows[0]["name"], "autoclip")

        pkg, err2 = lookup_pypi(
            "autoclip",
            fetcher=lambda _u: ({"info": {"name": "autoclip", "version": "2.0.0", "license": "MIT"}}, None),
        )
        self.assertIsNone(err2)
        assert pkg is not None
        self.assertEqual(pkg["version"], "2.0.0")

    def test_verdict_rules_and_schema_compliance(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        base_raw = {
            "repo": "acme/autoclip",
            "url": "https://github.com/acme/autoclip",
            "description": "video highlight clipper tool",
            "stars": 1500,
            "pushed_at": "2026-12-20T00:00:00Z",
            "license": "MIT",
            "open_issues": 15,
            "prs_welcome": True,
            "has_contributing": True,
        }
        # Unread code -> gate MUST be unavailable (never inferred from stars/pushed_at)
        unaudited = score_candidate(base_raw, need="video highlight clipper", now=now)
        self.assertEqual(unaudited["gate"], "unavailable")
        self.assertIn("rbb_audit", unaudited["evidence"]["gate"])
        unverified_dec = decide_verdict([unaudited], need="video highlight clipper")
        self.assertEqual(unverified_dec["verdict"], "Unverified")
        self.assertEqual(unverified_dec["next_action"]["kind"], "run_audit")

        # Only explicit green audit gate unlocks Join.
        green_cand = score_candidate(base_raw, need="video highlight clipper", gate_override="green", now=now)
        self.assertEqual(green_cand["gate"], "green")
        self.assertEqual(decide_verdict([green_cand], need="video highlight clipper")["verdict"], "Join")

        # Yellow gate is NEVER Join even when all six scores are 2/2 (12/12).
        yellow_cand = {**green_cand, "gate": "yellow"}
        self.assertEqual(decide_verdict([yellow_cand], need="video highlight clipper")["verdict"], "Extend")

        # Red gate with permissive license -> Fork, never Join.
        red_cand = {**green_cand, "gate": "red"}
        self.assertEqual(decide_verdict([red_cand], need="video highlight clipper")["verdict"], "Fork")

        # No candidates: fail-closed to Unverified by default; Build only when search_complete=True.
        empty_unverified = decide_verdict([], need="unique internal tool")
        self.assertEqual(empty_unverified["verdict"], "Unverified")
        self.assertEqual(empty_unverified["next_action"]["kind"], "manual_checklist")

        empty_dec = decide_verdict([], need="unique internal tool", search_complete=True)
        self.assertEqual(empty_dec["verdict"], "Build")
        self.assertIn("不可复用原因 / Not reusable because:", empty_dec["reason"])

        record = build_verdict_record(
            need="video highlight clipper",
            queries=build_queries("video highlight clipper", "python"),
            candidates=[green_cand],
            generated_at="2026-12-26T00:00:00Z",
        )
        self.assertEqual(set(record.keys()), set(VERDICT_SCHEMA["required"]))
        self.assertIn(record["verdict"], VERDICT_SCHEMA["properties"]["verdict"]["enum"])

        # Round-trip verdict.md export + staleness detection.
        md = export_verdict_markdown(record)
        restored = extract_verdict_from_markdown(md)
        self.assertEqual(restored, record)

        staleness = check_verdict_staleness(
            restored,
            {"acme/autoclip": {"pushed_at": "2027-01-05T00:00:00Z", "license": "MIT", "stars": 1600, "archived": False}},
        )
        self.assertTrue(staleness["stale"])
        self.assertEqual(staleness["candidates"][0]["status"], "stale")

    def test_search_failure_emits_unverified_never_build(self):
        dec1 = decide_verdict([], need="video clipper", search_failed=True)
        self.assertEqual(dec1["verdict"], "Unverified")
        self.assertEqual(dec1["next_action"]["kind"], "manual_checklist")
        self.assertIn("检索失败", dec1["reason"])

        dec2 = decide_verdict([], need="video clipper", warnings=["round1:github(q): rate_limited(http 403)"])
        self.assertEqual(dec2["verdict"], "Unverified")
        self.assertEqual(dec2["next_action"]["kind"], "manual_checklist")

        # Non-empty mismatched/unlicensed candidates with search failure MUST NOT return Build -> Unverified.
        mismatched = score_candidate(
            {
                "repo": "acme/unrelated",
                "description": "totally different domain",
                "stars": 100,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 1,
            },
            need="video clipper",
            gate_override="green",
        )
        self.assertEqual(mismatched["scores"]["fit"], 0)
        dec3 = decide_verdict([mismatched], need="video clipper", search_failed=True)
        self.assertEqual(dec3["verdict"], "Unverified")
        dec4 = decide_verdict(
            [mismatched],
            need="video clipper",
            warnings=["round2:npm: network_error(URLError)"],
        )
        self.assertEqual(dec4["verdict"], "Unverified")

    def test_chinese_query_with_english_repo_scores_fit_unavailable_and_unverified(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        unrelated = score_candidate(
            {
                "repo": "facebook/react",
                "description": "The library for web and native user interfaces",
                "stars": 230000,
                "pushed_at": "2026-12-25T00:00:00Z",
                "license": "MIT",
                "open_issues": 900,
                "prs_welcome": True,
                "has_contributing": True,
                "topics": ["javascript", "ui", "frontend"],
            },
            need="帮我做一个给猫咪算命的占卜小程序",
            gate_override="green",
            now=now,
        )
        self.assertEqual(unrelated["scores"]["fit"], "unavailable")
        self.assertIn("unavailable", unrelated["evidence"]["fit"])
        dec = decide_verdict([unrelated], need="帮我做一个给猫咪算命的占卜小程序", search_complete=True)
        self.assertNotEqual(dec["verdict"], "Join")
        self.assertNotEqual(dec["verdict"], "Build")
        self.assertEqual(dec["verdict"], "Unverified")

        relevant_english = score_candidate(
            {
                "repo": "actualbudget/actual",
                "description": "A local-first personal finance app",
                "stars": 18000,
                "pushed_at": "2026-12-25T00:00:00Z",
                "license": "MIT",
                "open_issues": 50,
                "topics": ["finance", "budgeting"],
            },
            need="帮我做一个本地个人记账软件",
            now=now,
        )
        self.assertEqual(relevant_english["scores"]["fit"], "unavailable")
        dec_rel = decide_verdict([relevant_english], need="帮我做一个本地个人记账软件", search_complete=True)
        self.assertEqual(dec_rel["verdict"], "Unverified")

    def test_fit_stopwords_and_word_boundary_matching(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        tool_repo = {
            "repo": "acme/tool",
            "description": "A generic tool to format go-like syntax",
            "stars": 500,
            "pushed_at": "2026-12-20T00:00:00Z",
            "license": "MIT",
            "open_issues": 3,
            "topics": ["golang", "argo"],
        }
        # Stopword "to" must NEVER match "tool"
        stopword_scored = score_candidate(tool_repo, need="to", now=now)
        self.assertEqual(stopword_scored["scores"]["fit"], 0)

        # Word boundary prevents "go" from matching "golang" or "argo"
        boundary_scored = score_candidate(
            {
                "repo": "acme/argo",
                "description": "golang workflow engine",
                "stars": 500,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 3,
                "topics": ["golang"],
            },
            need="go",
            now=now,
        )
        self.assertEqual(boundary_scored["scores"]["fit"], 0)

    def test_gate_unavailable_consistently_returns_unverified_for_low_and_high_scores(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        low_score = score_candidate(
            {
                "repo": "acme/small-plugin",
                "description": "video clipper plugin",
                "stars": 12,
                "pushed_at": "2025-02-01T00:00:00Z",  # > 365d -> activity=0
                "license": "MIT",
                "open_issues": "unavailable",
                "topics": ["plugin"],
            },
            need="video clipper",
            now=now,
        )
        self.assertEqual(low_score["gate"], "unavailable")
        dec_low = decide_verdict([low_score], need="video clipper", search_complete=True)
        self.assertEqual(dec_low["verdict"], "Unverified")
        self.assertEqual(dec_low["next_action"]["kind"], "run_audit")

    def test_deep_fetch_releases_failure_returns_unavailable_and_collects_warnings(self):
        def partial_fail_fetcher(url: str):
            if url.endswith("/repos/acme/clipper"):
                return {
                    "full_name": "acme/clipper",
                    "html_url": "https://github.com/acme/clipper",
                    "stargazers_count": 200,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": {"spdx_id": "MIT"},
                    "open_issues_count": 2,
                    "archived": False,
                }, None
            if "/releases" in url:
                return None, "rate_limited(http 403)"
            if "/pulls" in url:
                return None, "network_error(TimeoutError)"
            if "/actions/runs" in url:
                return {"workflow_runs": []}, None
            if url.endswith("/contents"):
                return [{"name": "README.md"}], None
            if url.endswith("/readme"):
                return None, "http_404"
            return {}, None

        deep, err = fetch_repository_deep("acme/clipper", fetcher=partial_fail_fetcher)
        self.assertIsNone(err)
        self.assertEqual(deep["releases_count"], "unavailable")
        self.assertEqual(deep["latest_release"], "unavailable")
        self.assertEqual(deep["recent_merged_prs"], "unavailable")
        self.assertTrue(any("releases:" in w for w in deep["warnings"]))
        self.assertTrue(any("pulls:" in w for w in deep["warnings"]))
        self.assertTrue(any("readme:" in w for w in deep["warnings"]))

    def test_unlicensed_first_repo_does_not_mask_second_mit_repo_and_agpl_scores_one(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        noassert = score_candidate(
            {
                "repo": "big/unlicensed",
                "description": "video clipper",
                "stars": 50000,
                "pushed_at": "2026-12-25T00:00:00Z",
                "license": "NOASSERTION",
                "open_issues": 20,
                "prs_welcome": True,
                "has_contributing": True,
            },
            need="video clipper",
            gate_override="green",
            now=now,
        )
        self.assertEqual(noassert["scores"]["license"], 0)
        self.assertEqual(noassert["evidence"]["license"], "NOASSERTION（GitHub 未自动识别，需人工核对 LICENSE 文件）")

        mit_cand = score_candidate(
            {
                "repo": "small/mit-clipper",
                "description": "video clipper",
                "stars": 150,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 5,
                "prs_welcome": True,
                "has_contributing": True,
            },
            need="video clipper",
            gate_override="green",
            now=now,
        )
        dec = decide_verdict([noassert, mit_cand], need="video clipper")
        self.assertEqual(dec["verdict"], "Join")
        self.assertIn("small/mit-clipper", dec["reason"])

        agpl_cand = score_candidate(
            {
                "repo": "acme/agpl-app",
                "description": "video clipper",
                "stars": 300,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "AGPL-3.0",
                "open_issues": 5,
            },
            need="video clipper",
            now=now,
        )
        self.assertEqual(agpl_cand["scores"]["license"], 1)
        self.assertEqual(agpl_cand["gate"], "unavailable")

    def test_github_prs_welcome_ignores_default_labels_and_requires_open_issue_or_contributing(self):
        def default_labels_only_fetcher(url: str):
            if url.endswith("/repos/acme/bare"):
                return {
                    "full_name": "acme/bare",
                    "html_url": "https://github.com/acme/bare",
                    "stargazers_count": 100,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": {"spdx_id": "MIT"},
                    "open_issues_count": 0,
                    "archived": False,
                }, None
            if "/community/profile" in url:
                return {"files": {"contributing": None}}, None
            if "/labels" in url:
                return [{"name": "good first issue"}, {"name": "help wanted"}], None
            if "/issues" in url:
                return [], None
            return {}, None

        bare, err = fetch_repository("acme/bare", fetcher=default_labels_only_fetcher)
        self.assertIsNone(err)
        self.assertFalse(bare["prs_welcome"])

        def open_issue_welcome_fetcher(url: str):
            if "/issues" in url:
                return [{"number": 1, "labels": [{"name": "good first issue"}]}], None
            return default_labels_only_fetcher(url)

        welcoming, err2 = fetch_repository("acme/bare", fetcher=open_issue_welcome_fetcher)
        self.assertIsNone(err2)
        self.assertTrue(welcoming["prs_welcome"])

        def contributing_fetcher(url: str):
            if "/community/profile" in url:
                return {"files": {"contributing": {"url": "https://github.com/acme/bare/blob/main/CONTRIBUTING.md"}}}, None
            return default_labels_only_fetcher(url)

        contrib, err3 = fetch_repository("acme/bare", fetcher=contributing_fetcher)
        self.assertIsNone(err3)
        self.assertFalse(contrib["prs_welcome"])
        self.assertTrue(contrib["has_contributing"])
        self.assertEqual(score_candidate(contrib, need="demo")["scores"]["contribution"], 1)

    def test_recheck_unavailable_and_archived_change(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        cand = score_candidate(
            {
                "repo": "acme/autoclip",
                "stars": 500,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 3,
            },
            need="",
            now=now,
        )
        record = build_verdict_record(need="clipper", queries=["clipper"], candidates=[cand])

        unavail = check_verdict_staleness(
            record,
            {
                "acme/autoclip": {
                    "pushed_at": "unavailable",
                    "license": "unavailable",
                    "stars": "unavailable",
                    "error": "rate_limited(http 403)",
                }
            },
        )
        self.assertFalse(unavail["stale"])
        self.assertEqual(unavail["candidates"][0]["status"], "unavailable")

        archived_check = check_verdict_staleness(
            record,
            {
                "acme/autoclip": {
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "stars": 500,
                    "archived": True,
                }
            },
        )
        self.assertTrue(archived_check["stale"])
        self.assertEqual(archived_check["candidates"][0]["status"], "stale")
        self.assertIn("archived", archived_check["candidates"][0]["reason"])

    def test_search_incomplete_nonempty_candidate_blocks_build(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        bad_cand = score_candidate(
            {
                "repo": "acme/unrelated",
                "description": "totally different domain",
                "stars": 100,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 1,
            },
            need="video clipper",
            gate_override="green",
            now=now,
        )
        self.assertEqual(bad_cand["scores"]["fit"], 0)
        dec = decide_verdict(
            [bad_cand],
            need="video clipper",
            search_complete=False,
            search_failed=False,
        )
        self.assertEqual(dec["verdict"], "Unverified")

    def test_mixed_cjk_ascii_fit_snake_case_and_rank_order(self):
        now = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)
        table_gen = score_candidate(
            {
                "repo": "owner/table-generator",
                "description": "CLI table-generator for HTML and CSV",
                "stars": 400,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 5,
            },
            need="做一个 markdown 表格工具",
            gate_override="green",
            now=now,
        )
        self.assertEqual(table_gen["scores"]["fit"], "unavailable")
        self.assertEqual(
            decide_verdict([table_gen], need="做一个 markdown 表格工具", search_complete=True)["verdict"],
            "Unverified",
        )

        md_match = score_candidate(
            {
                "repo": "owner/markdown_table_gen",
                "description": "Generate markdown tables easily",
                "stars": 400,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 5,
            },
            need="做一个 markdown 表格工具",
            now=now,
        )
        self.assertEqual(md_match["scores"]["fit"], 2)

        pomodoro = score_candidate(
            {
                "repo": "owner/pomodoro_timer",
                "description": "Simple terminal timer",
                "stars": 250,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 2,
            },
            need="pomodoro",
            now=now,
        )
        self.assertEqual(pomodoro["scores"]["fit"], 2)

        fit_zero = score_candidate(
            {
                "repo": "acme/unrelated",
                "description": "unrelated project",
                "stars": 99999,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 10,
            },
            need="pomodoro",
            gate_override="green",
            now=now,
        )
        self.assertEqual(fit_zero["scores"]["fit"], 0)
        dec = decide_verdict([fit_zero, table_gen], need="做一个 markdown 表格工具", search_complete=True)
        self.assertEqual(dec["verdict"], "Unverified")
        self.assertIn("owner/table-generator", dec["reason"])

    def test_extract_verdict_from_browser_exported_markdown(self):
        record = build_verdict_record(
            need="video clipper",
            queries=["video clipper"],
            candidates=[],
            generated_at="2026-12-26T00:00:00Z",
            search_complete=True,
        )
        browser_md = (
            "# Reuse-Before-Build Verdict: Build\n\n"
            f"<!-- RBB:VERDICT:JSON {json.dumps(record, ensure_ascii=False)} -->\n"
        )
        self.assertEqual(extract_verdict_from_markdown(browser_md), record)

    def test_license_expression_and_fail_closed_cases(self):
        self.assertEqual(assess_license("mit").score, 2)
        self.assertEqual(assess_license("mit").spdx, "MIT")
        self.assertEqual(assess_license("MIT OR Apache-2.0").score, 2)
        self.assertEqual(assess_license("MIT AND AGPL-3.0").score, 0)
        self.assertEqual(assess_license("Apache-2.0 WITH LLVM-exception").score, 2)
        self.assertEqual(assess_license("GPL-3.0+").score, 1)
        self.assertEqual(assess_license("UNLICENSED").score, 0)
        self.assertEqual(assess_license("   ").score, 0)
        self.assertEqual(assess_license("SSPL-1.0").score, 0)
        self.assertEqual(assess_license("BSL-1.1").score, 0)
        self.assertEqual(assess_license("BUSL-1.1").score, 0)
        self.assertEqual(assess_license("CC-BY-NC-4.0").score, 0)
        self.assertNotEqual(
            assess_license("NONE").obligation,
            assess_license("NOASSERTION").obligation,
        )

    def test_packages_validation_http_degradation_and_pypi_classifiers(self):
        from server.providers.packages import _fetch_json, search_crates

        for bad_name in ("..", ".", "-bad", "foo/bar"):
            pkg, err = lookup_pypi(bad_name)
            self.assertIsNone(pkg)
            self.assertEqual(err, "invalid_package_name")

        with patch("urllib.request.urlopen", side_effect=http.client.RemoteDisconnected("closed")):
            data, err = _fetch_json("https://pypi.org/pypi/requests/json")
            self.assertIsNone(data)
            self.assertEqual(err, "network_error(RemoteDisconnected)")

        http_429 = urllib.error.HTTPError("https://pypi.org/pypi/x/json", 429, "Too Many Requests", {}, None)
        with patch("urllib.request.urlopen", side_effect=http_429):
            data429, err429 = _fetch_json("https://pypi.org/pypi/x/json")
            self.assertIsNone(data429)
            self.assertEqual(err429, "rate_limited(http 429)")

        pypi_unknown, err_unk = lookup_pypi(
            "demo-pkg",
            fetcher=lambda _u: (
                {
                    "info": {
                        "name": "demo-pkg",
                        "version": "1.2.3",
                        "license": "UNKNOWN",
                        "classifiers": ["License :: OSI Approved :: MIT License"],
                        "project_urls": {"source": "https://github.com/acme/demo-pkg"},
                    }
                },
                None,
            ),
        )
        self.assertIsNone(err_unk)
        assert pypi_unknown is not None
        self.assertEqual(pypi_unknown["license"], "MIT")
        self.assertEqual(pypi_unknown["url"], "https://github.com/acme/demo-pkg")

        pypi_no_cls, _ = lookup_pypi(
            "no-cls-pkg",
            fetcher=lambda _u: ({"info": {"name": "no-cls-pkg", "version": "0.1", "license": "UNKNOWN"}}, None),
        )
        assert pypi_no_cls is not None
        self.assertEqual(pypi_no_cls["license"], "unavailable")

        self.assertEqual(search_npm("   "), ([], None))
        self.assertEqual(search_crates("   "), ([], None))

        tmp = Path(tempfile.mkdtemp(prefix="rbb_ttl0_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        zero_cache = DiskCache(tmp, ttl_seconds=0)
        zero_cache.set("ns", "k", {"ok": True})
        self.assertIsNone(zero_cache.get("ns", "k"))


if __name__ == "__main__":
    unittest.main()
