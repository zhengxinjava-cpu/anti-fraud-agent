/* ============================================================
   反诈卫士 · 前端主逻辑
   ============================================================ */
"use strict";

// API 基地址：线上同域部署为空串；本地联调可加 ?api=http://127.0.0.1:8000
var API_BASE = new URLSearchParams(location.search).get("api") || "";

// ---------------- 全局状态 ----------------
var chatHistory = [];   // [{role, content}]
var chatBusy = false;
var kbLoaded = false;

var WELCOME = "你好，我是反诈卫士 🛡️\n\n我可以帮你：\n- **研判可疑短信、电话话术**是否为诈骗\n- 解答各类反诈问题，拆解诈骗套路\n- 指导被骗后的紧急处理措施\n\n直接提问即可，也可以点击下方快捷问题开始。\n\n**紧急情况请直接拨打 96110 / 110。**";

var QUICK_QUESTIONS = [
  "收到自称客服的退款电话，怎么核实？",
  "网恋对象带我投资，靠谱吗？",
  "接到说我涉嫌洗钱的电话怎么办？",
  "被骗后第一时间应该做什么？",
  "怎么辨别钓鱼短信？"
];

var DETECT_EXAMPLES = [
  {
    label: "刷单兼职",
    text: "【高薪兼职】急招线上点赞员！给短视频点赞、关注即可，一单3-5元，日入200+，多劳多得。时间自由，宝妈学生均可。加QQ领取任务，今日名额仅剩8个！"
  },
  {
    label: "冒充客服理赔",
    text: "您好，我是XX旗舰店售后客服。您上周购买的面膜经质检发现质量问题，公司现在给您办理三倍赔偿398元。请您下载\"云视讯\"APP，理赔专员将在线指导您完成收款，请尽快处理，逾期赔偿通道关闭。"
  },
  {
    label: "冒充公检法",
    text: "我是市公安局刑侦支队王警官，警号038512。你名下银行卡涉嫌一起特大洗钱案，涉案金额280万元。现需要你配合资金清查，将所有存款转入国家安全账户自证清白。此案属于二级涉密案件，不得向任何人透露，否则以泄密罪论处。"
  },
  {
    label: "ETC过期短信",
    text: "【ETC中心】尊敬的车主：您的ETC账户已过期停用，请于今日24点前点击 xxetc-vip.top/uc 完成信息续签，逾期车辆将纳入高速黑名单无法通行。回T退订"
  }
];

var TYPE_ICONS = {
  "刷单返利类诈骗": "💰",
  "虚假投资理财类诈骗": "📈",
  "虚假网络贷款类诈骗": "🏦",
  "冒充电商物流客服类诈骗": "📦",
  "冒充公检法类诈骗": "👮",
  "虚假购物服务类诈骗": "🛍️",
  "冒充领导熟人类诈骗": "💼",
  "网络婚恋交友类诈骗": "💔",
  "网络游戏产品虚假交易类诈骗": "🎮",
  "虚假征信类诈骗": "📋"
};

// ---------------- Tab 切换 ----------------
function initTabs() {
  var tabs = document.querySelectorAll(".tab");
  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      tabs.forEach(function (t) { t.classList.remove("active"); });
      document.querySelectorAll(".view").forEach(function (v) {
        v.classList.remove("active");
      });
      tab.classList.add("active");
      document.getElementById("view-" + tab.dataset.tab).classList.add("active");
      if (tab.dataset.tab === "knowledge") { loadKnowledge(); }
    });
  });
}

// ---------------- 聊天 ----------------
function appendMsg(role, html, sources) {
  var wrap = document.getElementById("chatMessages");
  var div = document.createElement("div");
  div.className = "msg " + role;
  var avatar = role === "user" ? "🙂" : "🛡️";
  var sourcesHtml = "";
  if (sources && sources.length) {
    sourcesHtml = '<div class="msg-sources">' + sources.map(function (s) {
      return '<span class="src-chip">📎 ' + escapeHtml(s.title) + "</span>";
    }).join("") + "</div>";
  }
  div.innerHTML =
    '<div class="msg-avatar">' + avatar + "</div>" +
    '<div class="msg-body">' +
    '<div class="msg-bubble">' + html + "</div>" +
    sourcesHtml +
    '<div class="msg-time">' + timeNow() + "</div>" +
    "</div>";
  wrap.appendChild(div);
  wrap.scrollTop = wrap.scrollHeight;
  return div;
}

function appendLoadingMsg() {
  return appendMsg("ai loading",
    '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>');
}

function initChat() {
  appendMsg("ai", mdLite(WELCOME));

  var quick = document.getElementById("chatQuick");
  QUICK_QUESTIONS.forEach(function (q) {
    var b = document.createElement("button");
    b.className = "quick-chip";
    b.textContent = q;
    b.addEventListener("click", function () { sendMessage(q); });
    quick.appendChild(b);
  });

  document.getElementById("chatForm").addEventListener("submit", function (e) {
    e.preventDefault();
    var input = document.getElementById("chatInput");
    var text = input.value.trim();
    if (!text || chatBusy) { return; }
    input.value = "";
    sendMessage(text);
  });
}

