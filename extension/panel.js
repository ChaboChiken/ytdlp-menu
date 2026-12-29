"use strict";

const SITES = { "youtube.com": "YouTube", "twitter.com": "Twitter", "x.com": "X", "reddit.com": "Reddit",
  "instagram.com": "Instagram", "tiktok.com": "TikTok" };
const $ = (id) => document.getElementById(id);
const buttons = [...document.querySelectorAll("button[data-mode]")];
const MAX_ANIMATION = 60;

// ---- Color ----

// A color is a hue from 0 to 359, "gray", or null for the original red.
const COLORS = { Red: null, Orange: 55, Green: 150, Teal: 195, Blue: 255, Purple: 300, Pink: 350, Gray: "gray" };

function applyColor(color) {
  const root = document.documentElement;
  root.classList.toggle("recolored", color !== null);
  root.style.setProperty("--hue", color === "gray" ? 285 : color ?? 24);
  root.style.setProperty("--vivid", color === "gray" ? 0.08 : 1);
  for (const swatch of $("swatches").children) swatch.setAttribute("aria-pressed", swatch.value === String(color));
  if (color !== "gray") $("hue").value = color ?? 24;
}

function chooseColor(color) {
  applyColor(color);
  // This copy can be read before the panel is first drawn, so it never flashes red.
  localStorage.setItem("color", JSON.stringify(color));
  browser.storage.local.set({ color });
}

for (const [name, color] of Object.entries(COLORS)) {
  const swatch = document.createElement("button");
  Object.assign(swatch, { className: "swatch", title: name, value: String(color) });
  swatch.classList.toggle("recolored", color !== null);
  swatch.style.setProperty("--hue", color === "gray" ? 285 : color ?? 24);
  swatch.style.setProperty("--vivid", color === "gray" ? 0.08 : 1);
  swatch.addEventListener("click", () => chooseColor(color));
  $("swatches").append(swatch);
}
$("hue").addEventListener("input", () => chooseColor(Number($("hue").value)));
applyColor(JSON.parse(localStorage.getItem("color")));
browser.storage.local.get("color").then(({ color = null }) => applyColor(color));

// ---- Page ----

// Its url and title are those of the video, also where the tab's address does not tell which one it is.
const currentTab = browser.tabs.query({ active: true, currentWindow: true }).then(async ([{ id, url, title }]) =>
  ({ id, ...await browser.runtime.sendMessage({ action: "video", tab: { id, url, title } }) }));

function youtubeId(url) {
  if (!url.hostname.endsWith("youtube.com")) return null;
  const id = url.searchParams.get("v") ?? url.pathname.split("/")[2];
  return /^[\w-]{11}$/.test(id) ? id : null;
}

// Runs in the page: preview image of the video nearest the middle of the window.
// Old Reddit's player has none, so there the post itself is asked for it.
async function findPoster() {
  const middle = innerHeight / 2;
  const distance = (el) => {
    const box = el.getBoundingClientRect();
    return Math.abs(box.top + box.height / 2 - middle);
  };
  const poster = [...document.querySelectorAll("video[poster], shreddit-player[poster], shreddit-player-2[poster]")]
    .sort((a, b) => distance(a) - distance(b))[0]?.getAttribute("poster");
  const post = location.hostname.endsWith("reddit.com") && location.pathname.match(/\/comments\/(\w+)/)?.[1];
  if (poster) return poster;
  if (!post) {
    // Instagram and TikTok: the picture that lies under or over the video, or else what it shows right now.
    const video = [...document.querySelectorAll("video")].filter((v) => v.offsetWidth).sort((a, b) => distance(a) - distance(b))[0];
    if (!video) return null;
    const box = video.getBoundingClientRect();
    const cover = [...document.images].find((image) => {
      const { left, right, top, bottom, width } = image.getBoundingClientRect();
      const [x, y] = [box.left + box.width / 2, box.top + box.height / 2];
      return width > box.width * 0.6 && left < x && right > x && top < y && bottom > y && image.currentSrc.startsWith("https:");
    });
    if (cover) return cover.currentSrc;
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = Math.round(480 * video.videoHeight / video.videoWidth) || 270;
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    try {
      return canvas.toDataURL("image/jpeg", 0.8);
    } catch {
      return null; // Firefox does not let pages read videos from other servers.
    }
  }
  try {
    const [listing] = await (await fetch(`${location.origin}/comments/${post}/.json?raw_json=1&limit=1`)).json();
    const data = listing.data.children[0].data;
    const image = (data.preview ?? data.crosspost_parent_list?.[0]?.preview).images[0];
    return (image.resolutions.find((r) => r.width >= 320) ?? image.source).url;
  } catch {
    // The small thumbnail beside the title.
    return document.querySelector("#siteTable .thumbnail img")?.src;
  }
}

