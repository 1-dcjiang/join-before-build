"""Static HTML/CSS contract tests for A/B tools UI, mobile 390px tables, markers, and CSP."""

from __future__ import annotations

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

from scripts import ab_eval as ab

ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT / "index.html"
EXPERIMENTS_MD = ROOT / "docs" / "EXPERIMENTS.md"
WEB_DIR = ROOT / "web"

AB_TOOLS_BEGIN = "<!-- RBB:AB_TOOLS:BEGIN -->"
AB_TOOLS_END = "<!-- RBB:AB_TOOLS:END -->"
AB_BEGIN = "<!-- RBB:AB:BEGIN -->"
AB_END = "<!-- RBB:AB:END -->"

_EXTERNAL_URL_RE = re.compile(r"(?:^|[\s,])(?:https?:)?//", re.IGNORECASE)
_CSS_EXTERNAL_RE = re.compile(r"@import\b|url\(\s*['\"]?(?:https?:)?//", re.IGNORECASE)
_CSP_EXTERNAL_HOST_RE = re.compile(r"(?:https?:)?//", re.IGNORECASE)


class _HtmlInspector(HTMLParser):
    """Lightweight stdlib HTML parser for meta tags, asset references, and style blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.metas: list[dict[str, str]] = []
        self.asset_refs: list[tuple[str, str, str]] = []
        self.styles: list[str] = []
        self.inline_styles: list[str] = []
        self.elements_by_id: dict[str, tuple[str, dict[str, str]]] = {}
        self.header_navs: list[dict[str, str]] = []
        self._in_style = False
        self._style_chunks: list[str] = []
        self._header_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "meta":
            self.metas.append(attr_map)
        if "id" in attr_map and attr_map["id"].strip():
            self.elements_by_id[attr_map["id"].strip()] = (t, attr_map)
        if t == "header":
            self._header_depth += 1
        elif t == "nav" and self._header_depth > 0:
            self.header_navs.append(attr_map)
        if "style" in attr_map and attr_map["style"].strip():
            self.inline_styles.append(attr_map["style"])
        if t in ("script", "img", "iframe", "source", "audio", "video", "embed"):
            for attr_name in ("src", "srcset"):
                if attr_name in attr_map and attr_map[attr_name].strip():
                    self.asset_refs.append((t, attr_name, attr_map[attr_name].strip()))
        elif t == "link":
            if "href" in attr_map and attr_map["href"].strip():
                self.asset_refs.append((t, "href", attr_map["href"].strip()))
        elif t == "object":
            if "data" in attr_map and attr_map["data"].strip():
                self.asset_refs.append((t, "data", attr_map["data"].strip()))
        if t == "style":
            self._in_style = True
            self._style_chunks = []

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "header" and self._header_depth > 0:
            self._header_depth -= 1
        if t == "style" and self._in_style:
            self.styles.append("".join(self._style_chunks))
            self._in_style = False
            self._style_chunks = []


def _inspect_html(path: Path) -> _HtmlInspector:
    inspector = _HtmlInspector()
    inspector.feed(path.read_text(encoding="utf-8"))
    inspector.close()
    return inspector


def _parse_css_declarations(body: str) -> dict[str, str]:
    """Parse semicolon-delimited CSS declarations into {property: normalized_value}."""
    decls: dict[str, str] = {}
    for decl in body.split(";"):
        if ":" not in decl:
            continue
        prop, val = decl.split(":", 1)
        prop = prop.strip().lower()
        val = " ".join(val.split()).lower()
        if prop:
            decls[prop] = val
    return decls


def _parse_css_rules(css_text: str) -> dict[str, dict[str, str]]:
    """Parse top-level CSS rules into {normalized_selector: {property: value}}."""
    cleaned = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    rules: dict[str, dict[str, str]] = {}
    i = 0
    n = len(cleaned)
    while i < n:
        brace = cleaned.find("{", i)
        if brace == -1:
            break
        prelude = " ".join(cleaned[i:brace].split())
        depth = 1
        j = brace + 1
        while j < n and depth > 0:
            if cleaned[j] == "{":
                depth += 1
            elif cleaned[j] == "}":
                depth -= 1
            j += 1
        body = cleaned[brace + 1 : j - 1]
        i = j
        if not prelude or prelude.startswith("@"):
            continue
        decls = _parse_css_declarations(body)
        for selector in prelude.split(","):
            norm_sel = " ".join(selector.split())
            if norm_sel:
                rules.setdefault(norm_sel, {}).update(decls)
    return rules


def _parse_media_css_rules(css_text: str, media_query: str) -> dict[str, dict[str, str]]:
    """Parse and merge CSS rules inside all matching @media blocks."""
    cleaned = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    target = " ".join(f"@media {media_query}".split()).lower()
    merged: dict[str, dict[str, str]] = {}
    i = 0
    n = len(cleaned)
    while i < n:
        brace = cleaned.find("{", i)
        if brace == -1:
            break
        prelude = " ".join(cleaned[i:brace].split()).lower()
        depth = 1
        j = brace + 1
        while j < n and depth > 0:
            if cleaned[j] == "{":
                depth += 1
            elif cleaned[j] == "}":
                depth -= 1
            j += 1
        body = cleaned[brace + 1 : j - 1]
        i = j
        if prelude == target:
            for selector, decls in _parse_css_rules(body).items():
                merged.setdefault(selector, {}).update(decls)
    return merged


def _parse_csp(content: str) -> dict[str, list[str]]:
    directives: dict[str, list[str]] = {}
    for part in content.split(";"):
        tokens = part.strip().split()
        if tokens:
            directives[tokens[0].lower()] = tokens[1:]
    return directives


def _find_csp_meta(inspector: _HtmlInspector) -> str | None:
    for meta in inspector.metas:
        if meta.get("http-equiv", "").strip().lower() == "content-security-policy":
            return meta.get("content", "").strip()
    return None


class TestAbToolsUiContracts(unittest.TestCase):
    """Static UI contracts for index.html, docs/EXPERIMENTS.md markers, mobile 390px tables, and CSP."""

    def test_index_mobile_table_wrap_and_viewport_rules(self) -> None:
        inspector = _inspect_html(INDEX_HTML)
        viewport_metas = [
            m.get("content", "")
            for m in inspector.metas
            if m.get("name", "").strip().lower() == "viewport"
        ]
        self.assertTrue(viewport_metas, "index.html missing <meta name='viewport'>")
        self.assertIn("width=device-width", viewport_metas[0])

        rules = _parse_css_rules("\n".join(inspector.styles))
        self.assertIn(".ab-table-wrap", rules, "index.html missing .ab-table-wrap CSS rule")
        wrap_rule = rules[".ab-table-wrap"]
        self.assertEqual(
            wrap_rule.get("overflow-x", "").split()[0],
            "auto",
            ".ab-table-wrap must define overflow-x: auto for mobile horizontal scrolling",
        )
        self.assertEqual(
            wrap_rule.get("-webkit-overflow-scrolling", "").split()[0],
            "touch",
            ".ab-table-wrap must preserve -webkit-overflow-scrolling: touch",
        )

    def test_index_ab_table_cases_min_width_and_nowrap_rules(self) -> None:
        inspector = _inspect_html(INDEX_HTML)
        rules = _parse_css_rules("\n".join(inspector.styles))

        self.assertIn(".ab-table-cases", rules, "index.html missing .ab-table-cases CSS rule")
        min_width_val = rules[".ab-table-cases"].get("min-width", "")
        match = re.match(r"^(\d+(?:\.\d+)?)px\b", min_width_val)
        self.assertIsNotNone(match, f".ab-table-cases min-width must be in px, got {min_width_val!r}")
        assert match is not None
        self.assertGreaterEqual(
            float(match.group(1)),
            500.0,
            f".ab-table-cases min-width must be >= 500px for readable mobile tables, got {min_width_val!r}",
        )

        non_first_sel = ".ab-table-cases td:not(:first-child)"
        self.assertIn(non_first_sel, rules, f"index.html missing {non_first_sel} CSS rule")
        self.assertEqual(
            rules[non_first_sel].get("white-space", "").split()[0],
            "nowrap",
            f"{non_first_sel} must set white-space: nowrap",
        )

        self.assertIn(".ab-table-cases th", rules, "index.html missing .ab-table-cases th CSS rule")
        self.assertEqual(
            rules[".ab-table-cases th"].get("white-space", "").split()[0],
            "nowrap",
            ".ab-table-cases th must set white-space: nowrap",
        )

        first_sel = ".ab-table-cases td:first-child"
        self.assertIn(first_sel, rules, f"index.html missing {first_sel} CSS rule")
        first_min_w = re.match(r"^(\d+(?:\.\d+)?)px\b", rules[first_sel].get("min-width", ""))
        self.assertIsNotNone(first_min_w, f"{first_sel} must define min-width in px")
        assert first_min_w is not None
        self.assertGreaterEqual(float(first_min_w.group(1)), 100.0)

    def test_index_and_readme_contain_both_ab_marker_pairs_in_valid_order(self) -> None:
        self.assertEqual(ab.AB_TOOLS_BEGIN, AB_TOOLS_BEGIN)
        self.assertEqual(ab.AB_TOOLS_END, AB_TOOLS_END)
        self.assertEqual(ab.AB_BEGIN, AB_BEGIN)
        self.assertEqual(ab.AB_END, AB_END)

        for doc_path in (INDEX_HTML, EXPERIMENTS_MD):
            with self.subTest(doc=doc_path.name):
                text = doc_path.read_text(encoding="utf-8")
                for marker in (AB_TOOLS_BEGIN, AB_TOOLS_END, AB_BEGIN, AB_END):
                    self.assertEqual(
                        text.count(marker),
                        1,
                        f"{doc_path.name} must contain exactly one {marker}",
                    )

                tools_begin_idx = text.index(AB_TOOLS_BEGIN)
                tools_end_idx = text.index(AB_TOOLS_END)
                ab_begin_idx = text.index(AB_BEGIN)
                ab_end_idx = text.index(AB_END)

                self.assertLess(
                    tools_begin_idx,
                    tools_end_idx,
                    f"{doc_path.name}: AB_TOOLS BEGIN must appear before END",
                )
                self.assertLess(
                    ab_begin_idx,
                    ab_end_idx,
                    f"{doc_path.name}: AB BEGIN must appear before END",
                )
                self.assertTrue(
                    tools_end_idx < ab_begin_idx or ab_end_idx < tools_begin_idx,
                    f"{doc_path.name}: AB_TOOLS and AB marker ranges must not overlap",
                )

    def test_index_preserves_csp_meta_and_strict_directives(self) -> None:
        inspector = _inspect_html(INDEX_HTML)
        csp_raw = _find_csp_meta(inspector)
        self.assertTrue(csp_raw, "index.html must preserve <meta http-equiv='Content-Security-Policy'>")
        assert csp_raw is not None

        directives = _parse_csp(csp_raw)
        self.assertEqual(directives.get("default-src"), ["'self'"])
        self.assertEqual(directives.get("script-src"), ["'self'"])
        self.assertIn("'self'", directives.get("style-src", []))
        self.assertEqual(directives.get("object-src"), ["'none'"])
        self.assertEqual(directives.get("base-uri"), ["'self'"])

        for directive_name in ("default-src", "script-src", "style-src"):
            for token in directives.get(directive_name, []):
                self.assertIsNone(
                    _CSP_EXTERNAL_HOST_RE.search(token),
                    f"index.html CSP {directive_name} must not allow external CDN host: {token!r}",
                )

    def test_index_has_zero_external_cdn_stylesheet_or_script_assets(self) -> None:
        inspector = _inspect_html(INDEX_HTML)
        for tag, attr_name, value in inspector.asset_refs:
            self.assertIsNone(
                _EXTERNAL_URL_RE.search(value),
                f"index.html <{tag} {attr_name}={value!r}> violates zero external CDN assets",
            )
        for css_chunk in (*inspector.styles, *inspector.inline_styles):
            self.assertIsNone(
                _CSS_EXTERNAL_RE.search(css_chunk),
                f"index.html CSS contains external stylesheet/asset reference: {css_chunk[:120]!r}",
            )

    def test_all_static_web_pages_and_css_preserve_csp_and_zero_external_assets(self) -> None:
        html_files = [
            INDEX_HTML,
            WEB_DIR / "index.html",
            WEB_DIR / "compare.html",
            WEB_DIR / "evidence.html",
            WEB_DIR / "workshop.html",
        ]
        for html_path in html_files:
            with self.subTest(page=str(html_path.relative_to(ROOT))):
                inspector = _inspect_html(html_path)
                csp_raw = _find_csp_meta(inspector)
                self.assertTrue(csp_raw, f"{html_path.name} missing CSP <meta>")
                assert csp_raw is not None
                directives = _parse_csp(csp_raw)
                self.assertEqual(directives.get("default-src"), ["'self'"])
                self.assertEqual(directives.get("object-src"), ["'none'"])
                self.assertEqual(directives.get("base-uri"), ["'self'"])
                for directive_name in ("script-src", "style-src"):
                    for token in directives.get(directive_name, []):
                        self.assertIsNone(
                            _CSP_EXTERNAL_HOST_RE.search(token),
                            f"{html_path.name} CSP {directive_name} references external host {token!r}",
                        )
                for tag, attr_name, value in inspector.asset_refs:
                    self.assertIsNone(
                        _EXTERNAL_URL_RE.search(value),
                        f"{html_path.name} <{tag} {attr_name}={value!r}> references external asset",
                    )
                for css_chunk in (*inspector.styles, *inspector.inline_styles):
                    self.assertIsNone(
                        _CSS_EXTERNAL_RE.search(css_chunk),
                        f"{html_path.name} inline/style CSS references external asset",
                    )

        for css_path in (WEB_DIR / "assets" / "app.css", WEB_DIR / "assets" / "workshop.css"):
            with self.subTest(css=str(css_path.relative_to(ROOT))):
                css_text = css_path.read_text(encoding="utf-8")
                self.assertIsNone(
                    _CSS_EXTERNAL_RE.search(css_text),
                    f"{css_path.name} must not contain @import or external url(...) assets",
                )

    def test_mobile_390px_css_fixes_in_app_and_workshop_css(self) -> None:
        app_css = (WEB_DIR / "assets" / "app.css").read_text(encoding="utf-8")
        app_rules = _parse_css_rules(app_css)
        app_mobile_720 = _parse_media_css_rules(app_css, "(max-width: 720px)")

        self.assertIn(".card", app_rules, "web/assets/app.css missing .card rule")
        self.assertEqual(
            app_rules[".card"].get("min-width"),
            "0",
            "web/assets/app.css .card must set min-width: 0 for 390px mobile overflow protection",
        )

        self.assertIn(".tag", app_rules, "web/assets/app.css missing .tag rule")
        self.assertEqual(
            app_rules[".tag"].get("overflow-wrap"),
            "anywhere",
            "web/assets/app.css .tag must set overflow-wrap: anywhere",
        )

        select_sel = ".compare-pickers .picker select"
        self.assertIn(select_sel, app_rules, f"web/assets/app.css missing {select_sel} rule")
        self.assertEqual(
            app_rules[select_sel].get("min-width"),
            "0",
            f"web/assets/app.css {select_sel} must set min-width: 0",
        )

        simple_panel_sel = 'body[data-ui-mode="simple"] .panel'
        self.assertIn(
            simple_panel_sel,
            app_mobile_720,
            f"web/assets/app.css missing {simple_panel_sel} inside @media (max-width: 720px)",
        )
        simple_panel_pad = app_mobile_720[simple_panel_sel].get("padding", "")
        simple_pad_px = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)px\b", simple_panel_pad)]
        self.assertTrue(
            simple_pad_px and all(v <= 16.0 for v in simple_pad_px),
            f"{simple_panel_sel} mobile padding must be compact (<= 16px), got {simple_panel_pad!r}",
        )

        workshop_css = (WEB_DIR / "assets" / "workshop.css").read_text(encoding="utf-8")
        workshop_rules = _parse_css_rules(workshop_css)
        workshop_mobile_640 = _parse_media_css_rules(workshop_css, "(max-width: 640px)")

        for wrap_sel in (".drawer-tabs", ".plugin-file-row"):
            self.assertIn(wrap_sel, workshop_rules, f"web/assets/workshop.css missing {wrap_sel} rule")
            self.assertEqual(
                workshop_rules[wrap_sel].get("flex-wrap"),
                "wrap",
                f"web/assets/workshop.css {wrap_sel} must set flex-wrap: wrap",
            )

        pf_name_sel = ".plugin-file-row .pf-name"
        self.assertIn(pf_name_sel, workshop_rules, f"web/assets/workshop.css missing {pf_name_sel} rule")
        self.assertEqual(
            workshop_rules[pf_name_sel].get("overflow-wrap"),
            "anywhere",
            f"web/assets/workshop.css {pf_name_sel} must set overflow-wrap: anywhere",
        )

        self.assertIn(
            "#ws-target-host",
            workshop_mobile_640,
            "web/assets/workshop.css missing #ws-target-host rule inside @media (max-width: 640px)",
        )
        target_host_rule = workshop_mobile_640["#ws-target-host"]
        flex_val = target_host_rule.get("flex", "")
        width_val = target_host_rule.get("width", "")
        self.assertTrue(
            "1 1 100%" in flex_val or width_val.startswith("100%"),
            f"#ws-target-host inside @media (max-width: 640px) must span full width, got {target_host_rule!r}",
        )
        self.assertEqual(
            target_host_rule.get("min-width"),
            "0",
            "#ws-target-host inside @media (max-width: 640px) must set min-width: 0",
        )

    def test_evidence_html_mobile_nav_and_grid_contracts(self) -> None:
        evidence = _inspect_html(WEB_DIR / "evidence.html")
        self.assertTrue(evidence.header_navs, "web/evidence.html missing <nav> inside <header>")
        self.assertTrue(
            any("topnav-group" in nav.get("class", "").split() for nav in evidence.header_navs),
            "web/evidence.html header <nav> must use class='topnav-group'",
        )

        self.assertIn("checks", evidence.elements_by_id, "web/evidence.html missing #checks element")
        _, checks_attrs = evidence.elements_by_id["checks"]
        checks_style = _parse_css_declarations(checks_attrs.get("style", ""))
        self.assertEqual(
            re.sub(r"\s+", "", checks_style.get("grid-template-columns", "")),
            "minmax(0,1fr)",
            "web/evidence.html #checks must use grid-template-columns: minmax(0,1fr)",
        )

        for input_id in ("need-input", "gh-token-input", "audit-repo-input"):
            with self.subTest(input_id=input_id):
                self.assertIn(
                    input_id,
                    evidence.elements_by_id,
                    f"web/evidence.html missing #{input_id} input",
                )
                _, input_attrs = evidence.elements_by_id[input_id]
                input_style = _parse_css_declarations(input_attrs.get("style", ""))
                self.assertEqual(
                    input_style.get("flex"),
                    "1 1 200px",
                    f"web/evidence.html #{input_id} must set flex: 1 1 200px",
                )
                self.assertEqual(
                    input_style.get("min-width"),
                    "0",
                    f"web/evidence.html #{input_id} must set min-width: 0",
                )

        index = _inspect_html(INDEX_HTML)
        index_mobile_640 = _parse_media_css_rules("\n".join(index.styles), "(max-width: 640px)")
        for sel in (".ab-section", ".example-box"):
            with self.subTest(selector=sel):
                self.assertIn(
                    sel,
                    index_mobile_640,
                    f"index.html missing {sel} rule inside @media (max-width: 640px)",
                )
                pad_val = index_mobile_640[sel].get("padding", "")
                self.assertIsNotNone(
                    re.fullmatch(r"(?:\d+(?:\.\d+)?px\s*){1,4}", pad_val),
                    f"index.html mobile {sel} padding must use px values, got {pad_val!r}",
                )
                pad_px = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)px\b", pad_val)]
                self.assertTrue(
                    pad_px and all(v <= 16.0 for v in pad_px),
                    f"index.html mobile {sel} padding must be compact (<= 16px), got {pad_val!r}",
                )


if __name__ == "__main__":
    unittest.main()
