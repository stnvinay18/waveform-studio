(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var root = document.documentElement;
  var panels = [$('p0'), $('p1'), $('p2')];
  var tabs = [].slice.call(document.querySelectorAll('.step'));
  var aud = $('aud');
  var S = { src: null, audio: null };   // source file id (video or audio) and current audio id
  var hist = [], bars = [], dur = 0;

  /* ---------- helpers ---------- */
  function show(i) {
    panels.forEach(function (p, k) { p.classList.toggle('hidden', k !== i); });
    tabs.forEach(function (t, k) { t.setAttribute('aria-selected', k === i ? 'true' : 'false'); });
  }
  function done(i) { tabs[i].classList.add('done'); }
  function err(el, msg) { el.textContent = msg || ''; el.classList.toggle('hidden', !msg); }
  function busy(btn, label) {
    if (label) { btn.dataset.l = btn.textContent; btn.textContent = label; btn.disabled = true; }
    else { btn.textContent = btn.dataset.l || btn.textContent; btn.disabled = false; }
  }
  function fmt(s) { s = s || 0; var m = Math.floor(s / 60), r = Math.floor(s % 60); return m + ':' + (r < 10 ? '0' : '') + r; }
  async function api(path, body) {
    var r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    var d = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong. Try again.');
    return d;
  }
  // Slowly fills a progress bar while a request runs. Call the returned function to finish it.
  function crawl(wrap, fill, label, text) {
    wrap.classList.remove('hidden'); fill.style.width = '0'; label.classList.remove('hidden', 'err');
    label.textContent = text;
    var p = 0, t = setInterval(function () { p += (90 - p) * 0.04; fill.style.width = p + '%'; }, 300);
    return function (ok, msg) {
      clearInterval(t); fill.style.width = ok ? '100%' : '0';
      label.textContent = msg; label.classList.toggle('err', !ok);
    };
  }
  function saveLink(id, text) {
    var a = document.createElement('a');
    a.className = 'btn alt'; a.textContent = text; a.href = '/api/files/' + id + '?download=1';
    a.style.textDecoration = 'none';
    return a;
  }

  /* ---------- theme + hero bars ---------- */
  $('theme').addEventListener('click', function () {
    var d = root.getAttribute('data-theme') === 'dark' ||
      (!root.getAttribute('data-theme') && matchMedia('(prefers-color-scheme:dark)').matches);
    root.setAttribute('data-theme', d ? 'light' : 'dark');
  });
  for (var i = 0; i < 40; i++) {
    var hb = document.createElement('b');
    hb.style.height = (20 + Math.abs(Math.sin(i * 0.45) * 55 + Math.sin(i * 1.3) * 20)) + '%';
    $('hs').appendChild(hb);
  }
  tabs.forEach(function (t, k) { t.addEventListener('click', function () { show(k); }); });

  /* ---------- step 1: download or upload ---------- */
  $('paste').addEventListener('click', function () {
    if (navigator.clipboard && navigator.clipboard.readText) {
      navigator.clipboard.readText().then(function (t) { $('url').value = t; }).catch(function () {});
    }
  });
  async function fetchInfo() {
    var v = $('url').value.trim();
    err($('e0'), ''); $('pv').classList.add('hidden');
    if (!/^https?:\/\/\S+\.\S+/.test(v)) { err($('e0'), 'That doesn’t look like a link. Paste the full address, starting with https://'); return; }
    busy($('fetch'), 'Fetching…');
    try {
      var d = await api('/api/info', { url: v });
      $('pt').textContent = d.title;
      $('pm').textContent = d.platform + (d.duration ? ' · ' + fmt(d.duration) : '');
      var th = $('th');
      if (d.thumbnail && /^https:\/\//.test(d.thumbnail)) { th.style.backgroundImage = 'url(' + JSON.stringify(d.thumbnail) + ')'; th.textContent = ''; }
      else { th.style.backgroundImage = ''; th.textContent = '▶'; }
      $('next0').classList.add('hidden'); $('bar').classList.add('hidden'); $('bt').classList.add('hidden');
      $('pv').classList.remove('hidden');
    } catch (e) { err($('e0'), e.message); }
    busy($('fetch'));
  }
  $('fetch').addEventListener('click', fetchInfo);
  $('url').addEventListener('keydown', function (e) { if (e.key === 'Enter') fetchInfo(); });

  $('dl').addEventListener('click', async function () {
    var stop = crawl($('bar'), $('bf'), $('bt'), 'Downloading… this can take a minute');
    busy($('dl'), 'Downloading…');
    try {
      var d = await api('/api/download', { url: $('url').value.trim(), quality: parseInt($('q').value, 10) });
      S.src = d.id; S.audio = d.kind === 'audio' ? d.id : null;
      stop(true, 'Downloaded. Save it or extract the audio.');
      var row = $('next0');
      [].slice.call(row.querySelectorAll('a')).forEach(function (a) { a.remove(); });
      row.appendChild(saveLink(d.id, 'Save video'));
      row.classList.remove('hidden'); done(0);
    } catch (e) { stop(false, e.message); }
    busy($('dl'));
  });
  $('to1').addEventListener('click', function () { show(1); });

  $('file').addEventListener('change', async function () {
    var f = this.files[0]; if (!f) return;
    err($('e0'), '');
    var fd = new FormData(); fd.append('file', f);
    try {
      var r = await fetch('/api/upload', { method: 'POST', body: fd });
      var d = await r.json().catch(function () { return {}; });
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Upload failed. Try again.');
      S.src = d.id; S.audio = d.kind === 'audio' ? d.id : null; done(0);
      $('h1').textContent = 'Using “' + d.name + '”.';
      $('next1').classList.add('hidden');
      if (S.audio) { show(2); loadAudio(S.audio); } else { show(1); }
    } catch (e) { err($('e0'), e.message); }
    this.value = '';
  });

  /* ---------- step 2: convert ---------- */
  $('cv').addEventListener('click', async function () {
    if (!S.src) { $('h1').textContent = 'Download or upload a file first.'; return; }
    var stop = crawl($('bar1'), $('bf1'), $('h1'), 'Converting to ' + $('fmt').value + '…');
    busy($('cv'), 'Converting…');
    try {
      var d = await api('/api/convert', { id: S.src, format: $('fmt').value.toLowerCase(), bitrate: parseInt($('br').value, 10) });
      S.audio = d.id; stop(true, 'Done. Your ' + $('fmt').value + ' file is ready.');
      $('next1').classList.remove('hidden'); done(1);
    } catch (e) { stop(false, e.message); }
    busy($('cv'));
  });
  $('to2').addEventListener('click', function () { show(2); loadAudio(S.audio); });
  $('save1').addEventListener('click', function () { if (S.audio) location.href = '/api/files/' + S.audio + '?download=1'; });

  /* ---------- step 3: studio ---------- */
  function stamp() {
    var pos = dur ? Math.round(aud.currentTime / dur * bars.length) : 0;
    var s = $('wave').children;
    for (var i = 0; i < s.length; i++) s[i].className = i < pos ? 'on' : '';
    $('time').textContent = fmt(aud.currentTime) + ' / ' + fmt(dur);
  }
  function draw() {
    var w = $('wave'); w.innerHTML = '';
    bars.forEach(function (h) { var s = document.createElement('span'); s.style.height = h + '%'; w.appendChild(s); });
    stamp();
  }
  async function loadAudio(id) {
    if (!id) return;
    aud.pause(); $('play').textContent = '▶'; aud.src = '/api/files/' + id;
    try {
      var buf = await (await fetch('/api/files/' + id)).arrayBuffer();
      var ctx = new (window.AudioContext || window.webkitAudioContext)();
      var a = await ctx.decodeAudioData(buf); ctx.close();
      var ch = a.getChannelData(0), n = 56, size = Math.max(1, Math.floor(ch.length / n)), peaks = [];
      for (var i = 0; i < n; i++) {
        var m = 0;
        for (var j = i * size; j < (i + 1) * size && j < ch.length; j += 32) m = Math.max(m, Math.abs(ch[j]));
        peaks.push(m);
      }
      var mx = Math.max.apply(null, peaks.concat([0.01]));
      bars = peaks.map(function (v) { return 12 + 68 * v / mx; });
      dur = a.duration; draw();
    } catch (e) { err($('e2'), 'Couldn’t draw the waveform, but you can still play and edit the audio.'); }
  }
  $('play').addEventListener('click', function () { if (aud.paused) aud.play(); else aud.pause(); });
  aud.addEventListener('play', function () { $('play').textContent = '❚❚'; });
  aud.addEventListener('pause', function () { $('play').textContent = '▶'; });
  aud.addEventListener('ended', function () { $('play').textContent = '▶'; });
  aud.addEventListener('timeupdate', stamp);
  $('wave').addEventListener('click', function (e) {
    if (!dur) return;
    var r = this.getBoundingClientRect();
    aud.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * dur; stamp();
  });

  function renderLog() {
    var l = $('log'); l.innerHTML = '';
    hist.forEach(function (h, i) {
      var li = document.createElement('li'); li.className = 'bubble';
      li.innerHTML = '<div><b></b><span></span></div><em class="ver" style="font-style:normal"></em>';
      li.querySelector('b').textContent = h.title;
      li.querySelector('span').textContent = h.desc;
      li.querySelector('em').textContent = 'Version ' + (i + 2);
      l.appendChild(li);
    });
    $('empty').classList.toggle('hidden', hist.length > 0);
    $('undo').disabled = !hist.length;
  }
  async function apply(text) {
    err($('e2'), '');
    if (!S.audio) { err($('e2'), 'Convert a file to audio first.'); return; }
    if (!text.trim()) { err($('e2'), 'Write what you want changed, or pick a suggestion above.'); return; }
    busy($('apply'), 'Editing…');
    try {
      var d = await api('/api/edit', { id: S.audio, prompt: text });
      hist.push({ prev: S.audio, title: d.title, desc: d.description });
      S.audio = d.id; $('prompt').value = ''; renderLog(); done(2);
      await loadAudio(S.audio);
    } catch (e) { err($('e2'), e.message); }
    busy($('apply'));
  }
  $('apply').addEventListener('click', function () { apply($('prompt').value); });
  $('prompt').addEventListener('keydown', function (e) { if (e.key === 'Enter') apply($('prompt').value); });
  [].forEach.call($('chips').children, function (c) { c.addEventListener('click', function () { apply(c.textContent); }); });
  $('undo').addEventListener('click', function () {
    var h = hist.pop(); if (!h) return;
    S.audio = h.prev; renderLog(); loadAudio(S.audio);
  });
  $('export').addEventListener('click', function () { if (S.audio) location.href = '/api/files/' + S.audio + '?download=1'; });

  renderLog();
})();
