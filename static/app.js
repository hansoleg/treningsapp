// Frontend-logikk. Ingen rammeverk: bare DOM-funksjoner og fetch() mot API-et.

const $ = (sel) => document.querySelector(sel);

// ---------- Hjelpefunksjoner ----------

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/api/login" && !path.startsWith("/api/invite/")) showLogin();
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


// Settene i én øvelse som tekst: "6×10s · +12 kg"
function setsText(e, type = e.type, withNotes = true) {
  const parts = [];
  if (e.side) parts.push(e.side);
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

// 1–10-velger for hvor hard økta var (ett trykk). Treneren har anslått en verdi; trykk for å rette.
function rpePicker(s) {
  return `<div class="rpe-row" data-rpe-session="${s.id}"><span class="meta">Hvor hard? 1–10</span>
    <div class="rpe-buttons">${Array.from({ length: 10 }, (_, i) => i + 1).map((n) =>
      `<button class="rpe ${n === s.rpe ? "on" : ""}" data-rpe="${n}">${n}</button>`).join("")}</div></div>`;
}

// Grove fakta om økta: klatring (tau · prosjekt · 7b) eller kondisjon (rolig · 8 km · 300 hm)
// Mølleøkter lagrer delene i notatet («Mølle.», oppsummering, så én linje per del). Her leses de tilbake
// og vises som en tabell (som i forhåndsvisningen), med justeringer som en liten merknad.
const ML_LINE = /^([\d.,]+)–([\d.,]+) min (.+?): ([\d.,]+) km\/t · ([\d.,]+) %(?: \(plan ([\d.,]+) km\/t · ([\d.,]+) %\))?$/;
function parseTreadmill(notes) {
  if (!notes || !notes.startsWith("Mølle.")) return null;
  const lines = notes.split("\n").slice(1), segs = [], summary = [], rest = [];
  for (const line of lines) {
    const m = line.trim().match(ML_LINE);
    if (m) segs.push({ from: m[1], to: m[2], label: m[3], speed: m[4], inc: m[5], planSpeed: m[6], planInc: m[7] });
    else if (line.trim()) (segs.length ? rest : summary).push(line.trim());
  }
  return segs.length ? { summary: summary.join(" "), segs, rest: rest.join("\n") } : null;
}
function treadmillHtml(t) {
  return `${t.summary ? `<p class="ml-summary">${esc(t.summary)}</p>` : ""}
    <div class="ml-plan-rows">${t.segs.map((g) => {
      const changed = g.planSpeed && (g.planSpeed !== g.speed || g.planInc !== g.inc);
      return `<div class="ml-row"><span class="ml-time">${esc(g.from)}–${esc(g.to)}</span><span class="ml-label">${esc(g.label)}</span>
        <span class="ml-vals">${esc(g.speed)} km/t · ${esc(g.inc)} %${changed
          ? `<small class="ml-planned">plan ${esc(g.planSpeed)} · ${esc(g.planInc)} %</small>` : ""}</span></div>`;
    }).join("")}</div>`;
}

// ---------- Nøkkeltall per økt (inspirert av Strava: store tall med liten etikett) ----------
const TYPE_NAMES = { klatring: "Klatring", fingerbrett: "Fingerbrett", styrke: "Styrke", løping: "Løping",
  fjelltur: "Fjelltur", ski: "Ski", mobilitet: "Mobilitet", vedlikehold: "No hangs", annet: "Annet" };
const typeName = (t) => TYPE_NAMES[t] || t;
const durText = (m) => m >= 60 ? `${Math.floor(m / 60)} t${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
// Tempo på løping: min/km ut fra tid og distanse (5:23)
// På mølla sier tempoet lite (stigningen gjør jobben): der vises høydemeter i stedet
const isMill = (s) => s.type === "løping" && /^Mølle/.test(s.title || "");
function paceText(s) {
  if (s.type !== "løping" || isMill(s) || !s.distance_km || !s.duration_min) return null;
  const sec = Math.round((s.duration_min * 60) / s.distance_km);
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}
// [verdi, enhet, etikett]. Rekkefølgen er viktigst først; oppslaget viser alle, lista de første.
function sessionStats(s) {
  const km = s.distance_km ? [num(Math.round(s.distance_km * 10) / 10), "km", "Distanse"] : null;
  const time = s.duration_min ? [durText(s.duration_min), "", "Tid"] : null;
  const pace = paceText(s) ? [paceText(s), "/km", "Tempo"] : null;
  const hm = s.elevation_m ? [s.elevation_m, "m", "Høydemeter"] : null;
  const hr = s.avg_hr ? [s.avg_hr, "bpm", "Snittpuls"] : null;
  const rpe = s.rpe ? [s.rpe, "/10", "RPE"] : null;
  if (["løping", "fjelltur", "ski"].includes(s.type)) return [km, time, pace, hm, hr, rpe].filter(Boolean);
  if (s.type === "klatring") {
    const main = s.exercises.filter((e) => !e.warmup && e.grade), tau = s.discipline !== "buldring";
    const n = isRouteList(s) ? main.length : 0;
    return [time, n ? [n, "", tau ? (n === 1 ? "Rute" : "Ruter") : (n === 1 ? "Problem" : "Problemer")] : null,
      n && tau && !s.outdoor ? [n * ROUTE_M, "m", "Klatret"] : null,
      s.max_grade ? [s.max_grade, "", "Hardeste"] : null, rpe].filter(Boolean);
  }
  const sets = s.exercises.reduce((a, e) => a + (e.sets || 0), 0);
  return [time, ["styrke", "fingerbrett"].includes(s.type) && sets ? [sets, "", "Sett"] : null, km, hm, hr, rpe].filter(Boolean);
}
const statHtml = ([v, unit, label]) => `<div><span>${label}</span><strong>${esc(String(v))}${unit ? `<small> ${esc(unit)}</small>` : ""}</strong></div>`;

// Kompakt kort for én økt. Øvelsesnavn kan trykkes på for å se progresjon.
// Klatreøkter fra loggeren: rutene som «6b ✓ → 6c ✓», én linje per gruppe på rad (samme som i loggeren)
function isRouteList(s) {
  return s.type === "klatring" && s.exercises.length
    && s.exercises.every((e) => (e.name === "Rute" || e.name === "Problem") && e.grade);
}
function routesHtml(s) {
  const groups = [], warm = s.exercises.filter((e) => e.warmup);
  for (const e of s.exercises.filter((x) => !x.warmup)) {
    const r = { grade: e.grade, topped: !/ikke toppet/.test(e.notes || ""), pump: (e.notes || "").match(/\b(lett|passe|pumpa)\b/)?.[1],
                name: e.route_name };
    if (/på rad/.test(e.notes || "") && groups.length) groups.at(-1).push(r); else groups.push([r]);
  }
  const boulder = s.discipline === "buldring" && s.climb_focus !== "brett"; // brett har grader, ikke farger
  const pill = (r) => `<span class="wo-pill ${r.topped ? "" : "miss"}">${boulder
    ? `<i class="grade-dot boulder ${["hvit", "svart"].includes(r.grade) ? "edge" : ""}" style="background:${esc(colorOf(r.grade))}"></i>` : ""}${esc(r.grade)}<span class="ok">${r.topped ? "✓" : "✗"}</span></span>`;
  const n = s.exercises.length - warm.length;
  const prob = s.discipline === "buldring", project = STOT_FOCUSES.includes(s.climb_focus);
  return `<div class="route-list"><div class="meta">${project ? `${groups.length} støt${groups.length !== n ? ` (${n} ruter)` : ""}${warm.length ? ` + ${warm.length} andre ruter` : ""}`
      : `${n} ${prob ? (n === 1 ? "problem" : "problemer") : (n === 1 ? "rute" : "ruter")}${warm.length ? ` + ${warm.length} i oppvarming` : ""}${prob || !n ? "" : ` · ~${n * ROUTE_M} m`}`}</div>
    ${warm.length ? `<div class="route-line route-warm"><span class="wo-warm-label">${project ? "Andre" : "Oppvarming"}</span>${warm.map((e) => `<span class="wo-pill warm">${boulder
      ? `<i class="grade-dot boulder ${["hvit", "svart"].includes(e.grade) ? "edge" : ""}" style="background:${esc(colorOf(e.grade))}"></i>` : ""}${esc(e.grade)}</span>`).join("")}</div>` : ""}
    ${groups.map((g) => `<div class="route-line">${g.map(pill).join(`<span class="wo-arrow">→</span>`)}${pumpTag(g.find((r) => r.pump)?.pump)}${g[0].name ? `<span class="route-name">${esc(g[0].name)}</span>` : ""}</div>`).join("")}</div>`;
}
const pumpTag = (p) => p ? `<span class="pump-tag pump-${p}">${p}</span>` : "";

function sessionCard(s, action = "", editable = false) {
  const meta = [formatDate(s.date)];
  if (s.duration_min) meta.push(`${s.duration_min} min`);
  if (s.rpe) meta.push(`RPE ${s.rpe}`);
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
      ${["løping", "fjelltur", "ski"].includes(s.type) && sessionStats(s).length > 1
        ? `<div class="stat-grid small">${sessionStats(s).slice(0, 4).map(statHtml).join("")}</div>` : ""}

      ${isRouteList(s) ? routesHtml(s) : exercises ? `<ul class="ex-list">${exercises}</ul>` : ""}
      ${parseTreadmill(s.notes) ? `<div class="ml-in-card">${treadmillHtml(parseTreadmill(s.notes))}</div>`
        : s.notes ? `<p class="meta session-notes">${esc(s.notes)}</p>` : ""}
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
  if (!$("#view-chat").classList.contains("active")) return;
  const last = chatLog.lastElementChild;
  if (document.body.classList.contains("typing") && last && window.visualViewport) {
    // Tastaturet er oppe: scroll så siste melding havner rett over skrivefeltet. Vi måler hvor
    // feltet faktisk står (målemodus viste at utregning fra skjermhøyden bommet på iPhone).
    const formTop = $("#chat-form").getBoundingClientRect().top;
    window.scrollBy({ top: last.getBoundingClientRect().bottom - (formTop - 8) });
  } else {
    window.scrollTo({ top: document.body.scrollHeight });
  }
}

// Lager HTML for ett element i chatten (melding, lagret økt, notis, ukeliste).
function renderItem(item) {
  switch (item.kind) {
    case "user": {
      const pics = (item.images || []).map((f) =>
        `<img src="${esc(imageSrc(f))}" alt="Bilde" data-photo="${esc(imageSrc(f))}">`).join("");
      return (pics ? `<div class="user-images">${pics}</div>` : "") +
        (item.text ? `<div class="bubble user">${esc(item.text)}</div>` : "");
    }
    case "assistant":
      return `<div class="bubble assistant">${markdown(item.text)}</div>`;
    case "session_saved":
      return sessionCard(item.session,
        `<button class="link-btn" data-undo="${item.session.id}">Angre</button>`).replace(/<\/div>\s*$/,
        `${rpePicker(item.session)}</div>`);
    case "note":
      return `<div class="chat-note">${esc(item.text)}</div>`;
    case "plan":
      return `<div class="card">
        <div class="session-head"><span class="tag">plan</span>
          <span class="meta">Uke ${isoWeek(new Date(item.week_start + "T12:00"))}</span>
          <button class="link-btn" data-goto-plan="${esc(item.week_start)}">Se lista</button></div>
        <ul class="ex-list">${item.items.map((i) =>
          `<li>${i.done ? "✓ " : "○ "}${i.date ? `<span class="meta">${esc(formatDate(i.date))}:</span> ` : ""}${esc(i.title)}</li>`).join("")}</ul></div>`;
    default:
      return "";
  }
}

function appendItems(items) {
  chatLog.querySelector(".empty-chat")?.remove();
  chatLog.insertAdjacentHTML("beforeend", items.map(renderItem).join(""));
  renderQuickRow();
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

// Snarveier i en tom samtale. «Start …» åpner øktloggeren direkte (se sendMessage).
const QUICK_REPLIES = ["Hva skal jeg gjøre i dag?", "Se over planen", "Start no hangs", "Start mølleøkt", "Start klatreøkt", "Start fingerbrett", "Start styrkeøkt", "Jeg er syk"];
// Snarveier som sender en lengre melding enn det som står på knappen
const QUICK_TEXT = {
  "Se over planen": "Se over planen min framover: passer den med målene mine, belastningen og hvordan de siste ukene "
    + "faktisk har gått (det jeg har gjort og hoppet over, fingerøkter per uke, turer, sykdom og vondter)? "
    + "Juster det som bør justeres, og si kort hva du endret og hvorfor.",
};

// Samme snarveier som en smal rad over skrivefeltet når samtalen er i gang; borte mens du skriver
function renderQuickRow() {
  const row = $("#quick-row");
  if (!row) return;
  if (!row.innerHTML) row.innerHTML = QUICK_REPLIES.map((q) => `<button type="button" class="quick" data-quick="${esc(q)}">${esc(q)}</button>`).join("");
  row.hidden = sending || !!input.value.trim() || !chatLog.children.length || !!chatLog.querySelector(".empty-chat");
}

async function loadChat() {
  const { conversation_id, items } = await api("/api/chat");
  currentConvId = conversation_id;
  chatLog.innerHTML = items.length ? "" :
    `<div class="empty-chat"><p>Fortell hva du har trent,<br>eller spør om råd.</p>
      <div class="quick-replies">${QUICK_REPLIES.map((q) => `<button class="quick" data-quick="${esc(q)}">${esc(q)}</button>`).join("")}</div></div>`;
  if (items.length) appendItems(items);
  renderQuickRow();
}

chatLog.addEventListener("click", async (e) => {
  const quick = e.target.closest("[data-quick]");
  if (quick) {
    input.value = QUICK_TEXT[quick.dataset.quick] || quick.dataset.quick;
    return sendMessage();
  }
  const photo = e.target.closest("[data-photo]");
  if (photo) {
    openSheet("Bilde", `<img class="photo-full" src="${esc(photo.dataset.photo)}" alt="Bilde">`);
    return;
  }
  const rpeBtn = e.target.closest("[data-rpe]");
  if (rpeBtn) {
    const row = rpeBtn.closest("[data-rpe-session]");
    await api(`/api/sessions/${row.dataset.rpeSession}`, {
      method: "PATCH", body: JSON.stringify({ rpe: Number(rpeBtn.dataset.rpe) }) });
    row.querySelectorAll(".rpe").forEach((b) => b.classList.toggle("on", b === rpeBtn));
    return;
  }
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
  if (!text && !pendingImages.length) return;
  // «start styrkeøkt», «start fingerbrett» …: åpner øktloggeren i stedet for å spørre treneren
  const start = !pendingImages.length && text.match(/^start\s+(?:en\s+|ny\s+)?(mølle|no\s*-?\s*hangs?|abrahangs?|styrke|fingerbrett|lifts?|heng|hangs?|klatr|buldr|tau|økt)/i);
  if (start) {
    input.value = "";
    autosize();
    input.blur();
    const type = /^mølle/i.test(start[1]) ? "mølle" : /^no|abrahang/i.test(start[1]) ? "vedlikehold" : /finger|lift|heng|hang/i.test(start[1]) ? "fingerbrett" : /klatr|buldr|tau/i.test(start[1]) ? "klatring" : "styrke";
    return startWorkout(type, null, /buldr/i.test(start[1]) ? "buldring" : null);
  }
  if (sending) return; // «start …» virker også mens treneren svarer; vanlige meldinger venter
  const pics = pendingImages;
  input.value = "";
  pendingImages = [];
  renderPending();
  autosize();
  const note = coachNote();
  const ok = await streamChat({ text, images: pics.map((p) => p.split(",")[1]), note },
    { kind: "user", text, images: pics });
  if (ok && note) setCoachNote("");
}

// ---------- Bilder i chatten ----------
// Bildene gjøres mindre her (JPEG, maks 1568 px på lengste side, det Claude uansett skalerer til),
// så de går raskt å sende og koster mindre.
const MAX_IMAGES = 6;
let pendingImages = []; // data-URL-er som venter på å bli sendt

function imageSrc(f) { return f.startsWith("data:") ? f : `/api/images/${encodeURIComponent(f)}`; }

function shrinkImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, 1568 / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.naturalWidth * scale);
      canvas.height = Math.round(img.naturalHeight * scale);
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff"; // gjennomsiktige PNG-er får hvit bakgrunn
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      resolve(canvas.toDataURL("image/jpeg", 0.85));
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("Kunne ikke lese bildet")); };
    img.src = url;
  });
}

function renderPending() {
  const box = $("#chat-pending");
  box.hidden = !pendingImages.length;
  box.innerHTML = pendingImages.map((src, i) =>
    `<div class="pending-img"><img src="${src}" alt="Bilde ${i + 1}">
      <button type="button" data-remove-img="${i}" aria-label="Fjern bildet">×</button></div>`).join("");
}

$("#attach-btn").addEventListener("click", () => $("#chat-file").click());
async function addImages(files) {
  if (pendingImages.length + files.length > MAX_IMAGES) alert(`Maks ${MAX_IMAGES} bilder per melding.`);
  for (const f of files.slice(0, MAX_IMAGES - pendingImages.length)) {
    try { pendingImages.push(await shrinkImage(f)); } catch (err) { alert(err.message); }
  }
  renderPending();
}
$("#chat-file").addEventListener("change", (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  addImages(files);
});
// Lim inn bilder rett i tekstfeltet (f.eks. et skjermbilde du har kopiert). Tekst limes inn som vanlig.
input.addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
  if (!files.length) return;
  e.preventDefault();
  addImages(files);
});
$("#chat-pending").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-remove-img]");
  if (!btn) return;
  pendingImages.splice(Number(btn.dataset.removeImg), 1);
  renderPending();
});

// Ukessjekk: søndag fra kl. 20 (og til den er sendt) kommer et kort skjema opp når appen åpnes. Svarene
// går til treneren, som oppsummerer uka og justerer planen. «Senere» skjuler det til appen åpnes igjen.
const CHECKIN_QS = [
  ["body", "Fingre og ledd", ["kjennes bra", "litt stive", "vondt"]],
  ["sleep", "Søvn", ["dårlig", "ok", "god"]],
  ["energy", "Overskudd", ["lavt", "ok", "høyt"]],
];
const CHECKIN_SORE = ["fingre", "albue", "skulder", "kne", "rygg", "annet"];
const CHECKIN_MISSED = ["tid", "sliten", "syk", "vondt", "valgte noe annet"];
const CHECKIN_NEXT = ["ingenting spesielt", "reise", "mye jobb", "eksamen", "annet"];
let checkinDraft = null, checkinSnoozed = false;

async function maybeCheckin() {
  if (sending || checkinSnoozed || !$("#sheet").hidden) return;
  try {
    const { due, missed } = await api("/api/checkin");
    if (!due || !$("#sheet").hidden) return;
    checkinDraft ??= { overall: null, body: null, sore: [], sleep: null, energy: null, next_week: [], comment: "",
                       missed: missed.map((m) => ({ ...m, reason: null })) };
    openSheet("Ukessjekk", checkinHtml());
  } catch { /* prøver igjen neste gang */ }
}

function checkinHtml() {
  const d = checkinDraft;
  const chips = (key, opts, multi = false, i = null) => `<div class="act-chips">${opts.map((o) => {
    const on = i != null ? d.missed[i].reason === o : multi ? d[key].includes(o) : d[key] === o;
    return `<button type="button" class="act-chip${on ? " on" : ""}" data-ci="${key}" data-v="${esc(o)}"${i != null ? ` data-i="${i}"` : ""}>${esc(o)}</button>`;
  }).join("")}</div>`;
  return `<div id="checkin" class="checkin">
    <p class="meta">Noen trykk om uka, så justerer treneren planen.</p>
    <div class="ci-q"><div class="wo-label">Hvordan var uka?</div>
      <div class="rpe-buttons ci-scale">${[1, 2, 3, 4, 5].map((n) =>
        `<button type="button" class="rpe${d.overall === n ? " on" : ""}" data-ci="overall" data-v="${n}">${n}</button>`).join("")}</div>
      <div class="ci-ends meta"><span>tung</span><span>strålende</span></div></div>
    ${CHECKIN_QS.map(([key, label, opts]) => `<div class="ci-q"><div class="wo-label">${label}</div>${chips(key, opts)}
      ${key === "body" && d.body === "vondt" ? `<div class="meta ci-sub">Hvor?</div>${chips("sore", CHECKIN_SORE, true)}` : ""}</div>`).join("")}
    ${d.missed.length ? `<div class="ci-q"><div class="wo-label">Ble ikke gjort</div>${d.missed.map((m, i) =>
      `<div class="ci-missed"><div class="ci-missed-title">${esc(m.title)}${m.date ? ` <span class="meta">${esc(formatDate(m.date))}</span>` : ""}</div>
        ${chips("missed", CHECKIN_MISSED, false, i)}</div>`).join("")}</div>` : ""}
    <div class="ci-q"><div class="wo-label">Neste uke</div>${chips("next_week", CHECKIN_NEXT, true)}</div>
    <textarea class="wo-note" id="ci-comment" rows="1" placeholder="Noe mer treneren bør vite? (valgfritt)">${esc(d.comment)}</textarea>
    <button class="primary" id="ci-send" ${d.overall ? "" : "disabled"}>Send til treneren</button>
    <button class="link-btn wo-cancel" id="ci-later">Senere</button>
  </div>`;
}

$("#sheet-body").addEventListener("click", (e) => {
  if (!checkinDraft || !e.target.closest("#checkin")) return;
  const d = checkinDraft, b = e.target.closest("[data-ci]");
  if (b) {
    const key = b.dataset.ci, v = b.dataset.v;
    if (key === "overall") d.overall = d.overall === Number(v) ? null : Number(v);
    else if (key === "missed") { const m = d.missed[b.dataset.i]; m.reason = m.reason === v ? null : v; }
    else if (Array.isArray(d[key])) {
      // «ingenting spesielt» utelukker de andre valgene for neste uke
      const none = "ingenting spesielt";
      d[key] = d[key].includes(v) ? d[key].filter((x) => x !== v)
        : v === none ? [none] : [...d[key].filter((x) => x !== none), v];
    } else d[key] = d[key] === v ? null : v;
    if (key === "body" && d.body !== "vondt") d.sore = [];
    const panel = $(".sheet-panel"), top = panel.scrollTop;
    $("#sheet-body").innerHTML = checkinHtml();
    fitNotes();
    panel.scrollTop = top;
  } else if (e.target.id === "ci-later") {
    checkinSnoozed = true;
    closeSheet();
  } else if (e.target.id === "ci-send") {
    const answers = { ...d, comment: $("#ci-comment").value.trim(),
                      missed: d.missed.map(({ title, date, reason }) => ({ title, date, reason })) };
    checkinDraft = null;
    closeSheet();
    showView("chat");
    appendItems([{ kind: "note", text: "✓ Ukessjekken er sendt" }]);
    streamChat({ checkin: answers }, null);
  }
});
$("#sheet-body").addEventListener("input", (e) => {
  if (e.target.id === "ci-comment" && checkinDraft) checkinDraft.comment = e.target.value;
});

// Sender en melding og viser svaret mens det strømmer inn. userItem = null: ingen brukerboble.
async function streamChat(body, userItem) {
  if (sending) return false;
  let ok = false;
  sending = true;
  renderQuickRow();
  if (userItem) appendItems([userItem]);
  showDots();

  let bubble = null; // boblen som fylles med tekst akkurat nå
  let streamed = "";
  const handle = (ev) => {
    if (ev.type === "start") {
      if (currentConvId !== null && ev.conversation_id !== currentConvId) {
        // Serveren startet en ny samtale (f.eks. etter en oppdatering av appen).
        chatLog.innerHTML = `<div class="chat-note">Ny samtale startet</div>`;
        if (userItem) appendItems([userItem]);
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
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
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
    ok = true;
  } catch (err) {
    chatLog.insertAdjacentHTML("beforeend", `<p class="error">${esc(err.message)}</p>`);
    if (userItem && !input.value && !pendingImages.length) { // så du slipper å skrive på nytt
      input.value = userItem.text; pendingImages = userItem.images || []; renderPending(); autosize();
    }
  } finally {
    hideDots();
    sending = false;
    renderQuickRow();
  }
  return ok;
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
input.addEventListener("input", renderQuickRow);
$("#quick-row").addEventListener("click", (e) => {
  const q = e.target.closest("[data-quick]");
  if (!q) return;
  input.value = QUICK_TEXT[q.dataset.quick] || q.dataset.quick;
  sendMessage();
});

// Tastaturet på iPhone: skjul menyen mens du skriver, og legg skrivefeltet rett over tastaturet.
// visualViewport er den delen av siden som faktisk synes (uten tastaturet). iPhone både krymper
// den og flytter siden mens tastaturet glir opp, så vi plasserer feltet ut fra den synlige delen
// direkte, og sjekker på nytt noen ganger underveis i animasjonen.
const chatForm = $("#chat-form");

function placeChatForm() {
  if (!document.body.classList.contains("typing") || !window.visualViewport) {
    chatForm.style.top = "";
    return;
  }
  const vv = window.visualViewport;
  chatForm.style.top = `${vv.offsetTop + vv.height - chatForm.offsetHeight}px`;
}

// Scroll samtalen på plass én gang når tastaturet har lagt seg (ikke underveis – da
// kjemper vi mot iPhone sin egen scrolling, og det hakker).
let settleTimer = null;
function scrollWhenSettled(delay = 150) {
  clearTimeout(settleTimer);
  settleTimer = setTimeout(() => { placeChatForm(); scrollToBottom(); }, delay);
}

input.addEventListener("focus", () => {
  document.body.classList.add("typing");
  placeChatForm();
  scrollWhenSettled(700); // reserve hvis iPhone ikke sender resize-hendelser
});
input.addEventListener("blur", () => {
  document.body.classList.remove("typing");
  placeChatForm();
});
input.addEventListener("input", placeChatForm); // feltet blir høyere når teksten går over flere linjer
if (window.visualViewport) {
  visualViewport.addEventListener("resize", () => {
    placeChatForm();
    if (document.body.classList.contains("typing")) scrollWhenSettled(); // tastaturet åpnes/endres
  });
  visualViewport.addEventListener("scroll", placeChatForm); // bare feltet følger med når du scroller selv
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
  loadWeek();
}

async function loadWeek() {
  // Planen framover: i dag og resten av uka (fortiden står i Logg). Ingen avkrysning – du forteller
  // treneren hva du gjorde, og punkter treneren har koblet til en logget økt vises som "gjort".
  const todayIso = isoDate(new Date());
  const thisMonday = mondayOf(new Date());
  if (currentMonday < thisMonday) currentMonday = thisMonday;
  const isThisWeek = isoDate(currentMonday) === isoDate(thisMonday);
  $("#prev-week").style.visibility = isThisWeek ? "hidden" : "visible";
  $("#week-label").textContent = isThisWeek ? "Denne uka" : `Uke ${isoWeek(currentMonday)}`;
  const [week, sick] = await Promise.all([api(`/api/week?start=${isoDate(currentMonday)}`), api("/api/sick")]);
  sickDays = new Set(sick);
  trips = week.trips || [];
  $("#next-week").style.visibility = week.has_next ? "visible" : "hidden";
  planItems = Object.fromEntries(week.plan.map((p) => [p.id, p]));

  const itemRow = (p) => {
    const preview = p.done ? "" : planPreview(p);
    return `<button class="plan-item ${p.done ? "done" : ""}" data-plan-item="${p.id}">
      <div class="plan-main"><div class="title">${p.done ? `<span class="done-check" aria-label="Gjort"><svg viewBox="0 0 24 24"><path d="M6 12.5l4 4 8-9"/></svg></span>` : ""}${esc(p.title)}</div>
        ${preview ? `<div class="details preview">${esc(preview)}</div>` : ""}</div>
      <span class="chev">›</span></button>`;
  };

  const restLabel = (iso) => sickDays.has(iso) ? `<span class="diary-title sick">Syk</span>` : `<span class="diary-title">Hvile</span>`;
  // Økter gjort den dagen som ikke står i planen: vises med ✓, sammen med det som er gjort fra planen
  const CHECK = `<span class="done-check" aria-label="Gjort"><svg viewBox="0 0 24 24"><path d="M6 12.5l4 4 8-9"/></svg></span>`;
  const doneRow = (x) => `<div class="plan-item done extra-done"><div class="plan-main"><div class="title">${CHECK}${esc(x.title)}</div>
      <div class="details">${esc([x.type, x.duration_min ? `${x.duration_min} min` : ""].filter(Boolean).join(" · "))}</div></div></div>`;
  // En dag i planen: på klatretur står bare stedet (ingen plan), ellers øktene eller Hvile/Syk
  const dayEntries = (iso, planned) => {
    const extra = (week.sessions || []).filter((x) => x.date === iso);
    // Gjort først (fra planen og ekstra), så det som gjenstår
    const items = [...planned.filter((p) => p.done), ...planned.filter((p) => !p.done)];
    const trip = tripOn(iso), sick = sickDays.has(iso);
    if (extra.length) {
      return (trip ? `<span class="diary-trip">${esc(trip.name)}</span>` : "") + (sick ? `<span class="diary-sick">Syk</span>` : "")
        + items.filter((p) => p.done).map(itemRow).join("") + extra.map(doneRow).join("")
        + items.filter((p) => !p.done).map(itemRow).join("");
    }
    if (trip && !items.length) {
      return sick ? `<span class="diary-trip">${esc(trip.name)}</span><span class="diary-title sick">Syk</span>`
        : `<span class="diary-title trip">${esc(trip.name)}</span>`;
    }
    return (trip ? `<span class="diary-trip">${esc(trip.name)}</span>` : "")
      + (items.length && sick ? `<span class="diary-sick">Syk</span>` : "")
      + (items.map(itemRow).join("") || restLabel(iso));
  };

  let days = "";
  for (let i = 0; i < 7; i++) {
    const d = addDays(currentMonday, i), iso = isoDate(d);
    if (iso < todayIso) continue;
    const items = week.plan.filter((p) => p.date === iso);
    const weekday = d.toLocaleDateString("no-NO", { weekday: "short" }).replace(".", "");
    days += `<div class="diary-day ${iso === todayIso ? "today" : ""}" data-day="${iso}">
      <div class="diary-date"><span class="diary-num">${d.getDate()}</span><span class="diary-wd">${esc(weekday)}</span>
        <button type="button" class="plan-add" data-plan-add="${iso}" aria-label="Legg til økt">+</button></div>
      <div class="diary-entries">${dayEntries(iso, items)}</div></div>`;
  }

  let html = `<div class="card diary plan-days">${days}</div>`;
  // Ingen plan-hint når resten av uka er klatretur (da skal det ikke være plan)
  const allTrip = [...Array(7).keys()].map((i) => isoDate(addDays(currentMonday, i))).filter((iso) => iso >= todayIso).every(tripOn);
  if (!week.plan.length && !allTrip) html += `<p class="hint">Ingen plan for denne uka. Be treneren om en, f.eks. «lag plan for uka».</p>`;
  const warnings = planWarnings; // vises én gang, rett etter en flytting
  planWarnings = [];
  $("#week-list").innerHTML = (warnings.length
    ? `<div class="card plan-warn">${warnings.map((w) => `<div>⚠︎ ${esc(w)}</div>`).join("")}</div>` : "") + html;
}

// ---------- Flytt en økt: hold inne, dra til en annen dag, slipp ----------
// Hold ~0,35 s uten å bevege fingeren, så "løftes" økta og følger fingeren. Beveger du fingeren før det,
// scroller siden som vanlig. Bryter flyttingen reglene for planen (f.eks. to tunge fingerdager på rad),
// vises et varsel øverst – flyttingen gjøres uansett.
let planWarnings = [];
let drag = null; // { item, ghost, dx, dy, target, startX, startY, timer, active }
let suppressClick = false;

function dragTargetAt(x, y) {
  const el = document.elementFromPoint(x, y)?.closest("[data-day]");
  return el && $("#week-list").contains(el) ? el : null;
}

function endDrag() {
  if (!drag) return;
  clearTimeout(drag.timer);
  drag.ghost?.remove();
  drag.item.classList.remove("drag-source");
  drag.target?.classList.remove("drop-target");
  document.body.classList.remove("plan-dragging");
  drag = null;
}

$("#week-list").addEventListener("pointerdown", (e) => {
  const item = e.target.closest(".plan-item[data-plan-item]");
  if (!item || item.classList.contains("done") || e.button > 0) return;
  drag = { item, startX: e.clientX, startY: e.clientY, active: false };
  drag.timer = setTimeout(() => {
    if (!drag) return;
    const r = item.getBoundingClientRect();
    const ghost = item.cloneNode(true);
    ghost.classList.add("drag-ghost");
    Object.assign(ghost.style, { width: `${r.width}px`, left: `${r.left}px`, top: `${r.top}px` });
    document.body.appendChild(ghost);
    Object.assign(drag, { active: true, ghost, dx: drag.startX - r.left, dy: drag.startY - r.top,
                          origin: item.closest("[data-day]") });
    item.classList.add("drag-source");
    document.body.classList.add("plan-dragging");
    navigator.vibrate?.(12);
  }, 350);
});

document.addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.active) {
    // Fingeren beveget seg før løftet: det er scrolling, ikke flytting
    if (Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) > 8) endDrag();
    return;
  }
  drag.ghost.style.left = `${e.clientX - drag.dx}px`;
  drag.ghost.style.top = `${e.clientY - drag.dy}px`;
  const target = dragTargetAt(e.clientX, e.clientY);
  if (target !== drag.target) {
    drag.target?.classList.remove("drop-target");
    if (target && target !== drag.origin) target.classList.add("drop-target");
    drag.target = target;
  }
  // Dra mot kanten av skjermen for å scrolle
  if (e.clientY < 90) window.scrollBy(0, -12);
  else if (e.clientY > window.innerHeight - 140) window.scrollBy(0, 12);
});

// Mens en økt dras, skal ikke siden scrolle med fingeren (iOS)
document.addEventListener("touchmove", (e) => { if (drag?.active) e.preventDefault(); }, { passive: false });

document.addEventListener("pointerup", async () => {
  if (!drag) return;
  const { active, item, target, origin } = drag;
  endDrag();
  if (!active) return;
  suppressClick = true; // ikke åpne arket etter et slipp
  setTimeout(() => { suppressClick = false; }, 400);
  if (!target || target === origin) return;
  try {
    const res = await api(`/api/plan/${item.dataset.planItem}`, {
      method: "PATCH", body: JSON.stringify({ date: target.dataset.day || null }) });
    planWarnings = res.warnings || [];
  } catch (err) { alert(err.message); }
  loadWeek();
});
document.addEventListener("pointercancel", endDrag);
document.addEventListener("contextmenu", (e) => { if (drag) e.preventDefault(); });
document.addEventListener("click", (e) => {
  if (suppressClick && e.target.closest("#week-list")) { e.stopPropagation(); e.preventDefault(); }
}, true);

// Én økt i planen som et ark. Treneren fyller ut økta strukturert (varighet, intensitet, øvelser
// del for del, tips), så arket blir likt bygd opp hver gang. Eldre punkter har bare fritekst.
let planItems = {};
const SECTIONS = [["oppvarming", "Oppvarming"], ["hoveddel", "Hoveddel"], ["avslutning", "Avslutning"]];

const tipLines = (text) => (text || "").split("\n").map((l) => l.replace(/^[-•]\s*/, "").trim()).filter(Boolean);

// Forhåndsvisning i planen: øvelsene i hoveddelen, ellers varighet/intensitet, ellers første tips.
function planPreview(p) {
  const main = p.exercises.filter((e) => e.section !== "oppvarming" && e.section !== "avslutning");
  if (main.length) return main.map((e) => e.name).join(" · ");
  const meta = [p.duration_min ? `${p.duration_min} min` : "", p.intensity || ""].filter(Boolean).join(" · ");
  return meta || tipLines(p.details)[0] || "";
}

function planSheetHtml(p) {
  const status = `<span class="meta">${esc(p.done ? "Gjort" : p.date ? formatDate(p.date) : "Når som helst denne uka")}</span>`;
  let html = `<div class="session-head"><span class="tag">${esc(p.type)}</span>${status}</div>`;
  const facts = [p.duration_min ? `≈ ${p.duration_min} min` : "", p.intensity || ""].filter(Boolean);
  if (facts.length) html += `<div class="plan-facts">${facts.map((f) => `<span>${esc(f)}</span>`).join("")}</div>`;
  for (const [key, label] of SECTIONS) {
    const exs = p.exercises.filter((e) => (e.section || "hoveddel") === key);
    if (!exs.length) continue;
    html += `<h3 class="sub">${label}</h3><div class="card plan-exercises">${exs.map((e) => {
      const sub = [e.load, e.rest ? `${e.rest} pause` : ""].filter(Boolean).join(" · ");
      return `<div class="pex"><div class="pex-top"><span class="pex-name">${esc(e.name)}</span>
          ${e.amount ? `<span class="pex-amount">${esc(e.amount)}</span>` : ""}</div>
        ${sub ? `<div class="pex-sub">${esc(sub)}</div>` : ""}
        ${e.notes ? `<div class="pex-note">${esc(e.notes)}</div>` : ""}</div>`;
    }).join("")}</div>`;
  }
  // Tips og hensyn. Eldre punkter uten øvelser: fritekst delt opp i punkter.
  let tips = tipLines(p.details);
  if (!p.exercises.length && tips.length === 1) tips = tips[0].split(/(?<=\.)\s+/).filter(Boolean);
  if (tips.length) {
    html += `<h3 class="sub">${p.exercises.length ? "Husk" : "Innhold"}</h3>
      <div class="card"><ul class="plan-tips">${tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`;
  }
  if (!p.exercises.length && !tips.length && !facts.length) html += `<p class="hint">Ingen beskrivelse. Spør treneren hvis du vil ha detaljer.</p>`;
  if (WORKOUT_TYPES[p.type] && !p.done) html += `<button class="primary" data-start-workout="${p.id}">Start økta</button>`;
  else if (p.type === "løping" && !p.done) html += `<button class="primary" data-start-molle="${p.id}">Start på mølle</button>`;
  if (!p.done) html += `<button class="link-btn wo-cancel" data-plan-delete="${p.id}">Fjern fra planen</button>`;
  return html;
}

// ---------- Legg til en økt i planen for hånd (+ på en dag) ----------
// Type og en kort tittel (fylles ut etter typen), ev. varighet. Treneren får beskjed med neste melding.
const PLAN_TYPES = [["klatring", "Klatring"], ["fingerbrett", "Fingerbrett"], ["styrke", "Styrke"], ["løping", "Løping"],
  ["vedlikehold", "No hangs"], ["mobilitet", "Mobilitet"], ["fjelltur", "Fjelltur"], ["ski", "Ski"], ["annet", "Annet"]];
let planDraft = null;

function openPlanAdd(iso) {
  planDraft = { date: iso, type: null, title: "", touched: false, minutes: "" };
  openSheet(`Ny økt ${longDate(iso).toLowerCase()}`, planAddHtml());
}

function planAddHtml() {
  const d = planDraft;
  return `<form id="plan-add-form" class="plan-add-form">
    <div class="wo-label">Type</div>
    <div class="act-chips">${PLAN_TYPES.map(([k, l]) =>
      `<button type="button" class="act-chip${k === d.type ? " on" : ""}" data-plan-type="${k}">${l}</button>`).join("")}</div>
    <label class="wo-label" for="plan-add-title">Tittel</label>
    <input id="plan-add-title" value="${esc(d.title)}" maxlength="80" placeholder="F.eks. Tau: volum" autocomplete="off">
    <label class="wo-duration"><span class="wo-label">Varighet</span>
      <input id="plan-add-min" inputmode="numeric" value="${esc(String(d.minutes || ""))}" placeholder="–" aria-label="Varighet i minutter"> min</label>
    <button class="primary" type="submit" ${d.type ? "" : "disabled"}>Legg til i planen</button>
  </form>`;
}

$("#sheet-body").addEventListener("click", (e) => {
  const chip = e.target.closest("[data-plan-type]");
  if (!chip || !planDraft) return;
  planDraft.type = chip.dataset.planType;
  if (!planDraft.touched) planDraft.title = PLAN_TYPES.find(([k]) => k === planDraft.type)[1];
  planDraft.minutes = $("#plan-add-min").value;
  $("#sheet-body").innerHTML = planAddHtml();
});
$("#sheet-body").addEventListener("input", (e) => {
  if (e.target.id === "plan-add-title" && planDraft) { planDraft.title = e.target.value; planDraft.touched = true; }
});
$("#sheet-body").addEventListener("submit", async (e) => {
  if (e.target.id !== "plan-add-form") return;
  e.preventDefault();
  const d = planDraft, title = $("#plan-add-title").value.trim() || PLAN_TYPES.find(([k]) => k === d.type)[1];
  const minutes = Math.round(toNum($("#plan-add-min").value)) || null;
  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true;
  try {
    const res = await api("/api/plan", { method: "POST", body: JSON.stringify({
      date: d.date, type: d.type, title, duration_min: minutes && Math.min(600, Math.max(1, minutes)) }) });
    setCoachNote([coachNote(), `Brukeren la selv til en økt i planen: ${d.date} ${title} (${d.type}${minutes ? `, ${minutes} min` : ""}).`].join("\n").trim());
    planDraft = null;
    planWarnings = res.warnings || [];
    closeSheet();
    loadWeek();
  } catch (err) {
    btn.disabled = false;
    alert(err.message);
  }
});

async function deletePlanItem(id) {
  const p = planItems[id];
  if (!p || !confirm(`Fjerne «${p.title}» fra planen?`)) return;
  try {
    await api(`/api/plan/${id}`, { method: "DELETE" });
    setCoachNote([coachNote(), `Brukeren fjernet selv en økt fra planen: ${p.date || "denne uka"} ${p.title}.`].join("\n").trim());
    closeSheet();
    loadWeek();
  } catch (err) {
    alert(err.message);
  }
}

function openPlanItem(id) {
  const p = planItems[id];
  if (p) openSheet(p.title, planSheetHtml(p));
}

// ---------- Øktloggeren: før sett for sett mens du trener (styrke og fingerbrett) ----------
// Startes med «start styrkeøkt» i chatten eller «Start økta» på en økt i planen. Hver øvelse fylles ut
// med tre tomme sett; det du gjorde sist står i grått. Sett du fyller ut, lagres; tomme regnes ikke som gjort. Økta ligger i
// nettleseren til du trykker Ferdig, så den overlever at appen lukkes. Hengetid (f.eks. 7 s) tas
// med fra forrige gang øvelsen ble logget. Treneren får beskjed med neste melding du sender.

const WORKOUT_TYPES = { styrke: "Styrkeøkt", fingerbrett: "Fingerbrett", klatring: "Klatreøkt", vedlikehold: "No hangs",
                        mølle: "Mølleøkt" };
// Klatreøkt: grader på tau (fransk) og typer per disiplin (samme som i climbing.py)
const ROUTE_GRADES = ["5a", "5b", "5c", "6a", "6a+", "6b", "6b+", "6c", "6c+", "7a", "7a+", "7b", "7b+", "7c", "7c+",
  "8a", "8a+", "8b", "8b+"];
const CLIMB_FOCUSES = { tau: ["prosjekt", "utholdenhet", "volum"], buldring: ["kommersiell", "brett"] };
// Prosjekt og utholdenhet: ingen oppvarmingsfase. Alt føres, og du markerer hvilke ruter/runder som var støt;
// resten (oppvarming, nedklatring) lagres som oppvarming og teller ikke i oversikten. Prosjektruter kan få navn.
const STOT_FOCUSES = ["prosjekt", "utholdenhet"];
let projectNames = null; // navn du har brukt på prosjekter før (forslag i navnefeltet), sist brukt først
async function loadProjectNames() {
  if (projectNames) return;
  const routes = (routeData || await api("/api/routes").catch(() => ({ routes: [] }))).routes || [];
  projectNames = [...new Set(routes.filter((r) => r.name).reverse().map((r) => r.name))];
}
// Hvor pumpa en runde (eller enkeltrute) var, på volum og utholdenhet: ett trykk går til neste
const PUMPS = ["lett", "passe", "pumpa"];
const ROUTE_M = 14; // veggen brukeren klatrer på det meste av tiden
// Brett (Kilter, Moon …) graderes med fontskala; kommersiell buldring med fargene på senteret
const BOARD_GRADES = ["5", "5+", "6a", "6a+", "6b", "6b+", "6c", "6c+", "7a", "7a+", "7b", "7b+", "7c", "7c+", "8a", "8a+", "8b"];
const isBoard = (disc, focus) => disc === "buldring" && focus === "brett";
const usesColors = (disc, focus) => disc === "buldring" && focus !== "brett";
function gradeScale(disc, focus) {
  return disc === "tau" ? ROUTE_GRADES : isBoard(disc, focus) ? BOARD_GRADES : climbColors || [];
}
let climbColors = null; // buldrefargene på brukerens senter
let workout = null;

function storeGet(key) { try { return localStorage.getItem(key); } catch { return null; } }
function storeSet(key, value) {
  try { value == null || value === "" ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* privat modus */ }
}
const coachNote = () => storeGet("coachNote") || "";
const setCoachNote = (text) => storeSet("coachNote", text);

function saveWorkout() {
  if (workout?.editId) return; // redigering av en lagret klatreøkt: ikke en pågående økt
  storeSet("workout", workout ? JSON.stringify(workout) : null);
  renderResume();
}
try { workout = JSON.parse(storeGet("workout")) || null; } catch { workout = null; }

const toNum = (v) => (v === "" || v == null ? null : Number(String(v).replace(",", ".")));
const elapsedMinutes = () => Math.max(1, Math.round((Date.now() - workout.start) / 60000));

// Varigheten som lagres. Du kan skrive den inn selv. Ellers brukes tiden siden start hvis den virker
// rimelig; er økta ført i etterkant (noen få minutter) eller glemt åpen (flere timer), anslås den ut
// fra antall sett: 10 min oppvarming + ca. 3 min per sett (sett + pause), både styrke og fingerbrett.
function workoutMinutes() {
  if (workout.duration) return { minutes: Number(workout.duration), estimated: false };
  if (workout.type === "klatring") { // tiden siden start; ført i etterkant eller glemt åpen: anslag ut fra rutene
    const estimate = Math.min(180, Math.max(45, 20 + 8 * workout.routes.length)), elapsed = elapsedMinutes();
    return elapsed >= 20 && elapsed <= 300 ? { minutes: elapsed, estimated: false } : { minutes: estimate, estimated: true };
  }
  const sets = workout.exercises.reduce((a, ex) => a + Math.max(1, ex.sets.filter(setDone).length), 0);
  const estimate = 10 + sets * 3;
  const elapsed = elapsedMinutes();
  const plausible = elapsed >= estimate * 0.5 && elapsed <= Math.max(estimate * 2.5, 30);
  return plausible ? { minutes: elapsed, estimated: false } : { minutes: estimate, estimated: true };
}

// Settene fra siste dag øvelsen ble gjort, og siste kommentar du skrev på øvelsen
async function lastTime(name) {
  const { history } = await api(`/api/progress?name=${encodeURIComponent(name)}`);
  const last = history.length ? history.filter((h) => h.date === history.at(-1).date) : [];
  const noted = last.find((h) => h.notes); // bare kommentaren fra forrige gang, ikke eldre
  return { last, note: noted ? { date: noted.date, text: noted.notes } : null };
}

const START_SETS = 3;
const emptySet = () => ({ reps: "", kg: "", kgL: "" });
const filled = (v) => String(v ?? "").trim() !== "";
const setDone = (st) => filled(st.reps) || filled(st.kg) || filled(st.kgL);
// Det grå forslaget i et tomt felt: samme sett sist gang. Gjorde du noe annet enn sist i settet over
// (f.eks. mer vekt), følger forslaget det i stedet.
function setHint(ex, j, f) {
  const before = (i) => String((ex.lastSets?.[i] ?? ex.lastSets?.at(-1))?.[f] ?? "");
  for (let i = j - 1; i >= 0; i--) {
    if (!filled(ex.sets[i][f])) continue;
    if (toNum(ex.sets[i][f]) !== toNum(before(i))) return String(ex.sets[i][f]);
    break;
  }
  return before(j);
}
// Radene fra sist (3 × 5 reps = én rad) som ett element per sett, med høyre og venstre hånd sammen
function expandSets(rows) {
  const flat = (list) => list.flatMap((h) => Array.from({ length: Math.min(h.sets || 1, 12) }, () => h));
  const one = (h) => ({ reps: h?.reps ?? "", kg: h?.weight_kg || "", s: h?.duration_s ?? "" });
  if (!rows.some((h) => h.side)) return flat(rows).map(one);
  const right = flat(rows.filter((h) => h.side !== "venstre")), left = flat(rows.filter((h) => h.side === "venstre"));
  return Array.from({ length: Math.max(right.length, left.length) }, (_, i) => ({
    ...one(right[i] || left[i]), kg: right[i]?.weight_kg || "", kgL: left[i]?.weight_kg || "" }));
}
// Ett sett fra sist: «8 × 12 kg», «8 reps», «H 40 · V 33 kg», «30 s»
function lastSetText(st, ex) {
  const kg = (v) => `${ex.mode === "ekstra" && v > 0 ? "+" : ""}${num(v)}`;
  const weight = ex.sides ? [st.kg !== "" && `H ${kg(st.kg)}`, st.kgL !== "" && `V ${kg(st.kgL)}`].filter(Boolean).join(" · ")
    : st.kg !== "" ? kg(st.kg) : "";
  if (weight) return `${st.reps ? `${st.reps} × ` : ""}${weight} kg`;
  return st.reps ? `${st.reps} reps` : st.s ? `${st.s} s` : "uten vekt";
}
function lastTimeHtml(ex) {
  if (!ex.lastSets?.length) return "";
  const hang = ex.duration_s && ex.lastSets.some((st) => st.kg !== "" || st.kgL) ? ` · ${ex.duration_s} s` : "";
  return `<div class="wo-last"><div class="wo-last-head"><strong>Sist</strong> · ${esc(formatDate(ex.lastDate))}${hang}</div>
      <div class="wo-last-sets">${ex.lastSets.map((st) => `<span>${esc(lastSetText(st, ex))}</span>`).join("")}</div>
      ${ex.lastNote ? `<p class="wo-last-note">«${esc(ex.lastNote.text)}»${ex.lastNote.date !== ex.lastDate ? ` ${esc(formatDate(ex.lastNote.date))}` : ""}</p>` : ""}</div>`;
}
// Det som står i et tomt felt. Er settet påbegynt, vises det som faktisk lagres (ingen vekt = 0), ikke forslaget
function setPlaceholder(ex, j, f) {
  if (!setDone(ex.sets[j])) return setHint(ex, j, f).replace(".", ",");
  return f === "reps" || (ex.sides && workout.type === "fingerbrett") ? "–" : "0";
}

async function makeExercise(name, type) {
  const { last, note } = await lastTime(name).catch(() => ({ last: [], note: null }));
  const sides = last.some((h) => h.side);
  const heaviest = (rows) => rows.reduce((a, h) => (a == null || (h.weight_kg ?? -1e9) > (a.weight_kg ?? -1e9) ? h : a), null);
  const ref = heaviest(sides ? last.filter((h) => h.side === "høyre") : last) || last[0] || {};
  return {
    name, sides,
    mode: ref.weight_mode || (type === "fingerbrett" ? (sides ? "trukket" : "ekstra") : "total"),
    duration_s: ref.duration_s ?? null,
    lastDate: last[0]?.date ?? null, lastSets: expandSets(last), // sist gang, sett for sett
    sets: Array.from({ length: START_SETS }, emptySet),
    lastNote: note, note: "",
  };
}

async function startWorkout(type, planItem = null, discipline = null) {
  if (workout) return openWorkout(); // én økt om gangen
  if (type === "vedlikehold") return startNohang(planItem);
  if (type === "mølle") return startMolle(planItem);
  workout = { type, planTitle: planItem?.title || null, start: Date.now(), planItemId: planItem?.id || null, exercises: [] };
  if (type === "klatring") {
    workout.discipline = discipline || (/buldr|brett|moon|kilter|tension/i.test(planItem?.title || "") ? "buldring" : "tau");
    workout.focus = null;
    workout.routes = [];
    workout.warmups = []; // oppvarmingsruter (grader), teller ikke i Ruter inne
    workout.warm = true;  // loggeren starter i oppvarming; «Ferdig oppvarmet» når hoveddelen begynner
    workout.notes = "";
  }
  openSheet("Pågående økt", `<p class="hint">Gjør klar økta …</p>`);
  const names = type === "klatring" ? [] : (planItem?.exercises || []).filter((e) => !["oppvarming", "avslutning"].includes(e.section)).map((e) => e.name);
  const [exercises, recent] = await Promise.all([
    Promise.all(names.map((n) => makeExercise(n, type))), api("/api/sessions?limit=80").catch(() => [])]);
  workout.exercises = exercises;
  // RPE forhåndsvalgt med snittet av de siste øktene av samme type (ellers 7)
  const rpes = recent.filter((r) => r.type === type && r.rpe).slice(0, 8).map((r) => r.rpe);
  workout.rpe = rpes.length ? Math.round(rpes.reduce((a, b) => a + b, 0) / rpes.length) : 7;
  saveWorkout();
  openWorkout();
}

let exerciseOverview = null;
async function openWorkout() {
  if (!workout) return;
  exerciseOverview ??= await api("/api/progress/overview").catch(() => []);
  if (workout.type === "klatring") {
    climbColors ??= (await api("/api/me").catch(() => ({}))).boulder_colors || [];
    await loadProjectNames();
  }
  if (workout.type === "vedlikehold") nohangSetup ??= (await api("/api/me").catch(() => ({}))).nohang;
  openSheet("Pågående økt", workoutHtml());
  tickClock();
  nohangKeepAwake(); // skjermen holdes på så lenge øktloggeren er åpen (styrke, fingerbrett, klatring …)
  if (workout.type === "vedlikehold" && workout.variant) { if (workout.running) nohangRun(); else nohangRender(); }
  if (workout.type === "mølle" && workout.stage === "run") { if (workout.running) molleRun(); else molleRender(); }
}

// Øvelser gruppert etter muskelgruppe (satt på serveren), i fast rekkefølge
const EX_GROUPS = ["Fingre", "Rygg", "Bryst og skuldre", "Armer", "Kjerne", "Bein", "Annet"];
const byGroup = (rows) => EX_GROUPS.map((g) => [g, rows.filter((r) => (r.group || "Annet") === g)]).filter(([, r]) => r.length);

function kgLabel(ex) { return ex.mode === "trukket" ? "kg trukket" : ex.mode === "ekstra" ? "+kg" : "kg"; }

// Øverst i loggeren: hva slags økt (navnet settes når økta lagres), og en klokke som teller oppover. Trykk
// nullstiller den (f.eks. etter et sett), så du ser omtrent hvor lang pausen er. Den påvirker ikke varigheten.
function workoutHead() {
  if (workout.editId) return `<div class="wo-head"><span class="wo-type">Rediger klatreøkt</span></div>`;
  const hasClock = ["fingerbrett", "styrke", "klatring"].includes(workout.type), hidden = storeGet("clockHidden") === "1";
  return `<div class="wo-head"><span class="wo-type">${esc(workout.planTitle || WORKOUT_TYPES[workout.type])}</span>
      ${hasClock ? `<button type="button" class="link-btn" data-wo-clock-toggle>${hidden ? "Vis klokke" : "Skjul klokke"}</button>` : ""}</div>
    ${hasClock && !hidden ? `<button type="button" class="wo-clock${workout.type === "fingerbrett" ? "" : " small"}"
      id="wo-clock" data-wo-clock aria-label="Klokke, trykk for å nullstille">${clockText()}</button>` : ""}`;
}

function clockText() {
  const sec = Math.max(0, Math.floor((Date.now() - (workout.clockFrom || workout.start)) / 1000));
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, ss = String(sec % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}
// Stoppeklokka teller oppover så lenge loggeren er åpen
function tickClock() {
  const el = $("#wo-clock");
  if (!el || !workout || $("#sheet").hidden) return;
  el.textContent = clockText();
  setTimeout(tickClock, 1000 - (Date.now() - (workout.clockFrom || workout.start)) % 1000);
}

function workoutHtml() {
  if (workout.type === "klatring") return climbWorkoutHtml();
  if (workout.type === "vedlikehold") return nohangHtml();
  if (workout.type === "mølle") return molleHtml();
  const w = workout, reps = w.type === "styrke";
  const used = new Set(w.exercises.map((e) => e.name));
  const known = (exerciseOverview || []).filter((r) => r.type === w.type && !used.has(r.name));
  const field = (ex, st, j, f, label, mode) => `<input inputmode="${mode}" data-f="${f}" value="${esc(String(st[f] ?? ""))}"
          placeholder="${esc(setPlaceholder(ex, j, f))}" aria-label="${label}">`;
  const blocks = w.exercises.map((ex, i) => `<div class="card wo-ex" data-ex="${i}" style="--wo-cols:${(reps ? 1 : 0) + (ex.sides ? 2 : 1)}">
      <div class="wo-ex-head">${w.exercises.length > 1 ? `<button type="button" class="wo-grip" data-wo-grip aria-label="Flytt ${esc(ex.name)}">
          <svg viewBox="0 0 24 24"><path d="M5 9h14M5 15h14"/></svg></button>` : ""}<span class="wo-name">${esc(ex.name)}</span>
        <button class="link-btn" data-wo-remove>Fjern</button></div>
      ${lastTimeHtml(ex)}
      <div class="wo-set wo-cols"><span></span>${reps ? "<span>Reps</span>" : ""}
        ${ex.sides ? `<span>Høyre</span><span>Venstre</span>` : `<span>${kgLabel(ex)}</span>`}<span></span></div>
      ${ex.sets.map((st, j) => `<div class="wo-set${setDone(st) ? " done" : ""}" data-set="${j}">
        <button type="button" class="wo-n" data-wo-fill aria-label="Fyll inn sett ${j + 1} med tallene i grått">${j + 1}</button>
        ${reps ? field(ex, st, j, "reps", "Reps", "numeric") : ""}
        ${field(ex, st, j, "kg", ex.sides ? "Høyre" : "Vekt", "decimal")}
        ${ex.sides ? field(ex, st, j, "kgL", "Venstre", "decimal") : ""}
        <button class="wo-set-remove" data-wo-set-remove aria-label="Fjern settet">✕</button></div>`).join("")}
      <button class="link-btn wo-add-set" data-wo-add-set>+ Sett</button>
      <textarea class="wo-note" data-wo-note rows="1" placeholder="Kommentar …" aria-label="Kommentar til ${esc(ex.name)}">${esc(ex.note || "")}</textarea>
    </div>`).join("");
  return `<div id="wo">
    ${workoutHead()}
    ${blocks ? `<p class="meta wo-set-hint">Tallene i grått er forslag. Trykk på settnummeret for å bruke dem. Tomme sett lagres ikke.</p><div id="wo-list">${blocks}</div>`
      : `<p class="hint">Legg til den første øvelsen.</p>`}
    <form class="card wo-add" id="wo-add-form">
      <input id="wo-add-input" list="wo-names" placeholder="Legg til øvelse …" autocomplete="off">
      <datalist id="wo-names">${(exerciseOverview || []).map((r) => `<option value="${esc(r.name)}">`).join("")}</datalist>
      <button class="secondary small-btn" type="submit">Legg til</button>
      ${byGroup(known).map(([g, rows], _, all) => `${all.length > 1 ? `<div class="ex-group">${esc(g)}</div>` : ""}<div class="wo-chips">${rows.map((r) =>
        `<button type="button" class="act-chip" data-wo-quick="${esc(r.name)}">${esc(r.name)}</button>`).join("")}</div>`).join("")}
    </form>
    <div class="wo-rpe"><span class="wo-label">Hvor hard? 1–10</span>
      <div class="rpe-buttons">${Array.from({ length: 10 }, (_, i) => i + 1).map((n) =>
        `<button type="button" class="rpe ${n === w.rpe ? "on" : ""}" data-wo-rpe="${n}">${n}</button>`).join("")}</div></div>
    ${likedHtml(w.liked)}
    <label class="wo-duration"><span class="wo-label">Varighet</span>
      <input id="wo-duration" inputmode="numeric" value="${workoutMinutes().minutes}" aria-label="Varighet i minutter"> min
      ${workoutMinutes().estimated ? `<span class="meta">anslått ut fra settene</span>` : ""}</label>
    <button class="primary" id="wo-finish">Ferdig – lagre økta</button>
    <button class="link-btn wo-cancel" id="wo-cancel">Avbryt økta</button>
  </div>`;
}

// Klatreøkt: tau eller buldring, type økt, og hver rute/problem med grad (tau) eller farge (buldring).
function climbWorkoutHtml() {
  const w = workout, tau = w.discipline === "tau";
  const grades = gradeScale(w.discipline, w.focus);
  const pumpOn = tau && w.focus === "volum";
  const project = STOT_FOCUSES.includes(w.focus), named = w.focus === "prosjekt";
  const gradeChip = (g) => !usesColors(w.discipline, w.focus) ? esc(g)
    : `<i class="grade-dot boulder ${["hvit", "svart"].includes(g) ? "edge" : ""}" style="background:${esc(colorOf(g))}"></i>${esc(g)}`;
  return `<div id="wo">
    ${workoutHead()}
    <div class="act-chips wo-climb-chips">${["tau", "buldring"].map((d) =>
      `<button type="button" class="act-chip${d === w.discipline ? " on" : ""}" data-wo-disc="${d}">${d === "tau" ? "Tau" : "Buldring"}</button>`).join("")}</div>
    <div class="wo-label">Type økt</div>
    <div class="act-chips">${CLIMB_FOCUSES[w.discipline].map((f) =>
      `<button type="button" class="act-chip${f === w.focus ? " on" : ""}" data-wo-focus="${f}">${f.charAt(0).toUpperCase() + f.slice(1)}</button>`).join("")}</div>
    <div class="card wo-routes">
      <div class="wo-ex-head"><span class="wo-name">${tau ? "Ruter" : "Problemer"}</span><span class="meta">${w.routes.length || ""}</span></div>
      ${(w.warmups || []).length ? `<div class="wo-warmups"><span class="wo-warm-label">Oppvarming</span>${w.warmups.map((g, i) =>
        `<button type="button" class="wo-pill warm" data-wo-warmup-i="${i}" aria-label="${esc(g)} – flytt til hoveddelen">${gradeChip(g)}</button>`).join("")}</div>` : ""}
      ${routeGroups().map(([a, b], gi) => `<div class="wo-group" data-gstart="${a}" data-gend="${b}">
        <div class="wo-group-routes">${w.routes.slice(a, b + 1).map((r, k) =>
          `${k ? `<span class="wo-arrow">→</span>` : ""}<button type="button" class="wo-pill ${r.topped ? "" : "miss"}" data-route="${a + k}" data-wo-top
            aria-label="${esc(r.grade)} ${r.topped ? "toppet" : "ikke toppet"}">${gradeChip(r.grade)}<span class="ok">${r.topped ? "✓" : "✗"}</span></button>`).join("")}</div>
        ${project ? `<button type="button" class="wo-stot${w.routes[a].stot ? " on" : ""}" data-wo-stot
          aria-pressed="${!!w.routes[a].stot}">støt</button>` : ""}
        ${pumpOn ? `<button type="button" class="wo-pump${w.routes[b].pump ? ` on pump-${w.routes[b].pump}` : ""}" data-wo-pump
          aria-label="Hvor pumpa">${w.routes[b].pump || "pump?"}</button>` : ""}
        ${gi || b > a ? `<button type="button" class="wo-chain ${b > a ? "on" : ""}" data-wo-chain aria-pressed="${b > a}"
          aria-label="${b > a ? "Del opp" : "På rad med forrige"}"><svg viewBox="0 0 24 24"><path d="M9 15l6-6M10 6l1-1a4 4 0 0 1 6 6l-1 1M14 18l-1 1a4 4 0 0 1-6-6l1-1"/></svg></button>` : ""}
        <button type="button" class="link-btn" data-wo-route-remove aria-label="Fjern siste">✕</button>
        ${named && w.routes[a].stot ? `<input class="wo-route-name" data-wo-name list="wo-projects" value="${esc(w.routes[a].name || "")}"
          placeholder="Navn på prosjektet (valgfritt)" aria-label="Navn på prosjektet" autocomplete="off">` : ""}</div>`).join("")
        || (w.warm && !project ? "" : `<p class="hint">Trykk på graden${usesColors(w.discipline, w.focus) ? " (fargen)" : ""} etter hver ${tau ? "rute" : "problem"}.</p>`)}
      ${w.routes.length ? `<p class="meta wo-chain-hint">Trykk på en ${tau ? "rute" : "problem"} for toppet/ikke toppet${w.routes.length > 1 ? `, og på lenken for ${tau ? "ruter" : "problemer"} gjort på rad uten pause` : ""}${pumpOn ? ". «pump?»: hvor pumpa du ble (lett, passe, pumpa)" : ""}${project ? `. Marker «støt» på ${named ? "forsøkene på prosjektet" : "rundene du gikk for"}; resten (oppvarming, nedklatring) teller ikke i oversikten` : ""}.</p>` : ""}
      ${named ? `<datalist id="wo-projects">${(projectNames || []).map((n) => `<option value="${esc(n)}">`).join("")}</datalist>` : ""}
      ${project ? "" : w.warm ? `<div class="wo-warm-bar"><span><strong>Oppvarming</strong> – rutene du legger til nå teller ikke i oversikten</span>
          <button type="button" class="secondary small-btn" data-wo-warm-done>Ferdig oppvarmet</button></div>`
        : !w.routes.length ? `<button type="button" class="link-btn wo-warm-back" data-wo-warm-back>Tilbake til oppvarming</button>` : ""}
      <div class="wo-grades">${grades.map((g) =>
        `<button type="button" class="grade-chip" data-wo-grade="${esc(g)}">${gradeChip(g)}</button>`).join("")}</div>
    </div>
    <textarea class="wo-note" id="wo-notes" rows="1" placeholder="Kommentar til økta …" aria-label="Kommentar til økta">${esc(w.notes || "")}</textarea>
    <div class="wo-rpe"><span class="wo-label">Hvor hard? 1–10</span>
      <div class="rpe-buttons">${Array.from({ length: 10 }, (_, i) => i + 1).map((n) =>
        `<button type="button" class="rpe ${n === w.rpe ? "on" : ""}" data-wo-rpe="${n}">${n}</button>`).join("")}</div></div>
    ${likedHtml(w.liked)}
    <label class="wo-duration"><span class="wo-label">Varighet</span>
      <input id="wo-duration" inputmode="numeric" value="${workoutMinutes().minutes}" aria-label="Varighet i minutter"> min
      ${workoutMinutes().estimated ? `<span class="meta">anslått</span>` : ""}</label>
    <button class="primary" id="wo-finish">${w.editId ? "Lagre endringene" : "Ferdig – lagre økta"}</button>
    ${w.editId ? `<button class="link-btn wo-cancel" id="wo-cancel">Avbryt</button>
      <button class="link-btn wo-cancel" id="wo-edit-more">Endre dato eller slett økta</button>`
      : `<button class="link-btn wo-cancel" id="wo-cancel">Avbryt økta</button>`}
  </div>`;
}

// Ruter på rad: [første, siste] indeks for hver gruppe
function routeGroups() {
  const groups = [];
  workout.routes.forEach((r, i) => (r.chain && groups.length ? (groups.at(-1)[1] = i) : groups.push([i, i])));
  return groups;
}

// Hardeste toppede grad (tau: fransk skala, buldring: rekkefølgen på senterets farger)
function hardestTopped() {
  const order = gradeScale(workout.discipline, workout.focus);
  const topped = workout.routes.filter((r) => r.topped).map((r) => r.grade);
  return topped.sort((a, b) => order.indexOf(b) - order.indexOf(a))[0] || null;
}

// ---------- No hangs: tidtaker ----------
// 10 s heng / 20 s pause × 20 (vanlig) eller 10 s / 50 s × 20 med mobilitet i pausene (tar lengre tid). Grepene går på
// rundgang etter brukerens oppsett (treneren kan endre det). Tiden regnes fra tidsstempler, så den stemmer
// selv om telefonen låses en stund. Lyd ved start/slutt på hvert heng; skjermen holdes på mens økta går.

const NOHANG_VARIANTS = {
  vanlig: { label: "Vanlig", on: 10, off: 20, reps: 20, desc: "10 s på · 20 s av · 20 heng" },
  mobilitet: { label: "Med mobilitet", on: 10, off: 50, reps: 20, desc: "10 s på · 50 s av · 20 heng (ca. 20 min), mobilitet i pausene" },
};
const NOHANG_PREP = 5; // nedtelling før første heng
let nohangSetup = null, nohangTimer = null, nohangWake = null, nohangAudio = null, nohangLast = "";

// Grep per heng: oppsettet er for 20 heng; med færre heng skaleres antallet ned i samme rekkefølge
function nohangSequence(variant) {
  const grips = nohangSetup?.grips || [], v = NOHANG_VARIANTS[variant];
  const total = grips.reduce((a, g) => a + g.reps, 0) || 1;
  const scaled = grips.map((g) => (g.reps * v.reps) / total), counts = scaled.map(Math.floor);
  let left = v.reps - counts.reduce((a, b) => a + b, 0);
  scaled.map((x, i) => [x - Math.floor(x), i]).sort((a, b) => b[0] - a[0] || a[1] - b[1])
    .forEach(([, i]) => { if (left > 0) { counts[i]++; left--; } });
  return grips.flatMap((g, i) => Array(counts[i]).fill(g.grip));
}

async function startNohang(planItem = null) {
  let variant = null;
  try { variant = localStorage.getItem("nohangVariant"); } catch { /* privat modus */ }
  workout = { type: "vedlikehold", planTitle: null, planItemId: planItem?.id || null, start: Date.now(),
              variant: null, preferred: NOHANG_VARIANTS[variant] ? variant : "vanlig", running: false, acc: 0, t0: null };
  saveWorkout();
  openWorkout();
}

const nohangElapsed = () => workout.acc + (workout.running ? Date.now() - workout.t0 : 0);

function nohangState() {
  const v = NOHANG_VARIANTS[workout.variant], cycle = v.on + v.off, sec = nohangElapsed() / 1000 - NOHANG_PREP;
  const base = { reps: v.reps, on: v.on, off: v.off };
  if (sec < 0) return { ...base, phase: "klar", left: Math.ceil(-sec), i: 0 };
  const i = Math.floor(sec / cycle), within = sec - i * cycle;
  if (i >= v.reps || (i === v.reps - 1 && within >= v.on)) return { ...base, phase: "ferdig", left: 0, i: v.reps };
  return within < v.on ? { ...base, phase: "heng", left: Math.ceil(v.on - within), i }
    : { ...base, phase: "pause", left: Math.ceil(cycle - within), i };
}

function nohangHtml() {
  const w = workout;
  if (!w.variant) {
    return `<div id="wo">
      <div class="wo-head"><span class="wo-type">No hangs</span></div>
      <div class="nh-variants">${Object.entries(NOHANG_VARIANTS).map(([k, v]) =>
        `<button type="button" class="nh-variant ${k === w.preferred ? "on" : ""}" data-nh-variant="${k}">
          <strong>${v.label}</strong><span>${v.desc}</span></button>`).join("")}</div>
      <div class="card nh-grips"><div class="wo-label">Grep</div>
        ${groupRuns(nohangSequence(w.preferred)).map(([g, n]) => `<div class="nh-grip-row"><span>${esc(g)}</span><span class="meta">${n} ×</span></div>`).join("")}</div>
      <p class="hint">18–22 mm kant, føttene i bakken hele tiden, og så lett at du bare kjenner et lite drag i
        underarmene. Minst 6 timer til klatring eller annen fingertrening. Lyd når hvert heng starter og slutter.</p>
      <button class="primary" data-nh-start>Start</button>
      <button class="link-btn wo-cancel" id="wo-cancel">Avbryt</button>
    </div>`;
  }
  return `<div id="wo"><div class="nh-timer" id="nh-timer">
      <div class="nh-phase" id="nh-phase"></div>
      <div class="nh-num" id="nh-num"></div>
      <div class="nh-rep" id="nh-rep"></div>
      <div class="nh-grip" id="nh-grip"></div>
      <div class="nh-bar"><i id="nh-bar"></i></div>
    </div>
    <button class="secondary" data-nh-toggle id="nh-toggle">${w.running ? "Pause" : "Fortsett"}</button>
    <button class="primary" data-nh-finish>Avslutt og lagre</button>
    <button class="link-btn wo-cancel" id="wo-cancel">Avbryt økta</button>
  </div>`;
}

// [["Half crimp", 3], ...] for like grep etter hverandre
function groupRuns(list) {
  const runs = [];
  for (const g of list) runs.length && runs.at(-1)[0] === g ? runs.at(-1)[1]++ : runs.push([g, 1]);
  return runs;
}

function nohangClick(e) {
  const variant = e.target.closest("[data-nh-variant]");
  if (variant) {
    workout.preferred = variant.dataset.nhVariant;
    saveWorkout();
    rerenderWorkout();
    return true;
  }
  if (e.target.closest("[data-nh-start]")) {
    workout.variant = workout.preferred;
    try { localStorage.setItem("nohangVariant", workout.variant); } catch { /* privat modus */ }
    nohangAudioInit(); // lyd må startes fra et trykk (iPhone)
    nohangResume();
    rerenderWorkout();
    return true;
  }
  if (e.target.closest("[data-nh-toggle]")) {
    if (workout.running) nohangPause(); else { nohangAudioInit(); nohangResume(); }
    $("#nh-toggle").textContent = workout.running ? "Pause" : "Fortsett";
    nohangRender();
    return true;
  }
  if (e.target.closest("[data-nh-finish]")) {
    finishNohang();
    return true;
  }
  return false;
}

function nohangResume() {
  workout.running = true;
  workout.t0 = Date.now();
  saveWorkout();
  nohangRun();
}
function nohangPause() {
  workout.acc = nohangElapsed();
  workout.running = false;
  saveWorkout();
  nohangStop(false);
}
function nohangRun() {
  clearInterval(nohangTimer);
  nohangTimer = setInterval(nohangTick, 200);
  nohangKeepAwake();
  nohangTick();
}
function nohangStop(full = true) {
  clearInterval(nohangTimer);
  nohangTimer = null;
  nohangWake?.release?.().catch(() => {});
  nohangWake = null;
  if (full) nohangLast = "";
}
async function nohangKeepAwake() {
  try { if (!nohangWake && navigator.wakeLock) nohangWake = await navigator.wakeLock.request("screen"); } catch { /* ikke støttet */ }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") { nohangWake = null; return; } // låsen slippes når appen skjules
  if (workout?.type === "vedlikehold" && workout.running) nohangRun();
  if (workout?.type === "mølle" && workout.stage === "run" && workout.running) molleRun();
  if (workout && !$("#sheet").hidden) nohangKeepAwake(); // tilbake i loggeren: hold skjermen på igjen
});

function nohangAudioInit() {
  try {
    nohangAudio ??= new (window.AudioContext || window.webkitAudioContext)();
    nohangAudio.resume?.();
  } catch { /* uten lyd */ }
}
function beep(freq = 880, ms = 120, times = 1) {
  if (!nohangAudio) return;
  for (let k = 0; k < times; k++) {
    const t = nohangAudio.currentTime + k * (ms / 1000 + 0.08);
    const osc = nohangAudio.createOscillator(), gain = nohangAudio.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(0.4, t + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
    osc.connect(gain).connect(nohangAudio.destination);
    osc.start(t);
    osc.stop(t + ms / 1000 + 0.02);
  }
}

function nohangTick() {
  if (!workout || workout.type !== "vedlikehold" || !workout.variant) return nohangStop();
  const st = nohangState();
  // Lyd: tikk de tre siste sekundene før et heng, lang tone når heng starter, to korte når det slutter
  const key = `${st.phase}-${st.i}-${st.left}`;
  if (key !== nohangLast) {
    const [prevPhase] = nohangLast.split("-");
    if (st.phase === "heng" && prevPhase !== "heng") beep(1100, 350);
    else if (st.phase === "pause" && prevPhase === "heng") beep(660, 120, 2);
    else if ((st.phase === "klar" || st.phase === "pause") && st.left <= 3 && st.left > 0) beep(880, 80);
    else if (st.phase === "ferdig" && prevPhase && prevPhase !== "ferdig") beep(1100, 200, 3);
    nohangLast = key;
  }
  nohangRender(st);
  renderResume();
  if (st.phase === "ferdig") finishNohang();
}

function nohangRender(st = nohangState()) {
  const el = $("#nh-timer");
  if (!el) return;
  const seq = nohangSequence(workout.variant);
  el.className = `nh-timer nh-${st.phase}${workout.running ? "" : " paused"}`;
  $("#nh-phase").textContent = !workout.running ? "Pause" : { klar: "Gjør deg klar", heng: "Heng", pause: "Hvil", ferdig: "Ferdig" }[st.phase];
  $("#nh-num").textContent = st.left || "✓";
  $("#nh-rep").textContent = st.phase === "ferdig" ? "" : `Heng ${Math.min(st.i + 1, st.reps)} av ${st.reps}`;
  const next = st.phase === "pause" ? seq[st.i + 1] : seq[st.i];
  $("#nh-grip").textContent = next ? (st.phase === "heng" ? next : `Neste: ${next}`) : "";
  const span = st.phase === "heng" ? st.on : st.phase === "pause" ? st.off : NOHANG_PREP;
  $("#nh-bar").style.width = `${st.phase === "ferdig" ? 100 : Math.max(0, 100 - (st.left / span) * 100)}%`;
}

let nohangSaving = false;
async function finishNohang() {
  if (nohangSaving || !workout) return;
  const st = workout.variant ? nohangState() : null;
  const done = st ? (st.phase === "ferdig" ? st.reps : st.phase === "pause" ? st.i + 1 : st.i) : 0;
  if (!done) {
    if (!confirm("Ingen heng er fullført. Avbryte økta?")) return;
    nohangStop(); workout = null; saveWorkout(); return closeSheet();
  }
  nohangSaving = true;
  nohangStop();
  const w = workout, v = NOHANG_VARIANTS[w.variant];
  const seq = nohangSequence(w.variant).slice(0, done);
  const exercises = groupRuns(seq).map(([g, n]) => ({ name: g, sets: n, duration_s: v.on }));
  // Med mobilitet: halvparten av tiden hver, rundet likt (full økt er 19 min og noen sekunder: 10 + 10 min)
  const total = Math.max(1, Math.round(nohangElapsed() / 60000));
  const minutes = w.variant === "mobilitet" ? Math.max(1, Math.round(total / 2)) : total;
  try {
    const res = await api("/api/workout", { method: "POST", body: JSON.stringify({
      type: "vedlikehold", title: "No hangs", start_time: startTimeOf(w), duration_min: minutes, rpe: 3, plan_item_id: w.planItemId, exercises }) });
    const items = [{ kind: "session_saved", session: res.session }, ...(res.linked ? [{ kind: "note", text: "✓ Huket av i planen" }] : [])];
    let mobText = "";
    if (w.variant === "mobilitet") {
      const m = await api("/api/workout", { method: "POST", body: JSON.stringify({
        type: "mobilitet", title: "Mobilitet", start_time: startTimeOf(w), duration_min: minutes, rpe: 2, exercises: [] }) });
      items.push({ kind: "session_saved", session: m.session });
      mobText = ` Pluss mobilitet i pausene (${minutes} min), lagret som egen mobilitetsøkt.`;
    }
    setCoachNote([coachNote(), `Brukeren gjorde no hangs i appen (allerede lagret, ikke logg på nytt): ${res.session.date}, `
      + `${v.on} s på / ${v.off} s av, ${done} av ${v.reps} heng (${groupRuns(seq).map(([g, n]) => `${g} ${n}`).join(", ")}), ${minutes} min.${mobText}`].join("\n").trim());
    workout = null;
    saveWorkout();
    closeSheet();
    showView("chat");
    appendItems(items);
  } catch (err) {
    alert(err.message);
  } finally {
    nohangSaving = false;
  }
}

// ---------- Mølleøkt ----------
// Du beskriver økta, velger tid og hardhet; treneren lager deler med fart og stigning (ut fra mølletesten og
// løpeøktene dine). Klokka teller oppover, delen du er i vises stort med +/– for fart og stigning, og det
// piper før hver endring. Det du faktisk løp (med justeringer) lagres som løping med distanse og høydemeter.

const MOLLE_FROM_INTENSITY = { rolig: 3, moderat: 5, hard: 8 };
let molleTimer = null, molleLast = "";

function startMolle(planItem = null) {
  const parts = planItem ? [planItem.title, ...(planItem.exercises || []).map((e) =>
    [e.name, e.amount, e.load].filter(Boolean).join(" ")), (planItem.details || "").replace(/\n/g, ". ")] : [];
  workout = { type: "mølle", planTitle: planItem?.title || null, planItemId: planItem?.id || null, start: Date.now(),
              stage: "setup", description: parts.filter(Boolean).join(". "), minutes: planItem?.duration_min || 45,
              effort: MOLLE_FROM_INTENSITY[planItem?.intensity] || 5, plan: null, adj: {}, running: false, acc: 0, t0: null,
              error: "" };
  saveWorkout();
  openWorkout();
}

const kmh = (v) => num(Math.round(v * 10) / 10);
const molleElapsed = () => workout.acc + (workout.running ? Date.now() - workout.t0 : 0);
const molleTotal = () => workout.plan.segments.at(-1).end_min;
const segValue = (i) => ({ speed: workout.adj[i]?.speed ?? workout.plan.segments[i].speed_kmh,
                           incline: workout.adj[i]?.incline ?? workout.plan.segments[i].incline_pct });
const mmss = (sec) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;

function molleHtml() {
  const w = workout;
  const effort = `<div class="rpe-buttons">${Array.from({ length: 10 }, (_, i) => i + 1).map((n) =>
    `<button type="button" class="rpe ${n === (w.stage === "done" ? w.rpe : w.effort) ? "on" : ""}" data-ml-effort="${n}">${n}</button>`).join("")}</div>`;
  if (w.stage === "setup" || w.stage === "loading") {
    return `<div id="wo">
      <div class="wo-head"><span class="wo-type">${esc(w.planTitle || "Mølleøkt")}</span></div>
      <label class="wo-label" for="ml-desc">Hva vil du gjøre?</label>
      <textarea id="ml-desc" class="ml-desc" rows="3" placeholder="F.eks. rolig langtur med noen motbakker, eller 4×4 min terskel">${esc(w.description)}</textarea>
      <label class="wo-duration"><span class="wo-label">Tid</span>
        <input id="ml-min" inputmode="numeric" value="${w.minutes}" aria-label="Tid i minutter"> min</label>
      <div class="wo-rpe"><span class="wo-label">Hvor hard? 1–10</span>${effort}</div>
      ${w.error ? `<p class="error">${esc(w.error)}</p>` : ""}
      <button class="primary" data-ml-make ${w.stage === "loading" ? "disabled" : ""}>${w.stage === "loading" ? "Lager økta …" : "Lag økta"}</button>
      <button class="link-btn wo-cancel" id="wo-cancel">Avbryt</button>
    </div>`;
  }
  if (w.stage === "preview") {
    const segs = w.plan.segments;
    const dist = segs.reduce((a, s) => a + s.speed_kmh * (s.end_min - s.start_min) / 60, 0);
    return `<div id="wo">
      <div class="wo-head"><span class="wo-type">${esc(w.planTitle || "Mølleøkt")}</span></div>
      ${w.plan.summary ? `<p class="ml-summary">${esc(w.plan.summary)}</p>` : ""}
      <div class="card ml-plan">${segs.map((s) => `<div class="ml-row">
          <span class="ml-time">${num(s.start_min)}–${num(s.end_min)}</span><span class="ml-label">${esc(s.label)}</span>
          <span class="ml-vals">${kmh(s.speed_kmh)} km/t · ${num(s.incline_pct)} %</span></div>`).join("")}
        <div class="meta ml-total">${num(molleTotal())} min · ca. ${num(Math.round(dist * 10) / 10)} km</div></div>
      <button class="primary" data-ml-start>Start</button>
      <button class="secondary" data-ml-make>Lag på nytt</button>
      <button class="link-btn wo-cancel" data-ml-edit>Endre ønsket</button>
    </div>`;
  }
  if (w.stage === "done") {
    const a = molleActual();
    return `<div id="wo">
      <div class="wo-head"><span class="wo-type">Ferdig løpt</span></div>
      <div class="ml-done"><div><strong>${mmss(a.minutes * 60)}</strong><span>tid</span></div>
        <div><strong>${num(Math.round(a.km * 100) / 100)}</strong><span>km</span></div>
        <div><strong>${a.elevation}</strong><span>høydemeter</span></div></div>
      <div class="wo-rpe"><span class="wo-label">Hvor hard var den? 1–10</span>${effort}</div>
      ${likedHtml(workout.liked)}
      <button class="primary" data-ml-save>Lagre økta</button>
      <button class="secondary" data-ml-resume>Fortsett å løpe</button>
      <button class="link-btn wo-cancel" id="wo-cancel">Avbryt økta</button>
    </div>`;
  }
  return `<div id="wo"><div class="ml-run" id="ml-run">
      <div class="ml-left">
        <div class="ml-seg-label" id="ml-label"></div>
        <div class="ml-clock" id="ml-clock"></div>
        <div class="ml-total-time" id="ml-total"></div>
      </div>
      <div class="ml-right">
      <div class="ml-big">
        <div class="ml-dial"><button type="button" class="ml-adj" data-ml-speed="-0.5" aria-label="Lavere fart">–</button>
          <div><span id="ml-speed"></span><small>km/t</small></div>
          <button type="button" class="ml-adj" data-ml-speed="0.5" aria-label="Høyere fart">+</button></div>
        <div class="ml-dial"><button type="button" class="ml-adj" data-ml-inc="-1" aria-label="Lavere stigning">–</button>
          <div><span id="ml-inc"></span><small>% stign.</small></div>
          <button type="button" class="ml-adj" data-ml-inc="1" aria-label="Høyere stigning">+</button></div>
      </div>
      <div class="ml-next" id="ml-next"></div>
      <div class="nh-bar"><i id="ml-bar"></i></div>
      </div>
    </div>
    <button class="secondary" data-ml-toggle id="ml-toggle">${w.running ? "Pause" : "Fortsett"}</button>
    <button class="primary" data-ml-finish>Ferdig</button>
  </div>`;
}

async function molleMake() {
  const w = workout;
  w.stage = "loading";
  w.error = "";
  saveWorkout();
  rerenderWorkout();
  try {
    w.plan = await api("/api/treadmill/plan", { method: "POST", body: JSON.stringify({
      description: w.description, minutes: Math.max(5, Math.min(180, Math.round(w.minutes))), effort: w.effort }) });
    w.adj = {};
    w.stage = "preview";
  } catch (err) {
    w.error = err.message;
    w.stage = "setup";
  }
  if (workout !== w) return; // avbrutt mens den ble laget
  saveWorkout();
  rerenderWorkout();
}

function molleClick(e) {
  const w = workout;
  const effort = e.target.closest("[data-ml-effort]");
  if (effort) {
    if (w.stage === "done") w.rpe = Number(effort.dataset.mlEffort); else w.effort = Number(effort.dataset.mlEffort);
    $("#wo").querySelectorAll("[data-ml-effort]").forEach((b) => b.classList.toggle("on", b === effort));
    saveWorkout();
    return true;
  }
  if (e.target.closest("[data-ml-make]")) { molleMake(); return true; }
  if (e.target.closest("[data-ml-edit]")) { w.stage = "setup"; saveWorkout(); rerenderWorkout(); return true; }
  if (e.target.closest("[data-ml-start]")) {
    w.stage = "run";
    w.start = Date.now();
    nohangAudioInit();
    molleResume();
    rerenderWorkout();
    return true;
  }
  if (e.target.closest("[data-ml-toggle]")) {
    if (w.running) molleSetPaused(); else { nohangAudioInit(); molleResume(); }
    $("#ml-toggle").textContent = w.running ? "Pause" : "Fortsett";
    molleRender();
    return true;
  }
  const sp = e.target.closest("[data-ml-speed]"), inc = e.target.closest("[data-ml-inc]");
  if (sp || inc) {
    const i = molleSegIndex(), v = segValue(i);
    w.adj[i] = { speed: sp ? Math.max(2, Math.min(20, Math.round((v.speed + Number(sp.dataset.mlSpeed)) * 10) / 10)) : v.speed,
                 incline: inc ? Math.max(0, Math.min(15, v.incline + Number(inc.dataset.mlInc))) : v.incline };
    saveWorkout();
    molleRender();
    return true;
  }
  if (e.target.closest("[data-ml-finish]")) { molleDone(); return true; }
  if (e.target.closest("[data-ml-resume]")) { w.stage = "run"; nohangAudioInit(); molleResume(); rerenderWorkout(); return true; }
  if (e.target.closest("[data-ml-save]")) { molleSave(); return true; }
  return false;
}

function molleResume() { workout.running = true; workout.t0 = Date.now(); saveWorkout(); molleRun(); }
function molleSetPaused() { workout.acc = molleElapsed(); workout.running = false; saveWorkout(); molleStop(); }
function molleRun() { clearInterval(molleTimer); molleTimer = setInterval(molleTick, 250); nohangKeepAwake(); molleTick(); }
function molleStop() {
  clearInterval(molleTimer);
  molleTimer = null;
  molleLast = "";
  if (workout?.type !== "vedlikehold") { nohangWake?.release?.().catch(() => {}); nohangWake = null; }
}
function molleDone() {
  if (workout.running) molleSetPaused();
  workout.stage = "done";
  workout.rpe ??= workout.effort;
  saveWorkout();
  rerenderWorkout();
}

function molleSegIndex(min = molleElapsed() / 60000) {
  const segs = workout.plan.segments;
  const i = segs.findIndex((s) => min < s.end_min);
  return i < 0 ? segs.length - 1 : i;
}

function molleTick() {
  if (!workout || workout.type !== "mølle" || workout.stage !== "run") return molleStop();
  const sec = molleElapsed() / 1000, total = molleTotal() * 60;
  if (sec >= total) { beep(1100, 200, 3); return molleDone(); }
  const i = molleSegIndex(sec / 60), toNext = workout.plan.segments[i].end_min * 60 - sec;
  const key = `${i}-${Math.ceil(toNext)}`;
  if (key !== molleLast) {
    const [prev] = molleLast.split("-");
    if (molleLast && prev !== String(i)) beep(1100, 350); // ny del
    else if (Math.ceil(toNext) <= 3 && Math.ceil(toNext) > 0 && i < workout.plan.segments.length - 1) beep(880, 80);
    molleLast = key;
  }
  molleRender();
  renderResume();
}

function molleRender() {
  if (!$("#ml-run")) return;
  const sec = molleElapsed() / 1000, segs = workout.plan.segments, i = molleSegIndex(sec / 60), v = segValue(i);
  const left = Math.max(0, segs[i].end_min * 60 - sec);
  $("#ml-run").classList.toggle("paused", !workout.running);
  $("#ml-run").classList.toggle("ending", left <= 5 && i < segs.length - 1); // blinker før bytte
  $("#ml-clock").textContent = mmss(Math.ceil(left));
  $("#ml-label").textContent = `${segs[i].label}${workout.running ? "" : " · pause"}`;
  $("#ml-total").textContent = `${mmss(sec)} av ${mmss(molleTotal() * 60)}`;
  $("#ml-speed").textContent = kmh(v.speed);
  $("#ml-inc").textContent = num(v.incline);
  const next = segs[i + 1];
  if (next) {
    const nv = segValue(i + 1);
    $("#ml-next").innerHTML = `Neste: <strong>${esc(next.label)}</strong> · ${kmh(nv.speed)} km/t · ${num(nv.incline)} %`;
  } else {
    $("#ml-next").innerHTML = `Siste del – så er du ferdig`;
  }
  $("#ml-bar").style.width = `${Math.min(100, (sec / (molleTotal() * 60)) * 100)}%`;
}

// Det som faktisk ble løpt (fram til der du stoppet), med justeringene
function molleActual() {
  const min = Math.min(molleElapsed() / 60000, molleTotal());
  let km = 0, elevation = 0;
  const lines = [];
  workout.plan.segments.forEach((s, i) => {
    const dur = Math.max(0, Math.min(s.end_min, min) - s.start_min);
    if (!dur) return;
    const v = segValue(i), d = (v.speed * dur) / 60;
    km += d;
    elevation += d * (v.incline / 100) * 1000;
    const changed = workout.adj[i] ? ` (plan ${kmh(s.speed_kmh)} km/t · ${num(s.incline_pct)} %)` : "";
    lines.push(`${num(s.start_min)}–${num(Math.round((s.start_min + dur) * 10) / 10)} min ${s.label}: ${kmh(v.speed)} km/t · ${num(v.incline)} %${changed}`);
  });
  return { minutes: Math.max(1, Math.round(min)), km, elevation: Math.round(elevation), lines };
}

let molleSaving = false;
async function molleSave() {
  if (molleSaving) return;
  molleSaving = true;
  const w = workout, a = molleActual();
  const first = (w.description || "").split(/[.,\n]/)[0].trim();
  const title = (w.planTitle || (first ? `Mølle: ${first}` : "Mølleøkt")).slice(0, 80);
  try {
    const res = await api("/api/workout", { method: "POST", body: JSON.stringify({
      type: "løping", title, start_time: startTimeOf(w), duration_min: a.minutes, rpe: w.rpe || w.effort, liked: w.liked || null, plan_item_id: w.planItemId,
      distance_km: Math.round(a.km * 100) / 100, elevation_m: a.elevation,
      notes: ["Mølle.", w.plan.summary, ...a.lines].filter(Boolean).join("\n").slice(0, 4000), exercises: [] }) });
    setCoachNote([coachNote(), `Brukeren løp en mølleøkt i appen (allerede lagret, ikke logg på nytt): ${res.session.date} «${title}», `
      + `${a.minutes} min, ${num(Math.round(a.km * 100) / 100)} km, ${a.elevation} hm, mål-hardhet ${w.effort}, opplevd ${w.rpe || w.effort}. `
      + `Delene: ${a.lines.join("; ")}.`].join("\n").trim());
    molleStop();
    workout = null;
    saveWorkout();
    closeSheet();
    showView("chat");
    appendItems([{ kind: "session_saved", session: res.session },
      ...(res.linked ? [{ kind: "note", text: "✓ Huket av i planen" }] : [])]);
  } catch (err) {
    alert(err.message);
  } finally {
    molleSaving = false;
  }
}

// Likte du økta? Ett valgfritt trykk (i loggerne og i oppslaget i Logg). Brukes i «Hva har funket».
const likedHtml = (v, id = "") => `<div class="liked" data-liked-for="${id}"><span class="wo-label">Likte du økta?</span>
      <div class="act-chips">${[[1, "nei"], [2, "ok"], [3, "ja"]].map(([n, t]) =>
        `<button type="button" class="act-chip${v === n ? " on" : ""}" data-liked="${n}" aria-pressed="${v === n}">${t}</button>`).join("")}</div></div>`;
$("#sheet-body").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-liked]");
  if (!b) return;
  const box = b.closest("[data-liked-for]"), id = Number(box.dataset.likedFor), target = id ? loggedSessions[id] : workout;
  if (!target) return;
  const before = target.liked ?? null, n = Number(b.dataset.liked);
  const show = () => box.querySelectorAll("[data-liked]").forEach((x) => {
    const on = Number(x.dataset.liked) === target.liked;
    x.classList.toggle("on", on);
    x.setAttribute("aria-pressed", on);
  });
  target.liked = before === n ? null : n; // trykk igjen for å angre
  show();
  if (!id) return saveWorkout();
  try {
    await api(`/api/sessions/${id}`, { method: "PATCH", body: JSON.stringify({ liked: target.liked }) });
  } catch (err) { target.liked = before; show(); alert(err.message); }
});

// Kommentarfeltene vokser med teksten, så hele kommentaren synes
const fitNotes = () => document.querySelectorAll("#sheet-body textarea.wo-note").forEach((ta) => fitTextarea(ta));
$("#sheet-body").addEventListener("input", (e) => {
  if (!e.target.matches("textarea.wo-note")) return;
  const panel = $(".sheet-panel"), top = panel.scrollTop;
  fitTextarea(e.target);
  panel.scrollTop = top; // ikke hopp mens du skriver
});

// ---------- Flytt en øvelse i økta: dra i håndtaket, eller hold inne på navnet og dra ----------
// Øvelsene krymper til bare navnet mens du drar. Kortene flyttes bare visuelt; rekkefølgen settes når du slipper.
let exDrag = null; // { card, from, to, startY, slot, cards, timer, active }

function liftExercise() {
  const d = exDrag, list = $("#wo-list"), panel = $(".sheet-panel");
  list.classList.add("reordering");
  d.card.classList.add("lifted");
  d.cards = [...list.querySelectorAll(".wo-ex")];
  d.slot = d.cards[1].getBoundingClientRect().top - d.cards[0].getBoundingClientRect().top;
  // Hold kortet under fingeren selv om alt over krympet: scroll først, og skyv lista ned hvis det ikke rekker
  const gap = () => { const b = d.card.getBoundingClientRect(); return d.startY - (b.top + b.height / 2); };
  panel.scrollTop -= gap();
  if (gap() > 0) list.style.marginTop = `${gap()}px`;
  d.scroll0 = panel.scrollTop;
  d.y = d.startY;
  d.active = true;
  navigator.vibrate?.(12);
  const edge = () => { // scroll når kortet holdes mot kanten
    if (exDrag !== d) return;
    const b = panel.getBoundingClientRect();
    const step = d.y > b.bottom - 90 && d.y > d.startY + 10 ? 6 : d.y < b.top + 90 && d.y < d.startY - 10 ? -6 : 0;
    if (step) { panel.scrollTop += step; placeCards(); }
    requestAnimationFrame(edge);
  };
  requestAnimationFrame(edge);
}

function placeCards() {
  const d = exDrag, dy = d.y - d.startY + $(".sheet-panel").scrollTop - d.scroll0;
  d.to = Math.max(0, Math.min(d.cards.length - 1, d.from + Math.round(dy / d.slot)));
  d.cards.forEach((c, i) => {
    const shift = i === d.from ? dy : i > d.from && i <= d.to ? -d.slot : i < d.from && i >= d.to ? d.slot : 0;
    c.style.transform = shift ? `translateY(${shift}px)` : "";
  });
}

function moveExercise(from, to) {
  if (to < 0 || to >= workout.exercises.length || to === from) return;
  workout.exercises.splice(to, 0, workout.exercises.splice(from, 1)[0]);
  saveWorkout();
}

function endExDrag(commit) {
  if (!exDrag) return;
  const d = exDrag;
  exDrag = null;
  clearTimeout(d.timer);
  if (!d.active) return;
  if (commit) moveExercise(d.from, d.to);
  rerenderWorkout();
  document.querySelector(`#wo-list [data-ex="${commit ? d.to : d.from}"]`)?.scrollIntoView({ block: "center" });
}

$("#sheet-body").addEventListener("pointerdown", (e) => {
  const head = e.target.closest("#wo-list .wo-ex-head");
  if (!head || e.button > 0 || e.target.closest("[data-wo-remove]") || workout.exercises.length < 2) return;
  const card = head.closest("[data-ex]"), from = Number(card.dataset.ex);
  exDrag = { card, from, to: from, startX: e.clientX, startY: e.clientY, active: false };
  if (e.target.closest("[data-wo-grip]")) liftExercise(); else exDrag.timer = setTimeout(liftExercise, 350);
});
document.addEventListener("pointermove", (e) => {
  const d = exDrag;
  if (!d) return;
  if (!d.active) { if (Math.hypot(e.clientX - d.startX, e.clientY - d.startY) > 8) endExDrag(false); return; } // scrolling, ikke flytting
  d.y = e.clientY;
  placeCards();
});
document.addEventListener("pointerup", () => endExDrag(true));
document.addEventListener("pointercancel", () => endExDrag(false));
document.addEventListener("touchmove", (e) => { if (exDrag?.active) e.preventDefault(); }, { passive: false });
document.addEventListener("contextmenu", (e) => { if (exDrag) e.preventDefault(); });
$("#sheet-body").addEventListener("keydown", (e) => { // piltaster på håndtaket
  const step = { ArrowUp: -1, ArrowDown: 1 }[e.key], card = e.target.closest("[data-wo-grip]")?.closest("[data-ex]");
  if (!step || !card) return;
  e.preventDefault();
  const from = Number(card.dataset.ex), to = Math.max(0, Math.min(workout.exercises.length - 1, from + step));
  moveExercise(from, to);
  rerenderWorkout();
  document.querySelector(`#wo-list [data-ex="${to}"] [data-wo-grip]`)?.focus();
});

function rerenderWorkout() {
  if (exDrag) { clearTimeout(exDrag.timer); exDrag = null; } // kortet som holdes finnes ikke lenger
  const panel = $(".sheet-panel"), top = panel.scrollTop;
  $("#sheet-body").innerHTML = workoutHtml();
  fitNotes();
  panel.scrollTop = top;
  tickClock();
  if (workout?.type === "vedlikehold" && workout.variant) nohangRender();
  if (workout?.type === "mølle" && workout.stage === "run") molleRender();
}

async function addWorkoutExercise(name) {
  name = name.trim();
  if (!name || workout.exercises.some((e) => e.name.toLowerCase() === name.toLowerCase())) return;
  workout.exercises.push(await makeExercise(name, workout.type));
  saveWorkout();
  rerenderWorkout();
}

// Sett med like tall etter hverandre blir én rad: 3 × 5 reps × 60 kg
function workoutRows() {
  const rows = [];
  for (const ex of workout.exercises) {
    const first = rows.length;
    for (const [side, key] of ex.sides ? [["høyre", "kg"], ["venstre", "kgL"]] : [[null, "kg"]]) {
      for (const st of ex.sets.filter(setDone)) {
        // Fingerbrett per hånd: bare hendene som er fylt ut
        if (side && workout.type === "fingerbrett" && !filled(st[key])) continue;
        const reps = workout.type === "styrke" ? toNum(st.reps) : null, w = toNum(st[key]) || null; // 0 kg = ingen vekt
        const prev = rows.at(-1);
        if (prev && prev.name === ex.name && prev.side === side && prev.reps === reps && prev.weight_kg === w) prev.sets++;
        else rows.push({ name: ex.name, side, sets: 1, reps, weight_kg: w, weight_mode: ex.mode, duration_s: ex.duration_s });
      }
    }
    if (rows.length > first && ex.note?.trim()) rows[first].notes = ex.note.trim();
  }
  return rows;
}

// Klokkeslett økta startet (HH:MM), bare når den føres for i dag (ført i etterkant for en annen dag: ukjent)
function startTimeOf(w) {
  if (w.date && w.date !== isoDate(new Date())) return undefined;
  const d = new Date(w.start || Date.now());
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// Navnet på økta: planens navn hvis den ble startet derfra, ellers øvelsene (eller tau/buldring + type)
function workoutTitle(rows) {
  if (workout.planTitle) return workout.planTitle;
  if (workout.type === "klatring") {
    const max = hardestTopped();
    return `${workout.discipline === "tau" ? "Tau" : "Buldring"}${workout.focus ? `: ${workout.focus}` : ""}${max ? `, ${max}` : ""}`;
  }
  const names = [...new Set(rows.map((r) => r.name))];
  return (names.slice(0, 3).join(", ") + (names.length > 3 ? ` +${names.length - 3}` : "")).slice(0, 80);
}

// Rutene som øvelser. Oppvarming, og på prosjekt alt som ikke er støt, lagres med warmup (teller ikke i oversikten).
function climbExercises(w) {
  const name = w.discipline === "tau" ? "Rute" : "Problem", project = STOT_FOCUSES.includes(w.focus);
  return [
    ...(w.warmups || []).map((g) => ({ name, grade: g, notes: "toppet", warmup: true })),
    ...w.routes.map((r) => ({ name, grade: r.grade,
      notes: (r.topped ? "toppet" : "ikke toppet") + (r.chain ? ", på rad med forrige" : "")
        + (r.pump && w.focus === "volum" ? `, ${r.pump}` : ""), ...(project && !r.stot ? { warmup: true } : {}),
      route_name: w.focus === "prosjekt" && r.stot && r.name?.trim() || null }))];
}
// Prosjekt uten noen støt markert: spør før lagring (ellers havner ingenting i prosjektoversikten)
const missingStot = (w) => STOT_FOCUSES.includes(w.focus) && w.routes.length && !w.routes.some((r) => r.stot)
  && !confirm("Ingen ruter er markert som støt, så økta vises ikke i prosjektoversikten. Lagre likevel?");

async function finishClimb() {
  if (workout.editId) return saveClimbEdit();
  if (missingStot(workout)) return;
  const btn = $("#wo-finish");
  btn.disabled = true;
  const w = workout, tau = w.discipline === "tau";
  try {
    const minutes = Math.max(1, Math.min(600, Math.round(toNum($("#wo-duration").value) || workoutMinutes().minutes)));
    const exercises = climbExercises(w);
    const res = await api("/api/workout", { method: "POST", body: JSON.stringify({
      type: "klatring", date: w.date || undefined, start_time: startTimeOf(w), title: workoutTitle([]), duration_min: minutes, rpe: w.rpe || null, liked: w.liked || null, plan_item_id: w.planItemId,
      discipline: w.discipline, climb_focus: w.focus, max_grade: hardestTopped(), notes: w.notes.trim() || null, exercises }) });
    // Ruter på rad skrives som én gruppe: [6c ✓ → 6c+ ✓] på rad
    const groups = [];
    w.routes.forEach((r) => (r.chain && groups.length ? groups.at(-1).push(r) : groups.push([r])));
    const routes = groups.map((g) => {
      const t = g.map((r) => `${r.grade} ${r.topped ? "✓" : "✗"}${r.stot && STOT_FOCUSES.includes(w.focus) ? ` (støt${r.name?.trim() ? `: ${r.name.trim()}` : ""})` : ""}`).join(" → ");
      const pump = g.find((r) => r.pump)?.pump;
      return (g.length > 1 ? `[${t}] ${g.length} på rad` : t) + (pump ? ` (${pump})` : "");
    }).join(", ");
    setCoachNote([coachNote(), `Brukeren førte selv denne klatreøkta i øktloggeren (allerede lagret, ikke logg den på nytt): `
      + `${res.session.date} ${res.session.title}, ${minutes} min, RPE ${w.rpe ?? "ikke satt"} – `
      + `${(w.warmups || []).length ? `oppvarming ${w.warmups.join(", ")}; ` : ""}`
      + `${w.routes.length} ${tau ? "ruter" : "problemer"}${routes ? ` (${routes})` : ""}${w.notes.trim() ? `. Kommentar: ${w.notes.trim()}` : ""}.`].join("\n").trim());
    workout = null;
    saveWorkout();
    closeSheet();
    showView("chat");
    appendItems([{ kind: "session_saved", session: res.session },
      ...(res.linked ? [{ kind: "note", text: "✓ Huket av i planen" }] : [])]);
  } catch (err) {
    btn.disabled = false;
    alert(err.message);
  }
}

async function finishWorkout() {
  if (workout.type === "klatring") return finishClimb();
  if (workout.type === "vedlikehold") return finishNohang();
  const rows = workoutRows();
  if (!rows.length) return alert("Fyll ut minst ett sett før du lagrer. Uten vekt: skriv 0.");
  const empty = workout.exercises.filter((ex) => !ex.sets.some(setDone)).map((ex) => ex.name);
  if (empty.length && !confirm(`Ingen sett er fylt ut på ${empty.join(", ")}, så det lagres ikke. Lagre resten?`)) return;
  const btn = $("#wo-finish");
  btn.disabled = true;
  try {
    const minutes = Math.max(1, Math.min(600, Math.round(toNum($("#wo-duration").value) || workoutMinutes().minutes)));
    const res = await api("/api/workout", { method: "POST", body: JSON.stringify({
      type: workout.type, date: workout.date || undefined, start_time: startTimeOf(workout), title: workoutTitle(rows), duration_min: minutes,
      rpe: workout.rpe || null, liked: workout.liked || null, plan_item_id: workout.planItemId, exercises: rows }) });
    const summary = rows.map((r) => `${r.name}: ${setsText(r, workout.type, false)}${r.notes ? ` (kommentar: ${r.notes})` : ""}`).join("; ");
    setCoachNote([coachNote(), `Brukeren førte selv denne økta i øktloggeren (allerede lagret, ikke logg den på nytt): `
      + `${res.session.date} ${res.session.title}, ${minutes} min, RPE ${workout.rpe ?? "ikke satt"} – ${summary}.`].filter(Boolean).join("\n"));
    workout = null;
    saveWorkout();
    closeSheet();
    showView("chat");
    appendItems([{ kind: "session_saved", session: res.session },
      ...(res.linked ? [{ kind: "note", text: "✓ Huket av i planen" }] : [])]);
  } catch (err) {
    btn.disabled = false;
    alert(err.message);
  }
}

$("#sheet-body").addEventListener("input", (e) => {
  if (!workout || !e.target.closest("#wo")) return;
  if (e.target.id === "wo-notes") { workout.notes = e.target.value; return saveWorkout(); }
  if (e.target.id === "ml-desc") { workout.description = e.target.value; return saveWorkout(); }
  if (e.target.id === "ml-min") { workout.minutes = Number(e.target.value) || workout.minutes; return saveWorkout(); }
  if (e.target.matches("[data-wo-note]")) {
    workout.exercises[e.target.closest("[data-ex]").dataset.ex].note = e.target.value;
    return saveWorkout();
  }
  if (e.target.id === "wo-duration") { workout.duration = e.target.value.trim() || null; return saveWorkout(); }
  if (e.target.matches("[data-wo-name]")) {
    const g = e.target.closest("[data-gstart]");
    for (let i = Number(g.dataset.gstart); i <= Number(g.dataset.gend); i++) workout.routes[i].name = e.target.value;
    return saveWorkout();
  }
  const f = e.target.dataset.f, set = e.target.closest("[data-set]"), ex = e.target.closest("[data-ex]");
  if (!f || !set || !ex) return;
  const model = workout.exercises[ex.dataset.ex];
  model.sets[set.dataset.set][f] = e.target.value;
  // Uten å tegne på nytt (da mister feltet fokus): marker settet og oppdater de grå forslagene under
  ex.querySelectorAll("[data-set]").forEach((row) => {
    const j = Number(row.dataset.set);
    row.classList.toggle("done", setDone(model.sets[j]));
    row.querySelectorAll("[data-f]").forEach((i) => { i.placeholder = setPlaceholder(model, j, i.dataset.f); });
  });
  saveWorkout();
});

$("#sheet-body").addEventListener("click", (e) => {
  if (!workout || !e.target.closest("#wo")) return;
  if (workout.type === "vedlikehold" && nohangClick(e)) return;
  if (workout.type === "mølle" && molleClick(e)) return;
  const exEl = e.target.closest("[data-ex]"), ex = exEl && workout.exercises[exEl.dataset.ex];
  const quick = e.target.closest("[data-wo-quick]");
  if (quick) return addWorkoutExercise(quick.dataset.woQuick);
  const disc = e.target.closest("[data-wo-disc]"), focus = e.target.closest("[data-wo-focus]");
  const grade = e.target.closest("[data-wo-grade]"), route = e.target.closest("[data-route]"), group = e.target.closest("[data-gstart]");
  if (disc) {
    if (disc.dataset.woDisc !== workout.discipline && workout.routes.length
        && !confirm("Bytte disiplin? Rutene du har ført, fjernes.")) return;
    if (disc.dataset.woDisc !== workout.discipline) { workout.routes = []; workout.warmups = []; workout.focus = null; }
    workout.discipline = disc.dataset.woDisc;
  } else if (focus) {
    const next = workout.focus === focus.dataset.woFocus ? null : focus.dataset.woFocus;
    if (workout.discipline === "buldring" && isBoard("buldring", next) !== isBoard("buldring", workout.focus)
        && (workout.routes.length || (workout.warmups || []).length)) {
      if (!confirm("Brett og kommersiell har ulike grader. Bytte? Problemene du har ført, fjernes.")) return;
      workout.routes = []; workout.warmups = [];
    }
    workout.focus = next;
    if (STOT_FOCUSES.includes(next) && (workout.warmups || []).length) { // oppvarmingen blir vanlige ruter (ikke støt)
      workout.routes = [...workout.warmups.map((g) => ({ grade: g, topped: true })), ...workout.routes];
      workout.warmups = [];
    }
  } else if (grade) {
    if (workout.warm && !STOT_FOCUSES.includes(workout.focus)) (workout.warmups ??= []).push(grade.dataset.woGrade);
    else workout.routes.push({ grade: grade.dataset.woGrade, topped: true });
  } else if (route) { // trykk på en rute: toppet / ikke toppet
    const r = workout.routes[route.dataset.route];
    r.topped = !r.topped;
  } else if (group && e.target.closest("[data-wo-stot]")) { // støt på prosjektet (hele raden)
    const a = Number(group.dataset.gstart), b = Number(group.dataset.gend), on = !workout.routes[a].stot;
    const name = on ? workout.routes.slice(0, a).reverse().find((r) => r.stot && r.name)?.name : undefined;
    for (let i = a; i <= b; i++) { workout.routes[i].stot = on; if (name && !workout.routes[i].name) workout.routes[i].name = name; }
  } else if (group && e.target.closest("[data-wo-pump]")) { // lett → passe → pumpa → ikke satt
    const a = Number(group.dataset.gstart), b = Number(group.dataset.gend), cur = workout.routes[b].pump;
    for (let i = a; i <= b; i++) delete workout.routes[i].pump;
    const next = PUMPS[PUMPS.indexOf(cur) + 1];
    if (next) workout.routes[b].pump = next;
  } else if (group && e.target.closest("[data-wo-chain]")) {
    // Lenken: koble raden til raden over, eller dele den siste ruta ut av en gruppe igjen
    const a = Number(group.dataset.gstart), b = Number(group.dataset.gend);
    if (b > a) workout.routes[b].chain = false;
    else { workout.routes[a].chain = true; workout.routes[a].stot = workout.routes[a - 1].stot; } // runden er støt eller ikke
  } else if (group && e.target.closest("[data-wo-route-remove]")) { // ✕: fjern siste rute i raden
    const b = Number(group.dataset.gend);
    workout.routes.splice(b, 1);
    if (workout.routes[0]) workout.routes[0].chain = false; // første kan ikke være «på rad»
  }
  const warmDone = e.target.closest("[data-wo-warm-done]"), warmBack = e.target.closest("[data-wo-warm-back]");
  const warmPill = e.target.closest("[data-wo-warmup-i]");
  if (warmDone) workout.warm = false;
  else if (warmBack) workout.warm = true;
  else if (warmPill) { // var ikke oppvarming likevel: flyttes først i hoveddelen
    const [g] = workout.warmups.splice(Number(warmPill.dataset.woWarmupI), 1);
    workout.routes.unshift({ grade: g, topped: true });
    if (workout.routes[1]) workout.routes[1].chain = false;
  }
  if (disc || focus || grade || route || warmDone || warmBack || warmPill
      || (group && e.target.closest("[data-wo-chain], [data-wo-route-remove], [data-wo-pump], [data-wo-stot]"))) {
    saveWorkout();
    return rerenderWorkout();
  }
  if (e.target.closest("[data-wo-clock-toggle]")) { // valget huskes til neste økt
    storeSet("clockHidden", storeGet("clockHidden") === "1" ? null : "1");
    return rerenderWorkout();
  }
  if (e.target.closest("[data-wo-clock]")) {
    workout.clockFrom = Date.now();
    $("#wo-clock").textContent = clockText();
    return saveWorkout();
  }
  const rpe = e.target.closest("[data-wo-rpe]");
  if (rpe) {
    workout.rpe = Number(rpe.dataset.woRpe);
    $("#wo").querySelectorAll("[data-wo-rpe]").forEach((b) => b.classList.toggle("on", b === rpe));
    return saveWorkout();
  }
  if (e.target.closest("[data-wo-set-remove]")) {
    ex.sets.splice(Number(e.target.closest("[data-set]").dataset.set), 1);
  } else if (e.target.closest("[data-wo-add-set]")) {
    ex.sets.push(emptySet());
  } else if (e.target.closest("[data-wo-fill]")) { // settnummeret: bruk de grå tallene i feltene som er tomme
    const j = Number(e.target.closest("[data-set]").dataset.set), st = ex.sets[j];
    for (const f of [...(workout.type === "styrke" ? ["reps"] : []), "kg", ...(ex.sides ? ["kgL"] : [])]) {
      if (!filled(st[f])) st[f] = setHint(ex, j, f) || (workout.type === "fingerbrett" ? "0" : "");
    }
  } else if (e.target.closest("[data-wo-remove]")) {
    if (ex.sets.some(setDone) && !confirm(`Fjerne ${ex.name} fra økta?`)) return;
    workout.exercises.splice(Number(exEl.dataset.ex), 1);
  } else if (e.target.id === "wo-finish") {
    return finishWorkout();
  } else if (workout.editId && (e.target.id === "wo-cancel" || e.target.id === "wo-edit-more")) {
    const s = loggedSessions[workout.editId];
    endClimbEdit();
    return s ? (e.target.id === "wo-edit-more" ? editSession(s) : openEditSession(s.id)) : closeSheet();
  } else if (e.target.id === "wo-cancel") {
    if (!confirm("Avbryte økta? Det du har ført inn, blir slettet.")) return;
    nohangStop();
    molleStop();
    workout = null;
    saveWorkout();
    return closeSheet();
  } else return;
  saveWorkout();
  rerenderWorkout();
});

$("#sheet-body").addEventListener("submit", (e) => {
  if (e.target.id !== "wo-add-form") return;
  e.preventDefault();
  addWorkoutExercise($("#wo-add-input").value);
});

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-start-workout]");
  if (btn) { const p = planItems[btn.dataset.startWorkout]; if (p) startWorkout(p.type, p); }
  const molleBtn = e.target.closest("[data-start-molle]");
  if (molleBtn) { const p = planItems[molleBtn.dataset.startMolle]; if (p) startWorkout("mølle", p); }
  if (e.target.closest("#workout-resume")) openWorkout();
});

