"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const _nf = new Intl.NumberFormat("en-GB");
const nf = n => n == null ? "–" : _nf.format(n);
const plur = (n, one, more = one + "s") => `${nf(n)} ${n === 1 ? one : more}`;  // English: 0 and 2+ are plural
const compact = n => n == null ? "–" : n >= 1e6 ? (n/1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n/1e3) + "K" : n >= 1e3 ? (n/1e3).toFixed(1) + "K" : nf(n);
const dollars = n => n == null ? "–" : "$" + n.toLocaleString("en-GB", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const link = u => /^https?:\/\//i.test(u || "") ? u : "";
const localDay = d => { const x = new Date(d); return `${x.getFullYear()}-${String(x.getMonth()+1).padStart(2,"0")}-${String(x.getDate()).padStart(2,"0")}` };
const isDate = d => /^\d{4}-\d{2}-\d{2}$/.test(d || "");
const formatDate = d => isDate(d) ? new Date(d + "T12:00:00").toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"}) : "–";
const shortDate = d => isDate(d) ? new Date(d + "T12:00:00").toLocaleDateString("en-GB", {day: "numeric", month: "short"}) : "–";
const agoText = d => { if (!isDate(d)) return "never"; const j = Math.round((new Date(localDay(Date.now()) + "T12:00:00") - new Date(d + "T12:00:00")) / 864e5); return j <= 0 ? "today" : j === 1 ? "yesterday" : `${j} days ago` };
const sign = n => n == null ? "" : (n > 0 ? "+" : n < 0 ? "−" : "±") + nf(Math.abs(n));
const store = {get(k, d) { try { const v = localStorage.getItem("contenu." + k); return v == null ? d : JSON.parse(v) } catch { return d } }, set(k, v) { try { localStorage.setItem("contenu." + k, JSON.stringify(v)) } catch {} }};

const PLATFORM_LABELS = {tiktok: "TikTok", youtube: "YouTube", instagram: "Instagram", facebook: "Facebook", x: "X", linkedin: "LinkedIn", site: "Website", snapchat: "Snapchat", pinterest: "Pinterest", threads: "Threads", douyin: "Douyin", xiaohongshu: "Xiaohongshu", kuaishou: "Kuaishou", bilibili: "Bilibili", kwai: "Kwai"};
const platformLabel = p => PLATFORM_LABELS[p] || (p ? p[0].toUpperCase() + p.slice(1) : "Not posted");
const stroke = (d, sz = 16) => `<svg class="i" width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${d}</svg>`;
const PLAT_ICON = {
  tiktok: stroke('<path d="M14 4v10.2a3.2 3.2 0 1 1-2.6-3.1"/><path d="M14 4c.4 1.8 1.8 3 3.6 3.2"/>', 12),
  youtube: stroke('<rect x="3" y="6" width="18" height="12" rx="4"/><path d="M10 9.2l4.6 2.8L10 14.8z" fill="currentColor" stroke="none"/>', 12),
  instagram: stroke('<rect x="4" y="4" width="16" height="16" rx="5"/><circle cx="12" cy="12" r="3.4"/><path d="M16.6 7.4h.01"/>', 12),
  facebook: stroke('<path d="M14.5 8.5h2.2V5.8h-2.4c-2 0-3.2 1.2-3.2 3.3v1.4H9v2.7h2.1V20h3v-6.8h2.3l.4-2.7h-2.7V9.4c0-.6.2-.9.4-.9z"/>', 12),
  x: stroke('<path d="M5 5l14 14M19 5L5 19"/>', 12),
  linkedin: stroke('<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 10.5V16M8 8v.01M11.5 16v-3.2a2 2 0 0 1 4 0V16M11.5 10.5V16"/>', 12),
  site: stroke('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 3.2 3 13.8 0 17M12 3.5c-3 3.2-3 13.8 0 17"/>', 12),
  snapchat: stroke('<path d="M12 4c2.6 0 4.2 1.8 4.2 4.4v2l1.8.6-.8 1.6-1.6.5c.4 1.2 1.2 2.2 2.4 2.8-1.2.6-2.4.8-3.4.8l-.8 1.3h-3.6l-.8-1.3c-1 0-2.2-.2-3.4-.8 1.2-.6 2-1.6 2.4-2.8l-1.6-.5-.8-1.6 1.8-.6v-2C8 5.8 9.6 4 12 4z"/>', 12),
  pinterest: stroke('<path d="M12 4a6.5 6.5 0 0 0-2.4 12.5L8.5 20l3.5-1.8L15.5 20l-1.1-3.5A6.5 6.5 0 0 0 12 4z"/><circle cx="12" cy="11" r="2"/>', 12),
  threads: stroke('<circle cx="12" cy="12" r="4"/><path d="M16 12v1.5a2.5 2.5 0 0 0 5 0V12a9 9 0 1 0-3.5 7.1"/>', 12),
  douyin: stroke('<path d="M14 4v10.2a3.2 3.2 0 1 1-2.6-3.1"/><path d="M14 4c.4 1.8 1.8 3 3.6 3.2"/><path d="M14 8.2c.8.8 1.8 1.3 3 1.4"/>', 12),
  xiaohongshu: stroke('<path d="M5 5h6v14H5zM13 5h6v14h-6z"/><path d="M8 9h.01M16 9h.01"/>', 12),
  kuaishou: stroke('<rect x="3" y="6" width="12" height="12" rx="3"/><path d="M15 10l5-3v10l-5-3z"/>', 12),
  bilibili: stroke('<rect x="3" y="6" width="18" height="13" rx="3"/><path d="M8 3l3 3M16 3l-3 3M8 11v3M16 11v3"/>', 12),
  kwai: stroke('<rect x="3" y="6" width="12" height="12" rx="3"/><path d="M15 10l5-3v10l-5-3z"/>', 12),
  autre: stroke('<circle cx="12" cy="12" r="8.5"/><path d="M8 12h.01M12 12h.01M16 12h.01"/>', 12)};
const iconFor = p => { const k = PLAT_ICON[p] ? p : "autre"; return `<span class="ico ${k}" title="${esc(platformLabel(p))}" role="img" aria-label="${esc(platformLabel(p))}">${PLAT_ICON[k]}</span>`; };
const CONTENT_ST = {"publiée": ["Published", "ok"], "programmée": ["Scheduled", "prog"], "prête": ["Ready", "warn"], "en préparation": ["In progress", "run"], "retirée": ["Removed", "bad"], "essai": ["Test", "idle"], "abandonnée": ["Dropped", "idle"]};
const ACCOUNT_ST = {"actif": ["Active", "ok"], "en chauffe": ["Warming up", "run"], "en pause": ["Paused", "warn"], "non recommandable": ["Not recommended", "bad"], "restreint": ["Restricted", "bad"], "banni": ["Banned", "bad"], "suspendu": ["Suspended", "bad"], "arrêté": ["Stopped", "idle"]};
const PROJECT_STATUS_ST = {"actif": ["Active", "ok"], "arrêté": ["Stopped", "idle"], "essais": ["Tests", "run"], "outil": ["Tool", "idle"], "en test": ["Testing", "run"], "en pause": ["Paused", "warn"], "erreur": ["Unreadable file", "bad"]};
const POST_STATE = {"publiée": "ok", "programmée": "prog", "privée": "idle", "supprimée": "bad"};
// Labels an installation may add (BOARD_UI_SCRIPT): typeLabels, formatLabels, sourceLabels [[regex, text]], titleRules [[regex, replacement]].
const BOARD = window.BOARD || {};
const STATE_LABELS = {"publiée": "Published", "programmée": "Scheduled", "privée": "Private", "supprimée": "Deleted"};
const stateLabel = v => STATE_LABELS[v] || cap(v);
// stored types and formats stay as written in the project files ; only the label shown is English
const TYPE_LAB = {"short": "Short", "carrousel": "Carousel", "vidéo verticale": "Vertical video", "vidéo YouTube": "YouTube video", "pilote": "Pilot", "vidéo": "Video", "vidéo longue": "Long video", "post LinkedIn": "LinkedIn post", ...BOARD.typeLabels};
const typeLab = v => TYPE_LAB[v] || cap(String(v ?? "").replace(/vidéo verticale/, "vertical video").replace(/\banglais\b/, "English"));
const FORMAT_LAB = {...BOARD.formatLabels};
const nameOf = (type, v) => { try { return new Intl.DisplayNames(["en"], {type}).of(v) || v } catch { return v } };
const languageName = v => /^[a-z]{2}$/i.test(v) ? nameOf("language", v.toLowerCase()) : v, countryName = v => /^[a-z]{2}$/i.test(v) ? nameOf("region", v.toUpperCase()) : v;
const formatLabel = v => FORMAT_LAB[v] || v;
// where a row of numbers comes from : generated phrases are translated, anything he typed stays as written
const SOURCE_LABELS = [...(BOARD.sourceLabels || []), [/relevé auto/g, "auto check"], [/relevé(?![\wé])/g, "check"], [/tableau de bord/g, "content board"]];   // yours first: they are the more specific
const srcLab = s => SOURCE_LABELS.reduce((t, [re, to]) => t.replace(re, to), String(s ?? ""));
// result of TikTok Studio's account check, as stored ; the usual wordings are shown in English, anything else as written
const healthLabel = v => /^\s*aucun problème\s*$/i.test(v || "") ? "No issues" : /^\s*ok\s*$/i.test(v || "") ? "OK" : (v || "");
const pill = (map, v) => { const [l, c] = map[v] || [v ? v[0].toUpperCase() + v.slice(1) : "–", "idle"]; return `<span class="pill ${c}">${esc(l)}</span>` };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

 let NAV = {comptes: null, projets: [], prets: null, alertes: 0, a_sec: 0};
let PJ = {};
let LU = null;
const fresh = {v: false};

/* Addresses are English (#/accounts?platform=tiktok&sort=followers). The code keeps its internal French names (the
   API's parameters and the stored values) ; route() and adresse() translate both ways, and an old French address
   (#/comptes?plateforme=tiktok&tri=abonnes) still opens, then is rewritten to its English form by canon(). */
const own = (o, k) => Object.hasOwn(o, k) ? o[k] : undefined;
const reverse = m => Object.fromEntries(Object.entries(m).map(([f, e]) => [e, f]));
const ROUTE_EN = {reglages: "settings", calendrier: "calendar", comptes: "accounts", compte: "account", mails: "emails", projets: "projects", projet: "project", contenus: "content", publications: "posts", site: "website"};
const ROUTE_FR = reverse(ROUTE_EN);
const KEY_EN = {jours: "days", plateforme: "platform", projet: "project", statut: "status", pays: "country", lien: "linked-by", alerte: "alert", groupe: "group", masques: "hidden", tri: "sort", vue: "view", compte: "account", origine: "origin", etat: "state", par: "by", mesure: "measure", s: "section", periode: "period", semaines: "weeks", debut: "from", onglet: "tab", _tout: "_all"};
const KEY_FR = reverse(KEY_EN);
const STATUS_EN = {"publiée": "published", "programmée": "scheduled", "prête": "ready", "en préparation": "in-progress", "retirée": "removed", "essai": "test", "abandonnée": "dropped", "actif": "active", "en chauffe": "warming-up", "en pause": "paused", "non recommandable": "not-recommended", "restreint": "restricted", "banni": "banned", "suspendu": "suspended", "arrêté": "stopped", "essais": "tests", "outil": "tool", "privée": "private", "supprimée": "deleted"};
const VAL_EN = {
  tri: {abonnes: "followers", delta: "followers-gained", gain: "views-gained", pub: "last-post", releve: "last-update", nom: "name", vues: "views", cout: "cost", titre: "title", recent: "recent", likes: "likes"},
  vue: {grille: "grid", liste: "list"},
  groupe: {plateforme: "platform", projet: "project", pays: "country", statut: "status", mail: "email", appareil: "device"},
  par: {projet: "project", plateforme: "platform"}, mesure: {gain: "gained", nombre: "count", vues: "views"}, onglet: {idees: "ideas", rattrapage: "catch-up", musique: "music"},
  alerte: {releve: "stale", probleme: "problem", doublon: "duplicate", rythme: "pace", dormant: "dormant", hors_registre: "untracked", aucune: "none"},
  origine: {"importé": "imported", "dépôt": "made-here"}, statut: STATUS_EN, etat: STATUS_EN};
const VAL_FR = Object.fromEntries(Object.entries(VAL_EN).map(([k, m]) => [k, reverse(m)]));
function route() {
  const h = location.hash.replace(/^#\/?/, "");
  const [file_path, qs] = h.split("?");
  const parts = file_path.split("/").filter(Boolean).map(decodeURIComponent);
  const q = {};
  new URLSearchParams(qs || "").forEach((v, k) => { k = own(KEY_FR, k) ?? k; (q[k] = q[k] || []).push(own(own(VAL_FR, k) || {}, v) ?? v) });
  return {vue: own(ROUTE_FR, parts[0]) ?? parts[0] ?? "", id: parts.slice(1).join("/"), q};
}
function address(view, q, id) {
  const p = new URLSearchParams();
  Object.entries(q).forEach(([k, vs]) => [].concat(vs).forEach(v => v !== "" && v != null && p.append(own(KEY_EN, k) ?? k, own(own(VAL_EN, k) || {}, v) ?? v)));
  const s = p.toString();
  return "#/" + (own(ROUTE_EN, view) ?? view) + (id ? "/" + encodeURIComponent(id) : "") + (s ? "?" + s : "");
}
function canon() {  // old French address (bookmark, installed-app shortcut) : rewritten to English, same page
  const [file_path, qs] = location.hash.replace(/^#\/?/, "").split("?");
  const change = (m, x) => own(m, x) !== undefined && own(m, x) !== x;  // "likes", "recent" : the same in both languages
  const stale = change(ROUTE_EN, decodeURIComponent(file_path.split("/")[0]))
    || [...new URLSearchParams(qs || "").entries()].some(([k, v]) => change(KEY_EN, k) || change(own(VAL_EN, own(KEY_FR, k) ?? k) || {}, v));
  if (!stale) return;
  const r = route(); history.replaceState(history.state, "", address(r.vue, r.q, r.id)); previousHash = location.hash;
}
function goTo(view, q = {}, id) { location.hash = address(view, q, id) }

async function api(view, params = {}) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, vs]) => [].concat(vs).forEach(v => v != null && v !== "" && p.append(k, v)));
  if (fresh.v) { p.set("frais", "1"); fresh.v = false }
  const r = await fetch(`/api/${view}?${p}`);
  if (!r.ok) throw new Error(r.status === 404 ? "not found" : `error ${r.status}`);
  return r.json();
}

const ICN = {
  "": stroke('<path d="M3.5 11 12 3.8 20.5 11"/><path d="M5.5 9.6V20h4.6v-5.4h3.8V20h4.6V9.6"/>'),
  calendrier: stroke('<rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4M8 14.2h.01M12 14.2h.01M16 14.2h.01"/>'),
  contenus: stroke('<rect x="3.5" y="3.5" width="7" height="9.5" rx="2"/><rect x="13.5" y="3.5" width="7" height="6" rx="2"/><rect x="13.5" y="12.5" width="7" height="8" rx="2"/><rect x="3.5" y="16" width="7" height="4.5" rx="2"/>'),
  scripts: stroke('<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8.5h5M9 13h7M9 16.8h5"/>'),
  styles: stroke('<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2-.9 2-1.8 0-1.4-1.1-1.6-1.1-2.9 0-1 .8-1.7 1.9-1.7h2.2a3.5 3.5 0 0 0 3.5-3.5C20.5 6.4 16.7 3.5 12 3.5z"/><path d="M7.6 12h.01M9.6 8.2h.01M14 7.6h.01" stroke-width="2.6"/>'),
  comptes: stroke('<circle cx="9" cy="8.2" r="3.8"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16.2 4.6a3.8 3.8 0 0 1 0 7.2M21.5 20a6.5 6.5 0 0 0-3.8-5.9"/>'),
  projets: stroke('<path d="M3.5 7a2 2 0 0 1 2-2h3.8l2 2.2h7.2a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
  publications: stroke('<path d="M4 12l16-8-6 16-3-7z"/>'),
  mails: stroke('<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3.5 7.5l8.5 6 8.5-6"/>'),
  guides: stroke('<path d="M4 5.2A2 2 0 0 1 6 3.5h5v16H6a2 2 0 0 0-2 1.7z"/><path d="M20 5.2a2 2 0 0 0-2-1.7h-5v16h5a2 2 0 0 1 2 1.7z"/>'),
  reglages: stroke('<path d="M4 7h9M18 7h2M4 17h2M11 17h9"/><circle cx="15.5" cy="7" r="2.4"/><circle cx="8.5" cy="17" r="2.4"/>'),
  site: stroke('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 3.2 3 13.8 0 17M12 3.5c-3 3.2-3 13.8 0 17"/>'),
  theme: stroke('<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 0 0 17z" fill="currentColor"/>'),
  relire: stroke('<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4.5V11h-6.5"/>'),
  plus: stroke('<circle cx="5" cy="12" r="1.6" fill="currentColor"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/><circle cx="19" cy="12" r="1.6" fill="currentColor"/>')};
const IC = {
  loupe: stroke('<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>'), filtre: stroke('<path d="M4 6.5h16M7 12h10M10 17.5h4"/>'), tri: stroke('<path d="M7 4v15M7 19l-3-3M7 19l3-3M13 6h8M13 11.5h6M13 17h4"/>'),
  grille: stroke('<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>'),
  liste: stroke('<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>'), cocher: stroke('<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.2 12.2l2.6 2.6 5-5.4"/>'),
  sortir: stroke('<path d="M14 4h6v6M20 4l-8.5 8.5M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>'), groupe: stroke('<rect x="4" y="4" width="16" height="6" rx="2"/><rect x="4" y="14" width="16" height="6" rx="2"/>'),
  etoile: stroke('<path d="M12 4l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7-4.1-4 5.7-.8z"/>'),
  oui: stroke('<path d="M5 12.5l4.5 4.5L19 7.5"/>'), non: stroke('<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>'), oeil: stroke('<path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>'),
  de: stroke('<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8.8 8.8h.01M15.2 15.2h.01M15.2 8.8h.01M8.8 15.2h.01M12 12h.01" stroke-width="2.8"/>'),
  jouer: '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z"/></svg>',
  info: stroke('<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8h.01"/>', 14),
  alerte: stroke('<path d="M12 4.5l8 14H4z"/><path d="M12 9.5v4.2M12 16.2h.01"/>', 14),
  gauche: stroke('<path d="M14.5 6l-6 6 6 6"/>', 14),
  droite: stroke('<path d="M9.5 6l6 6-6 6"/>', 14),
  haut: stroke('<path d="M12 19V5M5.5 11.5L12 5l6.5 6.5"/>', 12),
  bas: stroke('<path d="M12 5v14M5.5 12.5L12 19l6.5-6.5"/>', 12),
  copier: stroke('<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 5.5a2 2 0 0 0-2-1h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 1 2"/>', 15),
  importe: stroke('<path d="M12 4v10M8 10.5l4 4 4-4M5 19h14"/>', 14),
  ext: stroke('<path d="M14 4h6v6M20 4l-8.5 8.5M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>', 13),
  plus: stroke('<path d="M12 5v14M5 12h14"/>', 15),
  fleche: stroke('<path d="M5 12h14M13 6l6 6-6 6"/>', 14)};
const SECONDARY = ["scripts", "styles", "projets", "guides", "reglages"], PROJECT_NAV = 8;
let ACTIVE_NAV = "";
const IN_HUB = window.top !== window;
const INSIDE = IN_HUB && new URLSearchParams(location.search).has("inside");   // opened by the Content page (studio.js), which keeps its own menu
if (IN_HUB) document.documentElement.classList.add("in-hub");
if (INSIDE) document.documentElement.classList.add("inside");
const navProjets = () => (NAV.projets || []).filter(p => !p.masque);
const projectOf = id => (NAV.projets || []).find(p => p.id === id), projectsWith = k => (NAV.projets || []).find(p => (p.sections || []).includes(k));
const PROJECT_PAGES = ["calendrier", "contenus", "publications", "scripts", "styles", "comptes"];
function projectFor(r) {
  if (r.vue === "projet") return r.id;
  if (BOARD.viewProject?.[r.vue]) return BOARD.viewProject[r.vue]();
  const l = PROJECT_PAGES.includes(r.vue) ? r.q.projet || [] : [];
  return l.length === 1 && projectOf(l[0]) ? l[0] : "";
}
const ensureProjects = async () => { if (!NAV.projets?.length) NAV.projets = (await api("projets")).items };
const PROJECT_TABS_UI = {calendrier: ["Calendar", id => address("calendrier", {projet: [id]})], contenus: ["Library", id => address("contenus", {projet: [id]})], scripts: ["Scripts", id => address("scripts", {projet: [id]})],
  idees: ["Ideas", id => address("projet", {onglet: ["idees"]}, id)], styles: ["Styles", id => address("styles", {projet: [id]})], rattrapage: ["Catch-up", id => address("projet", {onglet: ["rattrapage"]}, id)],
  musique: ["Music", id => address("projet", {onglet: ["musique"]}, id)], lora: ["LoRA", id => address("projet", {onglet: ["lora"]}, id)],
  comptes: ["Accounts", id => address("comptes", {projet: [id]})]
};
const tabsOf = p => (p.sections || []).filter(k => PROJECT_TABS_UI[k]);
const RARE_TABS = ["lora"];
const tabName = (k, p) => typeof PROJECT_TABS_UI[k][0] === "function" ? PROJECT_TABS_UI[k][0](p) : PROJECT_TABS_UI[k][0];
 function projectHead(p, cur, rightSide = "", under = "") {
  const rare_ones = tabsOf(p).filter(k => RARE_TABS.includes(k) && k !== cur);
  const tabs = [["#/project/" + encodeURIComponent(p.id), "Overview", null, cur === ""], ...tabsOf(p).filter(k => !rare_ones.includes(k)).map(k => [PROJECT_TABS_UI[k][1](p.id), tabName(k, p), null, cur === k])];
  return `<div class="pj-h"><div class="titre pj-titre"><div><h1><button type="button" class="pj-nom" data-pjmenu="${esc(p.id)}" data-cur="${esc(cur)}" aria-haspopup="menu" title="Switch project"><i class="dot gros" style="--c:${esc(p.couleur || "var(--mut)")}"></i>${esc(p.nom)}${CHEV}</button></h1>${under}</div>${rightSide ? `<div class="actions">${rightSide}</div>` : ""}</div>${tabs.length > 1 ? tabsList(tabs, p.nom + " sections", rare_ones.length ? `<button type="button" class="ong-plus" data-pjrare="${esc(p.id)}" aria-haspopup="menu" title="${esc(rare_ones.map(k => PROJECT_TABS_UI[k][0]).join(", "))}" aria-label="More sections">${IC.plus}</button>` : "") : ""}</div>`;
}
$("#vue").addEventListener("click", e => {
  const b = e.target.closest("[data-pjrare]"); if (!b) return;
  if ($("#menu")?._anc === b) return closeMenu(true);
  menu(b, "More sections", tabsOf(projectOf(b.dataset.pjrare)).filter(k => RARE_TABS.includes(k)).map(k => ({v: PROJECT_TABS_UI[k][1](b.dataset.pjrare), l: tabName(k, projectOf(b.dataset.pjrare))})), it => { location.hash = it.v });
});
$("#vue").addEventListener("click", e => {
  const b = e.target.closest("[data-pjmenu]"); if (!b) return;
  const cur = b.dataset.cur, for_ = p => cur && tabsOf(p).includes(cur) ? PROJECT_TABS_UI[cur][1](p.id) : "#/project/" + encodeURIComponent(p.id);
  const all_of = {calendrier: ["All calendars", "#/calendar"], contenus: ["The whole library", "#/content"], scripts: ["All scripts", "#/scripts"], styles: ["All styles", "#/styles"], comptes: ["All accounts", "#/accounts"]}[cur] || ["All projects", "#/projects"];
  menu(b, "Project", [...navProjets().map(p => ({v: for_(p), l: p.nom, ic: `<i class="dot" style="--c:${esc(p.couleur || "var(--mut)")}"></i>`, on: p.id === b.dataset.pjmenu})), null, {v: all_of[1], l: all_of[0], ic: ICN.projets}], it => { location.hash = it.v });
});
function nav(activeOne) {
  const r = route();
  const pid = projectFor(r), groupe = pid ? "projet" : {compte: "comptes", mails: "comptes", publications: "contenus", guide: "guides", script: "scripts"}[activeOne] || activeOne;
  ACTIVE_NAV = groupe;
  const items = [["", "Home", NAV.alertes, "rouge", n => plur(n, "alert")], ["calendrier", "Calendar", NAV.a_sec, "orange", n => `${plur(n, "account")} with no post after tomorrow`], ["contenus", "Library"], ["comptes", "Accounts"]];
  const tools = [["scripts", "Scripts"], ["styles", "Styles"], ["guides", "Guides"]];
  const navLink = ([v, l, n, ton, help]) => { const on = groupe === v; return `<a href="#/${own(ROUTE_EN, v) ?? v}" class="${on ? "on" : ""}${SECONDARY.includes(v) ? " sec" : ""}" ${on ? 'aria-current="page"' : ""}>${ICN[v]}<span class="lib">${l}</span>${n ? `<span class="n ${ton}" title="${esc(help(n))}">${compact(n)}<span class="sr"> (${esc(help(n))})</span></span>` : ""}</a>` };
  const pjs = navProjets(), seen = pjs.slice(0, PROJECT_NAV), cur = pid;
  if (cur && !seen.some(p => p.id === cur)) { const p = pjs.find(x => x.id === cur); if (p) seen.push(p) }
  $("#nav").innerHTML = items.map(navLink).join("")
    + `<a class="nav-t sec ${activeOne === "projets" ? "on" : ""}" href="#/projects" title="All projects">Projects</a>`
    + seen.map(p => `<a class="sec nav-p ${cur === p.id ? "on" : ""}" href="#/project/${encodeURIComponent(p.id)}" ${cur === p.id ? 'aria-current="page"' : ""}><i class="dot" style="--c:${esc(p.couleur || "var(--mut)")}"></i><span class="lib">${esc(p.nom)}</span></a>`).join("")
    + (pjs.length > seen.length ? `<a class="sec nav-s" href="#/projects"><span class="lib">All ${nf(pjs.length)} projects</span></a>` : "")
    + `<span class="nav-t sec">Tools</span>`
    + tools.map(navLink).join("")
    + `<button type="button" id="plus-nav" class="${SECONDARY.includes(groupe) || groupe === "projet" ? "on" : ""}" aria-haspopup="menu" aria-expanded="false" title="Scripts, styles, projects, guides, settings">${ICN.plus}<span class="lib">More</span></button>`;
  $("#outils-bas").innerHTML = [["reglages", "Settings"]].map(([v, l]) => `<a class="ib ${groupe === v ? "on" : ""}" href="#/${own(ROUTE_EN, v) ?? v}" title="${l}" aria-label="${l}" ${groupe === v ? 'aria-current="page"' : ""}>${ICN[v]}</a>`).join("");
  const m = $("#menu"); if (m && m._anc?.id === "plus-nav" && !m._anc.isConnected) { m._anc = $("#plus-nav"); m._anc.setAttribute("aria-expanded", "true") }
  const read_value = LU ? new Date(LU).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}) : "";
  $("#lu").textContent = read_value; $("#lu").title = read_value ? `Data read at ${read_value}` : "";
  $("#relire").title = read_value ? `Refresh (data read at ${read_value})` : "Refresh";
}
$("#theme").innerHTML = ICN.theme; $("#relire").insertAdjacentHTML("afterbegin", ICN.relire);

$("#nav").addEventListener("click", e => {
  const b = e.target.closest("#plus-nav"); if (!b) return;
  if ($("#menu")?._anc === b) return closeMenu(true);
  const read_value = LU ? new Date(LU).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}) : "", v = route();
  const pjs = navProjets();
  menu(b, "More", [
    {v: "scripts", l: "Scripts", ic: ICN.scripts, on: ["scripts", "script"].includes(v.vue)},
    {v: "styles", l: "Styles", ic: ICN.styles, on: v.vue === "styles"},
    null,
    ...pjs.slice(0, PROJECT_NAV).map(p => ({v: "projet", id: p.id, l: p.nom, ic: `<i class="dot" style="--c:${esc(p.couleur || "var(--mut)")}"></i>`, on: projectFor(v) === p.id})),
    {v: "projets", l: "All projects", ic: ICN.projets, on: v.vue === "projets"}, null,
    {v: "guides", l: "Guides", ic: ICN.guides, on: v.vue === "guides"}, {v: "reglages", l: "Settings", ic: ICN.reglages, on: v.vue === "reglages"},
    ...(IN_HUB ? [] : [{v: "theme", l: `Theme: ${window.UIPick ? UIPick.themeLabel(themePref()) : "System"}`, ic: ICN.theme}]), {v: "relire", l: "Refresh data", sub: read_value ? `Read at ${read_value}` : "", ic: ICN.relire}],
    it => it.v === "theme" ? openThemePicker(innerWidth <= 820 && $("#plus-nav")?.offsetParent ? $("#plus-nav") : $("#theme")) : it.v === "relire" ? $("#relire").click() : goTo(it.v, {}, it.id));
});

