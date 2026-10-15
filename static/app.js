// Frontend-logikk. Ingen rammeverk: bare DOM-funksjoner og fetch() mot API-et.

const $ = (sel) => document.querySelector(sel);

// ---------- Hjelpefunksjoner ----------

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/api/login") showLogin();
  if (!res.ok) throw new Error(data.detail || `Feil ${res.status}`);
  return data;
}

// Escaper tekst før den settes inn som HTML, så ingenting kan injiseres.
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// Minimal markdown for AI-svar: avsnitt, punktlister og **fet** skrift.
function markdown(text) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const isBullet = (l) => /^\s*[-*•] /.test(l);
  const li = (l) => `<li>${inline(l.replace(/^\s*[-*•] /, ""))}</li>`;
  return text.split(/\n{2,}/).map((block) => {
    const lines = block.split("\n");
    const head = lines.filter((l) => !isBullet(l));
    const bullets = lines.filter(isBullet);
    let out = head.length ? `<p>${head.map(inline).join("<br>")}</p>` : "";
    if (bullets.length) out += `<ul>${bullets.map(li).join("")}</ul>`;
    return out;
  }).join("");
}

// Ekstravekt på kroppsvekt (fingerbrett, pull-ups …) vises med +, totalvekt (benkpress) uten.
// Samme regel som is_added_weight() i progression.py.
const ADDED_WEIGHT = /hang|heng|pull|chin|dip|muscle|lock|campus|lever/i;

function isAddedWeight(name, type) {
  return type === "fingerbrett" || ADDED_WEIGHT.test(name);
}

function kg(w, added = true) {
  return w == null ? "" : `${added && w > 0 ? "+" : ""}${w} kg`;
}

// Vekt som tekst: "+15 kg" (ekstravekt), "62 kg" (totalvekt), "30 kg trukket" (Lattice o.l.)
function weightText(w, name, type, mode) {
  if (mode === "trukket") return `${w} kg trukket`;
  return kg(w, mode ? mode === "ekstra" : isAddedWeight(name, type));
}

function formatDate(iso) {
  return new Date(iso + "T12:00").toLocaleDateString("no-NO", {
    weekday: "short", day: "numeric", month: "short",
  });
}

function monthYear(iso) {
  return new Date(iso + "T12:00").toLocaleDateString("no-NO", { month: "short", year: "numeric" });
}

const CHECK_SVG = `<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;

// Settene i én øvelse som tekst: "6×10s · +12 kg"
function setsText(e, type = e.type, withNotes = true) {
  const parts = [];
  if (e.sets && e.reps) parts.push(`${e.sets}×${e.reps}`);
  else if (e.sets && e.duration_s) parts.push(`${e.sets}×${e.duration_s}s`);
  else if (e.sets) parts.push(`${e.sets} sett`);
  else if (e.reps) parts.push(`${e.reps} reps`);
  else if (e.duration_s) parts.push(`${e.duration_s}s`);
  if (e.sets && e.reps && e.duration_s) parts.push(`${e.duration_s}s`);
  if (e.weight_kg != null) parts.push(weightText(e.weight_kg, e.name, type, e.weight_mode));
  if (e.edge_mm && !e.name.includes(`${e.edge_mm}`)) parts.push(`${e.edge_mm} mm`);
  if (e.grip && !e.name.toLowerCase().includes(e.grip.toLowerCase())) parts.push(e.grip);
  if (e.distance_km != null) parts.push(`${e.distance_km} km`);
  if (e.grade && !e.name.includes(e.grade)) parts.push(e.grade);
  if (withNotes && e.notes) parts.push(e.notes);
  return parts.join(" · ");
}

// Grove fakta om økta: klatring (tau · prosjekt · hardeste 7b) eller kondisjon (rolig · 8 km · 300 hm)
function sessionFacts(s) {
  return [s.discipline, s.climb_focus, s.intensity, s.outdoor ? "ute" : null,
    s.distance_km ? `${s.distance_km} km` : null, s.elevation_m ? `${s.elevation_m} hm` : null,
    s.max_grade ? `hardeste ${s.max_grade}` : null].filter(Boolean);
}

// Kompakt kort for én økt. Øvelsesnavn kan trykkes på for å se progresjon.
function sessionCard(s, action = "", editable = false) {
  const meta = [formatDate(s.date)];
  if (s.duration_min) meta.push(`${s.duration_min} min`);
  if (s.rpe) meta.push(`RPE ${s.rpe}`);
  const climb = sessionFacts(s);
  // Samme øvelse flere ganger (f.eks. 60 kg og så 62 kg) blir én linje
  const groups = [];
  for (const e of s.exercises) {
    let g = groups.find((x) => x.name === e.name);
    if (!g) groups.push(g = { name: e.name, sets: [], notes: [] });
    g.sets.push(setsText(e, s.type, false));
    if (e.notes) g.notes.push(e.notes);
  }
  const exercises = groups.map((g) => `<li>
      <button class="ex-name" data-exercise="${esc(g.name)}">${esc(g.name)}</button>
      <span class="ex-sets">${esc(g.sets.filter(Boolean).join(", "))}</span>
      ${g.notes.length ? `<div class="ex-note">${esc(g.notes.join("; "))}</div>` : ""}</li>`).join("");
  // Tittelen droppes når den bare gjentar navnet på eneste øvelse ("Benkpress" / "Benkpress")
  const showTitle = !(groups.length === 1 && groups[0].name.toLowerCase() === s.title.toLowerCase());
  return `<div class="card session" ${editable ? `data-edit-session="${s.id}"` : ""}>
      <div class="session-head"><span class="tag">${esc(s.type)}</span>
        <span class="meta">${esc(meta.join(" · "))}</span>${action}</div>
      ${showTitle ? `<div class="session-title">${esc(s.title)}</div>` : ""}
      ${climb.length ? `<div class="climb-line">${esc(climb.join(" · "))}</div>` : ""}
      ${exercises ? `<ul class="ex-list">${exercises}</ul>` : ""}
      ${s.notes ? `<p class="meta session-notes">${esc(s.notes)}</p>` : ""}
    </div>`;
}

// ---------- Navigasjon mellom faner ----------

const titles = { chat: "Trener", plan: "Plan", progress: "Progresjon", log: "Logg" };

function showView(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.querySelectorAll("nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === name));
  $(`#view-${name}`).classList.add("active");
  $("#view-title").textContent = titles[name];
  document.body.classList.toggle("chat-open", name === "chat");
  window.scrollTo({ top: 0 });
  if (name === "chat") scrollToBottom();
  if (name === "plan") loadPlan();
  if (name === "progress") loadProgressList();
  if (name === "log") loadLog();
}

