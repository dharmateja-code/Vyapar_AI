/* VyaparAI — Frontend Application Logic (Zero external dependencies) */

const state = {
  lang: "auto",
  period: "daily",
  dashboard: null,
  products: [],
  orders: [],
  invoices: [],
  settings: null,
  currency: "₹",
  recognition: null,
  isRecording: false,
  ttsEnabled: true,
  lastInputWasVoice: false,
  voiceFinalTranscript: "",
  voiceInterimTranscript: "",
  voiceTurnFinal: "",
  voiceSilenceTimer: null,
  voiceTickInterval: null,
  voiceRestartTimer: null,
  voiceNoSpeechCount: 0,
  voiceCancelled: false,
  voiceSilenceMs: 2800,
  voiceLang: "te",
  unpaidDateFilter: "all", // "all" or "YYYY-MM-DD"
  todayDate: "",
  calcExpr: "",
  calcMemory: 0,
  calcHistory: [],
};

const TAB_META = {
  chat: ["AI Assistant", "Chat in తెలుగు, हिन्दी, or English to manage orders, billing, inventory & sales"],
  analytics: ["Sales Analytics", "Day-wise income, weekly/monthly turnover & Power BI-ready CSV export"],
  inventory: ["Inventory Management", "Track multilingual product stock, pricing, GST rates, and low-stock alerts"],
  orders: ["Order Management", "Add, update, track customer orders, unpaid dues, and instant GST bills"],
  invoices: ["GST Invoices", "View, download, and print generated customer invoices"],
  calculator: ["Personal Calculator", "Private calculator with GST shortcuts, memory, and saved history"],
  settings: ["Plans & Settings", "Shop profile, system backend status, and MSME SaaS subscription plans"],
};

const CHART_COLORS = ["#0f766e", "#3b5bdb", "#d97706", "#0891b2", "#7c3aed", "#e11d48", "#65a30d", "#64748b"];

function $(id) { return document.getElementById(id); }

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function money(val) {
  const num = Number(val || 0);
  const formatted = num.toLocaleString("en-IN", { minimumFractionDigits: num % 1 ? 2 : 0, maximumFractionDigits: 2 });
  return `${state.currency}${formatted}`;
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

function toast(msg, type = "info") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  $("toastWrap").appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

async function api(path, options = {}) {
  const opts = { headers: { "Content-Type": "application/json" }, ...options };
  const res = await fetch(path, opts);
  if (!res.ok) {
    let errText = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body.detail) errText = body.detail;
    } catch {}
    throw new Error(errText);
  }
  return res.json();
}

function langLabel(code) {
  return code === "te" ? "తెలుగు" : code === "hi" ? "हिन्दी" : "EN";
}

function statusPill(status) {
  const map = {
    completed: "pill-success",
    paid: "pill-success",
    confirmed: "pill-info",
    pending: "pill-warn",
    unpaid: "pill-warn",
    cancelled: "pill-danger",
  };
  return `<span class="pill ${map[status] || "pill-neutral"}">${escapeHtml(status)}</span>`;
}

/* -------------------- NAVIGATION -------------------- */

function switchTab(tab, lowOnly = false) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  const [title, sub] = TAB_META[tab] || TAB_META.chat;
  $("pageTitle").textContent = title;
  $("pageSubtitle").textContent = sub;
  $("sidebar").classList.remove("open");

  if (tab === "analytics") {
    loadDashboard().then(() => {
      requestAnimationFrame(drawCharts);
      renderDailyIncomeTable();
    });
  } else if (tab === "inventory") {
    if (lowOnly) $("invLowOnly").checked = true;
    loadProducts();
  } else if (tab === "orders") {
    loadOrders();
  } else if (tab === "invoices") {
    loadInvoices();
  } else if (tab === "calculator") {
    renderCalcScreen();
    renderCalcHistory();
  } else if (tab === "settings") {
    loadSettings();
  }
}

/* -------------------- CHATBOT -------------------- */

async function loadChatHistory() {
  const messages = await api("/api/chat/history");
  const container = $("chatMessages");
  container.innerHTML = "";
  if (!messages.length) {
    renderMessage({
      role: "assistant",
      language: "en",
      content: "Welcome to VyaparAI! Ask in Telugu (తెలుగు), Hindi (हिन्दी), or English.",
      action_type: "welcome",
      action_payload: {
        suggestions: [
          { lang: "te", text: "ఈ రోజు ఎంత అమ్మకాలు జరిగాయి?" },
          { lang: "hi", text: "आज कितनी बिक्री हुई?" },
          { lang: "en", text: "Show low stock items" },
        ],
      },
    });
    return;
  }
  messages.forEach(renderMessage);
  scrollChatBottom();
}

function scrollChatBottom() {
  const el = $("chatMessages");
  el.scrollTop = el.scrollHeight;
}

function buildActionCard(type, payload) {
  if (!type || !payload) return "";

  if (type === "welcome" && payload.suggestions) {
    const btns = payload.suggestions
      .map((s) => `<button type="button" class="suggestion-btn" onclick="sendPromptText('${escapeHtml(s.text)}','${escapeHtml(s.lang)}')">${escapeHtml(s.text)}</button>`)
      .join("");
    return `<div class="suggestion-grid">${btns}</div>`;
  }

  if (type === "sales_summary") {
    return `
      <div class="action-card">
        <div class="action-card-title"><span>${escapeHtml(payload.period_label)} Summary</span><span class="pill pill-info">${payload.order_count} orders</span></div>
        <div class="action-kpi-row">
          <div class="action-kpi"><span>Revenue</span><strong>${money(payload.revenue)}</strong></div>
          <div class="action-kpi"><span>Avg Order</span><strong>${money(payload.avg_order_value)}</strong></div>
          <div class="action-kpi"><span>GST Tax</span><strong>${money(payload.tax_collected)}</strong></div>
        </div>
        <div class="action-card-footer">
          <button type="button" class="btn btn-outline btn-sm" onclick="switchTab('analytics')">Open Charts</button>
        </div>
      </div>`;
  }

  if (type === "low_stock" && payload.items && payload.items.length) {
    const rows = payload.items
      .slice(0, 6)
      .map(
        (p) => `
      <div class="action-list-item">
        <div>
          <strong>${escapeHtml(p.name_en)}</strong>
          <div class="prod-sub">${escapeHtml(p.name_te)} · ${escapeHtml(p.name_hi)}</div>
        </div>
        <div class="action-group">
          <span class="pill pill-warn">${p.stock_qty} ${escapeHtml(p.unit)} left</span>
          <button type="button" class="btn btn-outline btn-sm" onclick="quickRestock(${p.id}, 15)">+15</button>
        </div>
      </div>`
      )
      .join("");
    return `<div class="action-card"><div class="action-card-title"><span>Low Stock Alert</span><span>${payload.items.length} items</span></div>${rows}</div>`;
  }

  if (type === "product_info") {
    return `
      <div class="action-card">
        <div class="action-card-title"><span>${escapeHtml(payload.sku)}</span>${payload.is_low_stock ? '<span class="pill pill-warn">Low Stock</span>' : '<span class="pill pill-success">In Stock</span>'}</div>
        <div style="font-weight:700;font-size:14.5px;margin-bottom:2px;">${escapeHtml(payload.name_en)}</div>
        <div class="prod-sub" style="margin-bottom:10px;">${escapeHtml(payload.name_te)} · ${escapeHtml(payload.name_hi)}</div>
        <div class="action-kpi-row">
          <div class="action-kpi"><span>Price</span><strong>${money(payload.price)}/${escapeHtml(payload.unit)}</strong></div>
          <div class="action-kpi"><span>Stock</span><strong>${payload.stock_qty} ${escapeHtml(payload.unit)}</strong></div>
          <div class="action-kpi"><span>GST</span><strong>${payload.gst_rate}%</strong></div>
        </div>
        <div class="action-card-footer">
          <button type="button" class="btn btn-outline btn-sm" onclick="quickRestock(${payload.id}, 10)">+10 Restock</button>
        </div>
      </div>`;
  }

  if (type === "order_created") {
    const items = (payload.items || [])
      .map((i) => `<div class="action-list-item"><span>${i.quantity} ${escapeHtml(i.unit)} × ${escapeHtml(i.product_name)}</span><strong>${money(i.line_total)}</strong></div>`)
      .join("");
    const invBtn = payload.invoice_id
      ? `<a class="btn btn-primary btn-sm" href="/api/invoices/${payload.invoice_id}/print" target="_blank">Print GST Invoice (${escapeHtml(payload.invoice_number)})</a>`
      : "";
    return `
      <div class="action-card">
        <div class="action-card-title"><span>${escapeHtml(payload.order_number)} · ${escapeHtml(payload.customer_name)}</span><div class="action-group">${statusPill(payload.status)}${statusPill(payload.payment_status)}</div></div>
        ${items}
        <div class="action-list-item" style="font-weight:800;color:var(--teal);border-top:1px solid var(--border);margin-top:4px;padding-top:8px;">
          <span>Total (incl. GST)</span><span>${money(payload.total_amount)}</span>
        </div>
        <div class="action-card-footer">${invBtn}<button type="button" class="btn btn-outline btn-sm" onclick="switchTab('orders')">View Orders</button></div>
      </div>`;
  }

  if (type === "invoice") {
    return `
      <div class="action-card">
        <div class="action-card-title"><span>${escapeHtml(payload.invoice_number)}</span><span class="pill pill-success">Ready</span></div>
        <div class="action-list-item"><span>Customer</span><strong>${escapeHtml(payload.customer_name)}</strong></div>
        <div class="action-list-item"><span>Total Payable</span><strong style="color:var(--teal);">${money(payload.total_amount)}</strong></div>
        <div class="action-card-footer">
          <a class="btn btn-primary btn-sm" href="/api/invoices/${payload.id}/print" target="_blank">Open / Print Invoice</a>
        </div>
      </div>`;
  }

  if (type === "order_list" && payload.orders) {
    const rows = payload.orders
      .map((o) => `<div class="action-list-item"><span><strong>${escapeHtml(o.order_number)}</strong> · ${escapeHtml(o.customer_name)}</span><div class="action-group">${statusPill(o.status)}<strong>${money(o.total_amount)}</strong></div></div>`)
      .join("");
    return `<div class="action-card"><div class="action-card-title"><span>Recent Orders</span><button type="button" class="link-btn" onclick="switchTab('orders')">All →</button></div>${rows}</div>`;
  }

  if (type === "top_products" && payload.items) {
    const rows = payload.items
      .map((p, idx) => `<div class="action-list-item"><span>${idx + 1}. <strong>${escapeHtml(p.name)}</strong> (${p.qty} sold)</span><strong>${money(p.revenue)}</strong></div>`)
      .join("");
    return `<div class="action-card"><div class="action-card-title"><span>Top Selling Products</span></div>${rows}</div>`;
  }

  if (type === "product_list" && payload.items) {
    const rows = payload.items
      .slice(0, 8)
      .map((p) => `<div class="action-list-item"><span><strong>${escapeHtml(p.name_en)}</strong> <span class="prod-sub">${escapeHtml(p.name_te)}</span></span><span>${money(p.price)}/${escapeHtml(p.unit)} · ${p.stock_qty}</span></div>`)
      .join("");
    return `<div class="action-card"><div class="action-card-title"><span>Catalog (${payload.total})</span><button type="button" class="link-btn" onclick="switchTab('inventory')">Full list →</button></div>${rows}</div>`;
  }

  return "";
}

