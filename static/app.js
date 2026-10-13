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

function formatDate(iso) {
  return new Date(iso + "T12:00").toLocaleDateString("no-NO", {
    weekday: "short", day: "numeric", month: "short",
  });
}

// Gjør én øvelse om til en lesbar linje: "Hang 20mm — 6×10s · +12 kg"
function describeExercise(e, type = e.type, showName = true) {
  const parts = [];
  if (e.sets && e.reps) parts.push(`${e.sets}×${e.reps}`);
  else if (e.sets && e.duration_s) parts.push(`${e.sets}×${e.duration_s}s`);
  else if (e.sets) parts.push(`${e.sets} sett`);
  else if (e.reps) parts.push(`${e.reps} reps`);
  else if (e.duration_s) parts.push(`${e.duration_s}s`);
  if (e.sets && e.reps && e.duration_s) parts.push(`${e.duration_s}s`);
  if (e.weight_kg != null) parts.push(kg(e.weight_kg, isAddedWeight(e.name, type)));
  if (e.edge_mm && !e.name.includes(`${e.edge_mm}`)) parts.push(`${e.edge_mm} mm`);
  if (e.grip && !e.name.toLowerCase().includes(e.grip.toLowerCase())) parts.push(e.grip);
  if (e.distance_km != null) parts.push(`${e.distance_km} km`);
  if (e.grade && !e.name.includes(e.grade)) parts.push(e.grade);
  let line = showName ? `<strong>${esc(e.name)}</strong>` : "";
  if (parts.length) line += `${showName ? " · " : ""}${esc(parts.join(" · "))}`;
  if (e.notes) line += ` <span class="meta">(${esc(e.notes)})</span>`;
  return line;
}

function sessionCard(s, extraHtml = "") {
  const meta = [formatDate(s.date)];
  if (s.duration_min) meta.push(`${s.duration_min} min`);
  if (s.rpe) meta.push(`RPE ${s.rpe}`);
  return `
    <div class="card">
      <span class="tag">${esc(s.type)}</span>
      <h3>${esc(s.title)}</h3>
      <div class="meta">${esc(meta.join(" · "))}</div>
      ${s.exercises.length ? `<ul>${s.exercises.map((e) => `<li>${describeExercise(e, s.type)}</li>`).join("")}</ul>` : ""}
      ${s.notes ? `<p class="meta">${esc(s.notes)}</p>` : ""}
      ${extraHtml}
    </div>`;
}

// ---------- Navigasjon mellom faner ----------

const titles = { chat: "Trener", plan: "Plan", history: "Historikk", progress: "Progresjon", profile: "Profil" };

