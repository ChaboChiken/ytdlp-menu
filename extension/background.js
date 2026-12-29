"use strict";

// Video pages are the same ones the address bar button appears on; the rest are link-only short URLs.
// TikTok's feeds are left out: links to them are not links to a video.
const VIDEO_PAGES = browser.runtime.getManifest().page_action.show_matches
  .filter((pattern) => !pattern.includes("tiktok.com") || pattern.includes("/video/"));

browser.menus.create({
  id: "link",
  title: "Download with yt-dlp (mp4)",
  contexts: ["link"],
  targetUrlPatterns: [...VIDEO_PAGES, "*://youtu.be/*", "*://v.redd.it/*",
    "*://vm.tiktok.com/*", "*://vt.tiktok.com/*", "*://*.tiktok.com/t/*"],
});

// Right-click menu of the address bar button. Ids are the helper's download modes.
const OPTIONS = {
  "mp4": "Download video (mp4)",
  "mp4-720": "Download smaller video (mp4, up to 720p)",
  "mp3": "Download audio only (mp3)",
  "webp": "Download as animated WebP (no sound, up to 60 seconds)",
  "gif": "Download as GIF (no sound, up to 60 seconds)",
};
for (const [id, title] of Object.entries(OPTIONS)) {
  browser.menus.create({ id, title, contexts: ["page_action"] });
}

// TikTok's pages that show one video after another at the same address.
function isFeed(address) {
  const { hostname, pathname } = new URL(address);
  return /(^|\.)tiktok\.com$/.test(hostname) && /^\/(foryou|following|friends)?\/?$/.test(pathname);
}

// The address and title of the video that a tab shows, and on Instagram also where the video file is.
async function videoOf({ id, url, title }) {
  const file = isFeed(url) ? "tiktok.js" : /^https:\/\/([\w-]+\.)*instagram\.com\//.test(url) ? "instagram.js" : null;
  const [found] = file ? await browser.tabs.executeScript(id, { file }).catch(() => []) : [];
  return { url, title, ...found };
}

// Resolves to an error message, or null once the download has started.
async function start({ url, mode, trim = null, playlist = false, media = null }) {
  if (isFeed(url)) return "Could not tell which video this is. Open it on its own page first.";
  try {
    const { settings = {}, folder = null } = await browser.storage.local.get(["settings", "folder"]);
    // Subtitles in the languages the user reads; the helper only uses them if they are switched on.
    const languages = [...new Set(navigator.languages.map((l) => l.split("-")[0].toLowerCase()))];
    const reply = await browser.runtime.sendNativeMessage("ytdlp_menu", {
      url, mode, trim, playlist, media, folder, settings: { ...settings, languages },
    });
    return reply.ok ? null : reply.error;
  } catch (e) {
    return e.message;
  }
}

async function download({ url, media }, mode) {
  const error = await start({ url, media, mode });
  if (error) {
    browser.notifications.create({ type: "basic", title: "yt-dlp could not start", message: error });
  }
}

// The dialog takes the focus, which closes the panel, so the choice is handled here.
let choosing = null;
async function chooseFolder() {
  const { folder = null } = await browser.storage.local.get("folder");
  const reply = await browser.runtime.sendNativeMessage("ytdlp_menu", { action: "choose-folder", folder })
    .catch((e) => ({ ok: false, error: e.message }));
  if (reply.folder) await browser.storage.local.set({ folder: reply.folder });
  if (!reply.ok) browser.notifications.create({ type: "basic", title: "The folder was not changed", message: reply.error });
}

// Estimated playlist sizes, only remembered until Firefox is closed.
const estimates = new Map();
async function estimate(url) {
  const { settings = {} } = await browser.storage.local.get("settings");
  const key = [new URL(url).searchParams.get("list"), settings.highest, settings.bestAudio].join();
  if (!estimates.has(key)) {
    estimates.set(key, browser.runtime.sendNativeMessage("ytdlp_menu", { action: "estimate", url, settings }));
  }
  const reply = await estimates.get(key).catch(() => ({ ok: false }));
  // Incomplete ones are tried again the next time.
  if (!reply.mp4) estimates.delete(key);
  return reply;
}

// From the panel, which shows errors itself.
browser.runtime.onMessage.addListener((message) => {
  if (message.action === "estimate") return estimate(message.url);
  if (message.action === "choose-folder") {
    // One dialog at a time.
    choosing ??= chooseFolder().finally(() => { choosing = null; });
    return choosing;
  }
  if (message.action === "video") return videoOf(message.tab);
  return start(message);
});

browser.menus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "link") download({ url: info.linkUrl }, "mp4");
  else videoOf(tab).then((video) => download(video, info.menuItemId));
});

// A normal click opens the panel; only middle-clicks arrive here.
// Any click on the button or its menu grants activeTab, which exposes tab.url.
browser.pageAction.onClicked.addListener((tab) => videoOf(tab).then((video) => download(video, "mp4")));

// ---- Address bar icon in the color chosen in the panel ----

let icon = null;
const ORIGINAL_ICON = fetch("icon.svg").then((response) => response.text());

async function updateIcon(color) {
  const stroke = color === "gray" ? "oklch(0.68 0.01 285)" : `oklch(0.68 0.18 ${color})`;
  icon = color === null ? null
    : "data:image/svg+xml," + encodeURIComponent((await ORIGINAL_ICON).replace("#ff4b4b", stroke));
}
// Firefox forgets a tab's icon whenever it loads another page.
const showIcon = (tabId) => browser.pageAction.setIcon({ tabId, path: icon ?? "icon.svg" }).catch(() => {});

browser.storage.local.get("color").then(({ color = null }) => updateIcon(color));
browser.tabs.onUpdated.addListener((tabId) => { if (icon) showIcon(tabId); }, { properties: ["status"] });
browser.storage.onChanged.addListener(async (changes) => {
  if (!changes.color) return;
  await updateIcon(changes.color.newValue ?? null);
  for (const tab of await browser.tabs.query({})) showIcon(tab.id);
});
