// VidShare front end: plain JavaScript, no build step.
// Talks to the REST API on the same origin and uploads video files straight
// to Azure Blob Storage with short-lived SAS URLs (valet key pattern).
"use strict";

const $ = (id) => document.getElementById(id);
const state = { me: null, continuation: null, current: null, details: new Map() };
const SVG_NS = "http://www.w3.org/2000/svg";
// Motion that plays on its own (featured clip, hover previews) is skipped for
// people who ask for reduced motion and on touch screens without hover.
const calmMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const canHover = () => window.matchMedia("(hover: hover)").matches;

// ---------------------------------------------------------------- helpers
async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const message = (data.error && data.error.message) || `Request failed (${res.status})`;
    throw new Error(message);
  }
  return data;
}

function toast(message, isError = false) {
  const el = $("toast");
  // A modal <dialog> sits in the browser's top layer, above any z-index, so
  // show the toast inside the open dialog; otherwise it would appear behind it.
  const host = document.querySelector("dialog[open]") || document.body;
  if (el.parentElement !== host) host.appendChild(el);
  el.textContent = message;
  el.className = isError ? "toast error" : "toast";
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 4000);
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

const fmtDuration = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}` : "");
const fmtRating = (avg, n) => (avg ? `${avg.toFixed(1)} average · ${n} rating${n === 1 ? "" : "s"}` : "No ratings yet");

function icon(id) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#${id}`);
  svg.append(use);
  return svg;
}