function showView(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.querySelectorAll("nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === name));
  $(`#view-${name}`).classList.add("active");
  $("#view-title").textContent = titles[name];
  document.body.classList.toggle("chat-open", name === "chat");
  $("#new-chat-btn").hidden = name !== "chat";
  if (name === "chat") scrollToBottom();
  if (name === "plan") loadPlan();
  if (name === "history") loadHistory();
  if (name === "progress") loadExercises();
  if (name === "profile") loadMemories();
}

document.querySelectorAll("nav button").forEach((b) =>
  b.addEventListener("click", () => showView(b.dataset.view)));

// ---------- Chat ----------

const chatLog = $("#chat-log");
const input = $("#chat-input");

function scrollToBottom() {
  window.scrollTo({ top: document.body.scrollHeight });
}

// Lager HTML for ett element i chatten (melding, lagret økt eller notis).
function renderItem(item) {
  switch (item.kind) {
    case "user":
      return `<div class="bubble user">${esc(item.text)}</div>`;
    case "assistant":
      return `<div class="bubble assistant">${markdown(item.text)}</div>`;
    case "session_saved":
      return sessionCard(item.session,
        `<div class="row"><button class="small" data-undo="${item.session.id}">Angre</button></div>`);
    case "note":
      return `<div class="chat-note">${esc(item.text)}</div>`;
    case "plan":
      return `<div class="card plan-card"><span class="tag">ukeliste</span>
        <h3>Uke ${isoWeek(new Date(item.week_start + "T12:00"))}</h3>
        <ul>${item.items.map((i) => `<li>${i.done ? "✓ " : ""}${esc(i.title)}</li>`).join("")}</ul>
        <div class="row"><button class="small" data-goto-plan="${esc(item.week_start)}">Se i Plan</button></div></div>`;
    default:
      return "";
  }
}

function appendItems(items) {
  const empty = chatLog.querySelector(".empty-chat");
  if (empty) empty.remove();
  chatLog.insertAdjacentHTML("beforeend", items.map(renderItem).join(""));
  scrollToBottom();
}

let currentConvId = null; // samtalen som vises nå

async function loadChat() {
  const { conversation_id, items } = await api("/api/chat");
  currentConvId = conversation_id;
  chatLog.innerHTML = items.length ? "" :
    `<p class="empty-chat">Fortell hva du har trent, eller spør om råd.</p>`;
  appendItems(items);
}

// "Angre" på en lagret økt: sletter den. (AI-en får ikke vite det automatisk.)
chatLog.addEventListener("click", async (e) => {
  const planBtn = e.target.closest("[data-goto-plan]");
  if (planBtn) {
    currentMonday = mondayOf(new Date(planBtn.dataset.gotoPlan + "T12:00"));
    showView("plan");
    return;
  }
  const btn = e.target.closest("[data-undo]");
  if (!btn) return;
  try {
    await api(`/api/sessions/${btn.dataset.undo}`, { method: "DELETE" });
    btn.closest(".card").classList.add("undone");
    btn.replaceWith(Object.assign(document.createElement("span"),
      { className: "meta", textContent: "Angret – ikke lagret" }));
  } catch (err) {
    alert(err.message);
  }
});

async function sendMessage() {
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  autosize();
  appendItems([{ kind: "user", text }]);
  chatLog.insertAdjacentHTML("beforeend", `<div class="bubble assistant thinking" id="thinking">Tenker …</div>`);
  scrollToBottom();
  $("#send-btn").disabled = true;
  try {
    const { conversation_id, items } = await api("/api/chat", { method: "POST", body: JSON.stringify({ text }) });
    $("#thinking")?.remove();
    if (currentConvId !== null && conversation_id !== currentConvId) {
      // Serveren startet en ny samtale (f.eks. etter en oppdatering av appen): vis den i stedet.
      await loadChat();
      chatLog.insertAdjacentHTML("afterbegin", `<div class="chat-note">Ny samtale startet</div>`);
    } else {
      currentConvId = conversation_id;
      appendItems(items);
    }
  } catch (err) {
    $("#thinking")?.remove();
    chatLog.insertAdjacentHTML("beforeend", `<p class="error">${esc(err.message)}</p>`);
    input.value = text; // så du slipper å skrive på nytt
    autosize();
  } finally {
    $("#send-btn").disabled = false;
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

$("#new-chat-btn").addEventListener("click", async () => {
  await api("/api/chat/new", { method: "POST" });
  loadChat();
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

let currentMonday = mondayOf(new Date());

$("#prev-week").addEventListener("click", () => { currentMonday = addDays(currentMonday, -7); loadWeek(); });
$("#next-week").addEventListener("click", () => { currentMonday = addDays(currentMonday, 7); loadWeek(); });

async function loadPlan() {
  const goals = (await api("/api/goals")).filter((g) => g.status === "aktiv");
  $("#goal-list").innerHTML = goals.length
    ? `<div class="card"><div class="meta">Mål</div>${goals.map((g) => `
        <div class="goal"><span>🎯 ${esc(g.title)}</span>
        <span class="meta">${g.target_date ? esc(formatDate(g.target_date)) : ""}</span></div>`).join("")}</div>`
    : `<p class="hint">Ingen mål ennå. Fortell treneren hva du trener mot.</p>`;
  loadWeek();
}

async function loadWeek() {
  const start = isoDate(currentMonday);
  const week = await api(`/api/week?start=${start}`);
  $("#week-label").textContent = `Uke ${isoWeek(currentMonday)}`;

  const done = week.plan.filter((p) => p.done).length;
  const total = week.plan.length;
  let html = "";
  if (total) {
    html += `<div class="progress"><div class="progress-bar" style="width:${(100 * done) / total}%"></div></div>
      <p class="meta">${done} av ${total} gjort</p>`;
  } else {
    html += `<p class="hint">Ingen ukeliste for denne uka.</p>`;
  }
  for (const p of week.plan) {
    const when = p.session_date ? ` · ${formatDate(p.session_date)}` : p.done ? " · krysset av" : "";
    html += `<div class="plan-item ${p.done ? "done" : ""}">
      <button class="check" data-toggle="${p.id}" data-done="${p.done ? 1 : 0}"
        aria-label="${p.done ? "Fjern avkrysning" : "Kryss av"}">${p.done ? "✓" : ""}</button>
      <div>
        <div class="title">${esc(p.title)} <span class="tag">${esc(p.type)}</span></div>
        ${p.done ? `<div class="details">${esc((p.session_title || "") + when)}</div>`
                 : p.details ? `<div class="details">${esc(p.details)}</div>` : ""}
      </div></div>`;
  }
  if (week.unplanned.length) {
    html += `<h3 class="sub">Utenom lista</h3>`;
    html += week.unplanned.map((s) => `<div class="plan-item done-extra"><span class="check">＋</span>
      <div><div class="title">${esc(s.title)} <span class="tag">${esc(s.type)}</span></div>
      <div class="details">${esc(formatDate(s.date))}</div></div></div>`).join("");
  }
  $("#week-days").innerHTML = html;
  $("#week-days").querySelectorAll("[data-toggle]").forEach((b) =>
    b.addEventListener("click", async () => {
      await api(`/api/plan/${b.dataset.toggle}`, {
        method: "PATCH", body: JSON.stringify({ done: b.dataset.done !== "1" }),
      });
      loadWeek();
    }));
}

// ISO-ukenummer (uke 1 er uken med årets første torsdag).
function isoWeek(d) {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
  return Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 86400000 + 1) / 7);
}

// ---------- Historikk ----------

async function loadHistory() {
  const list = $("#history-list");
  try {
    const sessions = await api("/api/sessions");
    if (!sessions.length) {
      list.innerHTML = `<p class="hint">Ingen økter ennå. Logg din første i chatten!</p>`;
      return;
    }
    list.innerHTML = sessions.map((s) =>
      sessionCard(s, `<div class="row"><button class="danger small" data-delete="${s.id}">Slett</button></div>`)
    ).join("");
    list.querySelectorAll("[data-delete]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Slette denne økten?")) return;
        await api(`/api/sessions/${b.dataset.delete}`, { method: "DELETE" });
        loadHistory();
      }));
  } catch (err) {
    list.innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}

