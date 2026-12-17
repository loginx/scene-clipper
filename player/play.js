(function () {
  var v = document.getElementById("v");
  function fail() { document.getElementById("err").hidden = false; v.hidden = true; }
  var m = location.pathname.match(/^\/w\/([a-z0-9-]{1,40})\/?$/), legacy = "";
  if (!m) { try { legacy = decodeURIComponent(location.hash.replace(/^#(v=)?/, "")); } catch (e) {} }
  if (!m && (!legacy || /[\/\\]/.test(legacy) || legacy.charAt(0) === ".")) { fail(); return; }
  var info = m ? "/v/" + m[1] + ".json" : "/v/" + encodeURIComponent(legacy.replace(/\.[A-Za-z0-9]{2,4}$/, "") + ".transcript.json");
  function start(d) {
    var file = m ? (d && d.file) : legacy;
    if (!file || /[\/\\]/.test(file) || file.charAt(0) === ".") { fail(); return; }
    var src = "/v/" + encodeURIComponent(file);
    v.src = src;
    var dl = document.getElementById("dl"); dl.href = src; dl.setAttribute("download", file);
    var title = (d && d.title) || file.replace(/\.[A-Za-z0-9]{2,4}$/, "");
    document.getElementById("title").textContent = title; document.title = title;
    v.addEventListener("error", function () { document.getElementById("err").hidden = false; });
    setRate(stored());
    if (d) transcript(d);
  }

  var RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3];
  var buttons = document.querySelectorAll("[data-rate]");
  function stored() { try { return parseFloat(localStorage.getItem("rate")) || 1; } catch (e) { return 1; } }
  function setRate(r) {
    v.playbackRate = r;
    try { localStorage.setItem("rate", String(r)); } catch (e) {}
    for (var i = 0; i < buttons.length; i++) buttons[i].setAttribute("aria-pressed", String(parseFloat(buttons[i].dataset.rate) === r));
  }
  for (var i = 0; i < buttons.length; i++) buttons[i].addEventListener("click", function () { setRate(parseFloat(this.dataset.rate)); });
  v.addEventListener("loadedmetadata", function () { setRate(stored()); });
  v.addEventListener("ratechange", function () {   // the browser's own speed menu changes it too
    for (var i = 0; i < buttons.length; i++) buttons[i].setAttribute("aria-pressed", String(parseFloat(buttons[i].dataset.rate) === v.playbackRate));
  });

  function seek(d) { v.currentTime = Math.max(0, Math.min((v.duration || 0), v.currentTime + d)); }
  document.getElementById("back").addEventListener("click", function () { seek(-10); });
  document.getElementById("fwd").addEventListener("click", function () { seek(10); });
  function step(dir) {
    var cur = v.playbackRate, idx = 0;
    for (var i = 0; i < RATES.length; i++) if (Math.abs(RATES[i] - cur) < Math.abs(RATES[idx] - cur)) idx = i;
    setRate(RATES[Math.max(0, Math.min(RATES.length - 1, idx + dir))]);
  }
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.tagName === "INPUT") return;
    var k = e.key;
    if (k === " " || k === "k") { if (e.target.tagName === "BUTTON" && k === " ") return; v.paused ? v.play() : v.pause(); }
    else if (k === "j") seek(-10); else if (k === "l") seek(10);
    else if (k === "ArrowLeft") seek(-5); else if (k === "ArrowRight") seek(5);
    else if (k === "<" || k === ",") step(-1); else if (k === ">" || k === ".") step(1);
    else if (k === "f") { if (document.fullscreenElement) document.exitFullscreen(); else if (v.requestFullscreen) v.requestFullscreen(); }
    else if (/^[0-9]$/.test(k) && v.duration) v.currentTime = v.duration * parseInt(k, 10) / 10;
    else return;
    e.preventDefault();
  });
  // Everything from the file goes in with textContent: it is model output, never HTML.
  function clock(t) {
    t = Math.max(0, Math.floor(t)); var h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = t % 60;
    return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (s < 10 ? "0" : "") + s;
  }
  function jump(t) { v.currentTime = t; v.play(); }
  function el(tag, text) { var e = document.createElement(tag); if (text != null) e.textContent = text; return e; }
  function transcript(d) {
    var segs0 = d.segments || [];
    if (segs0.length && v.addTextTrack && window.VTTCue) {
      var tt = v.addTextTrack("captions", "Transcript", d.language || "en");
      segs0.forEach(function (s, i) {
        var next = i + 1 < segs0.length ? segs0[i + 1].t : s.t + 5;
        var end = next > s.t ? Math.min(next, s.t + 8) : s.t + 3;
        try { tt.addCue(new VTTCue(s.t, end, s.text)); } catch (e) {}
      });
      tt.mode = "hidden";   // off until the viewer turns on CC in the video controls
    }
    if (d.summary) {
      document.getElementById("sumtext").textContent = d.summary;
      var ul = document.getElementById("points");
      (d.key_points || []).forEach(function (p) { ul.appendChild(el("li", p)); });
      var ch = document.getElementById("chapters");
      (d.chapters || []).forEach(function (c) {
        var b = el("button", clock(c.t) + " " + c.title); b.addEventListener("click", function () { jump(c.t); }); ch.appendChild(b);
      });
      document.getElementById("sum").hidden = false;
    }
    var segs = d.segments || [];
    if (!segs.length) return;
    var ol = document.getElementById("lines"), items = [];
    segs.forEach(function (s) {
      var li = el("li"), a = el("a", clock(s.t)); a.href = "#"; li.dataset.text = s.text.toLowerCase();
      a.addEventListener("click", function (e) { e.preventDefault(); jump(s.t); });
      li.appendChild(a); li.appendChild(el("span", s.text)); ol.appendChild(li); items.push(li);
    });
    document.getElementById("txmeta").textContent = segs.length + " lines";
    document.getElementById("tx").hidden = false;
    var cur = -1;
    v.addEventListener("timeupdate", function () {
      var t = v.currentTime, lo = 0, hi = segs.length - 1, k = -1;
      while (lo <= hi) { var mid = (lo + hi) >> 1; if (segs[mid].t <= t) { k = mid; lo = mid + 1; } else hi = mid - 1; }
      if (k === cur) return;
      if (cur >= 0) items[cur].classList.remove("now");
      cur = k; if (k >= 0) items[k].classList.add("now");
    });
    document.getElementById("find").addEventListener("input", function () {
      var q = this.value.trim().toLowerCase();
      items.forEach(function (li) { li.hidden = q && li.dataset.text.indexOf(q) === -1; });
    });
  }
  fetch(info).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }).then(start);

  window.addEventListener("hashchange", function () { location.reload(); });   // another file in the same tab
})();
