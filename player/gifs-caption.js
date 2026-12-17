"use strict";
(function (G) {
const MAX_SECONDS = 140;
const EMOJI = '"Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji"';
const LATIN = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD";
const LATIN_EXT = "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF";
const FACES = {
  bar:  {family: "Gifs Caption Bar", weight: 800, file: "barlow-condensed-800", name: "Barlow Condensed ExtraBold",
         fallback: '"Arial Narrow", "Roboto Condensed", "Helvetica Neue", Arial, sans-serif'},
  meme: {family: "Gifs Caption Meme", weight: 400, file: "anton-400", name: "Anton",
         fallback: 'Impact, "Arial Black", sans-serif'},
  post: {family: "Gifs Caption Post", weight: 600, file: "inter-600", name: "Inter SemiBold",
         fallback: 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'}};
const STYLES = {bar: "Caption bar", meme: "Classic meme", post: "Post", cine: "Cinematic"};
const FACE = {bar: "bar", meme: "meme", post: "post", cine: "post", sub: "post"};   // Cinematic and subtitles: Inter
// Canvas shapes, in 1080-px units; the real width is FRAME_W (below) and everything scales with it.
const CANVASES = {feed: {W: 1080, H: 1350, safe: [0, 0], name: "Instagram feed 4:5"},
                  story: {W: 1080, H: 1920, safe: [250, 300], name: "Instagram Reels / Stories 9:16"},
                  square: {W: 1080, H: 1080, safe: [0, 0], name: "Square 1:1"},
                  original: {W: 0, H: 0, safe: [0, 0], name: "Original (clip width)"}};
const FRAME_W = 540, MIN_W = 480;
const THEMES = {light: {bg: "#ffffff", ink: "#0f1419"}, dark: {bg: "#000000", ink: "#e7e9ea"}};
const fontOf = (st, px) => { const f = FACES[FACE[st] || st]; return `${f.weight} ${px}px "${f.family}", ${EMOJI}, ${f.fallback}`; };
const even = x => Math.max(2, Math.round(x / 2) * 2);
const MEME_CAP = 0.19;                       // Meme text on the clip: each band at most 19 % of the clip's height

// The fonts, into a FontFaceSet (document.fonts). Resolves true when all loaded; a failure is retried on the next call.
let fontsP = null;
function loadFonts(set) {
  if (fontsP) return fontsP;
  const faces = [];
  for (const f of Object.values(FACES)) for (const [sub, range] of [["latin", LATIN], ["latin-ext", LATIN_EXT]])
    faces.push(new FontFace(f.family, `url(/gifs/font-${f.file}-${sub}.woff2) format("woff2")`,
                            {weight: String(f.weight), unicodeRange: range, display: "block"}));
  for (const f of faces) set.add(f);
  return fontsP = Promise.all(faces.map(f => f.load().then(() => true, () => false))).then(r => {
    if (r.every(Boolean)) return true;
    for (const f of faces) set.delete(f);
    fontsP = null; return false;
  });
}

const graphemes = s => typeof Intl !== "undefined" && Intl.Segmenter
  ? [...new Intl.Segmenter(undefined, {granularity: "grapheme"}).segment(s)].map(x => x.segment) : Array.from(s);

// Word wrap to a width; explicit line breaks are kept; a word wider than the line is broken between characters.
function wrap(ctx, text, width) {
  const out = [];
  for (const para of text.split(/\r?\n/)) {
    let line = "";
    for (const word of para.split(/ +/)) {
      if (!word) continue;
      const test = line ? `${line} ${word}` : word;
      if (ctx.measureText(test).width <= width) { line = test; continue; }
      if (line) out.push(line);
      line = "";
      if (ctx.measureText(word).width <= width) { line = word; continue; }
      for (const ch of graphemes(word)) {
        if (line && ctx.measureText(line + ch).width > width) { out.push(line); line = ""; }
        line += ch;
      }
    }
    out.push(line);
  }
  while (out.length && !out[out.length - 1]) out.pop();
  return out;
}

// Centred text: the same number of lines, but as even as possible (no lone last word).
function wrapEven(ctx, text, width) {
  const lines = wrap(ctx, text, width);
  if (lines.length < 2) return lines;
  let lo = width / 2, best = lines, hi = width;
  for (const w of text.split(/\s+/)) lo = Math.max(lo, ctx.measureText(w).width);
  if (lo >= hi) return lines;
  for (let i = 0; i < 9; i++) {
    const mid = (lo + hi) / 2, t = wrap(ctx, text, mid);
    if (t.length <= lines.length) { best = t; hi = mid; } else lo = mid;
  }
  return best;
}

function cut(ctx, lines, n, width) {        // at most n lines; the last one ends with an ellipsis
  if (lines.length <= n) return lines;
  const out = lines.slice(0, Math.max(1, n));
  let last = out[out.length - 1] + "…";
  while (graphemes(last).length > 1 && ctx.measureText(last).width > width) last = graphemes(last).slice(0, -2).join("") + "…";
  out[out.length - 1] = last;
  return out;
}

// One text block: lines at a size, its box (x = anchor of the alignment, y = top), how it is painted.
function block(ctx, style, fs, lines, lh, x, y, align, more) {
  ctx.font = fontOf(style, fs);
  const asc = Math.round(ctx.measureText("H").actualBoundingBoxAscent || fs * 0.7);
  return Object.assign({font: fontOf(style, fs), fs, lines, lh, x: Math.round(x), y: Math.round(y), h: lines.length * lh,
                        align, asc, layer: "base"}, more);
}

// The picture. o: {text, style, canvas, pos, theme, align, rounded, srcW, srcH, frameW?}. Every size is for a 1080 px wide frame,
// scaled by u = W / 1080. The caption font shrinks until the text has at most 4 lines and the clip keeps
// at least 60 % of the size it would have without a caption; past the smallest size the text is cut with an ellipsis.
function layout(ctx, o) {
  const L = layoutAt(ctx, o, 0);
  if (!(o.srcW > 0) || L.video.w <= o.srcW + 1) return L;
  // The clip would be scaled up: a narrower frame, so the clip shows at about its own pixel width.
  const W2 = even(Math.max(MIN_W, L.W * o.srcW / L.video.w));
  return W2 < L.W ? layoutAt(ctx, o, W2) : L;
}
function layoutAt(ctx, o, forceW) {
  const style = o.style in STYLES ? o.style : "bar", canvas = o.canvas in CANVASES ? o.canvas : "feed";
  const sw = o.srcW > 0 ? o.srcW : 16, sh = o.srcH > 0 ? o.srcH : 9, cv = CANVASES[canvas], fixed = canvas !== "original", SW = o.frameW || FRAME_W;
  const W = forceW || (fixed ? SW : even(Math.min(SW, Math.max(MIN_W, sw)))), u = W / 1080, safe = cv.safe.map(x => Math.round(x * u));
  const CH = fixed ? even(cv.H * u) : 0;      // the fixed canvas's height at this width
  const room = fixed ? CH - safe[0] - safe[1] : Infinity;   // the height captions and clip may use
  const fit = (mw, mh) => { const s = Math.min(mw / sw, mh / sh); return {w: Math.round(sw * s), h: Math.round(sh * s)}; };
  const step = Math.max(1, Math.round(2 * u)), text = (o.text || "").trim();
  const pos = style === "meme" && o.pos === "both" ? "both" : o.pos === "bottom" ? "bottom" : "top";
  const L = {W, H: 0, style, canvas, srcW: o.srcW > 0 ? o.srcW : 0, srcH: o.srcH > 0 ? o.srcH : 0, pos, safe, face: FACES[FACE[style]].family, faceName: FACES[FACE[style]].name, blocks: [], radius: 0};
  const subs = !!o.subs, sfs = Math.round(Math.min(54 * u, Math.max(26 * u, 0.045 * W)));   // subtitle size under the clip

  if (style === "meme") {                   // white outlined capitals: in the empty space around the clip, else on it
    const full = fit(W, fixed ? CH : Infinity), nl = text.indexOf("\n");
    const parts = (pos === "both" ? (nl < 0 ? [text, ""] : [text.slice(0, nl), text.slice(nl + 1)]) : pos === "top" ? [text, ""] : ["", text])
      .map(t => t.trim().toLocaleUpperCase());
    const n = parts.filter(Boolean).length;
    const hiFs = Math.round(0.11 * full.w), loFs = Math.round(Math.max(36 * u, 0.045 * full.w));   // loFs: still readable
    const edge = Math.round(28 * u);       // outside: the text keeps this far from the frame's (safe) edges
    const lwOf = fs => Math.max(2, Math.round(fs * 0.14)), lhOf = fs => Math.round(fs * 1.06);
    const wrapAt = (fs, w) => { ctx.font = fontOf("meme", fs); return parts.map(t => t ? wrapEven(ctx, t, w) : []); };
    const cutAt = (fs, ls, k, w) => { ctx.font = fontOf("meme", fs); return ls.map(l => cut(ctx, l, k, w)); };
    // (1) Outside: the text in the empty space directly above / below the clip (fixed canvases; inside the 9:16 safe
    // zone). It may overlap the clip edge by up to 5 % of the clip's height when the space is short; then the clip may
    // shrink to minScale of its full size. Up to 4 lines a band (it does not cover the clip). cutOK: at the smallest
    // size, cut the text (ellipsis) to what fits.
    const outside = (minScale, cutOK) => {
      const ovMax = Math.round(0.05 * full.h), mx = Math.round(Math.max(24 * u, 0.04 * W)), room2 = room - 2 * edge;
      for (let fs = hiFs; fs >= loFs; fs -= step) {
        const lw = lwOf(fs), lh = lhOf(fs), gap = Math.round(0.3 * fs), wrapW = W - 2 * mx - lw, last = fs - step < loFs;
        const ls = wrapAt(fs, wrapW), most = Math.max(...ls.map(l => l.length));
        for (let k = Math.min(4, most); k >= 1; k--) {
          if (most > k && !(cutOK && last)) break;
          const cl = most > k ? cutAt(fs, ls, k, wrapW) : ls, tH = cl.reduce((a, l) => a + l.length * lh, 0);
          const spare = room2 - full.h, need = tH + n * gap;
          let vh = full.h, d = gap;
          if (need > spare) { d = gap - Math.ceil((need - spare) / n); if (d < -ovMax) { d = -ovMax; vh = room2 - tH + n * ovMax; } }
          if (vh >= minScale * full.h) return {fs, lw, lh, lines: cl, d, v: fit(W, Math.min(full.h, vh)), cut: most > k};
          if (!(cutOK && last)) break;
        }
      }
      return null;
    };
    // (2) Over: on the clip (Original canvas, or no room around it). Each band at most MEME_CAP of the clip's height and
    // 3 lines; the font shrinks down to loFs, then the text is cut.
    const over = () => {
      const v = full, H = fixed ? CH : even(v.h), vy = Math.round((H - v.h) / 2);
      const top = Math.max(vy, safe[0]), bot = Math.min(vy + v.h, H - safe[1]), band = bot - top;
      const margin = Math.round(Math.max(10 * u, 0.025 * Math.min(v.w, band)));
      const maxH = Math.min(MEME_CAP * v.h, (pos === "both" ? 0.45 : 0.9) * band - margin);
      let c = null;
      for (let fs = Math.min(hiFs, Math.round(maxH / 1.06)); fs >= loFs || !c; fs -= step) {
        const lw = lwOf(fs), lh = lhOf(fs), wrapW = v.w - 2 * margin - lw;
        c = {fs, lw, lh, wrapW, lines: wrapAt(fs, wrapW)};
        if (c.lines.every(l => l.length <= 3 && l.length * lh <= maxH)) break;
        if (fs - step < loFs) break;
      }
      const k = Math.max(1, Math.min(3, Math.floor(maxH / c.lh)));
      c.cut = c.lines.some(l => l.length > k);
      if (c.cut) c.lines = cutAt(c.fs, c.lines, k, c.wrapW);
      return Object.assign(c, {v, H, vy, top, bot, margin});
    };
    const o1 = n && fixed ? outside(1, false) || outside(0.85, false) : null, o2 = o1 ? null : over();
    const oc = o2 && o2.cut && fixed ? outside(0.85, true) : null;    // too long: cut, but out of the clip when there is room
    const out = o1 || oc;
    if (out) {
      const [hT, hB] = out.lines.map(l => l.length * out.lh), v = out.v;
      const g = (hT ? hT + out.d : 0) + v.h + (hB ? hB + out.d : 0), y0 = Math.round(safe[0] + edge + (room - 2 * edge - g) / 2);
      const vy = y0 + (hT ? hT + out.d : 0);
      Object.assign(L, {H: CH, bg: "#000000", video: {x: Math.round((W - v.w) / 2), y: vy, w: v.w, h: v.h},
                        meme: {mode: "outside", cap: MEME_CAP}, overflow: out.cut});
      out.lines.forEach((ls, i) => { if (!ls.length) return;
        L.blocks.push(block(ctx, "meme", out.fs, ls, out.lh, W / 2, i === 0 ? y0 : vy + v.h + out.d, "center",
                            {layer: "over", fill: "#ffffff", stroke: "#000000", lw: out.lw, where: i === 0 ? "top" : "bottom"})); });
    } else {
      const c = o2;
      Object.assign(L, {H: c.H, bg: "#000000", video: {x: Math.round((W - c.v.w) / 2), y: c.vy, w: c.v.w, h: c.v.h},
                        meme: {mode: "over", cap: MEME_CAP}, overflow: c.cut});
      c.lines.forEach((ls, i) => { if (!ls.length) return;
        const h = ls.length * c.lh;
        L.blocks.push(block(ctx, "meme", c.fs, ls, c.lh, W / 2, i === 0 ? c.top + c.margin : c.bot - c.margin - h, "center",
                            {layer: "over", fill: "#ffffff", stroke: "#000000", lw: c.lw, where: i === 0 ? "top" : "bottom"})); });
    }
  } else if (style === "bar") {             // a white bar with black condensed text, the clip under (or over) it
    const padX = Math.round(44 * u), wrapW = W - 2 * padX, full = fit(W, room);
    let c = null;
    for (let fs = Math.round(100 * u); fs >= Math.round(40 * u); fs -= step) {
      ctx.font = fontOf("bar", fs);
      const lines = text ? wrapEven(ctx, text, wrapW) : [], lh = Math.round(fs * 1.1), padY = Math.round(fs * 0.42);
      const barH = lines.length ? lines.length * lh + 2 * padY : 0;
      c = {fs, lines, lh, padY, barH, v: fit(W, room - barH)};
      if (lines.length <= 4 && (!fixed || c.v.h >= 0.6 * full.h)) break;
    }
    if (c.lines.length > 4 || (fixed && c.v.h < 0.6 * full.h)) {
      ctx.font = fontOf("bar", c.fs);
      const n = fixed ? Math.floor((room - 0.6 * full.h - 2 * c.padY) / c.lh) : 4;
      c.lines = cut(ctx, c.lines, Math.min(4, Math.max(1, n)), wrapW);
      c.barH = c.lines.length * c.lh + 2 * c.padY; c.v = fit(W, room - c.barH);
    }
    const g = c.barH + c.v.h, H = fixed ? CH : even(g), y0 = Math.round(fixed ? safe[0] + (room - g) / 2 : (H - g) / 2);
    const top = pos === "top", barY = top ? y0 : y0 + c.v.h;
    Object.assign(L, {H, bg: "#ffffff", bar: {y: barY, h: c.barH},
                      video: {x: Math.round((W - c.v.w) / 2), y: top ? y0 + c.barH : y0, w: c.v.w, h: c.v.h}});
    if (c.lines.length) L.blocks.push(block(ctx, "bar", c.fs, c.lines, c.lh, W / 2, barY + c.padY, "center", {fill: "#000000", where: pos}));
  } else if (style === "cine") {            // letterbox: black frame, the clip in the middle, white text in the black
    const padX = Math.round(72 * u), wrapW = W - 2 * padX, edge = Math.round(36 * u), full = fit(W, room);
    const subBand = Math.round(2 * 1.2 * sfs + 0.4 * sfs), subGap = Math.round(0.35 * sfs);
    const make = below => {                 // below: reserve the subtitle band under the clip
      const sNeed = below ? subGap + subBand + edge : 0;
      let c = null;
      for (let fs = Math.round(58 * u); fs >= Math.round(34 * u); fs -= step) {
        ctx.font = fontOf("cine", fs);
        const lines = text ? wrapEven(ctx, text, wrapW) : [], lh = Math.round(fs * 1.28), gap = Math.round(Math.max(28 * u, 0.6 * fs));
        const tNeed = lines.length ? lines.length * lh + gap + edge : 0;
        c = {fs, lines, lh, gap, tNeed, sNeed, below, v: fit(W, room - tNeed - sNeed)};
        if (lines.length <= 4 && (!fixed || c.v.h >= 0.6 * full.h)) break;
      }
      if (c.lines.length > 4 || (fixed && c.v.h < 0.6 * full.h)) {
        ctx.font = fontOf("cine", c.fs);
        const n = fixed ? Math.floor((room - sNeed - c.gap - edge - 0.6 * full.h) / c.lh) : 4;
        c.lines = cut(ctx, c.lines, Math.min(4, Math.max(1, n)), wrapW);
        c.tNeed = c.lines.length ? c.lines.length * c.lh + c.gap + edge : 0; c.v = fit(W, room - c.tNeed - sNeed);
      }
      return c;
    };
    // The subtitles go under the clip when the caption is not there and the clip keeps 90 % of its size; else on it.
    let c = make(false);
    if (subs && !(pos === "bottom" && c.lines.length)) { const b = make(true); if (!fixed || b.v.h >= 0.9 * c.v.h) c = b; }
    const top = pos === "top", tH = c.lines.length * c.lh;
    const topNeed = top ? c.tNeed : 0, botNeed = (top ? 0 : c.tNeed) + c.sNeed, vh = c.v.h;
    let H, vy;
    if (fixed) {                            // centred like a letterbox when both bands fit, else the group centred
      H = CH; const yc = Math.round(safe[0] + (room - vh) / 2);
      vy = yc - safe[0] >= topNeed && safe[0] + room - (yc + vh) >= botNeed ? yc : Math.round(safe[0] + topNeed + (room - topNeed - botNeed - vh) / 2);
    } else { H = even(topNeed + vh + botNeed); vy = topNeed; }
    Object.assign(L, {H, bg: "#000000", video: {x: Math.round((W - c.v.w) / 2), y: vy, w: c.v.w, h: vh}});
    if (c.lines.length) {                   // the text centred in the black space on its side (inside the safe zone)
      const a = top ? safe[0] : vy + vh + c.gap, b = top ? vy - c.gap : H - safe[1] - c.sNeed;
      const ty = Math.round(top ? Math.min(b - tH, Math.max(a + edge / 2, a + (b - a - tH) / 2)) : Math.max(a, Math.min(b - tH - edge / 2, a + (b - a - tH) / 2)));
      L.blocks.push(block(ctx, "cine", c.fs, c.lines, c.lh, W / 2, ty, "center", {fill: "#ffffff", where: pos}));
    }
    if (c.below) L.sub = {where: "below", x: 0, y: vy + vh + subGap, w: W, h: subBand, fs: sfs, wrapW: W - 2 * padX};
  } else {                                  // post: padding, text, the clip with rounded corners
    const th = THEMES[o.theme] || THEMES.light, center = o.align === "center";
    const pad = Math.round(48 * u), gap = Math.round(28 * u), wrapW = W - 2 * pad, full = fit(wrapW, room - 2 * pad);
    let c = null;
    for (let fs = Math.round(58 * u); fs >= Math.round(34 * u); fs -= step) {
      ctx.font = fontOf("post", fs);
      const lines = text ? (center ? wrapEven : wrap)(ctx, text, wrapW) : [], lh = Math.round(fs * 1.3);
      const tH = lines.length * lh, gp = lines.length ? gap : 0;
      c = {fs, lines, lh, tH, gp, v: fit(wrapW, room - 2 * pad - tH - gp)};
      if (lines.length <= 4 && (!fixed || c.v.h >= 0.6 * full.h)) break;
    }
    if (c.lines.length > 4 || (fixed && c.v.h < 0.6 * full.h)) {
      ctx.font = fontOf("post", c.fs);
      const n = fixed ? Math.floor((room - 2 * pad - c.gp - 0.6 * full.h) / c.lh) : 4;
      c.lines = cut(ctx, c.lines, Math.min(4, Math.max(1, n)), wrapW);
      c.tH = c.lines.length * c.lh; c.v = fit(wrapW, room - 2 * pad - c.tH - c.gp);
    }
    const g = 2 * pad + c.tH + c.gp + c.v.h, H = fixed ? CH : even(g), y0 = Math.round(fixed ? safe[0] + (room - g) / 2 : (H - g) / 2);
    const top = pos === "top", ty = top ? y0 + pad : y0 + pad + c.v.h + c.gp;
    Object.assign(L, {H, bg: th.bg, theme: th === THEMES.dark ? "dark" : "light", align: center ? "center" : "left", pad,
                      radius: o.rounded === false ? 0 : Math.round(26 * u),
                      video: {x: Math.round((W - c.v.w) / 2), y: top ? y0 + pad + c.tH + c.gp : y0 + pad, w: c.v.w, h: c.v.h}});
    if (c.lines.length) L.blocks.push(block(ctx, "post", c.fs, c.lines, c.lh, center ? W / 2 : pad, ty, center ? "center" : "left", {fill: th.ink, where: pos}));
  }
  if (subs && !L.sub) {                     // on the clip: bottom-centred, clear of caption text that covers the clip
    const v = L.video, m = Math.round(Math.max(12 * u, 0.04 * v.h));
    let top = Math.max(v.y + m, safe[0]), bot = Math.min(v.y + v.h - m, L.H - safe[1]);
    for (const b of L.blocks) {
      if (b.y + b.h <= v.y || b.y >= v.y + v.h) continue;
      if (b.y + b.h / 2 > v.y + v.h / 2) bot = Math.min(bot, b.y - m); else top = Math.max(top, b.y + b.h + m);
    }
    const fs = Math.max(Math.round(14 * u), Math.min(Math.round(Math.min(54 * u, Math.max(24 * u, 0.045 * v.w))), Math.floor((bot - top) / 2.8)));
    const h = Math.round(2 * 1.2 * fs + 0.4 * fs);
    L.sub = {where: "clip", x: v.x, y: Math.max(top, bot - h), w: v.w, h, fs, wrapW: Math.round(0.9 * v.w)};
  }
  if (L.sub) Object.assign(L.sub, {lh: Math.round(1.2 * L.sub.fs), minFs: Math.round(0.8 * L.sub.fs), lw: Math.max(3, Math.round(0.16 * L.sub.fs))});
  L.fs = L.blocks.length ? L.blocks[0].fs : 0;
  L.lines = L.blocks.reduce((n, b) => n + b.lines.length, 0);
  return L;
}

const FPS = 30, AUDIO = {stereo: 96000, mono: 64000}, VIDEO_FILL = 0.82;
const RATE = {bpp: 0.2, min: 0.4e6, max: 1.05e6};
function plan(L, sound) {                   // sound: "stereo" | "mono" | "none"
  const r = RATE, v = L.video, px = Math.min(v.w * v.h, L.srcW * L.srcH || Infinity);
  const video = Math.round(Math.min(r.max, Math.max(r.min, px * FPS * r.bpp + 50e3)) / 1e4) * 1e4;
  return {video, audio: AUDIO[sound] || 0};
}
// The file size to expect for `seconds` of it (bytes): the video at what VBR really fills, the sound, the MP4's boxes.
const estimate = (L, seconds, sound) => { const p = plan(L, sound); return Math.round((p.video * VIDEO_FILL + p.audio) * seconds / 8 + 2000 + 60 * seconds); };

// WebVTT -> [{start, end, text}] (seconds; tags dropped, lines of a cue joined).
function parseVtt(txt) {
  const out = [], ts = x => { const m = /^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})$/.exec(x.trim());
    return m ? (+(m[1] || 0)) * 3600 + (+m[2]) * 60 + (+m[3]) + (+m[4].padEnd(3, "0")) / 1000 : NaN; };
  for (const blk of String(txt || "").replace(/\r/g, "").split(/\n{2,}/)) {
    const lines = blk.split("\n"), i = lines.findIndex(l => l.includes("-->")); if (i < 0) continue;
    const [a, b] = lines[i].split("-->"), s = ts(a), e = ts(b.trim().split(/\s+/)[0]);
    const text = lines.slice(i + 1).join(" ").replace(/<[^>]*>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
      .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
    if (text && e > s) out.push({start: s, end: e, text});
  }
  return out;
}

// The subtitle parts of a trim [s, e] (cue times in clip seconds): [{s, e (seconds from the trim start), lines, fs, cue}].
function subParts(ctx, L, cues, s, e) {
  const S = L.sub, out = []; if (!S) return out;
  for (const [ci, c] of (cues || []).entries()) {
    if (c.end <= s || c.start >= e) continue;
    const text = c.text.replace(/\s+/g, " ").trim(); if (!text) continue;
    let fs = S.fs, lines;
    for (;; fs--) { ctx.font = fontOf("sub", fs); lines = wrapEven(ctx, text, S.wrapW - S.lw); if (lines.length <= 2 || fs <= S.minFs) break; }
    let parts = [{s: c.start, e: c.end, lines, fs}];
    if (lines.length > 2) {                 // a long line: 2-line parts, each timed by its share of the characters
      ctx.font = fontOf("sub", S.fs);
      const all = wrap(ctx, text, S.wrapW - S.lw), k = Math.ceil(all.length / 2), words = text.split(" ");
      let groups = [];                      // k parts of about the same length (no lone last word), else line pairs
      for (let i = 0, g = 0, acc = ""; i < words.length; i++) {
        acc = acc ? `${acc} ${words[i]}` : words[i];
        const left = words.slice(i + 1).join(" ").length;
        if (g < k - 1 && acc.length >= (acc.length + 1 + left) / (k - g)) { groups.push(acc); acc = ""; g++; }
        if (i === words.length - 1 && acc) groups.push(acc);
      }
      if (groups.some(g => wrap(ctx, g, S.wrapW - S.lw).length > 2)) {
        groups = []; for (let i = 0; i < all.length; i += 2) groups.push(all.slice(i, i + 2).join(" "));
      }
      const total = groups.reduce((n, g) => n + g.length, 0); let t = c.start;
      parts = groups.map(g => { const d = (c.end - c.start) * g.length / total, p = {s: t, e: t + d, lines: wrapEven(ctx, g, S.wrapW - S.lw), fs: S.fs}; t += d; return p; });
    }
    for (const p of parts) if (p.e > s && p.s < e)
      out.push({s: +Math.max(0, p.s - s).toFixed(3), e: +Math.min(e - s, p.e - s).toFixed(3), lines: p.lines, fs: p.fs, cue: ci});
  }
  return out;
}

// One subtitle part, into a canvas of the subtitle box's size: centred, the last line at the bottom ("clip") or the
// first line at the top ("below"); white with a soft dark outline.
function drawSub(ctx, L, p) {
  const S = L.sub, lh = Math.round(1.2 * p.fs), pad = S.h - 2 * Math.round(1.2 * S.fs), n = p.lines.length;
  ctx.save(); ctx.font = fontOf("sub", p.fs); ctx.textAlign = "center"; ctx.textBaseline = "alphabetic";
  const asc = Math.round(ctx.measureText("H").actualBoundingBoxAscent || p.fs * 0.73), lw = Math.max(3, Math.round(0.16 * p.fs));
  const y0 = S.where === "below" ? Math.round(pad / 2) : Math.round(S.h - pad / 2 - n * lh);
  ctx.lineJoin = "round"; ctx.miterLimit = 2; ctx.lineWidth = lw; ctx.strokeStyle = "rgba(0,0,0,.88)";
  ctx.shadowColor = "rgba(0,0,0,.55)"; ctx.shadowBlur = Math.round(0.3 * p.fs);
  p.lines.forEach((line, i) => ctx.strokeText(line, S.w / 2, y0 + i * lh + Math.round((lh + asc) / 2)));
  ctx.shadowColor = "transparent"; ctx.shadowBlur = 0; ctx.fillStyle = "#ffffff";
  p.lines.forEach((line, i) => ctx.fillText(line, S.w / 2, y0 + i * lh + Math.round((lh + asc) / 2)));
  ctx.restore();
}
const subAt = (parts, t) => parts.find(p => t >= p.s && t < p.e) || null;   // t: seconds from the trim start

function drawBlock(ctx, b) {
  ctx.save(); ctx.font = b.font; ctx.textAlign = b.align; ctx.textBaseline = "alphabetic";
  b.lines.forEach((line, i) => {
    const y = b.y + i * b.lh + Math.round((b.lh + b.asc) / 2);
    if (b.stroke) {
      ctx.lineJoin = "round"; ctx.miterLimit = 2; ctx.lineWidth = b.lw; ctx.strokeStyle = b.stroke;
      ctx.strokeText(line, b.x, y);
    }
    ctx.fillStyle = b.fill; ctx.fillText(line, b.x, y);
  });
  ctx.restore();
}

// "base": the background and the captions under the clip; "over": the captions over the clip (classic meme).
function drawLayer(ctx, L, layer) {
  if (layer === "base") { ctx.fillStyle = L.bg; ctx.fillRect(0, 0, L.W, L.H); }
  else ctx.clearRect(0, 0, L.W, L.H);
  for (const b of L.blocks) if (b.layer === layer) drawBlock(ctx, b);
}
const hasOver = L => L.blocks.some(b => b.layer === "over");

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  if (!r) { ctx.rect(x, y, w, h); return; }
  if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
  ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function drawMedia(ctx, L, src) {           // one picture of the clip or GIF, in its (rounded) box
  const v = L.video;
  ctx.save(); roundRect(ctx, v.x, v.y, v.w, v.h, L.radius); ctx.clip();
  ctx.fillStyle = "#000"; ctx.fillRect(v.x, v.y, v.w, v.h);
  if (src) { try { ctx.drawImage(src, v.x, v.y, v.w, v.h); } catch (e) {} }
  ctx.restore();
}

// Preview only: the parts of a 9:16 frame that Instagram's own buttons and text cover.
function drawGuides(ctx, L) {
  const [t, b] = L.safe, u = L.W / 1080; if (!t && !b) return;
  ctx.save();
  ctx.fillStyle = "rgba(255,59,48,.16)"; ctx.fillRect(0, 0, L.W, t); ctx.fillRect(0, L.H - b, L.W, b);
  ctx.strokeStyle = "rgba(255,59,48,.85)"; ctx.lineWidth = Math.max(2, Math.round(3 * u)); ctx.setLineDash([18 * u, 12 * u]);
  ctx.beginPath(); ctx.moveTo(0, t); ctx.lineTo(L.W, t); ctx.moveTo(0, L.H - b); ctx.lineTo(L.W, L.H - b); ctx.stroke();
  ctx.setLineDash([]); ctx.font = `600 ${Math.round(30 * u)}px system-ui, sans-serif`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.lineWidth = Math.round(6 * u); ctx.strokeStyle = "rgba(0,0,0,.6)"; ctx.fillStyle = "#fff";
  for (const [y, s] of [[t / 2, "Covered by Instagram's buttons"], [L.H - b / 2, "Covered by Instagram's buttons"]]) { ctx.strokeText(s, L.W / 2, y); ctx.fillText(s, L.W / 2, y); }
  ctx.restore();
}

// GIF: a small decoder (header, frames, LZW, disposal), so GIF frames work where ImageDecoder is missing (Safari).
function parseGif(buf) {
  const u8 = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  if (u8.length < 13 || String.fromCharCode(...u8.subarray(0, 4)) !== "GIF8") throw new Error("Not a GIF");
  const u16 = p => u8[p] | (u8[p + 1] << 8);
  const width = u16(6), height = u16(8), flags = u8[10];
  let p = 13, gct = null;
  if (flags & 0x80) { const n = 3 * (2 << (flags & 7)); gct = u8.subarray(p, p + n); p += n; }
  const blocks = () => { const parts = []; while (p < u8.length) { const n = u8[p++]; if (!n) break; parts.push(u8.subarray(p, p + n)); p += n; } return parts; };
  const frames = []; let gce = null;
  while (p < u8.length) {
    const b = u8[p++];
    if (b === 0x21) {
      const label = u8[p++], parts = blocks();
      if (label === 0xF9 && parts[0] && parts[0].length >= 4) {
        const d = parts[0]; gce = {disposal: (d[0] >> 2) & 7, transparent: d[0] & 1 ? d[3] : -1, delay: (d[1] | (d[2] << 8)) * 10};
      }
    } else if (b === 0x2C) {
      const x = u16(p), y = u16(p + 2), w = u16(p + 4), h = u16(p + 6), f = u8[p + 8]; p += 9;
      let pal = gct; if (f & 0x80) { const n = 3 * (2 << (f & 7)); pal = u8.subarray(p, p + n); p += n; }
      const minCode = u8[p++], parts = blocks(), g = gce || {disposal: 0, transparent: -1, delay: 0};
      frames.push({x, y, w, h, interlaced: !!(f & 0x40), pal, minCode, parts, disposal: g.disposal,
                   transparent: g.transparent, delay: g.delay <= 10 ? 100 : g.delay});   // browsers: <= 10 ms = 100 ms
      gce = null;
    } else break;                             // 0x3B = end
  }
  if (!frames.length) throw new Error("GIF without frames");
  return {width, height, frames, duration: frames.reduce((a, f) => a + f.delay, 0) / 1000};
}

function lzw(minCode, parts, npix) {
  const out = new Uint8Array(npix), clear = 1 << minCode, eoi = clear + 1;
  const prefix = new Int16Array(4096), suffix = new Uint8Array(4096), first = new Uint8Array(4096), stack = new Uint8Array(4097);
  for (let i = 0; i < clear; i++) { prefix[i] = -1; suffix[i] = i; first[i] = i; }
  let size = minCode + 1, mask = (1 << size) - 1, next = eoi + 1, old = -1, op = 0, acc = 0, bits = 0;
  outer: for (const part of parts) for (let k = 0; k < part.length; k++) {
    acc |= part[k] << bits; bits += 8;
    while (bits >= size) {
      const code = acc & mask; acc >>>= size; bits -= size;
      if (code === clear) { size = minCode + 1; mask = (1 << size) - 1; next = eoi + 1; old = -1; continue; }
      if (code === eoi) break outer;
      if (old === -1) { if (code >= clear) break outer; if (op < npix) out[op++] = code; old = code; continue; }
      if (code > next) break outer;           // corrupt
      let c = code, sp = 0;
      if (code === next) { stack[sp++] = first[old]; c = old; }
      while (c >= clear) { stack[sp++] = suffix[c]; c = prefix[c]; }
      stack[sp++] = c;
      const fc = c;
      while (sp && op < npix) out[op++] = stack[--sp];
      if (next < 4096) {
        prefix[next] = old; suffix[next] = fc; first[next] = first[old]; next++;
        if (next === mask + 1 && size < 12) { size++; mask = (1 << size) - 1; }
      }
      old = code;
    }
  }
  return out;
}

// The GIF's full pictures in order: {px (RGBA, reused), t (s), delay (s)}.
function* gifPictures(gif) {
  const Wg = gif.width, Hg = gif.height, px = new Uint8ClampedArray(Wg * Hg * 4);
  let prev = null, saved = null, t = 0;
  for (const f of gif.frames) {
    if (prev && prev.disposal === 2) {
      for (let y = prev.y; y < Math.min(Hg, prev.y + prev.h); y++) px.fill(0, (y * Wg + prev.x) * 4, (y * Wg + Math.min(Wg, prev.x + prev.w)) * 4);
    } else if (prev && prev.disposal === 3 && saved) px.set(saved);
    saved = f.disposal === 3 ? px.slice() : null;
    const idx = lzw(f.minCode, f.parts, f.w * f.h), pal = f.pal;
    const rows = [];
    if (f.interlaced) { for (const [s0, st] of [[0, 8], [4, 8], [2, 4], [1, 2]]) for (let r = s0; r < f.h; r += st) rows.push(r); }
    for (let i = 0; i < f.h; i++) {
      const row = f.interlaced ? rows[i] : i, Y = f.y + row; if (Y >= Hg) continue;
      for (let col = 0; col < f.w; col++) {
        const X = f.x + col; if (X >= Wg) break;
        const ci = idx[i * f.w + col]; if (ci === f.transparent) continue;
        const o = (Y * Wg + X) * 4;
        if (pal && ci * 3 + 2 < pal.length) { px[o] = pal[ci * 3]; px[o + 1] = pal[ci * 3 + 1]; px[o + 2] = pal[ci * 3 + 2]; }
        else { px[o] = px[o + 1] = px[o + 2] = ci; }
        px[o + 3] = 255;
      }
    }
    yield {px, t, delay: f.delay / 1000};
    t += f.delay / 1000; prev = f;
  }
}

G.CaptionKit = {MAX_SECONDS, STYLES, CANVASES, FRAME_W, FACES, plan, estimate, THEMES, fontOf, loadFonts, layout, drawLayer, hasOver, drawMedia, drawGuides, parseGif,
                parseVtt, subParts, drawSub, subAt};

// ---- worker ----
if (typeof importScripts !== "function" || typeof document !== "undefined") return;
importScripts("/gifs/mp4-muxer.js");
const post = (m, tr) => self.postMessage(m, tr || []);
// H.264 High first (what Instagram and X ask for), then Main, then Baseline; level 4.0 holds 1080x1920 at 30 fps, 4.2 is spare.
const VIDEO_CODECS = ["avc1.640028", "avc1.64002A", "avc1.4D0028", "avc1.4D002A", "avc1.42E028", "avc1.42E02A", "avc1.42E01F"];
const PROFILE = {"64": "High", "4D": "Main", "42": "Baseline"};

let job = null;

self.onmessage = async e => {
  const m = e.data;
  try {
    if (m.type === "start") await start(m);
    else if (m.type === "frame") frame(m.frame, m.t);
    else if (m.type === "end") await finish();
  } catch (err) {
    if (m.frame) try { m.frame.close(); } catch (x) {}
    fail(err);
  }
};

function fail(err) {
  if (job && job.failed) return;
  if (job) job.failed = true;
  post({type: "error", message: String((err && err.message) || err)});
}


async function start(m) {
  const L = m.L;
  const canvas = new OffscreenCanvas(L.W, L.H), ctx = canvas.getContext("2d", {alpha: false, willReadFrequently: true});
  // The rates: the page's plan (the same numbers as its size estimate), else this file's.
  const rate = m.rate || plan(L, m.audio ? (m.audio.mono ? "mono" : "stereo") : "none"), bitrate = rate.video;
  let vcfg = null;
  for (const codec of VIDEO_CODECS) {
    const c = {codec, width: L.W, height: L.H, bitrate, bitrateMode: "variable", framerate: FPS, latencyMode: "quality", avc: {format: "avc"}};
    try { if ((await VideoEncoder.isConfigSupported(c)).supported) { vcfg = c; break; } } catch (x) {}
  }
  if (!vcfg) throw new Error("This browser can't encode H.264 video.");
  let acfg = null, audioWhy = m.audio ? "" : (m.audioWhy || "no sound in the source");
  if (m.audio && typeof AudioEncoder === "undefined") audioWhy = "this browser can't encode sound";
  else if (m.audio) {
    const tries = [["aac", "mp4a.40.2"]].concat(m.sound === "opus" ? [["opus", "opus"]] : []);
    for (const [name, codec] of tries) {
      const c = {codec, sampleRate: m.audio.sampleRate, numberOfChannels: m.audio.channels.length, bitrate: rate.audio || AUDIO.stereo};
      try { if ((await AudioEncoder.isConfigSupported(c)).supported) { acfg = Object.assign({name}, c); break; } } catch (x) {}
    }
    if (!acfg) audioWhy = m.sound === "opus" ? "this browser can't encode AAC or Opus sound" : "this browser can't encode AAC sound";
  }
  const muxer = new Mp4Muxer.Muxer({
    target: new Mp4Muxer.ArrayBufferTarget(),
    video: {codec: "avc", width: L.W, height: L.H, frameRate: FPS},
    audio: acfg ? {codec: acfg.name, numberOfChannels: acfg.numberOfChannels, sampleRate: acfg.sampleRate} : undefined,
    fastStart: "in-memory", firstTimestampBehavior: "offset"});
  const venc = new VideoEncoder({output: (chunk, meta) => muxer.addVideoChunk(chunk, meta), error: fail});
  venc.configure(vcfg);
  job = {L, canvas, ctx, base: m.base, over: m.over || null, subs: L.sub && m.subs || [], muxer, venc, vcfg, acfg, audio: acfg ? m.audio : null, audioWhy,
         n: 0, lastTs: -1e9, endTs: 0, lastKey: -1e9, failed: false, range: m.range || null,
         yuv: new Uint8Array(L.W * L.H * 3 / 2), rgbFallback: false};
  post({type: "ready", W: L.W, H: L.H, video: vcfg.codec, audio: acfg ? acfg.name : null, audioWhy});
  if (m.kind === "gif") { await gifJob(m.gif, m.range); await finish(); }
}

function encode(src, ts, dur) {             // one output picture: caption layer, clip, layer over the clip
  const j = job;
  j.ctx.drawImage(j.base, 0, 0); drawMedia(j.ctx, j.L, src);
  if (j.over) j.ctx.drawImage(j.over, 0, 0);
  const sp = j.subs.length ? subAt(j.subs, ts / 1e6) : null;   // the subtitle of this moment
  if (sp) j.ctx.drawImage(sp.bmp, j.L.sub.x, j.L.sub.y);
  let out = null;
  if (!j.rgbFallback) {
    try {
      toI420(j.ctx.getImageData(0, 0, j.L.W, j.L.H).data, j.L.W, j.L.H, j.yuv);
      out = new VideoFrame(j.yuv, {format: "I420", codedWidth: j.L.W, codedHeight: j.L.H, timestamp: ts, duration: dur, colorSpace: BT709});
    } catch (e) { j.rgbFallback = true; }
  }
  if (!out) out = new VideoFrame(j.canvas, {timestamp: ts, duration: dur});
  const key = ts - j.lastKey >= 2e6;
  if (key) j.lastKey = ts;
  j.venc.encode(out, {keyFrame: key}); out.close();
  j.lastTs = ts; j.endTs = ts + dur; j.n++;
}

const BT709 = {primaries: "bt709", transfer: "bt709", matrix: "bt709", fullRange: false};
function toI420(p, W, H, out) {
  const U = W * H, V = U + (W >> 1) * (H >> 1), cw = W >> 1, row = W * 4;
  for (let r = 0; r < H; r += 2) {
    const y0 = r * W, y1 = y0 + W, k = (r >> 1) * cw;
    for (let c = 0, a = r * row, b = a + row; c < W; c += 2, a += 8, b += 8) {
      const R0 = p[a], G0 = p[a + 1], B0 = p[a + 2], R1 = p[a + 4], G1 = p[a + 5], B1 = p[a + 6];
      const R2 = p[b], G2 = p[b + 1], B2 = p[b + 2], R3 = p[b + 4], G3 = p[b + 5], B3 = p[b + 6];
      out[y0 + c] = (47 * R0 + 157 * G0 + 16 * B0 + 4224) >> 8; out[y0 + c + 1] = (47 * R1 + 157 * G1 + 16 * B1 + 4224) >> 8;
      out[y1 + c] = (47 * R2 + 157 * G2 + 16 * B2 + 4224) >> 8; out[y1 + c + 1] = (47 * R3 + 157 * G3 + 16 * B3 + 4224) >> 8;
      const R = R0 + R1 + R2 + R3, G = G0 + G1 + G2 + G3, B = B0 + B1 + B2 + B3, i = k + (c >> 1);
      out[U + i] = ((-26 * R - 86 * G + 112 * B + 512) >> 10) + 128;
      out[V + i] = ((112 * R - 102 * G - 10 * B + 512) >> 10) + 128;
    }
  }
}

// A clip picture. At most 30 per second: a 50 or 60 fps source loses every other picture (4 ms of slack for jitter).
function frame(vf, t) {
  if (!job || job.failed) { vf.close(); return; }
  const ts = Math.max(0, Math.round(t * 1e6));
  if (ts >= job.lastTs + 1e6 / FPS - 4000) encode(vf, ts, Math.round(1e6 / FPS));
  vf.close();
  post({type: "ack", n: job.n, q: job.venc.encodeQueueSize});
}

async function gifJob(buf, range) {         // a steady 30 fps out of the GIF's own timing, within the trim range
  const gif = parseGif(buf), pics = gifPictures(gif);
  const gc = new OffscreenCanvas(gif.width, gif.height), gctx = gc.getContext("2d");
  const s = Math.max(0, range ? range.start : 0), e = Math.min(gif.duration, range ? range.end : gif.duration);
  const len = Math.max(0.04, e - s), step = 1 / FPS;
  let cur = pics.next();
  const putCur = () => gctx.putImageData(new ImageData(cur.value.px, gif.width, gif.height), 0, 0);
  if (cur.done) throw new Error("GIF without frames");
  putCur();
  for (let k = 0; k * step < len; k++) {
    if (job.failed) return;
    const src = s + k * step;
    let moved = false;
    for (;;) {                              // advance to the picture that covers time src
      if (src < cur.value.t + cur.value.delay) break;
      const nx = pics.next(); if (nx.done) break;
      cur = nx; moved = true;
    }
    if (moved) putCur();
    encode(gc, Math.round(k * step * 1e6), Math.round(Math.min(step, len - k * step) * 1e6));
    while (job.venc.encodeQueueSize > 8 && !job.failed) await new Promise(r => setTimeout(r, 5));   // no "dequeue" event in older Safari
    if (k % 10 === 0) post({type: "progress", p: Math.min(1, k * step / len)});
  }
}

async function finish() {
  const j = job; if (!j || j.failed) return;
  if (!j.n) throw new Error("No video frames came out of the source.");
  if (j.audio) {                            // the sound, in 4096-sample pieces (planar float)
    const {sampleRate: sr, channels} = j.audio, nch = channels.length, total = channels[0].length;
    const aenc = new AudioEncoder({output: (chunk, meta) => j.muxer.addAudioChunk(chunk, meta), error: fail});
    aenc.configure({codec: j.acfg.codec, sampleRate: sr, numberOfChannels: nch, bitrate: j.acfg.bitrate});
    for (let i = 0; i < total; i += 4096) {
      const n = Math.min(4096, total - i), data = new Float32Array(n * nch);
      for (let c = 0; c < nch; c++) data.set(channels[c].subarray(i, i + n), c * n);
      const ad = new AudioData({format: "f32-planar", sampleRate: sr, numberOfFrames: n, numberOfChannels: nch,
                                timestamp: Math.round(i / sr * 1e6), data});
      aenc.encode(ad); ad.close();
    }
    await aenc.flush(); aenc.close();
  }
  await j.venc.flush(); j.venc.close();
  if (j.failed) return;
  j.muxer.finalize();
  const buffer = j.muxer.target.buffer, seconds = j.endTs / 1e6;
  post({type: "done", buffer, info: {W: j.L.W, H: j.L.H, frames: j.n, fps: +(j.n / Math.max(0.04, seconds)).toFixed(2),
        video: j.vcfg.codec, range: j.rgbFallback ? "full (RGB input)" : "limited", profile: PROFILE[j.vcfg.codec.slice(5, 7)] || "", bitrate: j.vcfg.bitrate, audioBitrate: j.acfg ? j.acfg.bitrate : 0,
        audio: j.acfg ? j.acfg.name : null, audioRate: j.acfg ? j.acfg.sampleRate : 0, audioChannels: j.acfg ? j.acfg.numberOfChannels : 0,
        audioWhy: j.audioWhy, seconds, bytes: buffer.byteLength}}, [buffer]);
}
})(self);