// ---------- Progresjon ----------

async function loadExercises() {
  const select = $("#exercise-select");
  const names = await api("/api/exercises");
  const current = select.value;
  select.innerHTML = names.length
    ? names.map((n) => `<option ${n === current ? "selected" : ""}>${esc(n)}</option>`).join("")
    : `<option disabled selected>Ingen øvelser ennå</option>`;
  if (names.length) loadProgress(select.value);
}

$("#exercise-select").addEventListener("change", (e) => loadProgress(e.target.value));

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

async function loadProgress(name) {
  const out = $("#progress-out");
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
    <tr><th>Dato</th><th>Sett</th></tr>
    ${days.map((d) => `<tr><td>${esc(formatDate(d))}</td><td>${
      h.filter((e) => e.date === d).map((e) => describeExercise(e, e.type, false)).join("<br>")
    }</td></tr>`).join("")}
  </table></div>`;
  out.innerHTML = html;
}

// Linjegraf i SVG: tyngste sett per økt, med ekte tidsakse (avstand = tid mellom øktene).
function chart(points) {
  const W = 320, H = 170, pad = { l: 40, r: 12, t: 12, b: 26 };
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
    <text x="2" y="${y(max) + 4}">${esc(kg(max, added))}</text>
    <text x="2" y="${y(min) + 4}">${esc(kg(min, added))}</text>
    <path class="line" d="${path}"/>
    ${points.map((p) => `<circle class="dot" cx="${x(p)}" cy="${y(p.weight_kg)}" r="4"><title>${esc(formatDate(p.date))}: ${esc(kg(p.weight_kg, added))}${p.reps ? ` × ${p.reps}` : ""}</title></circle>`).join("")}
    <text x="${pad.l}" y="${H - 6}">${esc(formatDate(points[0].date))}</text>
    <text x="${W - pad.r}" y="${H - 6}" text-anchor="end">${esc(formatDate(points.at(-1).date))}</text>
  </svg>`;
}

// ---------- Profil (langtidsminnet) ----------

async function loadMemories() {
  const list = $("#memory-list");
  const memories = await api("/api/memories");
  list.innerHTML = memories.length
    ? memories.map((m) => `<div class="card memory"><span>${esc(m.text)}</span>
        <button class="danger small" data-forget="${m.id}">Slett</button></div>`).join("")
    : `<p class="hint">Ingenting ennå. Fortell treneren om mål, skader eller utstyr.</p>`;
  list.querySelectorAll("[data-forget]").forEach((b) =>
    b.addEventListener("click", async () => {
      await api(`/api/memories/${b.dataset.forget}`, { method: "DELETE" });
      loadMemories();
    }));
}

$("#send-report-btn").addEventListener("click", async () => {
  const btn = $("#send-report-btn");
  btn.disabled = true;
  $("#report-status").textContent = "Lager ukesbrev …";
  try {
    const r = await api("/api/report/send", { method: "POST" });
    $("#report-status").textContent = `Status: ${r.status}. Se også chatten.`;
  } catch (err) {
    $("#report-status").textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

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

showView("chat");
loadChat().catch(() => {}); // ved 401 vises innloggingen

// PWA: registrer service worker
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