function renderMessage(msg) {
  const row = document.createElement("div");
  row.className = `msg-row ${msg.role}`;
  const tag = msg.role === "assistant" ? `VyaparAI · ${langLabel(msg.language)}` : `You · ${langLabel(msg.language)}`;
  const cardHtml = msg.role === "assistant" ? buildActionCard(msg.action_type, msg.action_payload) : "";
  row.innerHTML = `
    <div class="msg-meta">${escapeHtml(tag)}</div>
    <div class="msg-bubble">${escapeHtml(msg.content)}</div>
    ${cardHtml}
  `;
  $("chatMessages").appendChild(row);
}

function appendTypingIndicator() {
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.id = "typingIndicator";
  row.innerHTML = `<div class="typing-bubble"><span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span></div>`;
  $("chatMessages").appendChild(row);
  scrollChatBottom();
}

async function sendChatMessage(text, overrideLang = null, fromVoice = false) {
  const clean = text.trim();
  if (!clean) return;
  const lang = overrideLang || state.lang;
  state.lastInputWasVoice = fromVoice;

  renderMessage({ role: "user", language: lang === "auto" ? detectClientLang(clean) : lang, content: clean });
  $("chatInput").value = "";
  scrollChatBottom();
  appendTypingIndicator();

  try {
    const resp = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message: clean, language: lang }),
    });
    const typing = $("typingIndicator");
    if (typing) typing.remove();
    renderMessage(resp);
    scrollChatBottom();
    if (state.ttsEnabled && state.lastInputWasVoice) {
      speakReply(resp.content, resp.language);
    }
    // Refresh live metrics, unpaid box, orders, and inventory after chat commands
    await loadDashboard();
    if (["order_created", "product_info", "low_stock"].includes(resp.action_type)) {
      loadProducts();
      if ($("tab-orders").classList.contains("active")) loadOrders();
    }
  } catch (err) {
    const typing = $("typingIndicator");
    if (typing) typing.remove();
    toast(err.message, "error");
  }
}

function sendPromptText(text, lang) {
  sendChatMessage(text, lang, false);
}

function detectClientLang(text) {
  if (/[\u0C00-\u0C7F]/.test(text)) return "te";
  if (/[\u0900-\u097F]/.test(text)) return "hi";
  return "en";
}

function speakReply(text, langCode) {
  if (!("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    const cleaned = String(text || "").replace(/[•⚠️]/g, " ").replace(/\n+/g, ". ").trim();
    if (!cleaned) return;
    const utter = new SpeechSynthesisUtterance(cleaned);
    utter.lang = langCode === "te" ? "te-IN" : langCode === "hi" ? "hi-IN" : "en-IN";
    utter.rate = 0.98;
    const voices = window.speechSynthesis.getVoices() || [];
    const match = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(utter.lang.slice(0, 2).toLowerCase()));
    if (match) utter.voice = match;
    window.speechSynthesis.speak(utter);
  } catch {}
}

function clearVoiceTimers() {
  if (state.voiceSilenceTimer) {
    clearTimeout(state.voiceSilenceTimer);
    state.voiceSilenceTimer = null;
  }
  if (state.voiceTickInterval) {
    clearInterval(state.voiceTickInterval);
    state.voiceTickInterval = null;
  }
  if (state.voiceRestartTimer) {
    clearTimeout(state.voiceRestartTimer);
    state.voiceRestartTimer = null;
  }
}

function getCombinedVoiceText() {
  return [state.voiceFinalTranscript, state.voiceTurnFinal, state.voiceInterimTranscript]
    .map((s) => (s || "").trim())
    .filter(Boolean)
    .join(" ")
    .trim();
}

function updateVoicePreview() {
  const combined = getCombinedVoiceText();
  $("chatInput").value = combined;
  const preview = $("voiceTranscriptPreview");
  if (preview) {
    preview.textContent = combined || "Listening... start speaking now";
  }
}

function syncVoiceLangChips() {
  const active = state.lang === "auto" ? state.voiceLang : state.lang;
  document.querySelectorAll(".voice-lang-chip").forEach((c) => {
    c.classList.toggle("active", c.dataset.vlang === active);
  });
}

function resetVoiceSilenceCountdown() {
  if (state.voiceSilenceTimer) {
    clearTimeout(state.voiceSilenceTimer);
    state.voiceSilenceTimer = null;
  }
  if (state.voiceTickInterval) {
    clearInterval(state.voiceTickInterval);
    state.voiceTickInterval = null;
  }
  const fullText = getCombinedVoiceText();
  const fill = $("voiceTimerFill");
  const statusText = $("voiceStatusText");
  if (!fullText) {
    if (fill) fill.style.width = "0%";
    return;
  }

  const start = Date.now();
  const total = state.voiceSilenceMs;
  if (fill) fill.style.width = "0%";

  state.voiceTickInterval = setInterval(() => {
    const elapsed = Date.now() - start;
    const pct = Math.min(100, Math.round((elapsed / total) * 100));
    const leftSec = Math.max(0.1, (total - elapsed) / 1000).toFixed(1);
    if (fill) fill.style.width = `${pct}%`;
    if (statusText) statusText.textContent = `Sending in ${leftSec}s... keep talking or tap Send Now`;
  }, 100);

  state.voiceSilenceTimer = setTimeout(() => {
    finishVoiceSession(true);
  }, total);
}

