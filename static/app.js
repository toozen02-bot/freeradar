"use strict";

const PLATFORMS = {
  epic:      { name: "Epic Games", color: "#424242" },
  steam:     { name: "Steam",      color: "#1976d2" },
  gog:       { name: "GOG",        color: "#7b1fa2" },
  itch:      { name: "itch.io",    color: "#e53935" },
  indiegala: { name: "IndieGala",  color: "#ef6c00" },
  other:     { name: "Інші",       color: "#00897b" },
  // розділ «Промокоди»
  loot:      { name: "Ігровий лут", color: "#d81b60" },
  shop:      { name: "Магазини",    color: "#ffa000" },
  ai:        { name: "Офіційні тарифи", color: "#00acc1" },
  software:  { name: "Програми",    color: "#43a047" },
  referral:  { name: "Реферальні посилання", color: "#5e35b1" },
  web:       { name: "Знайдено в мережі",    color: "#f4511e" },
};
const KIND = { game: "Гра", dlc: "DLC", loot: "Ігровий лут", beta: "Бета-доступ",
               coupon: "Промокод магазину", deal: "Акції магазину", free_tier: "Безкоштовний тариф",
               referral: "Запрошення", found_code: "Код з мережі", article: "Стаття", software: "Ліцензія на програму" };
const CTA = { loot: "Отримати", beta: "Отримати", coupon: "До магазину", deal: "До акцій", free_tier: "Відкрити",
              software: "Отримати",
              referral: "Відкрити запрошення", found_code: "На сайт сервісу", article: "Читати" };
const ago = (iso) => {
  const d = Math.floor((Date.now() - new Date(iso)) / 86400e3);
  return d <= 0 ? "сьогодні" : d === 1 ? "вчора" : `${d} ${plural(d, "день", "дні", "днів")} тому`;
};

// Що показує кожна вкладка.
const isAi = (o) => o.platform === "ai" || o.category === "ai";
const TABS = {
  active:   (o) => o.section !== "codes" && o.status === "active",
  upcoming: (o) => o.section !== "codes" && o.status === "upcoming",
  codes:    (o) => o.section === "codes" && !isAi(o) && o.platform !== "software",
  ai:       (o) => o.section === "codes" && isAi(o),
  software: (o) => o.platform === "software",
};
const inTab = (o, tab) => TABS[tab](o);
const platformOf = (o) => (PLATFORMS[o.platform] ? o.platform : "other");
const LINK_CHECK = {
  ok:        { cls: "good", text: "Посилання працює" },
  protected: { cls: "good", text: "Сторінка існує (захист від ботів)" },
  unknown:   { cls: "warn", text: "Сайт не відповів на перевірку" },
};
const TRUST = {
  official:   { cls: "good", text: "Офіційний сайт" },
  partner:    { cls: "warn", text: "Перевірений партнер" },
  news:       { cls: "warn", text: "Технічне видання" },
  community:  { cls: "warn", text: "Пост спільноти" },
  unverified: { cls: "warn", text: "Неперевірений сайт" },
};

const STATIC = window.FR_STATIC === true;
if (STATIC) document.documentElement.classList.add("static");
const state = { offers: [], tab: "active", platform: "all", query: "", sort: "ending", meta: null };
const $ = (id) => document.getElementById(id);
const grid = $("grid");

const visitorId = localStorage.getItem("fr_visitor") || (() => {
  const id = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2)) ;
  localStorage.setItem("fr_visitor", id);
  return id;
})();
const voted = JSON.parse(localStorage.getItem("fr_voted") || "{}");
// Обране та «Забрав» зберігаються лише в цьому браузері.
const store = (key) => {
  const data = JSON.parse(localStorage.getItem(key) || "{}");
  return {
    has: (id) => !!data[id],
    toggle(id) { data[id] ? delete data[id] : (data[id] = Date.now()); localStorage.setItem(key, JSON.stringify(data)); return !!data[id]; },
  };
};
const favs = store("fr_favs");
const claimed = store("fr_claimed");
state.onlyFav = false;
state.hideClaimed = localStorage.getItem("fr_hide_claimed") === "1";

