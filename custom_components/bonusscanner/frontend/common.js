// Gedeelde helpers voor het BonusScanner-paneel en de dashboardkaart.
import { BSI_ICONS } from "./iconset.js";

export const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export const slugify = (v) =>
  String(v ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

export const euro = (v) =>
  typeof v === "number" ? v.toLocaleString("nl-NL", { style: "currency", currency: "EUR" }) : "";

// ---- Winkels en iconen ----
// Volgorde per winkel: eigen SVG/PNG in /config/www/bonusscanner/ > bsi:-icoon uit
// de eigen iconset > officieel icoon dat Home Assistant van de site van de winkel
// heeft gehaald > gekleurde beginletters. fg/fg2: kleuren van het icoon op de tegel;
// logo: er staat een logo in volle kleur in frontend/logos/<slug>.svg ("fill": logo vult de hele tegel).

export const STORES = {
  "albert heijn": { color: "#04ace6" },
  jumbo: { color: "#ffcc00", fg: "#000" },
  lidl: { color: "#0050aa", fg: "#fff000", fg2: "#e60a14", logo: "fill" },
  aldi: { color: "#00005f", logo: "fill" },
  plus: { color: "#7fbb1d", logo: true },
  dirk: { color: "#d2001e" },
  hoogvliet: { color: "#50abf4" },
  dekamarkt: { color: "#e41f13" },
  vomar: { color: "#e2001a" },
  spar: { color: "#157946" },
  etos: { color: "#1d1d6b" },
  kruidvat: { color: "#e30613" },
  action: { color: "#001489" },
  "gall & gall": { color: "#242323", fg2: "#ff641e" },
  makro: { color: "#fcec19", fg: "#012570" },
};

// Keuzelijst voor kaarteditors (winkels uitsluiten).
export const STORE_OPTIONS = Object.keys(STORES).map((key) => ({
  value: key,
  label: { plus: "PLUS", dekamarkt: "DekaMarkt" }[key] || key.replace(/(^|\s|&\s)\S/g, (c) => c.toUpperCase()),
}));

export const storeInfo = (name) => STORES[String(name || "").toLowerCase()] || { color: "#757575" };

export const initials = (name) =>
  String(name || "?")
    .split(/[\s&]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");

export const bsiName = (name) => slugify(name).replace(/_/g, "-");

export const logoHtml = (name, size = 32, icons = {}) => {
  const info = storeInfo(name);
  const slug = slugify(name);
  const bsi = BSI_ICONS[bsiName(name)] ? `bsi:${bsiName(name)}` : null;
  const sources = [`/local/bonusscanner/${slug}.svg`, `/local/bonusscanner/${slug}.png`];
  // Meegeleverd logo in volle kleur (frontend/logos/) gaat vóór het eenkleurige bsi:-icoon.
  if (info.logo) sources.push(new URL(`./logos/${slug}.svg`, import.meta.url).href);
  if (!bsi) {
    // Vaste URL werkt ook als de iconenlijst van vóór de download is.
    sources.push(icons[slug] || `/api/bonusscanner/icon/${slug}`);
  }
  const base = bsi
    ? `<ha-icon class="brand" icon="${esc(bsi)}"></ha-icon>`
    : `<span class="initials" style="font-size:${Math.max(9, Math.round(size * 0.34))}px">${esc(initials(name))}</span>`;
  return `<span class="logo" title="${esc(name)}" style="width:${size}px;height:${size}px;--logo-color:${info.color};--logo-fg:${info.fg || "#fff"};${info.fg2 ? `--icon-secondary-color:${info.fg2};--icon-secondary-opactity:1;` : ""}--mdc-icon-size:${Math.round(size * 0.7)}px">${base}<img alt=""${info.logo === "fill" ? ' class="fill"' : ""} data-sources="${esc(JSON.stringify(sources.slice(1)))}" src="${esc(sources[0])}"></span>`;
};

// Koppel de terugval-keten aan alle logo's in een root.
export const wireLogos = (root) => {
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
    img.addEventListener("load", () => {
      if (img.naturalWidth < 8) {
        img.dispatchEvent(new Event("error"));
        return;
      }
      img.classList.add("ok");
    });
  });
};

