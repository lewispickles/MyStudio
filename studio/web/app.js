// My Music Studio — front end
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = async (path, opts = {}) => {
  const res = await fetch(path, {
    headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {},
    ...opts,
    body: opts.body && !(opts.body instanceof FormData) ? JSON.stringify(opts.body) : opts.body,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) throw new Error((data && data.detail) || "Something went wrong. Please try again.");
  return data;
};

const state = {
  presets: null, genre: null, voice: "female", mood: null, length: "normal",
  ready: false, job: null, songs: [], favOnly: false, remix: null, current: null,
};

const IDEAS = [
  "dancing barefoot in the kitchen at 2am", "a summer night drive with someone I miss",
  "the first day of a holiday by the sea", "finally letting go of someone who hurt me",
  "a city waking up after rain", "best friends on a road trip with no plan",
  "falling in love in a crowded club", "chasing the sunrise after a festival",
  "coming home after a long time away", "feeling unstoppable on a Friday night",
  "a quiet Sunday morning with coffee and sunshine", "writing a letter to my younger self",
];

// ------------------------------------------------------------------ setup
async function init() {
  loadLearning();
  state.presets = await api("/api/presets");
  renderGenres("All");
  renderChips("#voiceChips", state.presets.voices, "voice", v => `${v.icon} ${v.name}`);
  renderChips("#moodChips", state.presets.moods, "mood", m => `${m.icon} ${m.name}`, true);
  renderChips("#lengthChips", state.presets.lengths, "length", l => `${l.name} <small>${l.hint}</small>`);
  state.bass = localStorage.getItem("bass") || "more";
  renderChips("#bassChips", state.presets.bass, "bass", b => `${b.icon} ${b.name}`);
  $$("#bassChips .chip").forEach((c, i) => c.title = state.presets.bass[i].hint);
  $("#bassChips").addEventListener("click", () => localStorage.setItem("bass", state.bass || "normal"));
  renderPhrases();
  state.takes = localStorage.getItem("takes") || "2";
  renderChips("#takesChips", TAKES, "takes", t => `${t.name} <small>${t.hint}</small>`);
  $("#takesChips").addEventListener("click", () => localStorage.setItem("takes", state.takes || "2"));
  state.quality = localStorage.getItem("quality") || "fast";
  renderChips("#qualityChips", QUALITY, "quality", q => `${q.name} <small>${q.hint}</small>`);
  $("#qualityChips").addEventListener("click", onQualityPick);
  refreshQuality();
  bindEvents();
  setupNetwork();
  pollStatus();
  loadSongs();
  // Tell the studio this page is open, and when it closes (it shuts down once no page is left open).
  const client = Math.random().toString(36).slice(2, 12);
  const ping = () => api(`/api/ping?client=${client}`, { method: "POST" }).catch(() => {});
  setInterval(ping, 20000);
  ping();
  addEventListener("pagehide", () => navigator.sendBeacon(`/api/bye?client=${client}`));
  addEventListener("pageshow", e => { if (e.persisted) ping(); });  // came back via Back/Forward
}

const QUALITY = [
  { id: "fast", name: "Fast", hint: "about a minute a song" },
  { id: "better", name: "Better", hint: "full model, richer detail" },
  { id: "best", name: "Best", hint: "biggest full model" },
];

async function refreshQuality() {
  try { state.qinfo = await api("/api/quality"); } catch { return; }
  const opts = state.qinfo.options || {}, note = $("#qualityNote");
  const busy = Object.entries(opts).find(([, o]) => o.state === "working");
  const q = state.quality, o = opts[q];
  $$("#qualityChips .chip").forEach(c => {
    const oo = opts[c.dataset.id];
    c.title = !oo ? "" : oo.available ? "" : `Needs a one-time ${oo.size_gb} GB download`;
  });
  if (busy) {
    note.textContent = `Downloading the ${busy[0] === "best" ? "Best" : "Better"} model… ${Math.round(busy[1].progress * 100)}% (you can keep making songs meanwhile)`;
    setTimeout(refreshQuality, 3000);
  } else if (o && o.state === "error") {
    note.textContent = "The download didn't finish. Pick it again to carry on from where it stopped.";
  } else if (q === "better") {
    note.textContent = o?.available
      ? "Better uses ACE-Step's full model: 50 steps instead of 8, for richer detail. It can take a little longer than Fast."
      : `Better uses ACE-Step's full model (50 steps instead of 8). It needs a one-time ${o?.size_gb || 5} GB download.`;
  } else if (q === "best") {
    note.textContent = (o?.slow ? "⚠ On this graphics card Best is very slow (10+ minutes a song) - Better is recommended. " : "")
      + (o?.available ? "Best uses the biggest full model for the most detail."
                      : `Best uses the biggest full model. It needs a one-time ${o?.size_gb || 19} GB download.`);
  } else {
    note.textContent = "Fast makes a song in about a minute. Better and Best use ACE-Step's full models for richer detail, and take longer.";
  }
  if (o && !o.available && !busy) {  // can't use it yet - fall back to Fast until it's downloaded
    state.quality = "fast";
    localStorage.setItem("quality", "fast");
    $$("#qualityChips .chip").forEach(c => c.classList.toggle("selected", c.dataset.id === "fast"));
  }
}

async function onQualityPick() {
  const q = state.quality, o = (state.qinfo?.options || {})[q];
  localStorage.setItem("quality", q);
  if (!o || o.available) { refreshQuality(); return; }
  const name = q === "best" ? "Best" : "Better";
  const warn = o.slow ? "\n\nNote: on this graphics card Best is very slow (10+ minutes a song). Better is recommended." : "";
  if (o.state !== "working" && confirm(`${name} quality needs a one-time download of about ${o.size_gb} GB. Download it now?${warn}`)) {
    try { await api("/api/quality/download", { method: "POST", body: { quality: q } }); } catch (e) { toast(e.message); }
  }
  refreshQuality();
}

const TAKES = [
  { id: "1", name: "1 take", hint: "fastest" },
  { id: "2", name: "Best of 2", hint: "clearer vocals" },
  { id: "3", name: "Best of 3", hint: "clearest, slowest" },
];

function renderGenres(group) {
  const groups = ["All", ...new Set(state.presets.genres.map(g => g.group))];
  $("#genreFilters").innerHTML = groups.map(g =>
    `<button class="${g === group ? "active" : ""}" data-group="${g}">${g}</button>`).join("");
  const list = state.presets.genres.filter(g => group === "All" || g.group === group);
  $("#genreGrid").innerHTML = list.map(g => `
    <button class="genre ${state.genre === g.id ? "selected" : ""}" data-id="${g.id}"
      style="--g:linear-gradient(135deg, ${g.colors[0]}, ${g.colors[1]})" title="${g.blurb}">
      <span class="gi">${g.icon}</span><b>${g.name}</b><small>${g.blurb}</small>
    </button>`).join("");
}

function renderChips(sel, items, key, label, optional = false) {
  $(sel).innerHTML = items.map(i =>
    `<button class="chip ${state[key] === i.id ? "selected" : ""}" data-id="${i.id}">${label(i)}</button>`).join("");
  $(sel).onclick = e => {
    const b = e.target.closest(".chip"); if (!b) return;
    state[key] = optional && state[key] === b.dataset.id ? null : b.dataset.id;
    $$(".chip", $(sel)).forEach(c => c.classList.toggle("selected", c.dataset.id === state[key]));
    updateMakeButton();
  };
}

// Sections change every N beats. Follows the chosen style until the user picks one themselves.
function renderPhrases() {
  const g = state.presets.genres.find(x => x.id === state.genre);
  if (!state.phraseManual) state.phrase = g ? g.phrase : 32;
  $("#phraseChips").innerHTML = state.presets.phrases.map(p =>
    `<button class="chip ${state.phrase === p.beats ? "selected" : ""}" data-beats="${p.beats}" title="${p.hint}">
      ${p.name}${g && g.phrase === p.beats ? " ★" : ""} <small>${p.hint}</small></button>`).join("");
  $("#phraseHint").textContent = g ? `(★ = usual for ${g.name})` : "(set by the style)";
  $("#phraseChips").onclick = e => {
    const b = e.target.closest(".chip"); if (!b) return;
    state.phrase = +b.dataset.beats;
    state.phraseManual = !(g && g.phrase === state.phrase);
    renderPhrases();
  };
}

function bindEvents() {
  $$(".tab").forEach(t => t.onclick = () => showView(t.dataset.view));
  $("#language").addEventListener("change", updateMakeButton);
  $("#genreFilters").onclick = e => { const b = e.target.closest("button"); if (b) renderGenres(b.dataset.group); };
  $("#genreGrid").onclick = e => {
    const b = e.target.closest(".genre"); if (!b) return;
    state.genre = b.dataset.id;
    $$(".genre").forEach(g => g.classList.toggle("selected", g.dataset.id === state.genre));
    renderPhrases();
    updateMakeButton();
  };
  $("#idea").oninput = () => { $("#ideaCount").textContent = `${$("#idea").value.length} / 400`; updateMakeButton(); };
  $("#surprise").onclick = () => {
    $("#idea").value = IDEAS[Math.floor(Math.random() * IDEAS.length)];
    if (!state.genre) {
      const gs = state.presets.genres; state.genre = gs[Math.floor(Math.random() * gs.length)].id;
      renderGenres("All");
      renderPhrases();
    }
    $("#idea").dispatchEvent(new Event("input"));
  };
  $("#bpm").oninput = () => {
    const v = +$("#bpm").value;
    $("#bpmLabel").textContent = v < 61 ? "Auto" : `${v}`;
  };
  $("#bpm").value = 60; $("#bpm").dispatchEvent(new Event("input"));
  $("#ownLyrics").onchange = updateMakeButton;
  $("#makeBtn").onclick = onMake;
  $("#goBtn").onclick = () => startJob(true);
  $("#rewriteBtn").onclick = () => writeLyrics();
  $("#errorBack").onclick = () => showSide("empty");
  $("#remixFile").onchange = onRemixFile;
  $("#refFile").onchange = onRefFile;
  $("#refClear").onclick = () => { state.ref = null; $("#refName").textContent = "None chosen";
    $("#refClear").classList.add("hidden"); $("#refFile").value = ""; };
  $("#remixClear").onclick = () => { state.remix = null; $("#remixName").textContent = "None chosen";
    $("#remixClear").classList.add("hidden"); $("#remixStrengthRow").classList.add("hidden"); $("#remixFile").value = ""; };
  $("#libSearch").oninput = renderLibrary;
  $("#favFilter").onclick = () => { state.favOnly = !state.favOnly; $("#favFilter").classList.toggle("fav", true);
    $("#favFilter").classList.toggle("on", state.favOnly); $("#favFilter").textContent = state.favOnly ? "♥ Favourites" : "♡ Favourites"; renderLibrary(); };
  $("#openFolder").onclick = () => api("/api/open-folder", { method: "POST" });
  // player
  const audio = $("#audio");
  $("#plPlay").onclick = () => audio.paused ? audio.play() : audio.pause();
  audio.onplay = audio.onpause = () => { const p = audio.paused ? "▶" : "❚❚"; $("#plPlay").textContent = p;
    $$("[data-play]").forEach(b => b.textContent = (!audio.paused && b.dataset.play === state.current?.id && !state.take) ? "❚❚" : "▶"); updateTakeButtons(); };
  audio.ontimeupdate = drawAllWaves;
  $("#plWave").onclick = e => seekFrom(e, $("#plWave"));
  window.addEventListener("resize", drawAllWaves);
  document.addEventListener("keydown", e => {
    if (e.code === "Space" && !["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName) && state.current) {
      e.preventDefault(); audio.paused ? audio.play() : audio.pause();
    }
  });
}

function showView(v) {
  $$(".tab").forEach(t => t.classList.toggle("active", t.dataset.view === v));
  $$(".view").forEach(s => s.classList.toggle("active", s.id === `view-${v}`));
  if (v === "library") renderLibrary();
  requestAnimationFrame(drawAllWaves);
}

function updateMakeButton() {
  const idea = $("#idea").value.trim();
  const ok = state.ready && state.genre && (idea || $("#ownLyrics").checked || state.remix);
  $("#makeBtn").disabled = !ok || !!state.busy;
  let hint = "";
  if (!state.ready) hint = "The studio is warming up — this takes about a minute.";
  else if (!idea && !$("#ownLyrics").checked && !state.remix) hint = "Type what your song is about.";
  else if (!state.genre) hint = "Now pick a style.";
  else hint = state.voice === "none" ? "Ready! This will be an instrumental." : "Ready when you are!";
  $("#makeHint").textContent = hint;
  $("#takesBlock").hidden = state.voice === "none" || $("#language").value !== "en" || !!state.remix;
}

// ------------------------------------------------------------------ status
async function pollStatus() {
  try {
    const s = await api("/api/status");
    state.ready = s.ready;
    if (s.mode) {
      const b = $("#modeBadge");
      b.textContent = s.mode === "nvidia" ? "NVIDIA Mode" : "AMD Mode";
      b.className = `mode-badge ${s.mode}`;
      b.title = `Running on your ${s.gpu || (s.mode === "nvidia" ? "NVIDIA" : "AMD")} graphics card · version ${s.version || ""}`;
    }
    if (s.update && !state.updateShown) checkUpdate();
    const el = $("#status");
    el.classList.toggle("ready", s.ready);
    el.classList.toggle("error", s.state === "error");
    $("#statusText").textContent = s.ready ? "Ready to make music" : s.message;
    updateMakeButton();
    if (s.state === "error") { showError(s.message); return; }
    if (!s.ready) setTimeout(pollStatus, 1500); else setTimeout(pollStatus, 15000);
  } catch {
    $("#statusText").textContent = "Studio closed — double-click the shortcut to start it again";
    $("#status").classList.add("error");
    setTimeout(pollStatus, 4000);
  }
}

// ------------------------------------------------------------------ updates
async function checkUpdate() {
  const u = await api("/api/update").catch(() => null);
  if (!u || !u.available) return;
  state.updateShown = true;
  if (localStorage.getItem("hideUpdate") === u.latest) return;
  $("#updateVer").textContent = `(${u.current} → ${u.latest})`;
  $("#updateNow").classList.toggle("hidden", !u.can_install);
  $("#updateOnPc").classList.toggle("hidden", u.can_install);
  $("#updateBar").classList.remove("hidden");
  $("#updateNotes").onclick = () => {
    $("#notesVer").textContent = `· version ${u.latest}`;
    $("#notesBody").textContent = u.notes || "Improvements and fixes.";
    $("#notesModal").classList.remove("hidden");
  };
  $("#notesClose").onclick = () => $("#notesModal").classList.add("hidden");
  $("#updateHide").onclick = () => { localStorage.setItem("hideUpdate", u.latest); $("#updateBar").classList.add("hidden"); };
  $("#updateNow").onclick = async () => {
    if (!confirm(`Update to version ${u.latest}?\n\nThe studio closes, updates itself (your songs, models and settings are kept) and opens again by itself in a minute or two.`)) return;
    const b = $("#updateNow"); b.disabled = true; b.querySelector(".cta-label").textContent = "Downloading…";
    try {
      await api("/api/update/install", { method: "POST" });
      b.querySelector(".cta-label").textContent = "Updating…";
      toast("Updating — the studio will reopen by itself when it's done.");
    } catch (e) { toast(e.message); b.disabled = false; b.querySelector(".cta-label").textContent = "Update now"; }
  };
}

// ------------------------------------------------------------------ side panel
function showSide(which) {
  ["sideEmpty", "review", "progress", "result", "errorBox"].forEach(id =>
    $("#" + id).classList.toggle("hidden", !(
      (which === "empty" && id === "sideEmpty") || (which === "review" && id === "review") ||
      (which === "progress" && id === "progress") || (which === "result" && id === "result") ||
      (which === "error" && id === "errorBox"))));
  // On narrow windows the song panel sits below the form — bring it into view.
  if (which !== "empty" && window.innerWidth <= 1050) {
    $(".side-panel").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}
function showError(msg) { $("#errorText").textContent = msg; showSide("error"); setBusy(false); }
function setBusy(b, label) {
  state.busy = b;
  $("#makeBtn").classList.toggle("busy", b);
  $(".cta-label").textContent = b ? (label || "Working…") : "✨ Make my song";
  updateMakeButton();
}

function formValues() {
  const bpm = +$("#bpm").value;
  return {
    idea: $("#idea").value.trim(), genre: state.genre, voice: state.voice, mood: state.mood,
    length: state.length, language: $("#language").value, creativity: +$("#creativity").value,
    bass: state.bass || "normal", phrase: state.phrase || null, takes: +(state.takes || 2),
    bpm: bpm > 60 ? bpm : null,
    remix_file: state.remix?.file || null, remix_strength: +$("#remixStrength").value,
    quality: state.quality || "fast", reference_file: state.ref?.file || null,
  };
}

async function onMake() {
  if ($("#ownLyrics").checked) {
    $("#rvTitle").value = $("#idea").value.trim() || "My Song";
    $("#rvLyrics").value = "[Verse 1]\n\n\n[Chorus]\n\n\n[Verse 2]\n\n\n[Chorus]\n";
    $("#rvStyle").value = "";
    showSide("review");
    $("#rvLyrics").focus();
    return;
  }
  if ($("#justMake").checked || state.voice === "none") return startJob(false);
  await writeLyrics();
}

async function writeLyrics() {
  const f = formValues();
  if (!f.idea) { $("#idea").focus(); return; }
  setBusy(true, "Writing your lyrics");
  $("#rewriteBtn").disabled = true;
  showSide("progress");
  $("#pgStage").textContent = "Writing your lyrics…";
  $("#pgFill").style.width = "30%";
  $("#pgEta").textContent = "This usually takes about 10 seconds.";
  try {
    const r = await api("/api/write", { method: "POST", body: f });
    $("#rvTitle").value = r.title;
    $("#rvLyrics").value = r.lyrics;
    $("#rvStyle").value = r.style;
    showSide("review");
  } catch (e) { showError(e.message); }
  finally { setBusy(false); $("#rewriteBtn").disabled = false; }
}

async function startJob(fromReview, extra = {}) {
  const body = { ...formValues(), ...extra };
  if (fromReview) {
    body.title = $("#rvTitle").value.trim() || null;
    body.lyrics = $("#rvLyrics").value;
    body.style = $("#rvStyle").value.trim() || null;
    if (body.style === null) delete body.style;
  }
  setBusy(true, "Making your song");
  showSide("progress");
  $("#pgStage").textContent = "Getting ready…"; $("#pgFill").style.width = "2%"; $("#pgEta").textContent = "";
  try {
    const { job } = await api("/api/make", { method: "POST", body });
    state.job = job;
    trackJob(job);
  } catch (e) { showError(e.message); }
}

async function trackJob(id) {
  let j;
  try { j = await api(`/api/job/${id}`); } catch (e) { return showError(e.message); }
  if (j.state === "error") return showError(j.error);
  if (j.state === "done") {
    if (j.note) toast(j.note);
    setBusy(false);
    $("#pgFill").style.width = "100%";
    state.songs.unshift(j.song);
    updateSongCount();
    showResult(j.song, true);
    toast(`🎉 "${j.song.title}" is ready!`);
    return;
  }
  $("#pgStage").textContent = j.stage;
  $("#pgFill").style.width = `${Math.round(j.progress * 100)}%`;
  if (j.state === "working" && j.eta) {
    const left = Math.max(1, Math.round(j.eta - (j.elapsed || 0)));
    $("#pgEta").textContent = left > 3 ? `About ${fmtLeft(left)} left` : "Almost there…";
  } else if (j.state === "waiting") $("#pgEta").textContent = "Your song is next in line.";
  setTimeout(() => trackJob(id), 700);
}
const fmtLeft = s => s < 60 ? `${s} seconds` : `${Math.round(s / 60)} minute${s >= 90 ? "s" : ""}`;

// ------------------------------------------------------------------ result
function songCard(song) {
  const g = song.colors || ["#7b5cff", "#ff4fa3"];
  return `
  <div class="song-card">
    <div class="song-art" style="--g:linear-gradient(135deg, ${g[0]}, ${g[1]})">
      <span class="icon">${song.icon || "🎵"}</span>
      <div><h3>${esc(song.title)}</h3><p>${esc(song.genre)} · ${esc(song.voice)}${song.mood ? " · " + esc(song.mood) : ""} · ${fmtTime(song.seconds)}${clarityNote(song)}</p></div>
    </div>
    <div class="song-body">
      <div class="wave-wrap">
        <button class="big-play" data-play="${esc(song.id)}">▶</button>
        <canvas data-wave="${esc(song.id)}" height="64"></canvas>
      </div>
      <div class="song-actions">
        <a class="ghost small" href="/api/songs/${enc(song.id)}/file/mp3?download=1&v=${enc(song.updated || "")}" title="Smaller file, great for your phone">⬇ MP3</a>
        <a class="ghost small" href="/api/songs/${enc(song.id)}/file/wav?download=1&v=${enc(song.updated || "")}" title="Full quality file">⬇ WAV</a>
        <button class="ghost small" data-again="${esc(song.id)}" title="Same lyrics and style, a fresh performance">🔁 Another version</button>
        ${boostButtons(song)}
        <button class="ghost small fav ${song.favourite ? "on" : ""}" data-fav="${esc(song.id)}">${song.favourite ? "♥" : "♡"} Favourite</button>
        <button class="ghost small" data-new>✏️ New song</button>
      </div>
      ${takesPanel(song)}
      ${song.lyrics ? `<div class="song-lyrics">${esc(song.lyrics)}</div>` : ""}
    </div>
  </div>`;
}

function boostButtons(song) {
  const tools = `<button class="ghost small hot" data-master="${esc(song.id)}" title="Shape the final sound yourself, with a live preview">🎛️ Master it${song.master_mode === "custom" ? " ✓" : ""}</button>
    <button class="ghost small" data-stems="${esc(song.id)}" title="Separate WAVs for vocals, drums, bass and music">🎚️ Stems</button>`;
  const remaster = song.mastered ? "" :
    `<button class="ghost small" data-boost="normal" data-song="${esc(song.id)}" title="Makes a polished, louder copy of this older song — the original is kept">✨ Remaster</button>`;
  if (song.bass === "heavy") return tools + remaster;
  return `${tools}${remaster}<button class="ghost small" data-boost="more" data-song="${esc(song.id)}" title="Makes a copy of this song with a fuller low end — the original is kept">🔊 More bass</button>
          <button class="ghost small" data-boost="heavy" data-song="${esc(song.id)}" title="Makes a copy with big, booming bass — the original is kept">💥 Heavy bass</button>`;
}

async function boostSong(btn) {
  const original = btn.textContent;
  btn.disabled = true; btn.textContent = "Boosting…";
  try {
    const s = await api(`/api/songs/${enc(btn.dataset.song)}/bass`, { method: "POST", body: { level: btn.dataset.boost } });
    state.songs.unshift(s);
    updateSongCount();
    if (btn.closest("#result")) showResult(s, true); else { renderLibrary(); playSong(s); }
    toast(`${btn.dataset.boost === "normal" ? "✨" : "🔊"} "${s.title}" saved`);
  } catch (e) { toast(e.message); }
  finally { btn.disabled = false; btn.textContent = original; }
}

function showResult(song, autoplay) {
  $("#result").innerHTML = songCard(song);
  showSide("result");
  bindSongButtons($("#result"));
  requestAnimationFrame(drawAllWaves);
  if (autoplay) playSong(song);
}

function bindSongButtons(root) {
  root.onclick = async e => {
    const t = e.target.closest("button, canvas"); if (!t) return;
    const find = id => state.songs.find(s => s.id === id);
    if (t.dataset.play) { const s = find(t.dataset.play); if (state.current?.id === s.id && !state.take) { const a = $("#audio"); a.paused ? a.play() : a.pause(); } else playSong(s); }
    else if (t.dataset.wave) { const s = find(t.dataset.wave); if (state.current?.id !== s.id || state.take) playSong(s); else seekFrom(e, t); }
    else if (t.dataset.fav) {
      const s = await api(`/api/songs/${enc(t.dataset.fav)}/favourite`, { method: "POST" });
      Object.assign(find(s.id), s);
      $$(`[data-fav="${CSS.escape(s.id)}"]`).forEach(b => { b.classList.toggle("on", s.favourite); b.innerHTML = `${s.favourite ? "♥" : "♡"}${b.closest(".lib-actions") ? "" : " Favourite"}`; });
      if (state.favOnly) renderLibrary();
    }
    else if (t.dataset.take) { const s = find(t.dataset.song); if (isPlayingTake(s, +t.dataset.take)) { const a = $("#audio"); a.paused ? a.play() : a.pause(); } else playSong(s, +t.dataset.take); }
    else if (t.dataset.rate) rateTake(find(t.dataset.song), +t.dataset.n, +t.dataset.rate);
    else if (t.dataset.use) useTake(find(t.dataset.song), +t.dataset.use, t);
    else if (t.dataset.again) anotherVersion(find(t.dataset.again));
    else if (t.dataset.boost) boostSong(t);
    else if (t.dataset.master) openMaster(t.dataset.master);
    else if (t.dataset.stems) openStems(t.dataset.stems);
    else if (t.dataset.del) deleteSong(find(t.dataset.del));
    else if (t.dataset.open) toggleDetail(t.dataset.open);
    else if ("new" in t.dataset) { showSide("empty"); $("#idea").focus(); }
  };
}

function anotherVersion(song) {
  showView("create");
  const r = song.request || {};
  startJob(false, {
    idea: song.idea, genre: song.genre_id, voice: song.voice_id, mood: song.mood_id || null,
    length: song.length_id || "normal", lyrics: song.lyrics, style: song.style, title: song.title,
    language: r.language || "en", creativity: r.creativity ?? 0.5, bpm: r.bpm ?? null, seed: -1, remix_file: null,
    bass: song.bass || r.bass || "normal", phrase: r.phrase ?? null,
    quality: r.quality || "fast", reference_file: r.reference_file || null, takes: r.takes || 1,
  });
}

async function deleteSong(song) {
  if (!confirm(`Remove "${song.title}" from My Songs?`)) return;
  await api(`/api/songs/${enc(song.id)}`, { method: "DELETE" });
  state.songs = state.songs.filter(s => s.id !== song.id);
  if (state.current?.id === song.id) { $("#audio").pause(); $("#player").classList.add("hidden"); state.current = null; }
  updateSongCount(); renderLibrary(); toast("Song removed");
}

// ------------------------------------------------------------------ library
async function loadSongs() {
  try { state.songs = await api("/api/songs"); } catch { state.songs = []; }
  updateSongCount();
  renderLibrary();
}
function updateSongCount() { $("#songCount").textContent = state.songs.length || ""; }

function renderLibrary() {
  const q = $("#libSearch").value.toLowerCase();
  const list = state.songs.filter(s => (!state.favOnly || s.favourite) &&
    (!q || [s.title, s.genre, s.idea, s.lyrics, s.mood].join(" ").toLowerCase().includes(q)));
  $("#libEmpty").classList.toggle("hidden", state.songs.length > 0);
  $("#libList").innerHTML = list.map(s => {
    const g = s.colors || ["#7b5cff", "#ff4fa3"];
    return `
    <div class="lib-row ${state.current?.id === s.id ? "playing" : ""}" data-row="${esc(s.id)}">
      <button class="lib-art" style="--g:linear-gradient(135deg, ${g[0]}, ${g[1]})" data-play="${esc(s.id)}">▶</button>
      <div class="lib-meta"><b>${esc(s.title)}</b><small>${s.icon || ""} ${esc(s.genre)} · ${esc(s.voice)} · ${fmtTime(s.seconds)} · ${fmtDate(s.created)}</small></div>
      <canvas data-wave="${esc(s.id)}" height="40"></canvas>
      <div class="lib-actions">
        <button class="ghost fav ${s.favourite ? "on" : ""}" data-fav="${esc(s.id)}" title="Favourite">${s.favourite ? "♥" : "♡"}</button>
        <button class="ghost" data-open="${esc(s.id)}" title="Lyrics and downloads">⋯</button>
        <button class="ghost" data-del="${esc(s.id)}" title="Remove">🗑</button>
      </div>
    </div>`;
  }).join("") || (state.songs.length ? `<p class="muted">No songs match.</p>` : "");
  bindSongButtons($("#libList"));
  requestAnimationFrame(drawAllWaves);
}

function toggleDetail(id) {
  const row = $(`[data-row="${CSS.escape(id)}"]`);
  const open = row.querySelector(".lib-detail");
  $$(".lib-detail").forEach(d => d.remove());
  if (open) return;
  const s = state.songs.find(x => x.id === id);
  row.insertAdjacentHTML("beforeend", `
    <div class="lib-detail">
      <div class="song-lyrics">${s.lyrics ? esc(s.lyrics) : "<i>Instrumental — no lyrics</i>"}</div>
      <div>
        <p class="small muted" style="margin-top:0"><b>Idea:</b> ${esc(s.idea || "—")}</p>
        <div class="song-actions" style="margin-top:0">
          <a class="ghost small" href="/api/songs/${enc(s.id)}/file/mp3?download=1&v=${enc(s.updated || "")}">⬇ MP3</a>
          <a class="ghost small" href="/api/songs/${enc(s.id)}/file/wav?download=1&v=${enc(s.updated || "")}">⬇ WAV</a>
          <button class="ghost small" data-again="${esc(s.id)}">🔁 Another version</button>
          ${boostButtons(s)}
        </div>
        ${takesPanel(s)}
      </div>
    </div>`);
  requestAnimationFrame(drawAllWaves);
}

// ------------------------------------------------------------------ player & waves
function playSong(song, take) {
  const a = $("#audio");
  const main = !take || take === (song.take || 1);
  state.current = song;
  state.take = main ? null : take;
  a.src = main ? `/api/songs/${enc(song.id)}/file/mp3?v=${enc(song.updated || "")}`
               : `/api/songs/${enc(song.id)}/take/${take}?v=${enc(song.updated || "")}`;
  a.play().catch(() => {});
  $("#player").classList.remove("hidden");
  $("#plTitle").textContent = song.title;
  $("#plSub").textContent = `${song.genre} · ${song.voice}${(song.take_list || []).length > 1 ? ` · Take ${take || song.take || 1}` : ""}`;
  updateTakeButtons();
  $$(".lib-row").forEach(r => r.classList.toggle("playing", r.dataset.row === song.id));
  drawAllWaves();
}

function seekFrom(e, canvas) {
  const a = $("#audio"); if (!a.duration) return;
  const r = canvas.getBoundingClientRect();
  a.currentTime = ((e.clientX - r.left) / r.width) * a.duration;
}

function drawWave(canvas, peaks, progress) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight || +canvas.getAttribute("height");
  if (!w) return;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const c = canvas.getContext("2d"); c.scale(dpr, dpr);
  const n = peaks.length, bw = w / n;
  const grad = c.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, "#ff4fa3"); grad.addColorStop(1, "#7b5cff");
  for (let i = 0; i < n; i++) {
    const v = Math.max(0.06, peaks[i]) * (h - 4);
    c.fillStyle = i / n <= progress ? grad : "#3a3456";
    c.beginPath();
    c.roundRect ? c.roundRect(i * bw + 0.5, (h - v) / 2, Math.max(1, bw - 1.5), v, 2) : c.rect(i * bw + 0.5, (h - v) / 2, Math.max(1, bw - 1.5), v);
    c.fill();
  }
}

function drawAllWaves() {
  const a = $("#audio");
  const prog = a.duration ? a.currentTime / a.duration : 0;
  $$("canvas[data-wave]").forEach(cv => {
    const s = state.songs.find(x => x.id === cv.dataset.wave);
    if (s?.peaks) drawWave(cv, s.peaks, state.current?.id === s.id && !state.take ? prog : 0);
  });
  const tk = state.take && (state.current?.take_list || []).find(t => t.n === state.take);
  const plPeaks = tk?.peaks || state.current?.peaks;
  if (plPeaks) drawWave($("#plWave"), plPeaks, prog);
  $("#plTime").textContent = `${fmtTime(a.currentTime)} / ${fmtTime(a.duration || state.current?.seconds || 0)}`;
}

// ------------------------------------------------------------------ remix upload
async function onRemixFile() {
  const f = $("#remixFile").files[0]; if (!f) return;
  $("#remixName").textContent = "Uploading…";
  const fd = new FormData(); fd.append("file", f);
  try {
    const r = await api("/api/upload", { method: "POST", body: fd });
    state.remix = r;
    $("#remixName").textContent = f.name;
    $("#remixClear").classList.remove("hidden");
    $("#remixStrengthRow").classList.remove("hidden");
    updateMakeButton();
  } catch (e) { $("#remixName").textContent = "None chosen"; toast(e.message); }
}

async function onRefFile() {
  const f = $("#refFile").files[0]; if (!f) return;
  $("#refName").textContent = "Uploading…";
  const fd = new FormData(); fd.append("file", f);
  try {
    state.ref = await api("/api/upload", { method: "POST", body: fd });
    $("#refName").textContent = f.name;
    $("#refClear").classList.remove("hidden");
  } catch (e) { $("#refName").textContent = "None chosen"; toast(e.message); }
}

// ------------------------------------------------------------------ other devices
async function setupNetwork() {
  let n;
  try { n = await api("/api/network"); } catch { return; }
  if (!n.this_pc) $("#openFolder").classList.add("hidden");   // only works on the PC itself
  if (!n.this_pc) return;                                     // other devices don't get the switch
  $("#phoneBtn").classList.remove("hidden");
  const shared = n.shared && !!n.url;
  $("#shareOn").classList.toggle("hidden", !shared);
  $("#shareOff").classList.toggle("hidden", shared);
  $("#shareToggle").checked = !!n.shared;
  if (n.shared && !n.url) {
    $("#shareMsg").textContent = "Sharing is on, but this PC isn't connected to a home network right now.";
    $("#shareMsg").classList.remove("hidden");
  }
  $("#phoneUrl").textContent = n.url || "";
  $("#phoneQr").innerHTML = n.qr || "";
  $("#phoneQr").classList.toggle("hidden", !n.qr);
  $("#phoneBtn").onclick = () => $("#phoneModal").classList.remove("hidden");
  $("#phoneClose").onclick = () => $("#phoneModal").classList.add("hidden");
  $("#phoneModal").onclick = e => { if (e.target.id === "phoneModal") $("#phoneModal").classList.add("hidden"); };
  $("#copyUrl").onclick = async () => {
    try { await navigator.clipboard.writeText(n.url); toast("Address copied"); } catch { toast(n.url); }
  };
  $("#shareToggle").onchange = async e => {
    const share = e.target.checked;
    e.target.disabled = true;
    try {
      const r = await api("/api/network", { method: "POST", body: { share } });
      $("#shareMsg").textContent = r.restarting ? "Restarting the studio to apply that… (about a minute)" : "Saved.";
      $("#shareMsg").classList.remove("hidden");
      if (r.restarting) waitForRestart();
    } catch (err) {
      e.target.checked = !share;
      e.target.disabled = false;
      toast(err.message);
    }
  };
}

async function waitForRestart() {
  await new Promise(r => setTimeout(r, 4000));
  for (let i = 0; i < 90; i++) {
    try { await api("/api/status"); location.reload(); return; } catch { await new Promise(r => setTimeout(r, 2000)); }
  }
}

// ------------------------------------------------------------------ utils
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function enc(s) { return encodeURIComponent(s); }
function takesPanel(song) {
  const list = song.take_list || [{ n: song.take || 1, rating: 0 }];
  const chosen = song.take || list[0].n;
  const rateBtns = t => `
      <button class="ghost small thumb ${t.rating > 0 ? "on" : ""}" data-rate="${t.rating > 0 ? 0 : 1}" data-n="${t.n}" data-song="${esc(song.id)}" title="Sounds good">👍</button>
      <button class="ghost small thumb ${t.rating < 0 ? "on" : ""}" data-rate="${t.rating < 0 ? 0 : -1}" data-n="${t.n}" data-song="${esc(song.id)}" title="Doesn't sound good">👎</button>`;
  if (list.length < 2) {
    return `<div class="takes rate-only"><span class="muted small">How does it sound?</span>${rateBtns(list[0])}</div>`;
  }
  return `<div class="takes" data-takes="${esc(song.id)}">
    <div class="takes-head"><b>Takes</b><span class="muted small">Listen to each one. Your 👍 / 👎 teach the studio what you like.</span></div>
    ${list.map(t => `
    <div class="take-row ${t.n === chosen ? "chosen" : ""}">
      <button class="take-play" data-take="${t.n}" data-song="${esc(song.id)}" title="Play take ${t.n}">▶</button>
      <span class="take-name">Take ${t.n}${t.n === chosen ? ` <em>· chosen</em>` : ""}</span>
      ${t.clarity != null ? `<span class="muted small" title="Share of the lyrics heard clearly">🎤 ${Math.round(t.clarity * 100)}%</span>` : ""}
      ${t.features?.in_key != null && t.features.in_key < 0.4 ? `<span class="small off-key" title="The singer seems to be in a different key from the music">⚠ off-key</span>` : ""}
      <span class="take-tools">${rateBtns(t)}
      ${t.n === chosen ? "" : `<button class="ghost small" data-use="${t.n}" data-song="${esc(song.id)}" title="Make this take your song (MP3, WAV, mastering and stems all use it)">Use</button>`}</span>
    </div>`).join("")}
  </div>`;
}

function isPlayingTake(song, n) {
  if (state.current?.id !== song?.id) return false;
  return (state.take || state.current.take || 1) === n;
}

function updateTakeButtons() {
  const a = $("#audio");
  $$("[data-take]").forEach(b => {
    const s = state.songs.find(x => x.id === b.dataset.song);
    b.textContent = isPlayingTake(s, +b.dataset.take) && !a.paused ? "❚❚" : "▶";
  });
}

function replaceSong(s) {
  const i = state.songs.findIndex(x => x.id === s.id);
  if (i >= 0) state.songs[i] = s; else state.songs.unshift(s);
  if (state.current?.id === s.id) state.current = s;
  const card = $("#result .song-card");
  if (card && $("#result").querySelector(`[data-play="${CSS.escape(s.id)}"]`)) {
    $("#result").innerHTML = songCard(s);
    bindSongButtons($("#result"));
  }
  const detail = $(`[data-row="${CSS.escape(s.id)}"] .lib-detail`);
  if (detail) { detail.remove(); toggleDetail(s.id); }
  requestAnimationFrame(drawAllWaves);
  updateTakeButtons();
}

async function rateTake(song, n, rating) {
  try {
    const s = await api(`/api/songs/${enc(song.id)}/rate`, { method: "POST", body: { take: n, rating } });
    replaceSong(s);
    if (rating) toast(rating > 0 ? "👍 Noted — the studio will lean towards takes like this" : "👎 Noted — the studio will steer away from takes like this");
    loadLearning();
  } catch (e) { toast(e.message); }
}

async function useTake(song, n, btn) {
  btn.disabled = true; btn.textContent = "Mastering…";
  try {
    const s = await api(`/api/songs/${enc(song.id)}/take/${n}/use`, { method: "POST" });
    replaceSong(s);
    playSong(s);
    toast(`Take ${n} is now your song`);
  } catch (e) { toast(e.message); btn.disabled = false; btn.textContent = "Use"; }
}

async function loadLearning() {
  try {
    const l = await api("/api/learning");
    const el = $("#learnNote");
    if (!el) return;
    el.textContent = l.ratings ? `🧠 Learned from ${l.ratings} rating${l.ratings === 1 ? "" : "s"}. ${l.notes.join(" ")}` : l.notes.join(" ");
  } catch { /* not important */ }
}

function clarityNote(song) {
  if (song.clarity == null || !(song.takes > 1)) return "";
  return ` · <span title="The studio recorded ${song.takes} takes and kept the one that sang your lyrics most clearly (${Math.round(song.clarity * 100)}% of words heard exactly)">🎤 best of ${song.takes} takes</span>`;
}
function fmtTime(s) { s = Math.max(0, Math.round(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }
function fmtDate(iso) { try { return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" }); } catch { return ""; } }
let toastT;
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), 3000); }

init();
