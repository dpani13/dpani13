"use strict";
const $ = id => document.getElementById(id);
const KEY = "rigshot.settings";
let cfg = null, clips = [], selected = null, picture = null, pictureFrom = null, sending = false, timer = null;
let pick = { move: "push_in", look: "none", fmt: "tall", seconds: 3, speed: "fast" };
try { Object.assign(pick, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const k in attrs || {}) {
    const v = attrs[k];
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids) if (kid != null) n.append(kid);
  return n;
}
async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Rigshot couldn't do that. Try again.");
  return data;
}
const name = (list, key) => (cfg[list].find(x => x.key === key) || { name: key }).name;
const remember = () => { try { localStorage.setItem(KEY, JSON.stringify(pick)); } catch (e) {} };

/* ---------- controls ---------- */
function radios(box, items, field, draw) {
  box.replaceChildren();
  for (const it of items) {
    const b = draw(it);
    b.type = "button"; b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(pick[field] === it.key));
    b.addEventListener("click", () => {
      pick[field] = it.key; remember();
      for (const o of box.children) o.setAttribute("aria-checked", String(o === b));
    });
    box.append(b);
  }
}
function drawControls() {
  for (const [f, list] of [["move", "moves"], ["look", "looks"], ["fmt", "formats"], ["speed", "speeds"]])
    if (!cfg[list].some(x => x.key === pick[f])) pick[f] = cfg[list][0].key;
  if (!cfg.lengths.includes(pick.seconds)) pick.seconds = cfg.lengths[0];
  radios($("moves"), cfg.moves, "move", m => {
    const b = el("button", { class: "move" },
      el("span", { class: "vf", "aria-hidden": "true" }, el("span", { class: "sc" }, el("span", { class: "bgl" }), el("span", { class: "fgl" }))),
      el("b", { text: m.name }), el("small", { text: m.blurb }));
    b.style.setProperty("--cam", m.key === "vertigo" || m.key === "locked" ? "still" : m.key);
    if (m.key === "vertigo") b.style.setProperty("--bgcam", "vertigo_bg");
    if (m.key === "locked") b.style.setProperty("--sub", "sway");
    return b;
  });
  const chip = it => el("button", { class: "chip", text: it.name });
  radios($("looks"), cfg.looks, "look", chip);
  radios($("formats"), cfg.formats, "fmt", chip);
  radios($("speeds"), cfg.speeds, "speed", chip);
  radios($("lengths"), cfg.lengths.map(s => ({ key: s, name: s + " seconds" })), "seconds", chip);
  $("mode").textContent = cfg.demo
    ? "Demo mode: camera moves are applied to a flat picture, no AI"
    : "Rendering on this computer's graphics card";
}