function sendMessage(text) {
  if (chatBusy) { return; }
  chatBusy = true;
  document.getElementById("chatSendBtn").disabled = true;

  appendMsg("user", escapeHtml(text).replace(/\n/g, "<br>"));
  chatHistory.push({ role: "user", content: text });
  var loading = appendLoadingMsg();

  fetchJSON(API_BASE + "/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message: text,
      history: chatHistory.slice(0, -1) // 当前消息之前的历史
    })
  }).then(function (data) {
    loading.remove();
    appendMsg("ai", mdLite(data.reply || "（空回复）"), data.sources);
    chatHistory.push({ role: "assistant", content: data.reply || "" });
  }).catch(function (err) {
    loading.remove();
    appendMsg("ai", "⚠️ " + escapeHtml(err.message || "请求失败，请稍后重试。"));
  }).then(function () {
    chatBusy = false;
    document.getElementById("chatSendBtn").disabled = false;
  });
}

// ---------------- 风险检测 ----------------
function riskClass(level) {
  if (!level) { return "r-unknown"; }
  if (level.indexOf("高") > -1) { return "r-high"; }
  if (level.indexOf("中") > -1) { return "r-mid"; }
  if (level.indexOf("低") > -1) { return "r-low"; }
  if (level.indexOf("未见") > -1 || level.indexOf("正常") > -1) { return "r-none"; }
  return "r-unknown";
}

function initDetect() {
  var exWrap = document.getElementById("detectExamples");
  DETECT_EXAMPLES.forEach(function (ex) {
    var b = document.createElement("button");
    b.className = "example-btn";
    b.textContent = ex.label;
    b.addEventListener("click", function () {
      document.getElementById("detectInput").value = ex.text;
      showToast("示例已填入，点击「开始检测」");
    });
    exWrap.appendChild(b);
  });

  document.getElementById("detectBtn").addEventListener("click", runDetect);
  document.getElementById("detectClearBtn").addEventListener("click", function () {
    document.getElementById("detectInput").value = "";
    document.getElementById("detectResult").innerHTML = "";
  });
}

function runDetect() {
  var input = document.getElementById("detectInput");
  var text = input.value.trim();
  var resultBox = document.getElementById("detectResult");
  if (!text) { showToast("请先粘贴要检测的内容"); return; }

  var btn = document.getElementById("detectBtn");
  btn.disabled = true;
  resultBox.innerHTML =
    '<div class="detect-loading"><span class="typing-dot"></span>' +
    '<span class="typing-dot"></span><span class="typing-dot"></span>' +
    "AI 正在结合反诈知识库研判，请稍候……</div>";

  fetchJSON(API_BASE + "/api/detect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text })
  }).then(function (data) {
    renderDetectResult(data);
  }).catch(function (err) {
    resultBox.innerHTML = "";
    showToast("检测失败：" + (err.message || "未知错误"));
  }).then(function () { btn.disabled = false; });
}