document.querySelectorAll("nav button").forEach((b) =>
  b.addEventListener("click", () => showView(b.dataset.view)));

// ---------- Chat ----------

const chatLog = $("#chat-log");
const input = $("#chat-input");
let currentConvId = null; // samtalen som vises nå
let sending = false;

function scrollToBottom() {
  if ($("#view-chat").classList.contains("active")) window.scrollTo({ top: document.body.scrollHeight });
}

// Lager HTML for ett element i chatten (melding, lagret økt, notis, ukeliste).
function renderItem(item) {
  switch (item.kind) {
    case "user":
      return `<div class="bubble user">${esc(item.text)}</div>`;
    case "assistant":
      return `<div class="bubble assistant">${markdown(item.text)}</div>`;
    case "session_saved":
      return sessionCard(item.session,
        `<button class="link-btn" data-undo="${item.session.id}">Angre</button>`);
    case "note":
      return `<div class="chat-note">${esc(item.text)}</div>`;
    case "plan":
      return `<div class="card">
        <div class="session-head"><span class="tag">ukeliste</span>
          <span class="meta">Uke ${isoWeek(new Date(item.week_start + "T12:00"))}</span>
          <button class="link-btn" data-goto-plan="${esc(item.week_start)}">Se plan</button></div>
        <ul class="ex-list">${item.items.map((i) =>
          `<li>${i.done ? "✓ " : "○ "}${esc(i.title)}</li>`).join("")}</ul></div>`;
    default:
      return "";
  }
}

function appendItems(items) {
  chatLog.querySelector(".empty-chat")?.remove();
  chatLog.insertAdjacentHTML("beforeend", items.map(renderItem).join(""));
  scrollToBottom();
}

// "Skriver …"-prikkene ligger alltid nederst mens treneren jobber.
function showDots() {
  hideDots();
  chatLog.insertAdjacentHTML("beforeend",
    `<div class="typing-dots" id="dots"><span></span><span></span><span></span></div>`);
  scrollToBottom();
}
function hideDots() { $("#dots")?.remove(); }

async function loadChat() {
  const { conversation_id, items } = await api("/api/chat");
  currentConvId = conversation_id;
  chatLog.innerHTML = items.length ? "" :
    `<p class="empty-chat">Fortell hva du har trent,<br>eller spør om råd.</p>`;
  appendItems(items);
}

chatLog.addEventListener("click", async (e) => {
  const planBtn = e.target.closest("[data-goto-plan]");
  if (planBtn) {
    currentMonday = mondayOf(new Date(planBtn.dataset.gotoPlan + "T12:00"));
    showView("plan");
    return;
  }
  // "Angre" på en lagret økt: sletter den. (AI-en får ikke vite det automatisk.)
  const btn = e.target.closest("[data-undo]");
  if (!btn) return;
  try {
    await api(`/api/sessions/${btn.dataset.undo}`, { method: "DELETE" });
    btn.closest(".session").classList.add("undone");
    btn.replaceWith(Object.assign(document.createElement("span"), { className: "meta", textContent: "Angret" }));
  } catch (err) {
    alert(err.message);
  }
});

// Sender meldingen og leser svaret som en strøm (Server-Sent Events):
// serveren sender "data: {...}"-linjer etter hvert som Claude skriver.
async function sendMessage() {
  const text = input.value.trim();
  if (!text || sending) return;
  sending = true;
  input.value = "";
  autosize();
  appendItems([{ kind: "user", text }]);
  showDots();

  let bubble = null; // boblen som fylles med tekst akkurat nå
  let streamed = "";
  const handle = (ev) => {
    if (ev.type === "start") {
      if (currentConvId !== null && ev.conversation_id !== currentConvId) {
        // Serveren startet en ny samtale (f.eks. etter en oppdatering av appen).
        chatLog.innerHTML = `<div class="chat-note">Ny samtale startet</div>`;
        appendItems([{ kind: "user", text }]);
        showDots();
      }
      currentConvId = ev.conversation_id;
    } else if (ev.type === "delta") {
      if (!bubble) {
        hideDots();
        chatLog.insertAdjacentHTML("beforeend", `<div class="bubble assistant"></div>`);
        bubble = chatLog.lastElementChild;
      }
      streamed += ev.text;
      bubble.innerHTML = markdown(streamed);
      scrollToBottom();
    } else if (ev.type === "assistant_done") {
      // Endelig tekst for dette svaret (kan avvike litt fra det som ble strømmet)
      if (bubble && ev.text) bubble.innerHTML = markdown(ev.text);
      else if (!bubble && ev.text) { hideDots(); appendItems([{ kind: "assistant", text: ev.text }]); }
      bubble = null;
      streamed = "";
      showDots(); // det kan komme mer (verktøy, nytt svar)
    } else if (ev.type === "item") {
      hideDots();
      appendItems([ev.item]);
      showDots();
    } else if (ev.type === "error") {
      throw new Error(ev.message);
    }
  };

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    if (res.status === 401) { showLogin(); throw new Error("Ikke innlogget"); }
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Feil ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let i;
      while ((i = buffer.indexOf("\n\n")) >= 0) {
        const line = buffer.slice(0, i);
        buffer = buffer.slice(i + 2);
        if (line.startsWith("data: ")) handle(JSON.parse(line.slice(6)));
      }
    }
  } catch (err) {
    chatLog.insertAdjacentHTML("beforeend", `<p class="error">${esc(err.message)}</p>`);
    if (!input.value) { input.value = text; autosize(); } // så du slipper å skrive på nytt
  } finally {
    hideDots();
    sending = false;
  }
}

