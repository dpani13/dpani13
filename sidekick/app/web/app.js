// Sidekick's page. It asks the local server for the chat's current view and redraws when it changes.
const $ = (id) => document.getElementById(id);
const IDEAS = [
  "Plan a 3-day trip to Lisbon as a printable PDF",
  "Build me a budget spreadsheet for a household of two",
  "Write a small program that renames my photos by date",
  "Explain my electricity bill (I'll attach it)",
];
let app = { chats: [] };   // what /api/state last said
let current = null;        // id of the open chat
let view = { version: -1, items: [], status: "idle" };
let attached = [];         // paths of files uploaded for the next message
let opened = new Set();    // activity lists the person expanded
let timer = null;

async function call(method, path, body, raw) {
  const options = { method, headers: {} };
  if (raw) options.body = raw;
  else if (body) { options.body = JSON.stringify(body); options.headers["Content-Type"] = "application/json"; }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Something went wrong.");
  return data;
}

function esc(text) {
  return text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// A small Markdown renderer: enough for the assistant's replies, and it escapes everything first.
function inline(text) {
  return esc(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

function markdown(source) {
  const out = [];
  const lines = source.split("\n");
  let i = 0;
  const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const code = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) code.push(lines[i]);
      i++;
      out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
    } else if (/^#{1,4} /.test(line)) {
      out.push(`<h3>${inline(line.replace(/^#+ /, ""))}</h3>`);
      i++;
    } else if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || "")) {
      let html = `<table><tr>${cells(line).map((c) => `<th>${c}</th>`).join("")}</tr>`;
      for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++)
        html += `<tr>${cells(lines[i]).map((c) => `<td>${c}</td>`).join("")}</tr>`;
      out.push(html + "</table>");
    } else if (/^\s*([-*]|\d+\.) /.test(line)) {
      const tag = /^\s*\d+\. /.test(line) ? "ol" : "ul";
      const rows = [];
      for (; i < lines.length && /^\s*([-*]|\d+\.) /.test(lines[i]); i++)
        rows.push(`<li>${inline(lines[i].replace(/^\s*([-*]|\d+\.) /, ""))}</li>`);
      out.push(`<${tag}>${rows.join("")}</${tag}>`);
    } else if (!line.trim()) {
      i++;
    } else {
      const para = [];
      for (; i < lines.length && lines[i].trim() && !/^(```|#{1,4} |\s*([-*]|\d+\.) )/.test(lines[i]); i++)
        para.push(inline(lines[i]));
      out.push(`<p>${para.join("<br>")}</p>`);
    }
  }
  return out.join("");
}

const STATE_NOTE = { failed: " (didn't work)", blocked: " (blocked as too risky)", declined: " (you said no)",
  stopped: " (stopped)" };

function drawLog() {
  const log = $("log");
  const pinned = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  const html = [];
  if (!view.items.length && view.status !== "loading") {
    html.push(`<div class="empty"><h1>What do you want done?</h1>
      <p>Tell Sidekick the goal. It works out the steps and does them on its own cloud computer.</p>
      <div class="ideas">${IDEAS.map((t) => `<button type="button" data-idea="${esc(t)}">${esc(t)}</button>`).join("")}</div></div>`);
  }
  for (let i = 0; i < view.items.length; i++) {
    const item = view.items[i];
    if (item.kind === "user") html.push(`<div class="msg user">${esc(item.text)}</div>`);
    else if (item.kind === "assistant") html.push(`<div class="msg assistant">${markdown(item.text)}</div>`);
    else if (item.kind === "error") html.push(`<div class="msg error">${esc(item.text)}</div>`);
    else if (item.kind === "tool") {
      const group = [];
      for (; i < view.items.length && view.items[i].kind === "tool"; i++) group.push(view.items[i]);
      i--;
      const steps = group.filter((t) => t.state !== "ask");
      if (steps.length) {
        const key = steps[0].id;
        const rows = steps.map((t) => `<li class="${t.state}">${esc(t.label)}${STATE_NOTE[t.state] || ""}
          ${t.detail ? `<code>${esc(t.detail)}</code>` : ""}</li>`).join("");
        html.push(`<details class="work" data-key="${key}" ${opened.has(key) ? "open" : ""}>
          <summary>${steps.length === 1 ? esc(steps[0].label) : `Did ${steps.length} things`}</summary><ul>${rows}</ul></details>`);
      }
      for (const t of group.filter((t) => t.state === "ask")) {
        html.push(`<div class="ask"><p>Sidekick wants your OK before it does this:</p>
          <pre>${esc(t.detail)}</pre><div class="buttons">
          <button class="primary" data-decide="${t.id}" data-allow="1">Allow</button>
          <button data-decide="${t.id}">Don't allow</button></div></div>`);
      }
    }
  }
  if (view.status === "working") html.push(`<div class="busy">Working on it</div>`);
  if (view.status === "loading") html.push(`<div class="busy">Opening chat</div>`);
  log.innerHTML = html.join("");
  if (pinned) log.scrollTop = log.scrollHeight;
}

