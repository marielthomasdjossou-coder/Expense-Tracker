/* ===========================================================================
   Expense Tracker — frontend web (Vercel + Neon)
   =========================================================================== */

"use strict";

/* ---------------------------------------------------------------------------
   État global
   ------------------------------------------------------------------------- */
const state = {
  meta: null,
  currency: "XOF",
  view: "dashboard",
  period: "month",
  expenses: { sort: "date", dir: "DESC", items: [], total: 0 },
  anMonth: new Date().getMonth() + 1,
  anYear: new Date().getFullYear(),
  bdMonth: new Date().getMonth() + 1,
  bdYear: new Date().getFullYear(),
  editingId: null,
  charts: {},
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

/* ---------------------------------------------------------------------------
   API
   ------------------------------------------------------------------------- */
async function api(path, options = {}) {
  const res = await fetch("/api/" + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    throw new Error((data && data.error) || `Erreur ${res.status}`);
  }
  return data;
}

/* ---------------------------------------------------------------------------
   Formatage monétaire
   ------------------------------------------------------------------------- */
function currencyInfo(code) {
  const c = state.meta && state.meta.currencies[code];
  return c || { symbol: "F\u00a0CFA", decimals: 0, position: "suffix" };
}

function fmtMoney(value, code) {
  const c = currencyInfo(code || state.currency);
  const n = Number(value || 0);
  const formatted = new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: c.decimals,
    maximumFractionDigits: c.decimals,
  }).format(n);
  return c.position === "prefix" ? `${c.symbol}${formatted}` : `${formatted}\u00a0${c.symbol}`;
}

function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

function catColor(name) {
  const list = state.meta ? state.meta.categories : [];
  const idx = list.indexOf(name);
  const palette = (state.meta && state.meta.chart_palette) || ["#10b981", "#0ea5e9", "#6366f1"];
  return palette[idx >= 0 ? idx % palette.length : (name.length % palette.length)];
}

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

/* ---------------------------------------------------------------------------
   Toast + navigation
   ------------------------------------------------------------------------- */
let toastTimer = null;
function toast(message, kind = "success") {
  const el = $("#toast");
  el.textContent = message;
  el.className = "toast " + (kind === "error" ? "error" : "success");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
}

function setView(view) {
  state.view = view;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === "view-" + view));
  if (view === "dashboard") loadDashboard();
  if (view === "expenses") loadExpenses();
  if (view === "analytics") loadAnalytics();
  if (view === "budgets") loadBudgets();
  if (view === "settings") loadSettings();
}

$$(".nav-item").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));

/* ---------------------------------------------------------------------------
   Périodes
   ------------------------------------------------------------------------- */
function periodRange(period) {
  const now = new Date();
  const y = now.getFullYear(), m = now.getMonth();
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const lastDay = (yy, mm) => new Date(yy, mm + 1, 0).getDate();
  switch (period) {
    case "month":
      return { start: iso(new Date(y, m, 1)), end: iso(now), label: "Ce mois-ci" };
    case "lastmonth":
      return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m - 1, lastDay(y, m - 1))), label: "Mois dernier" };
    case "year":
      return { start: iso(new Date(y, 0, 1)), end: iso(now), label: "Cette année" };
    default:
      return { start: null, end: null, label: "Tout" };
  }
}

/* ---------------------------------------------------------------------------
   Tableau de bord
   ------------------------------------------------------------------------- */
