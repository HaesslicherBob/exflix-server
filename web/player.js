import { api, session } from "./api.js";
import { focus, focusFirst, setRoot } from "./nav.js";
import { backButton, bar, button, clock, fullscreen, h, relabel, toast, waiting } from "./ui.js";

const HIDE_AFTER = 4000;
const NEXT_BEFORE_END = 25_000;   // wie in der TV-App
const PATIENCE_MAX = 45;          // so oft (alle 2 s) wird gewartet, wenn der Server nicht antwortet, z. B. beim Neustart
const STALL_SHOW = 3;             // Sekunden Stocken, bis „gleich geht's weiter“ erscheint
const STALL_ALT = 12;             // Sekunden Stocken, bis eine andere Quelle angeboten wird
const BUFFER_GOAL = 8;            // Sekunden Vorlauf, die als „Puffer voll“ gelten

// ---- Einstellungen je Profil (auf diesem Gerät gespeichert) ----------------
const DEFAULTS = { size: 100, color: "#ffffff", bg: 60, raise: 0, delay: 0, speed: 1, step: 0, ask: 3, night: false };   // ask: nach so vielen Folgen ohne Eingabe „Schaust du noch?“ (0 = nie)   // step 0 = Vorgabe des Servers
const CHOICES = {
  size: [70, 85, 100, 120, 150, 200],
  color: [["#ffffff", "Weiß"], ["#ffe14d", "Gelb"], ["#8fd8ff", "Hellblau"], ["#9dff9d", "Grün"]],
  bg: [0, 30, 60, 90],
  raise: [0, 5, 10, 15, 20, 30],
  speed: [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2],
  step: [0, 5, 10, 15, 30, 60],
  ask: [0, 2, 3, 4, 6],
  night: [false, true],
};
const SLEEP_STEPS = [0, 15, 30, 45, 60, 90];   // Einschlaf-Timer in Minuten
const ASK_WAIT = 30;                           // Sekunden, bis „Schaust du noch?“ von selbst beendet
// Gilt über Folgen hinweg (jede Folge ist ein neuer Player): Folgen ohne Eingabe in Folge, Ende des Einschlaf-Timers
const autoplay = { chain: 0, sleepEnd: 0 };
const storeKey = () => `exflix.player.${session.profile?.id ?? ""}`;
function loadSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(storeKey()) || "{}") }; } catch { return { ...DEFAULTS }; }
}
function saveSettings(cfg) { try { localStorage.setItem(storeKey(), JSON.stringify(cfg)); } catch { /* Speicher gesperrt: gilt dann nur jetzt */ } }
const seconds = (ms) => `${ms > 0 ? "+" : ""}${(ms / 1000).toLocaleString("de-DE", { minimumFractionDigits: 1 })} s`;