/* ---------- composants ---------- */
const SERIE = {ep: "Ep.", en: "EN"};
const fromSlug = (s, fr) => { s = s.replace(/-/g, " "); if (fr) s = s.replace(/quelqu un/g, "quelqu'un").replace(/\b(qu|l|d|j|t|s|n|m|c) (?=[aeiouyh])/g, "$1'"); return cap(s) };
function shortTitle(t) {
  t = String(t ?? "").trim(); let m;
  for (const [re, to] of BOARD.titleRules || []) if (re.test(t)) return t.replace(re, to);
  if ((m = /^(ep|en)(\d+)(r?)-([a-z0-9-]+)(?:\s*\(.*\))?$/.exec(t))) return `${SERIE[m[1]]} ${+m[2]}${m[3] ? " re-edit" : ""}, ${fromSlug(m[4], false)}`;
  return t.replace(/(?:\s+#[\p{L}\d_-]+)+$/u, "")|| t;
}
const titleHtml = (t, cl = "") => { const c = shortTitle(t); return `<b class="${cl}" title="${esc(t)}">${esc(c)}</b>`; };
const briefDate = d => isDate(d) ? (d.slice(0, 4) === String(new Date().getFullYear()) ? shortDate(d) : formatDate(d)) : "–";
const dayName = d => new Date(d + "T12:00:00").toLocaleDateString("en-GB", {weekday: "short"});
const keyOf = x => x.projet + ":" + (x.contenu ?? x.id);
const projectName = v => v === NONE_VALUE ? "No project" : PJ[v]?.nom || v;
const projectColor = v => esc(PJ[v]?.couleur || "var(--mut)");
const vig = (x, cl = "vg") => x.rendu ? `<img class="${cl}" loading="lazy" alt="" src="/miniature?c=${encodeURIComponent(keyOf(x))}" onerror="this.outerHTML='<span class=&quot;${cl} vg-vide&quot;></span>'">` : `<span class="${cl} vg-vide" style="--c:${projectColor(x.projet)}">${IC.jouer}</span>`;

let FP_OUVERT = "", SELECT_MODE = false;
function outils(o) {
  const {vue:view, id, q, d, groupes:groups = [], tri:sort_key, menus = [], vues:views, bascules:toggles = [], extras = [], garder:keep = [], defauts:defaults = {}} = o, F = d.facettes || {};
  const on = k => q[k] || [];
  const chip = (k, v, l, n, c) => `<button type="button" class="chip ${on(k).includes(v) ? "on" : ""} ${n ? "" : "zero"}" aria-pressed="${on(k).includes(v)}" data-k="${k}" data-v="${esc(v)}">${c || ""}${esc(l)} <span class="n">${nf(n || 0)}</span></button>`;
  const rows_list = (o.projets !== false && Object.keys(F.projet || {}).length > 1 ? [["projet", "Projects", projectName], ...groups] : groups).map(([k, l, lab]) => {
    const n = F[k] || {}, vals = Object.keys(n).sort((a, b) => n[b] - n[a] || String(lab(a)).localeCompare(String(lab(b)), "en"));
    if (vals.length < 2 && !on(k).length) return "";
    const MAX = BOARD.filterMax?.[k] || 12, opened = on("_tout").includes(k), vis = opened ? vals : vals.slice(0, MAX).concat(vals.slice(MAX).filter(v => on(k).includes(v)));
    return `<div class="frow"><span class="lab">${l}</span><div class="chips">${vis.map(v => chip(k, v, lab(v), n[v])).join("")}${vals.length > vis.length ? `<button type="button" class="chip plus-chips" data-tout="${k}">+ ${vals.length - vis.length} more</button>` : ""}</div></div>`;
  }).join("") + (o.fHtml || "") + (toggles.length ? `<div class="frow"><span class="lab">Show</span><div class="chips">${toggles.map((b, i) => `<button type="button" class="chip ${b.on ? "on" : ""}" aria-pressed="${!!b.on}" data-b="${i}">${esc(b.l)} <span class="n">${nf(b.n)}</span></button>`).join("")}</div></div>` : "");
  const active_ones = [];
  groups.forEach(([k, , lab]) => on(k).forEach(v => active_ones.push(`<button type="button" class="actif" data-k="${k}" data-v="${esc(v)}" title="Remove this filter">${esc(lab(v))}${IC.non}</button>`)));
  extras.forEach(([l], i) => active_ones.push(`<button type="button" class="actif" data-x="${i}" title="Remove this filter">${esc(l)}${IC.non}</button>`));
  toggles.forEach((b, i) => b.on && active_ones.push(`<button type="button" class="actif" data-b="${i}" title="Remove this filter">${esc(b.l)}${IC.non}</button>`));
  const n = F.projet || {}, pj = o.projets === false ? [] : Object.keys(n).sort((a, b) => n[b] - n[a] || projectName(a).localeCompare(projectName(b)));
  const visibleProjects = pj.slice(0, 6).concat(pj.slice(6).filter(v => on("projet").includes(v)));
  const projectHtml = o.projets === false ? "" : pj.length > 1 || on("projet").length ? `<div class="o-pj" role="group" aria-label="Project"><button type="button" class="pjc ${on("projet").length ? "" : "on"}" aria-pressed="${!on("projet").length}" data-pj="">All</button>${visibleProjects.map(v => `<button type="button" class="pjc ${on("projet").includes(v) ? "on" : ""}" aria-pressed="${on("projet").includes(v)}" data-pj="${esc(v)}" title="${esc(projectName(v))}: ${nf(n[v] || 0)} (several projects: Filter)"><i class="dot" style="--c:${projectColor(v)}"></i>${esc(projectName(v))}</button>`).join("")}${pj.length > visibleProjects.length ? `<button type="button" class="pjc" data-pjplus aria-haspopup="menu">+ ${nf(pj.length - visibleProjects.length)}${CHEV}</button>` : ""}${(o.pjLiens || []).map(([h, l, c, t]) => `<a class="pjc" href="${h}" title="${esc(t)}"><i class="dot" style="--c:${esc(c)}"></i>${esc(l)}</a>`).join("")}</div>` : "";
  const nAct = active_ones.length, opened = FP_OUVERT === view + "/" + (id || ""), tv = sort_key ? (on("tri")[0] || sort_key.def) : "", tl = sort_key ? (sort_key.options.find(x => x[0] === tv) || sort_key.options[0])[1] : "";
  const html = `<div class="outils" id="outils">
    ${o.place ? `<label class="cherche">${IC.loupe}<input type="search" id="q" placeholder="${esc(o.place)}" value="${esc(on("q")[0] || "")}" aria-label="${esc(o.place)}" enterkeyhint="search" autocomplete="off" autocapitalize="off" spellcheck="false"></label>` : ""}
    ${projectHtml}<div class="o-dr">
    ${rows_list ? `<div class="o-f"><button type="button" class="btn o-b" id="o-filtre" aria-expanded="${opened}" aria-controls="fpop" title="Filter" aria-label="Filter${nAct ? ` (${nAct} active)` : ""}">${IC.filtre}<span class="o-l">Filter</span>${nAct ? `<span class="o-n">${nAct}</span>` : ""}</button>
      <div class="fpop" id="fpop" role="dialog" aria-label="Filters" ${opened ? "" : "hidden"}><div class="fpop-c">${rows_list}</div><div class="fpop-b">${nAct ? `<button type="button" class="btn ghost petit" data-effacer>Clear all</button>` : "<span></span>"}<button type="button" class="btn pri petit" data-fermer-f>Show ${nf(d.total)}</button></div></div></div>` : ""}
    ${menus.map((m, i) => { const v = on(m.cle)[0] || m.def || "", l = (m.options.find(x => x[0] === v) || m.options[0])[1]; return `<button type="button" class="btn o-b ${v !== (m.def || "") ? "actif-b" : ""}" data-menu="${i}" aria-haspopup="menu" aria-label="${esc(m.l)}: ${esc(l)}" title="${esc(m.l)}: ${esc(l)}">${m.ic}<span class="o-l">${esc(v === (m.def || "") ? m.l : l)}</span></button>` }).join("")}
    ${sort_key ? `<button type="button" class="btn o-b" id="tri" data-v="${esc(tv)}" aria-haspopup="menu" title="Sort by: ${esc(tl)}" aria-label="Sort by: ${esc(tl)}">${IC.tri}<span class="o-l">${esc(tl)}</span>${CHEV}</button>` : ""}
    ${o.lot ? `<button type="button" class="btn o-b ${SELECT_MODE ? "on" : ""}" id="o-sel" aria-pressed="${SELECT_MODE}" aria-label="Select several items" title="Select several items to change them at once (Shift+click for a range)">${IC.cocher}<span class="o-l">Select</span></button>` : ""}
    ${views ? `<div class="seg seg-ic" role="group" aria-label="View">${views.options.map(([v, l, ic]) => `<button type="button" class="${(on(views.cle)[0] || views.def) === v ? "on" : ""}" aria-pressed="${(on(views.cle)[0] || views.def) === v}" data-vue="${v}" title="${esc(l)}" aria-label="${esc(l)}">${ic}</button>`).join("")}</div>` : ""}
    </div></div>${active_ones.length ? `<div class="actifs">${active_ones.join("")}<button type="button" class="btn ghost petit" data-effacer>Clear all</button></div>` : ""}`;
  const va = nq => goTo(view, {...q, ...nq, offset: []}, id);
  return {html, brancher() {
    const el = $("#vue"), z = $("#outils");
    const i = $("#q");
    if (i) {
      let t; const go = (keep_it = true) => { clearTimeout(t); keepFocus = keep_it ? {sel: i.selectionStart} : null; va({q: i.value.trim() ? [i.value.trim()] : []}) };
      i.oninput = () => { clearTimeout(t); t = setTimeout(go, 350) };
      i.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); i.blur(); go(false) } };
      if (keepFocus) { i.focus(); const k = Math.min(keepFocus.sel ?? i.value.length, i.value.length); i.setSelectionRange(k, k); keepFocus = null }
    }
    z.querySelectorAll("[data-pj]").forEach(b => b.onclick = e => { const v = b.dataset.pj, s = new Set(on("projet"));
      if (!v) return va({projet: []});
      if (e.ctrlKey || e.metaKey) { s.has(v) ? s.delete(v) : s.add(v); return va({projet: [...s]}) }
      va({projet: s.size === 1 && s.has(v) ? [] : [v]}) });
    const pp = z.querySelector("[data-pjplus]"); if (pp) pp.onclick = () => menu(pp, "Project", pj.filter(v => !visibleProjects.includes(v)).map(v => ({v, l: projectName(v), sub: nf(n[v]), ic: `<i class="dot" style="--c:${projectColor(v)}"></i>`})), it => va({projet: [it.v]}));
    const bf = $("#o-filtre"), fp = $("#fpop");
    if (bf) {
      const closeIt = rend => { FP_OUVERT = ""; fp.hidden = true; bf.setAttribute("aria-expanded", "false"); document.documentElement.classList.remove("fpop-on"); if (rend) bf.focus() };
      const show_ = () => { FP_OUVERT = view + "/" + (id || ""); fp.hidden = false; bf.setAttribute("aria-expanded", "true"); document.documentElement.classList.add("fpop-on"); placePreview() };
      const placePreview = () => { fp.style.removeProperty("--dx"); const r = fp.getBoundingClientRect(); if (r.right > innerWidth - 12) fp.style.setProperty("--dx", `${innerWidth - 12 - r.right}px`) };
      bf.onclick = () => fp.hidden ? show_() : closeIt();
      fp.querySelector("[data-fermer-f]").onclick = () => closeIt(true);
      bf.parentElement.onkeydown = e => { if (e.key === "Escape" && !fp.hidden) { e.stopPropagation(); closeIt(true) } };
      z._dehors?.(); const outsideIt = e => { if (!fp.isConnected) return document.removeEventListener("pointerdown", outsideIt, true); if (!fp.hidden && !e.target.closest("#fpop, #o-filtre, #menu")) closeIt() };
      document.addEventListener("pointerdown", outsideIt, true);
      if (!fp.hidden) { document.documentElement.classList.add("fpop-on"); placePreview(); if (FP_FOCUS) fp.querySelector(FP_FOCUS)?.focus({preventScroll: true}) } else document.documentElement.classList.remove("fpop-on");
    } else document.documentElement.classList.remove("fpop-on");
    FP_FOCUS = "";
    const keep_it = b => { FP_FOCUS = b.dataset.b != null ? `[data-b="${b.dataset.b}"]` : b.dataset.k ? `[data-k="${CSS.escape(b.dataset.k)}"][data-v="${CSS.escape(b.dataset.v)}"]` : "" };
    el.querySelectorAll("#fpop .chip[data-k]").forEach(b => b.onclick = () => { keep_it(b); const k = b.dataset.k, v = b.dataset.v, s = new Set(on(k)); s.has(v) ? s.delete(v) : s.add(v); va({[k]: s.size || !defaults[k] ? [...s] : ["all"]}) });
    el.querySelectorAll("[data-tout]").forEach(b => b.onclick = () => goTo(view, {...q, _tout: [...on("_tout"), b.dataset.tout]}, id));
    el.querySelectorAll("[data-b]").forEach(b => b.onclick = () => { keep_it(b); toggles[+b.dataset.b].go() });
    el.querySelectorAll(".actif[data-x]").forEach(b => b.onclick = () => goTo(view, extras[+b.dataset.x][1](), id));
    el.querySelectorAll(".actif[data-k]").forEach(b => b.onclick = () => { const k = b.dataset.k, l = on(k).filter(x => x !== b.dataset.v); va({[k]: l.length || !defaults[k] ? l : ["all"]}) });
    el.querySelectorAll("[data-effacer]").forEach(b => b.onclick = () => goTo(view, {tri: on("tri"), vue: on("vue"), projet: on("projet"), ...Object.fromEntries(keep.map(k => [k, on(k)])), masques: []}, id));
    const bt = $("#tri"); if (bt) bt.onclick = () => menu(bt, "Sort by", sort_key.options.map(([v, l]) => ({v, l, on: v === tv})), it => va({tri: it.v === sort_key.def ? [] : [it.v]}));
    z.querySelectorAll("[data-menu]").forEach(b => b.onclick = () => { const m = menus[+b.dataset.menu], v = on(m.cle)[0] || m.def || ""; menu(b, m.l, m.options.map(([x, l]) => ({v: x, l: cap(l), on: x === v})), it => m.choisir ? m.choisir(it.v) : va({[m.cle]: it.v ? [it.v] : []})) });
    z.querySelectorAll("[data-vue]").forEach(b => b.onclick = () => { views.memo && store.set(views.memo, b.dataset.vue); va({[views.cle]: [b.dataset.vue]}) });
    const bs = $("#o-sel"); if (bs) bs.onclick = () => { SELECT_MODE = !SELECT_MODE; if (!SELECT_MODE) SEL.clear(); bs.classList.toggle("on", SELECT_MODE); bs.setAttribute("aria-pressed", SELECT_MODE); wireSelection() };
    o.fBrancher?.(el);
  }};
}
let FP_FOCUS = "";
 function steps(k, order, map, r, q, view, aria, id) {
  const n = r.facettes[k] || {}, cur = (q[k] || [])[0] || "", everything = Object.values(n).reduce((a, b) => a + b, 0);
  const vals = [...order.filter(v => n[v] || v === cur), ...Object.keys(n).filter(v => !order.includes(v) && n[v])];
  const b = (v, l, c, ton) => `<button type="button" role="tab" aria-selected="${cur === v}" class="${cur === v ? "on" : ""}" data-ong="${esc(v)}">${ton ? `<i class="pt ${ton}"></i>` : ""}${esc(l)} <span class="n">${nf(c)}</span></button>`;
  return {html: vals.length < 2 && !cur ? "" : `<div class="etapes" role="tablist" aria-label="${aria}">${b("", "All", everything)}${vals.map(v => b(v, (map[v] || [cap(v)])[0], n[v] || 0, (map[v] || [, "idle"])[1])).join("")}</div>`,
    brancher() { document.querySelectorAll("#vue .etapes [data-ong]").forEach(x => x.onclick = () => goTo(view, {...q, [k]: x.dataset.ong ? [x.dataset.ong] : [], offset: []}, id)) }};
}
 const tabsList = (l, aria, end_value = "") => `<nav class="onglets" aria-label="${aria}">${l.map(([h, t, n, on]) => `<a href="${h}" class="${on ? "on" : ""}" ${on ? 'aria-current="page"' : ""}>${esc(t)}${n == null ? "" : ` <span class="n">${nf(n)}</span>`}</a>`).join("")}${end_value}</nav>`;
 const subTabs = (l, aria) => `<nav class="seg sous" aria-label="${aria}">${l.map(([h, t, n, on]) => `<a href="${h}" class="${on ? "on" : ""}" ${on ? 'aria-current="page"' : ""}>${esc(t)}${n == null ? "" : ` <span class="n">${nf(n)}</span>`}</a>`).join("")}</nav>`;
const NONE_VALUE = "_aucun", HEALTHY_SET = /^\s*(ok|aucun problème)\s*$/i;
function pager(r, q, view, id) {
  if (r.total <= r.limit) return "";
  const de = r.offset + 1, a = Math.min(r.offset + r.limit, r.total);
  const prec = Math.max(0, r.offset - r.limit), next_one = r.offset + r.limit;
  return `<div class="plus pager"><a class="btn ${r.offset ? "" : "ghost"}" ${r.offset ? `href="${address(view, {...q, offset: prec ? [prec] : []}, id)}"` : 'aria-disabled="true"'}>${IC.gauche} Previous</a>
    <span class="muted">${nf(de)}–${nf(a)} of ${nf(r.total)}</span>
    <a class="btn ${next_one < r.total ? "" : "ghost"}" ${next_one < r.total ? `href="${address(view, {...q, offset: [next_one]}, id)}"` : 'aria-disabled="true"'}>Next ${IC.droite}</a></div>`;
}
const pageOffset = q => Math.max(0, Number((q.offset || [0])[0]) || 0);
function spark(pts, w = 96, h = 26) {
  const v = (pts || []).filter(p => p[1] != null);
  if (v.length < 2) return `<span class="muted" style="font-size:12px">${v.length ? "1 update" : "no updates"}</span>`;
  const t = v.map(p => new Date(p[0] + "T12:00:00").getTime()), y = v.map(p => p[1]);
  const t0 = Math.min(...t), t1 = Math.max(...t), y0 = Math.min(...y), y1 = Math.max(...y);
  const X = x => 2 + (t1 > t0 ? (x - t0) / (t1 - t0) : .5) * (w - 4), Y = x => h - 3 - (y1 > y0 ? (x - y0) / (y1 - y0) : .5) * (h - 6);
  const d = v.map((p, i) => `${i ? "L" : "M"}${X(t[i]).toFixed(1)},${Y(y[i]).toFixed(1)}`).join("");
  const c = y[y.length - 1] >= y[0] ? "var(--ok)" : "var(--bad)";
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-label="Followers from ${nf(y[0])} to ${nf(y[y.length-1])}"><path d="${d}" fill="none" style="stroke:${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="${X(t[t.length-1])}" cy="${Y(y[y.length-1])}" r="2.6" style="fill:${c}"/></svg>`;
}
function curve(pts, field_name, labelText) {
  const v = [...new Map(pts.filter(p => p[field_name] != null).map(p => [p.date, p])).values()];
  if (!v.length) return `<div class="vide">No ${labelText} data for this account.</div>`;
  const narrow = matchMedia("(max-width: 820px)").matches;
  const W = narrow ? Math.max(280, ($("#vue").clientWidth || 360) - 72) : Math.max(320, ($("#vue").clientWidth || 900) * .55), H = narrow ? 160 : 180, g = 44;
  const t = v.map(p => new Date(p.date + "T12:00:00").getTime()), y = v.map(p => p[field_name]);
  const t0 = Math.min(...t), t1 = Math.max(...t), yMax = Math.max(...y), yMin = Math.min(...y), margin = Math.max((yMax - yMin) * .25, yMax * .005, 1);
  const y0 = Math.max(0, Math.floor(yMin - margin)), y1 = Math.max(y0 + 2, Math.ceil(yMax + margin));
  const X = x => g + (t1 > t0 ? (x - t0) / (t1 - t0) : .5) * (W - g - 16), Y = x => H - (x - y0) / (y1 - y0) * H, axe = y1 - y0 < 1000 || y1 < 10000 ? nf : compact;
  let s = `<svg viewBox="0 0 ${W} ${H + 26}" role="img" aria-label="${labelText} over time">`;
  [0, .5, 1].forEach(f => { const val = Math.round(y0 + (y1 - y0) * f), yy = Y(val); s += `<line class="grille" x1="${g}" x2="${W}" y1="${yy}" y2="${yy}"/><text class="axe" x="${g - 6}" y="${yy + 4}" text-anchor="end">${axe(val)}</text>` });
  s += `<path d="${v.map((p, i) => `${i ? "L" : "M"}${X(t[i]).toFixed(1)},${Y(y[i]).toFixed(1)}`).join("")}" fill="none" style="stroke:var(--acc)" stroke-width="2.5" stroke-linejoin="round"/>`;
  const xs = t.map(X), end_value = v.length - 1, tag = new Set([end_value]); let der = -1e9;
  xs.forEach((x, i) => { if (i < end_value && x - der >= 72 && xs[end_value] - x >= 72) { tag.add(i); der = x } });
  v.forEach((p, i) => s += `<circle cx="${xs[i]}" cy="${Y(y[i])}" r="${v.length > 30 ? 2.5 : 4}" style="fill:var(--acc)"><title>${formatDate(p.date)}: ${nf(y[i])} ${labelText} (${esc(srcLab(p.source))})</title></circle>` + (tag.has(i) ? `<text class="axe" x="${xs[i]}" y="${H + 18}" text-anchor="${i === 0 ? "start" : i === end_value ? "end" : "middle"}">${shortDate(p.date)}</text>` : ""));
  return s + "</svg>";
}
function accountChip(id, names_list, flat) {
  return `<a class="plat" href="#/account/${encodeURIComponent(id)}">${flat ? iconFor(flat) : ""}${esc(names_list[id] || id)}</a>`;
}
const contentKey = c => encodeURIComponent(c.projet + ":" + c.id);

 const ACCOUNT_ORDER = [["en chauffe", "New account, not posting at full pace yet"], ["actif", "We post on it normally"], ["en pause", "Our choice: we stop posting for now"], ["arrêté", "Our choice: we no longer use it at all"], null, ["non recommandable", "Penalty: the platform no longer pushes it"], ["restreint", "Penalty: the platform limits its features"], ["suspendu", "Penalty: the platform blocked it for a while"], ["banni", "Penalty: the platform closed it"]];
const CONTENT_ORDER = [["en préparation", "Being made"], ["prête", "Finished render, not posted yet"], ["publiée", "Live on at least one account"], ["essai", "Pilot to test a format"], ["retirée", "Was live, is not any more"], ["abandonnée", "We will not post it"]];
const POST_ORDER = [["publiée", "Visible to everyone"], ["programmée", "Planned for later, switches to Published by itself at the set time"], ["privée", "Visible only to us"], ["supprimée", "Removed from the platform"]];
const CHEV = '<svg class="chev i" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M6 9l6 6 6-6"/></svg>';
const EYE = stroke('<path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>', 15);
const EYE_OFF = stroke('<path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17 17 0 0 0 2 12s3.6 7 10 7a9.6 9.6 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>', 15);
const PENCIL = stroke('<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>', 14);
const editPill = (map, v, attrs, title_text, name_value, discret) => { const [l, c] = map[v] || [v ? cap(v) : "–", "idle"], a = `${attrs} data-v="${esc(v || "")}" data-stop aria-haspopup="menu" aria-label="${esc(name_value)}: ${esc(l)} (click to change)"`; return discret ? `<button type="button" class="pt-ed ${c}" ${a} title="${esc(l)}. ${esc(title_text)}"></button>` : `<button type="button" class="pill ${c} ed" ${a} title="${esc(title_text)}">${esc(l)}${CHEV}</button>` };
const postAttrs = p => `${p.auto ? 'data-reg="programmée" ' : ""}data-ed="pub-etat" data-p="${esc(JSON.stringify({projet: p.projet, contenu: p.contenu, compte_id: p.compte_id, plateforme: p.plateforme}))}"`;
const IMPORTED_HELP = "Imported from the platform: posted without a project folder (a post from before this board, made by the client or by hand). Only its numbers are tracked.";
const AUTO_PUB = p => p.auto ? ` <span class="main" title="Scheduled for ${esc(formatDate(p.date_pub))}${p.heure_pub ? " at " + esc(p.heure_pub) : ""}, switched to Published by itself at the planned time">auto</span>` : "";
const POST_STATES = () => Object.fromEntries(POST_ORDER.map(([v]) => [v, [stateLabel(v), POST_STATE[v]]]));
const postState = (p, discret) => (p.compte_id && !p.inconnu ? editPill(POST_STATES(), p.etat, postAttrs(p), `${p.auto ? `Scheduled for ${formatDate(p.date_pub)}${p.heure_pub ? " at " + p.heure_pub : ""}, switched to Published by itself. ` : ""}Click to change the state of this post`, "Post state", discret) : `<span class="pill ${POST_STATE[p.etat] || "idle"}">${esc(stateLabel(p.etat))}</span>`) + (discret ? "" : AUTO_PUB(p));
const postWhen = p => `${p.etat === "programmée" ? "Scheduled for" : "Posted on"} ${formatDate(p.date_pub)}${p.heure_pub ? " at " + esc(p.heure_pub) : ""}`;
const contentDate = c => c.statut === "programmée" && c.prevue ? `Scheduled for ${formatDate(c.prevue.date)}${c.prevue.heure ? " at " + esc(c.prevue.heure) : ""}` : formatDate(c.date_pub || c.date_rendu || c.date);
const contentStatus = (c, discret) => editPill(CONTENT_ST, c.statut, `data-ed="contenu-statut" data-c="${esc(c.projet + ":" + c.id)}" data-auto="${esc(c.statut_auto || "")}" data-manuel="${c.statut_manuel ? 1 : ""}"`, c.statut_manuel ? `Status set by hand (automatic: ${(CONTENT_ST[c.statut_auto] || [c.statut_auto])[0]}). Click to change` : "Automatic status. Click to change it", "Content status", discret);
const accountStatus = (c, discret) => editPill(ACCOUNT_ST, c.statut, `data-ed="compte-statut" data-id="${esc(c.id)}"`, "Click to change the account status", "Account status", discret);
const projectHideButton = (p, text_value) => `<button type="button" class="btn ${text_value ? "" : "ghost"} masq ${p.masque ? "remet" : ""}" data-ed="projet-masque" data-id="${esc(p.id)}" data-v="${p.masque ? "non" : "oui"}" data-stop title="${p.masque ? "Put this project back everywhere in the board" : "Hide this project everywhere in the board: its accounts, emails, content, posts and numbers. Settings shows it again"}" aria-label="${p.masque ? "Show" : "Hide"} ${esc(p.nom)}">${p.masque ? EYE : EYE_OFF}${text_value || ""}</button>`;
const cutComments = c => String(c.commentaires || "").trim().toLowerCase() === "non";
const accountCommentButton = (c, text_value) => `<button type="button" class="btn" data-ed="compte-commentaires" data-id="${esc(c.id)}" data-v="${cutComments(c) ? "oui" : "non"}" data-stop aria-pressed="${!cutComments(c)}" title="${cutComments(c) ? "Comments of this account are not read and no reply is drafted. Click to switch them back on" : "Switch off reading the comments of this account and drafting replies to them"}"><span>${text_value || `Comments ${cutComments(c) ? "off" : "on"}`}</span></button>`;
const projectCommentButton = p => `<button type="button" class="btn" data-ed="projet-commentaires" data-id="${esc(p.id)}" data-v="${p.commentaires_coupes ? "oui" : "non"}" data-stop aria-pressed="${!p.commentaires_coupes}" title="${p.commentaires_coupes ? "Comments of every account of this project are not read and no reply is drafted. Click to switch them back on" : "Switch off reading the comments of every account of this project and drafting replies to them"}"><span>Comments ${p.commentaires_coupes ? "off" : "on"}</span></button>`;
const hideButton = (c, text_value) => `<button type="button" class="btn ${text_value ? "" : "ghost"} masq ${c.masque ? "remet" : ""}" data-ed="compte-masque" data-id="${esc(c.id)}" data-v="${c.masque ? "non" : "oui"}" data-stop title="${c.masque ? "Put this account back in the lists and the numbers" : "Hide this account from the lists, the numbers and the alerts (its page stays open)"}" aria-label="${c.masque ? "Show" : "Hide"} ${esc(c.identifiant || c.id)}">${c.masque ? EYE : EYE_OFF}${text_value || ""}</button>`;

let SHEET = null;
let TOAST = null;
function toast(msg, o = {}) {
  if (!TOAST) { TOAST = document.createElement("div"); TOAST.id = "toast"; TOAST.setAttribute("role", "status") }
  const t = TOAST, host_name = $("#fiche").open ? $("#fiche") : document.body;
  if (t.parentNode !== host_name) host_name.appendChild(t);
  t.className = o.erreur ? "erreur" : "";
  t.innerHTML = `<span>${esc(msg)}</span>${o.action ? `<button type="button" class="btn">${esc(o.action)}</button>` : ""}`;
  if (o.action) t.querySelector("button").onclick = () => { t.classList.remove("vu"); o.fn() };
  setTimeout(() => t.classList.add("vu"), 16);
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("vu"), o.erreur ? 9000 : 6000);
}
async function write(body, o = {}) {
  let r, j = {};
  try { r = await fetch("/api/ecrire", {method: "POST", headers: {"Content-Type": "application/json", "X-Tableau": "1"}, body: JSON.stringify(body)}); j = await r.json().catch(() => ({})) }
  catch { toast("The board is not responding: nothing was changed.", {erreur: true}); return false }
  if (!r.ok) { toast(j.erreur || `Refused (error ${r.status}): nothing was changed.`, {erreur: true}); return false }
  const a = document.activeElement, target = a?.dataset?.ed ? ["ed", "id", "c", "p"].filter(k => a.dataset[k] != null).map(k => `[data-${k}="${CSS.escape(a.dataset[k])}"]`).join("") : null;
  await display();
  if (SHEET && $("#fiche").open) await open_it(SHEET, true);
  toast(o.message || "Saved.", o.annuler ? {action: "Undo", fn: () => write(o.annuler, {message: "Change undone."})} : {});
  if (target) document.querySelector(target)?.focus({preventScroll: true});
  counters();
  return true;
}
function closeMenu(back) {
  const m = $("#menu"); if (!m) return;
  m._anc?.setAttribute("aria-expanded", "false"); document.removeEventListener("pointerdown", m._dehors, true); removeEventListener("scroll", m._defile, true);
  m.remove(); if (back && m._anc?.isConnected) m._anc.focus();
}
function menu(anc, title_text, items, choose) {
  closeMenu();
  const m = document.createElement("div"); m.id = "menu"; m.className = "menu"; m.setAttribute("role", "menu"); m.setAttribute("aria-label", title_text);
  m.innerHTML = `<div class="mt">${esc(title_text)}</div>` + items.map((x, i) => x ? `<button type="button" role="menuitem" data-i="${i}" class="${x.on ? "cur" : ""}">${x.ic ? `<span class="mi">${x.ic}</span>` : x.c ? `<span class="pt ${x.c}"></span>` : `<span class="pt vide"></span>`}<span class="tx">${esc(x.l)}${x.sub ? `<small>${esc(x.sub)}</small>` : ""}</span>${x.on ? `<span class="coche">${IC.oui}</span>` : ""}</button>` : "<hr>").join("");
  (anc.closest("dialog") || document.body).appendChild(m);
  m._anc = anc; anc.setAttribute("aria-haspopup", "menu"); anc.setAttribute("aria-expanded", "true");
  const r = anc.getBoundingClientRect(), W = m.offsetWidth, H = m.offsetHeight;
  let y = r.bottom + 6; if (y + H > innerHeight - 8 && r.top - H - 6 > 8) { y = r.top - H - 6; m.classList.add("up") }
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - W - 8)) + "px"; m.style.top = Math.max(8, Math.min(y, innerHeight - H - 8)) + "px";
  const bt = [...m.querySelectorAll("button")];
  const hot = b => { m.querySelector(".hot")?.classList.remove("hot"); if (b) { b.classList.add("hot"); b.focus({preventScroll: true}) } };
  bt.forEach(b => { b.onpointerenter = () => hot(b); b.onclick = e => { e.stopPropagation(); const it = items[+b.dataset.i]; closeMenu(true); if (!it.on) choose(it) } });
  m.onkeydown = e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(true); return }
    if (e.key === "Tab") { closeMenu(); return }
    if ((e.key === "Enter" || e.key === " ") && e.target !== m) return;   // focused buttons activate natively
    const step = window.UIPick ? UIPick.pickStep(bt.length, bt.indexOf(m.querySelector(".hot")), e.key) : null;
    if (!step) return;
    e.preventDefault();
    if (step.activate) { const b = bt[step.index]; if (b) b.click() }
    else hot(bt[step.index]);
  };
  m._dehors = e => { if (!m.contains(e.target) && !m._anc.contains(e.target)) closeMenu() };
  m._defile = e => { if (!m.contains(e.target)) closeMenu() };
  document.addEventListener("pointerdown", m._dehors, true); addEventListener("scroll", m._defile, true);
  if (TOUCH) { m.tabIndex = -1; m.focus({preventScroll: true}) } else hot(bt.find(b => b.classList.contains("cur")) || bt[0]);
}
let TOUCH = false;
addEventListener("pointerdown", e => TOUCH = e.pointerType === "touch", true);
addEventListener("keydown", e => { if (e.key !== "Escape") TOUCH = false }, true);
const EDIT = {
  "compte-statut"(b) {
    const id = b.dataset.id, v = b.dataset.v;
    menu(b, "Account status", ACCOUNT_ORDER.map(x => x && {v: x[0], l: ACCOUNT_ST[x[0]][0], c: ACCOUNT_ST[x[0]][1], sub: x[1], on: x[0] === v}),
      it => write({quoi: "compte", id, champs: {statut: it.v}}, {message: `Account status: ${it.l}.`, annuler: v ? {quoi: "compte", id, champs: {statut: v}} : null}));
  },
  "compte-masque"(b) {
    const id = b.dataset.id, v = b.dataset.v;
    write({quoi: "compte", id, champs: {masque: v}}, {message: v === "oui" ? "Account hidden: it leaves the lists, the numbers and the alerts." : "Account shown again.",
      annuler: {quoi: "compte", id, champs: {masque: v === "oui" ? "non" : "oui"}}});
  },
  "compte-commentaires"(b) {
    const id = b.dataset.id, v = b.dataset.v;
    write({quoi: "compte", id, champs: {commentaires: v}}, {message: v === "non" ? "Comments off for this account: no reading, no drafted reply (existing drafts stay in Routines)." : "Comments back on for this account.",
      annuler: {quoi: "compte", id, champs: {commentaires: v === "non" ? "oui" : "non"}}});
  },
  "projet-commentaires"(b) {
    const id = b.dataset.id, v = b.dataset.v;
    write({quoi: "projet", id, champs: {commentaires: v}}, {message: v === "non" ? "Comments off for every account of this project: no reading, no drafted reply (existing drafts stay in Routines)." : "Comments back on for this project.",
      annuler: {quoi: "projet", id, champs: {commentaires: v === "non" ? "oui" : "non"}}});
  },
  "projet-masque"(b) {
    const id = b.dataset.id, v = b.dataset.v;
    write({quoi: "projet", id, champs: {masque: v}}, {message: v === "oui" ? "Project hidden everywhere in the board (accounts, emails, content, posts, numbers). Settings shows it again." : "Project shown again everywhere.",
      annuler: {quoi: "projet", id, champs: {masque: v === "oui" ? "non" : "oui"}}});
  },
  "compte-projet"(b) {
    const v = b.dataset.v;
    menu(b, "Current project", [{v: "", l: "No project", on: !v}, null, ...Object.entries(PJ).map(([i, p]) => ({v: i, l: p.nom, on: i === v}))], it => {
      b.dataset.v = it.v; b.querySelector(".val").textContent = it.v ? PJ[it.v]?.nom || it.v : "No project" });
  },
  "compte-statut-form"(b) {
    menu(b, "Account status", ACCOUNT_ORDER.map(x => x && {v: x[0], l: ACCOUNT_ST[x[0]][0], c: ACCOUNT_ST[x[0]][1], sub: x[1], on: x[0] === b.dataset.v}), it => {
      b.dataset.v = it.v; b.className = `pill ${ACCOUNT_ST[it.v][1]} ed`; b.firstChild.textContent = it.l });
  },
  "contenu-statut"(b) {
    const [project, ...r] = b.dataset.c.split(":"), content_item = r.join(":"), v = b.dataset.v, auto = b.dataset.auto, manuel = !!b.dataset.manuel;
    const items = [{v: "auto", l: `Automatic: ${(CONTENT_ST[auto] || [cap(auto)])[0]}`, sub: "Follows the files and the posts", c: (CONTENT_ST[auto] || [, "idle"])[1], on: !manuel}, null,
      ...CONTENT_ORDER.map(([s, sub]) => ({v: s, l: CONTENT_ST[s][0], c: CONTENT_ST[s][1], sub, on: manuel && s === v}))];
    menu(b, "Content status", items, it => write({quoi: "contenu", projet:project, contenu:content_item, champs: {statut: it.v}},
      {message: it.v === "auto" ? "Status is automatic again." : `Content status: ${it.l}.`, annuler: {quoi: "contenu", projet:project, contenu:content_item, champs: {statut: manuel ? v : "auto"}}}));
  },
  "pub-etat"(b) {
    const p = JSON.parse(b.dataset.p), v = b.dataset.v, reg = b.dataset.reg || v;
    menu(b, "Post state", POST_ORDER.map(([s, sub]) => ({v: s, l: stateLabel(s), c: POST_STATE[s], sub, on: s === v})),
      it => write({quoi: "publication", ...p, champs: {etat: it.v}}, {message: `Post state: ${it.l.toLowerCase()}.`, annuler: reg ? {quoi: "publication", ...p, champs: {etat: reg}} : null}));
  },
};
let ALS = [], IGNORED_OPEN = false;
function alertCard(a, extra, ignoredOne) {
  const k = ALS.push({a, ignoree:ignoredOne}) - 1;
  return `<div class="alerte ${ignoredOne ? "ignoree" : a.niveau}"><span class="ic" aria-hidden="true">${ignoredOne ? IC.oui : a.niveau === "info" ? IC.info : IC.alerte}</span><b>${esc(a.titre)} ${whatToDo(a.regle)}</b>`
    + `<button type="button" class="btn ${ignoredOne ? "" : "ghost"} petit ign" data-ed="alerte" data-k="${k}" title="${ignoredOne ? "Put this alert back in the list" : "Remove this alert: it comes back if a new case appears"}">${ignoredOne ? "Restore" : "Ignore"}</button>`
    + (String(a.detail || "").length > 140 ? `<details class="det det-pli"><summary>${esc(a.detail.slice(0, 110).replace(/[;,.]?\s+\S*$/, ""))}…</summary>${esc(a.detail)}</details>` : `<span class="det">${esc(a.detail)}</span>`) + `${extra(a, ignoredOne)}</div>`;
}
function alertList(activeItems, ignored, extra = () => "", empty = "") {
  ALS = [];
  const n = ignored.length;
  if (!n) IGNORED_OPEN = false;
  return (activeItems.length ? `<div class="alertes">${activeItems.map(a => alertCard(a, extra, false)).join("")}</div>` : empty)
    + (n ? `<details class="ignorees"${IGNORED_OPEN ? " open" : ""}><summary>${plur(n, "ignored alert")}</summary><div class="alertes">${ignored.map(a => alertCard(a, extra, true)).join("")}</div></details>` : "");
}
function keepIgnored() { document.querySelectorAll("details.ignorees").forEach(x => x.ontoggle = () => { IGNORED_OPEN = x.open }) }
EDIT.alerte = b => {
  const {a, ignoree:ignoredOne} = ALS[+b.dataset.k] || {}; if (!a) return;
  const body = {quoi: "alerte", regle: a.regle, faits: a.faits};
  b.disabled = true; b.blur();
  write(ignoredOne ? {...body, retablir: true} : body, ignoredOne ? {message: "Alert put back in the list."}
    : {message: "Alert ignored: it will come back if a new case appears.", annuler: {...body, retablir: true}})
    .then(ok => { if (!ok) b.disabled = false; keepIgnored() });
};
document.addEventListener("click", e => {
  const b = e.target.closest("[data-ed]"); if (!b || !EDIT[b.dataset.ed]) return;
  e.preventDefault(); e.stopPropagation();
  if ($("#menu")?._anc === b) return closeMenu(true);
  EDIT[b.dataset.ed](b);
}, true);
let menuWidth = innerWidth; addEventListener("resize", () => { if (innerWidth !== menuWidth) { menuWidth = innerWidth; closeMenu() } });

 const evol = (n, prec) => prec >= 100 ? (n >= prec ? `<span class="up" title="${nf(n)} against ${nf(prec)} in the period before">${IC.haut} ${nf(Math.round(100 * (n - prec) / prec))} %</span>` : `<span class="down" title="${nf(n)} against ${nf(prec)} in the period before">${IC.bas} ${nf(Math.round(100 * (prec - n) / prec))} %</span>`) : `<span class="muted" title="Not enough data for the period before">new</span>`;
