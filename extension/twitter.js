"use strict";

// Adds a download button beside the share button of posts with a video or GIF on Twitter/X.

const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  // Drawn on the same 24 px grid and as thick as the site's own icons.
  ready: "M12 3v12.5M6.5 10.5L12 16l5.5-5.5M4 15v3.5A2.5 2.5 0 0 0 6.5 21h11a2.5 2.5 0 0 0 2.5-2.5V15",
  done: "M4.5 12.5l5 5 10-11",
  failed: "M12 4v10M12 17.5v2.5",
};

// "gif", "mp4", or null without either. The site turns GIFs into silent videos, but keeps them at addresses of their own.
function mediaOf(post) {
  const addresses = [...post.querySelectorAll("video, video source, [data-testid='videoPlayer'] img, [data-testid='tweetPhoto'] img")]
    .flatMap((el) => [el.poster, el.currentSrc, el.src]).filter(Boolean);
  // A post with both is downloaded as video, so that nothing loses its sound.
  if (addresses.some((a) => /\/(ext_tw_video|amplify_video)(_thumb)?\/|^blob:/.test(a))) return "mp4";
  if (addresses.some((a) => /\/tweet_video(_thumb)?\//.test(a))) return "gif";
  return post.querySelector("video") ? "mp4" : null;
}

// The post's own address; that of a post quoted in it does not count.
function addressOf(post) {
  const link = [...post.querySelectorAll("a[href*='/status/']")]
    .find((a) => a.querySelector("time") && !a.parentElement.closest("[role='link']"));
  const path = link && new URL(link.href).pathname.match(/^\/\w+\/status\/\d+/)?.[0];
  return path ? `https://x.com${path}` : null;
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
  const post = button.closest("article");
  const [mode, url] = [mediaOf(post), addressOf(post)];
  if (!mode || !url) return;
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
  for (const post of document.querySelectorAll("article[data-testid='tweet']")) {
    if (post.querySelector(".ytdlp-menu-download")) continue;
    // The row of buttons; share is the last one in it.
    const row = [...post.querySelectorAll("[role='group']")].findLast((el) => el.querySelector("[data-testid='reply']"));
    const icons = row?.querySelectorAll("button svg, a svg");
    const share = icons?.[icons.length - 1];
    if (!share) continue;
    const mode = mediaOf(post);
    if (!mode || !addressOf(post)) continue;
    const button = createButton(mode, share);
    row.append(button);
    // As far from share as share is from its other neighbor, if they stand close together.
    const left = (el) => el.getBoundingClientRect().left;
    const step = left(share) - left(icons[icons.length - 2] ?? share);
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
}).observe(document.documentElement, { childList: true, subtree: true });
addButtons();