// Video details (with a short-lived playback link) are fetched once and reused.
async function details(id) {
  if (!state.details.has(id)) state.details.set(id, api(`/api/videos/${id}`));
  try {
    return await state.details.get(id);
  } catch (err) {
    state.details.delete(id);
    throw err;
  }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------- auth
async function loadMe() {
  try {
    state.me = await api("/api/me");
  } catch {
    state.me = { authenticated: false };
  }
  const signedIn = state.me.authenticated;
  $("loginBtn").hidden = signedIn;
  $("logoutBtn").hidden = !signedIn;
  $("uploadBtn").hidden = !signedIn;
  $("userName").hidden = !signedIn;
  if (signedIn) $("userName").textContent = `@${state.me.name}`;
}

async function loadHealth() {
  try {
    const h = await api("/api/health");
    const badge = $("envBadge");
    badge.textContent = h.environment;
    badge.classList.add(h.environment);
  } catch { /* the footer badge is optional */ }
}

// ------------------------------------------------------------------- feed
function card(video) {
  const button = el("button", { class: "card", "aria-label": `Play ${video.title}` });
  if (video.thumbnailUrl) button.append(el("img", { src: video.thumbnailUrl, alt: "", loading: "lazy" }));
  else button.append(el("div", { class: "no-thumb" }, icon("i-play")));
  if (video.durationSec) button.append(el("span", { class: "badge", text: fmtDuration(video.durationSec) }));
  const rating = el("span", { class: video.averageRating ? "rated" : "" }, icon("i-star"),
    document.createTextNode(video.averageRating ? video.averageRating.toFixed(1) : "–"));
  const comments = el("span", {}, icon("i-chat"), document.createTextNode(String(video.commentCount)));
  const meta = el("div", { class: "meta" }, el("span", { text: `@${video.creatorName}` }), rating, comments);
  button.append(el("div", { class: "overlay" }, el("div", { class: "title", text: video.title }), meta));
  button.addEventListener("click", () => openPlayer(video.id));
  addHoverPreview(button, video.id);
  return button;
}

// Hovering a card plays a silent preview, as on other short-video apps.
function addHoverPreview(button, id) {
  let timer = null;
  let preview = null;
  const start = () => {
    if (calmMotion() || !canHover()) return;
    timer = setTimeout(async () => {
      try {
        const v = await details(id);
        if (!v.videoUrl || !timer) return;
        preview = el("video", { muted: "", loop: "", playsinline: "", preload: "auto", "aria-hidden": "true" });
        preview.muted = true;
        preview.src = v.videoUrl;
        preview.addEventListener("playing", () => preview && preview.classList.add("playing"));
        button.insertBefore(preview, button.querySelector(".badge, .overlay"));
        preview.play().catch(() => {});
      } catch { /* no preview, the thumbnail stays */ }
    }, 300);
  };
  const stop = () => {
    clearTimeout(timer);
    timer = null;
    if (preview) {
      preview.pause();
      preview.remove();
      preview = null;
    }
  };
  button.addEventListener("pointerenter", start);
  button.addEventListener("pointerleave", stop);
  button.addEventListener("focus", start);
  button.addEventListener("blur", stop);
}

// The newest upload is shown large at the top and plays silently.
async function showFeatured(video) {
  const box = $("featured");
  if (!video) {
    box.hidden = true;
    return;
  }
  $("featuredTitle").textContent = video.title;
  $("featuredBy").textContent = `@${video.creatorName}`;
  $("featuredPoster").src = video.thumbnailUrl || "";
  box.setAttribute("aria-label", `Play the newest upload: ${video.title}`);
  box.onclick = () => openPlayer(video.id);
  box.hidden = false;
  const clip = $("featuredVideo");
  clip.classList.remove("playing");
  if (calmMotion()) return;
  try {
    const v = await details(video.id);
    if (!v.videoUrl) return;
    clip.muted = true;
    clip.src = v.videoUrl;
    clip.onplaying = () => clip.classList.add("playing");
    await clip.play();
  } catch { /* the poster stays */ }
}

async function loadFeed(reset = true) {
  if (reset) {
    state.continuation = null;
    $("feed").replaceChildren();
  }
  const params = new URLSearchParams({ limit: "12" });
  if (state.continuation) params.set("continuation", state.continuation);
  try {
    const data = await api(`/api/videos?${params}`);
    data.items.forEach((v) => $("feed").append(card(v)));
    if (reset) showFeatured(data.items[0]);
    state.continuation = data.continuation;
    $("moreBtn").hidden = !data.continuation;
    $("emptyFeed").hidden = $("feed").children.length > 0;
  } catch (err) {
    toast(err.message, true);
  }
}

// ----------------------------------------------------------------- player
function renderStars(myRating) {
  const box = $("pStars");
  box.replaceChildren();
  for (let i = 1; i <= 5; i += 1) {
    const b = el("button", { type: "button", "aria-label": `${i} star${i > 1 ? "s" : ""}` }, icon("i-star"));
    if (myRating && i <= myRating) b.classList.add("on");
    b.disabled = !state.me?.authenticated;
    b.addEventListener("click", () => rate(i));
    box.append(b);
  }
}

function renderComment(c) {
  const name = c.userName || "?";
  const sentiment = c.sentiment
    ? el("span", { class: `sentiment ${c.sentiment}`, title: "Sentiment detected by Azure AI Language", text: c.sentiment })
    : null;
  return el("li", {},
    el("span", { class: "avatar", "aria-hidden": "true", text: name.charAt(0).toUpperCase() }),
    el("div", {},
      el("div", { class: "who" }, el("span", { text: `@${name}` }), sentiment),
      el("div", { class: "comment-text", text: c.text })));
}

async function openPlayer(id) {
  try {
    const v = await api(`/api/videos/${id}`);
    state.current = v;
    $("pTitle").textContent = v.title;
    $("pMeta").textContent = `@${v.creatorName} · ${new Date(v.createdAt).toLocaleDateString()}`
      + (v.status !== "ready" ? ` · ${v.status}` : "");
    $("pDesc").textContent = v.description || "";
    $("pCaption").hidden = !v.caption;
    $("pCaption").textContent = v.caption || "";
    $("pTags").replaceChildren(...(v.tags || []).map((t) => el("span", { class: "tag", text: `#${t}` })));
    $("pAi").hidden = !v.caption && !(v.tags || []).length;
    $("pAvg").textContent = fmtRating(v.averageRating, v.ratingCount);
    $("pDelete").hidden = !v.isOwner;
    $("commentForm").hidden = !state.me?.authenticated;
    $("commentLogin").hidden = !!state.me?.authenticated;
    renderStars(v.myRating);
    const video = $("pVideo");
    video.src = v.videoUrl || "";
    video.poster = v.thumbnailUrl || "";
    $("pComments").replaceChildren();
    $("featuredVideo").pause(); // one video playing at a time
    $("playerDialog").showModal();
    if (v.status === "ready") {
      const comments = await api(`/api/videos/${id}/comments`);
      $("pComments").replaceChildren(...comments.items.map(renderComment));
    }
  } catch (err) {
    toast(err.message, true);
  }
}

async function rate(stars) {
  try {
    const r = await api(`/api/videos/${state.current.id}/rating`, { method: "PUT", body: JSON.stringify({ stars }) });
    renderStars(r.myRating);
    $("pAvg").textContent = fmtRating(r.averageRating, r.ratingCount);
    toast("Thanks for rating!");
  } catch (err) {
    toast(err.message, true);
  }
}

async function postComment(event) {
  event.preventDefault();
  const input = $("commentText");
  const text = input.value.trim();
  if (!text) return;
  try {
    const c = await api(`/api/videos/${state.current.id}/comments`, { method: "POST", body: JSON.stringify({ text }) });
    $("pComments").prepend(renderComment(c));
    input.value = "";
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteCurrent() {
  if (!window.confirm("Delete this video for everyone?")) return;
  try {
    await api(`/api/videos/${state.current.id}`, { method: "DELETE" });
    $("playerDialog").close();
    toast("Video deleted.");
    loadFeed();
  } catch (err) {
    toast(err.message, true);
  }
}

// ----------------------------------------------------------------- upload
const upload = { file: null, thumb: null, duration: null };

function captureThumbnail(file) {
  // Grab a frame about one second in, entirely in the browser (no server cost).
  return new Promise((resolve) => {
    const video = $("previewVideo");
    video.src = URL.createObjectURL(file);
    video.onloadedmetadata = () => {
      upload.duration = Number.isFinite(video.duration) ? video.duration : null;
      video.currentTime = Math.min(1, (video.duration || 2) / 2);
    };
    video.onseeked = () => {
      const canvas = document.createElement("canvas");
      const scale = Math.min(1, 540 / (video.videoHeight || 540));
      canvas.width = Math.round((video.videoWidth || 540) * scale);
      canvas.height = Math.round((video.videoHeight || 540) * scale);
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      canvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.8);
    };
    video.onerror = () => resolve(null); // e.g. a codec this browser cannot preview
    setTimeout(() => resolve(null), 8000);
  });
}

async function onFileChosen() {
  const file = $("fileInput").files[0];
  upload.file = file || null;
  upload.thumb = null;
  $("previewWrap").hidden = !file;
  if (!file) return;
  if (!$("titleInput").value) $("titleInput").value = file.name.replace(/\.[^.]+$/, "").slice(0, 100);
  upload.thumb = await captureThumbnail(file);
  if (upload.thumb) $("thumbPreview").src = URL.createObjectURL(upload.thumb);
}

function putBlob(url, blob, contentType, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.setRequestHeader("x-ms-blob-type", "BlockBlob");
    xhr.setRequestHeader("Content-Type", contentType);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded / e.total);
    xhr.onload = () => (xhr.status < 300 ? resolve() : reject(new Error(`Storage upload failed (${xhr.status})`)));
    xhr.onerror = () => reject(new Error("Network error while uploading."));
    xhr.send(blob);
  });
}

