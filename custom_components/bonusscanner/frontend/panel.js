// BonusScanner-paneel voor de zijbalk van Home Assistant.
// Vanilla web component, geen build-stap nodig.

import {
  LOGO_CSS,
  addToList,
  discount,
  esc,
  euro,
  friendly,
  logoHtml,
  period,
  targetFor,
  toast,
  todoLists,
  wireLogos,
} from "./common.js";

const AUTO = "__auto__";
const WEEKS = [
  ["deze", "Deze week"],
  ["volgende", "Volgende week"],
  ["beide", "Beide"],
];
const DAYS = [
  ["mon", "ma"],
  ["tue", "di"],
  ["wed", "wo"],
  ["thu", "do"],
  ["fri", "vr"],
  ["sat", "za"],
  ["sun", "zo"],
];

class BonusscannerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._view = "deals"; // deals | list | settings
    this._store = "";
    this._query = "";
    this._target = AUTO;
    this._entryId = null;
    this._data = null;
    this._error = null;
    this._busy = false;
    this._saving = false;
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

  // ---------- data ----------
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

  get _entry() {
    const entries = this._data?.entries || [];
    return entries.find((e) => e.entry_id === this._entryId) || entries[0] || null;
  }

  get _admin() {
    return Boolean(this._hass?.user?.is_admin);
  }

  async _save(changes) {
    const entry = this._entry;
    if (!entry) return;
    this._saving = true;
    this._render();
    try {
      this._data = await this._hass.callWS({ type: "bonusscanner/set_options", entry_id: entry.entry_id, ...changes });
      toast(this, "Opgeslagen");
    } catch (err) {
      toast(this, `Opslaan mislukt: ${err?.message || err}`);
    }
    this._saving = false;
    this._render();
  }

  async _add(hit, entry) {
    const target = targetFor(this._hass, hit, entry, this._target);
    if (!target) {
      toast(this, "Geen to-do-lijst gevonden om aan toe te voegen.");
      return;
    }
    try {
      await addToList(this._hass, hit, target);
      this._added.add(this._hitKey(entry, hit));
      toast(this, `${hit.title} op ${friendly(this._hass, target)} gezet`);
      this._render();
    } catch (err) {
      toast(this, `Toevoegen mislukt: ${err?.message || err}`);
    }
  }

  _hitKey(entry, hit) {
    return `${entry.entry_id}|${hit.store}|${hit.title}|${hit.week}`;
  }

  _hits(entry) {
    return this._view === "list" ? entry.list_hits : entry.keyword_hits;
  }

  _visible(entry) {
    const q = this._query.trim().toLowerCase();
    return this._hits(entry).filter(
      (h) => (!this._store || h.store === this._store) && (!q || `${h.title} ${h.store} ${h.match || ""} ${h.item || ""}`.toLowerCase().includes(q))
    );
  }

  // ---------- onderdelen ----------
  _stats(entry) {
    const all = [...entry.keyword_hits, ...entry.list_hits];
    const urgent = all.filter((h) => period(h).urgent).length;
    const best = all.reduce((m, h) => Math.max(m, discount(h)), 0);
    const tile = (icon, value, label, cls = "") =>
      `<div class="stat ${cls}"><ha-icon icon="${icon}"></ha-icon><div><div class="stat-value">${esc(value)}</div><div class="stat-label">${esc(label)}</div></div></div>`;
    return `<div class="stats">
      ${tile("mdi:magnify", entry.keyword_hits.length, "vaste zoektermen")}
      ${tile("mdi:cart-outline", entry.list_hits.length, "op je lijst")}
      ${tile("mdi:timer-sand", urgent, "verloopt binnenkort", urgent ? "warn" : "")}
      ${tile("mdi:percent-outline", best ? `${best}%` : "–", "hoogste korting")}
    </div>`;
  }

  _dealCard(hit, entry, idx) {
    const p = period(hit);
    const added = this._added.has(this._hitKey(entry, hit));
    const icons = this._data?.icons || {};
    const was = hit.price_was && hit.price_was !== hit.price_now ? `<span class="was">${esc(euro(hit.price_was))}</span>` : "";
    const why =
      hit.source === "list"
        ? `<ha-icon icon="mdi:format-list-checks"></ha-icon>${esc(hit.item)}`
        : `<ha-icon icon="mdi:magnify"></ha-icon>${esc(hit.match)}`;
    const title = hit.url ? `<a href="${esc(hit.url)}" target="_blank" rel="noreferrer">${esc(hit.title)}</a>` : esc(hit.title);
    const action =
      hit.source === "list"
        ? `<span class="on-list"><ha-icon icon="mdi:check"></ha-icon>${esc(friendly(this._hass, hit.todo_entity))}</span>`
        : `<button class="add" data-idx="${idx}" ${added ? "disabled" : ""}><ha-icon icon="${added ? "mdi:check" : "mdi:playlist-plus"}"></ha-icon>Op lijst</button>`;
    return `<article class="deal">
      <header>${logoHtml(hit.store, 28, icons)}<span class="deal-store">${esc(hit.store)}</span><span class="pill ${p.urgent ? "urgent" : ""} ${p.upcoming ? "upcoming" : ""}" title="${esc(p.label)}">${esc(p.short)}</span></header>
      <div class="deal-title">${title}</div>
      <div class="deal-offer">${hit.deal_text ? `<span class="offer">${esc(hit.deal_text)}</span>` : ""}${discount(hit) ? `<span class="pct" title="${hit.discount_pct ? "Korting" : "Berekend uit de actie"}">-${esc(Math.round(discount(hit)))}%</span>` : ""}${hit.size ? `<span class="size">${esc(hit.size)}</span>` : ""}</div>
      <div class="deal-why">${why}</div>
      <footer><div class="prices"><span class="price">${esc(euro(hit.price_now))}</span>${was}</div>${action}</footer>
    </article>`;
  }

  _grid(hits, entry) {
    const all = this._hits(entry);
    return `<div class="grid">${hits.map((h) => this._dealCard(h, entry, all.indexOf(h))).join("")}</div>`;
  }

  _termsEditor(entry, compact = false) {
    const chips = entry.keywords
      .map((k) => `<span class="term">${esc(k)}${this._admin ? `<button class="remove-term" data-term="${esc(k)}" title="Verwijderen"><ha-icon icon="mdi:close"></ha-icon></button>` : ""}</span>`)
      .join("");
    const form = this._admin
      ? `<form class="add-term"><input name="term" placeholder="Zoekterm toevoegen, bv. koffie" autocomplete="off"><button type="submit"><ha-icon icon="mdi:plus"></ha-icon>Toevoegen</button></form>`
      : "";
    return `<div class="terms ${compact ? "compact" : ""}">${chips || (compact ? "" : `<span class="muted">Nog geen zoektermen.</span>`)}${form}</div>`;
  }

  _dealsView(entry) {
    const stores = [...new Set(this._hits(entry).map((h) => h.store))].sort();
    if (this._store && !stores.includes(this._store)) this._store = "";
    const icons = this._data?.icons || {};
    const lists = todoLists(this._hass);
    const hits = this._visible(entry);

    let intro;
    if (this._view === "deals") intro = this._termsEditor(entry, true);
    else if (!entry.todo_entities.length)
      return `<div class="empty-state"><ha-icon icon="mdi:format-list-checks"></ha-icon><p>Kies eerst welke boodschappenlijsten BonusScanner mag doorzoeken.</p><button class="primary go-settings">Naar instellingen</button></div>`;
    else intro = `<div class="terms compact">${entry.todo_entities.map((id) => `<span class="term static"><ha-icon icon="mdi:format-list-checks"></ha-icon>${esc(friendly(this._hass, id))}</span>`).join("")}</div>`;

    let body;
    if (this._view === "deals" && !entry.keywords.length) {
      body = `<div class="empty-state"><ha-icon icon="mdi:tag-search-outline"></ha-icon><p>Voeg hierboven je eerste zoekterm toe, bijvoorbeeld <b>koffie</b> of <b>pepsi max</b>.</p></div>`;
    } else if (!hits.length) {
      body = `<div class="empty-state"><ha-icon icon="mdi:tag-off-outline"></ha-icon><p>Geen aanbiedingen gevonden${this._store ? ` bij ${esc(this._store)}` : ""}${this._query ? ` voor “${esc(this._query)}”` : ""}.</p></div>`;
    } else {
      const now = hits.filter((h) => !period(h).upcoming);
      const later = hits.filter((h) => period(h).upcoming);
      body = "";
      if (now.length) body += `<h2>Nu geldig <span class="count">${now.length}</span></h2>${this._grid(now, entry)}`;
      if (later.length) body += `<h2>Binnenkort <span class="count">${later.length}</span></h2>${this._grid(later, entry)}`;
    }

    return `${intro}
      <div class="toolbar-row">
        <div class="search-wrap"><ha-icon icon="mdi:magnify"></ha-icon><input class="search" type="search" placeholder="Zoek in treffers…" value="${esc(this._query)}"></div>
        ${
          this._view === "deals"
            ? `<label class="target"><ha-icon icon="mdi:playlist-plus"></ha-icon><select class="target-select">
                <option value="${AUTO}" ${this._target === AUTO ? "selected" : ""}>Lijst per winkel</option>
                ${lists.map((id) => `<option value="${esc(id)}" ${this._target === id ? "selected" : ""}>${esc(friendly(this._hass, id))}</option>`).join("")}
              </select></label>`
            : ""
        }
      </div>
      <div class="chips">
        <button class="chip ${this._store ? "" : "active"}" data-store="">Alle winkels</button>
        ${stores.map((s) => `<button class="chip ${this._store === s ? "active" : ""}" data-store="${esc(s)}">${logoHtml(s, 20, icons)}${esc(s)}</button>`).join("")}
      </div>
      ${(() => {
        const hidden = this._view === "list" ? entry.hidden_list_hits : entry.hidden_keyword_hits;
        return hidden ? `<p class="hint"><ha-icon icon="mdi:filter-outline"></ha-icon>${hidden} ${hidden === 1 ? "treffer valt" : "treffers vallen"} weg door je week- of winkelinstelling. <button class="link go-settings">Instellingen</button></p>` : "";
      })()}
      ${entry.failed_stores.length ? `<p class="warn"><ha-icon icon="mdi:alert-outline"></ha-icon>Niet bijgewerkt bij de laatste update: ${esc(entry.failed_stores.join(", "))}</p>` : ""}
      ${body}`;
  }

  _notifyServices() {
    return Object.keys(this._hass?.services?.notify || {})
      .filter((s) => s !== "send_message")
      .sort((a, b) => Number(!a.startsWith("mobile_app_")) - Number(!b.startsWith("mobile_app_")) || a.localeCompare(b));
  }

  _notifyView(entry) {
    const n = entry.notify || {};
    const disabled = this._saving ? "disabled" : "";
    const services = this._notifyServices();
    const label = (svc) =>
      svc === "persistent_notification"
        ? "Melding in Home Assistant"
        : svc.replace(/^mobile_app_/, "").replace(/_/g, " ");
    const icon = (svc) => (svc.startsWith("mobile_app_") ? "mdi:cellphone" : svc === "persistent_notification" ? "mdi:bell-outline" : "mdi:message-outline");
    const off = n.enabled ? "" : "dim";
    return `
      <section class="card notify">
        <h3><ha-icon icon="mdi:bell-ring-outline"></ha-icon>Meldingen</h3>
        <p class="muted">Krijg een pushbericht als iets van je vaste zoektermen of je boodschappenlijst in de aanbieding is.</p>
        <label class="switch"><input type="checkbox" class="opt-n-enabled" ${n.enabled ? "checked" : ""} ${disabled}><span>Meldingen aan</span></label>
        <div class="${off}">
          <h4>Naar</h4>
          <div class="checks">
            ${services.length ? services.map((svc) => `<label class="check"><input type="checkbox" class="opt-n-service" value="${esc(svc)}" ${(n.services || []).includes(svc) ? "checked" : ""} ${disabled}><ha-icon icon="${icon(svc)}"></ha-icon>${esc(label(svc))}</label>`).join("") : `<span class="muted">Geen meldingsdiensten gevonden. Installeer de Home Assistant-app op je telefoon.</span>`}
          </div>
          <h4>Wanneer</h4>
          <div class="segmented">
            <button class="opt-n-when ${n.when !== "new" ? "active" : ""}" data-when="schedule" ${disabled}>Op vaste momenten</button>
            <button class="opt-n-when ${n.when === "new" ? "active" : ""}" data-when="new" ${disabled}>Direct bij een nieuwe aanbieding</button>
          </div>
          ${n.when !== "new" ? `
          <div class="when-row">
            <div class="days">${DAYS.map(([v, l]) => `<button class="day opt-n-day ${(n.days || []).includes(v) ? "active" : ""}" data-day="${v}" ${disabled}>${l}</button>`).join("")}</div>
            <label class="time">om <input type="time" class="opt-n-time" value="${esc(n.time || "08:00")}" ${disabled}></label>
          </div>
          <label class="switch"><input type="checkbox" class="opt-n-only-new" ${n.only_new ? "checked" : ""} ${disabled}><span>Alleen aanbiedingen die nog niet gemeld zijn</span></label>` : `<p class="muted small">Je krijgt een bericht zodra er na een update een aanbieding bijkomt, of als je iets op je lijst zet dat in de aanbieding is.</p>`}
          <h4>Waarover</h4>
          <div class="checks">
            <label class="check"><input type="checkbox" class="opt-n-source" value="keyword" ${(n.sources || []).includes("keyword") ? "checked" : ""} ${disabled}><ha-icon icon="mdi:tag-search-outline"></ha-icon>Vaste zoektermen</label>
            <label class="check"><input type="checkbox" class="opt-n-source" value="list" ${(n.sources || []).includes("list") ? "checked" : ""} ${disabled}><ha-icon icon="mdi:cart-outline"></ha-icon>Boodschappenlijst</label>
          </div>
          <label class="max">Maximaal <input type="number" min="1" max="50" class="opt-n-max" value="${esc(n.max_items || 10)}" ${disabled}> aanbiedingen per bericht</label>
          <div class="test-row"><button class="btn opt-n-test" ${disabled || (!(n.services || []).length ? "disabled" : "")}><ha-icon icon="mdi:send-outline"></ha-icon>Stuur testmelding</button>${entry.notify_last_sent ? `<span class="muted small">Laatst verstuurd: ${esc(entry.notify_last_sent.replace("T", " ").slice(0, 16))}</span>` : ""}</div>
        </div>
      </section>`;
  }

  _assistView(entry) {
    const on = Boolean(entry.assist?.enabled);
    const installed = Boolean(this._data?.assist_installed);
    const disabled = this._saving ? "disabled" : "";
    const examples = [
      "Wat is er in de aanbieding?",
      "Wat is er in de aanbieding bij de Jumbo?",
      "Is koffie in de aanbieding?",
      "Wat van mijn boodschappenlijst is in de aanbieding?",
      "Waar is mijn boodschappenlijst het goedkoopst?",
    ];
    return `
      <section class="card">
        <h3><ha-icon icon="mdi:microphone-message"></ha-icon>Assist (spraak)</h3>
        <p class="muted">Items op je lijst zetten kan Assist zelf al. BonusScanner voegt vragen over aanbiedingen toe, ook voor producten die geen vaste zoekterm zijn.</p>
        <label class="switch"><input type="checkbox" class="opt-assist" ${on ? "checked" : ""} ${disabled}><span>Nederlandse zinnen voor Assist installeren</span></label>
        <p class="muted small">${on && installed ? "Geïnstalleerd in <code>custom_sentences/nl/bonusscanner.yaml</code>." : on ? "Aan, maar het bestand ontbreekt. Zet de schakelaar uit en weer aan." : "Uit. Een AI-assistent (bijv. OpenAI of Claude in Assist) kan de vragen ook zonder deze zinnen gebruiken."}</p>
        <div class="examples">${examples.map((e) => `<span class="example"><ha-icon icon="mdi:message-text-outline"></ha-icon>${esc(e)}</span>`).join("")}</div>
      </section>`;
  }

  async _testNotify(entry) {
    try {
      const res = await this._hass.callWS({ type: "bonusscanner/test_notify", entry_id: entry.entry_id });
      toast(this, res.sent ? `Testmelding verstuurd met ${res.sent} aanbieding${res.sent === 1 ? "" : "en"}` : "Testmelding verstuurd");
      this._data = await this._hass.callWS({ type: "bonusscanner/deals" });
      this._render();
    } catch (err) {
      toast(this, `Testmelding mislukt: ${err?.message || err}`);
    }
  }

  _settingsView(entry) {
    if (!this._admin) return `<div class="empty-state"><ha-icon icon="mdi:shield-lock-outline"></ha-icon><p>Alleen beheerders kunnen de instellingen wijzigen.</p></div>`;
    const icons = this._data?.icons || {};
    const lists = todoLists(this._hass);
    const allStores = entry.available_stores;
    const allChecked = !entry.stores.length;
    const disabled = this._saving ? "disabled" : "";
    return `
      <section class="card">
        <h3><ha-icon icon="mdi:tag-search-outline"></ha-icon>Vaste zoektermen</h3>
        <p class="muted">Producten die altijd gezocht worden. Woorden van 4 of meer letters worden ook binnen samenstellingen gevonden: <i>bonen</i> vindt <i>koffiebonen</i>.</p>
        ${this._termsEditor(entry)}
      </section>
      <section class="card">
        <h3><ha-icon icon="mdi:format-list-checks"></ha-icon>Boodschappenlijsten</h3>
        <p class="muted">Voor openstaande items op deze lijsten wordt naar aanbiedingen gezocht. Een aantal vooraan (“2 melk”) wordt genegeerd.</p>
        <div class="checks">
          ${lists.length ? lists.map((id) => `<label class="check"><input type="checkbox" class="opt-list" value="${esc(id)}" ${entry.todo_entities.includes(id) ? "checked" : ""} ${disabled}><ha-icon icon="mdi:clipboard-list-outline"></ha-icon>${esc(friendly(this._hass, id))}</label>`).join("") : `<span class="muted">Geen to-do-lijsten gevonden. Maak er een aan met Local to-do.</span>`}
        </div>
      </section>
      <section class="card">
        <h3><ha-icon icon="mdi:store-outline"></ha-icon>Winkels die meedoen</h3>
        <p class="muted">${allChecked ? "Alle winkels doen mee." : `${entry.stores.length} van ${allStores.length} winkels doen mee.`} <button class="link opt-all" ${disabled}>Alles aan</button></p>
        <div class="checks stores">
          ${allStores.map((s) => `<label class="check store"><input type="checkbox" class="opt-store" value="${esc(s)}" ${allChecked || entry.stores.includes(s) ? "checked" : ""} ${disabled}>${logoHtml(s, 24, icons)}<span>${esc(s)}</span>${entry.failed_stores.includes(s) ? `<ha-icon class="fail" icon="mdi:alert-outline" title="Laatste update mislukt"></ha-icon>` : ""}</label>`).join("")}
        </div>
      </section>
      <section class="card">
        <h3><ha-icon icon="mdi:calendar-week"></ha-icon>Welke week</h3>
        <div class="segmented">
          ${WEEKS.map(([v, l]) => `<button class="opt-week ${entry.week === v ? "active" : ""}" data-week="${v}" ${disabled}>${l}</button>`).join("")}
        </div>
      </section>
      ${this._notifyView(entry)}
      ${this._assistView(entry)}
      <section class="card">
        <h3><ha-icon icon="mdi:database-outline"></ha-icon>Bron</h3>
        <p class="muted">Standaard de openbare Bonusscanner-feed. Heb je een eigen fork, vul dan je eigen <code>deals.json</code>-URL in.</p>
        <form class="opt-url-form"><input class="opt-url" type="url" value="${esc(entry.url)}"><button type="submit" ${disabled}>Opslaan</button></form>
        <p class="muted small">Bron bijgewerkt: ${esc(entry.generated || "onbekend")} · ${esc(entry.available_stores.length)} winkels · versie ${esc(this._data?.version || "?")}</p>
      </section>
      <section class="card">
        <h3><ha-icon icon="mdi:view-dashboard-outline"></ha-icon>Dashboardkaarten</h3>
        <p class="muted">Voeg op een dashboard <b>BonusScanner aanbiedingen</b> of <b>BonusScanner boodschappenlijst</b> toe, of gebruik deze YAML:</p>
        <pre>type: custom:bonusscanner-card
max_items: 5</pre>
        <pre>type: custom:bonusscanner-list-card
entity: ${esc(entry.todo_entities[0] || "todo.boodschappen")}</pre>
      </section>`;
  }

  // ---------- render ----------
  _render() {
    const entries = this._data?.entries || [];
    const entry = this._entry;
    const search = this.shadowRoot.querySelector(".search");
    const hadFocus = search && this.shadowRoot.activeElement === search;
    const caret = hadFocus ? search.selectionStart : null;

    let content;
    if (this._error) content = `<p class="warn"><ha-icon icon="mdi:alert-outline"></ha-icon>Fout: ${esc(this._error)}</p>`;
    else if (!this._data) content = `<div class="empty-state"><ha-icon icon="mdi:loading" class="spin"></ha-icon><p>Laden…</p></div>`;
    else if (!entry) content = `<div class="empty-state"><ha-icon icon="mdi:puzzle-outline"></ha-icon><p>HA BonusScanner is nog niet ingesteld of niet geladen.</p></div>`;
    else content = this._view === "settings" ? this._settingsView(entry) : this._dealsView(entry);

    const tab = (id, icon, label, count) =>
      `<button class="tab ${this._view === id ? "active" : ""}" data-view="${id}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span>${count !== undefined ? `<span class="badge">${count}</span>` : ""}</button>`;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color);
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); --radius: var(--ha-card-border-radius, 12px); }
        ${LOGO_CSS}
        ha-icon { --mdc-icon-size: 18px; display: inline-flex; }
        .topbar { position: sticky; top: 0; z-index: 3; display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px); padding: 0 8px 0 4px;
          background: var(--app-header-background-color, var(--primary-background-color)); color: var(--app-header-text-color, var(--primary-text-color));
          border-bottom: var(--app-header-border-bottom, 1px solid var(--divider-color)); }
        .topbar .title { flex: 1; display: flex; align-items: center; gap: 10px; font-size: 20px; font-weight: 400; min-width: 0; }
        .topbar .title .mark { flex: none; width: 28px; height: 28px; border-radius: 8px; background: #ff6f00; color: #fff; display: inline-flex; align-items: center; justify-content: center; }
        .topbar .sub { font-size: 12px; opacity: .7; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .icon-btn { background: none; border: none; color: inherit; width: 40px; height: 40px; border-radius: 50%; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
        .icon-btn:hover { background: rgba(127,127,127,.15); }
        .icon-btn ha-icon { --mdc-icon-size: 22px; }
        .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
        .wrap { max-width: 1200px; margin: 0 auto; padding: 16px; box-sizing: border-box; }
        .tabs { display: flex; gap: 4px; padding: 4px; border-radius: 999px; background: var(--card-background-color); border: 1px solid var(--divider-color); margin-bottom: 16px; width: fit-content; max-width: 100%; overflow-x: auto; box-sizing: border-box; }
        .tab { display: inline-flex; align-items: center; gap: 6px; border: none; background: none; color: var(--secondary-text-color); padding: 8px 14px; border-radius: 999px; cursor: pointer; font: inherit; font-weight: 500; white-space: nowrap; }
        .tab.active { background: var(--primary-color); color: var(--text-primary-color, #fff); }
        .badge { font-size: 12px; min-width: 20px; padding: 0 6px; border-radius: 10px; background: rgba(127,127,127,.18); }
        .tab.active .badge { background: rgba(255,255,255,.25); }
        .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 16px; }
        .stat { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: var(--radius); background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); }
        .stat ha-icon { --mdc-icon-size: 22px; flex: none; width: 40px; height: 40px; border-radius: 50%; align-items: center; justify-content: center; background: rgba(var(--rgb-primary-color, 3,169,244), .12); color: var(--primary-color); }
        .stat.warn ha-icon { background: rgba(var(--rgb-error-color, 219,68,55), .12); color: var(--error-color, #db4437); }
        .stat-value { font-size: 22px; font-weight: 500; line-height: 1.1; }
        .stat-label { font-size: 12px; color: var(--secondary-text-color); }
        .terms { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
        .term { display: inline-flex; align-items: center; gap: 4px; padding: 4px 4px 4px 12px; border-radius: 999px; background: rgba(var(--rgb-primary-color, 3,169,244), .12); color: var(--primary-color); font-size: 14px; font-weight: 500; }
        .term.static { padding-right: 12px; background: var(--secondary-background-color); color: var(--primary-text-color); font-weight: 400; gap: 6px; }
        .remove-term { border: none; background: none; color: inherit; cursor: pointer; width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; padding: 0; }
        .remove-term:hover { background: rgba(127,127,127,.2); }
        .remove-term ha-icon { --mdc-icon-size: 14px; }
        .add-term { display: inline-flex; gap: 6px; }
        .add-term input, .opt-url, .search { font: inherit; color: inherit; background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 999px; padding: 7px 14px; outline: none; }
        .add-term input:focus, .opt-url:focus, .search:focus { border-color: var(--primary-color); }
        .add-term input { width: 220px; font-size: 14px; }
        button.primary, .add-term button, .opt-url-form button { display: inline-flex; align-items: center; gap: 4px; border: none; border-radius: 999px; padding: 7px 14px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; font: inherit; font-size: 14px; font-weight: 500; }
        .toolbar-row { display: flex; gap: 12px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
        .search-wrap { position: relative; flex: 1; min-width: 200px; }
        .search-wrap ha-icon { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: var(--secondary-text-color); }
        .search { width: 100%; box-sizing: border-box; padding-left: 38px; }
        .target { display: inline-flex; align-items: center; gap: 6px; color: var(--secondary-text-color); }
        select { font: inherit; color: inherit; background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 999px; padding: 7px 12px; }
        .chips { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px; margin-bottom: 8px; scrollbar-width: thin; }
        .chip { flex: none; display: inline-flex; align-items: center; gap: 6px; padding: 4px 12px 4px 4px; border-radius: 999px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; cursor: pointer; font: inherit; font-size: 13px; }
        .chip:first-child { padding-left: 12px; }
        .chip.active { border-color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3,169,244), .12); color: var(--primary-color); font-weight: 500; }
        .chip .logo { border-radius: 50%; }
        h2 { font-size: 13px; font-weight: 500; letter-spacing: .06em; text-transform: uppercase; color: var(--secondary-text-color); margin: 20px 0 10px; }
        .count { font-weight: 400; opacity: .8; }
        .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
        .deal { display: flex; flex-direction: column; gap: 6px; padding: 14px; border-radius: var(--radius); background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); box-shadow: var(--ha-card-box-shadow, none); }
        .deal header { display: flex; align-items: center; gap: 8px; }
        .deal-store { flex: 1; font-size: 13px; color: var(--secondary-text-color); font-weight: 500; }
        .pill { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: var(--secondary-background-color); color: var(--secondary-text-color); white-space: nowrap; }
        .pill.urgent { background: rgba(var(--rgb-error-color, 219,68,55), .14); color: var(--error-color, #db4437); font-weight: 500; }
        .pill.upcoming { background: rgba(var(--rgb-info-color, 3,155,229), .14); color: var(--info-color, #039be5); }
        .deal-title { font-size: 15px; font-weight: 500; line-height: 1.3; }
        .deal-title a { color: inherit; text-decoration: none; } .deal-title a:hover { text-decoration: underline; }
        .deal-offer { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
        .offer { font-size: 13px; font-weight: 500; color: var(--primary-color); }
        .pct { font-size: 12px; font-weight: 700; padding: 1px 6px; border-radius: 6px; background: var(--error-color, #db4437); color: #fff; }
        .size { font-size: 12px; color: var(--secondary-text-color); }
        .deal-why { display: flex; align-items: center; gap: 4px; font-size: 12px; color: var(--secondary-text-color); }
        .deal-why ha-icon { --mdc-icon-size: 14px; }
        .deal footer { margin-top: auto; padding-top: 6px; display: flex; align-items: flex-end; justify-content: space-between; gap: 8px; }
        .prices { display: flex; align-items: baseline; gap: 6px; }
        .price { font-size: 20px; font-weight: 600; }
        .was { font-size: 13px; color: var(--secondary-text-color); text-decoration: line-through; }
        .add { display: inline-flex; align-items: center; gap: 4px; border: 1px solid var(--primary-color); background: none; color: var(--primary-color); border-radius: 999px; padding: 5px 12px; cursor: pointer; font: inherit; font-size: 13px; font-weight: 500; }
        .add:hover { background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
        .add[disabled] { border-color: var(--divider-color); color: var(--secondary-text-color); cursor: default; background: none; }
        .on-list { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--success-color, #43a047); }
        .empty-state { text-align: center; padding: 48px 16px; color: var(--secondary-text-color); }
        .empty-state ha-icon { --mdc-icon-size: 48px; opacity: .6; }
        .hint { display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color); font-size: 13px; margin: 4px 0; }
        .warn { display: flex; align-items: center; gap: 6px; color: var(--warning-color, #ffa600); font-size: 13px; }
        .muted { color: var(--secondary-text-color); font-size: 14px; margin: 4px 0 12px; }
        .small { font-size: 12px; margin-bottom: 0; }
        .card { padding: 16px 20px; margin-bottom: 16px; border-radius: var(--radius); background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); }
        .card h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 4px; font-size: 16px; font-weight: 500; }
        .card h3 ha-icon { color: var(--primary-color); --mdc-icon-size: 20px; }
        .checks { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 6px; }
        .check { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--divider-color); cursor: pointer; }
        .check:hover { background: var(--secondary-background-color); }
        .check input { accent-color: var(--primary-color); width: 16px; height: 16px; margin: 0; flex: none; }
        .check .fail { color: var(--warning-color, #ffa600); margin-left: auto; }
        .link { border: none; background: none; color: var(--primary-color); cursor: pointer; font: inherit; padding: 0; }
        .segmented { display: inline-flex; border: 1px solid var(--divider-color); border-radius: 999px; overflow: hidden; }
        .segmented button { border: none; background: none; color: inherit; padding: 8px 16px; cursor: pointer; font: inherit; }
        .segmented button.active { background: var(--primary-color); color: var(--text-primary-color, #fff); }
        .notify h4 { margin: 16px 0 8px; font-size: 13px; font-weight: 500; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .04em; }
        .notify .dim { opacity: .45; pointer-events: none; }
        .switch { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; margin: 8px 0 0; font-size: 14px; }
        .switch input { accent-color: var(--primary-color); width: 18px; height: 18px; margin: 0; }
        .when-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-top: 12px; }
        .days { display: inline-flex; gap: 4px; flex-wrap: wrap; }
        .day { width: 38px; height: 38px; border-radius: 50%; border: 1px solid var(--divider-color); background: none; color: inherit; cursor: pointer; font: inherit; font-size: 13px; }
        .day.active { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
        .time, .max { display: inline-flex; align-items: center; gap: 8px; font-size: 14px; }
        .time input, .max input { font: inherit; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
        .max { margin-top: 16px; }
        .max input { width: 64px; }
        .btn { display: inline-flex; align-items: center; gap: 6px; border: none; border-radius: 999px; padding: 8px 16px; background: var(--primary-color); color: var(--text-primary-color, #fff); font: inherit; cursor: pointer; --mdc-icon-size: 18px; }
        .btn[disabled] { opacity: .5; cursor: default; }
        .test-row { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 16px; }
        .test-row .muted { margin: 0; }
        .examples { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
        .example { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; background: var(--secondary-background-color); font-size: 13px; --mdc-icon-size: 16px; }
        .example ha-icon { color: var(--primary-color); }
        .opt-url-form { display: flex; gap: 8px; }
        .opt-url { flex: 1; min-width: 0; }
        pre { background: var(--secondary-background-color); padding: 10px 12px; border-radius: 8px; font-size: 13px; overflow-x: auto; margin: 0; }
        @media (max-width: 600px) { .wrap { padding: 12px; } .tab span:not(.badge) { display: none; } .add-term input { width: 150px; } .topbar .sub { display: none; } }
      </style>
      <div class="topbar">
        <ha-menu-button></ha-menu-button>
        <div class="title"><span class="mark"><ha-icon icon="mdi:percent"></ha-icon></span>BonusScanner${entry?.generated ? `<span class="sub">bijgewerkt ${esc(entry.generated.replace("T", " "))}</span>` : ""}</div>
        ${entries.length > 1 ? `<select class="entry-select">${entries.map((e) => `<option value="${esc(e.entry_id)}" ${e.entry_id === entry?.entry_id ? "selected" : ""}>${esc(e.title)}</option>`).join("")}</select>` : ""}
        <button class="icon-btn refresh" title="Vernieuwen" ${this._busy ? "disabled" : ""}><ha-icon icon="mdi:refresh" class="${this._busy ? "spin" : ""}"></ha-icon></button>
      </div>
      <div class="wrap">
        ${entry ? this._stats(entry) : ""}
        <nav class="tabs">
          ${tab("deals", "mdi:tag-outline", "Aanbiedingen", entry?.keyword_hits.length)}
          ${tab("list", "mdi:cart-outline", "Boodschappenlijst", entry?.list_hits.length)}
          ${tab("settings", "mdi:cog-outline", "Instellingen")}
        </nav>
        ${content}
      </div>`;

    this._bind(entry, hadFocus, caret);
  }

  _bind(entry, hadFocus, caret) {
    const root = this.shadowRoot;
    const $$ = (sel) => root.querySelectorAll(sel);
    const menu = root.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    wireLogos(root);

    root.querySelector(".refresh")?.addEventListener("click", () => this._load(true));
    root.querySelector(".entry-select")?.addEventListener("change", (ev) => {
      this._entryId = ev.target.value;
      this._render();
    });
    $$(".tab").forEach((b) => b.addEventListener("click", () => { this._view = b.dataset.view; this._store = ""; this._render(); }));
    $$(".go-settings").forEach((b) => b.addEventListener("click", () => { this._view = "settings"; this._render(); }));

    const search = root.querySelector(".search");
    if (search) {
      if (hadFocus) {
        search.focus();
        search.setSelectionRange(caret, caret);
      }
      search.addEventListener("input", (ev) => { this._query = ev.target.value; this._render(); });
    }
    root.querySelector(".target-select")?.addEventListener("change", (ev) => { this._target = ev.target.value; });
    $$(".chip[data-store]").forEach((b) => b.addEventListener("click", () => { this._store = b.dataset.store; this._render(); }));
    $$(".add").forEach((b) =>
      b.addEventListener("click", () => {
        const hit = entry?.keyword_hits[Number(b.dataset.idx)];
        if (hit) this._add(hit, entry);
      })
    );

    if (!entry) return;
    $$(".remove-term").forEach((b) =>
      b.addEventListener("click", () => this._save({ keywords: entry.keywords.filter((k) => k !== b.dataset.term) }))
    );
    $$(".add-term").forEach((form) =>
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const value = form.elements.term.value.trim();
        if (value) this._save({ keywords: [...entry.keywords, value] });
      })
    );
    $$(".opt-list").forEach((cb) =>
      cb.addEventListener("change", () => this._save({ todo_entities: [...$$(".opt-list")].filter((c) => c.checked).map((c) => c.value) }))
    );
    $$(".opt-store").forEach((cb) =>
      cb.addEventListener("change", () => {
        const checked = [...$$(".opt-store")].filter((c) => c.checked).map((c) => c.value);
        if (!checked.length) {
          toast(this, "Laat minstens één winkel meedoen.");
          cb.checked = true;
          return;
        }
        this._save({ stores: checked.length === entry.available_stores.length ? [] : checked });
      })
    );
    root.querySelector(".opt-all")?.addEventListener("click", () => this._save({ stores: [] }));
    $$(".opt-week").forEach((b) => b.addEventListener("click", () => this._save({ week: b.dataset.week })));
    const notify = (changes) => this._save({ notify: changes });
    root.querySelector(".opt-n-enabled")?.addEventListener("change", (ev) => {
      const changes = { enabled: ev.target.checked };
      // Eerste keer aanzetten: kies de telefoon(s) alvast.
      if (ev.target.checked && !(entry.notify?.services || []).length)
        changes.services = this._notifyServices().filter((s) => s.startsWith("mobile_app_"));
      notify(changes);
    });
    $$(".opt-n-service").forEach((cb) =>
      cb.addEventListener("change", () => notify({ services: [...$$(".opt-n-service")].filter((c) => c.checked).map((c) => c.value) }))
    );
    $$(".opt-n-when").forEach((b) => b.addEventListener("click", () => notify({ when: b.dataset.when })));
    $$(".opt-n-day").forEach((b) =>
      b.addEventListener("click", () => {
        const days = new Set(entry.notify?.days || []);
        if (days.has(b.dataset.day)) days.delete(b.dataset.day);
        else days.add(b.dataset.day);
        if (!days.size) {
          toast(this, "Kies minstens één dag.");
          return;
        }
        notify({ days: DAYS.map(([v]) => v).filter((d) => days.has(d)) });
      })
    );
    root.querySelector(".opt-n-time")?.addEventListener("change", (ev) => ev.target.value && notify({ time: ev.target.value }));
    root.querySelector(".opt-n-only-new")?.addEventListener("change", (ev) => notify({ only_new: ev.target.checked }));
    $$(".opt-n-source").forEach((cb) =>
      cb.addEventListener("change", () => {
        const sources = [...$$(".opt-n-source")].filter((c) => c.checked).map((c) => c.value);
        if (!sources.length) {
          toast(this, "Kies minstens één bron.");
          cb.checked = true;
          return;
        }
        notify({ sources });
      })
    );
    root.querySelector(".opt-n-max")?.addEventListener("change", (ev) => {
      const value = Math.min(50, Math.max(1, Number(ev.target.value) || 10));
      notify({ max_items: value });
    });
    root.querySelector(".opt-n-test")?.addEventListener("click", () => this._testNotify(entry));
    root.querySelector(".opt-assist")?.addEventListener("change", (ev) => this._save({ assist: { enabled: ev.target.checked } }));
    root.querySelector(".opt-url-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const url = root.querySelector(".opt-url").value.trim();
      if (url) this._save({ url });
    });
  }
}

if (!customElements.get("bonusscanner-panel")) customElements.define("bonusscanner-panel", BonusscannerPanel);
