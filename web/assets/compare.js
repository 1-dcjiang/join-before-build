(function () {
  "use strict";

  var el = function (id) { return document.getElementById(id); };
  var FALLBACK_CANONICAL_DIGESTS = {
    "sha256:a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4": "en",
    "sha256:d4a3508c0c6fed896aca955f967eda04af321445ed9e87cf6f469dde9cef8144": "zh"
  };

  function getHosts() {
    return (typeof HOSTS !== "undefined" && Array.isArray(HOSTS)) ? HOSTS : [];
  }

  function getPreviews() {
    return (typeof PREVIEWS !== "undefined" && PREVIEWS && typeof PREVIEWS === "object") ? PREVIEWS : {};
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function findHost(slug) {
    return getHosts().filter(function (x) { return x && x.slug === slug; })[0];
  }

  function partsOf(h) {
    var previews = getPreviews();
    var p = h && previews[h.slug];
    if (!p || typeof p !== "object") {
      return { wrap: ["（暂无预览）"], rules: [], tail: [] };
    }
    return {
      wrap: Array.isArray(p.wrap) ? p.wrap : [],
      rules: Array.isArray(p.rules) ? p.rules : [],
      tail: Array.isArray(p.tail) ? p.tail : []
    };
  }

  function getCanonicalDigests() {
    var digests = {};
    Object.keys(FALLBACK_CANONICAL_DIGESTS).forEach(function (k) {
      digests[k] = FALLBACK_CANONICAL_DIGESTS[k];
    });
    var enHost = findHost("claude-code");
    var zhHost = findHost("chatgpt");
    if (enHost && enHost.invariants_digest) digests[enHost.invariants_digest] = "en";
    if (zhHost && zhHost.invariants_digest) digests[zhHost.invariants_digest] = "zh";
    if (typeof MANIFEST_META !== "undefined" && MANIFEST_META && typeof MANIFEST_META === "object") {
      if (MANIFEST_META.invariants_digest) digests[MANIFEST_META.invariants_digest] = "canonical";
      if (Array.isArray(MANIFEST_META.canonical_invariants_digests)) {
        MANIFEST_META.canonical_invariants_digests.forEach(function (d) {
          if (d) digests[d] = "canonical";
        });
      }
    }
    return digests;
  }

  /* ── 下拉框 ── */
  function fillSelects() {
    var hosts = getHosts();
    var opts = hosts.map(function (h) {
      return '<option value="' + esc(h.slug) + '">' + esc(h.name) + '（' + esc(h.class) + ' 类）</option>';
    }).join("");

    var l = el("select-left");
    var r = el("select-right");
    if (!l || !r) return;
    l.innerHTML = opts;
    r.innerHTML = opts;
    l.value = hosts[0] ? hosts[0].slug : "";
    r.value = hosts[hosts.length - 1] ? hosts[hosts.length - 1].slug : "";
  }

  /* ── 头信息 ── */
  function renderHead(target, h, side) {
    var node = el(target);
    if (!node) return;
    var rows = [
      ["宿主", h.name],
      ["类别", (h.class == null ? "" : h.class) + " 类"],
      ["变体", h.variant],
      ["目标", h.target]
    ];
    node.innerHTML =
      '<span class="tag">' + esc(side) + '</span>' +
      rows.map(function (kv) {
        return '<div class="verify-row"><span class="k">' + esc(kv[0]) + '</span>' +
               '<span class="v">' + esc(kv[1]) + '</span></div>';
      }).join("");
  }

  /* ── 构造一栏的 HTML ──
     wrap / tail：逐行对比，不同则高亮
     rules：逐条对比，不同则高亮，并计差异 */
  function buildColumn(me, other) {
    var lines = [];
    var diff = 0;

    /* 1. 包装段：逐行比（只比前 min 长度，超出部分视为新增） */
    var wMax = Math.max(me.wrap.length, other.wrap.length);
    for (var i = 0; i < wMax; i++) {
      var a = me.wrap[i];
      var b = other.wrap[i];
      var sameW = (a === b);
      if (!sameW) diff++;
      lines.push({ text: a === undefined ? "" : a, pad: a === undefined, diff: !sameW });
    }

    /* 2. 规则段：逐条比 */
    var rMax = Math.max(me.rules.length, other.rules.length);
    for (var j = 0; j < rMax; j++) {
      var c = me.rules[j];
      var d = other.rules[j];
      var sameR = (c === d);
      if (!sameR) diff++;
      lines.push({ text: c === undefined ? "" : c, pad: c === undefined, diff: !sameR, rule: true });
    }

    /* 3. 尾部段 */
    var tMax = Math.max(me.tail.length, other.tail.length);
    for (var k = 0; k < tMax; k++) {
      var e = me.tail[k];
      var f = other.tail[k];
      var sameT = (e === f);
      if (!sameT) diff++;
      lines.push({ text: e === undefined ? "" : e, pad: e === undefined, diff: !sameT });
    }

    var realNo = 0;
    var html = lines.map(function (ln) {
      var noText = ln.pad ? "" : String(++realNo);
      return '<div class="ln' + (ln.diff ? " diff" : "") + (ln.rule ? " rule" : "") + (ln.pad ? " pad" : "") + '">' +
               '<span class="no">' + noText + '</span>' +
               '<span>' + esc(ln.text) + '</span>' +
             '</div>';
    }).join("");

    return { html: '<pre class="code">' + html + '</pre>', diff: diff };
  }

  /* ── 渲染 ── */
  function renderBody() {
    var hosts = getHosts();
    var leftSel = el("select-left");
    var rightSel = el("select-right");
    var tag = el("diff-summary");

    if (!hosts.length) {
      if (el("head-left")) el("head-left").innerHTML = "";
      if (el("head-right")) el("head-right").innerHTML = "";
      if (el("body-left")) el("body-left").innerHTML = '<p class="empty">暂无可对比的宿主数据。</p>';
      if (el("body-right")) el("body-right").innerHTML = '<p class="empty">暂无可对比的宿主数据。</p>';
      if (tag) {
        tag.textContent = "暂无宿主数据";
        tag.className = "tag warn";
      }
      return;
    }

    var lh = findHost(leftSel ? leftSel.value : "");
    var rh = findHost(rightSel ? rightSel.value : "");
    if (!lh || !rh) return;

    renderHead("head-left", lh, "左");
    renderHead("head-right", rh, "右");

    var lp = partsOf(lh);
    var rp = partsOf(rh);

    var left = buildColumn(lp, rp);
    var right = buildColumn(rp, lp);

    if (el("body-left")) el("body-left").innerHTML = left.html;
    if (el("body-right")) el("body-right").innerHTML = right.html;

    /* 规则段是否完全一致 —— 这是产品要说的话 */
    var hasBothRules = lp.rules.length > 0 && rp.rules.length > 0;
    var rulesSame = hasBothRules &&
                    lp.rules.length === rp.rules.length &&
                    lp.rules.every(function (x, i) { return x === rp.rules[i]; });

    if (!tag) return;
    if (!hasBothRules) {
      tag.textContent = "⚠ 规则正文为空（越界）";
      tag.className = "tag warn";
    } else if (rulesSame) {
      tag.textContent = "规则正文完全一致 · 包装 " + left.diff + " 行不同";
      tag.className = "tag ok";
    } else {
      var digests = getCanonicalDigests();
      var ld = lh.invariants_digest;
      var rd = rh.invariants_digest;
      var bilingualCanonical = Boolean(
        ld && rd && ld !== rd &&
        Object.prototype.hasOwnProperty.call(digests, ld) &&
        Object.prototype.hasOwnProperty.call(digests, rd)
      );
      if (bilingualCanonical) {
        tag.textContent = "规则语义一致（中 / 英权威双语版）";
        tag.className = "tag ok";
      } else {
        tag.textContent = "⚠ 规则正文不一致（越界）";
        tag.className = "tag warn";
      }
    }
  }

  var selectLeft = el("select-left");
  var selectRight = el("select-right");
  if (selectLeft) selectLeft.addEventListener("change", renderBody);
  if (selectRight) selectRight.addEventListener("change", renderBody);

  fillSelects();
  renderBody();
})();