// Knapp i chatten mens en økt pågår
function renderResume() {
  const b = $("#workout-resume");
  if (!b) return;
  b.hidden = !workout;
  if (workout) {
    if (workout.type === "mølle") {
      const sec = workout.stage === "run" ? Math.floor(molleElapsed() / 1000) : 0;
      b.innerHTML = `<span><strong>Mølleøkt ${workout.stage === "run" ? (workout.running ? "pågår" : "på pause")
        : workout.stage === "done" ? "ferdig – ikke lagret" : "klar"}</strong>${
        sec ? ` · ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}` : ""}</span><span>Fortsett ›</span>`;
      return;
    }
    if (workout.type === "vedlikehold") {
      const st = workout.variant ? nohangState() : null;
      b.innerHTML = `<span><strong>No hangs ${!workout.variant ? "klar" : workout.running ? "pågår" : "på pause"}</strong>${st && st.phase !== "klar"
        ? ` · heng ${Math.min(st.i + 1, st.reps)} av ${st.reps}` : ""}</span><span>Fortsett ›</span>`;
      return;
    }
    const climb = workout.type === "klatring";
    const n = climb ? workout.routes.length : workout.exercises.reduce((a, ex) => a + ex.sets.filter(setDone).length, 0);
    const unit = climb ? (workout.discipline === "tau" ? "ruter" : "problemer") : "sett";
    b.innerHTML = `<span><strong>${esc(WORKOUT_TYPES[workout.type])} pågår</strong> · ${n} ${unit} ført</span><span>Fortsett ›</span>`;
  }
}
renderResume();
// Lastet appen på nytt midt i no hangs: hent oppsettet og la tidtakeren fortsette
if (workout?.type === "vedlikehold" && workout.variant) {
  api("/api/me").then((m) => { nohangSetup = m.nohang; }).catch(() => {});
  if (workout.running) setTimeout(nohangRun, 0);
}
if (workout?.type === "mølle" && workout.stage === "run" && workout.running) setTimeout(() => molleRun(), 0);

