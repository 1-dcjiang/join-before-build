/* Original zero-dependency browser core for reuse-before-build Studio.
 * Provides:
 *   - Pure-JS UTF-8 + FIPS 180-4 SHA-256 (works under file:// without crypto.subtle)
 *   - Pure-JS IEEE CRC-32 + standards-compliant deterministic PKZIP builder
 *   - Local-only BYOK AI provider config store (localStorage / sessionStorage)
 *   - Local multi-project library store (ProjectStore)
 *   - AI Bridge integration config generator (DSH / Claude / Codex / Cursor / HTTP / Chat)
 * Zero external network calls on load; safe in both browsers and Node.js test harnesses.
 */
(function (root) {
  "use strict";

  /* ── UTF-8 encoding ── */
  function utf8Bytes(input) {
    if (input instanceof Uint8Array) return input;
    var str = String(input == null ? "" : input);
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(str);
    }
    var out = [];
    for (var i = 0; i < str.length; i++) {
      var code = str.charCodeAt(i);
      if (code < 0x80) {
        out.push(code);
      } else if (code < 0x800) {
        out.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
      } else if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
        var next = str.charCodeAt(++i);
        var cp = ((code - 0xd800) << 10) + (next - 0xdc00) + 0x10000;
        out.push(
          0xf0 | (cp >> 18),
          0x80 | ((cp >> 12) & 0x3f),
          0x80 | ((cp >> 6) & 0x3f),
          0x80 | (cp & 0x3f)
        );
      } else {
        out.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
      }
    }
    return new Uint8Array(out);
  }

  /* ── Pure-JS SHA-256 (FIPS 180-4) ── */
  var SHA256_K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ]);

  function rotr(x, n) {
    return (x >>> n) | (x << (32 - n));
  }

  function sha256Hex(input) {
    var msg = utf8Bytes(input);
    var msgLen = msg.length;
    var bitLen = msgLen * 8;
    var paddedLen = (((msgLen + 9 + 63) >> 6) << 6);
    var buf = new Uint8Array(paddedLen);
    buf.set(msg, 0);
    buf[msgLen] = 0x80;
    var view = new DataView(buf.buffer);
    view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
    view.setUint32(paddedLen - 4, bitLen >>> 0, false);

    var h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
    var h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    var w = new Uint32Array(64);

    for (var offset = 0; offset < paddedLen; offset += 64) {
      var i;
      for (i = 0; i < 16; i++) {
        w[i] = view.getUint32(offset + i * 4, false);
      }
      for (i = 16; i < 64; i++) {
        var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        var s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }

      var a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (i = 0; i < 64; i++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var ch = (e & f) ^ ((~e) & g);
        var temp1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var temp2 = (S0 + maj) >>> 0;

        h = g; g = f; f = e; e = (d + temp1) >>> 0;
        d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
      }

      h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
      h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
    }

    var words = [h0, h1, h2, h3, h4, h5, h6, h7];
    var hex = "";
    for (var j = 0; j < words.length; j++) {
      var part = words[j].toString(16);
      while (part.length < 8) part = "0" + part;
      hex += part;
    }
    return hex;
  }

  /* ── Pure-JS IEEE CRC-32 & deterministic PKZIP (Store / UTF-8) ── */
  var CRC32_TABLE = (function () {
    var table = new Uint32Array(256);
    for (var i = 0; i < 256; i++) {
      var c = i;
      for (var k = 0; k < 8; k++) {
        c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
      }
      table[i] = c >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    var arr = utf8Bytes(bytes);
    var c = 0xffffffff;
    for (var i = 0; i < arr.length; i++) {
      c = CRC32_TABLE[(c ^ arr[i]) & 0xff] ^ (c >>> 8);
    }
    return (c ^ 0xffffffff) >>> 0;
  }

  function setOwn(obj, key, val) {
    Object.defineProperty(obj, key, {
      value: val,
      writable: true,
      enumerable: true,
      configurable: true
    });
  }

  function sanitizeZipPath(rawName) {
    var raw = String(rawName == null ? "" : rawName);
    if (!raw || raw.indexOf("\0") !== -1) return "";
    var normalized = raw.replace(/\\/g, "/");
    if (/^[A-Za-z]:/.test(normalized)) return "";
    normalized = normalized.replace(/^\/+/, "");
    if (!normalized) return "";
    var parts = normalized.split("/");
    var safe = [];
    for (var i = 0; i < parts.length; i++) {
      var seg = parts[i];
      if (!seg) continue;
      if (seg === "." || seg === ".." || seg === "__proto__" || seg.trim() === "." || seg.trim() === ".." || seg.trim() === "__proto__") {
        return "";
      }
      safe.push(seg);
    }
    return safe.join("/");
  }

  function createZipBytes(fileMap) {
    var keys = Object.keys(fileMap || {}).sort();
    var seen = {};
    var localParts = [];
    var centralParts = [];
    var offset = 0;
    var dosTime = 0x0000;
    var dosDate = 0x5999; // 2024-12-25 deterministic timestamp
    var utf8Flag = 0x0800;

    for (var i = 0; i < keys.length; i++) {
      var rawName = sanitizeZipPath(keys[i]);
      if (!rawName || Object.prototype.hasOwnProperty.call(seen, rawName)) continue;
      seen[rawName] = true;
      var nameBytes = utf8Bytes(rawName);
      var dataBytes = utf8Bytes(fileMap[keys[i]]);
      var crc = crc32(dataBytes);

      var lfh = new Uint8Array(30 + nameBytes.length);
      var lv = new DataView(lfh.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, utf8Flag, true);
      lv.setUint16(8, 0, true);
      lv.setUint16(10, dosTime, true);
      lv.setUint16(12, dosDate, true);
      lv.setUint32(14, crc, true);
      lv.setUint32(18, dataBytes.length, true);
      lv.setUint32(22, dataBytes.length, true);
      lv.setUint16(26, nameBytes.length, true);
      lv.setUint16(28, 0, true);
      lfh.set(nameBytes, 30);

      var cdh = new Uint8Array(46 + nameBytes.length);
      var cv = new DataView(cdh.buffer);
      cv.setUint32(0, 0x02014b50, true);
      cv.setUint16(4, 20, true);
      cv.setUint16(6, 20, true);
      cv.setUint16(8, utf8Flag, true);
      cv.setUint16(10, 0, true);
      cv.setUint16(12, dosTime, true);
      cv.setUint16(14, dosDate, true);
      cv.setUint32(16, crc, true);
      cv.setUint32(20, dataBytes.length, true);
      cv.setUint32(24, dataBytes.length, true);
      cv.setUint16(28, nameBytes.length, true);
      cv.setUint16(30, 0, true);
      cv.setUint16(32, 0, true);
      cv.setUint16(34, 0, true);
      cv.setUint16(36, 0, true);
      cv.setUint32(38, 0, true);
      cv.setUint32(42, offset, true);
      cdh.set(nameBytes, 46);

      localParts.push(lfh, dataBytes);
      centralParts.push(cdh);
      offset += lfh.length + dataBytes.length;
    }

    var cdSize = 0;
    for (var j = 0; j < centralParts.length; j++) cdSize += centralParts[j].length;

    var eocd = new Uint8Array(22);
    var ev = new DataView(eocd.buffer);
    ev.setUint32(0, 0x06054b50, true);
    ev.setUint16(4, 0, true);
    ev.setUint16(6, 0, true);
    ev.setUint16(8, centralParts.length, true);
    ev.setUint16(10, centralParts.length, true);
    ev.setUint32(12, cdSize, true);
    ev.setUint32(16, offset, true);
    ev.setUint16(20, 0, true);

    var totalSize = offset + cdSize + eocd.length;
    var out = new Uint8Array(totalSize);
    var pos = 0;
    for (var p = 0; p < localParts.length; p++) {
      out.set(localParts[p], pos);
      pos += localParts[p].length;
    }
    for (var q = 0; q < centralParts.length; q++) {
      out.set(centralParts[q], pos);
      pos += centralParts[q].length;
    }
    out.set(eocd, pos);
    return out;
  }

  function createZipBlob(fileMap) {
    return new Blob([createZipBytes(fileMap)], { type: "application/zip" });
  }

  /* ── Pure-JS ZIP Unpacker (Store method 0 + async Deflate method 8) ── */
  function utf8Decode(bytes) {
    var arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || 0);
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder("utf-8", { fatal: false }).decode(arr);
    }
    var out = "";
    var i = 0;
    while (i < arr.length) {
      var b0 = arr[i++];
      if (b0 < 0x80) {
        out += String.fromCharCode(b0);
      } else if ((b0 & 0xe0) === 0xc0 && i < arr.length) {
        var b1 = arr[i++];
        out += String.fromCharCode(((b0 & 0x1f) << 6) | (b1 & 0x3f));
      } else if ((b0 & 0xf0) === 0xe0 && i + 1 < arr.length) {
        var c1 = arr[i++];
        var c2 = arr[i++];
        out += String.fromCharCode(((b0 & 0x0f) << 12) | ((c1 & 0x3f) << 6) | (c2 & 0x3f));
      } else if ((b0 & 0xf8) === 0xf0 && i + 2 < arr.length) {
        var d1 = arr[i++];
        var d2 = arr[i++];
        var d3 = arr[i++];
        var cp = ((b0 & 0x07) << 18) | ((d1 & 0x3f) << 12) | ((d2 & 0x3f) << 6) | (d3 & 0x3f);
        cp -= 0x10000;
        out += String.fromCharCode(0xd800 + (cp >> 10), 0xdc00 + (cp & 0x3ff));
      } else {
        out += "\ufffd";
      }
    }
    return out;
  }

  function toUint8Array(input) {
    if (input instanceof Uint8Array) return input;
    if (input instanceof ArrayBuffer) return new Uint8Array(input);
    if (ArrayBuffer.isView && ArrayBuffer.isView(input)) {
      return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
    }
    return new Uint8Array(input || 0);
  }

  function isSensitiveZipPath(cleanPath) {
    var segs = String(cleanPath || "").split("/");
    for (var i = 0; i < segs.length; i++) {
      var seg = segs[i].toLowerCase();
      if (seg === ".git" || seg === ".ssh") return true;
    }
    var base = segs[segs.length - 1].toLowerCase();
    if (!base) return false;
    if (base === ".env" || base.indexOf(".env.") === 0) return true;
    if (/\.(?:pem|key)$/.test(base)) return true;
    if (
      base === "token.json" ||
      base === ".mcp.json" ||
      base === "settings.local.json" ||
      base === ".npmrc" ||
      base === ".pypirc" ||
      base === ".netrc"
    ) {
      return true;
    }
    if (/^service-account.*\.json$/.test(base)) return true;
    return false;
  }

  function hasNulByte(bytes) {
    for (var i = 0; i < bytes.length; i++) {
      if (bytes[i] === 0) return true;
    }
    return false;
  }

  function stripSingleCommonRoot(filesMap) {
    var keys = Object.keys(filesMap);
    if (!keys.length) return filesMap;
    var firstSlash = keys[0].indexOf("/");
    if (firstSlash <= 0) return filesMap;
    var prefix = keys[0].slice(0, firstSlash + 1);
    for (var i = 1; i < keys.length; i++) {
      if (keys[i].indexOf(prefix) !== 0) return filesMap;
    }
    var stripped = {};
    for (var j = 0; j < keys.length; j++) {
      var rel = keys[j].slice(prefix.length);
      if (rel) setOwn(stripped, rel, filesMap[keys[j]]);
    }
    return stripped;
  }

  function classifyZipEntryPath(rawName) {
    var raw = String(rawName == null ? "" : rawName);
    if (!raw) return { skipPath: "", skipReason: "empty filename" };
    if (raw.indexOf("\0") !== -1) {
      return { skipPath: raw.replace(/\0/g, "\\0"), skipReason: "unsafe path (NUL byte)" };
    }
    if (/(?:^|[\/\\])\.\.?(?:[\/\\]|$)/.test(raw)) {
      return { skipPath: raw, skipReason: "unsafe path traversal" };
    }
    if (/^[\/\\]/.test(raw)) {
      return { skipPath: raw, skipReason: "unsafe absolute path (leading slash)" };
    }
    if (/^[A-Za-z]:/.test(raw)) {
      return { skipPath: raw, skipReason: "unsafe drive prefix" };
    }
    if (/[\/\\]$/.test(raw)) {
      return { isDir: true };
    }
    var cleanPath = sanitizeZipPath(raw);
    if (!cleanPath) {
      return { skipPath: raw, skipReason: "unsafe path" };
    }
    if (isSensitiveZipPath(cleanPath)) {
      return { skipPath: cleanPath, skipReason: "sensitive file" };
    }
    return { cleanPath: cleanPath };
  }

  function parseZipEntries(bytes, warnings) {
    if (bytes.length < 22) {
      warnings.push("ZIP archive is truncated or empty");
      return null;
    }
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var minPos = Math.max(0, bytes.length - 22 - 65535);
    var eocdPos = -1;
    var fallbackPos = -1;
    for (var pos = bytes.length - 22; pos >= minPos; pos--) {
      if (view.getUint32(pos, true) === 0x06054b50) {
        var commentLen = view.getUint16(pos + 20, true);
        if (pos + 22 + commentLen === bytes.length) {
          eocdPos = pos;
          break;
        }
        if (fallbackPos === -1 && pos + 22 + commentLen <= bytes.length) {
          fallbackPos = pos;
        }
      }
    }
    if (eocdPos === -1) eocdPos = fallbackPos;
    if (eocdPos === -1) {
      warnings.push("Invalid ZIP: End-of-Central-Directory (EOCD) not found");
      return null;
    }

    var diskNum = view.getUint16(eocdPos + 4, true);
    var cdDisk = view.getUint16(eocdPos + 6, true);
    var cdEntriesDisk = view.getUint16(eocdPos + 8, true);
    var cdEntries = view.getUint16(eocdPos + 10, true);
    var cdSize = view.getUint32(eocdPos + 12, true);
    var cdOffset = view.getUint32(eocdPos + 16, true);

    if (cdEntries === 0xffff || cdSize === 0xffffffff || cdOffset === 0xffffffff) {
      warnings.push("ZIP64 archives are not supported");
      return null;
    }
    if (diskNum !== 0 || cdDisk !== 0 || cdEntries !== cdEntriesDisk) {
      warnings.push("Multi-disk ZIP archives are not supported");
      return null;
    }
    var cdEnd = cdOffset + cdSize;
    if (cdOffset < 0 || cdSize < 0 || cdEnd > eocdPos || cdEnd > bytes.length) {
      warnings.push("Malformed ZIP: Central Directory bounds out of range");
      return null;
    }

    var entries = [];
    var cur = cdOffset;
    for (var i = 0; i < cdEntries; i++) {
      if (cur + 46 > cdEnd) {
        warnings.push("Malformed ZIP: truncated Central Directory entry");
        break;
      }
      if (view.getUint32(cur, true) !== 0x02014b50) {
        warnings.push("Malformed ZIP: invalid Central Directory signature");
        break;
      }
      var gpFlag = view.getUint16(cur + 8, true);
      var method = view.getUint16(cur + 10, true);
      var crc = view.getUint32(cur + 16, true);
      var compSize = view.getUint32(cur + 20, true);
      var uncompSize = view.getUint32(cur + 24, true);
      var nameLen = view.getUint16(cur + 28, true);
      var extraLen = view.getUint16(cur + 30, true);
      var commentLen = view.getUint16(cur + 32, true);
      var lfhOffset = view.getUint32(cur + 42, true);
      if (compSize === 0xffffffff || uncompSize === 0xffffffff || lfhOffset === 0xffffffff) {
        warnings.push("ZIP64 entry sizes/offsets are not supported");
        break;
      }

      var next = cur + 46 + nameLen + extraLen + commentLen;
      if (next > cdEnd) {
        warnings.push("Malformed ZIP: Central Directory entry extends past directory end");
        break;
      }
      var rawName = utf8Decode(bytes.subarray(cur + 46, cur + 46 + nameLen));
      entries.push({
        rawName: rawName,
        gpFlag: gpFlag,
        method: method,
        crc: crc,
        compSize: compSize,
        uncompSize: uncompSize,
        lfhOffset: lfhOffset
      });
      cur = next;
    }

    return { view: view, entries: entries, cdOffset: cdOffset };
  }

  function sliceLocalEntryData(bytes, view, entry, cdOffset) {
    var off = entry.lfhOffset;
    if (off < 0 || off + 30 > bytes.length) return null;
    if (view.getUint32(off, true) !== 0x04034b50) return null;
    var nameLen = view.getUint16(off + 26, true);
    var extraLen = view.getUint16(off + 28, true);
    var dataStart = off + 30 + nameLen + extraLen;
    var dataEnd = dataStart + entry.compSize;
    var limit = typeof cdOffset === "number" ? Math.min(bytes.length, cdOffset) : bytes.length;
    if (dataStart < 0 || dataEnd < dataStart || dataEnd > limit) return null;
    return bytes.subarray(dataStart, dataEnd);
  }

  function normalizeUnpackOpts(opts) {
    var o = opts || {};
    return {
      maxFiles: (typeof o.maxFiles === "number" && o.maxFiles > 0) ? Math.floor(o.maxFiles) : 80,
      maxTotalBytes: (typeof o.maxTotalBytes === "number" && o.maxTotalBytes > 0) ? Math.floor(o.maxTotalBytes) : (4 * 1024 * 1024),
      stripCommonRoot: o.stripCommonRoot !== false
    };
  }

  function readStoredZipBytes(uint8Array, opts) {
    var o = normalizeUnpackOpts(opts);
    var bytes = toUint8Array(uint8Array);
    var files = {};
    var skipped = [];
    var warnings = [];

    var parsed = parseZipEntries(bytes, warnings);
    if (!parsed) return { files: files, skipped: skipped, warnings: warnings };

    var entries = parsed.entries;
    var view = parsed.view;
    var processedCount = 0;
    var totalBytes = 0;

    for (var i = 0; i < entries.length; i++) {
      var entry = entries[i];
      var cls = classifyZipEntryPath(entry.rawName);
      if (cls.isDir) continue;
      if (cls.skipReason) {
        skipped.push({ path: cls.skipPath, reason: cls.skipReason });
        continue;
      }
      if ((entry.gpFlag & 1) !== 0) {
        skipped.push({ path: cls.cleanPath, reason: "encrypted entry not supported" });
        continue;
      }
      if (entry.method !== 0) {
        skipped.push({ path: cls.cleanPath, reason: "unsupported compression method " + entry.method + " (use readZipBytes)" });
        continue;
      }
      if (processedCount >= o.maxFiles) {
        warnings.push("ZIP file count limit exceeded (maxFiles=" + o.maxFiles + ")");
        break;
      }
      if (entry.uncompSize > o.maxTotalBytes || totalBytes + entry.uncompSize > o.maxTotalBytes) {
        warnings.push("ZIP total uncompressed size limit exceeded (maxTotalBytes=" + o.maxTotalBytes + ")");
        skipped.push({ path: cls.cleanPath, reason: "exceeds maxTotalBytes" });
        if (totalBytes >= o.maxTotalBytes) break;
        continue;
      }

      var dataSlice = sliceLocalEntryData(bytes, view, entry, parsed.cdOffset);
      if (!dataSlice || dataSlice.length !== entry.uncompSize) {
        warnings.push("Malformed or truncated local entry for " + cls.cleanPath);
        break;
      }

      if (crc32(dataSlice) !== (entry.crc >>> 0)) {
        skipped.push({ path: cls.cleanPath, reason: "CRC-32 mismatch" });
        continue;
      }
      if (hasNulByte(dataSlice)) {
        skipped.push({ path: cls.cleanPath, reason: "binary file (contains NUL byte)" });
        continue;
      }
      processedCount += 1;
      totalBytes += dataSlice.length;
      setOwn(files, cls.cleanPath, utf8Decode(dataSlice));
    }

    if (o.stripCommonRoot) {
      files = stripSingleCommonRoot(files);
    }
    return { files: files, skipped: skipped, warnings: warnings };
  }

  async function inflateDeflateRaw(compressedBytes, maxRemainingBytes) {
    if (typeof DecompressionStream === "undefined") {
      var noStreamErr = new Error("DecompressionStream('deflate-raw') is not available");
      noStreamErr.code = "NO_DECOMPRESSION_STREAM";
      throw noStreamErr;
    }
    var ds = new DecompressionStream("deflate-raw");
    var writer = ds.writable.getWriter();
    var writeErr = null;
    var writePromise = writer.write(compressedBytes).then(function () {
      return writer.close();
    }).catch(function (e) {
      writeErr = e;
    });
    var reader = ds.readable.getReader();
    var chunks = [];
    var total = 0;
    try {
      while (true) {
        var step = await reader.read();
        if (step.done) break;
        var chunk = step.value;
        total += chunk.length;
        if (total > maxRemainingBytes) {
          try { await reader.cancel(); } catch (_e) { /* noop */ }
          try { await writer.abort(); } catch (_e2) { /* noop */ }
          await writePromise;
          var bombErr = new Error("ZIP total uncompressed size limit exceeded");
          bombErr.code = "ZIP_BOMB_SIZE";
          throw bombErr;
        }
        chunks.push(chunk);
      }
      await writePromise;
      if (writeErr) throw writeErr;
    } catch (err) {
      await writePromise;
      throw err;
    }
    var out = new Uint8Array(total);
    var pos = 0;
    for (var i = 0; i < chunks.length; i++) {
      out.set(chunks[i], pos);
      pos += chunks[i].length;
    }
    return out;
  }

  async function readZipBytes(uint8Array, opts) {
    var o = normalizeUnpackOpts(opts);
    var bytes = toUint8Array(uint8Array);
    var files = {};
    var skipped = [];
    var warnings = [];

    var parsed = parseZipEntries(bytes, warnings);
    if (!parsed) return { files: files, skipped: skipped, warnings: warnings };

    var entries = parsed.entries;
    var view = parsed.view;
    var processedCount = 0;
    var totalBytes = 0;

    for (var i = 0; i < entries.length; i++) {
      var entry = entries[i];
      var cls = classifyZipEntryPath(entry.rawName);
      if (cls.isDir) continue;
      if (cls.skipReason) {
        skipped.push({ path: cls.skipPath, reason: cls.skipReason });
        continue;
      }
      if ((entry.gpFlag & 1) !== 0) {
        skipped.push({ path: cls.cleanPath, reason: "encrypted entry not supported" });
        continue;
      }
      if (entry.method !== 0 && entry.method !== 8) {
        skipped.push({ path: cls.cleanPath, reason: "unsupported compression method " + entry.method });
        continue;
      }
      if (processedCount >= o.maxFiles) {
        warnings.push("ZIP file count limit exceeded (maxFiles=" + o.maxFiles + ")");
        break;
      }
      if (entry.uncompSize > o.maxTotalBytes || totalBytes + entry.uncompSize > o.maxTotalBytes) {
        warnings.push("ZIP total uncompressed size limit exceeded (maxTotalBytes=" + o.maxTotalBytes + ")");
        skipped.push({ path: cls.cleanPath, reason: "exceeds maxTotalBytes" });
        if (totalBytes >= o.maxTotalBytes) break;
        continue;
      }

      var dataSlice = sliceLocalEntryData(bytes, view, entry, parsed.cdOffset);
      if (!dataSlice) {
        warnings.push("Malformed or truncated local entry for " + cls.cleanPath);
        break;
      }

      var rawBytes;
      if (entry.method === 0) {
        if (dataSlice.length !== entry.uncompSize) {
          warnings.push("Malformed or truncated local entry for " + cls.cleanPath);
          break;
        }
        rawBytes = dataSlice;
      } else {
        try {
          rawBytes = await inflateDeflateRaw(dataSlice, o.maxTotalBytes - totalBytes);
        } catch (err) {
          if (err && err.code === "ZIP_BOMB_SIZE") {
            warnings.push("ZIP total uncompressed size limit exceeded (maxTotalBytes=" + o.maxTotalBytes + ")");
            skipped.push({ path: cls.cleanPath, reason: "exceeds maxTotalBytes" });
            break;
          }
          if (err && err.code === "NO_DECOMPRESSION_STREAM") {
            warnings.push("Deflate decompression unavailable in this browser/runtime");
            skipped.push({ path: cls.cleanPath, reason: "deflate-raw unsupported in runtime" });
            continue;
          }
          warnings.push("Failed to decompress " + cls.cleanPath + ": " + (err && err.message ? err.message : String(err)));
          skipped.push({ path: cls.cleanPath, reason: "decompression failed" });
          continue;
        }
        if (rawBytes.length !== entry.uncompSize) {
          skipped.push({ path: cls.cleanPath, reason: "uncompressed size mismatch" });
          continue;
        }
      }

      if (crc32(rawBytes) !== (entry.crc >>> 0)) {
        skipped.push({ path: cls.cleanPath, reason: "CRC-32 mismatch" });
        continue;
      }
      if (hasNulByte(rawBytes)) {
        skipped.push({ path: cls.cleanPath, reason: "binary file (contains NUL byte)" });
        continue;
      }
      processedCount += 1;
      totalBytes += rawBytes.length;
      setOwn(files, cls.cleanPath, utf8Decode(rawBytes));
    }

    if (o.stripCommonRoot) {
      files = stripSingleCommonRoot(files);
    }
    return { files: files, skipped: skipped, warnings: warnings };
  }

  function downloadBlob(filename, blob) {
    var a = document.createElement("a");
    var url = URL.createObjectURL(blob);
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  function downloadText(filename, text, mime) {
    var blob = new Blob([text], { type: mime || "text/plain;charset=utf-8" });
    downloadBlob(filename, blob);
  }

  function slugify(raw, fallback) {
    return String(raw || "").trim().toLowerCase()
      .replace(/[^a-z0-9-]+/g, "-")
      .replace(/-{2,}/g, "-")
      .replace(/^-|-$/g, "") || (fallback || "my-ai-artifact");
  }

  /* ── Local-Only BYOK Provider Presets & Storage ── */
  var STORAGE_KEY = "rbb_studio_config_v1";
  var PROVIDER_PRESETS = [
    {
      id: "deepseek",
      label: "DeepSeek",
      protocol: "openai",
      baseUrl: "https://api.deepseek.com/v1",
      model: "deepseek-flash",
      requiresKey: true,
      note: "兼容 OpenAI 协议，性价比高，支持浏览器直连或本机代理。"
    },
    {
      id: "openai",
      label: "OpenAI",
      protocol: "openai",
      baseUrl: "https://api.openai.com/v1",
      model: "gpt-5.4-mini",
      requiresKey: true,
      note: "标准 OpenAI Chat Completions 接口。"
    },
    {
      id: "openrouter",
      label: "OpenRouter",
      protocol: "openai",
      baseUrl: "https://openrouter.ai/api/v1",
      model: "anthropic/claude-sonnet-5.6",
      requiresKey: true,
      note: "原生支持浏览器 CORS，一个 Key 切换 Claude / GPT / DeepSeek / Gemini。"
    },
    {
      id: "gemini",
      label: "Google Gemini",
      protocol: "gemini",
      baseUrl: "https://generativelanguage.googleapis.com/v1beta",
      model: "gemini-3.8-flash",
      requiresKey: true,
      note: "原生支持浏览器直连 Gemini generateContent API。"
    },
    {
      id: "anthropic",
      label: "Anthropic Claude",
      protocol: "anthropic",
      baseUrl: "https://api.anthropic.com/v1",
      model: "claude-sonnet-5-6",
      requiresKey: true,
      note: "开启 anthropic-dangerous-direct-browser-access 请求头即可浏览器直连。"
    },
    {
      id: "ollama",
      label: "本地 Ollama",
      protocol: "openai",
      baseUrl: "http://127.0.0.1:11434/v1",
      model: "qwen2.5-coder:7b",
      requiresKey: false,
      note: "零 API 费用、完全离线隐私运行。网页直连须允许跨域：请先将环境变量 OLLAMA_ORIGINS=https://1-dcjiang.github.io（本地文件打开可用 OLLAMA_ORIGINS=*）加入系统环境并重启 Ollama。"
    },
    {
      id: "custom",
      label: "自定义网关",
      protocol: "openai",
      baseUrl: "https://api.openai.com/v1",
      model: "gpt-5.4-mini",
      requiresKey: true,
      note: "适配硅基流动 / 火山方舟 / OneAPI / vLLM / LM Studio 等 OpenAI 兼容服务。"
    }
  ];

  function getPreset(id) {
    for (var i = 0; i < PROVIDER_PRESETS.length; i++) {
      if (PROVIDER_PRESETS[i].id === id) return PROVIDER_PRESETS[i];
    }
    return PROVIDER_PRESETS[0];
  }

  function defaultConfig() {
    var p = PROVIDER_PRESETS[0];
    return {
      provider: p.id,
      protocol: p.protocol,
      baseUrl: p.baseUrl,
      model: p.model,
      apiKey: "",
      apiKeys: {},
      githubToken: "",
      sessionOnly: false,
      theme: "dark",
      activeWorkbench: "skill"
    };
  }

  function safeStorage(kind) {
    try {
      return kind === "session" ? root.sessionStorage : root.localStorage;
    } catch (e) {
      return null;
    }
  }

  function sanitizeApiKeysMap(rawMap, activeProvider, fallbackKey) {
    var clean = {};
    if (rawMap && typeof rawMap === "object" && !Array.isArray(rawMap)) {
      Object.keys(rawMap).forEach(function (k) {
        if (typeof rawMap[k] === "string" && rawMap[k]) {
          clean[k] = rawMap[k];
        }
      });
    }
    if (activeProvider && fallbackKey && !clean[activeProvider]) {
      clean[activeProvider] = String(fallbackKey);
    }
    return clean;
  }

  var ConfigStore = {
    STORAGE_KEY: STORAGE_KEY,
    load: function () {
      var base = defaultConfig();
      var stores = [safeStorage("session"), safeStorage("local")];
      for (var i = 0; i < stores.length; i++) {
        if (!stores[i]) continue;
        try {
          var raw = stores[i].getItem(STORAGE_KEY);
          if (raw) {
            var parsed = JSON.parse(raw);
            if (parsed && typeof parsed === "object") {
              Object.keys(base).forEach(function (k) {
                if (parsed[k] !== undefined) base[k] = parsed[k];
              });
              var hasPerProviderMap = Boolean(parsed.apiKeys && typeof parsed.apiKeys === "object" && !Array.isArray(parsed.apiKeys));
              base.apiKeys = sanitizeApiKeysMap(parsed.apiKeys, base.provider, parsed.apiKey);
              base.apiKey = hasPerProviderMap ? (base.apiKeys[base.provider] || "") : String(base.apiKey || "");
              base.sessionOnly = (i === 0);
              return base;
            }
          }
        } catch (e) {
          /* ignore corrupted storage */
        }
      }
      return base;
    },
    save: function (cfg) {
      var merged = defaultConfig();
      Object.keys(merged).forEach(function (k) {
        if (cfg && cfg[k] !== undefined) merged[k] = cfg[k];
      });
      merged.apiKeys = sanitizeApiKeysMap(cfg && cfg.apiKeys, merged.provider, merged.apiKey);
      if (merged.provider) {
        if (merged.apiKey) {
          merged.apiKeys[merged.provider] = String(merged.apiKey);
        } else {
          delete merged.apiKeys[merged.provider];
        }
      }
      var primary = safeStorage(merged.sessionOnly ? "session" : "local");
      var secondary = safeStorage(merged.sessionOnly ? "local" : "session");
      if (secondary) {
        try { secondary.removeItem(STORAGE_KEY); } catch (e) { /* noop */ }
      }
      if (primary) {
        try { primary.setItem(STORAGE_KEY, JSON.stringify(merged)); } catch (e) { /* noop */ }
      }
      return merged;
    },
    clearSecrets: function () {
      var cur = ConfigStore.load();
      cur.apiKey = "";
      cur.apiKeys = {};
      cur.githubToken = "";
      return ConfigStore.save(cur);
    },
    isReady: function (cfg) {
      if (!cfg) return false;
      var preset = getPreset(cfg.provider);
      if (!cfg.baseUrl || !cfg.model) return false;
      return preset.requiresKey === false || Boolean(String(cfg.apiKey || "").trim());
    }
  };

  /* ── Local Multi-Project Library Store ── */
  var PROJECTS_STORAGE_KEY = "rbb_studio_projects_v1";
  var DRAFTS_STORAGE_KEY = "rbb_studio_drafts_v1";
  var MAX_PROJECTS = 30;
  var MAX_STORE_CHARS = 1500000;
  var MAX_PROJECT_BYTES = 500 * 1024;
  var memoryProjectsJson = "";
  var projectsStorageFailed = false;
  var projectIdSeq = 0;
  var lastProjectsMeta = { persisted: true, evicted: 0, storageFull: false, reason: "" };

  function isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function stripBom(str) {
    var s = String(str == null ? "" : str);
    return s.charCodeAt(0) === 0xfeff ? s.slice(1) : s;
  }

  function readProjectsRaw() {
    if (projectsStorageFailed) return memoryProjectsJson;
    var storage = safeStorage("local");
    if (storage) {
      try {
        var raw = storage.getItem(PROJECTS_STORAGE_KEY);
        return raw == null ? "" : String(raw);
      } catch (e) { /* fallback to in-memory */ }
    }
    return memoryProjectsJson;
  }

  function sanitizeProjectFiles(rawFiles) {
    var clean = {};
    var inputCount = 0;
    var skippedCount = 0;
    if (isPlainObject(rawFiles)) {
      Object.keys(rawFiles).forEach(function (rawPath) {
        inputCount += 1;
        var cls = classifyZipEntryPath(rawPath);
        if (!cls.cleanPath) {
          skippedCount += 1;
          return;
        }
        setOwn(clean, cls.cleanPath, stripBom(rawFiles[rawPath]));
      });
    }
    return { files: clean, inputCount: inputCount, skippedCount: skippedCount };
  }

  function normalizeTimestamp(raw) {
    if (typeof raw === "number" && isFinite(raw)) {
      return new Date(raw).toISOString();
    }
    if (typeof raw === "string" && raw.trim() && isFinite(Date.parse(raw))) {
      return new Date(Date.parse(raw)).toISOString();
    }
    return new Date().toISOString();
  }

  function generateUniqueProjectId(workbench, slug) {
    projectIdSeq += 1;
    var wb = String(workbench || "skill").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "") || "skill";
    var s = slugify(slug || "project", "project").slice(0, 48);
    var uniquePart = "";
    if (root && root.crypto && typeof root.crypto.getRandomValues === "function") {
      try {
        var bytes = new Uint8Array(6);
        root.crypto.getRandomValues(bytes);
        var hex = "";
        for (var i = 0; i < bytes.length; i++) {
          hex += ("0" + bytes[i].toString(16)).slice(-2);
        }
        uniquePart = hex;
      } catch (e) {
        uniquePart = "";
      }
    }
    if (!uniquePart) {
      uniquePart = Date.now().toString(36) + Math.random().toString(36).slice(2, 10) + projectIdSeq.toString(36);
    }
    return (wb + "-" + s + "-" + uniquePart).slice(0, 96);
  }

  function sanitizeProjectId(rawId, workbench, slug) {
    if (typeof rawId === "string" && rawId.trim()) {
      var cleaned = rawId.trim().replace(/[^a-zA-Z0-9._:-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 96);
      if (cleaned) return cleaned;
    }
    return generateUniqueProjectId(workbench, slug);
  }

  function normalizeProjectRecord(project, fileRes) {
    var name = String(project.name || project.slug || "Untitled Project").replace(/[\r\n]+/g, " ").trim().slice(0, 120) || "Untitled Project";
    var slug = slugify(project.slug || name, "my-project");
    var workbench = String(project.workbench || "skill").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "") || "skill";
    var archetype = String(project.archetype || "").trim().replace(/[\r\n]+/g, " ").slice(0, 80);
    var goal = String(project.goal == null ? "" : project.goal).slice(0, 2000);
    var license = String(project.license || "MIT").replace(/[\r\n]+/g, " ").trim().slice(0, 64) || "MIT";
    var files = fileRes.files;
    var fileKeys = Object.keys(files).sort();
    var activeFile = "";
    if (typeof project.activeFile === "string" && project.activeFile.trim()) {
      var activeCls = classifyZipEntryPath(project.activeFile);
      if (activeCls.cleanPath && Object.prototype.hasOwnProperty.call(files, activeCls.cleanPath)) {
        activeFile = activeCls.cleanPath;
      }
    }
    if (!activeFile && fileKeys.length) activeFile = fileKeys[0];
    return {
      id: sanitizeProjectId(project.id, workbench, slug),
      name: name,
      slug: slug,
      workbench: workbench,
      archetype: archetype,
      goal: goal,
      license: license,
      activeFile: activeFile,
      files: files,
      updatedAt: normalizeTimestamp(project.updatedAt)
    };
  }

  function cloneProject(proj) {
    var filesCopy = {};
    if (isPlainObject(proj.files)) {
      Object.keys(proj.files).forEach(function (k) {
        setOwn(filesCopy, k, proj.files[k]);
      });
    }
    return {
      id: proj.id,
      name: proj.name,
      slug: proj.slug,
      workbench: proj.workbench,
      archetype: proj.archetype,
      goal: proj.goal,
      license: proj.license,
      activeFile: proj.activeFile,
      files: filesCopy,
      updatedAt: proj.updatedAt
    };
  }

  function loadAllProjectsRaw() {
    var raw = readProjectsRaw();
    if (!raw) return [];
    try {
      var parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      var out = [];
      for (var i = 0; i < parsed.length; i++) {
        if (!isPlainObject(parsed[i])) continue;
        var fileRes = sanitizeProjectFiles(parsed[i].files);
        out.push(normalizeProjectRecord(parsed[i], fileRes));
      }
      return out;
    } catch (e) {
      return [];
    }
  }

  function sortNewestFirst(projects) {
    return projects
      .map(function (p, idx) { return { p: p, idx: idx, ts: Date.parse(p.updatedAt) || 0 }; })
      .sort(function (a, b) {
        if (b.ts !== a.ts) return b.ts - a.ts;
        return a.idx - b.idx;
      })
      .map(function (item) { return item.p; });
  }

  function estimateEvictionCount(sorted, limitCount, maxChars) {
    var keep = sorted.slice();
    while (keep.length > limitCount) keep.pop();
    while (JSON.stringify(keep).length > maxChars && keep.length > 0) keep.pop();
    var removed = sorted.length - keep.length;
    return Math.max(1, removed);
  }

  function enforceBudgetAndPersist(projects, allowEvict) {
    var canEvict = allowEvict !== false;
    var initialCount = projects.length;
    var sorted = sortNewestFirst(projects);
    var storage = safeStorage("local");

    if (!canEvict) {
      // Never delete existing projects before the caller confirms eviction.
      if (sorted.length > MAX_PROJECTS || JSON.stringify(sorted).length > MAX_STORE_CHARS) {
        var estChars = estimateEvictionCount(sorted, MAX_PROJECTS, MAX_STORE_CHARS);
        lastProjectsMeta = {
          persisted: false, evicted: 0, storageFull: true, needsEvict: true, evictCount: estChars,
          reason: "saving requires evicting oldest projects to fit limits"
        };
        return { ok: false, retained: [], needsEvict: true, evictCount: estChars };
      }
      var directSerialized = JSON.stringify(sorted);
      if (storage) {
        try {
          storage.setItem(PROJECTS_STORAGE_KEY, directSerialized);
        } catch (e0) {
          var estQuota = Math.max(1, Math.min(sorted.length, estimateEvictionCount(sorted, Math.max(0, sorted.length - 1), directSerialized.length)));
          lastProjectsMeta = {
            persisted: false, evicted: 0, storageFull: true, needsEvict: true, evictCount: estQuota,
            reason: "localStorage quota exceeded"
          };
          return { ok: false, retained: [], needsEvict: true, evictCount: estQuota };
        }
      }
      memoryProjectsJson = directSerialized;
      projectsStorageFailed = false;
      lastProjectsMeta = {
        persisted: Boolean(storage), evicted: 0, storageFull: false, needsEvict: false, evictCount: 0,
        reason: storage ? "" : "localStorage unavailable (in-memory only)"
      };
      return { ok: true, retained: sorted };
    }

    if (sorted.length > MAX_PROJECTS) {
      sorted = sorted.slice(0, MAX_PROJECTS);
    }
    var serialized = JSON.stringify(sorted);
    while (serialized.length > MAX_STORE_CHARS && sorted.length > 1) {
      sorted.pop();
      serialized = JSON.stringify(sorted);
    }
    if (serialized.length > MAX_STORE_CHARS) {
      lastProjectsMeta = {
        persisted: false, evicted: 0, storageFull: true, needsEvict: false, evictCount: 0,
        reason: "project store exceeds max size limit"
      };
      return { ok: false, retained: [] };
    }
    if (storage) {
      while (true) {
        try {
          storage.setItem(PROJECTS_STORAGE_KEY, serialized);
          memoryProjectsJson = serialized;
          projectsStorageFailed = false;
          lastProjectsMeta = {
            persisted: true,
            evicted: Math.max(0, initialCount - sorted.length),
            storageFull: false,
            needsEvict: false,
            evictCount: 0,
            reason: ""
          };
          return { ok: true, retained: sorted };
        } catch (e) {
          if (sorted.length > 1) {
            sorted.pop();
            serialized = JSON.stringify(sorted);
          } else {
            lastProjectsMeta = {
              persisted: false, evicted: 0, storageFull: true, needsEvict: false, evictCount: 0,
              reason: "localStorage quota exceeded"
            };
            return { ok: false, retained: [] };
          }
        }
      }
    }
    memoryProjectsJson = serialized;
    lastProjectsMeta = {
      persisted: false,
      evicted: Math.max(0, initialCount - sorted.length),
      storageFull: false,
      needsEvict: false,
      evictCount: 0,
      reason: "localStorage unavailable (in-memory only)"
    };
    return { ok: true, retained: sorted };
  }

  var ProjectStore = {
    STORAGE_KEY: PROJECTS_STORAGE_KEY,
    MAX_PROJECTS: MAX_PROJECTS,
    MAX_STORE_CHARS: MAX_STORE_CHARS,
    MAX_PROJECT_BYTES: MAX_PROJECT_BYTES,
    getLastMeta: function () {
      return {
        persisted: lastProjectsMeta.persisted,
        evicted: lastProjectsMeta.evicted,
        storageFull: lastProjectsMeta.storageFull,
        needsEvict: Boolean(lastProjectsMeta.needsEvict),
        evictCount: lastProjectsMeta.evictCount || 0,
        reason: lastProjectsMeta.reason
      };
    },
    list: function () {
      var sorted = sortNewestFirst(loadAllProjectsRaw());
      return sorted.map(function (p) {
        return {
          id: p.id,
          name: p.name,
          slug: p.slug,
          workbench: p.workbench,
          archetype: p.archetype,
          updatedAt: p.updatedAt,
          fileCount: Object.keys(p.files || {}).length
        };
      });
    },
    get: function (id) {
      if (typeof id !== "string" || !id) return null;
      var all = loadAllProjectsRaw();
      for (var i = 0; i < all.length; i++) {
        if (all[i].id === id) return cloneProject(all[i]);
      }
      return null;
    },
    save: function (project, opts) {
      if (!isPlainObject(project)) {
        lastProjectsMeta = { persisted: false, evicted: 0, storageFull: false, reason: "invalid project" };
        return null;
      }
      var fileRes = sanitizeProjectFiles(project.files);
      var record = normalizeProjectRecord(project, fileRes);
      if (utf8Bytes(JSON.stringify(record)).length > MAX_PROJECT_BYTES) {
        lastProjectsMeta = {
          persisted: false,
          evicted: 0,
          storageFull: true,
          reason: "project exceeds 500KB limit"
        };
        return null;
      }
      var all = loadAllProjectsRaw().filter(function (p) { return p.id !== record.id; });
      all.unshift(record);
      var res = enforceBudgetAndPersist(all, !opts || opts.allowEvict !== false);
      if (!res || !res.ok) {
        return null;
      }
      var retainedRecord = null;
      for (var i = 0; i < res.retained.length; i++) {
        if (res.retained[i].id === record.id) {
          retainedRecord = res.retained[i];
          break;
        }
      }
      if (!retainedRecord) {
        lastProjectsMeta = {
          persisted: false,
          evicted: lastProjectsMeta.evicted,
          storageFull: lastProjectsMeta.storageFull,
          reason: lastProjectsMeta.reason || "project evicted by retention limit"
        };
        return null;
      }
      return cloneProject(retainedRecord);
    },
    remove: function (id) {
      if (typeof id !== "string" || !id) return false;
      var all = loadAllProjectsRaw();
      var next = all.filter(function (p) { return p.id !== id; });
      if (next.length === all.length) return false;
      var serialized = JSON.stringify(sortNewestFirst(next));
      var storage = safeStorage("local");
      if (storage) {
        try {
          storage.setItem(PROJECTS_STORAGE_KEY, serialized);
          memoryProjectsJson = serialized;
          projectsStorageFailed = false;
          lastProjectsMeta = { persisted: true, evicted: 0, storageFull: false, reason: "" };
          return true;
        } catch (e) {
          lastProjectsMeta = { persisted: false, evicted: 0, storageFull: true, reason: "localStorage quota exceeded" };
          return false;
        }
      }
      memoryProjectsJson = serialized;
      lastProjectsMeta = { persisted: false, evicted: 0, storageFull: false, reason: "localStorage unavailable (in-memory only)" };
      return true;
    },
    exportAllJson: function () {
      var projects = sortNewestFirst(loadAllProjectsRaw()).map(cloneProject);
      return JSON.stringify({
        version: 1,
        exportedAt: new Date().toISOString(),
        projects: projects
      }, null, 2);
    },
    importAllJson: function (jsonText, opts) {
      if (typeof jsonText !== "string" || !jsonText.trim()) {
        return { ok: false, imported: 0, skipped: 0, evicted: 0, renamed: 0, error: "Empty JSON input" };
      }
      var parsed;
      try {
        parsed = JSON.parse(stripBom(jsonText));
      } catch (e) {
        return { ok: false, imported: 0, skipped: 0, evicted: 0, renamed: 0, error: "Invalid JSON: " + e.message };
      }
      if (!isPlainObject(parsed) || !Array.isArray(parsed.projects)) {
        return { ok: false, imported: 0, skipped: 0, evicted: 0, renamed: 0, error: "Invalid project bundle: expected object with projects array" };
      }
      if (parsed.version !== undefined && parsed.version !== 1) {
        return { ok: false, imported: 0, skipped: 0, evicted: 0, renamed: 0, error: "Unsupported export version: " + parsed.version };
      }
      var existing = loadAllProjectsRaw();
      var usedIds = Object.create(null);
      for (var eIdx = 0; eIdx < existing.length; eIdx++) {
        usedIds[existing[eIdx].id] = 1;
      }
      var importedIds = Object.create(null);
      var toAdd = [];
      var skipped = 0;
      var renamed = 0;
      var renameCounter = 0;
      for (var i = 0; i < parsed.projects.length; i++) {
        var rawProj = parsed.projects[i];
        if (!isPlainObject(rawProj)) {
          skipped += 1;
          continue;
        }
        var fileRes = sanitizeProjectFiles(rawProj.files);
        if (fileRes.inputCount > 0 && Object.keys(fileRes.files).length === 0) {
          skipped += 1;
          continue;
        }
        var rec = normalizeProjectRecord(rawProj, fileRes);
        if (utf8Bytes(JSON.stringify(rec)).length > MAX_PROJECT_BYTES) {
          skipped += 1;
          continue;
        }
        if (usedIds[rec.id]) {
          var baseId = rec.id.slice(0, 80);
          var candidateId = "";
          do {
            renameCounter += 1;
            projectIdSeq += 1;
            var randSuffix = Math.random().toString(36).slice(2, 6);
            candidateId = (baseId + "-imp-" + renameCounter.toString(36) + randSuffix).slice(0, 96);
          } while (usedIds[candidateId]);
          rec.id = candidateId;
          if (utf8Bytes(JSON.stringify(rec)).length > MAX_PROJECT_BYTES) {
            skipped += 1;
            continue;
          }
          renamed += 1;
        }
        usedIds[rec.id] = 1;
        importedIds[rec.id] = 1;
        toAdd.push(rec);
      }
      if (toAdd.length === 0) {
        return { ok: true, imported: 0, skipped: skipped, evicted: 0, renamed: 0, error: "" };
      }
      var combined = existing.concat(toAdd);
      var res = enforceBudgetAndPersist(combined, !opts || opts.allowEvict !== false);
      if (!res || !res.ok) {
        return {
          ok: false,
          imported: 0,
          skipped: skipped + toAdd.length,
          evicted: 0,
          renamed: renamed,
          needsEvict: Boolean(res && res.needsEvict),
          evictCount: (res && res.evictCount) || 0,
          error: (res && res.needsEvict)
            ? "存储空间不足，继续导入需淘汰部分最旧项目"
            : "存储空间不足，无法写入导入的项目"
        };
      }
      var actuallyImported = 0;
      for (var rIdx = 0; rIdx < res.retained.length; rIdx++) {
        if (importedIds[res.retained[rIdx].id]) {
          actuallyImported += 1;
        }
      }
      var droppedNew = toAdd.length - actuallyImported;
      return {
        ok: true,
        imported: actuallyImported,
        skipped: skipped + droppedNew,
        evicted: lastProjectsMeta.evicted,
        renamed: renamed,
        error: ""
      };
    }
  };

  /* ── Workbench Draft Auto-Save Store ── */
  function sanitizeDraftWbId(wbId) {
    if (typeof wbId !== "string") return "";
    var clean = wbId.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "");
    if (!clean || clean === "__proto__" || clean === "constructor" || clean === "prototype") return "";
    return clean.slice(0, 64);
  }

  function sanitizeDraftRecord(rawDraft) {
    if (!isPlainObject(rawDraft)) return null;
    var fileRes = sanitizeProjectFiles(rawDraft.files);
    var files = fileRes.files;
    var fileKeys = Object.keys(files).sort();
    var out = {};
    Object.keys(rawDraft).forEach(function (k) {
      if (k === "files" || k === "activeFile" || k === "updatedAt" || k === "__proto__" || k === "constructor" || k === "prototype") {
        return;
      }
      var v = rawDraft[k];
      if (typeof v === "string") {
        setOwn(out, k, stripBom(v));
      } else if (typeof v === "boolean" || v === null) {
        setOwn(out, k, v);
      } else if (typeof v === "number" && isFinite(v)) {
        setOwn(out, k, v);
      }
    });
    var activeFile = "";
    if (typeof rawDraft.activeFile === "string" && rawDraft.activeFile.trim()) {
      var activeCls = classifyZipEntryPath(rawDraft.activeFile);
      if (activeCls.cleanPath && Object.prototype.hasOwnProperty.call(files, activeCls.cleanPath)) {
        activeFile = activeCls.cleanPath;
      }
    }
    if (!activeFile && fileKeys.length) activeFile = fileKeys[0];
    setOwn(out, "activeFile", activeFile);
    setOwn(out, "files", files);
    setOwn(out, "updatedAt", normalizeTimestamp(rawDraft.updatedAt));
    return out;
  }

  var DraftStore = {
    STORAGE_KEY: DRAFTS_STORAGE_KEY,
    load: function () {
      var storage = safeStorage("local");
      if (!storage) return {};
      try {
        var raw = storage.getItem(DRAFTS_STORAGE_KEY);
        if (!raw) return {};
        var parsed = JSON.parse(stripBom(raw));
        if (!isPlainObject(parsed)) return {};
        var out = {};
        Object.keys(parsed).forEach(function (rawWb) {
          var wb = sanitizeDraftWbId(rawWb);
          if (!wb) return;
          var rec = sanitizeDraftRecord(parsed[rawWb]);
          if (rec) setOwn(out, wb, rec);
        });
        return out;
      } catch (e) {
        return {};
      }
    },
    save: function (wbId, draft) {
      var wb = sanitizeDraftWbId(wbId);
      if (!wb || !isPlainObject(draft)) return false;
      var storage = safeStorage("local");
      if (!storage) return false;
      var clean = sanitizeDraftRecord(draft);
      if (!clean) return false;
      if (utf8Bytes(JSON.stringify(clean)).length > MAX_PROJECT_BYTES) {
        return false;
      }
      var all = DraftStore.load();
      setOwn(all, wb, clean);
      try {
        storage.setItem(DRAFTS_STORAGE_KEY, JSON.stringify(all));
        return true;
      } catch (e) {
        return false;
      }
    },
    clear: function (wbId) {
      var storage = safeStorage("local");
      if (!storage) return false;
      if (!wbId) {
        try {
          storage.removeItem(DRAFTS_STORAGE_KEY);
          return true;
        } catch (e) {
          return false;
        }
      }
      var wb = sanitizeDraftWbId(wbId);
      if (!wb) return false;
      var all = DraftStore.load();
      if (!Object.prototype.hasOwnProperty.call(all, wb)) {
        return true;
      }
      delete all[wb];
      try {
        if (Object.keys(all).length === 0) {
          storage.removeItem(DRAFTS_STORAGE_KEY);
        } else {
          storage.setItem(DRAFTS_STORAGE_KEY, JSON.stringify(all));
        }
        return true;
      } catch (e) {
        return false;
      }
    }
  };

  /* ── AI Bridge Integration Snippets (Let the user's OWN AI drive this tool) ── */
  function buildAiIntegrationSnippets(opts) {
    var o = opts || {};
    var repoPath = o.repoPath || "/path/to/reuse-before-build";
    var serverUrl = o.serverUrl || "http://127.0.0.1:8787";
    var pythonBin = o.pythonBin || "python";

    var mcpJson = JSON.stringify({
      mcpServers: {
        "reuse-before-build": {
          command: pythonBin,
          args: ["-m", "mcp.server"],
          cwd: repoPath
        }
      }
    }, null, 2);

    var codexToml = [
      "[mcp_servers.reuse_before_build]",
      'command = "' + pythonBin + '"',
      'args = ["-m", "mcp.server"]',
      'cwd = "' + repoPath + '"'
    ].join("\n");

    var claudeCli = 'claude mcp add reuse-before-build -e PYTHONPATH="' + repoPath + '" -- ' + pythonBin + ' -m mcp.server';

    var dshSetup = [
      "# 1) 安装 Skill 到 DeepSeek Harness (dsh)",
      "mkdir -p ~/.dsh/skills/reuse-before-build",
      "cp -r " + repoPath + "/SKILL.md " + repoPath + "/references ~/.dsh/skills/reuse-before-build/",
      "",
      "# 2) 或让 DSH 通过 MCP 调用 8 个实时工具（调研/打分/裁决/深度审计/工坊校验/沙箱/打包）",
      pythonBin + " -m mcp.server"
    ].join("\n");

    var httpApi = [
      "# 启动本机前端 + API 工作台（仅绑定 127.0.0.1，零遥测）",
      pythonBin + " start.py",
      "",
      "# 让任意外部 AI / Agent / 脚本直接调用本机 API：",
      "curl -s -X POST " + serverUrl + "/api/workshop/check \\",
      "  -H 'Content-Type: application/json' \\",
      "  -d '{\"skill_md\": \"---\\nname: demo\\ndescription: test\\n---\\n# demo\", \"strict\": true}'",
      "",
      "curl -s -X POST " + serverUrl + "/api/research \\",
      "  -H 'Content-Type: application/json' \\",
      "  -d '{\"need\": \"markdown table formatter\", \"limit\": 5}'"
    ].join("\n");

    var chatBridge = [
      "你现在连接到 Reuse-Before-Build 多工作台工坊（Skill / 前端 UI / 多生态插件 / AI 工作流）。",
      "请按以下格式输出产物，方便我一键导入并打包下载：",
      "1. 若为 Skill：必须包含 YAML frontmatter（kebab-case `name` + <=500 字符 `description` + `license`）。",
      "2. 若为前端 UI：请输出零外部 CDN 依赖的 `index.html`、`styles.css`、`app.js`，支持直接浏览器打开。",
      "3. 若为插件（DSH / MCP / VS Code / Obsidian / Chrome MV3 / Dify & Coze / Raycast / Claude Desktop .mcpb）：请严格遵循目标生态 manifest 规范，不写死任何 API Key。",
      "4. 若为工作流（Dify DSL / n8n / Coze Bot / GitHub Actions AI / Python Agent）：请输出最小权限、无硬编码密钥的可导入结构。",
      "请使用 `===FILE: 相对路径===` 分隔多文件。"
    ].join("\n");

    return [
      {
        id: "claude-code",
        title: "Claude Code · MCP 接入",
        badge: "8 个原生 MCP Tool",
        summary: "在项目 `.mcp.json` 中写入配置或运行单条 CLI，Claude 即可直接调用调研、校验、沙箱与打包。",
        code: claudeCli + "\n\n# 或写入 .mcp.json：\n" + mcpJson
      },
      {
        id: "cursor",
        title: "Cursor / Windsurf · MCP 接入",
        badge: ".cursor/mcp.json",
        summary: "粘贴到 `.cursor/mcp.json` 后重启 Cursor，Composer / Agent 即可自动发现全部 8 个工具。",
        code: mcpJson
      },
      {
        id: "codex",
        title: "Codex CLI · MCP 接入",
        badge: "~/.codex/config.toml",
        summary: "追加到 `~/.codex/config.toml`，Codex 终端 Agent 即可调用工坊校验与打包。",
        code: codexToml
      },
      {
        id: "dsh",
        title: "DeepSeek Harness (DSH) · 技能 + MCP",
        badge: "~/.dsh/skills/",
        summary: "像 DSH 原生技能一样即装即用，支持单层发现与 500 字符描述预算守护。",
        code: dshSetup
      },
      {
        id: "http",
        title: "任意自研 Agent / Dify / n8n · 本机 HTTP API",
        badge: "127.0.0.1:8787",
        summary: "一键启动本机工作台，任何语言或 Agent 工作流都能通过 REST JSON 调用。",
        code: httpApi
      },
      {
        id: "chat",
        title: "ChatGPT / DeepSeek / 豆包 / Kimi · 提示词桥接",
        badge: "免配置粘贴",
        summary: "没有 API Key 也没关系：复制这段提示词发给任意聊天 AI，把结果粘回本工坊即可一键质检与打包。",
        code: chatBridge
      }
    ];
  }

  root.RBBStudioCore = {
    utf8Bytes: utf8Bytes,
    sha256Hex: sha256Hex,
    crc32: crc32,
    sanitizeZipPath: sanitizeZipPath,
    createZipBytes: createZipBytes,
    createZipBlob: createZipBlob,
    readStoredZipBytes: readStoredZipBytes,
    readZipBytes: readZipBytes,
    downloadBlob: downloadBlob,
    downloadText: downloadText,
    slugify: slugify,
    PROVIDER_PRESETS: PROVIDER_PRESETS,
    getPreset: getPreset,
    defaultConfig: defaultConfig,
    ConfigStore: ConfigStore,
    ProjectStore: ProjectStore,
    DraftStore: DraftStore,
    buildAiIntegrationSnippets: buildAiIntegrationSnippets
  };
})(typeof window !== "undefined" ? window : globalThis);
