"use strict";
/* Content: the page. Data comes from GET /api/studio (studio.py), every button goes to POST /api/studio (today.py, plan.py).
   The state S is the address (#/series/<id>?p=<project>); draw() writes the whole page from D and S. */

// ---- pure helpers (tests/studio.test.js) --------------------------------------------------------------------------
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const number = n => n == null ? "" : n.toLocaleString("en-GB");
const short = n => n == null ? "" : n >= 1e6 ? (n / 1e6).toFixed(1).replace(".0", "") + "M" : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e4 ? 0 : 1).replace(".0", "") + "K" : String(n);
const plural = (n, one, many = one + "s") => `${number(n)} ${n === 1 ? one : many}`;
const addDays = (day, n) => { const d = new Date(day + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) };
const weekday = day => (new Date(day + "T12:00:00Z").getUTCDay() + 6) % 7;   // Monday is 0
const monday = day => addDays(day, -weekday(day));
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const dayMonth = day => `${+day.slice(8, 10)} ${MONTHS[+day.slice(5, 7) - 1]}`;
function dayName(day, today) {
  if (!day) return "";
  const far = Math.round((Date.parse(day) - Date.parse(today)) / 864e5);
  return far === 0 ? "Today" : far === 1 ? "Tomorrow" : far === -1 ? "Yesterday" : `${DAYS[weekday(day)]} ${dayMonth(day)}${day.slice(0, 4) === today.slice(0, 4) || Math.abs(far) < 60 ? "" : " " + day.slice(0, 4)}`;
}
const duration = min => min == null ? "" : min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? " " + String(min % 60).padStart(2, "0") : ""}`;
const VIEWS = ["today", "series", "pieces", "results", "connections", "add", "setup", "tool"];
// Addresses of the earlier page: they open in it, inside this one.
const EARLIER = /^(calendar|calendrier|accounts?|comptes?|emails|mails|projects?|projets?|content|contenus?|posts|publications|scripts?|styles?|guides?|settings|reglages|website|site|ideas|idees|music|musique)$/;
function readAddress(hash) {
  const raw = hash.replace(/^#\/?/, ""), [path, query] = raw.split("?");
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent), p = new URLSearchParams(query || "").get("p");
  if (EARLIER.test(parts[0] || "")) return {view: "tool", id: raw, p: null};
  if (parts[0] === "tool") return {view: "tool", id: raw.slice(5) || "scripts", p: null};
  return {view: VIEWS.includes(parts[0]) ? parts[0] : "today", id: parts.slice(1).join("/"), p};
}
const writeAddress = s => s.view === "tool" ? "#/tool/" + s.id : `#/${s.view}${s.id ? "/" + encodeURIComponent(s.id).replaceAll("%2F", "/") : ""}${s.p ? "?p=" + encodeURIComponent(s.p) : ""}`;
/* One card a day for each piece, whatever the number of accounts. */
function onDay(pieces, day) {
  const out = [];
  for (const c of pieces) {
    const l = c.posts.filter(p => p.date === day && p.state !== "removed");
    if (l.length && c.stage !== "aside") out.push({c, time: l.map(p => p.time || "").sort()[0] || "", platforms: [...new Set(l.map(p => p.platform))], state: l.some(p => p.state === "planned") ? "planned" : l[0].state});
  }
  return out.sort((a, b) => a.time < b.time ? -1 : a.time > b.time ? 1 : 0);
}
/* The few posts that bring most of the views, on the account that has the most posts measured. */
function hits(pieces) {
  const by = {};
  for (const c of pieces) for (const p of c.posts) if (p.views != null && p.state === "published" && p.date) (by[p.account] ||= []).push({v: p.views, date: p.date, title: c.title});
  const [account, all] = Object.entries(by).sort((a, b) => b[1].length - a[1].length)[0] || [];
  if (!all || all.length < 12) return null;
  const posts = all.sort((a, b) => a.date < b.date ? -1 : 1).slice(-60), total = posts.reduce((s, p) => s + p.v, 0), best = [...posts].sort((a, b) => b.v - a.v).slice(0, 3);
  const middle = [...posts].sort((a, b) => a.v - b.v)[Math.floor(posts.length / 2)].v;
  return {account, posts, best, usual: middle, share: total ? Math.round(best.reduce((s, p) => s + p.v, 0) / total * 100) : 0};
}
/* Tonight on the graphics card: when each series starts and how long it usually takes. */
function night(series, hours, now) {
  const [from, to] = hours.split("-").map(h => +h.slice(0, 2) * 60 + +h.slice(3, 5)), width = (to - from + 1440) % 1440 || 1440, out = [];
  let free = 0;
  for (const s of series.filter(s => !s.paused && s.next && s.minutes && s.kind !== "post" && s.next * 1000 - now < 864e5).sort((a, b) => a.next - b.next)) {
    const d = new Date(s.next * 1000), start = Math.max((d.getHours() * 60 + d.getMinutes() - from + 1440) % 1440, free);
    if (start >= width) continue;
    out.push({s, left: start / width * 100, width: Math.min(s.minutes, width - start) / width * 100});
    free = start + s.minutes;
  }
  return {jobs: out, booked: out.reduce((t, j) => t + j.s.minutes, 0), width, from: hours.slice(0, 5), to: hours.slice(6, 11)};
}
if (typeof module !== "undefined") module.exports = {esc, short, plural, addDays, monday, dayName, duration, readAddress, writeAddress, onDay, hits, night};

// ---- icons and words ----------------------------------------------------------------------------------------------
const svg = (d, s = 18) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const IC = {
  today: '<path d="M4 13l2.5-8h11L20 13v6H4z"/><path d="M4 13h5l1 2.5h4l1-2.5h5"/>',
  series: '<path d="M5 7h10a4 4 0 0 1 0 8H8"/><path d="M11 12l-3 3 3 3"/><circle cx="5" cy="7" r="1.6"/>',
  pieces: '<rect x="4" y="4" width="7" height="9" rx="2"/><rect x="13" y="4" width="7" height="5" rx="2"/><rect x="4" y="15" width="7" height="5" rx="2"/><rect x="13" y="11" width="7" height="9" rx="2"/>',
  results: '<path d="M5 20V11M12 20V4M19 20v-6"/>', plus: '<path d="M12 5v14M5 12h14"/>', plug: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>',
  sun: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', left: '<path d="M14.5 6l-6 6 6 6"/>', right: '<path d="M9.5 6l6 6-6 6"/>',
  down: '<path d="M7 10l5 5 5-5"/>', search: '<circle cx="11" cy="11" r="6"/><path d="M15.5 15.5L20 20"/>', reply: '<path d="M5 6h14v10h-7l-4 4v-4H5z"/>', heart: '<path d="M12 19.5C7 16 4 13 4 9.5A4 4 0 0 1 12 8a4 4 0 0 1 8 1.5c0 3.5-3 6.5-8 10z"/>', warn: '<path d="M12 4l9 16H3zM12 10v4M12 17v.01"/>',
  gear: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>', check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', file: '<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 19h14"/>',
  all: '<circle cx="7" cy="7" r="2.2"/><circle cx="17" cy="7" r="2.2"/><circle cx="7" cy="17" r="2.2"/><circle cx="17" cy="17" r="2.2"/>', pen: '<path d="M5 19l1-4L16 5l3 3L9 18z"/>',
  eye: '<path d="M3 12c3-5 15-5 18 0-3 5-15 5-18 0z"/><circle cx="12" cy="12" r="2.5"/>', spark: '<path d="M12 4l1.8 6.2L20 12l-6.2 1.8L12 20l-1.8-6.2L4 12l6.2-1.8z"/>', send: '<path d="M4 12l16-7-6 15-3-6z"/>',
  up: '<path d="M5 16l5-5 3 3 6-7M14 7h5v5"/>', shield: '<path d="M12 4l7 3v5c0 4-3 7-7 8-4-1-7-4-7-8V7z"/>', play: '<path d="M8 5l11 7-11 7z"/>', pause: '<path d="M9 6v12M15 6v12"/>', link: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
  web: '<circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c3 3 3 13 0 16M12 4c-3 3-3 13 0 16"/>', text: '<path d="M5 6h14M5 11h14M5 16h9"/>', box: '<path d="M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"/>'};
const icon = (k, s) => svg(IC[k] || IC.box, s);
const PLATFORM = {
  tiktok: ["TikTok", '<path d="M14 4v10.2a3.2 3.2 0 1 1-2.6-3.1"/><path d="M14 4c.4 1.8 1.8 3 3.6 3.2"/>'], youtube: ["YouTube", '<rect x="3" y="6" width="18" height="12" rx="4"/><path d="M10 9.2l4.6 2.8L10 14.8z" fill="currentColor" stroke="none"/>'],
  instagram: ["Instagram", '<rect x="4" y="4" width="16" height="16" rx="5"/><circle cx="12" cy="12" r="3.4"/><path d="M16.6 7.4h.01"/>'],
  facebook: ["Facebook", '<path d="M14.5 8.5h2.2V5.8h-2.4c-2 0-3.2 1.2-3.2 3.3v1.4H9v2.7h2.1V20h3v-6.8h2.3l.4-2.7h-2.7V9.4c0-.6.2-.9.4-.9z"/>'],
  x: ["X", '<path d="M5 5l14 14M19 5L5 19"/>'], linkedin: ["LinkedIn", '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 10.5V16M8 8v.01M11.5 16v-3.2a2 2 0 0 1 4 0V16M11.5 10.5V16"/>'],
  farcaster: ["Farcaster", '<path d="M5 5h14M7 5v14M17 5v14M7 12a5 5 0 0 1 10 0"/>'], site: ["Website", IC.web]};
const platformName = p => PLATFORM[p]?.[0] || (p ? p[0].toUpperCase() + p.slice(1) : "");
const platform = (p, s = 14) => `<span title="${esc(platformName(p))}" role="img" aria-label="${esc(platformName(p))}">${svg(PLATFORM[p]?.[1] || IC.web, s)}</span>`;
const platforms = (l, s, max = 9) => `<span class="plats">${l.slice(0, max).map(p => platform(p, s)).join("")}${l.length > max ? `<span class="num">+${l.length - max}</span>` : ""}</span>`;
const NAV = [["today", "Today"], ["series", "Series"], ["pieces", "Pieces"], ["results", "Results"]];
const TRUST = [["practice", "Practice", "Makes pieces, publishes nothing", "mut"], ["asks", "Asks you", "You approve before anything goes out", "plan"], ["own", "On its own", "Publishes, and stops to ask after two failed runs", "ok"]];
const STAGES = {idea: "Ideas", progress: "In progress", ready: "Ready", planned: "Planned", published: "Published", aside: "Set aside"};
const KINDS = {video: "Video", carousel: "Carousel", long: "Long video", post: "Post", other: "Other"};
const GROUPS = {approve: "To approve", grow: "Taking off", trust: "Trust", drop: "To drop", reply: "Replies", fix: "Only you can"};
const WORKS = {auto: ["Automatic", "ok"], go: ["After your yes", "plan"], hand: ["By hand", "warn"], no: ["Not available", "mut"]};
const PUBLISHES = ["tiktok", "youtube", "instagram", "facebook"];   // the publishers of deliver.py
const STEPS = [["find", "Find", "search"], ["write", "Write", "pen"], ["make", "Make", "spark"], ["check", "Check", "shield"], ["publish", "Publish", "send"], ["learn", "Learn", "up"]];
const TOOLS = [["scripts", "Scripts", "Read and edit the script of a video", "text"], ["styles", "Styles and characters", "The looks of each project, with their results", "eye"], ["posts", "Every post", "One line per post, with its figures", "results"],
  ["accounts", "Every account", "Readings, health, notes", "all"], ["emails", "Sign-in emails", "Which address opens which account", "reply"], ["content", "Files and renders", "Every content folder, its cost and its notes", "box"],
  ["guides", "Guides", "How to post, when, and what to avoid", "text"], ["settings", "Settings", "Hidden projects and accounts", "gear"]];