// ---------- Ark (glir opp fra bunnen) ----------

// onBack: gir arket en tilbakeknapp (undersider i profilen).
function openSheet(title, html, onBack = null) {
  $("#sheet-title").textContent = title;
  $("#sheet-back").hidden = !onBack;
  $("#sheet-back").onclick = onBack;
  $("#sheet-body").innerHTML = html;
  $("#sheet").hidden = false;
  fitNotes();
  $(".sheet-panel").scrollTop = 0;
}

function closeSheet() {
  if (workout?.editId) endClimbEdit();
  $("#sheet").hidden = true;
  profileUnlocked = false;
  // Skjermlåsen slippes når loggeren lukkes, med mindre en tidtaker går (no hangs, mølle)
  const timerRunning = workout?.running && (workout.type === "vedlikehold" || workout.type === "mølle");
  if (!timerRunning && nohangWake) { nohangWake.release?.().catch(() => {}); nohangWake = null; }
}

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

let showAllExercises = false;

document.addEventListener("click", async (e) => {
  if (e.target.closest("#show-all-ex")) {
    showAllExercises = !showAllExercises;
    return loadProgressList();
  }
  const pin = e.target.closest("[data-pin]");
  if (!pin) return;
  const icon = pin.classList.contains("star") ? pin : pin.querySelector(".star");
  const on = !pin.classList.contains("on");
  pin.classList.toggle("on", on);
  icon.classList.toggle("on", on);
  icon.textContent = on ? "★" : "☆";
  try {
    await api("/api/pinned", { method: "PUT", body: JSON.stringify({ name: pin.dataset.pin, pinned: on }) });
  } catch (err) { alert(err.message); }
  if ($("#view-progress").classList.contains("active")) loadProgressList();
});

