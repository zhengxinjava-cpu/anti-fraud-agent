/* ============================================================
   反诈卫士 · UI 工具库（无依赖）
   ============================================================ */
"use strict";

/** HTML 转义，防 XSS */
function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * 轻量 Markdown 渲染（先转义再格式化，安全）
 * 支持：标题(#)、列表(-/*)、粗体(**)、行内代码(`)、链接、[n]引用标记
 */
function mdLite(src) {
  var text = String(src == null ? "" : src);
  var lines = text.split(/\r?\n/);
  var html = [];
  var inList = false;

  var fmtInline = function (s) {
    s = escapeHtml(s);
    // 行内代码
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    // 粗体
    s = s.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
    // 引用标记 [1] [2]
    s = s.replace(/\[(\d{1,2})\]/g, '<span class="cite">[$1]</span>');
    // 链接（仅 http/https）
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
    return s;
  };

  for (var i = 0; i < lines.length; i++) {
    var line = lines[i];
    var t = line.trim();

    if (/^[-*•]\s+/.test(t)) {
      if (!inList) { html.push("<ul>"); inList = true; }
      html.push("<li>" + fmtInline(t.replace(/^[-*•]\s+/, "")) + "</li>");
      continue;
    }
    if (/^\d+[.、)]\s+/.test(t)) {
      if (!inList) { html.push("<ul>"); inList = true; }
      html.push("<li>" + fmtInline(t.replace(/^\d+[.、)]\s+/, "")) + "</li>");
      continue;
    }
    if (inList) { html.push("</ul>"); inList = false; }

    if (t === "") { continue; }
    var m = t.match(/^(#{1,4})\s+(.*)$/);
    if (m) {
      var level = Math.min(m[1].length + 2, 5); // # -> h3
      html.push("<h" + level + ">" + fmtInline(m[2]) + "</h" + level + ">");
      continue;
    }
    html.push("<p>" + fmtInline(t) + "</p>");
  }
  if (inList) { html.push("</ul>"); }
  return html.join("\n");
}

/** 当前时间 HH:MM */
function timeNow() {
  var d = new Date();
  var p = function (n) { return (n < 10 ? "0" : "") + n; };
  return p(d.getHours()) + ":" + p(d.getMinutes());
}

/** Toast 提示 */
var _toastTimer = null;
function showToast(msg) {
  var el = document.getElementById("toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    el.className = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.classList.add("show");
  if (_toastTimer) { clearTimeout(_toastTimer); }
  _toastTimer = setTimeout(function () { el.classList.remove("show"); }, 3200);
}

/** 简易 fetch JSON 封装 */
function fetchJSON(url, options) {
  return fetch(url, options).then(function (resp) {
    return resp.json().catch(function () { return {}; }).then(function (data) {
      if (!resp.ok) {
        var msg = data && data.detail ? data.detail : ("请求失败 (" + resp.status + ")");
        throw new Error(msg);
      }
      return data;
    });
  });
}