function renderDetectResult(data) {
  var level = data.risk_level || "无法判定";
  var box = document.getElementById("detectResult");

  var points = (data.suspicious_points || []).map(function (p) {
    return "<li>" + escapeHtml(p) + "</li>";
  }).join("");
  var advice = (data.advice || []).map(function (a) {
    return "<li>" + escapeHtml(a) + "</li>";
  }).join("");
  var sources = (data.sources || []).map(function (s) {
    return "<li>《" + escapeHtml(s.title) + "》（" + escapeHtml(s.type) + "）</li>";
  }).join("");

  var html =
    '<div class="result-card">' +
    '<div class="result-head">' +
    '<div class="risk-badge ' + riskClass(level) + '">' + escapeHtml(level) + "</div>" +
    '<div class="result-head-info">' +
    '<div class="result-fraud-type">🏷️ ' + escapeHtml(data.fraud_type || "未识别类型") + "</div>" +
    '<div class="result-summary">' + escapeHtml(data.summary || "") + "</div>" +
    "</div></div>" +
    '<div class="result-body">';

  if (points) {
    html += '<div class="result-block block-points"><h4>⚠️ 可疑点分析</h4><ul>' + points + "</ul></div>";
  }
  if (advice) {
    html += '<div class="result-block block-advice"><h4>✅ 防范建议</h4><ul>' + advice + "</ul></div>";
  }
  if (sources) {
    html += '<div class="result-block block-sources"><h4>📎 参考知识来源</h4><ul>' + sources + "</ul></div>";
  }
  html += '<div class="result-block"><p style="font-size:12px;color:var(--ink-mute)">以上结果由 AI 结合知识库生成，仅供参考。如确遇诈骗请拨打 <b>96110</b> / <b>110</b>。</p></div>';
  html += "</div></div>";

  box.innerHTML = html;
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ---------------- 知识库 ----------------
function makeAccordion(title, bodyHtml, open) {
  var acc = document.createElement("div");
  acc.className = "accordion" + (open ? " open" : "");
  acc.innerHTML =
    '<button class="acc-head" type="button"><span>' + escapeHtml(title) +
    '</span><span class="acc-arrow">▶</span></button>' +
    '<div class="acc-body">' + bodyHtml + "</div>";
  acc.querySelector(".acc-head").addEventListener("click", function () {
    acc.classList.toggle("open");
  });
  return acc;
}

function listHtml(items) {
  return "<ul>" + items.map(function (x) {
    return "<li>" + escapeHtml(x) + "</li>";
  }).join("") + "</ul>";
}

function loadKnowledge() {
  if (kbLoaded) { return; }
  kbLoaded = true;
  fetchJSON(API_BASE + "/api/knowledge").then(function (data) {
    renderKnowledge(data);
  }).catch(function () {
    kbLoaded = false; // 允许重试
    showToast("知识库加载失败，请稍后重试");
  });
}

function renderKnowledge(data) {
  var types = data.types || [];
  var topics = data.topics || [];
  var faqs = data.faqs || [];

  // 统计条
  var caseCount = types.reduce(function (n, t) {
    return n + ((t.cases || []).length);
  }, 0);
  document.getElementById("kbStats").innerHTML =
    '<div class="kb-stat"><b>' + types.length + "</b><span>诈骗类型</span></div>" +
    '<div class="kb-stat"><b>' + caseCount + "</b><span>典型案例</span></div>" +
    '<div class="kb-stat"><b>' + topics.length + "</b><span>反诈常识</span></div>" +
    '<div class="kb-stat"><b>' + faqs.length + "</b><span>常见问答</span></div>";

  // 通用常识（手风琴）
  var topicWrap = document.getElementById("kbTopics");
  topics.forEach(function (t) {
    topicWrap.appendChild(makeAccordion("🧭 " + t.title, "<p>" + escapeHtml(t.text) + "</p>"));
  });

  // 诈骗类型卡片（点击展开）
  var typeWrap = document.getElementById("kbTypes");
  types.forEach(function (t) {
    var icon = TYPE_ICONS[t.type] || "⚠️";
    var cases = (t.cases || []).map(function (c) {
      return '<div class="case-box"><b>📌 ' + escapeHtml(c.title) + "</b>" +
        escapeHtml(c.text) + "</div>";
    }).join("");
    var detail =
      "<p>" + escapeHtml(t.profile) + "</p>" +
      (t.victims ? '<span class="acc-label">🎯 易受骗人群</span><p>' + escapeHtml(t.victims) + "</p>" : "") +
      '<span class="acc-label">🎭 常见话术特征</span>' + listHtml(t.tactics || []) +
      '<span class="acc-label">🛡️ 防骗要点</span>' + listHtml(t.tips || []) +
      (cases ? '<span class="acc-label">📖 典型案例</span>' + cases : "");

    var card = document.createElement("div");
    card.className = "kb-type-card";
    card.innerHTML =
      '<div class="t-icon">' + icon + "</div>" +
      "<h3>" + escapeHtml(t.type) + "</h3>" +
      '<span class="t-risk">' + escapeHtml(t.risk_level || "高发") + "</span>" +
      '<div class="t-brief">' + escapeHtml((t.profile || "").split("。")[0] + "。") + "</div>" +
      '<div class="t-expand">查看话术特征与案例 ▾</div>' +
      '<div class="t-detail">' + detail + "</div>";
    card.addEventListener("click", function () {
      card.classList.toggle("expanded");
      var exp = card.querySelector(".t-expand");
      if (exp) {
        exp.textContent = card.classList.contains("expanded")
          ? "收起 ▴" : "查看话术特征与案例 ▾";
      }
    });
    typeWrap.appendChild(card);
  });

  // FAQ（手风琴）
  var faqWrap = document.getElementById("kbFaqs");
  faqs.forEach(function (f) {
    faqWrap.appendChild(makeAccordion("❓ " + f.q, "<p>" + escapeHtml(f.a) + "</p>"));
  });
}

// ---------------- 服务状态 ----------------
function checkHealth() {
  fetchJSON(API_BASE + "/api/health").then(function (h) {
    if (!h.api_key_configured) {
      appendMsg("ai", mdLite(
        "⚠️ **提示：服务端尚未配置 `ZHIPU_API_KEY` 环境变量**，AI 问答与风险检测暂不可用。\n\n" +
        "部署管理员请前往 Vercel 项目 → Settings → Environment Variables 添加后重新部署。"));
    }
  }).catch(function () {
    /* 静默失败：可能为本地直接打开静态页（无后端） */
  });
}

// ---------------- 初始化 ----------------
document.addEventListener("DOMContentLoaded", function () {
  initTabs();
  initChat();
  initDetect();
  checkHealth();
});