async function showThumbnail(tab, url) {
  const id = youtubeId(url);
  const source = id
    ? `https://i.ytimg.com/vi/${id}/mqdefault.jpg`
    : (await browser.tabs.executeScript(tab.id, { code: `(${findPoster})()` }))[0];
  if (!/^(https:\/\/|data:image\/jpeg)/.test(source ?? "")) return;
  $("thumb").onload = () => { $("thumb").hidden = false; };
  $("thumb").src = source;
}

const FOLLOWS_FIREFOX = "Follows Firefox’s download settings";
let IDLE = FOLLOWS_FIREFOX;
const OLD_HELPER = "The downloader is outdated: run the installer again";
const CONTINUES = "It continues if you close this panel";

// What the last line says while there is nothing to report.
function setIdle(text) {
  if (IDLE === OLD_HELPER) return;
  const shown = $("status").textContent === IDLE;
  IDLE = text;
  if (shown) showStatus(IDLE);
}

function showStatus(text, kind = "") {
  $("status").className = kind;
  $("status").textContent = text;
}

// ---- Trimming ----

// Seconds; null means the video's own start or end.
let trim = { start: null, end: null };
// What the page's player says, if it can be found: { duration, time }.
let player = null;
// The panel closes on every click into the page, so the chosen times are kept until Firefox quits.
const trimKey = currentTab.then((tab) => "trim:" + tab.url.split("#")[0]);

// Runs in the page: the player of the video this page is about.
function findPlayer() {
  if (document.querySelector(".ad-showing")) return null;
  const tweet = location.pathname.match(/\/status\/\d+/)?.[0];
  const root = (tweet && [...document.querySelectorAll("article")].find((a) => a.querySelector(`a[href*="${tweet}"]`)))
    || document;
  const middle = innerHeight / 2;
  const distance = (el) => {
    const box = el.getBoundingClientRect();
    return Math.abs(box.top + box.height / 2 - middle);
  };
  // On YouTube's video pages, other players are only previews.
  const main = document.querySelector("ytd-watch-flexy:not([hidden]) #movie_player video");
  const video = [main, ...root.querySelectorAll("video, shreddit-player, shreddit-player-2")]
    .map((el) => (!el || el.localName === "video" ? el : el.openOrClosedShadowRoot?.querySelector("video")))
    .filter((el) => el && Number.isFinite(el.duration) && el.duration > 0)
    .sort((a, b) => (b === main) - (a === main) || distance(a) - distance(b))[0];
  return video ? { duration: video.duration, time: video.currentTime } : null;
}

function formatTime(seconds) {
  const tenths = Math.round(seconds * 10);
  const s = (tenths % 600) / 10;
  const m = Math.floor(tenths / 600) % 60;
  const h = Math.floor(tenths / 36000);
  return (h ? `${h}:${String(m).padStart(2, "0")}` : m) + ":" + (s < 10 ? "0" : "") + s;
}