export const LOGO_CSS = `
  .logo { position: relative; display: inline-flex; flex: none; border-radius: 22%; overflow: hidden; background: var(--logo-color); }
  .logo .initials { margin: auto; color: var(--logo-fg, #fff); font-weight: 700; letter-spacing: .02em; }
  .logo img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; background: #fff; display: none; box-sizing: border-box; padding: 8%; border: 1px solid rgba(0, 0, 0, .08); border-radius: inherit; }
  .logo img.ok { display: block; }
  .logo img.fill { padding: 0; border: 0; }
  .logo ha-icon.brand { margin: auto; color: var(--logo-fg, #fff); display: flex; }
`;

// ---- Aanbiedingsperiode ----
const DAY = 86400000;
export const todayLocal = () => {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
};
const parseDate = (v) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v || "");
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
};
export const fmtDay = (d) => d.toLocaleDateString("nl-NL", { weekday: "short", day: "numeric", month: "short" });

// { upcoming, label, short, urgent, days }
// Korting in procenten: effectieve korting (bij x voor y), anders de genoemde korting.
export const discount = (hit) => Number(hit.effective_pct) || Number(hit.discount_pct) || 0;

export const period = (hit, today = todayLocal()) => {
  const from = parseDate(hit.valid_from);
  const until = parseDate(hit.valid_until);
  if (from && from > today) return { upcoming: true, label: `vanaf ${fmtDay(from)}`, short: `vanaf ${fmtDay(from)}`, urgent: false, days: null };
  if (!from && hit.week === "volgende") return { upcoming: true, label: "volgende week", short: "volgende week", urgent: false, days: null };
  if (until) {
    const days = Math.round((until - today) / DAY);
    if (days <= 0) return { upcoming: false, label: "laatste dag", short: "vandaag", urgent: true, days: 0 };
    if (days === 1) return { upcoming: false, label: "nog t/m morgen", short: "t/m morgen", urgent: true, days };
    return { upcoming: false, label: `nog ${days} dagen · t/m ${fmtDay(until)}`, short: `nog ${days} dagen`, urgent: false, days };
  }
  if (hit.week === "volgende") return { upcoming: true, label: "volgende week", short: "volgende week", urgent: false, days: null };
  return { upcoming: false, label: "deze week", short: "deze week", urgent: false, days: null };
};

// ---- Op lijst zetten ----
export const todoLists = (hass) =>
  Object.keys(hass?.states || {})
    .filter((id) => id.startsWith("todo."))
    .sort();

export const friendly = (hass, entityId) => hass?.states?.[entityId]?.attributes?.friendly_name || entityId;

export const targetFor = (hass, hit, entry, choice = "__auto__") => {
  if (choice && choice !== "__auto__") return choice;
  const perStore = `todo.${slugify(hit.store)}`;
  if (hass.states[perStore]) return perStore;
  return entry?.todo_entities?.[0] || todoLists(hass)[0] || null;
};

export const addToList = async (hass, hit, target) => {
  const parts = ["1×", hit.store, hit.deal_text || "aanbieding"];
  if (hit.valid_until) parts.push(`t/m ${hit.valid_until}`);
  const data = { item: hit.title, description: parts.join(" · ") };
  if (hit.valid_until) {
    // Einddatum van de aanbieding als vervaldatum; niet elke lijst ondersteunt dat.
    try {
      await hass.callService("todo", "add_item", { ...data, due_date: hit.valid_until.slice(0, 10) }, { entity_id: target });
      return;
    } catch (_err) {
      /* lijst zonder vervaldatum: zonder opnieuw proberen */
    }
  }
  await hass.callService("todo", "add_item", data, { entity_id: target });
};

export const toast = (el, message) =>
  el.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));

