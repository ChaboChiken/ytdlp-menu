"use strict";

// Runs on Instagram: the page has already loaded the video in the middle of the window, so its address is known here.
// Asking Instagram for it again often fails without a login. The result is { media }, or null.
(() => {
  const middle = innerHeight / 2;
  const distance = (el) => {
    const box = el.getBoundingClientRect();
    return Math.abs(box.top + box.height / 2 - middle);
  };
  const video = [...document.querySelectorAll("video")].filter((el) => el.offsetWidth && el.videoWidth)
    .sort((a, b) => distance(a) - distance(b))[0];
  if (!video) return null;
  const usable = (address) => typeof address === "string" && address.startsWith("https://");

  // What the site's player was given, which React keeps at the elements around the video.
  function fromPlayer() {
    let steps = 0;
    for (let el = video; el && el !== document.body && steps < 80; el = el.parentElement) {
      const page = el.wrappedJSObject;
      const key = Object.keys(page).find((name) => name.startsWith("__reactFiber$"));
      for (let fiber = key && page[key]; fiber && steps < 80; fiber = fiber.return, steps++) {
        for (const { data } of Array.from(fiber.memoizedProps?.implementations ?? [])) {
          const found = [data?.hdSrc, data?.sdSrc].filter(usable);
          if (found.length) return found.map(String);
        }
      }
    }
    return [];
  }

  let addresses = [];
  try { addresses = fromPlayer(); } catch { /* the site has changed */ }
  if (!addresses.length && usable(video.currentSrc)) addresses = [video.currentSrc];
  if (!addresses.length) return null;

  const id = location.pathname.match(/\/(?:p|reels?|tv)\/([\w-]+)/)?.[1] ?? location.pathname.match(/\/stories\/.*?(\d+)/)?.[1];
  if (!id) return null;
  const own = location.pathname.match(/^\/([\w.]+)\/(?:p|reel)\//)?.[1] ?? location.pathname.match(/^\/stories\/(?!highlights)([\w.]+)\//)?.[1];
  // Only right if it is about this post: the site does not renew it when going to the next one.
  const given = document.querySelector("meta[property='og:url']")?.content ?? "";
  const author = own ?? (given.includes(id) ? given.match(/instagram\.com\/([\w.]+)\/(?:p|reel)\//)?.[1] : null)
    ?? document.title.match(/^(?:\(\d+\+?\) )?(.+?) (?:on Instagram|\(@|•)/)?.[1];
  return {
    media: {
      addresses, id,
      title: author ? `Video by ${author}` : "Instagram video",
      duration: Number.isFinite(video.duration) ? video.duration : null,
      loggedIn: /(^|; )ds_user_id=/.test(document.cookie),
    },
  };
})();