function finishVoiceSession(shouldSend) {
  const textToSend = getCombinedVoiceText();
  state.voiceCancelled = !shouldSend;
  state.isRecording = false;
  clearVoiceTimers();

  if (state.recognition) {
    try {
      state.recognition.onend = null;
      state.recognition.onerror = null;
      state.recognition.abort();
    } catch {}
    state.recognition = null;
  }

  $("voiceStatusBar").classList.add("hidden");
  $("voiceBtn").classList.remove("recording");
  $("voiceTimerFill").style.width = "0%";

  const usedLang = state.lang === "auto" ? state.voiceLang : state.lang;
  state.voiceFinalTranscript = "";
  state.voiceTurnFinal = "";
  state.voiceInterimTranscript = "";

  if (shouldSend && textToSend) {
    sendChatMessage(textToSend, usedLang, true);
  } else if (!shouldSend) {
    $("chatInput").value = "";
  }
}

function toggleTts() {
  state.ttsEnabled = !state.ttsEnabled;
  $("ttsToggleBtn").classList.toggle("active-toggle", state.ttsEnabled);
  if (!state.ttsEnabled && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  toast(state.ttsEnabled ? "Voice reply ON" : "Voice reply OFF", "info");
}

function startRecognitionTurn() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition || !state.isRecording) return;

  const activeLang = state.lang === "auto" ? state.voiceLang : state.lang;
  const speechLang = activeLang === "te" ? "te-IN" : activeLang === "hi" ? "hi-IN" : "en-IN";
  const langName = activeLang === "te" ? "తెలుగు" : activeLang === "hi" ? "हिन्दी" : "English";

  const recognition = new SpeechRecognition();
  recognition.lang = speechLang;
  // continuous=false + auto-restart is far more reliable for te-IN / hi-IN in Chrome & Edge!
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;

  state.voiceTurnFinal = "";
  state.voiceInterimTranscript = "";

  recognition.onstart = () => {
    $("voiceBtn").classList.add("recording");
    $("voiceStatusBar").classList.remove("hidden");
    syncVoiceLangChips();
    if (!getCombinedVoiceText()) {
      $("voiceStatusText").textContent = `Listening in ${langName} (${speechLang})... speak now`;
      $("voiceTranscriptPreview").textContent = "Listening... speak clearly into your microphone";
    }
  };

  recognition.onresult = (e) => {
    if (state.voiceCancelled || !state.isRecording) return;
    let turnFinal = "";
    let turnInterim = "";
    for (let i = 0; i < e.results.length; i++) {
      const piece = e.results[i][0]?.transcript || "";
      if (e.results[i].isFinal) {
        turnFinal += piece + " ";
      } else {
        turnInterim += piece;
      }
    }
    state.voiceTurnFinal = turnFinal.trim();
    state.voiceInterimTranscript = turnInterim.trim();
    state.voiceNoSpeechCount = 0;
    updateVoicePreview();
    resetVoiceSilenceCountdown();
  };

  recognition.onerror = (e) => {
    if (state.voiceCancelled) return;
    const statusText = $("voiceStatusText");
    if (e.error === "no-speech") {
      state.voiceNoSpeechCount += 1;
      if (statusText && !getCombinedVoiceText()) {
        statusText.textContent = "No speech heard yet — check microphone or speak closer";
      }
      return;
    }
    if (e.error === "aborted") return;

    const friendly = {
      "not-allowed": "Microphone permission blocked. Click the lock/site icon in the browser address bar and Allow Microphone.",
      "service-not-allowed": "Speech service blocked by browser settings.",
      "audio-capture": "No microphone detected. Please connect or enable a microphone.",
      network: "Speech recognition requires an internet connection in Chrome/Edge.",
      "language-not-supported": `Language ${speechLang} is not supported by this browser.`,
    };
    const msg = friendly[e.error] || `Voice error: ${e.error}`;
    toast(msg, "error");
    finishVoiceSession(false);
  };

  recognition.onend = () => {
    if (state.voiceCancelled || !state.isRecording) return;

    // Commit this turn's final words so the next turn appends cleanly
    const committed = [state.voiceFinalTranscript, state.voiceTurnFinal]
      .map((s) => (s || "").trim())
      .filter(Boolean)
      .join(" ");
    state.voiceFinalTranscript = committed;
    state.voiceTurnFinal = "";
    state.voiceInterimTranscript = "";
    updateVoicePreview();

    // Stop retrying after 5 consecutive silent timeouts with zero words
    if (!state.voiceFinalTranscript && state.voiceNoSpeechCount >= 5) {
      toast("Couldn't hear any speech. Check your microphone and try again.", "error");
      finishVoiceSession(false);
      return;
    }

    // Keep listening smoothly until the 2.8s silence timer sends or user taps Send/Cancel
    state.voiceRestartTimer = setTimeout(() => {
      if (state.isRecording && !state.voiceCancelled) {
        try {
          startRecognitionTurn();
        } catch {
          finishVoiceSession(Boolean(state.voiceFinalTranscript));
        }
      }
    }, 120);
  };

  state.recognition = recognition;
  try {
    recognition.start();
  } catch (err) {
    toast(`Could not start microphone: ${err.message}`, "error");
    finishVoiceSession(false);
  }
}

function toggleVoiceInput() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    toast("Voice input requires Google Chrome or Microsoft Edge.", "error");
    return;
  }
  if (state.isRecording) {
    finishVoiceSession(true);
    return;
  }

  if ("speechSynthesis" in window) window.speechSynthesis.cancel();

  // Default to Telugu when on Auto if user hasn't picked a mic language yet
  if (state.lang === "auto" && !state.voiceLang) state.voiceLang = "te";

  state.voiceFinalTranscript = "";
  state.voiceTurnFinal = "";
  state.voiceInterimTranscript = "";
  state.voiceNoSpeechCount = 0;
  state.voiceCancelled = false;
  state.isRecording = true;

  startRecognitionTurn();
}

function switchVoiceLanguage(langCode) {
  state.voiceLang = langCode;
  state.lang = langCode;
  document.querySelectorAll(".lang-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.lang === langCode);
  });
  syncVoiceLangChips();
  if (state.isRecording) {
    clearVoiceTimers();
    if (state.recognition) {
      try {
        state.recognition.onend = null;
        state.recognition.onerror = null;
        state.recognition.abort();
      } catch {}
    }
    state.voiceNoSpeechCount = 0;
    state.voiceRestartTimer = setTimeout(() => startRecognitionTurn(), 150);
  }
}

/* -------------------- DASHBOARD & CHARTS -------------------- */

