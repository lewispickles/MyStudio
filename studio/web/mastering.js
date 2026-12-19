// My Music Studio — Mastering studio (live preview in the browser) and Stems.
//
// The preview runs the song's untouched original recording through a Web Audio chain that
// mirrors the studio's mastering (EQ → centred bass + width → glue → loudness → limiter).
// "Save as my master" renders it again on the PC in full quality and replaces the song's files.

const LOOKS = [
  { id: "auto", name: "✨ Studio pick", hint: "What the studio recommends for this style" },
  { id: "club", name: "🔊 Club loud", hint: "Big, loud and punchy for club systems",
    s: { bass: +2, sub: +1.5, punch: 0.8, lufs: -7.5, mono_bass: true } },
  { id: "stream", name: "🎧 Spotify-ready", hint: "Streaming level, more dynamic and open",
    s: { punch: 0.4, lufs: -14 } },
  { id: "warm", name: "🔥 Warm & deep", hint: "Rounder low end, softer top",
    s: { bass: +2, sub: +1, mud: +0.5, presence: -1, air: -1.5 } },
  { id: "bright", name: "💎 Bright & crisp", hint: "More vocal clarity and sparkle",
    s: { mud: -1, presence: +1.5, air: +2 } },
  { id: "wide", name: "🌌 Big & wide", hint: "Wider stereo, airier space",
    s: { width: 1.35, air: +1 } },
];

// Plain-language controls. `inv` = slider shows the opposite of the setting (cleaner = more cut).
const CONTROLS = [
  { k: "bass", name: "Bass", hint: "Warmth and weight of the low end", min: -6, max: 12, step: 0.5, unit: "dB" },
  { k: "sub", name: "Sub punch", hint: "The deep thump you feel in a club", min: -6, max: 9, step: 0.5, unit: "dB" },
  { k: "mud", name: "Clean up", hint: "Removes boomy muddiness so everything is clearer", min: 0, max: 6, step: 0.5, unit: "", inv: true },
  { k: "presence", name: "Vocal presence", hint: "Brings vocals and leads forward", min: -6, max: 6, step: 0.5, unit: "dB" },
  { k: "air", name: "Sparkle", hint: "Shine on hi-hats and the top end", min: -6, max: 6, step: 0.5, unit: "dB" },
  { k: "punch", name: "Punch", hint: "Glues the mix together and makes it hit harder", min: 0, max: 1, step: 0.05, unit: "%" },
  { k: "width", name: "Width", hint: "How wide the stereo feels", min: 0.5, max: 1.6, step: 0.05, unit: "%" },
  { k: "lufs", name: "Loudness", hint: "Spotify ≈ -14 · Radio ≈ -10 · Club ≈ -8", min: -16, max: -7, step: 0.5, unit: "LUFS" },
];

const M = { song: null, data: null, settings: null, ctx: null, nodes: null, ab: "master", dirty: false };

function masterModalHTML() {
  return `
  <div class="modal hidden" id="masterModal">
    <div class="modal-card wide master-card">
      <button class="modal-x" id="mClose" aria-label="Close">✕</button>
      <h3>🎛️ Master it <span class="muted" id="mTitle"></span></h3>
      <p class="muted small" style="margin-top:-6px">Play the song and shape the sound. You hear changes instantly — then save it as your master.</p>
      <div class="m-transport">
        <button class="big-play" id="mPlay">▶</button>
        <input type="range" id="mSeek" min="0" max="1000" value="0">
        <span class="small muted" id="mTime">0:00</span>
        <div class="ab" role="group" aria-label="Compare">
          <button data-ab="original">Original</button><button data-ab="master" class="on">Your master</button>
        </div>
      </div>
      <div class="m-looks" id="mLooks"></div>
      <div class="m-controls" id="mControls"></div>
      <label class="opt toggle m-mono" title="Keeps the deepest bass in the middle — standard for club systems and vinyl">
        <input type="checkbox" id="mMono"> <span>Keep deep bass centred <small class="muted">(club standard)</small></span>
      </label>
      <p class="muted small m-note">The preview is a close match. Saving renders the final version on your PC in full quality (about 5–20 seconds, depending on length). Your original recording is always kept, so you can re-master any time.</p>
      <div class="m-actions">
        <button class="ghost" id="mReset">↺ Back to studio pick</button>
        <button class="cta compact" id="mSave"><span class="cta-label">💾 Save as my master</span></button>
      </div>
    </div>
  </div>
  <div class="modal hidden" id="stemsModal">
    <div class="modal-card wide">
      <button class="modal-x" id="sClose" aria-label="Close">✕</button>
      <h3>🎚️ Stems <span class="muted" id="sTitle"></span></h3>
      <p class="muted small" style="margin-top:-6px">Separate WAV files for each part of the song — for DJ sets, remixes and edits.</p>
      <div id="sBody"></div>
    </div>
  </div>`;
}

