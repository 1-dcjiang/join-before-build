/* Original zero-dependency browser BYOK AI client for reuse-before-build Studio.
 * Exports window.RBBAiClient:
 *   - buildRequest(cfg, messages, opts): pure multi-protocol request builder (openai / anthropic / gemini)
 *   - extractResponseText(protocol, json): pure assistant text extractor across all 3 protocols
 *   - extractFinishInfo(protocol, json): pure finish_reason / stop_reason / finishReason & truncation detector
 *   - parseMultiFileResponse(rawText, fallbackFile): ===FILE: path=== parser with fence unwrapping & traversal guard
 *   - buildSystemPrompt(workbenchId, archetypeId): concise multi-file system prompt builder (skill / ui / plugin / workflow)
 *   - callChat(cfg, messages, opts): async fetch transport with sanitized error diagnostics & CORS hints
 *   - testConnection(cfg, opts): lightweight connectivity probe returning { ok, latencyMs, preview, error, corsHint }
 *   - generateArtifact(cfg, params): generate + optional lint + max 1 auto-repair round
 *   - repairArtifact(cfg, params): structured fix round using report.ai_fix_brief
 * Zero external network calls on load; safe in both browsers and Node.js test harnesses.
 */
(function (root) {
  "use strict";

  var CORS_HINT =
    "检测到浏览器网络或 CORS 跨域拦截：部分接口不允许前端页面直接请求。" +
    "建议改用原生支持浏览器 CORS 的 OpenRouter / Google Gemini / Anthropic Claude，" +
    "或使用本地 Ollama，或运行本机工作台（python start.py）通过本机服务调用。";

  var FALLBACK_PRESETS = {
    deepseek: {
      id: "deepseek",
      protocol: "openai",
      baseUrl: "https://api.deepseek.com/v1",
      model: "deepseek-flash",
      requiresKey: true
    },
    openai: {
      id: "openai",
      protocol: "openai",
      baseUrl: "https://api.openai.com/v1",
      model: "gpt-5.4-mini",
      requiresKey: true
    },
    openrouter: {
      id: "openrouter",
      protocol: "openai",
      baseUrl: "https://openrouter.ai/api/v1",
      model: "anthropic/claude-sonnet-5.6",
      requiresKey: true
    },
    gemini: {
      id: "gemini",
      protocol: "gemini",
      baseUrl: "https://generativelanguage.googleapis.com/v1beta",
      model: "gemini-3.8-flash",
      requiresKey: true
    },
    anthropic: {
      id: "anthropic",
      protocol: "anthropic",
      baseUrl: "https://api.anthropic.com/v1",
      model: "claude-sonnet-5-6",
      requiresKey: true
    },
    ollama: {
      id: "ollama",
      protocol: "openai",
      baseUrl: "http://127.0.0.1:11434/v1",
      model: "qwen2.5-coder:7b",
      requiresKey: false
    },
    custom: {
      id: "custom",
      protocol: "openai",
      baseUrl: "",
      model: "",
      requiresKey: true
    }
  };

  function resolvePreset(provider) {
    var key = String(provider == null ? "" : provider).trim().toLowerCase();
    if (!key) return null;
    var core = root.RBBStudioCore;
    if (core && typeof core.getPreset === "function") {
      var fromCore = core.getPreset(key);
      if (fromCore && (!fromCore.id || String(fromCore.id).trim().toLowerCase() === key)) {
        return fromCore;
      }
    }
    if (Object.prototype.hasOwnProperty.call(FALLBACK_PRESETS, key)) {
      return FALLBACK_PRESETS[key];
    }
    return null;
  }

  function resolveConfig(cfg) {
    var c = cfg && typeof cfg === "object" ? cfg : {};
    var provider = String(c.provider || "").trim().toLowerCase();
    var preset = provider ? resolvePreset(provider) : null;
    var isCustom = provider === "custom";
    var protocol = String(c.protocol || (preset && preset.protocol) || "openai").trim().toLowerCase();
    var baseUrl = String(c.baseUrl || (!isCustom && preset && preset.baseUrl) || "").trim().replace(/\/+$/, "");
    var model = String(c.model || (!isCustom && preset && preset.model) || "").trim();
    var apiKey = String(c.apiKey || "").trim();
    return {
      provider: provider || (preset && preset.id) || "",
      protocol: protocol,
      baseUrl: baseUrl,
      model: model,
      apiKey: apiKey,
      temperature: c.temperature,
      maxTokens: c.maxTokens
    };
  }

  function parseOptionalNumber(val) {
    if (val === undefined || val === null || typeof val === "boolean") return undefined;
    if (typeof val === "string" && !val.trim()) return undefined;
    var num = Number(val);
    return Number.isFinite(num) ? num : undefined;
  }

  function parsePositiveInt(val) {
    var num = parseOptionalNumber(val);
    if (num === undefined) return undefined;
    var floored = Math.floor(num);
    return floored > 0 ? floored : undefined;
  }

  function redactSecret(text, apiKey) {
    var out = String(text == null ? "" : text);
    var key = String(apiKey || "").trim();
    if (key) {
      out = out.split(key).join("[REDACTED]");
      try {
        var encoded = encodeURIComponent(key);
        if (encoded && encoded !== key) {
          out = out.split(encoded).join("[REDACTED]");
        }
      } catch (e) {
        /* ignore encoding errors */
      }
    }
    out = out.replace(/(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi, "$1[REDACTED]");
    out = out.replace(/([?&]key=)[^&\s]+/gi, "$1[REDACTED]");
    return out;
  }

  function normalizeMessages(messages) {
    if (!Array.isArray(messages)) return [];
    var out = [];
    for (var i = 0; i < messages.length; i++) {
      var m = messages[i];
      if (!m || typeof m !== "object") continue;
      var role = String(m.role || "user").trim().toLowerCase();
      var content = m.content == null ? "" : String(m.content);
      out.push({ role: role, content: content });
    }
    return out;
  }

  /* ── 1. Pure multi-protocol request builder ── */
  function buildRequest(cfg, messages, opts) {
    var rc = resolveConfig(cfg);
    var o = opts && typeof opts === "object" ? opts : {};
    var protocol = rc.protocol;
    var baseUrl = rc.baseUrl;
    var model = rc.model;
    var apiKey = rc.apiKey;
    var rawApiKey = cfg && typeof cfg === "object" && cfg.apiKey != null ? String(cfg.apiKey) : "";
    var msgs = normalizeMessages(messages);

    if (!baseUrl) {
      throw new Error("Missing baseUrl in AI provider configuration.");
    }
    if (!model) {
      throw new Error("Missing model in AI provider configuration.");
    }
    if (/[\r\n]|[^\x00-\xff]/.test(rawApiKey) || /[\r\n]|[^\x00-\xff]/.test(apiKey)) {
      throw new Error("API Key contains invalid or non-ASCII characters.");
    }

    var u;
    try {
      u = new URL(baseUrl);
    } catch (e) {
      throw new Error("Invalid baseUrl in AI provider configuration.");
    }
    if (u.protocol !== "https:" && u.protocol !== "http:") {
      throw new Error("Invalid baseUrl protocol: only http and https are allowed.");
    }
    if (u.username || u.password) {
      throw new Error("Invalid baseUrl: embedded credentials are not allowed.");
    }
    u.hash = "";
    var basePath = u.pathname.replace(/\/+$/, "");

    var optTemp = parseOptionalNumber(o.temperature);
    var cfgTemp = parseOptionalNumber(rc.temperature);
    var explicitTemp = optTemp !== undefined ? optTemp : cfgTemp;

    var explicitMaxTokens = parsePositiveInt(o.maxTokens);
    if (explicitMaxTokens === undefined) explicitMaxTokens = parsePositiveInt(o.max_tokens);
    if (explicitMaxTokens === undefined) explicitMaxTokens = parsePositiveInt(rc.maxTokens);

    if (protocol === "openai") {
      u.pathname = /\/chat\/completions$/i.test(basePath)
        ? basePath
        : (basePath + "/chat/completions");
      var openaiUrl = u.toString();
      var openaiHeaders = {
        "Content-Type": "application/json"
      };
      if (apiKey) {
        openaiHeaders["Authorization"] = "Bearer " + apiKey;
      }
      var openaiBody = {
        model: model,
        messages: msgs
      };
      if (explicitTemp !== undefined) openaiBody.temperature = explicitTemp;
      if (explicitMaxTokens !== undefined) {
        if (rc.provider === "openai" || /(^|\.)openai\.com$/i.test(u.hostname)) {
          openaiBody.max_completion_tokens = explicitMaxTokens;
        } else {
          openaiBody.max_tokens = explicitMaxTokens;
        }
      }
      return {
        url: openaiUrl,
        headers: openaiHeaders,
        body: openaiBody
      };
    }

    if (protocol === "anthropic") {
      u.pathname = /\/messages$/i.test(basePath)
        ? basePath
        : (basePath + "/messages");
      var anthropicUrl = u.toString();
      var anthropicHeaders = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
        "anthropic-dangerous-direct-browser-access": "true"
      };
      if (apiKey) {
        anthropicHeaders["x-api-key"] = apiKey;
      }
      var sysParts = [];
      var convo = [];
      for (var i = 0; i < msgs.length; i++) {
        if (msgs[i].role === "system") {
          if (msgs[i].content) sysParts.push(msgs[i].content);
        } else {
          convo.push({
            role: msgs[i].role === "assistant" ? "assistant" : "user",
            content: msgs[i].content
          });
        }
      }
      var anthropicBody = {
        model: model,
        max_tokens: explicitMaxTokens !== undefined ? explicitMaxTokens : 16000,
        messages: convo
      };
      if (explicitTemp !== undefined) anthropicBody.temperature = explicitTemp;
      if (sysParts.length > 0) {
        anthropicBody.system = sysParts.join("\n\n");
      }
      return {
        url: anthropicUrl,
        headers: anthropicHeaders,
        body: anthropicBody
      };
    }

    if (protocol === "gemini") {
      var cleanModel = model.replace(/^models\//i, "");
      if (!cleanModel) {
        throw new Error("Missing model in AI provider configuration.");
      }
      if (/:generateContent$/i.test(basePath)) {
        u.pathname = basePath;
      } else {
        var geminiBasePath = basePath.replace(/\/models$/i, "");
        u.pathname = geminiBasePath + "/models/" + encodeURIComponent(cleanModel) + ":generateContent";
      }
      var geminiUrl = u.toString();
      var geminiHeaders = {
        "Content-Type": "application/json"
      };
      if (apiKey) {
        geminiHeaders["x-goog-api-key"] = apiKey;
      }
      var gemSysParts = [];
      var contents = [];
      for (var j = 0; j < msgs.length; j++) {
        if (msgs[j].role === "system") {
          if (msgs[j].content) gemSysParts.push(msgs[j].content);
        } else {
          contents.push({
            role: (msgs[j].role === "assistant" || msgs[j].role === "model") ? "model" : "user",
            parts: [{ text: msgs[j].content }]
          });
        }
      }
      var generationConfig = {};
      if (explicitTemp !== undefined) generationConfig.temperature = explicitTemp;
      if (explicitMaxTokens !== undefined) {
        generationConfig.maxOutputTokens = explicitMaxTokens;
      }
      var geminiBody = {
        contents: contents,
        generationConfig: generationConfig
      };
      if (gemSysParts.length > 0) {
        geminiBody.systemInstruction = {
          parts: [{ text: gemSysParts.join("\n\n") }]
        };
      }
      return {
        url: geminiUrl,
        headers: geminiHeaders,
        body: geminiBody
      };
    }

    throw new Error("Unsupported AI protocol: " + protocol);
  }

  /* ── 2. Pure multi-protocol response text extractor ── */
  function extractResponseText(protocol, json) {
    if (!json || typeof json !== "object") return "";
    var proto = String(protocol || "openai").trim().toLowerCase();

    if (proto === "openai") {
      var choices = Array.isArray(json.choices) ? json.choices : [];
      if (choices.length > 0 && choices[0]) {
        var c0 = choices[0];
        if (c0.message && c0.message.content !== undefined && c0.message.content !== null) {
          if (typeof c0.message.content === "string") {
            return c0.message.content;
          }
          if (Array.isArray(c0.message.content)) {
            return c0.message.content
              .map(function (part) {
                if (typeof part === "string") return part;
                if (part && typeof part.text === "string") return part.text;
                return "";
              })
              .join("");
          }
        }
        if (typeof c0.text === "string") return c0.text;
        if (c0.delta && typeof c0.delta.content === "string") return c0.delta.content;
      }
      if (typeof json.output_text === "string") return json.output_text;
      return "";
    }

    if (proto === "anthropic") {
      if (Array.isArray(json.content)) {
        var textBlocks = [];
        for (var i = 0; i < json.content.length; i++) {
          var blk = json.content[i];
          if (!blk || typeof blk !== "object") continue;
          if (blk.type === "text" && typeof blk.text === "string") {
            textBlocks.push(blk.text);
          } else if (!blk.type && typeof blk.text === "string") {
            textBlocks.push(blk.text);
          }
        }
        return textBlocks.join("\n");
      }
      if (typeof json.content === "string") return json.content;
      if (typeof json.completion === "string") return json.completion;
      return "";
    }

    if (proto === "gemini") {
      var candidates = Array.isArray(json.candidates) ? json.candidates : [];
      if (candidates.length > 0 && candidates[0] && candidates[0].content) {
        var parts = Array.isArray(candidates[0].content.parts) ? candidates[0].content.parts : [];
        var out = [];
        for (var k = 0; k < parts.length; k++) {
          var p = parts[k];
          if (p && !p.thought && typeof p.text === "string") {
            out.push(p.text);
          }
        }
        return out.join("");
      }
      if (typeof json.text === "string") return json.text;
      return "";
    }

    return "";
  }

  function extractFinishInfo(protocol, json) {
    if (!json || typeof json !== "object") {
      return { finishReason: "", truncated: false };
    }
    var proto = String(protocol || "openai").trim().toLowerCase();
    var reason = "";
    var truncated = false;

    if (proto === "openai") {
      var choices = Array.isArray(json.choices) ? json.choices : [];
      reason = (choices.length > 0 && choices[0] && choices[0].finish_reason) ? String(choices[0].finish_reason) : "";
      truncated = reason === "length" || reason === "max_tokens";
    } else if (proto === "anthropic") {
      reason = json.stop_reason ? String(json.stop_reason) : "";
      truncated = reason === "max_tokens";
    } else if (proto === "gemini") {
      var candidates = Array.isArray(json.candidates) ? json.candidates : [];
      reason = (candidates.length > 0 && candidates[0] && candidates[0].finishReason) ? String(candidates[0].finishReason) : "";
      truncated = reason === "MAX_TOKENS";
    }

    return {
      finishReason: String(reason || ""),
      truncated: Boolean(truncated)
    };
  }

  function formatTruncationWarning(finishReason) {
    return "模型输出达到最大长度上限被截断（" + (finishReason || "max_tokens") + "），请检查文件末尾是否完整。";
  }

  /* ── 3. Multi-file ===FILE: path=== parser with fence unwrap & traversal guard ── */
  function isUnsafeObjectKey(key) {
    return key === "__proto__" || Object.prototype.hasOwnProperty.call(Object.prototype, key);
  }

  function sanitizeRelativePath(rawPath) {
    var cleaned = String(rawPath == null ? "" : rawPath)
      .replace(/[\x00-\x1f\x7f]/g, "")
      .trim()
      .replace(/^["'`]+|["'`]+$/g, "")
      .trim()
      .replace(/\\/g, "/");
    if (!cleaned) return "";
    if (/^\/*[a-zA-Z]:/.test(cleaned)) return "";
    cleaned = cleaned.replace(/^\/+/, "");
    if (!cleaned) return "";
    var segments = cleaned.split("/");
    var safe = [];
    for (var i = 0; i < segments.length; i++) {
      var seg = segments[i].trim();
      if (!seg || seg === ".") continue;
      if (seg === ".." || seg.indexOf(":") !== -1) return "";
      if (isUnsafeObjectKey(seg)) return "";
      safe.push(seg);
    }
    var joined = safe.join("/");
    if (!joined || isUnsafeObjectKey(joined)) return "";
    return joined;
  }

  function unwrapOuterFence(text) {
    var trimmed = String(text == null ? "" : text)
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n")
      .replace(/^\n+/, "")
      .replace(/\n+$/, "");
    if (!trimmed) return "";

    var lines = trimmed.split("\n");
    if (lines.length < 2) return trimmed;

    var openMatch = /^([ \t]*)(`{3,}|~{3,})([^\n]*)$/.exec(lines[0]);
    if (!openMatch) return trimmed;

    var fenceChar = openMatch[2][0];
    var fenceLen = openMatch[2].length;
    var closeRe = new RegExp("^[ \\t]*" + fenceChar + "{" + fenceLen + ",}[ \\t]*$");
    if (!closeRe.test(lines[lines.length - 1])) return trimmed;

    // Verify that the opening fence stays open until the very last line.
    var depth = 1;
    var nestedOpenRe = new RegExp("^[ \\t]*" + fenceChar + "{3,}[^\\s" + fenceChar + "]");
    for (var i = 1; i < lines.length - 1; i++) {
      if (nestedOpenRe.test(lines[i])) {
        depth++;
      } else if (closeRe.test(lines[i])) {
        depth--;
        if (depth <= 0) {
          return trimmed;
        }
      }
    }

    return lines.slice(1, lines.length - 1).join("\n");
  }

  function findUnclosedOpeningFence(text) {
    var lines = String(text || "").split("\n");
    var openFence = null;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (openFence) {
        var closeRe = new RegExp("^[ \\t]*" + openFence.char + "{" + openFence.len + ",}[ \\t]*$");
        if (closeRe.test(line)) {
          openFence = null;
        }
      } else {
        var openMatch = /^[ \t]*(`{3,}|~{3,})([^\n]*)$/.exec(line);
        if (openMatch) {
          var ch = openMatch[1][0];
          var info = openMatch[2] || "";
          if (ch === "`" && info.indexOf("`") !== -1) continue;
          openFence = { char: ch, len: openMatch[1].length };
        }
      }
    }
    return openFence;
  }

  function stripTrailingClosingFence(chunk, fence) {
    if (!fence) return chunk;
    var trimmedEnd = String(chunk || "").replace(/[ \t\n]+$/, "");
    if (!trimmedEnd) return chunk;
    var lines = trimmedEnd.split("\n");
    var lastLine = lines[lines.length - 1];
    var closeRe = new RegExp("^[ \\t]*" + fence.char + "{" + fence.len + ",}[ \\t]*$");
    if (!closeRe.test(lastLine)) return chunk;

    var openFence = null;
    for (var i = 0; i < lines.length - 1; i++) {
      var line = lines[i];
      if (openFence) {
        var innerCloseRe = new RegExp("^[ \\t]*" + openFence.char + "{" + openFence.len + ",}[ \\t]*$");
        if (innerCloseRe.test(line)) {
          openFence = null;
        }
      } else {
        var openMatch = /^[ \t]*(`{3,}|~{3,})([^\n]*)$/.exec(line);
        if (openMatch) {
          var ch = openMatch[1][0];
          var info = openMatch[2] || "";
          if (ch === "`" && info.indexOf("`") !== -1) continue;
          openFence = { char: ch, len: openMatch[1].length };
        }
      }
    }
    if (openFence) {
      return chunk;
    }
    return lines.slice(0, lines.length - 1).join("\n");
  }

  var REFUSAL_RE = /^(?:i'?m\s+sorry|sorry[,!.\s]|i\s+cannot|i\s+can'?t|as\s+an\s+ai|unable\s+to|抱歉|很抱歉|对不起|我无法|不能为您提供|无法协助)/i;

  function isValidFallbackArtifact(body, fallbackFile, opts) {
    var trimmed = String(body || "").trim();
    if (!trimmed) return false;
    if (REFUSAL_RE.test(trimmed)) return false;

    var o = opts && typeof opts === "object" ? opts : {};
    var wb = String(o.workbenchId || "").trim().toLowerCase();
    var arch = String(o.archetypeId || "").trim().toLowerCase();
    var fb = String(fallbackFile || "").trim();
    if (!wb) {
      if (fb === "SKILL.md") wb = "skill";
      else if (fb === "index.html") wb = "ui";
      else if (
        fb === "agent.py" ||
        fb === "workflow.yml" ||
        fb === "workflow.json" ||
        fb === "bot-config.json" ||
        fb === ".github/workflows/ai-assistant.yml"
      ) {
        wb = "workflow";
      }
    }
    if (wb === "skill") {
      return /^---\s*\n[\s\S]*?\n---(?:\s*\n|$)/.test(trimmed);
    }
    if (wb === "ui") {
      return /^<(?:!doctype\s+html|html)\b/i.test(trimmed);
    }
    if (wb === "workflow") {
      if (arch === "python-agent" || /\.py$/i.test(fb)) {
        return /^(?:#!|"""|'''|import\s|from\s|def\s|class\s|#)/.test(trimmed);
      }
      return /^(?:[a-z_][a-z0-9_-]*\s*:|#|\{|\[|---)/i.test(trimmed);
    }
    if (/\.py$/i.test(fb)) {
      return /^(?:#!|"""|'''|import\s|from\s|def\s|class\s|#)/.test(trimmed);
    }
    if (/\.ya?ml$/i.test(fb)) {
      return /^(?:[a-z_][a-z0-9_-]*\s*:|#|---|\{|\[)/i.test(trimmed);
    }
    return /^(?:#|---|\{|\[|<[a-z])/i.test(trimmed);
  }

  function parseMultiFileResponse(rawText, fallbackFile, opts) {
    var normalized = String(rawText == null ? "" : rawText)
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n");
    var outerCleaned = unwrapOuterFence(normalized);
    var source = /^[ \t]*===\s*FILE\s*:/m.test(outerCleaned) ? outerCleaned : normalized;

    var markerRe = /^[ \t]*===\s*FILE\s*:\s*(.+?)\s*===[ \t]*$/gm;
    var matches = [];
    var m;
    while ((m = markerRe.exec(source)) !== null) {
      var lineEnd = source.indexOf("\n", markerRe.lastIndex);
      var contentStart = lineEnd === -1 ? source.length : (lineEnd + 1);
      matches.push({
        rawPath: m[1],
        markerStart: m.index,
        contentStart: contentStart
      });
    }

    if (matches.length === 0) {
      var fb = sanitizeRelativePath(fallbackFile) || "SKILL.md";
      var cleanedFallback = unwrapOuterFence(normalized);
      if (!isValidFallbackArtifact(cleanedFallback, fb, opts)) {
        return {};
      }
      var outFallback = {};
      outFallback[fb] = cleanedFallback + "\n";
      return outFallback;
    }

    var preambleFence = findUnclosedOpeningFence(source.slice(0, matches[0].markerStart));
    var files = {};
    for (var i = 0; i < matches.length; i++) {
      var cur = matches[i];
      var nextStart = (i + 1 < matches.length) ? matches[i + 1].markerStart : source.length;
      var rawChunk = source.slice(cur.contentStart, nextStart);
      rawChunk = rawChunk.replace(/\n[ \t]*===\s*END(?:\s+FILE)?\s*===[ \t]*\s*$/i, "");
      if (i === matches.length - 1 && preambleFence) {
        rawChunk = stripTrailingClosingFence(rawChunk, preambleFence);
        rawChunk = rawChunk.replace(/\n[ \t]*===\s*END(?:\s+FILE)?\s*===[ \t]*\s*$/i, "");
      }

      var safePath = sanitizeRelativePath(cur.rawPath);
      if (!safePath) continue;

      var body = unwrapOuterFence(rawChunk);
      files[safePath] = body ? (body + "\n") : "";
    }

    return files;
  }

  /* ── 4. Concise multi-workbench system prompt builder ── */
  function buildSystemPrompt(workbenchId, archetypeId) {
    var wb = String(workbenchId || "skill").trim().toLowerCase();
    var arch = String(archetypeId || "default").trim();

    var common = [
      "You are an expert code and artifact generator for reuse-before-build Studio.",
      "Output rules (strict):",
      "1. Emit ONLY raw files using exact delimiter lines: `===FILE: relative/path===`.",
      "2. Do NOT add conversational prose outside file blocks and do NOT wrap file contents in outer markdown code fences.",
      "3. Use safe relative paths only (never `..`, never absolute paths), LF line endings, 100% original zero-dependency code, and zero hardcoded API keys/tokens/secrets."
    ];

    if (wb === "skill") {
      return common.concat([
        "",
        "Workbench: AI Skill (" + arch + ").",
        "- Always include a top-level `SKILL.md` with valid YAML frontmatter: kebab-case `name` (<=64 chars, `^[a-z0-9]+(-[a-z0-9]+)*$`), `version`, `license: MIT`, and concise `description` (<=500 chars for DSH/Claude Code/Cursor).",
        "- Include an `<!-- RBB:INVARIANTS --> ... <!-- /RBB:INVARIANTS -->` guardrail block.",
        "- Never emit nested `SKILL.md` files; every relative markdown link must match an emitted file.",
        "- If archetype is `tool-skill`, include a zero-dependency Python CLI under `scripts/` and a smoke test under `tests/`. If `gpt-instruction`, keep `SKILL.md` <=1500 chars."
      ]).join("\n");
    }

    if (wb === "ui") {
      return common.concat([
        "",
        "Workbench: Frontend UI (" + arch + ").",
        "- Emit self-contained `index.html`, `styles.css`, and `app.js` that open directly in any browser with zero external CDN scripts, fonts, or stylesheets.",
        "- Use semantic HTML5, responsive CSS, keyboard-accessible controls, and safe DOM manipulation (avoid `eval` and unsanitized `innerHTML`)."
      ]).join("\n");
    }

    if (wb === "plugin") {
      return common.concat([
        "",
        "Workbench: Multi-ecosystem Plugin (" + arch + ").",
        "- Emit a complete, minimal, manifest-compliant plugin package for target ecosystem `" + arch + "` (manifest/config, entry point, and `README.md`).",
        "- Ecosystem manifest & entry conventions: `dsh-plugin` (`.claude-plugin/plugin.json` + `commands/` or `skills/`); `mcp-plugin` (`server.py` stdio JSON-RPC 2.0 entry + `mcp.json`); `vscode-extension` (`package.json` with `engines.vscode`/`contributes` + `extension.js`); `obsidian-plugin` (`manifest.json` with `minAppVersion` + `main.js`); `chrome-mv3` (`manifest.json` with `manifest_version: 3` + `popup.html`/`popup.js` or `background.js`); `dify-coze-tool` (`openapi.yaml` or `openapi.json` OpenAPI 3.x tool schema + `README.md`); `raycast-extension` (`package.json` with `commands` + `src/index.tsx`); `claude-desktop-mcpb` (`manifest.json` MCPB bundle manifest + `server/server.py` or `server/index.js`).",
        "- Enforce least-privilege permissions, zero or standard-library-only dependencies, and read any credentials from environment variables or user settings—never hardcode keys."
      ]).join("\n");
    }

    if (wb === "workflow") {
      return common.concat([
        "",
        "Workbench: AI Agent & Automation Workflow (" + arch + ").",
        "- Emit valid, directly importable workflow files for `" + arch + "` (`workflow.yml` + `prompt.md` for `dify-dsl`; `workflow.json` with `active: false` for `n8n-workflow`; `bot-config.json` (structured reference config for manual Coze Studio entry, NOT a one-click official import file) + `system-prompt.md` + `workflow-spec.md` for `coze-bot`; `.github/workflows/ai-assistant.yml` + `scripts/run_task.py` for `github-action-ai`; `agent.py` + `tools.py` + `tests/test_agent.py` for `python-agent`), plus `README.md`.",
        "- Never hardcode API keys or secrets: use empty `environment_variables: []` placeholders, `${{ secrets.LLM_API_KEY }}`, or `os.environ` lookups.",
        "- For `github-action-ai`, declare least-privilege `permissions:`, bind `${{ github.event.* }}` via `env:` instead of interpolating inside `run:`, and never pipe `curl`/`wget` into `sh`.",
        "- For `python-agent`, use pure Python stdlib (`urllib.request`) with an explicit tool allowlist and zero `eval`/`exec`/`shell=True`."
      ]).join("\n");
    }

    return common.concat([
      "",
      "Workbench: " + wb + " (" + arch + ").",
      "- Emit clean, minimal, verifiable zero-dependency files ready for immediate packaging."
    ]).join("\n");
  }

  /* ── 5. Async chat transport with sanitized diagnostics & CORS hint ── */
  function isLikelyNetworkOrCorsError(err) {
    if (!err) return false;
    var msg = String(err.message || err);
    return /failed to fetch|network\s*error|network request failed|load failed|fetch failed|cors/i.test(msg);
  }

  function extractErrorSnippet(rawText, apiKey) {
    var trimmed = String(rawText || "").trim();
    if (!trimmed) return "";
    try {
      var parsed = JSON.parse(trimmed);
      if (parsed && typeof parsed === "object") {
        var errField = parsed.error;
        var msg = "";
        if (typeof errField === "string") {
          msg = errField;
        } else if (errField && typeof errField === "object") {
          msg = errField.message || errField.detail || "";
        }
        if (!msg) {
          msg = parsed.message || parsed.detail || "";
        }
        if (msg) return redactSecret(String(msg), apiKey).slice(0, 300);
      }
    } catch (e) {
      /* plain text error body */
    }
    return redactSecret(trimmed, apiKey).slice(0, 300);
  }

  function statusHint(status) {
    if (status === 401 || status === 403) return "（请检查 API Key 是否有效或模型权限是否开通）";
    if (status === 404) return "（请检查 Base URL 与 Model 名称是否正确）";
    if (status === 429) return "（触发限流或额度不足，请稍后重试）";
    if (status >= 500) return "（上游模型服务暂时不可用，请稍后重试）";
    return "";
  }

  async function callChat(cfg, messages, opts) {
    var o = opts && typeof opts === "object" ? opts : {};
    var rc = resolveConfig(cfg);
    var req = buildRequest(cfg, messages, o);

    var fetchFn = typeof o.fetchImpl === "function"
      ? o.fetchImpl
      : (typeof root.fetch === "function" ? root.fetch.bind(root) : (typeof fetch === "function" ? fetch : null));

    if (!fetchFn) {
      throw new Error("当前运行环境不支持 fetch API。");
    }

    var controller = null;
    var timer = null;
    var timedOut = false;
    var externalSignal = o.signal || null;
    var onExternalAbort = null;
    var signal = externalSignal || undefined;
    var timeoutMs = parseOptionalNumber(o.timeoutMs);

    if (timeoutMs !== undefined && timeoutMs > 0 && typeof AbortController !== "undefined") {
      controller = new AbortController();
      signal = controller.signal;
      if (externalSignal) {
        if (externalSignal.aborted) {
          controller.abort();
        } else if (typeof externalSignal.addEventListener === "function") {
          onExternalAbort = function () {
            controller.abort();
          };
          externalSignal.addEventListener("abort", onExternalAbort, { once: true });
        }
      }
      if (!controller.signal.aborted) {
        timer = setTimeout(function () {
          timedOut = true;
          controller.abort();
        }, timeoutMs);
      }
    }

    var resp;
    var rawBodyText = "";
    var data = null;
    try {
      var fetchOpts = {
        method: "POST",
        headers: req.headers,
        body: JSON.stringify(req.body)
      };
      if (signal) fetchOpts.signal = signal;
      resp = await fetchFn(req.url, fetchOpts);

      if (typeof resp.text === "function") {
        rawBodyText = await resp.text();
        if (rawBodyText) {
          try {
            data = JSON.parse(rawBodyText);
          } catch (e) {
            data = null;
          }
        }
      } else if (typeof resp.json === "function") {
        try {
          data = await resp.json();
        } catch (e) {
          if ((e && e.name === "AbortError") || timedOut || (signal && signal.aborted)) {
            throw e;
          }
          data = null;
        }
      }
    } catch (err) {
      if ((err && err.name === "AbortError") || timedOut || (signal && signal.aborted)) {
        var abortErr = new Error(timedOut ? "请求已超时。" : "请求已被取消。");
        abortErr.name = "AbortError";
        abortErr.isTimeout = timedOut;
        throw abortErr;
      }
      var safeMsg = redactSecret(err && err.message ? err.message : String(err || "Network error"), rc.apiKey);
      var netErr = new Error("网络请求失败：" + safeMsg);
      if (isLikelyNetworkOrCorsError(err)) {
        netErr.corsHint = CORS_HINT;
        netErr.isNetworkError = true;
      }
      throw netErr;
    } finally {
      if (timer) clearTimeout(timer);
      if (externalSignal && onExternalAbort && typeof externalSignal.removeEventListener === "function") {
        externalSignal.removeEventListener("abort", onExternalAbort);
      }
    }

    if (!resp.ok) {
      var detail = data
        ? extractErrorSnippet(JSON.stringify(data), rc.apiKey)
        : extractErrorSnippet(rawBodyText, rc.apiKey);
      var httpErr = new Error(
        "HTTP " + resp.status + statusHint(resp.status) + (detail ? "：" + detail : "")
      );
      httpErr.status = resp.status;
      throw httpErr;
    }

    if (!data || typeof data !== "object") {
      throw new Error("模型接口返回了非 JSON 响应。");
    }

    var text = extractResponseText(rc.protocol, data);
    if (!text && data && data.error) {
      var payloadErrDetail = extractErrorSnippet(JSON.stringify(data), rc.apiKey);
      var payloadErr = new Error("模型接口返回错误" + (payloadErrDetail ? "：" + payloadErrDetail : "。"));
      payloadErr.status = resp.status || 200;
      throw payloadErr;
    }
    if (!text && rc.protocol === "gemini" && data && data.promptFeedback && data.promptFeedback.blockReason) {
      var blockReason = String(data.promptFeedback.blockReason);
      var blockErr = new Error("Gemini 拒绝了本次请求（blockReason: " + redactSecret(blockReason, rc.apiKey) + "）。");
      blockErr.blockReason = blockReason;
      throw blockErr;
    }

    var fin = extractFinishInfo(rc.protocol, data);
    return {
      text: text,
      protocol: rc.protocol,
      model: rc.model,
      status: resp.status || 200,
      finishReason: fin.finishReason,
      truncated: fin.truncated,
      raw: data
    };
  }

  /* ── 6. Connectivity test ── */
  async function testConnection(cfg, opts) {
    var o = opts && typeof opts === "object" ? opts : {};
    var rc = resolveConfig(cfg);
    var started = Date.now();
    try {
      var res = await callChat(
        cfg,
        [{ role: "user", content: "Reply OK" }],
        {
          fetchImpl: o.fetchImpl,
          signal: o.signal,
          maxTokens: (o.maxTokens !== undefined && o.maxTokens !== null) ? o.maxTokens : 1024,
          timeoutMs: (o.timeoutMs !== undefined && o.timeoutMs !== null && o.timeoutMs !== "") ? o.timeoutMs : 30000
        }
      );
      var preview = String(res.text || "").trim().slice(0, 120);
      if (!preview) {
        return {
          ok: false,
          latencyMs: Math.max(0, Date.now() - started),
          preview: "",
          error: "模型接口返回了空响应，请检查模型名称与协议配置。",
          corsHint: ""
        };
      }
      return {
        ok: true,
        latencyMs: Math.max(0, Date.now() - started),
        preview: preview,
        error: "",
        corsHint: ""
      };
    } catch (err) {
      return {
        ok: false,
        latencyMs: Math.max(0, Date.now() - started),
        preview: "",
        error: redactSecret(err && err.message ? err.message : String(err || "Connection failed"), rc.apiKey),
        corsHint: (err && err.corsHint) ? err.corsHint : ""
      };
    }
  }

  /* ── Shared helpers for generation & repair ── */
  function defaultFallbackFile(workbenchId, archetypeId) {
    var wb = String(workbenchId || "skill").trim().toLowerCase();
    var arch = String(archetypeId || "").trim().toLowerCase();
    if (wb === "ui") return "index.html";
    if (wb === "workflow") {
      if (arch === "n8n-workflow") return "workflow.json";
      if (arch === "coze-bot") return "bot-config.json";
      if (arch === "github-action-ai") return ".github/workflows/ai-assistant.yml";
      if (arch === "python-agent") return "agent.py";
      return "workflow.yml";
    }
    if (wb === "plugin") {
      if (arch === "dsh-plugin") return ".claude-plugin/plugin.json";
      if (arch === "mcp-plugin") return "server.py";
      if (arch === "vscode-extension" || arch === "raycast-extension") return "package.json";
      if (arch === "obsidian-plugin" || arch === "chrome-mv3" || arch === "claude-desktop-mcpb") return "manifest.json";
      if (arch === "dify-coze-tool") return "openapi.yaml";
      return "README.md";
    }
    return "SKILL.md";
  }

  function normalizeFilesMap(input) {
    var out = {};
    if (!input || typeof input !== "object") return out;
    var keys = Object.keys(input).sort();
    for (var i = 0; i < keys.length; i++) {
      var safe = sanitizeRelativePath(keys[i]);
      if (!safe) continue;
      out[safe] = String(input[keys[i]] == null ? "" : input[keys[i]]);
    }
    return out;
  }

  function serializeFilesForPrompt(filesMap) {
    var norm = normalizeFilesMap(filesMap);
    var keys = Object.keys(norm).sort();
    var parts = [];
    for (var i = 0; i < keys.length; i++) {
      parts.push("===FILE: " + keys[i] + "===\n" + norm[keys[i]].replace(/\n+$/, ""));
    }
    return parts.join("\n\n");
  }

  function formatFixBrief(report) {
    if (!report || typeof report !== "object") return "Fix all validation errors and warnings.";
    if (typeof report.ai_fix_brief === "string" && report.ai_fix_brief.trim()) {
      return report.ai_fix_brief.trim();
    }
    var issues = Array.isArray(report.issues) ? report.issues : [];
    if (!issues.length) return "Fix all reported validation issues.";
    return issues.map(function (iss) {
      return "- [" + String(iss.severity || "error").toUpperCase() + " " + (iss.code || "ISSUE") + "] " +
        (iss.file || "") + ":" + (iss.line || 1) + " " + (iss.message || "") +
        (iss.fix_hint ? (" -> " + iss.fix_hint) : "");
    }).join("\n");
  }

  /* ── 8. Structured repair round using report.ai_fix_brief ── */
  async function repairArtifact(cfg, params) {
    var p = params && typeof params === "object" ? params : {};
    var rc = resolveConfig(cfg);
    var workbenchId = p.workbenchId || "skill";
    var archetypeId = p.archetypeId || "default";
    var baseFiles = normalizeFilesMap(p.files);
    var sysPrompt = buildSystemPrompt(workbenchId, archetypeId);

    var userLines = [
      "Repair the artifact files below to resolve EVERY issue in the verification brief without weakening core guardrails.",
      "",
      "Verification brief:",
      formatFixBrief(p.report),
      "",
      "Current workspace files:",
      serializeFilesForPrompt(baseFiles) || "(empty)",
      "",
      "Return the complete corrected files using `===FILE: relative/path===` delimiters."
    ];

    try {
      var res = await callChat(
        cfg,
        [
          { role: "system", content: sysPrompt },
          { role: "user", content: userLines.join("\n") }
        ],
        {
          fetchImpl: p.fetchImpl,
          signal: p.signal,
          temperature: p.temperature,
          maxTokens: p.maxTokens,
          timeoutMs: (p.timeoutMs !== undefined && p.timeoutMs !== null && p.timeoutMs !== "") ? p.timeoutMs : 120000
        }
      );

      var parsed = parseMultiFileResponse(
        res.text,
        defaultFallbackFile(workbenchId, archetypeId),
        { workbenchId: workbenchId, archetypeId: archetypeId }
      );
      var repairFinishReason = res.finishReason || "";
      var repairTruncated = Boolean(res.truncated);
      var repairTruncWarn = repairTruncated ? formatTruncationWarning(repairFinishReason) : "";
      var parsedKeys = Object.keys(parsed);
      var hasNonEmpty = parsedKeys.some(function (k) { return String(parsed[k] || "").trim().length > 0; });
      if (parsedKeys.length === 0 || !hasNonEmpty) {
        return {
          ok: false,
          files: baseFiles,
          raw: res.text,
          finishReason: repairFinishReason,
          truncated: repairTruncated,
          truncationWarning: repairTruncWarn,
          error: "模型未返回有效文件内容（可能为空响应或拒答），已保留当前工作区文件。",
          corsHint: ""
        };
      }

      var merged = {};
      Object.keys(baseFiles).forEach(function (k) { merged[k] = baseFiles[k]; });
      parsedKeys.forEach(function (k) { merged[k] = parsed[k]; });

      return {
        ok: true,
        files: merged,
        raw: res.text,
        finishReason: repairFinishReason,
        truncated: repairTruncated,
        truncationWarning: repairTruncWarn
      };
    } catch (err) {
      return {
        ok: false,
        files: baseFiles,
        raw: "",
        finishReason: "",
        truncated: false,
        truncationWarning: "",
        error: redactSecret(err && err.message ? err.message : String(err || "Repair failed"), rc.apiKey),
        corsHint: (err && err.corsHint) ? err.corsHint : ""
      };
    }
  }

  /* ── 7. Generate + optional lint + max 1 auto-repair round ── */
  async function generateArtifact(cfg, params) {
    var p = params && typeof params === "object" ? params : {};
    var rc = resolveConfig(cfg);
    var workbenchId = p.workbenchId || "skill";
    var archetypeId = p.archetypeId || "default";
    var sysPrompt = buildSystemPrompt(workbenchId, archetypeId);
    var existing = normalizeFilesMap(p.currentFiles);

    var userLines = [
      "Target workbench: " + workbenchId,
      "Archetype: " + archetypeId
    ];
    if (p.name) userLines.push("Project name: " + String(p.name).trim());
    if (p.goal) userLines.push("Goal & requirements:\n" + String(p.goal).trim());
    if (Object.keys(existing).length > 0) {
      userLines.push("", "Current workspace draft for context/refinement:", serializeFilesForPrompt(existing));
    }
    userLines.push("", "Emit the complete artifact using `===FILE: relative/path===` markers.");

    var rawText = "";
    var wasTruncated = false;
    var lastFinishReason = "";
    try {
      var res = await callChat(
        cfg,
        [
          { role: "system", content: sysPrompt },
          { role: "user", content: userLines.join("\n") }
        ],
        {
          fetchImpl: p.fetchImpl,
          signal: p.signal,
          temperature: p.temperature,
          maxTokens: p.maxTokens,
          timeoutMs: (p.timeoutMs !== undefined && p.timeoutMs !== null && p.timeoutMs !== "") ? p.timeoutMs : 120000
        }
      );
      rawText = res.text;
      wasTruncated = Boolean(res.truncated);
      lastFinishReason = res.finishReason || "";
    } catch (err) {
      return {
        ok: false,
        files: existing,
        report: null,
        repaired: false,
        raw: "",
        truncated: false,
        finishReason: "",
        truncationWarning: "",
        error: redactSecret(err && err.message ? err.message : String(err || "Generation failed"), rc.apiKey),
        corsHint: (err && err.corsHint) ? err.corsHint : ""
      };
    }

    var files = parseMultiFileResponse(
      rawText,
      defaultFallbackFile(workbenchId, archetypeId),
      { workbenchId: workbenchId, archetypeId: archetypeId }
    );
    var fileKeys = Object.keys(files);
    var hasContent = fileKeys.some(function (k) { return String(files[k] || "").trim().length > 0; });
    if (fileKeys.length === 0 || !hasContent) {
      return {
        ok: false,
        files: existing,
        report: null,
        repaired: false,
        raw: rawText,
        truncated: wasTruncated,
        finishReason: lastFinishReason,
        truncationWarning: wasTruncated ? formatTruncationWarning(lastFinishReason) : "",
        error: "模型未返回有效文件内容（可能为空响应或拒答），已保留当前工作区文件。",
        corsHint: ""
      };
    }

    var report = null;
    var repaired = false;
    var finalRaw = rawText;

    if (typeof p.lintFn === "function") {
      report = p.lintFn(files, { strict: Boolean(p.strict) });
      if (report && !report.ok) {
        var repairRes = await repairArtifact(cfg, {
          workbenchId: workbenchId,
          archetypeId: archetypeId,
          files: files,
          report: report,
          fetchImpl: p.fetchImpl,
          signal: p.signal,
          maxTokens: p.maxTokens,
          timeoutMs: p.timeoutMs
        });
        if (repairRes.truncated) {
          wasTruncated = true;
          lastFinishReason = repairRes.finishReason || lastFinishReason;
        } else if (!wasTruncated && repairRes.finishReason) {
          lastFinishReason = repairRes.finishReason;
        }
        if (repairRes.ok && Object.keys(repairRes.files).length > 0) {
          files = repairRes.files;
          repaired = true;
          finalRaw = repairRes.raw;
          report = p.lintFn(files, { strict: Boolean(p.strict) });
        } else if (repairRes.error) {
          return {
            ok: false,
            files: files,
            report: report,
            repaired: false,
            raw: finalRaw,
            truncated: wasTruncated,
            finishReason: lastFinishReason,
            truncationWarning: wasTruncated ? formatTruncationWarning(lastFinishReason) : "",
            error: repairRes.error,
            corsHint: repairRes.corsHint || ""
          };
        }
      }
    }

    return {
      ok: report ? Boolean(report.ok) : true,
      files: files,
      report: report,
      repaired: repaired,
      raw: finalRaw,
      truncated: wasTruncated,
      finishReason: lastFinishReason,
      truncationWarning: wasTruncated ? formatTruncationWarning(lastFinishReason) : ""
    };
  }

  root.RBBAiClient = {
    CORS_HINT: CORS_HINT,
    buildRequest: buildRequest,
    extractResponseText: extractResponseText,
    extractFinishInfo: extractFinishInfo,
    parseMultiFileResponse: parseMultiFileResponse,
    buildSystemPrompt: buildSystemPrompt,
    callChat: callChat,
    testConnection: testConnection,
    generateArtifact: generateArtifact,
    repairArtifact: repairArtifact,
    sanitizeRelativePath: sanitizeRelativePath,
    redactSecret: redactSecret
  };
})(typeof window !== "undefined" ? window : globalThis);