export function openPlayer(itemId, { restart, version, leave, replace }) {
  const video = h("video", { playsinline: true });
  const heading = h("h1"), sub = h("p", { class: "muted" });
  const buf = h("div", { class: "buf" }), fill = h("i"), knob = h("b"), now = h("span"), total = h("span");
  const thumbImg = h("img", { alt: "" }), thumbTime = h("span");
  const thumb = h("div", { class: "thumb", hidden: true }, thumbImg, thumbTime);
  const seek = h("button", { type: "button", class: "seek", "aria-label": "Position" }, h("span", {}, buf, fill, knob));
  const play = button("Pause", () => toggle(), { icon: "pause", bare: true, "data-autofocus": true });
  const nextBtn = button("Nächste Folge", () => info.next && goNext(), { icon: "next", bare: true });
  const tracksBtn = button("Ton und Untertitel", () => openMenu("tracks"), { icon: "tracks", bare: true });
  const versionBtn = button("Version", () => openMenu("version"), { icon: "versions", bare: true });
  const backStep = button("10 Sekunden zurück", () => jump(-1), { icon: "rewind", bare: true });
  const fwdStep = button("10 Sekunden vor", () => jump(1), { icon: "forward", bare: true });
  const settingsBtn = button("Untertitel und Tempo", () => openMenu("settings"), { icon: "sliders", bare: true });
  const overlay = h("div");
  // Erscheint nur, solange das erkannte Intro läuft; sitzt über der Leiste, damit es auch bei ausgeblendeter Leiste erreichbar bleibt.
  const skipBtn = button("Intro überspringen", () => { if (info?.intro) { video.currentTime = info.intro.end_ms / 1000; skipBtn.hidden = true; } }, { icon: "next", primary: true, "data-skip": true });
  skipBtn.hidden = true;
  // Wie in der TV-App: In den letzten 25 s „Nächste Folge“ anbieten, auch bei ausgeblendeter Leiste. Ohne Eingabe läuft die nächste Folge am Ende von selbst.
  const nextOverlay = button("Nächste Folge", () => info?.next && goNext(), { icon: "next", primary: true, "data-skip": true });
  const notice = h("div", { class: "notice", role: "status", hidden: true });   // Wartungshinweis des Administrators
  nextOverlay.hidden = true;
  // Muss vor dem Aufbau von `screen` stehen, sonst „Cannot access 'castStyle' before initialization“ (TDZ).
  const cfg = loadSettings();
  const castStyle = h("style");
  const screen = h("section", { class: "screen player show" }, castStyle, video, overlay, notice, skipBtn, nextOverlay,
    h("div", { class: "osd" }, h("header", {}, h("div", { class: "buttons", "data-nav": "x" }, backButton(leave)), heading, sub),
      h("footer", {}, h("div", { "data-nav": "x", class: "seekwrap" }, thumb, seek), h("div", { class: "time" }, now, total),
        h("div", { class: "buttons", "data-nav": "x" }, play, backStep,
          fwdStep, nextBtn, h("span", { class: "gap" }), tracksBtn, settingsBtn, versionBtn, fullscreen.button()))));

  const stepMs = () => (cfg.step ? cfg.step * 1000 : info?.seek_step_ms ?? 10_000);
  function applyLook() {
    const bg = cfg.bg / 100;
    castStyle.textContent = `.player video::cue { font-size: ${(2.6 * cfg.size / 100).toFixed(2)}rem; color: ${cfg.color}; background: rgba(0, 0, 0, ${bg}); }`;
  }
  // Zeiten der Cues merken, damit die Verzögerung jederzeit neu gesetzt werden kann, ohne dass sie sich aufsummiert.
  function applyCues(track) {
    for (const cue of Array.from(track?.cues ?? [])) {
      cue._s ??= cue.startTime; cue._e ??= cue.endTime;
      cue.startTime = Math.max(0, cue._s + cfg.delay / 1000);
      cue.endTime = Math.max(cue.startTime + .05, cue._e + cfg.delay / 1000);
      if (cfg.raise) { cue.snapToLines = false; cue.lineAlign = "end"; cue.line = 96 - cfg.raise; } else if (cue._raised) { cue.snapToLines = true; cue.line = "auto"; cue.lineAlign = "start"; }
      cue._raised = cfg.raise > 0;
    }
  }
  // Nachtmodus: Web Audio, ein Kompressor drückt laute Stellen und hebt leise an (Dialoge verständlich, Action nicht zu laut). Gleiche Herkunft, also keine Sperre.
  const night = { ctx: null };
  function applyNight() {
    try {
      if (!cfg.night && !night.ctx) return;
      if (!night.ctx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) { cfg.night = false; return toast("Nachtmodus: dieser Browser kann das nicht"); }
        night.ctx = new Ctx();
        night.src = night.ctx.createMediaElementSource(video);
        night.comp = night.ctx.createDynamicsCompressor();
        night.comp.threshold.value = -42; night.comp.knee.value = 30; night.comp.ratio.value = 9; night.comp.attack.value = 0.004; night.comp.release.value = 0.3;
        night.gain = night.ctx.createGain(); night.gain.gain.value = 1.8;   // etwa +5 dB, damit der Gesamtpegel nicht sinkt
      }
      for (const n of [night.src, night.comp, night.gain]) n.disconnect();
      if (cfg.night) { night.src.connect(night.comp); night.comp.connect(night.gain); night.gain.connect(night.ctx.destination); }
      else night.src.connect(night.ctx.destination);
      if (night.ctx.state === "suspended") night.ctx.resume();
    } catch { cfg.night = false; toast("Nachtmodus geht hier nicht"); }
  }
  function applySpeed() { video.defaultPlaybackRate = video.playbackRate = cfg.speed; }
  function applyStepLabels() {
    const sec = Math.round(stepMs() / 1000);
    relabel(backStep, `${sec} Sekunden zurück`, "rewind"); relabel(fwdStep, `${sec} Sekunden vor`, "forward");
  }
  let askTimer = null, sleepTimer = null;
  let info = null, hls = null, started = false, closed = false, resumeAt = 0, autoTimer = null, autoOff = false;
  let fails = 0, retryMax = 3, okFrom = 0, lastChoice = {};
  let patience = 0, tried = new Set(), versions = [], stallTimer = null, stallAt = 0, noticeTimer = null;
  // Hinweis des Medienlotsen, solange geladen wird oder das Bild stockt („Anbieter lädt nur mit 1,0 MB/s“, Anbieterwechsel, Ausfall).
  let hintTimer = null, hint = null, hintBusy = false;
  let target = null, seekTimer, hideTimer, reportTimer, waitTimer, loadNo = 0, recovered = false, viaServer = false;

  // ---- Laden ---------------------------------------------------------------
  async function load(choice) {
    const no = ++loadNo;
    finish();
    lastChoice = choice;
    stallStop();
    busy(patience ? "Der Medienlotse startet gerade neu. Gleich geht's weiter …" : fails ? `Verbindung wird neu aufgebaut … (Versuch ${fails} von ${retryMax})` : "Wird geladen …",
      patience ? patience / PATIENCE_MAX : fails ? fails / retryMax : undefined);
    waitTimer = setTimeout(() => busy("Die Verbindung zur Quelle wird aufgebaut …"), 4000);
    let data;
    try {
      data = await api.playback({ item_id: itemId, ...choice });
    } catch (e) {
      clearTimeout(waitTimer);
      if (no !== loadNo || closed) return;
      // Der Server ist nicht erreichbar (Neustart, Wartung): bis zu 90 Sekunden geduldig warten, mit Fortschrittsanzeige.
      const down = e.status === 0 || (e.status >= 502 && e.status <= 504);
      if (down && patience < PATIENCE_MAX) { patience++; waitTimer = setTimeout(() => !closed && no === loadNo && load(choice), 2000); return; }
      patience = 0;
      // Mitten in einer Wiederherstellung: Anfrage nach kurzer Pause wiederholen, bis die Versuche aufgebraucht sind.
      if (fails && fails < retryMax) { fails++; waitTimer = setTimeout(() => !closed && no === loadNo && load(choice), 1000); return; }
      if (switchSource(choice)) return;     // nichts mehr zu machen mit dieser Quelle: die nächste versuchen
      return fail(e.message, e.status !== 409);     // 409: der Server nennt einen festen Grund (Fernsehzeit, Quelle offline): Wiederholen ändert nichts
    }
    clearTimeout(waitTimer);
    if (closed || no !== loadNo) { // inzwischen verlassen: Transkodierung freigeben
      return void api.progress({ item_id: data.item_id, session_id: data.session_id, event: "stop" }, true).catch(() => {});
    }
    info = data;
    patience = 0;
    versions = info.versions;
    const chosen = versions.find((v) => v.selected);
    if (chosen) tried.add(chosen.id);
    resumeAt = okFrom = info.start_ms;
    retryMax = info.retry_max ?? 3;
    started = recovered = false;
    heading.textContent = info.title;
    sub.textContent = info.subtitle || "";
    nextBtn.hidden = !info.next;
    versionBtn.hidden = info.versions.length < 2;
    tracksBtn.hidden = info.audio_tracks.length < 2 && !info.subtitle_tracks.length;
    for (const b of [nextBtn, versionBtn, tracksBtn]) b.disabled = b.hidden, b.style.display = b.hidden ? "none" : "";
    busy("Wird geladen …");
    hintStart();
    attach();
    applySpeed(); applyStepLabels(); if (cfg.night) applyNight();
    const preset = info.subtitle_tracks.find((t) => t.selected && t.url);   // Voreinstellung des Profils
    if (preset) showTrack(preset);
    draw();
  }

  function showTrack(track) {
    const el = h("track", { kind: "subtitles", label: track.label, src: track.url, default: true });
    el.onerror = () => toast("Untertitel konnten nicht geladen werden");
    el.addEventListener("load", () => applyCues(el.track));
    video.append(el);
    el.track.mode = "showing";
    applyCues(el.track);
  }

  function attach() {
    const at = resumeAt / 1000;
    if (info.mode === "hls" && window.Hls && Hls.isSupported()) {
      hls = new Hls({ startPosition: at, maxBufferLength: 30, backBufferLength: 30, fragLoadPolicy: { default: {
        maxTimeToFirstByteMs: 60000, maxLoadTimeMs: 120000, timeoutRetry: { maxNumRetry: 2, retryDelayMs: 0, maxRetryDelayMs: 0 },
        errorRetry: { maxNumRetry: 4, retryDelayMs: 1000, maxRetryDelayMs: 8000 } } } });
      const mine = hls;
      hls.on(Hls.Events.ERROR, (_, d) => {
        // 404 auf Segment oder Playlist: Der Medienlotse hat die Sitzung beendet (Pause über 2 Minuten). Wiederholen hilft nicht,
        // also sofort an derselben Stelle neu starten statt etwa 15 Sekunden dasselbe Segment zu versuchen.
        if (hls === mine && d.response?.code === 404 && (d.details === Hls.ErrorDetails.FRAG_LOAD_ERROR || d.details === Hls.ErrorDetails.LEVEL_LOAD_ERROR || d.details === Hls.ErrorDetails.MANIFEST_LOAD_ERROR)) return recover();
        if (!d.fatal) return;
        if (d.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) { recovered = true; hls.recoverMediaError(); }
        else recover();
      });
      hls.loadSource(info.url);
      hls.attachMedia(video);
    } else {
      video.src = info.url;
      video.addEventListener("loadedmetadata", () => { if (at) video.currentTime = at; }, { once: true });
    }
    video.play().catch((e) => { if (e.name === "NotAllowedError") { overlay.replaceChildren(); draw(); show(); } });
  }

  // Sitzung abgelaufen oder abgebrochen (z. B. 404 beim HLS-Abruf): wie beim Start aus dem Menü eine neue anfragen,
  // an der aktuellen Position und mit gleicher Ton- und Untertitelwahl. Erst nach `retry_max` Fehlversuchen in Folge ein Fehler.
  function recover() {
    if (closed || !info) return;
    const audio = info.audio_tracks.find((t) => t.selected)?.index;
    const sub = info.subtitle_tracks.find((t) => t.selected)?.index;
    const choice = { start_ms: Math.round(position()), version_id: info.versions.find((v) => v.selected)?.id,
      ...(audio != null ? { audio_index: audio, subtitle_index: sub ?? -1 } : {}) };
    if (++fails > retryMax) {
      if (switchSource({ ...choice, version_id: undefined })) return;    // erst eine andere Quelle, dann der Fehler
      fails = 0;
      return fail("Die Wiedergabe ist fehlgeschlagen.");
    }
    load(choice);
  }

  let hintTick = 0;
  // Pufferstand: geladene Teile des Medienlotsen-Puffers als helle Streifen hinter dem Fortschritt (Anteil der Datei ≈ Zeit).
  function bufPaint(parts) {
    buf.replaceChildren(...(Array.isArray(parts) ? parts : []).map(([a, b]) => h("i", { style: `left:${(a * 100).toFixed(2)}%;width:${((b - a) * 100).toFixed(2)}%` })));
  }
  function hintStop() { clearInterval(hintTimer); hintTimer = null; hint = null; hintBusy = false; }
  function hintStart() {
    hintStop();
    hintTimer = setInterval(hintPoll, 2500);
    hintPoll();
  }
  async function hintPoll() {
    if (!info || hintBusy) return;
    // Beim Laden und Stocken alle 2,5 s, sonst nur alle 10 s (nur für den Pufferstand in der Leiste).
    if (started && !stallTimer && (hintTick = (hintTick + 1) % 4) !== 0) return;
    hintBusy = true;
    const mine = info;
    try {
      const r = await api.playbackHint(mine.item_id, mine.versions.find((v) => v.selected)?.id);
      if (info === mine) { hint = r?.text ? r : null; hintPaint(); bufPaint(r?.buffered); }
    } catch { /* ein Hinweis ist nie wichtiger als die Wiedergabe */ }
    hintBusy = false;
  }
  // Die Zeile hängt am Lade- oder Stockbild; ist keins zu sehen, gibt es nichts zu zeigen.
  function hintPaint() {
    const wait = overlay.querySelector(".wait");
    if (!wait) return;
    let line = wait.querySelector(".hintline");
    if (!hint) return line?.remove();
    if (!line) wait.append(line = h("p", { class: "muted hintline" }));
    line.textContent = hint.text;
    line.style.color = hint.severity === "info" ? "" : "#f5b942";
  }

  function finish() {
    hintStop();
    clearInterval(reportTimer);
    if (info) report("stop", true);
    if (hls) hls.destroy();
    hls = info = null;
    video.querySelectorAll("track").forEach((t) => t.remove());
    video.removeAttribute("src");
    video.load();
  }

  // ---- Fortschritt ---------------------------------------------------------
  const position = () => (started ? video.currentTime * 1000 : resumeAt);
  // Direkt gespielt gilt die echte Dauer des Streams; die Angabe des Medienlotsen (Analyse, TMDB) kann bei einzelnen Folgen falsch sein.
  const streamLength = () => (isFinite(video.duration) && video.duration > 0 ? video.duration * 1000 : 0);
  // Die Länge des Streams zählt nur, wenn sie zur Angabe des Medienlotsen passt (±10 %): Bei laufender Umwandlung/Pufferung ist video.duration nur der bisher gelesene Teil.
  const plausible = (s) => !!s && (!info?.duration_ms || Math.abs(s - info.duration_ms) <= info.duration_ms * 0.1);
  const duration = () => (plausible(streamLength()) && streamLength()) || info?.duration_ms || streamLength();
  // „Nächste Folge“ nur, wenn die Länge stimmt: gemessen (Medienlotse) oder vom Stream selbst. Eine bloße TMDB-Laufzeit (ganze Minuten) reicht nicht.
  const durationExact = () => (!!info?.duration_ms && !info?.duration_estimated) || (plausible(streamLength()) && (info?.mode === "direct" || !!info?.duration_estimated));

  // „Nächste Folge“ per Knopf oder Taste (nicht die Automatik): Der Medienlotse lernt daraus, wann der Abspann beginnt.
  let nextPressed = false;
  function goNext() { nextPressed = true; autoplay.chain = 0; replace(info.next.id); }

  // Automatischer Wechsel ohne Eingabe: nach `cfg.ask` Folgen in Folge oder nach dem Einschlaf-Timer erst nachfragen.
  function advance() {
    if (closed || !info?.next) return;
    autoplay.chain += 1;
    const asleep = autoplay.sleepEnd && Date.now() >= autoplay.sleepEnd;
    if (asleep || (cfg.ask && autoplay.chain >= cfg.ask)) return stillWatching(asleep ? "Der Einschlaf-Timer ist abgelaufen." : `Es liefen ${autoplay.chain} Folgen ohne Eingabe.`);
    toast("Nächste Folge"); replace(info.next.id);
  }
  function stillWatching(why, hasNext = !!info?.next) {
    video.pause(); clearTimeout(autoTimer); autoTimer = null; clearInterval(askTimer);
    let left = ASK_WAIT;
    const note = h("p", { class: "muted" });
    const tick = () => { note.textContent = `${why} Die Wiedergabe endet in ${left} s, wenn nichts gedrückt wird.`; };
    tick();
    askTimer = setInterval(() => { left -= 1; if (left <= 0) { clearInterval(askTimer); if (!closed) leave(); } else tick(); }, 1000);
    overlay.replaceChildren(h("div", { class: "screen center", "data-modal": true, style: { background: "rgba(0,0,0,.88)" } }, h("h1", {}, "Schaust du noch?"), h("div", { style: { margin: "1rem 0 2rem" } }, note),
      h("div", { class: "buttons", "data-nav": "x" },
        button(hasNext ? "Weiter schauen" : "Weiterspielen", () => { clearInterval(askTimer); autoplay.chain = 0; autoplay.sleepEnd = 0; overlay.replaceChildren(); if (hasNext) { toast("Nächste Folge"); replace(info.next.id); } else { video.play(); focus(play); } }, { icon: "play", "data-autofocus": true }),
        button("Beenden", () => { clearInterval(askTimer); leave(); }, { icon: "close" }))));
    focusFirst();
  }

  function report(event, last = false) {
    api.progress({ item_id: info.item_id, session_id: info.session_id, event, ...(event === "stop" && nextPressed ? { next_pressed: true } : {}),
      position_ms: started ? Math.round(position()) : null, duration_ms: Math.round(durationExact() ? duration() : video.ended ? position() : 0) || null }, last)
      .then((r) => { if (!last && info) { showNotice(r?.notice); watchTime(r); } }).catch(() => {});
  }

  // Tageslimit und Schlafenszeit (Medienlotse): Hinweis bei 5 und 1 Minute, bei 0 endet die Wiedergabe.
  let warned = 0;
  function watchTime(r) {
    const left = r?.time_left_s;
    if (left == null) return;
    if (left <= 0) {
      finish();
      overlay.replaceChildren(h("div", { class: "screen center", "data-modal": true, style: { background: "#000" } }, h("h1", {}, "Schluss für heute"),
        h("p", { class: "muted", style: { margin: "1rem 0 2rem" } }, r.time_message || "Die Fernsehzeit ist aufgebraucht."),
        h("div", { class: "buttons", "data-nav": "x" }, backButton(leave))));
      focusFirst();
    } else if (left <= 60 && warned < 2) { warned = 2; toast("Noch eine Minute Fernsehzeit"); }
    else if (left <= 300 && warned < 1) { warned = 1; toast(`Noch ${Math.ceil(left / 60)} Minuten Fernsehzeit`); }
  }

  // Wartungshinweis: erscheint, sobald der Medienlotse einen meldet (mit jeder Fortschrittsmeldung), und zählt bis zur Wartung herunter.
  function showNotice(n) {
    clearInterval(noticeTimer);
    notice.hidden = !n;
    if (!n) return;
    const until = Date.now() + n.in_s * 1000;
    const draw = () => {
      const s = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      notice.textContent = s > 0 ? `Wartung in ${s >= 60 ? `${Math.ceil(s / 60)} Min.` : `${s} s`}: ${n.text}` : "Wartung läuft: Die Wiedergabe stockt kurz und geht gleich weiter.";
    };
    draw();
    noticeTimer = setInterval(draw, 1000);
  }

  // Eine andere Quelle derselben Folge oder desselben Films, die noch nicht versucht wurde.
  const alternative = () => versions.find((v) => v.available !== false && !tried.has(v.id));
  function switchSource(choice) {
    const alt = alternative();
    if (!alt || closed) return false;
    tried.add(alt.id);
    fails = patience = 0;
    toast(`Quelle wechselt: ${alt.label}`);
    load({ ...choice, version_id: alt.id });
    return true;
  }

  // Stockt das Bild, sagt die Anzeige, dass es gleich weitergeht, zeigt den Puffer und bietet später eine andere Quelle an.
  const ahead = () => {
    const b = video.buffered, t = video.currentTime;
    for (let i = 0; i < b.length; i++) if (b.start(i) <= t + 0.5 && b.end(i) >= t) return b.end(i) - t;
    return 0;
  };
  function stallStart() {
    if (stallTimer || !info) return;
    stallAt = Date.now();
    stallTimer = setInterval(stallDraw, 500);
  }
  function stallStop() {
    clearInterval(stallTimer);
    stallTimer = null;
    if (started) hint = null;
    if (info && !screen.querySelector("[data-modal]")) busy("");
  }
  function stallDraw() {
    if (!info || screen.querySelector("[data-modal]")) return;
    const secs = (Date.now() - stallAt) / 1000;
    if (secs < STALL_SHOW) return;
    const alt = secs >= STALL_ALT ? alternative() : null;
    const had = overlay.querySelector(".stall .buttons");
    overlay.replaceChildren(h("div", { class: "center wait stall", style: { height: "100%" } }, h("div", { class: "spinner" }),
      h("p", {}, "Das Bild stockt. Gleich geht's weiter …"), bar(Math.min(1, ahead() / BUFFER_GOAL)),
      h("p", { class: "muted" }, `Puffer ${Math.min(Math.round(ahead()), BUFFER_GOAL)} von ${BUFFER_GOAL} s`),
      hint ? h("p", { class: "muted hintline", style: hint.severity === "info" ? {} : { color: "#f5b942" } }, hint.text) : "",
      alt ? h("div", { class: "buttons", "data-nav": "x" }, button(`Andere Quelle versuchen: ${alt.label}`, () => {
        tried.add(alt.id);
        stallStop();
        toast(`Quelle wechselt: ${alt.label}`);
        load({ start_ms: Math.round(position()), version_id: alt.id });
      }, { icon: "versions" })) : ""));
    if (alt && !had) focusFirst();
  }

  // ---- Anzeige -------------------------------------------------------------
  function busy(text, share) { overlay.replaceChildren(text ? waiting(text, share) : ""); }

  function fail(text, retry = true) {
    fails = 0;
    if (hint?.text) text = `${text} ${hint.text}`;    // der letzte Hinweis des Medienlotsen erklärt oft, warum
    finish();
    overlay.replaceChildren(h("div", { class: "screen center", "data-modal": true, style: { background: "#000" } }, h("h1", {}, retry ? "Das hat nicht geklappt" : "Gerade nicht möglich"),
      h("p", { class: "muted", style: { margin: "1rem 0 2rem" } }, text),
      h("div", { class: "buttons", "data-nav": "x" }, retry ? button("Erneut versuchen", () => load({ start_ms: Math.round(resumeAt) || null }), { icon: "restart" }) : "", backButton(leave))));
    focusFirst();
  }

  // Mit eingestelltem Abspann: Ohne Eingabe springt der Player nach `auto_ms` zur nächsten Folge. Jede Eingabe hebt das auf.
  function nextAuto() {
    const wait = info?.outro?.auto_ms || 0;
    if (nextOverlay.hidden || !wait || autoOff) { if (nextOverlay.hidden) { clearTimeout(autoTimer); autoTimer = null; autoOff = false; } return; }
    if (!autoTimer && !video.paused) autoTimer = setTimeout(() => { if (!closed && info?.next && !nextOverlay.hidden && !autoOff) advance(); }, wait);
  }
  for (const type of ["keydown", "pointerdown"]) screen.addEventListener(type, () => { autoplay.chain = 0; if (night.ctx?.state === "suspended") night.ctx.resume(); if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; autoOff = true; } }, true);

  function draw() {
    const at = target ?? position(), all = duration();
    const share = all ? Math.min(100, (at / all) * 100) : 0;
    fill.style.width = knob.style.left = `${share}%`;
    now.textContent = clock(at);
    total.textContent = all ? (durationExact() ? "" : "~") + clock(all) : "";
    const lead = info?.outro?.lead_ms || NEXT_BEFORE_END;
    nextOverlay.hidden = !(info?.next && started && all && durationExact() && all - at < lead && at < all);
    nextAuto();
    if (!nextOverlay.hidden) skipBtn.hidden = true;
    else skipBtn.hidden = !(info?.intro && started && at >= info.intro.start_ms - 500 && at < info.intro.end_ms - 1500);
    relabel(play, ...(video.paused ? ["Weiter", "play"] : ["Pause", "pause"]));
  }

  // Vorschaubild über der Leiste, solange gespult wird (Zeigen mit der Maus oder Springen mit den Pfeiltasten); at = Position in ms.
  function preview(at, share) {
    const t = info?.trickplay;
    if (!t || !duration()) return;
    const n = Math.min(t.count - 1, Math.max(0, Math.floor(at / t.interval_ms)));
    const src = t.url_template.replace("{n}", n);
    if (thumbImg.getAttribute("src") !== src) thumbImg.src = src;
    thumb.style.width = `${Math.min(t.width, 240)}px`;
    thumb.style.left = `clamp(0px, calc(${share}% - ${Math.min(t.width, 240) / 2}px), calc(100% - ${Math.min(t.width, 240)}px))`;
    thumbTime.textContent = clock(at);
    thumb.hidden = false;
  }

  function show() {
    screen.classList.add("show");
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!video.paused && !screen.querySelector("[data-modal]")) screen.classList.remove("show");
    }, HIDE_AFTER);
  }

  function toggle() { video.paused ? video.play().catch(() => {}) : video.pause(); show(); }

  function jump(dir, fast = false) {
    if (!info || !started) return;
    const step = stepMs() * (fast ? 3 : 1);
    target = Math.min(Math.max(0, (target ?? position()) + dir * step), Math.max(0, duration() - 3000));
    draw();
    preview(target, Math.min(100, (target / duration()) * 100));
    show();
    clearTimeout(seekTimer);
    seekTimer = setTimeout(() => { video.currentTime = target / 1000; target = null; thumb.hidden = true; }, 450); // erst springen, wenn Ruhe ist
  }

  // ---- Menüs ---------------------------------------------------------------
  let opener = null;
  function openMenu(kind) {
    opener = kind === "version" ? versionBtn : kind === "settings" ? settingsBtn : tracksBtn;
    if (kind === "settings") return settingsMenu();
    const at = () => ({ start_ms: Math.round(position()), version_id: info.versions.find((v) => v.selected)?.id });
    const audio = () => info.audio_tracks.find((t) => t.selected)?.index;
    const burned = () => info.subtitle_tracks.find((t) => t.selected && !t.url)?.index;
    const option = (t, pick) => button(t.note ? `${t.label} – ${t.note}` : t.label, () => {
      if (t.available === false) return toast(t.note);
      closeMenu(); if (!t.selected) pick(); // schon aktiv: nur schließen
    }, { "aria-pressed": String(!!t.selected), "data-autofocus": t.selected, class: `btn${t.available === false ? " off" : ""}` });
    const parts = kind === "version"
      ? [h("h2", {}, "Version"), info.versions.map((v) => option(v, () => { tried = new Set(); load({ start_ms: at().start_ms, version_id: v.id }); }))]
      : [h("h2", {}, "Ton"), info.audio_tracks.map((t) => option(t, () => load({ ...at(), audio_index: t.index, subtitle_index: burned() ?? null }))),
        h("h2", { style: { marginTop: "1.4rem" } }, "Untertitel"),
        option({ label: "Aus", selected: !info.subtitle_tracks.some((t) => t.selected) }, () => subtitles(null, at(), audio())),
        info.subtitle_tracks.map((t) => option(t, () => subtitles(t, at(), audio())))];
    overlay.replaceChildren(h("div", { class: "menu scroll", "data-modal": true, "data-nav": "y" }, parts.flat()));
    focusFirst();
    show();
  }
  function settingsMenu(keep = 0) {
    const cycle = (key) => {
      const list = CHOICES[key].map((c) => (Array.isArray(c) ? c[0] : c));
      cfg[key] = list[(Math.max(0, list.indexOf(cfg[key])) + 1) % list.length];
      changed(key);
    };
    const changed = (key) => {
      saveSettings(cfg);
      if (key === "speed") applySpeed();
      if (key === "night") applyNight();
      if (key === "step") applyStepLabels();
      const t = video.querySelector("track")?.track;
      applyLook(); if (t) applyCues(t);
      settingsMenu(Number(document.activeElement?.dataset?.row ?? 0));
    };
    const name = (key, v) => key === "color" ? CHOICES.color.find((c) => c[0] === v)?.[1] ?? v : key === "size" ? `${v} %` : key === "bg" ? (v ? `${v} %` : "Aus")
      : key === "raise" ? (v ? `${v} % höher` : "Unten") : key === "speed" ? `${String(v).replace(".", ",")}×` : key === "ask" ? (v ? `nach ${v} Folgen ohne Eingabe` : "Nie") : key === "night" ? (v ? "An" : "Aus") : v ? `${v} Sekunden` : `Vorgabe (${Math.round((info?.seek_step_ms ?? 10_000) / 1000)} s)`;
    const row = (n, label, key) => button(`${label}: ${name(key, cfg[key])}`, () => cycle(key), { "data-row": n, "data-autofocus": n === keep });
    const sample = h("p", { class: "cue-sample", "aria-hidden": "true" }, h("span", { style: {
      fontSize: `${(1.6 * cfg.size / 100).toFixed(2)}rem`, color: cfg.color, background: `rgba(0, 0, 0, ${cfg.bg / 100})` } }, "So sehen die Untertitel aus."));
    const rows = [h("h3", {}, "Wiedergabe"), row(0, "Tempo", "speed"), row(1, "Sprungweite", "step"),
      h("h3", {}, "Untertitel"), sample,
      button(`Untertitel später (+0,5 s) – jetzt ${seconds(cfg.delay)}`, () => { cfg.delay += 500; changed("delay"); }, { "data-row": 2, "data-autofocus": keep === 2 }),
      button("Untertitel früher (−0,5 s)", () => { cfg.delay -= 500; changed("delay"); }, { "data-row": 3, "data-autofocus": keep === 3 }),
      row(4, "Größe", "size"), row(5, "Farbe", "color"), row(6, "Hintergrund", "bg"), row(7, "Höhe", "raise"),
      h("h3", {}, "Weiteres"), row(8, "„Schaust du noch?“", "ask"), row(11, "Nachtmodus (leise Stellen lauter, laute leiser)", "night"),
      button(`Einschlaf-Timer: ${autoplay.sleepEnd > Date.now() ? `noch ${Math.ceil((autoplay.sleepEnd - Date.now()) / 60000)} min` : "Aus"}`, () => {
        const left = autoplay.sleepEnd > Date.now() ? (autoplay.sleepEnd - Date.now()) / 60000 : 0;
        const next = SLEEP_STEPS.find((m) => m > Math.round(left)) ?? 0;   // 0 → 15 → 30 → … → 90 → aus
        autoplay.sleepEnd = next ? Date.now() + next * 60000 : 0;
        if (next) toast(`Wiedergabe hält in ${next} min an`);
        settingsMenu(9);
      }, { "data-row": 9, "data-autofocus": keep === 9 }),
      button("Alles zurücksetzen", () => { Object.assign(cfg, DEFAULTS); autoplay.sleepEnd = 0; changed("step"); applySpeed(); applyNight(); }, { "data-row": 10, "data-autofocus": keep === 10 })];
    overlay.replaceChildren(h("div", { class: "menu scroll", "data-modal": true, "data-nav": "y" }, h("h2", {}, "Einstellungen"),
      h("p", { class: "muted" }, "Gilt für dieses Profil auf diesem Gerät."), rows));
    focusFirst();
    show();
  }
  function closeMenu() { overlay.replaceChildren(); focus(opener || play); show(); }

  function subtitles(track, at, audio_index) {
    const wasBurned = info.subtitle_tracks.some((t) => t.selected && !t.url);
    if (wasBurned || (track && !track.url)) return load({ ...at, audio_index, subtitle_index: track ? track.index : -1 });
    video.querySelectorAll("track").forEach((t) => t.remove());
    info.subtitle_tracks.forEach((t) => { t.selected = t === track; });
    if (!track) return;
    showTrack(track);
  }

  // ---- Ereignisse ----------------------------------------------------------
  video.addEventListener("playing", () => {
    if (!info) return;
    stallStop();
    if (!screen.querySelector("[data-modal]")) busy("");
    if (!started) {
      started = true;
      report("start");
      clearInterval(reportTimer);
      reportTimer = setInterval(() => { if (!video.paused) report("progress"); }, info.report_interval_ms);
    }
    draw();
    show();
  });
  video.addEventListener("waiting", () => { if (info && !screen.querySelector("[data-modal]")) busy(""), overlay.append(waiting("")), stallStart(); });
  video.addEventListener("pause", () => { if (info && started) { report("progress"); draw(); show(); } });
  video.addEventListener("timeupdate", () => {
    if (!info || target != null) return;
    if (fails && started && video.currentTime * 1000 > okFrom + 15_000) fails = 0;   // läuft wieder: Zähler zurück
    draw();
  });
  video.addEventListener("error", () => { 
    if (!info || hls) return;
    if (info.mode !== "direct" || viaServer) return fail("Dieses Format kann hier nicht abgespielt werden.");
    viaServer = true; // Originaldatei fällt aus: über den Server, der auch andere Fassungen versucht
    load({ start_ms: Math.round(position()), ...(started ? { version_id: info.versions.find((v) => v.selected)?.id } : {}), client: { containers: ["none"] } });
  });
  video.addEventListener("ended", () => { if (info?.next) advance(); else if (info?.rate) rateFilm(); else leave(); });
  // Film zu Ende: „Wie war der Film?“ Die Antwort lehrt das System den Geschmack; ohne Eingabe geht es nach 25 s zurück.
  function rateFilm() {
    const id = info.item_id;
    let left = 25;
    const note = h("p", { class: "muted" });
    const tick = () => { note.textContent = `Das hilft, bessere Vorschläge zu machen. Ohne Antwort geht es in ${left} s zurück.`; };
    tick();
    const timer = setInterval(() => { left -= 1; if (left <= 0) { clearInterval(timer); if (!closed) leave(); } else tick(); }, 1000);
    const send = (answer) => { clearInterval(timer); if (answer) fetch("/api/v1/taste/answer", { method: "POST", headers: { "Content-Type": "application/json", "X-Exflix": "1" }, body: JSON.stringify({ profile_id: session.profile.id, id, answer, source: "bewertung" }) }).catch(() => {}); leave(); };
    overlay.replaceChildren(h("div", { class: "screen center", "data-modal": true, style: { background: "rgba(0,0,0,.88)" } }, h("h1", {}, "Wie war der Film?"), h("div", { style: { margin: "1rem 0 2rem" } }, note),
      h("div", { class: "buttons", "data-nav": "x" },
        button("Super", () => send("love"), { icon: "heart", "data-autofocus": true }),
        button("Gut", () => send("like"), { icon: "check" }),
        button("Nicht gut", () => send("dislike"), { icon: "close" }),
        button("Später", () => send(null), { icon: "next" }))));
    focusFirst();
  }
  // Klick aufs Bild: Pause, Doppelklick: Vollbild. Die Leiste liegt über dem Video, zählt aber nur an freien Stellen.
  let clickTimer;
  const onPicture = (e) => e.target === video || ["DIV", "HEADER", "FOOTER"].includes(e.target.tagName) && e.target.closest(".osd");
  screen.addEventListener("click", (e) => {
    const menu = overlay.querySelector(".menu");
    if (!menu || menu.contains(e.target)) return;
    e.stopPropagation(); // neben dem Menü: nur schließen
    e.preventDefault();
    closeMenu();
  }, true);
  screen.addEventListener("click", (e) => {
    if (!onPicture(e) || !info) return;
    clearTimeout(clickTimer);
    if (e.detail === 1) clickTimer = setTimeout(toggle, 250);
  });
  screen.addEventListener("dblclick", (e) => { if (onPicture(e)) fullscreen.toggle(); });
  screen.addEventListener("pointermove", (e) => { if (e.movementX || e.movementY) show(); });
  seek.addEventListener("pointermove", (e) => {
    const box = seek.getBoundingClientRect(), share = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
    preview(duration() * share, share * 100);
  });
  seek.addEventListener("pointerleave", () => { if (target === null) thumb.hidden = true; });
  seek.addEventListener("click", (e) => {
    if (!e.detail) return toggle(); // Enter auf der Leiste
    const box = seek.getBoundingClientRect();
    if (started) video.currentTime = (duration() / 1000) * Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
  });

  screen.onKey = (e) => {
    const modal = screen.querySelector("[data-modal]"), visible = screen.classList.contains("show");
    const media = { MediaPlayPause: toggle, MediaPlay: toggle, MediaPause: toggle, MediaStop: leave,
      MediaFastForward: () => jump(1, true), MediaRewind: () => jump(-1, true), MediaTrackNext: () => info?.next && goNext() };
    if (e.key.toLowerCase() === "f") return false; // Vollbild: app.js
    if (media[e.key]) return media[e.key](), true;
    if (["Escape", "Backspace", "GoBack", "BrowserBack"].includes(e.key)) {
      return modal && modal.classList.contains("menu") ? closeMenu() : leave(), true;
    }
    if (modal) return false;
    if (e.key === " ") return toggle(), true;
    const side = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (side && (!visible || document.activeElement === seek)) {
      focus(seek);
      return jump(side, e.repeat), true;
    }
    if (!visible) {
      if (e.key === "Enter") return focus(play), toggle(), true;
      if (e.key.startsWith("Arrow")) return focus(play), show(), true;
    }
    show();
    return false;
  };

  const onHide = () => { if (info && started) report("stop", true); };
  window.addEventListener("pagehide", onHide);

  return {
    screen,
    open() { fails = 0; applyLook(); sleepTimer = setInterval(() => { if (!closed && autoplay.sleepEnd && Date.now() >= autoplay.sleepEnd && !video.paused && !overlay.querySelector(".center")) stillWatching("Der Einschlaf-Timer ist abgelaufen.", false); }, 5000); setRoot(screen); focusFirst(); load({ ...(restart ? { start_ms: 0 } : {}), ...(version ? { version_id: version } : {}) }); },
    close() {
      closed = true;
      window.removeEventListener("pagehide", onHide);
      for (const t of [hideTimer, seekTimer, waitTimer, clickTimer]) clearTimeout(t);
      clearInterval(stallTimer);
      clearInterval(noticeTimer);
      clearInterval(askTimer); clearInterval(sleepTimer);
      night.ctx?.close().catch(() => {});
      finish();
    },
  };
}
