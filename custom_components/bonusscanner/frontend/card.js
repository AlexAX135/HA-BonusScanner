// BonusScanner-aanbiedingenkaart. Wordt automatisch geladen door de integratie.
// Voor je boodschappenlijst met aanbiedingen: zie list-card.js.
//
// type: custom:bonusscanner-card
// title: Aanbiedingen        (optioneel)
// mode: vast                 vast (standaard) | lijst | beide | favorieten
// max_items: 5
// stores: [Lidl, Jumbo]      (optioneel, alleen deze winkels)
// exclude_stores: [action]   (optioneel, deze winkels niet tonen; alleen in deze kaart)
// show_upcoming: false       ook aanbiedingen die nog moeten beginnen

import { LOGO_CSS, STORE_OPTIONS, discount, esc, euro, logoHtml, period, wireLogos } from "./common.js";
import "./list-card.js";

const REFRESH_MS = 5 * 60 * 1000;

class BonusscannerCard extends HTMLElement {
  static getStubConfig() {
    return { max_items: 5 };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        {
          name: "mode",
          selector: {
            select: {
              mode: "dropdown",
              options: [
                { value: "vast", label: "Vaste zoektermen" },
                { value: "lijst", label: "Boodschappenlijst" },
                { value: "beide", label: "Zoektermen en lijst" },
                { value: "favorieten", label: "Favorieten (drempel gehaald)" },
              ],
            },
          },
        },
        { name: "max_items", selector: { number: { min: 1, max: 30, mode: "box" } } },
        { name: "show_upcoming", selector: { boolean: {} } },
        {
          name: "exclude_stores",
          selector: { select: { multiple: true, custom_value: true, mode: "dropdown", options: STORE_OPTIONS } },
        },
      ],
      computeLabel: (s) =>
        ({ title: "Titel", mode: "Wat tonen", max_items: "Maximaal aantal", show_upcoming: "Ook aanbiedingen die nog moeten beginnen", exclude_stores: "Winkels niet tonen in deze kaart" })[s.name],
    };
  }

  setConfig(config) {
    this._config = { mode: "vast", max_items: 5, show_upcoming: false, ...config };
    this._render();
  }

  getCardSize() {
    return 1 + Math.min(this._config?.max_items || 5, 8);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  async _load() {
    if (!this._hass) return;
    try {
      this._data = await this._hass.callWS({ type: "bonusscanner/deals" });
      this._error = null;
    } catch (err) {
      this._error = err?.message || String(err);
    }
    this._render();
  }

  _hits() {
    const entries = this._data?.entries || [];
    const mode = this._config.mode;
    let hits =
      mode === "favorieten"
        ? entries.flatMap((e) => (e.favorite_hits || []).filter((h) => h.meets))
        : entries.flatMap((e) => [...(mode !== "lijst" ? e.keyword_hits : []), ...(mode !== "vast" ? e.list_hits : [])]);
    const stores = (this._config.stores || []).map((s) => String(s).toLowerCase());
    if (stores.length) hits = hits.filter((h) => stores.includes(String(h.store).toLowerCase()));
    const excluded = (this._config.exclude_stores || []).map((s) => String(s).toLowerCase());
    if (excluded.length) hits = hits.filter((h) => !excluded.includes(String(h.store).toLowerCase()));
    if (!this._config.show_upcoming) hits = hits.filter((h) => !period(h).upcoming);
    // Dubbele (vast én lijst) maar één keer, daarna: hoogste korting eerst, dan wat het eerst afloopt.
    const seen = new Set();
    hits = hits.filter((h) => {
      const key = `${h.store}|${h.title}|${h.week}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    const rank = (h) => [Number(!h.top), -discount(h), period(h).days ?? 99];
    hits.sort((a, b) => {
      const ra = rank(a);
      const rb = rank(b);
      for (let i = 0; i < ra.length; i += 1) if (ra[i] !== rb[i]) return ra[i] - rb[i];
      return 0;
    });
    return hits;
  }

  _render() {
    if (!this._config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const hits = this._data ? this._hits() : [];
    const shown = hits.slice(0, this._config.max_items);
    const icons = this._data?.icons || {};
    const title = this._config.title ?? "Aanbiedingen";

    let body;
    if (this._error) body = `<div class="empty">BonusScanner niet bereikbaar: ${esc(this._error)}</div>`;
    else if (!this._data) body = `<div class="empty">Laden…</div>`;
    else if (!shown.length)
      body = `<div class="empty">${this._config.mode === "favorieten" ? "Geen van je favorieten haalt nu de drempel." : "Geen aanbiedingen voor je vaste zoektermen."}</div>`;
    else
      body = shown
        .map((h) => {
          const p = period(h);
          return `<div class="row">
            ${logoHtml(h.store, 36, icons)}
            <div class="info">
              <div class="name">${h.source === "list" ? `<ha-icon icon="mdi:cart-outline" title="Op je boodschappenlijst"></ha-icon>` : ""}${h.source === "favorite" ? `<ha-icon icon="${h.top ? "mdi:trophy" : "mdi:star"}" class="${h.top ? "top" : "fav"}" title="${h.top ? "Topdeal" : "Favoriet"}"></ha-icon>` : ""}${esc(h.title)}</div>
              <div class="sub">${h.deal_text ? `<span class="offer">${esc(h.deal_text)}</span> · ` : ""}<span class="${p.urgent ? "urgent" : p.upcoming ? "upcoming" : ""}">${esc(p.short)}</span></div>
            </div>
            <div class="price">${esc(euro(h.price_now))}${h.price_was && h.price_was !== h.price_now ? `<s>${esc(euro(h.price_was))}</s>` : ""}</div>
          </div>`;
        })
        .join("");

    this.shadowRoot.innerHTML = `
      <style>
        ${LOGO_CSS}
        ha-card { overflow: hidden; }
        .head { display: flex; align-items: center; gap: 10px; padding: 14px 16px 6px; }
        .head .mark { width: 28px; height: 28px; border-radius: 8px; background: #ff6f00; color: #fff; display: inline-flex; align-items: center; justify-content: center; --mdc-icon-size: 18px; }
        .head .title { flex: 1; font-size: 16px; font-weight: 500; }
        .head .count { font-size: 12px; color: var(--secondary-text-color); }
        .rows { padding: 4px 8px 4px; }
        .row { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 10px; }
        .info { flex: 1; min-width: 0; }
        .name { display: flex; align-items: center; gap: 4px; font-size: 14px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .name ha-icon { --mdc-icon-size: 14px; color: var(--success-color, #43a047); flex: none; }
        .name ha-icon.fav { color: #f9a825; }
        .sub { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .offer { color: var(--primary-color); font-weight: 500; }
        .urgent { color: var(--error-color, #db4437); font-weight: 500; }
        .upcoming { color: var(--info-color, #039be5); }
        .price { text-align: right; font-weight: 600; font-size: 15px; display: flex; flex-direction: column; align-items: flex-end; }
        .price s { font-size: 11px; font-weight: 400; color: var(--secondary-text-color); }
        .empty { padding: 12px 16px 16px; color: var(--secondary-text-color); font-size: 14px; }
        .foot { display: flex; justify-content: flex-end; padding: 0 12px 10px; }
        .foot a { color: var(--primary-color); text-decoration: none; font-size: 13px; font-weight: 500; padding: 6px 8px; border-radius: 8px; }
        .foot a:hover { background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
      </style>
      <ha-card>
        <div class="head"><span class="mark"><ha-icon icon="mdi:percent"></ha-icon></span><span class="title">${esc(title)}</span>${this._data ? `<span class="count">${hits.length}</span>` : ""}</div>
        <div class="rows">${body}</div>
        <div class="foot"><a href="/bonusscanner">Alle aanbiedingen →</a></div>
      </ha-card>`;
    wireLogos(this.shadowRoot);
    this.shadowRoot.querySelector(".foot a")?.addEventListener("click", (ev) => {
      ev.preventDefault();
      history.pushState(null, "", "/bonusscanner");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    });
  }
}

if (!customElements.get("bonusscanner-card")) {
  customElements.define("bonusscanner-card", BonusscannerCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "bonusscanner-card",
    name: "BonusScanner aanbiedingen",
    description: "Aanbiedingen voor je vaste zoektermen, hoogste korting eerst.",
    preview: true,
    documentationURL: "https://github.com/AlexAX135/HA-BonusScanner",
  });
}
