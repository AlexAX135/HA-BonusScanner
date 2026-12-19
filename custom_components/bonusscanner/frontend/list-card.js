// BonusScanner-boodschappenlijstkaart. Wordt automatisch geladen via card.js.
//
// type: custom:bonusscanner-list-card
// entity: todo.boodschappen     de to-do-lijst
// title: Boodschappen           (optioneel, standaard de naam van de lijst)
// show_completed: true          afgevinkte items tonen (ingeklapt)
// expand_deals: false           alle aanbiedingen per item standaard opengeklapt
// exclude_stores: [Action]      deze winkels niet tonen (alleen in deze kaart)
// ask_price: true               bij afvinken om de prijs vragen als die onbekend is
// show_savings: true            besparing van deze maand in de kop
// show_scan: true               knop "Bonnetje scannen" in de kop
//
// Toont de lijst met per item de beste aanbieding die BonusScanner vond. Items
// toevoegen, hernoemen, afvinken en verwijderen kan direct in de kaart.

import { LOGO_CSS, STORE_OPTIONS, discount, esc, euro, friendly, logoHtml, money, needsPrice, norm, period, scanSummary, todoLists, uploadReceipt, wireLogos } from "./common.js";

const itemTerm = (summary) => norm(String(summary || "").replace(/^\s*\d+(?:[.,]\d+)?\s*(?:x|×|st\.?|stuks)?\s+/i, ""));

const DEALS_REFRESH_MS = 5 * 60 * 1000;
// De integratie zoekt ~2 s na een wijziging opnieuw; daarna halen we de treffers op.
const REMATCH_DELAY_MS = 3500;

// Beste eerst: nu geldig, hoogste korting, dan laagste prijs, specifiek boven algemeen, kortst geldig.
const priceOf = (hit) => (Number(hit.price_now) > 0 ? Number(hit.price_now) : Infinity);
const bestFirst = (a, b) =>
  Number(period(a).upcoming) - Number(period(b).upcoming) ||
  discount(b) - discount(a) ||
  (priceOf(a) === priceOf(b) ? 0 : priceOf(a) < priceOf(b) ? -1 : 1) ||
  Number(!!a.general) - Number(!!b.general) ||
  (period(a).days ?? 99) - (period(b).days ?? 99);