async function loadProgressList() {
  const list = $("#progress-list");
  const [rows, climb, endu, load, tests, act, trk, rts] = await Promise.all(
    [api("/api/progress/overview"), api("/api/climbing"), api("/api/endurance"), api("/api/load"), api("/api/tests"),
     api("/api/activity"), api("/api/trackers"), api("/api/routes")]);
  trackerData = trk;
  routeData = rts;
  climbData = climb;
  enduranceData = endu;
  testData = tests;
  activityData = act;
  activityWeek = null;
  // Oversikten øverst, så øvelsene, testene og helt nederst knappen for en totalvurdering
  const climbHtml = activityCard() + loadCard(load) + climbingCards(climb) + routesCard() + enduranceCards(endu) + trackerCards();
  const assessBtn = `<button class="secondary" id="assess-btn">Be treneren om en totalvurdering</button>
    <button class="secondary" id="review-btn">Hva har funket?</button>`;
  if (!rows.length) {
    list.innerHTML = climbHtml + `<p class="hint">Ingen øvelser ennå. Logg en økt i chatten, så dukker progresjonen opp her.</p>`
      + testsCard(tests) + assessBtn;
    return;
  }
  // Bare stjernemerkede øvelser vises. Før noe er stjernemerket: øvelser gjort minst 2 ganger siste 6 uker.
  const anyPinned = rows.some((r) => r.pinned);
  const shown = rows.filter((r) => (anyPinned ? r.pinned : r.recent >= 2));
  const rest = rows.filter((r) => !shown.includes(r));
  const rowHtml = (r) => {
    let latest, delta = "";
    if (r.last) {
      const l = r.last;
      const reps = l.duration_s ? `${l.sets ? `${l.sets}×` : ""}${l.duration_s}s` : l.reps ? `× ${l.reps}` : "";
      latest = r.sides
        ? `H ${r.sides["høyre"] ?? "–"} · V ${r.sides["venstre"] ?? "–"} kg${r.weight_mode === "trukket" ? " trukket" : ""} · ${formatDate(r.last_date)}`
        : `${weightText(l.weight_kg, r.name, r.type, r.weight_mode)} ${reps} · ${formatDate(r.last_date)}`;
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
    return `<div class="progress-item"><button class="progress-row" data-exercise="${esc(r.name)}">
      <div class="info"><div class="name">${esc(r.name)}</div><div class="latest">${esc(latest)}</div></div>
      ${r.points.length ? sparkline(r.points) : ""}${delta}</button>
      <button class="star ${r.pinned ? "on" : ""}" data-pin="${esc(r.name)}" aria-label="${r.pinned ? "Fjern fra" : "Vis i"} Progresjon">${r.pinned ? "★" : "☆"}</button></div>`;
  };
  const groupedCard = (items) => `<div class="card">${byGroup(items).map(([g, r], _, all) =>
    `${all.length > 1 ? `<div class="ex-group">${esc(g)}</div>` : ""}${r.map(rowHtml).join("")}`).join("")}</div>`;
  list.innerHTML = climbHtml + `<h2 class="section-title">Øvelser</h2>
    ${shown.length ? groupedCard(shown)
      : `<p class="hint">Ingen øvelser valgt. Trykk ☆ på en øvelse under for å vise den her.</p>`}
    ${rest.length ? `<button class="link-btn show-all" id="show-all-ex">${showAllExercises ? "Skjul" : "Vis alle øvelser"} (${rest.length}) ${showAllExercises ? "‹" : "›"}</button>
      ${showAllExercises ? groupedCard(rest) : ""}` : ""}
`
    + testsCard(tests) + assessBtn;
}

// ---------- Aktivitet (Strava-aktig) ----------
// Én knapp per aktivitet. Grafen viser tid per uke; trykk eller dra i grafen for å velge uke,
// tallene for uka står over. «Statistikk» viser snitt per uke, i år og totalt.

let activityData = [];
let activityKey = null;
let activityWeek = null; // indeks i weeks; null = denne uka
const MONTHS = ["jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des"];

const hm = (m) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} t${m % 60 ? ` ${m % 60} min` : ""}`);
const kmText = (km) => `${String(km).replace(".", ",")} km`;
const hmText = (m) => `${Math.round(m).toLocaleString("no-NO")} m`;

function currentActivity() {
  if (!activityKey) { try { activityKey = localStorage.getItem("activity"); } catch { /* privat modus */ } }
  return activityData.find((a) => a.key === activityKey) || activityData[0];
}

// Tre tall for valgt uke, som i Strava
function activityStats(a, w) {
  const hasKm = a.distance && a.all.km > 0;
  const cols = [
    hasKm ? ["Distanse", kmText(w.km)] : ["Økter", w.sessions],
    ["Tid", hm(w.minutes)],
    a.distance ? ["Høydemeter", hmText(w.elevation_m)] : null,
  ].filter(Boolean);
  return `<div class="act-stats">${cols.map(([l, v]) =>
    `<div><div class="meta">${l}</div><div class="act-num">${esc(String(v))}</div></div>`).join("")}</div>`;
}

function activityChart(a, sel) {
  const W = 340, H = 170, L = 40, R = 10, T = 26, B = 22;
  const max = Math.max(...a.weeks.map((w) => w.minutes));
  const top = max <= 60 ? 60 : Math.ceil(max / 60) * 60;
  const n = a.weeks.length;
  const x = (i) => L + (i * (W - L - R)) / (n - 1);
  const y = (m) => T + (1 - m / top) * (H - T - B);
  const pts = a.weeks.map((w, i) => [x(i), y(w.minutes)]);
  const line = pts.map((p) => p.join(",")).join(" ");
  const area = `M${x(0)},${y(0)} L${line.replace(/ /g, " L")} L${x(n - 1)},${y(0)} Z`;
  const months = a.weeks.map((w, i) => {
    const d = new Date(w.week_start + "T12:00");
    return d.getDate() <= 7 ? `<text class="act-axis" x="${x(i)}" y="${H - 5}" text-anchor="middle">${MONTHS[d.getMonth()].toUpperCase()}</text>` : "";
  }).join("");
  const grid = a.weeks.map((_, i) => `<line class="act-grid" x1="${x(i)}" x2="${x(i)}" y1="${T}" y2="${y(0)}"/>`).join("");
  const yLabels = [0, top / 2, top].map((m) =>
    `<text class="act-axis" x="${L - 6}" y="${y(m) + 4}" text-anchor="end">${m ? hours(m) : "0"}</text>`).join("");
  const [sx, sy] = pts[sel];
  const labelX = Math.min(Math.max(sx, L + 24), W - 30);
  return `<svg class="act-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Tid per uke">
    <defs><linearGradient id="act-fill" x1="0" x2="0" y1="0" y2="1">
      <stop offset="0" style="stop-color:var(--c);stop-opacity:.35"/><stop offset="1" style="stop-color:var(--c);stop-opacity:.03"/>
    </linearGradient></defs>
    ${grid}<line class="act-grid base" x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}"/>
    ${yLabels}${months}
    <path d="${area}" fill="url(#act-fill)"/>
    <polyline class="act-line" points="${line}"/>
    <line class="act-sel" x1="${sx}" x2="${sx}" y1="${T - 4}" y2="${y(0)}"/>
    <text class="act-sel-label" x="${labelX}" y="${T - 10}" text-anchor="middle">${hm(a.weeks[sel].minutes)}</text>
    ${pts.map(([px, py], i) => i === sel
      ? `<circle class="act-halo" cx="${px}" cy="${py}" r="11"/><circle class="act-dot sel" cx="${px}" cy="${py}" r="5.5"/>`
      : `<circle class="act-dot" cx="${px}" cy="${py}" r="4"/>`).join("")}
  </svg>`;
}

// Løping: hardheten på de siste øktene som prikker (eldste først). Mål: ca. 80 % rolige.
function runSplitHtml(split) {
  if (!split?.length) return "";
  const count = (k) => split.filter((r) => r.intensity === k).length;
  const parts = [["rolig", "rolige"], ["moderat", "moderate"], ["hard", "harde"]]
    .map(([one, many]) => [one, count(one), count(one) === 1 ? one : many]).filter(([, n]) => n);
  return `<div class="run-split"><div class="run-split-head"><strong>Siste ${split.length} økter</strong><span class="meta">mål: ca. 80 % rolige</span></div>
    <div class="run-dots" aria-hidden="true">${split.map((r) => `<i class="run-${r.intensity}"></i>`).join("")}</div>
    <div class="run-legend">${parts.map(([k, n, t]) => `<span><i class="run-${k}"></i>${n} ${t}</span>`).join("")}</div></div>`;
}

function activityInner() {
  const a = currentActivity();
  const sel = activityWeek ?? a.weeks.length - 1;
  const w = a.weeks[sel];
  return `<div class="act-chips">${activityData.map((x) =>
      `<button class="act-chip act-${x.key}${x.key === a.key ? " on" : ""}" data-activity="${x.key}">${esc(x.title)}</button>`).join("")}</div>
    <div class="act-body act-${a.key}">
      <div class="act-week">${sel === a.weeks.length - 1 ? "Denne uka" : `Uke ${isoWeek(new Date(w.week_start + "T12:00"))}`}</div>
      ${activityStats(a, w)}
      ${activityChart(a, sel)}
      ${runSplitHtml(a.split)}
      <button class="link-btn act-more" data-activity-stats>Statistikk ›</button>
    </div>`;
}

function activityCard() {
  if (!activityData.length) return "";
  return `<div class="card act-card" id="activity-card">${activityInner()}</div>`;
}

function renderActivity() {
  const card = $("#activity-card");
  if (card) card.innerHTML = activityInner();
}

function openActivityStats() {
  const a = currentActivity();
  const row = (l, v) => `<div class="stat-row"><span>${l}</span><strong>${esc(String(v))}</strong></div>`;
  const block = (title, s, extra = "") => `<div class="stat-head">${title}</div>${row("Økter", s.sessions)
    }${row("Tid", hm(s.minutes))}${a.distance && s.km ? row("Distanse", kmText(s.km)) : ""}${
    a.distance ? row("Høydemeter", hmText(s.elevation_m)) : ""}${extra}`;
  const avg = a.average;
  const since = new Date(a.all.since + "T12:00");
  openSheet(a.title, `<div class="card stat-card">
    <div class="stat-head">Snitt per uke <span>siste ${avg.weeks} uker</span></div>
    ${row("Økter", String(avg.sessions).replace(".", ","))}${row("Tid", hm(avg.minutes))}
    ${a.distance && avg.km ? row("Distanse", kmText(avg.km)) : ""}${a.distance ? row("Høydemeter", hmText(avg.elevation_m)) : ""}
    ${block(`I år <span>${new Date().getFullYear()}</span>`, a.year)}
    ${block(`Totalt <span>siden ${MONTHS[since.getMonth()]} ${since.getFullYear()}</span>`, a.all)}
  </div>`);
}

document.addEventListener("click", (e) => {
  const chip = e.target.closest("[data-activity]");
  if (chip) {
    activityKey = chip.dataset.activity;
    activityWeek = null;
    try { localStorage.setItem("activity", activityKey); } catch { /* privat modus */ }
    renderActivity();
    chip.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  } else if (e.target.closest("[data-activity-stats]")) {
    openActivityStats();
  }
});

// Trykk eller dra i grafen for å velge uke
function pickWeek(e) {
  const svg = e.target.closest?.(".act-chart");
  if (!svg) return;
  const a = currentActivity();
  const r = svg.getBoundingClientRect();
  const vx = ((e.clientX - r.left) / r.width) * 340;
  const i = Math.round(((vx - 40) / (340 - 50)) * (a.weeks.length - 1));
  const sel = Math.max(0, Math.min(a.weeks.length - 1, i));
  if (sel !== (activityWeek ?? a.weeks.length - 1)) { activityWeek = sel; renderActivity(); }
}
let draggingChart = false;
document.addEventListener("pointerdown", (e) => {
  if (e.target.closest?.(".act-chart")) { draggingChart = true; pickWeek(e); }
});
document.addEventListener("pointermove", (e) => {
  if (draggingChart) pickWeek({ clientX: e.clientX, target: $("#activity-card .act-chart") });
});
["pointerup", "pointercancel"].forEach((t) => document.addEventListener(t, () => { draggingChart = false; }));

// ---------- Belastning (RPE × minutter) ----------
// Siste 7 dager mot snitt per 7 dager de siste 4 ukene. Over ~1,3 = brå økning, over ~1,5 = økt skaderisiko.

// Belastningen vises per 7 dager som ender i dag: søylene merkes med siste dag i perioden (2.12)
const shortDay = (iso) => `${Number(iso.slice(8))}.${Number(iso.slice(5, 7))}`;
function loadStatus(ratio) {
  if (ratio == null) return { cls: "", text: "For lite historikk til å sammenligne ennå" };
  if (ratio > 1.5) return { cls: "warn", text: "Mye høyere enn vanlig – ta det roligere" };
  if (ratio > 1.3) return { cls: "caution", text: "Brå økning – vær obs" };
  if (ratio < 0.8) return { cls: "", text: "Lavere enn vanlig" };
  return { cls: "ok", text: "Jevn belastning" };
}

// Totalt og fingre som to grafer du bytter mellom, med samme knapper som aktivitetsboksen.
// Søylene er belastning per 7 dager (siste = de siste 7 dagene); den stiplede linja er snittet per 7 dager
// de siste 4 ukene, altså det tallet øverst sammenlignes med.
let loadData = null;
let loadKind = "total";
const LOAD_KINDS = { total: "Totalt", finger: "Fingre" };

// Søyler per uke med en diskret y-akse (samme stil som aktivitetsgrafen). integer: antall (0, 1, 2 …).
function niceTop(max, integer) {
  if (integer) return Math.max(2, Math.ceil(max / 2) * 2); // partall, så midten blir et helt tall
  const p = 10 ** Math.floor(Math.log10(max)), f = max / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

function loadBars(weeks, valueOf, avg, integer = false, avgLabel = "snitt per 7 dager de siste 4 ukene") {
  const W = 320, H = 130, B = 18, T = 8, L = 34;
  const top = niceTop(Math.max(1, avg || 0, ...weeks.map(valueOf)), integer);
  const slot = (W - L) / weeks.length, bw = slot * 0.6;
  const y = (v) => H - B - (v / top) * (H - B - T);
  const fmt = (v) => Math.round(v).toLocaleString("no-NO");
  const short = (v) => (v >= 1000 ? `${String(v / 1000).replace(".", ",")}k` : fmt(v)); // 10 000 → 10k på aksen
  const axis = [0, top / 2, top].map((v) => `<line class="act-grid${v ? "" : " base"}" x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/>
    <text class="act-axis" x="${L - 6}" y="${y(v) + 3.5}" text-anchor="end">${short(v)}</text>`).join("");
  const bars = weeks.map((w, i) => {
    const v = valueOf(w), x = L + i * slot + (slot - bw) / 2, last = i === weeks.length - 1;
    const h = Math.max(v ? 2 : 0, H - B - y(v));
    return `<rect class="load-bar${last ? " now" : ""}" x="${x}" y="${H - B - h}" width="${bw}" height="${h}" rx="4"><title>${fmt(v)}</title></rect>
      <text class="act-axis" x="${x + bw / 2}" y="${H - 4}" text-anchor="middle">${w.week_end ? (last ? "nå" : shortDay(w.week_end)) : isoWeek(new Date(w.week_start + "T12:00"))}</text>`;
  }).join("");
  // Snittlinja forklares under grafen, så merket aldri kolliderer med søylene
  const avgLine = avg ? `<line class="load-avg" x1="${L}" x2="${W}" y1="${y(avg)}" y2="${y(avg)}"/>` : "";
  return `<svg class="bars" viewBox="0 0 ${W} ${H}" role="img" aria-label="Per uke">${axis}${bars}${avgLine}</svg>`
    + (avg ? `<div class="load-legend"><svg viewBox="0 0 18 4"><line class="load-avg" x1="0" x2="18" y1="2" y2="2"/></svg>${esc(avgLabel)}</div>` : "");
}

function loadInner() {
  const l = loadData, d = l[loadKind], st = loadStatus(d.ratio);
  const valueOf = loadKind === "finger" ? (w) => w.finger : (w) => w.finger + w.other;
  return `<div class="act-chips">${Object.entries(LOAD_KINDS).map(([k, t]) =>
      `<button class="act-chip load-${k}${k === loadKind ? " on" : ""}" data-load-kind="${k}">${t}</button>`).join("")}</div>
    <div class="load-${loadKind}">
      <div class="meta">Siste 7 dager · RPE × minutter</div>
      <div class="load-head"><span class="act-num">${Math.round(d.acute).toLocaleString("no-NO")}</span>
        ${d.ratio != null ? `<span class="ratio ${st.cls}">×${d.ratio.toFixed(1).replace(".", ",")}</span>` : ""}</div>
      <div class="meta load-status">${st.text}</div>
      ${loadBars(l.weeks, valueOf, d.chronic)}
    </div>`;
}

function loadCard(l) {
  if (!l.weeks.some((w) => w.finger || w.other)) return "";
  loadData = l;
  return `<div class="card" id="load-card">
    <div class="session-head"><span class="tag">belastning</span></div>${loadInner()}</div>`;
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-load-kind]");
  if (!btn) return;
  loadKind = btn.dataset.loadKind;
  const card = $("#load-card");
  if (card) card.innerHTML = `<div class="session-head"><span class="tag">belastning</span></div>${loadInner()}`;
});

// ---------- Klatring, kondisjon og mobilitet ----------
// Hvert kort har tre kategorier fra hard til lett, vist i tre nyanser av kortets farge.

let climbData = null;
let enduranceData = null;
// Fargenavn → farge for prikkene i buldregrafen. Fargene på senteret står under Profil → Senter og utstyr.
const COLOR_HEX = { hvit: "#ffffff", grønn: "#3f9b5a", blå: "#3a74c4", gul: "#e6c229", rød: "#d0433a",
  svart: "#1d1f1c", oransje: "#e8833a", lilla: "#8a5cc4", rosa: "#e57fae", grå: "#9a9d95", brun: "#8a5a3a",
  turkis: "#2fb3b3", lyseblå: "#7fb8e6", mørkeblå: "#26457a", lysegrønn: "#8fcf7a", mørkegrønn: "#2a6b3d" };
const colorOf = (name) => COLOR_HEX[name] || "#9a9d95";
const hours = (m) => `${(m / 60).toFixed(1).replace(/\.0$/, "").replace(".", ",")} t`;

// Stablede søyler per uke. cats er sortert fra hard (mørk, nederst) til lett (lys, øverst).
function stackedBars(weeks, valueOf, cats, classOf, unit = " min", H = 96) {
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
        return h > 0 ? `<rect class="${classOf(c)}" x="${x}" y="${y}" width="${bw}" height="${h}" rx="2"><title>${valueOf(w)[c]}${unit}</title></rect>` : "";
      }).join("");
      return segs + `<text x="${x + bw / 2}" y="${H - 3}" text-anchor="middle">${isoWeek(new Date(w.week_start + "T12:00"))}</text>`;
    }).join("")}
  </svg>`;
}