async function loadDashboard() {
  const { start, end, label } = periodRange(state.period);
  $("#hero-period-label").textContent = label;
  try {
    const s = await api("summary" + qs({ start, end }));
    const c = currencyInfo(state.currency);
    $("#hero-amount").textContent = fmtMoney(s.amount, state.currency);

    // Delta
    const deltaEl = $("#hero-delta");
    if (s.delta_pct == null) {
      deltaEl.textContent = "Aucune période précédente à comparer";
    } else {
      const up = s.delta >= 0;
      const cls = up ? "up" : "down";
      const sign = up ? "+" : "";
      deltaEl.innerHTML =
        `${up ? "▲" : "▼"} ${sign}${fmtMoney(Math.abs(s.delta), state.currency)} ` +
        `<span class="${cls}">(${sign}${s.delta_pct.toFixed(1)} %)</span>`;
    }

    // Budget global
    const b = s.budget;
    const pct = b.amount > 0 ? Math.min((b.spent / b.amount) * 100, 100) : 0;
    const over = b.spent > b.amount;
    $("#hero-budget").innerHTML = `
      <div class="b-label">Budget mensuel global</div>
      <div class="b-title">${esc(b.has_global ? "Budget défini" : "Budget par défaut")} · ${MONTHS_SHORT[b.month - 1]} ${b.year}</div>
      <div class="bar-track"><div class="bar-fill ${over ? "over" : ""}" style="width:${pct.toFixed(1)}%"></div></div>
      <div class="b-meta"><span>${fmtMoney(b.spent, state.currency)} dépensés</span><span>${fmtMoney(b.amount, state.currency)}</span></div>`;

    // Cartes de stats
    const largest = s.largest ? fmtMoney(s.largest.amount, state.currency) : "—";
    $("#stat-grid").innerHTML = `
      ${statCard("Transactions", String(s.total), "sur la période")}
      ${statCard("Moyenne / jour", fmtMoney(s.avg_per_day, state.currency), `${s.total} opération(s)`) }
      ${statCard("Plus grosse dépense", largest, s.largest ? esc(s.largest.description) : "aucune")}
      ${statCard("Budget consommé", pct.toFixed(1) + " %", b.amount > 0 ? fmtMoney(b.amount - b.spent, state.currency) + " restants" : "—")}`;

    // Catégories
    const catEl = $("#dash-categories");
    const maxCat = Math.max(...s.top_categories.map((c) => c.total), 1);
    catEl.innerHTML = s.top_categories.length
      ? s.top_categories.map((c) => `
        <div class="rank-row">
          <span class="rank-dot" style="background:${catColor(c.category)}"></span>
          <div class="rank-main">
            <div class="rank-name">${esc(c.category)}</div>
            <div class="rank-bar"><span style="width:${((c.total / maxCat) * 100).toFixed(0)}%"></span></div>
          </div>
          <span class="rank-amount">${fmtMoney(c.total, state.currency)}</span>
        </div>`).join("")
      : `<div class="empty">Aucune dépense sur la période</div>`;

    // Récentes
    const recEl = $("#dash-recent");
    recEl.innerHTML = s.recent.length
      ? s.recent.map((r) => `
        <div class="rank-row">
          <span class="rank-dot" style="background:${catColor(r.category)}"></span>
          <div class="rank-main">
            <div class="rank-name">${esc(r.description)}</div>
            <div class="rank-sub">${esc(r.category)} · ${fmtDate(r.date)}</div>
          </div>
          <span class="rank-amount">${fmtMoney(r.amount, state.currency)}</span>
        </div>`).join("")
      : `<div class="empty">Aucune dépense récente</div>`;
  } catch (e) {
    $("#hero-amount").textContent = "—";
    toast(e.message, "error");
  }
}

function statCard(label, value, sub) {
  return `<div class="stat-card"><div class="s-label">${esc(label)}</div><div class="s-value">${esc(value)}</div><div class="s-sub">${esc(sub || "")}</div></div>`;
}

const MONTHS_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];

/* ---------------------------------------------------------------------------
   Dépenses
   ------------------------------------------------------------------------- */
function qs(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== null && v !== undefined && v !== "") q.set(k, v);
  });
  const s = q.toString();
  return s ? "?" + s : "";
}