function drawChrome() {
  const active = ["working", "needs_you", "loading"].includes(view.status);
  $("stop").hidden = !active || view.status === "loading";
  $("send").disabled = ["ended", "budget", "loading"].includes(view.status);
  const banner = $("banner");
  banner.hidden = !["budget", "ended"].includes(view.status);
  if (view.status === "budget") {
    banner.innerHTML = `<span>This chat reached its spending limit, so Sidekick paused.</span>
      <button id="more" class="primary">Allow $${Math.max(app.budget_usd, 1)} more</button>`;
  } else if (view.status === "ended") {
    banner.innerHTML = `<span>This chat has ended. Start a new one to keep going.</span>`;
  }
}

function drawSide() {
  $("chats").innerHTML = app.chats.map((c) =>
    `<button data-chat="${c.id}" class="${c.id === current ? "on" : ""}" title="${esc(c.title)}">${esc(c.title)}</button>`).join("");
  $("web").checked = app.web;
  $("web-note").textContent = app.web
    ? "On for new chats: Sidekick can search and read the web, and its cloud computer can reach any site. Don't give it secrets you wouldn't want sent out."
    : "Off: Sidekick can't search the web or reach websites. Turn on for research and live information.";
  $("budget-note").textContent = app.budget_usd
    ? `Each chat pauses at $${app.budget_usd} of usage until you allow more.` : "No spending limit per chat.";
}

function drawAttached() {
  $("attached").innerHTML = attached.map((p) => `<span>${esc(p.split("/").pop())}</span>`).join("");
}

async function refresh(sync) {
  if (!current) return;
  const chat = current;
  try {
    const next = await call("GET", `/api/chats/${chat}${sync ? "?sync=true" : ""}`);
    if (chat !== current) return;
    const settled = next.status === "idle" && view.status !== "idle";
    if (next.version !== view.version || next.status !== view.status) {
      view = next;
      drawLog();
      drawChrome();
    }
    if (settled || sync) loadMade();
  } catch (error) {
    view = { version: -1, items: [{ kind: "error", text: error.message }], status: "idle" };
    drawLog();
    drawChrome();
  }
  clearTimeout(timer);
  if (["working", "needs_you", "loading"].includes(view.status)) timer = setTimeout(refresh, 1000);
}

async function loadMade() {
  const chat = current;
  const files = await call("GET", `/api/chats/${chat}/files`).catch(() => []);
  if (chat !== current) return;
  $("made").hidden = !files.length;
  $("made").innerHTML = "Files Sidekick made:" + files.map((f) =>
    `<a href="/api/chats/${chat}/files/${f.id}" download>${esc(f.name)}</a>`).join("");
}

function openChat(id) {
  current = id;
  localStorage.setItem("sidekick-chat", id);
  view = { version: -1, items: [], status: "loading" };
  attached = [];
  opened = new Set();
  $("made").hidden = true;
  drawSide(); drawLog(); drawChrome(); drawAttached();
  refresh(true);
  $("text").focus();
}