function minutesText(minutes, labels) {
  return Object.entries(minutes).filter(([, m]) => m).map(([c, m]) => `${labels[c].toLowerCase()} ${hours(m)}`).join(" · ");
}

// Klatring: tau og buldring i samme kort. Tau fordelt på type, buldring som én del –
// det er sjelden nok til at typen ikke trengs. Hver del har sin egen farge.
const CLIMB_CATS = ["prosjekt", "utholdenhet", "volum", "buldring"];
const CLIMB_PARTS = { prosjekt: "Prosjekt", utholdenhet: "Utholdenhet", volum: "Volum", buldring: "Buldring" };
const climbClass = (c) => `climb-${c}`; // fire egne farger (style.css)
const climbWeekMinutes = (c, i) => ({ ...c.tau.weeks[i].minutes,
  buldring: Object.values(c.buldring.weeks[i].minutes).reduce((a, b) => a + b, 0) });

function climbBars(c, H) {
  const weeks = c.tau.weeks.map((w, i) => ({ ...w, minutes: climbWeekMinutes(c, i) }));
  return stackedBars(weeks, (w) => w.minutes, CLIMB_CATS, climbClass, " min", H) +
    `<div class="legend">${CLIMB_CATS.map((k) => `<span><i class="sw ${climbClass(k)}"></i>${CLIMB_PARTS[k]}</span>`).join("")}</div>`;
}