async function loadExpenses() {
  const cat = $("#exp-category").value;
  const pay = $("#exp-payment").value;
  const month = $("#exp-month").value; // "YYYY-MM"
  const q = $("#exp-search").value;
  const params = {
    category: cat, payment_method: pay, q,
    sort: state.expenses.sort, dir: state.expenses.dir,
    limit: 1000,
  };
  if (month) {
    const [y, m] = month.split("-").map(Number);
    params.start = `${y}-${String(m).padStart(2, "0")}-01`;
    params.end = m === 12 ? `${y}-12-31` : `${y}-${String(m + 1).padStart(2, "0")}-01`;
  }
  try {
    const data = await api("expenses" + qs(params));
    state.expenses.items = data.items;
    state.expenses.total = data.total;
    renderExpensesTable();
  } catch (e) {
    toast(e.message, "error");
  }
}

function renderExpensesTable() {
  const tbody = $("#expenses-body");
  const items = state.expenses.items;
  tbody.innerHTML = items.length
    ? items.map((r) => `
      <tr>
        <td>${fmtDate(r.date)}</td>
        <td>${esc(r.description)}${r.note ? `<div class="muted" style="font-size:12px">${esc(r.note)}</div>` : ""}</td>
        <td><span class="cat-badge"><span class="c-dot" style="background:${catColor(r.category)}"></span>${esc(r.category)}</span></td>
        <td>${esc(r.payment_method)}</td>
        <td class="num">${fmtMoney(r.amount, state.currency)}</td>
        <td>
          <div class="row-actions">
            <button class="icon-btn" data-action="edit" data-id="${r.id}" title="Modifier">✏️</button>
            <button class="icon-btn danger" data-action="delete" data-id="${r.id}" title="Supprimer">🗑️</button>
          </div>
        </td>
      </tr>`).join("")
    : `<tr><td colspan="6"><div class="empty">Aucune dépense ne correspond à vos critères</div></td></tr>`;

  const total = items.reduce((s, r) => s + Number(r.amount), 0);
  $("#expenses-foot").innerHTML =
    `<span>${items.length} transaction(s) affichée(s) — total ${fmtMoney(total, state.currency)}</span>`;

  tbody.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.id);
      if (btn.dataset.action === "edit") openModal(id);
      else confirmDelete(id);
    });
  });
}

async function openModal(id) {
  state.editingId = id || null;
  $("#modal-title").textContent = id ? "Modifier la dépense" : "Nouvelle dépense";
  $("#f-id").value = id || "";
  if (id) {
    const row = state.expenses.items.find((r) => r.id === id);
    if (row) {
      $("#f-amount").value = row.amount;
      $("#f-date").value = row.date;
      $("#f-category").value = row.category;
      $("#f-payment").value = row.payment_method;
      $("#f-description").value = row.description;
      $("#f-note").value = row.note || "";
    }
  } else {
    $("#expense-form").reset();
    $("#f-date").value = new Date().toISOString().slice(0, 10);
  }
  $("#modal").hidden = false;
}

function closeModal() { $("#modal").hidden = true; state.editingId = null; }

async function confirmDelete(id) {
  if (!confirm("Supprimer définitivement cette dépense ?")) return;
  try {
    await api("expenses" + qs({ id }), { method: "DELETE" });
    toast("Dépense supprimée");
    loadExpenses();
  } catch (e) {
    toast(e.message, "error");
  }
}

async function submitExpense(e) {
  e.preventDefault();
  const payload = {
    amount: $("#f-amount").value,
    date: $("#f-date").value,
    category: $("#f-category").value,
    payment_method: $("#f-payment").value,
    description: $("#f-description").value,
    note: $("#f-note").value,
  };
  const id = $("#f-id").value;
  try {
    if (id) {
      payload.id = Number(id);
      await api("expenses", { method: "PUT", body: JSON.stringify(payload) });
      toast("Dépense mise à jour");
    } else {
      await api("expenses", { method: "POST", body: JSON.stringify(payload) });
      toast("Dépense ajoutée");
    }
    closeModal();
    loadExpenses();
  } catch (err) {
    toast(err.message, "error");
  }
}

