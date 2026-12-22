const $ = (s, r = document) => r.querySelector(s);
const LABEL = { queued: "Waiting", rendering: "Rendering", review: "Needs your review", approved: "Ready to post",
  posting: "Posting", posted: "Posted", failed: "Render failed", rejected: "Rejected", check: "Check Instagram" };
const BUTTONS = { review: [["approve", "Approve"], ["reject", "Reject"]], approved: [["post", "Post now"], ["reject", "Reject"]],
  queued: [["reject", "Cancel"]], failed: [["retry", "Try again"], ["reject", "Dismiss"]], rejected: [["approve", "Approve after all"]],
  check: [["was-posted", "It's there"], ["not-posted", "It's not there"]] };
const cards = new Map();
let filled = false;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong.");
  return data;
}
function say(msg) { $("#notice").textContent = msg; $("#notice").hidden = !msg; }
async function run(fn) { try { say(""); await fn(); await refresh(); } catch (e) { say(e.message); } }
function el(tag, text, cls) { const n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; return n; }

function build(r) {
  const card = el("article");
  if (["queued", "rendering", "failed"].includes(r.status)) card.append(el("div", r.message, "blank"));
  else {
    const v = el("video");
    Object.assign(v, { src: `/video/${r.id}#t=0.1`, controls: true, loop: true, playsInline: true, preload: "metadata" });
    card.append(v);
  }
  const info = el("div", "", "info");
  info.append(el("h3", r.idea.hook), el("p", `${LABEL[r.status]} · ${r.idea.title}`));
  if (r.warning) info.append(el("p", `Possible problem: ${r.warning.toLowerCase()}`, "warn"));
  if (r.message && !["queued", "rendering", "failed"].includes(r.status)) info.append(el("p", r.message, "warn"));
  if (r.metrics) info.append(el("p", `${r.metrics.views ?? 0} views · ${r.metrics.shares ?? 0} shares · ${r.metrics.saved ?? 0} saves`));
  if (["review", "approved"].includes(r.status)) {
    const t = el("textarea");
    t.value = r.caption; t.maxLength = 2200; t.setAttribute("aria-label", "Caption");
    t.onchange = () => run(() => api(`/api/reels/${r.id}/caption`, { caption: t.value }));
    info.append(t);
  }
  const acts = el("div", "", "acts");
  for (const [action, label] of BUTTONS[r.status] || []) {
    const b = el("button", label, action === "approve" && r.status === "review" ? "primary" : "");
    b.onclick = () => { if (action !== "post" || confirm("Publish this Reel to Instagram now?")) run(() => api(`/api/reels/${r.id}/${action}`, {})); };
    acts.append(b);
  }
  info.append(acts); card.append(info);
  return card;
}

async function refresh() {
  const s = await api("/api/state"), box = $("#reels"), seen = new Set();
  const shown = s.reels.filter((r) => r.status !== "rejected");
  // Rebuild only cards that changed, so videos and half-typed captions aren't interrupted.
  shown.forEach((r, i) => {
    seen.add(r.id);
    const key = JSON.stringify([r.status, r.message, r.warning, r.metrics]);
    let c = cards.get(r.id);
    if (!c || c.key !== key) { const n = build(r); if (c) c.node.replaceWith(n); c = { key, node: n }; cards.set(r.id, c); }
    if (r.status === "rendering") $(".blank", c.node).textContent = `${r.message} (${Math.round(r.progress * 100)}%)`;
    if (box.children[i] !== c.node) box.insertBefore(c.node, box.children[i] || null);
  });
  for (const [id, c] of cards) if (!seen.has(id)) { c.node.remove(); cards.delete(id); }
  if (!shown.length) box.replaceChildren(el("p", "No Reels yet. Make one to see how they look."));
  else [...box.children].forEach((n) => n.tagName === "P" && n.remove());

  const n = (st) => s.reels.filter((r) => r.status === st).length;
  $("#summary").textContent = `${n("review")} to review, ${n("approved")} ready to post, ${n("posted")} posted` + (s.demo ? ". Demo mode: placeholder pictures, posting is off." : "");
  $("#ig").textContent = s.post_error || (s.connected ? "Token added." : "Not connected. The README explains the one-time setup.");
  if (s.make_error) say(s.make_error);
  $("#make").textContent = !s.paid ? "Make a Reel" : `Make a Reel (about $${s.reel_cost.toFixed(2)})`;
  for (const n of document.querySelectorAll("[data-engine]")) n.hidden = (n.dataset.engine === "paid") !== s.paid;
  $("#spent").textContent = `About $${s.spent.toFixed(2)} used this month` + (s.has_key ? "" : ". Add your fal.ai key to start.");
  if (!filled) {
    filled = true;
    const f = $("#settings");
    for (const k of ["make_enabled", "post_enabled", "need_approval"]) f[k].checked = s.settings[k];
    f.queue_size.value = s.settings.queue_size; f.local_size.value = s.settings.local_size; f.quality.value = s.settings.quality; f.monthly_limit.value = s.settings.monthly_limit ?? ""; f.post_times.value = s.settings.post_times.join(", ");
  }
  const best = Object.values(s.weights).flatMap(Object.entries).filter(([, w]) => w > 1.05).sort((a, b) => b[1] - a[1]).slice(0, 5);
  $("#learned").hidden = !best.length;
  $("#learned ul").replaceChildren(...best.map(([k, w]) => el("li", `${k.replaceAll("_", " ")}: chosen ${w}× as often`)));
}

$("#make").onclick = () => run(() => api("/api/reels", {}));
$("#test").onclick = () => run(async () => { const r = await api("/api/test-connection", {}); say(`Connected to @${r.username}.`); });
$("#settings").onsubmit = (e) => {
  e.preventDefault();
  const f = e.target;
  if (!f.need_approval.checked && f.post_enabled.checked && !confirm("Reels will be published without anyone watching them first. Continue?")) return;
  run(async () => {
    await api("/api/settings", { make_enabled: f.make_enabled.checked, post_enabled: f.post_enabled.checked,
      need_approval: f.need_approval.checked, queue_size: +f.queue_size.value, local_size: f.local_size.value, quality: f.quality.value, monthly_limit: f.monthly_limit.value === "" ? null : +f.monthly_limit.value,
      post_times: f.post_times.value.split(",").map((t) => t.trim()).filter(Boolean) });
    say("Saved.");
  });
};
refresh().catch((e) => say(e.message));
setInterval(() => refresh().catch(() => say("Worldloop isn't running. Start it again to continue.")), 3000);
