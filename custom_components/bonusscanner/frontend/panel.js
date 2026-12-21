// BonusScanner-paneel voor de zijbalk van Home Assistant.
// Vanilla web component, geen build-stap nodig.

import {
  LOGO_CSS,
  SPARK_CSS,
  addToList,
  discount,
  esc,
  euro,
  friendly,
  logoHtml,
  money,
  norm,
  period,
  scanSummary,
  sparkline,
  targetFor,
  toast,
  todoLists,
  uploadReceipt,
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
    this._view = "deals"; // deals | list | favorites | settings
    this._store = "";
    this._query = "";
    this._target = AUTO;
    this._entryId = null;
    this._data = null;
    this._error = null;
    this._busy = false;
    this._saving = false;
    this._added = new Set();
    this._refs = [];
    this._editFav = null;
    this._openFav = new Set();
    this._scanning = false;
    if (location.hash === "#bon") this._view = "favorites";
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    // Vanuit de boodschappenkaart: /bonusscanner#bon opent de bon om te controleren.
    if (location.hash === "#bon") {
      if (!this._bonSeen) {
        this._bonSeen = true;
        this._view = "favorites";
        if (!first) this._load();
      }
    } else this._bonSeen = false;
    if (first) this._load();
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
  }

  connectedCallback() {
    // Screenshot plakken (Ctrl+V) in de Favorieten-tab: meteen als bon inlezen.
    this._onPaste = (ev) => {
      if (this._view !== "favorites" || this._scanning || !this._entry) return;
      const file = [...(ev.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
      if (file) {
        ev.preventDefault();
        this._scan(this._entry, file);
      }
    };
    window.addEventListener("paste", this._onPaste);
  }

  disconnectedCallback() {
    window.removeEventListener("paste", this._onPaste);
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

  _ref(hit) {
    this._refs.push(hit);
    return this._refs.length - 1;
  }

  async _ws(message, done) {
    try {
      this._data = await this._hass.callWS(message);
      if (done) toast(this, done);
    } catch (err) {
      toast(this, `Mislukt: ${err?.message || err}`);
    }
    this._render();
  }

  _feedback(entry, hit, value) {
    const term = hit.match;
    const done =
      value === true ? `Onthouden: ${hit.title} geldt voor ${term}` : value === false ? `Onthouden: ${hit.title} hoort niet bij ${term}` : `Keuze voor ${term} vergeten`;
    return this._ws({ type: "bonusscanner/feedback", entry_id: entry.entry_id, term, deal_key: hit.deal_key, value, title: hit.title }, done);
  }

  async _scan(entry, file) {
    if (!file) return;
    this._scanning = true;
    this._view = "favorites";
    this._render();
    try {
      const res = await uploadReceipt(this._hass, file, entry.entry_id);
      toast(this, scanSummary(res.receipt));
      this._data = await this._hass.callWS({ type: "bonusscanner/deals" });
    } catch (err) {
      toast(this, err?.message || String(err));
    }
    this._scanning = false;
    this._render();
  }

  _receiptReview(entry, r) {
    const cands = (r.candidates || []).filter((c) => !c.open);
    const opens = (r.candidates || []).filter((c) => c.open);
    const discounts = r.lines.reduce((sum, l) => sum + (l.discount || 0), 0);
    const rows = r.lines
      .map((line, i) => {
        const prop = r.proposal?.[i] || {};
        const chosen = prop.match ? `${prop.match.open ? "open" : "done"}|${prop.match.todo_entity || ""}|${prop.match.uid}` : prop.extra ? "__extra" : "";
        const opts = [
          `<option value="">Niet meetellen</option>`,
          cands.length
            ? `<optgroup label="Al afgevinkt">${cands
                .map((c) => {
                  const v = `done|${c.todo_entity || ""}|${c.uid}`;
                  return `<option value="${esc(v)}" ${v === chosen ? "selected" : ""}>${esc(c.item)} · ${esc(c.store || "")} · ${esc(String(c.date).slice(8, 10))}-${esc(String(c.date).slice(5, 7))}${c.amount != null ? ` (${c.estimate ? "≈ " : ""}${esc(money(c.amount))})` : ""}</option>`;
                })
                .join("")}</optgroup>`
            : "",
          opens.length
            ? `<optgroup label="Nog op je lijst: wordt afgevinkt">${opens
                .map((c) => {
                  const v = `open|${c.todo_entity || ""}|${c.uid}`;
                  return `<option value="${esc(v)}" ${v === chosen ? "selected" : ""}>✓ ${esc(c.item)} · ${esc(friendly(this._hass, c.todo_entity))}</option>`;
                })
                .join("")}</optgroup>`
            : "",
          line.discount ? `<option value="__extra" ${chosen === "__extra" ? "selected" : ""}>Korting buiten je lijst meetellen</option>` : "",
        ].join("");
        return `<tr class="${line.discount ? "has-disc" : ""}"><td><b>${esc(line.text)}</b><div class="muted-inline">${esc(line.qty)} × ${line.price != null ? esc(money(line.price / (line.qty || 1))) : "?"}</div></td>
          <td class="amt">${line.discount ? `<span class="disc">− ${esc(money(line.discount))}</span>` : `<span class="muted-inline">geen korting</span>`}</td>
          <td><select class="rc-link" data-line="${i}">${opts}</select></td></tr>`;
      })
      .join("");
    const gap = r.total_discount && r.total_discount - discounts > 0.01 ? r.total_discount - discounts : 0;
    return `<section class="card receipt" data-id="${esc(r.id)}">
      <h3><ha-icon icon="mdi:receipt-text-check-outline"></ha-icon>Bon controleren${r.store ? `: ${esc(r.store)}` : ""}${r.date ? ` · ${esc(r.date.slice(8, 10))}-${esc(r.date.slice(5, 7))}` : ""}</h3>
      <p class="muted">Kies per regel bij welk item hij hoort. Items die nog op je lijst staan worden bij bevestigen afgevinkt. Na bevestigen tellen de bedragen van de bon als exact en vervangen ze de schattingen.${discounts ? ` Totaal korting op de regels: <b>${esc(money(discounts))}</b>.` : ""}</p>
      ${gap ? `<p class="hint"><ha-icon icon="mdi:information-outline"></ha-icon>Op de bon staat ${esc(money(r.total_discount))} korting in totaal; ${esc(money(gap))} daarvan hoort niet bij een regel en telt niet mee.</p>` : ""}
      <table class="rc-table">${rows}</table>
      <div class="form-buttons"><button class="btn rc-confirm" data-id="${esc(r.id)}"><ha-icon icon="mdi:check"></ha-icon>Bevestigen</button><button class="link danger rc-delete" data-id="${esc(r.id)}">Bon weggooien</button></div>
    </section>`;
  }

  _receiptHistory(entry) {
    const done = (entry.receipts || []).filter((r) => r.status === "confirmed");
    if (!done.length) return "";
    const rows = done
      .map((r) => {
        const disc = (r.lines || []).reduce((sum, l) => sum + (l.discount || 0), 0);
        const day = r.date || String(r.created || "").slice(0, 10);
        return `<tr><td>${esc(day.slice(8, 10))}-${esc(day.slice(5, 7))}</td><td><b>${esc(r.store || "Bon")}</b><div class="muted-inline">${(r.lines || []).length} regels${r.total != null ? ` · totaal ${esc(money(r.total))}` : ""}</div></td>
          <td class="amt">${disc ? `<span class="disc">− ${esc(money(disc))}</span>` : ""}</td>
          <td><button class="link danger rc-undo" data-id="${esc(r.id)}" title="Bon verwijderen en zijn bedragen uit de bespaarteller halen">Verwijderen</button></td></tr>`;
      })
      .join("");
    return `<section class="card rc-history"><details class="sav-list"><summary>Verwerkte bonnen (${done.length})</summary>
      <p class="muted small">Verwijder je een bon, dan verdwijnen de kortingen die alleen van die bon kwamen, krijgen afgevinkte items hun oude bedrag terug en worden de onthouden prijzen teruggezet. Wat je op je lijst hebt afgevinkt, blijft afgevinkt. Bonnen blijven hier 30 dagen staan.</p>
      <table>${rows}</table></details></section>`;
  }

  _isFavorite(entry, name) {
    const n = norm(name);
    return (entry.favorites || []).some((f) => norm(f.name) === n || (f.aliases || []).includes(n));
  }

  _saveFavorites(entry, favorites, done) {
    return this._ws({ type: "bonusscanner/set_favorites", entry_id: entry.entry_id, favorites }, done);
  }

  _hitKey(entry, hit) {
    return `${entry.entry_id}|${hit.store}|${hit.title}|${hit.week}`;
  }

  _hits(entry) {
    if (this._view === "deals" && this._filter) {
      // Vanuit de tegels: zoektermen en lijst samen, zonder dubbele.
      const seen = new Set();
      let hits = [...entry.keyword_hits, ...entry.list_hits].filter((h) => {
        const key = `${h.store}|${h.title}|${h.week}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      });
      if (this._filter === "urgent") hits = hits.filter((h) => period(h).urgent);
      return hits.sort((a, b) => discount(b) - discount(a));
    }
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
    const current = this._view === "deals" && this._filter ? this._filter : this._view;
    const tile = (go, icon, value, label, title, cls = "") =>
      `<button class="stat ${cls} ${current === go ? "active" : ""}" data-go="${go}" title="${esc(title)}"><ha-icon icon="${icon}"></ha-icon><div><div class="stat-value">${esc(value)}</div><div class="stat-label">${esc(label)}</div></div></button>`;
    return `<div class="stats">
      ${tile("deals", "mdi:magnify", entry.keyword_hits.length, "vaste zoektermen", "Toon de aanbiedingen voor je vaste zoektermen")}
      ${tile("list", "mdi:cart-outline", entry.list_hits.length, "op je lijst", "Toon de aanbiedingen voor je boodschappenlijst")}
      ${tile("urgent", "mdi:timer-sand", urgent, "verloopt binnenkort", "Toon wat vandaag of morgen afloopt", urgent ? "warn" : "")}
      ${tile("best", "mdi:percent-outline", best ? `${best}%` : "–", "hoogste korting", "Toon alle aanbiedingen, hoogste korting eerst")}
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
        : `<button class="add deal-add" data-ref="${this._ref(hit)}" ${added ? "disabled" : ""}><ha-icon icon="${added ? "mdi:check" : "mdi:playlist-plus"}"></ha-icon>Op lijst</button>`;
    return `<article class="deal">
      <header>${logoHtml(hit.store, 28, icons)}<span class="deal-store">${esc(hit.store)}</span><span class="pill ${p.urgent ? "urgent" : ""} ${p.upcoming ? "upcoming" : ""}" title="${esc(p.label)}">${esc(p.short)}</span></header>
      <div class="deal-title">${title}</div>
      <div class="deal-offer">${hit.deal_text ? `<span class="offer">${esc(hit.deal_text)}</span>` : ""}${discount(hit) ? `<span class="pct" title="${hit.discount_pct ? "Korting" : "Berekend uit de actie"}">-${esc(Math.round(discount(hit)))}%</span>` : ""}${hit.size ? `<span class="size">${esc(hit.size)}</span>` : ""}</div>
      <div class="deal-why">${why}</div>
      ${this._generalHtml(hit)}
      <footer><div class="prices"><span class="price">${esc(euro(hit.price_now))}</span>${was}</div><div class="actions">${this._starHtml(entry, hit)}${action}</div></footer>
    </article>`;
  }

  _generalHtml(hit) {
    const ref = this._ref(hit);
    if (hit.general)
      return `<div class="general"><span class="general-q"><ha-icon icon="mdi:help-circle-outline"></ha-icon>Algemene actie. Valt <b>${esc(hit.match)}</b> hieronder?</span>
        <span class="fb-row"><button class="fb yes" data-ref="${ref}" title="Ja, onthouden"><ha-icon icon="mdi:check"></ha-icon>Klopt</button><button class="fb no" data-ref="${ref}" title="Nee, niet meer tonen bij ${esc(hit.match)}"><ha-icon icon="mdi:close"></ha-icon>Hoort er niet bij</button></span></div>`;
    if (hit.confirmed)
      return `<div class="general ok"><ha-icon icon="mdi:check-decagram-outline"></ha-icon>Door jou bevestigd voor <b>${esc(hit.match)}</b><button class="link fb-forget" data-ref="${ref}">vergeten</button></div>`;
    return "";
  }

  _starHtml(entry, hit) {
    if (!this._admin || hit.source === "favorite") return "";
    const on = this._isFavorite(entry, hit.match);
    return `<button class="star ${on ? "on" : ""}" data-ref="${this._ref(hit)}" title="${on ? "Al een favoriet" : `${esc(hit.match)} als favoriet volgen`}"><ha-icon icon="${on ? "mdi:star" : "mdi:star-outline"}"></ha-icon></button>`;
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
    if (this._view === "deals" && this._filter)
      intro = `<div class="filter-banner"><ha-icon icon="${this._filter === "urgent" ? "mdi:timer-sand" : "mdi:percent-outline"}"></ha-icon><span>${this._filter === "urgent" ? "Verloopt binnenkort: wat vandaag of morgen afloopt, van je zoektermen en je lijst." : "Alle aanbiedingen van je zoektermen en je lijst, hoogste korting eerst."}</span><button class="link clear-filter">Alles tonen</button></div>`;
    else if (this._view === "deals") intro = this._termsEditor(entry, true);
    else if (!entry.todo_entities.length)
      return `<div class="empty-state"><ha-icon icon="mdi:format-list-checks"></ha-icon><p>Kies eerst welke boodschappenlijsten BonusScanner mag doorzoeken.</p><button class="primary go-settings">Naar instellingen</button></div>`;
    else intro = `<div class="terms compact">${entry.todo_entities.map((id) => `<span class="term static"><ha-icon icon="mdi:format-list-checks"></ha-icon>${esc(friendly(this._hass, id))}</span>`).join("")}</div>`;

    let body;
    if (this._view === "deals" && !this._filter && !entry.keywords.length) {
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

  // ---------- favorieten ----------
  _favStatsText(stats, current) {
    if (!stats || !stats.count) return "Nog geen historie. BonusScanner houdt vanaf nu bij wanneer dit in de aanbieding is.";
    const parts = [];
    const main = stats.stores[0];
    if (!stats.enough) parts.push(`${stats.count} van ${6} acties gezien; topdeals volgen daarna.`);
    if (main?.every_weeks) parts.push(`Meestal elke ${String(main.every_weeks).replace(".", ",")} weken bij ${main.store}.`);
    else if (main) parts.push(`${main.count}× gezien bij ${main.store}.`);
    if (stats.avg_pct) parts.push(`Gemiddeld ${stats.avg_pct}% korting${stats.top_from ? `, topdeal vanaf ${stats.top_from}%` : ""}.`);
    if (!current && main) {
      parts.push(`Laatst: ${main.weeks_ago === 0 ? "deze week" : main.weeks_ago === 1 ? "vorige week" : `${main.weeks_ago} weken geleden`}.`);
      if (main.every_weeks && main.weeks_ago >= main.every_weeks * 0.8) parts.push(`Bij ${main.store} zit de volgende eraan te komen (verwachting).`);
    }
    return parts.join(" ");
  }

  _thresholdText(f) {
    const parts = [];
    if (f.only_top) parts.push("alleen topdeals");
    if (f.min_pct) parts.push(`≥ ${f.min_pct}%`);
    if (f.max_price) parts.push(`≤ ${money(f.max_price)} p/st`);
    return parts.length ? parts.join(" · ") : "elke actie";
  }

  _favHitRow(hit, entry) {
    const icons = this._data?.icons || {};
    const p = period(hit);
    const ref = this._ref(hit);
    const unit = hit.unit_price_deal ? `<span class="unit">${esc(money(hit.unit_price_deal))} p/st</span>` : "";
    return `<div class="fav-hit ${hit.meets ? "" : "below"}">
      ${logoHtml(hit.store, 30, icons)}
      <div class="fav-hit-text">
        <div class="fav-hit-title">${hit.url ? `<a href="${esc(hit.url)}" target="_blank" rel="noreferrer">${esc(hit.title)}</a>` : esc(hit.title)}</div>
        <div class="fav-hit-sub">${hit.top ? `<span class="topdeal" title="${hit.top_reason === "feed" ? "Volgens de bron: beste prijs in 4 weken" : hit.top_reason === "price" ? "Laagste prijs per stuk in een half jaar" : "Bij de beste 20% die je zag"}"><ha-icon icon="mdi:trophy-outline"></ha-icon>Topdeal</span>` : ""}${hit.deal_text ? `<b>${esc(hit.deal_text)}</b>` : ""}${discount(hit) ? `<span class="pct">-${esc(Math.round(discount(hit)))}%</span>` : ""}<span class="${p.urgent ? "urgent" : p.upcoming ? "upcoming" : ""}">${esc(p.short)}</span>${hit.meets ? "" : `<span class="muted-inline">haalt je drempel niet</span>`}</div>
      </div>
      <div class="fav-hit-price">${esc(euro(hit.price_now))}${unit}<button class="add fav-add" data-ref="${ref}" ${this._added.has(this._hitKey(entry, hit)) ? "disabled" : ""}><ha-icon icon="mdi:playlist-plus"></ha-icon>Op lijst</button></div>
    </div>${this._generalHtml(hit)}`;
  }

  _favEditor(entry, f) {
    const stores = entry.available_stores;
    const sel = new Set(f.stores || []);
    return `<form class="fav-form" data-id="${esc(f.id || "")}">
      <label>Naam<input name="name" value="${esc(f.name || "")}" required placeholder="bv. Amstel Radler"></label>
      <label>Valt ook onder <span class="muted-inline">(komma's; bv. amstel, bier)</span><input name="aliases" value="${esc((f.aliases || []).join(", "))}" placeholder="extra zoekwoorden"></label>
      <label>Niet als de titel bevat <span class="muted-inline">(komma's)</span><input name="exclude" value="${esc((f.exclude || []).join(", "))}" placeholder="bv. 0.0"></label>
      <div class="row3">
        <label>Normale prijs p/st<input name="normal_price" inputmode="decimal" value="${f.normal_price != null ? esc(String(f.normal_price).replace(".", ",")) : ""}" placeholder="€"></label>
        <label>Min. % korting<input name="min_pct" type="number" min="1" max="99" value="${esc(f.min_pct ?? "")}"></label>
        <label>Max. € p/st<input name="max_price" inputmode="decimal" value="${f.max_price != null ? esc(String(f.max_price).replace(".", ",")) : ""}"></label>
      </div>
      <div class="store-picks"><span class="muted-inline">Winkels (geen keuze = je algemene winkels):</span>${stores.map((st) => `<label class="pick ${sel.has(st) ? "on" : ""}"><input type="checkbox" name="stores" value="${esc(st)}" ${sel.has(st) ? "checked" : ""}>${esc(st)}</label>`).join("")}</div>
      <label class="switch"><input type="checkbox" name="only_top" ${f.only_top ? "checked" : ""}><span>Alleen topdeals melden</span></label>
      <label class="switch"><input type="checkbox" name="notify" ${f.notify !== false ? "checked" : ""}><span>Melden als de drempel gehaald wordt</span></label>
      <div class="form-buttons"><button type="submit" class="btn">Opslaan</button><button type="button" class="link fav-cancel">Annuleren</button>${f.id ? `<button type="button" class="link danger fav-delete">Verwijderen</button>` : ""}</div>
    </form>`;
  }

  _favCard(entry, f) {
    const hits = (entry.favorite_hits || []).filter((h) => h.favorite_id === f.id);
    hits.sort((a, b) => Number(period(a).upcoming) - Number(period(b).upcoming) || Number(b.meets) - Number(a.meets) || Number(b.top) - Number(a.top) || discount(b) - discount(a));
    const stats = entry.favorite_stats?.[f.id];
    const open = this._openFav.has(f.id);
    const best = hits[0];
    const state = !best ? "none" : best.top && best.meets ? "top" : best.meets ? "meets" : "below";
    const label = { none: "Nu niet in de aanbieding", top: "Topdeal!", meets: "In de aanbieding", below: "In de aanbieding, onder je drempel" }[state];
    const editing = this._editFav === f.id;
    return `<article class="fav ${state}">
      <header>
        <ha-icon class="fav-star" icon="${state === "top" ? "mdi:trophy" : "mdi:star"}"></ha-icon>
        <div class="fav-head"><div class="fav-name">${esc(f.name)}</div><div class="fav-meta">${esc(this._thresholdText(f))}${f.normal_price ? ` · normaal ${esc(money(f.normal_price))}` : ""}${entry.paid?.[f.id] ? ` · <span title="${esc(entry.paid[f.id].line || "")}">laatst betaald ${esc(money(entry.paid[f.id].price))}${entry.paid[f.id].store ? ` bij ${esc(entry.paid[f.id].store)}` : ""}${entry.paid[f.id].date ? ` (bon ${esc(String(entry.paid[f.id].date).slice(8, 10))}-${esc(String(entry.paid[f.id].date).slice(5, 7))})` : ""}</span>` : ""}${(f.aliases || []).length ? ` · ook: ${esc(f.aliases.join(", "))}` : ""}${f.notify === false ? ` · <ha-icon icon="mdi:bell-off-outline"></ha-icon>` : ""}</div></div>
        <span class="state ${state}">${label}</span>
        ${this._admin ? `<button class="icon-btn fav-edit" data-id="${esc(f.id)}" title="Aanpassen"><ha-icon icon="mdi:pencil-outline"></ha-icon></button>` : ""}
      </header>
      ${editing ? this._favEditor(entry, f) : ""}
      ${best ? this._favHitRow(best, entry) : ""}
      ${hits.length > 1 ? `<button class="link fav-more" data-id="${esc(f.id)}">${open ? "Minder" : `Nog ${hits.length - 1} ${hits.length === 2 ? "actie" : "acties"}`}</button>${open ? hits.slice(1).map((h) => this._favHitRow(h, entry)).join("") : ""}` : ""}
      <div class="history">${sparkline(stats?.weeks || [], stats?.top_from)}<p class="muted small">${esc(this._favStatsText(stats, best))}</p></div>
    </article>`;
  }

  _savingsCard(entry) {
    const s = entry.savings || { month: { total: 0, exact: 0, estimated: 0, actions: 0, unpriced: 0 }, months: [], recent: [], year_total: 0 };
    const m = s.month;
    const max = Math.max(1, ...s.months.map((x) => x.total));
    const bars = s.months
      .slice(-6)
      .map((x) => {
        const [y, mo] = x.month.split("-");
        const name = new Date(Number(y), Number(mo) - 1, 1).toLocaleDateString("nl-NL", { month: "short" });
        return `<div class="mbar" title="${esc(money(x.total))}${x.estimated ? `, waarvan ≈ ${esc(money(x.estimated))} geschat` : ""}"><div class="mstack" style="height:${((x.total / max) * 60).toFixed(1)}px"><div class="mexact" style="height:${x.total ? ((x.exact / x.total) * 100).toFixed(1) : 0}%"></div></div><span>${esc(name)}</span></div>`;
      })
      .join("");
    const src = { exact: "zelf ingevuld", feed: "prijs uit de actie", normal: "≈ normale prijs van je favoriet", remembered: "≈ eerder ingevuld of van een bon", history: "≈ prijs uit de historie" };
    const rows = (s.recent || [])
      .map((r) => {
        const amount = r.amount == null ? `<span class="muted-inline">geen prijs</span>` : `${r.estimate ? "≈ " : ""}${esc(money(r.amount))}`;
        const fix =
          r.price_source === "exact" || r.price_source === "feed"
            ? ""
            : `<input class="saving-price" data-entity="${esc(r.todo_entity)}" data-uid="${esc(r.uid)}" inputmode="decimal" placeholder="prijs p/st" title="Normale prijs per stuk invullen">`;
        return `<tr><td>${esc(r.date.slice(8, 10))}-${esc(r.date.slice(5, 7))}</td><td><b>${esc(r.item)}</b><div class="muted-inline">${esc(r.store)} · ${esc(r.deal_text || "")}${r.price ? ` · ${esc(money(r.price))} p/st, ${esc(src[r.price_source] || "")}` : ""}</div></td><td class="amt">${amount}</td><td>${fix}</td></tr>`;
      })
      .join("");
    return `<section class="card savings">
      <h3><ha-icon icon="mdi:piggy-bank-outline"></ha-icon>Bespaarteller<label class="btn scan ${this._scanning ? "busy" : ""}" title="Foto of screenshot van je kassabon (ook een digitale bon uit de AH- of Jumbo-app). Je kunt een afbeelding ook hierheen slepen of plakken."><input type="file" accept="image/*" class="rc-file" hidden ${this._scanning ? "disabled" : ""}><ha-icon icon="${this._scanning ? "mdi:loading" : "mdi:camera-outline"}" class="${this._scanning ? "spin" : ""}"></ha-icon>${this._scanning ? "Bon wordt gelezen…" : "Bon toevoegen"}</label></h3>
      <p class="muted small drop-hint">Maak een foto, kies een screenshot (bijv. een digitale bon uit de AH-app), of sleep of plak een afbeelding hier.</p>
      <div class="sav-top">
        <div><div class="sav-big">${esc(money(m.total))}</div><div class="muted small">deze maand${m.estimated ? `, waarvan ≈ ${esc(money(m.estimated))} geschat` : ""} · ${m.actions} ${m.actions === 1 ? "actie" : "acties"}${m.unpriced ? ` (${m.unpriced} zonder prijs)` : ""} · dit jaar ${esc(money(s.year_total))}</div></div>
        ${bars ? `<div class="mbars">${bars}</div>` : ""}
      </div>
      ${rows ? `<details class="sav-list"><summary>Laatst afgevinkt</summary><table>${rows}</table></details>` : `<p class="muted small">Vink in de boodschappenkaart een item met een actie af, dan telt het hier mee. Weet BonusScanner de prijs niet, dan vraagt de kaart erom.</p>`}
    </section>`;
  }

  _favoritesView(entry) {
    const favs = entry.favorites || [];
    const n = entry.notify || {};
    const notifyHint = !n.enabled
      ? `Meldingen staan uit. <button class="link go-settings">Zet ze aan</button> om een pushbericht te krijgen als een favoriet de drempel haalt.`
      : !(n.sources || []).includes("favorite")
        ? `Meldingen voor favorieten staan uit. <button class="link n-add-fav">Aanzetten</button>`
        : "";
    const add = this._admin
      ? this._editFav === "__new__"
        ? `<section class="card">${this._favEditor(entry, { notify: true })}</section>`
        : `<button class="btn fav-new"><ha-icon icon="mdi:star-plus-outline"></ha-icon>Favoriet toevoegen</button>`
      : "";
    const pending = (entry.receipts || []).filter((r) => r.status === "pending");
    return `${this._savingsCard(entry)}
      ${pending.map((r) => this._receiptReview(entry, r)).join("")}
      ${this._receiptHistory(entry)}
      <div class="fav-toolbar">${add}${notifyHint ? `<p class="hint"><ha-icon icon="mdi:bell-outline"></ha-icon>${notifyHint}</p>` : ""}</div>
      ${favs.length ? `<div class="favs">${favs.map((f) => this._favCard(entry, f)).join("")}</div>` : `<div class="empty-state"><ha-icon icon="mdi:star-outline"></ha-icon><p>Nog geen favorieten. Voeg er een toe, of tik op de ster bij een aanbieding.</p></div>`}`;
  }

  _receiptSettings(entry) {
    const ents = this._data?.ai_task_entities || [];
    const cur = entry.receipt_settings?.ai_task_entity || "";
    const disabled = this._saving ? "disabled" : "";
    return `<section class="card">
      <h3><ha-icon icon="mdi:receipt-text-outline"></ha-icon>Bonnetje scannen</h3>
      <p class="muted">Een foto van je kassabon gaat via de AI Task van Home Assistant naar een AI-integratie die foto's leest, zoals Google Gemini (gratis tier), OpenAI, Claude of lokaal Ollama met een vision-model. De foto blijft 30 dagen in je mediamap.</p>
      ${ents.length
        ? `<label class="target">AI Task <select class="opt-ai-task" ${disabled}><option value="">Standaard van Home Assistant</option>${ents.map((id) => `<option value="${esc(id)}" ${id === cur ? "selected" : ""}>${esc(friendly(this._hass, id))}</option>`).join("")}</select></label>
           <p class="muted small">${entry.ai_task_used ? `Gebruikt: <b>${esc(friendly(this._hass, entry.ai_task_used))}</b>${cur ? "" : entry.ai_task_used === entry.ai_task_default ? " (standaard van Home Assistant)" : entry.ai_task_default ? " (de standaard van Home Assistant kan geen foto's lezen)" : " (geen standaard ingesteld in Home Assistant)"}.` : ""} Standaard volgt de AI Task uit Instellingen → Systeem → AI Task, ook als je die later wijzigt. Kies hier alleen iets als BonusScanner een andere moet gebruiken.</p>`
        : `<p class="warn"><ha-icon icon="mdi:alert-outline"></ha-icon>Geen AI Task gevonden die foto's kan lezen. Voeg bijvoorbeeld de integratie Google Generative AI toe (gratis tier); daarna verschijnt hij hier.</p>`}
    </section>`;
  }

  _learnedView(entry) {
    const list = entry.feedback || [];
    const rows = list
      .map((f, i) => `<li class="${f.value ? "yes" : "no"}"><ha-icon icon="${f.value ? "mdi:check-circle-outline" : "mdi:close-circle-outline"}"></ha-icon><span><b>${esc(f.term)}</b> ${f.value ? "valt onder" : "hoort niet bij"} <i>${esc(f.title)}</i></span><button class="link fb-undo" data-i="${i}">Vergeten</button></li>`)
      .join("");
    return `<section class="card">
      <h3><ha-icon icon="mdi:school-outline"></ha-icon>Geleerde keuzes</h3>
      <p class="muted">Bij algemene acties (“Alle Amstel …”) kies je of jouw product eronder valt. BonusScanner onthoudt dat per product en actie, ook als de actie later terugkomt.</p>
      ${rows ? `<ul class="learned">${rows}</ul>` : `<p class="muted small">Nog geen keuzes. Ze verschijnen hier zodra je bij een algemene actie op Klopt of Hoort er niet bij tikt.</p>`}
    </section>`;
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
        <p class="muted">Krijg een pushbericht als een favoriet de drempel haalt, of als iets van je vaste zoektermen of je boodschappenlijst in de aanbieding is.</p>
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
            <label class="check"><input type="checkbox" class="opt-n-source" value="favorite" ${(n.sources || []).includes("favorite") ? "checked" : ""} ${disabled}><ha-icon icon="mdi:star-outline"></ha-icon>Favorieten (drempel gehaald)</label>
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
      "Is er iets van mijn favorieten in de aanbieding?",
      "Hoeveel heb ik deze maand bespaard?",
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
      ${this._learnedView(entry)}
      ${this._receiptSettings(entry)}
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
    this._refs = [];
    const search = this.shadowRoot.querySelector(".search");
    const hadFocus = search && this.shadowRoot.activeElement === search;
    const caret = hadFocus ? search.selectionStart : null;

    let content;
    if (this._error) content = `<p class="warn"><ha-icon icon="mdi:alert-outline"></ha-icon>Fout: ${esc(this._error)}</p>`;
    else if (!this._data) content = `<div class="empty-state"><ha-icon icon="mdi:loading" class="spin"></ha-icon><p>Laden…</p></div>`;
    else if (!entry) content = `<div class="empty-state"><ha-icon icon="mdi:puzzle-outline"></ha-icon><p>HA BonusScanner is nog niet ingesteld of niet geladen.</p></div>`;
    else
      content =
        this._view === "settings" ? this._settingsView(entry) : this._view === "favorites" ? this._favoritesView(entry) : this._dealsView(entry);

    const tab = (id, icon, label, count) =>
      `<button class="tab ${this._view === id ? "active" : ""}" data-view="${id}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span>${count !== undefined ? `<span class="badge">${count}</span>` : ""}</button>`;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color);
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); --radius: var(--ha-card-border-radius, 12px); }
        ${LOGO_CSS}
        ${SPARK_CSS}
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
        .stat { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: var(--radius); background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); font: inherit; color: inherit; text-align: left; cursor: pointer; transition: border-color .15s, box-shadow .15s; }
        .stat:hover { border-color: var(--primary-color); }
        .stat:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
        .stat.active { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color) inset; }
        .filter-banner { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 12px; margin-bottom: 12px; border-radius: 10px; background: rgba(var(--rgb-primary-color, 3,169,244), .1); font-size: 14px; }
        .filter-banner span { flex: 1; }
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
        .actions { display: inline-flex; align-items: center; gap: 6px; }
        .star { border: none; background: none; color: var(--secondary-text-color); cursor: pointer; width: 32px; height: 32px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; --mdc-icon-size: 20px; }
        .star:hover { background: rgba(127,127,127,.12); }
        .star.on { color: #f9a825; }
        .general { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; padding: 6px 8px; border-radius: 8px; font-size: 12px; background: rgba(var(--rgb-warning-color, 255,166,0), .12); }
        .general-q { display: block; line-height: 1.4; --mdc-icon-size: 16px; }
        .general-q ha-icon { vertical-align: -3px; margin-right: 4px; }
        .general.ok { display: block; line-height: 1.4; }
        .general.ok ha-icon { vertical-align: -3px; margin-right: 4px; }
        .general.ok { justify-content: flex-start; background: rgba(var(--rgb-success-color, 67,160,71), .12); --mdc-icon-size: 16px; color: var(--success-color, #43a047); }
        .general.ok b { color: var(--primary-text-color); }
        .general.ok .link { margin-left: 6px; font-size: 12px; }
        .fb-row { display: inline-flex; gap: 4px; }
        .fb { display: inline-flex; align-items: center; gap: 2px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: inherit; border-radius: 999px; padding: 2px 8px; font: inherit; font-size: 12px; cursor: pointer; --mdc-icon-size: 14px; }
        .fb.yes:hover { border-color: var(--success-color, #43a047); color: var(--success-color, #43a047); }
        .fb.no:hover { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
        .fav-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 12px; }
        .favs { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 12px; }
        .fav { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: var(--radius); background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color); }
        .fav.top { border-color: var(--success-color, #43a047); box-shadow: 0 0 0 1px var(--success-color, #43a047) inset; }
        .fav header { display: flex; align-items: center; gap: 10px; }
        .fav-star { color: #f9a825; --mdc-icon-size: 22px; }
        .fav.top .fav-star { color: var(--success-color, #43a047); }
        .fav-head { flex: 1; min-width: 0; }
        .fav-name { font-size: 16px; font-weight: 500; }
        .fav-meta { font-size: 12px; color: var(--secondary-text-color); display: flex; align-items: center; gap: 2px; flex-wrap: wrap; --mdc-icon-size: 14px; }
        .state { font-size: 11px; font-weight: 500; padding: 2px 8px; border-radius: 999px; white-space: nowrap; background: var(--secondary-background-color); color: var(--secondary-text-color); }
        .state.top { background: var(--success-color, #43a047); color: #fff; }
        .state.meets { background: rgba(var(--rgb-primary-color, 3,169,244), .14); color: var(--primary-color); }
        .fav-hit { display: flex; gap: 10px; align-items: flex-start; padding: 8px; border-radius: 10px; background: var(--secondary-background-color); }
        .fav-hit.below { opacity: .65; }
        .fav-hit-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
        .fav-hit-title { font-size: 14px; font-weight: 500; }
        .fav-hit-title a { color: inherit; text-decoration: none; }
        .fav-hit-sub { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 12px; color: var(--secondary-text-color); }
        .fav-hit-sub b { color: var(--primary-color); font-weight: 500; }
        .topdeal { display: inline-flex; align-items: center; gap: 2px; padding: 1px 6px; border-radius: 6px; background: var(--success-color, #43a047); color: #fff; font-weight: 600; --mdc-icon-size: 13px; }
        .fav-hit-price { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; font-weight: 600; }
        .unit { font-size: 11px; font-weight: 400; color: var(--secondary-text-color); }
        .muted-inline { color: var(--secondary-text-color); font-size: 12px; font-weight: 400; }
        .urgent { color: var(--error-color, #db4437); font-weight: 500; }
        .upcoming { color: var(--info-color, #039be5); }
        .fav-more { font-size: 13px; align-self: flex-start; }
        .history .muted { margin: 6px 0 0; }
        .fav-form { display: flex; flex-direction: column; gap: 10px; padding: 12px; border-radius: 10px; background: var(--secondary-background-color); }
        .fav-form label:not(.switch):not(.pick) { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color); }
        .fav-form input:not([type=checkbox]) { font: inherit; color: var(--primary-text-color); background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 8px; padding: 7px 10px; }
        .row3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
        .row3 input { width: 100%; min-width: 0; box-sizing: border-box; }
        .store-picks { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
        .pick { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--divider-color); font-size: 12px; cursor: pointer; }
        .pick.on { border-color: var(--primary-color); color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
        .pick input { display: none; }
        .form-buttons { display: flex; gap: 16px; align-items: center; }
        .danger { color: var(--error-color, #db4437); margin-left: auto; }
        .sav-top { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 16px; }
        .sav-big { font-size: 32px; font-weight: 500; line-height: 1.1; color: var(--success-color, #43a047); }
        .mbars { display: flex; align-items: flex-end; gap: 8px; height: 80px; }
        .mbar { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 4px; font-size: 11px; color: var(--secondary-text-color); height: 100%; }
        .mstack { width: 22px; min-height: 2px; border-radius: 4px 4px 0 0; background: rgba(var(--rgb-success-color, 67,160,71), .35); display: flex; flex-direction: column-reverse; overflow: hidden; }
        .mexact { background: var(--success-color, #43a047); }
        .sav-list { margin-top: 12px; }
        .rc-history .sav-list { margin-top: 0; }
        .rc-history .muted.small { margin: 8px 0 0; }
        .sav-list summary { cursor: pointer; font-size: 13px; color: var(--primary-color); }
        .sav-list table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
        .sav-list td { padding: 6px 4px; border-top: 1px solid var(--divider-color); vertical-align: top; }
        .sav-list .amt { text-align: right; white-space: nowrap; font-weight: 500; }
        .saving-price { width: 80px; font: inherit; font-size: 12px; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
        .card h3 .scan { margin-left: auto; font-size: 13px; padding: 6px 12px; cursor: pointer; }
        .card h3 .scan ha-icon { color: inherit; --mdc-icon-size: 18px; }
        .card h3 .scan.busy { opacity: .7; cursor: default; }
        .receipt { border-color: var(--primary-color); }
        .card.savings.drop { border-color: var(--primary-color); border-style: dashed; background: rgba(var(--rgb-primary-color, 3,169,244), .06); }
        .drop-hint { margin: 2px 0 8px; }
        .rc-table { width: 100%; border-collapse: collapse; font-size: 13px; margin: 8px 0 12px; }
        .rc-table td { padding: 8px 4px; border-top: 1px solid var(--divider-color); vertical-align: middle; }
        .rc-table .amt { white-space: nowrap; text-align: right; }
        .rc-table select { max-width: 280px; width: 100%; font-size: 13px; }
        .disc { color: var(--success-color, #43a047); font-weight: 600; }
        ul.learned { list-style: none; margin: 0; padding: 0; }
        ul.learned li { display: flex; align-items: center; gap: 8px; padding: 8px 0; border-top: 1px solid var(--divider-color); font-size: 14px; }
        ul.learned li span { flex: 1; }
        ul.learned li.yes ha-icon { color: var(--success-color, #43a047); }
        ul.learned li.no ha-icon { color: var(--error-color, #db4437); }
        @media (max-width: 600px) { .favs { grid-template-columns: 1fr; } .row3 { grid-template-columns: 1fr 1fr; } }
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
          ${tab("favorites", "mdi:star-outline", "Favorieten", entry ? new Set((entry.favorite_hits || []).filter((h) => h.meets).map((h) => h.favorite_id)).size : undefined)}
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
    $$(".tab").forEach((b) => b.addEventListener("click", () => { this._view = b.dataset.view; this._filter = null; this._store = ""; this._render(); }));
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
    $$(".deal-add").forEach((b) =>
      b.addEventListener("click", () => {
        const hit = this._refs[Number(b.dataset.ref)];
        if (hit) this._add(hit, entry);
      })
    );
    $$(".stat[data-go]").forEach((b) =>
      b.addEventListener("click", () => {
        const go = b.dataset.go;
        this._filter = go === "urgent" || go === "best" ? go : null;
        this._view = this._filter ? "deals" : go;
        this._store = "";
        this._render();
        root.querySelector(".tabs")?.scrollIntoView({ behavior: "smooth", block: "start" });
      })
    );
    root.querySelector(".clear-filter")?.addEventListener("click", () => { this._filter = null; this._render(); });

    if (!entry) return;
    const ref = (el) => this._refs[Number(el.dataset.ref)];
    $$(".fb.yes").forEach((b) => b.addEventListener("click", () => this._feedback(entry, ref(b), true)));
    $$(".fb.no").forEach((b) => b.addEventListener("click", () => this._feedback(entry, ref(b), false)));
    $$(".fb-forget").forEach((b) => b.addEventListener("click", () => this._feedback(entry, ref(b), null)));
    $$(".fb-undo").forEach((b) =>
      b.addEventListener("click", () => {
        const f = entry.feedback[Number(b.dataset.i)];
        this._ws({ type: "bonusscanner/feedback", entry_id: entry.entry_id, term: f.term, deal_key: f.deal_key, value: null }, `Keuze voor ${f.term} vergeten`);
      })
    );
    $$(".star").forEach((b) =>
      b.addEventListener("click", () => {
        const hit = ref(b);
        if (this._isFavorite(entry, hit.match)) {
          this._view = "favorites";
          this._render();
          return;
        }
        const name = hit.match.charAt(0).toUpperCase() + hit.match.slice(1);
        this._saveFavorites(entry, [...(entry.favorites || []), { name, notify: true }], `${name} is nu een favoriet`);
      })
    );
    $$(".fav-add").forEach((b) => b.addEventListener("click", () => this._add(ref(b), entry)));
    root.querySelector(".fav-new")?.addEventListener("click", () => { this._editFav = "__new__"; this._render(); });
    $$(".fav-edit").forEach((b) => b.addEventListener("click", () => { this._editFav = this._editFav === b.dataset.id ? null : b.dataset.id; this._render(); }));
    $$(".fav-more").forEach((b) =>
      b.addEventListener("click", () => {
        const id = b.dataset.id;
        if (this._openFav.has(id)) this._openFav.delete(id);
        else this._openFav.add(id);
        this._render();
      })
    );
    root.querySelector(".n-add-fav")?.addEventListener("click", () => this._save({ notify: { sources: [...new Set([...(entry.notify?.sources || []), "favorite"])] } }));
    $$(".fav-form").forEach((form) => {
      const id = form.dataset.id;
      form.querySelectorAll(".pick input").forEach((cb) => cb.addEventListener("change", () => cb.parentElement.classList.toggle("on", cb.checked)));
      form.querySelector(".fav-cancel").addEventListener("click", () => { this._editFav = null; this._render(); });
      form.querySelector(".fav-delete")?.addEventListener("click", () => {
        this._editFav = null;
        const fav = entry.favorites.find((f) => f.id === id);
        this._saveFavorites(entry, entry.favorites.filter((f) => f.id !== id), `${fav?.name || "Favoriet"} verwijderd`);
      });
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const el = form.elements;
        const list = (v) => v.split(",").map((x) => x.trim()).filter(Boolean);
        const num = (v) => (v.trim() ? Number(v.replace(",", ".")) : null);
        const fav = {
          ...(id ? entry.favorites.find((f) => f.id === id) : {}),
          name: el.name.value.trim(),
          aliases: list(el.aliases.value),
          exclude: list(el.exclude.value),
          stores: [...form.querySelectorAll("input[name=stores]:checked")].map((c) => c.value),
          normal_price: num(el.normal_price.value),
          min_pct: el.min_pct.value ? Number(el.min_pct.value) : null,
          max_price: num(el.max_price.value),
          only_top: el.only_top.checked,
          notify: el.notify.checked,
        };
        if (!fav.name) return;
        if ([fav.normal_price, fav.max_price].some((v) => v !== null && !(v >= 0))) {
          toast(this, "Vul prijzen in als getal, bv. 1,19");
          return;
        }
        const favorites = id ? entry.favorites.map((f) => (f.id === id ? fav : f)) : [...(entry.favorites || []), fav];
        this._editFav = null;
        this._saveFavorites(entry, favorites, `${fav.name} opgeslagen`);
      });
    });
    root.querySelector(".rc-file")?.addEventListener("change", (ev) => this._scan(entry, ev.target.files?.[0]));
    const savings = root.querySelector(".card.savings");
    if (savings) {
      savings.addEventListener("dragover", (ev) => { ev.preventDefault(); savings.classList.add("drop"); });
      savings.addEventListener("dragleave", () => savings.classList.remove("drop"));
      savings.addEventListener("drop", (ev) => {
        ev.preventDefault();
        savings.classList.remove("drop");
        const file = [...(ev.dataTransfer?.files || [])].find((f) => f.type.startsWith("image/"));
        if (file) this._scan(entry, file);
      });
    }
    root.querySelector(".opt-ai-task")?.addEventListener("change", (ev) => this._save({ receipts: { ai_task_entity: ev.target.value || null } }));
    $$(".rc-confirm").forEach((b) =>
      b.addEventListener("click", () => {
        const section = b.closest("section.receipt");
        const links = [...section.querySelectorAll(".rc-link")]
          .filter((sel) => sel.value)
          .map((sel) => {
            const line = Number(sel.dataset.line);
            if (sel.value === "__extra") return { line, extra: true };
            const [kind, todo_entity, ...rest] = sel.value.split("|");
            return { line, todo_entity: todo_entity || null, uid: rest.join("|"), open: kind === "open" };
          });
        const ticks = links.filter((l) => l.open).length;
        this._ws(
          { type: "bonusscanner/receipt_confirm", entry_id: entry.entry_id, receipt_id: b.dataset.id, links },
          `Bon verwerkt: ${links.length} ${links.length === 1 ? "regel" : "regels"} meegeteld${ticks ? `, ${ticks} afgevinkt op je lijst` : ""}; prijzen onthouden`
        );
      })
    );
    $$(".rc-undo").forEach((b) =>
      b.addEventListener("click", async () => {
        const r = (entry.receipts || []).find((x) => x.id === b.dataset.id);
        const name = `${r?.store || "deze bon"}${r?.date ? ` van ${r.date.slice(8, 10)}-${r.date.slice(5, 7)}` : ""}`;
        if (!window.confirm(`Bon ${name} verwijderen?\n\nDe bedragen van deze bon gaan uit de bespaarteller en de onthouden prijzen worden teruggezet. Afgevinkte items blijven afgevinkt.`)) return;
        try {
          const res = await this._hass.callWS({ type: "bonusscanner/receipt_delete", entry_id: entry.entry_id, receipt_id: b.dataset.id });
          this._data = res;
          const parts = [];
          if (res.restored) parts.push(`${res.restored} ${res.restored === 1 ? "besparing" : "besparingen"} teruggezet`);
          if (res.removed) parts.push(`${res.removed} extra ${res.removed === 1 ? "korting" : "kortingen"} weggehaald`);
          toast(this, `Bon verwijderd${parts.length ? `: ${parts.join(", ")}` : ""}`);
        } catch (err) {
          toast(this, `Mislukt: ${err?.message || err}`);
        }
        this._render();
      })
    );
    $$(".rc-delete").forEach((b) => b.addEventListener("click", () => this._ws({ type: "bonusscanner/receipt_delete", entry_id: entry.entry_id, receipt_id: b.dataset.id }, "Bon weggegooid")));
    $$(".saving-price").forEach((input) =>
      input.addEventListener("change", async () => {
        const price = Number(input.value.replace(",", "."));
        if (!(price > 0)) return;
        try {
          await this._hass.callWS({ type: "bonusscanner/saving", entry_id: entry.entry_id, todo_entity: input.dataset.entity, uid: input.dataset.uid, price });
          toast(this, "Prijs opgeslagen");
          await this._load();
        } catch (err) {
          toast(this, `Mislukt: ${err?.message || err}`);
        }
      })
    );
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