function climbingCards(c) {
  const t = c.tau.summary, b = c.buldring.summary;
  if (!t.sessions && !b.sessions && !c.tau.weeks.some((w) => Object.values(w.minutes).some(Boolean))
      && !c.buldring.weeks.some((w) => Object.values(w.minutes).some(Boolean))) {
    return `<div class="card"><span class="tag">klatring</span>
      <p class="hint" style="margin:8px 0 0">Ingen klatreøkter ennå. Skriv f.eks. «tau 2 t, prosjekterte 7c, toppet 7b».</p></div>`;
  }
  const n = t.sessions + b.sessions;
  const minutes = { ...t.minutes, buldring: Object.values(b.minutes).reduce((a, x) => a + x, 0) };
  const total = Object.values(minutes).reduce((a, x) => a + x, 0);
  return `<div class="card">
    <div class="session-head"><span class="tag">klatring</span><span class="meta">siste 4 uker</span></div>
    <div class="climb-total">${n} økt${n === 1 ? "" : "er"} · ${hours(total)}</div>
    <div class="meta">${esc(minutesText(minutes, CLIMB_PARTS))}</div>
    ${climbBars(c)}
  </div>`;
}


// ---------- Ruter (inne) ----------
// Fra klatreloggeren, én type om gangen (flisene øverst velger). Prosjekt: én rad per grad (tyngst øverst), mørk
// del toppet, lys ikke toppet. Utholdenhet/volum: rutenett med runder. Ute føres i 8a.nu.
let routeData = null, routeDisc = null, routeFocus = null, routePeriod = 30;
const ROUTE_FOCUSES = {
  tau: [["prosjekt", "Prosjekt", "prosjekt"], ["utholdenhet", "Utholdenhet", "utholdenhet"], ["volum", "Volum", "volum"]],
  buldring: [["kommersiell", "Kommersiell", "prosjekt"], ["brett", "Brett", "utholdenhet"]],
};
const ROUTE_PERIODS = [[30, "30 dager"], [90, "3 måneder"], [365, "i år"]];

// Runder: ruter gjort på rad (lenket i loggeren) i samme økt. groupsOf gir alle grupper (også enkeltruter),
// roundsOf bare de med minst to ruter.
function groupsOf(list) {
  const groups = [];
  for (const r of list) {
    const prev = groups.at(-1);
    if (r.chain && prev && prev[0].session === r.session) prev.push(r); else groups.push([r]);
  }
  return groups;
}
const roundsOf = (list) => groupsOf(list).filter((g) => g.length > 1);

function routeOrder(disc, focus) {
  return disc === "tau" ? ROUTE_GRADES : isBoard(disc, focus) ? BOARD_GRADES : (routeData.boulder_colors || []);
}

// Beste hele runde: det som ble toppet på rad fra starten av hver runde; hardeste rute avgjør, så lengden
// (samme regel som tittelen i loggen: 6b+ → 6b, eller 6c+ når neste i runden ikke ble toppet)
function bestRound(list, rank) {
  let best = [];
  for (const g of groupsOf(list)) {
    const done = [];
    for (const r of g) { if (!r.topped) break; done.push(r); }
    const score = (x) => [Math.max(...x.map((r) => rank(r.grade))), x.length];
    if (done.length && (!best.length || score(done)[0] > score(best)[0]
        || (score(done)[0] === score(best)[0] && done.length > best.length))) best = done;
  }
  return best;
}

function routesInner() {
  const all = routeData.routes, discs = ["tau", "buldring"].filter((d) => all.some((r) => r.discipline === d));
  routeDisc = discs.includes(routeDisc) ? routeDisc : discs[0];
  const from = isoDate(addDays(new Date(), -routePeriod + 1));
  // Volum teller bare runder der du har markert hvor pumpa du ble
  const inPeriod = groupsOf(all.filter((r) => r.discipline === routeDisc && r.date >= from))
    .filter((g) => g[0].focus !== "volum" || pumpOf(g)).flat();
  const focuses = ROUTE_FOCUSES[routeDisc];
  const rankIn = (focus) => { const order = routeOrder(routeDisc, focus); return (g) => order.indexOf(g); };
  // Alltid én type valgt (å slå dem sammen gir lite mening): standard er typen du klatret sist
  if (!focuses.some(([k]) => k === routeFocus)) {
    const last = [...all].reverse().find((r) => r.discipline === routeDisc && focuses.some(([k]) => k === r.focus));
    routeFocus = last ? last.focus : focuses[0][0];
  }
  const shown = inPeriod.filter((r) => r.focus === routeFocus);
  const rank = rankIn(routeFocus);
  const labelIn = (focus) => (g) => usesColors(routeDisc, focus)
    ? `<i class="grade-dot boulder ${["hvit", "svart"].includes(g) ? "edge" : ""}" style="background:${esc(colorOf(g))}"></i>${esc(g)}` : esc(g);
  const gradeLabel = labelIn(routeFocus);

  // Flisene: hardeste toppede (prosjekt, buldring), beste hele runde (utholdenhet), meter klatret (volum)
  const tiles = focuses.map(([key, label, color]) => {
    const list = inPeriod.filter((r) => r.focus === key), rk = rankIn(key), lb = labelIn(key);
    const hardest = list.filter((r) => r.topped).map((r) => r.grade).sort((a, b) => rk(b) - rk(a))[0];
    const round = key === "utholdenhet" ? bestRound(list, rk) : [];
    // Prosjekt: tyngste grad du har prøvd, med antall forsøk til den er toppet
    const project = key === "prosjekt" ? list.map((r) => r.grade).sort((a, b) => rk(b) - rk(a))[0] : null;
    const projectSent = project && list.some((r) => r.grade === project && r.topped);
    const best = key === "volum" ? (list.length ? metersText(list.length * ROUTE_M) : null)
      : key === "utholdenhet" ? (round.length ? round.map((r) => lb(r.grade)).join(" → ") : null)
      : project ? lb(project) : hardest ? lb(hardest) : null;
    return `<button type="button" class="rt-tile climbvar-${color}${routeFocus === key ? " on" : ""}${list.length ? "" : " empty"}" data-rt-focus="${key}">
      <span class="rt-tile-label">${label}</span><strong class="${round.length > 1 ? "rt-combo-best" : ""}">${best || "–"}</strong>
      <span class="rt-tile-n">${project ? (projectSent ? "toppet ✓" : `${list.filter((r) => r.grade === project).length} forsøk`)
        : key === "volum" && list.length ? `${list.length} ruter` : list.length ? `${groupsOf(list).length} ${routeDisc === "buldring" ? (groupsOf(list).length === 1 ? "problem" : "problemer") : (groupsOf(list).length === 1 ? "rute" : "ruter")}` : "ingen"}</span></button>`;
  }).join("");

  // Grader med data, tyngst øverst
  const grades = [...new Set(shown.map((r) => r.grade))].sort((a, b) => rank(b) - rank(a));
  const max = Math.max(1, ...grades.map((g) => shown.filter((r) => r.grade === g).length));
  const rows = grades.map((g) => {
    const at = shown.filter((r) => r.grade === g), topped = at.filter((r) => r.topped);
    const parts = [[focuses.find(([k]) => k === routeFocus)[2], topped.length]];
    const seg = (cls, n) => n ? `<i class="rt-seg ${cls}" style="width:${(n / max) * 100}%"></i>` : "";
    return `<div class="rt-row" title="${esc(g)}: ${topped.length} av ${at.length} toppet">
      <span class="rt-grade">${gradeLabel(g)}</span>
      <span class="rt-track">${parts.map(([c, n]) => seg(`climbvar-${c}`, n)).join("")}${seg("rt-miss", at.length - topped.length)}</span>
      <span class="rt-n">${topped.length}/${at.length}</span></div>`;
  }).join("");

  return `<div class="session-head"><span class="tag">ruter inne</span>
      <button type="button" class="link-btn rt-period" data-rt-period>${ROUTE_PERIODS.find(([d]) => d === routePeriod)[1]} ▾</button></div>
    ${discs.length > 1 ? `<div class="act-chips">${discs.map((d) =>
      `<button class="act-chip rt-disc${d === routeDisc ? " on" : ""}" data-rt-disc="${d}">${d === "tau" ? "Tau" : "Buldring"}</button>`).join("")}</div>` : ""}
    <div class="rt-tiles" style="grid-template-columns:repeat(${focuses.length}, 1fr)">${tiles}</div>
    ${rows && routeFocus === "volum" ? volumeView(shown, rank)
      : rows && routeFocus === "utholdenhet" ? enduranceView(shown) + roundGrid(shown, rank, false)
      : rows ? `${routeFocus === "prosjekt" ? projectsView(shown, rank) : ""}<div class="rt-bars">${rows}</div>
      <div class="load-legend rt-legend"><span class="rt-key rt-key-sent"></span>toppet
        <span class="rt-key rt-key-miss"></span>ikke toppet</div>`
      : routeFocus === "volum" ? `<p class="hint rt-empty">Ingen volumruter med pump markert de siste ${ROUTE_PERIODS.find(([d]) => d === routePeriod)[1].replace("i år", "12 månedene")}.</p>`
      : `<p class="hint rt-empty">Ingen ${focuses.find(([k]) => k === routeFocus)[1].toLowerCase()}-${routeDisc === "buldring" ? "problemer" : "ruter"} de siste ${ROUTE_PERIODS.find(([d]) => d === routePeriod)[1].replace("i år", "12 månedene")}.</p>`}`;
}

// Prosjektene med navn: grad, forsøk over hvor mange økter, og når det ble toppet. Sist prøvd øverst.
function projectsView(list, rank) {
  const names = [...new Set(list.filter((r) => r.name).reverse().map((r) => r.name))];
  if (!names.length) return "";
  return `<div class="vol-sub">Prosjekter</div><div class="rt-projects">${names.map((n) => {
    const tries = list.filter((r) => r.name === n), sent = tries.find((r) => r.topped);
    const grade = tries.map((r) => r.grade).sort((a, b) => rank(b) - rank(a))[0];
    const sessions = new Set(tries.map((r) => r.session)).size;
    const upTo = sent ? tries.indexOf(sent) + 1 : tries.length;
    return `<div class="rt-project${sent ? " sent" : ""}"><span class="rt-project-name">${esc(n)}</span>
      <span class="rt-project-grade">${esc(grade)}</span>
      <span class="meta">${sent ? `toppet ${esc(shortDay(sent.date))} · ` : ""}${upTo} forsøk · ${sessions} ${sessions === 1 ? "økt" : "økter"}</span></div>`;
  }).join("")}</div>`;
}

const metersText = (m) => m >= 1000 ? `${(m / 1000).toFixed(1).replace(".", ",")} km` : `${m} m`;

// Runder i et rutenett: rader = runder med 1, 2, 3 … ruter på rad (lengst øverst), kolonner = tyngste grad i
// runden, tallet = hvor mange (utholdenhet: fullført/forsøkt). Volum: fargen er hvor pumpa du ble. Stiplet = ingen fullført.
const pumpOf = (g) => g.find((r) => r.pump)?.pump;
function roundGrid(list, rank, pumped = true) {
  const groups = groupsOf(list);
  const top = (g) => g.map((r) => r.grade).sort((a, b) => rank(b) - rank(a))[0];
  const lens = [...new Set(groups.map((g) => g.length))].sort((a, b) => b - a);
  const grades = [...new Set(groups.map(top))].sort((a, b) => rank(a) - rank(b));
  const cell = (len, grade) => {
    const gs = groups.filter((g) => g.length === len && top(g) === grade);
    if (!gs.length) return `<span class="vg-cell"></span>`;
    const done = gs.filter((g) => g.every((r) => r.topped));
    const pumps = pumped ? done.map(pumpOf).filter(Boolean) : [];
    const pump = pumps.includes("pumpa") ? "pumpa" : pumps.includes("passe") ? "passe" : pumps.length ? "lett" : null;
    return `<span class="vg-cell on${pump ? ` pump-${pump}` : pumped ? "" : " vg-done"}${done.length ? "" : " miss"}"
      title="${len} på rad, tyngst ${esc(grade)}: ${done.length} av ${gs.length} fullført${pumps.length ? ` (${pumps.join(", ")})` : ""}">${pumped ? gs.length : `${done.length}/${gs.length}`}</span>`;
  };
  return `<div class="vol-sub">Runder: lengde og tyngste grad</div>
    <div class="vg" style="--cols:${grades.length}">
    ${lens.map((len) => `<span class="vg-len">${len === 1 ? "enkelt" : `${len} på rad`}</span>${grades.map((g) => cell(len, g)).join("")}`).join("")}
    <span></span>${grades.map((g) => `<span class="vg-grade">${esc(g)}</span>`).join("")}</div>
    <div class="load-legend rt-legend vg-legend">${(pumped ? [[" pump-lett", "lett"], [" pump-passe", "passe"], [" pump-pumpa", "pumpa"]]
      : [[" vg-done", "fullført"]]).concat([[" vg-miss", "ikke fullført"]]).map(([c, l]) => `<span><i class="rt-key vg-key${c}"></i>${l}</span>`).join("")}</div>`;
}
const volStat = (v, l) => `<div class="vol-stat"><strong>${v}</strong><span>${l}</span></div>`;

// Volum (aerob kapasitet): hvilken lengde og grad som passer, og hvor mye. Økter, meter per økt og rutenettet.
function volumeView(list, rank) {
  const sessions = new Set(list.map((r) => r.session)).size;
  return `<div class="vol-stats vol-stats-2">${volStat(sessions, sessions === 1 ? "økt" : "økter")}
      ${volStat(`${Math.round((list.length * ROUTE_M) / Math.max(1, sessions))} m`, `per økt · ${Math.round(list.length / Math.max(1, sessions))} ruter`)}</div>
    ${roundGrid(list, rank)}`;
}

// Utholdenhet: det samme rutenettet, med økter, runder per økt og hvor mange runder som ble fullført
function enduranceView(list) {
  const groups = groupsOf(list), rounds = groups.filter((g) => g.length > 1);
  const sessions = new Set(list.map((r) => r.session)).size;
  const done = rounds.filter((g) => g.every((r) => r.topped)).length;
  return `<div class="vol-stats">${volStat(sessions, sessions === 1 ? "økt" : "økter")}
      ${volStat(num(Math.round((rounds.length / Math.max(1, sessions)) * 10) / 10), "runder per økt")}
      ${volStat(`${done} av ${rounds.length}`, "runder fullført")}</div>`;
}

function routesCard() {
  if (!routeData?.routes?.length) return "";
  return `<div class="card" id="routes-card">${routesInner()}</div>`;
}

document.addEventListener("click", (e) => {
  const card = e.target.closest("#routes-card");
  if (!card) return;
  const focus = e.target.closest("[data-rt-focus]"), disc = e.target.closest("[data-rt-disc]");
  if (focus) routeFocus = focus.dataset.rtFocus;
  else if (disc) { routeDisc = disc.dataset.rtDisc; routeFocus = null; }
  else if (e.target.closest("[data-rt-period]")) {
    const i = ROUTE_PERIODS.findIndex(([d]) => d === routePeriod);
    routePeriod = ROUTE_PERIODS[(i + 1) % ROUTE_PERIODS.length][0];
  } else return;
  card.innerHTML = routesInner();
  // iPhone kan plassere faste elementer (menyen) feil når høyden endres mens du er scrollet; et lite «dytt»
  // får nettleseren til å regne ut posisjonene på nytt
  requestAnimationFrame(() => window.scrollTo(window.scrollX, window.scrollY));
});

// Fingre: fingerbrett (lifts, max hangs) og no hangs, to grafer du bytter mellom. Begge viser hvor
// ofte per uke – vekta følges per øvelse og i testene. Kortet vises når minst én av dem er logget.
let fingerData = null;
let fingerKind = "total";
const FINGER_TARGET = 6; // mål: 6–8 økter i uka som belaster fingrene (senene svarer best på hyppig belastning)
const FINGER_KINDS = {
  total: { label: "Totalt", count: (w) => w.finger_total_count, n: (s) => s.finger_total, last: (s) => s.finger_total_last,
           unit: ["økt", "økter"] },
  board: { label: "Fingerbrett", count: (w) => w.finger_count, n: (s) => s.finger_sessions, last: (s) => s.finger_last,
           unit: ["økt", "økter"] },
  nohang: { label: "No hangs", count: (w) => w.maintenance_count, n: (s) => s.maintenance_count, last: (s) => s.maintenance_last,
            unit: ["økt", "økter"] },
};

// Tallet øverst er denne uka (det du kan gjøre noe med); søylene viser ukene bak
function fingerInner() {
  const e = fingerData, k = FINGER_KINDS[fingerKind], s = e.summary, n = k.count(e.weeks.at(-1)) || 0;
  return `<div class="session-head"><span class="tag">fingre</span></div>
    <div class="act-chips">${Object.entries(FINGER_KINDS).map(([key, v]) =>
      `<button class="act-chip finger-${key}${key === fingerKind ? " on" : ""}" data-finger-kind="${key}">${v.label}</button>`).join("")}</div>
    <div class="finger-${fingerKind}">
      <div class="meta">Denne uka</div>
      <div class="load-head"><span class="act-num">${n} ${k.unit[n === 1 ? 0 : 1]}</span></div>
      ${fingerKind === "total" ? "" : `<div class="meta load-status">${k.last(s) ? `Sist ${esc(formatDate(k.last(s)))}` : "Ingen de siste 4 ukene"}</div>`}
      ${fingerKind === "total" ? loadBars(e.weeks, k.count, FINGER_TARGET, true, `mål: ${FINGER_TARGET}–8 økter i uka`)
        : loadBars(e.weeks, k.count, null, true)}
    </div>`;
}

function enduranceCards(e) {
  const s = e.summary;
  const has = s.finger_total || e.weeks.some((w) => w.finger_total_count);
  if (!has) return "";
  fingerData = e;
  // Har det valgte ingen økter (fingerbrett eller no hangs), vis totalen
  if (!e.weeks.some((w) => FINGER_KINDS[fingerKind].count(w))) fingerKind = "total";
  return `<div class="card" id="finger-card">${fingerInner()}</div>`;
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-finger-kind]");
  if (!btn) return;
  fingerKind = btn.dataset.fingerKind;
  $("#finger-card").innerHTML = fingerInner();
});

// ---------- Egne målinger ----------
// Settes opp av treneren når noen ber om det (f.eks. falltrening). Ett kort per måling, med en knapp
// per felt; søylene er siste 8 uker, slått sammen per uke slik feltet sier (sum, snitt eller maks).

let trackerData = [];
const trackerField = {}; // måling-id -> valgt felt

function trackerWeeks(t, i) {
  const monday = mondayOf(new Date());
  return [...Array(8).keys()].map((n) => {
    const start = isoDate(addDays(monday, (n - 7) * 7)), end = isoDate(addDays(monday, (n - 7) * 7 + 6));
    const vals = t.entries.filter((e) => e.date >= start && e.date <= end).map((e) => e.values[i]).filter((v) => v != null);
    const agg = t.fields[i].agg;
    const v = !vals.length ? 0 : agg === "sum" ? vals.reduce((a, b) => a + b, 0)
      : agg === "maks" ? Math.max(...vals) : vals.reduce((a, b) => a + b, 0) / vals.length;
    return { week_start: start, v: Math.round(v * 10) / 10 };
  });
}

function trackerInner(t) {
  const i = trackerField[t.id] ?? 0, f = t.fields[i];
  const last = [...t.entries].reverse().find((e) => e.values[i] != null);
  const weeks = trackerWeeks(t, i);
  const unit = f.unit && f.unit !== "1–10" ? ` ${f.unit}` : "";
  const aggText = { sum: "per uke", snitt: "snitt per uke", maks: "største per uke" }[f.agg];
  return `<div class="session-head"><span class="tag">${esc(t.name.toLowerCase())}</span></div>
    ${t.fields.length > 1 ? `<div class="act-chips">${t.fields.map((x, j) =>
      `<button class="act-chip tracker${j === i ? " on" : ""}" data-tracker="${t.id}" data-tracker-field="${j}">${esc(x.label)}</button>`).join("")}</div>` : ""}
    <div class="tracker">
      <div class="meta">Sist registrert</div>
      <div class="load-head"><span class="act-num">${last ? `${num(last.values[i])}${esc(unit)}` : "–"}</span>
        ${f.unit === "1–10" && last ? `<span class="meta">av 10</span>` : ""}</div>
      <div class="meta load-status">${last ? esc(formatDate(last.date)) : "Ingen registreringer ennå – fortell treneren etter økta"}</div>
      ${loadBars(weeks, (w) => w.v, null, f.agg === "sum")}
      <div class="load-legend">${esc(f.label)}, ${aggText}</div>
    </div>`;
}

function trackerCards() {
  return trackerData.map((t) => `<div class="card" id="tracker-${t.id}">${trackerInner(t)}</div>`).join("");
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-tracker-field]");
  if (!btn) return;
  const t = trackerData.find((x) => x.id === Number(btn.dataset.tracker));
  if (!t) return;
  trackerField[t.id] = Number(btn.dataset.trackerField);
  $(`#tracker-${t.id}`).innerHTML = trackerInner(t);
});

// ---------- Tester (testbatteriet) ----------
// Få, standardiserte tester hver 6.–8. uke. Styrke vises i % av kroppsvekt og hvilken buldregrad
// klatrere med den styrken typisk har. Vurderingen gjør treneren.

let testData = null;

const num = (n) => String(Math.round(n * 100) / 100).replace(".", ","); // 42,5

function testValue(t, r) {
  if (t.kind === "hr") return `${r.result} slag/min`;
  if (r.right_kg != null && r.left_kg != null) return `H ${num(r.right_kg)} · V ${num(r.left_kg)} kg`;
  const v = num(r.result);
  return t.kind === "added" ? `${r.result >= 0 ? "+" : ""}${v} kg` : `${v} kg`;
}