// "1:02:03.5", "2:03" or "123"; null if empty, NaN if it is not a time.
function parseTime(text) {
  text = text.trim().replace(",", ".");
  if (!text) return null;
  if (!/^(\d+:){0,2}\d+(\.\d+)?$/.test(text)) return NaN;
  return text.split(":").reduce((total, part) => total * 60 + Number(part), 0);
}

const trimmed = () => trim.start !== null || trim.end !== null;

function trimError(mode) {
  if (Number.isNaN(trim.start) || Number.isNaN(trim.end)) return "Write times like 1:23 or 83.";
  if (!trimmed()) return null;
  const start = trim.start ?? 0;
  const end = trim.end ?? player?.duration ?? Infinity;
  if (start >= end) return trim.end === null ? "The start is after the end of the video." : "The end must be after the start.";
  if ((mode === "gif" || mode === "webp") && end !== Infinity && end - start > MAX_ANIMATION + 0.05) {
    return `GIF and WebP can be up to ${MAX_ANIMATION} seconds long. Pick a shorter part.`;
  }
  return null;
}

// Shows the current times everywhere except in the field being typed in.
function showTrim(typing) {
  const { start, end } = trim;
  for (const id of ["start", "end"]) {
    if (id !== typing) $(id).value = trim[id] === null ? "" : formatTime(trim[id]);
    $(id).setAttribute("aria-invalid", Number.isNaN(trim[id]));
  }
  const error = trimError();
  $("trim-summary").textContent = error ?? (trimmed()
    ? `${formatTime(start ?? 0)} – ${end === null ? "end" : formatTime(end)}`
      + (end ?? player?.duration ? ` (${formatTime((end ?? player.duration) - (start ?? 0))})` : "")
    : "Whole video");
  $("trim").classList.toggle("active", trimmed());
  $("settings").classList.toggle("trimming", trimmed());
  $("trim-summary").classList.toggle("error", Boolean(error));
  $("trim-clear").hidden = !trimmed();
  const applies = trimmed() && !error;
  $("main-label").textContent = applies ? "Download trimmed video" : "Download video";
  for (const note of document.querySelectorAll(".trim-note")) note.hidden = !applies;
  // Beside the longest name, the note only fits in place of something else.
  document.querySelector(".untrimmed").hidden = applies;
  if (player) {
    const from = Math.min(start || 0, player.duration);
    const to = Math.min(end || player.duration, player.duration);
    $("start-slider").value = from;
    $("end-slider").value = to;
    $("selection").style.insetInline = `${100 * from / player.duration}% ${100 - 100 * to / player.duration}%`;
    // Keeps both handles reachable when they meet at the right edge.
    $("start-slider").style.zIndex = from > player.duration / 2 ? 1 : 0;
  }
}

async function setTrim(id, value, typing) {
  // The very start and end are the same as not trimming there.
  if (id === "start" && value === 0) value = null;
  if (id === "end" && player && value >= player.duration - 0.05) value = null;
  trim[id] = value;
  showTrim(typing);
  showStatus(IDLE);
  if (!trimError()) browser.storage.session.set({ [await trimKey]: trim });
}

function openTrim(open) {
  $("trim-body").hidden = !open;
  $("trim-toggle").setAttribute("aria-expanded", open);
}

$("trim-toggle").addEventListener("click", () => openTrim($("trim-body").hidden));
$("trim-clear").addEventListener("click", () => {
  setTrim("start", null);
  setTrim("end", null);
  $("start").focus();
});
for (const id of ["start", "end"]) {
  $(id).addEventListener("input", () => setTrim(id, parseTime($(id).value), id));
  $(id).addEventListener("change", () => { if (!Number.isNaN(trim[id])) showTrim(); });
  $(`${id}-slider`).addEventListener("input", (event) => {
    const value = Number(event.target.value);
    const other = id === "start" ? trim.end || player.duration : trim.start || 0;
    // The handles push against each other instead of crossing.
    setTrim(id, id === "start" ? Math.max(0, Math.min(value, other - 0.5)) : Math.max(value, other + 0.5));
  });
  document.querySelector(`[data-now=${id}]`).addEventListener("click", async () => {
    await readPlayer();
    if (player) setTrim(id, Math.round(player.time * 10) / 10);
  });
}