const PER = P => P === 28 ? "28 d" : "7 d";
const accountChips = (ids, names_list, max = 4, rest_part = "") => ids.length ? `<div class="cs">${ids.slice(0, max).map(i => accountChip(i, names_list)).join("")}${ids.length > max ? (rest_part ? `<a class="plat" href="${rest_part}">+ ${nf(ids.length - max)}</a>` : `<span class="muted">+ ${nf(ids.length - max)}</span>`) : ""}</div>` : "";
function taskCard(ton, ic, n, title_text, body, href, action) {
  return `<article class="tache ${ton}"><span class="t-ic" aria-hidden="true">${ic}</span><h3>${n != null ? `<b>${nf(n)}</b> ` : ""}${title_text}</h3><div class="t-c">${body}</div>${href ? `<a class="btn petit t-a" href="${href}">${action}</a>` : ""}</article>`;
}
 function changes(po, names_list) {
  const per = PER(po.periode), name_value = i => esc(names_list[i] || i), pc = c => c.gain_prec ? nf(Math.round(100 * Math.abs(c.gain - c.gain_prec) / c.gain_prec)) + " %" : "";
  const out = po.constats.map(c => {
    if (c.genre === "decolle" || c.genre === "cale") { const up = c.genre === "decolle"; return `<a class="chg ${up ? "up" : "down"}" href="#/account/${encodeURIComponent(c.compte)}" title="${name_value(c.compte)} is ${up ? "taking off" : "slowing down"}: +${compact(c.gain)} views in ${per}, against +${compact(c.gain_prec)} the ${per} before"><i aria-hidden="true">${up ? IC.haut : IC.bas}</i>${iconFor(PLATFORM_OF(c.compte, po))}<b>${name_value(c.compte)}</b> <span>${up ? "+" : "−"}${pc(c)} views</span></a>` }
    if (c.genre === "cale_autres") return `<a class="chg down" href="#/accounts?sort=views-gained" title="${esc(c.comptes.map(i => names_list[i] || i).join(", "))}"><i aria-hidden="true">${IC.bas}</i><b>${plur(c.comptes.length, "other account")}</b> gained less than half</a>`;
    if (c.genre === "top_post") return `<button type="button" class="chg star" data-ct="${esc(c.projet + ":" + c.contenu)}" title="${esc(c.titre)} brought ${nf(c.part)} % of the views gained (+${compact(c.gain)} on ${name_value(c.compte_id)})"><i aria-hidden="true">${IC.etoile}</i><b>${esc(shortTitle(c.titre))}</b> <span>${nf(c.part)} % of views</span></button>`;
    return "" }).join("");
  return out ? `<div class="chgs" role="group" aria-label="What changed, against the ${per} before">${out}</div>` : "";
}
const PLATFORM_OF = (id, po) => po.plateformes?.[id] || ({tt: "tiktok", yt: "youtube", ig: "instagram", fb: "facebook"})[String(id).slice(0, 2)] || "";
const MEASURES = [["gain", "Views gained per day"], ["nombre", "Posts per week"], ["vues", "Views by week of posting"]];
async function overviewView(r) {
  const P = (r.q.periode || [store.get("periode", "7")])[0] === "28" ? "28" : "7", measure = (r.q.mesure || ["gain"])[0];
  const d = await api("resume", {par: r.q.par || ["projet"], mesure:measure, periode: [P]});
  const k = d.kpis, po = d.pouls, names_list = {...d.noms_comptes, ...po.noms_comptes}, per = PER(po.periode);
  PJ = Object.fromEntries(d.projets.map(p => [p.id, p]));
  LU = d.genere; NAV.comptes = d.kpis.comptes; updateNav(d); nav("");
  const sec = d.a_sec, tasks = [];
  if (sec.length) tasks.push(taskCard("warn", ICN.calendrier, sec.length, (sec.length === 1 ? "account" : "accounts") + " with no post after tomorrow", accountChips(sec, names_list, 4, "#/accounts?sort=prog"), "#/calendar", "Open calendar"));
  if (d.kpis.prets) tasks.push(taskCard("acc", ICN.contenus, d.kpis.prets, "ready to post", `<div class="t-v">${d.prets.slice(0, 6).map(c => `<button type="button" data-ct="${esc(keyOf(c))}" title="${esc(c.titre)}" aria-label="${esc(shortTitle(c.titre))}">${vig(c)}</button>`).join("")}</div>`, "#/content?status=ready&platform=_aucun", "See all"));
  const chips = (a, ignoredOne) => accountChips(a.comptes, names_list, 3, a.comptes.length > 1 && !ignoredOne ? address("comptes", {alerte: [a.regle]}) : "");
  const al = alertList(d.alertes, d.alertes_ignorees, chips);
  // accounts
  const top = po.comptes, prog = top.some(c => c.pouls.fin_prog), mx = Math.max(1, ...top.map(c => c.pouls.gain));
  const cRows = top.map(c => { const x = c.pouls; return `<a class="rang" href="#/account/${encodeURIComponent(c.id)}">${iconFor(c.plateforme)}<span class="r-n"><b>${esc(c.identifiant || c.id)}</b><span class="gbar"><i style="width:${(x.gain / mx * 100).toFixed(1)}%;--c:${projectColor(c.projet)}"></i></span></span>
    <span class="r-g" title="Views gained in ${per}"><b>+${compact(x.gain)}</b><small>${evol(x.gain, x.gain_prec)}</small></span><span class="r-a" title="Followers gained in ${per} (${nf(c.abonnes)} in total)">${x.abonnes ? `<b class="${x.abonnes >= 0 ? "up" : "down"}">${sign(x.abonnes)}</b>` : `<span class="muted">${x.abonnes == null ? "–" : "0"}</span>`}<small class="muted">followers</small></span>
    <span class="r-p" title="${plur(x.posts, "post")} in ${per}${x.fin_prog ? `, ${nf(x.nb_prog)} scheduled until ${shortDate(x.fin_prog)}` : ", nothing scheduled"}"><b>${nf(x.posts)}</b><small class="muted">${x.posts === 1 ? "post" : "posts"}</small></span>
    ${prog ? `<span class="r-f ${x.fin_prog ? "" : "vieux"}">${x.fin_prog ? `<b>${nf(x.nb_prog)}</b><small class="muted">until ${shortDate(x.fin_prog)}</small>` : `<b>none</b><small>scheduled</small>`}</span>` : ""}</a>` }).join("");
  const toutes = po.nb_comptes, tp = po.constats.find(c => c.genre === "top_post");
  const shownItems = po.top.map((t, i) => `<button type="button" class="aff" data-ct="${esc(keyOf(t))}" title="${esc(t.titre)}, ${esc(names_list[t.compte_id] || t.compte_id)}, posted ${shortDate(t.date_pub)}, ${nf(t.vues)} views in total${i === 0 && tp ? `, ${nf(tp.part)} % of the views gained` : ""}">${vig(t, "aff-i")}<span class="aff-n">+${compact(t.gain)}</span><span class="aff-t">${esc(shortTitle(t.titre))}</span><span class="aff-m">${iconFor(t.plateforme)}<span>${esc(names_list[t.compte_id] || t.compte_id)}</span></span><span class="aff-s">${t.partages && t.vues ? `${(100 * t.partages / t.vues).toFixed(1)} % shared` : "&nbsp;"}</span></button>`).join("");
  const myL = (MEASURES.find(x => x[0] === measure) || MEASURES[0])[1];
  const tile = ([h, v, l, x, ton]) => `<a class="tuile ${ton || ""}" href="${h}" title="${esc(x || "")}"><b>${v}</b><span>${l}</span></a>`;
  if (!k.comptes && !k.mises_en_ligne && !k.en_preparation && !k.prets && !d.alertes.length && !po.gain && !po.posts) {
    $("#vue").innerHTML = `<div class="page accueil day-one"><h1>Home</h1><section class="card day-one-card"><h2>Start with one account</h2>
      <p class="muted">No account or content is recorded yet. Add a first account from a terminal; once a reading or a post is written, its numbers appear here.</p>
      <pre class="day-one-cmd"><code>python3 board/ledger.py new-account --platform youtube --handle @example --project demo</code></pre>
      <div class="guide-actions"><a class="btn" href="#/guides">Open the guides</a><a class="btn ghost" href="#/accounts">Accounts</a></div></section></div>`;
    return;
  }
  $("#vue").innerHTML = `<div class="page accueil"><h1 class="sr">Home</h1>
    <section class="afaire"><div class="head"><h2>Needs you</h2></div>${tasks.length ? `<div class="card taches">${tasks.join("")}</div>` : d.alertes.length ? "" : `<div class="ok-vide">Nothing needs you.</div>`}${al}</section>
    <section class="hero card"><div class="hero-g">
      <div class="seg" id="periode" role="group" aria-label="Period">${[["7", "7 days"], ["28", "28 days"]].map(([v, l]) => `<button type="button" class="${P === v ? "on" : ""}" data-v="${v}" aria-pressed="${P === v}">${l}</button>`).join("")}</div>
      <a class="hero-v" href="#/posts?sort=views-gained" title="Views gained in ${per}, read ${po.dernier_releve ? shortDate(po.dernier_releve) : "–"}">+${compact(po.gain)}</a><div class="hero-l">views gained ${evol(po.gain, po.gain_prec)}</div>
      <div class="tuiles">${[["#/accounts?sort=followers-gained", sign(po.abonnes) || "0", "followers", `${nf(k.abonnes)} in total on ${plur(k.comptes_actifs, "active account")}${k.masques ? ` (+ ${nf(k.masques)} hidden)` : ""}`],
        ["#/posts", nf(po.posts), "posts", `${nf(po.posts_prec)} the ${per} before, ${nf(k.mises_en_ligne)} in total`],
        ["#/calendar", nf(k.programmees), "scheduled", po.fin_prog ? `First account to run out: ${shortDate(po.fin_prog)}` : "Nothing scheduled"],
        ["#/content?status=in-progress", nf(k.en_preparation), "in progress", "Videos and carousels being made"]].map(tile).join("")}</div>
      <div class="hero-b">All time: <b>${compact(k.vues)}</b> views, <b>${compact(k.abonnes)}</b> followers, <b>${dollars(k.cout)}</b> spent on generation</div>
    </div><div class="hero-c"><div class="hero-h"><h2>${myL}</h2><div class="hero-m"><button type="button" class="btn petit ghost" id="mesure" aria-haspopup="menu" title="Choose what the chart shows (now: ${myL.toLowerCase()})">Change chart${CHEV}</button><button type="button" class="btn petit ghost" id="par" aria-haspopup="menu" title="Choose the colors of the chart">${po.par === "projet" ? "By project" : "By platform"}${CHEV}</button></div></div><div id="graph" class="graph-n"></div></div></section>
    ${changes(po, names_list)}
    <section><div class="head"><h2>Next 7 days</h2><a href="#/calendar">Calendar</a></div>${nextWeek(d.prochains, names_list)}</section>
    <section><div class="head"><h2>Top posts</h2><a href="#/posts?sort=views-gained">All posts</a></div>${po.top.length ? `<div class="affs affs-6">${shownItems}</div>` : `<div class="card vide">No views gained yet in this period.</div>`}</section>
    <section><div class="head"><h2>Accounts</h2>${toutes > top.length ? `<a href="#/accounts?sort=views-gained">All ${nf(toutes)} accounts</a>` : `<a href="#/accounts">All accounts</a>`}</div>${top.length ? `<div class="card rangs ${prog ? "" : "sans-prog"}">${cRows}</div>` : `<div class="card vide">No account gained views or posted in the last ${per}.</div>`}</section>
    </div>`;
  (measure === "gain" ? dayChart : weekChart)(d, r); keepIgnored();
  $("#periode").querySelectorAll("button").forEach(b => b.onclick = () => { store.set("periode", b.dataset.v); goTo("", {...r.q, periode: [b.dataset.v]}) });
  $("#par").onclick = e => menu(e.currentTarget, "Colors", [["projet", "By project"], ["plateforme", "By platform"]].map(([v, l]) => ({v, l, on: po.par === v})), it => goTo("", {...r.q, par: [it.v]}));
  $("#mesure").onclick = e => menu(e.currentTarget, "Chart", MEASURES.map(([v, l]) => ({v, l, on: measure === v})), it => goTo("", {...r.q, mesure: [it.v]}));
  wireContent();
}
function updateNav(d) {
  NAV.alertes = d.alertes.filter(a => a.niveau !== "info").length; NAV.projets = d.projets; NAV.a_sec = d.a_sec.length;
}
const wireContent = (el = $("#vue")) => el.querySelectorAll("[data-ct]").forEach(b => b.onclick = e => { e.preventDefault(); open_it(b.dataset.ct) });
 function nextWeek(l, names_list, pj = []) {
  const auj = localDay(Date.now()), jrs = [];
  for (let i = 0; i < 7; i++) { const x = new Date(auj + "T12:00:00"); x.setDate(x.getDate() + i); jrs.push(localDay(x)) }
  if (!jrs.some(j => l[j]?.items?.length)) return `<div class="card sem-rien">Nothing scheduled from ${shortDate(jrs[0])} to ${shortDate(jrs[6])}.</div>`;
  return `<div class="sem card">${jrs.map((j, i) => { const {n = 0, items: ps = []} = l[j] || {};
    return `<div class="sem-j ${ps.length ? "" : "vide-j"}"><div class="sem-d"><b>${i === 0 ? "Today" : i === 1 ? "Tomorrow" : dayName(j)}</b> <span>${shortDate(j)}</span></div>${ps.length ? `<div class="sem-p">${ps.map(p => `<button type="button" class="pv" data-ct="${esc(keyOf(p))}" title="${esc(shortTitle(p.titre))}, ${esc(names_list[p.compte_id] || p.compte_id)} (${esc(platformLabel(p.plateforme))})${p.heure ? ", " + esc(p.heure) : ""}">${vig(p)}${iconFor(p.plateforme)}<span class="pv-h">${esc(p.heure || "")}</span></button>`).join("")}${n > ps.length ? `<a class="pv-plus" href="${address("calendrier", {debut: [j], jours: ["7"], projet: pj})}">+ ${nf(n - ps.length)}</a>` : ""}</div>` : `<div class="sem-v">Empty</div>`}</div>` }).join("")}</div>`;
}
const PLATFORM_COLORS = {tiktok: "var(--chart-tiktok)", youtube: "var(--chart-youtube)", instagram: "var(--chart-instagram)", facebook: "var(--chart-facebook)", x: "var(--chart-x)"};
const CHART_FALLBACK = "var(--chart-other)";
function frame(el, max, H, above = 0) {
  const W = Math.max(280, el.clientWidth), g = 38;
  const T = max <= 4 ? [0, max] : [0, .5, 1].map(f => Math.round(max * f));
  return {W, g, s: T.map(t => { const y = above + H - (t / max) * H; return `<line class="grille" x1="${g}" x2="${W}" y1="${y}" y2="${y}"/><text class="axe" x="${g - 6}" y="${y + 4}" text-anchor="end">${compact(t)}</text>` }).join("")};
}
const caption = (key_list, coul, name_value, help = "", lLink = "") => `<div class="legende">${key_list.map(c => `<span><i class="dot" style="--c:${esc(coul(c))}"></i>${esc(name_value(c))}</span>`).join("")}${lLink}${help ? `<details class="intro"><summary title="${esc(help)}" aria-label="About this chart">${IC.info}</summary><div>${esc(help)}</div></details>` : ""}</div>`;
function dayChart(d, r) {
  const po = d.pouls, el = $("#graph");
  if (!po.jours.length) { el.innerHTML = `<div class="vide">Views gained need two readings of a post. They appear after the next automatic reading.</div>`; return }
  const end_value = localDay(Date.now()), jrs = [];
  for (let i = 27; i >= 0; i--) { const x = new Date(end_value + "T12:00:00"); x.setDate(x.getDate() - i); jrs.push(localDay(x)) }
  const group_by = Object.fromEntries(po.jours.map(j => [j.jour, j.valeurs])), key_list = [...new Set(po.jours.flatMap(j => Object.keys(j.valeurs)))];
  const coul = c => po.par === "projet" ? (PJ[c]?.couleur || CHART_FALLBACK) : (PLATFORM_COLORS[c] || CHART_FALLBACK), name_value = c => po.par === "projet" ? (PJ[c]?.nom || c) : platformLabel(c);
  const tot = jrs.map(j => key_list.reduce((a, c) => a + ((group_by[j] || {})[c] || 0), 0)), max = Math.max(1, ...tot), H = 170;
  const {W, g, s: background} = frame(el, max, H, 8), step_size = (W - g) / jrs.length, bw = Math.max(4, Math.min(26, step_size - 4));
  let s = `<svg viewBox="0 0 ${W} ${H + 32}" role="img" aria-label="Views gained per day, last 28 days">${background}`;
  jrs.forEach((j, i) => { let y = H + 8; const x = g + i * step_size + (step_size - bw) / 2, inside = i >= jrs.length - po.periode;
    const det = key_list.filter(c => (group_by[j] || {})[c]).map(c => `${name_value(c)}: +${nf(group_by[j][c])}`).join("\n");
    s += `<g class="jb" opacity="${inside ? 1 : .38}"><title>${formatDate(j)}: +${nf(tot[i])} views\n${esc(det)}</title><rect x="${g + i * step_size}" y="8" width="${step_size}" height="${H}" fill="transparent"/>`;
    key_list.forEach(c => { const v = (group_by[j] || {})[c] || 0; if (!v) return; const h = (v / max) * H; y -= h; s += `<rect class="b" x="${x}" y="${y}" width="${bw}" height="${Math.max(h - 2, 1)}" rx="3" style="fill:${esc(coul(c))}"/>` });
    s += "</g>"; if (i % 7 === 6 || i === 0) s += `<text class="axe" x="${x + bw / 2}" y="${H + 26}" text-anchor="${i === 0 ? "start" : i === jrs.length - 1 ? "end" : "middle"}">${shortDate(j)}</text>` });
  el.innerHTML = s + `</svg>` + caption(key_list, coul, name_value, `Views each post gained since its previous reading. Faded bars: before the selected ${PER(po.periode)}.`);
}
function week(d) { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() - (x.getDay() + 6) % 7); return localDay(x) }
function weekChart(d, r) {
  const el = $("#graph");
  if (!d.semaines.length) { el.innerHTML = `<div class="vide">No posts recorded.</div>`; return }
  const fin0 = new Date(week(localDay(Date.now())) + "T12:00:00"); fin0.setDate(fin0.getDate() - 7 * 11);
  const toutes = (r.q.semaines || [])[0] === "toutes";
  const startAt = toutes ? d.semaines[0].semaine : [d.semaines[0].semaine, localDay(fin0)].sort().pop(), end_value = [week(localDay(Date.now())), d.semaines[d.semaines.length - 1].semaine].sort().pop();
  const sem = []; for (let x = new Date(startAt + "T12:00:00"); localDay(x) <= end_value; x.setDate(x.getDate() + 7)) sem.push(localDay(x));
  const group_by = Object.fromEntries(d.semaines.map(s => [s.semaine, s.valeurs]));
  const key_list = [...new Set(d.semaines.flatMap(s => Object.keys(s.valeurs)))];
  const coul = c => d.par === "projet" ? (PJ[c]?.couleur || CHART_FALLBACK) : (PLATFORM_COLORS[c] || CHART_FALLBACK), name_value = c => d.par === "projet" ? (PJ[c]?.nom || c) : platformLabel(c);
  const tot = sem.map(s => key_list.reduce((a, c) => a + ((group_by[s] || {})[c] || 0), 0)), max = Math.max(1, ...tot), H = 160, D = 18;
  const {W, g, s: background} = frame(el, max, H, D), step_size = (W - g) / sem.length, bw = Math.max(6, Math.min(46, step_size - 10)), views = (r.q.mesure || [])[0] === "vues";
  let s = `<svg viewBox="0 0 ${W} ${H + D + 24}" role="img" aria-label="${views ? "Views by week of posting" : "Posts per week"}">${background}`;
  const tagStep = Math.ceil(sem.length / Math.max(1, Math.floor((W - g) / 56)));
  sem.forEach((w, i) => { let y = H + D; const x = g + i * step_size + (step_size - bw) / 2;
    key_list.forEach(c => { const v = (group_by[w] || {})[c] || 0; if (!v) return; const h = (v / max) * H; y -= h; s += `<rect class="b" x="${x}" y="${y}" width="${bw}" height="${Math.max(h - 2, 1)}" rx="4" style="fill:${esc(coul(c))}"><title>${esc(name_value(c))}, week of ${formatDate(w)}: ${nf(v)} ${views ? "views" : v === 1 ? "post" : "posts"}</title></rect>` });
    if (tot[i] && bw > 14) s += `<text class="axe" x="${x + bw / 2}" y="${y - 6}" text-anchor="middle" style="fill:var(--fg);font-weight:600">${compact(tot[i])}</text>`;
    if (i % tagStep === 0) s += `<text class="axe" x="${x + bw / 2}" y="${H + D + 18}" text-anchor="middle">${shortDate(w)}</text>` });
  el.innerHTML = s + "</svg>" + caption(key_list, coul, name_value, views ? "Views at the latest update, grouped by the week of posting." : "One post = one piece of content on one account.", `<a href="${address("", {...r.q, semaines: toutes ? [] : ["toutes"]})}">${toutes ? "Last 12 weeks" : "All weeks"}</a>`);
}

 const ADDITION = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return localDay(x) };
async function calendarView(r) {
  const q = r.q, narrow = matchMedia("(max-width: 820px)").matches, nJ = narrow ? ((q.jours || [])[0] === "1" ? 1 : 7) : +(q.jours || ["14"])[0] === 7 ? 7 : 14, auj = localDay(Date.now());
  const defaultStart = ADDITION(auj, narrow ? 0 : nJ === 7 ? -1 : -3), startAt = isDate((q.debut || [])[0]) ? q.debut[0] : defaultStart;
  const d = await api("calendrier", {...q, debut: [startAt], jours: [nJ], limit: narrow ? 20 : 60, agenda: narrow ? (nJ === 1 ? 1000 : 25) : [], offset: pageOffset(q), _tout: []});
  if (q.projet) await ensureProjects();
  PJ = d.projets; nav("calendrier");
  const O = outils({vue: "calendrier", q, d, place: "Search an account…", projets: projectFor(r) ? false : undefined});
  const va = nq => address("calendrier", {...q, offset: [], ...nq}), end_value = ADDITION(startAt, nJ - 1);
  const step_size = `<div class="cal-nav">${narrow && nJ === 1 ? `<a class="btn" href="${va({debut: [], jours: []})}">All week</a>` : ""}<a class="btn ib" href="${va({debut: [ADDITION(startAt, -nJ)]})}" title="Earlier" aria-label="Earlier">${IC.gauche}</a><a class="btn ${startAt === defaultStart ? "on" : ""}" href="${va({debut: []})}">Today</a><a class="btn ib" href="${va({debut: [ADDITION(startAt, nJ)]})}" title="Later" aria-label="Later">${IC.droite}</a><span class="cal-per">${shortDate(startAt)} – ${shortDate(end_value)}</span>${narrow ? "" : `<div class="seg" role="group" aria-label="Days shown">${[["7", "Week"], ["14", "2 weeks"]].map(([v, l]) => `<a class="${nJ === +v ? "on" : ""}" href="${va({jours: [v], debut: []})}">${l}</a>`).join("")}</div>`}</div>`;
  const post = (p, cl = "") => `<button type="button" class="cp ${p.etat === "programmée" ? "prog" : p.etat === "privée" ? "priv" : ""} ${cl}" data-ct="${esc(keyOf(p))}" title="${esc(shortTitle(p.titre))}\n${esc(stateLabel(p.etat))}${p.heure ? ", " + esc(p.heure) : ""}${p.vues != null ? `, ${nf(p.vues)} views` : ""}" aria-label="${esc(shortTitle(p.titre))}, ${esc(stateLabel(p.etat))}, ${shortDate(p.date)} ${esc(p.heure)}">${vig(p)}<span class="cp-l">${p.etat === "programmée" ? esc(p.heure || "–") : p.vues != null ? compact(p.vues) : "–"}</span></button>`;
  const rest_part = c => c.fin_prog ? `<span class="cal-s ${c.a_sec ? "vieux" : ""}" title="${plur(c.nb_prog, "post")} scheduled, the last one on ${shortDate(c.fin_prog)}">${nf(c.nb_prog)} until ${shortDate(c.fin_prog)}</span>` : `<span class="cal-s ${c.a_sec ? "vieux" : ""}">nothing scheduled</span>`;
  const captionC = `<div class="cal-leg"><span><i class="lg"></i>posted, with its views</span><span><i class="lg prog"></i>scheduled, with its time</span><span><i class="lg trou"></i>empty day in the next 7</span></div>`;
  const fin7 = ADDITION(auj, 7);
  let body;
  if (!d.total) body = `<div class="card vide">No account posts here.${q.q || q.projet ? ` <a href="#/calendar">Show all accounts</a>` : ` <a href="#/accounts">Open the accounts</a>`}</div>`;
  else if (narrow) {
    const nothing = !d.jours.some(j => d.agenda[j]?.n);
    const daysWith = d.jours.filter(j => d.agenda[j]?.n), emptyDays = d.jours.filter(j => !d.agenda[j]?.n);
    body = `<div class="agenda">${nothing ? `<div class="ag-v">Nothing posted or scheduled from ${shortDate(startAt)} to ${shortDate(end_value)}.</div>` : daysWith.map(j => { const ag = d.agenda[j] || {n: 0, items: []}, ps = ag.items;
      return `<section class="ag-j"><h2 class="${j === auj ? "auj" : ""}">${j === auj ? "Today" : j === ADDITION(auj, 1) ? "Tomorrow" : dayName(j)} <span>${shortDate(j)}</span><span class="n">${ag.n || ""}</span></h2>${ps.map(p => `<button type="button" class="ag-p" data-ct="${esc(keyOf(p))}">${vig(p)}<span class="ag-t"><b>${esc(shortTitle(p.titre))}</b><small>${iconFor(p.plateforme)}${esc(p.compte || "")}</small></span><span class="ag-h ${p.etat === "programmée" ? "prog" : ""}"><b>${p.etat === "programmée" ? esc(p.heure || "–") : p.vues != null ? compact(p.vues) : "–"}</b><small>${p.etat === "programmée" ? "scheduled" : p.vues != null ? "views" : stateLabel(p.etat).toLowerCase()}</small></span></button>`).join("") + (ag.n > ps.length ? `<a class="btn ag-plus" href="${va({debut: [j], jours: ["1"]})}">All ${nf(ag.n)} posts of ${shortDate(j)}</a>` : "")}</section>` }).join("") + (emptyDays.length ? `<div class="ag-v ag-empty-days">No post on ${emptyDays.map(j => shortDate(j)).join(", ")}.</div>` : "")}</div>
      <section id="liste-cal"><div class="head"><h2>Scheduled until</h2></div><div class="card rangs">${d.items.map(c => `<a class="rang rang-2" href="#/account/${encodeURIComponent(c.id)}">${iconFor(c.plateforme)}<span class="r-n"><b>${esc(c.identifiant || c.id)}</b></span>${rest_part(c)}</a>`).join("")}</div></section>`;
  } else body = `<div class="cal-w"><div class="cal ${nJ === 7 ? "cal-7" : ""}" style="--n:${nJ}" role="table" aria-label="Posts per account and per day">
    <div class="cal-r cal-h" role="row"><div class="cal-a" role="columnheader">${plur(d.total, "account")}${d.a_sec && !q.projet ? `<span class="cal-s vieux">${nf(d.a_sec)} with no post after tomorrow</span>` : ""}</div>${d.jours.map(j => `<div class="cal-d ${j === auj ? "auj" : ""} ${j < auj ? "passe" : ""}" role="columnheader"><b>${dayName(j)}</b><span>${shortDate(j)}</span></div>`).join("")}</div>
    ${d.items.map(c => { const activeOne = c.a_sec || c.fin_prog || Object.keys(c.jours).length;
      return `<div class="cal-r" role="row"><a class="cal-a" role="rowheader" href="#/account/${encodeURIComponent(c.id)}" style="--c:${projectColor(c.projet)}">${iconFor(c.plateforme)}<span><b>${esc(c.identifiant || c.id)}</b>${rest_part(c)}</span></a>${d.jours.map(j => { const ps = c.jours[j] || [], hole = !ps.length && j > auj && j < fin7 && activeOne;
        const MAX = nJ === 7 ? 4 : 2;
        return `<div class="cal-c ${j === auj ? "auj" : ""} ${j < auj ? "passe" : ""} ${hole ? "trou" : ""}" role="cell" ${hole ? `title="${esc(c.identifiant || c.id)}: nothing on ${shortDate(j)}"` : ""}>${ps.slice(0, MAX).map(p => post(p)).join("")}${ps.length > MAX ? `<button type="button" class="cp-plus" aria-haspopup="menu" data-reste="${esc(c.id)}|${j}" title="${esc(ps.slice(MAX).map(p => shortTitle(p.titre)).join("\n"))}" aria-label="${ps.length - MAX} more posts on ${shortDate(j)}">+${ps.length - MAX}</button>` : ""}</div>` }).join("")}</div>` }).join("")}
  </div></div>${captionC}`;
  const pile = d.prets.length ? `<section class="tas"><div class="head"><h2>Ready to post <span class="compte-n">${nf(d.nb_prets)}</span></h2><a href="${address("contenus", {statut: ["prête"], plateforme: [NONE_VALUE], projet: q.projet || []})}">All ready</a></div><div class="tas-l">${d.prets.map(c => `<button type="button" class="tas-c" data-ct="${esc(keyOf(c))}" title="${esc(c.titre)}">${vig(c)}<span>${esc(shortTitle(c.titre))}</span></button>`).join("")}</div></section>` : "";
  $("#vue").innerHTML = `<div class="page large">${headerRow(r, "calendrier", "Calendar", step_size)}${O.html}${body}${pager(d, q, "calendrier")}${pile}</div>`;
  O.brancher(); wireContent();
  document.querySelectorAll("[data-reste]").forEach(b => b.onclick = () => { const [i, j] = b.dataset.reste.split("|"), l = (d.items.find(c => c.id === i)?.jours[j] || []).slice(nJ === 7 ? 4 : 2);
    menu(b, shortDate(j), l.map(p => ({v: keyOf(p), l: shortTitle(p.titre), sub: p.etat === "programmée" ? p.heure || "scheduled" : p.vues != null ? compact(p.vues) : "", ic: iconFor(p.plateforme)})), it => open_it(it.v)) });
}

 const changeBadge = (c, short) => c.mail_a_changer ? `<span class="pill warn" title="Login email ${esc(c.mail)}: move it to an @${esc(MAIL_DOMAIN)} address">${short ? "Email to change" : "To change"}</span>` : "";
let MAIL_DOMAIN = "";
const accountTabs = (cur, n, m) => tabsList([["#/accounts", "Accounts", n, cur === "comptes"], ["#/emails", "Login emails", m, cur === "mails"]], "Accounts and login emails");
async function mailsView() {
  const d = await api("mails"); PJ = d.projets; MAIL_DOMAIN = d.domaine_cible; nav("mails");
  const with_items = d.groupes.filter(g => g.mail).length;
  const row = g => `<div class="mail-ligne" role="listitem"><div class="mail-adr">${g.mail ? `<code class="mail">${esc(g.mail)}</code><button type="button" class="ib petit" data-copier="${esc(g.mail)}" title="Copy this email" aria-label="Copy ${esc(g.mail)}">${stroke('<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 5.5a2 2 0 0 0-2-1h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 1 2"/>')}</button>` : '<span class="muted">Email not set</span>'}</div>
    <div class="mail-cpts">${g.comptes.map(c => `<span class="mail-cpt"><a class="plat" href="#/account/${encodeURIComponent(c.id)}" title="${esc(projectName(c.projet || NONE_VALUE))}">${iconFor(c.plateforme)}${esc(c.identifiant || c.id)}</a>${c.masque ? '<span class="pill idle" title="Out of the lists, the numbers and the alerts">Hidden</span>' : ""}${changeBadge(c)}</span>`).join("")}</div></div>`;
  $("#vue").innerHTML = `<div class="page dense"><div class="titre"><h1>Accounts</h1></div>${accountTabs("mails", NAV.comptes, with_items)}
    ${d.a_changer ? `<div class="bande warn"><b>${plur(d.a_changer, "account")}</b> to move to an @${esc(d.domaine_cible)} address: marked « To change ».</div>` : ""}
    <div class="mails card" role="list">${d.groupes.map(row).join("")}</div>
    <details class="pli-n"><summary>How to change an email</summary><p class="pied-n">Edit <code>contenu-secrets/comptes-mails.tsv</code> (outside git).</p></details></div>`;
  document.querySelectorAll("[data-copier]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copier); toast("Email copied.") } catch { toast("Copy failed: select the email by hand.", {erreur: true}) } });
}

/* ---------- accounts ---------- */
const ACCOUNT_ALERTS = {releve: "No update for 7 days", probleme: "Sanctioned or in trouble", doublon: "Duplicate content", rythme: "Posting too often", dormant: "No recent post", hors_registre: "Posts missing from the records", aucune: "No alert"};
 function pace(c) {
  const v = c.rythme || [], auj = localDay(Date.now()), p = v.slice(0, 7).reduce((a, b) => a + b, 0), f = v.slice(7).reduce((a, b) => a + b, 0);
  const t = `${plur(p, "post")} in the last 7 days, ${nf(f)} scheduled in the next 7`;
  return `<span class="ryt" role="img" aria-label="${t}" title="${t}">${v.map((n, i) => `<i class="${i > 6 ? "fut" : ""} ${n ? n > 1 ? "n2" : "n1" : "n0"} ${i === 6 ? "auj" : ""}" title="${shortDate(ADDITION(auj, i - 6))}: ${n}"></i>`).join("")}</span>`;
}
const staleReading = c => !c.dernier_releve || (Date.now() - new Date(c.dernier_releve + "T12:00:00")) / 864e5 > 7;
const accountExceptions = c => `${c.statut && c.statut !== "actif" ? accountStatus(c) + " " + whatToDo(c.statut) : ""}${c.sante && !HEALTHY_SET.test(c.sante) ? ` <span class="pill bad" title="Account check (TikTok Studio)">${esc(healthLabel(c.sante))}</span>` : ""}${staleReading(c) ? ` <span class="pill warn" title="Last update: ${agoText(c.dernier_releve)}">${c.dernier_releve ? "stale, " + agoText(c.dernier_releve) : "never updated"}</span>` : ""}${c.mail_a_changer ? " " + changeBadge(c, true) : ""}${c.masque ? ' <span class="pill idle" title="Out of the lists, the numbers and the alerts">Hidden</span>' : ""}${cutComments(c) ? ' <span class="pill idle" title="Comments are not read and no reply is drafted for this account">Comments off</span>' : ""}`;
function accountCell(c, withProject = true) {
  const info = [c.nom, c.pays, c.langue, platformLabel(c.plateforme), c.mail && `login: ${c.mail}`, c.dernier_releve && `updated ${agoText(c.dernier_releve)}`].filter(Boolean).join(", ");
  return `<div class="cel-cpt"><span class="cpt" title="${esc(info)}">${iconFor(c.plateforme)}<span class="nm"><b>${esc(c.identifiant || c.id)}</b><span>${withProject ? `<i class="dot" style="--c:${projectColor(c.projet)}"></i>${esc(PJ[c.projet]?.nom || c.projet || "No project")}` : esc(c.nom || platformLabel(c.plateforme))}</span></span></span>${c.statut === "actif" ? accountStatus(c, true) : ""}</div>`;
}
function accountTable(rows, o = {}) {
  const mx = Math.max(1, ...rows.map(c => c.gain7 || 0));
  const row = c => { const ex = accountExceptions(c); return `<tr data-go="#/account/${encodeURIComponent(c.id)}" tabindex="0" class="${c.masque ? "masque" : ""}"><td class="k-cpt">${accountCell(c, o.projet !== false)}${ex ? `<div class="k-ex">${ex}</div>` : ""}</td>
    <td class="r k-abo"><b>${nf(c.abonnes)}</b>${c.delta7 && c.delta7.valeur ? `<small class="${c.delta7.valeur >= 0 ? "up" : "down"}" title="Since ${shortDate(c.delta7.depuis)}">${sign(c.delta7.valeur)}</small>` : ""}</td>
    <td class="k-sp" title="Followers over time">${spark(c.spark, 88, 26)}</td>
    <td class="k-vg" title="${nf(c.gain7)} views gained in 7 days, ${nf(c.gain7_prec)} the 7 before, ${nf(c.vues_publications)} in total"><div class="vg-l"><b>${c.gain7 ? "+" + compact(c.gain7) : "0"}</b>${c.gain7 || c.gain7_prec ? `<small>${evol(c.gain7 || 0, c.gain7_prec || 0)}</small>` : ""}</div><span class="gbar"><i style="width:${((c.gain7 || 0) / mx * 100).toFixed(1)}%;--c:${projectColor(c.projet)}"></i></span></td>
    <td class="k-ry" data-l="Last and next 7 days">${pace(c)}</td>
    <td class="k-f ${c.fin_prog ? "" : c.a_sec ? "vieux" : "muted"}" data-l="Scheduled until" title="${c.derniere_pub ? `Last post ${agoText(c.derniere_pub)}` : "No post yet"}">${c.fin_prog ? shortDate(c.fin_prog) : "none"}</td>
    <td class="k-act">${hideButton(c)}</td></tr>` };
  let body, prec = null;
  if (o.groupes) body = rows.map(c => { const g = c._groupe, x = o.groupes[g] || {n: 0, abonnes: 0}; const h = g !== prec ? `<tr class="groupe"><td colspan="7">${esc(g)}, ${plur(x.n, "account")}, ${nf(x.abonnes)} followers${prec === null && o.offset ? " (continued)" : ""}</td></tr>` : ""; prec = g; return h + row(c) }).join("");
  else body = rows.map(row).join("");
  return `<div class="tab"><table class="cartes c-comptes"><thead><tr><th>Account</th><th class="r">Followers</th><th>Trend</th><th>Views gained, 7 d</th><th>Posts: last and next 7 days</th><th>Scheduled until</th><th><span class="sr">Hide</span></th></tr></thead><tbody>${body}</tbody></table></div>`;
}
async function accountsView(r) {
  const q = r.q;
  const d = await api("comptes", {...q, limit: 100, offset: pageOffset(q), _tout: []}), showM = (q.masques || [])[0] === "1";
  if (q.projet) await ensureProjects();
  PJ = d.projets; nav("comptes"); if (!Object.keys(q).length) NAV.comptes = d.total;
  const O = outils({vue: "comptes", q, d, projets: projectFor(r) ? false : undefined, place: "Search an account, an email…", groupes: [["alerte", "Alert", v => v === NONE_VALUE ? "No alert" : ACCOUNT_ALERTS[v] || v], ["statut", "Status", v => (ACCOUNT_ST[v] || [cap(v)])[0]], ["plateforme", "Platform", platformLabel], ["pays", "Country", v => v === NONE_VALUE ? "Not set" : v], ...(BOARD.accountFilters || [])],
    tri: {def: "abonnes", options: [["abonnes", "Most followers"], ["gain", "Most views gained (7 d)"], ["prog", "Schedule ends soonest"], ["delta", "Most followers gained (7 d)"], ["pub", "Most recent post"], ["releve", "Oldest update"], ["nom", "Name (A to Z)"]]},
    menus: [{cle: "groupe", l: "Group", ic: IC.groupe, options: [["", "No groups"], ["plateforme", "By platform"], ["projet", "By project"], ["pays", "By country"], ["statut", "By status"], ["mail", "By login email"], ...(BOARD.accountGroupOptions || [])]}],
    bascules: d.nb_masques || showM ? [{l: "Hidden accounts", n: d.nb_masques, on: showM, go: () => goTo("comptes", {...q, masques: showM ? [] : ["1"], offset: []})}] : []});
  $("#vue").innerHTML = `<div class="page dense">${headerRow(r, "comptes", "Accounts")}${projectFor(r) ? "" : accountTabs("comptes", d.total, null)}${O.html}
    ${d.total ? accountTable(d.items, {groupes: d.groupes, offset: d.offset}) : `<div class="card vide">No visible account matches.${d.nb_masques && !showM ? ` <button type="button" class="btn petit" id="voir-masques-vide">Search the ${plur(d.nb_masques, "hidden account")} too</button>` : ""}${q.q || q.plateforme || q.projet ? "" : " To add one: <code>python3 board/ledger.py new-account …</code>"}</div>`}
    ${pager(d, q, "comptes")}</div>`;
  O.brancher(); clickableRows();
  const vmv = $("#voir-masques-vide"); if (vmv) vmv.onclick = () => goTo("comptes", {...q, masques: ["1"], offset: []});
}

async function accountView(r) {
  let d; try { d = await api("compte", {id: r.id}) } catch (e) { if (e.message !== "not found") throw e; $("#vue").innerHTML = `<div class="page dense"><div class="fil"><a href="#/accounts">Accounts</a></div><div class="card vide">Account not found: ${esc(r.id)}</div></div>`; return }
  const c = d.compte; PJ = d.projets; nav("compte");
  const projectsP = (c.projets_publies || []).map(p => esc(PJ[p]?.nom || p)).join(", ");
  const info = [["Project", c.projet ? `<a href="#/project/${encodeURIComponent(c.projet)}">${esc(PJ[c.projet]?.nom || c.projet)}</a>` : ""], ["Login email", c.mail ? `<code class="mail">${esc(c.mail)}</code> ${changeBadge(c)}` : ""],
    ["Country, language", [c.pays && countryName(c.pays), c.langue && languageName(c.langue)].filter(Boolean).map(esc).join(", ")], ["Posted for", projectsP && projectsP !== esc(PJ[c.projet]?.nom || "") ? projectsP : ""], ["Monetization", esc(c.monetisation || "")], ["Note", esc(c.note || "")],
    ...(BOARD.accountRows || []).flatMap(f => f(c)), ["Created on", isDate(c.cree_le) ? formatDate(c.cree_le) : ""],
    ["Former names", esc((c.alias || "").split(";").filter(Boolean).join(", "))], ["Internal ID", `<code>${esc(c.id)}</code>`]].filter(([, v]) => v);
  const pts = c.serie || [], g7 = c.gain7 || 0, nProg = d.publications.filter(p => p.etat === "programmée").length;
  const everything = (r.q._tout || []).includes("posts") || d.publications.length <= 15, posts_list = everything ? d.publications : d.publications.slice(0, 12);
  const kpi = (v, l, x = "", t = "") => `<div class="kpi" ${t ? `title="${esc(t)}"` : ""}><div class="v">${v}</div><div class="l">${l}</div>${x ? `<div class="d">${x}</div>` : ""}</div>`;
  $("#vue").innerHTML = `<div class="page dense">
    <div class="fil"><a href="#/accounts">Accounts</a></div>
    <div class="titre"><div class="entete-compte">${iconFor(c.plateforme)}<div><h1>${esc(c.identifiant || c.id)}</h1><div class="sub">${esc(c.nom || "")} ${accountStatus(c)} ${whatToDo(c.statut)}${staleReading(c) ? `<span class="pill warn">Last update: ${agoText(c.dernier_releve)}</span>` : `<span class="muted">updated ${agoText(c.dernier_releve)}</span>`}</div></div></div><div class="actions">${accountCommentButton(c)}${hideButton(c, c.masque ? "<span>Show</span>" : "<span>Hide</span>")}<button type="button" class="btn" id="modifier-fiche">${PENCIL}<span>Edit</span></button>${link(c.url) ? `<a class="btn pri" href="${esc(link(c.url))}" target="_blank" rel="noopener">Open on ${esc(platformLabel(c.plateforme))} ${IC.ext}</a>` : ""}</div></div>
    ${c.masque ? `<div class="bande"><b>Hidden account:</b> out of the lists and the numbers, still in the risk alerts.</div>` : ""}
    ${d.alertes.length || d.alertes_ignorees.length ? `<section>${alertList(d.alertes, d.alertes_ignorees)}</section>` : ""}
    <div class="kpis kpis-4">
      ${kpi(nf(c.abonnes), "followers", c.delta7 && c.delta7.valeur ? `<span class="${c.delta7.valeur >= 0 ? "up" : "down"}">${sign(c.delta7.valeur)} since ${shortDate(c.delta7.depuis)}</span>` : "", c.abonnes_date ? `As of ${formatDate(c.abonnes_date)}` : "")}
      ${kpi(g7 ? "+" + compact(g7) : "0", "views gained in 7 d", `<span class="muted">${compact(c.vues_publications)} in total</span>`, `${nf(c.vues_publications)} views recorded on all its posts`)}
      ${kpi(nf(c.nb_vivantes), "live posts", `<span class="muted">${nf(c.posts7)} in 7 d${nProg ? `, ${nf(nProg)} scheduled` : ""}</span>${c.posts_hors_registre ? `<div class="down">${nf(c.posts_hors_registre)} missing from the records</div>` : ""}`, c.posts_plateforme != null ? `${nf(c.posts_plateforme)} on the platform as of ${shortDate(c.posts_plateforme_date)}` : "")}
      ${kpi(compact(c.likes), "account likes", c.sante ? `<span class="${HEALTHY_SET.test(c.sante) ? "up" : "down"}">Account check: ${esc(healthLabel(c.sante))}</span>` : "")}
    </div>
    <div class="deux">
      <section><div class="head"><h2>Followers</h2></div><div class="card graph">${curve(pts, "abonnes", "followers")}</div></section>
      <section class="infos"><div class="head"><h2>Details</h2></div><div class="card" id="fiche-compte"><dl>${info.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>${(BOARD.accountExtra || []).map(f => f(d)).join("")}
      </div></section>
    </div>
    <section><div class="head"><h2>Posts <span class="compte-n">${nf(d.publications.length)}</span></h2>${d.publications.length > 1 ? `<a href="${address("publications", {compte: [c.id]})}">Filter and sort</a>` : ""}</div>${postTable(posts_list, false)}${everything ? "" : `<div class="plus"><a class="btn" href="${address("compte", {...r.q, _tout: ["posts"]}, r.id)}">Show all ${nf(d.publications.length)} posts</a></div>`}</section>
    ${pts.length ? `<section><div class="head"><h2>Updates</h2></div><div class="tab"><table class="cartes c-releves"><thead><tr><th>Date</th><th class="r">Followers</th><th class="r">Likes</th><th class="r">28-day views</th><th class="r">Posts</th><th>Account check</th><th>Source</th></tr></thead><tbody>${pts.slice().reverse().map(p => `<tr><td class="k-date">${formatDate(p.date)}</td><td class="r k-n" data-l="Followers">${nf(p.abonnes)}</td><td class="r k-n" data-l="Likes">${nf(p.likes)}</td><td class="r k-n" data-l="28-day views">${nf(p.vues_28j)}</td><td class="r k-n" data-l="Posts">${nf(p.nb_posts)}</td><td class="k-chk" data-l="Account check">${esc(healthLabel(p.sante) || "–")}</td><td class="muted k-src" data-l="Source">${esc(srcLab(p.source))}</td></tr>`).join("")}</tbody></table></div></section>` : ""}
  </div>`;
  foldSections({"Updates": ["compte-releves", pts.length ? `${plur(pts.length, "update")}, latest ${shortDate(pts[pts.length - 1].date)}` : "", false]});
  clickableRows(); keepIgnored(); wireItems();
  $("#modifier-fiche").onclick = () => accountForm(c);
}
const FORM_FIELDS = [["nom", "Display name"], ["identifiant", "Handle (@)"], ["statut", "Status"], ["projet", "Current project"], ["pays", "Country", "two-letter code, e.g. FR"],
  ["langue", "Language", "e.g. fr"], ["monetisation", "Monetization", "e.g. Creator Rewards, none"], ["url", "Account link", "https://…"],  ["note", "Note"]];
const KEYBOARD = {identifiant: 'autocapitalize="off" spellcheck="false"', pays: 'autocapitalize="characters" spellcheck="false"', langue: 'autocapitalize="off" spellcheck="false"',
  url: 'inputmode="url" autocapitalize="off" spellcheck="false"'};
function accountForm(c) {
  const z = $("#fiche-compte"), b = $("#modifier-fiche"); b.disabled = true;
  z.innerHTML = `<form class="form" id="form-compte">${FORM_FIELDS.map(([k, l, ph]) => `<label><span>${l}</span>${
    k === "statut" ? `<button type="button" class="pill ${(ACCOUNT_ST[c.statut] || [, "idle"])[1]} ed" data-ed="compte-statut-form" data-v="${esc(c.statut || "")}" aria-haspopup="menu">${esc((ACCOUNT_ST[c.statut] || [c.statut || "–"])[0])}${CHEV}</button>`
    : k === "projet" ? `<button type="button" class="btn choix" data-ed="compte-projet" data-v="${esc(c.projet || "")}" aria-haspopup="menu"><span class="val">${esc(PJ[c.projet]?.nom || c.projet || "No project")}</span>${CHEV}</button>`
    : k === "note" ? `<textarea name="note" rows="3" enterkeyhint="done">${esc(c.note || "")}</textarea>`
    : `<input name="${k}" value="${esc(c[k] || "")}" ${ph ? `placeholder="${esc(ph)}"` : ""} autocomplete="off" enterkeyhint="done" ${KEYBOARD[k] || ""}>`}</label>`).join("")}
    <div class="boutons"><button type="button" class="btn ghost" id="annuler-form">Cancel</button><button type="submit" class="btn pri">Save</button></div></form>`;
  const f = $("#form-compte"); f.querySelector("input")?.focus();
  const ta = f.querySelector("textarea"); ta.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); f.requestSubmit() } };
  ta.oninput = () => { if (/[\r\n]/.test(ta.value)) ta.value = ta.value.replace(/\s*[\r\n]+\s*/g, " ") };
  $("#annuler-form").onclick = () => display();
  f.onsubmit = async e => {
    e.preventDefault();
    const val = {statut: f.querySelector('[data-ed="compte-statut-form"]').dataset.v, projet: f.querySelector('[data-ed="compte-projet"]').dataset.v};
    f.querySelectorAll("input[name], textarea[name]").forEach(i => val[i.name] = i.value.trim());
    const field_list = Object.fromEntries(Object.entries(val).filter(([k, v]) => v !== (c[k] || "")));
    if (!Object.keys(field_list).length) { toast("Nothing changed."); return display() }
    const before = Object.fromEntries(Object.keys(field_list).map(k => [k, c[k] || ""]).filter(([k, v]) => v || !["statut", "identifiant"].includes(k)));
    await write({quoi: "compte", id: c.id, champs:field_list}, {message: `Details saved (${plur(Object.keys(field_list).length, "field")}).`,
      annuler: Object.keys(before).length ? {quoi: "compte", id: c.id, champs: before, annulation: true} : null});
  };
}

