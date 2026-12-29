"use strict";

// Adds a download button beside the share button of posts with a video or GIF on Twitter/X.

const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  // Drawn on the same 24 px grid and as thick as the site's own icons.
  ready: "M12 3v12.5M6.5 10.5L12 16l5.5-5.5M4 15v3.5A2.5 2.5 0 0 0 6.5 21h11a2.5 2.5 0 0 0 2.5-2.5V15",
  done: "M4.5 12.5l5 5 10-11",
  failed: "M12 4v10M12 17.5v2.5",
};

// The site has two layouts: the older one names its parts in data-testid, the one from late 2026 mostly does not.
const ACTION = "[data-engagement-action], [data-testid='reply']";
const QUOTE = "[role='link'], [data-testid^='quote']";

// The rows of buttons (reply, like, share, ...) under the posts.
const rows = (root) => new Set([...root.querySelectorAll(ACTION)].map((el) => el.closest("[role='group']")).filter(Boolean));

// "gif", "mp4", or null without either. The site turns GIFs into silent videos, but keeps them at addresses of their own.
function mediaOf(root) {
  const videos = root.querySelectorAll("video");
  const addresses = [...root.querySelectorAll("video, video source, img")]
    .flatMap((el) => [el.poster, el.currentSrc, el.src]).filter(Boolean);
  // A post with both is downloaded as video, so that nothing loses its sound.
  if (addresses.some((a) => /\/(ext_tw_video|amplify_video)(_thumb)?\/|^blob:/.test(a))) return "mp4";
  if (addresses.some((a) => /\/tweet_video(_thumb)?\//.test(a))) return "gif";
  return videos.length ? "mp4" : null;
}

// The address of the post that the row belongs to; that of a post quoted in it does not count.
function addressOf(root, row) {
  const own = (el) => {
    const quote = el.parentElement.closest(QUOTE);
    return !quote || quote.contains(row);
  };
  const links = [...root.querySelectorAll("a[href*='/status/']")].filter(own);
  const candidates = [
    links.find((a) => a.querySelector("time"))?.getAttribute("href"),
    row.closest("[data-href*='/status/']")?.dataset.href,
    links[0]?.getAttribute("href"),
  ];
  for (const candidate of candidates) {
    const path = candidate && new URL(candidate, location.origin).pathname.match(/^\/\w+\/status\/\d+/)?.[0];
    if (path) return `https://x.com${path}`;
  }
  return null;
}

// What the row's button would download, or null: looks through ever larger surroundings, up to the next post.
function findMedia(row) {
  for (let root = row.parentElement; root && root !== document.body; root = root.parentElement) {
    if (rows(root).size > 1) return null;
    const mode = mediaOf(root);
    const url = mode && addressOf(root, row);
    if (url) return { mode, url };
    if (root.matches("article, main, [data-testid='cellInnerDiv']")) return null;
  }
  return null;
}

function show(button, state, title) {
  button.dataset.state = state;
  button.title = title;
  button.setAttribute("aria-label", title);
  button.querySelector("path").setAttribute("d", ICONS[state] ?? ICONS.ready);
}

const READY = { mp4: "Download video (mp4)", gif: "Download GIF" };

async function download(event) {
  // Otherwise the site opens the post.
  event.preventDefault();
  event.stopPropagation();
  const button = event.currentTarget;
  // Only real clicks: scripts of the page must not be able to start downloads.
  if (!event.isTrusted || button.dataset.state !== "ready") return;
  const found = findMedia(button.closest("[role='group']"));
  if (!found) return;
  const { mode, url } = found;
  show(button, "starting", "Starting…");
  const error = await browser.runtime.sendMessage({ url, mode }).catch((e) => e.message);
  if (error) show(button, "failed", error);
  else show(button, "done", "Download started");
  setTimeout(() => show(button, "ready", READY[mode]), error ? 6000 : 2500);
}

function createButton(mode, share) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ytdlp-menu-download";
  const icon = document.createElementNS(SVG, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.append(document.createElementNS(SVG, "path"));
  button.append(icon);
  // The site's icons differ in size between lists and single posts, and in color between themes.
  button.style.setProperty("--size", `${share.getBoundingClientRect().width || 18.75}px`);
  button.style.setProperty("--color", getComputedStyle(share).color);
  button.addEventListener("click", download);
  show(button, "ready", READY[mode]);
  return button;
}

function addButtons() {
  for (const row of rows(document)) {
    if (row.querySelector(".ytdlp-menu-download")) continue;
    // Share is the last one in the row.
    const icons = [...row.querySelectorAll("svg")].filter((el) => el.getBoundingClientRect().width);
    const share = icons.at(-1);
    const found = share && findMedia(row);
    if (!found) continue;
    const button = createButton(found.mode, share);
    // The newer layout keeps the last buttons together in a box.
    const box = row.lastElementChild;
    (box.classList.contains("shrink-0") && !box.matches(ACTION) && box.contains(share) ? box : row).append(button);
    // The site's buttons can be wider than their icons and stick out at the end of the row.
    const edge = share.closest("button, a")?.getBoundingClientRect().right - share.getBoundingClientRect().right;
    button.style.marginInlineEnd = `${Math.min(Math.max(edge || 0, 0), 16)}px`;
    // As far from share as share is from its other neighbor, if they stand close together.
    const left = (el) => el.getBoundingClientRect().left;
    const step = left(share) - left(icons.at(-2) ?? share);
    const size = share.getBoundingClientRect().width;
    const wanted = step > size && step < size * 2.5 ? step : size * 1.9;
    // The row shares out its free space, so a margin moves the button by less than its own width.
    const distance = (margin) => {
      button.style.marginInlineStart = `${margin}px`;
      return left(button.firstChild) - left(share);
    };
    const [without, moved] = [distance(0), distance(10)];
    distance(moved > without ? 10 * (wanted - without) / (moved - without) : 0);
  }
}

// Posts come and go while scrolling.
let planned = false;
new MutationObserver(() => {
  if (planned) return;
  planned = true;
  setTimeout(() => { planned = false; addButtons(); }, 200);
}).observe(document.documentElement, {
  childList: true, subtree: true, attributeFilter: ["src", "poster", "data-engagement-action"],
});
addButtons();