async function readPlayer() {
  const tab = await currentTab;
  [player] = await browser.tabs.executeScript(tab.id, { code: `(${findPlayer})()` });
  $("slider").hidden = !player;
  for (const button of document.querySelectorAll("[data-now]")) {
    button.hidden = !player;
    if (player) button.textContent = `Use current (${formatTime(player.time)})`;
  }
  if (player) $("start-slider").max = $("end-slider").max = player.duration;
}

(async () => {
  const key = await trimKey;
  const saved = (await browser.storage.session.get(key))[key];
  await readPlayer().catch(() => {});
  if (saved) {
    trim = saved;
    openTrim(trimmed());
  }
  showTrim();
})();

// ---- Running downloads ----

// Stays open as long as the panel; the downloads themselves do not depend on it.
let helper = null;
let nextStatus = null;
const ask = (action, details = {}) => { try { helper.postMessage({ action, ...details }); } catch { /* it has quit */ } };
// Ids of the ended downloads that were closed here.
const closed = new Set();
let updateJob = null;
// Firefox updates the extension by itself, but not the installed helper. The newest one comes with the extension.
let newHelper = null;
fetch("ytdlp_menu.py").then((response) => response.text()).then((code) => {
  newHelper = { code, number: Number(code.match(/^HELPER = (\d+)$/m)[1]) };
});

function connect() {
  clearTimeout(nextStatus);
  helper?.disconnect();
  helper = browser.runtime.connectNative("ytdlp_menu");
  helper.onMessage.addListener(onReply);
  ask("status");
}

function onReply(reply) {
  if (reply.action === "status" && reply.ok) {
    // An older one would only download the video itself.
    if (reply.helper >= 4) showPlaylist();
    $("folder-row").hidden = !(reply.helper >= 8);
    if ((reply.helper ?? 0) < newHelper?.number) showOldHelper(reply.helper);
    showJobs(reply.jobs.filter((job) => job.mode !== "update" && !closed.has(job.id)));
    showUpdate(reply.jobs.filter((job) => job.mode === "update").at(-1));
    nextStatus = setTimeout(ask, 500, "status");
  } else if (reply.action === "stats" || reply.action === "reset-stats") {
    showStats(reply);
  } else if (reply.action === "version") {
    showVersion(reply);
  } else if (reply.action === "update") {
    if (reply.ok) updateJob = reply.id;
    else showUpdateText(reply.error, true);
  } else if (reply.action === "extension") {
    showExtension(reply);
  } else if (reply.action === "update-helper") {
    $("helper-text").textContent = reply.ok ? "Updated" : reply.error;
    $("helper-row").classList.toggle("error", !reply.ok);
    $("update-helper").hidden = reply.ok;
    $("update-helper").disabled = false;
    // The connection still runs the old one.
    if (reply.ok) connect();
  }
}

function showOldHelper(number = 0) {
  if (number >= 6) {
    $("helper-row").hidden = false;
  } else {
    // Those cannot replace themselves.
    setIdle(OLD_HELPER);
  }
}

$("update-helper").addEventListener("click", () => {
  $("update-helper").disabled = true;
  $("helper-row").classList.remove("error");
  $("helper-text").textContent = "Updating…";
  ask("update-helper", { code: newHelper.code });
});
connect();

function createCard(id) {
  const card = document.createElement("div");
  card.className = "job";
  card.id = `job-${id}`;
  const text = document.createElement("div");
  text.append(document.createElement("b"), document.createElement("small"), document.createElement("progress"));
  text.lastChild.max = 100;
  const button = document.createElement("button");
  button.className = "icon";
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  const cross = document.createElementNS("http://www.w3.org/2000/svg", "path");
  cross.setAttribute("d", "M6.5 6.5l11 11M17.5 6.5l-11 11");
  icon.append(cross);
  button.append(icon);
  button.addEventListener("click", () => {
    if (card.dataset.state === "running") {
      button.disabled = true;
      ask("cancel", { id });
    } else {
      closed.add(id);
      card.remove();
      showJobs(null);
    }
  });
  card.append(text, button);
  return card;
}