if (typeof document !== "undefined") (() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const BOARD = window.BOARD || {}, IN_HUB = window.top !== window;
  const saved = {get: k => { try { return JSON.parse(localStorage.getItem("contenu." + k)) } catch { return null } }, set: (k, v) => { try { v == null ? localStorage.removeItem("contenu." + k) : localStorage.setItem("contenu." + k, JSON.stringify(v)) } catch { /* private window */ } }};
  let D = null, failed = "";
  const S = {...readAddress(location.hash), q: null, open: false, mode: saved.get("pieces") || "calendar", stage: "ready", kind: "", week: 0, find: "", tab: "platforms", out: new Set(), text: {}, day: {}, more: new Set(), site: null, busy: ""};
  const wide = () => innerWidth > 860;

  // ---- data -------------------------------------------------------------------------------------------------------
  const project = id => D.projects.find(p => p.id === id), account = id => D.accounts.find(a => a.id === id), oneSeries = id => D.series.find(s => s.id === id), piece = key => D.pieces.find(c => c.key === key);
  const mine = x => !S.p || x.project === S.p, queue = () => { const l = D.queue.filter(mine); return Object.keys(GROUPS).flatMap(k => l.filter(q => q.kind === k)) };
  const dot = id => `<span class="dot" style="--c:${esc(project(id)?.color || "var(--faint)")}"></span>`, home = id => id && project(id) ? `${dot(id)}${esc(project(id).name)}` : "";
  const day = d => dayName(d, D.today);

  /* how: "" the last reading, "after" the files read again after a click, "fresh" everything (Buffer included, slow). */
  let clicks = 0, reading = 0, again = 0;
  async function load(how) {
    const full = ["after", "fresh"].includes(how), since = clicks;
    if (!full && reading) return;
    reading += full;
    try {
      const r = await fetch("/api/studio" + (full ? `?${how}=1` : ""));
      if (!r.ok) throw new Error(`The server answered ${r.status}`);
      const d = await r.json(), changed = !D || d.at !== D.at || failed;
      if (since !== clicks) return;   // older than the last click: its own reading is on its way
      D = d;
      failed = "";
      if (changed) show();
      clearTimeout(again);
      if (d.stale || d.refreshing) again = setTimeout(load, 4000);
    } catch (e) {
      failed = navigator.onLine ? e.message : "You are offline";
      if (D) show(); else $("#app").innerHTML = `<div class="loading"><div class="empty"><h2>Content does not answer</h2><p>${esc(failed)}</p><button class="btn pri" data-a="reload">Try again</button></div></div>`;
    } finally { reading -= full }
  }
  /* A reading never redraws under someone's hands: it waits for the end of the dialog or of the sentence. */
  let late = false;
  const show = () => { late = typing(); if (!late) keep() };
  const typing = () => document.activeElement?.matches("input,textarea") || $("dialog[open]") || S.busy || $$("video").some(v => !v.paused);
  const shown = () => document.visibilityState === "visible";
  setInterval(() => shown() && load(), 30000);
  document.addEventListener("visibilitychange", () => shown() && load());

  /* What a click changes is shown at once; the reading that follows confirms it. */
  function expect(b) {
    const s = b.series && oneSeries(b.series), gone = {approve_posts: q => q.batch && !q.batch.length, reject_posts: q => q.batch && !q.batch.length, approve_piece: q => q.piece === `${b.project}:${b.content}`, reject_piece: q => q.piece === `${b.project}:${b.content}`,
      grow: q => q.series === b.series && q.format === b.format, drop: q => q.series === b.series && q.format === b.format, trust: q => q.kind === "trust" && q.series === b.series, later: q => q.id === b.key, retry: q => q.do === "retry" && q.content === b.content && q.account === b.account,
      there: q => q.do === "unsure" && q.content === b.content && q.account === b.account, not_there: q => q.do === "unsure" && q.content === b.content && q.account === b.account}[b.do];
    if (b.do === "approve_posts" || b.do === "reject_posts") S.out.clear();   // what was left out is now the whole batch
    if (b.do === "approve_posts" || b.do === "reject_posts") for (const q of D.queue) if (q.batch) q.batch = q.batch.filter(x => !b.posts?.some(p => p.ref === x.ref) && !b.refs?.includes(x.ref));
    if (gone) D.queue = D.queue.filter(q => !gone(q));
    if (b.do === "reply" && !["like", "unlike", "restore"].includes(b.action)) D.queue = D.queue.filter(q => q.kind !== "reply" || (q.replies = q.replies.filter(r => r.task !== b.task || r.run !== b.run || r.draft !== b.draft)).length);
    if (s && b.do === "trust") s.trust = b.level;
    if (s && b.do === "pause") s.paused = b.paused;
    if (s && b.do === "run") s.running = true;
    if (b.do === "edit_project") Object.assign(project(b.project), b.voice != null && {voice: b.voice}, b.about != null && {about: b.about}, b.sources && {sources: b.sources.filter(Boolean)});
    if (s && b.do === "order") s.orders.push({text: b.text, count: b.count || 1});
    if (s && b.do === "rule") b.remove ? s.rules = s.rules.filter(r => r.text !== b.text) : s.rules.push({text: b.text, since: D.today});
  }

  /* One button: sends, shows the result, reads the page again behind. Returns the answer, or null when refused. */
  async function act(body, done, undo) {
    if (S.busy) return null;
    S.busy = body.do;
    document.body.setAttribute("aria-busy", "true");
    try {
      const r = await fetch("/api/studio", {method: "POST", headers: {"Content-Type": "application/json", "X-Tableau": "1"}, body: JSON.stringify(body)});
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || d.erreur || `The server answered ${r.status}`);
      S.busy = "";
      if (done !== false) { clicks++; expect(body); show(); toast(done || d.said || "Done", false, undo); load("after") }
      return d;
    } catch (e) {
      toast(navigator.onLine ? e.message : "You are offline: nothing was sent", true);
      return null;
    } finally {
      S.busy = "";
      document.body.removeAttribute("aria-busy");
    }
  }

  // ---- small parts ------------------------------------------------------------------------------------------------
  const picture = (c, cls = "") => c.image ? `<img class="${cls}" src="${esc(c.image)}" alt="" loading="lazy">` : `<div class="tx">${esc((c.text || c.title || "").slice(0, 150))}</div>`;
  const trust = s => { const i = TRUST.findIndex(t => t[0] === s.trust); return s.paused ? `<span class="trust mut"><span class="lv"><i></i><i></i><i></i></span>${s.has_task ? "Paused" : "By hand"}</span>`
    : `<span class="trust ${TRUST[i][3]}"><span class="lv">${[0, 1, 2].map(k => `<i class="${k <= i ? "f" : ""}"></i>`).join("")}</span>${TRUST[i][1]}</span>` };
  const runs = l => `<span class="runs" role="img" aria-label="${plural(l.length, "run")}, ${l.filter(r => r.state === "failed").length} failed">${l.slice(0, 6).reverse().map(r => `<i class="${{done: "", failed: "x", running: "l"}[r.state]}"></i>`).join("")}</span>`;
  const times = m => m == null ? `<span class="mut">Too early</span>` : `<span class="num ${m >= 1.2 ? "ok" : m < .5 ? "bad" : ""}">${m.toFixed(1)}x</span>`;
  const hour = (a, v) => `<input class="inp time num" inputmode="numeric" maxlength="5" placeholder="19:00" value="${esc(v)}" data-time="${esc(a.id)}" aria-label="Hour on ${esc(a.name)}, 24 hours">`;   // a native time field follows the device: "07:00" for 19:00
  const isHour = v => /^([01]\d|2[0-3]):[0-5]\d$/.test(v);
  const why = t => `<div class="why">${icon("eye", 16)}<span><b>Why you see this.</b> ${esc(t)}</span></div>`;
  const empty = (title, text, button = "") => `<div class="empty"><h2>${esc(title)}</h2><p>${esc(text)}</p>${button}</div>`;
  const head = (title, right = "") => `<div class="head"><h1>${esc(title)}</h1>${S.p && project(S.p) ? `<button class="scope nodesk" data-p="">${home(S.p)}${icon("close", 14)}</button>${project(S.p).folder ? `<button class="btn ghost" data-go="setup">${icon("gear", 16)}Project setup</button>` : ""}` : ""}<span class="grow"></span>${right}</div>`;
  const nextRun = s => s.running ? "Being made" : s.paused || !s.next ? "" : (() => { const t = new Date(s.next * 1000); return `${day(`${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`)}, ${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}` })();
  const notes = () => [failed && `This page could not be refreshed: ${failed}`, ...D.errors].filter(Boolean).map(t => `<div class="notice" role="status">${icon("warn", 16)}<span>${esc(t)}</span></div>`).join("");

  // ---- shell ------------------------------------------------------------------------------------------------------
  function rail() {
    const n = queue().length, alone = ["add", "connections", "tool"].includes(S.view), list = D.projects.slice(0, 10), current = S.p && !list.some(p => p.id === S.p) ? [project(S.p)].filter(Boolean) : [];
    return `<aside class="rail"><div class="brand"><b>Content</b><span style="display:flex"><button class="ib" data-a="find" aria-label="Find anything" title="Find anything (Ctrl K)">${icon("search")}</button><button class="ib" data-a="theme" aria-label="Switch theme" title="Switch theme">${icon("sun")}</button></span></div>
      <button class="btn pri wide" data-a="ask">${icon("plus", 16)}New</button><div style="height:12px"></div>
      ${NAV.map(([v, l]) => `<button class="nav ${S.view === v ? "on" : ""}" data-go="${v}" ${S.view === v ? 'aria-current="page"' : ""}>${icon(v)}${l}${v === "today" && n ? `<span class="n">${n}</span>` : ""}</button>`).join("")}
      <div class="railh">Projects</div><button class="nav ${S.p || alone ? "" : "on"}" data-p="">${icon("all", 16)}All projects</button>
      ${[...current, ...list].map(p => `<button class="nav ${S.p === p.id && !alone ? "on" : ""}" data-p="${esc(p.id)}">${dot(p.id)}<span class="t">${esc(p.name)}</span></button>`).join("")}
      ${D.projects.length > 10 ? `<button class="nav" data-a="find">${icon("search", 16)}${D.projects.length - 10} more</button>` : ""}
      <button class="nav" data-go="add">${icon("plus", 16)}Add a project</button><div class="grow" style="min-height:16px"></div>
      <button class="nav ${S.view === "connections" ? "on" : ""}" data-go="connections">${icon("plug")}Connections</button></aside>`;
  }
  const mobileTop = () => `<div class="mtop"><button class="scope" data-a="scope" aria-haspopup="menu">${S.p ? dot(S.p) : icon("all", 16)}<span class="t">${esc(S.p ? project(S.p)?.name : "All projects")}</span>${icon("down", 16)}</button><button class="ib" data-a="find" aria-label="Find anything">${icon("search")}</button><button class="ib" data-go="connections" aria-label="Connections">${icon("plug")}</button></div>`;
  const tabbar = () => { const b = ([v, l]) => `<button class="${S.view === v ? "on" : ""}" data-go="${v}">${icon(v, 20)}${l}</button>`; return `<nav class="tabbar" aria-label="Pages">${b(NAV[0])}${b(NAV[1])}<button class="plus" data-a="ask" aria-label="New"><span>${icon("plus", 22)}</span></button>${b(NAV[2])}${b(NAV[3])}</nav>` };

  // ---- today ------------------------------------------------------------------------------------------------------
  function today() {
    const l = queue();
    if (l.length && !l.some(q => q.id === S.q)) S.q = l[0].id;
    const q = l.find(x => x.id === S.q), running = D.series.filter(s => s.running && mine(s)), week = addDays(D.today, 7);
    const planned = D.pieces.filter(c => mine(c) && c.posts.some(p => p.state === "planned" && p.date >= D.today && p.date < week)).length, bad = D.series.filter(s => mine(s) && s.runs[0]?.state === "failed").length;
    const row = x => `<button class="qi ${x.id === S.q ? "on" : ""}" data-q="${esc(x.id)}">${x.image ? `<img class="th" src="${esc(x.image)}" alt="" loading="lazy">` : `<span class="ph">${icon({reply: "reply", fix: "warn", trust: "shield", approve: "text"}[x.kind] || "series")}</span>`}<span style="min-width:0"><b>${esc(title(x))}</b><span class="sub">${x.project ? home(x.project) : "Several projects"}<span class="grow"></span>${platforms(x.platforms, 13, 4)}</span></span></button>`;
    return `<div class="today ${S.open && q ? "open" : ""}"><div class="queue"><div class="head"><h1>Today</h1>${S.p && project(S.p)?.folder ? `<button class="ib" data-go="setup" aria-label="Project setup" title="Project setup">${icon("gear")}</button>` : ""}</div>
      <div class="night"><span><b>${running.length}</b> being made</span><span><b>${planned}</b> go out in 7 days</span>${bad ? `<span class="bad"><b class="bad">${bad}</b> failed last time</span>` : ""}</div>${notes()}
      ${Object.keys(GROUPS).map(k => { const g = l.filter(x => x.kind === k); return g.length ? `<div class="qg">${GROUPS[k]}<span class="num">${g.length}</span></div>${g.slice(0, S.more.has(k) ? 999 : 5).map(row).join("")}${g.length > 5 && !S.more.has(k) ? `<button class="more" data-more="${k}">Show ${g.length - 5} more</button>` : ""}` : "" }).join("") || `<div class="qg">Nothing waits for you.</div>`}</div>
      <div class="view"><button class="btn ghost back" data-a="back">${icon("left", 16)}Today</button>${q ? detail(q) : empty("Nothing waits for you", "The series keep going. What needs a decision lands here.", `<button class="btn" data-go="series">See the series</button>`)}</div></div>`;
  }
  const title = q => q.kind === "grow" ? `${q.title}: ${q.score.toFixed(1)}x the usual` : q.kind === "drop" ? `${q.title}: ${q.score.toFixed(1)}x the usual` : q.kind === "trust" ? (q.level === "own" ? `Let ${q.title} publish on its own?` : `${q.title}: ${plural(q.count, "sample")} to look at`) : q.title;
  const top = q => `<div style="display:flex;gap:2px;align-items:center;color:var(--mut);flex-wrap:wrap">${q.project ? home(q.project) : ""}${q.series && oneSeries(q.series) ? `<button class="btn ghost small-b" data-one="${esc(q.series)}">${esc(oneSeries(q.series).name)}</button>` : ""}</div>`;
  const bar = (yes, extra = "", no = "Not now", disabled = false) => `<div class="bar"><button class="btn pri" data-a="yes" ${disabled ? "disabled" : ""}>${yes}<kbd>A</kbd></button>${extra}<span class="grow"></span>${no ? `<button class="btn ghost" data-a="later">${no}<kbd>S</kbd></button>` : ""}</div>`;
  const table = rows => `<div class="pl" style="margin-top:16px;border-top:1px solid var(--line)">${rows.map(r => `<div style="grid-template-columns:minmax(0,1fr) minmax(0,1.3fr)"><span>${esc(r[0])}</span><span>${esc(r[1])}</span></div>`).join("")}</div>`;
  const askBack = (none = false) => `<button class="btn" data-a="no" ${none ? "disabled" : ""}>Ask for changes</button>`;
  const kept = q => q.batch.filter(b => !S.out.has(b.ref) && b.shown);

  function detail(q) {
    if (q.batch) {
      const n = kept(q).length;
      return `<div class="vin one" style="grid-template-columns:minmax(0,860px)"><div class="vtxt">${top(q)}<h1>${esc(q.title)}</h1><p class="mut">${q.batch.length > 1 ? "One batch, one decision. Open a post to read or correct it, untick it to leave it out." : "Open it to read or correct it."}</p>
        <div class="batch">${q.batch.map(b => `<div class="bi ${S.out.has(b.ref) || !b.shown ? "off" : ""}"><button class="pic" data-read="${esc(b.ref)}" aria-label="Read this post">${b.image ? `<img src="${esc(b.image)}" alt="" loading="lazy">` : `<div class="tx">${esc(b.text.slice(0, 220))}</div>`}<b>${esc(b.title)}</b></button><button class="tick" data-tick="${esc(b.ref)}" aria-pressed="${!S.out.has(b.ref)}" aria-label="Include this post">${icon("check", 16)}</button><span class="s">${day(b.date)}, ${esc(b.time)}${S.text[b.ref] != null ? ", corrected" : ""}</span>${b.findings.map(f => `<span class="find">${esc(f)}</span>`).join("")}</div>`).join("")}</div>${why(q.why)}</div></div>${bar(n === q.batch.length ? (n > 1 ? `Approve all ${n}` : "Approve") : `Approve ${n}`, askBack(!n), "Not now", !n)}`;
    }
    if (q.kind === "approve") {
      const to = q.targets.length ? q.targets : [], text = S.text[q.id] ?? q.caption;
      return `<div class="vin">${q.video ? `<video class="hero" src="${esc(q.video)}" poster="${esc(q.image)}" controls playsinline preload="metadata"></video>` : `<img class="hero" src="${esc(q.image)}" alt="">`}<div class="vtxt">${top(q)}<h1>${esc(q.title)}</h1>${q.changed ? `<p class="warn" style="margin-bottom:10px">It changed since you approved it.</p>` : ""}
        <div class="lab">Caption</div>${q.editable ? `<textarea class="inp cap" data-text="${esc(q.id)}" aria-label="Caption">${esc(text)}</textarea>` : `<div class="body">${esc(text || "No caption file")}</div>`}
        <div class="field"><div class="lab">Goes to</div><div class="goes">${to.map(t => `<span class="chip on">${platform(account(t.account)?.platform)}${esc(account(t.account)?.name || t.account)}<span class="num">${esc(t.time)}</span></span>`).join("") || `<span class="warn">This series has no account yet. Add one in the series first.</span>`}</div></div>
        <div class="field"><div class="lab">Day</div><div class="goes" role="group" aria-label="Day">${[["", "First free day"], ...[...new Set([...[1, 2, 3, 4, 5].map(k => addDays(D.today, k)), ...(q.day ? [q.day] : [])])].sort().map(v => [v, day(v)])].map(([v, l]) => { const on = dayOf(q) === v, busy = v && taken(q, v); return `<button class="chip ${on ? "on" : ""}" data-day="${v}" aria-pressed="${on}" ${busy ? `disabled title="Already a post that day"` : ""}>${l}</button>` }).join("")}</div></div>${why(q.why)}</div></div>${bar(q.pilot ? "Approve, keep this format" : "Approve", askBack(), "Not now", !to.length)}`;
    }
    if (q.kind === "reply") return `<div class="vin one"><div class="vtxt">${top(q)}<h1>${esc(q.account || "Replies")}</h1>${q.replies.map((r, i) => { const k = replyKey(r), text = S.text[k] ?? r.text, said = r.thread.slice(-3); return `<div class="reply">${said.length ? said.map(m => `<div><p class="small mut">${esc(m.them ? m.author || "Them" : "You")}</p><p>${esc(m.text)}</p></div>`).join("") : `<p class="small mut">${esc(r.title)}</p><p class="body">${esc(r.context)}</p>`}
        <textarea class="inp" rows="2" data-text="${esc(k)}" data-limit="${r.limit || ""}" aria-label="Your reply">${esc(text)}</textarea>
        <p class="small mut room">${room(text, r.limit)}${r.note ? `<span class="warn">${esc(r.note)}</span>` : ""}</p>
        ${said.length && r.context ? `<details><summary>What the draft was based on</summary><p class="body small">${esc(r.context)}</p></details>` : ""}
        <div class="foot">${r.link ? `<a class="btn ghost" href="${esc(r.link)}" target="_blank" rel="noreferrer">Open</a>` : ""}${r.likeable ? `<button class="btn ghost" data-like="${i}" aria-pressed="${r.like}">${icon("heart")}${r.like ? "Liked too" : "Like too"}</button>` : ""}<span class="grow"></span>${r.talk ? `<button class="btn ghost" data-stop="${i}">Stop conversation</button>` : ""}<button class="btn ghost" data-drop="${i}">${r.like ? "Like only" : "Do not reply"}</button><button class="btn" data-send="${i}">Send</button></div></div>` }).join("")}${why(q.why)}</div></div>${bar(q.replies.length > 1 ? `Send all ${q.replies.length}` : "Send")}`;
    if (q.kind === "grow" || q.kind === "drop") {
      const s = oneSeries(q.series), up = q.kind === "grow";
      return `<div class="vin"><img class="hero dec" src="${esc(q.image)}" alt=""><div class="vtxt">${top(q)}<h1>${esc(title(q))}</h1>${table([...q.accounts.map(a => [`${platformName(account(a.account)?.platform)} ${account(a.account)?.name || ""}`, `${number(a.views)} views, usually about ${number(Math.round(a.usual || 0))}`]), ["Measured on", `${plural(q.posts, "post")}${q.posts < 4 ? ": a good sign, not a proof" : ""}`]])}
        <h2 style="margin:22px 0 6px">${up ? "Make 3 more" : "Stop this format"}</h2><p>${up ? "The next 3 pieces of this series use this format, before the usual draw." : `It leaves the draw of ${esc(s?.name)}, and its share goes to the others. You can bring it back from the series.`}</p>${up && s?.minutes ? `<p class="mut small" style="margin-top:8px">About ${duration(s.minutes * 3)} of studio in total</p>` : ""}${why(q.why)}</div></div>${bar(up ? "Make 3 more" : "Stop it", "", up ? "Not now" : "Keep it")}`;
    }
    if (q.kind === "trust") {
      const s = oneSeries(q.series), own = q.level === "own", samples = (q.samples || []).map(piece).filter(Boolean);
      return `<div class="vin one" style="grid-template-columns:minmax(0,760px)"><div class="vtxt">${top(q)}<h1>${esc(title(q))}</h1><p>${own ? `You approved ${plural(q.count, "piece")} in a row without a correction. From now on it publishes alone, and comes back to ask after two failed runs.` : "Look at what it made. If it is good, it starts asking you before each piece. If not, say what to change and it keeps practising."}</p>
        ${samples.length ? `<div class="batch">${samples.map(c => `<div class="bi"><button class="pic" data-c="${esc(c.key)}">${picture(c)}<b>${esc(c.title)}</b></button></div>`).join("")}</div>` : ""}${why(q.why)}</div></div>${bar(own ? "Let it publish" : "Start asking me", own ? "" : `<button class="btn" data-a="teach">Say what to change</button>`, own ? "Keep asking me" : "Not now", !s)}`;
    }
    return `<div class="vin one"><div class="vtxt">${top(q)}<h1>${esc(q.title)}</h1><p>${esc(q.text)}</p>${q.where ? table([["Account", q.where]]) : ""}${(q.accounts || []).length ? `<div class="rows" style="margin-top:16px">${q.accounts.map(i => `<button class="acc" style="width:100%" data-tool="account/${esc(encodeURIComponent(i))}"><span class="who"><span class="ic">${platform(account(i).platform, 16)}</span><b>${esc(account(i).name)}</b></span>${icon("right", 16)}</button>`).join("")}</div>` : ""}${q.do === "unsure" && q.link ? `<p style="margin-top:16px"><a class="btn" href="${esc(q.link)}" target="_blank" rel="noreferrer">${icon("link", 16)}Open the profile</a></p>` : ""}${why(q.why)}</div></div>${{retry: bar("Try again"), unsure: bar("It is there", `<button class="btn" data-a="resend">It is not there, send it again</button>`), link: bar("Open it"), series: bar("Open the series"), accounts: bar("Open the accounts"), none: bar("Seen it", "", "")}[q.do] || bar("Seen it", "", "")}`;
  }
  const room = (text, limit) => limit ? `<span class="num${text.length > limit ? " warn" : ""}">${number(text.length)} of ${number(limit)} characters</span>` : "";
  const taken = (q, v) => D.pieces.some(c => c.key !== q.piece && c.posts.some(p => p.date === v && p.state !== "removed" && q.targets.some(t => t.account === p.account)));
  const dayOf = q => S.day[q.id] ?? q.day ?? "";
  const replyKey = r => `${r.task}/${r.run}/${r.draft}`;

  async function yes(q) {
    if (!q) return;
    if (q.batch) return kept(q).length && act({do: "approve_posts", posts: kept(q).map(b => ({ref: b.ref, shown: b.shown, text: S.text[b.ref] ?? b.text}))}, `${plural(kept(q).length, "post")} approved`);
    if (q.kind === "approve") return q.targets.length && act({do: "approve_piece", project: q.project, content: q.content, shown: q.shown, format: q.format, date: dayOf(q), ...(S.text[q.id] != null && q.editable ? {caption: S.text[q.id]} : {})});
    if (q.kind === "grow") return act({do: "grow", series: q.series, format: q.format, count: 3});
    if (q.kind === "drop") return act({do: "drop", series: q.series, format: q.format});
    if (q.kind === "trust") return act({do: "trust", series: q.series, level: q.level});
    if (q.kind === "reply") { for (const r of q.replies) if (!await reply(r, "approve", "Reply on its way")) break; return }
    if (q.do === "retry") return act({do: "retry", project: q.project, content: q.content, account: q.account});
    if (q.do === "unsure") return act({do: "there", project: q.project, content: q.content, account: q.account});
    if (q.do === "link") return window.open(q.link, "_blank", "noopener");
    if (q.do === "series") return go("series", q.series);
    if (q.do === "accounts") return openTool("accounts?alert=stale");
    return act({do: "later", key: q.id}, "Hidden for a week");
  }
  async function reply(r, action, done) {
    const who = {do: "reply", task: r.task, run: r.run, draft: r.draft}, card = D.queue.find(q => q.replies?.includes(r)), at = card?.replies.indexOf(r);
    const back = async () => {
      if (!await act({...who, action: "restore"}) || !card || D.queue.some(q => q.replies?.some(x => replyKey(x) === replyKey(r)))) return;
      const q = D.queue.find(x => x.id === card.id) || (D.queue.push({...card, replies: []}), D.queue.at(-1));
      q.replies.splice(at, 0, r);
      S.q = q.id;
      keep();
    };
    return act({...who, action, text: S.text[replyKey(r)] ?? r.text}, done, back);
  }

  /* Say what to change: once, and it can stay as a rule. */
  function changes(q) {
    const video = q.kind === "approve" && !q.batch, practice = q.kind === "trust";
    let rule = true, redo = true;
    const box = (k, on, l) => `<button class="chk" role="checkbox" aria-checked="${on}" data-box="${k}"><span class="box">${icon("check", 14)}</span>${l}</button>`;
    const d = dialog(`<div class="dl">${dialogHead("What should change?")}<textarea class="inp" rows="4" placeholder="An arm is missing in the third scene" aria-label="What should change"></textarea><div>${box("rule", true, "Keep it as a rule for every next piece")}${video ? box("redo", true, "Make this one again") : ""}</div><div class="foot"><button class="btn ghost" data-x>Cancel</button><button class="btn pri" data-ok>${practice ? "Keep practising" : q.batch ? `Reject ${plural(kept(q).length, "post")}` : "Send it back"}</button></div></div>`);
    $("textarea", d).focus();
    d.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.box) { b.setAttribute("aria-checked", String(b.getAttribute("aria-checked") !== "true")); rule = $("[data-box=rule]", d).getAttribute("aria-checked") === "true"; redo = $("[data-box=redo]", d)?.getAttribute("aria-checked") === "true" }
      if (!("ok" in b.dataset)) return;
      const text = $("textarea", d).value.trim();
      if (!text && (rule || redo)) return $("textarea", d).focus();
      const done = practice ? await act({do: "rule", series: q.series, text}) && await act({do: "later", key: q.id}, "It practises with your remark") : await act(q.batch ? {do: "reject_posts", refs: kept(q).map(b => b.ref), why: text, rule} : {do: "reject_piece", project: q.project, content: q.content, why: text, rule, redo});
      if (done) d.close();
    });
  }

  /* Reads and corrects one written post of a batch. */
  function readPost(q, ref) {
    let i = q.batch.findIndex(b => b.ref === ref);
    const d = dialog("", "side"), paint = () => {
      const b = q.batch[i], text = S.text[b.ref] ?? b.text;
      d.innerHTML = `<div class="dl">${dialogHead(`${day(b.date)}, ${b.time}`)}${b.image ? `<img src="${esc(b.image)}" alt="" style="width:100%;max-height:44dvh;object-fit:contain;border-radius:10px;background:var(--surface)">` : ""}${b.file && b.file.endsWith(".pdf") ? `<a class="btn" href="${esc(b.file)}" target="_blank" rel="noreferrer">${icon("link", 16)}Open all the slides</a>` : ""}<textarea class="inp" rows="12" aria-label="Text of the post">${esc(text)}</textarea><p class="small mut">${number(text.length)} characters</p>${b.findings.map(f => `<p class="find">${esc(f)}</p>`).join("")}
        <div class="foot"><button class="btn ghost" data-step="-1" ${i ? "" : "disabled"}>${icon("left", 16)}Previous</button><button class="btn ghost" data-step="1" ${i < q.batch.length - 1 ? "" : "disabled"}>Next${icon("right", 16)}</button><span class="grow"></span><button class="btn pri" data-x>Done</button></div></div>`;
    };
    paint();
    d.addEventListener("input", e => { const b = q.batch[i]; if (e.target.value === b.text) delete S.text[b.ref]; else S.text[b.ref] = e.target.value; $(".small.mut", d).textContent = `${number(e.target.value.length)} characters` });
    d.addEventListener("click", e => { const b = e.target.closest("[data-step]"); if (b) { i += +b.dataset.step; paint() } });
    d.addEventListener("close", keep);
  }

  // ---- series -----------------------------------------------------------------------------------------------------
  function studio() {
    if (S.p) return "";
    const n = night(D.series, D.night, Date.now()), now = D.series.filter(s => s.running && s.kind !== "post").sort((a, b) => (a.runs[0]?.at || 0) - (b.runs[0]?.at || 0));
    if (!n.jobs.length && !now.length) return "";
    return `<div class="studio"><div class="t"><h2>${now.length ? "In the studio now" : "Next in the studio"}</h2><span class="grow"></span><span class="small mut">${now.length ? esc(now[0].name) + (now.length > 1 ? `, then ${esc(now.slice(1).map(s => s.name).join(", "))}` : "") : n.booked ? `${duration(n.booked)} booked, ${duration(Math.max(0, n.width - n.booked))} free` : ""}</span></div>
      ${n.jobs.length ? `<div class="lane">${n.jobs.map(j => `<div style="--c:${esc(project(j.s.project)?.color)};left:${j.left}%;width:${j.width}%" title="${esc(j.s.name)}, ${duration(j.s.minutes)}">${j.width > 9 ? esc(j.s.name) : ""}</div>`).join("")}</div><div class="hrs"><span>${n.from}</span><span>${n.to}</span></div>` : ""}<p class="small mut" style="margin-top:10px">One graphics card, one job at a time. You always come first.</p></div>`;
  }
  function series() {
    if (S.id) return oneSeries(S.id) ? seriesPage(oneSeries(S.id)) : `<div class="page">${empty("This series is gone", "It may have been renamed or removed.", `<button class="btn" data-go="series">See the series</button>`)}</div>`;
    const l = D.series.filter(mine).sort((a, b) => a.paused - b.paused || (a.next || 9e15) - (b.next || 9e15)), lim = S.more.has("series") ? 9999 : 24;
    return `<div class="page">${head("Series", `<button class="btn" data-a="ask" data-pre="series">${icon("plus", 16)}New series</button>`)}${notes()}${studio()}${l.length ? `<div class="rows"><div class="row h r-ser"><span>${plural(l.filter(s => !s.paused).length, "series", "series")} running</span><span>When</span><span>Trust</span><span>Views</span><span>Last runs</span><span class="right">Next</span></div>
      ${l.slice(0, lim).map(s => `<button class="row r-ser b" data-one="${esc(s.id)}"><span class="who">${s.image ? `<img src="${esc(s.image)}" alt="" loading="lazy" style="width:38px;height:46px;border-radius:7px;object-fit:cover">` : `<span class="ic" style="width:38px;height:46px">${icon(s.kind === "article" ? "web" : s.kind === "post" ? "text" : "series")}</span>`}<span style="min-width:0;color:inherit;font-size:14px"><b>${esc(s.name)}</b><span style="display:flex;align-items:center">${home(s.project)}</span></span></span><span class="small mut">${esc(s.paused ? "" : s.when)}</span>${trust(s)}<span>${times(s.score)}</span><span>${s.runs.length ? runs(s.runs) : ""}</span><span class="small right ${s.running ? "plan" : "mut"}">${esc(nextRun(s))}</span></button>`).join("")}</div>${l.length > lim ? `<button class="more" data-more="series">Show all ${l.length}</button>` : ""}`
      : empty("No series yet", "A series makes pieces by itself, at your rhythm. It starts in practice and publishes nothing until you say so.", `<button class="btn pri" data-a="ask" data-pre="series">${icon("plus", 16)}New series</button>`)}</div>`;
  }
  const EVENTS = {approved: e => ["Approved", e.content], rejected: e => ["Sent back", e.why || e.content], corrected: e => ["Corrected and approved", e.content], delivered: e => [`Planned on ${platformName(account(e.account)?.platform)}`, `${e.content}, ${e.when || ""}`], blocked: e => [`Did not go out on ${platformName(account(e.account)?.platform)}`, e.why], unsure: e => [`May be out on ${platformName(account(e.account)?.platform)}`, e.why],
    retry: e => ["Tried again", e.content], trust: e => [TRUST.find(t => t[0] === e.level)?.[1] || e.level, e.why || (e.by === "you" ? "Your choice" : "")], ordered: e => ["Asked for", e.text], format: e => [e.relance ? "Made more of a format" : e.statut === "ecarte" ? "Stopped a format" : "Format on", (e.format || "").replaceAll("-", " ")], created: () => ["Created", ""]};
  const eventRow = e => { const [what, more] = (EVENTS[e.event] || (() => [e.event, ""]))(e); return `<div class="acc tall"><span class="num mut small" style="width:58px">${dayMonth(e.at)}</span><span class="list-t ${e.event === "blocked" ? "bad" : ""}">${esc(what)}${more ? `<br><span class="small mut">${esc(more)}</span>` : ""}</span></div>` };

  function seriesPage(s) {
    const t = TRUST.find(x => x[0] === s.trust), ready = D.pieces.filter(c => c.series === s.id && c.stage === "ready").length;
    return `<div class="page"><button class="btn ghost" style="margin:-6px 0 8px -12px" data-go="series">${icon("left", 16)}Series</button>${notes()}<div class="head"><h1>${esc(s.name)}</h1><span class="mut" style="display:flex;align-items:center">${home(s.project)}${s.when && !s.paused ? `, ${esc(s.when)}` : ""}</span><span class="grow"></span>${s.has_task ? `<button class="btn" data-a="pause">${s.paused ? `${icon("play", 16)}Turn on` : `${icon("pause", 16)}Pause`}</button><button class="btn" data-a="run" ${s.running ? "disabled" : ""}>${s.running ? "Being made" : "Make one now"}</button>` : ""}<button class="btn" data-a="order">Ask for something</button></div>
      ${s.about ? `<p class="mut" style="margin:-10px 0 18px;max-width:70ch">${esc(s.about)}</p>` : ""}
      <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap"><div class="seg" role="group" aria-label="Trust">${TRUST.map(x => `<button class="${x[0] === s.trust ? "on" : ""}" aria-pressed="${x[0] === s.trust}" data-level="${x[0]}">${x[1]}</button>`).join("")}</div><span class="mut small">${t[2]}${s.trust === "asks" && s.streak ? `. ${s.streak} of ${s.goal} approved in a row${s.auto_up ? ", then it goes back on its own" : ""}` : s.trust === "asks" && s.auto_up ? `. Goes back on its own after ${s.goal} approved in a row` : ""}</span></div>
      <div class="pipe">${STEPS.map(([k, l, i]) => { const x = s.steps[k] || {}; return `<button class="st" data-step="${k}"><span class="k">${icon(i, 16)}${l}</span><span class="tool">${esc(x.tool || "Not set")}</span><span class="note">${esc(x.note || "")}</span></button>` }).join("")}</div>
      ${s.orders.length ? `<section style="margin-top:0"><h2>Waiting to be made</h2><div class="rows">${s.orders.map(o => `<div class="acc tall"><span class="list-t">${esc(o.text)}</span><span class="small mut">${o.count > 1 ? `${o.count} pieces` : "1 piece"}</span></div>`).join("")}</div></section><div style="height:34px"></div>` : ""}
      <div class="two"><div>${s.formats.length ? `<h2 style="margin-bottom:4px">Formats</h2><p class="mut small" style="margin-bottom:10px">Views compared with the usual post of each account. 6 posts before a verdict.</p><div class="rows"><div class="row h r-lea"><span></span><span class="right">Views</span><span class="right">Posts</span><span class="right">Share</span></div>${s.formats.map(f => `<button class="row r-lea b" style="text-align:left" data-format="${esc(f.id)}"><span><span style="font-weight:500">${esc(f.name)}</span><br><span class="small mut">${f.next ? `Next ${f.next} pieces` : esc(f.state)}</span></span><span class="right">${times(f.score)}</span><span class="right num">${f.posts}</span><span class="right num ${f.share ? "" : "mut"}">${f.share == null ? "" : f.share + " %"}</span></button>`).join("")}</div>` : `<h2 style="margin-bottom:10px">Pieces</h2><p class="mut">${s.pieces ? `${plural(s.pieces, "piece")} so far.` : "Nothing made yet."}</p>`}
        <p style="margin-top:14px"><button class="btn" data-pieces="${esc(s.id)}">See its ${plural(s.pieces, "piece")}</button>${ready && s.trust === "asks" ? `<span class="small mut" style="margin-left:10px">${ready} ready</span>` : ""}</p></div>
      <div><h2 style="margin-bottom:4px">What it learned</h2><p class="mut small" style="margin-bottom:10px">Correct it once: every next piece is checked against it.</p><div class="rows">${s.rules.map((r, i) => `<div class="rule">${icon("check", 16)}<p>${esc(r.text)}<br><span>${esc([r.since ? dayMonth(r.since) : "", r.from].filter(Boolean).join(", "))}</span></p><button class="ib" data-unrule="${i}" aria-label="Remove this rule" title="Remove">${icon("close", 16)}</button></div>`).join("")}<button class="nav" data-a="rule" style="margin-top:4px">${icon("plus", 16)}Add a rule</button></div></div></div>
      ${s.runs.length || s.log.length ? `<div class="two" style="margin-top:38px"><div>${s.runs.length ? `<h2 style="margin-bottom:12px">Last runs</h2><div class="rows">${s.runs.slice(0, 6).map(r => `<div class="acc tall"><span class="num mut small" style="width:58px">${dayMonth(new Date(r.at * 1000).toISOString())}</span><span class="list-t"><span class="${{failed: "bad", running: "plan", done: ""}[r.state]}">${{failed: "Did not finish", running: "Being made", done: "Done"}[r.state]}</span>${r.text ? `<br><span class="small mut">${esc(r.text.slice(0, 220))}</span>` : ""}</span><span class="small mut num">${duration(r.minutes)}</span></div>`).join("")}</div>` : ""}</div><div>${s.log.length ? `<h2 style="margin-bottom:12px">History</h2><div class="rows">${s.log.slice(0, 8).map(eventRow).join("")}</div>` : ""}</div></div>` : ""}
      <p class="mut small" style="margin-top:22px">${[s.minutes ? `Usually ${duration(s.minutes)} of studio` : "", s.brain ? `Brain: ${esc(s.brain)}` : "", s.measured ? `${plural(s.measured, "post")} measured` : ""].filter(Boolean).join(". ")}</p></div>`;
  }
  function stepDialog(s, key) {
    const [, label, ic] = STEPS.find(x => x[0] === key), x = s.steps[key] || {}, job = {find: "find", make: "make"}[key], plugs = D.connections.plugs.filter(p => p.job === job), inUse = s.steps.plugs || [];
    if (key === "publish") return publishDialog(s);
    dialog(`<div class="dl">${dialogHead(label)}<p>${esc(x.tool || "Not set")}</p>${x.note ? `<p class="mut">${esc(x.note)}</p>` : ""}${plugs.length ? `<div><div class="lab">${key === "make" ? "What can make it" : "Where subjects come from"}</div><div class="rows">${plugs.map(p => `<div class="acc tall"><div class="who"><span class="ic">${icon(ic, 16)}</span><div><b>${esc(p.name)}</b><span>${esc(p.what)}${p.cost ? `. ${esc(p.cost)}` : ""}</span></div></div>${inUse.includes(p.id) ? `<span class="small ok">In use</span>` : key === "make" ? `<button class="btn" data-use="${esc(p.name)}">Try it</button>` : ""}</div>`).join("")}</div></div>` : ""}${key === "check" ? `<div><div class="lab">Checked on every piece</div><div class="rows">${s.rules.map(r => `<div class="rule">${icon("check", 16)}<p>${esc(r.text)}</p></div>`).join("") || `<p class="mut">No rule yet.</p>`}</div></div>` : ""}</div>`, "side").addEventListener("click", e => {
      const b = e.target.closest("[data-use]");
      if (b) { e.currentTarget.close(); orderDialog(s, `Use ${b.dataset.use} for the next piece`) }
    });
  }
  function publishDialog(s) {
    const rows = new Map(s.publish.map(t => [t.account, t.time])), all = D.accounts.filter(a => a.project === s.project && a.via === "board" && PUBLISHES.includes(a.platform)), posts = s.kind === "post" || s.kind === "article";
    const d = dialog("", "side"), paint = () => { d.innerHTML = `<div class="dl">${dialogHead("Publish")}${posts ? `<p>${esc(s.steps.publish?.tool || "")}</p><p class="mut">${esc(s.steps.publish?.note || "")}</p>` : `<p class="mut">After your yes, each piece goes to these accounts on the first free day, never two on the same day.</p><div class="rows">${all.map(a => `<div class="acc"><button class="chk" role="checkbox" aria-checked="${rows.has(a.id)}" data-to="${esc(a.id)}"><span class="box">${icon("check", 14)}</span>${platform(a.platform, 16)}<span class="list-t">${esc(a.name)}</span></button>${rows.has(a.id) ? `${hour(a, rows.get(a.id))}` : ""}</div>`).join("") || `<p class="mut" style="padding:12px 0">This project has no account yet.</p>`}</div><div class="foot"><button class="btn ghost" data-x>Cancel</button><button class="btn pri" data-ok>Save</button></div>`}</div>` };
    paint();
    d.addEventListener("input", e => e.target.dataset.time && rows.set(e.target.dataset.time, e.target.value));
    d.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (b?.dataset.to) { rows.has(b.dataset.to) ? rows.delete(b.dataset.to) : rows.set(b.dataset.to, "19:00"); paint() }
      if (b && "ok" in b.dataset && ![...rows.values()].every(isHour)) return toast("Write the hour like 19:00", true);
      if (b && "ok" in b.dataset && await act({do: "edit_series", series: s.id, publish: [...rows].map(([account, time]) => ({account, time}))})) d.close();
    });
  }
  function formatDialog(s, f) {
    const off = f.state === "Stopped", waiting = ["To be tried", "Waiting for you"].includes(f.state);
    const d = dialog(`<div class="dl">${dialogHead(f.name)}<p class="mut">${esc(f.state)}${f.share ? `, ${f.share} % of the draw` : ""}${f.next ? `, next ${f.next} pieces` : ""}</p>${f.accounts.length ? `<div class="rows">${f.accounts.map(a => `<div class="acc"><div class="who"><span class="ic">${platform(account(a.account)?.platform, 16)}</span><div><b>${esc(account(a.account)?.name || a.account)}</b><span>${number(a.views)} views, usually ${number(Math.round(a.usual || 0))}</span></div></div>${times(a.score)}<span class="small mut">${plural(a.posts, "post")}</span></div>`).join("")}</div>` : `<p>Not measured yet.</p>`}${s.draws ? `<div class="foot">${off ? `<button class="btn pri" data-f="bring_back">Bring it back</button>` : waiting ? `<button class="btn pri" data-f="grow1">Try it next</button>` : `<button class="btn" data-f="drop">Stop it</button><button class="btn pri" data-f="grow">Make 3 more</button>`}</div>` : ""}</div>`);
    d.addEventListener("click", async e => {
      const k = e.target.closest("[data-f]")?.dataset.f;
      if (k && await act(k === "grow1" ? {do: "grow", series: s.id, format: f.id, count: 1} : {do: k, series: s.id, format: f.id})) d.close();
    });
  }
  function textDialog(title, hint, button, send, value = "") {
    const d = dialog(`<div class="dl">${dialogHead(title)}<textarea class="inp" rows="4" placeholder="${esc(hint)}" aria-label="${esc(title)}">${esc(value)}</textarea><div class="foot"><button class="btn ghost" data-x>Cancel</button><button class="btn pri" data-ok>${button}</button></div></div>`), t = $("textarea", d);
    t.focus();
    const ok = async () => { if (t.value.trim() && await send(t.value.trim())) d.close() };
    d.addEventListener("click", e => e.target.closest("[data-ok]") && ok());
    d.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ok() });
  }
  const orderDialog = (s, value) => textDialog("What should it make?", "Two more country quizzes, with harder shapes", "Next in line", text => act({do: "order", series: s.id, text}), value);

  // ---- pieces -----------------------------------------------------------------------------------------------------
  const modes = () => `<span class="seg"><button class="${S.mode === "calendar" ? "on" : ""}" data-mode="calendar">Calendar</button><button class="${S.mode === "library" ? "on" : ""}" data-mode="library">Library</button></span>`;
  const movable = c => c.kind === "post" ? c.status === "approved" && c.ref : false;
  function calendar() {
    const from = addDays(monday(D.today), S.week * 7), days = [0, 1, 2, 3, 4, 5, 6].map(k => addDays(from, k)), cap = S.p || !wide() ? 99 : 5, pieces = D.pieces.filter(mine);
    const approved = D.series.flatMap(s => s.log.filter(e => e.event === "approved" && e.when).map(e => e.content));
    const column = d => {
      const l = onDay(pieces, d), past = d < D.today, ghosts = past ? [] : D.series.filter(s => mine(s) && s.trust !== "practice").flatMap(s => s.upcoming.filter(u => u[0] === d && !pieces.some(c => c.series === s.id && c.posts.some(p => p.date === d && p.state !== "removed"))).map(u => ({s, hour: u[1]})));
      return `<div class="day ${past ? "gone" : ""}" data-d="${d}"><div class="dh"><span>${DAYS[weekday(d)]}</span><span class="num ${d === D.today ? "now" : ""}">${+d.slice(8)}</span></div>
        ${l.slice(0, cap).map(x => `<button class="card ${x.state === "published" ? "past" : ""}" data-c="${esc(x.c.key)}" ${movable(x.c) ? 'draggable="true"' : ""}>${picture(x.c)}<span class="m"><b>${esc(x.c.title)}</b><span class="r">${dot(x.c.project)}<span class="num">${esc(x.time)}</span>${platforms(x.platforms, 12, 3)}</span></span></button>`).join("")}${l.length > cap ? `<button class="more" data-list="${d}">${l.length - cap} more</button>` : ""}
        ${ghosts.slice(0, cap).map(g => `<button class="ghost-c" data-one="${esc(g.s.id)}"><b>${esc(g.s.name)}</b><span>${g.s.running && d === D.today ? "Being made now" : g.s.trust === "asks" ? "After your yes" : "Fills itself"}</span><span class="r">${dot(g.s.project)}<span class="num">${esc(g.hour)}</span>${platforms(g.s.platforms, 12, 3)}</span></button>`).join("")}${past ? "" : `<button class="slot" data-a="ask">${icon("plus", 14)}Add</button>`}</div>`;
    };
    return `<div class="page">${head("Pieces", `${modes()}<span class="wk"><button class="ib" data-week="-1" aria-label="Previous week">${icon("left")}</button><button class="btn ghost num" data-week="0" title="This week">${dayMonth(days[0])} to ${dayMonth(days[6])}</button><button class="ib" data-week="1" aria-label="Next week">${icon("right")}</button></span>`)}${notes()}<div class="week ${S.week ? "other" : ""}" data-approved="${approved.length}">${days.map(column).join("")}</div></div>`;
  }
  function library() {
    const word = S.find.toLowerCase(), found = D.pieces.filter(c => mine(c) && (!S.kind || c.kind === S.kind) && (!S.of || c.series === S.of) && (!word || `${c.title} ${c.id} ${c.text || ""}`.toLowerCase().includes(word))), ideas = D.ideas.filter(i => mine(i) && i.open && (!word || `${i.title} ${i.why}`.toLowerCase().includes(word)));
    const of = k => found.filter(c => c.stage === k), count = k => k === "idea" ? ideas.length : of(k).length, l = of(S.stage).sort((a, b) => S.stage === "planned" ? ((a.date || "") < (b.date || "") ? -1 : 1) : ((a.date || "") < (b.date || "") ? 1 : -1)), lim = S.more.has("lib") ? 9999 : 48, kinds = Object.keys(KINDS).filter(k => D.pieces.some(c => mine(c) && c.kind === k));
    return `<div class="page">${head("Pieces", `${modes()}<label class="search">${icon("search", 16)}<input id="find" placeholder="Search" aria-label="Search" value="${esc(S.find)}"></label>`)}<div class="tabs" role="tablist">${Object.entries(STAGES).map(([k, t]) => `<button role="tab" aria-selected="${S.stage === k}" class="${S.stage === k ? "on" : ""}" data-stage="${k}">${t}<span class="num">${count(k)}</span></button>`).join("")}</div>
      ${S.of ? `<div class="chips" style="margin-bottom:14px"><button class="chip on" data-of="">${esc(oneSeries(S.of)?.name || S.of)}${icon("close", 14)}</button></div>` : ""}
      ${S.stage === "idea" ? (ideas.length ? `<div class="rows">${ideas.map((i, k) => `<div class="acc tall">${dot(i.project)}<span class="list-t">${esc(i.title)}<br><span class="small mut">${esc([i.why, i.source].filter(Boolean).join(" "))}</span></span>${D.series.some(s => s.project === i.project && s.kind !== "post") ? `<button class="btn" data-idea="${k}">Make it next</button>` : ""}</div>`).join("")}</div>` : empty("No idea kept here", "Say one, or let a series find its subjects.", `<button class="btn pri" data-a="ask">${icon("plus", 16)}New</button>`))
      : `${kinds.length > 1 ? `<div class="chips" style="margin-bottom:18px">${[["", "Everything"], ...kinds.map(k => [k, KINDS[k]])].map(([k, t]) => `<button class="chip ${S.kind === k ? "on" : ""}" aria-pressed="${S.kind === k}" data-kind="${k}">${t}</button>`).join("")}</div>` : ""}${l.length ? `<div class="grid">${l.slice(0, lim).map(c => `<button class="tile" data-c="${esc(c.key)}">${picture(c)}<b>${esc(c.title)}</b><span class="r">${dot(c.project)}${c.views != null ? `<span class="num">${short(c.views)} views</span>` : c.stage === "planned" && c.date ? esc(day(c.posts.find(p => p.state === "planned")?.date || c.date)) : KINDS[c.kind]}${platforms([...new Set(c.posts.map(p => p.platform))], 13, 3)}</span></button>`).join("")}</div>${l.length > lim ? `<button class="more" style="margin-top:18px" data-more="lib">Show all ${number(l.length)}</button>` : ""}` : empty("Nothing here", word ? "No piece has these words." : "Drop a file, or say what you want.", `<button class="btn pri" data-a="ask">${icon("plus", 16)}New</button>`)}`}</div>`;
  }
  const pieces = () => S.mode === "calendar" ? calendar() : library();

  function pieceSheet(c) {
    const waiting = D.queue.find(q => q.piece === c.key || q.batch?.some(b => b.ref === c.ref && c.ref)), plan = c.kind !== "post" && c.stage === "ready" && !waiting && c.render, s = c.series && oneSeries(c.series);
    const state = p => p.state === "published" ? (p.views != null ? `<span class="num small">${number(p.views)} views</span>` : `<span class="small ok">Published</span>`) : p.state === "removed" ? `<span class="small mut">Removed</span>` : `<span class="small num">${day(p.date)} ${esc(p.time || "")}</span>`;
    const where = c.kind === "post" ? {approved: "Approved, leaves on its day", scheduled: "Scheduled", to_click: `Waiting for your click on ${c.click || "Post"}`, review: "Waiting for your yes", written: "Written", rejected: "Rejected", failed: "Failed", paused: "Draft in Buffer", missing: "Deleted in Buffer", replaced: "Replaced by a newer version", published: "Published"}[c.status] || STAGES[c.stage] : STAGES[c.stage];
    const d = dialog(`<div class="dl">${dialogHead(c.title)}${c.video ? `<video class="hero" style="max-height:52dvh" src="${esc(c.video)}" poster="${esc(c.image || "")}" controls playsinline preload="none"></video>` : c.image ? `<img src="${esc(c.image)}" alt="" style="width:100%;max-height:46dvh;object-fit:contain;border-radius:10px;background:var(--surface)">` : ""}
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${home(c.project)}<span class="mut">${KINDS[c.kind]}, ${esc(where.toLowerCase())}</span><span class="grow"></span>${s ? `<button class="btn ghost" data-one="${esc(s.id)}">${esc(s.name)}</button>` : ""}</div>
      ${c.views != null || c.score != null ? `<div class="nums">${c.views != null ? `<span><b>${number(c.views)}</b><span class="mut small">views</span></span>` : ""}${c.score != null ? `<span><b>${c.score.toFixed(1)}x</b><span class="mut small">the usual</span></span>` : ""}</div>` : ""}${c.error ? `<p class="bad">${esc(c.error)}</p>` : ""}${c.note ? `<p class="mut">${esc(c.note)}</p>` : ""}
      ${c.text ? `<div><div class="lab">Text</div><div class="read"><div class="body">${esc(c.text)}</div></div></div>` : ""}
      ${c.posts.length ? `<div><div class="lab">${c.stage === "published" ? "Went to" : "Goes to"}</div><div class="rows">${c.posts.map(p => `<div class="acc">${platform(p.platform, 16)}<span class="list-t">${esc(account(p.account)?.name || platformName(p.platform))}</span>${state(p)}${p.url ? `<a class="ib" href="${esc(p.url)}" target="_blank" rel="noreferrer" aria-label="Open on ${esc(platformName(p.platform))}">${icon("link", 16)}</a>` : ""}</div>`).join("")}</div></div>` : ""}
      ${plan ? planForm(c) : ""}<div class="foot" style="flex-wrap:wrap">${c.script ? `<button class="btn ghost" data-tool="script/${esc(encodeURIComponent(c.script))}">Script</button>` : ""}${c.folder ? `<button class="btn ghost" data-tool="content/${esc(encodeURIComponent(c.key))}">Files and notes</button>` : c.file ? `<a class="btn ghost" href="${esc(c.file)}" target="_blank" rel="noreferrer">Open the file</a>` : ""}<button class="btn ghost" data-make>Make more from it</button><span class="grow"></span>${waiting ? `<button class="btn pri" data-decide="${esc(waiting.id)}">Decide now</button>` : plan ? `<button class="btn pri" data-plan>Plan it</button>` : c.status === "approved" && c.ref ? `<button class="btn" data-back>Take it back</button>` : ""}</div></div>`, "side");
    d.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.to) { b.setAttribute("aria-checked", String(b.getAttribute("aria-checked") !== "true")); return }
      if (b.dataset.pday != null) { $$("[data-pday]", d).forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)) }); return }
      if ("make" in b.dataset) { d.close(); return ask("", `From "${c.title}", make `) }
      if (b.dataset.decide) { d.close(); S.q = b.dataset.decide; S.open = true; return go("today") }
      if ("back" in b.dataset && await act({do: "withdraw", ref: c.ref})) d.close();
      if ("plan" in b.dataset) {
        const targets = $$("[data-to][aria-checked=true]", d).map(x => ({account: x.dataset.to, time: $(`[data-time="${CSS.escape(x.dataset.to)}"]`, d).value || "19:00"}));
        if (!targets.length) return toast("Choose at least one account", true);
        if (!targets.every(t => isHour(t.time))) return toast("Write the hour like 19:00", true);
        const mark = await act({do: "look", project: c.project, content: c.id}, false);
        if (mark && await act({do: "approve_piece", project: c.project, content: c.id, shown: mark.shown, targets, date: $("[data-pday].on", d)?.dataset.pday || ""})) d.close();
      }
    });
  }
  function planForm(c) {
    const s = c.series && oneSeries(c.series), all = D.accounts.filter(a => a.project === c.project && a.via === "board" && !a.down && PUBLISHES.includes(a.platform)), to = new Map(s?.publish?.length ? s.publish.map(t => [t.account, t.time]) : all.map(a => [a.id, "19:00"]));
    return all.length ? `<div><div class="lab">Plan it on</div><div class="rows">${all.map(a => `<div class="acc"><button class="chk" role="checkbox" aria-checked="${to.has(a.id)}" data-to="${esc(a.id)}"><span class="box">${icon("check", 14)}</span>${platform(a.platform, 16)}<span class="list-t">${esc(a.name)}</span></button>${hour(a, to.get(a.id) || "19:00")}</div>`).join("")}</div><div class="goes" style="margin-top:12px">${[["", "First free day"], ...[1, 2, 3, 4, 5].map(k => [addDays(D.today, k), day(addDays(D.today, k))])].map(([v, l], i) => `<button class="chip ${i ? "" : "on"}" aria-pressed="${!i}" data-pday="${v}">${l}</button>`).join("")}</div></div>` : `<p class="mut">This project has no account to publish on yet.</p>`;
  }

  // ---- results ----------------------------------------------------------------------------------------------------
  function results() {
    const all = D.accounts.filter(mine), read = all.filter(a => a.views7 != null).sort((a, b) => b.views7 - a.views7), none = all.filter(a => a.views7 == null), lim = S.more.has("acc") || S.p ? 999 : 8;
    const now = read.reduce((t, a) => t + a.views7, 0), before = read.reduce((t, a) => t + a.before7, 0), people = all.reduce((t, a) => t + (a.followers || 0), 0), gained = all.reduce((t, a) => t + (a.gained || 0), 0), h = hits(D.pieces.filter(mine));
    const row = a => `<button class="row r-acc b" ${a.via === "board" ? `data-tool="account/${esc(encodeURIComponent(a.id))}"` : "disabled"}><span class="who"><span class="ic">${platform(a.platform, 16)}</span><span style="color:inherit;min-width:0"><b>${esc(a.name)}</b><span>${esc(project(a.project)?.name || "")}${a.down ? `, <span class="bad">down</span>` : ""}</span></span></span><span class="right num">${number(a.followers)}</span><span class="right num">${a.views7 == null ? "" : "+" + number(a.views7)}</span><span class="meter">${a.views7 ? `<i style="width:${Math.max(2, a.views7 / read[0].views7 * 100)}%;background:${esc(project(a.project)?.color)}"></i>` : ""}</span></button>`;
    const formats = D.series.filter(mine).flatMap(s => s.formats.filter(f => f.score != null && f.posts >= 2).map(f => ({s, f}))).sort((a, b) => b.f.score - a.f.score), changed = D.changed.filter(mine);
    const image = (s, f) => { const l = D.pieces.filter(c => c.series === s.id && c.format === f.id && c.image).sort((a, b) => (b.views || 0) - (a.views || 0)); return l[0]?.image || s.image };
    return `<div class="page">${head("Results", `<button class="btn ghost" data-tool="posts">Every post</button>`)}${notes()}${read.length ? `<div class="big"><div><div class="k num">+${short(now)}</div><p class="mut" style="margin-top:6px">views in 7 days${before ? `, <span class="${now >= before ? "ok" : "bad"}">${now >= before ? "up" : "down"} ${Math.abs(Math.round((now / before - 1) * 100))} %</span>` : ""}</p></div><div><div class="k2 num">${number(people)}</div><p class="mut">followers${gained ? `, ${gained > 0 ? "+" : ""}${number(gained)} in 7 days` : ""}</p></div></div>` : `<p class="mut" style="margin-bottom:24px">No figures yet${S.p ? " for this project" : ""}.</p>`}
      ${h ? `<h2>A few posts make most of the views</h2><p class="mut" style="margin:4px 0 18px;max-width:64ch">On ${esc(account(h.account)?.name || h.account)}, 3 posts out of ${h.posts.length} brought ${h.share} % of the views. The usual post gets ${number(h.usual)}. So the series keep trying varied formats, and push the ones that take off.</p><div class="hits" style="--c:${esc(project(account(h.account)?.project)?.color)}" role="img" aria-label="Views of the last ${h.posts.length} posts, oldest first">${h.posts.map(p => `<i class="${h.best.includes(p) ? "h" : ""}" style="height:${p.v / h.best[0].v * 100}%" title="${esc(p.title)}: ${number(p.v)} views"></i>`).join("")}</div><div class="hrs" style="margin:6px 0 36px"><span>${dayMonth(h.posts[0].date)}</span><span>${dayMonth(h.posts.at(-1).date)}</span></div>` : ""}
      <h2 style="margin-bottom:12px">Formats</h2>${formats.length ? `<div class="rows">${formats.slice(0, S.more.has("fmt") ? 99 : 8).map(({s, f}) => `<div class="row r-fmt">${image(s, f) ? `<img class="f" src="${esc(image(s, f))}" alt="" loading="lazy">` : "<span></span>"}<span style="min-width:0"><span style="font-weight:500">${esc(f.name)}</span><br><span class="small mut">${esc(project(s.project)?.name)}</span></span><span class="right">${times(f.score)}</span><span class="right mut num">${plural(f.posts, "post")}</span><span class="right"><button class="btn" data-one="${esc(s.id)}">Open</button></span></div>`).join("")}</div>${formats.length > 8 && !S.more.has("fmt") ? `<button class="more" data-more="fmt">Show all ${formats.length}</button>` : ""}` : `<p class="mut">Nothing measured yet. A format gets its figure after 2 posts and 3 days.</p>`}
      <section><h2>Accounts</h2>${read.length ? `<div class="rows"><div class="row h r-acc"><span></span><span class="right">Followers</span><span class="right">7 days</span><span></span></div>${read.slice(0, lim).map(row).join("")}</div>${read.length > lim ? `<button class="more" data-more="acc">Show all ${read.length}</button>` : ""}` : ""}${none.length ? `<details ${read.length ? "" : "open"}><summary>${plural(none.length, "account")} without a reading</summary><div class="rows">${none.map(row).join("")}</div></details>` : ""}</section>
      ${changed.length ? `<section><h2>Changed without you</h2><div class="rows">${changed.slice(0, 12).map(eventRow).join("")}</div></section>` : ""}</div>`;
  }

  // ---- connections ------------------------------------------------------------------------------------------------
  function connections() {
    const tabs = {platforms: "Platforms", makers: "Makers", scouts: "Scouts", agents: "Agents", tools: "Tools"}, C = D.connections, tab = tabs[S.id] ? S.id : "platforms";
    const cell = (k, l) => `<span data-l="${l}" class="small ${WORKS[k][1]}">${WORKS[k][0]}</span>`, plug = (job, ic) => C.plugs.filter(p => p.job === job).map(p => `<div class="acc tall"><div class="who"><span class="ic">${icon(ic, 16)}</span><div><b>${esc(p.name)}</b><span>${esc(p.what)}</span></div></div><span class="small mut" style="text-align:right">${esc(p.cost)}${p.used.length ? `<br>${esc(p.used.map(i => oneSeries(i)?.name || i).join(", "))}` : ""}</span>${p.used.length || job !== "make" ? "" : `<button class="btn" data-maker="${esc(p.name)}">Try it</button>`}</div>`).join("") || empty("Nothing plugged in yet", "One small file per maker, in the plugs folder of your content.");
    const body = {
      platforms: () => `<p class="mut" style="margin-bottom:18px;max-width:64ch">Where pieces go. Every series of a project can use its accounts.</p><div class="rows"><div class="row h r-con"><span></span><span>Publish</span><span>Numbers</span><span>Read comments</span><span>Reply</span><span class="right">Accounts</span></div>${C.platforms.map(p => `<div class="row r-con"><div class="who"><span class="ic">${platform(p.id, 16)}</span><div><b>${esc(platformName(p.id))}</b><span>${esc(p.via)}</span></div></div>${cell(p.publish, "Publish")}${cell(p.numbers, "Numbers")}${cell(p.comments, "Read comments")}${cell(p.reply, "Reply")}<span class="right num" data-l="Accounts">${p.accounts.length}</span></div>`).join("")}</div><section><h2>Accounts</h2><div class="rows">${D.accounts.map(a => `<button class="acc" style="width:100%" ${a.via === "board" ? `data-tool="account/${esc(encodeURIComponent(a.id))}"` : "disabled"}><span class="who"><span class="ic">${platform(a.platform, 16)}</span><span style="color:inherit"><b>${esc(a.name)}</b><span>${esc(project(a.project)?.name || "No project")}</span></span></span><span class="small ${a.down ? "bad" : "mut"}">${a.down ? "Down" : a.alerts.length ? "Needs a look" : "Connected"}</span></button>`).join("")}</div></section>`,
      makers: () => `<p class="mut" style="margin-bottom:18px;max-width:64ch">What makes the pieces. Any skill on this computer becomes a maker with one small file: what it gives, how long, how much.</p><div class="rows">${plug("make", "spark")}</div>`,
      scouts: () => `<p class="mut" style="margin-bottom:18px;max-width:64ch">What finds the subjects, with a proof next to each idea.</p><div class="rows">${plug("find", "search")}</div>`,
      agents: () => `<p class="mut" style="margin-bottom:18px;max-width:64ch">Every button here is also a command, so an agent or a phone can do the same. An agent can never approve its own work.</p><div class="rows">${[["content-board today", "What waits for you, and its decisions"], ["content-board series list", "Every series and how much it is trusted"], ["content-board plan \"...\"", "One sentence becomes an order or a new series"], ["content-board deliver", "Publishes what you approved"]].map(x => `<div class="acc tall"><div class="who"><span class="ic">${icon("text", 16)}</span><div><b class="num">${esc(x[0])}</b><span>${x[1]}</span></div></div></div>`).join("")}</div><section><h2>Scheduler</h2><div class="acc tall"><div class="who"><span class="ic">${icon("series", 16)}</span><div><b>${C.scheduler.on ? "Connected" : "Not set"}</b><span>${C.scheduler.on ? esc(C.scheduler.error || `Runs ${plural(D.series.filter(s => s.has_task).length, "series", "series")} at their hour`) : "Without it, series are run by hand"}</span></div></div>${D.links.scheduler ? `<a class="btn" href="${esc(D.links.scheduler)}" target="_blank" rel="noreferrer">Open</a>` : ""}</div></section>`,
      tools: () => `<div class="rows">${TOOLS.map(t => `<button class="acc tall" style="width:100%" data-tool="${t[0]}"><span class="who"><span class="ic">${icon(t[3], 16)}</span><span style="color:inherit"><b>${t[1]}</b><span>${t[2]}</span></span></span>${icon("right", 16)}</button>`).join("")}</div>`}[tab]();
    return `<div class="page"><div class="head"><h1>Connections</h1></div>${notes()}<div class="tabs" role="tablist">${Object.entries(tabs).map(([k, t]) => `<button role="tab" aria-selected="${tab === k}" class="${tab === k ? "on" : ""}" data-tab="${k}">${t}</button>`).join("")}</div>${body}</div>`;
  }

  // ---- projects ---------------------------------------------------------------------------------------------------
  function add() {
    const n = S.site;
    return `<div class="page setup"><div class="head"><h1>Add a project</h1></div><div class="sec" style="border:0;padding-top:0"><div><h2>What is it?</h2><p>A website is enough. No site? Describe it in one sentence.</p></div><div><div style="display:flex;gap:8px"><input class="inp" id="site" placeholder="yourproject.com" aria-label="Website or description" value="${esc(S.typed || "")}"><button class="btn pri" data-a="read">Read it</button></div></div></div>
      ${n ? `<div class="sec"><div><h2>Is this right?</h2><p>Everything is written from these. You can change them later.</p></div><div style="display:grid;gap:14px"><label><span class="lab" style="display:block">Name</span><input class="inp" id="p-name" value="${esc(n.name)}"></label><label><span class="lab" style="display:block">What it is</span><textarea class="inp" id="p-about" rows="3">${esc(n.about)}</textarea></label><label><span class="lab" style="display:block">How it speaks</span><textarea class="inp" id="p-voice" rows="3" placeholder="Short sentences, no hype, speaks to one person"></textarea></label><div style="display:flex;align-items:center;gap:10px"><span class="dot" style="--c:${esc(n.color)};width:14px;height:14px"></span><span class="small mut">${n.url ? esc(n.url) : "No website"}</span></div></div></div><div class="foot" style="padding-top:20px"><button class="btn pri" data-a="create">Add it</button></div>` : ""}</div>`;
  }
  function setup() {
    const p = project(S.id || S.p);
    if (!p) return `<div class="page">${empty("Choose a project", "Its voice, its sources and its accounts are set here.", `<button class="btn" data-a="find">Find a project</button>`)}</div>`;
    if (!p.folder) return `<div class="page">${empty(p.name, "This project only has written posts. Add it as a project to give it a voice and series.", `<button class="btn pri" data-go="add">Add a project</button>`)}</div>`;
    const list = D.series.filter(s => s.project === p.id), accounts = D.accounts.filter(a => a.project === p.id), line = (l, t, b) => `<div><span>${l}</span><span style="flex:1;min-width:0;overflow-wrap:anywhere">${t}</span>${b}</div>`, edit = k => `<button class="btn ghost" data-edit="${k}">${p[k]?.length ? "Edit" : "Add"}</button>`;
    return `<div class="page setup"><div class="head"><span class="dot" style="--c:${esc(p.color)};width:12px;height:12px"></span><h1>${esc(p.name)}</h1></div>${notes()}<div class="sec" style="border:0;padding-top:0"><div><h2>Voice and files</h2><p>Everything is written from these.</p></div><div class="found" style="margin:0">${line("What it is", esc(p.about) || `<span class="mut">Not said yet</span>`, edit("about"))}${line("Voice", esc(p.voice) || `<span class="mut">Not said yet</span>`, edit("voice"))}${line("Sources", p.sources.length ? p.sources.map(esc).join("<br>") : `<span class="mut">None yet</span>`, edit("sources"))}${line("Look", "Styles and characters", `<button class="btn ghost" data-tool="styles?project=${esc(p.id)}">Open</button>`)}${line("Scripts", "Every script of this project", `<button class="btn ghost" data-tool="scripts?project=${esc(p.id)}">Open</button>`)}${line("The rest", "Music, trained models, catch-up, costs", `<button class="btn ghost" data-tool="project/${esc(p.id)}">Open</button>`)}</div></div>
      <div class="sec"><div><h2>Series</h2><p>What makes pieces for this project.</p></div><div>${list.map(s => `<button class="acc" style="width:100%" data-one="${esc(s.id)}"><span class="list-t" style="font-weight:500">${esc(s.name)}</span>${trust(s)}</button>`).join("")}<button class="nav" data-a="ask" data-pre="series">${icon("plus", 16)}New series</button></div></div>
      <div class="sec"><div><h2>Accounts</h2><p>Where it publishes.</p></div><div>${accounts.map(a => `<div class="acc"><div class="who"><span class="ic">${platform(a.platform, 16)}</span><div><b>${esc(a.name)}</b><span>${esc(platformName(a.platform))}</span></div></div><span class="small ${a.down ? "bad" : "mut"}">${a.down ? "Down" : plural(a.followers || 0, "follower")}</span></div>`).join("") || `<p class="mut">None yet. Practice needs none.</p>`}<button class="nav" data-tool="accounts">${icon("plus", 16)}Add or edit an account</button></div></div>
      <div class="sec"><div><h2>Limits</h2><p>Whatever the series want, never above these.</p></div><div class="found" style="margin:0">${line("Posts", "1 a day per account, on the first free day", "")}${line("Money", "No paid service without asking you", "")}${line("Stop if", "Two runs in a row fail: the series asks you again", "")}</div></div></div>`;
  }
  const EDITS = {about: ["What it is", "An app that turns a course into quizzes"], voice: ["How it speaks", "Short sentences, no hype, speaks to one person"], sources: ["Sources, one per line", "https://yourproject.com"]};

  // ---- the earlier page, for what has its own editor there --------------------------------------------------------
  const toolName = id => TOOLS.find(t => id.startsWith(t[0]))?.[1] || {script: "Script", account: "Account", project: "Project"}[id.split(/[/?]/)[0]] || "Tools";
  const tool = () => `<div class="tool-head"><button class="btn ghost" data-a="leave">${icon("left", 16)}Back</button><b>${esc(toolName(S.id))}</b></div><iframe class="tool-frame" src="/classic?inside#/${esc(S.id)}" title="${esc(toolName(S.id))}"></iframe>`;
  const openTool = id => { S.from = location.hash; go("tool", id) };

  // ---- drawing ----------------------------------------------------------------------------------------------------
  const PAGES = {today, series, pieces, results, connections, add, setup, tool};
  function draw() {
    if (!D) return;
    if (S.p && !project(S.p)) S.p = null;
    $("#app").innerHTML = `<div class="app">${rail()}<main class="${S.view === "tool" ? "framed" : ""}" tabindex="-1">${S.view === "tool" ? "" : mobileTop()}${PAGES[S.view]()}</main>${tabbar()}</div>`;
    if (S.view === "today" && wide()) { $("main").style.overflow = "hidden"; $(".today").style.height = "100dvh" }
    document.title = `${{today: "Today", series: oneSeries(S.id)?.name || "Series", pieces: "Pieces", results: "Results", connections: "Connections", add: "Add a project", setup: "Project setup", tool: toolName(S.id)}[S.view]}, Content`;
  }
  /* Draws again in place: scroll and focus stay where they were. */
  function keep() {
    if (S.view === "tool" && $(".tool-frame")) return;
    const spots = ["main", ".queue", ".view", ".tabs"].map(s => [s, $(s)?.scrollTop, $(s)?.scrollLeft]), f = document.activeElement, key = f?.dataset && Object.entries(f.dataset)[0], id = f?.id, at = f?.selectionStart;
    draw();
    for (const [s, y, x] of spots) if ($(s)) { if (y) $(s).scrollTop = y; if (x) $(s).scrollLeft = x }
    const again = id ? document.getElementById(id) : key && $$(`[data-${key[0].replace(/[A-Z]/g, c => "-" + c.toLowerCase())}]`).find(x => x.dataset[key[0]] === key[1]);
    again?.focus({preventScroll: true});
    if (id === "find" && at != null) again?.setSelectionRange(at, at);
  }
  function go(view, id = "", p = S.p) {
    Object.assign(S, {view, id, p, open: view === "today" && S.open});
    const a = writeAddress(S);
    if (a !== location.hash) history.pushState(null, "", a);
    draw();
    $("main").scrollTop = 0;
    $("main").focus({preventScroll: true});
  }
  addEventListener("popstate", () => { $$("dialog[open]").forEach(d => d.close()); Object.assign(S, readAddress(location.hash), {open: false}); draw() });
  addEventListener("hashchange", () => { const a = readAddress(location.hash); if (a.view !== S.view || a.id !== S.id || a.p !== S.p) { Object.assign(S, a); draw() } });

  function toast(text, bad, undo) {
    $(".toast")?.remove();
    const e = document.createElement("div");
    e.className = "toast";
    e.popover = "manual";
    e.setAttribute("role", bad ? "alert" : "status");
    e.textContent = text;
    if (undo) { const b = document.createElement("button"); b.textContent = "Undo"; b.onclick = () => { e.remove(); undo() }; e.append(b) }
    document.body.append(e);
    e.showPopover();
    setTimeout(() => e.remove(), bad || undo ? 7000 : 4000);
  }
  function dialog(html, cls = "") {
    const d = document.createElement("dialog");
    d.className = cls;
    d.innerHTML = html;
    document.body.append(d);
    d.addEventListener("close", () => { d.remove(); if (late) show() });
    d.addEventListener("click", e => {
      const b = e.target.closest("button");
      if (e.target === d || e.target.closest("[data-x]")) return d.close();
      if (b?.dataset.one || b?.dataset.tool || b?.dataset.c) { d.close(); handle(b) }
    });
    d.showModal();
    return d;
  }
  const dialogHead = t => `<div class="dh2"><h2>${esc(t)}</h2><button class="ib" data-x aria-label="Close">${icon("close")}</button></div>`;

  // ---- one box for everything -------------------------------------------------------------------------------------
  const EXAMPLES = [["Two more videos on the format that works best", "up"], ["A weekly post about what we shipped", "series"], ["A short video every two nights with practical tips", "spark"]];
  function ask(pre = "", value = "") {
    let plan = null, error = "", reading = false, text = value, manual = false;
    const d = dialog("", "new");
    const planRows = p => p.kind === "order" ? [["Asked to", p.name], ["Makes", p.text], ["How many", String(p.count)], ["Then", {practice: "It is kept for you to look at, nothing goes out", asks: "It waits for your yes in Today", own: "It goes out on its own"}[p.trust]]]
      : [["Project", project(p.project)?.name], ["Name", p.name], ["Makes", p.about || p.instructions.split("\n")[0]], ["With", D.connections.plugs.find(x => x.id === p.maker)?.name || "An agent, step by step"], ["When", p.when], ["Starts", "In practice: you see what it makes, nothing goes out"]];
    const paint = () => {
      const list = D.series.filter(mine);
      d.innerHTML = `<div class="dl">${dialogHead("What do you want?")}<div class="drop"><textarea class="askb" placeholder="${pre === "series" ? "A series about, for, every" : "Say it in one sentence, or drop a video"}" aria-label="What do you want">${esc(text)}</textarea><div style="display:flex;gap:8px;align-items:center"><button class="btn" data-file>${icon("file", 16)}Add a video</button><span class="grow"></span><button class="btn ${plan || manual ? "" : "pri"}" data-read ${reading ? "disabled" : ""}>${reading ? `<span class="spin"></span>Reading` : plan ? "Read again" : "Continue"}</button></div></div>
        ${error ? `<p class="warn" role="alert">${esc(error)}</p>` : ""}${plan ? `<div><h2 style="margin-bottom:8px">${esc(plan.say || (plan.kind === "order" ? "One more for a series you have" : "A new series"))}</h2><div class="pl" style="border-top:1px solid var(--line)">${planRows(plan).map(x => `<div><span>${x[0]}</span><span>${esc(x[1])}</span></div>`).join("")}</div>${plan.kind === "series" ? `<details><summary>What its agent is told</summary><textarea class="inp" rows="8" data-ins aria-label="Instructions">${esc(plan.instructions)}</textarea></details>` : ""}</div><div class="foot"><button class="btn ghost" data-x>Cancel</button>${plan.kind === "order" && oneSeries(plan.series)?.has_task && !oneSeries(plan.series).running ? `<button class="btn" data-do="now">Make it now</button>` : ""}<button class="btn pri" data-do="">${plan.kind === "order" ? "Next in line" : "Start practice"}</button></div>`
          : manual ? `<div><div class="lab">Which series makes it?</div><div class="rows">${list.map(s => `<button class="acc" style="width:100%" data-pick="${esc(s.id)}">${dot(s.project)}<span class="list-t">${esc(s.name)}</span>${trust(s)}</button>`).join("")}</div></div>` : reading ? "" : `<div class="egs">${EXAMPLES.map(x => `<button data-eg="${esc(x[0])}">${icon(x[1], 16)}${esc(x[0])}</button>`).join("")}</div>`}</div>`;
    };
    paint();
    const t = () => $("textarea", d);
    if (wide()) { t().focus(); t().setSelectionRange(text.length, text.length) }
    const read = async () => {
      text = t().value.trim();
      if (!text || reading) return;
      Object.assign(S, {busy: ""});
      reading = true; error = ""; plan = null; manual = false;
      paint();
      try {
        const r = await fetch("/api/studio", {method: "POST", headers: {"Content-Type": "application/json", "X-Tableau": "1"}, body: JSON.stringify({do: "plan", text, project: S.p})}), x = await r.json();
        if (!r.ok) throw new Error(x.error || "It could not be read");
        plan = x.plan;
      } catch (e) { error = e.message; manual = true }
      reading = false;
      if (d.isConnected) paint();
    };
    d.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && e.target.matches(".askb")) { e.preventDefault(); read() } });
    d.addEventListener("input", e => { if (e.target.matches(".askb")) text = e.target.value; if (e.target.matches("[data-ins]")) plan.instructions = e.target.value });
    d.addEventListener("dragover", e => e.preventDefault());
    d.addEventListener("drop", e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) { d.close(); upload(f) } });
    d.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.eg) { text = b.dataset.eg; t().value = text; return read() }
      if ("read" in b.dataset) return read();
      if ("file" in b.dataset) { const i = document.createElement("input"); i.type = "file"; i.accept = "video/mp4,video/quicktime"; i.onchange = () => { if (i.files[0]) { d.close(); upload(i.files[0]) } }; return i.click() }
      if (b.dataset.pick) { const r = await act({do: "order", series: b.dataset.pick, text}); if (r) { d.close(); go("series", b.dataset.pick, null) } return }
      if (b.dataset.do != null) { const r = await act({do: "create", plan, now: b.dataset.do === "now"}); if (r) { d.close(); go("series", r.series, null) } }
    });
  }
  function upload(file) {
    let to = S.p && project(S.p)?.folder ? S.p : D.projects.find(p => p.folder)?.id, sending = false, name = file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ");
    const d = dialog("", "new"), paint = (said = "") => { d.innerHTML = `<div class="dl">${dialogHead("Add this video")}<label><span class="lab" style="display:block">Title</span><input class="inp" data-title value="${esc(name)}"></label><div><div class="lab">Project</div><div class="chips">${D.projects.filter(p => p.folder).map(p => `<button class="chip ${to === p.id ? "on" : ""}" aria-pressed="${to === p.id}" data-to="${esc(p.id)}">${home(p.id)}</button>`).join("")}</div></div><label><span class="lab" style="display:block">Caption</span><textarea class="inp" rows="4" data-cap></textarea></label><p class="small mut" role="status">${esc(said || `${(file.size / 1e6).toFixed(1)} MB`)}</p><div class="foot"><button class="btn ghost" data-x>Cancel</button><button class="btn pri" data-ok ${sending ? "disabled" : ""}>${sending ? "Sending" : "Keep it in Ready"}</button></div></div>` };
    paint();
    d.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (b?.dataset.to) { name = $("[data-title]", d).value; const c = $("[data-cap]", d).value; to = b.dataset.to; paint(); $("[data-cap]", d).value = c }
      if (!b || !("ok" in b.dataset)) return;
      name = $("[data-title]", d).value.trim() || "Video";
      const caption = $("[data-cap]", d).value.trim();
      b.disabled = true;
      b.innerHTML = `<span class="spin"></span>Sending`;
      try {
        const r = await fetch(`/api/upload?${new URLSearchParams({project: to, title: name, caption})}`, {method: "POST", headers: {"X-Tableau": "1", "Content-Type": "video/mp4"}, body: file}), x = await r.json();
        if (!r.ok) throw new Error(x.error || x.erreur || `The server answered ${r.status}`);
        d.close();
        await load("after");
        Object.assign(S, {mode: "library", stage: "ready", kind: "", find: "", of: ""});
        go("pieces", "", to);
        const c = piece(`${to}:${x.content}`);
        if (c) pieceSheet(c);
      } catch (err) { b.disabled = false; b.textContent = "Try again"; toast(err.message, true) }
    });
  }
  function find() {
    const d = dialog(`<div class="dl" style="gap:10px"><label class="search" style="width:100%;min-height:44px">${icon("search", 16)}<input placeholder="Project, series, piece, account or tool" aria-label="Find anything"></label><div class="pal"></div></div>`, "new"), i = $("input", d), o = $(".pal", d);
    const paint = () => {
      const q = i.value.toLowerCase(), has = x => String(x).toLowerCase().includes(q), line = (attr, ic, l, k) => `<button class="nav" ${attr}>${ic}<span class="t">${esc(l)}</span><span class="n">${k}</span></button>`;
      o.innerHTML = [...D.projects.filter(p => has(p.name)).slice(0, q ? 8 : 12).map(p => line(`data-p="${esc(p.id)}"`, dot(p.id), p.name, "Project")), ...D.series.filter(s => has(`${s.name} ${project(s.project)?.name}`)).slice(0, 8).map(s => line(`data-one="${esc(s.id)}"`, icon("series", 16), `${s.name}, ${project(s.project)?.name}`, "Series")),
        ...(q ? D.pieces.filter(c => has(`${c.title} ${c.id}`)).slice(0, 10).map(c => line(`data-c="${esc(c.key)}"`, icon("pieces", 16), c.title, "Piece")) : []), ...(q ? D.accounts.filter(a => a.via === "board" && has(a.name)).slice(0, 6).map(a => line(`data-tool="account/${esc(encodeURIComponent(a.id))}"`, platform(a.platform, 16), a.name, "Account")) : []), ...TOOLS.filter(t => q && has(t[1] + t[2])).map(t => line(`data-tool="${t[0]}"`, icon(t[3], 16), t[1], "Tool"))].join("") || `<p class="mut" style="padding:14px 10px">Nothing by that name.</p>`;
    };
    paint();
    i.oninput = paint;
    i.focus();
    d.addEventListener("keydown", e => { const l = $$("button", o), at = l.indexOf(document.activeElement); if (e.key === "Enter" && e.target === i) l[0]?.click(); if (e.key === "ArrowDown") { e.preventDefault(); (l[at + 1] || l[0])?.focus() } if (e.key === "ArrowUp") { e.preventDefault(); (at > 0 ? l[at - 1] : i).focus() } });
    o.addEventListener("click", e => { const b = e.target.closest("[data-p]"); if (b) { d.close(); handle(b) } });
  }
  function scopeMenu(b) {
    const m = document.createElement("div"), r = b.getBoundingClientRect();
    m.className = "menu";
    m.popover = "auto";
    m.style.cssText = `left:${r.left}px;top:${r.bottom + 6}px;max-height:70dvh;overflow:auto`;
    m.innerHTML = `<button class="nav" data-p="">${icon("all", 16)}All projects</button>${D.projects.map(p => `<button class="nav" data-p="${esc(p.id)}">${dot(p.id)}${esc(p.name)}</button>`).join("")}${S.p ? `<button class="nav" data-go="setup">${icon("gear", 16)}Project setup</button>` : ""}<button class="nav" data-go="add">${icon("plus", 16)}Add a project</button>${IN_HUB ? "" : `<button class="nav" data-a="theme">${icon("sun", 16)}Light or dark</button>`}`;
    document.body.append(m);
    m.showPopover();
    m.addEventListener("toggle", e => e.newState === "closed" && m.remove());
    m.onclick = e => { const x = e.target.closest("button"); if (x) { m.hidePopover(); handle(x) } };
  }

  // ---- clicks and keys --------------------------------------------------------------------------------------------
  const DO = {
    ask: b => ask(b.dataset.pre), find, scope: scopeMenu, reload: () => location.reload(), back: () => { S.open = false; draw() }, leave: () => { const a = readAddress(S.from || "#/connections/tools"); go(a.view, a.id, a.p) },
    theme: () => { const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; theme(dark ? "light" : "dark", true) },
    yes: () => yes(current()), later: () => current() && act({do: "later", key: current().id}, "Hidden for a week"), no: () => changes(current()), teach: () => changes(current()),
    resend: () => { const q = current(); return q && act({do: "not_there", project: q.project, content: q.content, account: q.account}) },
    pause: () => act({do: "pause", series: S.id, paused: !oneSeries(S.id).paused}), run: () => act({do: "run", series: S.id}), order: () => orderDialog(oneSeries(S.id)), rule: () => textDialog("A rule for every next piece", "Modern phones only", "Keep it", text => act({do: "rule", series: S.id, text})),
    read: async () => { S.typed = $("#site").value.trim(); if (!S.typed) return $("#site").focus(); const r = await act({do: "read_site", text: S.typed}, false); if (r) { S.site = r.site; draw() } },
    create: async () => { const r = await act({do: "add_project", name: $("#p-name").value, about: $("#p-about").value, voice: $("#p-voice").value, color: S.site.color, url: S.site.url}); if (r) { S.site = null; S.typed = ""; go("setup", "", r.project) } }};
  const current = () => queue().find(q => q.id === S.q);
  function handle(b) {
    const s = b.dataset, q = S.view === "today" && current();
    if (s.a) return DO[s.a](b);
    if (s.p != null) { S.open = false; return go(["add", "connections", "tool"].includes(S.view) ? "today" : S.view === "setup" && !s.p ? "today" : S.view, "", s.p || null) }
    if (s.one) return go("series", s.one);
    if (s.go) { if (s.go !== "pieces") S.of = ""; S.open = false; return go(s.go) }
    if (s.tool) return openTool(s.tool);
    if (s.q) { S.q = s.q; S.open = true; keep(); if (!wide()) $("main").scrollTop = 0; else $(".view").scrollTop = 0; return }
    if (s.tick) { S.out.has(s.tick) ? S.out.delete(s.tick) : S.out.add(s.tick); return keep() }
    if (s.read) return readPost(q, s.read);
    if (s.day != null) { S.day[q.id] = s.day; return keep() }
    if (s.send || s.drop || s.stop) { const r = q.replies[+(s.send || s.drop || s.stop)]; return reply(r, s.send ? "approve" : s.stop ? "stop" : r.like ? "like_only" : "reject") }
    if (s.like) { const r = q.replies[+s.like]; return act({do: "reply", task: r.task, run: r.run, draft: r.draft, action: r.like ? "unlike" : "like"}, false).then(ok => { if (ok) { r.like = !r.like; keep() } }) }
    if (s.c) return piece(s.c) && pieceSheet(piece(s.c));
    if (s.more) { S.more.add(s.more); return keep() }
    if (s.level) return s.level !== oneSeries(S.id).trust && act({do: "trust", series: S.id, level: s.level});
    if (s.step) return stepDialog(oneSeries(S.id), s.step);
    if (s.format) return formatDialog(oneSeries(S.id), oneSeries(S.id).formats.find(f => f.id === s.format));
    if (s.unrule) return act({do: "rule", series: S.id, text: oneSeries(S.id).rules[+s.unrule].text, remove: true});
    if (s.pieces) { Object.assign(S, {mode: "library", of: s.pieces, kind: "", find: "", stage: ["ready", "planned", "published", "progress", "aside"].find(k => D.pieces.some(c => c.series === s.pieces && c.stage === k)) || "ready"}); return go("pieces", "", null) }
    if (s.mode) { S.mode = s.mode; saved.set("pieces", s.mode); return draw() }
    if (s.week) { S.week = s.week === "0" ? 0 : S.week + +s.week; return keep() }
    if (s.stage) { S.stage = s.stage; S.more.delete("lib"); return keep() }
    if (s.kind != null) { S.kind = s.kind; return keep() }
    if (s.of != null) { S.of = ""; return keep() }
    if (s.tab) return go("connections", s.tab, null);
    if (s.maker) return ask("", `A series with ${s.maker.toLowerCase()} for `);
    if (s.idea) { const word = S.find.toLowerCase(), i = D.ideas.filter(x => mine(x) && x.open && (!word || `${x.title} ${x.why}`.toLowerCase().includes(word)))[+s.idea], to = D.series.find(x => x.project === i.project && x.kind !== "post"); return act({do: "order", series: to.id, text: `${i.title}. ${i.why}`.slice(0, 590)}, `Next in line for ${to.name}`) }
    if (s.edit) { const p = project(S.id || S.p), v = p[s.edit]; return textDialog(EDITS[s.edit][0], EDITS[s.edit][1], "Save", text => act({do: "edit_project", project: p.id, [s.edit]: s.edit === "sources" ? text.split("\n") : text}), Array.isArray(v) ? v.join("\n") : v) }
    if (s.list) { const l = onDay(D.pieces.filter(mine), s.list); return dialog(`<div class="dl">${dialogHead(`${day(s.list)}, ${plural(l.length, "piece")}`)}<div class="rows">${l.map(x => `<button class="acc" style="width:100%" data-c="${esc(x.c.key)}"><span class="num mut" style="width:48px">${esc(x.time)}</span>${dot(x.c.project)}<span class="list-t">${esc(x.c.title)}</span>${platforms(x.platforms)}</button>`).join("")}</div></div>`, "side") }
  }
  $("#app").addEventListener("click", e => { const b = e.target.closest("button"); if (b && !b.disabled) handle(b) });
  $("#app").addEventListener("input", e => {
    if (e.target.id === "find") { S.find = e.target.value; keep() }
    if (e.target.dataset.text) S.text[e.target.dataset.text] = e.target.value;
    if (e.target.dataset.limit) $(".room .num", e.target.closest(".reply")).outerHTML = room(e.target.value, +e.target.dataset.limit);
  });
  $("#app").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "site") DO.read() });
  document.addEventListener("keydown", e => {
    if (!D) return;
    if ((e.ctrlKey || e.metaKey) && e.key === "k" && !$("dialog[open]")) { e.preventDefault(); return find() }
    if (e.target.matches("input,textarea") || $("dialog[open]") || e.ctrlKey || e.metaKey || e.altKey || S.view !== "today" || !(wide() || S.open)) return;
    if (e.key === "a") yes(current());
    if (e.key === "s") DO.later();
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { const l = queue(), i = l.findIndex(q => q.id === S.q) + (e.key === "ArrowDown" ? 1 : -1); if (l[i]) { S.q = l[i].id; keep(); e.preventDefault() } }
  });
  let drag;
  document.addEventListener("dragstart", e => { drag = e.target.closest?.("[data-c]")?.dataset.c });
  document.addEventListener("dragover", e => { const d = e.target.closest?.(".day"); $$(".over").forEach(x => x !== d && x.classList.remove("over")); if (d && drag && d.dataset.d >= D.today) { e.preventDefault(); d.classList.add("over") } });
  document.addEventListener("drop", e => { const d = e.target.closest?.(".day"), c = drag && piece(drag); drag = null; if (d && c) { e.preventDefault(); act({do: "move", ref: c.ref, date: d.dataset.d}) } });
  document.addEventListener("dragend", () => { drag = null; $$(".over").forEach(x => x.classList.remove("over")) });

  // ---- theme, hub, start ------------------------------------------------------------------------------------------
  let themed = null;
  function theme(t, save) {
    const v = ["light", "dark"].includes(t) ? t : null;
    if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
    if (save) saved.set("theme", v);
    themed = v;
    $(".tool-frame")?.contentWindow.postMessage({hub: "theme", theme: v}, location.origin);
  }
  addEventListener("message", e => { if (e.origin === location.origin && e.data?.hub === "ready") theme(themed) });   // the page inside is ready
  theme(saved.get("theme"));
  if (IN_HUB) {
    document.documentElement.classList.add("in-hub");
    addEventListener("message", e => { if (e.origin === BOARD.frameOrigin && e.data?.hub === "theme") theme(e.data.theme) });
    parent.postMessage({hub: "ready"}, BOARD.frameOrigin || location.origin);
  }
  navigator.serviceWorker?.register("/sw.js").catch(() => {});
  load();
})();
