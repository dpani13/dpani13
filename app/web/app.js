const $ = (id) => document.getElementById(id);
const state = { mode: "text", camera: "none", style: "none", speed: "turbo", size: "preview", file: null, polling: null };
const isStaticPreview = location.hostname.endsWith("github.io");

async function init() {
  let cfg;
  if (isStaticPreview) {
    cfg = {
      demo: true,
      device: "Static preview",
      negative: "worst quality, inconsistent motion, blurry, jittery, distorted, watermark, text",
      max_seconds: 60,
      camera: [{ id: "none", name: "Free", icon: "✦", prompt: "" }, { id: "orbit", name: "Orbit", icon: "↻", prompt: "" }, { id: "push_in", name: "Push In", icon: "⇥", prompt: "" }],
      styles: [{ id: "none", name: "Natural", prompt: "" }, { id: "cinematic", name: "Cinematic", prompt: "" }, { id: "neon", name: "Neon Night", prompt: "" }],
      aspects: ["16:9", "9:16", "1:1", "4:3"],
    };
    $("staticNotice").hidden = false;
  } else {
    cfg = await fetch("./api/config").then((r) => r.json());
  }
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
  if (isStaticPreview) {
    return showError("This is a static preview. Run Driftcam locally to generate clips.");
  }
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
  const res = await fetch("./api/generate", { method: "POST", body: fd });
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
    const job = await fetch(`./api/jobs/${id}`).then((r) => r.json());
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
  const items = isStaticPreview
    ? [
        { id: "preview-1", prompt: "A lone surfer paddles out at sunrise", camera: "push_in", style: "cinematic", aspect: "16:9", seconds: 4, video: "" },
        { id: "preview-2", prompt: "A neon-lit taxi crosses a rainy city street", camera: "tracking", style: "neon", aspect: "9:16", seconds: 6, video: "" },
        { id: "preview-3", prompt: "Wildflowers moving slowly in an evening breeze", camera: "orbit", style: "natural", aspect: "1:1", seconds: 4, video: "" },
      ]
    : await fetch("./api/gallery").then((r) => r.json());
  const g = $("gallery");
  g.innerHTML = "";
  $("galleryCount").textContent = `${items.length} ${items.length === 1 ? "clip" : "clips"}`;
  for (const [index, it] of items.entries()) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div class="card-media">
        <span class="clip-label"></span>
        <span class="clip-duration"></span>
        <video muted loop playsinline preload="metadata"></video>
      </div>
      <div class="meta">
        <p class="prompt"></p>
        <div class="clip-tags"></div>
        <div class="actions">
          <a download>Download</a><button type="button">Delete</button>
        </div>
      </div>`;
    card.querySelector(".clip-label").textContent = `CLIP ${String(items.length - index).padStart(2, "0")}`;
    card.querySelector(".clip-duration").textContent = `${it.seconds || 0}s`;
    const v = card.querySelector("video");
    if (it.video) {
      v.src = it.video;
      v.onmouseenter = () => v.play().catch(() => {});
      v.onmouseleave = () => v.pause();
      v.onclick = () => play(it.video);
    } else {
      v.setAttribute("aria-label", "Static preview clip");
    }
    card.querySelector(".prompt").textContent = it.prompt;
    const tags = card.querySelector(".clip-tags");
    for (const label of [it.camera !== "none" ? it.camera : "Free camera", it.style !== "none" ? it.style : "Natural", it.aspect]) {
      const tag = document.createElement("span");
      tag.className = "clip-tag";
      tag.textContent = label;
      tags.append(tag);
    }
    card.querySelector("a").href = it.video || "#";
    card.querySelector("a").addEventListener("click", (event) => {
      if (!it.video) event.preventDefault();
    });
    card.querySelector("button").onclick = async () => {
      if (isStaticPreview) {
        card.remove();
        $("galleryCount").textContent = `${g.querySelectorAll(".card").length} clips`;
        return;
      }
      await fetch(`./api/gallery/${it.id}`, { method: "DELETE" });
      loadGallery();
    };
    g.append(card);
  }
  if (!items.length) g.innerHTML = `<p style="color:var(--muted);font-size:13px">Nothing yet. Make your first clip.</p>`;
}

init();