function initMastering() {
  document.body.insertAdjacentHTML("beforeend", masterModalHTML());
  const close = () => closeMaster();
  $("#mClose").onclick = close;
  $("#masterModal").onclick = e => { if (e.target.id === "masterModal") close(); };
  $("#sClose").onclick = () => $("#stemsModal").classList.add("hidden");
  $("#stemsModal").onclick = e => { if (e.target.id === "stemsModal") $("#stemsModal").classList.add("hidden"); };
  $("#mPlay").onclick = togglePreview;
  $("#mSeek").oninput = () => { const a = M.audio; if (a?.duration) a.currentTime = $("#mSeek").value / 1000 * a.duration; };
  $$(".ab button").forEach(b => b.onclick = () => setAB(b.dataset.ab));
  $("#mMono").onchange = () => { M.settings.mono_bass = $("#mMono").checked; changed(); };
  $("#mReset").onclick = () => { M.settings = { ...M.data.auto }; renderControls(); changed(false); markLook("auto"); };
  $("#mSave").onclick = saveMaster;
}

// ------------------------------------------------------------------ open / close
async function openMaster(id) {
  const song = state.songs.find(s => s.id === id); if (!song) return;
  $("#audio").pause();
  M.song = song;
  $("#mTitle").textContent = `· ${song.title}`;
  $("#mControls").innerHTML = `<p class="muted">Loading…</p>`;
  $("#masterModal").classList.remove("hidden");
  try {
    M.data = await api(`/api/songs/${enc(id)}/master`);
  } catch (e) { toast(e.message); closeMaster(); return; }
  M.settings = { ...M.data.settings };
  M.dirty = false;
  $("#mLooks").innerHTML = LOOKS.map(l => `<button class="chip" data-look="${l.id}" title="${l.hint}">${l.name}</button>`).join("");
  $("#mLooks").onclick = e => { const b = e.target.closest("[data-look]"); if (b) applyLook(b.dataset.look); };
  markLook(M.data.mode === "custom" ? null : "auto");
  renderControls();
  // audio: the untouched original, processed live
  if (M.audio) { M.audio.pause(); }
  M.audio = new Audio();
  M.audio.crossOrigin = "anonymous";
  M.audio.preload = "auto";
  M.audio.src = `/api/songs/${enc(id)}/file/original`;
  M.audio.ontimeupdate = () => {
    const a = M.audio; if (!a.duration) return;
    $("#mSeek").value = a.currentTime / a.duration * 1000;
    $("#mTime").textContent = fmtTime(a.currentTime);
  };
  M.audio.onplay = M.audio.onpause = () => $("#mPlay").textContent = M.audio.paused ? "▶" : "❚❚";
  M.audio.onended = () => { $("#mPlay").textContent = "▶"; };
  M.nodes = null;
  setAB("master");
}

function closeMaster() {
  if (M.dirty && !confirm("Close without saving your master?")) return;
  M.audio?.pause();
  $("#masterModal").classList.add("hidden");
}

// ------------------------------------------------------------------ controls
function sliderVal(c) { const v = M.settings[c.k]; return c.inv ? -v : v; }
function fmtVal(c, v) {
  if (c.unit === "%") return `${Math.round(v * 100)}%`;
  if (c.k === "lufs") return `${v.toFixed(1)} ${v >= -8.5 ? "· club" : v >= -11 ? "· radio" : "· streaming"}`;
  if (c.inv) return v <= 0 ? "off" : `${v.toFixed(1)}`;
  return `${v > 0 ? "+" : ""}${v.toFixed(1)} dB`;
}
function renderControls() {
  $("#mControls").innerHTML = CONTROLS.map(c => `
    <label class="m-ctl" title="${c.hint}">
      <div class="m-ctl-top"><b>${c.name}</b><span class="m-val" data-val="${c.k}">${fmtVal(c, sliderVal(c))}</span></div>
      <input type="range" data-k="${c.k}" min="${c.min}" max="${c.max}" step="${c.step}" value="${sliderVal(c)}">
      <small class="muted">${c.hint}</small>
    </label>`).join("");
  $("#mMono").checked = !!M.settings.mono_bass;
  $$("#mControls input").forEach(inp => inp.oninput = () => {
    const c = CONTROLS.find(x => x.k === inp.dataset.k);
    const v = +inp.value;
    M.settings[c.k] = c.inv ? -v : v;
    $(`[data-val="${c.k}"]`).textContent = fmtVal(c, v);
    markLook(null);
    changed();
  });
}
function applyLook(id) {
  const base = { ...M.data.auto };
  const look = LOOKS.find(l => l.id === id);
  if (look?.s) for (const [k, v] of Object.entries(look.s)) {
    if (typeof v === "boolean" || ["punch", "lufs", "width"].includes(k)) base[k] = v;
    else base[k] = +(base[k] + v).toFixed(1);  // EQ looks add to the studio pick
  }
  for (const c of CONTROLS) base[c.k] = Math.min(c.inv ? -c.min : c.max, Math.max(c.inv ? -c.max : c.min, base[c.k]));
  M.settings = base;
  renderControls();
  markLook(id);
  changed();
}
function markLook(id) { $$("#mLooks .chip").forEach(b => b.classList.toggle("selected", b.dataset.look === id)); }
function changed(dirty = true) { M.dirty = dirty || M.dirty; updateGraph(); }