async function loadDashboard() {
  const data = await api("/api/dashboard");
  state.dashboard = data;
  const k = data.kpis;

  // Sidebar low stock & unpaid badges
  const badge = $("lowStockBadge");
  badge.textContent = k.low_stock_count;
  badge.classList.toggle("hidden", k.low_stock_count === 0);

  const unpaidBadge = $("unpaidNavBadge");
  const totalUnpaidCnt = k.total_unpaid_count || 0;
  unpaidBadge.textContent = totalUnpaidCnt;
  unpaidBadge.classList.toggle("hidden", totalUnpaidCnt === 0);

  state.todayDate = data.unpaid_report?.today_date || new Date().toISOString().slice(0, 10);

  // Pulse panel (chat tab)
  $("pulseTodaySales").textContent = money(k.today_sales);
  $("pulseTodayOrders").textContent = `${k.today_orders} order(s) today`;
  $("pulseMonthSales").textContent = money(k.month_sales);
  $("pulseMonthOrders").textContent = `${k.month_orders} orders`;
  $("pulseTotalUnpaid").textContent = money(k.total_unpaid_amount || 0);
  $("pulseTodayUnpaidSub").textContent = `Today: ${money(k.today_unpaid_amount || 0)} (${k.today_unpaid_count || 0})`;
  $("pulseLowStock").textContent = k.low_stock_count;
  $("pulseInvoicesSub").textContent = `${k.invoice_count} invoices · ${k.chat_orders} chat`;

  renderPulseUnpaid(data.unpaid_report);

  const lowList = $("pulseLowStockList");
  if (!data.low_stock.length) {
    lowList.innerHTML = `<div class="muted-sm">All stock levels are healthy.</div>`;
  } else {
    lowList.innerHTML = data.low_stock
      .slice(0, 4)
      .map(
        (p) => `
      <div class="mini-item">
        <div><strong>${escapeHtml(p.name_en)}</strong><span>${p.stock_qty} ${escapeHtml(p.unit)} left (min ${p.low_stock_threshold})</span></div>
        <button class="btn btn-outline btn-sm" onclick="quickRestock(${p.id}, 15)">+15</button>
      </div>`
      )
      .join("");
  }

  // Analytics KPIs
  $("kpiTodaySales").textContent = money(k.today_sales);
  $("kpiTodayOrders").textContent = `${k.today_orders} orders today`;
  $("kpiWeekSales").textContent = money(k.week_sales);
  $("kpiMonthSales").textContent = money(k.month_sales);
  $("kpiMonthOrders").textContent = `${k.month_orders} orders in 30d`;
  $("kpiTotalUnpaid").textContent = money(k.total_unpaid_amount || 0);
  $("kpiUnpaidCountSub").textContent = `${k.total_unpaid_count || 0} unpaid · Today: ${money(k.today_unpaid_amount || 0)}`;
  $("kpiLowStock").textContent = k.low_stock_count;
  $("kpiTotalProducts").textContent = `of ${k.total_products} active items`;

  renderDailyIncomeTable();

  // Top products bars
  const top = data.charts.top_products || [];
  const maxRev = Math.max(...top.map((x) => x.revenue), 1);
  $("topProductsList").innerHTML = top
    .map(
      (p) => `
    <div>
      <div class="bar-row-top"><strong>${escapeHtml(p.name)}</strong><span>${money(p.revenue)} · ${p.qty} units</span></div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.round((p.revenue / maxRev) * 100)}%"></div></div>
    </div>`
    )
    .join("");

  // Recent orders in analytics tab
  $("analyticsOrdersBody").innerHTML = (data.recent_orders || [])
    .map(
      (o) => `
    <tr>
      <td><strong>${escapeHtml(o.order_number)}</strong></td>
      <td>${escapeHtml(o.customer_name)}</td>
      <td>${o.items.length} item(s)</td>
      <td><span class="pill ${o.source === "chat" ? "pill-info" : "pill-neutral"}">${o.source === "chat" ? "AI Chat" : "Dashboard"}</span></td>
      <td>${statusPill(o.status)}</td>
      <td>${statusPill(o.payment_status)}</td>
      <td class="right"><strong>${money(o.total_amount)}</strong></td>
    </tr>`
    )
    .join("");

  if ($("tab-analytics").classList.contains("active")) {
    requestAnimationFrame(drawCharts);
  }
}

function drawCharts() {
  if (!state.dashboard) return;
  drawRevenueBarChart();
  drawCategoryDonut();
}

function drawRevenueBarChart() {
  const canvas = $("revenueChart");
  if (!canvas) return;
  const wrap = canvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  if (!width || !height) return;

  const dpr = window.devicePixelRatio || 1;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, width, height);

  const series = state.dashboard.charts[state.period] || [];
  const titles = {
    daily: "Daily Sales Revenue (Last 14 Days)",
    weekly: "Weekly Sales Revenue (Last 4 Weeks)",
    monthly: "Monthly Sales Revenue",
  };
  $("revenueChartTitle").textContent = titles[state.period];

  if (!series.length) {
    ctx.fillStyle = "#64748b";
    ctx.font = "14px sans-serif";
    ctx.fillText("No sales data yet", 24, 40);
    return;
  }

  const pad = { top: 24, right: 18, bottom: 40, left: 64 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const maxVal = Math.max(...series.map((d) => d.revenue), 100) * 1.15;

  // Grid lines
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.font = "11px Segoe UI, sans-serif";
  ctx.fillStyle = "#64748b";
  ctx.textAlign = "right";
  const ticks = 4;
  for (let i = 0; i <= ticks; i++) {
    const val = (maxVal / ticks) * i;
    const y = pad.top + plotH - (val / maxVal) * plotH;
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(width - pad.right, y);
    ctx.stroke();
    ctx.fillText(`${state.currency}${Math.round(val).toLocaleString("en-IN")}`, pad.left - 8, y + 4);
  }

  // Bars
  const slotW = plotW / series.length;
  const barW = Math.min(48, Math.max(12, slotW * 0.58));
  ctx.textAlign = "center";

  series.forEach((pt, idx) => {
    const barH = Math.max(2, (pt.revenue / maxVal) * plotH);
    const x = pad.left + idx * slotW + (slotW - barW) / 2;
    const y = pad.top + plotH - barH;

    const grad = ctx.createLinearGradient(0, y, 0, y + barH);
    grad.addColorStop(0, "#0f766e");
    grad.addColorStop(1, "#14b8a6");
    ctx.fillStyle = grad;

    const r = Math.min(6, barW / 2, barH / 2);
    ctx.beginPath();
    ctx.moveTo(x, y + barH);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.lineTo(x + barW - r, y);
    ctx.quadraticCurveTo(x + barW, y, x + barW, y + r);
    ctx.lineTo(x + barW, y + barH);
    ctx.closePath();
    ctx.fill();

    // Label
    ctx.fillStyle = "#475569";
    ctx.font = "10.5px Segoe UI, sans-serif";
    const showLabel = series.length <= 10 || idx % 2 === 0 || idx === series.length - 1;
    if (showLabel) ctx.fillText(pt.label, x + barW / 2, height - 16);

    // Value label for smaller series
    if (series.length <= 8 && pt.revenue > 0) {
      ctx.fillStyle = "#0f172a";
      ctx.font = "bold 11px Segoe UI, sans-serif";
      ctx.fillText(money(pt.revenue), x + barW / 2, y - 6);
    }
  });
}

function drawCategoryDonut() {
  const canvas = $("categoryChart");
  if (!canvas) return;
  const wrap = canvas.parentElement;
  const size = Math.min(wrap.clientWidth, wrap.clientHeight) || 175;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = size * dpr;
  canvas.height = size * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, size, size);

  const cats = (state.dashboard.charts.categories || []).slice(0, 7);
  const total = cats.reduce((s, c) => s + c.revenue, 0) || 1;
  const cx = size / 2;
  const cy = size / 2;
  const radius = size / 2 - 8;
  let angle = -Math.PI / 2;

  cats.forEach((c, idx) => {
    const slice = (c.revenue / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, radius, angle, angle + slice);
    ctx.closePath();
    ctx.fillStyle = CHART_COLORS[idx % CHART_COLORS.length];
    ctx.fill();
    angle += slice;
  });

  // Donut hole
  ctx.beginPath();
  ctx.arc(cx, cy, radius * 0.58, 0, Math.PI * 2);
  ctx.fillStyle = "#ffffff";
  ctx.fill();

  ctx.fillStyle = "#0f172a";
  ctx.textAlign = "center";
  ctx.font = "bold 14px Segoe UI, sans-serif";
  ctx.fillText(money(total), cx, cy + 2);
  ctx.fillStyle = "#64748b";
  ctx.font = "10.5px Segoe UI, sans-serif";
  ctx.fillText("Total Sales", cx, cy + 16);

  $("categoryLegend").innerHTML = cats
    .map(
      (c, idx) => `
    <div class="legend-item">
      <div class="legend-left"><span class="legend-dot" style="background:${CHART_COLORS[idx % CHART_COLORS.length]}"></span><span>${escapeHtml(c.category)}</span></div>
      <strong>${Math.round((c.revenue / total) * 100)}%</strong>
    </div>`
    )
    .join("");
}

/* -------------------- INVENTORY -------------------- */