$("#chat-form").addEventListener("submit", (e) => { e.preventDefault(); sendMessage(); });

// Enter sender på PC; Shift+Enter gir ny linje. På mobil bruker du send-knappen.
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !("ontouchstart" in window)) {
    e.preventDefault();
    sendMessage();
  }
});

// Tekstfeltet vokser med innholdet.
function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 140) + "px";
}
input.addEventListener("input", autosize);

// Tastaturet på iPhone: skjul menyen mens du skriver, og legg skrivefeltet rett over
// tastaturet. visualViewport er den synlige delen av skjermen (uten tastaturet).
input.addEventListener("focus", () => { document.body.classList.add("typing"); setTimeout(scrollToBottom, 300); });
input.addEventListener("blur", () => document.body.classList.remove("typing"));
if (window.visualViewport) {
  const updateKeyboard = () => {
    const kb = Math.max(0, window.innerHeight - visualViewport.height - visualViewport.offsetTop);
    document.documentElement.style.setProperty("--kb", `${kb}px`);
  };
  visualViewport.addEventListener("resize", updateKeyboard);
  visualViewport.addEventListener("scroll", updateKeyboard);
}

// Kommer du tilbake til appen (f.eks. etter å ha låst skjermen mens treneren svarte),
// hentes samtalen på nytt så du ser det som ble ferdig i mellomtiden.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !sending && $("#view-chat").classList.contains("active")) {
    loadChat().catch(() => {});
  }
});

// ---------- Plan ----------

// Datoer i lokal tid som "YYYY-MM-DD" (toISOString() ville gitt UTC og kunnet bomme på dagen).
function isoDate(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function mondayOf(d) {
  const m = new Date(d);
  m.setHours(12, 0, 0, 0);
  m.setDate(m.getDate() - ((m.getDay() + 6) % 7)); // getDay(): søndag = 0
  return m;
}

function addDays(d, n) {
  const r = new Date(d);
  r.setDate(r.getDate() + n);
  return r;
}

// ISO-ukenummer (uke 1 er uka med årets første torsdag).
function isoWeek(d) {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
  return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 86400000 + 1) / 7);
}

let currentMonday = mondayOf(new Date());

$("#prev-week").addEventListener("click", () => { currentMonday = addDays(currentMonday, -7); loadWeek(); });
$("#next-week").addEventListener("click", () => { currentMonday = addDays(currentMonday, 7); loadWeek(); });

async function loadPlan() {
  const goals = (await api("/api/goals")).filter((g) => g.status === "aktiv");
  $("#goal-list").innerHTML = goals.length
    ? `<div class="card">${goals.map((g) => `
        <div class="goal"><span>${esc(g.title)}</span>
        <span class="meta">${g.target_date ? esc(monthYear(g.target_date)) : ""}</span></div>`).join("")}</div>`
    : `<p class="hint">Ingen mål ennå. Fortell treneren hva du trener mot.</p>`;
  loadWeek();
  loadFavorites();
}

// Fremdriftsring: en sirkel der streken fylles opp (stroke-dashoffset styrer hvor mye).
function ring(done, total) {
  const r = 27, c = 2 * Math.PI * r;
  const offset = total ? c * (1 - done / total) : c;
  return `<div class="ring-wrap"><svg class="ring" viewBox="0 0 64 64">
      <circle class="ring-bg" cx="32" cy="32" r="${r}"/>
      <circle class="ring-fg" cx="32" cy="32" r="${r}" stroke-dasharray="${c}" stroke-dashoffset="${offset}"/>
    </svg><div class="ring-label">${done}/${total}</div></div>`;
}

