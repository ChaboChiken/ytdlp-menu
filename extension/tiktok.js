"use strict";

// Runs in TikTok's feeds, whose address does not tell the video: finds the one in the middle of the window.
// Its result is { url, title }, or null.
(() => {
  const ID = /^\d{15,}$/;
  const middle = innerHeight / 2;
  const distance = (el) => {
    const box = el.getBoundingClientRect();
    return Math.abs(box.top + box.height / 2 - middle);
  };
  const video = [...document.querySelectorAll("video")].filter((el) => el.offsetWidth)
    .sort((a, b) => distance(a) - distance(b))[0];
  if (!video) return null;

  // The elements around this video, up to the whole post.
  const around = [];
  for (let el = video; el && el !== document.body && el.querySelectorAll("video").length < 2; el = el.parentElement) {
    around.push(el);
    if (el.matches("article, [data-e2e='recommend-list-item-container']")) break;
  }

  // The player is named after the video, such as "xgwrapper-0-7234567890123456789".
  const fromPlayer = () => around.map((el) => el.id.match(/^xgwrapper-.*?(\d{15,})$/)?.[1]).find(Boolean);

  // The site's own data about the post, which React keeps at its elements.
  const fromData = () => {
    for (const el of around) {
      const page = el.wrappedJSObject;
      const key = page && Object.keys(page).find((name) => name.startsWith("__reactFiber$"));
      let fiber = key && page[key];
      for (let i = 0; fiber && i < 40; i++, fiber = fiber.return) {
        const post = Object.values(fiber.memoizedProps ?? {}).find((value) => value?.video && ID.test(value.id));
        if (post) return String(post.id);
      }
    }
    return null;
  };

  const fromLinks = () => {
    const links = [...(around.at(-1)?.querySelectorAll("a[href*='/video/']") ?? [])];
    const ids = new Set(links.map((a) => a.href.match(/\/video\/(\d{15,})/)?.[1]).filter(Boolean));
    return ids.size === 1 ? [...ids][0] : null;
  };

  for (const find of [fromPlayer, fromData, fromLinks]) {
    let id = null;
    try { id = find(); } catch { /* the site has changed; try the next way */ }
    if (!id) continue;
    const text = around.at(-1).querySelector("[data-e2e='video-desc']")?.textContent.trim();
    // yt-dlp does not need the author's name.
    return { url: `https://www.tiktok.com/@/video/${id}`, title: text || "TikTok video" };
  }
  return null;
})();