/* ---------- projects ---------- */
const PROJECT_STEPS = [["publiée", "Published", "ok"], ["programmée", "Scheduled", "prog"], ["prête", "Ready", "warn"], ["en préparation", "In progress", "run"], ["essai", "Tests", "idle"], ["retirée", "Removed", "bad"], ["abandonnée", "Dropped", "idle"]];
 function progress(p) {
  const l = PROJECT_STEPS.filter(([s]) => p.statuts[s]);
  if (!l.length) return `<div class="muted petit-t">No content yet</div>`;
  return `<div class="av"><div class="av-b" aria-hidden="true">${l.map(([s, , t]) => `<i class="${t}" style="flex:${p.statuts[s]}"></i>`).join("")}</div><div class="av-l">${l.map(([s, n, t]) => `<a href="${address("contenus", {projet: [p.id], statut: [s]})}" data-stop><i class="pt ${t}"></i><b>${nf(p.statuts[s])}</b> ${n}</a>`).join("")}</div></div>`;
}
async function projectsView() {
  const d = await api("projets");
  PJ = Object.fromEntries(d.items.map(p => [p.id, p])); NAV.projets = d.items; nav("projets");
  $("#vue").innerHTML = `<div class="page dense"><div class="titre"><h1>Projects</h1>${d.nb_masques ? `<a class="btn" href="#/settings" title="Hidden projects are out of the whole board">${plur(d.nb_masques, "hidden project")}</a>` : ""}</div>
    <div class="projets">${d.items.map(projectCard).join("")}</div></div>`;
  document.querySelectorAll(".projet[data-go]").forEach(el => { el.onclick = e => { if (!e.target.closest("a,button")) location.hash = el.dataset.go } });
}
function projectCard(p) {
  const accounts_list = p.nb_comptes ? p.apercu_comptes.map(c => `<a class="plat" href="#/account/${encodeURIComponent(c.id)}">${iconFor(c.plateforme)}${esc(c.identifiant || c.id)}</a>`).join("") + (p.nb_comptes > 6 ? `<a class="plat" href="${address("comptes", {projet: [p.id]})}">+ ${nf(p.nb_comptes - 6)}</a>` : "") : `<span class="muted petit-t">No account</span>`;
  const h = "#/project/" + encodeURIComponent(p.id);
  return `<article class="card projet hoverable" data-go="${h}" style="--c:${esc(p.couleur || "var(--mut)")}">
    <h3><a href="${h}" title="${esc(p.description)}">${esc(p.nom)}</a>${p.statut !== "actif" ? pill(PROJECT_STATUS_ST, p.statut) : ""}${p.masque ? '<span class="pill idle">Hidden</span>' : ""}${projectHideButton(p, p.masque ? "<span>Show</span>" : "")}</h3>
    <div class="pj-c"><div><b>${p.gain7 ? "+" + compact(p.gain7) : "0"}</b><span>views in 7 d ${evol(p.gain7 || 0, p.gain7_prec || 0)}</span></div><div><b>${nf(p.abonnes)}</b><span>followers</span></div><div><b>${compact(p.vues)}</b><span>views in total</span></div><div><b>${dollars(p.cout_total || null)}</b><span>spent</span></div></div>
    ${progress(p)}<div class="plats">${accounts_list}</div>
    ${p.statut === "erreur" ? `<details class="note" open><summary>Error</summary>${esc(p.note)}</details>` : ""}</article>`;
}
 function pli(id, title_text, resume_text, linkHtml, body, opened) {
  const o = store.get("pli." + id, opened ? 1 : 0);
  return `<details class="pli" data-pli="${esc(id)}"${o ? " open" : ""}><summary><span class="pli-t"><h2>${title_text}</h2><span class="pli-r">${resume_text}</span></span>${linkHtml || ""}${CHEV}</summary><div class="pli-c">${body}</div></details>`;
}
function foldSections(folds) {
  document.querySelectorAll("#vue section").forEach(sec => {
    const h = sec.querySelector(":scope > .head > h2"); if (!h) return;
    const t = h.textContent.replace(/\d[\d,]*\s*$/, "").trim(), cfg = folds[t]; if (!cfg) return;
    const [key_name, resume_text, opened] = cfg, head = h.parentElement, hLink = head.querySelector(":scope > a");
    const body = document.createElement("div"); body.innerHTML = "";
    [...sec.childNodes].filter(n => n !== head).forEach(n => body.appendChild(n));
    const tmp = document.createElement("div");
    tmp.innerHTML = pli(key_name, h.innerHTML, resume_text || "", hLink ? hLink.outerHTML : "", "", opened);
    const det = tmp.firstElementChild; det.querySelector(".pli-c").append(...body.childNodes);
    const under = head.querySelector(":scope > span.muted"); if (under) det.querySelector(".pli-r").innerHTML += (resume_text ? ", " : "") + under.innerHTML;
    sec.replaceChildren(det);
  });
  wireFolds();
}
function wireFolds(el = document) { el.querySelectorAll("details.pli").forEach(x => x.ontoggle = () => store.set("pli." + x.dataset.pli, x.open ? 1 : 0)) }
async function projectView(r) {
  const d = await api("projets"); PJ = Object.fromEntries(d.items.map(p => [p.id, p])); NAV.projets = d.items; nav("projet");
  const p = PJ[r.id];
  if (!p) { $("#vue").innerHTML = `<div class="page dense"><div class="fil"><a href="#/projects">Projects</a></div><div class="card vide">Project not found, or hidden. Hidden projects are in <a href="#/settings">Settings</a>.</div></div>`; return }
  const runDry = k => (p.sections || []).includes(k), o = (r.q.onglet || [""])[0];
  const [fm, idm] = await Promise.all([api("formats", {projet: p.id}).catch(e => ({formats: [], erreur: e})), runDry("idees") ? api("idees", {projet: p.id}).catch(e => ({groupes: [], total: 0, erreur: e})) : null]);
  const links = (p.plateformes || []).filter(x => link(x.url)).map(x => `<a class="plat" href="${esc(link(x.url))}" target="_blank" rel="noopener">${iconFor(x.plateforme)}${esc(x.compte || platformLabel(x.plateforme))} ${IC.ext}</a>`).join("");
  const err = (what, e) => `<div class="card vide">${what} unavailable: ${esc(e?.message || e)}. Reload the page to try again.</div>`;
  const head_part = projectHead(p, o, o ? "" : links + projectCommentButton(p) + projectHideButton(p, p.masque ? "<span>Show</span>" : "<span>Hide</span>"), o ? "" : `<div class="sub">${p.description ? `<details class="pli-n"><summary>About</summary><p>${esc(p.description)}</p></details>` : ""}${p.statut !== "actif" ? pill(PROJECT_STATUS_ST, p.statut) : ""}${p.masque ? ' <span class="pill idle">Hidden</span>' : ""}</div>`);
  const page = body => { $("#vue").innerHTML = `<div class="page dense pj-page">${head_part}${body}</div>` };
  if (o === "formats") return replace_it(styleAddr("formats", {projet: [p.id]}));  // old address
  if (o === "idees" && idm) { page(idm.erreur ? err("Ideas", idm.erreur) : ideaList(idm)); return }
  if ((o === "musique" && runDry("musique")) || (o === "lora" && runDry("lora"))) {
    page(`<div id="pj-media"><div class="card squelette" style="height:320px"></div></div>`);
    return api(o, {projet: p.id}).then(m => { const el = $("#pj-media"); if (el) el.innerHTML = o === "musique" ? musicList(m, p.id) : loraList(m, p.id) })
      .catch(e => { const el = $("#pj-media"); if (el) el.innerHTML = err(o === "musique" ? "Music" : "LoRA", e) });
  }
  if (o === "rattrapage" && runDry("rattrapage")) {
    page(`<div id="rattrapage"><div class="card squelette" style="height:320px"></div></div>`);
    return api("rattrapage", {projet: p.id}).then(m => { const el = $("#rattrapage"); if (!el) return; const draw = hidden_set => { el.innerHTML = catchupMatrix(m, hidden_set); el.querySelectorAll("[data-mx]").forEach(b => b.onclick = () => open_it(b.dataset.mx)); const b = el.querySelector("#mx-caches"); if (b) b.onclick = () => { draw(!hidden_set); el.querySelector("#mx-caches").focus() } }; draw(false) }).catch(e => { const el = $("#rattrapage"); if (el) el.innerHTML = err("Catch-up table", e) });
  }
  const [cs, posts_list, cps, cal] = await Promise.all([api("contenus", {projet: p.id, limit: 6}), api("publications", {projet: p.id, tri: "vues", limit: 6}), api("comptes", {projet: p.id, tri: "abonnes", limit: 12}), api("prochains", {projet: p.id})]);
  const names_list = {...posts_list.noms_comptes, ...cs.noms_comptes};
  const st = ([h, v, l, x, t]) => `<a class="st" href="${h}" ${t ? `title="${esc(t)}"` : ""}><b>${v}</b><span>${l}${x ? " " + x : ""}</span></a>`;
  const meil = fm.formats.filter(f => f.score != null && f.confiance !== "faible").sort((a, b) => b.score - a.score)[0];
  page(`${p.note ? `<details class="bande note-pj"><summary><b>Good to know</b> ${esc(p.note.slice(0, 90))}${p.note.length > 90 ? "…" : ""}</summary><div>${esc(p.note)}</div></details>` : ""}
    <section class="card pj-tete">${progress(p)}
      <div class="sts">${[[address("publications", {projet: [p.id], tri: ["gain"]}), p.gain7 ? "+" + compact(p.gain7) : "0", "views in 7 d", evol(p.gain7 || 0, p.gain7_prec || 0)], [address("publications", {projet: [p.id], tri: ["vues"]}), compact(p.vues || 0), "views in total", "", `${nf(p.vues || 0)} views on all its accounts`],
        [address("comptes", {projet: [p.id]}), nf(p.abonnes), "followers"], [address("publications", {projet: [p.id], tri: ["likes"]}), compact(p.likes || 0), "likes"], [address("publications", {projet: [p.id], tri: ["partages"]}), compact(p.partages || 0), "shares"], [address("publications", {projet: [p.id], tri: ["favoris"]}), compact(p.favoris || 0), "saves"], [address("contenus", {projet: [p.id], tri: ["cout"]}), dollars(p.cout_total || null), "spent", "", "Spent on generation"]].map(st).join("")}</div>
      ${meil ? `<a class="pj-fmt" href="${styleAddr("formats", {projet: [p.id]})}">Best format: <b>${esc(meil.nom_en || meil.nom)}</b> ${scoreFmt(meil.score, meil.confiance)} <span class="muted">${(meil.score / 100).toLocaleString("en-GB", {maximumFractionDigits: 1})}× the usual views, ${plur(meil.score_n, "post")}</span></a>` : ""}</section>
    <section><div class="head"><h2>Next 7 days</h2><a href="${address("calendrier", {projet: [p.id]})}">Calendar</a></div>${nextWeek(cal.jours, names_list, [p.id])}</section>
    <section><div class="head"><h2>Accounts</h2>${cps.total > cps.items.length ? `<a href="${address("comptes", {projet: [p.id]})}">All ${nf(cps.total)} accounts</a>` : ""}</div>${cps.total ? accountTable(cps.items, {projet: false}) : `<div class="card vide">No account attached to this project.</div>`}
    ${p.comptes_passes.length ? `<p class="pied-n">Also posted on accounts that have since moved to another project: ${p.comptes_passes.map(i => `<a href="#/account/${encodeURIComponent(i)}">${esc(i)}</a>`).join(", ")}.</p>` : ""}</section>
    ${(BOARD.projectSections || []).map(x => x.html(p)).join("")}
    <section><div class="head"><h2>Most viewed</h2><a href="${address("publications", {projet: [p.id], tri: ["vues"]})}">All ${nf(posts_list.total)} posts</a></div>${posts_list.items.length ? `<div class="affs affs-6">${posts_list.items.map(t => `<button type="button" class="aff" data-ct="${esc(keyOf(t))}" title="${esc(t.titre)}, ${esc(names_list[t.compte_id] || t.compte || "")}, posted ${shortDate(t.date_pub)}">${vig(t, "aff-i")}<span class="aff-n">${compact(t.vues)}</span><span class="aff-t">${esc(shortTitle(t.titre))}</span><span class="aff-m">${iconFor(t.plateforme)}<span>${esc(names_list[t.compte_id] || t.compte || "")}</span></span><span class="aff-s">${t.partages && t.vues ? `${(100 * t.partages / t.vues).toFixed(1)} % shared` : "&nbsp;"}</span></button>`).join("")}</div>` : `<div class="card vide">No post recorded.</div>`}</section>
    <section><div class="head"><h2>Latest content</h2><a href="${address("contenus", {projet: [p.id]})}">All ${nf(cs.total)} in Library</a></div>${cs.items.length ? contentGrid(cs.items, cs) : `<div class="card vide">No content yet.</div>`}</section>`);
  wireItems(); clickableRows(); wireFolds(); wireContent();
  (BOARD.projectSections || []).forEach(x => x.run?.(p));
}

const ST_FORMAT = {"en test": ["Testing", "prog"], "actif": ["Active", "ok"], "arrêté": ["Stopped", "idle"], "abandonné": ["Dropped", "bad"], "abandonnée": ["Dropped", "bad"], "en préparation": ["In progress", "warn"]};
const CONF_FMT = {forte: ["high confidence", "ok"], moyenne: ["medium confidence", "warn"], faible: ["too few posts", "idle"]};
const SCORE_HELP = "Score: each post's views divided by the usual views of its account (its median), then the middle value over all the format's posts, × 100. 100 = as good as usual, 200 = twice the usual views. One viral post cannot pull it up on its own.";
const scoreFmt = (sc, conf) => sc == null ? '<span class="muted">–</span>' : `<span class="score-f ${sc >= 150 ? "haut" : sc >= 90 ? "moyen" : "bas"}${conf === "faible" ? " pale" : ""}" title="${esc(SCORE_HELP)}">${nf(sc)}</span>`;
function formatTable(m, pid) {
  const shortName = id => esc(m.noms_comptes[id] || id);
  if (!m.formats.length) return `<div class="card vide">No format recorded.</div>`;
  const mx = Math.max(200, ...m.formats.map(f => f.score || 0)), X = v => Math.min(100, v / mx * 100).toFixed(1);
  const block = f => { const conf = CONF_FMT[f.confiance];
    const det = f.comptes.length ? `<div class="tab"><table class="cartes c-fm"><thead><tr><th>Account</th><th class="r">Score</th><th class="r">Posts</th><th class="r">Median views</th><th class="r">Range</th><th class="r">Likes / 100 views</th><th>Best</th></tr></thead><tbody>${f.comptes.map(c => `<tr><td class="k-cpt"><span class="muted">${esc(platformLabel(c.plateforme))}</span> ${shortName(c.compte)}</td><td class="r" data-l="Score">${scoreFmt(c.score, c.n < 3 ? "faible" : "")}</td><td class="r" data-l="Posts">${nf(c.n)}</td><td class="r" data-l="Median views"><b>${nf(c.vues_med)}</b>${c.ref ? ` <small class="muted" title="Usual views of this account (median of all its posts)">usual ${compact(Math.round(c.ref))}</small>` : ""}</td><td class="r" data-l="Range">${nf(c.vues_min)} – ${nf(c.vues_max)}</td><td class="r" data-l="Likes / 100 views">${c.likes_pour_100 == null ? "–" : c.likes_pour_100.toFixed(1)}</td><td class="k-best" data-l="Best">${esc(shortTitle(c.meilleur))} <span class="muted">(${nf(c.meilleur_vues)})</span></td></tr>`).join("")}</tbody></table></div>` : `<div class="muted petit-t">No post measured yet (3 days or older).</div>`;
    return `<details class="fmt"><summary><span class="fmt-n"><b>${esc(f.nom_en || f.nom)}</b><small>${pill(ST_FORMAT, f.statut)}${conf && f.score != null ? `<span class="${conf[1] === "ok" ? "" : "muted"}">${conf[0]}</span>` : ""}</small></span><span class="fmt-b ${f.confiance === "faible" ? "pale" : ""}" aria-hidden="true">${f.score == null ? "" : `<i class="${f.score >= 150 ? "haut" : f.score >= 90 ? "moyen" : "bas"}" style="width:${X(f.score)}%"></i>`}<em style="left:${X(100)}%"></em></span>${scoreFmt(f.score, f.confiance)}<span class="fmt-m muted">${plur(f.score_n || 0, "post")}</span>${CHEV}</summary><div class="fmt-d"><div class="fmt-i muted">${nf(f.nb_contenus)} content, since ${formatDate(f.debut)}, <a href="${address("contenus", {projet: [pid], format_video: [f.id]})}">See its content</a></div>${det}</div></details>` };
  return `<div class="card fmts"><div class="fmt-leg"><span>Views against the usual views of the account (100 = as usual)</span><details class="intro"><summary title="How the score works" aria-label="How the score works">${IC.info}</summary><div>${esc(SCORE_HELP)} Views at the latest reading, posts 3 days or older.</div></details></div>${m.formats.map(block).join("")}</div>`;
}

const ART_ST = {...ST_FORMAT, "pilote": ["Pilot", "idle"]};
const ALIVE_SET = ["actif", "en test", "en préparation"];
const styleAddr = (tab_name, q = {}) => address("styles", {...q, onglet: tab_name ? [tab_name] : []});
const mixAddr = (f, da, q = {}) => styleAddr("mix", {...q, format: f ? [f] : [], look: da ? [da] : []});
let PROJECT_ST = "";
const sheetAddr = id => address("styles", {projet: PROJECT_ST ? [PROJECT_ST] : []}, id);
const film = (src, n, cl = "", alt = "") => `<img class="film ${cl}" loading="lazy" alt="${esc(alt)}" src="/planche?${src.v ? "v=" + encodeURIComponent(src.v) : "c=" + encodeURIComponent(src.c)}&n=${n}" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'film-vide',textContent:'No picture'}))">`;
const projectDots = (S, ids) => ids.map(i => `<i class="dot" style="--c:${esc(S.projets[i]?.couleur || "var(--mut)")}" title="${esc(S.projets[i]?.nom || i)}"></i>`).join("");
 const artImages = (x, n = 6) => { const v = x.vignettes; if (!v.length) return `<span class="film-vide">Nothing made yet</span>`;
  const l = v.slice(0, n), k = Math.ceil((l[0].h ? 2 : n) / l.length);
  return l.map(i => film(i, k, "", i.t || "")).join("") };
const filmFormat = (f, n) => f.vignettes.length && !f.film ? artImages(f) : f.ref ? film({c: f.ref}, n || (f.horizontal ? 3 : 6), "", `Frames of ${f.ref_titre}`) : `<span class="film-vide">No render yet</span>`;
const formatStep = f => f.etapes.length ? `<ol class="pas">${f.etapes.map(e => `<li>${esc(e)}</li>`).join("")}</ol>` : "";
const styleMeta = x => `${pill(ART_ST, x.statut)}<span>${nf(x.n)} made</span>${x.vues ? `<span>${compact(x.vues)} views</span>` : ""}`;
const scoreLabel = x => x.score == null ? `<span class="muted" title="No post old enough to be measured (3 days)">no score</span>` : scoreFmt(x.score, x.confiance);
const one_cell = (S, f, da) => S.cellules.find(c => c.f === f && c.da === da);
const trialOf = (S, f, da) => S.essais.find(e => e.f === f && e.da === da && !e.fait);
const flipOf = x => (x.vignettes.find(v => v.c && v.mp4) || {}).c || "";
const flipAttr = c => c ? ` data-flip="${esc(c)}"` : "";
const palStrip = x => x.palette?.length ? `<span class="st-pal" aria-hidden="true">${x.palette.map(h => `<i style="--p:#${esc(h)}" data-couleur="${esc(h)}" title="Sort styles by this colour"></i>`).join("")}</span>` : "";
const artCard = (S, x, href = sheetAddr(x.id), badge = "") => `<a class="st-k" href="${href}" title="${esc(x.look || "")}"><span class="st-im"${flipAttr(flipOf(x))}>${artImages(x)}</span><span class="st-t"><b>${esc(x.nom)}</b>${badge || scoreLabel(x)}</span><span class="st-m">${projectDots(S, x.projets)}${styleMeta(x)}${palStrip(x)}</span></a>`;
const formatCard = (S, f, href = sheetAddr(f.cle), badge = "") => `<a class="st-k st-f" href="${href}"><span class="st-im${f.film || !f.ref ? " st-film" : ""}"${flipAttr(f.ref_mp4 ? f.ref : flipOf(f))}>${filmFormat(f)}</span><span class="st-t"><b>${esc(f.nom)}</b>${badge || scoreLabel(f)}</span>${formatStep(f)}<span class="st-m">${projectDots(S, [f.projet])}${styleMeta(f)}${f.duree ? `<span>${esc(f.duree)}</span>` : ""}</span></a>`;
 function mixBadge(S, f, da) {
  const c = one_cell(S, f, da), e = trialOf(S, f, da);
  if (e) return `<span class="pill warn">To test</span>`;
  return c ? (c.score == null ? `<span class="pill idle">Tried, no score</span>` : scoreFmt(c.score, c.confiance)) : `<span class="pill neuf">Never tried</span>`;
}
 const LESS = matchMedia("(prefers-reduced-motion:reduce)"), END = matchMedia("(hover:hover) and (pointer:fine)");