async function loadWeek(justToggled = null) {
  const week = await api(`/api/week?start=${isoDate(currentMonday)}`);
  const isThisWeek = isoDate(currentMonday) === isoDate(mondayOf(new Date()));
  $("#week-label").textContent = isThisWeek ? "Denne uka" : `Uke ${isoWeek(currentMonday)}`;

  const done = week.plan.filter((p) => p.done).length;
  const total = week.plan.length;
  let html = "";
  if (total) {
    const left = total - done;
    html += `<div class="card week-summary">${ring(done, total)}<div>
      <strong>${left ? `${left} økt${left > 1 ? "er" : ""} igjen` : "Alt gjort! 🎉"}</strong>
      <div class="meta">Velg selv rekkefølgen. Øktene krysses av når du logger dem.</div></div></div>`;
    html += `<div class="card">${week.plan.map((p) => {
      const when = p.session_date ? formatDate(p.session_date) : "krysset av";
      const sub = p.done ? when : p.details || "";
      return `<div class="plan-item ${p.done ? "done" : ""} ${p.id === justToggled ? "just-done" : ""}">
        <button class="check" data-toggle="${p.id}" data-done="${p.done ? 1 : 0}"
          aria-label="${p.done ? "Fjern avkrysning" : "Kryss av"}">${CHECK_SVG}</button>
        <div><div class="title">${esc(p.title)}</div>
          ${sub ? `<div class="details">${esc(sub)}</div>` : ""}</div></div>`;
    }).join("")}</div>`;
  } else {
    html += `<p class="hint">Ingen ukeliste. Be treneren om en, f.eks. «lag ukeliste for denne uka».</p>`;
  }
  if (week.unplanned.length) {
    html += `<h3 class="sub">Utenom lista</h3><div class="card">${week.unplanned.map((s) => `
      <div class="plan-item extra"><span class="check">+</span>
      <div><div class="title">${esc(s.title)}</div><div class="details">${esc(formatDate(s.date))}</div></div></div>`).join("")}</div>`;
  }
  $("#week-list").innerHTML = html;
  $("#week-list").querySelectorAll("[data-toggle]").forEach((b) =>
    b.addEventListener("click", async () => {
      const id = Number(b.dataset.toggle);
      const nowDone = b.dataset.done !== "1";
      await api(`/api/plan/${id}`, { method: "PATCH", body: JSON.stringify({ done: nowDone }) });
      loadWeek(nowDone ? id : null);
    }));
}

// ---------- Ark (glir opp fra bunnen) ----------

function openSheet(title, html) {
  $("#sheet-title").textContent = title;
  $("#sheet-body").innerHTML = html;
  $("#sheet").hidden = false;
  $(".sheet-panel").scrollTop = 0;
}

function closeSheet() { $("#sheet").hidden = true; }

// ---------- Progresjon ----------

// Liten graf uten akser (sparkline) for oversikten
function sparkline(points) {
  if (points.length < 2) return `<svg class="spark" viewBox="0 0 72 28"></svg>`;
  const ys = points.map((p) => p.weight_kg);
  let min = Math.min(...ys), max = Math.max(...ys);
  if (min === max) { min -= 1; max += 1; }
  const t = (p) => new Date(p.date + "T12:00").getTime();
  const t0 = t(points[0]), t1 = t(points.at(-1));
  const pts = points.map((p) => `${2 + ((t(p) - t0) / (t1 - t0)) * 68},${3 + (1 - (p.weight_kg - min) / (max - min)) * 22}`);
  return `<svg class="spark" viewBox="0 0 72 28"><polyline points="${pts.join(" ")}"/></svg>`;
}

async function loadProgressList() {
  const list = $("#progress-list");
  const [rows, climb, endu] = await Promise.all(
    [api("/api/progress/overview"), api("/api/climbing"), api("/api/endurance")]);
  climbData = climb;
  enduranceData = endu;
  const climbHtml = climbingCard(climb) + enduranceCards(endu);
  if (!rows.length) {
    list.innerHTML = climbHtml + `<p class="hint">Ingen øvelser ennå. Logg en økt i chatten, så dukker progresjonen opp her.</p>`;
    return;
  }
  list.innerHTML = climbHtml + `<h2 class="section-title">Øvelser</h2><div class="card">${rows.map((r) => {
    let latest, delta = "";
    if (r.last) {
      const l = r.last;
      const reps = l.duration_s ? `${l.sets ? `${l.sets}×` : ""}${l.duration_s}s` : l.reps ? `× ${l.reps}` : "";
      latest = `${weightText(l.weight_kg, r.name, r.type, r.weight_mode)} ${reps} · ${formatDate(r.last_date)}`;
      if (r.change_4w != null) {
        const c = r.change_4w;
        delta = c > 0 ? `<span class="delta up">▲ ${c} kg</span>`
          : c < 0 ? `<span class="delta down">▼ ${Math.abs(c)} kg</span>`
          : `<span class="delta flat">± 0</span>`;
      } else {
        delta = `<span class="delta flat"></span>`;
      }
    } else {
      latest = `${r.sessions} økt${r.sessions > 1 ? "er" : ""} · sist ${formatDate(r.last_date)}`;
    }
    return `<button class="progress-row" data-exercise="${esc(r.name)}">
      <div class="info"><div class="name">${esc(r.name)}</div><div class="latest">${esc(latest)}</div></div>
      ${r.points.length ? sparkline(r.points) : ""}${delta}</button>`;
  }).join("")}</div>
  <p class="hint">Pilen viser endring i tyngste sett de siste 4 ukene. Trykk på en øvelse for detaljer.</p>`;
}

// ---------- Klatring ----------

let climbData = null;
const FOCUS_LABELS = { prosjekt: "Prosjekt", volum: "Volum", utholdenhet: "Utholdenhet", annet: "Annet" };
const BOULDER_COLORS = ["hvit", "grønn", "blå", "gul", "rød", "svart"];
const hours = (m) => `${(m / 60).toFixed(1).replace(/\.0$/, "").replace(".", ",")} t`;

