/* ═══════════════════════════════════════════════════════
   Digital Ledger — Regulatory Compliance Dashboard
   app.js — Full Frontend Logic v4.2.0
   ═══════════════════════════════════════════════════════ */

const API_BASE = "/api";

let tradingChart = null;
let marketChart  = null;

/* ── Helpers ─────────────────────────────────────────────────────────────── */

async function apiFetch(path, options = {}) {
  const res = await fetch(API_BASE + path, options);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

function fmt$(n) {
  return n >= 0
    ? `+$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : `-$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtPct(n) {
  return (n >= 0 ? "+" : "") + n.toFixed(2) + "%";
}

function timeAgo(isoString) {
  const diff = (Date.now() - new Date(isoString + "Z").getTime()) / 1000;
  if (diff < 60)   return Math.round(diff) + "s ago";
  if (diff < 3600) return Math.round(diff / 60) + "m ago";
  if (diff < 86400) return Math.round(diff / 3600) + "h ago";
  return Math.round(diff / 86400) + "d ago";
}

function severityClass(sev) {
  return {
    HIGH:   "bg-red-100 text-red-700 border border-red-200",
    MEDIUM: "bg-amber-50 text-amber-700 border border-amber-200",
    LOW:    "bg-teal-50 text-teal-700 border border-teal-200",
  }[sev] || "bg-slate-100 text-slate-600";
}

function showToast(msg, type = "info") {
  const colors = { info: "#051125", success: "#0d9488", error: "#ba1a1a", warning: "#d97706" };
  const toast = document.createElement("div");
  toast.style.cssText = `
    position:fixed;bottom:100px;right:24px;z-index:9999;
    background:${colors[type] || colors.info};color:#fff;
    padding:12px 20px;border-radius:12px;font-size:13px;font-weight:600;
    box-shadow:0 8px 24px rgba(0,0,0,0.2);
    animation:slideInRight 0.3s ease;max-width:320px;line-height:1.4;
  `;
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

// Inject slide-in keyframe once
const ks = document.createElement("style");
ks.textContent = `@keyframes slideInRight{from{transform:translateX(120%);opacity:0}to{transform:translateX(0);opacity:1}}`;
document.head.appendChild(ks);

/* ── Live Clock ──────────────────────────────────────────────────────────── */

function startClock() {
  const el = document.getElementById("live-clock");
  if (!el) return;
  setInterval(() => {
    el.textContent = new Date().toUTCString().slice(17, 25) + " UTC";
  }, 1000);
  el.textContent = new Date().toUTCString().slice(17, 25) + " UTC";
}

/* ── KPI Counter Animation ───────────────────────────────────────────────── */

function animateCounter(elId, targetVal, formatter) {
  const el = document.getElementById(elId);
  if (!el) return;
  const dur = 1200, start = performance.now();
  const step = now => {
    const p = Math.min((now - start) / dur, 1);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = formatter(Math.round(eased * targetVal));
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* ═══════════════════════════════════════════════════════
   TAB NAVIGATION
   ═══════════════════════════════════════════════════════ */

const TAB_TITLES = {
  dashboard: "Dashboard Overview",
  trading:   "Trading Monitor",
  portfolio: "Portfolio Risk",
  reports:   "Regulatory Reports",
};

function switchTab(name) {
  document.querySelectorAll(".tab-content").forEach(t => t.classList.add("hidden"));
  const target = document.getElementById("tab-" + name);
  if (target) target.classList.remove("hidden");

  const titleEl = document.getElementById("page-title");
  if (titleEl) titleEl.textContent = TAB_TITLES[name] || "";

  // Desktop sidebar
  document.querySelectorAll(".nav-item").forEach(a => {
    a.classList.remove("nav-active", "bg-white", "text-teal-600", "font-bold", "shadow-sm");
    a.classList.add("text-slate-600");
  });
  const activeNav = document.getElementById("nav-" + name);
  if (activeNav) {
    activeNav.classList.add("nav-active", "bg-white", "text-teal-600", "font-bold", "shadow-sm");
    activeNav.classList.remove("text-slate-600");
  }

  // Mobile nav
  document.querySelectorAll(".mobile-nav-item").forEach(a => {
    a.classList.toggle("text-teal-600", a.dataset.tab === name);
    a.classList.toggle("text-slate-500", a.dataset.tab !== name);
  });

  // Lazy init
  if (name === "dashboard" && !tradingChart) initTradingChart();
  if (name === "trading")   { if (!marketChart) initMarketChart(); }
  if (name === "portfolio") loadPortfolioRisk();
  if (name === "reports")   loadReportsTab();
}

document.querySelectorAll(".nav-item, .mobile-nav-item, .mobile-sidebar-item").forEach(a => {
  a.addEventListener("click", e => {
    e.preventDefault();
    const tab = a.dataset.tab;
    if (tab) { switchTab(tab); closeMobileSidebar(); }
  });
});

/* ── Mobile Sidebar ──────────────────────────────────────────────────────── */

function openMobileSidebar()  { document.getElementById("sidebar-overlay")?.classList.remove("hidden"); }
function closeMobileSidebar() { document.getElementById("sidebar-overlay")?.classList.add("hidden"); }

document.getElementById("mobile-menu-btn")?.addEventListener("click", openMobileSidebar);
document.getElementById("close-sidebar")?.addEventListener("click", closeMobileSidebar);
document.getElementById("sidebar-overlay")?.addEventListener("click", e => {
  if (e.target === document.getElementById("sidebar-overlay")) closeMobileSidebar();
});

/* ═══════════════════════════════════════════════════════
   DASHBOARD — KPI CARDS + COMPLIANCE SUMMARY
   ═══════════════════════════════════════════════════════ */

async function loadDashboardKPIs() {
  try {
    const data = await apiFetch("/compliance/summary");
    const sec  = data.sec || {};
    const fin  = data.finra || {};

    animateCounter("kpi-trades",  data.total_trades  || 0, v => v.toLocaleString());
    animateCounter("kpi-alerts-num", data.active_alerts || 0, v => v + " Active");
    animateCounter("kpi-reports-num", Math.max(0, 12 - (data.total_trades || 0)), v => v + " Due");

    // Risk exposure
    const exposure = sec.total_volume_usd || 0;
    const expM = (exposure / 1_000_000).toFixed(1);
    const kpiRisk = document.getElementById("kpi-risk");
    if (kpiRisk) kpiRisk.textContent = `$${expM}M`;

    // Compliance status pill
    const secStatus = sec.compliance_status || "COMPLIANT";
    const statusEl  = document.getElementById("compliance-status-pill");
    if (statusEl) {
      statusEl.textContent  = secStatus;
      statusEl.className    = secStatus === "COMPLIANT"
        ? "text-[10px] font-bold text-teal-700 bg-teal-50 border border-teal-100 px-2 py-1 rounded-full"
        : "text-[10px] font-bold text-red-700 bg-red-50 border border-red-100 px-2 py-1 rounded-full";
    }
  } catch (e) {
    console.info("KPI load (API offline):", e.message);
  }
}

async function loadRecentAlerts() {
  try {
    const data = await apiFetch("/compliance/alerts?limit=6&is_resolved=false");
    const list  = document.getElementById("alerts-list");
    if (!list || !data.alerts?.length) return;

    list.innerHTML = data.alerts.map(a => `
      <div class="p-5 border-b border-slate-100 hover:bg-white transition-colors cursor-pointer group alert-item" data-id="${a.id}">
        <div class="flex justify-between items-start mb-2">
          <span class="text-[10px] px-2 py-0.5 rounded-full font-bold tracking-tight ${severityClass(a.severity)}">${a.severity} SEVERITY</span>
          <span class="text-[10px] text-on-surface-variant font-medium">${timeAgo(a.created_at)}</span>
        </div>
        <h4 class="font-headline font-bold text-sm text-primary mb-1">${a.alert_type.replace(/_/g, " ")}: ${a.symbol || "—"}</h4>
        <p class="text-xs text-on-surface-variant leading-relaxed">${a.description}</p>
      </div>
    `).join("");

    // Update badge
    const badge = document.querySelector("#alerts-list")?.closest(".flex-col")
      ?.querySelector(".bg-error-container");
    if (badge) badge.textContent = data.total;

  } catch (e) {
    console.info("Alerts load (API offline):", e.message);
  }
}

async function loadAuditTrail() {
  try {
    const data = await apiFetch("/audit/trail?limit=10");
    const container = document.getElementById("audit-timeline");
    if (!container || !data.entries?.length) return;

    const statusColor = s => ({
      SUCCESS: "bg-teal-500",
      FAILED:  "bg-red-500",
      WARNING: "bg-amber-400",
    }[s] || "bg-slate-300");

    const statusBadge = s => ({
      SUCCESS: "bg-tertiary-fixed text-on-tertiary-fixed-variant",
      FAILED:  "bg-error-container text-on-error-container",
      WARNING: "bg-amber-50 text-amber-700 border border-amber-100",
      PENDING: "bg-surface-container-highest text-on-surface-variant",
    }[s] || "bg-slate-100 text-slate-600");

    container.innerHTML = data.entries.map((e, i) => `
      <div class="timeline-entry group flex gap-6 items-stretch" data-action="${e.action}">
        <div class="flex flex-col items-center">
          <div class="w-3 h-3 rounded-full ${statusColor(e.status)} z-10 flex-shrink-0 mt-0.5"></div>
          ${i < data.entries.length - 1 ? '<div class="timeline-line"></div>' : ''}
        </div>
        <div class="${i < data.entries.length - 1 ? 'pb-8' : ''}">
          <div class="flex flex-wrap items-center gap-3 mb-1">
            <span class="text-sm font-bold text-primary">${e.action.replace(/_/g, " ")}</span>
            <span class="text-[9px] px-2.5 py-1 rounded-full font-bold tracking-wide ${statusBadge(e.status)}">${e.status}</span>
          </div>
          <p class="text-xs text-on-surface-variant">
            ${timeAgo(e.created_at)} — <span class="font-mono text-primary/70">${e.source}</span>
            ${e.entity_type ? ` — ${e.entity_type}${e.entity_id ? ' #' + e.entity_id : ''}` : ''}
          </p>
        </div>
      </div>
    `).join("");

  } catch (e) {
    console.info("Audit trail (API offline):", e.message);
  }
}

// Audit search filter
document.getElementById("audit-search")?.addEventListener("input", function () {
  const q = this.value.toLowerCase().trim();
  document.querySelectorAll(".timeline-entry").forEach(el => {
    el.classList.toggle("hidden-entry", q && !el.textContent.toLowerCase().includes(q));
  });
});

/* ═══════════════════════════════════════════════════════
   DASHBOARD — TRADING ACTIVITY CHART
   ═══════════════════════════════════════════════════════ */

function genTradingData(range) {
  const now   = Date.now();
  const cfg   = { "24h": { n: 24, iv: 3_600_000 }, "7d": { n: 7, iv: 86_400_000 }, "1m": { n: 30, iv: 86_400_000 } };
  const { n, iv } = cfg[range] || cfg["24h"];
  const data = [];
  let vol = 10_000 + Math.random() * 5_000;
  for (let i = n; i >= 0; i--) {
    vol = Math.max(2_000, vol + (Math.random() - 0.45) * 3_000);
    data.push({ x: now - i * iv, y: Math.round(vol) });
  }
  return data;
}

function initTradingChart() {
  const el = document.getElementById("trading-chart");
  if (!el || tradingChart) return;
  const data  = genTradingData("24h");
  const avgV  = Math.round(data.reduce((s, d) => s + d.y, 0) / data.length);
  const peakV = Math.max(...data.map(d => d.y));
  animateCounter("avg-vol",  avgV,  v => v >= 1000 ? (v / 1000).toFixed(1) + "k" : v);
  animateCounter("peak-vol", peakV, v => v >= 1000 ? (v / 1000).toFixed(1) + "k" : v);

  tradingChart = new ApexCharts(el, {
    series: [{ name: "Volume", data }],
    chart:  { type: "area", height: 240, toolbar: { show: false }, zoom: { enabled: false },
               background: "transparent", animations: { enabled: true, speed: 900 }, fontFamily: "Inter,sans-serif" },
    colors: ["#0d9488"],
    dataLabels: { enabled: false },
    stroke:  { curve: "smooth", width: 2.5 },
    fill:    { type: "gradient", gradient: { opacityFrom: 0.4, opacityTo: 0.02, stops: [0, 95] } },
    xaxis:   { type: "datetime", labels: { style: { colors: "#75777d", fontSize: "11px" } }, axisBorder: { show: false }, axisTicks: { show: false } },
    yaxis:   { labels: { style: { colors: "#75777d", fontSize: "11px" }, formatter: v => v >= 1000 ? (v/1000).toFixed(0)+"k" : v } },
    grid:    { borderColor: "rgba(197,198,205,0.4)", strokeDashArray: 4, padding: { left: 8, right: 8 } },
    tooltip: { x: { format: "HH:mm — dd MMM" }, y: { formatter: v => v.toLocaleString() + " trades" } },
    markers: { size: 0 },
  });
  tradingChart.render();
}

document.querySelectorAll(".time-range-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".time-range-btn").forEach(b => b.classList.remove("active-range"));
    btn.classList.add("active-range");
    if (tradingChart) {
      const data = genTradingData(btn.dataset.range || "24h");
      tradingChart.updateSeries([{ name: "Volume", data }]);
      const avgV  = Math.round(data.reduce((s, d) => s + d.y, 0) / data.length);
      const peakV = Math.max(...data.map(d => d.y));
      animateCounter("avg-vol",  avgV,  v => v >= 1000 ? (v/1000).toFixed(1)+"k" : v);
      animateCounter("peak-vol", peakV, v => v >= 1000 ? (v/1000).toFixed(1)+"k" : v);
    }
  });
});

/* ═══════════════════════════════════════════════════════
   TRADING MONITOR — MARKET CHART + FULL ADVICE
   ═══════════════════════════════════════════════════════ */

function initMarketChart() {
  const el = document.getElementById("market-chart");
  if (!el || marketChart) return;
  marketChart = new ApexCharts(el, {
    series: [{ name: "Price", data: [] }],
    chart:  { type: "area", height: 280, toolbar: { show: false }, zoom: { enabled: false },
               background: "transparent", animations: { enabled: true, speed: 900 }, fontFamily: "Inter,sans-serif" },
    colors: ["#051125"],
    dataLabels: { enabled: false },
    stroke:  { curve: "smooth", width: 2 },
    fill:    { type: "gradient", gradient: { opacityFrom: 0.3, opacityTo: 0.02, stops: [0, 95] } },
    xaxis:   { type: "datetime", labels: { style: { colors: "#75777d", fontSize: "11px" } }, axisBorder: { show: false }, axisTicks: { show: false } },
    yaxis:   { labels: { style: { colors: "#75777d", fontSize: "11px" }, formatter: v => "$" + v.toFixed(0) } },
    grid:    { borderColor: "rgba(197,198,205,0.4)", strokeDashArray: 4, padding: { left: 4, right: 4 } },
    tooltip: { x: { format: "dd MMM yyyy" }, y: { formatter: v => "$" + v.toFixed(2) } },
    markers: { size: 0 },
    noData:  { text: "Enter a symbol to analyze", style: { color: "#75777d", fontSize: "13px" } },
  });
  marketChart.render();
}

function genMockPriceData(base = 150) {
  const now = Date.now();
  const data = [];
  let p = base + Math.random() * 20;
  for (let i = 30; i >= 0; i--) {
    p = Math.max(20, p + (Math.random() - 0.42) * 5);
    data.push({ x: now - i * 86_400_000, y: +p.toFixed(2) });
  }
  return data;
}

function renderAdviceCard(advice) {
  const card = document.getElementById("advice-card");
  if (!card) return;

  const actionColors = {
    BUY:  { bg: "bg-teal-50 border-teal-200",   badge: "bg-teal-500 text-white", icon: "trending_up" },
    SELL: { bg: "bg-red-50 border-red-200",      badge: "bg-red-500 text-white",  icon: "trending_down" },
    HOLD: { bg: "bg-amber-50 border-amber-200",  badge: "bg-amber-400 text-white", icon: "pause_circle" },
  };
  const riskColors = { High: "text-red-700 bg-red-50", Medium: "text-amber-700 bg-amber-50", Low: "text-teal-700 bg-teal-50" };
  const c = actionColors[advice.action] || actionColors.HOLD;

  const scenariosHtml = (advice.pl_scenarios || []).map(s => {
    const isPos = s.outcome_pct >= 0;
    return `
      <div class="bg-white rounded-xl p-4 border border-slate-100">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-700">${s.label}</span>
          <span class="text-xs font-bold ${isPos ? "text-teal-600" : "text-red-600"}">${fmtPct(s.outcome_pct)}</span>
        </div>
        <p class="text-lg font-headline font-extrabold ${isPos ? "text-teal-600" : "text-red-600"}">${fmt$(s.outcome_dollar)}</p>
        <p class="text-[10px] text-slate-400 mt-1">${s.probability}</p>
        <p class="text-[10px] text-slate-500 mt-1">${s.reasoning}</p>
      </div>`;
  }).join("");

  const inds = advice.indicators || {};

  card.innerHTML = `
    <div class="bg-white rounded-2xl border ${c.bg} p-6 space-y-6 shadow-sm">
      <!-- Header -->
      <div class="flex items-start justify-between gap-4">
        <div>
          <div class="flex items-center gap-3 mb-1">
            <span class="material-symbols-outlined text-2xl ${c.badge.includes("teal") ? "text-teal-600" : c.badge.includes("red") ? "text-red-600" : "text-amber-500"}">${c.icon}</span>
            <h4 class="font-headline font-extrabold text-2xl text-primary">${advice.symbol}</h4>
            <span class="text-sm font-bold text-slate-400">@ $${advice.current_price?.toFixed(2) || "—"}</span>
          </div>
          <p class="text-xs text-slate-500">Confidence Score: <span class="font-bold text-primary">${advice.confidence_score}%</span></p>
        </div>
        <div class="text-right">
          <span class="inline-block ${c.badge} text-sm font-extrabold px-4 py-2 rounded-xl shadow">${advice.action}</span>
          <p class="text-[10px] text-slate-500 mt-1">${advice.risk_level} Risk</p>
        </div>
      </div>

      <!-- Confidence Bar -->
      <div>
        <div class="flex justify-between text-[10px] text-slate-500 mb-1">
          <span>Confidence</span><span>${advice.confidence_score}%</span>
        </div>
        <div class="h-2 bg-slate-100 rounded-full overflow-hidden">
          <div class="h-full rounded-full ${advice.confidence_score > 65 ? "bg-teal-500" : advice.confidence_score < 35 ? "bg-red-500" : "bg-amber-400"} transition-all"
               style="width:${advice.confidence_score}%"></div>
        </div>
      </div>

      <!-- Entry + Reasoning -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div class="bg-slate-50 rounded-xl p-4">
          <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-2">Entry Timing</p>
          <p class="text-sm text-primary font-semibold">${advice.entry_timing}</p>
        </div>
        <div class="bg-slate-50 rounded-xl p-4">
          <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-2">Stop Loss</p>
          <p class="text-lg font-headline font-extrabold text-red-600">$${advice.suggested_stop_loss?.toFixed(2)}</p>
          <p class="text-[10px] text-slate-400">2× ATR below entry</p>
        </div>
      </div>

      <!-- Reasoning -->
      <div class="bg-slate-50 rounded-xl p-4">
        <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-2">Analysis Reasoning</p>
        <p class="text-xs text-slate-600 leading-relaxed">${advice.reasoning}</p>
      </div>

      <!-- Expected Outcome -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div class="bg-slate-50 rounded-xl p-4">
          <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-2">Short Term</p>
          <p class="text-xs text-slate-600 leading-relaxed">${advice.expected_outcome?.short_term || "—"}</p>
        </div>
        <div class="bg-slate-50 rounded-xl p-4">
          <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-2">Long Term</p>
          <p class="text-xs text-slate-600 leading-relaxed">${advice.expected_outcome?.long_term || "—"}</p>
        </div>
      </div>

      <!-- P/L Scenarios -->
      <div>
        <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">P/L Scenarios (100 shares, 30-day horizon)</p>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">${scenariosHtml}</div>
      </div>

      <!-- Indicators -->
      <div class="bg-slate-50 rounded-xl p-4">
        <p class="text-[10px] font-bold text-slate-500 uppercase tracking-widest mb-3">Technical Indicators</p>
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
          ${Object.entries({
            "RSI": inds.rsi + "",
            "SMA 20": "$" + inds.sma_20,
            "SMA 50": "$" + inds.sma_50,
            "MACD":   inds.macd,
            "BB Upper": "$" + inds.bb_upper,
            "BB Lower": "$" + inds.bb_lower,
            "Volatility": inds.volatility_ann + "%",
            "Sharpe": inds.sharpe_ratio,
          }).map(([k, v]) => `
            <div class="text-center">
              <p class="text-[9px] font-bold text-slate-400 uppercase tracking-wider">${k}</p>
              <p class="text-sm font-bold text-primary">${v}</p>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- Disclaimer -->
      <p class="text-[10px] text-slate-400 italic bg-amber-50 border border-amber-100 rounded-lg px-4 py-3">${advice.disclaimer}</p>
    </div>`;

  card.classList.remove("hidden");
}

function renderPLCard(data) {
  const card = document.getElementById("pl-result-card");
  if (!card) return;

  card.innerHTML = `
    <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100 space-y-5">
      <div class="flex items-center justify-between">
        <div>
          <h4 class="font-headline font-bold text-lg text-primary">${data.symbol} — P/L Estimate</h4>
          <p class="text-xs text-slate-500">${data.quantity} shares @ $${data.entry_price} — ${data.horizon_days}-day horizon</p>
        </div>
        <div class="text-right">
          <p class="text-xs text-slate-400">Total Cost</p>
          <p class="text-lg font-extrabold text-primary">$${data.total_cost?.toLocaleString()}</p>
        </div>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
        ${(data.scenarios || []).map(s => {
          const pos = s.outcome_pct >= 0;
          return `<div class="rounded-xl p-4 ${pos ? "bg-teal-50 border border-teal-100" : "bg-red-50 border border-red-100"}">
            <p class="text-xs font-bold ${pos ? "text-teal-700" : "text-red-700"} mb-1">${s.label}</p>
            <p class="text-xl font-headline font-extrabold ${pos ? "text-teal-600" : "text-red-600"}">${fmtPct(s.outcome_pct)}</p>
            <p class="text-sm font-bold ${pos ? "text-teal-800" : "text-red-800"}">${fmt$(s.outcome_dollar)}</p>
            <p class="text-[10px] text-slate-400 mt-2">${s.probability}</p>
          </div>`;
        }).join("")}
      </div>
      <div class="flex items-center gap-4 bg-slate-50 rounded-xl p-4">
        <span class="material-symbols-outlined text-red-500">warning</span>
        <div>
          <p class="text-xs font-bold text-slate-700">Suggested Stop Loss: <span class="text-red-600">$${data.stop_loss}</span></p>
          <p class="text-[10px] text-slate-400">Annualised Volatility: ${data.volatility}%</p>
        </div>
      </div>
      <p class="text-[10px] text-slate-400 italic">${data.disclaimer}</p>
    </div>`;
  card.classList.remove("hidden");
}

async function analyzeSymbol(symbol) {
  if (!symbol.trim()) return;
  const btn  = document.getElementById("analyze-btn");
  const card = document.getElementById("advice-card");
  if (btn) { btn.innerHTML = '<span class="material-symbols-outlined text-base animate-spin">refresh</span> Analyzing…'; btn.disabled = true; }
  if (card) card.classList.add("hidden");

  try {
    const advice = await apiFetch(`/advice/${symbol.toUpperCase()}`);
    renderAdviceCard(advice);

    // Chart
    const data = genMockPriceData(advice.current_price || 150);
    if (marketChart) marketChart.updateSeries([{ name: symbol.toUpperCase(), data }]);

    // Update companion elements
    const titleEl = document.getElementById("chart-symbol-title");
    if (titleEl) titleEl.textContent = `${symbol.toUpperCase()} — Price Trend`;

    // Sync P/L form defaults
    const epInput = document.getElementById("pl-entry-price");
    if (epInput) epInput.value = advice.current_price?.toFixed(2) || "";
    const symInput = document.getElementById("pl-symbol");
    if (symInput) symInput.value = symbol.toUpperCase();

  } catch (e) {
    showToast("API offline — showing mock data for " + symbol.toUpperCase(), "warning");
    // Mock fallback
    const mockAdvice = {
      symbol: symbol.toUpperCase(), action: "HOLD", current_price: 155,
      entry_timing: "Wait for clearer technical signal.",
      reasoning: "API unavailable — demo mode active.",
      risk_level: "Medium", confidence_score: 55,
      expected_outcome: { short_term: "Sideways consolidation expected.", long_term: "Monitor for breakout." },
      suggested_stop_loss: 147.50,
      pl_scenarios: [
        { label: "Best Case", outcome_pct: 12.4, outcome_dollar: 1920, probability: "~5%", reasoning: "Strong momentum." },
        { label: "Worst Case", outcome_pct: -8.2, outcome_dollar: -1271, probability: "~5%", reasoning: "Adverse macro event." },
        { label: "Most Likely", outcome_pct: 2.1, outcome_dollar: 325, probability: "~50%", reasoning: "Historical drift." },
      ],
      indicators: { rsi: 52, sma_20: 153.4, sma_50: 148.2, macd: 0.82, signal_line: 0.65,
                    bb_upper: 162.1, bb_lower: 144.7, atr: 3.75, volatility_ann: 28.4, var_95: -1.92, sharpe_ratio: 0.84 },
      disclaimer: "⚠️ This is not financial advice. Demo mode — API unavailable.",
    };
    renderAdviceCard(mockAdvice);
    if (marketChart) marketChart.updateSeries([{ name: symbol.toUpperCase(), data: genMockPriceData(155) }]);
  } finally {
    if (btn) {
      btn.innerHTML = '<span class="material-symbols-outlined text-base">query_stats</span> Analyze';
      btn.disabled = false;
    }
  }
}

document.getElementById("analyze-btn")?.addEventListener("click", () => {
  analyzeSymbol(document.getElementById("symbol-search")?.value || "");
});
document.getElementById("symbol-search")?.addEventListener("keydown", e => {
  if (e.key === "Enter") analyzeSymbol(e.target.value || "");
});

/* ── P/L Estimate ─────────────────────────────────────────────────────────── */

document.getElementById("pl-estimate-btn")?.addEventListener("click", async () => {
  const symbol   = document.getElementById("pl-symbol")?.value?.trim();
  const qty      = parseInt(document.getElementById("pl-quantity")?.value);
  const price    = parseFloat(document.getElementById("pl-entry-price")?.value);
  const horizon  = parseInt(document.getElementById("pl-horizon")?.value);

  if (!symbol || !qty || !price || !horizon) {
    showToast("Please fill in all P/L estimate fields.", "warning"); return;
  }

  const btn = document.getElementById("pl-estimate-btn");
  if (btn) { btn.textContent = "Calculating…"; btn.disabled = true; }

  try {
    const data = await apiFetch("/pl-estimate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, quantity: qty, entry_price: price, horizon_days: horizon }),
    });
    renderPLCard(data);
  } catch (e) {
    showToast("P/L estimate: API unavailable — try analyzing symbol first.", "warning");
  } finally {
    if (btn) { btn.textContent = "Calculate Scenarios"; btn.disabled = false; }
  }
});

/* ═══════════════════════════════════════════════════════
   PORTFOLIO RISK TAB
   ═══════════════════════════════════════════════════════ */

async function loadPortfolioRisk() {
  const container = document.getElementById("portfolio-content");
  if (!container) return;
  container.innerHTML = `<div class="flex items-center justify-center h-48 text-slate-400">
    <span class="material-symbols-outlined animate-spin mr-2">refresh</span> Loading portfolio data…
  </div>`;

  try {
    const data = await apiFetch("/risk/portfolio");
    const riskColor = { LOW: "teal", MEDIUM: "amber", HIGH: "red" }[data.concentration_risk] || "slate";

    container.innerHTML = `
      <!-- Summary Cards -->
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 mb-8">
        <div class="bg-white rounded-2xl p-5 shadow-sm border border-slate-100">
          <p class="text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Total Exposure</p>
          <p class="text-2xl font-headline font-extrabold text-primary">$${(data.total_exposure/1_000_000).toFixed(2)}M</p>
          <p class="text-xs text-slate-400 mt-1">Net long-short</p>
        </div>
        <div class="bg-white rounded-2xl p-5 shadow-sm border border-slate-100">
          <p class="text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Diversification</p>
          <p class="text-2xl font-headline font-extrabold text-primary">${data.diversification_score}<span class="text-lg">/100</span></p>
          <p class="text-xs text-slate-400 mt-1">${data.num_positions} positions</p>
        </div>
        <div class="bg-white rounded-2xl p-5 shadow-sm border border-slate-100">
          <p class="text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Concentration Risk</p>
          <p class="text-2xl font-headline font-extrabold text-${riskColor}-600">${data.concentration_risk}</p>
          <p class="text-xs text-slate-400 mt-1">Top: ${data.top_holding} (${data.top_holding_pct}%)</p>
        </div>
        <div class="bg-white rounded-2xl p-5 shadow-sm border border-slate-100">
          <p class="text-[10px] font-bold text-slate-400 uppercase tracking-widest mb-1">Portfolio VaR (1d)</p>
          <p class="text-2xl font-headline font-extrabold text-red-600">-$${data.var_portfolio?.toLocaleString()}</p>
          <p class="text-xs text-slate-400 mt-1">95% confidence</p>
        </div>
      </div>

      <!-- Risk Warnings -->
      ${data.warnings?.length ? `
        <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100 mb-6">
          <h4 class="font-headline font-bold text-lg text-primary mb-4 flex items-center gap-2">
            <span class="material-symbols-outlined text-amber-500">warning</span> Risk Warnings
          </h4>
          <div class="space-y-3">
            ${data.warnings.map(w => `
              <div class="flex items-start gap-3 p-4 rounded-xl ${w.level === "HIGH" ? "bg-red-50 border border-red-100" :
                            w.level === "MEDIUM" ? "bg-amber-50 border border-amber-100" : "bg-slate-50 border border-slate-100"}">
                <span class="material-symbols-outlined text-sm mt-0.5 ${w.level === "HIGH" ? "text-red-500" : w.level === "MEDIUM" ? "text-amber-500" : "text-slate-400"}"
                >error</span>
                <div>
                  <span class="text-[10px] font-bold ${w.level === "HIGH" ? "text-red-700" : w.level === "MEDIUM" ? "text-amber-700" : "text-slate-600"}">${w.level} — ${w.category}</span>
                  <p class="text-xs text-slate-700 mt-0.5">${w.message}</p>
                </div>
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}

      <!-- Basel III -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-6 mb-6">
        <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100">
          <h4 class="font-headline font-bold text-lg text-primary mb-5">Basel III Metrics</h4>
          <div class="space-y-4">
            ${[
              ["Capital Adequacy Ratio", data.basel_iii?.car, 8, "%"],
              ["Tier 1 Ratio",           data.basel_iii?.tier1_ratio, 6, "%"],
              ["LCR",                    data.basel_iii?.lcr, 100, "%"],
              ["NSFR",                   data.basel_iii?.nsfr, 100, "%"],
              ["Leverage Ratio",         data.basel_iii?.leverage_ratio, 3, "%"],
            ].map(([label, val, min, unit]) => {
              const ok  = val >= min;
              const pct = Math.min(100, (val / (min * 1.5)) * 100);
              return `
                <div class="flex items-center gap-3">
                  <span class="text-xs font-medium text-slate-600 w-44 flex-shrink-0">${label}</span>
                  <div class="flex-1 h-2 bg-slate-100 rounded-full overflow-hidden">
                    <div class="h-full rounded-full ${ok ? "bg-teal-500" : "bg-red-500"}" style="width:${pct}%"></div>
                  </div>
                  <span class="text-xs font-bold ${ok ? "text-teal-700" : "text-red-700"} w-14 text-right">${val}${unit}</span>
                </div>`;
            }).join("")}
          </div>
          <div class="mt-4 pt-4 border-t border-slate-100">
            <span class="text-xs font-bold ${data.basel_iii?.status === "COMPLIANT" ? "text-teal-700 bg-teal-50" : "text-red-700 bg-red-50"} px-3 py-1.5 rounded-full">
              ${data.basel_iii?.status || "—"}
            </span>
          </div>
        </div>

        <!-- Positions Table -->
        <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100">
          <h4 class="font-headline font-bold text-lg text-primary mb-5">Position Breakdown</h4>
          <div class="space-y-3">
            ${(data.positions || []).slice(0, 8).map(p => `
              <div class="flex items-center gap-3">
                <span class="font-mono font-bold text-sm text-primary w-14">${p.symbol}</span>
                <div class="flex-1 h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div class="h-full bg-gradient-to-r from-primary to-teal-500 rounded-full" style="width:${p.pct_of_portfolio}%"></div>
                </div>
                <span class="text-xs font-bold text-slate-600 w-12 text-right">${p.pct_of_portfolio}%</span>
              </div>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  } catch (e) {
    container.innerHTML = `<div class="flex flex-col items-center py-16 text-center">
      <span class="material-symbols-outlined text-4xl text-slate-300 mb-4">analytics</span>
      <p class="text-slate-500 font-semibold">Portfolio Risk Unavailable</p>
      <p class="text-xs text-slate-400 mt-1">Backend offline — start the server to load live data.</p>
    </div>`;
  }
}

/* ═══════════════════════════════════════════════════════
   REGULATORY REPORTS TAB
   ═══════════════════════════════════════════════════════ */

async function loadReportsTab() {
  const container = document.getElementById("reports-content");
  if (!container || container.dataset.loaded === "1") return;

  try {
    const scheduleData = await apiFetch("/compliance/schedule");
    const schedule     = scheduleData.schedule || [];

    container.innerHTML = `
      <div class="space-y-6">
        <!-- Report Cards -->
        <div class="grid grid-cols-1 md:grid-cols-3 gap-5">
          ${[
            { type: "SEC", label: "SEC Form 4 / Rule 606", icon: "gavel", color: "blue" },
            { type: "FINRA", label: "FINRA Surveillance", icon: "security", color: "purple" },
            { type: "BASEL", label: "Basel III Capital", icon: "account_balance", color: "teal" },
          ].map(r => `
            <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100">
              <div class="flex items-start justify-between mb-4">
                <div class="p-3 bg-slate-100 rounded-xl">
                  <span class="material-symbols-outlined text-primary">${r.icon}</span>
                </div>
                <span class="text-[10px] font-bold text-teal-700 bg-teal-50 px-2 py-1 rounded-full">Active</span>
              </div>
              <h4 class="font-headline font-bold text-primary mb-1">${r.label}</h4>
              <p class="text-xs text-slate-400 mb-4">Click to generate and download the latest compliance report.</p>
              <div class="flex gap-2">
                <button onclick="viewReport('${r.type}')"
                        class="flex-1 bg-slate-50 border border-slate-200 text-slate-700 py-2 rounded-xl text-xs font-semibold hover:bg-slate-100 transition-all">
                  Preview
                </button>
                <a href="${API_BASE}/compliance/report/${r.type}/pdf" target="_blank"
                   class="flex-1 bg-gradient-to-br from-primary to-primary-container text-white py-2 rounded-xl text-xs font-semibold text-center hover:opacity-90 transition-all flex items-center justify-center gap-1">
                  <span class="material-symbols-outlined text-sm">download</span> PDF
                </a>
              </div>
            </div>
          `).join("")}
        </div>

        <!-- Submission Schedule -->
        <div class="bg-white rounded-2xl p-6 shadow-sm border border-slate-100">
          <h4 class="font-headline font-bold text-xl text-primary mb-5">Submission Schedule</h4>
          <div class="space-y-4">
            ${schedule.map(s => {
              const urgency = s.days_remaining <= 3  ? "text-red-700 bg-red-50 border-red-100"
                            : s.days_remaining <= 14 ? "text-amber-700 bg-amber-50 border-amber-100"
                            :                          "text-teal-700 bg-teal-50 border-teal-100";
              return `
                <div class="flex items-center justify-between gap-4 p-4 bg-slate-50 rounded-xl">
                  <div>
                    <p class="font-bold text-sm text-primary">${s.report_type.replace(/_/g, " ")}</p>
                    <p class="text-xs text-slate-500">${s.description}</p>
                  </div>
                  <div class="text-right flex-shrink-0">
                    <p class="text-xs font-bold text-slate-600">${s.next_deadline?.slice(0, 10)}</p>
                    <span class="text-[10px] font-bold border px-2 py-0.5 rounded-full ${urgency}">${s.days_remaining}d remaining</span>
                  </div>
                </div>`;
            }).join("")}
          </div>
        </div>

        <!-- Report Preview Panel -->
        <div id="report-preview" class="hidden bg-white rounded-2xl p-6 shadow-sm border border-slate-100">
          <h4 class="font-headline font-bold text-xl text-primary mb-4" id="report-preview-title">Report Preview</h4>
          <pre id="report-preview-body" class="text-xs text-slate-600 bg-slate-50 rounded-xl p-4 overflow-auto max-h-96 font-mono leading-relaxed whitespace-pre-wrap"></pre>
        </div>
      </div>`;

    container.dataset.loaded = "1";
  } catch (e) {
    container.innerHTML = `<div class="flex flex-col items-center py-16 text-center">
      <span class="material-symbols-outlined text-4xl text-slate-300 mb-4">description</span>
      <p class="text-slate-500 font-semibold">Reports unavailable</p>
      <p class="text-xs text-slate-400 mt-1">Start the backend server to generate reports.</p>
    </div>`;
  }
}

window.viewReport = async function (type) {
  const panel = document.getElementById("report-preview");
  const title = document.getElementById("report-preview-title");
  const body  = document.getElementById("report-preview-body");
  if (!panel || !body) return;
  body.textContent = "Loading…";
  panel.classList.remove("hidden");
  if (title) title.textContent = type + " Compliance Report";
  try {
    const data = await apiFetch(`/compliance/report/${type}`);
    body.textContent = JSON.stringify(data.data, null, 2);
  } catch (e) {
    body.textContent = "Error: " + e.message;
  }
  panel.scrollIntoView({ behavior: "smooth", block: "start" });
};

/* ═══════════════════════════════════════════════════════
   HEADER BUTTONS
   ═══════════════════════════════════════════════════════ */

document.getElementById("gen-report-btn")?.addEventListener("click", () => {
  switchTab("reports");
});

document.getElementById("initiate-audit-btn")?.addEventListener("click", async () => {
  showToast("🔍 Initiating full audit — refreshing compliance data…", "info");
  await loadDashboardKPIs();
  await loadRecentAlerts();
  await loadAuditTrail();
  showToast("✅ Audit complete — dashboard refreshed.", "success");
});

document.getElementById("notif-btn")?.addEventListener("click", () => {
  switchTab("dashboard");
  document.getElementById("alerts-list")?.scrollIntoView({ behavior: "smooth" });
});

document.getElementById("fab-btn")?.addEventListener("click", () => {
  switchTab("trading");
  setTimeout(() => document.getElementById("symbol-search")?.focus(), 200);
});

/* ═══════════════════════════════════════════════════════
   INIT
   ═══════════════════════════════════════════════════════ */

window.addEventListener("DOMContentLoaded", async () => {
  startClock();
  switchTab("dashboard");
  initTradingChart();
  await loadDashboardKPIs();
  await loadRecentAlerts();
  await loadAuditTrail();
});
