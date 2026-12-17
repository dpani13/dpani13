const $ = (id) => document.getElementById(id);
const state = { mode: "text", camera: "none", style: "none", speed: "turbo", size: "preview", file: null, polling: null };

async function init() {
  const cfg = await fetch("/api/config").then((r) => r.json());
  const dev = $("device");
  dev.textContent = cfg.demo ? "Demo mode · no AI model" : cfg.device;
  if (cfg.demo) dev.classList.add("demo");
  $("negative").value = cfg.negative;
  if (cfg.max_seconds) $("seconds").max = cfg.max_seconds;
  updateLength();
  $("stepsField").hidden = true;

  for (const c of cfg.camera) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "cam" + (c.id === state.camera ? " sel" : "");
    b.innerHTML = `<span class="ic"></span><span class="nm"></span>`;
    b.querySelector(".ic").textContent = c.icon;
    b.querySelector(".nm").textContent = c.name;
    b.title = c.prompt || "No camera instruction";
    b.onclick = () => select("#cameraGrid .cam", b, () => (state.camera = c.id));
    $("cameraGrid").append(b);
  }
  for (const s of cfg.styles) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (s.id === state.style ? " sel" : "");
    b.textContent = s.name;
    b.title = s.prompt || "No style added";
    b.onclick = () => select("#styleChips .chip", b, () => (state.style = s.id));
    $("styleChips").append(b);
  }
  for (const a of cfg.aspects) $("aspect").append(new Option(a, a));
  loadGallery();
}

function select(selector, el, fn) {
  document.querySelectorAll(selector).forEach((x) => x.classList.remove("sel"));
  el.classList.add("sel");
  fn();
}

for (const [segId, key] of [["speedSeg", "speed"], ["sizeSeg", "size"]]) {
  $(segId).querySelectorAll("button").forEach((b) =>
    b.addEventListener("click", () => {
      $(segId).querySelectorAll("button").forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      state[key] = b.dataset.v;
      $("stepsField").hidden = state.speed === "turbo";
      updateLength();
    })
  );
}

document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
    t.classList.add("active");
    state.mode = t.dataset.mode;
    $("drop").classList.toggle("hidden", state.mode !== "image");
  })
);

function setFile(f) {
  if (!f) return;
  state.file = f;
  const p = $("preview");
  p.src = URL.createObjectURL(f);
  p.hidden = false;
  $("dropText").hidden = true;
}
$("image").addEventListener("change", (e) => setFile(e.target.files[0]));
const drop = $("drop");
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  setFile(e.dataTransfer.files[0]);
});

function updateLength() {
  const sec = +$("seconds").value;
  $("secondsVal").textContent = sec >= 60 ? "1 min" : sec + "s";
  const parts = sec <= 4 ? 1 : Math.ceil((sec - 4) / 4) + 1;
  const hints = [];
  if (parts > 1) hints.push(`Made in ${parts} parts that continue from each other.`);
  if (state.speed === "quality") hints.push("Quality is several times slower than Turbo.");
  $("lengthHint").textContent = hints.join(" ");
}
$("seconds").addEventListener("input", updateLength);
$("steps").addEventListener("input", updateLength);
$("steps").addEventListener("input", (e) => ($("stepsVal").textContent = e.target.value));

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  if (state.mode === "image" && !state.file) return showError("Choose a photo to animate first.");
  const fd = new FormData();
  fd.append("prompt", $("prompt").value);
  fd.append("camera", state.camera);
  fd.append("style", state.style);
  fd.append("aspect", $("aspect").value);
  fd.append("seconds", $("seconds").value);
  fd.append("steps", $("steps").value);
  fd.append("seed", $("seed").value);
  fd.append("negative_prompt", $("negative").value);
  fd.append("speed", state.speed);
  fd.append("size", state.size);
  if (state.mode === "image" && state.file) fd.append("image", state.file);

  $("go").disabled = true;
  const res = await fetch("/api/generate", { method: "POST", body: fd });
  const job = await res.json();
  if (!res.ok) {
    $("go").disabled = false;
    return showError(job.detail || "Something went wrong.");
  }
  track(job.id);
});

function track(id) {
  $("empty").hidden = true;
  $("video").hidden = true;
  $("progress").hidden = false;
  clearInterval(state.polling);
  state.polling = setInterval(async () => {
    const job = await fetch(`/api/jobs/${id}`).then((r) => r.json());
    $("bar").style.width = Math.round(job.progress * 100) + "%";
    $("status").textContent = job.message;
    if (job.device) $("device").textContent = job.device;
    if (job.status === "done" || job.status === "error") {
      clearInterval(state.polling);
      $("go").disabled = false;
      $("progress").hidden = true;
      if (job.status === "done") {
        play(job.video);
        loadGallery();
      } else {
        $("empty").hidden = false;
        showError(job.message);
      }
    }
  }, 1000);
}

function play(src) {
  const v = $("video");
  v.src = src;
  v.hidden = false;
  $("empty").hidden = true;
  v.play().catch(() => {});
}

function showError(msg) {
  $("error").textContent = msg;
  $("error").hidden = !msg;
}

async function loadGallery() {
  const items = await fetch("/api/gallery").then((r) => r.json());
  const g = $("gallery");
  g.innerHTML = "";
  for (const it of items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<video muted loop playsinline preload="metadata"></video>
      <div class="meta"><p></p><div class="actions">
        <a download>Download</a><button type="button">Delete</button></div></div>`;
    const v = card.querySelector("video");
    v.src = it.video;
    v.onmouseenter = () => v.play().catch(() => {});
    v.onmouseleave = () => v.pause();
    v.onclick = () => play(it.video);
    card.querySelector("p").textContent = it.prompt;
    card.querySelector("a").href = it.video;
    card.querySelector("button").onclick = async () => {
      await fetch(`/api/gallery/${it.id}`, { method: "DELETE" });
      loadGallery();
    };
    g.append(card);
  }
  if (!items.length) g.innerHTML = `<p style="color:var(--muted);font-size:13px">Nothing yet. Make your first clip.</p>`;
}

init();