function climbingCard(c) {
  const s = c.summary;
  if (!s.sessions && !c.hardest.tau.length && !c.hardest.buldring.length) {
    return `<div class="card"><span class="tag">klatring</span>
      <p class="hint" style="margin:8px 0 0">Logg en klatreøkt i chatten, f.eks. «buldret 2 t, mest volum, hardeste rød».</p></div>`;
  }
  const total = Object.values(s.minutes).reduce((a, b) => a + b, 0);
  const hardest = Object.entries(s.hardest).map(([k, v]) => `${k} ${v}`).join(" · ") || "–";
  return `<button class="card climb-card" id="climb-card">
      <div class="session-head"><span class="tag">klatring</span><span class="meta">siste 4 uker</span></div>
      <div class="climb-total">${s.sessions} økt${s.sessions === 1 ? "" : "er"} · ca. ${hours(total)}</div>
      <div class="meta">Hardeste: ${esc(hardest)}</div>
      ${weekBars(c.weeks)}
      <div class="legend">${["prosjekt", "volum", "utholdenhet", "annet"].map((f) =>
        `<span><i class="sw f-${f}"></i>${FOCUS_LABELS[f]}</span>`).join("")}</div>
    </button>`;
}

// Stablede søyler: klatretid per uke, fordelt på fokus
function weekBars(weeks) {
  const W = 320, H = 96, pad = { b: 16, t: 4 };
  const totals = weeks.map((w) => Object.values(w.minutes).reduce((a, b) => a + b, 0));
  const max = Math.max(60, ...totals);
  const slot = W / weeks.length, bw = slot * 0.62;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img" aria-label="Klatretid per uke">
    ${weeks.map((w, i) => {
      let y = H - pad.b;
      const x = i * slot + (slot - bw) / 2;
      const segs = ["prosjekt", "volum", "utholdenhet", "annet"].map((f) => {
        const h = (w.minutes[f] / max) * (H - pad.b - pad.t);
        y -= h;
        return h > 0 ? `<rect class="f-${f}" x="${x}" y="${y}" width="${bw}" height="${h}" rx="2"/>` : "";
      }).join("");
      const label = isoWeek(new Date(w.week_start + "T12:00"));
      return segs + `<text x="${x + bw / 2}" y="${H - 3}" text-anchor="middle">${label}</text>`;
    }).join("")}
  </svg>`;
}

function openClimbing() {
  const c = climbData;
  if (!c) return;
  let html = `<div class="card"><div class="meta">Klatretid per uke (uke-nr.)</div>${weekBars(c.weeks)}
    <div class="legend">${["prosjekt", "volum", "utholdenhet", "annet"].map((f) =>
      `<span><i class="sw f-${f}"></i>${FOCUS_LABELS[f]}</span>`).join("")}</div>
    <p class="meta">Økter uten oppgitt tid regnes som 1,5 t.</p></div>`;
  for (const [disc, label] of [["tau", "Tau – hardeste toppet"], ["buldring", "Buldring – hardeste toppet"]]) {
    const pts = c.hardest[disc];
    if (pts.length) html += `<div class="card"><div class="meta">${label}</div>${gradeChart(pts, disc)}</div>`;
  }
  openSheet("Klatring", html);
}

// Hardeste grad per økt over tid. Buldring vises som fargede prikker.
function gradeChart(points, discipline) {
  const boulderClass = (p) => discipline === "buldring" ? `boulder-${BOULDER_COLORS[p.value - 1]}` : "";
  if (points.length < 2) {
    // For lite data til en graf: vis gradene som tekst
    return `<div class="grade-list">${points.map((p) => `<span><i class="grade-dot ${boulderClass(p)}"></i>
      <strong>${esc(p.grade)}</strong> <span class="meta">${esc(formatDate(p.date))}${p.outdoor ? " · ute" : ""}</span></span>`).join("")}
      </div><p class="meta">Grafen vises når du har flere økter.</p>`;
  }
  const W = 320, H = 150, pad = { l: 44, r: 12, t: 12, b: 24 };
  const vals = points.map((p) => p.value);
  let min = Math.min(...vals), max = Math.max(...vals);
  if (min === max) { min -= 1; max += 1; }
  const t = (p) => new Date(p.date + "T12:00").getTime();
  const t0 = t(points[0]), t1 = t(points.at(-1));
  const x = (p) => t1 === t0 ? (pad.l + W - pad.r) / 2 : pad.l + ((t(p) - t0) / (t1 - t0)) * (W - pad.l - pad.r);
  const y = (v) => pad.t + (1 - (v - min) / (max - min)) * (H - pad.t - pad.b);
  const label = (v) => {
    const p = points.find((q) => q.value === v);
    return p ? p.grade : "";
  };
  const dotClass = (p) => `dot ${boulderClass(p)}`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Hardeste grad over tid">
    <line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(Math.max(...vals))}" y2="${y(Math.max(...vals))}"/>
    <line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(Math.min(...vals))}" y2="${y(Math.min(...vals))}"/>
    <text x="0" y="${y(Math.max(...vals)) + 4}">${esc(label(Math.max(...vals)))}</text>
    <text x="0" y="${y(Math.min(...vals)) + 4}">${esc(label(Math.min(...vals)))}</text>
    ${points.map((p) => `<circle class="${dotClass(p)}" cx="${x(p)}" cy="${y(p.value)}" r="5"><title>${esc(formatDate(p.date))}: ${esc(p.grade)}${p.outdoor ? " (ute)" : ""}</title></circle>`).join("")}
    <text x="${pad.l}" y="${H - 6}">${esc(formatDate(points[0].date))}</text>
    <text x="${W - pad.r}" y="${H - 6}" text-anchor="end">${esc(formatDate(points.at(-1).date))}</text>
  </svg>`;
}

// ---------- Kondisjon og mobilitet ----------