async function loadProducts() {
  const search = $("invSearch").value.trim();
  const cat = $("invCategory").value;
  const lowOnly = $("invLowOnly").checked;
  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (cat && cat !== "All") params.set("category", cat);
  if (lowOnly) params.set("low_stock_only", "true");

  const products = await api(`/api/products?${params.toString()}`);
  if (!search && cat === "All" && !lowOnly) {
    state.products = products;
    populateCategoryFilter(products);
  }
  const body = $("inventoryBody");
  if (!products.length) {
    body.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:26px;">No matching products found.</td></tr>`;
    return;
  }
  body.innerHTML = products
    .map(
      (p) => `
    <tr>
      <td><code>${escapeHtml(p.sku)}</code></td>
      <td>
        <strong>${escapeHtml(p.name_en)}</strong>
        <div class="prod-sub">${escapeHtml(p.name_te)} · ${escapeHtml(p.name_hi)}</div>
      </td>
      <td>${escapeHtml(p.category)}</td>
      <td class="right"><strong>${money(p.price)}</strong>/${escapeHtml(p.unit)}</td>
      <td class="right">${p.gst_rate}%</td>
      <td class="right"><strong>${p.stock_qty}</strong> ${escapeHtml(p.unit)}</td>
      <td>${p.is_low_stock ? '<span class="pill pill-warn">Low Stock</span>' : '<span class="pill pill-success">In Stock</span>'}</td>
      <td class="right">
        <div class="action-group">
          <button class="btn btn-outline btn-sm" onclick="quickRestock(${p.id}, 10)">+10</button>
          <button class="btn btn-outline btn-sm" onclick="openEditProduct(${p.id})">Edit</button>
          <button class="btn btn-danger-soft btn-sm" onclick="deleteProduct(${p.id})">Delete</button>
        </div>
      </td>
    </tr>`
    )
    .join("");
}

function populateCategoryFilter(products) {
  const select = $("invCategory");
  const current = select.value;
  const cats = ["All", ...new Set(products.map((p) => p.category).sort())];
  select.innerHTML = cats.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  if (cats.includes(current)) select.value = current;
}