async function newChat() {
  $("new").disabled = true;
  try {
    const chat = await call("POST", "/api/chats");
    app.chats.unshift(chat);
    openChat(chat.id);
  } catch (error) { alert(error.message); }
  $("new").disabled = false;
}

async function send(text) {
  text = (text ?? $("text").value).trim();
  if (!text || $("send").disabled) return;
  if (!current) await newChat();
  if (!current) return;
  const files = attached;
  $("text").value = ""; attached = []; grow(); drawAttached();
  view.items.push({ kind: "user", text });
  view.status = "working";
  drawLog(); drawChrome();
  $("log").scrollTop = $("log").scrollHeight;
  try {
    await call("POST", `/api/chats/${current}/messages`, { text, attached: files });
    const entry = app.chats.find((c) => c.id === current);
    if (entry && entry.title === "New chat") { entry.title = text.slice(0, 60); drawSide(); }
  } catch (error) {
    view.items.push({ kind: "error", text: error.message });
    view.status = "idle";
    drawLog(); drawChrome();
    return;
  }
  refresh();
}

function grow() {
  const box = $("text");
  box.style.height = "auto";
  box.style.height = box.scrollHeight + "px";
}

function showSetup() {
  $("setup").hidden = app.ready;
  $("talk").hidden = !app.ready;
  $("side").hidden = !app.ready;
  $("key-form").hidden = !app.needs_key;
  document.querySelector("#setup .hint").hidden = !app.needs_key;
  $("retry").hidden = app.needs_key;
  $("setup-text").textContent = app.needs_key
    ? `${app.error} Paste one below. Usage is billed to your Anthropic account.` : app.error;
}

async function start() {
  app = await call("GET", "/api/state");
  showSetup();
  if (!app.ready) return;
  drawSide();
  const last = localStorage.getItem("sidekick-chat");
  const chat = app.chats.find((c) => c.id === last) || app.chats[0];
  if (chat) openChat(chat.id);
  else { view.status = "idle"; drawLog(); drawChrome(); }
}

$("composer").addEventListener("submit", (e) => { e.preventDefault(); send(); });
$("text").addEventListener("input", grow);
$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
$("new").addEventListener("click", newChat);
$("stop").addEventListener("click", () => call("POST", `/api/chats/${current}/stop`).then(() => refresh()));
$("chats").addEventListener("click", (e) => { if (e.target.dataset.chat) openChat(e.target.dataset.chat); });
$("retry").addEventListener("click", start);

$("key-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { await call("POST", "/api/key", { key: $("key").value }); $("key").value = ""; start(); }
  catch (error) { $("setup-text").textContent = error.message; }
});

$("web").addEventListener("change", async () => {
  $("web").disabled = true;
  try { app = await call("POST", "/api/settings", { web: $("web").checked }); }
  catch (error) { alert(error.message); }
  $("web").disabled = false;
  drawSide();
});

$("log").addEventListener("click", async (e) => {
  const t = e.target;
  if (t.dataset.idea) send(t.dataset.idea);
  if (t.dataset.decide) {
    t.parentElement.querySelectorAll("button").forEach((b) => (b.disabled = true));
    await call("POST", `/api/chats/${current}/decisions`, { id: t.dataset.decide, allow: !!t.dataset.allow })
      .catch((error) => alert(error.message));
    refresh();
  }
});
$("log").addEventListener("toggle", (e) => {
  const key = e.target.dataset && e.target.dataset.key;
  if (key) e.target.open ? opened.add(key) : opened.delete(key);
}, true);

$("banner").addEventListener("click", async (e) => {
  if (e.target.id !== "more") return;
  e.target.disabled = true;
  await call("POST", `/api/chats/${current}/budget`).catch((error) => alert(error.message));
  refresh(true);
});

$("file").addEventListener("change", async () => {
  if (!current) await newChat();
  for (const file of $("file").files) {
    try {
      const done = await call("PUT", `/api/chats/${current}/files?name=${encodeURIComponent(file.name)}`, null, file);
      attached.push(done.path);
    } catch (error) { alert(`${file.name}: ${error.message}`); }
  }
  $("file").value = "";
  drawAttached();
});

start();