class BonusscannerListCard extends HTMLElement {
  static getStubConfig(hass) {
    return { entity: todoLists(hass)[0] || "", show_completed: true };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "todo" } } },
        { name: "title", selector: { text: {} } },
        { name: "show_completed", selector: { boolean: {} } },
        { name: "expand_deals", selector: { boolean: {} } },
        { name: "ask_price", selector: { boolean: {} } },
        { name: "show_savings", selector: { boolean: {} } },
        { name: "show_scan", selector: { boolean: {} } },
        {
          name: "exclude_stores",
          selector: { select: { multiple: true, custom_value: true, mode: "dropdown", options: STORE_OPTIONS } },
        },
      ],
      computeLabel: (s) =>
        ({
          entity: "Boodschappenlijst",
          title: "Titel",
          show_completed: "Afgevinkte items tonen",
          expand_deals: "Alle aanbiedingen per item standaard openklappen",
          ask_price: "Bij afvinken om de prijs vragen als die onbekend is",
          show_savings: "Besparing van deze maand tonen",
          show_scan: "Knop Bonnetje scannen tonen",
          exclude_stores: "Winkels niet tonen in deze kaart",
        })[s.name],
    };
  }

  setConfig(config) {
    if (!config.entity) throw new Error("Kies een to-do-lijst (entity: todo.…)");
    const changed = config.entity !== this._config?.entity;
    if (Boolean(config.expand_deals) !== Boolean(this._config?.expand_deals)) this._toggled = new Set();
    this._config = { show_completed: true, expand_deals: false, exclude_stores: [], ask_price: true, show_savings: true, show_scan: true, ...config };
    this._toggled = this._toggled || new Set();
    if (changed) {
      this._items = null;
      this._subscribe();
    }
    this._render();
  }

  getCardSize() {
    return 3 + Math.min(this._items?.length || 3, 10);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._subscribe();
      this._loadDeals();
    }
  }

  connectedCallback() {
    this._timer = setInterval(() => this._loadDeals(), DEALS_REFRESH_MS);
    if (this._hass && !this._unsub) this._subscribe();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    clearTimeout(this._rematch);
    this._unsubscribe();
  }

  // ---------- data ----------
  _unsubscribe() {
    const unsub = this._unsub;
    this._unsub = null;
    if (unsub) unsub.then((fn) => fn()).catch(() => {});
  }

  _subscribe() {
    if (!this._hass || !this._config?.entity || !this.isConnected) return;
    this._unsubscribe();
    const entity = this._config.entity;
    this._unsub = this._hass.connection.subscribeMessage(
      (msg) => {
        if (entity !== this._config.entity) return;
        const before = this._items;
        this._items = msg.items || [];
        this._error = null;
        if (before) this._scheduleDeals();
        this._render();
      },
      { type: "todo/item/subscribe", entity_id: entity }
    );
    this._unsub.catch((err) => {
      this._error = err?.message || String(err);
      this._render();
    });
  }

  _scheduleDeals() {
    clearTimeout(this._rematch);
    this._rematch = setTimeout(() => this._loadDeals(), REMATCH_DELAY_MS);
  }

  async _loadDeals() {
    if (!this._hass) return;
    try {
      this._data = await this._hass.callWS({ type: "bonusscanner/deals" });
      this._dealsError = null;
    } catch (err) {
      this._dealsError = err?.message || String(err);
    }
    this._render();
  }

  _entry() {
    const entries = this._data?.entries || [];
    return entries.find((e) => e.todo_entities.includes(this._config.entity)) || entries[0];
  }

  _tracked() {
    return (this._data?.entries || []).some((e) => e.todo_entities.includes(this._config.entity));
  }

  // Treffers per itemnaam, beste eerst.
  _hitsByItem() {
    const map = new Map();
    const excluded = new Set((this._config.exclude_stores || []).map((st) => String(st).toLowerCase()));
    for (const entry of this._data?.entries || []) {
      for (const hit of entry.list_hits) {
        if (hit.todo_entity !== this._config.entity) continue;
        if (excluded.has(String(hit.store).toLowerCase())) continue;
        if (!map.has(hit.item)) map.set(hit.item, []);
        map.get(hit.item).push(hit);
      }
    }
    for (const hits of map.values()) hits.sort(bestFirst);
    return map;
  }

  // ---------- acties ----------
  async _call(service, data) {
    try {
      await this._hass.callService("todo", service, data, { entity_id: this._config.entity });
    } catch (err) {
      this._flash(err?.message || String(err));
    }
  }

  _add(text) {
    const item = text.trim();
    if (item) this._call("add_item", { item });
  }

  _rename(uid, text, old) {
    const rename = text.trim();
    if (rename && rename !== old) this._call("update_item", { item: uid, rename });
  }

  _toggle(uid, done) {
    const item = (this._items || []).find((i) => i.uid === uid);
    const hit = item && (this._hitsByItem().get(item.summary) || []).find((h) => !period(h).upcoming);
    if (done && hit && this._config.ask_price && needsPrice(hit)) {
      const remembered = this._entry()?.prices?.[itemTerm(item.summary)];
      this._prompt = { uid, item: item.summary, hit, price: remembered };
    } else if (!done && this._prompt?.uid === uid) this._prompt = null;
    this._call("update_item", { item: uid, status: done ? "completed" : "needs_action" });
  }

  async _savePrice(price) {
    const prompt = this._prompt;
    this._prompt = null;
    if (!prompt || !(price > 0)) {
      this._render();
      return;
    }
    try {
      const res = await this._hass.callWS({ type: "bonusscanner/saving", todo_entity: this._config.entity, uid: prompt.uid, price });
      const amount = res?.record?.amount;
      this._flash(amount ? `${money(amount)} bespaard op ${prompt.item}` : "Prijs opgeslagen", true);
      await this._loadDeals();
    } catch (err) {
      this._flash(err?.message || String(err));
    }
  }

  async _scan(file) {
    if (!file) return;
    this._scanning = true;
    this._render();
    try {
      const res = await uploadReceipt(this._hass, file, this._entry()?.entry_id);
      this._scanned = scanSummary(res.receipt);
      await this._loadDeals();
    } catch (err) {
      this._flash(err?.message || String(err));
    }
    this._scanning = false;
    this._render();
  }

  async _feedback(hit, value) {
    const entry = this._entry();
    if (!entry) return;
    try {
      await this._hass.callWS({ type: "bonusscanner/feedback", entry_id: entry.entry_id, term: hit.match, deal_key: hit.deal_key, value, title: hit.title });
      this._flash(value ? `Onthouden: ${hit.title} geldt voor ${hit.match}` : `Onthouden: niet meer tonen bij ${hit.match}`, true);
      await this._loadDeals();
    } catch (err) {
      this._flash(err?.message || String(err));
    }
  }

  _remove(uid) {
    this._call("remove_item", { item: uid });
  }

  async _track() {
    const entry = this._entry();
    if (!entry) return;
    try {
      await this._hass.callWS({
        type: "bonusscanner/set_options",
        entry_id: entry.entry_id,
        todo_entities: [...entry.todo_entities, this._config.entity],
      });
      await this._loadDeals();
    } catch (err) {
      this._flash(err?.message || String(err));
    }
  }

  _flash(message, ok = false) {
    this._message = message;
    this._messageOk = ok;
    this._render();
    clearTimeout(this._msgTimer);
    this._msgTimer = setTimeout(() => {
      this._message = null;
      this._render();
    }, 4000);
  }

  // ---------- weergave ----------
  _generalHtml(hit) {
    this._refs.push(hit);
    const ref = this._refs.length - 1;
    if (hit.general)
      return `<div class="gen"><ha-icon icon="mdi:help-circle-outline"></ha-icon><span>Algemene actie. Valt dit eronder?</span><button class="fb yes" data-ref="${ref}">Klopt</button><button class="fb no" data-ref="${ref}">Hoort er niet bij</button></div>`;
    if (hit.confirmed) return `<div class="gen ok"><ha-icon icon="mdi:check-decagram-outline"></ha-icon><span>Door jou bevestigd</span></div>`;
    return "";
  }

  _dealHtml(hit, icons, extra = "") {
    return this._dealLink(hit, icons, extra) + this._generalHtml(hit);
  }

  _dealLink(hit, icons, extra = "") {
    const p = period(hit);
    const was = hit.price_was && hit.price_was !== hit.price_now ? `<s>${esc(euro(hit.price_was))}</s>` : "";
    return `<a class="deal" href="${esc(hit.url || "#")}" target="_blank" rel="noopener" title="${esc(hit.title)}">
      ${logoHtml(hit.store, 26, icons)}
      <span class="deal-text"><span class="deal-title">${esc(hit.title)}</span>
        <span class="deal-sub">${hit.deal_text ? `<b>${esc(hit.deal_text)}</b> · ` : ""}<span class="${p.urgent ? "urgent" : p.upcoming ? "upcoming" : ""}">${esc(p.short)}</span></span></span>
      <span class="deal-price">${esc(euro(hit.price_now))}${was}</span>${extra}
    </a>`;
  }

  _itemHtml(item, hits, icons) {
    const done = item.status === "completed";
    // Klikken op +N / − wijkt af van de standaard (expand_deals).
    const open = Boolean(this._config.expand_deals) !== this._toggled.has(item.uid);
    const best = hits[0];
    const more = hits.length > 1
      ? `<button class="more" data-uid="${esc(item.uid)}" title="${open ? "Minder" : "Alle aanbiedingen"}">${open ? "−" : `+${hits.length - 1}`}</button>`
      : "";
    const deals = !done && best
      ? `<div class="deals">${this._dealHtml(best, icons, more)}${open ? hits.slice(1).map((h) => this._dealHtml(h, icons)).join("") : ""}</div>`
      : "";
    return `<li class="item ${done ? "done" : ""} ${best && !done ? "has-deal" : ""}" data-uid="${esc(item.uid)}">
      <div class="line">
        <input type="checkbox" class="check" ${done ? "checked" : ""} aria-label="Afvinken">
        <div class="text">
          <span class="summary" tabindex="0" title="Klik om aan te passen">${esc(item.summary)}</span>
          ${item.description ? `<span class="desc">${esc(item.description)}</span>` : ""}
        </div>
        ${best && !done ? `<ha-icon class="tag" icon="mdi:tag" title="In de aanbieding"></ha-icon>` : ""}
        <button class="del" title="Verwijderen"><ha-icon icon="mdi:close"></ha-icon></button>
      </div>
      ${deals}
    </li>`;
  }

  _render() {
    if (!this._config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    // Niet opnieuw tekenen terwijl iemand een item aanpast of toevoegt.
    const active = this.shadowRoot.activeElement;
    if (active && active.matches?.("input.edit, input.new, input.price") && active.value) {
      this._pending = true;
      return;
    }
    const entity = this._config.entity;
    const title = this._config.title ?? friendly(this._hass, entity);
    const icons = this._data?.icons || {};
    const items = this._items || [];
    const open = items.filter((i) => i.status !== "completed");
    const doneItems = items.filter((i) => i.status === "completed");
    const byItem = this._hitsByItem();
    this._refs = [];
    const saved = this._config.show_savings ? this._entry()?.savings?.month : null;
    const withDeal = open.filter((i) => byItem.get(i.summary)?.length).length;

    let body;
    if (this._error) body = `<div class="empty">Lijst niet bereikbaar: ${esc(this._error)}</div>`;
    else if (!this._items) body = `<div class="empty">Laden…</div>`;
    else if (!items.length) body = `<div class="empty">De lijst is leeg. Voeg hierboven iets toe.</div>`;
    else {
      body = `<ul class="items">${open.map((i) => this._itemHtml(i, byItem.get(i.summary) || [], icons)).join("")}</ul>`;
      if (doneItems.length && this._config.show_completed) {
        body += `<details class="completed" ${this._showDone ? "open" : ""}>
          <summary><span>Afgevinkt (${doneItems.length})</span><button class="clear">Wis afgevinkt</button></summary>
          <ul class="items">${doneItems.map((i) => this._itemHtml(i, [], icons)).join("")}</ul>
        </details>`;
      }
    }

    let hint = "";
    if (this._dealsError) hint = `<div class="hint">BonusScanner niet bereikbaar: ${esc(this._dealsError)}</div>`;
    else if (this._data && !this._tracked() && this._entry())
      hint = `<div class="hint">BonusScanner zoekt nog niet in deze lijst. <button class="track">Zoek aanbiedingen</button></div>`;

    this.shadowRoot.innerHTML = `
      <style>
        ${LOGO_CSS}
        ha-card { overflow: hidden; }
        .head { display: flex; align-items: center; gap: 10px; padding: 14px 16px 8px; }
        .head .mark { width: 28px; height: 28px; border-radius: 8px; background: #ff6f00; color: #fff; display: inline-flex; align-items: center; justify-content: center; --mdc-icon-size: 18px; }
        .head .title { flex: 1; font-size: 16px; font-weight: 500; }
        .head .count { font-size: 12px; color: var(--secondary-text-color); }
        .add { display: flex; gap: 8px; padding: 0 16px 8px; }
        .add input { flex: 1; min-width: 0; font: inherit; font-size: 14px; padding: 8px 12px; border-radius: 10px; border: 1px solid var(--divider-color, #ddd); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
        .add input:focus, input.edit:focus { outline: 2px solid var(--primary-color); outline-offset: -1px; }
        .add button { border: 0; border-radius: 10px; padding: 0 12px; background: var(--primary-color); color: var(--text-primary-color, #fff); cursor: pointer; display: inline-flex; align-items: center; --mdc-icon-size: 20px; }
        ul.items { list-style: none; margin: 0; padding: 0 8px; }
        .item { border-radius: 10px; padding: 4px 8px; }
        .item.has-deal { background: rgba(var(--rgb-primary-color, 3,169,244), .05); margin: 2px 0; }
        .line { display: flex; align-items: center; gap: 10px; min-height: 36px; }
        .check { width: 18px; height: 18px; margin: 0; accent-color: var(--primary-color); cursor: pointer; flex: none; }
        .text { flex: 1; min-width: 0; display: flex; flex-direction: column; }
        .summary { font-size: 14px; cursor: text; border-radius: 4px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .summary:hover { background: rgba(127, 127, 127, .1); }
        .desc { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        input.edit { font: inherit; font-size: 14px; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color, #ddd); background: var(--card-background-color, #fff); color: var(--primary-text-color); width: 100%; box-sizing: border-box; }
        .done .summary { text-decoration: line-through; color: var(--secondary-text-color); }
        .tag { color: var(--primary-color); --mdc-icon-size: 16px; flex: none; }
        .del { border: 0; background: none; color: var(--secondary-text-color); cursor: pointer; padding: 4px; border-radius: 50%; display: inline-flex; --mdc-icon-size: 18px; opacity: .6; }
        .del:hover { opacity: 1; background: rgba(127, 127, 127, .12); }
        .deals { display: flex; flex-direction: column; gap: 4px; padding: 2px 0 6px 28px; }
        .deal { display: flex; align-items: center; gap: 10px; padding: 6px 8px; border-radius: 8px; background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, #e0e0e0); color: inherit; text-decoration: none; }
        .deal-text { flex: 1; min-width: 0; display: flex; flex-direction: column; }
        .deal-title { font-size: 13px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .deal-sub { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .deal-sub b { color: var(--primary-color); font-weight: 500; }
        .deal-price { display: flex; flex-direction: column; align-items: flex-end; font-weight: 600; font-size: 14px; }
        .deal-price s { font-size: 11px; font-weight: 400; color: var(--secondary-text-color); }
        .more { border: 0; border-radius: 12px; padding: 2px 8px; font: inherit; font-size: 12px; background: rgba(127, 127, 127, .14); color: var(--primary-text-color); cursor: pointer; }
        .urgent { color: var(--error-color, #db4437); font-weight: 500; }
        .upcoming { color: var(--info-color, #039be5); }
        details.completed { margin: 4px 0 0; }
        details.completed > summary { display: flex; align-items: center; justify-content: space-between; padding: 8px 16px; cursor: pointer; font-size: 13px; color: var(--secondary-text-color); list-style: none; }
        details.completed > summary::-webkit-details-marker { display: none; }
        .clear, .track { border: 0; background: none; color: var(--primary-color); font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; padding: 4px 6px; border-radius: 6px; }
        .clear:hover, .track:hover { background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
        .hint { margin: 4px 16px 8px; padding: 8px 12px; border-radius: 10px; font-size: 13px; background: rgba(var(--rgb-warning-color, 255,166,0), .14); }
        .empty { padding: 8px 16px 16px; color: var(--secondary-text-color); font-size: 14px; }
        .msg { margin: 0 16px 10px; font-size: 13px; color: var(--error-color, #db4437); }
        .msg.ok { color: var(--success-color, #43a047); }
        .saved { display: flex; align-items: center; gap: 6px; margin: -4px 16px 8px; font-size: 13px; color: var(--success-color, #43a047); --mdc-icon-size: 16px; }
        .saved span { color: var(--secondary-text-color); }
        .gen { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 4px 8px; margin-top: -2px; border-radius: 8px; font-size: 12px; background: rgba(var(--rgb-warning-color, 255,166,0), .12); --mdc-icon-size: 15px; }
        .gen span { flex: 1; min-width: 120px; }
        .gen.ok { background: rgba(var(--rgb-success-color, 67,160,71), .12); color: var(--success-color, #43a047); }
        .fb { border: 1px solid var(--divider-color, #ddd); background: var(--card-background-color, #fff); color: var(--primary-text-color); border-radius: 999px; padding: 2px 10px; font: inherit; font-size: 12px; cursor: pointer; }
        .fb.yes:hover { border-color: var(--success-color, #43a047); color: var(--success-color, #43a047); }
        .fb.no:hover { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
        .scan { cursor: pointer; color: var(--secondary-text-color); display: inline-flex; padding: 4px; border-radius: 50%; --mdc-icon-size: 20px; }
        .scan:hover { background: rgba(127, 127, 127, .12); color: var(--primary-color); }
        .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
        .scanned { display: flex; align-items: center; gap: 8px; margin: 0 16px 10px; padding: 8px 12px; border-radius: 10px; font-size: 13px; background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
        .scanned span { flex: 1; }
        .scanned a { color: var(--primary-color); font-weight: 500; text-decoration: none; }
        .close-scan { border: 0; background: none; color: var(--secondary-text-color); cursor: pointer; display: inline-flex; --mdc-icon-size: 16px; }
        .prompt { margin: 0 16px 10px; padding: 10px 12px; border-radius: 10px; background: rgba(var(--rgb-success-color, 67,160,71), .12); font-size: 13px; display: flex; flex-direction: column; gap: 8px; }
        .prompt-row { display: flex; align-items: center; gap: 6px; }
        .prompt .price { width: 90px; font: inherit; font-size: 14px; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--divider-color, #ddd); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
        .prompt .save { border: 0; border-radius: 8px; padding: 7px 12px; background: var(--success-color, #43a047); color: #fff; font: inherit; cursor: pointer; }
        .prompt .skip { border: 0; background: none; color: var(--secondary-text-color); font: inherit; cursor: pointer; }
        .foot { height: 8px; }
      </style>
      <ha-card>
        <div class="head"><span class="mark"><ha-icon icon="mdi:cart-outline"></ha-icon></span><span class="title">${esc(title)}</span>${this._config.show_scan && this._data ? `<label class="scan" title="Bon toevoegen: foto of screenshot (bijv. digitale bon uit de AH-app)"><input type="file" accept="image/*" hidden ${this._scanning ? "disabled" : ""}><ha-icon icon="${this._scanning ? "mdi:loading" : "mdi:receipt-text-outline"}" class="${this._scanning ? "spin" : ""}"></ha-icon></label>` : ""}${this._items ? `<span class="count">${withDeal ? `${withDeal} in de aanbieding · ` : ""}${open.length} te halen</span>` : ""}</div>
        ${saved?.actions ? `<div class="saved"><ha-icon icon="mdi:piggy-bank-outline"></ha-icon>${esc(money(saved.total))} bespaard deze maand${saved.estimated ? ` <span title="waarvan geschat">(≈ ${esc(money(saved.estimated))} geschat)</span>` : ""}</div>` : ""}
        <form class="add"><input class="new" placeholder="Item toevoegen, bv. 2 pak koffie" enterkeyhint="done"><button type="submit" title="Toevoegen"><ha-icon icon="mdi:plus"></ha-icon></button></form>
        ${hint}
        ${this._message ? `<div class="msg ${this._messageOk ? "ok" : ""}">${esc(this._message)}</div>` : ""}
        ${this._scanned ? `<div class="scanned"><span>${esc(this._scanned)}</span><a href="/bonusscanner#bon" class="check-bon">Controleren</a><button class="close-scan" title="Sluiten"><ha-icon icon="mdi:close"></ha-icon></button></div>` : ""}
        ${this._prompt ? `<form class="prompt"><div class="prompt-text"><b>${esc(this._prompt.item)}</b> afgevinkt met ${esc(this._prompt.hit.deal_text || "actie")} bij ${esc(this._prompt.hit.store)}. Wat kost het normaal per stuk?</div>
          <div class="prompt-row"><span class="eur">€</span><input class="price" inputmode="decimal" placeholder="bv. 1,19" value="${this._prompt.price ? esc(String(this._prompt.price.toFixed(2)).replace(".", ",")) : ""}" aria-label="Normale prijs per stuk"><button type="submit" class="save">Opslaan</button><button type="button" class="skip">Overslaan</button></div></form>` : ""}
        ${body}
        <div class="foot"></div>
      </ha-card>`;
    this._pending = false;
    this._wire();
  }

  _wire() {
    const root = this.shadowRoot;
    wireLogos(root);
    root.querySelector("form.add").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const input = root.querySelector("input.new");
      this._add(input.value);
      input.value = "";
      input.focus();
    });
    root.querySelector(".track")?.addEventListener("click", () => this._track());
    root.querySelector(".scan input")?.addEventListener("change", (ev) => this._scan(ev.target.files?.[0]));
    root.querySelector(".close-scan")?.addEventListener("click", () => { this._scanned = null; this._render(); });
    root.querySelector(".check-bon")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      history.pushState(null, "", "/bonusscanner#bon");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    });
    root.querySelectorAll(".fb").forEach((b) =>
      b.addEventListener("click", (ev) => {
        ev.preventDefault();
        this._feedback(this._refs[Number(b.dataset.ref)], b.classList.contains("yes"));
      })
    );
    const prompt = root.querySelector("form.prompt");
    if (prompt) {
      prompt.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._savePrice(Number(prompt.querySelector(".price").value.replace(",", ".")));
      });
      prompt.querySelector(".skip").addEventListener("click", () => this._savePrice(null));
    }
    const details = root.querySelector("details.completed");
    details?.addEventListener("toggle", () => (this._showDone = details.open));
    root.querySelector(".clear")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      this._call("remove_completed_items", {});
    });
    root.querySelectorAll(".more").forEach((b) =>
      b.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const uid = b.dataset.uid;
        if (this._toggled.has(uid)) this._toggled.delete(uid);
        else this._toggled.add(uid);
        this._render();
      })
    );
    root.querySelectorAll("li.item").forEach((li) => {
      const uid = li.dataset.uid;
      const item = (this._items || []).find((i) => i.uid === uid);
      if (!item) return;
      li.querySelector(".check").addEventListener("change", (ev) => this._toggle(uid, ev.target.checked));
      li.querySelector(".del").addEventListener("click", () => this._remove(uid));
      const summary = li.querySelector(".summary");
      const edit = () => {
        const input = document.createElement("input");
        input.className = "edit";
        input.value = item.summary;
        summary.replaceWith(input);
        input.focus();
        input.select();
        let finished = false;
        const finish = (save) => {
          if (finished) return;
          finished = true;
          if (save) this._rename(uid, input.value, item.summary);
          input.value = "";
          this._render();
        };
        input.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") finish(true);
          if (ev.key === "Escape") finish(false);
        });
        input.addEventListener("blur", () => finish(true));
      };
      summary.addEventListener("click", edit);
      summary.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") edit();
      });
    });
    // Een update die binnenkwam tijdens het typen alsnog tonen.
    root.querySelector("input.price")?.addEventListener("blur", () => {
      if (this._pending) setTimeout(() => this._render(), 0);
    });
    root.querySelector("input.new").addEventListener("blur", () => {
      if (this._pending) setTimeout(() => this._render(), 0);
    });
  }
}

if (!customElements.get("bonusscanner-list-card")) {
  customElements.define("bonusscanner-list-card", BonusscannerListCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "bonusscanner-list-card",
    name: "BonusScanner boodschappenlijst",
    description: "Je boodschappenlijst met per item de beste aanbieding. Toevoegen, aanpassen, afvinken en verwijderen.",
    preview: true,
    documentationURL: "https://github.com/AlexAX135/HA-BonusScanner",
  });
}