function exportCSV() {
  const items = state.expenses.items;
  if (!items.length) { toast("Rien à exporter", "error"); return; }
  const head = ["date", "description", "category", "payment_method", "amount", "note"];
  const rows = items.map((r) => [r.date, r.description, r.category, r.payment_method, r.amount, r.note || ""]);
  const csv = [head, ...rows]
    .map((line) => line.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(";"))
    .join("\n");
  const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `expenses_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ---------------------------------------------------------------------------
   Analyses
   ------------------------------------------------------------------------- */
function fillMonthSelects() {
  const now = new Date();
  const years = [];
  for (let y = now.getFullYear(); y >= now.getFullYear() - 5; y--) years.push(y);
  ["an-year", "bd-year"].forEach((id) => {
    const el = $("#" + id);
    if (el.options.length) return;
    years.forEach((y) => el.add(new Option(String(y), String(y))));
    el.value = String(now.getFullYear());
  });
  ["an-month", "bd-month"].forEach((id) => {
    const el = $("#" + id);
    if (el.options.length) return;
    MONTHS_SHORT.forEach((m, i) => el.add(new Option(m, String(i + 1))));
  });
  $("#an-month").value = String(state.anMonth);
  $("#an-year").value = String(state.anYear);
  $("#bd-month").value = String(state.bdMonth);
  $("#bd-year").value = String(state.bdYear);
}

async function loadAnalytics() {
  state.anMonth = Number($("#an-month").value);
  state.anYear = Number($("#an-year").value);
  try {
    const d = await api("analytics" + qs({ month: state.anMonth, year: state.anYear }));
    drawDonut("chart-category", d.by_category.map((c) => c.category), d.by_category.map((c) => c.total), d.by_category.map((c) => catColor(c.category)));
    drawDonut("chart-payment", d.by_payment_method.map((p) => p.payment_method), d.by_payment_method.map((p) => p.total), ["#0ea5e9", "#6366f1", "#10b981", "#f59e0b", "#64748b"]);

    // Évolution mensuelle (12 derniers mois)
    const months = d.by_month.slice(-12);
    drawBar("chart-monthly", months.map((m) => MONTHS_SHORT[m.month - 1] + " " + String(m.year).slice(2)), months.map((m) => m.total));

    // Jour par jour
    drawBar("chart-daily", d.daily.map((x) => fmtDate(x.date)), d.daily.map((x) => x.total));

    // Top 5
    $("#an-top5").innerHTML = d.top5.length
      ? d.top5.map((r) => `
        <div class="rank-row">
          <span class="rank-dot" style="background:${catColor(r.category)}"></span>
          <div class="rank-main"><div class="rank-name">${esc(r.description)}</div><div class="rank-sub">${esc(r.category)} · ${fmtDate(r.date)}</div></div>
          <span class="rank-amount">${fmtMoney(r.amount, state.currency)}</span>
        </div>`).join("")
      : `<div class="empty">Aucune dépense ce mois-ci</div>`;
  } catch (e) {
    toast(e.message, "error");
  }
}

function drawDonut(canvasId, labels, values, colors) {
  const el = $("#" + canvasId);
  if (state.charts[canvasId]) state.charts[canvasId].destroy();
  if (!labels.length) { el.parentElement.innerHTML = `<div class="empty">Aucune donnée</div>`; return; }
  const mobile = window.innerWidth < 900;
  state.charts[canvasId] = new Chart(el, {
    type: "doughnut",
    data: { labels, datasets: [{ data: values, backgroundColor: colors, borderWidth: 2, borderColor: "#fff" }] },
    options: {
      plugins: { legend: { position: mobile ? "bottom" : "right", labels: { font: { size: 12 }, boxWidth: 12 } } },
      cutout: "62%",
    },
  });
}

function drawBar(canvasId, labels, values) {
  const el = $("#" + canvasId);
  if (state.charts[canvasId]) state.charts[canvasId].destroy();
  state.charts[canvasId] = new Chart(el, {
    type: "bar",
    data: { labels, datasets: [{ data: values, backgroundColor: "#059669", borderRadius: 6, maxBarThickness: 32 }] },
    options: {
      plugins: { legend: { display: false } },
      scales: {
        y: { ticks: { callback: (v) => fmtMoney(v, state.currency) } },
        x: { ticks: { maxRotation: 45, minRotation: 0 } },
      },
    },
  });
}

/* ---------------------------------------------------------------------------
   Budgets
   ------------------------------------------------------------------------- */
async function loadBudgets() {
  state.bdMonth = Number($("#bd-month").value);
  state.bdYear = Number($("#bd-year").value);
  try {
    const d = await api("budgets" + qs({ month: state.bdMonth, year: state.bdYear }));

    // Budget global
    const g = d.global;
    const globalHtml = g
      ? `
        <div class="bc-top"><div class="bc-name">Budget mensuel global</div>
          <span class="badge ${g.status.state}">${badgeLabel(g.status.state)}</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:${g.status.display_percent}%;background:${barColor(g.status.state)}"></div></div>
        <div class="bc-foot">
          <span>${fmtMoney(g.status.spent, state.currency)} / ${fmtMoney(g.amount, state.currency)} (${g.status.percent.toFixed(1)} %)</span>
          <span>${g.status.remaining > 0 ? "Reste " + fmtMoney(g.status.remaining, state.currency) : "Dépassé de " + fmtMoney(g.status.overrun, state.currency)}</span>
        </div>`
      : `<div class="empty">Aucun budget global défini pour ce mois.</div>`;

    $("#budget-global").innerHTML = `
      <div class="panel-head"><h2>Budget mensuel global</h2>
        <button class="btn btn-ghost" id="btn-del-global">Supprimer</button></div>
      ${globalHtml}
      <div class="bg-actions">
        <input type="number" id="global-budget-input" min="0" step="1000" placeholder="Montant du budget global" value="${g ? g.amount : ""}" />
        <button class="btn btn-primary" id="btn-save-global">💾 Enregistrer</button>
      </div>`;

    // Budgets par catégorie
    const listEl = $("#budget-list");
    const cats = state.meta.categories;
    listEl.innerHTML = cats.map((cat) => {
      const line = d.categories.find((c) => c.category === cat);
      if (line) {
        return budgetCard(cat, line);
      }
      return `
        <div class="budget-card">
          <div class="bc-top"><div class="bc-name">${esc(cat)}</div><span class="badge ok">Aucun budget</span></div>
          <div class="bg-actions" style="margin-top:10px">
            <input type="number" class="cat-budget-input" data-cat="${esc(cat)}" min="0" step="1000" placeholder="Montant" />
            <button class="btn btn-ghost btn-set-cat" data-cat="${esc(cat)}">Définir</button>
          </div>
        </div>`;
    }).join("");

    // Gestionnaires
    const delGlobal = $("#btn-del-global");
    if (delGlobal) delGlobal.addEventListener("click", () => deleteBudget("__GLOBAL__"));
    const saveGlobal = $("#btn-save-global");
    if (saveGlobal) saveGlobal.addEventListener("click", () => {
      const v = $("#global-budget-input").value;
      if (!v) return;
      saveBudget("__GLOBAL__", v);
    });
    $$(".btn-set-cat").forEach((b) => b.addEventListener("click", () => {
      const cat = b.dataset.cat;
      const input = document.querySelector(`.cat-budget-input[data-cat="${CSS.escape(cat)}"]`);
      if (input && input.value) saveBudget(cat, input.value);
    }));
    $$(".cat-budget-input").forEach((inp) => {
      const line = d.categories.find((c) => c.category === inp.dataset.cat);
      if (line) inp.value = line.amount;
    });
    $$(".btn-del-cat").forEach((b) => b.addEventListener("click", () => deleteBudget(b.dataset.cat)));
  } catch (e) {
    toast(e.message, "error");
  }
}

function budgetCard(cat, line) {
  const st = line.status;
  return `
    <div class="budget-card">
      <div class="bc-top">
        <div class="bc-name"><span class="c-dot" style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${catColor(cat)};margin-right:8px"></span>${esc(cat)}</div>
        <span class="badge ${st.state}">${badgeLabel(st.state)}</span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${st.display_percent}%;background:${barColor(st.state)}"></div></div>
      <div class="bc-foot">
        <span>${fmtMoney(st.spent, state.currency)} / ${fmtMoney(line.amount, state.currency)} (${st.percent.toFixed(1)} %)</span>
        <span>
          ${st.remaining > 0 ? "Reste " + fmtMoney(st.remaining, state.currency) : "Dépassé de " + fmtMoney(st.overrun, state.currency)}
          <button class="icon-btn danger btn-del-cat" data-cat="${esc(cat)}" title="Supprimer le budget" style="margin-left:8px">🗑️</button>
        </span>
      </div>
    </div>`;
}

function badgeLabel(s) {
  return { ok: "OK", warning: "75 % atteint", danger: "90 % atteint", exceeded: "Dépassé" }[s] || s;
}
function barColor(s) {
  return { ok: "#059669", warning: "#f59e0b", danger: "#f97316", exceeded: "#dc2626" }[s] || "#059669";
}

async function saveBudget(category, amount) {
  try {
    await api("budgets", {
      method: "POST",
      body: JSON.stringify({ category, amount, month: state.bdMonth, year: state.bdYear }),
    });
    toast("Budget enregistré");
    loadBudgets();
  } catch (e) {
    toast(e.message, "error");
  }
}

async function deleteBudget(category) {
  if (!confirm("Supprimer ce budget ?")) return;
  try {
    await api("budgets" + qs({ category, month: state.bdMonth, year: state.bdYear }), { method: "DELETE" });
    toast("Budget supprimé");
    loadBudgets();
  } catch (e) {
    toast(e.message, "error");
  }
}

/* ---------------------------------------------------------------------------
   Paramètres
   ------------------------------------------------------------------------- */
async function loadSettings() {
  try {
    const s = await api("settings");
    state.currency = s.currency;

    const curSel = $("#set-currency");
    curSel.innerHTML = "";
    Object.entries(state.meta.currencies).forEach(([code, info]) => {
      curSel.add(new Option(`${code} — ${info.name}`, code));
    });
    curSel.value = s.currency;
    $("#set-default-budget").value = s.default_budget || "";
    renderCategories(s.custom_categories);
  } catch (e) {
    toast(e.message, "error");
  }
}

function renderCategories(custom) {
  const el = $("#set-categories");
  el.innerHTML = custom.length
    ? custom.map((c) => `<span class="chip">${esc(c)} <button data-cat="${esc(c)}">✕</button></span>`).join("")
    : `<span class="muted">Aucune catégorie personnalisée</span>`;
  $$("#set-categories .chip button").forEach((b) =>
    b.addEventListener("click", () => {
      const updated = custom.filter((c) => c !== b.dataset.cat);
      renderCategories(updated);
      state._pendingCategories = updated;
    })
  );
  state._pendingCategories = custom.slice();
}

async function saveSettings() {
  const payload = {
    currency: $("#set-currency").value,
    default_budget: $("#set-default-budget").value || 0,
    custom_categories: state._pendingCategories || [],
  };
  try {
    await api("settings", { method: "PUT", body: JSON.stringify(payload) });
    state.currency = payload.currency;
    $("#settings-note").textContent = "✓ Paramètres enregistrés";
    setTimeout(() => { $("#settings-note").textContent = ""; }, 3000);
    toast("Paramètres enregistrés");
  } catch (e) {
    toast(e.message, "error");
  }
}

/* ---------------------------------------------------------------------------
   État du service
   ------------------------------------------------------------------------- */
async function checkHealth() {
  const el = $("#db-status");
  try {
    const h = await api("health");
    if (h.db) {
      el.classList.add("online");
      el.querySelector(".db-status-text").textContent = "Base connectée";
      $("#service-state").textContent = "✓ Base de données Neon connectée — service opérationnel.";
    } else {
      el.classList.add("offline");
      el.querySelector(".db-status-text").textContent = "Base non configurée";
      $("#service-state").textContent = "✗ Base non configurée : " + (h.db_error || "DATABASE_URL absent");
    }
  } catch (e) {
    el.classList.add("offline");
    el.querySelector(".db-status-text").textContent = "API injoignable";
    $("#service-state").textContent = "✗ " + e.message;
  }
}

/* ---------------------------------------------------------------------------
   Initialisation
   ------------------------------------------------------------------------- */
async function init() {
  // Remplit les sélecteurs de base avant tout.
  fillMonthSelects();
  try {
    state.meta = await api("meta");
    // Remplit les sélecteurs de dépense/modale.
    ["#f-category", "#exp-category"].forEach((sel) => {
      const el = $(sel);
      state.meta.categories.forEach((c) => el.add(new Option(c, c)));
    });
    ["#f-payment", "#exp-payment"].forEach((sel) => {
      const el = $(sel);
      state.meta.payment_methods.forEach((p) => el.add(new Option(p, p)));
    });
    // Mois pour le filtre des dépenses.
    const now = new Date();
    for (let y = now.getFullYear(); y >= now.getFullYear() - 3; y--) {
      for (let m = 12; m >= 1; m--) {
        $("#exp-month").add(new Option(MONTHS_SHORT[m - 1] + " " + y, `${y}-${String(m).padStart(2, "0")}`));
      }
    }
  } catch (e) {
    toast(e.message, "error");
  }

  checkHealth();
  loadSettings();
  loadDashboard();

  // Écouteurs
  $$(".seg button").forEach((b) => b.addEventListener("click", () => {
    $$(".seg button").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    state.period = b.dataset.period;
    loadDashboard();
  }));

  $("#btn-add-expense").addEventListener("click", () => openModal(null));
  $("#modal-close").addEventListener("click", closeModal);
  $("#btn-cancel").addEventListener("click", closeModal);
  $("#expense-form").addEventListener("submit", submitExpense);
  $("#btn-export").addEventListener("click", exportCSV);

  $("#exp-search").addEventListener("input", debounce(loadExpenses, 300));
  $("#exp-category").addEventListener("change", loadExpenses);
  $("#exp-payment").addEventListener("change", loadExpenses);
  $("#exp-month").addEventListener("change", loadExpenses);
  $$(".data-table th.sortable").forEach((th) => th.addEventListener("click", () => {
    const key = th.dataset.sort;
    if (state.expenses.sort === key) {
      state.expenses.dir = state.expenses.dir === "ASC" ? "DESC" : "ASC";
    } else {
      state.expenses.sort = key;
      state.expenses.dir = key === "amount" || key === "date" ? "DESC" : "ASC";
    }
    loadExpenses();
  }));

  $("#an-month").addEventListener("change", loadAnalytics);
  $("#an-year").addEventListener("change", loadAnalytics);
  $("#bd-month").addEventListener("change", loadBudgets);
  $("#bd-year").addEventListener("change", loadBudgets);

  $("#btn-save-settings").addEventListener("click", saveSettings);
  $("#btn-add-category").addEventListener("click", () => {
    const input = $("#set-new-category");
    const v = input.value.trim();
    if (!v) return;
    const cats = (state._pendingCategories || []).slice();
    if (!cats.includes(v)) cats.push(v);
    renderCategories(cats);
    input.value = "";
  });

  $("#modal").addEventListener("click", (e) => {
    if (e.target === $("#modal")) closeModal();
  });
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

document.addEventListener("DOMContentLoaded", init);

// Service worker (PWA) : rend l'application installable et disponible hors ligne.
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