let enduranceData = null;
const INTENSITY_LABELS = { rolig: "Rolig", hard: "Hard", annet: "Ikke angitt" };

// Generelle stablede søyler: weeks[i][key] er et objekt {kategori: minutter}
function stackedBars(weeks, valueOf, cats, unit = "", H = 96) {
  const W = 320, pad = { b: 16, t: 4 };
  const totals = weeks.map((w) => cats.reduce((a, c) => a + (valueOf(w)[c] || 0), 0));
  const max = Math.max(1, ...totals);
  const slot = W / weeks.length, bw = slot * 0.62;
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img">
    ${weeks.map((w, i) => {
      let y = H - pad.b;
      const x = i * slot + (slot - bw) / 2;
      const segs = cats.map((c) => {
        const h = ((valueOf(w)[c] || 0) / max) * (H - pad.b - pad.t);
        y -= h;
        return h > 0 ? `<rect class="c-${c}" x="${x}" y="${y}" width="${bw}" height="${h}" rx="2"><title>${valueOf(w)[c]}${unit}</title></rect>` : "";
      }).join("");
      return segs + `<text x="${x + bw / 2}" y="${H - 3}" text-anchor="middle">${isoWeek(new Date(w.week_start + "T12:00"))}</text>`;
    }).join("")}
  </svg>`;
}

function legend(cats, labels) {
  return `<div class="legend">${cats.map((c) => `<span><i class="sw c-${c}"></i>${labels[c]}</span>`).join("")}</div>`;
}

function enduranceCards(e) {
  const s = e.summary;
  const total = Object.values(s.minutes).reduce((a, b) => a + b, 0);
  let html = "";
  if (s.sessions || e.weeks.some((w) => Object.values(w.minutes).some(Boolean))) {
    html += `<button class="card climb-card" id="endurance-card">
      <div class="session-head"><span class="tag">kondisjon</span><span class="meta">siste 4 uker</span></div>
      <div class="climb-total">${s.sessions} økt${s.sessions === 1 ? "" : "er"} · ca. ${hours(total)} · ${s.elevation_m} hm</div>
      <div class="meta">${[s.minutes.rolig ? `Rolig ${hours(s.minutes.rolig)}` : null,
        s.minutes.hard ? `hard ${hours(s.minutes.hard)}` : null, s.km ? `${s.km} km` : null].filter(Boolean).join(" · ")}</div>
      ${stackedBars(e.weeks, (w) => w.minutes, ["hard", "rolig", "annet"], " min")}
      ${legend(["rolig", "hard", "annet"], INTENSITY_LABELS)}
    </button>`;
  }
  if (s.mobility_sessions || e.weeks.some((w) => w.mobility_min)) {
    html += `<div class="card">
      <div class="session-head"><span class="tag">mobilitet</span><span class="meta">siste 4 uker</span></div>
      <div class="climb-total">${s.mobility_min} min</div>
      ${stackedBars(e.weeks, (w) => ({ mob: w.mobility_min }), ["mob"], " min", 56)}
    </div>`;
  }
  return html;
}

function openEndurance() {
  const e = enduranceData;
  if (!e) return;
  openSheet("Kondisjon", `
    <div class="card"><div class="meta">Tid per uke (uke-nr.)</div>
      ${stackedBars(e.weeks, (w) => w.minutes, ["hard", "rolig", "annet"], " min")}
      ${legend(["rolig", "hard", "annet"], INTENSITY_LABELS)}</div>
    <div class="card"><div class="meta">Høydemeter per uke</div>
      ${stackedBars(e.weeks, (w) => ({ hm: w.elevation_m }), ["hm"], " hm")}
      <p class="meta">Møllemotbakker regnes om til høydemeter: fart × tid × stigning.</p></div>
    <p class="hint">Løping, fjellturer og ski. Økter uten oppgitt tid er anslått.</p>`);
}

// ---------- Mine øvelser ----------

async function loadFavorites() {
  const favs = await api("/api/favorites");
  $("#favorites").innerHTML = `<div class="card">
      ${favs.map((f) => `<div class="plan-item fav">
        <div class="fav-main"><div class="title">${esc(f.title)}${f.type ? ` <span class="tag">${esc(f.type)}</span>` : ""}</div>
          ${f.details ? `<div class="details">${esc(f.details)}</div>` : ""}</div>
        <button class="link-btn danger" data-unfav="${f.id}">Fjern</button></div>`).join("")}
      <form id="fav-form" class="fav-form">
        <input id="fav-input" placeholder="Legg til øvelse …" autocomplete="off">
        <button class="icon-btn" type="submit" aria-label="Legg til"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
      </form></div>
    <p class="hint">Treneren plukker fra denne lista når den lager ukelister. Du kan også si «legg til ARC-trening i mine øvelser».</p>`;
  $("#favorites").querySelectorAll("[data-unfav]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/favorites/${b.dataset.unfav}`, { method: "DELETE" });
    loadFavorites();
  }));
  $("#fav-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("#fav-input").value.trim();
    if (!title) return;
    await api("/api/favorites", { method: "POST", body: JSON.stringify({ title }) });
    loadFavorites();
  });
}

// ---------- Logg ----------

let loggedSessions = {}; // id -> økt, så redigeringsarket har dataene