// ---- Favorieten en bespaarteller ----
export const norm = (v) =>
  String(v || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");

// Staafjes per week, de laatste 52 weken. Lege weken als streepje.
export const sparkline = (weeks = [], topFrom = null, width = 260, height = 44) => {
  const today = todayLocal();
  const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7));
  const byWeek = new Map(weeks.map((w) => [w.week, w.pct]));
  const n = 52;
  const gap = 1;
  const bw = (width - gap * (n - 1)) / n;
  const max = Math.max(60, ...weeks.map((w) => w.pct));
  let bars = "";
  for (let i = 0; i < n; i++) {
    const d = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() - 7 * (n - 1 - i));
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const pct = byWeek.get(key);
    const x = (i * (bw + gap)).toFixed(2);
    if (pct) {
      const h = Math.max(3, (pct / max) * (height - 4));
      const top = topFrom && pct >= topFrom;
      bars += `<rect x="${x}" y="${(height - h).toFixed(2)}" width="${bw.toFixed(2)}" height="${h.toFixed(2)}" rx="1" class="${top ? "bar top" : "bar"}"><title>${esc(fmtDay(d))}: ${pct}%</title></rect>`;
    } else bars += `<rect x="${x}" y="${height - 1.5}" width="${bw.toFixed(2)}" height="1.5" class="tick"></rect>`;
  }
  const line = topFrom ? `<line x1="0" x2="${width}" y1="${(height - (topFrom / max) * (height - 4)).toFixed(2)}" y2="${(height - (topFrom / max) * (height - 4)).toFixed(2)}" class="topline"></line>` : "";
  return `<svg class="spark" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="Korting per week, laatste jaar">${bars}${line}</svg>`;
};

export const SPARK_CSS = `
  .spark { width: 100%; height: 44px; display: block; }
  .spark .bar { fill: var(--primary-color); opacity: .75; }
  .spark .bar.top { fill: var(--success-color, #43a047); opacity: 1; }
  .spark .tick { fill: var(--divider-color, #ddd); }
  .spark .topline { stroke: var(--success-color, #43a047); stroke-dasharray: 3 3; stroke-width: 1; opacity: .7; }
`;

// Prijs per stuk ontbreekt of hoort bij een voorbeeldproduct: vragen bij afvinken.
export const needsPrice = (hit) => Boolean(hit.general) || !(Number(hit.price_was) > 0);

export const money = (v) => (typeof v === "number" ? `€ ${v.toFixed(2).replace(".", ",")}` : "");

// ---- Bonnetje scannen ----
// Grote telefoonfoto's verkleinen (scheelt uploadtijd en AI-kosten); een bon blijft goed leesbaar.
export const shrinkImage = async (file, max = 2000) => {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size < 2_500_000) return file;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    return blob ? new File([blob], "bon.jpg", { type: "image/jpeg" }) : file;
  } catch (_err) {
    return file;
  }
};

export const uploadReceipt = async (hass, file, entryId) => {
  const body = new FormData();
  body.append("file", await shrinkImage(file));
  if (entryId) body.append("entry_id", entryId);
  const resp = await hass.fetchWithAuth("/api/bonusscanner/receipt", { method: "POST", body });
  let data = {};
  try {
    data = await resp.json();
  } catch (_err) {
    /* geen JSON */
  }
  if (!resp.ok) throw new Error(data.message || `Fout ${resp.status}`);
  return data;
};

export const scanSummary = (receipt) => {
  const lines = receipt.lines.length;
  const linked = receipt.proposal.filter((p) => p.match && !p.match.open).length;
  const ticks = receipt.proposal.filter((p) => p.match?.open).length;
  const extra = receipt.proposal.filter((p) => p.extra).length;
  return `Bon gelezen: ${lines} ${lines === 1 ? "regel" : "regels"}, ${linked} gekoppeld aan je lijst${ticks ? `, ${ticks} nog af te vinken` : ""}${extra ? `, ${extra} met korting buiten je lijst` : ""}. Bevestig in het paneel.`;
};