function setStatus(text, pct) {
  $("uploadStatus").textContent = text;
  if (pct !== undefined) {
    $("progressWrap").hidden = false;
    $("progressBar").style.width = `${Math.round(pct * 100)}%`;
  }
}

async function submitUpload(event) {
  event.preventDefault();
  const file = upload.file;
  if (!file) return toast("Choose a video first.", true);
  const submit = $("uploadSubmit");
  submit.disabled = true;
  try {
    setStatus("Preparing upload…", 0);
    const grant = await api("/api/videos/upload-url", {
      method: "POST",
      body: JSON.stringify({ contentType: file.type, sizeBytes: file.size }),
    });
    setStatus("Uploading video to Azure Blob Storage…");
    await putBlob(grant.videoUploadUrl, file, file.type, (p) => setStatus(`Uploading… ${Math.round(p * 100)}%`, p * 0.9));
    if (upload.thumb) await putBlob(grant.thumbnailUploadUrl, upload.thumb, "image/jpeg");
    setStatus("Saving details…", 0.95);
    await api("/api/videos", {
      method: "POST",
      body: JSON.stringify({
        videoId: grant.videoId,
        contentType: file.type,
        title: $("titleInput").value,
        description: $("descInput").value,
        durationSec: upload.duration ? Math.min(upload.duration, 600) : null,
      }),
    });
    setStatus("Azure AI is checking and tagging your video…", 1);
    const status = await waitUntilProcessed(grant.videoId);
    if (status === "ready") toast("Your video is live!");
    else if (status === "blocked") toast("Your video was blocked by content moderation.", true);
    else toast("Still processing – it will appear shortly.");
    $("uploadDialog").close();
    $("uploadForm").reset();
    $("previewWrap").hidden = true;
    $("progressWrap").hidden = true;
    setStatus("");
    loadFeed();
  } catch (err) {
    setStatus(err.message);
    toast(err.message, true);
  } finally {
    submit.disabled = false;
  }
}

async function waitUntilProcessed(id) {
  for (let i = 0; i < 30; i += 1) {
    await sleep(2000);
    try {
      const v = await api(`/api/videos/${id}`);
      if (v.status !== "processing") return v.status;
    } catch { /* keep waiting */ }
  }
  return "processing";
}

// ----------------------------------------------------------------- wiring
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  $("playerDialog").addEventListener("close", () => {
    $("pVideo").pause();
    if ($("featuredVideo").src && !calmMotion()) $("featuredVideo").play().catch(() => {});
  });
  $("uploadBtn").addEventListener("click", () => $("uploadDialog").showModal());
  $("fileInput").addEventListener("change", onFileChosen);
  $("uploadForm").addEventListener("submit", submitUpload);
  $("commentForm").addEventListener("submit", postComment);
  $("pDelete").addEventListener("click", deleteCurrent);
  $("moreBtn").addEventListener("click", () => loadFeed(false));
  loadHealth();
  loadMe().then(() => loadFeed());
});