async function loadLog() {
  const list = $("#history-list");
  try {
    const sessions = await api("/api/sessions?limit=200");
    loggedSessions = Object.fromEntries(sessions.map((s) => [s.id, s]));
    if (!sessions.length) {
      list.innerHTML = `<p class="hint">Ingen økter ennå. Logg din første i chatten.</p>`;
      return;
    }
    // Grupper per uke (nyeste først)
    const thisMonday = isoDate(mondayOf(new Date()));
    const weeks = {};
    for (const s of sessions) (weeks[isoDate(mondayOf(new Date(s.date + "T12:00")))] ??= []).push(s);
    list.innerHTML = Object.entries(weeks).map(([monday, items]) => {
      const label = monday === thisMonday ? "Denne uka" : `Uke ${isoWeek(new Date(monday + "T12:00"))}`;
      return `<h2 class="section-title">${label}</h2><div class="card">${items.map(logRow).join("")}</div>`;
    }).join("");
  } catch (err) {
    list.innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}

// Én linje per økt: tittel + dato og en kort oppsummering. Trykk for detaljer.
function logRow(s) {
  const facts = sessionFacts(s);
  const summary = [formatDate(s.date), s.duration_min ? `${s.duration_min} min` : null, ...facts.slice(0, 2)]
    .filter(Boolean);
  const hasNotes = s.notes || s.exercises.some((e) => e.notes);
  return `<button class="log-row" data-edit-session="${s.id}">
      <span class="tag">${esc(s.type)}</span>
      <span class="log-main"><span class="log-title">${esc(s.title)}</span>
        <span class="meta">${esc(summary.join(" · "))}${hasNotes ? " 💬" : ""}</span></span>
      <svg viewBox="0 0 24 24" class="chev"><path d="M9 6l6 6-6 6"/></svg>
    </button>`;
}

// Redigeringsark: kommentar på økta og på hver øvelse (samme øvelse flere ganger = én kommentar)
function openEditSession(id) {
  const s = loggedSessions[id];
  if (!s) return;
  const groups = [];
  for (const e of s.exercises) {
    const g = groups.find((x) => x.name === e.name);
    if (g) g.rows.push(e); else groups.push({ name: e.name, rows: [e] });
  }
  const notesOf = (g) => g.rows.map((r) => r.notes).filter(Boolean).join("; ");
  const html = `<form id="edit-form">
      <p class="meta">${esc([s.type, formatDate(s.date), s.duration_min ? `${s.duration_min} min` : null,
        s.rpe ? `RPE ${s.rpe}` : null, ...sessionFacts(s)].filter(Boolean).join(" · "))}</p>
      <label class="field"><span class="field-label"><strong>Kommentar til økta</strong></span>
        <textarea id="edit-session-notes" rows="2" placeholder="Hvordan føltes økta?">${esc(s.notes || "")}</textarea></label>
      ${groups.map((g, i) => `<label class="field"><span class="field-label"><strong>${esc(g.name)}</strong>
          <span class="meta">${esc(g.rows.map((r) => setsText(r, s.type, false)).join(", "))}</span></span>
        <textarea data-group="${i}" rows="1" placeholder="Kommentar …">${esc(notesOf(g))}</textarea></label>`).join("")}
      <div class="sheet-actions">
        <button class="primary" type="submit">Lagre</button>
        <button class="link-btn danger" type="button" id="delete-session-btn">Slett økt</button>
      </div></form>`;
  openSheet(s.title, html);

  $("#edit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const calls = [];
    const sessionNotes = $("#edit-session-notes").value.trim();
    if (sessionNotes !== (s.notes || "")) {
      calls.push(api(`/api/sessions/${s.id}`, { method: "PATCH", body: JSON.stringify({ notes: sessionNotes }) }));
    }
    document.querySelectorAll("#edit-form [data-group]").forEach((ta) => {
      const g = groups[Number(ta.dataset.group)];
      if (ta.value.trim() === notesOf(g)) return;
      // Kommentaren lagres på første rad; eventuelle gamle notater på de andre radene fjernes
      g.rows.forEach((r, j) => calls.push(api(`/api/exercises/${r.id}`, {
        method: "PATCH", body: JSON.stringify({ notes: j === 0 ? ta.value.trim() : "" }),
      })));
    });
    await Promise.all(calls);
    closeSheet();
    loadLog();
  });
  $("#delete-session-btn").addEventListener("click", async () => {
    if (!confirm("Slette denne økten?")) return;
    await api(`/api/sessions/${s.id}`, { method: "DELETE" });
    closeSheet();
    loadLog();
  });
}

// Trykk på et øvelsesnavn hvor som helst (chat, logg, knapperad) åpner progresjonen.
document.addEventListener("click", (e) => {
  if (e.target.closest("[data-close-sheet]")) return closeSheet();
  if (e.target.closest("#climb-card")) return openClimbing();
  if (e.target.closest("#endurance-card")) return openEndurance();
  const ex = e.target.closest("[data-exercise]");
  if (ex) return openProgress(ex.dataset.exercise);
  const card = e.target.closest("[data-edit-session]");
  if (card) openEditSession(Number(card.dataset.editSession));
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });

// Én rad per dag: settet med høyest vekt (ved likt: flest reps). Samme som top_sets_by_day() i Python.
function topSetsByDay(history) {
  const best = {};
  for (const e of history) {
    if (e.weight_kg == null) continue;
    const cur = best[e.date];
    if (!cur || e.weight_kg > cur.weight_kg || (e.weight_kg === cur.weight_kg && (e.reps || 0) > (cur.reps || 0))) {
      best[e.date] = e;
    }
  }
  return Object.keys(best).sort().map((d) => best[d]);
}