function testsCard(tests) {
  const done = tests.filter((t) => t.results.length);
  if (!done.length) {
    return `<div class="card"><span class="tag">tester</span>
      <p class="hint" style="margin:8px 0 0">Ingen tester ennå. Max hang, half crimp og drag per hånd, pull-up, kritisk kraft og mølletest
      hver 6.–8. uke gjør at treneren kan si hva du er sterk og svak på for graden din.
      Si f.eks. «sett opp en testdag» i chatten.</p></div>`;
  }
  return `<h2 class="section-title">Tester</h2><div class="card">${done.map((t) => {
    const r = t.results.at(-1), prev = t.results.at(-2);
    const facts = [testValue(t, r), formatDate(r.date)].join(" · ");
    let delta = `<span class="delta flat"></span>`;
    if (prev) {
      const d = Math.round((r.result - prev.result) * 10) / 10;
      const better = t.kind === "hr" ? d < 0 : d > 0;
      const unit = t.kind === "hr" ? "" : " kg";
      delta = d === 0 ? `<span class="delta flat">± 0</span>`
        : `<span class="delta ${better ? "up" : "down"}">${d > 0 ? "▲" : "▼"} ${String(Math.abs(d)).replace(".", ",")}${unit}</span>`;
    }
    return `<button class="progress-row" data-test="${t.key}">
      <div class="info"><div class="name">${esc(t.title)}</div><div class="latest">${esc(facts)}</div></div>${delta}</button>`;
  }).join("")}</div>`;
}

function openTest(key) {
  const t = testData?.find((x) => x.key === key);
  if (!t) return;
  const rows = [...t.results].reverse();
  openSheet(t.title, `
    <div class="card"><table>${rows.map((r) => `<tr><td>${esc(formatDate(r.date))}</td><td>
      <strong>${esc(testValue(t, r))}</strong>${r.right_kg != null ? ` · snitt ${num(r.result)} kg` : ""}
      ${r.rel != null ? `<div class="meta">${r.rel} % av kroppsvekt</div>` : ""}
      ${r.asym ? `<div class="meta">forskjell mellom hendene ${r.asym} %</div>` : ""}
      ${r.bodyweight_kg ? `<div class="meta">kroppsvekt ${num(r.bodyweight_kg)} kg${r.typical ? ` · typisk for ${esc(r.typical)}` : ""}</div>` : ""}
      ${r.notes ? `<div class="ex-note">${esc(r.notes)}</div>` : ""}</td></tr>`).join("")}</table></div>
    <div class="card"><div class="meta">Slik testes det</div><p>${esc(t.protocol)}</p></div>`);
}

// ---------- Øvelser jeg liker ----------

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
    <p class="hint">Treneren lager planen ut fra målene dine, men velger øvelser du liker når de gjør samme jobb – og bruker oppsettet du har skrevet. Du kan også si «jeg liker ARC-trening».</p>`;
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
let sickDays = new Set(); // datoer brukeren var syk
let trips = []; // klatreturer: { name, start_date, end_date }

// Turen en dag ligger i, med «dag 3 av 12»
function tripOn(iso) {
  const t = trips.find((t) => t.start_date <= iso && iso <= t.end_date);
  if (!t) return null;
  const days = (a, b) => Math.round((new Date(b + "T12:00") - new Date(a + "T12:00")) / 864e5);
  return { name: t.name, day: days(t.start_date, iso) + 1, total: days(t.start_date, t.end_date) + 1 };
}

async function loadLog() {
  const list = $("#history-list");
  try {
    const [sessions, sick, tripList] = await Promise.all([api("/api/sessions?limit=200"), api("/api/sick"), api("/api/trips")]);
    sickDays = new Set(sick);
    trips = tripList;
    loggedSessions = Object.fromEntries(sessions.map((s) => [s.id, s]));
    if (!sessions.length) {
      list.innerHTML = `<p class="hint">Ingen økter ennå. Logg din første i chatten.</p>`;
      return;
    }
    // Dagbok: alle dager fra i dag og bakover til første økt, uke for uke (nyeste først).
    // Dager uten økter vises som hvile (eller syk).
    const byDay = {};
    for (const s of sessions) (byDay[s.date] ??= []).push(s);
    // Innen en dag: i den rekkefølgen øktene ble gjort (klokkeslett når det finnes, ellers rekkefølgen de ble logget)
    for (const list of Object.values(byDay)) {
      list.sort((a, b) => (a.start_time && b.start_time && a.start_time !== b.start_time)
        ? a.start_time.localeCompare(b.start_time) : a.id - b.id);
    }
    const today = new Date();
    today.setHours(12, 0, 0, 0);
    const firstDay = new Date(sessions.at(-1).date + "T12:00");
    const thisMonday = isoDate(mondayOf(today));
    let html = "";
    for (let monday = mondayOf(today); monday >= mondayOf(firstDay); monday = addDays(monday, -7)) {
      const days = [];
      for (let i = 6; i >= 0; i--) {
        const day = addDays(monday, i);
        if (day > today || day < firstDay) continue;
        days.push(diaryDay(isoDate(day), byDay[isoDate(day)] || []));
      }
      const label = isoDate(monday) === thisMonday ? "Denne uka" : `Uke ${isoWeek(monday)}`;
      html += `<h2 class="section-title">${label}</h2><div class="card diary">${days.join("")}</div>`;
    }
    list.innerHTML = html;
  } catch (err) {
    list.innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}

// "torsdag 15. oktober" (med stor forbokstav)
function longDate(iso) {
  const t = new Date(iso + "T12:00").toLocaleDateString("no-NO", { weekday: "long", day: "numeric", month: "long" });
  return t.charAt(0).toUpperCase() + t.slice(1);
}

// ✓ prosjektet ble toppet, ★ tyngre enn før på en styrkeøvelse
const STAR = `<span class="mark star-mark" role="img" aria-label="Ny pers">★</span>`;
const marks = (s) => (s.sent ? ` <span class="mark sent-mark" role="img" aria-label="Toppet">✓</span>` : "")
  + (s.records?.length ? ` ${STAR}` : "");

// Én dag i dagboka: stor dato til venstre, dagens økter til høyre
function diaryDay(day, sessions) {
  const d = new Date(day + "T12:00");
  const weekday = d.toLocaleDateString("no-NO", { weekday: "short" }).replace(".", "");
  const sick = sickDays.has(day), trip = tripOn(day);
  const tripTag = trip ? `<span class="diary-trip">${esc(trip.name)}</span>` : "";
  if (!sessions.length) {
    return `<div class="diary-day rest">
      <div class="diary-date"><span class="diary-num">${d.getDate()}</span><span class="diary-wd">${esc(weekday)}</span></div>
      <div class="diary-entries">${tripTag}<button class="diary-entry" data-rest-day="${day}">
        <span class="diary-title ${sick ? "sick" : ""}">${sick ? "Syk" : "Hvile"}</span></button></div></div>`;
  }
  return `<div class="diary-day">
      <div class="diary-date"><span class="diary-num">${d.getDate()}</span><span class="diary-wd">${esc(weekday)}</span></div>
      <div class="diary-entries">${tripTag}${sick ? `<span class="diary-sick">Syk</span>` : ""}${sessions.map((s) => {
        // Bare kategori og tid (klatretype for klatring) i lista – RPE og resten står i oppslaget
        const meta = [s.duration_min ? durText(s.duration_min) : null,
          ...(["løping", "fjelltur", "ski"].includes(s.type) ? [paceText(s) ? `${paceText(s)} /km` : null,
            isMill(s) && s.elevation_m ? `▲ ${s.elevation_m} m` : null,
            s.avg_hr ? `♥ ${s.avg_hr}` : null] : []),
        ].filter(Boolean); // type, klatretype, grad og km står i tittelen; prikken viser typen med farge
        return `<button class="diary-entry" data-edit-session="${s.id}">
          <span class="diary-title">${esc(s.title)}${marks(s)}</span>
          <span class="diary-meta"><i class="type-dot t-${esc(s.type)}" role="img" aria-label="${esc(typeName(s.type))}"></i>${esc(meta.join(" · ") || "–")}</span>
        </button>`;
      }).join("")}</div>
    </div>`;
}

// Gruppér like øvelser (60 kg og så 62 kg på samme øvelse) for visning og redigering
function exerciseGroups(s) {
  const groups = [];
  for (const e of s.exercises) {
    const g = groups.find((x) => x.name === e.name);
    if (g) g.rows.push(e); else groups.push({ name: e.name, rows: [e] });
  }
  return groups;
}

// Dagbokoppslag for én økt: dato, nøkkeltall, øvelser og notater
function openEditSession(id) {
  const s = loggedSessions[id];
  if (!s) return;
  // Som Strava: type og klokkeslett øverst, tittelen stort, kommentaren som beskrivelse, og nøkkeltallene i et
  // rutenett med etikett over store tall
  const stats = sessionStats(s);
  const groups = exerciseGroups(s);
  const exercises = isRouteList(s) ? `<h3 class="sub">${s.discipline === "buldring" ? "Problemer" : "Ruter"}</h3><div class="card">${routesHtml(s)}</div>`
    : groups.length ? `<h3 class="sub">Øvelser</h3><div class="card">${groups.map((g) => {
    const notes = g.rows.map((r) => r.notes).filter(Boolean);
    const warm = g.rows.every((r) => r.warmup);
    return `<div class="entry-ex">
      <button class="ex-name" data-exercise="${esc(g.name)}">${esc(g.name)}</button>${s.records?.includes(g.name) ? ` ${STAR}` : ""}${warm ? `<span class="meta"> · oppvarming</span>` : ""}
      ${g.rows.map((r) => setsText(r, s.type, false)).filter(Boolean).map((t) => `<div class="entry-set">${esc(t)}</div>`).join("")}
      ${notes.map((n) => `<div class="ex-note">${esc(n)}</div>`).join("")}
    </div>`;
  }).join("")}</div>` : "";
  const mill = parseTreadmill(s.notes), noteText = mill ? mill.rest : s.notes;
  openSheet(longDate(s.date), `
    ${s.start_time || s.outdoor ? `<div class="entry-kind"><i class="type-dot t-${esc(s.type)}" role="img" aria-label="${esc(typeName(s.type))}"></i>${
      esc([s.start_time && `kl. ${s.start_time}`, s.outdoor && "ute"].filter(Boolean).join(" · "))}</div>` : ""}
    <div class="entry-title big">${esc(s.title)}${marks(s)}</div>
    ${noteText ? `<p class="entry-desc">${esc(noteText).replace(/\n/g, "<br>")}</p>` : ""}
    ${stats.length ? `<div class="stat-grid${stats.length % 3 === 0 || stats.length === 5 ? " three" : ""}">${stats.map(statHtml).join("")}</div>` : ""}
    ${mill ? `<h3 class="sub">Mølleøkta</h3><div class="card ml-plan">${treadmillHtml(mill)}</div>` : ""}
    ${exercises}
    ${likedHtml(s.liked, s.id)}
    <div class="sheet-actions"><button class="secondary" id="edit-entry-btn">Rediger</button></div>`);
  $("#edit-entry-btn").addEventListener("click", () => (climbEditable(s) ? editClimb(s) : editSession(s)));
}

// ---------- Redigere en klatreøkt inne i klatreloggeren ----------
// Økta lastes inn som en «økt» i loggeren (ruter, oppvarming, på rad, pump, type, RPE, tid, notat). En pågående
// økt parkeres så lenge og hentes tilbake etterpå. Dato og sletting ligger i det vanlige skjemaet.
let parkedWorkout;
const climbEditable = (s) => s.type === "klatring" && !s.outdoor && (!s.exercises.length || isRouteList(s));

async function editClimb(s) {
  climbColors ??= (await api("/api/me").catch(() => ({}))).boulder_colors || [];
  await loadProjectNames();
  // Prosjekt: alle rutene i rekkefølge, der støt er de som ikke er lagret som oppvarming
  const project = STOT_FOCUSES.includes(s.climb_focus), routes = [];
  for (const e of s.exercises.filter((x) => project || !x.warmup)) {
    const n = e.notes || "";
    routes.push({ grade: e.grade, topped: !/ikke toppet/.test(n), chain: /på rad/.test(n) && routes.length > 0,
                  ...(project && !e.warmup ? { stot: true } : {}), ...(e.route_name ? { name: e.route_name } : {}),
                  ...(n.match(/\b(lett|passe|pumpa)\b/) ? { pump: n.match(/\b(lett|passe|pumpa)\b/)[1] } : {}) });
  }
  parkedWorkout = workout;
  workout = { type: "klatring", editId: s.id, date: s.date, start: Date.now(), exercises: [],
              discipline: s.discipline || "tau", focus: s.climb_focus || null, routes,
              warmups: project ? [] : s.exercises.filter((x) => x.warmup).map((x) => x.grade), warm: false,
              notes: s.notes || "", rpe: s.rpe || null, liked: s.liked || null, duration: s.duration_min || null };
  openSheet(longDate(s.date), workoutHtml());
}

function endClimbEdit() {
  workout = parkedWorkout ?? null;
  parkedWorkout = undefined;
}

async function saveClimbEdit() {
  const w = workout, btn = $("#wo-finish");
  if (missingStot(w)) return;
  btn.disabled = true;
  try {
    const routes = climbExercises(w);
    await api(`/api/sessions/${w.editId}/routes`, { method: "PUT",
      body: JSON.stringify({ discipline: w.discipline, max_grade: hardestTopped(), routes }) });
    const minutes = Math.max(1, Math.min(600, Math.round(toNum($("#wo-duration").value) || w.duration || 60)));
    await api(`/api/sessions/${w.editId}`, { method: "PATCH", body: JSON.stringify({
      notes: w.notes.trim(), duration_min: minutes, climb_focus: w.focus, liked: w.liked || null, ...(w.rpe ? { rpe: w.rpe } : {}) }) });
    const id = w.editId;
    endClimbEdit();
    await loadLog();
    if (loggedSessions[id]) openEditSession(id); else closeSheet();
  } catch (err) {
    btn.disabled = false;
    alert(err.message);
  }
}

// Klatretypene per disiplin, som de vises i velgeren
const CLIMB_LABELS = {
  tau: { prosjekt: "prosjekt", utholdenhet: "utholdenhet", volum: "volum" },
  buldring: { kommersiell: "kommersiell", brett: "brett" },
};

// Valgene i klatretype-velgeren: typene for økta sin disiplin (begge hvis ukjent)
function climbOptions(s) {
  const discs = s.discipline ? [s.discipline] : ["tau", "buldring"];
  const opts = [["", "–"]];
  for (const d of discs) {
    for (const [v, label] of Object.entries(CLIMB_LABELS[d])) {
      if (!opts.some(([x]) => x === v)) opts.push([v, s.discipline ? label : `${label} (${d})`]);
    }
  }
  return opts;
}

// Redigering: notat på økta og på hver øvelse (samme øvelse flere ganger = én kommentar)
function editSession(s) {
  // Ruter fra klatreloggeren har toppet/på rad/pump i notatet sitt: de redigeres ikke som kommentarer her
  const groups = isRouteList(s) ? [] : exerciseGroups(s);
  const notesOf = (g) => g.rows.map((r) => r.notes).filter(Boolean).join("; ");
  openSheet(longDate(s.date), `<form id="edit-form">
      <div class="entry-title">${esc(s.title)}</div>
      <label class="field"><span class="field-label"><strong>Dato</strong></span>
        <input id="edit-date" type="date" value="${esc(s.date)}" max="${isoDate(new Date())}"></label>
      <div class="field-row">
        <label class="field"><span class="field-label"><strong>Tid</strong> <span class="meta">(min)</span></span>
          <input id="edit-duration" type="number" inputmode="numeric" min="1" value="${s.duration_min ?? ""}"></label>
        <label class="field"><span class="field-label"><strong>Hvor hard</strong> <span class="meta">(1–10)</span></span>
          <select id="edit-rpe">${["", 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((v) =>
            `<option value="${v}" ${v === (s.rpe ?? "") ? "selected" : ""}>${v || "–"}</option>`).join("")}</select></label>
      </div>
      ${["løping", "fjelltur", "ski"].includes(s.type) ? `<div class="field-row">
        <label class="field"><span class="field-label"><strong>Distanse</strong> <span class="meta">(km)</span></span>
          <input id="edit-km" inputmode="decimal" value="${s.distance_km != null ? num(s.distance_km) : ""}"></label>
        <label class="field"><span class="field-label"><strong>Høydem.</strong></span>
          <input id="edit-hm" inputmode="numeric" value="${s.elevation_m ?? ""}"></label>
        <label class="field"><span class="field-label"><strong>Snittpuls</strong></span>
          <input id="edit-hr" inputmode="numeric" value="${s.avg_hr ?? ""}"></label>
      </div>` : ""}
      ${s.type === "klatring" ? `
      <label class="field"><span class="field-label"><strong>Klatretype</strong></span>
        <select id="edit-climb">${climbOptions(s).map(([v, label]) =>
          `<option value="${v}" ${v === (s.climb_focus || "") ? "selected" : ""}>${label}</option>`).join("")}</select></label>` : ""}
      <label class="field"><span class="field-label"><strong>Notater</strong></span>
        <textarea id="edit-session-notes" rows="4" placeholder="Hvordan føltes økta? Søvn, form, tanker …">${esc(s.notes || "")}</textarea></label>
      ${groups.map((g, i) => `<label class="field"><span class="field-label"><strong>${esc(g.name)}</strong>
          <span class="meta">${esc(g.rows.map((r) => setsText(r, s.type, false)).join(", "))}</span></span>
        <textarea data-group="${i}" rows="1" placeholder="Kommentar til øvelsen …">${esc(notesOf(g))}</textarea></label>`).join("")}
      <div class="sheet-actions">
        <button class="primary" type="submit">Lagre</button>
        <button class="link-btn" type="button" id="cancel-edit-btn">Avbryt</button>
        <button class="link-btn danger" type="button" id="delete-session-btn">Slett økt</button>
      </div></form>`);

  // Tekstfeltene vokser med innholdet, så hele kommentaren synes
  document.querySelectorAll("#edit-form textarea").forEach((ta) => {
    const fit = () => { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; };
    fit();
    ta.addEventListener("input", fit);
  });
  $("#cancel-edit-btn").addEventListener("click", () => openEditSession(s.id));
  $("#edit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const calls = [];
    // Endrede øktfelt sendes samlet
    const changes = {};
    const newDate = $("#edit-date").value;
    if (newDate && newDate !== s.date) changes.date = newDate;
    const sessionNotes = $("#edit-session-notes").value.trim();
    if (sessionNotes !== (s.notes || "")) changes.notes = sessionNotes;
    const duration = $("#edit-duration").value ? Number($("#edit-duration").value) : null;
    if (duration !== (s.duration_min ?? null)) changes.duration_min = duration;
    const rpe = $("#edit-rpe").value ? Number($("#edit-rpe").value) : null;
    if (rpe && rpe !== s.rpe) {
      changes.rpe = rpe;
      if (s.type !== "klatring") s.intensity = rpe <= 4 ? "rolig" : rpe <= 6 ? "moderat" : "hard"; // som på serveren
    }
    // Distanse, høydemeter og snittpuls (løping, fjelltur, ski)
    for (const [id, key, conv] of [["#edit-km", "distance_km", (v) => Math.round(v * 100) / 100],
                                   ["#edit-hm", "elevation_m", Math.round], ["#edit-hr", "avg_hr", Math.round]]) {
      if (!$(id)) continue;
      const v = toNum($(id).value), val = v == null || Number.isNaN(v) ? null : conv(v);
      if (val !== (s[key] ?? null)) changes[key] = val;
    }
    if ($("#edit-climb")) {
      const focus = $("#edit-climb").value || null;
      if (focus !== (s.climb_focus || null)) changes.climb_focus = focus;
    }
    if (Object.keys(changes).length) {
      calls.push(api(`/api/sessions/${s.id}`, { method: "PATCH", body: JSON.stringify(changes) }));
      Object.assign(s, changes);
    }
    document.querySelectorAll("#edit-form [data-group]").forEach((ta) => {
      const g = groups[Number(ta.dataset.group)];
      if (ta.value.trim() === notesOf(g)) return;
      // Kommentaren lagres på første rad; eventuelle gamle notater på de andre radene fjernes
      g.rows.forEach((r, j) => {
        r.notes = j === 0 ? ta.value.trim() : "";
        calls.push(api(`/api/exercises/${r.id}`, { method: "PATCH", body: JSON.stringify({ notes: r.notes }) }));
      });
    });
    await Promise.all(calls);
    openEditSession(s.id); // tilbake til oppslaget, nå med de nye notatene
    if ($("#view-log").classList.contains("active")) loadLog();
    if ($("#view-plan").classList.contains("active")) loadWeek();
  });
  $("#delete-session-btn").addEventListener("click", async () => {
    if (!confirm("Slette denne økten?")) return;
    await api(`/api/sessions/${s.id}`, { method: "DELETE" });
    closeSheet();
    if ($("#view-log").classList.contains("active")) loadLog();
    if ($("#view-plan").classList.contains("active")) loadWeek();
  });
}

// Trykk på et øvelsesnavn hvor som helst (chat, logg, knapperad) åpner progresjonen.
document.addEventListener("click", (e) => {
  if (e.target.closest("[data-close-sheet]")) return closeSheet();
  const planItem = e.target.closest("[data-plan-item]");
  if (planItem) return openPlanItem(Number(planItem.dataset.planItem));
  const planAdd = e.target.closest("[data-plan-add]");
  if (planAdd) return openPlanAdd(planAdd.dataset.planAdd);
  const planDel = e.target.closest("[data-plan-delete]");
  if (planDel) return deletePlanItem(Number(planDel.dataset.planDelete));
  const test = e.target.closest("[data-test]");
  if (test) return openTest(test.dataset.test);
  if (e.target.closest("#assess-btn")) {
    showView("chat");
    input.value = "Kan du gjøre en totalvurdering av treningen min? Se på all trening (klatring, fingerbrett, styrke, "
      + "kondisjon, mobilitet), belastningen, testene og hvordan jeg ligger an mot målene mine, og på generell helse "
      + "(skader, søvn, overskudd). Hva går bra, hva bør justeres, og hva bør jeg prioritere framover?";
    return sendMessage();
  }
  if (e.target.closest("#review-btn")) {
    showView("chat");
    input.value = "Hva har funket for meg de siste ukene, hva har ikke funket, og hva liker jeg?";
    return sendMessage();
  }
  const ex = e.target.closest("[data-exercise]");
  if (ex) return openProgress(ex.dataset.exercise);
  const card = e.target.closest("[data-edit-session]");
  if (card) return openEditSession(Number(card.dataset.editSession));
  const rest = e.target.closest("[data-rest-day]");
  if (rest) return openRestDay(rest.dataset.restDay);
  const sickBtn = e.target.closest("[data-set-sick]");
  if (sickBtn) return setSickDay(sickBtn.dataset.setSick, sickBtn.dataset.sick === "1");
});

// En dag uten økter: hvile eller syk. Treneren markerer vanligvis sykdom selv når du sier fra.
function openRestDay(day) {
  const sick = sickDays.has(day);
  openSheet(longDate(day), `<p class="hint">${sick ? "Markert som syk." : "Ingen økter logget – vises som hvile."}</p>
    <div class="sheet-actions"><button class="secondary" data-set-sick="${day}" data-sick="${sick ? "0" : "1"}">
      ${sick ? "Var ikke syk" : "Var syk"}</button></div>`);
}

async function setSickDay(day, sick) {
  try {
    await api("/api/sick", { method: "PUT", body: JSON.stringify({ date: day, sick }) });
    closeSheet();
    loadLog();
  } catch (err) {
    alert(err.message);
  }
}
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

// Tall med komma (42,5) og vekt for øvelsesarket: «+12 kg», «62 kg», «40 kg» (trukket står i overskriften)
const kgShort = (w, added) => `${added && w > 0 ? "+" : ""}${num(w)} kg`;

// Ett sett kort: «40 kg», «+12 kg × 5», «33 kg · 2 sett», «10 s · +8 kg»
function compactSet(e, added) {
  const parts = [];
  if (e.weight_kg != null) parts.push(kgShort(e.weight_kg, added) + (e.reps ? ` × ${e.reps}` : ""));
  else if (e.reps) parts.push(`${e.reps} reps`);
  if (e.duration_s) parts.unshift(`${e.duration_s} s`);
  if (e.sets > 1) parts.push(`${e.sets} sett`);
  if (e.edge_mm && !e.name.includes(`${e.edge_mm}`)) parts.push(`${e.edge_mm} mm`);
  return parts.join(" · ") || setsText(e, e.type, false);
}

async function openProgress(name) {
  openSheet(name, `<p class="hint">Laster …</p>`);
  const data = await api(`/api/progress?name=${encodeURIComponent(name)}`);
  const h = data.history;
  const first = h.find((e) => e.weight_kg != null) || h[0] || {};
  const pulled = h.some((e) => e.weight_mode === "trukket");
  const added = !pulled && (first.weight_mode ? first.weight_mode === "ekstra" : isAddedWeight(name, first.type));
  const cap = (t) => t[0].toUpperCase() + t.slice(1);
  let html = `<button class="pin-toggle ${data.pinned ? "on" : ""}" data-pin="${esc(name)}">
    <span class="star ${data.pinned ? "on" : ""}">${data.pinned ? "★" : "☆"}</span><span>Vis i Progresjon</span></button>`;

  // Neste gang: én linje per hånd, «sist → prøv»
  if (data.suggestions.length) {
    html += `<div class="card ex-next"><div class="meta">Neste gang${pulled ? " · kg trukket" : ""}</div>
      ${data.suggestions.map((s) => s.last_kg != null && s.weight_kg != null
        ? `<div class="ex-next-row">${s.side ? `<span class="ex-side">${cap(s.side)}</span>` : ""}
            <span class="ex-from">${kgShort(s.last_kg, added)}</span><span class="ex-arrow">→</span>
            <strong>${kgShort(s.weight_kg, added)}</strong>${s.weight_kg === s.last_kg ? `<span class="meta">bli på vekta, sist var tungt</span>` : ""}</div>`
        : `<div class="ex-next-row">${esc(s.text)}</div>`).join("")}</div>`;
  }
  const tops = topSetsByDay(h);
  const bySide = ["høyre", "venstre"].map((side) => ({ side, points: topSetsByDay(h.filter((e) => e.side === side)) }))
    .filter((s) => s.points.length);
  const width = Math.max(260, ($("#sheet-body").clientWidth || 360) - 34);
  const title = `${pulled ? "Tyngste trekk" : "Tyngste sett"} per økt (kg${added ? " ekstravekt" : ""})`;
  if (bySide.length && tops.length >= 2) {
    html += `<div class="card"><div class="meta">${title}</div>
      ${chart(bySide.map((s, i) => ({ points: s.points, cls: i ? "alt" : "" })), width, added)}
      <div class="legend">${bySide.map((s, i) => `<span><i class="sw ${i ? "c-alt" : "c-main"}"></i>${cap(s.side)}</span>`).join("")}</div></div>`;
  } else if (tops.length >= 2) {
    html += `<div class="card"><div class="meta">${title}</div>${chart([{ points: tops, cls: "" }], width, added)}</div>`;
  } else if (tops.length === 1) {
    html += `<p class="hint">Grafen vises når du har logget øvelsen på minst to dager.</p>`;
  }
  // Historikk: én blokk per dag, nyeste først; settene samlet per hånd på én linje
  const days = [...new Set(h.map((e) => e.date))].sort().reverse();
  html += `<div class="card ex-hist">${days.map((d) => {
    const rows = h.filter((e) => e.date === d);
    const notes = [...new Set([...rows.map((e) => e.notes), ...rows.map((e) => e.session_notes)].filter(Boolean))];
    const sides = [...new Set(rows.map((e) => e.side || ""))].sort((a, b) => (b === "høyre") - (a === "høyre"));
    return `<div class="ex-day"><div class="ex-date">${esc(formatDate(d))}</div><div class="ex-sets">
      ${sides.map((side) => `<div>${side ? `<span class="ex-side">${cap(side)}</span>` : ""}${rows.filter((e) => (e.side || "") === side)
        .map((e) => esc(compactSet(e, added))).join(`<span class="ex-sep">,</span> `)}</div>`).join("")}
      ${notes.map((n) => `<div class="ex-note">${esc(n)}</div>`).join("")}</div></div>`;
  }).join("")}</div>`;
  $("#sheet-body").innerHTML = html;
}

// Linjegraf i SVG: tyngste sett per økt, med ekte tidsakse (avstand = tid mellom øktene). Tegnes i faktisk
// bredde (W), så teksten har vanlig størrelse. series: én eller flere linjer [{ points, cls }], f.eks. per hånd.
function chart(series, W = 320, added = false) {
  const H = 180, pad = { l: 40, r: 10, t: 10, b: 24 };
  const all = series.flatMap((s) => s.points).sort((a, b) => a.date.localeCompare(b.date));
  const ys = all.map((p) => p.weight_kg);
  // Pene trinn på aksen (1, 2, 2,5, 5, 10 kg …), tre–fire linjer
  const raw = (Math.max(...ys) - Math.min(...ys)) / 3 || 1;
  const step = [0.5, 1, 2, 2.5, 5, 10, 20, 25, 50].find((s) => s >= raw) || 50;
  const min = Math.floor(Math.min(...ys) / step) * step, max = Math.max(Math.ceil(Math.max(...ys) / step) * step, min + step);
  const ticks = [];
  for (let v = min; v <= max + 1e-9; v += step) ticks.push(v);
  const t = (p) => new Date(p.date + "T12:00").getTime();
  const t0 = t(all[0]), t1 = t(all.at(-1));
  const x = (p) => t1 === t0 ? (pad.l + W - pad.r) / 2 : pad.l + ((t(p) - t0) / (t1 - t0)) * (W - pad.l - pad.r);
  const y = (v) => pad.t + (1 - (v - min) / (max - min)) * (H - pad.t - pad.b);
  const short = (d) => new Date(d + "T12:00").toLocaleDateString("no-NO", { day: "numeric", month: "short" }).replace(".", "");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Tyngste sett per økt over tid">
    ${ticks.map((v) => `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/>
      <text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${esc(kgShort(v, added).replace(" kg", ""))}</text>`).join("")}
    ${series.map(({ points, cls }) => `
      <path class="line ${cls}" d="${points.map((p, i) => `${i ? "L" : "M"}${x(p)},${y(p.weight_kg)}`).join(" ")}"/>
      ${points.map((p) => `<circle class="dot ${cls}" cx="${x(p)}" cy="${y(p.weight_kg)}" r="4"><title>${esc(formatDate(p.date))}${p.side ? ` (${p.side})` : ""}: ${esc(kgShort(p.weight_kg, added))}${p.reps ? ` × ${p.reps}` : ""}</title></circle>`).join("")}`).join("")}
    <text x="${pad.l}" y="${H - 4}">${esc(short(all[0].date))}</text>
    <text x="${W - pad.r}" y="${H - 4}" text-anchor="end">${esc(short(all.at(-1).date))}</text>
  </svg>`;
}

