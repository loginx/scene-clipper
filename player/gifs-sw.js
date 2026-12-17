const SHELL = "gifs-shell-v18", MEDIA = "gifs-media", VIDEO = "gifs-video", PART = "gifs-video-part";
const CODE = ["/gifs/caption.js", "/gifs/mp4-muxer.js"];
const FONTS = ["barlow-condensed-800", "anton-400", "inter-600"].flatMap(f => [`/gifs/font-${f}-latin.woff2`, `/gifs/font-${f}-latin-ext.woff2`]);
const APP = ["/gifs/", "/gifs/app.webmanifest", "/gifs/icon-180.png", "/gifs/icon-192.png", "/gifs/icon-512.png", ...CODE, ...FONTS];
const DATA = "/gifs/gifs.json";
const MEDIA_PATH = /^\/(v\/[A-Za-z0-9][A-Za-z0-9._-]*\.gif|gifs\/thumbs\/[A-Za-z0-9][A-Za-z0-9._-]*\.jpg)$/;
const SAVED_PATH = /^\/gifs\/saved\/([a-z0-9-]{1,40})\.(?:mp4|vtt)$/;
const ANY = {ignoreVary: true};
const checked = new Map();               // media URL -> time of the last revalidation (lost on restart: harmless)

self.addEventListener("install", event => {
  event.waitUntil(caches.open(SHELL)
    .then(c => c.addAll(APP.map(u => new Request(u, {cache: "no-cache"}))))
    .catch(() => {})                       // the page still works; the shell is cached on its next fetch
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if ((k.startsWith("gifs-shell-") && k !== SHELL) || k === "gifs-video-tmp") await caches.delete(k);
    await self.clients.claim();
    try {                                  // the first visit fetched gifs.json before this worker ran: cache it now
      const r = await fetch(DATA, {cache: "no-cache"});
      if (r.ok) { await (await caches.open(SHELL)).put(DATA, r.clone()); await fresh(r); }
    } catch (e) {}
  })());
});

self.addEventListener("fetch", event => {
  const req = event.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  const p = url.pathname;
  if (req.mode === "navigate" && (p === "/gifs/" || p === "/gifs")) event.respondWith(networkFirst(event, "/gifs/"));
  else if (p === DATA) event.respondWith(networkFirst(event, DATA, fresh));
  else if (CODE.includes(p)) event.respondWith(networkFirst(event, p));
  else if (APP.includes(p)) event.respondWith(staleWhileRevalidate(event, SHELL, p));
  else if (MEDIA_PATH.test(p)) event.respondWith(staleWhileRevalidate(event, MEDIA, p));
  else if (SAVED_PATH.test(p)) event.respondWith(savedVideo(req, p));
});

async function networkFirst(event, key, onFresh) {
  const cache = await caches.open(SHELL);
  const net = fetch(event.request);
  event.waitUntil(net.then(async res => {
    if (!res.ok) return;
    const a = res.clone(), b = onFresh && res.clone();
    await cache.put(key, a);
    if (b) await onFresh(b);
  }).catch(() => {}));
  let res;
  try { res = await Promise.race([net, new Promise((_, no) => setTimeout(() => no(new Error("slow")), 5000))]); }
  catch (e) { res = null; }
  if (res && res.ok) return res;
  const hit = await cache.match(key, ANY);
  return hit || res || net;                // nothing cached: the network's answer or its error
}

async function staleWhileRevalidate(event, name, path) {
  const cache = await caches.open(name), hit = await cache.match(path, ANY);
  if (hit) {
    if (Date.now() - (checked.get(path) || 0) > 3600e3) {
      checked.set(path, Date.now());
      event.waitUntil(refresh(cache, path, hit).catch(() => {}));
    }
    return hit;
  }
  const res = await fetch(event.request);
  if (res.ok) { checked.set(path, Date.now()); event.waitUntil(cache.put(path, res.clone()).catch(() => {})); }
  return res;
}