async function quickRestock(id, delta) {
  try {
    const p = await api(`/api/products/${id}/stock`, {
      method: "POST",
      body: JSON.stringify({ delta }),
    });
    toast(`Restocked ${p.name_en} (+${delta}). New stock: ${p.stock_qty} ${p.unit}`, "success");
    loadProducts();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
}

function openAddProduct() {
  $("productModalTitle").textContent = "Add Product";
  $("productForm").reset();
  $("prodId").value = "";
  $("prodGst").value = "5";
  $("productModal").classList.remove("hidden");
}

function openEditProduct(id) {
  const p = state.products.find((x) => x.id === id);
  if (!p) return;
  $("productModalTitle").textContent = `Edit ${p.name_en}`;
  $("prodId").value = p.id;
  $("prodNameEn").value = p.name_en;
  $("prodNameTe").value = p.name_te || "";
  $("prodNameHi").value = p.name_hi || "";
  $("prodCategory").value = p.category;
  $("prodUnit").value = p.unit;
  $("prodPrice").value = p.price;
  $("prodCost").value = p.cost_price;
  $("prodStock").value = p.stock_qty;
  $("prodThreshold").value = p.low_stock_threshold;
  $("prodGst").value = String(p.gst_rate);
  $("prodAliases").value = p.aliases || "";
  $("productModal").classList.remove("hidden");
}

async function saveProduct(e) {
  e.preventDefault();
  const id = $("prodId").value;
  const payload = {
    name_en: $("prodNameEn").value.trim(),
    name_te: $("prodNameTe").value.trim(),
    name_hi: $("prodNameHi").value.trim(),
    category: $("prodCategory").value.trim() || "Groceries",
    unit: $("prodUnit").value,
    price: parseFloat($("prodPrice").value),
    cost_price: parseFloat($("prodCost").value || 0),
    stock_qty: parseFloat($("prodStock").value),
    low_stock_threshold: parseFloat($("prodThreshold").value || 10),
    gst_rate: parseFloat($("prodGst").value || 0),
    aliases: $("prodAliases").value.trim(),
  };
  try {
    if (id) {
      await api(`/api/products/${id}`, { method: "PUT", body: JSON.stringify(payload) });
      toast("Product updated!", "success");
    } else {
      await api("/api/products", { method: "POST", body: JSON.stringify(payload) });
      toast("Product added to inventory!", "success");
    }
    closeModal("productModal");
    await loadProducts();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function deleteProduct(id) {
  if (!confirm("Archive this product from active inventory?")) return;
  try {
    await api(`/api/products/${id}`, { method: "DELETE" });
    toast("Product removed.", "info");
    loadProducts();
    loadDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* -------------------- ORDERS -------------------- */

async function loadOrders() {
  const status = $("orderStatusFilter").value;
  const paymentStatus = $("orderPaymentFilter")?.value || "all";
  const dateFilter = $("orderDateFilter")?.value || "";
  const search = $("orderSearch").value.trim();
  const params = new URLSearchParams();
  if (status && status !== "all") params.set("status", status);
  if (paymentStatus && paymentStatus !== "all") params.set("payment_status", paymentStatus);
  if (dateFilter) params.set("date", dateFilter);
  if (search) params.set("search", search);
  const orders = await api(`/api/orders?${params.toString()}`);
  state.orders = orders;

  const body = $("ordersBody");
  if (!orders.length) {
    body.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:26px;">No orders found.</td></tr>`;
    return;
  }
  body.innerHTML = orders
    .map(
      (o) => `
    <tr>
      <td><strong>${escapeHtml(o.order_number)}</strong></td>
      <td>${escapeHtml(o.customer_name)}<div class="prod-sub">${escapeHtml(o.customer_phone || "")}</div></td>
      <td>${formatDate(o.created_at)}</td>
      <td>${o.items.map((i) => `${i.quantity}× ${escapeHtml(i.product_name)}`).slice(0, 2).join(", ")}${o.items.length > 2 ? ` +${o.items.length - 2}` : ""}</td>
      <td>
        <select class="status-select" onchange="updateOrderField(${o.id}, 'status', this.value)">
          ${["pending", "confirmed", "completed", "cancelled"].map((s) => `<option value="${s}" ${o.status === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </td>
      <td>
        <select class="status-select" onchange="updateOrderField(${o.id}, 'payment_status', this.value)">
          ${["paid", "unpaid"].map((s) => `<option value="${s}" ${o.payment_status === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </td>
      <td class="right"><strong>${money(o.total_amount)}</strong></td>
      <td class="right">
        ${
          o.invoice_id
            ? `<a class="btn btn-outline btn-sm" href="/api/invoices/${o.invoice_id}/print" target="_blank">Invoice</a>`
            : `<button class="btn btn-primary btn-sm" onclick="generateInvoice(${o.id})">Generate Bill</button>`
        }
      </td>
    </tr>`
    )
    .join("");
}

async function updateOrderField(orderId, field, value) {
  try {
    await api(`/api/orders/${orderId}`, { method: "PATCH", body: JSON.stringify({ [field]: value }) });
    toast(`Order updated (${field}: ${value})`, "success");
    await Promise.all([loadDashboard(), loadProducts()]);
    if ($("tab-orders").classList.contains("active")) loadOrders();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* -------------------- UNPAID LIST & DAY-WISE INCOME -------------------- */

function formatDateOnly(iso) {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

function renderPulseUnpaid(unpaidReport) {
  if (!unpaidReport) return;
  const filter = state.unpaidDateFilter || "all";
  const allBtn = $("pulseUnpaidAllBtn");
  const todayBtn = $("pulseUnpaidTodayBtn");
  const dateInput = $("pulseUnpaidDate");

  allBtn.classList.toggle("active", filter === "all");
  todayBtn.classList.toggle("active", filter === state.todayDate);
  dateInput.value = filter === "all" ? "" : filter;

  const allOrders = unpaidReport.orders || [];
  const filtered = filter === "all"
    ? allOrders
    : allOrders.filter((o) => (o.created_at || "").slice(0, 10) === filter);

  const filteredSum = filtered.reduce((acc, o) => acc + Number(o.total_amount || 0), 0);
  const label = filter === "all"
    ? `All Days (${filtered.length})`
    : filter === state.todayDate
      ? `Today (${filtered.length})`
      : `${filter} (${filtered.length})`;

  $("pulseUnpaidFilterLabel").textContent = label;
  $("pulseUnpaidFilterTotal").textContent = money(filteredSum);
  $("pulseUnpaidGrandTotal").textContent = money(unpaidReport.total_unpaid_amount || 0);

  const list = $("pulseUnpaidList");
  if (!filtered.length) {
    list.innerHTML = `<div class="muted-sm">${filter === "all" ? "Everyone has paid!" : "No unpaid orders on this date."}</div>`;
    return;
  }

  list.innerHTML = filtered
    .map(
      (o) => `
      <div class="unpaid-item">
        <div>
          <strong>${escapeHtml(o.customer_name)}</strong>
          <span>${escapeHtml(o.order_number)} · ${formatDateOnly(o.created_at)}</span>
        </div>
        <div class="unpaid-item-right">
          <div class="unpaid-amt">${money(o.total_amount)}</div>
          <button type="button" class="btn btn-primary btn-xs" onclick="markOrderPaid(${o.id})">Mark Paid</button>
        </div>
      </div>`
    )
    .join("");
}

async function markOrderPaid(orderId) {
  try {
    await api(`/api/orders/${orderId}`, {
      method: "PATCH",
      body: JSON.stringify({ payment_status: "paid", status: "completed" }),
    });
    toast("Payment marked as Paid!", "success");
    await loadDashboard();
    if ($("tab-orders").classList.contains("active")) loadOrders();
  } catch (err) {
    toast(err.message, "error");
  }
}

function openUnpaidInOrders(dateStr = "") {
  $("orderPaymentFilter").value = "unpaid";
  $("orderDateFilter").value = dateStr || "";
  $("orderStatusFilter").value = "all";
  switchTab("orders");
}

function renderDailyIncomeTable() {
  const body = $("dailyIncomeBody");
  const foot = $("dailyIncomeFoot");
  if (!body || !foot || !state.dashboard?.daily_income) return;

  const allRows = state.dashboard.daily_income.rows || [];
  const rangeVal = $("dailyIncomeRange")?.value || "30";
  const pickedDate = $("dailyIncomeDateFilter")?.value || "";

  let rows = allRows;
  if (pickedDate) {
    rows = allRows.filter((r) => r.date === pickedDate);
  } else if (rangeVal !== "all") {
    const days = parseInt(rangeVal, 10);
    const refDate = new Date((state.todayDate || new Date().toISOString().slice(0, 10)) + "T00:00:00Z");
    const cutoff = new Date(refDate.getTime() - (days - 1) * 86400000).toISOString().slice(0, 10);
    rows = allRows.filter((r) => r.date >= cutoff);
  }

  if (!rows.length) {
    body.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:22px;">No income records found for this filter.</td></tr>`;
    foot.innerHTML = "";
    return;
  }

  body.innerHTML = rows
    .map((r) => {
      const dueBtn = r.unpaid_count > 0
        ? `<button type="button" class="btn btn-danger-soft btn-xs" onclick="openUnpaidInOrders('${escapeHtml(r.date)}')" title="${escapeHtml((r.unpaid_customers || []).join(', '))}">${r.unpaid_count} due →</button>`
        : `<span class="pill pill-success">All paid</span>`;
      const dueNames = r.unpaid_count > 0
        ? `<div class="prod-sub">${escapeHtml((r.unpaid_customers || []).slice(0, 2).join(", "))}${r.unpaid_customers.length > 2 ? ` +${r.unpaid_customers.length - 2}` : ""}</div>`
        : "";
      return `
      <tr>
        <td><strong>${escapeHtml(r.label)}</strong><div class="prod-sub">${escapeHtml(r.weekday)} · ${escapeHtml(r.date)}</div></td>
        <td class="right">${r.orders}</td>
        <td class="right text-teal"><strong>${money(r.paid_income)}</strong></td>
        <td class="right ${r.unpaid_amount > 0 ? "text-red" : ""}"><strong>${money(r.unpaid_amount)}</strong>${dueNames}</td>
        <td class="right">${money(r.tax_collected)}</td>
        <td class="right"><strong>${money(r.total_income)}</strong></td>
        <td class="right">${dueBtn}</td>
      </tr>`;
    })
    .join("");

  const sumOrders = rows.reduce((s, r) => s + r.orders, 0);
  const sumPaid = rows.reduce((s, r) => s + r.paid_income, 0);
  const sumUnpaid = rows.reduce((s, r) => s + r.unpaid_amount, 0);
  const sumTax = rows.reduce((s, r) => s + r.tax_collected, 0);
  const sumTotal = rows.reduce((s, r) => s + r.total_income, 0);
  const sumDueCnt = rows.reduce((s, r) => s + r.unpaid_count, 0);

  foot.innerHTML = `
    <tr>
      <td>Total (${rows.length} day${rows.length === 1 ? "" : "s"})</td>
      <td class="right">${sumOrders}</td>
      <td class="right text-teal">${money(sumPaid)}</td>
      <td class="right ${sumUnpaid > 0 ? "text-red" : ""}">${money(sumUnpaid)}</td>
      <td class="right">${money(sumTax)}</td>
      <td class="right">${money(sumTotal)}</td>
      <td class="right">${sumDueCnt} unpaid</td>
    </tr>`;
}

/* -------------------- PERSONAL CALCULATOR -------------------- */

function loadCalcStorage() {
  try {
    const hist = JSON.parse(localStorage.getItem("vyapar_calc_history") || "[]");
    state.calcHistory = Array.isArray(hist) ? hist : [];
    const mem = parseFloat(localStorage.getItem("vyapar_calc_memory") || "0");
    state.calcMemory = Number.isFinite(mem) ? mem : 0;
  } catch {
    state.calcHistory = [];
    state.calcMemory = 0;
  }
}

function saveCalcStorage() {
  try {
    localStorage.setItem("vyapar_calc_history", JSON.stringify(state.calcHistory.slice(0, 40)));
    localStorage.setItem("vyapar_calc_memory", String(state.calcMemory));
  } catch {}
}

function safeEvalExpression(raw) {
  const cleaned = String(raw || "").replace(/\s+/g, "").replace(/×/g, "*").replace(/÷/g, "/").replace(/−/g, "-");
  if (!cleaned) return 0;
  if (!/^[0-9+\-*/%.()]+$/.test(cleaned)) throw new Error("Invalid expression");

  // Tokenize numbers (including unary minus) and operators
  const tokens = [];
  let i = 0;
  while (i < cleaned.length) {
    const ch = cleaned[i];
    const prev = tokens[tokens.length - 1];
    const isUnary = ch === "-" && (tokens.length === 0 || ["+", "-", "*", "/", "("].includes(prev));
    if (/[0-9.]/.test(ch) || isUnary) {
      let numStr = ch;
      i++;
      while (i < cleaned.length && /[0-9.]/.test(cleaned[i])) {
        numStr += cleaned[i++];
      }
      const num = parseFloat(numStr);
      if (!Number.isFinite(num)) throw new Error("Invalid number");
      // Handle trailing % as /100
      if (cleaned[i] === "%") {
        tokens.push(num / 100);
        i++;
      } else {
        tokens.push(num);
      }
    } else if (["+", "-", "*", "/", "(", ")"].includes(ch)) {
      tokens.push(ch);
      i++;
    } else {
      throw new Error("Unexpected token");
    }
  }

  // Shunting-yard to RPN
  const prec = { "+": 1, "-": 1, "*": 2, "/": 2 };
  const output = [];
  const ops = [];
  for (const t of tokens) {
    if (typeof t === "number") {
      output.push(t);
    } else if (t === "(") {
      ops.push(t);
    } else if (t === ")") {
      while (ops.length && ops[ops.length - 1] !== "(") output.push(ops.pop());
      ops.pop();
    } else {
      while (ops.length && ops[ops.length - 1] !== "(" && prec[ops[ops.length - 1]] >= prec[t]) {
        output.push(ops.pop());
      }
      ops.push(t);
    }
  }
  while (ops.length) output.push(ops.pop());

  // Evaluate RPN
  const stack = [];
  for (const t of output) {
    if (typeof t === "number") {
      stack.push(t);
    } else {
      const b = stack.pop();
      const a = stack.pop();
      if (a === undefined || b === undefined) throw new Error("Incomplete expression");
      if (t === "+") stack.push(a + b);
      else if (t === "-") stack.push(a - b);
      else if (t === "*") stack.push(a * b);
      else if (t === "/") {
        if (b === 0) throw new Error("Divide by 0");
        stack.push(a / b);
      }
    }
  }
  if (stack.length !== 1 || !Number.isFinite(stack[0])) throw new Error("Error");
  return Math.round(stack[0] * 1e8) / 1e8;
}

function formatCalcNum(val) {
  if (typeof val === "string") return val;
  return Number(val || 0).toLocaleString("en-IN", { maximumFractionDigits: 6 });
}

function renderCalcScreen(overrideResult = null) {
  const exprEl = $("calcExpr");
  const resEl = $("calcResult");
  const memBadge = $("calcMemoryBadge");
  if (!exprEl || !resEl) return;

  const displayExpr = (state.calcExpr || "0").replace(/\*/g, "×").replace(/\//g, "÷");
  exprEl.textContent = displayExpr;
  if (memBadge) memBadge.textContent = `M: ${formatCalcNum(state.calcMemory)}`;

  if (overrideResult !== null) {
    resEl.textContent = formatCalcNum(overrideResult);
    return;
  }
  if (!state.calcExpr) {
    resEl.textContent = "0";
    return;
  }
  try {
    const trimmed = state.calcExpr.replace(/[+\-*/.]$/, "");
    if (!trimmed) {
      resEl.textContent = "0";
      return;
    }
    const val = safeEvalExpression(trimmed);
    resEl.textContent = formatCalcNum(val);
  } catch {
    resEl.textContent = "...";
  }
}

function renderCalcHistory() {
  const list = $("calcHistoryList");
  if (!list) return;
  if (!state.calcHistory.length) {
    list.innerHTML = `<div class="muted-sm">No calculations yet. Results will be saved here privately for personal use.</div>`;
    return;
  }
  list.innerHTML = state.calcHistory
    .map(
      (h, idx) => `
      <div class="calc-history-item" onclick="useCalcHistory(${idx})" title="Click to reuse result">
        <div>
          <div class="calc-history-expr">${escapeHtml(h.expr)}</div>
          ${h.note ? `<div class="calc-history-note">${escapeHtml(h.note)}</div>` : ""}
        </div>
        <div class="calc-history-res">${formatCalcNum(h.result)}</div>
      </div>`
    )
    .join("");
}

function useCalcHistory(idx) {
  const entry = state.calcHistory[idx];
  if (!entry) return;
  state.calcExpr = String(entry.result);
  renderCalcScreen(entry.result);
}

function handleCalcKey(key) {
  if (key === "C") {
    state.calcExpr = "";
    renderCalcScreen(0);
    return;
  }
  if (key === "BACK") {
    state.calcExpr = state.calcExpr.slice(0, -1);
    renderCalcScreen();
    return;
  }
  if (key === "=") {
    if (!state.calcExpr) return;
    try {
      const exprDisplay = state.calcExpr.replace(/\*/g, "×").replace(/\//g, "÷");
      const val = safeEvalExpression(state.calcExpr);
      const note = ($("calcNoteInput")?.value || "").trim();
      state.calcHistory.unshift({ expr: exprDisplay, result: val, note, ts: Date.now() });
      state.calcHistory = state.calcHistory.slice(0, 40);
      saveCalcStorage();
      if ($("calcNoteInput")) $("calcNoteInput").value = "";
      state.calcExpr = String(val);
      renderCalcScreen(val);
      renderCalcHistory();
    } catch (err) {
      renderCalcScreen(err.message || "Error");
    }
    return;
  }
  if (["+", "-", "*", "/"].includes(key)) {
    if (!state.calcExpr && key !== "-") return;
    if (/[+\-*/]$/.test(state.calcExpr)) {
      state.calcExpr = state.calcExpr.slice(0, -1) + key;
    } else {
      state.calcExpr += key;
    }
    renderCalcScreen();
    return;
  }
  state.calcExpr += key;
  renderCalcScreen();
}

function handleCalcGst(rate) {
  if (!state.calcExpr) return;
  try {
    const base = safeEvalExpression(state.calcExpr);
    const total = Math.round(base * (1 + rate / 100) * 100) / 100;
    const note = ($("calcNoteInput")?.value || "").trim() || `+${rate}% GST`;
    state.calcHistory.unshift({ expr: `${formatCalcNum(base)} + ${rate}% GST`, result: total, note, ts: Date.now() });
    state.calcHistory = state.calcHistory.slice(0, 40);
    saveCalcStorage();
    state.calcExpr = String(total);
    renderCalcScreen(total);
    renderCalcHistory();
    toast(`Added ${rate}% GST → ${formatCalcNum(total)}`, "success");
  } catch {
    toast("Enter a valid number first.", "error");
  }
}

function handleCalcMemory(action) {
  if (action === "mc") {
    state.calcMemory = 0;
    saveCalcStorage();
    renderCalcScreen();
    toast("Memory cleared", "info");
  } else if (action === "mr") {
    state.calcExpr = state.calcExpr ? `${state.calcExpr}${state.calcMemory}` : String(state.calcMemory);
    renderCalcScreen();
  } else if (action === "mplus") {
    try {
      const val = safeEvalExpression(state.calcExpr || "0");
      state.calcMemory = Math.round((state.calcMemory + val) * 1e6) / 1e6;
      saveCalcStorage();
      renderCalcScreen();
      toast(`Added ${formatCalcNum(val)} to memory`, "success");
    } catch {
      toast("Enter a valid number first.", "error");
    }
  }
}

async function generateInvoice(orderId) {
  try {
    const inv = await api(`/api/invoices/generate/${orderId}`, { method: "POST" });
    toast(`Invoice ${inv.invoice_number} generated!`, "success");
    loadOrders();
    loadDashboard();
    window.open(`/api/invoices/${inv.id}/print`, "_blank");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function openNewOrderModal() {
  if (!state.products.length) await loadProducts();
  $("orderForm").reset();
  $("ordCustomer").value = "Walk-in Customer";
  $("ordDiscount").value = "0";
  $("orderItemsContainer").innerHTML = "";
  addOrderItemRow();
  updateOrderPreview();
  $("orderModal").classList.remove("hidden");
}

function addOrderItemRow() {
  const row = document.createElement("div");
  row.className = "order-item-row";
  const opts = state.products
    .map((p) => `<option value="${p.id}" data-price="${p.price}" data-gst="${p.gst_rate}">${escapeHtml(p.name_en)} — ${money(p.price)}/${escapeHtml(p.unit)} (stk: ${p.stock_qty})</option>`)
    .join("");
  row.innerHTML = `
    <select class="ord-prod-select" onchange="updateOrderPreview()">${opts}</select>
    <input type="number" class="ord-qty-input" value="1" min="0.5" step="0.5" oninput="updateOrderPreview()" />
    <div class="line-total-cell">₹0.00</div>
    <button type="button" class="icon-btn" style="height:36px;width:36px;" onclick="this.parentElement.remove(); updateOrderPreview();">✕</button>
  `;
  $("orderItemsContainer").appendChild(row);
  updateOrderPreview();
}

function updateOrderPreview() {
  let subtotal = 0;
  let tax = 0;
  document.querySelectorAll(".order-item-row").forEach((row) => {
    const sel = row.querySelector(".ord-prod-select");
    const qty = parseFloat(row.querySelector(".ord-qty-input").value || 0);
    const opt = sel.options[sel.selectedIndex];
    const price = parseFloat(opt?.dataset.price || 0);
    const gst = parseFloat(opt?.dataset.gst || 0);
    const base = price * qty;
    const lineTax = base * (gst / 100);
    subtotal += base;
    tax += lineTax;
    row.querySelector(".line-total-cell").textContent = money(base + lineTax);
  });
  const discount = parseFloat($("ordDiscount").value || 0);
  const grand = Math.max(0, subtotal + tax - discount);
  $("ordSubtotalPreview").textContent = money(subtotal);
  $("ordTaxPreview").textContent = money(tax);
  $("ordTotalPreview").textContent = money(grand);
}

async function submitNewOrder(e) {
  e.preventDefault();
  const items = [];
  document.querySelectorAll(".order-item-row").forEach((row) => {
    const product_id = parseInt(row.querySelector(".ord-prod-select").value, 10);
    const quantity = parseFloat(row.querySelector(".ord-qty-input").value || 0);
    if (product_id && quantity > 0) items.push({ product_id, quantity });
  });
  if (!items.length) {
    toast("Add at least one item.", "error");
    return;
  }
  try {
    const order = await api("/api/orders", {
      method: "POST",
      body: JSON.stringify({
        customer_name: $("ordCustomer").value.trim() || "Walk-in Customer",
        customer_phone: $("ordPhone").value.trim() || null,
        payment_status: $("ordPayment").value,
        discount: parseFloat($("ordDiscount").value || 0),
        status: "completed",
        auto_invoice: true,
        items,
      }),
    });
    closeModal("orderModal");
    toast(`Order ${order.order_number} created with Invoice ${order.invoice_number}!`, "success");
    await Promise.all([loadDashboard(), loadOrders(), loadProducts()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

/* -------------------- INVOICES -------------------- */

async function loadInvoices() {
  const invoices = await api("/api/invoices");
  const body = $("invoicesBody");
  if (!invoices.length) {
    body.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--muted);padding:26px;">No invoices yet.</td></tr>`;
    return;
  }
  body.innerHTML = invoices
    .map(
      (inv) => `
    <tr>
      <td><strong>${escapeHtml(inv.invoice_number)}</strong></td>
      <td>${escapeHtml(inv.order_number || "")}</td>
      <td>${escapeHtml(inv.customer_name)}</td>
      <td>${formatDate(inv.issued_at)}</td>
      <td class="right">${money(inv.subtotal)}</td>
      <td class="right">${money(inv.tax_amount)}</td>
      <td class="right"><strong style="color:var(--teal);">${money(inv.total_amount)}</strong></td>
      <td class="right"><a class="btn btn-outline btn-sm" href="/api/invoices/${inv.id}/print" target="_blank">Print / PDF</a></td>
    </tr>`
    )
    .join("");
}

/* -------------------- SETTINGS -------------------- */

async function loadSettings() {
  const s = await api("/api/settings");
  state.settings = s;
  state.currency = s.currency_symbol || "₹";
  $("sidebarShopName").textContent = s.shop_name;
  $("sidebarEngine").textContent = `${s.database_backend} · ${s.ai_engine === "Gemini API" ? "Gemini LLM" : "Offline NLU"}`;
  $("sysDb").textContent = s.database_backend;
  $("sysAi").textContent = s.ai_engine;
  $("setShopName").value = s.shop_name || "";
  $("setOwnerName").value = s.owner_name || "";
  $("setPhone").value = s.phone || "";
  $("setAddress").value = s.address || "";
  $("setGstin").value = s.gstin || "";
  $("setPlanName").value = s.plan_name || "Growth (₹599/mo)";
}

async function saveSettings(e) {
  e.preventDefault();
  try {
    await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify({
        shop_name: $("setShopName").value.trim(),
        owner_name: $("setOwnerName").value.trim(),
        phone: $("setPhone").value.trim(),
        address: $("setAddress").value.trim(),
        gstin: $("setGstin").value.trim(),
        plan_name: $("setPlanName").value,
      }),
    });
    toast("Shop settings saved!", "success");
    loadSettings();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function selectPlan(planName) {
  $("setPlanName").value = planName;
  await api("/api/settings", { method: "PUT", body: JSON.stringify({ plan_name: planName }) });
  toast(`Switched active plan to ${planName}`, "success");
}

function closeModal(id) {
  $(id).classList.add("hidden");
}

/* -------------------- INIT -------------------- */

function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("menuBtn").addEventListener("click", () => $("sidebar").classList.toggle("open"));

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".lang-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.lang = btn.dataset.lang;
    });
  });

  $("chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    sendChatMessage($("chatInput").value);
  });
  document.querySelectorAll(".prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => sendChatMessage(chip.dataset.prompt, chip.dataset.lang));
  });
  $("voiceBtn").addEventListener("click", toggleVoiceInput);
  $("voiceSendNowBtn").addEventListener("click", () => finishVoiceSession(true));
  $("voiceCancelBtn").addEventListener("click", () => finishVoiceSession(false));
  $("ttsToggleBtn").addEventListener("click", toggleTts);
  document.querySelectorAll(".voice-lang-chip").forEach((chip) => {
    chip.addEventListener("click", () => switchVoiceLanguage(chip.dataset.vlang));
  });
  $("clearChatBtn").addEventListener("click", async () => {
    await api("/api/chat/history", { method: "DELETE" });
    loadChatHistory();
  });

  document.querySelectorAll(".period-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".period-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.period = btn.dataset.period;
      drawRevenueBarChart();
    });
  });

  $("invSearch").addEventListener("input", () => loadProducts());
  $("invCategory").addEventListener("change", () => loadProducts());
  $("invLowOnly").addEventListener("change", () => loadProducts());
  $("addProductBtn").addEventListener("click", openAddProduct);
  $("productForm").addEventListener("submit", saveProduct);

  $("orderSearch").addEventListener("input", () => loadOrders());
  $("orderStatusFilter").addEventListener("change", () => loadOrders());
  $("orderPaymentFilter").addEventListener("change", () => loadOrders());
  $("orderDateFilter").addEventListener("change", () => loadOrders());
  $("orderClearDateBtn").addEventListener("click", () => {
    $("orderDateFilter").value = "";
    loadOrders();
  });

  // Live Business Pulse unpaid filters
  $("pulseUnpaidAllBtn").addEventListener("click", () => {
    state.unpaidDateFilter = "all";
    renderPulseUnpaid(state.dashboard?.unpaid_report);
  });
  $("pulseUnpaidTodayBtn").addEventListener("click", () => {
    state.unpaidDateFilter = state.todayDate || new Date().toISOString().slice(0, 10);
    renderPulseUnpaid(state.dashboard?.unpaid_report);
  });
  $("pulseUnpaidDate").addEventListener("change", (e) => {
    state.unpaidDateFilter = e.target.value || "all";
    renderPulseUnpaid(state.dashboard?.unpaid_report);
  });

  // Day-wise income filters (Analytics)
  $("dailyIncomeRange").addEventListener("change", () => {
    $("dailyIncomeDateFilter").value = "";
    renderDailyIncomeTable();
  });
  $("dailyIncomeDateFilter").addEventListener("change", () => renderDailyIncomeTable());
  $("dailyIncomeClearDate").addEventListener("click", () => {
    $("dailyIncomeDateFilter").value = "";
    renderDailyIncomeTable();
  });

  // Personal Calculator
  document.querySelectorAll("[data-calc-key]").forEach((btn) => {
    btn.addEventListener("click", () => handleCalcKey(btn.dataset.calcKey));
  });
  document.querySelectorAll("[data-gst]").forEach((btn) => {
    btn.addEventListener("click", () => handleCalcGst(Number(btn.dataset.gst)));
  });
  document.querySelectorAll("[data-calc-action]").forEach((btn) => {
    btn.addEventListener("click", () => handleCalcMemory(btn.dataset.calcAction));
  });
  $("calcClearHistoryBtn").addEventListener("click", () => {
    state.calcHistory = [];
    saveCalcStorage();
    renderCalcHistory();
    toast("Calculator history cleared", "info");
  });
  window.addEventListener("keydown", (e) => {
    if (!$("tab-calculator").classList.contains("active")) return;
    if (document.activeElement && document.activeElement.id === "calcNoteInput") return;
    if (/^[0-9+\-*/.%()]$/.test(e.key)) {
      e.preventDefault();
      handleCalcKey(e.key);
    } else if (e.key === "Enter" || e.key === "=") {
      e.preventDefault();
      handleCalcKey("=");
    } else if (e.key === "Backspace") {
      e.preventDefault();
      handleCalcKey("BACK");
    } else if (e.key === "Escape") {
      e.preventDefault();
      handleCalcKey("C");
    }
  });

  $("quickNewOrderBtn").addEventListener("click", openNewOrderModal);
  $("newOrderTabBtn").addEventListener("click", openNewOrderModal);
  $("addOrderRowBtn").addEventListener("click", addOrderItemRow);
  $("ordDiscount").addEventListener("input", updateOrderPreview);
  $("orderForm").addEventListener("submit", submitNewOrder);

  $("settingsForm").addEventListener("submit", saveSettings);
  window.addEventListener("resize", () => {
    if ($("tab-analytics").classList.contains("active")) drawCharts();
  });
}

(async function init() {
  loadCalcStorage();
  bindEvents();
  try {
    await Promise.all([loadSettings(), loadDashboard(), loadProducts(), loadChatHistory()]);
  } catch (err) {
    toast(`Startup error: ${err.message}`, "error");
  }
})();