function showJobs(jobs) {
  if (jobs) {
    const ids = new Set(jobs.map((job) => `job-${job.id}`));
    for (const card of [...$("jobs").children]) if (!ids.has(card.id)) card.remove();
    // Newest first.
    for (const job of jobs) {
      let card = $(`job-${job.id}`);
      if (!card) $("jobs").prepend(card = createCard(job.id));
      const running = job.state === "running";
      card.dataset.state = job.state;
      const [title, stage, bar] = card.firstChild.children;
      title.textContent = title.title = job.title ?? "Getting video information";
      const percent = job.percent ?? null;
      const label = document.querySelector(`[data-mode="${job.mode}"] b`).firstChild.textContent.trim();
      stage.textContent = (job.mode === "mp4" ? "Video" : label) + " · " + job.stage
        + (percent === null ? (running ? "…" : "") : ` ${Math.floor(percent)}%`);
      stage.title = job.stage;
      bar.hidden = !running;
      if (percent === null) bar.removeAttribute("value");
      else bar.value = percent;
      const button = card.lastChild;
      button.title = running ? "Cancel" : "Close";
      button.setAttribute("aria-label", button.title);
      if (!running) button.disabled = false;
    }
  }
  $("jobs").hidden = !$("jobs").children.length;
  document.body.classList.toggle("busy", !$("jobs").hidden);
  if (jobs?.length && jobs.every((job) => job.state !== "running") && $("status").textContent === CONTINUES) {
    showStatus(IDLE);
  }
}

// ---- Updating yt-dlp ----

function showUpdateText(text, error = false) {
  $("version").textContent = text;
  $("version").classList.toggle("error", error);
}

function showVersion({ version, newest, outdated }) {
  if (updateJob) return;
  // If the check failed, updating can still be tried.
  $("update").hidden = Boolean(!version || (newest && !outdated));
  showUpdateText(!version ? "Not installed"
    : outdated ? `${newest} is available, you have ${version}`
    : newest ? `Up to date (${version})`
    : `Version ${version}; newest unknown`);
}

function showUpdate(job) {
  $("update").disabled = job?.state === "running";
  // Without this, an earlier update's result would hide the version.
  if (!job || (job.state !== "running" && job.id !== updateJob)) return;
  updateJob = job.id;
  $("update").hidden = job.state === "done";
  showUpdateText(job.state === "running" ? `${job.stage}…` : job.stage, job.state === "failed");
}

$("update").addEventListener("click", () => {
  $("update").disabled = true;
  showUpdateText("Updating…");
  ask("update");
});

// ---- Statistics ----

const KINDS = { video: "Videos", audio: "Audio files", gif: "GIFs", webp: "WebPs" };
const SITE_NAMES = { youtube: "YouTube", twitter: "Twitter/X", reddit: "Reddit", instagram: "Instagram", tiktok: "TikTok" };

const formatCount = (n) => n.toLocaleString("en");
const several = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

function formatSize(bytes) {
  if (bytes < 999500) return `${Math.max(1, Math.round(bytes / 1000))} KB`;
  let size = bytes / 1e6;
  let unit = "MB";
  for (const next of ["GB", "TB"]) if (size >= 999.5) [size, unit] = [size / 1000, next];
  return `${size.toLocaleString("en", { maximumFractionDigits: size < 10 ? 1 : 0, minimumFractionDigits: size < 10 ? 1 : 0 })} ${unit}`;
}

function formatDuration(seconds) {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return "less than a minute";
  const [days, hours] = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24];
  if (days) return several(days, "day") + (hours ? ` and ${several(hours, "hour")}` : "");
  return [hours && several(hours, "hour"), minutes % 60 && several(minutes % 60, "minute")].filter(Boolean).join(" and ");
}