async function refresh(cache, path, old) {
  const lm = old && old.headers.get("last-modified");
  const res = await fetch(path, {cache: "no-store", headers: lm ? {"If-Modified-Since": lm} : {}});
  if (res.status === 200) { await cache.put(path, res); return true; }   // 304: the cached copy is current
  return false;
}

self.addEventListener("message", event => {
  if (!event.data || event.data.type !== "refresh") return;
  event.waitUntil((async () => {
    const cache = await caches.open(MEDIA), changed = [], todo = await cache.keys();
    let gone = false;
    const one = async () => {              // 4 at a time: quick on a reload, still light (mostly 304s)
      while (todo.length && !gone) {
        const r = todo.shift(), p = new URL(r.url).pathname;
        try { const old = await cache.match(r, ANY); checked.set(p, Date.now()); if (await refresh(cache, p, old)) changed.push(p); }
        catch (e) { gone = true; }         // offline again
      }
    };
    await Promise.all([one(), one(), one(), one()]);
    if (event.source) event.source.postMessage({type: "refreshed", changed});
  })());
});

async function fresh(res) {
  const gifs = ((await res.json()).gifs || []);
  const want = new Set(), clips = new Set();
  for (const g of gifs) {
    for (const u of [g.gif, g.thumb]) {
      try { const x = new URL(u, location.origin); if (x.origin === location.origin && MEDIA_PATH.test(x.pathname)) want.add(x.pathname); }
      catch (e) {}
    }
    if (g.clip && g.clip.slug) clips.add(g.clip.slug);
  }
  if (!want.size) return;                  // never empty the cache on a broken or empty index
  const media = await caches.open(MEDIA), have = new Set();
  for (const r of await media.keys()) {
    const p = new URL(r.url).pathname;
    if (want.has(p)) have.add(p); else await media.delete(r);
  }
  const video = await caches.open(VIDEO);
  for (const r of await video.keys()) {
    const m = SAVED_PATH.exec(new URL(r.url).pathname);
    if (!m || !clips.has(m[1])) await video.delete(r);
  }
  const part = await caches.open(PART);     // pieces of half-done saves of clips that left the collection
  for (const r of await part.keys()) {
    const m = /^\/gifs\/part\/([a-z0-9-]{1,40})\//.exec(new URL(r.url).pathname);
    if (!m || !clips.has(m[1])) await part.delete(r);
  }
  for (const p of want) {
    if (have.has(p)) continue;
    try { const r = await fetch(p, {cache: "no-cache"}); if (r.ok) { await media.put(p, r); checked.set(p, Date.now()); } }
    catch (e) { return; }                  // offline again: try on the next open
  }
}

// A saved MP4, whole or as the byte range a <video> asks for (Safari plays only from 206 answers).
async function savedVideo(req, path) {
  const hit = await (await caches.open(VIDEO)).match(path, ANY);
  if (!hit) return new Response("not saved", {status: 404, headers: {"Content-Type": "text/plain"}});
  const blob = await hit.blob(), size = blob.size, type = hit.headers.get("content-type") || "video/mp4";
  const range = (req.headers.get("range") || "").trim();
  const m = /^bytes=(\d*)-(\d*)$/.exec(range);
  if (!m || (m[1] === "" && m[2] === "")) {  // no Range (or a multi-range): the whole file
    return new Response(blob, {status: 200, headers: {"Content-Type": type, "Content-Length": String(size), "Accept-Ranges": "bytes"}});
  }
  let start, end;
  if (m[1] === "") { start = Math.max(0, size - Number(m[2])); end = size - 1; }   // bytes=-N: the last N bytes
  else { start = Number(m[1]); end = m[2] === "" ? size - 1 : Math.min(Number(m[2]), size - 1); }
  if (start >= size || start > end) {
    return new Response(null, {status: 416, headers: {"Content-Range": `bytes */${size}`}});
  }
  return new Response(blob.slice(start, end + 1, type), {status: 206, headers: {
    "Content-Type": type, "Content-Length": String(end - start + 1),
    "Content-Range": `bytes ${start}-${end}/${size}`, "Accept-Ranges": "bytes"}});
}