function flipper(el) {
  if (LESS.matches || el._flip) return;
  const img = new Image(), cv = document.createElement("canvas"), st = {cv, actif: true, i: 0, t: 0};
  cv.className = "flip"; cv.setAttribute("aria-hidden", "true"); el.append(cv); el._flip = st;
  img.onerror = () => { cv.remove(); el._flip = {mort: true} };
  img.src = "/flip?c=" + encodeURIComponent(el.dataset.flip);
  const turn = () => {
    if (!st.actif) return;
    if (!el.isConnected) return stopIt(el);
    if (img.complete && img.naturalWidth) {
      const r = el.getBoundingClientRect(), dp = devicePixelRatio || 1, W = Math.round(r.width * dp), H = Math.round(r.height * dp);
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H }
      const fw = img.naturalWidth / 8, fh = img.naturalHeight, k = Math.min(W / fw, H / fh), w = fw * k, h = fh * k, c = cv.getContext("2d");
      c.clearRect(0, 0, W, H); c.drawImage(img, st.i * fw, 0, fw, fh, (W - w) / 2, (H - h) / 2, w, h);
      cv.classList.add("on"); st.i = (st.i + 1) % 8;
    }
    st.t = setTimeout(turn, 240);
  };
  turn();
}
function stopIt(el) { const st = el._flip; if (!st || st.mort) return; st.actif = false; clearTimeout(st.t); st.cv.remove(); el._flip = null }
let IO_FLIP = null;
function wireFlip(root = $("#vue")) {
  IO_FLIP?.disconnect(); IO_FLIP = null;
  if (LESS.matches) return;
  const els = [...root.querySelectorAll("[data-flip]")];
  if (END.matches) els.forEach(el => { const k = el.closest(".st-k, .mix-cote, .st-fiche") || el;
    k.addEventListener("pointerenter", () => flipper(el)); k.addEventListener("pointerleave", () => stopIt(el));
    k.addEventListener("focusin", () => flipper(el)); k.addEventListener("focusout", () => stopIt(el)) });
  else { IO_FLIP = new IntersectionObserver(es => es.forEach(e => e.isIntersecting ? flipper(e.target) : stopIt(e.target)), {threshold: .85}); els.forEach(el => IO_FLIP.observe(el)) }
}
 const rgb = h => [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
const colorDistance = (x, h) => { const c = rgb(h); return Math.min(...(x.palette || []).map(p => rgb(p).reduce((s, v, i) => s + (v - c[i]) ** 2, 0)), 1e9) };
 const characterSrc = (pid, i, large_one) => `/perso?p=${encodeURIComponent(pid)}&i=${i}${large_one ? "&grand=1" : ""}`;
const characterCard = (pid, c) => `<button type="button" class="cast-k" data-perso="${esc(pid)}:${c.i}"><span class="cast-im">${c.image ? `<img loading="lazy" alt="" src="${characterSrc(pid, c.i)}">` : ""}</span><b>${esc(c.nom)}</b><span class="st-l">${esc(c.moteur)}</span><span class="st-m"><span>${c.contenus.length ? `In ${plur(c.contenus.length, "video")}` : "In no video yet"}</span></span></button>`;
function castStyles(S, pid, page) {
  const pids = pid ? [pid] : Object.keys(S.cast).filter(p => !S.projets[p]?.masque);
  if (!pids.some(p => S.cast[p]?.length)) return page(`<div class="card vide">No recurring characters for this project.</div>`);
  page(pids.filter(p => S.cast[p]?.length).map(p => `<section>${pid ? "" : `<div class="head"><h2><i class="dot" style="--c:${esc(S.projets[p]?.couleur || "var(--mut)")}"></i> ${esc(S.projets[p]?.nom || p)} <span class="compte-n">${nf(S.cast[p].length)}</span></h2></div>`}<div class="cast-g">${S.cast[p].map(c => characterCard(p, c)).join("")}</div></section>`).join(""));
  document.querySelectorAll("[data-perso]").forEach(b => b.onclick = () => { const [p, i] = [b.dataset.perso.slice(0, b.dataset.perso.lastIndexOf(":")), +b.dataset.perso.split(":").pop()]; openCharacter(S, p, S.cast[p].find(c => c.i === i), b) });
}
function openCharacter(S, pid, c, originText) {
  let dl = $("#perso"); if (!dl) { dl = document.createElement("dialog"); dl.id = "perso"; dl.setAttribute("aria-label", "Character"); document.body.append(dl) }
  const ct = k => `<button type="button" class="aff" data-ct="${esc(keyOf(k))}" title="${esc(k.titre)}">${vig(k, "aff-i")}${k.vues != null ? `<span class="aff-n">${compact(k.vues)}</span>` : ""}<span class="aff-t">${esc(shortTitle(k.titre))}</span></button>`;
  dl.innerHTML = `<button type="button" class="btn fermer perso-x" aria-label="Close">${IC.non}</button>${c.image ? `<img class="perso-grand" alt="Character sheet of ${esc(c.nom)}" src="${characterSrc(pid, c.i, true)}">` : ""}<div class="perso-t"><h2>${esc(c.nom)}</h2><p class="st-look">${esc(c.moteur)}</p>${c.contenus.length ? `<h3>Plays in ${plur(c.contenus.length, "video")}</h3><div class="affs affs-6">${c.contenus.map(ct).join("")}</div>` : `<p class="muted">Not in any video yet.</p>`}</div>`;
  dl.querySelector(".fermer").onclick = () => dl.close();
  dl.onclose = () => originText?.focus();
  dl.querySelectorAll("[data-ct]").forEach(b => b.onclick = () => { dl.onclose = null; dl.close(); open_it(b.dataset.ct) });
  dl.showModal();
}
 let SHEET_NAV = null;
addEventListener("keydown", e => {
  if (!SHEET_NAV || SHEET_NAV.hash !== location.hash || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || saisie(document.activeElement) || $("#menu") || document.querySelector("dialog[open]")) return;
  const h = {ArrowLeft: SHEET_NAV.prec, ArrowRight: SHEET_NAV.suiv, Escape: SHEET_NAV.liste}[e.key];
  if (!h) return;
  e.preventDefault();
  if (e.key !== "Escape") return replace_it(h);
  const before = NAVH.get("h:" + NAVH.get("de:" + NAV_I));
  if (before && before.split("?")[0] === h.split("?")[0]) history.back(); else location.hash = h;
});
async function stylesView(r) {
  const S = await api("styles"), q = r.q; await ensureProjects();
  PJ = S.projets; nav("styles"); PROJECT_ST = (r.q.projet || []).length === 1 && S.projets[r.q.projet[0]] ? r.q.projet[0] : "";
  if (r.id) return styleSheet(S, r.id, r);
  const tab_name = (q.onglet || [""])[0], vis = p => !S.projets[p]?.masque;
  const with_items = Object.keys(S.projets).filter(p => vis(p) && (S.da.some(x => x.projets.includes(p)) || S.formats.some(f => f.projet === p)));
  let pid = (q.projet || [])[0]; if (pid && !S.projets[pid]) pid = "";
  const mixable = with_items.filter(p => S.formats.some(f => f.projet === p));
  const fPid = (q.format || [""])[0].split("/")[0], dPid = (S.da.find(x => x.id === (q.look || [])[0])?.projets || []).find(vis), mixProject = pid || (S.projets[fPid] ? fPid : "") || dPid || mixable[0] || "";
  const das = S.da.filter(x => pid ? (vis(pid) ? x.projets : x.tous).includes(pid) : !x.masque), fmts = S.formats.filter(f => pid ? f.projet === pid : !f.masque);
  const toDo = S.essais.filter(e => !e.fait && (!pid || projectTrial(S, e, pid))).length;
  const qp = pid ? {projet: [pid]} : {};
  const nCast = (pid ? [pid] : Object.keys(S.cast || {}).filter(vis)).reduce((n, p) => n + (S.cast?.[p]?.length || 0), 0);
  const home = !!projectFor(r), tabs = (home ? subTabs : tabsList)([[styleAddr("", qp), "Art directions", das.length, !tab_name], ...(fmts.length || tab_name === "formats" ? [[styleAddr("formats", qp), "Formats", fmts.length, tab_name === "formats"]] : []), ...(nCast || tab_name === "cast" ? [[styleAddr("cast", qp), "Cast", nCast, tab_name === "cast"]] : []), [styleAddr("mix", qp), "Mix", toDo || null, tab_name === "mix"]], "Styles");
  const chips = home ? "" : `<div class="o-pj st-pj" role="group" aria-label="Project">${tab_name === "mix" ? "" : `<a class="pjc ${pid ? "" : "on"}" href="${styleAddr(tab_name)}">All</a>`}${(tab_name === "formats" ? mixable : with_items).map(p => { const on = (tab_name === "mix" ? mixProject : pid) === p; return `<a class="pjc ${on ? "on" : ""}" ${on ? 'aria-current="true"' : ""} href="${styleAddr(tab_name, {projet: [p]})}"><i class="dot" style="--c:${esc(S.projets[p].couleur || "var(--mut)")}"></i>${esc(S.projets[p].nom)}</a>` }).join("")}</div>`;
  const page = (body, rightSide = "") => { $("#vue").innerHTML = `<div class="page dense page-st">${headerRow(r, "styles", "Styles")}${home ? `<div class="st-outils">${tabs}${rightSide}</div>` : `${tabs}<div class="st-outils">${chips}${rightSide}</div>`}${body}</div>`; wireContent(); wireFlip();
    document.querySelectorAll(".st-pal i").forEach(i => i.onclick = e => { e.preventDefault(); e.stopPropagation(); location.hash = styleAddr("", {...qp, colour: [i.dataset.couleur]}) }) };
  SHEET_NAV = null;
  if (tab_name === "mix") return mixStyles(S, r, mixProject, page);
  if (tab_name === "cast") return castStyles(S, pid, page);
  const coul = /^[0-9a-f]{6}$/.test((q.colour || [""])[0]) ? q.colour[0] : "";
  if (coul && !tab_name) {
    const sort_key = [...das].filter(x => x.palette?.length).sort((a, b) => colorDistance(a, coul) - colorDistance(b, coul));
    return page(`<section><div class="head"><h2>Closest to <i class="st-sw" style="--p:#${coul}"></i> <span class="compte-n">${nf(sort_key.length)}</span></h2></div><div class="st-g">${sort_key.map(x => artCard(S, x)).join("")}</div></section>`,
      `<a class="pjc on st-coul" href="${styleAddr("", qp)}" title="Back to the usual order"><i class="st-sw" style="--p:#${coul}"></i>By colour ${IC.non}</a>`);
  }
  const block = (t, l, f) => l.length ? `<section><div class="head"><h2>${t} <span class="compte-n">${nf(l.length)}</span></h2></div><div class="st-g${f === formatCard ? " st-gf" : ""}">${l.map(x => f(S, x)).join("")}</div></section>` : "";
  const groups = (l, f, hidden_list = []) => block("In use", l.filter(x => ALIVE_SET.includes(x.statut)), f) + block("Stopped", l.filter(x => !ALIVE_SET.includes(x.statut)), f) + block("Pilots and hidden projects", hidden_list, f);
  if (tab_name === "formats") {
    const mode = (q.vue || ["cartes"])[0];
    const seg = `<div class="seg seg-ic" role="group" aria-label="View">${[["cartes", "Pictures", IC.grille], ["scores", "Scores by account", IC.liste]].map(([v, l, ic]) => `<a class="${mode === v ? "on" : ""}" href="${styleAddr("formats", {...qp, vue: v === "cartes" ? [] : [v]})}" title="${l}" aria-label="${l}" ${mode === v ? 'aria-current="true"' : ""}>${ic}</a>`).join("")}</div>`;
    if (mode === "scores") {
      const ps = pid ? [pid] : with_items.filter(p => S.formats.some(f => f.projet === p)), ms = await Promise.all(ps.map(p => api("formats", {projet: p})));
      return page(ps.map((p, i) => `<section>${pid ? "" : `<div class="head"><h2><i class="dot" style="--c:${esc(S.projets[p].couleur || "var(--mut)")}"></i> ${esc(S.projets[p].nom)}</h2></div>`}${formatTable(ms[i], p)}</section>`).join(""), seg);
    }
    return page(fmts.length ? groups(fmts, formatCard) : `<div class="card vide">No format recorded for this project. <a href="${styleAddr("", qp)}">Browse art directions</a></div>`, seg);
  }
  page((das.length ? groups(das, artCard, pid ? [] : S.da.filter(x => x.masque)) : `<div class="card vide">No art direction recorded for this project. <a href="${styleAddr("formats", qp)}">Browse formats</a></div>`));
}
 function styleSheet(S, id, r) {
  const isF = id.includes("/"), x = isF ? S.formats.find(f => f.cle === id) : S.da.find(a => a.id === id);
  const thread = `${projectFor(r) ? headerRow(r, "styles", "Styles") : ""}<div class="fil"><a href="${styleAddr(isF ? "formats" : "", PROJECT_ST ? {projet: [PROJECT_ST]} : {})}">${isF ? "Formats" : "Art directions"}</a></div>`;
  if (!x) { $("#vue").innerHTML = `<div class="page dense">${thread}<div class="card vide">${isF ? "Format" : "Art direction"} not found: ${esc(id)}</div></div>`; return }
  GT = x.nom;
  const neighbors = isF ? S.formats.filter(f => PROJECT_ST ? f.projet === PROJECT_ST : !f.masque) : S.da.filter(a => PROJECT_ST ? a.projets.includes(PROJECT_ST) : !a.masque);
  const ix = neighbors.indexOf(x), viewKey = a => isF ? a.cle : a.id, prec = neighbors[(ix - 1 + neighbors.length) % neighbors.length], next_one = neighbors[(ix + 1) % neighbors.length];
  const strip = neighbors.length > 1 ? `<section><div class="head"><h2>All ${isF ? "formats" : "art directions"} <span class="compte-n">${nf(ix + 1)} / ${nf(neighbors.length)}</span></h2><span class="muted st-kbd" title="Keyboard"><kbd>Left</kbd> <kbd>Right</kbd> next, <kbd>Esc</kbd> back</span></div><nav class="st-bande" aria-label="All ${isF ? "formats" : "art directions"}">${neighbors.map(a => `<a href="${sheetAddr(viewKey(a))}" class="${a === x ? "on" : ""}" ${a === x ? 'aria-current="page"' : ""} title="${esc(a.nom)}"><span class="mix-h">${a.vignettes.length ? film(a.vignettes[0], 1) : ""}</span><span>${esc(a.nom)}</span></a>`).join("")}</nav></section>` : "";
  const pjs = isF ? [x.projet] : x.projets, others = isF ? S.da : S.formats, mine = a => isF ? a.projets.includes(x.projet) : pjs.includes(a.projet);
  const pair = a => isF ? [x.cle, a.id] : [a.cle, x.id], tried = others.filter(a => (x.masque || !a.masque) && one_cell(S, ...pair(a)));
  tried.sort((a, b) => (one_cell(S, ...pair(b)).score ?? -1) - (one_cell(S, ...pair(a)).score ?? -1));
  const rest_of = others.filter(a => !tried.includes(a) && a.statut !== "abandonné"), near_ones = rest_of.filter(a => mine(a) && !a.masque), far = rest_of.filter(a => !mine(a));
  const tile = a => (isF ? artCard : formatCard)(S, a, mixAddr(...pair(a), PROJECT_ST ? {projet: [PROJECT_ST]} : {}), mixBadge(S, ...pair(a)));
  const g = l => `<div class="st-g${isF ? "" : " st-gf"}">${l.map(tile).join("")}</div>`;
  const what = isF ? "art direction" : "format", mas = k => S.projets[k.projet]?.masque;
  const N = 18, ct = c => { const inner = `${vig(c, "aff-i")}${c.vues != null ? `<span class="aff-n">${compact(c.vues)}</span>` : ""}<span class="aff-t">${esc(shortTitle(c.titre))}</span>`; return mas(c) ? `<span class="aff" title="${esc(c.titre)}">${inner}</span>` : `<button type="button" class="aff" data-ct="${esc(keyOf(c))}" title="${esc(c.titre)}">${inner}</button>` };
  $("#vue").innerHTML = `<div class="page dense page-st">${thread}<div class="titre"><div><h1>${esc(x.nom)}</h1><div class="sub">${pjs.map(p => `<span class="st-pjn"><i class="dot" style="--c:${esc(S.projets[p]?.couleur || "var(--mut)")}"></i>${esc(S.projets[p]?.nom || p)}</span>`).join("")}${pill(ART_ST, x.statut)}</div></div><div class="actions"><a class="btn pri" href="${mixAddr(isF ? x.cle : "", isF ? "" : x.id, {projet: [PROJECT_ST || pjs.find(p => !S.projets[p]?.masque) || pjs[0]]})}">Mix it</a></div></div>
    <section class="card st-fiche"><div class="st-grand">${isF ? filmFormat(x) : artImages(x, 6)}</div>
      ${isF ? formatStep(x) : x.look ? `<p class="st-look">${esc(x.look)}</p>` : ""}
      ${!isF && x.palette?.length ? `<div class="st-palf"><span class="muted">Palette</span>${x.palette.map(h => `<a class="st-sw" style="--p:#${esc(h)}" href="${styleAddr("", {...(PROJECT_ST ? {projet: [PROJECT_ST]} : {}), colour: [h]})}" title="Styles closest to #${esc(h)}" aria-label="Styles closest to colour #${esc(h)}"></a>`).join("")}</div>` : ""}
      <div class="sts">${[[scoreLabel(x), x.score == null ? "" : `score, ${plur(x.score_n, "post")}`], [nf(x.n), "made"], [compact(x.vues), "views"], [nf(tried.length), `${what}${tried.length === 1 ? "" : "s"} tried`], ...(x.duree ? [[esc(x.duree), "length"]] : [])].map(([a, b]) => `<span class="st"><b>${a}</b><span>${b}</span></span>`).join("")}</div></section>
    ${tried.length ? `<section><div class="head"><h2>${isF ? "Art directions" : "Formats"} tried <span class="compte-n">${nf(tried.length)}</span></h2></div>${g(tried)}</section>` : ""}
    ${near_ones.length ? `<section><div class="head"><h2>Never tried, same project <span class="compte-n">${nf(near_ones.length)}</span></h2></div>${g(near_ones)}</section>` : ""}
    ${far.length ? `<section>${pli("st-loin", `Never tried, other projects <span class="compte-n">${nf(far.length)}</span>`, "", "", g(far), false)}</section>` : ""}
    ${x.contenus.length ? `<section><div class="head"><h2>Content <span class="compte-n">${nf(x.contenus.length)}</span></h2></div><div class="affs affs-6">${x.contenus.slice(0, N).map(ct).join("")}</div>${x.contenus.length > N ? `<button type="button" class="btn" id="st-plus" style="margin-top:14px">Show all ${nf(x.contenus.length)}</button>` : ""}</section>` : ""}${strip}</div>`;
  wireContent(); wireFolds();
  if (neighbors.length > 1) { SHEET_NAV = {hash: location.hash, prec: sheetAddr(viewKey(prec)), suiv: sheetAddr(viewKey(next_one)), liste: styleAddr(isF ? "formats" : "", PROJECT_ST ? {projet: [PROJECT_ST]} : {})}; const bd = $(".st-bande"), on = bd?.querySelector("a.on"); if (bd && on) bd.scrollLeft = on.offsetLeft - bd.offsetLeft - (bd.clientWidth - on.offsetWidth) / 2 }
  const b = $("#st-plus"); if (b) b.onclick = () => { const z = b.previousElementSibling; z.innerHTML = x.contenus.map(ct).join(""); b.remove(); wireContent(z) };
}
 const projectTrial = (S, e, pid) => e.note === pid || e.f.startsWith(pid + "/") || (S.da.find(x => x.id === e.da)?.projets || []).includes(pid);
function mixStyles(S, r, pid, page) {
  const q = r.q, P = S.projets[pid];
  if (!P || !S.da.length || !S.formats.length) return page(`<div class="card vide">Nothing to mix yet: a project needs an art direction or a format.</div>`);
  const everything = (q._tout || []).includes("da");
  const cols = S.da.filter(x => x.projets.includes(pid)), others = S.da.filter(x => !x.projets.includes(pid)), ess = S.essais.filter(e => projectTrial(S, e, pid));
  const selectedF = S.formats.find(f => f.cle === (q.format || [])[0]), theirs = S.formats.filter(f => f.projet === pid), elsewhere = S.formats.filter(f => f.projet !== pid && !f.masque && !theirs.some(x => x.id === f.id));
  const own_ones = theirs.filter(f => !S.formats.some(g => g.projet !== pid && g.id === f.id && !g.masque));
  const fmts = own_ones.length ? [...theirs, ...elsewhere.filter(f => f === selectedF || ess.some(e => !e.fait && e.f === f.cle))] : [...theirs, ...elsewhere];
  const dSel0 = S.da.find(x => x.id === (q.look || [])[0]);
  const col = [...cols, ...others.filter(x => everything || x === dSel0 || !cols.length || ess.some(e => !e.fait && e.da === x.id))];
  const free = (f, x) => !one_cell(S, f.cle, x.id) && !trialOf(S, f.cle, x.id);
  const good_one = l => l.filter(x => x.score != null && x.confiance !== "faible" && ALIVE_SET.includes(x.statut));
  const idea = [...good_one(fmts)].flatMap(f => good_one(cols).filter(x => free(f, x)).map(x => [f, x, Math.sqrt(f.score * x.score)])).filter(([f, x]) => (!selectedF || f === selectedF) && (!dSel0 || x === dSel0)).sort((a, b) => b[2] - a[2])[0];
  const f = selectedF || idea?.[0] || fmts[0], da = dSel0 || (selectedF ? (idea?.[1] || cols.find(x => ALIVE_SET.includes(x.statut) && free(selectedF, x)) || cols.find(x => ALIVE_SET.includes(x.statut)) || cols[0]) : idea?.[1]) || cols[0] || S.da[0];
  const proposed = !selectedF && !dSel0 && idea;
  const va = (nf, nd) => { replace_it(mixAddr(nf, nd, {...(q.projet ? {projet: q.projet} : {}), _tout: everything ? ["da"] : []})) };
  const c = one_cell(S, f.cle, da.id), e = trialOf(S, f.cle, da.id);
  const taken = e ? `<div class="mix-v"><span class="pill warn">To test</span><span class="muted">since ${briefDate(e.date)}</span></div>`
    : c ? `<div class="mix-v"><span class="muted">Tried ${plur(c.n, "time")}</span>${scoreLabel(c)}</div><div class="mix-vig">${c.contenus.slice(0, 4).map(k => `<button type="button" data-ct="${esc(keyOf(k))}" title="${esc(k.titre)}">${vig(k, "vg")}</button>`).join("")}</div>`
    : `<div class="mix-v"><span class="pill neuf">Never tried</span>${proposed ? '<span class="muted" title="The two best sure scores of the project never used together">suggested</span>' : ""}</div>`;
  const set_aside = (k, l, x, im) => `<div class="mix-cote"><button type="button" class="mix-choix" data-choix="${k}" aria-haspopup="menu" title="Change the ${l.toLowerCase()}"><small>${l}</small><b>${esc(x.nom)}${CHEV}</b></button><a class="st-im${k === "f" && (f.film || !f.ref) ? " st-film" : ""}" href="${sheetAddr(k === "f" ? x.cle : x.id)}" title="Open ${esc(x.nom)}">${im}</a></div>`;
  const panel = `<aside class="card mix-pan" id="mix-pan">${set_aside("f", "Format", f, filmFormat(f))}${formatStep(f)}<div class="mix-x" aria-hidden="true">${IC.plus}</div>${set_aside("da", "Art direction", da, artImages(da))}${da.look ? `<p class="st-l">${esc(da.look)}</p>` : ""}${taken}
    <div class="mix-act"><button type="button" class="btn ${e ? "" : "pri"}" id="mix-essai">${e ? "Remove from tests" : c ? "Test again" : "Add to tests"}</button><button type="button" class="btn" id="mix-brief">Copy brief</button></div></aside>`;
  const cel = (f, x) => { const c = one_cell(S, f.cle, x.id), e = trialOf(S, f.cle, x.id), sel = f.cle === F.cle && x.id === D.id;
    const cl = e ? "prevu" : c ? (c.score == null ? "nul" : c.score >= 150 ? "haut" : c.score >= 90 ? "moyen" : "bas") + (c.confiance === "faible" ? " pale" : "") : "vide";
    const t = `${f.nom} with ${x.nom}: ${e ? "to test" : c ? `${nf(c.n)} made, ${c.score == null ? "no score yet" : "score " + nf(c.score)}` : "never tried"}`;
    return `<td><button type="button" class="mix-b ${cl}${sel ? " sel" : ""}" data-f="${esc(f.cle)}" data-da="${esc(x.id)}" aria-pressed="${sel}" title="${esc(t)}" aria-label="${esc(t)}">${e ? "<b>Test</b>" : c ? `<b>${c.score == null ? "–" : nf(c.score)}</b><small>${nf(c.n)}</small>` : "+"}</button></td>` };
  const F = f, D = da;
  const draw_one = fmts.filter(g => ALIVE_SET.includes(g.statut)).flatMap(g => col.filter(x => ALIVE_SET.includes(x.statut) && free(g, x)).map(x => [g, x]));
  const buttonOf = draw_one.length ? `<button type="button" class="btn" id="mix-de" title="Pick a pair never tried, among formats and looks in use">${IC.de}Surprise me</button>` : "";
  const grid = `<div class="tab mix-g"><table class="mix-t"><thead><tr><th class="mix-f0">${esc(P.nom)}</th>${col.map(x => `<th scope="col"${x.projets.includes(pid) ? "" : ' class="ailleurs"'}><a href="${sheetAddr(x.id)}" title="${esc(x.nom)}${x.projets.includes(pid) ? "" : " (from another project)"}"><span class="mix-h">${x.vignettes.length ? film(x.vignettes[0], 1) : ""}</span><span>${esc(x.nom)}</span></a></th>`).join("")}</tr></thead><tbody>${fmts.map(f => `<tr><th scope="row" class="mix-f0"><a href="${sheetAddr(f.cle)}">${esc(f.nom)}${f.projet === pid ? "" : `<small>${esc(S.projets[f.projet]?.nom || f.projet)}</small>`}</a></th>${col.map(x => cel(f, x)).join("")}</tr>`).join("")}</tbody></table></div>`;
  const byKey = Object.fromEntries(S.formats.map(x => [x.cle, x])), byArt = Object.fromEntries(S.da.map(x => [x.id, x]));
  const items_list = ess.length ? `<section class="mix-ess"><div class="head"><h2>To test <span class="compte-n">${nf(ess.filter(x => !x.fait).length)}</span></h2></div><div class="card idls">${ess.sort((a, b) => a.fait - b.fait || b.date.localeCompare(a.date)).map(x => `<a class="mix-li" href="${mixAddr(x.f, x.da, q.projet ? {projet: q.projet} : {})}"><span class="mix-h">${byArt[x.da].vignettes.length ? film(byArt[x.da].vignettes[0], 1) : ""}</span><span><b>${esc(byKey[x.f].nom)}</b><small>${esc(byArt[x.da].nom)}</small></span><span class="pill ${x.fait ? "ok" : "warn"}">${x.fait ? "Made" : "To test"}</span><small class="muted">${briefDate(x.date)}</small></a>`).join("")}</div></section>` : "";
  page(`<div class="mix-page"><div>${items_list}${grid}<div class="mix-leg"><span><i class="haut"></i>150 or more</span><span><i class="moyen"></i>as usual</span><span><i class="bas"></i>below 90</span><span><i class="prevu"></i>to test</span><span><i class="vide"></i>never tried</span><span class="muted" title="${esc(SCORE_HELP)}">score, then how many were made</span></div></div>${panel}</div>`, buttonOf + (others.length ? `<a class="btn o-b ${everything ? "on" : ""}" aria-pressed="${everything}" href="${mixAddr(selectedF?.cle, dSel0?.id, {...(q.projet ? {projet: q.projet} : {}), _tout: everything ? [] : ["da"]})}">${everything ? "Only this project's looks" : `+ ${plur(others.length, "look")} from other projects`}</a>` : ""));
  const pan = $("#mix-pan");
  document.querySelectorAll(".mix-b").forEach(b => b.onclick = () => { MIX_SHOW = true; va(b.dataset.f, b.dataset.da) });
  if (MIX_SHOW) { MIX_SHOW = false; const h = pan.getBoundingClientRect(); if (h.top < 0 || h.top > innerHeight * .7) pan.scrollIntoView({block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"}) }
  pan.querySelectorAll("[data-choix]").forEach(b => b.onclick = () => b.dataset.choix === "f"
    ? menu(b, "Format", [...theirs.map(x => ({v: x.cle, l: x.nom, sub: subMix(S, x.cle, da.id), on: x.cle === f.cle, c: "vide"})), ...(theirs.length && elsewhere.length ? [null] : []), ...elsewhere.map(x => ({v: x.cle, l: x.nom, sub: S.projets[x.projet]?.nom || x.projet, on: x.cle === f.cle, c: "vide"}))], it => va(it.v, da.id))
    : menu(b, "Art direction", [...cols.map(x => ({v: x.id, l: x.nom, sub: subMix(S, f.cle, x.id), on: x.id === da.id, c: "vide"})), ...(cols.length && others.length ? [null] : []), ...others.map(x => ({v: x.id, l: x.nom, sub: x.projets.map(p => S.projets[p]?.nom || p).join(", "), on: x.id === da.id, c: "vide"}))], it => va(f.cle, it.v)));
  const body = st => ({quoi: "essai", format: f.cle, da: da.id, champs: {statut: st, note: pid}});
  $("#mix-essai").onclick = async ev => { ev.currentTarget.disabled = true; if (!selectedF || !dSel0) history.replaceState(history.state, "", mixAddr(f.cle, da.id, {...(q.projet ? {projet: q.projet} : {}), _tout: everything ? ["da"] : []})); previousHash = location.hash;
    if (!await write(body(e ? "retiré" : "prévu"), {message: e ? "Removed from tests." : "Added to tests.", annuler: body(e ? "prévu" : "retiré")})) { const b = $("#mix-essai"); if (b) b.disabled = false } };
  const de = $("#mix-de");
  if (de) de.onclick = () => {
    const [g, x] = draw_one[Math.floor(Math.random() * draw_one.length)];
    if (LESS.matches) { MIX_SHOW = true; return va(g.cle, x.id) }
    de.disabled = true; const bs = [...document.querySelectorAll(".mix-b.vide")]; let k = 0;
    const step_size = () => { bs.forEach(b => b.classList.remove("roule"));
      if (k++ < 10 && bs.length > 1) { bs[Math.floor(Math.random() * bs.length)].classList.add("roule"); setTimeout(step_size, 55 + k * 14) }
      else { MIX_SHOW = true; va(g.cle, x.id) } };
    step_size();
  };
  wireFlip();
  $("#mix-brief").onclick = () => copyText(mixBrief(S, f, da, c, pid), "Brief copied: paste it to your assistant.");
}
let MIX_SHOW = false;
const subMix = (S, f, da) => { const c = one_cell(S, f, da); return trialOf(S, f, da) ? "to test" : c ? `tried ${plur(c.n, "time")}${c.score == null ? "" : `, score ${nf(c.score)}`}` : "never tried" };
 function mixBrief(S, f, da, c, target) {
  const [pid, fid] = f.cle.split("/"), dp = da.projets[0], fresh = " : ligne à créer avec le même id que dans ";
  return [`Teste le format « ${f.nom_fr} » dans la direction artistique « ${da.nom_fr} ».`, "",
    `Montage et script : format ${fid} de ${pid}/formats.tsv (lire sa description).${f.etapes.length ? ` Étapes : ${f.etapes.join(" > ")}.` : ""}${f.duree ? ` Durée : ${f.duree}.` : ""}`,
    `Référence du montage : ${f.dossier || f.reference || "aucune"}.`,
    `Image : DA ${da.id} de ${dp}/da.tsv.${da.look ? ` ${da.look}` : ""}`,
    `Référence de l'image : ${[...da.dossiers, ...da.visuels].join(", ") || "aucune"}.`,
    c ? `Déjà essayé ${c.n} fois ensemble${c.score == null ? "" : `, score ${c.score}`} : ${c.contenus.slice(0, 3).map(k => k.id).join(", ")}.` : "Jamais essayé ensemble.", "",
    `Le jour où le dossier du contenu est créé, ajouter son id à « contenus » de ${target}/formats.tsv (${fid}${S.formats.some(x => x.cle === `${target}/${fid}`) ? "" : `${fresh}${pid}/formats.tsv`}) et de ${target}/da.tsv (${da.id}${da.projets.includes(target) ? "" : `${fresh}${dp}/da.tsv`}).`].join("\n");
}
async function copyText(t, message) {
  let ok = false;
  try { await navigator.clipboard.writeText(t); ok = true } catch { const a = document.createElement("textarea"); a.value = t; a.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(a); a.select(); try { ok = document.execCommand("copy") } catch {} a.remove() }
  toast(ok ? message : "Copy refused by the browser.", ok ? {} : {erreur: true});
}

 const MUSIC_SOURCES = {generated: ["Generated", "ok"], edit: ["Edit", "idle"], library: ["Library", "idle"], unknown: ["Unknown origin", "warn"]};
const durationText = s => s == null ? "" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
function musicList(m, pid) {
  if (!m.total) return `<div class="card vide">No music in this project yet. Generated tracks go in a <code>musique/</code> folder with their JSON.</div>`;
  const row = e => {
    const [lib, cl] = MUSIC_SOURCES[e.source] || [e.source, "idle"];
    const ou = e.utilise.length > 3 ? `${e.utilise.slice(0, 3).map(esc).join(", ")} +${e.utilise.length - 3}` : e.utilise.map(esc).join(", ");
    const info = e.source === "generated" ? [e.modele.replace(/^google\//, ""), e.cout != null ? dollars(e.cout) : ""] : e.source === "library" ? [e.titre && e.auteur ? `${e.titre}, ${e.auteur}` : e.titre || e.auteur, e.licence] : e.source === "edit" ? [`of ${e.parent}`] : [];
    if (e.versions > 1) info.push(`${e.versions} versions`);
    const detail = e.prompt || e.page ? `<div class="idl-d">${e.prompt ? `<p>${esc(e.prompt)}</p>` : ""}${link(e.page) ? `<small><a href="${esc(link(e.page))}" target="_blank" rel="noopener">Source page ${IC.ext}</a></small>` : ""}</div>` : "";
    return `<div class="mus"><div class="mus-l"><b title="${esc(e.nom)}">${esc(e.nom)}</b>${e.source === "generated" ? "" : `<span class="pill ${cl}">${lib}</span>`}${e.duree ? `<span class="muted">${durationText(e.duree)}</span>` : ""}<span class="muted mus-i">${info.filter(Boolean).map(esc).join(", ")}</span><span class="muted mus-u" title="Used in: ${esc(e.utilise.join(", "))}">${ou}</span></div>
      <audio controls preload="none" src="/audio?p=${encodeURIComponent(pid)}&id=${encodeURIComponent(e.id)}"></audio>${detail ? `<details class="pli-mus"><summary>Prompt</summary>${detail}</details>` : ""}</div>`;
  };
  const gen = m.items.filter(e => e.source === "generated"), others = m.items.filter(e => e.source !== "generated");
  return `<section><div class="head"><h2>Generated <span class="compte-n">${nf(gen.length)}</span></h2>${m.cout != null ? `<span class="muted">${dollars(m.cout)} in total</span>` : ""}</div>${gen.length ? `<div class="card muss">${gen.map(row).join("")}</div>` : `<div class="card vide">No generated track yet.</div>`}</section>
    ${others.length ? `<section><div class="head"><h2>Other tracks <span class="compte-n">${nf(others.length)}</span></h2></div><div class="card muss">${others.map(row).join("")}</div></section>` : ""}`;
}
 function loraList(m, pid) {
  if (!m.items.length) return `<div class="card vide">No LoRA yet. Add a line to commun/lora/loras.tsv.</div>`;
  return m.items.map(l => `<section class="card lora"><div class="head"><h2>${esc(l.nom || l.fichier)}</h2><span class="pill ${/use/i.test(l.statut) ? "ok" : "idle"}">${esc(l.statut || "")}</span></div>
    <dl class="lora-d"><dt>Trigger</dt><dd><code>${esc(l.declencheur)}</code></dd><dt>Model</dt><dd>${esc(l.modele)}</dd><dt>File</dt><dd><code>${esc(l.fichier)}</code>${l.present ? "" : ' <span class="pill warn">Missing</span>'}</dd>
      <dt>Training</dt><dd>${nf(+l.pas)} steps, ${nf(+l.images)} images, ${dollars(+l.cout)}, ${esc(l.date)}</dd></dl>
    ${l.note ? `<p class="muted">${esc(l.note)}</p>` : ""}
    <div class="lora-ex">${l.exemples.map(n => `<a href="/lora-image?p=${encodeURIComponent(pid)}&n=${encodeURIComponent(n)}" target="_blank" rel="noopener"><img loading="lazy" src="/lora-image?p=${encodeURIComponent(pid)}&n=${encodeURIComponent(n)}" alt="${esc(n)}"></a>`).join("")}</div></section>`).join("");
}

 const IDEA_ST = s => /^posted/i.test(s) ? "ok" : /production|script|progress/i.test(s) ? "prog" : /hold|decide|validate/i.test(s) ? "warn" : /^open/i.test(s) ? "bad" : "idle";
function ideaList(m) {
  if (!m.total) return `<div class="card vide">No idea kept yet. Add a line to idees-retenues.tsv in the project folder.</div>`;
  const priority = n => n === "1" ? '<span class="prio p1" title="Priority 1: do first">First</span>' : n === "2" ? '<span class="prio p2" title="Priority 2">Next</span>' : '<span class="prio p3" title="Priority 3: later">Later</span>';
  const row = i => `<details class="idl"><summary>${priority(i.priorite)}<b>${esc(i.titre)}</b><span class="idl-f muted">${esc(i.format)}</span><span class="pill ${IDEA_ST(i.statut)}">${esc(i.statut)}</span>${CHEV}</summary><div class="idl-d"><p>${esc(i.pitch)}</p><small class="muted">${esc(i.source)}${i.doc ? `, <code>${esc(i.doc)}</code>` : ""}</small></div></details>`;
  return m.groupes.map(g => `<section><div class="head"><h2>${esc(g.nom)} <span class="compte-n">${nf(g.items.length)}</span></h2></div><div class="card idls">${g.items.map(row).join("")}</div></section>`).join("");
}

 function catchupCell(c, col) {
  if (c.sans_version) return `<td class="mx-c mx-sans" title="No English version made yet"><span>No EN</span></td>`;
  if (!c.etat) return `<td class="mx-c mx-vide" title="Not posted on ${esc(col.nom)} yet"><span>Not yet</span></td>`;
  const lib = STATE_LABELS[c.etat] || c.etat, when_at = c.date_pub ? shortDate(c.date_pub) + (c.heure_pub ? " " + esc(c.heure_pub) : "") : "";
  const val = c.etat === "publiée" ? (c.vues == null ? "–" : compact(c.vues)) : c.etat === "programmée" ? (c.date_pub ? shortDate(c.date_pub) : "–") : lib;
  const under = c.etat === "publiée" ? (c.vues == null ? "no numbers" : "") : c.etat === "programmée" ? (c.heure_pub || "scheduled") : when_at;
  const t = `${lib}${when_at ? ", " + when_at : ""}${c.vues != null ? `, ${nf(c.vues)} views` : ""}${c.refait ? ", remake " + c.contenu : ""}`;
  const body = `<b>${val}</b>${under || c.refait ? `<small>${esc(under)}${c.refait ? " R" : ""}</small>` : ""}`;
  return `<td class="mx-c mx-${POST_STATE[c.etat] || "idle"}" title="${esc(t)}">${link(c.url) ? `<a href="${esc(link(c.url))}" target="_blank" rel="noopener" data-stop>${body}</a>` : `<span>${body}</span>`}</td>`;
}
function catchupMatrix(everything, hidden_set = false) {
  const nc = everything.colonnes.filter(c => c.masque).length, vis = everything.colonnes.map((c, i) => i).filter(i => hidden_set || !everything.colonnes[i].masque);
  const m = {...everything, colonnes: vis.map(i => everything.colonnes[i]), lignes: everything.lignes.map(l => ({...l, cases: vis.map(i => l.cases[i])}))};
  const t = hidden_set ? everything.total_tout : m.total, fr = m.colonnes.filter(c => c.langue === "fr").length, tot = (t["publiée"] || 0) + (t["programmée"] || 0) + (t.a_faire || 0) || 1;
  const head_part = m.colonnes.map((c, i) => `<th class="mx-h${i === fr ? " mx-sep" : ""}">${iconFor(c.plateforme)}<span title="${esc(c.nom)}">${esc(c.nom)}</span>${i === 0 ? '<small>source</small>' : ""}</th>`).join("");
  const rows_list = m.lignes.map(l => `<tr><th class="mx-ep" scope="row"><div class="mx-l"><span class="mx-n">${l.ordre}</span><div><button type="button" class="mx-t" data-mx="${esc(m.projet + ":" + l.contenu)}" title="Open the content sheet: ${esc(l.titre)}">${esc(shortTitle(l.titre))}</button>${l.en ? `<small>EN ${esc(l.en)}</small>` : ""}</div></div></th>${l.cases.map((c, i) => catchupCell(c, m.colonnes[i]).replace('class="mx-c', i === fr ? 'class="mx-sep mx-c' : 'class="mx-c')).join("")}</tr>`).join("");
  return `<div class="card mx-tete"><div class="av"><div class="av-b" aria-hidden="true"><i class="ok" style="flex:${t["publiée"] || 0}"></i><i class="prog" style="flex:${t["programmée"] || 0}"></i><i class="vide" style="flex:${t.a_faire || 0}"></i></div><div class="av-l"><span><i class="pt ok"></i><b>${nf(t["publiée"])}</b> posted</span><span><i class="pt prog"></i><b>${nf(t["programmée"])}</b> scheduled</span><span><i class="pt vide"></i><b>${nf(t.a_faire)}</b> to do</span><span class="muted">${nf(Math.round(100 * (t["publiée"] || 0) / tot))} % done, best episodes first, R = remake</span>${nc ? `<button type="button" class="btn ghost petit" id="mx-caches" aria-pressed="${hidden_set}">${hidden_set ? "Hide" : "Show"} ${plur(nc, "hidden account")}</button>` : ""}</div></div></div>
    <div class="tab mx" style="--mxn:${m.colonnes.length}"><table class="matrice"><colgroup><col class="mx-col-ep">${m.colonnes.map(() => "<col>").join("")}</colgroup><thead><tr><th class="mx-ep">Episode</th>${fr ? `<th colspan="${fr}" class="mx-g">French</th>` : ""}${m.colonnes.length > fr ? `<th colspan="${m.colonnes.length - fr}" class="mx-g mx-sep">English </th>` : ""}</tr><tr><th class="mx-ep"></th>${head_part}</tr></thead><tbody>${rows_list}</tbody></table></div>`;
}

 const libraryTabs = (cur, q, n, m, under) => { const pj = q.projet ? {projet: q.projet} : {}, l = [[address("contenus", pj), "Videos & carousels", n, cur === "contenus"], [address("publications", pj), "Posts", m, cur === "publications"]];
  return (under ? subTabs : tabsList)(l, "Content and posts") };
 const headerRow = (r, cur, title_text, rightSide = "") => { const p = projectOf(projectFor(r)); return p ? projectHead(p, cur, rightSide) : `<div class="titre"><h1>${title_text}</h1>${rightSide}</div>` };
const accountLabel = (v, d) => v === NONE_VALUE ? "On no account" : (d.noms_comptes[v] || v);
async function contentsView(r) {
  const q = r.q, mode = (q.vue || [store.get("vue", "grille")])[0];
  const d = await api("contenus", {...q, limit: 60, offset: pageOffset(q), _tout: []});
  if (q.projet) await ensureProjects();
  PJ = d.projets; nav("contenus");
  const E = steps("statut", Object.keys(CONTENT_ST), CONTENT_ST, d, q, "contenus", "Content by status");
  const O = outils({vue: "contenus", q, d, projets: projectFor(r) ? false : undefined, place: "Search a title…", garder: ["statut"], lot: true, groupes: [["compte", "Account", v => accountLabel(v, d)], ["plateforme", "Platform", v => v === NONE_VALUE ? "Not posted" : platformLabel(v)], ["type", "Type", typeLab], ["origine", "Origin", v => v === "importé" ? "Imported from the platform" : "Made in our projects"], ["format_video", "Video format", v => v === NONE_VALUE ? "No format" : (d.noms_formats?.[v] || v)]],
    tri: {def: "recent", options: [["recent", "Most recent"], ["gain", "Most views gained (7 d)"], ["vues", "Most viewed (all time)"], ["cout", "Most expensive"], ["titre", "Title (A to Z)"]]},
    vues: {cle: "vue", def: mode, memo: "vue", options: [["grille", "Thumbnails", IC.grille], ["liste", "Table", IC.liste]]}});
  $("#vue").innerHTML = `<div class="page dense">${headerRow(r, "contenus", "Library")}${libraryTabs("contenus", q, d.total, null, !!projectFor(r))}${E.html}${O.html}
    ${d.total ? (mode === "liste" ? contentList(d.items, d) : contentGrid(d.items, d)) : `<div class="card vide">No content matches. <a href="#/content">Show everything</a></div>`}
    ${pager(d, q, "contenus")}</div>`;
  O.brancher(); E.brancher(); wireItems(); clickableRows();
}
const byHand = c => c.statut_manuel ? `<span class="main ic" role="img" aria-label="Status set by hand" title="Status set by hand (automatic: ${esc((CONTENT_ST[c.statut_auto] || [c.statut_auto])[0])})">${PENCIL}</span>` : "";
const cardDate = c => c.statut === "programmée" && c.prevue ? `${shortDate(c.prevue.date)}${c.prevue.heure ? " " + esc(c.prevue.heure) : ""}` : briefDate(c.date_pub || c.date_rendu || c.date);
function contentGrid(items, d) {
  return `<div class="grille">${items.map(c => { const pj = d.projets[c.projet] || {}, pub = c.statut === "publiée";
    return `<div class="item" data-c="${esc(keyOf(c))}">
    <div class="vign">${selectCell(selectContent(c), c.titre)}${vig(c, "vign-i")}${c.importe ? `<span class="importe" title="${esc(IMPORTED_HELP)}" aria-label="Imported">${stroke('<path d="M12 4v10M8 10.5l4 4 4-4M5 19h14"/>')}</span>` : ""}${c.vues != null ? `<div class="vues" title="${nf(c.vues)} views on all its posts">${IC.jouer}${compact(c.vues)}${c.gain7 && c.gain7 < c.vues ? ` <span class="g7" title="Views gained in the last 7 days">+${compact(c.gain7)}</span>` : ""}</div>` : ""}</div>
    <div class="corps"><button type="button" class="t" title="${esc(c.titre)}">${esc(shortTitle(c.titre))}</button>
    <div class="m"><i class="dot" style="--c:${esc(pj.couleur || "var(--mut)")}" title="${esc(pj.nom || c.projet)}, ${esc(typeLab(c.type))}"></i><span class="sr">${esc(pj.nom || c.projet)}, ${esc(typeLab(c.type))}</span>${[...new Set(c.publications || [])].map(iconFor).join("")}<span class="d ${c.statut === "programmée" ? "prog" : ""}">${byHand(c)}${contentStatus(c, pub || c.statut === "programmée")}${pub || c.statut === "programmée" ? cardDate(c) : ""}</span></div></div></div>` }).join("")}</div>`;
}
function contentList(items, d) {
  const cost = items.some(c => c.cout != null);
  return `<div class="tab"><table class="cartes c-contenus"><thead><tr><th></th><th>Title</th><th>Type</th><th>Accounts</th><th class="r">Views</th>${cost ? '<th class="r">Cost</th>' : ""}<th>Date</th><th>Status</th></tr></thead><tbody>${items.map(c => `<tr data-c="${esc(keyOf(c))}" tabindex="0">
    <td class="k-img">${selectCell(selectContent(c), c.titre)}${vig(c, "mini")}</td><td class="k-t">${titleHtml(c.titre, "tt")}<span class="sous"><i class="dot" style="--c:${esc(d.projets[c.projet]?.couleur || "var(--mut)")}"></i>${esc(d.projets[c.projet]?.nom || c.projet)}</span></td>
    <td class="k-type">${esc(typeLab(c.type))}</td><td class="k-cpts" data-l="Accounts" title="${esc((c.comptes || []).map(i => d.noms_comptes[i] || i).join(", "))}">${(c.publications || []).length ? [...new Set(c.publications)].map(iconFor).join(" ") + ` <span class="muted">${(c.comptes || []).map(i => esc(d.noms_comptes[i] || i)).filter((x, i, a) => a.indexOf(x) === i).join(", ")}</span>` : '<span class="muted">–</span>'}</td><td class="r k-n" data-l="Views"><b>${compact(c.vues)}</b>${c.gain7 && c.gain7 < c.vues ? `<small class="up gain" title="Views gained in the last 7 days">+${compact(c.gain7)}</small>` : ""}</td>${cost ? `<td class="r k-n" data-l="Cost">${dollars(c.cout)}</td>` : ""}<td class="k-date nw">${cardDate(c)}</td><td class="nw k-st">${contentStatus(c, c.statut === "publiée" && !c.statut_manuel)}${byHand(c)}</td></tr>`).join("")}</tbody></table></div>`;
}

/* ---------- publications ---------- */
async function postsView(r) {
  const q = r.q;
  const d = await api("publications", {...q, limit: 50, offset: pageOffset(q), _tout: []}), showM = (q.masques || [])[0] === "1";
  if (q.projet) await ensureProjects();
  PJ = d.projets; nav("publications");
  const E = steps("etat", Object.keys(STATE_LABELS), Object.fromEntries(Object.entries(STATE_LABELS).map(([k, l]) => [k, [l, POST_STATE[k]]])), d, q, "publications", "Posts by state");
  const O = outils({vue: "publications", q, d, projets: projectFor(r) ? false : undefined, place: "Search a title or an account…", garder: ["etat", "masques"], lot: true, groupes: [["compte", "Account", v => v === NONE_VALUE ? "Unknown account" : (d.noms_comptes[v] || v)], ["plateforme", "Platform", platformLabel]],
    tri: {def: "postes", options: [["postes", "Latest posted"], ["gain", "Most views gained (7 d)"], ["recent", "Latest date (scheduled first)"], ["vues", "Most viewed"], ["likes", "Most liked"], ["partages", "Most shared"], ["favoris", "Most saved"], ["releve", "Oldest update"]]},
    bascules: d.nb_masquees || showM ? [{l: "Posts of hidden accounts", n: d.nb_masquees, on: showM, go: () => goTo("publications", {...q, masques: showM ? [] : ["1"], offset: []})}] : []});
  $("#vue").innerHTML = `<div class="page dense">${headerRow(r, "contenus", "Library")}${libraryTabs("publications", q, null, d.total, !!projectFor(r))}${E.html}${O.html}
    ${d.total ? postTable(d.items, true, d.noms_comptes, d.masques) : `<div class="card vide">No post matches. <a href="#/posts">Show everything</a></div>`}
    ${pager(d, q, "publications")}</div>`;
  O.brancher(); E.brancher(); wireItems(); clickableRows();
}
const STATUS_LABELS = {vues: "Views", likes: "Likes", commentaires: "Comments", favoris: "Saves", partages: "Shares"};
function postTable(items, withAccount, names_list = {}, hidden_list = []) {
  const cache = new Set(hidden_list);
  if (!items.length) return `<div class="card vide">No post recorded.</div>`;
  const cols = ["vues", "likes", "commentaires", "partages", "favoris"].filter(k => k === "vues" || items.some(p => p[k] != null)), mx = Math.max(1, ...items.map(p => p.vues || 0));
  const several = new Set(items.map(p => p.projet)).size > 1;
  const stale = p => p.etat === "publiée" && p.date_releve && (Date.now() - new Date(p.date_releve + "T12:00:00")) / 864e5 > 7;
  return `<div class="tab"><table class="cartes c-pubs${withAccount ? "" : " sans-compte"}" style="--nc:${cols.length}"><thead><tr><th></th><th>Content</th>${withAccount ? "<th>Account</th>" : ""}<th>Posted</th>${cols.map(k => `<th class="r">${STATUS_LABELS[k]}</th>`).join("")}<th></th></tr></thead><tbody>${items.map(p => `<tr data-c="${esc(p.projet + ":" + p.contenu)}" tabindex="0">
    <td class="k-img">${p.compte_id ? selectCell({t: "pub", k: [p.projet, p.contenu, p.compte_id, p.plateforme].join("|"), p: {projet: p.projet, contenu: p.contenu, compte_id: p.compte_id, plateforme: p.plateforme}, v: p.auto ? "programmée" : p.etat}, p.titre) : ""}${vig(p, "mini")}</td>
    <td class="k-t">${titleHtml(p.titre, "tt")}${several || (withAccount && !projectFor(route())) ? `<span class="sous"><i class="dot" style="--c:${projectColor(p.projet)}"></i>${esc(PJ[p.projet]?.nom || p.projet)}</span>` : ""}</td>
    ${withAccount ? `<td class="k-cpt">${p.compte_id ? `<a class="plat" href="#/account/${encodeURIComponent(p.compte_id)}" data-stop>${iconFor(p.plateforme)}${esc(names_list[p.compte_id] || p.compte_id)}</a>${cache.has(p.compte_id) ? ' <span class="pill idle">Hidden account</span>' : ""}` : `<span class="plat">${iconFor(p.plateforme)}${esc(p.compte || "?")}</span> <span class="pill warn">unknown</span>`}</td>` : ""}
    <td class="nw k-date"><span class="k-dl">${p.etat === "publiée" ? postState(p, true) : ""}${briefDate(p.date_pub)}${p.heure_pub ? ` <span class="muted">${esc(p.heure_pub)}</span>` : ""}</span>${p.etat === "publiée" ? "" : `<span class="k-etat">${postState(p)}</span>`}${stale(p) ? `<small class="vieux" title="Numbers last read on ${formatDate(p.date_releve)}">numbers from ${shortDate(p.date_releve)}</small>` : p.etat === "publiée" && !p.date_releve ? '<small class="muted">no numbers yet</small>' : ""}</td>
    ${cols.map(k => { const d = (p.dates_stats || {})[k], vx = d && p.date_releve && d < p.date_releve; return `<td class="r k-n${vx ? " muted" : ""}" data-l="${STATUS_LABELS[k]}"${vx ? ` title="Number from ${esc(formatDate(d))}, older than the others" data-vx="${esc(shortDate(d))}"` : p.date_releve ? ` title="Numbers as of ${esc(formatDate(p.date_releve))}"` : ""}>${k === "vues" && !vx ? `<b>${nf(p[k])}</b>` : nf(p[k])}${vx ? "*" : ""}${k === "vues" ? `${p.gain7 && p.gain7 < p.vues ? `<small class="up gain" title="Views gained in the last 7 days">+${compact(p.gain7)}</small>` : ""}${p.vues ? `<span class="gbar"><i style="width:${(p.vues / mx * 100).toFixed(1)}%;--c:${projectColor(p.projet)}"></i></span>` : ""}` : ""}</td>`; }).join("")}
    <td class="k-ouv">${link(p.url) ? `<a class="ib" href="${esc(link(p.url))}" target="_blank" rel="noopener" data-stop title="View the post on ${esc(platformLabel(p.plateforme))}" aria-label="View the post on ${esc(platformLabel(p.plateforme))}">${IC.sortir}</a>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
}

const SEL = new Map(); let SELECT_VIEW = "", LAST_SELECTED = null;
const BATCH_MAX = 250;
const selectionKey = r => r.vue + "/" + r.id + "?" + JSON.stringify(Object.fromEntries(Object.entries(r.q).filter(([k]) => k !== "offset").sort()));
const selectContent = c => ({t: "contenu", k: c.projet + ":" + c.id, projet: c.projet, contenu: c.id, v: c.statut, auto: c.statut_auto, manuel: !!c.statut_manuel});
const selectCell = (o, title_text) => `<label class="sel" data-stop title="Select for a batch change"><input type="checkbox" data-sel="${esc(JSON.stringify(o))}" ${SEL.has(o.t + o.k) ? "checked" : ""} aria-label="Select ${esc(title_text || o.k)}"></label>`;
function wireSelection() {
  const v = selectionKey(route()); if (v !== SELECT_VIEW) { SEL.clear(); SELECT_VIEW = v }
  const cs = [...document.querySelectorAll("#vue [data-sel]")];
  cs.forEach((x, i) => { const o = JSON.parse(x.dataset.sel); x.checked = SEL.has(o.t + o.k); x.closest(".item,tr")?.classList.toggle("choisi", x.checked);
    x.onclick = e => {
      e.stopPropagation();
      const range = e.shiftKey && LAST_SELECTED != null ? cs.slice(Math.min(LAST_SELECTED, i), Math.max(LAST_SELECTED, i) + 1) : [x];
      range.forEach(y => { const p = JSON.parse(y.dataset.sel); y.checked = x.checked; y.closest(".item,tr")?.classList.toggle("choisi", x.checked); x.checked ? SEL.set(p.t + p.k, p) : SEL.delete(p.t + p.k) });
      LAST_SELECTED = i; batchBar();
    } });
  batchBar();
}
function batchBar() {
  let b = $("#lot");
  $("#vue").classList.toggle("avec-sel", SEL.size > 0 || SELECT_MODE);
  if (!SEL.size) { b?.remove(); return }
  if (!b) { b = document.createElement("div"); b.id = "lot"; b.setAttribute("role", "region"); b.setAttribute("aria-label", "Batch change") }
  const ici = document.querySelector("#vue .outils") || document.querySelector("#vue .titre");
  if (ici && b.previousElementSibling !== ici) ici.after(b); else if (!ici && !b.isConnected) document.body.appendChild(b);
  const items = [...SEL.values()], posts_list = items.every(x => x.t === "pub"), blend = !posts_list && items.some(x => x.t === "pub"), too_much = items.length > BATCH_MAX;
  const nPage = document.querySelectorAll("#vue [data-sel]").length;
  b.innerHTML = `<span class="lot-n" role="status"><b>${nf(SEL.size)}</b> selected</span>
    ${blend ? `<span class="lot-av">Content and posts mixed: tick only one kind</span>` : too_much ? `<span class="lot-av">${nf(BATCH_MAX)} at most at once</span>` : `<button type="button" class="btn pri" id="lot-ch">${posts_list ? "Set state" : "Set status"}${CHEV}</button>`}
    ${nPage > SEL.size ? `<button type="button" class="btn" id="lot-tout" title="Select all ${nf(nPage)} items on this page">All ${nf(nPage)}</button>` : ""}
    <button type="button" class="btn ghost" id="lot-rien">Clear</button>`;
  $("#lot-rien").onclick = () => { SEL.clear(); endSelection(); wireSelection() };
  const t = $("#lot-tout"); if (t) t.onclick = () => { document.querySelectorAll("#vue [data-sel]").forEach(y => { const p = JSON.parse(y.dataset.sel); SEL.set(p.t + p.k, p) }); wireSelection() };
  if ($("#lot-ch")) $("#lot-ch").onclick = e => {
    const anc = e.currentTarget;
    if (posts_list) return menu(anc, `State of ${plur(items.length, "post")}`, POST_ORDER.map(([s, sub]) => ({v: s, l: stateLabel(s), c: POST_STATE[s], sub})), it => batch(
      items.map(x => ({quoi: "publication", ...x.p, champs: {etat: it.v}})), items.filter(x => x.v).map(x => ({quoi: "publication", ...x.p, champs: {etat: x.v}})), `${plur(items.length, "post")} set to ${it.l.toLowerCase()}.`));
    menu(anc, `Status of ${plur(items.length, "content", "content")}`, [{v: "auto", l: "Automatic", sub: "Follows the files and the posts", c: "idle"}, null, ...CONTENT_ORDER.map(([s, sub]) => ({v: s, l: CONTENT_ST[s][0], c: CONTENT_ST[s][1], sub}))], it => batch(
      items.map(x => ({quoi: "contenu", projet: x.projet, contenu: x.contenu, champs: {statut: it.v}})), items.map(x => ({quoi: "contenu", projet: x.projet, contenu: x.contenu, champs: {statut: x.manuel ? x.v : "auto"}})),
      `${plur(items.length, "content", "content")} set to ${it.v === "auto" ? "automatic status" : it.l}.${["abandonnée", "retirée"].includes(it.v) && items.some(x => x.v === "programmée") ? ` ${plur(items.filter(x => x.v === "programmée").length, "of them still has", "of them still have")} posts scheduled: cancel them in Posts.` : ""}`));
  };
}
async function batch(changes, before, message) {
  const btn = $("#lot-ch"); if (btn) { btn.disabled = true; btn.innerHTML = `Saving ${nf(changes.length)}…` }
  const ok = await write({quoi: "lot", changements:changes}, {message, annuler: before.length ? {quoi: "lot", changements: before} : null});
  if (ok) { SEL.clear(); endSelection(); wireSelection() } else if (btn) batchBar();
}
const endSelection = () => { SELECT_MODE = false; const b = $("#o-sel"); if (b) { b.classList.remove("on"); b.setAttribute("aria-pressed", "false") } };
addEventListener("keydown", e => { if (e.key === "Escape" && (SELECT_MODE || SEL.size) && !$("#menu") && !document.querySelector("dialog[open]") && !saisie(document.activeElement)) { SEL.clear(); endSelection(); wireSelection() } });

 function wireItems() {
  wireSelection();
  document.querySelectorAll("#vue [data-c]").forEach(el => {
    el.onclick = e => { if (e.target.closest("[data-stop]")) return; const x = SELECT_MODE && el.querySelector("[data-sel]"); if (x) return x.click(); open_it(el.dataset.c) };
    if (el.tagName === "TR") el.onkeydown = e => { if (e.target === el && e.key === "Enter") { e.preventDefault(); open_it(el.dataset.c) } };
  });
}
function clickableRows() {
  document.querySelectorAll("#vue tr[data-go]").forEach(tr => {
    tr.onclick = e => { if (e.target.closest("a,button")) return; location.hash = tr.dataset.go };
    tr.onkeydown = e => { if (e.target === tr && e.key === "Enter") { e.preventDefault(); location.hash = tr.dataset.go } };
  });
}
async function open_it(k, refresh) {
  closeMenu();
  let d; try { d = await api("contenu", {c: k}) } catch { return }
  if (refresh && (!$("#fiche").open || SHEET !== k)) return;
  SHEET = k;
  const c = d.contenu, pj = d.projet || {}, names_list = d.noms_comptes, ck = encodeURIComponent(k);
  const media = !c.rendu ? `<div class="muted" style="padding:40px;text-align:center">No render yet</div>` : c.rendu.endsWith(".mp4") ? `<video controls preload="metadata" playsinline poster="/miniature?c=${ck}" src="/media?c=${ck}"></video>` : `<img alt="" src="/media?c=${ck}">`;
  const stale = (p, k) => { const d = (p.dates_stats || {})[k]; return d && p.date_releve && d < p.date_releve ? d : ""; };
  const stat = (l, v, p, k) => v == null ? "" : `<span>${l} <b>${nf(v)}</b>${stale(p, k) ? ` <span class="muted">from ${shortDate(stale(p, k))}</span>` : ""}</span>`;
  $("#fiche").innerHTML = `<button class="btn ghost fermer" aria-label="Close">${IC.non}</button><div class="fiche"><div class="media">${media}</div><div class="info">
    <div style="display:flex;gap:8px;align-items:center;font-size:13px;color:var(--mut);flex-wrap:wrap"><i class="dot" style="--c:${esc(pj.couleur || "var(--mut)")}"></i>${esc(pj.nom || c.projet)}, ${esc(typeLab(c.type))}, Status ${contentStatus(c)}${c.statut_manuel ? `<span class="main" title="Automatic: ${esc((CONTENT_ST[c.statut_auto] || [c.statut_auto])[0])}">by hand</span>` : ""}</div>
    <div class="titre-ed" id="titre-ed"><h2>${esc(c.titre)}</h2><button type="button" class="btn ghost petit" id="renommer" title="Change the title shown on the board (the file does not change)">${PENCIL}<span>Rename</span></button></div>
    ${c.titre_manuel ? `<div class="muted" style="font-size:12.5px">File title: ${esc(c.titre_auto)}</div>` : ""}
    <div class="note-ed" id="note-ed">${c.note ? `<p class="note-c">${esc(c.note)}</p>` : ""}<button type="button" class="btn ghost petit" id="noter">${PENCIL}<span>${c.note ? "Edit note" : "Add a note"}</span></button></div>
    <h3 class="f-h">Posts</h3>
    <div class="pubs">${d.publications.length ? d.publications.map(p => `<div class="pub"><div class="l1">${iconFor(p.plateforme)}${p.compte_id ? `<a href="#/account/${encodeURIComponent(p.compte_id)}" data-fermer>${esc(names_list[p.compte_id] || p.compte_id)}</a>` : esc(p.compte)} ${postState(p)}${link(p.url) ? ` <a href="${esc(link(p.url))}" target="_blank" rel="noopener" style="margin-left:auto" title="View the post on ${esc(platformLabel(p.plateforme))}"><span class="hors-tel">Open</span><span class="sur-tel">View on ${esc(platformLabel(p.plateforme))}</span> ${IC.ext}</a>` : ""}</div>
      <div class="stats">${stat("Views", p.vues, p, "vues")}${stat("Likes", p.likes, p, "likes")}${stat("Comments", p.commentaires, p, "commentaires")}${stat("Saves", p.favoris, p, "favoris")}${stat("Shares", p.partages, p, "partages")}${stat("Followers gained", p.abonnes, p, "abonnes")}</div>
      <div class="muted f-q" title="Source: ${esc(srcLab(p.source))}">${postWhen(p)}${p.auto ? " (scheduled, switched to live at the planned time)" : ""}${p.date_releve ? `, numbers as of ${formatDate(p.date_releve)}` : ", numbers not updated yet"}</div>${p.note ? `<div class="muted f-q">${esc(p.note)}</div>` : ""}</div>`).join("") : `<div class="muted" style="font-size:13.5px">Not posted yet.</div>`}</div>
    ${d.scripts && d.scripts.length ? `<div class="f-scr">${d.scripts.map(x => `<a class="btn petit" href="${address("script", {}, x.id)}" data-fermer title="${esc(x.nom)}">${ICN.scripts}Script ${SCRIPT_LANGS[x.langue] || x.langue} <span class="muted">${nf(x.mots)} words</span></a>`).join("")}</div>` : ""}
    <details class="f-plus"><summary>File details</summary><dl><dt>Folder</dt><dd>${c.dossier ? `<code>${esc(c.dossier)}</code>` : `<span class="muted">${IMPORTED_HELP}${c.source_import ? ` Source: ${esc(srcLab(c.source_import))}.` : ""}</span>`}</dd><dt>Render</dt><dd>${c.rendu ? `<code>${esc(c.rendu)}</code>` : "–"}${c.nb_rendus > 1 ? ` <span class="muted">(${c.nb_rendus} versions)</span>` : ""}</dd>
      <dt>Started on</dt><dd>${formatDate(c.date)}</dd>${c.cout != null ? `<dt>Spent</dt><dd>${dollars(c.cout)}</dd>` : ""}${c.duree ? `<dt>Planned length</dt><dd>${esc(c.duree)} s</dd>` : ""}${c.format ? `<dt>Format</dt><dd>${esc(formatLabel(c.format))}</dd>` : ""}</dl></details></div></div>`;
  $("#fiche").querySelector(".fermer").onclick = () => $("#fiche").close();
  $("#fiche").querySelectorAll("[data-fermer]").forEach(a => a.addEventListener("click", () => $("#fiche").close()));
  const [project, ...rr] = k.split(":"), content_item = rr.join(":");
  $("#renommer").onclick = () => editText($("#titre-ed"), c.titre_manuel ? c.titre : "", c.titre_auto, false, v => write({quoi: "contenu", projet:project, contenu:content_item, champs: {titre: v}},
    {message: v ? "Title changed." : "File title restored.", annuler: {quoi: "contenu", projet:project, contenu:content_item, champs: {titre: c.titre_manuel ? c.titre : ""}}}));
  $("#noter").onclick = () => editText($("#note-ed"), c.note || "", "E.g. redo with other music", true, v => write({quoi: "contenu", projet:project, contenu:content_item, champs: {note: v}},
    {message: v ? "Note saved." : "Note removed.", annuler: {quoi: "contenu", projet:project, contenu:content_item, champs: {note: c.note || ""}}}));
  if (!$("#fiche").open) {
    if (history.state?.fiche !== k) { const i = fresh_one(); NAVH.set("y:" + i, Math.round(scrollY)); NAVH.set("de:" + i, NAV_I); NAVH.set("t:" + i, NAVH.get("t:" + NAV_I) || "Back"); history.pushState({i, fiche: k}, "", location.href); NAV_I = i }
    $("#fiche").showModal(); $("#fiche").focus();
  }
}
function editText(zone, value_item, place, long, record) {
  zone.innerHTML = `<form class="form-ligne">${long ? `<textarea rows="3" placeholder="${esc(place)}" enterkeyhint="done">${esc(value_item)}</textarea>` : `<input value="${esc(value_item)}" placeholder="${esc(place)}" enterkeyhint="done">`}<div class="boutons"><button type="button" class="btn ghost">Cancel</button><button type="submit" class="btn pri">Save</button></div></form>`;
  const f = zone.querySelector("form"), ch = f.querySelector("input,textarea");
  ch.focus(); ch.setSelectionRange?.(ch.value.length, ch.value.length);
  const cancel = () => open_it(SHEET);
  f.querySelector(".ghost").onclick = cancel;
  ch.onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel() } else if (e.key === "Enter" && long) { e.preventDefault(); f.requestSubmit() } };
  if (long) ch.oninput = () => { if (/[\r\n]/.test(ch.value)) ch.value = ch.value.replace(/\s*[\r\n]+\s*/g, " ") };
  f.onsubmit = e => { e.preventDefault(); const v = ch.value.trim(); if (v === value_item.trim()) return cancel(); record(v) };
}
$("#fiche").addEventListener("click", e => { if (e.target === $("#fiche")) $("#fiche").close() });
$("#fiche").addEventListener("close", () => { const v = $("#fiche video"); if (v) v.pause(); SHEET = null; closeMenu();
  const byNav = CLOSED_NAV; CLOSED_NAV = false;
  if (!byNav && history.state?.fiche) history.back() });

 const LEVELS = {"vérifié": ["Verified", "ok", "Written on an official platform page, cited"], "annoncé": ["Reported", "run", "Reported by practitioners (Reddit, X, forums), dated"],
  "disputé": ["Disputed", "warn", "The sources contradict each other"], "déduit": ["Inferred", "idle", "Reasoning from the sources"], "déduction": ["Inference", "idle", "Reasoning from the sources"],
  "estimé": ["Estimated", "idle", "Technical reasoning, no platform source"], "non trouvé": ["Not found", "idle", "Looked for, absent from the sources"], "non vérifié": ["Not verified", "warn", "Not confirmed on an official page"]};
// the guides are written in English now : the same markers, in English, give the same pills
Object.entries({verified: "vérifié", reported: "annoncé", disputed: "disputé", inferred: "déduit", inference: "déduction", estimated: "estimé", "not found": "non trouvé", "not verified": "non vérifié"}).forEach(([en, fr]) => { LEVELS[en] = LEVELS[fr] });
const FAQ = BOARD.faq || [];   // [["guide id", "question"], ...] shown above the guides
const WHAT_TO_DO = {
  probleme: "restrictions-et-recours", doublon: "originalite", rythme: "compte-neuf", dormant: "compte-neuf",
  "en chauffe": "compte-neuf", "non recommandable": "post-a-zero-vue", restreint: "restrictions-et-recours", banni: "restrictions-et-recours", suspendu: "restrictions-et-recours"};
const whatToDo = k => WHAT_TO_DO[k] ? `<a class="qf" href="#/guide/${WHAT_TO_DO[k]}" title="Open the guide that explains what to do">What to do?</a>` : "";
const slug = t => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/<[^>]+>/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60);
const minutes = words => Math.max(1, Math.round((words || 0) / 200));
const plats = ps => (ps || []).map(p => iconFor(p)).join("");
let MD = null, MDctx = {liens: {}, fichier: ""};
function renderMd(src, ctx) {
  MDctx = ctx;
  if (!MD) {
    MD = new marked.Marked({gfm: true, breaks: false});
    MD.use({extensions: [{name: "vo", level: "inline",
      start(s) { const i = s.search(/\((?:VO :|Original:)/); return i < 0 ? undefined : i },
      tokenizer(s) { const m = /^\((?:VO :|Original:)\s*«([^»]*)»([^()]*)\)/.exec(s); if (m) return {type: "vo", raw: m[0], text: m[1].replace(/\s+/g, " ").trim(), reste: m[2].replace(/^\s*,\s*/, "").trim()} },
      renderer(t) { return `<button class="vo" type="button" aria-expanded="false" title="Show the original quote">Quote</button><span class="vo-txt" lang="en" hidden>« ${esc(t.text)} »</span>${t.reste ? ` (${esc(t.reste)})` : ""}` }}],
      renderer: {
        html(h) { return esc(typeof h === "string" ? h : h.text || "") },
        strong(t) { const k = t.replace(/<[^>]+>/g, "").trim().toLowerCase(); const n = LEVELS[k]; return n ? `<span class="pill niv ${n[1]}" title="${n[2]}">${n[0]}</span>` : `<strong>${t}</strong>` },
        heading(t, niveau) { return `<h${niveau} id="s-${slug(t)}">${t}</h${niveau}>` },
        table(h, b) { return `<div class="md-tab"><table><thead>${h}</thead><tbody>${b}</tbody></table></div>` },
        link(href, title_text, text_value) {
          href = String(href || "");
          if (/^https?:\/\//i.test(href)) return `<a href="${esc(href)}" target="_blank" rel="noopener">${text_value}</a>`;
          const clean_one = href.replace(/^\.\//, "").split("#")[0];
          if (MDctx.liens[clean_one]) return `<a href="#/guide/${encodeURIComponent(MDctx.liens[clean_one])}">${text_value}</a>`;
          if (!BOARD.docsUrl) return text_value;   // nowhere to open a local source file: plain text rather than a dead link
          const base = BOARD.docsUrl + MDctx.fichier.replace(/[^/]*$/, "");
          return `<a href="${esc(new URL(href, base).href)}" target="_blank" rel="noopener" title="Open the source">${text_value}</a>`;
        }}});
  }
  return MD.parse(src.replace(/^#\s+.+\n+/, ""));
}
function highlight(txt, q) {
  txt = String(txt ?? "");
  const words = (q || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().split(/\s+/).filter(m => m.length > 1);
  if (!words.length) return esc(txt);
  const missing_ids = [...txt].map(c => c.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()).join("");
  if (missing_ids.length !== txt.length) return esc(txt);
  const marks = [];
  words.forEach(m => { let i = missing_ids.indexOf(m); while (i >= 0) { marks.push([i, i + m.length]); i = missing_ids.indexOf(m, i + m.length) } });
  marks.sort((a, b) => a[0] - b[0]);
  let out = "", pos = 0;
  marks.forEach(([a, b]) => { if (a >= pos) { out += esc(txt.slice(pos, a)) + "<mark>" + esc(txt.slice(a, b)) + "</mark>"; pos = b } });
  return out + esc(txt.slice(pos));
}
 function guideRow(g, q) {
  return `<a class="gl" href="#/guide/${encodeURIComponent(g.id)}"><span class="gl-t"><b>${highlight(g.titre, q)}</b>${g.resume ? `<span class="gl-d"${q ? "" : ` title="${esc(g.resume)}"`}>${highlight(g.resume, q)}</span>` : ""}${(g.extraits || []).map(x => `<span class="extrait">${highlight(x, q)}</span>`).join("")}</span><span class="plats-ico">${plats(g.plateformes)}</span><span class="gl-m muted">${minutes(g.mots)} min</span></a>`;
}
async function guidesView(r) {
  const q = r.q, txt = (q.q || [])[0] || "";
  const d = await api("guides", q);
  nav("guides");
  const O = outils({vue: "guides", q, d, place: "Search the guides…", projets: false, groupes: [["plateforme", "Platform", platformLabel]]});
  const byTheme = d.themes.map(t => ({t, gs: d.guides.filter(g => g.theme === t.id)})).filter(x => x.gs.length);
  const body = !d.guides.length ? `<div class="card vide">No guide matches${txt ? ` "${esc(txt)}"` : ""}. <a href="#/guides">Show all</a></div>`
    : txt ? `<div class="res-n muted">${plur(d.guides.length, "guide")}, most relevant first</div><div class="card gls">${d.guides.map(g => guideRow(g, txt)).join("")}</div>`
    : `<div class="themes">${byTheme.map(({t, gs}) => `<section class="card theme-g"><h2 title="${esc(t.description || "")}">${esc(t.nom)}</h2><div class="gls">${gs.map(g => guideRow(g)).join("")}</div></section>`).join("")}</div>`;
  const faq = txt || q.plateforme ? "" : `<div class="faq">${FAQ.map(([id, l]) => `<a class="faq-q" href="#/guide/${id}">${esc(l)}</a>`).join("")}</div>`;
  $("#vue").innerHTML = `<div class="page dense"><div class="titre"><h1>Guides</h1><div class="actions">${isDate(d.date) ? `<span class="muted petit-t">Research of ${formatDate(d.date)}</span>` : ""}<details class="intro intro-text"><summary title="Levels of evidence" aria-label="Levels of evidence">${IC.info}<span>Evidence levels</span></summary><div><b>Levels of evidence</b><div class="legende-niv">${Object.entries(LEVELS).filter(([k]) => ["vérifié", "annoncé", "disputé", "déduit", "non trouvé"].includes(k)).map(([, [l, c, t]]) => `<span><span class="pill niv ${c}">${l}</span> ${t[0].toLowerCase() + t.slice(1)}</span>`).join("")}</div></div></details></div></div>
    ${O.html}${faq}${body}</div>`;
  O.brancher();
}
async function guideView(r) {
  let g; try { g = await api("guide", {id: r.id}) } catch (e) { if (e.message !== "not found") throw e; $("#vue").innerHTML = `<div class="page dense"><div class="fil"><a href="#/guides">Guides</a></div><div class="card vide">Guide not found: ${esc(r.id)}. <a href="#/guides">See all guides</a></div></div>`; return }
  nav("guide"); GT = g.titre;
  const vo = store.get("guides-vo", false);
  const html = renderMd(g.md, {liens: g.liens, fichier: g.fichier});
  const neighbor = (x, direction) => x ? `<a class="card hoverable voisin ${direction}" href="#/guide/${encodeURIComponent(x.id)}"><span class="muted">${direction === "prec" ? `${IC.gauche} Previous` : `Next ${IC.droite}`}</span><b>${esc(x.titre)}</b></a>` : "<span></span>";
  $("#vue").innerHTML = `<div class="page guide-page">
    <div class="fil"><a href="#/guides">Guides</a><span class="fil-sep" aria-hidden="true">/</span><a href="#/guides">${esc(g.theme_nom)}</a></div>
    <div class="titre"><div><h1>${esc(g.titre)}</h1><div class="sub guide-meta"><span class="plats-ico">${plats(g.plateformes)}</span><span>${minutes(g.mots)} min read</span>${isDate(g.date) ? `<span>Research of ${formatDate(g.date)}</span>` : ""}${/^https?:/.test(g.github) ? `<a href="${esc(g.github)}" target="_blank" rel="noopener">View the source file ${IC.ext}</a>` : ""}</div></div>
      <div class="guide-actions"><input type="search" id="gq" placeholder="Search the guides" aria-label="Search the guides" enterkeyhint="search" autocomplete="off" autocapitalize="off" spellcheck="false"><label class="bascule" title="Show every original quote in English"><input type="checkbox" id="vo-tout" ${vo ? "checked" : ""}> Original quotes</label></div></div>
    <div class="guide-corps">
      <aside class="toc" id="toc"></aside>
      <article class="card md ${vo ? "vo-ouvert" : ""}" id="md">${html}</article>
    </div>
    <div class="voisins">${neighbor(g.precedent, "prec")}${neighbor(g.suivant, "suiv")}</div></div>`;
  const art = $("#md"), titles = [...art.querySelectorAll("h2, h3")];
  const sectionLink = h => address("guide", {s: h.id.slice(2)}, r.id);
  $("#toc").innerHTML = titles.length > 1 ? `<details class="toc-det" ${matchMedia("(min-width: 1101px)").matches ? "open" : ""}><summary>Contents</summary><nav>${titles.map(h => `<a href="${sectionLink(h)}" data-s="${h.id}" class="${h.tagName === "H3" ? "n3" : ""}">${esc(titleText(h))}</a>`).join("")}</nav></details>` : "";
  if (titles.length < 2) { $("#toc").hidden = true; $(".guide-corps").classList.add("sans-toc") }
  const goTo_ = id => { const h = document.getElementById(id); if (h) h.scrollIntoView({behavior: "smooth", block: "start"}) };
  $("#toc").querySelectorAll("a[data-s]").forEach(a => a.onclick = e => { e.preventDefault(); history.replaceState(history.state, "", a.getAttribute("href")); previousHash = location.hash; goTo_(a.dataset.s) });
  art.querySelectorAll("button.vo").forEach(b => b.onclick = () => { const s = b.nextElementSibling; const opened = s.hidden; s.hidden = !opened; b.setAttribute("aria-expanded", opened) });
  $("#gq").onkeydown = e => { if (e.key === "Enter" && e.target.value.trim()) { e.target.blur(); goTo("guides", {q: [e.target.value.trim()]}) } };
  $("#vo-tout").onchange = e => { store.set("guides-vo", e.target.checked); art.classList.toggle("vo-ouvert", e.target.checked) };
  const s = (r.q.s || [])[0]; if (s) setTimeout(() => goTo_("s-" + s), 60);
  if (titles.length > 1 && "IntersectionObserver" in window) {
    const links = Object.fromEntries([...$("#toc").querySelectorAll("a[data-s]")].map(a => [a.dataset.s, a])), seen = new Set();
    const obs = new IntersectionObserver(es => { es.forEach(e => e.isIntersecting ? seen.add(e.target.id) : seen.delete(e.target.id)); const cur = titles.find(h => seen.has(h.id)); if (cur) { Object.values(links).forEach(a => a.classList.remove("on")); links[cur.id]?.classList.add("on") } }, {rootMargin: "0px 0px -70% 0px"});
    titles.forEach(h => obs.observe(h));
  }
}
let GT = "";
const titleText = h => { const c = h.cloneNode(true); c.querySelectorAll(".vo, .vo-txt").forEach(x => x.remove()); return c.textContent.replace(/\s+/g, " ").trim() };

 async function settingsView() {
  const d = await api("reglages"); nav("reglages");
  const pj = [...d.projets].sort((a, b) => a.masque - b.masque);
  const row = p => `<div class="rg ${p.masque ? "cache" : ""}"><i class="dot" style="--c:${esc(p.couleur || "var(--mut)")}"></i><b>${esc(p.nom)}</b><span class="rg-n muted">${plur(p.comptes, "account")}, ${nf(p.contenus)} content, ${plur(p.posts, "post")}</span>${p.statut !== "actif" ? pill(PROJECT_STATUS_ST, p.statut) : ""}${projectCommentButton(p)}${projectHideButton(p, p.masque ? "<span>Show</span>" : "<span>Hide</span>")}</div>`;
  $("#vue").innerHTML = `<div class="page dense etroite"><div class="titre"><h1>Settings</h1></div>
    <section><div class="head"><h2 title="A hidden project leaves the whole board: accounts, emails, content, posts, numbers, alerts">Projects</h2></div><div class="card rgs">${pj.map(row).join("")}</div></section>
    <section><div class="head"><h2 title="Out of the lists and the numbers, still in the risk alerts">Hidden accounts <span class="compte-n">${nf(d.comptes_masques.length)}</span></h2></div>
      ${d.comptes_masques.length ? `<div class="card rgs">${d.comptes_masques.map(c => `<div class="rg">${iconFor(c.plateforme)}<a href="#/account/${encodeURIComponent(c.id)}"><b>${esc(c.identifiant)}</b></a><span class="rg-n"></span>${hideButton({...c, masque: true}, "<span>Show</span>")}</div>`).join("")}</div>` : `<div class="card vide">No hidden account.</div>`}</section>
    <section><div class="head"><h2 title="Comments not read, no reply drafted. Switch a whole project off in the list above, one account on its page">Accounts with comments off <span class="compte-n">${nf(d.comptes_sans_commentaires.length)}</span></h2></div>
      ${d.comptes_sans_commentaires.length ? `<div class="card rgs">${d.comptes_sans_commentaires.map(c => `<div class="rg">${iconFor(c.plateforme)}<a href="#/account/${encodeURIComponent(c.id)}"><b>${esc(c.identifiant)}</b></a><span class="rg-n"></span>${accountCommentButton(c, "Switch on")}</div>`).join("")}</div>` : `<div class="card vide">Every account reads its comments.</div>`}</section>
    <section><div class="card rgs"><div class="rg">${ICN.guides}<a href="#/guides"><b>Guides</b></a><span class="rg-n muted">Your Markdown guides</span></div></div></section></div>`;
}

 const SCRIPT_FORMATS = {revue: "Review text", json: "Production JSON", texte: "Plain text"};
const SCRIPT_LANGS = {fr: "French", en: "English"};
const SCRIPT_FLAGS = {avis: ["Notes for the assistant", "run"], tiret: ["Em dash", "warn"], long: ["Too long for a short", "bad"], replique: ["Line or sentence too long", "warn"]};
const FLAG_HELP = {avis: "Notes you left for the assistant in this text", tiret: "An em dash is not allowed in texts that others read", long: "Longer than the short-video limit once spoken", replique: "Shorts: a line of more than 60 words. Long videos: a sentence of more than 35 words. Hard to follow by ear"};
const mmss = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const scriptWhen = t => { const s = Math.max(0, Date.now() / 1e3 - t); return s < 90 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : s < 172800 ? "yesterday" : s < 30 * 864e2 ? `${Math.round(s / 864e2)} days ago` : formatDate(localDay(t * 1e3)) };
 const flagPill = (r, k) => { const t = k === "replique" ? hardHelp(r) : FLAG_HELP[k]; return `<span class="pill ${SCRIPT_FLAGS[k][1]}" title="${esc(t)}">${k === "replique" ? hardLabels(r) : SCRIPT_FLAGS[k][0]}${k === "avis" ? ` (${r.avis})` : ""}</span>` };
const hardLabels = r => { const x = (r.dures || [])[0]; return !x ? SCRIPT_FLAGS.replique[0] : (r.dures.length > 1 ? `${r.dures.length} ${x.quoi}s` : cap(x.quoi)) + ` over ${x.max} words` };
const hardHelp = r => (r.dures || []).length ? r.dures.slice(0, 6).map(x => `${x.id}: ${x.mots} words, max ${x.max}`).join("\n") + (r.dures.length > 6 ? `\n+ ${r.dures.length - 6} more` : "") + `\n${r.dures[0].quoi === "line" ? "A line is one voice take: longer is hard to follow by ear" : "Long sentences are hard to follow by ear"}` : FLAG_HELP.replique;
const scriptFlags = r => (r.signalements || []).map(k => flagPill(r, k)).join("");
function scriptCard(s, q) {
  const pj = PJ[s.projet] || {nom: s.projet, couleur: ""}, max = s.max_s || 0, p = max ? Math.min(100, s.secondes / max * 100) : 0;
  const formats = [SCRIPT_FORMATS[s.format], ...(s.memes || []).map(m => SCRIPT_FORMATS[m.format])].join(", ");
  return `<a class="scr-carte" href="${address("script", {}, s.id)}"><i class="dot" style="--c:${esc(pj.couleur)}" title="${esc(pj.nom)}"></i>
    <span class="scl-t"><b title="${esc(s.titre)}">${highlight(q ? s.titre : shortTitle(s.titre), q)}</b><span class="sr">${esc(pj.nom)}</span>${(s.extraits || []).map(x => `<span class="extrait">${highlight(x, q)}</span>`).join("")}</span>
    <span class="scl-f">${scriptFlags(s)}</span><span class="scl-l" title="${SCRIPT_LANGS[s.langue] || esc(s.langue)}">${esc(s.langue.toUpperCase())}</span>
    <span class="scl-d ${s.trop_long ? "trop" : ""}" title="About ${mmss(s.secondes)} once spoken${max ? `, ${mmss(max)} at most` : ""}, ${nf(s.mots)} words, ${esc(formats)}"><b>${mmss(s.secondes)}</b>${max ? `<span class="gbar"><i style="width:${p.toFixed(0)}%"></i></span>` : ""}</span>
    <span class="scl-q muted">${scriptWhen(s.maj)}</span></a>`;
}
async function scriptsView(r) {
  const q = r.q, txt = (q.q || [""])[0];
  const d = await api("scripts", {...q, limit: 60, offset: pageOffset(q), _tout: []});
  await ensureProjects();
  PJ = d.projets; nav("scripts");
  const O = outils({vue: "scripts", q, d, projets: projectFor(r) ? false : undefined, place: "Search the texts: a word or a phrase…", groupes: [["langue", "Language", v => SCRIPT_LANGS[v] || v], ["type", "File", v => SCRIPT_FORMATS[v] || v], ["alerte", "Flags", v => v === NONE_VALUE ? "No flag" : (SCRIPT_FLAGS[v] || [v])[0]]],
    tri: {def: "recent", options: [["recent", "Most recently changed"], ["mots", "Longest"], ["duree", "Longest to say"], ["titre", "Title (A to Z)"]]}});
  const voiceCost = d.cout_1000 ? ` title="Voice ≈ ${dollars(d.cout_1000)} per 1,000 characters, measured on the episodes already voiced"` : "";
  $("#vue").innerHTML = `<div class="page dense">${headerRow(r, "scripts", `Scripts <span class="compte-n"${voiceCost}>${nf(d.total)}</span>`)}${O.html}
    ${d.total ? `<div class="card scr-rangs">${d.items.map(s => scriptCard(s, txt)).join("")}</div>` : `<div class="card vide">No script matches${txt ? ` “${esc(txt)}”` : " these filters"}. <a href="#/scripts">Show all</a></div>`}
    ${pager(d, q, "scripts")}</div>`;
  O.brancher();
}

/* A script open on the page : SC.d = what the server sent, SC.dirty = {line: new text} (line mode), SC.brut = whole text (raw mode),
   SC.base = fingerprint of the version the edits start from (the server refuses to overwrite a newer one). */
let SC = null;
const SCRIPT_ROLES = r => /^(narrator|narrateur)$/.test(r) || (BOARD.roles || []).includes(r) ? "r-" + r : "";
const scriptWords = t => (String(t).trim().match(/\S+/g) || []).length;
const scriptVoices = d => d.format === "texte" ? d.texte : d.blocs.filter(b => b.t === "rep").map(b => SC?.dirty?.[b.i] ?? b.texte).join("\n\n");
const textLines = (format, text_value) => {
  if (format !== "json") return text_value.split("\n");
  try { return JSON.parse(text_value).map(x => `${x[0]} ${x[1]} | ${x[2]}`) } catch { return text_value.split("\n") }
};
const draftKey = id => "scr-brouillon:" + id;
// what is sent for each edited line : its id and the text it had, so the server never writes on the wrong line
const scriptRows = (dirty, d = SC.d) => Object.fromEntries(Object.entries(dirty).map(([i, t]) => { const b = d.blocs.find(x => x.i === +i); return [i, {id: b?.id, orig: b?.texte, texte: t}] }));
// the spoken lines of a text as the server reads them : [{i, id, texte}]
const textSpeechLines = (format, text_value) => {
  if (format === "json") { try { return JSON.parse(text_value).map((x, i) => ({i, id: x[0], texte: x[2]})) } catch { return [] } }
  return text_value.split("\n").map((l, i) => { const m = /^([A-Z]+\d+[a-z]?)(?:\s+[^\s|:]+\s*\|\s?|\s*:\s?)(.*)$/.exec(l); return m ? {i, id: m[1], texte: m[2]} : null }).filter(Boolean);
};
const scriptDirty = () => !!SC && (SC.brut != null && SC.brut !== SC.d.texte || Object.keys(SC.dirty).length > 0);
function saveDraft() {
  if (!SC) return;
  if (!scriptDirty()) { try { localStorage.removeItem("contenu." + draftKey(SC.d.id)) } catch {} return }
  const orig = Object.fromEntries(Object.keys(SC.dirty).map(i => [i, SC.d.blocs.find(b => b.i === +i)?.texte]));
  const ids = Object.fromEntries(Object.keys(SC.dirty).map(i => [i, SC.d.blocs.find(b => b.i === +i)?.id]));
  store.set(draftKey(SC.d.id), {base: SC.base, dirty: SC.dirty, orig, ids, brut: SC.brut, mode: SC.mode, t: Date.now()});
}
const forgetDraft = id => { try { localStorage.removeItem("contenu." + draftKey(id)) } catch {} };
function diffLines(a, b) {
  const n = a.length, m = b.length;
  if (n * m > 6e6) return [...a.map(x => ({t: "-", x})), ...b.map(x => ({t: "+", x}))];
  const L = Array.from({length: n + 1}, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = []; let i = 0, j = 0;
  while (i < n && j < m) { if (a[i] === b[j]) { out.push({t: " ", x: a[i]}); i++; j++ } else if (L[i + 1][j] >= L[i][j + 1]) out.push({t: "-", x: a[i++]}); else out.push({t: "+", x: b[j++]}) }
  while (i < n) out.push({t: "-", x: a[i++]}); while (j < m) out.push({t: "+", x: b[j++]});
  return out;
}
function htmlDiff(a, b) {
  const d = diffLines(a, b), chg = d.filter(x => x.t !== " ").length;
  if (!chg) return `<div class="muted" style="padding:10px 2px">No difference.</div>`;
  const out = []; let calm = 0;
  const clearIt = () => { if (calm > 6) out.splice(out.length - calm + 3, calm - 6, `<div class="scr-sauter">… ${calm - 6} unchanged lines …</div>`); calm = 0 };
  d.forEach(x => { if (x.t === " ") { out.push(`<div class="l">${esc(x.x) || "&nbsp;"}</div>`); calm++ } else { clearIt(); out.push(`<div class="${x.t === "+" ? "p" : "m"}"><b>${x.t === "+" ? "+" : "−"}</b>${esc(x.x) || "&nbsp;"}</div>`) } });
  clearIt();
  return `<div class="scr-diff" role="region" aria-label="Differences">${out.join("")}</div><div class="muted" style="font-size:12.5px;margin-top:6px">${plur(chg, "changed line")}: green is added, red is removed.</div>`;
}
function scriptDialog(html, before) {
  let dl = $("#scr-dlg");
  if (!dl) { dl = document.createElement("dialog"); dl.id = "scr-dlg"; dl.className = "scr-dlg"; dl.setAttribute("aria-label", "Script"); document.body.appendChild(dl); dl.addEventListener("click", e => { if (e.target === dl) dl.close() }) }
  dl.innerHTML = `<div class="scr-dlg-in"><button class="btn ghost fermer-scr" aria-label="Close">${IC.non}</button>${html}</div>`;
  dl.querySelector(".fermer-scr").onclick = () => dl.close();
  if (!dl.open) dl.showModal();
  if (before) before(dl);
  return dl;
}
async function scriptPost(body) {
  let r, j = {};
  try { r = await fetch("/api/script-ecrire", {method: "POST", headers: {"Content-Type": "application/json", "X-Tableau": "1"}, body: JSON.stringify(body)}); j = await r.json().catch(() => ({})) }
  catch { return {reseau: true} }
  return {ok: r.ok, statut: r.status, j};
}
async function reloadScript() {
  const d = await api("script", {id: SC.d.id});
  SC.d = d; SC.base = d.sha; GT = d.titre;
}
function savedMessage(j) { return j.commit === "ok" && j.detail === "committed" ? "Saved and committed." : j.commit === "none" ? "Nothing changed." : j.detail ? `Saved, ${j.detail.replace(/^not committed: /, "not committed: ")}` : "Saved." }
// forcer = {sha, texte} : the user chose to overwrite the version found on disk (its fingerprint and its text) ; Undo then goes back to THAT text
async function saveScript(forceIt) {
  if (!SC || SC.enCours) return;
  const d = SC.d, mode = SC.mode === "brut" ? "texte" : "lignes", base = forceIt ? forceIt.sha : SC.base;
  const body = mode === "texte" ? {id: d.id, base, mode, texte: SC.brut, ecraser: !!forceIt} : {id: d.id, base, mode, lignes: scriptRows(SC.dirty, d), ecraser: !!forceIt};
  let cancel;
  if (mode === "texte") cancel = {mode, texte: forceIt ? forceIt.texte : d.texte};
  else {
    const leur = forceIt ? new Map(textSpeechLines(d.format, forceIt.texte).map(x => [x.id, x])) : null;
    cancel = {mode, lignes: Object.fromEntries(Object.entries(SC.dirty).flatMap(([i, t]) => {
      const b = d.blocs.find(x => x.i === +i), l = leur ? leur.get(b?.id) : b;
      return l ? [[leur ? l.i : i, {id: b.id, orig: t, texte: l.texte}]] : [] }))};
  }
  const bt = $("#scr-save"); if (bt) { bt.disabled = true; bt.textContent = "Saving…" }
  SC.enCours = true;
  const r = await scriptPost(body);
  SC.enCours = false;
  if (r.reseau) { toast("The board is not responding: your text is kept in the page and in a draft.", {erreur: true}); saveDraft(); renderBar(); return }
  if (r.statut === 409) { scriptConflict(r.j); return }
  if (!r.ok) { toast(r.j.erreur || `Refused (error ${r.statut}): nothing was changed.`, {erreur: true}); renderBar(); return }
  SC.dirty = {}; SC.brut = null; SC.banniere = ""; forgetDraft(d.id);
  await reloadScript();
  renderScript();
  toast(savedMessage(r.j), r.j.commit === "none" ? {} : {action: "Undo", fn: () => cancelScript({...cancel, id: d.id, base: r.j.sha, ecraser: true})});
}
async function cancelScript(body) {
  const r = await scriptPost(body);
  if (!r.ok) { toast(r.j?.erreur || "Cannot undo: the script changed since.", {erreur: true}); return }
  await reloadScript(); renderScript(); toast("Change undone.");
}
function scriptConflict(j) {
  const d = SC.d, knownBase = SC.base === d.sha, mine = SC.mode === "brut" && !knownBase;
  // the text my edits started from : the one I loaded, unless a draft from an older version was restored (then compare my text with theirs)
  const before = textLines(d.format, mine ? SC.brut : d.texte), after_item = textLines(d.format, j.texte);
  scriptDialog(`<h2>This script changed on disk</h2>
    <p>Another program saved a new version${j.ligne ? " (this line moved or changed)" : " after you opened it"}. <b>Nothing was overwritten.</b> ${mine ? "Here is how your text (red) differs from the version on disk (green):" : "Here is what changed since you opened it:"}</p>
    ${htmlDiff(before, after_item)}
    <div class="scr-dlg-actions"><button type="button" class="btn pri" id="c-garder">Load their version, keep my edits as a draft</button>
    <button type="button" class="btn bad" id="c-ecraser">Overwrite with my version</button><button type="button" class="btn ghost" id="c-annuler">Cancel</button></div>
    <div class="muted" id="c-aide" style="font-size:12.5px;margin-top:8px">Overwriting keeps their version in the git history.</div>`, dl => {
    dl.querySelector("#c-annuler").onclick = () => { dl.close(); renderBar() };
    dl.querySelector("#c-garder").onclick = async () => { saveDraft(); dl.close(); SC.dirty = {}; SC.brut = null; await reloadScript(); loadDraft(true); renderScript() };
    dl.querySelector("#c-ecraser").onclick = async e => {
      if (!e.target.dataset.sur) { e.target.dataset.sur = "1"; e.target.textContent = "Yes, overwrite"; dl.querySelector("#c-aide").textContent = "Their version stays in the git history. Click again to confirm."; return }
      dl.close(); await saveScript({sha: j.sha, texte: j.texte});
    };
  });
}
// edits kept in the browser (a save that failed, a conflict, a closed tab) come back on the same script
function loadDraft(force) {
  const b = store.get(draftKey(SC.d.id), null);
  if (!b) return;
  if (b.brut != null && b.brut !== SC.d.texte && SC.d.modifiable_brut) { SC.brut = b.brut; SC.mode = "brut"; SC.base = b.base; SC.banniere = b.base === SC.d.sha ? "Your unsaved edits were restored." : "Your unsaved edits start from an older version: saving will show what changed first." }
  else {
    const keep_it = {}; let lost = 0;
    Object.entries(b.dirty || {}).forEach(([i, t]) => {
      const id = (b.ids || {})[i], reply_list = SC.d.blocs.filter(x => x.t === "rep");
      const cur = (id ? reply_list.find(x => x.id === id) : null) || reply_list.find(x => x.i === +i);
      if (cur && (cur.texte === (b.orig || {})[i] || cur.texte === t)) { if (t !== cur.texte) keep_it[cur.i] = t } else lost++ });
    if (Object.keys(keep_it).length) { SC.dirty = keep_it; SC.mode = "lignes"; SC.banniere = `Your unsaved edits were restored (${plur(Object.keys(keep_it).length, "line")})${lost ? `; ${plur(lost, "line")} could not be re-applied because the text moved` : ""}.` }
    else if (lost) { SC.banniere = `Your unsaved edits could not be re-applied (${plur(lost, "line")}): the text changed since.` }
  }
  if (!force && !SC.banniere) forgetDraft(SC.d.id);
}
async function scriptView(r) {
  let d; try { d = await api("script", {id: r.id}) } catch (e) { if (e.message !== "not found") throw e; $("#vue").innerHTML = `<div class="page dense"><div class="fil"><a href="#/scripts">Scripts</a></div><div class="card vide">Script not found: ${esc(r.id)}. <a href="#/scripts">See all scripts</a></div></div>`; return }
  nav("script"); GT = d.titre;
  if (!SC || SC.d.id !== d.id) { SC = {d, mode: "lire", dirty: {}, brut: null, base: d.sha, notes: store.get("scr-notes", false), banniere: ""}; loadDraft() }
  else if (d.sha !== SC.base && scriptDirty() && SC.mode !== "brut") { saveDraft(); SC.dirty = {}; SC.brut = null; SC.d = d; SC.base = d.sha; loadDraft(true) }
  else if (d.sha !== SC.base && !scriptDirty()) { SC.d = d; SC.base = d.sha }
  else if (d.sha === SC.base) SC.d = d;
  renderScript();
}
function statsScr() {
  const d = SC.d;
  const words = SC.mode === "brut" && SC.brut != null && d.format === "texte" ? scriptWords(SC.brut) : d.format === "texte" ? d.mots : d.blocs.filter(b => b.t === "rep").reduce((n, b) => n + scriptWords(SC.dirty[b.i] ?? b.texte), 0);
  const car = d.format === "texte" ? d.car : d.blocs.filter(b => b.t === "rep").reduce((n, b) => n + (SC.dirty[b.i] ?? b.texte).length, 0);
  return {mots:words, car, s: Math.round(words / d.mots_par_min * 60)};
}
function scriptMeta() {
  const d = SC.d, s = statsScr(), cost = d.cout_1000 ? s.car * d.cout_1000 / 1000 : null;
  const too_much = d.max_s && s.s > d.max_s && !(d.contenu && d.contenu.statut === "publiée");
  return `<span>${nf(s.mots)} words</span><span class="${too_much ? "rouge-t" : ""}" title="${d.max_s ? `At ${d.mots_par_min} words per minute, measured on the latest finished shorts. Limit: ${mmss(d.max_s)}.` : `At ${d.mots_par_min} words per minute (a voice-over without speed-up).`}">≈ ${mmss(s.s)}${d.max_s ? ` of ${mmss(d.max_s)}` : ""}</span><span>${nf(s.car)} characters</span>${cost != null ? `<span title="${nf(s.car)} characters at the measured rate">voice ≈ ${dollars(cost)}</span>` : ""}`;
}
function scriptBlock(b, edit) {
  const d = SC.d;
  if (b.t === "sec") return `<h2 class="scr-sec">${esc(b.texte)}</h2>`;
  if (b.t === "visuel") return `<div class="scr-visuel">${esc(b.texte)}</div>`;
  if (b.t === "note") return `<div class="scr-note">${esc(b.texte)}</div>`;
  if (b.t === "autre") return `<p class="scr-autre">${esc(b.texte)}</p>`;
  if (b.t === "avis") return `<div class="scr-avis"><span class="pill run">Note for Claude</span><div class="txt">${esc(b.texte)}</div><button type="button" class="btn ghost petit" data-resoudre="${b.i}" title="Remove this note from the file once Claude has handled it">Remove</button></div>`;
  const t = SC.dirty[b.i] ?? b.texte, ent = d.format === "revue" ? `<button type="button" class="btn ghost petit scr-com" data-com="${b.i}" title="Leave a note for Claude under this line">Note</button>` : "";
  return `<div class="scr-rep ${edit ? "edit" : ""} ${SC.dirty[b.i] != null ? "modif" : ""}" data-i="${b.i}"><span class="scr-id">${esc(b.id)}</span><span class="scr-role ${SCRIPT_ROLES(b.role)}">${esc(b.role || "–")}</span>
    ${edit ? `<div class="scr-edit"><textarea class="scr-ta" data-i="${b.i}" rows="2" aria-label="Line ${esc(b.id)}" spellcheck="true">${esc(t)}</textarea><div class="scr-cnt" data-cnt="${b.i}">${lineCount(t)}</div></div>` : `<div class="scr-t">${esc(t)}</div>${ent}`}</div>`;
}
// shorts : the line is one voice take (60 words at most) ; long voice-overs : what matters is the longest sentence (35 words at most)
const lineCount = t => {
  const n = scriptWords(t), short = !!SC?.d?.max_s, phr = Math.max(0, ...String(t).split(/(?<=[.?!])\s+/).map(scriptWords)), too_much = short ? n > 60 : phr > 35;
  return `<span class="${too_much ? "rouge-t" : ""}">${plur(n, "word")}${too_much ? (short ? ": hard to follow by ear" : `: a sentence of ${phr} words is hard to follow by ear`) : ""}</span>`;
};
function scriptBody() {
  const d = SC.d;
  if (SC.mode === "brut") return `<textarea id="brut" class="scr-brut" spellcheck="true" aria-label="Raw text of the script">${esc(SC.brut ?? d.texte)}</textarea>`;
  if (SC.mode === "paire") return `<div id="paire"><div class="muted">Loading…</div></div>`;
  if (d.format === "texte") return /\.md$/.test(d.chemin) ? `<article class="guide-md scr-md">${renderMd(d.texte, {liens: {}, fichier: ""})}</article>` : `<pre class="scr-pre">${esc(d.texte)}</pre>`;
  return d.blocs.map(b => scriptBlock(b, SC.mode === "lignes")).join("");
}
function renderBar() {
  const bar = $("#scr-bar"); if (!bar) return;
  const n = SC.mode === "brut" ? (SC.brut != null && SC.brut !== SC.d.texte ? 1 : 0) : Object.keys(SC.dirty).length;
  bar.hidden = !n;
  if (n) bar.innerHTML = `<span>${SC.mode === "brut" ? "Raw text changed" : plur(n, "line") + " changed"}, not saved yet</span><span class="grow"></span><button type="button" class="btn ghost" id="scr-annule">Discard</button><button type="button" class="btn pri" id="scr-save" title="Save and commit (Ctrl+S)">Save</button>`;
  const a = $("#scr-annule"), s = $("#scr-save");
  if (a) a.onclick = () => { SC.dirty = {}; SC.brut = null; SC.banniere = ""; SC.base = SC.d.sha; forgetDraft(SC.d.id); renderScript() };
  if (s) s.onclick = () => saveScript();
}
function updateScriptStats() { const m = $("#scr-meta-stats"); if (m) m.innerHTML = scriptMeta() }
function renderScript() {
  const d = SC.d, edit = d.courant && !d.lecture_seule;
  const modes = [["lire", "Read"], ...(edit && d.modifiable_ligne ? [["lignes", "Edit lines"]] : []), ...(edit && d.modifiable_brut ? [["brut", "Edit raw text"]] : []), ...(d.paire ? [["paire", d.langue === "fr" ? "Compare with English" : "Compare with French"]] : [])];
  if (!modes.some(([v]) => v === SC.mode)) SC.mode = "lire";
  const nNotes = d.blocs.filter(b => b.t === "note").length;
  $("#vue").innerHTML = `<div class="page scr-page ${SC.notes ? "notes-on" : ""}">
    <div class="fil"><a href="#/scripts">Scripts</a><span class="fil-sep" aria-hidden="true">/</span><a href="${address("scripts", {projet: [d.projet]})}">${esc(d.projet_nom)}</a></div>
    <div class="titre"><div><h1>${esc(d.titre)}</h1>
      <div class="sub scr-meta"><span>${SCRIPT_LANGS[d.langue] || d.langue}</span><span>${SCRIPT_FORMATS[d.format]}</span><span id="scr-meta-stats" class="scr-stats">${scriptMeta()}</span></div>
      <div class="sub scr-chemin">Changed ${scriptWhen(d.maj)}${d.courant ? "" : ', <b>older version (read only)</b>'} <details class="intro"><summary title="File and help" aria-label="File and help">${IC.info}</summary><div><code>${esc(d.chemin)}</code>${d.format === "revue" && d.courant ? `<br>Press <b>Note</b> under a line to leave a note for your assistant; <b>Edit lines</b> changes the text itself.` : ""}</div></details></div></div>
      <div class="scr-actions"><div class="seg" id="scr-modes" role="tablist">${modes.map(([v, l]) => `<button type="button" role="tab" data-m="${v}" class="${SC.mode === v ? "on" : ""}" aria-selected="${SC.mode === v}">${l}</button>`).join("")}</div></div></div>
    ${SC.banniere ? `<div class="scr-banniere" role="status"><span>${esc(SC.banniere)}</span><button type="button" class="btn ghost petit" id="b-ok">Dismiss</button></div>` : ""}
    ${d.lecture_seule ? `<div class="scr-banniere warn" role="status">${esc(d.lecture_seule)}</div>` : ""}
    <div class="scr-barre">
      ${(d.signalements || []).length ? `<div class="drapeaux">${scriptFlags({...d})}</div>` : ""}
      <div class="scr-outils">
        <button type="button" class="btn" id="o-copier" title="Copy only the spoken text, ready to paste into a voice tool">Copy spoken text</button>
        <button type="button" class="btn" id="o-telecharger">Download</button>
        ${(d.memes || []).map(m => `<a class="btn" href="${address("script", {}, m.id)}" title="${esc(m.nom)}: the same script as another file">${SCRIPT_FORMATS[m.format]} ${IC.ext}</a>`).join("")}
        ${d.versions.length || d.historique.length ? `<button type="button" class="btn" id="o-versions" aria-haspopup="menu">Versions</button>` : ""}
        ${d.avis_panel.length ? `<button type="button" class="btn" id="o-panel" aria-haspopup="menu" title="What the simulated viewers said about this script">Panel feedback</button>` : ""}
        ${d.contenu ? `<button type="button" class="btn" id="o-contenu" title="Open the video on the board">Open the video</button>` : ""}
        ${nNotes ? `<button type="button" class="btn ${SC.notes ? "on" : ""}" id="o-notes" aria-pressed="${SC.notes}" title="Show the # comment lines of the file (hidden by default)">Show notes (${nNotes})</button>` : ""}
</div></div>
    
    <div class="scr-corps ${SC.mode === "paire" ? "large" : ""}" id="scr-corps">${scriptBody()}</div>
    <div class="scr-bar card" id="scr-bar" hidden></div></div>`;
  $("#scr-modes").querySelectorAll("button").forEach(b => b.onclick = () => {
    const vers = b.dataset.m, rawModified = SC.brut != null && SC.brut !== SC.d.texte, modifiedLines = Object.keys(SC.dirty).length > 0;
    // the two ways of editing do not share their edits : switching with unsaved changes would silently drop one of them
    if ((vers === "brut" && modifiedLines) || (vers === "lignes" && rawModified)) { toast("Save or discard your changes before switching between “Edit lines” and “Edit raw text”.", {erreur: true}); return }
    SC.mode = vers; renderScript(); if (SC.mode === "paire") loadPair();
  });
  const bo = $("#b-ok"); if (bo) bo.onclick = () => { SC.banniere = ""; renderScript() };
  $("#o-copier").onclick = async () => { try { await navigator.clipboard.writeText(scriptVoices(d)); toast("Spoken text copied.") } catch { toast("Copy failed: select the text by hand.", {erreur: true}) } };
  $("#o-telecharger").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([scriptVoices(d)], {type: "text/plain;charset=utf-8"})); a.download = d.nom.replace(/\.\w+$/, "") + "-spoken.txt"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000) };
  const ov = $("#o-versions"); if (ov) ov.onclick = () => versionMenu(ov);
  const op = $("#o-panel"); if (op) op.onclick = () => menu(op, "Panel feedback", d.avis_panel.map(x => ({v: x.nom, l: x.nom, sub: `${Math.round(x.taille / 1000) || 1} KB`})), it => openPanel(it.v));
  const oc = $("#o-contenu"); if (oc) oc.onclick = () => open_it(d.contenu.projet + ":" + d.contenu.id);
  const on = $("#o-notes"); if (on) on.onclick = () => { SC.notes = !SC.notes; store.set("scr-notes", SC.notes); $(".scr-page").classList.toggle("notes-on", SC.notes); on.classList.toggle("on", SC.notes); on.setAttribute("aria-pressed", SC.notes) };
  wireScriptBody();
  renderBar();
}
function autoHeight(t) { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px" }
function wireScriptBody() {
  const d = SC.d, c = $("#scr-corps");
  c.querySelectorAll(".scr-ta").forEach(t => {
    autoHeight(t);
    t.oninput = () => {
      const i = +t.dataset.i, orig = d.blocs.find(b => b.i === i)?.texte, v = t.value.replace(/\s*\n\s*/g, " ");
      if (v.trim() === orig) delete SC.dirty[i]; else SC.dirty[i] = v.trim();
      autoHeight(t); t.closest(".scr-rep").classList.toggle("modif", SC.dirty[i] != null);
      c.querySelector(`[data-cnt="${i}"]`).innerHTML = lineCount(v); updateScriptStats(); renderBar(); saveDraft();
    };
  });
  const br = $("#brut");
  if (br) { const size_of = () => { br.style.height = "auto"; br.style.height = Math.max(420, br.scrollHeight + 4) + "px" }; size_of();
    br.oninput = () => { SC.brut = br.value; size_of(); updateScriptStats(); renderBar(); saveDraft() } }
  c.querySelectorAll("[data-com]").forEach(b => b.onclick = () => {
    const i = +b.dataset.com, rep = b.closest(".scr-rep");
    if (rep.nextElementSibling?.classList.contains("scr-saisie")) return rep.nextElementSibling.querySelector("input").focus();
    const f = document.createElement("form"); f.className = "scr-saisie";
    f.innerHTML = `<span class="pill run">Note for Claude</span><input type="text" maxlength="500" placeholder="E.g. shorter, or the second half is unclear…" aria-label="Note for Claude"><button class="btn pri petit" type="submit">Add</button><button class="btn ghost petit" type="button">Cancel</button>`;
    rep.after(f); const inp = f.querySelector("input"); inp.focus();
    f.querySelector("button[type=button]").onclick = () => f.remove();
    f.onsubmit = async e => { e.preventDefault(); const v = inp.value.replace(/\s+/g, " ").trim(); if (!v) return; await scriptRow(i + 1, "#> " + v, "insert", "Note added for Claude.") };
  });
  c.querySelectorAll("[data-resoudre]").forEach(b => b.onclick = () => scriptRow(+b.dataset.resoudre, null, "delete", "Note removed."));
}
// adding or removing a whole line of a review text (a note for Claude) : the whole text is sent, with the fingerprint it was read with
async function scriptRow(i, text_value, what, message) {
  const d = SC.d;
  if (scriptDirty()) { toast("Save or discard your edits first.", {erreur: true}); return }
  const ls = d.texte.split("\n"); if (what === "insert") ls.splice(i, 0, text_value); else ls.splice(i, 1);
  const r = await scriptPost({id: d.id, base: SC.base, mode: "texte", texte: ls.join("\n")});
  if (r.reseau) { toast("The board is not responding: nothing was changed.", {erreur: true}); return }
  if (r.statut === 409) { toast("This script changed on disk since you opened it: reload the page.", {erreur: true}); return }
  if (!r.ok) { toast(r.j.erreur || "Refused: nothing was changed.", {erreur: true}); return }
  const former = d.texte;
  await reloadScript(); renderScript();
  toast(message, {action: "Undo", fn: () => cancelScript({id: d.id, base: r.j.sha, mode: "texte", texte: former})});
}
async function loadPair() {
  const d = SC.d, el = $("#paire"); if (!el) return;
  let p; try { p = await api("script", {id: d.paire}) } catch { el.innerHTML = `<div class="card vide">The other language could not be read.</div>`; return }
  const reply_list = x => x.format === "texte" ? x.texte.split(/\n\s*\n/).map((t, i) => ({id: "¶" + (i + 1), role: "", texte: t.trim()})) : x.blocs.filter(b => b.t === "rep");
  const A = reply_list(d), B = reply_list(p), mB = new Map(B.map(b => [b.id, b])), ids = new Set(A.map(a => a.id));
  const rows_list = [...A.map(a => [a, mB.get(a.id)]), ...B.filter(b => !ids.has(b.id)).map(b => [null, b])];
  el.innerHTML = `<div class="scr-paire-tete"><b>${SCRIPT_LANGS[d.langue]}</b><b>${SCRIPT_LANGS[p.langue]} <a class="muted" href="${address("script", {}, p.id)}">open</a></b></div>` + rows_list.map(([a, b]) => `<div class="scr-paire"><div class="scr-t"><span class="scr-id">${esc((a || b).id)}</span><span class="scr-lang">${SCRIPT_LANGS[d.langue]}</span> ${a ? esc(SC.dirty[a.i] ?? a.texte) : '<span class="muted">–</span>'}</div><div class="scr-t"><span class="scr-lang">${SCRIPT_LANGS[p.langue]}</span> ${b ? esc(b.texte) : '<span class="muted">–</span>'}</div></div>`).join("");
}
function versionMenu(anc) {
  const d = SC.d;
  const items = [...d.versions.map(v => ({v: "f:" + v.id, l: `Compare with ${v.nom}`, sub: `older file, ${scriptWhen(v.maj)}`})), d.versions.length && d.historique.length ? null : undefined, ...(d.historique.length ? [{v: "h", l: "History of this file", sub: `${plur(d.historique.length, "saved version")} in git`}] : [])].filter(x => x !== undefined);
  menu(anc, "Versions", items, it => it.v === "h" ? openHistory() : compareFile(it.v.slice(2)));
}
async function compareFile(id) {
  const d = SC.d; let o; try { o = await api("script", {id}) } catch { toast("Cannot read that file.", {erreur: true}); return }
  scriptDialog(`<h2>${esc(o.nom)} to current</h2><p class="muted">What changed between this older file and the current text.</p>${htmlDiff(textLines(o.format, o.texte), textLines(d.format, d.texte))}<div class="scr-dlg-actions"><a class="btn" href="${address("script", {}, o.id)}" onclick="$('#scr-dlg').close()">Open ${esc(o.nom)}</a></div>`);
}
function openHistory() {
  const d = SC.d;
  scriptDialog(`<h2>History of ${esc(d.nom)}</h2><p class="muted">Every saved version of this file in git. Restoring writes that version as a new change; nothing is lost.</p>
    <div class="scr-histo">${d.historique.map(h => `<div class="ligne"><div><b>${esc(h.sujet.replace(/^Script edited in the content board: .*/, "Edited in the content board"))}</b><div class="muted" style="font-size:12.5px">${esc(h.auteur)}, ${formatDate(localDay(h.quand * 1e3))} ${new Date(h.quand * 1e3).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"})}, <code>${h.sha.slice(0, 7)}</code></div></div>
      <div class="acts"><button type="button" class="btn petit" data-cmp="${h.sha}">Compare</button>${d.courant && !d.lecture_seule ? `<button type="button" class="btn petit" data-rest="${h.sha}">Restore</button>` : ""}</div></div>`).join("")}</div>`, dl => {
    dl.querySelectorAll("[data-cmp]").forEach(b => b.onclick = () => gitVersion(b.dataset.cmp, false));
    dl.querySelectorAll("[data-rest]").forEach(b => b.onclick = () => gitVersion(b.dataset.rest, true));
  });
}
async function gitVersion(sha, restore) {
  const d = SC.d; let v; try { v = await api("script-version", {id: d.id, v: sha}) } catch { toast("Cannot read that version.", {erreur: true}); return }
  const before = textLines(d.format, v.texte), after_item = textLines(d.format, d.texte);
  if (!restore) { scriptDialog(`<h2>Version ${sha.slice(0, 7)} to current</h2>${htmlDiff(before, after_item)}`); return }
  if (scriptDirty()) { toast("Save or discard your edits first.", {erreur: true}); return }
  let body;
  if (d.format === "json") {
    let a, b; try { a = JSON.parse(v.texte); b = JSON.parse(d.texte) } catch { toast("That version is not readable as a script.", {erreur: true}); return }
    if (a.length !== b.length || a.some((x, i) => x[0] !== b[i][0] || x[1] !== b[i][1])) { toast("The lines of this script changed since that version: restore it by hand.", {erreur: true}); return }
    const rows_list = {}; a.forEach((x, i) => { if (x[2] !== b[i][2]) rows_list[i] = {id: x[0], orig: b[i][2], texte: x[2]} });
    if (!Object.keys(rows_list).length) { toast("This version is identical to the current text."); return }
    body = {id: d.id, base: SC.base, mode: "lignes", lignes:rows_list};
  } else body = {id: d.id, base: SC.base, mode: "texte", texte: v.texte};
  scriptDialog(`<h2>Restore version ${sha.slice(0, 7)}?</h2><p>The current text is replaced by this version. The current text stays in the git history, and “Undo” puts it back.</p>${htmlDiff(before, after_item)}<div class="scr-dlg-actions"><button type="button" class="btn pri" id="r-ok">Restore this version</button><button type="button" class="btn ghost" id="r-non">Cancel</button></div>`, dl => {
    dl.querySelector("#r-non").onclick = () => dl.close();
    dl.querySelector("#r-ok").onclick = async () => {
      dl.close(); const former = d.texte, rowsBefore = d.format === "json" ? Object.fromEntries(Object.entries(body.lignes || {}).map(([i, l]) => [i, {id: l.id, orig: l.texte, texte: l.orig}])) : null;
      const r = await scriptPost(body);
      if (r.statut === 409) { toast("This script changed on disk since you opened it: reload the page.", {erreur: true}); return }
      if (!r.ok) { toast(r.j?.erreur || "Refused: nothing was changed.", {erreur: true}); return }
      await reloadScript(); renderScript();
      toast("Version restored.", {action: "Undo", fn: () => cancelScript(rowsBefore ? {id: d.id, base: r.j.sha, mode: "lignes", lignes: rowsBefore} : {id: d.id, base: r.j.sha, mode: "texte", texte: former})});
    };
  });
}
async function openPanel(name_value) {
  let a; try { a = await api("script-annexe", {id: SC.d.id, f: name_value}) } catch { toast("Cannot read that file.", {erreur: true}); return }
  scriptDialog(`<h2>${esc(name_value)}</h2><pre class="scr-pre scr-panel">${esc(a.texte)}</pre>`);
}
addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && route().vue === "script" && SC) { e.preventDefault(); if (scriptDirty()) saveScript() } });
addEventListener("beforeunload", e => { if (SC && route().vue === "script" && scriptDirty()) { saveDraft(); e.preventDefault(); e.returnValue = "" } });

 const VIEWS = {reglages: settingsView, "": overviewView, calendrier: calendarView, comptes: accountsView, compte: accountView, mails: mailsView, projets: projectsView, projet: projectView, contenus: contentsView, publications: postsView, guides: guidesView, guide: guideView, scripts: scriptsView, script: scriptView, styles: stylesView};
let inProgress = 0, keepFocus = null, previousView = null;
 function backTo() {
  if (!history.state?.i) return;
  NAVH.set("t:" + NAV_I, document.title.replace(/, Content board$| - Content board$/, ""));
  const thread = $("#vue .fil"), de = NAVH.get("de:" + NAV_I), t = de && NAVH.get("t:" + de);
  if (!thread || !t || thread.querySelector(".retour")) return;
  thread.insertAdjacentHTML("afterbegin", `<button type="button" class="retour" title="Back to where you were (also the browser's Back)">${IC.gauche} ${esc(t)}</button><span class="fil-sep" aria-hidden="true">/</span>`);
  thread.querySelector(".retour").onclick = () => history.back();
}
async function display() {
  canon();
  const r = route(), f = Object.hasOwn(VIEWS, route().vue) ? VIEWS[route().vue] : null;
  if (r.vue !== previousView) { SELECT_MODE = false; FP_OUVERT = ""; document.documentElement.classList.remove("fpop-on"); previousView = r.vue }
  if (selectionKey(r) !== SELECT_VIEW) { SEL.clear(); SELECT_VIEW = selectionKey(r); $("#lot")?.remove() }
  const n = ++inProgress;
  if (!f) { $("#vue").innerHTML = `<div class="page dense"><div class="card vide">Page not found. <a href="#/">Back to Home</a></div></div>`; return true }
  if (!$("#vue").childElementCount) $("#vue").innerHTML = `<div class="page dense" aria-busy="true"><span class="sr">Loading</span><div class="squelette sq-t"></div><div class="squelette sq-b"></div><div class="kpis kpis-4">${"<div class='kpi squelette'></div>".repeat(4)}</div></div>`;
  try {
    await f(r);
    if (n !== inProgress) return true;
    if (!NAV.projets?.length) counters();
    updateKeyboard();
    document.querySelectorAll("#vue .onglets, #vue .seg.sous").forEach(o => { const a = o.querySelector("a.on"); if (a && o.scrollWidth > o.clientWidth) o.scrollLeft = a.offsetLeft - o.offsetLeft - (o.clientWidth - a.offsetWidth) / 2 });  // l'onglet ouvert toujours visible
    document.title = ({"": "Home", calendrier: "Calendar", comptes: "Accounts", compte: r.id, mails: "Login emails", projets: "Projects", projet: PJ[r.id]?.nom || "Project", contenus: "Library", publications: "Posts", guides: "Guides", guide: GT || "Guide", scripts: "Scripts", script: GT || "Script", site: "Website", reglages: "Settings", styles: r.id ? GT || "Styles" : "Styles", ...BOARD.viewTitles}[r.vue] || "Content") + (PROJECT_PAGES.includes(r.vue) && projectOf(projectFor(r)) ? " - " + projectOf(projectFor(r)).nom : "") + " - Content board";
    backTo();
    return true;
  } catch (e) { $("#vue").innerHTML = `<div class="page dense"><div class="card vide">Cannot read the data (${esc(e.message)}).<br><button type="button" class="btn" id="reessayer" style="margin-top:12px">Try again</button></div></div>`; $("#reessayer").onclick = () => display() }
}
async function counters() {
  if (route().vue === "" && !NAV.projets?.length) return;
  try {
    const d = await api("resume");
    LU = d.genere; NAV.comptes = d.kpis.comptes; updateNav(d); nav(route().vue);
  } catch {}
}
function themePref() { const v = store.get("theme", null); return v === "light" || v === "dark" ? v : null; }
function themeName(p = themePref()) { return window.UIPick ? UIPick.themeLabel(p) : p === "light" ? "Light" : p === "dark" ? "Dark" : "System"; }
const applyTheme = t => {
  const pref = t === "light" || t === "dark" ? t : null;
  if (pref) document.documentElement.dataset.theme = pref; else delete document.documentElement.dataset.theme;
  const dark = pref === "dark" || (!pref && matchMedia("(prefers-color-scheme: dark)").matches);
  document.querySelectorAll('meta[name="theme-color"]').forEach(m => m.content = dark ? "#141414" : "#f5f5f6");
  const b = $("#theme"); if (b) { const l = `Theme: ${themeName(pref)}`; b.title = l; b.setAttribute("aria-label", l); }
};
function setTheme(v) {
  const pref = v === "light" || v === "dark" ? v : null;
  applyTheme(pref);
  if (pref) store.set("theme", pref); else try { localStorage.removeItem("contenu.theme") } catch {}
  if (route().vue === "") display();
}
function openThemePicker(anc) {
  const cur = themePref();
  menu(anc, "Theme", [[null, "System", "Follow the system"], ["light", "Light", "Light background"], ["dark", "Dark", "Dark background"]]
    .map(([v, l, sub]) => ({v: v || "", l, sub, on: cur === v})), it => setTheme(it.v || null));
}
applyTheme(themePref());
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => { if (!themePref()) applyTheme(null) });
 if (IN_HUB) {
  addEventListener("message", e => {
    if (e.origin !== (INSIDE ? location.origin : BOARD.frameOrigin) || !e.data || e.data.hub !== "theme") return;
    applyTheme(["light", "dark"].includes(e.data.theme) ? e.data.theme : null);
    if (route().vue === "") display();
  });
  parent.postMessage({hub: "ready"}, INSIDE ? location.origin : BOARD.frameOrigin || location.origin);
}
$("#theme").onclick = () => { const anc = $("#theme"); if ($("#menu")?._anc === anc) return closeMenu(true); openThemePicker(anc) };
$("#relire").onclick = async () => { const b = $("#relire"); b.disabled = true; b.setAttribute("aria-busy", "true"); b.title = "Refreshing..."; fresh.v = true; await counters(); const ok = await display(); b.disabled = false; b.removeAttribute("aria-busy"); b.title = LU ? `Refresh (data read at ${new Date(LU).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"})})` : "Refresh"; if (ok) toast("Data refreshed."); else toast("Refresh failed: the data could not be read.", {erreur: true}) };
const NAVH = {get: k => { try { return JSON.parse(sessionStorage.getItem("nav:" + k)) } catch { return null } }, set: (k, v) => { try { sessionStorage.setItem("nav:" + k, JSON.stringify(v)) } catch {} }};
const fresh_one = () => { const i = (NAVH.get("n") || 0) + 1; NAVH.set("n", i); return i };
function entry_item() {
  const i = history.state?.i || fresh_one();
  if (!history.state?.i) history.replaceState({...(history.state || {}), i}, "", location.href);
  NAVH.set("h:" + i, location.hash); return i;
}
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
let NAV_I = entry_item(), REPLACED = false, CLOSED_NAV = false, scrollPos;
const keepY = () => { if (history.state?.i) NAVH.set("y:" + history.state.i, Math.round(scrollY)) };
addEventListener("scroll", () => { clearTimeout(scrollPos); scrollPos = setTimeout(keepY, 120) }, {passive: true});
addEventListener("pointerdown", keepY, true); addEventListener("keydown", keepY, true);
 function replace_it(h) { REPLACED = true; history.replaceState(history.state, "", h); dispatchEvent(new HashChangeEvent("hashchange")) }
const closeSheet = () => { if ($("#fiche").open) { CLOSED_NAV = true; $("#fiche").close() } };
 function returnTo(y) { let n = 0; const go = () => { scrollTo(0, y); if (Math.abs(scrollY - y) > 4 && n++ < 12) setTimeout(go, 80) }; go() }
let previousHash = location.hash;
addEventListener("hashchange", () => {
  const replaced = REPLACED; REPLACED = false;
  const reviewed = !replaced && !!history.state?.i, de = NAV_I;
  NAV_I = entry_item(); if (!reviewed && !replaced) NAVH.set("de:" + NAV_I, de);
  const st = history.state || {};
  closeSheet(); const finished = display();
  if (reviewed) {
    const y = NAVH.get("y:" + NAV_I) || 0;
    finished.then(() => { returnTo(y); if (st.fiche) open_it(st.fiche) });
    previousHash = location.hash; return;
  }
  const missing_ids = h => h.replace(/[?&]offset=\d+/, ""), file_path = h => h.split("?")[0], rest_part = missing_ids(location.hash) === missing_ids(previousHash) && location.hash !== previousHash;
  if (rest_part && $("#liste-cal")) finished.then(() => $("#liste-cal")?.scrollIntoView({block: "start"}));
  else if (!location.hash.includes("?") || file_path(location.hash) !== file_path(previousHash) || rest_part) scrollTo(0, 0);
  previousHash = location.hash;
});
 addEventListener("popstate", () => {
  if (location.hash !== previousHash) return;
  const st = history.state || {}; if (st.i) NAV_I = st.i;
  if (st.fiche && !$("#fiche").open) open_it(st.fiche); else if (!st.fiche) closeSheet();
});
let rz, widthPx = innerWidth; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { if (innerWidth === widthPx) return; widthPx = innerWidth; if (["", "compte", "calendrier"].includes(route().vue) && !$("#form-compte")) display() }, 200) });
const saisie = el => !!el?.matches?.("input:not([type=checkbox]):not([type=radio]), textarea");
let maxHeight = 0, keyboardWidth = 0;
const updateKeyboard = () => {
  const h = window.visualViewport?.height || innerHeight;
  if (innerWidth !== keyboardWidth) { keyboardWidth = innerWidth; maxHeight = h } else maxHeight = Math.max(maxHeight, h);
  document.documentElement.classList.toggle("clavier", saisie(document.activeElement) && h < maxHeight - 120);
};
window.visualViewport?.addEventListener("resize", updateKeyboard);
addEventListener("focusin", updateKeyboard); addEventListener("focusout", () => setTimeout(updateKeyboard, 0)); addEventListener("resize", updateKeyboard);
// Former (French) names of the page globals: plugin scripts use them.
for (const [former, read, write] of [
  ["AUCUN", () => NONE_VALUE, v => { NONE_VALUE = v; }],
  ["DOMAINE_MAIL", () => MAIL_DOMAIN, v => { MAIL_DOMAIN = v; }],
  ["ETATS_PUB", () => POST_STATES, v => { POST_STATES = v; }],
  ["PLAT", () => PLATFORM_LABELS, v => { PLATFORM_LABELS = v; }],
  ["STATUT_EN", () => STATUS_EN, v => { STATUS_EN = v; }],
  ["VUES", () => VIEWS, v => { VIEWS = v; }],
  ["ecrire", () => write, v => { write = v; }],
  ["entree", () => entry_item, v => { entry_item = v; }],
  ["frais", () => fresh, v => { fresh = v; }],
  ["inverse", () => reverse, v => { reverse = v; }],
  ["legende", () => caption, v => { caption = v; }],
  ["lien", () => link, v => { link = v; }],
  ["lot", () => batch, v => { batch = v; }],
  ["neuf", () => fresh_one, v => { fresh_one = v; }],
  ["ouvrir", () => open_it, v => { open_it = v; }],
  ["remplacer", () => replace_it, v => { replace_it = v; }],
  ["rythme", () => pace, v => { pace = v; }],
  ["semaine", () => week, v => { week = v; }],
  ["AIDE_SCORE", () => SCORE_HELP, v => { SCORE_HELP = v; }],
  ["AJOUT", () => ADDITION, v => { ADDITION = v; }],
  ["ALERTES_C", () => ACCOUNT_ALERTS, v => { ACCOUNT_ALERTS = v; }],
  ["CHAMPS_FORM", () => FORM_FIELDS, v => { FORM_FIELDS = v; }],
  ["CLAVIER", () => KEYBOARD, v => { KEYBOARD = v; }],
  ["COUL_P", () => PLATFORM_COLORS, v => { PLATFORM_COLORS = v; }],
  ["CRAYON", () => PENCIL, v => { PENCIL = v; }],
  ["DANS_HUB", () => IN_HUB, v => { IN_HUB = v; }],
  ["DOIGT", () => TOUCH, v => { TOUCH = v; }],
  ["ETAPES_PJ", () => PROJECT_STEPS, v => { PROJECT_STEPS = v; }],
  ["ETAT_LAB", () => STATE_LABELS, v => { STATE_LABELS = v; }],
  ["ETAT_PUB", () => POST_STATE, v => { POST_STATE = v; }],
  ["FERME_NAV", () => CLOSED_NAV, v => { CLOSED_NAV = v; }],
  ["FICHE", () => SHEET, v => { SHEET = v; }],
  ["FICHE_NAV", () => SHEET_NAV, v => { SHEET_NAV = v; }],
  ["FIN", () => END, v => { END = v; }],
  ["FLAG_AIDE", () => FLAG_HELP, v => { FLAG_HELP = v; }],
  ["FLAG_SCR", () => SCRIPT_FLAGS, v => { SCRIPT_FLAGS = v; }],
  ["FORMAT_SCR", () => SCRIPT_FORMATS, v => { SCRIPT_FORMATS = v; }],
  ["IGN_OUVERT", () => IGNORED_OPEN, v => { IGNORED_OPEN = v; }],
  ["IMPORTE_AIDE", () => IMPORTED_HELP, v => { IMPORTED_HELP = v; }],
  ["LANG_SCR", () => SCRIPT_LANGS, v => { SCRIPT_LANGS = v; }],
  ["LIB_STAT", () => STATUS_LABELS, v => { STATUS_LABELS = v; }],
  ["LOT_MAX", () => BATCH_MAX, v => { BATCH_MAX = v; }],
  ["MESURES", () => MEASURES, v => { MEASURES = v; }],
  ["MIX_VOIR", () => MIX_SHOW, v => { MIX_SHOW = v; }],
  ["MODE_SEL", () => SELECT_MODE, v => { SELECT_MODE = v; }],
  ["MOINS", () => LESS, v => { LESS = v; }],
  ["NAV_ACTIF", () => ACTIVE_NAV, v => { ACTIVE_NAV = v; }],
  ["NAV_PROJETS", () => PROJECT_NAV, v => { PROJECT_NAV = v; }],
  ["NIV", () => LEVELS, v => { LEVELS = v; }],
  ["OEIL", () => EYE, v => { EYE = v; }],
  ["OEIL_BARRE", () => EYE_OFF, v => { EYE_OFF = v; }],
  ["ONG_PJ", () => PROJECT_TABS_UI, v => { PROJECT_TABS_UI = v; }],
  ["ONG_RARES", () => RARE_TABS, v => { RARE_TABS = v; }],
  ["ORD_COMPTE", () => ACCOUNT_ORDER, v => { ACCOUNT_ORDER = v; }],
  ["ORD_CONTENU", () => CONTENT_ORDER, v => { CONTENT_ORDER = v; }],
  ["ORD_PUB", () => POST_ORDER, v => { POST_ORDER = v; }],
  ["PAGES_PJ", () => PROJECT_PAGES, v => { PROJECT_PAGES = v; }],
  ["PLAT_DE", () => PLATFORM_OF, v => { PLATFORM_OF = v; }],
  ["QUE_FAIRE", () => WHAT_TO_DO, v => { WHAT_TO_DO = v; }],
  ["REMPLACE", () => REPLACED, v => { REPLACED = v; }],
  ["ROLE_SCR", () => SCRIPT_ROLES, v => { SCRIPT_ROLES = v; }],
  ["SAIN", () => HEALTHY_SET, v => { HEALTHY_SET = v; }],
  ["SECONDAIRES", () => SECONDARY, v => { SECONDARY = v; }],
  ["SEL_DERNIER", () => LAST_SELECTED, v => { LAST_SELECTED = v; }],
  ["SEL_VUE", () => SELECT_VIEW, v => { SELECT_VIEW = v; }],
  ["SRC_LAB", () => SOURCE_LABELS, v => { SOURCE_LABELS = v; }],
  ["SRC_MUS", () => MUSIC_SOURCES, v => { MUSIC_SOURCES = v; }],
  ["ST_COMPTE", () => ACCOUNT_ST, v => { ACCOUNT_ST = v; }],
  ["ST_CONTENU", () => CONTENT_ST, v => { CONTENT_ST = v; }],
  ["ST_DA", () => ART_ST, v => { ART_ST = v; }],
  ["ST_IDEE", () => IDEA_ST, v => { IDEA_ST = v; }],
  ["ST_PJ", () => PROJECT_ST, v => { PROJECT_ST = v; }],
  ["ST_PROJET", () => PROJECT_STATUS_ST, v => { PROJECT_STATUS_ST = v; }],
  ["VIVANT", () => ALIVE_SET, v => { ALIVE_SET = v; }],
  ["adrFiche", () => sheetAddr, v => { sheetAddr = v; }],
  ["adrMix", () => mixAddr, v => { mixAddr = v; }],
  ["adrSt", () => styleAddr, v => { styleAddr = v; }],
  ["adresse", () => address, v => { address = v; }],
  ["afficher", () => display, v => { display = v; }],
  ["aideDures", () => hardHelp, v => { hardHelp = v; }],
  ["aller", () => goTo, v => { goTo = v; }],
  ["annulerScript", () => cancelScript, v => { cancelScript = v; }],
  ["appliquerTheme", () => applyTheme, v => { applyTheme = v; }],
  ["arreter", () => stopIt, v => { stopIt = v; }],
  ["assurerProjets", () => ensureProjects, v => { ensureProjects = v; }],
  ["attrFlip", () => flipAttr, v => { flipAttr = v; }],
  ["attrsPub", () => postAttrs, v => { postAttrs = v; }],
  ["autoHauteur", () => autoHeight, v => { autoHeight = v; }],
  ["avancement", () => progress, v => { progress = v; }],
  ["badgeMix", () => mixBadge, v => { mixBadge = v; }],
  ["barreLot", () => batchBar, v => { batchBar = v; }],
  ["blocScr", () => scriptBlock, v => { scriptBlock = v; }],
  ["boutonComCompte", () => accountCommentButton, v => { accountCommentButton = v; }],
  ["boutonComProjet", () => projectCommentButton, v => { projectCommentButton = v; }],
  ["boutonMasque", () => hideButton, v => { hideButton = v; }],
  ["boutonMasqueProjet", () => projectHideButton, v => { projectHideButton = v; }],
  ["brancherCorpsScr", () => wireScriptBody, v => { wireScriptBody = v; }],
  ["brancherCt", () => wireContent, v => { wireContent = v; }],
  ["brancherFlip", () => wireFlip, v => { wireFlip = v; }],
  ["brancherItems", () => wireItems, v => { wireItems = v; }],
  ["brancherPlis", () => wireFolds, v => { wireFolds = v; }],
  ["brancherSel", () => wireSelection, v => { wireSelection = v; }],
  ["briefMix", () => mixBrief, v => { mixBrief = v; }],
  ["brouillonCle", () => draftKey, v => { draftKey = v; }],
  ["cadre", () => frame, v => { frame = v; }],
  ["carteAlerte", () => alertCard, v => { alertCard = v; }],
  ["carteDa", () => artCard, v => { artCard = v; }],
  ["carteFmt", () => formatCard, v => { formatCard = v; }],
  ["cartePerso", () => characterCard, v => { characterCard = v; }],
  ["carteProjet", () => projectCard, v => { projectCard = v; }],
  ["carteScript", () => scriptCard, v => { scriptCard = v; }],
  ["carteTache", () => taskCard, v => { taskCard = v; }],
  ["caseRattrapage", () => catchupCell, v => { catchupCell = v; }],
  ["caseSel", () => selectCell, v => { selectCell = v; }],
  ["celCompte", () => accountCell, v => { accountCell = v; }],
  ["cellule", () => one_cell, v => { one_cell = v; }],
  ["changements", () => changes, v => { changes = v; }],
  ["chargerBrouillon", () => loadDraft, v => { loadDraft = v; }],
  ["chargerPaire", () => loadPair, v => { loadPair = v; }],
  ["chipsComptes", () => accountChips, v => { accountChips = v; }],
  ["cleC", () => contentKey, v => { contentKey = v; }],
  ["cleOf", () => keyOf, v => { keyOf = v; }],
  ["cleSel", () => selectionKey, v => { selectionKey = v; }],
  ["cntLigne", () => lineCount, v => { lineCount = v; }],
  ["comCoupes", () => cutComments, v => { cutComments = v; }],
  ["comparerFichier", () => compareFile, v => { compareFile = v; }],
  ["compteurs", () => counters, v => { counters = v; }],
  ["conflitScript", () => scriptConflict, v => { scriptConflict = v; }],
  ["copier", () => copyText, v => { copyText = v; }],
  ["corpsScr", () => scriptBody, v => { scriptBody = v; }],
  ["couleurPj", () => projectColor, v => { projectColor = v; }],
  ["courbe", () => curve, v => { curve = v; }],
  ["dateBreve", () => briefDate, v => { briefDate = v; }],
  ["dateCarte", () => cardDate, v => { cardDate = v; }],
  ["dateContenu", () => contentDate, v => { contentDate = v; }],
  ["dateCourte", () => shortDate, v => { shortDate = v; }],
  ["dateFr", () => formatDate, v => { formatDate = v; }],
  ["defil", () => scrollPos, v => { scrollPos = v; }],
  ["dialogueScr", () => scriptDialog, v => { scriptDialog = v; }],
  ["diffLignes", () => diffLines, v => { diffLines = v; }],
  ["dirtyScr", () => scriptDirty, v => { scriptDirty = v; }],
  ["distCoul", () => colorDistance, v => { colorDistance = v; }],
  ["drapeauxScr", () => scriptFlags, v => { scriptFlags = v; }],
  ["duSlug", () => fromSlug, v => { fromSlug = v; }],
  ["duree", () => durationText, v => { durationText = v; }],
  ["editerTexte", () => editText, v => { editText = v; }],
  ["enCours", () => inProgress, v => { inProgress = v; }],
  ["enTete", () => headerRow, v => { headerRow = v; }],
  ["enregistrerScript", () => saveScript, v => { saveScript = v; }],
  ["essaiDe", () => trialOf, v => { trialOf = v; }],
  ["essaiPj", () => projectTrial, v => { projectTrial = v; }],
  ["estDate", () => isDate, v => { isDate = v; }],
  ["etapes", () => steps, v => { steps = v; }],
  ["etatLab", () => stateLabel, v => { stateLabel = v; }],
  ["etatPub", () => postState, v => { postState = v; }],
  ["exceptionsCompte", () => accountExceptions, v => { accountExceptions = v; }],
  ["fermerFiche", () => closeSheet, v => { closeSheet = v; }],
  ["fermerMenu", () => closeMenu, v => { closeMenu = v; }],
  ["ficheStyle", () => styleSheet, v => { styleSheet = v; }],
  ["finSel", () => endSelection, v => { endSelection = v; }],
  ["flipDe", () => flipOf, v => { flipOf = v; }],
  ["formCompte", () => accountForm, v => { accountForm = v; }],
  ["formatLab", () => formatLabel, v => { formatLabel = v; }],
  ["garderFocus", () => keepFocus, v => { keepFocus = v; }],
  ["garderIgnorees", () => keepIgnored, v => { keepIgnored = v; }],
  ["garderY", () => keepY, v => { keepY = v; }],
  ["graphJours", () => dayChart, v => { dayChart = v; }],
  ["graphSemaines", () => weekChart, v => { weekChart = v; }],
  ["grilleContenus", () => contentGrid, v => { contentGrid = v; }],
  ["hautMax", () => maxHeight, v => { maxHeight = v; }],
  ["hashAvant", () => previousHash, v => { previousHash = v; }],
  ["icone", () => iconFor, v => { iconFor = v; }],
  ["ilYa", () => agoText, v => { agoText = v; }],
  ["imagesDa", () => artImages, v => { artImages = v; }],
  ["jourLocal", () => localDay, v => { localDay = v; }],
  ["jourNom", () => dayName, v => { dayName = v; }],
  ["largeur", () => widthPx, v => { widthPx = v; }],
  ["largeurClavier", () => keyboardWidth, v => { keyboardWidth = v; }],
  ["largeurMenu", () => menuWidth, v => { menuWidth = v; }],
  ["libCompte", () => accountLabel, v => { accountLabel = v; }],
  ["libDures", () => hardLabels, v => { hardLabels = v; }],
  ["libP", () => platformLabel, v => { platformLabel = v; }],
  ["libScore", () => scoreLabel, v => { scoreLabel = v; }],
  ["ligneGuide", () => guideRow, v => { guideRow = v; }],
  ["ligneScript", () => scriptRow, v => { scriptRow = v; }],
  ["lignesCliquables", () => clickableRows, v => { clickableRows = v; }],
  ["lignesDeTexte", () => textLines, v => { textLines = v; }],
  ["lignesScr", () => scriptRows, v => { scriptRows = v; }],
  ["listeAlertes", () => alertList, v => { alertList = v; }],
  ["listeContenus", () => contentList, v => { contentList = v; }],
  ["listeIdees", () => ideaList, v => { ideaList = v; }],
  ["listeLora", () => loraList, v => { loraList = v; }],
  ["listeMusique", () => musicList, v => { musicList = v; }],
  ["majClavier", () => updateKeyboard, v => { updateKeyboard = v; }],
  ["majNav", () => updateNav, v => { updateNav = v; }],
  ["majStatsScr", () => updateScriptStats, v => { updateScriptStats = v; }],
  ["matriceRattrapage", () => catchupMatrix, v => { catchupMatrix = v; }],
  ["menuVersions", () => versionMenu, v => { versionMenu = v; }],
  ["messageEnreg", () => savedMessage, v => { savedMessage = v; }],
  ["metaScr", () => scriptMeta, v => { scriptMeta = v; }],
  ["metaSt", () => styleMeta, v => { styleMeta = v; }],
  ["motsScr", () => scriptWords, v => { scriptWords = v; }],
  ["nomDe", () => nameOf, v => { nameOf = v; }],
  ["nomLangue", () => languageName, v => { languageName = v; }],
  ["nomPays", () => countryName, v => { countryName = v; }],
  ["nomPj", () => projectName, v => { projectName = v; }],
  ["neuve", () => fresh, v => { fresh = v; }],
  ["ongletNom", () => tabName, v => { tabName = v; }],
  ["onglets", () => tabsList, v => { tabsList = v; }],
  ["ongletsBiblio", () => libraryTabs, v => { libraryTabs = v; }],
  ["ongletsComptes", () => accountTabs, v => { accountTabs = v; }],
  ["ongletsDe", () => tabsOf, v => { tabsOf = v; }],
  ["oublierBrouillon", () => forgetDraft, v => { forgetDraft = v; }],
  ["ouvrirHistorique", () => openHistory, v => { openHistory = v; }],
  ["ouvrirPanel", () => openPanel, v => { openPanel = v; }],
  ["ouvrirPerso", () => openCharacter, v => { openCharacter = v; }],
  ["parMain", () => byHand, v => { byHand = v; }],
  ["pasFmt", () => formatStep, v => { formatStep = v; }],
  ["pastilleAChanger", () => changeBadge, v => { changeBadge = v; }],
  ["pillDrapeau", () => flagPill, v => { flagPill = v; }],
  ["pillEd", () => editPill, v => { editPill = v; }],
  ["pjAvec", () => projectsWith, v => { projectsWith = v; }],
  ["pjDe", () => projectOf, v => { projectOf = v; }],
  ["plierSections", () => foldSections, v => { foldSections = v; }],
  ["pointsPj", () => projectDots, v => { projectDots = v; }],
  ["postScript", () => scriptPost, v => { scriptPost = v; }],
  ["projetDe", () => projectFor, v => { projectFor = v; }],
  ["puceCompte", () => accountChip, v => { accountChip = v; }],
  ["quandPub", () => postWhen, v => { postWhen = v; }],
  ["quandScr", () => scriptWhen, v => { scriptWhen = v; }],
  ["queFaire", () => whatToDo, v => { whatToDo = v; }],
  ["rechargerScript", () => reloadScript, v => { reloadScript = v; }],
  ["rendreBarre", () => renderBar, v => { renderBar = v; }],
  ["rendreMd", () => renderMd, v => { renderMd = v; }],
  ["rendreScript", () => renderScript, v => { renderScript = v; }],
  ["repliquesDeTexte", () => textSpeechLines, v => { textSpeechLines = v; }],
  ["retourVers", () => backTo, v => { backTo = v; }],
  ["revenirA", () => returnTo, v => { returnTo = v; }],
  ["santeLab", () => healthLabel, v => { healthLabel = v; }],
  ["sauverBrouillon", () => saveDraft, v => { saveDraft = v; }],
  ["selContenu", () => selectContent, v => { selectContent = v; }],
  ["semaineProchaine", () => nextWeek, v => { nextWeek = v; }],
  ["signe", () => sign, v => { sign = v; }],
  ["sousMix", () => subMix, v => { subMix = v; }],
  ["sousOnglets", () => subTabs, v => { subTabs = v; }],
  ["srcPerso", () => characterSrc, v => { characterSrc = v; }],
  ["statutCompte", () => accountStatus, v => { accountStatus = v; }],
  ["statutContenu", () => contentStatus, v => { contentStatus = v; }],
  ["surligner", () => highlight, v => { highlight = v; }],
  ["tableComptes", () => accountTable, v => { accountTable = v; }],
  ["tableFormats", () => formatTable, v => { formatTable = v; }],
  ["tablePubs", () => postTable, v => { postTable = v; }],
  ["tetePj", () => projectHead, v => { projectHead = v; }],
  ["texteTitre", () => titleText, v => { titleText = v; }],
  ["titreCourt", () => shortTitle, v => { shortTitle = v; }],
  ["titreHtml", () => titleHtml, v => { titleHtml = v; }],
  ["trait", () => stroke, v => { stroke = v; }],
  ["versionGit", () => gitVersion, v => { gitVersion = v; }],
  ["vieuxReleve", () => staleReading, v => { staleReading = v; }],
  ["voixScr", () => scriptVoices, v => { scriptVoices = v; }],
  ["vueAvant", () => previousView, v => { previousView = v; }],
  ["vueCalendrier", () => calendarView, v => { calendarView = v; }],
  ["vueCompte", () => accountView, v => { accountView = v; }],
  ["vueComptes", () => accountsView, v => { accountsView = v; }],
  ["vueContenus", () => contentsView, v => { contentsView = v; }],
  ["vueEnsemble", () => overviewView, v => { overviewView = v; }],
  ["vueGuide", () => guideView, v => { guideView = v; }],
  ["vueGuides", () => guidesView, v => { guidesView = v; }],
  ["vueMails", () => mailsView, v => { mailsView = v; }],
  ["vueProjet", () => projectView, v => { projectView = v; }],
  ["vueProjets", () => projectsView, v => { projectsView = v; }],
  ["vuePublications", () => postsView, v => { postsView = v; }],
  ["vueReglages", () => settingsView, v => { settingsView = v; }],
  ["vueScript", () => scriptView, v => { scriptView = v; }],
  ["vueScripts", () => scriptsView, v => { scriptsView = v; }],
  ["vueStyles", () => stylesView, v => { stylesView = v; }],
]) Object.defineProperty(window, former, {get: read, set: write, configurable: true});
(BOARD.setup || []).forEach(f => f());   // plugin scripts complete the registries above before the first render
let navPret = counters();
display().then(() => { const y = NAVH.get("y:" + NAV_I); if (y) returnTo(y); if (history.state?.fiche) open_it(history.state.fiche) });
if (window.isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
