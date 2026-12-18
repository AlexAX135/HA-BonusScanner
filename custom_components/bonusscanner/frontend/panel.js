// BonusScanner-paneel voor de zijbalk van Home Assistant.
// Vanilla web component, geen build-stap nodig.

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const slugify = (v) =>
  String(v ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

const euro = (v) =>
  typeof v === "number" ? v.toLocaleString("nl-NL", { style: "currency", currency: "EUR" }) : "";

const AUTO = "__auto__";

// Winkels: kleur van de tegel, website (favicon als laatste redmiddel),
// icoon uit Custom Brand Icons (phu:, als dat geïnstalleerd is) en meegeleverde
// Simple Icons-SVG (CC0, zie icons/README.md).
const ICON_BASE = new URL("./icons/", import.meta.url).href;
const STORES = {
  "albert heijn": { domain: "www.ah.nl", color: "#04ace6", bundled: "albert_heijn" },
  jumbo: { domain: "www.jumbo.com", color: "#eeb717" },
  lidl: { domain: "www.lidl.nl", color: "#0050aa", phu: "phu:lidl", bundled: "lidl" },
  aldi: { domain: "www.aldi.nl", color: "#2490d7", phu: "phu:aldi-nord", bundled: "aldi" },
  plus: { domain: "www.plus.nl", color: "#e2001a" },
  dirk: { domain: "www.dirk.nl", color: "#d2001e" },
  hoogvliet: { domain: "www.hoogvliet.com", color: "#003d7c" },
  dekamarkt: { domain: "www.dekamarkt.nl", color: "#e30613" },
  vomar: { domain: "www.vomar.nl", color: "#e2001a" },
  spar: { domain: "www.spar.nl", color: "#00843d" },
  etos: { domain: "www.etos.nl", color: "#1d1d6b" },
  kruidvat: { domain: "www.kruidvat.nl", color: "#e30613" },
  action: { domain: "www.action.com", color: "#0071ce" },
  "gall & gall": { domain: "www.gall.nl", color: "#7b1e3a" },
  makro: { domain: "www.makro.nl", color: "#003e7e" },
};

const storeInfo = (name) => STORES[String(name || "").toLowerCase()] || { domain: null, color: "#757575" };

const initials = (name) =>
  String(name || "?")
    .split(/[\s&]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");

// Is de icon-set van Custom Brand Icons (phu:) in de frontend geladen?
const hasPhu = () => Boolean(window.customIconsets?.phu || window.customIcons?.phu);

// Volgorde: eigen SVG/PNG in /config/www/bonusscanner/ > phu:-icoon > meegeleverde
// Simple Icons-SVG > favicon van de winkel > gekleurde beginletters.
const logoSources = (name, phuAvailable) => {
  const slug = slugify(name);
  const { domain, bundled } = storeInfo(name);
  const list = [`/local/bonusscanner/${slug}.svg`, `/local/bonusscanner/${slug}.png`];
  if (phuAvailable) return list;
  if (bundled) list.push(`${ICON_BASE}${bundled}.svg`);
  if (domain) list.push(`https://${domain}/apple-touch-icon.png`, `https://${domain}/favicon.ico`);
  return list;
};

const logoHtml = (name, size = 32) => {
  const info = storeInfo(name);
  const phu = info.phu && hasPhu() ? info.phu : null;
  const sources = logoSources(name, Boolean(phu));
  const base = phu
    ? `<ha-icon class="brand" icon="${esc(phu)}"></ha-icon>`
    : `<span class="initials">${esc(initials(name))}</span>`;
  return `<span class="logo" style="width:${size}px;height:${size}px;--logo-color:${info.color};--mdc-icon-size:${Math.round(size * 0.7)}px">
      ${base}
      <img alt="" data-sources="${esc(JSON.stringify(sources.slice(1)))}" src="${esc(sources[0])}">
    </span>`;
};

// ---- Aanbiedingsperiode ----
const DAY = 86400000;
const todayLocal = () => {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
};
const parseDate = (v) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v || "");
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
};
const fmtDay = (d) => d.toLocaleDateString("nl-NL", { weekday: "short", day: "numeric", month: "short" });