// ------------------------------------------------------------------ live preview (Web Audio)
function buildGraph() {
  const ctx = M.ctx || (M.ctx = new (window.AudioContext || window.webkitAudioContext)());
  const src = ctx.createMediaElementSource(M.audio);
  const bq = (type, f, q = 0.9) => { const n = ctx.createBiquadFilter(); n.type = type; n.frequency.value = f; n.Q.value = q; return n; };
  const gain = v => { const g = ctx.createGain(); g.gain.value = v; return g; };
  const n = {
    hp: bq("highpass", 28, 0.7), low: bq("lowshelf", 110), sub: bq("peaking", 55, 0.9), mud: bq("peaking", 280, 1.1),
    pres: bq("peaking", 3000, 0.8), air: bq("highshelf", 11000),
    split: ctx.createChannelSplitter(2), merge: ctx.createChannelMerger(2),
    mid: gain(1), side: gain(1), sideHp1: bq("highpass", 120, 0.54), sideHp2: bq("highpass", 120, 1.31), width: gain(1), widthNeg: gain(-1),
    glue: ctx.createDynamicsCompressor(), makeup: gain(1),
    limit: ctx.createDynamicsCompressor(), dry: gain(0), wet: gain(1),
  };
  // EQ
  src.connect(n.hp).connect(n.low).connect(n.sub).connect(n.mud).connect(n.pres).connect(n.air).connect(n.split);
  // mid/side: mid = (L+R)/2, side = (L-R)/2 → filtered + scaled → L = mid+side, R = mid-side
  const lM = gain(0.5), rM = gain(0.5), lS = gain(0.5), rS = gain(-0.5);
  n.split.connect(lM, 0); n.split.connect(rM, 1); n.split.connect(lS, 0); n.split.connect(rS, 1);
  lM.connect(n.mid); rM.connect(n.mid); lS.connect(n.side); rS.connect(n.side);
  n.side.connect(n.sideHp1).connect(n.sideHp2).connect(n.width);
  n.mid.connect(n.merge, 0, 0); n.mid.connect(n.merge, 0, 1);
  n.width.connect(n.merge, 0, 0); n.width.connect(n.widthNeg).connect(n.merge, 0, 1);
  // dynamics + loudness
  n.glue.knee.value = 6; n.glue.attack.value = 0.02; n.glue.release.value = 0.25;
  n.limit.threshold.value = -1.2; n.limit.knee.value = 0; n.limit.ratio.value = 20; n.limit.attack.value = 0.002; n.limit.release.value = 0.12;
  n.merge.connect(n.glue).connect(n.makeup).connect(n.limit).connect(n.wet).connect(ctx.destination);
  src.connect(n.dry).connect(ctx.destination);  // the untouched original, for A/B
  M.nodes = n;
  updateGraph();
}

function updateGraph() {
  const n = M.nodes; if (!n) return;
  const s = M.settings, t = M.ctx.currentTime, set = (p, v) => p.setTargetAtTime(v, t, 0.03);
  set(n.low.gain, s.bass); set(n.sub.gain, s.sub); set(n.mud.gain, s.mud); set(n.pres.gain, s.presence); set(n.air.gain, s.air);
  const f = s.mono_bass ? 120 : 10; set(n.sideHp1.frequency, f); set(n.sideHp2.frequency, f);
  set(n.width.gain, s.width);
  const punch = s.punch;
  set(n.glue.threshold, -10 - 14 * punch); set(n.glue.ratio, 1 + 2.5 * punch);
  // loudness: lift the original to the target; the limiter catches the peaks
  const lift = s.lufs - (M.data.lufs_original ?? -14) + 3 * punch;
  set(n.makeup.gain, Math.pow(10, lift / 20));
  set(n.wet.gain, M.ab === "master" ? 1 : 0);
  set(n.dry.gain, M.ab === "original" ? 1 : 0);
}

function setAB(which) {
  M.ab = which;
  $$(".ab button").forEach(b => b.classList.toggle("on", b.dataset.ab === which));
  updateGraph();
}