// One row for each name: its number of files as a bar and in figures, and their size.
function fillTable(table, names, numbers) {
  const most = Math.max(...Object.values(numbers).map(([files]) => files));
  table.tBodies[0].replaceChildren(...Object.entries(names).map(([key, name]) => {
    const [files, bytes] = numbers[key] ?? [0, 0];
    const row = document.createElement("tr");
    const head = document.createElement("th");
    head.scope = "row";
    head.textContent = name;
    row.append(head);
    const meter = row.insertCell();
    meter.className = "meter";
    if (files) {
      meter.append(document.createElement("div"));
      meter.firstChild.style.width = `${100 * files / most}%`;
    }
    row.insertCell().textContent = formatCount(files);
    row.insertCell().textContent = files ? formatSize(bytes) : "–";
    return row;
  }));
}

function showStats({ ok, since, kinds, sites, biggest, seconds }) {
  const totals = ok ? Object.values(kinds) : [];
  const files = totals.reduce((sum, [n]) => sum + n, 0);
  const bytes = totals.reduce((sum, [, size]) => sum + size, 0);
  $("stats-body").hidden = $("reset-stats").hidden = !files;
  $("stats-empty").hidden = Boolean(files);
  $("stats-empty").textContent = ok ? "Nothing yet. Counting starts now."
    : "The downloader is outdated: run the installer again.";
  if (!files) return;
  const [size, text] = $("stats-total").children;
  size.textContent = formatSize(bytes);
  const day = new Date(since * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  text.textContent = `in ${several(files, "download")} since ${day}`;
  fillTable($("stats-kinds"), KINDS, kinds);
  fillTable($("stats-sites"), SITE_NAMES, sites);
  const facts = [
    `Your biggest download was ${formatSize(biggest)}.`,
    seconds && `Playing it all would take ${formatDuration(seconds)}.`,
    `It would fill ${several(Math.ceil(bytes / 1.44e6), "floppy disk")}.`,
  ];
  $("stats-facts").replaceChildren(...facts.filter(Boolean).map((fact) => {
    const item = document.createElement("li");
    item.textContent = fact;
    return item;
  }));
}

let resetTimer = null;
function askReset(asking) {
  clearTimeout(resetTimer);
  resetTimer = asking ? setTimeout(askReset, 4000, false) : null;
  $("reset-stats").textContent = asking ? "Really reset?" : "Reset";
}
$("reset-stats").addEventListener("click", () => {
  if (resetTimer) ask("reset-stats");
  askReset(!resetTimer);
});

// ---- Updates of this extension ----

const SIGNED = "https://github.com/ChaboChiken/ytdlp-menu/releases/latest/download/ytdlp-menu-signed.xpi";
const { version: ownVersion } = browser.runtime.getManifest();
let extensionOutdated = false;

function showExtensionText(text, error = false) {
  $("extension-version").textContent = text;
  $("extension-version").classList.toggle("error", error);
}

function showExtension({ ok, error, newest, outdated }) {
  extensionOutdated = Boolean(ok && outdated);
  $("check-extension").disabled = false;
  $("check-extension").textContent = extensionOutdated ? "Install" : "Check for updates";
  if (!ok) showExtensionText(error, true);
  else showExtensionText(outdated ? `${newest} is available, you have ${ownVersion}` : `Up to date (${ownVersion})`);
}

// Firefox also does this by itself about once a day. Opening the file makes it ask whether to install it.
$("check-extension").addEventListener("click", async () => {
  if (extensionOutdated) {
    await browser.tabs.create({ url: SIGNED });
    window.close();
    return;
  }
  $("check-extension").disabled = true;
  showExtensionText("Checking…");
  ask("extension", { version: ownVersion });
});
showExtensionText(`Version ${ownVersion}`);

// ---- Settings ----

const boxes = [...document.querySelectorAll("#settings input")];

// SponsorBlock's kinds of segments, with what is done to them unless the user chooses otherwise.
const SEGMENTS = {
  sponsor: ["Sponsors", "cut"],
  selfpromo: ["Self-promotion", "no"],
  interaction: ["Like & subscribe", "no"],
  intro: ["Intros", "no"],
  outro: ["Outros, end cards", "no"],
  preview: ["Previews, recaps", "no"],
  hook: ["Greetings", "no"],
  music_offtopic: ["Non-music parts", "no"],
};
const ACTIONS = { cut: "Cut", mute: "Mute", no: "No" };

for (const [kind, [name]] of Object.entries(SEGMENTS)) {
  const row = document.createElement("fieldset");
  const legend = document.createElement("legend");
  legend.textContent = name;
  const choices = document.createElement("div");
  for (const [value, text] of Object.entries(ACTIONS)) {
    const input = document.createElement("input");
    Object.assign(input, { type: "radio", name: kind, value });
    const label = document.createElement("label");
    label.append(input, text);
    choices.append(label);
  }
  row.append(legend, choices);
  $("segments").append(row);
}

function showView(name, focus) {
  for (const view of ["download", "settings", "stats", "color", "segments"]) $(`${view}-view`).hidden = view !== name;
  $(focus).focus();
}

$("open-settings").addEventListener("click", () => {
  showView("settings", "close-settings");
  if (!updateJob) ask("version");
});
$("close-settings").addEventListener("click", () => showView("download", "open-settings"));
$("open-stats").addEventListener("click", () => {
  showView("stats", "close-stats");
  ask("stats");
});
$("close-stats").addEventListener("click", () => showView("download", "open-stats"));
$("open-color").addEventListener("click", () => showView("color", "close-color"));
$("close-color").addEventListener("click", () => showView("settings", "open-color"));
$("open-segments").addEventListener("click", () => showView("segments", "close-segments"));
$("close-segments").addEventListener("click", () => showView("settings", "open-segments"));

browser.storage.local.get("settings").then(({ settings = {} }) => {
  for (const box of boxes) box.checked = settings[box.name] ?? box.dataset.default === "on";
  for (const [kind, [, usual]] of Object.entries(SEGMENTS)) {
    $("segments").elements[kind].value = settings.segments?.[kind] ?? usual;
  }
});

function saveSettings() {
  browser.storage.local.set({
    settings: {
      ...Object.fromEntries(boxes.map((box) => [box.name, box.checked])),
      segments: Object.fromEntries(new FormData($("segments"))),
    },
  });
}

$("settings").addEventListener("change", saveSettings);
$("segments").addEventListener("change", (event) => {
  // Choosing to cut or mute something only makes sense with SponsorBlock switched on.
  if (event.target.value !== "no") $("skipSponsors").checked = true;
  saveSettings();
});
for (const id of ["settings", "segments"]) $(id).addEventListener("submit", (event) => event.preventDefault());

// ---- Download folder ----

function showFolder(folder) {
  // The end of the path tells the most.
  const parts = folder?.split(/[\\/]/).filter(Boolean) ?? [];
  const name = parts.length > 2 ? `…/${parts.slice(-2).join("/")}` : folder;
  $("folder").textContent = name ?? "Same as Firefox";
  $("folder").title = folder ?? "";
  $("reset-folder").hidden = !folder;
  setIdle(folder ? `Saves in ${name}` : FOLLOWS_FIREFOX);
}
browser.storage.local.get("folder").then(({ folder }) => showFolder(folder));
browser.storage.onChanged.addListener((changes) => { if (changes.folder) showFolder(changes.folder.newValue); });
$("choose-folder").addEventListener("click", () => browser.runtime.sendMessage({ action: "choose-folder" }));
$("reset-folder").addEventListener("click", () => {
  browser.storage.local.remove("folder");
  $("choose-folder").focus();
});

// ---- Playlists ----

// Mixes are left out: YouTube makes them up endlessly. The helper has the same rule.
function hasPlaylist(address) {
  const url = new URL(address);
  return url.hostname.endsWith("youtube.com") && /^(?!RD(?!CLAK))[\w-]{2,64}$/.test(url.searchParams.get("list") ?? "");
}

// Runs in the page: how many videos the playlist beside the video has, such as from "3 / 25".
function findPlaylistSize() {
  const text = document.querySelector("ytd-watch-flexy:not([hidden]) ytd-playlist-panel-renderer:not([hidden]) .index-message")?.textContent;
  return text?.match(/\/\s*(\d[\d.,\s]*)/)?.[1].trim();
}

let playlistShown = false;
async function showPlaylist() {
  if (playlistShown) return;
  playlistShown = true;
  const tab = await currentTab;
  if (!hasPlaylist(tab.url)) return;
  document.body.classList.add("playlist");
  for (const button of document.querySelectorAll("[data-playlist]")) button.hidden = false;
  const [size] = await browser.tabs.executeScript(tab.id, { code: `(${findPlaylistSize})()` }).catch(() => []);
  const show = (...parts) => { $("playlist-size").textContent = parts.filter(Boolean).map((part) => ` · ${part}`).join(""); };
  const buttons = document.querySelectorAll("[data-playlist]");
  show(size && `${size} videos`, "size");
  const spinner = document.createElement("i");
  spinner.className = "spinner";
  // Before the word "size"; the next text replaces both.
  const text = $("playlist-size").firstChild;
  text.splitText(text.length - 4).before(spinner);
  for (const button of buttons) button.title = "Checking size…";
  const { ok, videos, mp4, mp3 } = await browser.runtime.sendMessage({ action: "estimate", url: tab.url }).catch(() => ({}));
  for (const button of buttons) button.title = "";
  if (!ok) {
    show(size && `${size} videos`);
    return;
  }
  show(size ? `${size} videos` : several(videos, "video"), mp4 && `~${formatSize(mp4)}`);
  for (const button of buttons) {
    const bytes = { mp4, mp3 }[button.dataset.mode];
    if (bytes) button.title = `About ${formatSize(bytes)}`;
  }
}

// ---- Video and downloads ----

currentTab.then((tab) => {
  const url = new URL(tab.url);
  const site = Object.keys(SITES).find((s) => url.hostname === s || url.hostname.endsWith("." + s));
  $("site").textContent = SITES[site] ?? url.hostname;
  // Drop the "(3) " unread counter and the site name that pages add to their titles.
  $("title").textContent = tab.title.replace(/^\(\d+\+?\) /, "").replace(/ (-|\/|\|) (YouTube|X|Twitter|TikTok)$/, "")
    .replace(/ • Instagram.*$/, "");
  // Without a preview the placeholder stays.
  showThumbnail(tab, url).catch(() => {});
});

for (const button of buttons) {
  button.addEventListener("click", async () => {
    // Trimming is for the open video only.
    const playlist = "playlist" in button.dataset;
    const problem = !playlist && trimError(button.dataset.mode);
    if (problem) {
      openTrim(true);
      showStatus(problem, "error");
      return;
    }
    buttons.forEach((b) => { b.disabled = true; });
    button.classList.add("chosen");
    showStatus("Starting…");
    const { url, media } = await currentTab;
    const error = await browser.runtime.sendMessage({
      url,
      media,
      mode: button.dataset.mode,
      playlist,
      trim: trimmed() && !playlist ? { ...trim, duration: player?.duration ?? null } : null,
    });
    if (error) {
      showStatus(error, "error");
      button.classList.remove("chosen");
      buttons.forEach((b) => { b.disabled = false; });
      return;
    }
    showStatus(CONTINUES);
    // Long enough that a double click does not download twice.
    setTimeout(() => {
      button.classList.remove("chosen");
      buttons.forEach((b) => { b.disabled = false; });
    }, 1500);
  });
}
