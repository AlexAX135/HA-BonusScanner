// Bonusscanner-paneel voor de zijbalk van Home Assistant.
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

class BonusscannerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "keyword";
    this._store = "";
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

  _targetFor(hit, entry) {
    if (this._target !== AUTO) return this._target;
    const perStore = `todo.${slugify(hit.store)}`;
    if (this._hass.states[perStore]) return perStore;
    return entry.todo_entities[0] || this._todoLists()[0] || null;
  }

  async _add(hit, entry, key) {
    const target = this._targetFor(hit, entry);
    if (!target) {
      alert("Geen to-do-lijst gevonden om aan toe te voegen.");
      return;
    }
    const parts = ["1×", hit.store, hit.deal_text || "aanbieding"];
    if (hit.valid_until) parts.push(`t/m ${hit.valid_until}`);
    try {
      await this._hass.callService("todo", "add_item", { item: hit.title, description: parts.join(" · ") }, { entity_id: target });
      this._added.add(key);
      this._render();
    } catch (err) {
      alert(`Toevoegen mislukt: ${err?.message || err}`);
    }
  }

  _hitsFor(entry) {
    const hits = this._tab === "keyword" ? entry.keyword_hits : entry.list_hits;
    return this._store ? hits.filter((h) => h.store === this._store) : hits;
  }

  _renderHit(hit, entry, idx) {
    const key = `${entry.entry_id}|${this._tab}|${hit.store}|${hit.title}|${hit.week}`;
    const added = this._added.has(key);
    const was = hit.price_was && hit.price_was !== hit.price_now ? `<s>${esc(euro(hit.price_was))}</s>` : "";
    const meta = [
      hit.size,
      hit.valid_until ? `t/m ${hit.valid_until}` : "",
      hit.week === "volgende" ? "volgende week" : "",
    ].filter(Boolean);
    const why =
      hit.source === "list"
        ? `op lijst: <b>${esc(hit.item)}</b>${hit.todo_entity ? ` (${esc(this._hass.states[hit.todo_entity]?.attributes?.friendly_name || hit.todo_entity)})` : ""}`
        : `zoekterm: <b>${esc(hit.match)}</b>`;
    const title = hit.url ? `<a href="${esc(hit.url)}" target="_blank" rel="noreferrer">${esc(hit.title)}</a>` : esc(hit.title);
    const button =
      hit.source === "list"
        ? ""
        : `<button class="add" data-entry="${esc(entry.entry_id)}" data-idx="${idx}" ${added ? "disabled" : ""}>${added ? "✓ Op lijst" : "Op lijst"}</button>`;
    return `
      <div class="hit">
        <div class="main">
          <div class="title">${title}</div>
          <div class="deal">${esc(hit.deal_text)}${hit.discount_pct ? ` <span class="pct">-${esc(hit.discount_pct)}%</span>` : ""}</div>
          <div class="meta">${esc(meta.join(" · "))}</div>
          <div class="why">${why}</div>
        </div>
        <div class="side">
          <div class="price">${esc(euro(hit.price_now))}</div>
          <div class="was">${was}</div>
          ${button}
        </div>
      </div>`;
  }

  _renderEntry(entry, multi) {
    const hits = this._hitsFor(entry);
    const groups = {};
    hits.forEach((h) => (groups[h.store] ||= []).push(h));
    const all = this._tab === "keyword" ? entry.keyword_hits : entry.list_hits;
    let body;
    if (this._tab === "list" && !entry.todo_entities.length) {
      body = `<p class="empty">Kies eerst een of meer boodschappenlijsten via <i>Instellingen → Apparaten &amp; diensten → Bonusscanner → Configureren</i>.</p>`;
    } else if (this._tab === "keyword" && !entry.keywords.length) {
      body = `<p class="empty">Nog geen vaste zoektermen ingesteld. Voeg ze toe via <i>Configureren</i> bij de integratie.</p>`;
    } else if (!hits.length) {
      body = `<p class="empty">Geen aanbiedingen gevonden${this._store ? ` bij ${esc(this._store)}` : ""}.</p>`;
    } else {
      body = Object.entries(groups)
        .map(
          ([store, list]) => `
          <ha-card>
            <h2 class="store">${esc(store)} <span class="count">${list.length}</span></h2>
            ${list.map((h) => this._renderHit(h, entry, all.indexOf(h))).join("")}
          </ha-card>`
        )
        .join("");
    }
    const terms =
      this._tab === "keyword"
        ? entry.keywords.map((k) => `<span class="chip static">${esc(k)}</span>`).join("")
        : entry.todo_entities
            .map((id) => `<span class="chip static">${esc(this._hass.states[id]?.attributes?.friendly_name || id)}</span>`)
            .join("");
    const failed = entry.failed_stores.length
      ? `<p class="warn">Niet gelukt bij de laatste update: ${esc(entry.failed_stores.join(", "))}</p>`
      : "";
    return `
      <section>
        ${multi ? `<h1>${esc(entry.title)}</h1>` : ""}
        <div class="terms"><span class="label">${this._tab === "keyword" ? "Zoektermen:" : "Lijsten:"}</span>${terms}</div>
        ${failed}
        ${body}
        <p class="foot">Versie ${esc(this._data?.version || "?")} · bron bijgewerkt: ${esc(entry.generated || "onbekend")} · winkels: ${esc(entry.stores.length ? entry.stores.join(", ") : "alle")}</p>
      </section>`;
  }

  _render() {
    const entries = this._data?.entries || [];
    const count = (tab) => entries.reduce((n, e) => n + (tab === "keyword" ? e.keyword_hits : e.list_hits).length, 0);
    const stores = [
      ...new Set(entries.flatMap((e) => (this._tab === "keyword" ? e.keyword_hits : e.list_hits).map((h) => h.store))),
    ].sort();
    if (this._store && !stores.includes(this._store)) this._store = "";
    const lists = this._todoLists();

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
        .filters { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 12px; }
        .chip { border: 1px solid var(--divider-color); border-radius: 16px; padding: 4px 10px; background: var(--card-background-color);
          color: inherit; cursor: pointer; font: inherit; font-size: 13px; }
        .chip.active { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .chip.static { cursor: default; background: var(--secondary-background-color); }
        .label { font-size: 13px; color: var(--secondary-text-color); align-self: center; }
        .terms { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        select { font: inherit; padding: 4px 8px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; }
        .target { margin-left: auto; font-size: 13px; color: var(--secondary-text-color); display: flex; gap: 6px; align-items: center; }
        ha-card { display: block; margin-bottom: 16px; padding: 4px 16px 8px; }
        h1 { font-size: 20px; margin: 16px 0 8px; }
        h2.store { font-size: 16px; margin: 12px 0 4px; }
        .count { font-size: 12px; color: var(--secondary-text-color); font-weight: normal; }
        .hit { display: flex; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color); }
        .hit:first-of-type { border-top: none; }
        .main { flex: 1; min-width: 0; }
        .title a { color: inherit; text-decoration: none; } .title a:hover { text-decoration: underline; }
        .title { font-weight: 500; }
        .deal { color: var(--primary-color); font-size: 14px; }
        .pct { background: var(--error-color, #db4437); color: #fff; border-radius: 4px; padding: 0 4px; font-size: 12px; }
        .meta, .why, .foot { font-size: 12px; color: var(--secondary-text-color); }
        .side { text-align: right; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
        .price { font-weight: 600; } .was { font-size: 12px; color: var(--secondary-text-color); }
        .add { margin-top: 4px; border: none; border-radius: 12px; padding: 4px 10px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; font: inherit; font-size: 12px; }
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
        <div class="filters">
          <button class="chip ${this._store ? "" : "active"}" data-store="">Alle winkels</button>
          ${stores.map((s) => `<button class="chip ${this._store === s ? "active" : ""}" data-store="${esc(s)}">${esc(s)}</button>`).join("")}
          ${
            this._tab === "keyword"
              ? `<label class="target">Op lijst zetten in
                  <select class="target-select">
                    <option value="${AUTO}" ${this._target === AUTO ? "selected" : ""}>lijst per winkel (automatisch)</option>
                    ${lists.map((id) => `<option value="${esc(id)}" ${this._target === id ? "selected" : ""}>${esc(this._hass.states[id]?.attributes?.friendly_name || id)}</option>`).join("")}
                  </select></label>`
              : ""
          }
        </div>
        ${content}
      </div>`;

    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) { menu.hass = this._hass; menu.narrow = this._narrow; }
    this.shadowRoot.querySelector(".refresh")?.addEventListener("click", () => this._load(true));
    this.shadowRoot.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => { this._tab = b.dataset.tab; this._render(); }));
    this.shadowRoot.querySelectorAll(".chip[data-store]").forEach((b) => b.addEventListener("click", () => { this._store = b.dataset.store; this._render(); }));
    this.shadowRoot.querySelector(".target-select")?.addEventListener("change", (ev) => { this._target = ev.target.value; });
    this.shadowRoot.querySelectorAll(".add").forEach((b) =>
      b.addEventListener("click", () => {
        const entry = entries.find((e) => e.entry_id === b.dataset.entry);
        const hit = entry?.keyword_hits[Number(b.dataset.idx)];
        if (hit) this._add(hit, entry, `${entry.entry_id}|keyword|${hit.store}|${hit.title}|${hit.week}`);
      })
    );
  }
}

customElements.define("bonusscanner-panel", BonusscannerPanel);