// Geeft { upcoming, label, urgent } voor een aanbieding.
export const period = (hit, today = todayLocal()) => {
  const from = parseDate(hit.valid_from);
  const until = parseDate(hit.valid_until);
  if (from && from > today) return { upcoming: true, label: `vanaf ${fmtDay(from)}`, urgent: false };
  if (!from && !until && hit.week === "volgende") return { upcoming: true, label: "volgende week", urgent: false };
  if (until) {
    const days = Math.round((until - today) / DAY);
    if (days <= 0) return { upcoming: false, label: "laatste dag", urgent: true };
    if (days === 1) return { upcoming: false, label: "nog t/m morgen", urgent: true };
    return { upcoming: false, label: `nog ${days} dagen · t/m ${fmtDay(until)}`, urgent: false };
  }
  if (hit.week === "volgende") return { upcoming: true, label: "volgende week", urgent: false };
  return { upcoming: false, label: "deze week", urgent: false };
};

class BonusscannerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "keyword";
    this._store = "";
    this._query = "";
    this._target = AUTO;
    this._data = null;
    this._error = null;
    this._busy = false;
    this._added = new Set();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
  }

  set narrow(narrow) {
    this._narrow = narrow;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = narrow;
  }

  set panel(_panel) {}

  async _load(refresh = false) {
    this._busy = true;
    this._render();
    try {
      this._data = await this._hass.callWS({ type: refresh ? "bonusscanner/refresh" : "bonusscanner/deals" });
      this._error = null;
    } catch (err) {
      this._error = err?.message || String(err);
    }
    this._busy = false;
    this._render();
  }

  _todoLists() {
    return Object.keys(this._hass?.states || {})
      .filter((id) => id.startsWith("todo."))
      .sort();
  }

  _name(entityId) {
    return this._hass.states[entityId]?.attributes?.friendly_name || entityId;
  }

  _targetFor(hit, entry) {
    if (this._target !== AUTO) return this._target;
    const perStore = `todo.${slugify(hit.store)}`;
    if (this._hass.states[perStore]) return perStore;
    return entry.todo_entities[0] || this._todoLists()[0] || null;
  }

  async _add(hit, entry, key) {
    const target = this._targetFor(hit, entry);
    if (!target) {
      this._toast("Geen to-do-lijst gevonden om aan toe te voegen.");
      return;
    }
    const parts = ["1×", hit.store, hit.deal_text || "aanbieding"];
    if (hit.valid_until) parts.push(`t/m ${hit.valid_until}`);
    const data = { item: hit.title, description: parts.join(" · ") };
    try {
      if (hit.valid_until) {
        // Einddatum van de aanbieding als vervaldatum; niet elke lijst ondersteunt dat.
        try {
          await this._hass.callService("todo", "add_item", { ...data, due_date: hit.valid_until.slice(0, 10) }, { entity_id: target });
        } catch (_err) {
          await this._hass.callService("todo", "add_item", data, { entity_id: target });
        }
      } else {
        await this._hass.callService("todo", "add_item", data, { entity_id: target });
      }
      this._added.add(key);
      this._toast(`Op ${this._name(target)} gezet`);
      this._render();
    } catch (err) {
      this._toast(`Toevoegen mislukt: ${err?.message || err}`);
    }
  }

  async _setKeywords(entryId, keywords) {
    try {
      this._data = await this._hass.callWS({ type: "bonusscanner/set_keywords", entry_id: entryId, keywords });
      this._render();
    } catch (err) {
      this._toast(`Opslaan mislukt: ${err?.message || err}`);
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  _allHits(entry) {
    return this._tab === "keyword" ? entry.keyword_hits : entry.list_hits;
  }

  _visibleHits(entry) {
    const q = this._query.trim().toLowerCase();
    return this._allHits(entry).filter(
      (h) => (!this._store || h.store === this._store) && (!q || `${h.title} ${h.store} ${h.match || ""}`.toLowerCase().includes(q))
    );
  }

  _hitKey(entry, hit) {
    return `${entry.entry_id}|${hit.store}|${hit.title}|${hit.week}`;
  }

  _renderHit(hit, entry, idx) {
    const key = this._hitKey(entry, hit);
    const added = this._added.has(key);
    const p = period(hit);
    const was = hit.price_was && hit.price_was !== hit.price_now ? `<s>${esc(euro(hit.price_was))}</s>` : "";
    const why =
      hit.source === "list"
        ? `op lijst: <b>${esc(hit.item)}</b>${hit.todo_entity ? ` · ${esc(this._name(hit.todo_entity))}` : ""}`
        : `zoekterm: <b>${esc(hit.match)}</b>`;
    const title = hit.url ? `<a href="${esc(hit.url)}" target="_blank" rel="noreferrer">${esc(hit.title)}</a>` : esc(hit.title);
    const button =
      hit.source === "list"
        ? ""
        : `<button class="add" data-entry="${esc(entry.entry_id)}" data-idx="${idx}" ${added ? "disabled" : ""}>${added ? "✓ Op lijst" : "+ Op lijst"}</button>`;
    return `
      <div class="hit">
        <div class="main">
          <div class="title">${title}</div>
          <div class="deal">${esc(hit.deal_text)}${hit.discount_pct ? ` <span class="pct">-${esc(hit.discount_pct)}%</span>` : ""}</div>
          <div class="meta"><span class="period ${p.urgent ? "urgent" : ""} ${p.upcoming ? "upcoming" : ""}">${esc(p.label)}</span>${hit.size ? ` · ${esc(hit.size)}` : ""}</div>
          <div class="why">${why}</div>
        </div>
        <div class="side">
          <div class="price">${esc(euro(hit.price_now))}</div>
          <div class="was">${was}</div>
          ${button}
        </div>
      </div>`;
  }

  _renderGroup(hits, entry) {
    const all = this._allHits(entry);
    const groups = {};
    hits.forEach((h) => (groups[h.store] ||= []).push(h));
    return Object.entries(groups)
      .map(
        ([store, list]) => `
        <ha-card>
          <div class="store">${logoHtml(store)}<span class="store-name">${esc(store)}</span><span class="count">${list.length}</span></div>
          ${list.map((h) => this._renderHit(h, entry, all.indexOf(h))).join("")}
        </ha-card>`
      )
      .join("");
  }

  _renderEntry(entry, multi) {
    const hits = this._visibleHits(entry);
    let body;
    if (this._tab === "list" && !entry.todo_entities.length) {
      body = `<p class="empty">Kies eerst een of meer boodschappenlijsten via <i>Instellingen → Apparaten &amp; diensten → HA BonusScanner → Configureren</i>.</p>`;
    } else if (this._tab === "keyword" && !entry.keywords.length) {
      body = `<p class="empty">Nog geen vaste zoektermen. Voeg er hierboven een toe, bijvoorbeeld <i>koffie</i>.</p>`;
    } else if (!hits.length) {
      body = `<p class="empty">Geen aanbiedingen gevonden${this._store ? ` bij ${esc(this._store)}` : ""}.</p>`;
    } else {
      const now = hits.filter((h) => !period(h).upcoming);
      const later = hits.filter((h) => period(h).upcoming);
      body = "";
      if (now.length) body += `<h2 class="section">Nu geldig <span class="count">${now.length}</span></h2>${this._renderGroup(now, entry)}`;
      if (later.length) body += `<h2 class="section">Binnenkort <span class="count">${later.length}</span></h2>${this._renderGroup(later, entry)}`;
    }
    const admin = this._hass?.user?.is_admin;
    const terms =
      this._tab === "keyword"
        ? entry.keywords
            .map(
              (k) =>
                `<span class="chip static term">${esc(k)}${
                  admin ? `<button class="remove-term" title="Verwijderen" data-entry="${esc(entry.entry_id)}" data-term="${esc(k)}">×</button>` : ""
                }</span>`
            )
            .join("") +
          (admin
            ? `<form class="add-term" data-entry="${esc(entry.entry_id)}"><input name="term" placeholder="Zoekterm toevoegen…" autocomplete="off"><button type="submit">Toevoegen</button></form>`
            : "")
        : entry.todo_entities.map((id) => `<span class="chip static">${esc(this._name(id))}</span>`).join("");
    const failed = entry.failed_stores.length
      ? `<p class="warn">Niet gelukt bij de laatste update: ${esc(entry.failed_stores.join(", "))}</p>`
      : "";
    return `
      <section>
        ${multi ? `<h1>${esc(entry.title)}</h1>` : ""}
        <div class="terms"><span class="label">${this._tab === "keyword" ? "Zoektermen:" : "Lijsten:"}</span>${terms}</div>
        ${failed}
        ${body}
        <p class="foot">${this._data?.version ? `Versie ${esc(this._data.version)}` : "Herstart Home Assistant om de nieuwe versie te laden"} · bron bijgewerkt: ${esc(entry.generated || "onbekend")} · winkels: ${esc(entry.stores.length ? entry.stores.join(", ") : "alle")}</p>
      </section>`;
  }

  _render() {
    const entries = this._data?.entries || [];
    const count = (tab) => entries.reduce((n, e) => n + (tab === "keyword" ? e.keyword_hits : e.list_hits).length, 0);
    const stores = [...new Set(entries.flatMap((e) => this._allHits(e).map((h) => h.store)))].sort();
    if (this._store && !stores.includes(this._store)) this._store = "";
    const lists = this._todoLists();

    // Focus en cursor van het zoekveld bewaren over een nieuwe render heen.
    const search = this.shadowRoot.querySelector(".search");
    const hadFocus = search && this.shadowRoot.activeElement === search;
    const caret = hadFocus ? search.selectionStart : null;

    let content;
    if (this._error) content = `<p class="warn">Fout: ${esc(this._error)}</p>`;
    else if (!this._data) content = `<p class="empty">Laden…</p>`;
    else if (!entries.length) content = `<p class="empty">De integratie is nog niet ingesteld of niet geladen.</p>`;
    else content = entries.map((e) => this._renderEntry(e, entries.length > 1)).join("");

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; background: var(--primary-background-color); min-height: 100vh; color: var(--primary-text-color); }
        .toolbar { display: flex; align-items: center; height: var(--header-height, 56px); padding: 0 12px; gap: 8px;
          background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff);
          font-size: 20px; position: sticky; top: 0; z-index: 2; }
        .toolbar .grow { flex: 1; }
        .toolbar button { background: none; border: 1px solid currentColor; color: inherit; border-radius: 16px; padding: 4px 12px; cursor: pointer; font: inherit; font-size: 14px; }
        .wrap { max-width: 900px; margin: 0 auto; padding: 16px; }
        .tabs { display: flex; gap: 8px; margin-bottom: 12px; }
        .tab { flex: 1; padding: 10px; border-radius: 12px; border: 1px solid var(--divider-color); background: var(--card-background-color);
          color: inherit; cursor: pointer; font: inherit; font-weight: 500; }
        .tab.active { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .search { width: 100%; box-sizing: border-box; padding: 10px 14px; border-radius: 12px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: inherit; font: inherit; margin-bottom: 12px; }
        .filters { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 12px; }
        .chip { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--divider-color); border-radius: 16px; padding: 3px 10px 3px 4px;
          background: var(--card-background-color); color: inherit; cursor: pointer; font: inherit; font-size: 13px; }
        .chip.all { padding-left: 10px; }
        .chip.active { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .chip.static { cursor: default; background: var(--secondary-background-color); padding-left: 10px; }
        .terms { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        .term { gap: 4px; padding-right: 4px; }
        .remove-term { border: none; background: none; color: var(--secondary-text-color); cursor: pointer; font-size: 15px; line-height: 1; padding: 0 4px; border-radius: 50%; }
        .remove-term:hover { color: var(--error-color, #db4437); }
        .add-term { display: inline-flex; gap: 4px; }
        .add-term input { font: inherit; font-size: 13px; padding: 3px 10px; border-radius: 16px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; width: 170px; }
        .add-term button { font: inherit; font-size: 13px; border: none; border-radius: 16px; padding: 3px 10px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; }
        .label { font-size: 13px; color: var(--secondary-text-color); align-self: center; }
        select { font: inherit; padding: 4px 8px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; }
        .target { margin-left: auto; font-size: 13px; color: var(--secondary-text-color); display: flex; gap: 6px; align-items: center; }
        ha-card { display: block; margin-bottom: 16px; padding: 8px 16px; border-radius: var(--ha-card-border-radius, 12px);
          background: var(--ha-card-background, var(--card-background-color)); box-shadow: var(--ha-card-box-shadow, none);
          border: 1px solid var(--divider-color); }
        h1 { font-size: 20px; margin: 16px 0 8px; }
        h2.section { font-size: 15px; font-weight: 500; margin: 20px 0 8px; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .04em; }
        .store { display: flex; align-items: center; gap: 10px; padding: 6px 0; font-size: 16px; font-weight: 500; }
        .count { font-size: 12px; color: var(--secondary-text-color); font-weight: normal; }
        .logo { position: relative; display: inline-flex; flex: none; border-radius: 8px; overflow: hidden; background: var(--logo-color); }
        .logo .initials { margin: auto; color: #fff; font-size: 11px; font-weight: 700; letter-spacing: .02em; }
        .logo img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; background: #fff; display: none; }
        .logo img.ok { display: block; }
        .logo img.glyph { background: transparent; padding: 15%; box-sizing: border-box; }
        .logo ha-icon.brand { margin: auto; color: #fff; display: flex; }
        .chip .logo { border-radius: 50%; }
        .hit { display: flex; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
        .main { flex: 1; min-width: 0; }
        .title a { color: inherit; text-decoration: none; } .title a:hover { text-decoration: underline; }
        .title { font-weight: 500; }
        .deal { color: var(--primary-color); font-size: 14px; }
        .pct { background: var(--error-color, #db4437); color: #fff; border-radius: 4px; padding: 0 4px; font-size: 12px; }
        .meta, .why, .foot { font-size: 12px; color: var(--secondary-text-color); }
        .period { font-weight: 500; }
        .period.urgent { color: var(--error-color, #db4437); }
        .period.upcoming { color: var(--info-color, #039be5); }
        .side { text-align: right; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
        .price { font-weight: 600; } .was { font-size: 12px; color: var(--secondary-text-color); }
        .add { margin-top: 4px; border: none; border-radius: 12px; padding: 4px 10px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; font: inherit; font-size: 12px; white-space: nowrap; }
        .add[disabled] { background: var(--disabled-color, #bbb); cursor: default; }
        .empty { color: var(--secondary-text-color); padding: 16px 0; }
        .warn { color: var(--warning-color, #ffa600); font-size: 13px; }
      </style>
      <div class="toolbar">
        <ha-menu-button></ha-menu-button>
        <span class="grow">BonusScanner</span>
        <button class="refresh" ${this._busy ? "disabled" : ""}>${this._busy ? "Bezig…" : "Vernieuwen"}</button>
      </div>
      <div class="wrap">
        <div class="tabs">
          <button class="tab ${this._tab === "keyword" ? "active" : ""}" data-tab="keyword">Vaste zoektermen (${count("keyword")})</button>
          <button class="tab ${this._tab === "list" ? "active" : ""}" data-tab="list">Boodschappenlijst (${count("list")})</button>
        </div>
        <input class="search" type="search" placeholder="Zoek in treffers…" value="${esc(this._query)}">
        <div class="filters">
          <button class="chip all ${this._store ? "" : "active"}" data-store="">Alle winkels</button>
          ${stores.map((s) => `<button class="chip ${this._store === s ? "active" : ""}" data-store="${esc(s)}">${logoHtml(s, 20)}${esc(s)}</button>`).join("")}
          ${
            this._tab === "keyword"
              ? `<label class="target">Op lijst zetten in
                  <select class="target-select">
                    <option value="${AUTO}" ${this._target === AUTO ? "selected" : ""}>lijst per winkel (automatisch)</option>
                    ${lists.map((id) => `<option value="${esc(id)}" ${this._target === id ? "selected" : ""}>${esc(this._name(id))}</option>`).join("")}
                  </select></label>`
              : ""
          }
        </div>
        ${content}
      </div>`;

    const root = this.shadowRoot;
    const menu = root.querySelector("ha-menu-button");
    if (menu) { menu.hass = this._hass; menu.narrow = this._narrow; }

    // Logo's: probeer de volgende bron, en val anders terug op de beginletters.
    root.querySelectorAll(".logo img").forEach((img) => {
      img.addEventListener("error", () => {
        const rest = JSON.parse(img.dataset.sources || "[]");
        if (rest.length) {
          img.dataset.sources = JSON.stringify(rest.slice(1));
          img.src = rest[0];
        } else {
          img.removeAttribute("src");
        }
      });
      // Heel kleine favicons (bv. 1×1-plaatjes) tellen niet.
      img.addEventListener("load", () => {
        if (img.naturalWidth < 8) img.dispatchEvent(new Event("error"));
        else {
          img.classList.toggle("glyph", img.src.startsWith(ICON_BASE));
          img.classList.add("ok");
        }
      });
    });

    const newSearch = root.querySelector(".search");
    if (hadFocus) {
      newSearch.focus();
      newSearch.setSelectionRange(caret, caret);
    }
    newSearch.addEventListener("input", (ev) => { this._query = ev.target.value; this._render(); });
    root.querySelectorAll(".remove-term").forEach((b) =>
      b.addEventListener("click", () => {
        const entry = entries.find((e) => e.entry_id === b.dataset.entry);
        if (entry) this._setKeywords(entry.entry_id, entry.keywords.filter((k) => k !== b.dataset.term));
      })
    );
    root.querySelectorAll(".add-term").forEach((form) =>
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const entry = entries.find((e) => e.entry_id === form.dataset.entry);
        const value = form.elements.term.value.trim();
        if (entry && value) this._setKeywords(entry.entry_id, [...entry.keywords, value]);
      })
    );
    root.querySelector(".refresh")?.addEventListener("click", () => this._load(true));
    root.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => { this._tab = b.dataset.tab; this._render(); }));
    root.querySelectorAll(".chip[data-store]").forEach((b) => b.addEventListener("click", () => { this._store = b.dataset.store; this._render(); }));
    root.querySelector(".target-select")?.addEventListener("change", (ev) => { this._target = ev.target.value; });
    root.querySelectorAll(".add").forEach((b) =>
      b.addEventListener("click", () => {
        const entry = entries.find((e) => e.entry_id === b.dataset.entry);
        const hit = entry?.keyword_hits[Number(b.dataset.idx)];
        if (hit) this._add(hit, entry, this._hitKey(entry, hit));
      })
    );
  }
}

if (!customElements.get("bonusscanner-panel")) customElements.define("bonusscanner-panel", BonusscannerPanel);