async function togglePreview() {
  if (!M.nodes) buildGraph();
  if (M.ctx.state === "suspended") await M.ctx.resume();
  M.audio.paused ? M.audio.play().catch(e => toast("Couldn't play: " + e.message)) : M.audio.pause();
}

async function saveMaster() {
  const btn = $("#mSave");
  btn.disabled = true; btn.classList.add("busy"); btn.querySelector(".cta-label").textContent = "Saving your master…";
  try {
    const s = await api(`/api/songs/${enc(M.song.id)}/master`, { method: "POST", body: { settings: M.settings } });
    afterRemaster(s);
    M.dirty = false;
    toast(`💾 Saved your master of "${s.title}" (${s.lufs} LUFS)`);
    M.audio.pause();
    $("#masterModal").classList.add("hidden");
  } catch (e) { toast(e.message); }
  finally { btn.disabled = false; btn.classList.remove("busy"); btn.querySelector(".cta-label").textContent = "💾 Save as my master"; }
}

function afterRemaster(s) {
  const i = state.songs.findIndex(x => x.id === s.id);
  if (i >= 0) state.songs[i] = s;
  if ($("#result .song-card") && $(`#result [data-play="${CSS.escape(s.id)}"]`)) showResult(s, false);
  renderLibrary();
  if (state.current?.id === s.id) playSong(s);
}

// ------------------------------------------------------------------ stems
async function openStems(id) {
  const song = state.songs.find(s => s.id === id); if (!song) return;
  $("#sTitle").textContent = `· ${song.title}`;
  $("#stemsModal").classList.remove("hidden");
  $("#sBody").innerHTML = `<p class="muted">Checking…</p>`;
  const st = await api(`/api/songs/${enc(id)}/stems`).catch(() => ({ state: "none" }));
  renderStems(song, st);
}

initMastering();

const STEM_ICONS = { vocals: "🎤", drums: "🥁", bass: "🎸", other: "🎹" };

function renderStems(song, st) {
  if ($("#stemsModal").classList.contains("hidden")) return;
  const est = Math.max(15, Math.round((song.seconds || 180) * 0.35));
  if (st.state === "none" || st.state === "error") {
    $("#sBody").innerHTML = `
      ${st.state === "error" ? `<p class="error-text">${esc(st.error || "That didn't work — please try again.")}</p>` : ""}
      <div class="stem-intro">
        <div class="stem-chips"><span>🎤 Vocals</span><span>🥁 Drums</span><span>🎸 Bass</span><span>🎹 Music</span></div>
        <p class="muted small">Takes about ${fmtLeft(est)} on your graphics card. Stems come from the original recording, before mastering, so they're ready to mix.</p>
        <button class="cta compact" id="sGo"><span class="cta-label">Split into stems</span></button>
      </div>`;
    $("#sGo").onclick = async () => { const j = await api(`/api/songs/${enc(song.id)}/stems`, { method: "POST" }); renderStems(song, j); };
    return;
  }
  if (st.state === "waiting" || st.state === "working") {
    $("#sBody").innerHTML = `
      <p>${st.state === "waiting" ? "Waiting for the current song to finish…" : "Separating the parts…"}</p>
      <div class="bar"><div class="bar-fill indeterminate"></div></div>
      <p class="muted small">About ${fmtLeft(est)}. You can close this — it carries on in the background.</p>`;
    setTimeout(async () => {
      const j = await api(`/api/songs/${enc(song.id)}/stems`).catch(() => st);
      renderStems(song, j);
      if (j.state === "done") { const s = state.songs.find(x => x.id === song.id); if (s) s.stems = j.files; }
    }, 2500);
    return;
  }
  const base = `/api/songs/${enc(song.id)}/stems`;
  $("#sBody").innerHTML = `
    <div class="stem-list">
      ${st.files.map(f => `
        <div class="stem-row ${f.silent ? "silent" : ""}">
          <span class="stem-name">${STEM_ICONS[f.stem] || "🎵"} ${esc(f.name)}${f.silent ? ' <small class="muted">(nearly silent)</small>' : ""}</span>
          <audio controls preload="none" src="${base}/${f.stem}"></audio>
          <a class="ghost small" href="${base}/${f.stem}?download=1">⬇ WAV</a>
        </div>`).join("")}
    </div>
    <div class="m-actions"><a class="cta compact as-link" href="${base}/zip?download=1">⬇ Download all stems (.zip)</a></div>
    <p class="muted small">Files are also in the song's folder under My Songs → Stems.</p>`;
  // only one stem plays at a time
  $$("#sBody audio").forEach(a => a.onplay = () => { $("#audio").pause(); $$("#sBody audio").forEach(o => o !== a && o.pause()); });
}