// ---------- утиліти ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (typeof u === "string" && u.startsWith("https://") ? u : null);
const plural = (n, one, few, many) => {
  const m10 = n % 10, m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
  return many;
};
const usd = (w) => { const m = /^\$\s?([\d.,]+)$/.exec(w || ""); return m ? parseFloat(m[1].replace(",", "")) : 0; };
const fmtDate = (iso) => new Date(iso).toLocaleString("uk-UA", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}

function countdown(iso) {
  let s = Math.max(0, Math.floor((new Date(iso) - Date.now()) / 1000));
  const d = Math.floor(s / 86400); s %= 86400;
  const h = Math.floor(s / 3600); s %= 3600;
  const m = Math.floor(s / 60); s %= 60;
  const pad = (x) => String(x).padStart(2, "0");
  return d > 0 ? `${d} д ${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(h)}:${pad(m)}:${pad(s)}`;
}

function animateNumber(el, to, fmt = (x) => x) {
  const from = Number(el.dataset.v || 0), start = performance.now(), dur = 900;
  el.dataset.v = to;
  const step = (t) => {
    const p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3);
    el.textContent = fmt(from + (to - from) * e);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

const ICON = {
  star: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" fill="currentColor"/></svg>',
  done: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="m5 12 5 5L20 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  copy: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M7 17 17 7M8 7h9v9" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="m5 12 5 5L20 7" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  warn: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M12 8v5m0 3h.01" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>',
  clock: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M12 7v5l3 2" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
  up: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M7 22V11M2 13v7a2 2 0 0 0 2 2h12.4a2 2 0 0 0 2-1.6l1.4-7A2 2 0 0 0 17.8 11H14V5a3 3 0 0 0-3-3L7 11" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>',
  down: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M17 2v11M22 11V4a2 2 0 0 0-2-2H7.6a2 2 0 0 0-2 1.6l-1.4 7A2 2 0 0 0 6.2 13H10v6a3 3 0 0 0 3 3l4-9" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>',
};

// ---------- відображення ----------
function timerHtml(o) {
  if (o.status === "upcoming" && o.start) {
    return `<span class="timer soon" data-until="${esc(o.start)}" data-prefix="Старт через ">${ICON.clock}<span></span></span>`;
  }
  if (o.end) {
    const urgent = new Date(o.end) - Date.now() < 86400e3 ? " urgent" : "";
    return `<span class="timer${urgent}" data-until="${esc(o.end)}" data-prefix="Залишилось ">${ICON.clock}<span></span></span>`;
  }
  return "";
}

function priceHtml(o) {
  if (o.section !== "codes") {
    return `<div class="price">
      <span class="free">${o.status === "upcoming" ? "Скоро безкоштовно" : "Безкоштовно"}</span>
      ${o.worth ? `<s>${esc(o.worth)}</s>` : ""}
    </div>`;
  }
  if (o.code) {
    return `<div class="codebox">
      <code>${esc(o.code)}</code>
      <button class="copy" type="button" data-code="${esc(o.code)}">${ICON.copy}<span>Копіювати</span></button>
    </div>${o.discount ? `<div class="price"><span class="free">${esc(o.discount)}</span></div>` : ""}`;
  }
  if (o.kind === "referral" || o.kind === "article") {
    const what = o.kind === "referral" ? "Посилання веде на офіційний домен" : "Стаття про знижки й безкоштовний доступ";
    return `<div class="price"><span class="free">${esc(o.store || "")}</span></div><div class="hint">${what}</div>`;
  }
  const label = o.discount || (o.kind === "beta" ? "Безкоштовний ключ" : "Безкоштовно");
  const hint = o.kind === "loot" || o.kind === "beta"
    ? (o.trust === "partner" ? "Код видається на сайті партнера після входу" : "Забирається на офіційній сторінці")
    : (o.store ? `Офіційний сайт ${esc(o.store)}` : "");
  return `<div class="price"><span class="free">${esc(label)}</span>${o.worth ? `<s>${esc(o.worth)}</s>` : ""}</div>
    ${hint ? `<div class="hint">${hint}</div>` : ""}`;
}

function stepsHtml(o) {
  if (!o.instructions) return "";
  const steps = o.instructions.split("\n").filter(Boolean).slice(0, 6);
  const en = o.source === "GamerPower" ? " (англ.)" : "";
  const head = o.kind === "referral" ? "Важливо перед активацією" : `Як отримати${en}`;
  return `<details class="steps"><summary>${head}</summary>
    <ol>${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></details>`;
}

function cardHtml(o, i) {
  const p = PLATFORMS[o.platform] || PLATFORMS.other;
  const url = safeUrl(o.url);
  const img = safeUrl(o.image);
  const link = LINK_CHECK[o.link_status] || LINK_CHECK.unknown;
  const trust = TRUST[o.trust] || { cls: "warn", text: "Невідоме джерело" };
  const rel = o.reliability;
  const relLabel = rel >= 75 ? "висока" : rel >= 50 ? "середня" : "низька";
  const my = voted[o.id];
  const initials = esc(o.title.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase());
  const kind = KIND[o.kind] || "Гра";
  const isCode = o.section === "codes";
  const checked = o.checked_at ? ` · перевірено ${new Date(o.checked_at).toLocaleTimeString("uk-UA", { hour: "2-digit", minute: "2-digit" })}` : "";
  let endText = o.status === "upcoming"
    ? (o.start ? `Безкоштовно з ${fmtDate(o.start)}` : "Скоро")
    : (o.end ? `До ${fmtDate(o.end)}` : "Термін дивіться на сторінці магазину");
  if (isCode && !o.end) {
    endText = o.verified ? `Умови звірено ${new Date(o.verified).toLocaleDateString("uk-UA")}; актуальні — на сайті` : "Безстроково або поки є коди";
  }
  const fromWeb = ["referral", "found_code", "article"].includes(o.kind);
  if (fromWeb) {
    endText = `${o.posted ? "Опубліковано " + ago(o.posted) : "Дата невідома"} · ${o.source_domain || ""}`;
  }
  const srcUrl = safeUrl(o.source_url);
  const sourceLink = fromWeb && srcUrl && o.kind !== "article"
    ? `<a class="srclink" href="${esc(srcUrl)}" target="_blank" rel="noopener noreferrer">Де знайдено: ${esc(o.source)} · ${esc(o.source_domain || "")} ↗</a>` : "";
  const webWarn = fromWeb
    ? `<span class="check warn">${ICON.warn}${o.kind === "article" ? "Перевіряйте умови в першоджерелі" : "Знайдено в мережі — не перевірено"}</span>` : "";
  const brand = isCode && o.color ? `style="--brand:${esc(o.color)}"` : "";
  const placeholder = isCode && o.store
    ? `<div class="placeholder brand" ${brand}><span>${esc(o.store)}</span></div>`
    : `<div class="placeholder">${initials}</div>`;
  const cta = CTA[o.kind] || (o.status === "upcoming" ? "Переглянути" : "Забрати");

  return `
  <article class="card${claimed.has(o.id) ? " claimed" : ""}" style="--c:${p.color};animation-delay:${Math.min(i, 12) * 45}ms" data-id="${esc(o.id)}">
    <div class="media">
      <div class="quick">
        <button class="qbtn fav${favs.has(o.id) ? " on" : ""}" type="button" title="В обране">${ICON.star}</button>
        <button class="qbtn got${claimed.has(o.id) ? " on" : ""}" type="button" title="Позначити «Забрав»">${ICON.done}</button>
      </div>
      ${claimed.has(o.id) ? '<span class="badge-claimed">ЗАБРАВ ✓</span>' : ""}
      ${img ? `<img src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" data-initials="${initials}">`
            : placeholder}
      <span class="badge-platform"><span class="dot"></span>${esc(p.name)}</span>
      ${o.is_new ? '<span class="badge-new">НОВЕ</span>' : ""}
      ${timerHtml(o)}
    </div>
    <div class="body">
      <div>
        <h3 class="title" title="${esc(o.title)}">${esc(o.title)}</h3>
        <div class="meta">${kind} · ${esc(o.source)}${checked}</div>
      </div>
      ${priceHtml(o)}
      <div class="meta">${esc(endText)}</div>
      <div class="checks">
        <span class="check ${trust.cls}">${trust.cls === "good" ? ICON.check : ICON.warn}${trust.text}</span>
        <span class="check ${link.cls}">${link.cls === "good" ? ICON.check : ICON.warn}${link.text}</span>
        ${webWarn}
      </div>
      ${o.description && isCode && o.source !== "GamerPower" ? `<p class="desc">${esc(o.description)}</p>` : ""}
      ${sourceLink}
      ${stepsHtml(o)}
      <div class="trust">
        <div class="trust-head"><span>Надійність: ${relLabel}</span><span>${rel}%</span></div>
        <div class="trust-bar"><span style="width:${rel}%"></span></div>
      </div>
      <div class="actions">
        ${url ? `<a class="btn-claim${o.status === "upcoming" ? " upcoming" : ""}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">
                   ${cta} ${ICON.arrow}</a>` : ""}
        <button class="vote up${my === 1 ? " voted" : ""}" data-vote="1" title="Працює" type="button" ${my ? "disabled" : ""}>${ICON.up}<span>${o.votes_up}</span></button>
        <button class="vote down${my === -1 ? " voted" : ""}" data-vote="-1" title="Не працює" type="button" ${my ? "disabled" : ""}>${ICON.down}<span>${o.votes_down}</span></button>
      </div>
    </div>
  </article>`;
}

function filtered() {
  const q = state.query.trim().toLowerCase();
  let list = state.offers.filter((o) => inTab(o, state.tab)
    && (state.platform === "all" || platformOf(o) === state.platform)
    && (!state.onlyFav || favs.has(o.id))
    && (!state.hideClaimed || !claimed.has(o.id))
    && (!q || o.title.toLowerCase().includes(q) || (o.store || "").toLowerCase().includes(q)));
  const end = (o) => (state.tab === "upcoming" ? o.start : o.end) || "9999";
  const sorters = {
    // без дати закінчення — свіжіші знахідки першими
    ending: (a, b) => end(a).localeCompare(end(b)) || (b.posted || "").localeCompare(a.posted || ""),
    reliable: (a, b) => b.reliability - a.reliability,
    worth: (a, b) => usd(b.worth) - usd(a.worth),
    new: (a, b) => b.first_seen.localeCompare(a.first_seen),
  };
  return list.sort(sorters[state.sort]);
}

function renderChips() {
  const counts = {};
  state.offers.filter((o) => inTab(o, state.tab)).forEach((o) => {
    const k = platformOf(o);
    counts[k] = (counts[k] || 0) + 1;
  });
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const chips = [`<button class="chip${state.platform === "all" ? " active" : ""}" data-platform="all" type="button">Усі · ${total}</button>`];
  for (const [k, p] of Object.entries(PLATFORMS)) {
    if (!counts[k]) continue;
    chips.push(`<button class="chip${state.platform === k ? " active" : ""}" data-platform="${k}" style="--c:${p.color}" type="button"><span class="dot"></span>${esc(p.name)} · ${counts[k]}</button>`);
  }
  $("chips").innerHTML = chips.join("");
}

function renderWebStats() {
  const box = $("webstats");
  const w = state.meta && state.meta.web_search;
  if (!["codes", "ai"].includes(state.tab) || !w || !w.hits) { box.hidden = true; return; }
  const on = w.sources_enabled || {};
  const src = Object.entries(on).map(([n, en]) =>
    `<span class="ws-src${en ? "" : " off"}">${esc(n)}${en ? "" : " · вимкнено"}</span>`).join("");
  box.hidden = false;
  box.innerHTML = `
    <div class="ws-head"><span class="pulse"></span><b>Пошук у мережі</b> за останні ${state.meta.web_days || 30} днів</div>
    <div class="ws-nums">
      <span><b>${w.hits}</b> постів і статей переглянуто</span>
      <span class="bad"><b>${w.rejected_scam}</b> шахрайських відкинуто</span>
      <span><b>${w.referrals}</b> запрошень</span>
      <span><b>${w.codes}</b> кодів</span>
      <span><b>${w.articles}</b> статей</span>
    </div>
    <div class="ws-srcs">${src}</div>
    ${!on["Reddit"] || !on["Brave Search"] || !on["Telegram"]
      ? '<div class="ws-tip">Найбільше кодів і запрошень люди публікують у Reddit і Telegram. Додайте ключі Reddit/Brave або список Telegram-каналів у файл .env, щоб знаходити більше.</div>' : ""}`;
}

function render() {
  renderChips();
  renderWebStats();
  const list = filtered();
  if (!list.length) {
    grid.innerHTML = `<div class="empty"><strong>${state.offers.length ? "Нічого не знайдено" : "Поки що порожньо"}</strong>
      ${state.offers.length ? "Спробуйте інший фільтр або пошук." : "Радар сканує магазини. Перше оновлення триває до хвилини."}</div>`;
    return;
  }
  grid.innerHTML = list.map(cardHtml).join("");
  tick();
}

function renderStats() {
  const active = state.offers.filter((o) => inTab(o, "active"));
  const upcoming = state.offers.filter((o) => inTab(o, "upcoming"));
  const codes = state.offers.filter((o) => inTab(o, "codes"));
  const ai = state.offers.filter((o) => inTab(o, "ai"));
  const soft = state.offers.filter((o) => inTab(o, "software"));
  const worth = active.reduce((s, o) => s + usd(o.worth), 0);
  const rej = state.meta ? Object.values(state.meta.rejected || {}).reduce((a, b) => a + b, 0) : 0;
  animateNumber($("statActive"), active.length, (x) => Math.round(x));
  animateNumber($("statWorth"), worth, (x) => "$" + Math.round(x));
  animateNumber($("statCodes"), codes.length + ai.length + soft.length, (x) => Math.round(x));
  $("tabAiCount").textContent = ai.length;
  $("tabSoftCount").textContent = soft.length;
  animateNumber($("statRejected"), rej, (x) => Math.round(x));
  $("tabActiveCount").textContent = active.length;
  $("tabUpcomingCount").textContent = upcoming.length;
  $("tabCodesCount").textContent = codes.length;

  if (state.meta) {
    const mins = Math.max(0, Math.round((Date.now() - new Date(state.meta.finished_at)) / 60000));
    $("updated").textContent = mins < 1 ? "Оновлено щойно" : `Оновлено ${mins} ${plural(mins, "хвилину", "хвилини", "хвилин")} тому`;
    $("sources").innerHTML = Object.entries(state.meta.sources || {}).map(([name, s]) => {
      const cls = s.error ? " err" : s.disabled ? " off" : "";
      const val = s.error ? "недоступно" : s.disabled ? "вимкнено (додайте ключі в .env)" : s.count;
      return `<span class="src${cls}" title="${esc(s.error || "")}"><i></i>${esc(name)}: ${val}</span>`;
    }).join("")
      + `<span class="src"><i></i>Безпека: білий список доменів${state.meta.safe_browsing ? " + Google Safe Browsing" : ""}</span>`
      + `<span class="src${state.botEnabled ? "" : " off"}"><i></i>Telegram-бот: ${state.botEnabled ? "працює" : "вимкнено (додайте токен у .env)"}</span>`;
  }
}

function tick() {
  document.querySelectorAll(".timer[data-until]").forEach((t) => {
    t.lastElementChild.textContent = t.dataset.prefix + countdown(t.dataset.until);
  });
}

// ---------- дані ----------
async function load({ quiet = false } = {}) {
  if (!quiet && !state.offers.length && !STATIC) grid.innerHTML = Array(8).fill('<div class="skeleton"></div>').join("");
  try {
    // Статична версія (GitHub Pages) читає файл, серверна — API.
    const r = await fetch(STATIC ? `data/offers.json?t=${Date.now()}` : "/api/offers", { cache: "no-store" });
    const data = await r.json();
    state.offers = data.offers;
    state.meta = data.last_refresh;
    state.botEnabled = data.bot_enabled;
    renderStats();
    render();
    if (state.meta) checkNew();
    if (!state.meta) setTimeout(() => load({ quiet: true }), 4000); // перше оновлення ще йде
  } catch (e) {
    grid.innerHTML = '<div class="empty"><strong>Сервер не відповідає</strong>Перевірте, що програма запущена (run.bat).</div>';
  }
}

async function manualRefresh() {
  const btn = $("refreshBtn");
  if (STATIC) {  // на безкоштовному хостингу дані оновлює GitHub Actions щогодини
    btn.classList.add("loading");
    await load({ quiet: true });
    btn.classList.remove("loading");
    return toast("Дані оновлюються автоматично щогодини. Показано найсвіжіші");
  }
  btn.disabled = true; btn.classList.add("loading");
  $("updated").textContent = "Сканую магазини…";
  try {
    const r = await fetch("/api/refresh", { method: "POST" });
    const s = await r.json();
    await load({ quiet: true });
    const rej = Object.values(s.rejected || {}).reduce((a, b) => a + b, 0);
    toast(`Готово: ${s.shown} пропозицій, відкинуто ${rej}`);
  } catch (e) {
    toast("Не вдалося оновити. Перевірте інтернет.");
  } finally {
    btn.disabled = false; btn.classList.remove("loading");
  }
}

async function vote(card, value) {
  const id = card.dataset.id;
  try {
    const r = await fetch(`/api/offers/${id}/vote`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Visitor-Id": visitorId },
      body: JSON.stringify({ value }),
    });
    const data = await r.json();
    voted[id] = value;
    localStorage.setItem("fr_voted", JSON.stringify(voted));
    if (!r.ok) return toast(data.error || "Помилка");
    const o = state.offers.find((x) => x.id === id);
    Object.assign(o, data);
    card.querySelector(".vote.up span").textContent = data.votes_up;
    card.querySelector(".vote.down span").textContent = data.votes_down;
    card.querySelectorAll(".vote").forEach((b) => (b.disabled = true));
    card.querySelector(`.vote.${value > 0 ? "up" : "down"}`).classList.add("voted");
    toast(value > 0 ? "Дякуємо! Позначено як робоче" : "Дякуємо за сигнал, перевіримо");
  } catch (e) {
    toast("Не вдалося надіслати голос");
  }
}

// ---------- події ----------
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  state.tab = t.dataset.tab;
  state.platform = "all";
  render();
}));
$("chips").addEventListener("click", (e) => {
  const c = e.target.closest(".chip");
  if (c) { state.platform = c.dataset.platform; render(); }
});
$("search").addEventListener("input", (e) => { state.query = e.target.value; render(); });
$("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
$("refreshBtn").addEventListener("click", manualRefresh);
async function copyCode(btn) {
  const code = btn.dataset.code;
  try {
    await navigator.clipboard.writeText(code);
  } catch {
    const t = Object.assign(document.createElement("textarea"), { value: code });
    document.body.append(t); t.select(); document.execCommand("copy"); t.remove();
  }
  btn.classList.add("done");
  btn.lastElementChild.textContent = "Скопійовано";
  setTimeout(() => { btn.classList.remove("done"); btn.lastElementChild.textContent = "Копіювати"; }, 1800);
  toast(`Код ${code} скопійовано. Вставте його на сайті магазину`);
}

grid.addEventListener("click", (e) => {
  const c = e.target.closest(".copy");
  if (c) return copyCode(c);
  const q = e.target.closest(".qbtn");
  if (q) {
    const id = q.closest(".card").dataset.id;
    if (q.classList.contains("fav")) {
      toast(favs.toggle(id) ? "Додано в обране ★" : "Прибрано з обраного");
    } else {
      toast(claimed.toggle(id) ? "Позначено «Забрав» ✓" : "Позначку знято");
    }
    return render();
  }
  const b = e.target.closest(".vote");
  if (b && !b.disabled) vote(b.closest(".card"), Number(b.dataset.vote));
});
grid.addEventListener("pointermove", (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  const r = card.getBoundingClientRect();
  card.style.setProperty("--mx", `${e.clientX - r.left}px`);
  card.style.setProperty("--my", `${e.clientY - r.top}px`);
});
// Зображення не завантажилось — показуємо ініціали.
grid.addEventListener("error", (e) => {
  const img = e.target;
  if (img.tagName !== "IMG") return;
  const ph = document.createElement("div");
  ph.className = "placeholder";
  ph.textContent = img.dataset.initials || "?";
  img.replaceWith(ph);
}, true);

// ---------- обране / забране ----------
function syncToggles() {
  $("favBtn").setAttribute("aria-pressed", state.onlyFav);
  $("hideBtn").setAttribute("aria-pressed", state.hideClaimed);
}
$("favBtn").addEventListener("click", () => { state.onlyFav = !state.onlyFav; syncToggles(); render(); });
$("hideBtn").addEventListener("click", () => {
  state.hideClaimed = !state.hideClaimed;
  localStorage.setItem("fr_hide_claimed", state.hideClaimed ? "1" : "0");
  syncToggles(); render();
});
syncToggles();

// ---------- сповіщення браузера про нові роздачі ----------
const NOTIFY_KINDS = new Set(["game", "dlc", "loot", "beta", "software", "coupon", "referral", "found_code"]);
const notifyOn = () => localStorage.getItem("fr_notify") === "1" && "Notification" in window
  && Notification.permission === "granted";

function syncNotifyBtn() {
  $("notifyBtn").classList.toggle("on", notifyOn());
  $("notifyBtn").title = notifyOn() ? "Сповіщення увімкнено (натисніть, щоб вимкнути)" : "Увімкнути сповіщення про нові роздачі";
}

$("notifyBtn").addEventListener("click", async () => {
  if (!("Notification" in window)) return toast("Цей браузер не підтримує сповіщення");
  if (notifyOn()) {
    localStorage.setItem("fr_notify", "0");
    toast("Сповіщення вимкнено");
  } else {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return toast("Браузер не дозволив сповіщення");
    localStorage.setItem("fr_notify", "1");
    toast("Сповіщу про нові роздачі, поки сторінка відкрита");
  }
  syncNotifyBtn();
});

function checkNew() {
  const seen = new Set(JSON.parse(localStorage.getItem("fr_seen") || "[]"));
  const fresh = state.offers.filter((o) => !seen.has(o.id) && NOTIFY_KINDS.has(o.kind) && o.status !== "upcoming");
  localStorage.setItem("fr_seen", JSON.stringify(state.offers.map((o) => o.id)));
  if (!seen.size || !fresh.length || !notifyOn()) return; // перший візит — лише запам'ятовуємо
  const n = new Notification(`FreeRadar: ${fresh.length} ${plural(fresh.length, "нова роздача", "нові роздачі", "нових роздач")}`, {
    body: fresh.slice(0, 4).map((o) => "• " + o.title).join("\n"),
    tag: "freeradar-new",
  });
  n.onclick = () => { window.focus(); n.close(); };
}
syncNotifyBtn();

// ---------- ефект хвилі (ripple), як у Material Design 2016 ----------
const RIPPLE = ".btn-claim, .fab, .tab, .chip, .toggle, .copy, .vote, .qbtn, .icon-btn";
document.addEventListener("pointerdown", (e) => {
  const el = e.target.closest(RIPPLE);
  if (!el || el.disabled) return;
  el.classList.add("ripple-host");
  const r = el.getBoundingClientRect();
  const size = Math.max(r.width, r.height);
  const wave = document.createElement("span");
  wave.className = "ripple";
  Object.assign(wave.style, { width: `${size}px`, height: `${size}px`,
    left: `${e.clientX - r.left - size / 2}px`, top: `${e.clientY - r.top - size / 2}px` });
  el.append(wave);
  wave.addEventListener("animationend", () => wave.remove());
});

setInterval(tick, 1000);
setInterval(() => load({ quiet: true }), 5 * 60 * 1000);
setInterval(() => state.meta && renderStats(), 60 * 1000);
load();