async function openProgress(name) {
  openSheet(name, `<p class="hint">Laster …</p>`);
  const data = await api(`/api/progress?name=${encodeURIComponent(name)}`);
  const h = data.history;
  let html = "";
  if (data.suggestion) {
    html += `<div class="card"><div class="meta">Neste gang</div>
      <div class="suggestion">${esc(data.suggestion.text)}</div></div>`;
  }
  const tops = topSetsByDay(h);
  if (tops.length >= 2) {
    html += `<div class="card"><div class="meta">Tyngste sett per økt</div>${chart(tops)}</div>`;
  } else if (tops.length === 1) {
    html += `<p class="hint">Grafen vises når du har logget øvelsen på minst to dager.</p>`;
  }
  // Tabell: én rad per dag, nyeste først, med alle settene den dagen
  const days = [...new Set(h.map((e) => e.date))].sort().reverse();
  html += `<div class="card"><table>
    ${days.map((d) => {
      const rows = h.filter((e) => e.date === d);
      // Kommentarer for dagen: på øvelsen og på økta (samme økt-kommentar bare én gang)
      const notes = [...new Set([...rows.map((e) => e.notes), ...rows.map((e) => e.session_notes)].filter(Boolean))];
      return `<tr><td>${esc(formatDate(d))}</td><td>${rows.map((e) => esc(setsText(e, e.type, false))).join("<br>")}
        ${notes.map((n) => `<div class="ex-note">${esc(n)}</div>`).join("")}</td></tr>`;
    }).join("")}
  </table></div>`;
  $("#sheet-body").innerHTML = html;
}

// Linjegraf i SVG: tyngste sett per økt, med ekte tidsakse (avstand = tid mellom øktene).
function chart(points) {
  const W = 320, H = 170, pad = { l: 44, r: 12, t: 12, b: 26 };
  const added = isAddedWeight(points[0].name, points[0].type);
  const ys = points.map((p) => p.weight_kg);
  let min = Math.min(...ys), max = Math.max(...ys);
  if (min === max) { min -= 1; max += 1; }
  const t = (p) => new Date(p.date + "T12:00").getTime();
  const t0 = t(points[0]), t1 = t(points.at(-1));
  const x = (p) => pad.l + ((t(p) - t0) / (t1 - t0)) * (W - pad.l - pad.r);
  const y = (v) => pad.t + (1 - (v - min) / (max - min)) * (H - pad.t - pad.b);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(p)},${y(p.weight_kg)}`).join(" ");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Tyngste sett per økt over tid">
    <line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(max)}" y2="${y(max)}"/>
    <line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(min)}" y2="${y(min)}"/>
    <text x="0" y="${y(max) + 4}">${esc(kg(max, added))}</text>
    <text x="0" y="${y(min) + 4}">${esc(kg(min, added))}</text>
    <path class="line" d="${path}"/>
    ${points.map((p) => `<circle class="dot" cx="${x(p)}" cy="${y(p.weight_kg)}" r="4.5"><title>${esc(formatDate(p.date))}: ${esc(kg(p.weight_kg, added))}${p.reps ? ` × ${p.reps}` : ""}</title></circle>`).join("")}
    <text x="${pad.l}" y="${H - 6}">${esc(formatDate(points[0].date))}</text>
    <text x="${W - pad.r}" y="${H - 6}" text-anchor="end">${esc(formatDate(points.at(-1).date))}</text>
  </svg>`;
}

// ---------- Profil (ark fra ikonet øverst til høyre) ----------

$("#profile-btn").addEventListener("click", openProfile);

async function openProfile() {
  openSheet("Profil", `<p class="hint">Laster …</p>`);
  const memories = await api("/api/memories");
  $("#sheet-body").innerHTML = `
    <h2 class="section-title">Dette husker treneren</h2>
    ${memories.length
      ? `<div class="card">${memories.map((m) => `<div class="memory plan-item"><span>${esc(m.text)}</span>
          <button class="link-btn danger" data-forget="${m.id}">Slett</button></div>`).join("")}</div>`
      : `<p class="hint">Ingenting ennå. Fortell treneren om skader, utstyr eller faste avtaler.</p>`}
    <h2 class="section-title">Ukesbrev</h2>
    <div class="card"><p class="meta">Kommer på e-post mandag morgen.</p>
      <button id="send-report-btn" class="secondary">Send ukesbrev nå</button>
      <p id="report-status" class="meta"></p></div>`;
  $("#sheet-body").querySelectorAll("[data-forget]").forEach((b) =>
    b.addEventListener("click", async () => {
      await api(`/api/memories/${b.dataset.forget}`, { method: "DELETE" });
      openProfile();
    }));
  $("#send-report-btn").addEventListener("click", async () => {
    const btn = $("#send-report-btn");
    btn.disabled = true;
    $("#report-status").textContent = "Lager ukesbrev … (ca. et halvt minutt)";
    try {
      const r = await api("/api/report/send", { method: "POST" });
      $("#report-status").textContent = r.status === "sendt" ? "Sendt! Sjekk e-posten." : `Status: ${r.status}`;
    } catch (err) {
      $("#report-status").textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  });
}

// ---------- Innlogging ----------

function showLogin() {
  $("#login").hidden = false;
  $("#login-password").focus();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/login", {
      method: "POST", body: JSON.stringify({ password: $("#login-password").value }),
    });
    location.reload();
  } catch (err) {
    $("#login-error").textContent = err.message;
  }
});

// ---------- Oppstart ----------

// Fane fra adressen (#plan, #log …) eller chatten som standard
showView(titles[location.hash.slice(1)] ? location.hash.slice(1) : "chat");
loadChat().catch(() => {}); // ved 401 vises innloggingen

// PWA: registrer service worker
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