// ---------- Profil (ark fra ikonet øverst til høyre) ----------

// Profilen er låst bak passordet, siden den inneholder sensitiv info (skader, mål, notater).
// Den er åpen så lenge arket er oppe, og låses igjen når arket lukkes.
let profileUnlocked = false;

$("#profile-btn").addEventListener("click", () => {
  if (profileUnlocked) return openProfile();
  openSheet("Profil", `<form class="card edit-form" id="unlock-form">
      <div class="meta">Profilen er låst. Skriv passordet ditt.</div>
      <input id="unlock-password" type="password" placeholder="Passord" autocomplete="current-password" required>
      <div class="edit-actions"><span></span><button class="secondary small-btn" type="submit">Lås opp</button></div>
      <p class="meta error" id="unlock-error"></p></form>`);
  $("#unlock-password").focus();
  $("#unlock-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/me/verify", { method: "POST", body: JSON.stringify({ password: $("#unlock-password").value }) });
      profileUnlocked = true;
      openProfile();
    } catch (err) { $("#unlock-error").textContent = err.message; }
  });
});

// Profilen er en meny, med én underside per del.
async function openProfile() {
  openSheet("Profil", `<p class="hint">Laster …</p>`);
  const [sections, goals, favs, me] = await Promise.all(
    [api("/api/profile"), api("/api/goals"), api("/api/favorites"), api("/api/me")]);
  const activeGoals = goals.filter((g) => g.status === "aktiv").length;
  const filled = sections.filter((s) => s.content.trim()).length;
  const rows = [
    ["goals", "Mål", activeGoals === 1 ? "1 aktivt mål" : `${activeGoals} aktive mål`],
    ["athlete", "Utøverprofil", `${filled} av ${sections.length} deler fylt ut`],
    ["favorites", "Øvelser jeg liker", favs.length === 1 ? "1 øvelse" : `${favs.length} øvelser`],
    ["gear", "Senter og utstyr", [me.test_edge && `Testkant ${me.test_edge}`, `${me.boulder_colors.length} buldrefarger`].filter(Boolean).join(" · ")],
    ["report", "Ukesbrev", "Kommer på e-post mandag morgen"],
    ["account", "Konto", me.email],
    ["guide", "Slik bruker du appen", "Kort innføring"],
  ];
  if (me.is_admin) rows.push(["users", "Brukere", "Inviter og administrer"]);
  $("#sheet-body").innerHTML = `<div class="card">${rows.map(([key, title, sub]) =>
    `<button class="menu-row" data-profile-page="${key}">
      <div class="plan-main"><div class="title">${title}</div><div class="details">${esc(sub)}</div></div>
      <span class="chev">›</span></button>`).join("")}</div>`;
  const pages = { goals: openGoals, athlete: openAthlete, favorites: openFavorites, report: openReport,
                  account: openAccount, users: openUsers, gear: openGear, guide: () => openGuide(openProfile) };
  $("#sheet-body").querySelectorAll("[data-profile-page]").forEach((b) =>
    b.addEventListener("click", () => pages[b.dataset.profilePage]()));
}

// ---------- Slik bruker du appen ----------
// Vises automatisk første gang en ny bruker åpner appen (ingen økter ennå), og ligger under Profil.

const GUIDE = [
  ["Trener", `Chatten er hele appen. Skriv hva du har trent, med dine egne ord – «buldret 1,5 t, hardt»,
    «max hangs 20mm 6×7s +16» – så logger treneren det. Spør om råd, be om en plan for uka, eller si fra
    om hvordan du har det («fingrene er stive», «jeg er syk»). Du kan også sende bilder, f.eks. skjermbilder
    fra klokka eller Tindeq.`],
  ["Øktloggeren", `Skriv «start styrkeøkt» eller «start fingerbrett» for å føre sett for sett underveis.
    Tallene fra forrige gang står i grått; trykk på settnummeret for å bruke dem. Dra i øvelsene for å bytte rekkefølge.`],
  ["Plan", `Ukeplanen dag for dag. Trykk på en økt for detaljer og «Start økta». Hold inne på en økt og
    dra den for å flytte den til en annen dag. Treneren justerer planen etter hva du faktisk gjør.`],
  ["Progresjon", `Aktivitet og belastning per uke, og øvelsene dine med forslag til neste vekt. Trykk ☆ på en
    øvelse for å følge den. Vil du følge med på noe eget, f.eks. falltrening, be treneren sette det opp.
    Nederst kan du be treneren om en totalvurdering, eller spørre hva som har funket.`],
  ["Logg", `Dagboka. Trykk på en økt for å se eller rette den, og si om du likte den. ✓ betyr toppet prosjekt, ★ ny pers. Trykk på en hviledag hvis du var syk.`],
  ["Profil", `Mål, utøverprofilen (det treneren vet om deg), øvelser du liker og senteret ditt. Treneren fyller ut
    mye av dette selv underveis, men det hjelper å sette et mål og fortelle litt om deg selv først.`],
  ["Tips", `Jo mer treneren vet, jo bedre blir rådene: skriv kort hvordan økta kjentes, og si fra om vondter.
    Fra søndag stiller treneren noen spørsmål om uka og justerer planen framover.`],
];

async function openGuide(onBack = null) {
  const me = await api("/api/me").catch(() => ({}));
  const needsKey = me.email && !me.is_admin && !me.api_key_hint;
  const start = needsKey ? `<div class="card guide-start"><div class="title">Kom i gang</div>
      <p>Treneren trenger en Claude API-nøkkel. Lag en på console.anthropic.com og lim den inn under
      Profil → Konto.</p></div>` : "";
  openSheet("Slik bruker du appen", start + GUIDE.map(([title, text]) =>
    `<div class="guide-item"><div class="title">${esc(title)}</div><p>${esc(text.replace(/\s+/g, " "))}</p></div>`).join("")
    + (onBack ? "" : `<div class="sheet-actions"><button class="primary" id="guide-done">Kom i gang</button></div>`), onBack);
  $("#guide-done")?.addEventListener("click", closeSheet);
}

// Første gang: nye brukere (ingen økter) får veiledningen én gang per enhet
async function maybeShowGuide() {
  try {
    if (localStorage.getItem("guideSeen")) return;
    const sessions = await api("/api/sessions?limit=1");
    localStorage.setItem("guideSeen", "1");
    if (!sessions.length) openGuide();
  } catch { /* uten lagring eller nett: hopp over */ }
}

const fitTextarea = (ta) => { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; };

async function openGoals() {
  openSheet("Mål", `<p class="hint">Laster …</p>`, openProfile);
  const goals = (await api("/api/goals")).filter((g) => g.status === "aktiv");
  const body = $("#sheet-body");
  body.innerHTML = `<div class="card">
      ${goals.map((g) => `<button class="memory plan-item edit-row" data-edit-goal="${g.id}">
          <span>${esc(g.title)}${g.target_date ? ` <span class="meta">· ${esc(monthYear(g.target_date))}</span>` : ""}
            ${g.notes ? `<span class="meta goal-has-profile">målprofil</span>` : ""}</span>
          <span class="meta">Åpne</span></button>`).join("")}
      <form class="fav-form" id="add-goal-form">
        <input id="add-goal-input" placeholder="Nytt mål …" autocomplete="off">
        <button class="icon-btn" type="submit" aria-label="Legg til mål"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
      </form>
    </div>`;

  $("#add-goal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("#add-goal-input").value.trim();
    if (!title) return;
    await api("/api/goals", { method: "POST", body: JSON.stringify({ title }) });
    openGoals();
  });

  // Tittel, dato og målprofil
  body.querySelectorAll("[data-edit-goal]").forEach((row) => row.addEventListener("click", () => {
    const g = goals.find((x) => x.id === Number(row.dataset.editGoal));
    row.outerHTML = `<form class="edit-form plan-item" id="edit-goal-form">
        <input id="edit-goal-title" value="${esc(g.title)}" aria-label="Mål">
        <label class="meta">Måldato <input id="edit-goal-date" type="date" value="${esc(g.target_date || "")}"></label>
        <label class="meta" for="edit-goal-notes">Målprofil – hva målet krever (treneren fyller ut)</label>
        <textarea id="edit-goal-notes" rows="3" placeholder="Ingen målprofil ennå. Be treneren lage en, eller skriv selv.">${esc(g.notes || "")}</textarea>
        <div class="edit-actions"><button class="link-btn danger" type="button" id="del-goal">Slett</button>
          <button class="link-btn" type="button" id="cancel-goal">Avbryt</button>
          <button class="secondary small-btn" type="submit">Lagre</button></div></form>`;
    fitTextarea($("#edit-goal-notes"));
    $("#edit-goal-notes").addEventListener("input", (e) => fitTextarea(e.target));
    $("#cancel-goal").addEventListener("click", openGoals);
    $("#del-goal").addEventListener("click", async () => {
      if (!confirm("Slette dette målet?")) return;
      await api(`/api/goals/${g.id}`, { method: "DELETE" });
      openGoals();
    });
    $("#edit-goal-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api(`/api/goals/${g.id}`, { method: "PATCH", body: JSON.stringify({
        title: $("#edit-goal-title").value, target_date: $("#edit-goal-date").value,
        notes: $("#edit-goal-notes").value }) });
      openGoals();
    });
  }, { once: true }));
}

async function openAthlete() {
  openSheet("Utøverprofil", `<p class="hint">Laster …</p>`, openProfile);
  const sections = await api("/api/profile");
  const missing = sections.filter((s) => !s.content.trim()).length;
  const body = $("#sheet-body");
  body.innerHTML = `<div class="card">
      ${sections.map((s) => `<button class="profile-section edit-row" data-edit-section="${s.key}">
          <div class="profile-head"><strong>${esc(s.title)}</strong><span class="meta">Endre</span></div>
          ${s.content.trim() ? `<div class="profile-content">${esc(s.content)}</div>`
                             : `<div class="meta">Ikke fylt ut ennå</div>`}</button>`).join("")}
    </div>
    ${missing ? `<button class="secondary" id="intake-btn">Bli-kjent-samtale med treneren</button>
      <p class="hint">Treneren stiller noen spørsmål om gangen og fyller ut profilen (${missing} av ${sections.length} deler mangler).</p>`
      : `<p class="hint">Treneren holder profilen oppdatert når du forteller noe nytt. Du kan også endre den selv.</p>`}`;

  // Bli-kjent-samtale: gå til chatten og be treneren starte
  $("#intake-btn")?.addEventListener("click", () => {
    closeSheet();
    showView("chat");
    input.value = "Kan vi ta en bli-kjent-samtale så du kan fylle ut utøverprofilen min? Still noen få spørsmål om gangen.";
    sendMessage();
  });

  // Rediger én seksjon
  body.querySelectorAll("[data-edit-section]").forEach((row) => row.addEventListener("click", () => {
    const sec = sections.find((x) => x.key === row.dataset.editSection);
    row.outerHTML = `<form class="edit-form profile-section" id="edit-section-form">
        <strong>${esc(sec.title)}</strong>
        <span class="meta">${esc(sec.hint)}</span>
        <textarea id="edit-section-text" rows="3">${esc(sec.content)}</textarea>
        <div class="edit-actions"><span></span>
          <button class="link-btn" type="button" id="cancel-section">Avbryt</button>
          <button class="secondary small-btn" type="submit">Lagre</button></div></form>`;
    const ta = $("#edit-section-text");
    fitTextarea(ta);
    ta.addEventListener("input", () => fitTextarea(ta));
    ta.focus();
    $("#cancel-section").addEventListener("click", openAthlete);
    $("#edit-section-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api(`/api/profile/${sec.key}`, { method: "PUT", body: JSON.stringify({ content: ta.value }) });
      openAthlete();
    });
  }, { once: true }));
}

function openFavorites() {
  openSheet("Øvelser jeg liker", `<div id="favorites"></div>`, openProfile);
  loadFavorites();
}

async function openAccount() {
  openSheet("Konto", `<p class="hint">Laster …</p>`, openProfile);
  const me = await api("/api/me");
  const keyText = me.api_key_hint ? `Din nøkkel (${esc(me.api_key_hint)})` : me.uses_server_key ? "Serverens nøkkel" : "Mangler";
  $("#sheet-body").innerHTML = `
    <div class="card"><div class="meta">E-post</div><div>${esc(me.email)}</div></div>
    <h3 class="sub">Claude API-nøkkel</h3>
    <form class="card edit-form" id="key-form">
      <div class="meta">I bruk: ${keyText}</div>
      <input id="key-input" type="password" placeholder="Ny nøkkel (sk-ant-…)" autocomplete="off">
      <div class="edit-actions"><span></span>${me.is_admin && me.api_key_hint ? `<button class="link-btn" type="button" id="key-clear">Bruk serverens</button>` : ""}
        <button class="secondary small-btn" type="submit">Lagre</button></div>
      <p class="meta" id="key-status"></p></form>
    <h3 class="sub">Bytt passord</h3>
    <form class="card edit-form" id="pw-form">
      <input id="pw-old" type="password" placeholder="Nåværende passord" autocomplete="current-password" required>
      <input id="pw-new" type="password" placeholder="Nytt passord (minst 8 tegn)" autocomplete="new-password" minlength="8" required>
      <div class="edit-actions"><span></span><button class="secondary small-btn" type="submit">Bytt</button></div>
      <p class="meta" id="pw-status"></p></form>
    <h3 class="sub">Dataene dine</h3>
    <div class="card"><p class="meta">Last ned alt du har logget (økter, plan, mål, tester, profil og samtaler) som én fil. Fint å ha som egen sikkerhetskopi.</p>
      <a class="secondary-link" href="/api/export" download>Last ned dataene</a></div>
    <button class="secondary" id="logout-btn">Logg ut</button>`;
  const saveKey = async (key) => {
    $("#key-status").textContent = "Sjekker nøkkelen …";
    try {
      await api("/api/me", { method: "PATCH", body: JSON.stringify({ api_key: key }) });
      openAccount();
    } catch (err) { $("#key-status").textContent = err.message; }
  };
  $("#key-form").addEventListener("submit", (e) => { e.preventDefault(); if ($("#key-input").value.trim()) saveKey($("#key-input").value); });
  $("#key-clear")?.addEventListener("click", () => saveKey(""));
  $("#pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/me", { method: "PATCH", body: JSON.stringify({
        current_password: $("#pw-old").value, new_password: $("#pw-new").value }) });
      e.target.reset();
      $("#pw-status").textContent = "Passordet er byttet.";
    } catch (err) { $("#pw-status").textContent = err.message; }
  });
  $("#logout-btn").addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" });
    location.href = "/";
  });
}

// Senter og utstyr: buldrefargene på senteret og kanten én-hånds-testene tas på.
async function openGear() {
  openSheet("Senter og utstyr", `<p class="hint">Laster …</p>`, openProfile);
  const me = await api("/api/me");
  $("#sheet-body").innerHTML = `
    <form class="card edit-form" id="gear-form">
      <label class="meta" for="gear-colors">Buldrefarger på senteret, fra lettest til tyngst</label>
      <input id="gear-colors" value="${esc(me.boulder_colors.join(", "))}" autocomplete="off">
      <div class="color-preview" id="gear-preview"></div>
      <label class="meta" for="gear-edge">Kant for én-hånds-testene (half crimp, drag, CF)</label>
      <input id="gear-edge" value="${esc(me.test_edge)}" placeholder="f.eks. MX22 eller 20 mm" autocomplete="off">
      <div class="edit-actions"><span></span><button class="secondary small-btn" type="submit">Lagre</button></div>
      <p class="meta" id="gear-status"></p>
    </form>
    <p class="hint">Fargene hjelper treneren å forstå graden når du sier f.eks. «toppet en rød». Skill dem med komma.
      Kanten vises i navnet på testene, f.eks. «Half crimp MX22». Bruk samme kant hver gang.</p>`;
  const preview = () => {
    $("#gear-preview").innerHTML = $("#gear-colors").value.split(",").map((c) => c.trim().toLowerCase()).filter(Boolean)
      .map((c) => `<span><i class="grade-dot boulder ${["hvit", "svart"].includes(c) ? "edge" : ""}" style="background:${colorOf(c)}"></i>${esc(c)}</span>`).join("");
  };
  preview();
  $("#gear-colors").addEventListener("input", preview);
  $("#gear-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/me", { method: "PATCH", body: JSON.stringify({
        boulder_colors: $("#gear-colors").value, test_edge: $("#gear-edge").value }) });
      $("#gear-status").textContent = "Lagret.";
    } catch (err) { $("#gear-status").textContent = err.message; }
  });
}

async function openUsers() {
  openSheet("Brukere", `<p class="hint">Laster …</p>`, openProfile);
  const list = await api("/api/users");
  $("#sheet-body").innerHTML = `<div class="card">
      ${list.map((u) => `<div class="plan-item fav"><div class="fav-main"><div class="title">${esc(u.email)}</div>
          <div class="details">${u.is_admin ? "Eier" : u.invited ? "Invitert, ikke startet ennå" : "Aktiv"}</div></div>
          ${u.is_admin ? "" : `<button class="link-btn danger" data-del-user="${u.id}">Slett</button>`}</div>`).join("")}
      <form class="fav-form" id="invite-user-form">
        <input id="invite-user-email" type="email" placeholder="E-post til ny bruker …" autocomplete="off" required>
        <button class="icon-btn" type="submit" aria-label="Inviter"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>
      </form></div>
    <div id="invite-result"></div>
    <p class="hint">Den nye brukeren får en lenke der hen lager passord og legger inn sin egen API-nøkkel.
      Dataene deres er helt adskilt fra dine. Sletting fjerner brukeren og alle dataene deres.</p>`;
  $("#invite-user-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/users", { method: "POST", body: JSON.stringify({ email: $("#invite-user-email").value }) });
      await openUsers();
      $("#invite-result").innerHTML = `<div class="card"><div class="meta">Send denne lenken til hen (virker én gang):</div>
        <input class="invite-link" readonly value="${esc(r.link)}">
        <button class="secondary" id="copy-link">Kopier lenken</button></div>`;
      $("#copy-link").addEventListener("click", () => {
        navigator.clipboard.writeText(r.link).then(() => { $("#copy-link").textContent = "Kopiert!"; });
      });
    } catch (err) { alert(err.message); }
  });
  $("#sheet-body").querySelectorAll("[data-del-user]").forEach((b) => b.addEventListener("click", async () => {
    const u = list.find((x) => x.id === Number(b.dataset.delUser));
    if (!confirm(`Slette ${u.email} og alle dataene deres? Dette kan ikke angres.`)) return;
    await api(`/api/users/${u.id}`, { method: "DELETE" });
    openUsers();
  }));
}

function openReport() {
  openSheet("Ukesbrev", `<div class="card"><p class="meta">Kommer på e-post mandag morgen.</p>
      <button id="send-report-btn" class="secondary">Send ukesbrev nå</button>
      <p id="report-status" class="meta"></p></div>`, openProfile);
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
  if (!$("#invite-form").hidden) return;  // invitasjonen vises i stedet
  $("#login").hidden = false;
  $("#login-email").focus();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/login", {
      method: "POST", body: JSON.stringify({ email: $("#login-email").value, password: $("#login-password").value }),
    });
    location.reload();
  } catch (err) {
    $("#login-error").textContent = err.message;
  }
});

// Invitasjonslenke: /?invite=kode
const inviteToken = new URLSearchParams(location.search).get("invite");
if (inviteToken) {
  $("#login-form").hidden = true;
  $("#invite-form").hidden = false;
  $("#login").hidden = false;
  api(`/api/invite/${encodeURIComponent(inviteToken)}`)
    .then((r) => { $("#invite-email").textContent = r.email; })
    .catch((err) => { $("#invite-error").textContent = err.message; });
}

$("#invite-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector("button");
  btn.disabled = true;
  try {
    await api(`/api/invite/${encodeURIComponent(inviteToken)}`, { method: "POST", body: JSON.stringify({
      password: $("#invite-password").value, api_key: $("#invite-key").value }) });
    location.href = "/";
  } catch (err) {
    $("#invite-error").textContent = err.message;
    btn.disabled = false;
  }
});

// ---------- Oppstart ----------

// Fane fra adressen (#plan, #log …) eller chatten som standard
showView(titles[location.hash.slice(1)] ? location.hash.slice(1) : "chat");
loadChat().then(maybeCheckin).then(maybeShowGuide).catch(() => {}); // ved 401 vises innloggingen
// Appen ligger ofte åpen i bakgrunnen på telefonen: sjekk oppfølgingen når den vises igjen.
document.addEventListener("visibilitychange", () => { if (!document.hidden && !inviteToken) maybeCheckin(); });

// PWA: registrer service worker
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js");
  // Kopien på telefonen brukes hvis serveren er treg; har den hentet en nyere versjon av appen i bakgrunnen,
  // lastes appen på nytt når det ikke forstyrrer (ingenting skrives, arket er lukket), eller når den skjules.
  let updateReady = false;
  const reloadIfQuiet = (force = false) => {
    if (updateReady && (force || (!input.value.trim() && !sending && $("#sheet").hidden))) location.reload();
  };
  navigator.serviceWorker.addEventListener("message", (e) => {
    if (e.data === "app-updated") { updateReady = true; reloadIfQuiet(); }
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) reloadIfQuiet(!sending && !input.value.trim()); });
}

// ---------- Målemodus (feilsøking av tastaturet på iPhone) ----------
// Trykk 5 ganger raskt på overskriften for å slå av/på. Viser tallene iPhone faktisk gir,
// så vi kan rette tastaturhåndteringen ut fra fakta i stedet for antakelser.

let debugTaps = [];
$("#view-title").addEventListener("click", () => {
  const now = Date.now();
  debugTaps = [...debugTaps.filter((t) => now - t < 1500), now];
  if (debugTaps.length >= 5) {
    debugTaps = [];
    const on = !(localStorage.getItem("debugViewport") === "1");
    try { localStorage.setItem("debugViewport", on ? "1" : "0"); } catch {}
    toggleDebug(on);
  }
});

let debugBox = null, debugTimer = null, debugSnapshot = "";

function debugValues() {
  const vv = window.visualViewport;
  const r = (el) => {
    if (!el) return "–";
    const b = el.getBoundingClientRect();
    return `${Math.round(b.top)}–${Math.round(b.bottom)}`;
  };
  const form = $("#chat-form"), nav = $("nav");
  const last = chatLog.lastElementChild;
  return [
    `standalone: ${navigator.standalone ?? "?"}  typing: ${document.body.classList.contains("typing")}`,
    `screen.h: ${screen.height}  innerH: ${innerHeight}  clientH: ${document.documentElement.clientHeight}`,
    vv ? `vv.h: ${Math.round(vv.height)}  vv.top: ${Math.round(vv.offsetTop)}  vv.pageTop: ${Math.round(vv.pageTop)}`
       : "visualViewport: mangler",
    `scrollY: ${Math.round(scrollY)}  doc.h: ${document.documentElement.scrollHeight}`,
    `skjema: ${r(form)}  style.top: ${form.style.top || "–"}  vises: ${getComputedStyle(form).display}`,
    `meny: ${r(nav)}  vises: ${getComputedStyle(nav).display}`,
    `siste melding: ${r(last)}`,
  ].join("\n");
}

function renderDebug() {
  if (debugBox) debugBox.textContent = debugValues() + (debugSnapshot ? `\n— 1 s etter fokus —\n${debugSnapshot}` : "");
}

function toggleDebug(on) {
  if (on && !debugBox) {
    debugBox = document.createElement("pre");
    debugBox.style.cssText = "position:fixed;top:calc(env(safe-area-inset-top) + 4px);left:6px;right:6px;z-index:99;" +
      "margin:0;padding:6px 8px;font:11px/1.35 ui-monospace,Menlo,monospace;white-space:pre-wrap;" +
      "background:rgba(0,0,0,.78);color:#7CFC9A;border-radius:8px;pointer-events:none";
    document.body.appendChild(debugBox);
    debugTimer = setInterval(renderDebug, 250);
    window.visualViewport?.addEventListener("resize", renderDebug);
    window.visualViewport?.addEventListener("scroll", renderDebug);
    renderDebug();
  } else if (!on && debugBox) {
    clearInterval(debugTimer);
    debugBox.remove();
    debugBox = null;
    debugSnapshot = "";
  }
}

// Ta et "bilde" av tallene 1 sekund etter at skrivefeltet får fokus (når tastaturet har lagt seg)
input.addEventListener("focus", () => {
  if (!debugBox) return;
  setTimeout(() => { debugSnapshot = debugValues(); renderDebug(); }, 1000);
});

try { if (localStorage.getItem("debugViewport") === "1") toggleDebug(true); } catch {}