/* ---------- start picture ---------- */
function setPicture(dataUrl, fromId) {
  picture = dataUrl; pictureFrom = fromId || null;
  const has = !!(dataUrl || fromId);
  $("picked").hidden = !has; $("picBtn").hidden = has; $("picHint").hidden = has;
  if (has) $("picImg").src = dataUrl || "/source/" + fromId;
}
function readPicture(file) {
  if (!file || !/^image\//.test(file.type)) return fail("That file isn't a picture. Use a JPEG or PNG.");
  const url = URL.createObjectURL(file), img = new Image();
  img.onload = () => {
    const k = Math.min(1, 1536 / Math.max(img.width, img.height));
    const c = el("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    URL.revokeObjectURL(url); fail(""); setPicture(c.toDataURL("image/jpeg", 0.9));
  };
  img.onerror = () => { URL.revokeObjectURL(url); fail("That picture couldn't be opened. Try a JPEG or PNG."); };
  img.src = url;
}
$("picBtn").onclick = () => $("picFile").click();
$("picFile").onchange = e => { readPicture(e.target.files[0]); e.target.value = ""; };
$("picClear").onclick = () => setPicture(null);
const box = $("picBox");
box.addEventListener("dragover", e => { e.preventDefault(); box.classList.add("drag"); });
box.addEventListener("dragleave", () => box.classList.remove("drag"));
box.addEventListener("drop", e => { e.preventDefault(); box.classList.remove("drag"); readPicture(e.dataTransfer.files[0]); });

/* ---------- shot list ---------- */
let plan = null, planAt = null;
try { plan = JSON.parse(localStorage.getItem(KEY + ".plan") || "null"); } catch (e) {}
function readPlan(text) {
  let d;
  try { d = JSON.parse(text); } catch (e) { throw new Error("That isn't a shot list. Copy it again with the Copy shot list button and paste all of it."); }
  const shots = Array.isArray(d) ? d : d && d.shots;
  if (!Array.isArray(shots) || !shots.length) throw new Error("That shot list has no shots in it.");
  const has = (list, key) => cfg[list].some(x => x.key === key);
  return { title: String((d && d.title) || "Shot list").slice(0, 80), shots: shots.slice(0, 200).map((s, i) => ({
    n: Number(s.n) || i + 1, name: String(s.name || "Shot " + (i + 1)).slice(0, 80), subject: String(s.subject || "").slice(0, 600),
    move: has("moves", s.move) ? s.move : cfg.moves[0].key, look: has("looks", s.look) ? s.look : cfg.looks[0].key,
    fmt: has("formats", s.fmt) ? s.fmt : cfg.formats[0].key, seconds: cfg.lengths.includes(s.seconds) ? s.seconds : cfg.lengths[0] })) };
}
function drawPlan() {
  const has = !!plan;
  $("planName").textContent = has ? plan.title + " · " + plan.shots.length + " shots" : "";
  $("planHint").hidden = has; $("planText").hidden = has; $("planLoad").hidden = has; $("planClear").hidden = !has;
  const made = new Set(clips.filter(c => c.status === "done").map(c => c.subject));
  $("planList").replaceChildren(...(has ? plan.shots : []).map(s => el("button", { type: "button",
    class: made.has(s.subject) ? "shotdone" : null, "aria-current": planAt === s.n ? "true" : null,
    onclick: () => {
      planAt = s.n; $("subject").value = s.subject;
      Object.assign(pick, { move: s.move, look: s.look, fmt: s.fmt, seconds: s.seconds });
      remember(); drawControls(); setPicture(null); drawPlan();
    } }, el("i", { text: String(s.n).padStart(2, "0") }), el("b", { text: s.name }), el("small", { text: name("moves", s.move) }))));
}
$("planLoad").onclick = () => {
  const e = $("planErr");
  try { plan = readPlan($("planText").value); e.hidden = true; $("planText").value = ""; }
  catch (x) { e.hidden = false; e.textContent = x.message; return; }
  try { localStorage.setItem(KEY + ".plan", JSON.stringify(plan)); } catch (x) {}
  drawPlan();
};
$("planClear").onclick = () => { plan = null; planAt = null; try { localStorage.removeItem(KEY + ".plan"); } catch (x) {} drawPlan(); };

/* ---------- making clips ---------- */
function fail(msg) { $("err").hidden = !msg; $("err").textContent = msg || ""; }
async function roll(settings) {
  if (sending) return;
  sending = true; $("roll").disabled = true; fail("");
  try {
    const { id } = await api("/api/clips", settings);
    selected = id; await refresh();
    if (matchMedia("(max-width: 900px)").matches) $("stage").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { fail(e.message); }
  finally { sending = false; $("roll").disabled = false; }
}
$("desk").addEventListener("submit", e => {
  e.preventDefault();
  roll({ subject: $("subject").value, ...pick, picture, picture_from: pictureFrom });
});
$("subject").addEventListener("input", () => { try { localStorage.setItem(KEY + ".subject", $("subject").value); } catch (e) {} });

/* ---------- stage and takes ---------- */
const active = c => c.status === "queued" || c.status === "rendering";
function elapsed(c) {
  if (c.status !== "rendering" || !c.started) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - c.started));
  return s < 60 ? s + " s so far" : Math.floor(s / 60) + " min " + (s % 60) + " s so far";
}
function drawStage() {
  const st = $("stage"), c = clips.find(x => x.id === selected);
  if (!c) {
    st.replaceChildren(el("div", { class: "empty" },
      el("h3", { text: "Nothing shot yet" }),
      el("p", { text: "Describe a shot or add a picture, choose how the camera moves, then press Roll camera. Your takes collect here." })));
    st.dataset.sig = ""; return;
  }
  // Rebuild only when something visible changed, so a playing video isn't restarted.
  const sig = [c.id, c.status, c.message].join("|");
  if (st.dataset.sig === sig) {
    const pct = st.querySelector("[data-pct]"), bar = st.querySelector(".meter i"), el2 = st.querySelector("[data-el]");
    if (pct) pct.textContent = Math.round(c.progress * 100) + "%";
    if (bar) bar.style.width = Math.round(c.progress * 100) + "%";
    if (el2) el2.textContent = elapsed(c);
    return;
  }
  st.dataset.sig = sig;
  const f = cfg.formats.find(x => x.key === c.fmt) || { w: 9, h: 16 };
  const screen = el("div", { class: "screen" });
  screen.style.setProperty("--arw", f.w); screen.style.setProperty("--arh", f.h);
  if (c.status === "done") {
    screen.append(el("video", { src: "/video/" + c.id, poster: "/thumb/" + c.id, controls: true, loop: true, autoplay: true, muted: true, playsinline: true }));
  } else if (c.status === "failed") {
    screen.append(el("div", { class: "wait" }, el("b", { text: "Cut" }), el("span", { text: "This take didn't render." })));
  } else {
    const bar = el("i"); bar.style.width = Math.round(c.progress * 100) + "%";
    screen.append(el("div", { class: "wait" },
      el("b", { "data-pct": true, text: c.status === "queued" ? "…" : Math.round(c.progress * 100) + "%" }),
      el("div", { class: "meter" }, bar),
      el("span", { text: c.status === "queued" ? "Waiting for the take ahead of it" : c.message || "Rendering" }),
      el("span", { "data-el": true, text: elapsed(c) })));
  }
  const acts = el("div", { class: "acts" });
  if (c.status === "done") acts.append(el("a", { class: "main", href: "/video/" + c.id, download: "rigshot-" + c.id + ".mp4", text: "Download" }));
  if (!active(c)) acts.append(el("button", { type: "button", text: "Another take", title: "Same settings, new result",
    onclick: () => roll({ subject: c.subject, move: c.move, look: c.look, fmt: c.fmt, seconds: c.seconds, speed: c.speed, picture_from: c.has_image ? c.id : null }) }));
  acts.append(el("button", { type: "button", text: "Reuse settings", onclick: () => reuse(c) }));
  const del = el("button", { type: "button", text: "Delete" });
  del.onclick = async () => {
    if (!del.dataset.sure) { del.dataset.sure = "1"; del.textContent = "Really delete?"; return; }
    try { await api("/api/clips/" + c.id + "/delete", {}); } catch (e) {}
    selected = null; refresh();
  };
  acts.append(del);
  const row = (k, v) => [el("dt", { text: k }), el("dd", { text: v })];
  st.replaceChildren(screen, el("div", { class: "slate" },
    el("h3", { text: "Take " + c.id }),
    el("dl", null, ...row("Move", name("moves", c.move)), ...row("Look", name("looks", c.look)),
      ...row("Shape", name("formats", c.fmt)), ...row("Length", c.seconds + " s"),
      ...row("Speed", name("speeds", c.speed)), ...row("From", c.has_image ? "Your picture" : "Words only"),
      ...(c.took ? row("Took", c.took < 90 ? c.took + " s" : Math.round(c.took / 60) + " min") : [])),
    c.subject ? el("p", { class: "desc", text: c.subject }) : null,
    c.status === "failed" ? el("p", { class: "bad", text: c.message || "Rendering failed." }) : null,
    acts));
}
function reuse(c) {
  $("subject").value = c.subject || "";
  Object.assign(pick, { move: c.move, look: c.look, fmt: c.fmt, seconds: c.seconds, speed: c.speed });
  remember(); drawControls();
  setPicture(null, c.has_image ? c.id : null);
  $("subject").focus();
}
function drawTakes() {
  const box = $("takes");
  $("count").textContent = clips.length ? "(" + clips.length + ")" : "";
  if (!clips.length) { box.replaceChildren(el("p", { class: "none", text: "No takes yet." })); return; }
  box.replaceChildren(...clips.map(c => {
    const b = el("button", { type: "button", class: "take" + (c.status === "done" ? "" : c.status === "failed" ? " busy failed" : " busy"),
      "aria-current": c.id === selected ? "true" : null, "aria-label": "Take " + c.id + ", " + name("moves", c.move),
      onclick: () => { selected = c.id; draw(); } });
    if (c.status === "done") b.append(el("img", { src: "/thumb/" + c.id, alt: "", loading: "lazy" }));
    const state = c.status === "done" ? name("moves", c.move) : c.status === "failed" ? "Failed"
      : c.status === "queued" ? "Waiting" : Math.round(c.progress * 100) + "%";
    b.append(el("span", { class: "tag" }, el("b", { text: "Take " + c.id }), el("span", { text: state })));
    return b;
  }));
}
function draw() { drawStage(); drawTakes(); if (cfg && plan) drawPlan(); }
async function refresh() {
  clearTimeout(timer);
  try {
    clips = (await api("/api/clips")).clips;
    if (!clips.some(c => c.id === selected)) selected = clips.length ? clips[0].id : null;
    draw();
  } catch (e) { /* the studio was closed; keep the page as it is and try again */ }
  timer = setTimeout(refresh, clips.some(active) ? 1000 : 6000);
}

(async function start() {
  try { $("subject").value = localStorage.getItem(KEY + ".subject") || ""; } catch (e) {}
  try { cfg = await api("/api/state"); }
  catch (e) { fail("Rigshot isn't running. Start it again with start.bat, then reload this page."); return; }
  clips = cfg.clips; selected = clips.length ? clips[0].id : null;
  drawControls(); drawPlan(); if (plan) $("plan").open = true; draw(); refresh();
})();
