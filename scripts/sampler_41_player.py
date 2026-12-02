"""Standalone player markup; the private cue data is inserted only at export."""

TEMPLATE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self' file:; base-uri 'none'; form-action 'none'">
<title>Private sampler · Recovered Homes</title>
<style>
  :root {
    color-scheme: dark; --paper: #f2e9d4; --quiet: #c3baa9; --amber: #ffd18a;
    --deep: #151e20; --card: #202d2f; --edge: #4a5856; --inset: #142225;
    font-family: "Segoe UI", system-ui, sans-serif;
  }
  * { box-sizing: border-box }
  body { margin: 0; color: var(--paper); background: radial-gradient(ellipse at 6% 0%, #34413a, var(--deep) 50rem) }
  main { max-width: 74rem; margin: auto; padding: clamp(1.2rem, 4vw, 3.1rem) }
  .masthead { display: flex; gap: .7rem 1rem; flex-wrap: wrap; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--edge); padding-bottom: .95rem }
  .smallcap { color: var(--quiet); font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; font-weight: 700 }
  .badge { border: 1px solid #9b7c55; border-radius: 2rem; padding: .35rem .65rem; color: var(--amber); letter-spacing: .06em }
  h1, h2 { font-family: Georgia, serif; font-weight: 500 }
  h1 { font-size: clamp(2.5rem, 7.2vw, 5.3rem); line-height: .98; letter-spacing: -.048em; margin: 1.8rem 0 .6rem }
  h2, p { margin: 0 }
  .intro { margin-bottom: 1.8rem; color: var(--quiet); line-height: 1.55 }
  .columns { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 1.1rem; align-items: start }
  .card { border: 1px solid var(--edge); background: var(--card); border-radius: 1rem; padding: clamp(1rem, 2.5vw, 1.65rem) }
  .now { display: flex; gap: .6rem; align-items: center; justify-content: space-between }
  .mono { font-variant-numeric: tabular-nums; white-space: nowrap }
  .now-title { font-size: clamp(1.55rem, 4vw, 2.36rem); margin: .6rem 0 .5rem; line-height: 1.08; min-height: 2.5em }
  .note { min-height: 3.1em; color: var(--quiet); font-size: .91rem; line-height: 1.45; margin-bottom: 1rem }
  audio { width: 100%; min-height: 3.3rem; display: block; margin: .4rem 0 }
  button { font: inherit; color: inherit; cursor: pointer }
  button:focus-visible, a:focus-visible, audio:focus-visible { outline: 2px solid var(--amber); outline-offset: 3px }
  .modes { display: flex; flex-wrap: wrap; gap: .42rem; margin: .72rem 0 }
  .mode { border-radius: 2rem; padding: .48rem .85rem; font-size: .85rem; border: 1px solid var(--edge); background: var(--inset); min-height: 2.35rem }
  .mode:hover, .chapter:hover { border-color: var(--amber) }
  .mode[aria-pressed="true"] { color: #172021; background: var(--amber); border-color: var(--amber); font-weight: 650 }
  .caption-panel { margin: 1.1rem 0 .55rem; border: 1px solid var(--edge); background: var(--inset); border-radius: .7rem; padding: .82rem .95rem }
  #caption { min-height: 3.55em; color: var(--paper); font-size: clamp(1rem, 2.5vw, 1.22rem); line-height: 1.45; margin-top: .45rem; overflow-wrap: anywhere }
  .feedback { color: var(--quiet); min-height: 1.4em; font-size: .83rem }
  .feedback.error { color: #fbb9a9 }
  .chapter-head { display: flex; justify-content: space-between; gap: 1rem; align-items: baseline; margin-bottom: .85rem }
  .chapter-head h2 { font-size: 1.65rem }
  .chapters { list-style: none; margin: 0; padding: 0; display: grid; gap: .4rem }
  .chapter { text-align: left; width: 100%; display: grid; grid-template-columns: 1.55rem 1fr auto; gap: .5rem; align-items: baseline; padding: .56rem .62rem; min-height: 2.75rem; border-radius: .5rem; background: #192628; border: 1px solid transparent }
  .chapter[aria-current="true"] { background: #354039; border-color: #b28e59 }
  .cue-number { color: var(--amber); font-size: .8rem }
  .cue-time { color: var(--quiet); font-size: .79rem }
  .footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .7rem 1.6rem; color: var(--quiet); padding: 1.3rem 0 0; font-size: .82rem; line-height: 1.5 }
  .footer a { color: var(--amber); text-underline-offset: .17em }
  @media (max-width: 48rem) { .columns { grid-template-columns: minmax(0, 1fr) } .now-title, .note { min-height: 0 } }
</style>
</head>
<body>
<main>
  <header class="masthead">
    <span class="smallcap">Recovered Homes / Listening room</span>
    <span class="smallcap badge">Private listening review</span>
  </header>
  <h1 id="sampler-title">Private sampler</h1>
  <p class="intro"><span id="story-count"></span> complete first-person stories <span aria-hidden="true">·</span>
    <span id="total"></span> <span aria-hidden="true">·</span> One second between stories</p>
  <div class="columns">
    <section class="card" aria-labelledby="chapter-title">
      <div class="now">
        <span id="chapter-label" class="smallcap">Now cued</span>
        <span id="clock" class="mono" aria-label="Elapsed and total time"></span>
      </div>
      <h2 id="chapter-title" class="now-title"></h2>
      <p id="chapter-note" class="note"></p>
      <audio id="sound" controls preload="metadata" aria-label="Sampler audio"></audio>
      <div class="modes" id="modes" role="group" aria-label="Audio track"></div>
      <p class="feedback" id="feedback" role="status"></p>
      <section class="caption-panel" aria-labelledby="captions-label">
        <div id="captions-label" class="smallcap">Timed captions</div>
        <p id="caption" dir="auto"></p>
      </section>
    </section>
    <nav class="card" aria-label="Sampler chapters">
      <div class="chapter-head"><h2>Chapters</h2><span class="smallcap">Jump to a story</span></div>
      <ol class="chapters" id="chapters"></ol>
    </nav>
  </div>
  <footer class="footer">
    <span>Draft sequence · Approved .41 audio · No production changes</span>
    <span>Caption files: <a href="captions.vtt" download>VTT</a> / <a href="captions.srt" download>SRT</a></span>
  </footer>
  <noscript>This review player needs JavaScript for chapter jumps and captions. The three audio files are beside this page.</noscript>
</main>
<script id="review-data" type="application/json">@@REVIEW_DATA@@</script>
<script>
  "use strict";
  const data = JSON.parse(document.getElementById("review-data").textContent);
  const get = id => document.getElementById(id);
  const audio = get("sound"), feedback = get("feedback");
  const chapterButtons = [], trackButtons = {};
  let selected = null, pending = null, raf = 0, displayedChapter = null;
  const setText = (node, value) => { if (node.textContent !== value) node.textContent = value; };
  const textTime = ms => {
    const seconds = Math.floor(Math.max(0, ms) / 1000);
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  };
  const total = textTime(data.duration_ms);
  document.title = data.title + " · Recovered Homes";
  setText(get("sampler-title"), data.title);
  setText(get("story-count"), String(data.chapters.length));
  get("total").textContent = total;
  const duration = data.duration_ms / 1000;
  const position = () => pending ? pending.time : audio.currentTime;

  function feedbackText(message, error = false) {
    setText(feedback, message);
    feedback.classList.toggle("error", error);
  }

  function atTime(items, ms) {
    let lo = 0, hi = items.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (items[mid].start_ms <= ms) lo = mid + 1; else hi = mid;
    }
    const hit = items[lo - 1];
    return hit && ms < hit.end_ms ? hit : null;
  }

  function refresh() {
    const ms = Math.min(data.duration_ms, Math.floor((position() || 0) * 1000 + 0.00001));
    const story = atTime(data.chapters, ms);
    const caption = atTime(data.captions, ms);
    setText(get("clock"), textTime(ms) + " / " + total);
    const chapterState = story ? story.number : ms === data.duration_ms ? -1 : 0;
    if (displayedChapter !== chapterState) {
      displayedChapter = chapterState;
      setText(get("chapter-label"), story ? "Story " + story.number + " / " + data.chapters.length : "Sampler");
      setText(get("chapter-title"), story ? story.title : ms === data.duration_ms ? "End of sampler" : "Between stories");
      setText(get("chapter-note"), story ? story.note : ms === data.duration_ms ? "The draft sequence has ended." : "A one-second pause before the next story.");
      for (const [i, button] of chapterButtons.entries()) {
        if (i + 1 === displayedChapter) button.setAttribute("aria-current", "true");
        else button.removeAttribute("aria-current");
      }
    }
    setText(get("caption"), caption ? caption.text : story ? "Captions appear with the narration." : "");
  }

  function updateWhilePlaying() {
    raf = 0;
    refresh();
    if (!audio.paused && !audio.ended) raf = requestAnimationFrame(updateWhilePlaying);
  }

  function jump(start_ms) {
    const where = start_ms / 1000;
    if (pending) pending.time = where;
    else if (audio.readyState >= 1) audio.currentTime = where;
    refresh();
  }

  function selectTrack(mode) {
    if (selected === mode && (pending || !audio.error)) return;
    const time = position() || 0;
    const resume = pending ? pending.resume : !audio.paused && !audio.ended;
    const rate = pending ? pending.rate : audio.playbackRate;
    pending = { time, resume, rate };
    audio.pause();
    selected = mode;
    for (const [id, button] of Object.entries(trackButtons)) {
      button.setAttribute("aria-pressed", String(id === mode));
    }
    feedbackText("Loading " + data.tracks[mode].label.toLowerCase() + "…");
    audio.src = data.tracks[mode].file;
    audio.load();
    refresh();
  }

  for (const [mode, track] of Object.entries(data.tracks)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mode";
    button.textContent = track.label;
    button.setAttribute("aria-controls", "sound");
    button.addEventListener("click", () => selectTrack(mode));
    trackButtons[mode] = button;
    get("modes").append(button);
  }
  for (const story of data.chapters) {
    const row = document.createElement("li"), button = document.createElement("button");
    button.type = "button";
    button.className = "chapter";
    button.setAttribute("aria-label", "Story " + story.number + ": " + story.title + " at " + textTime(story.start_ms));
    for (const [css, value] of [["cue-number", String(story.number).padStart(2, "0")],
                                ["cue-title", story.title], ["cue-time mono", textTime(story.start_ms)]]) {
      const part = document.createElement("span");
      part.className = css;
      part.textContent = value;
      button.append(part);
    }
    button.addEventListener("click", () => jump(story.start_ms));
    chapterButtons.push(button);
    row.append(button);
    get("chapters").append(row);
  }

  audio.addEventListener("loadedmetadata", () => {
    if (!pending || new URL(data.tracks[selected].file, document.baseURI).href !== audio.currentSrc) return;
    if (!Number.isFinite(audio.duration) || Math.abs(audio.duration - duration) > 0.02) {
      pending = null;
      audio.pause();
      feedbackText("Track length does not match the approved sampler clock.", true);
      return;
    }
    const next = pending;
    pending = null;
    audio.currentTime = Math.min(next.time, duration);
    audio.playbackRate = next.rate;
    feedbackText(data.tracks[selected].label + " ready.");
    refresh();
    if (next.resume && next.time < duration) {
      audio.play().catch(() => feedbackText("Track switched. Press Play to resume."));
    }
  });
  audio.addEventListener("error", () => {
    pending = null;
    feedbackText("Audio could not load. Keep all three audio files beside this page.", true);
    refresh();
  });
  audio.addEventListener("play", () => {
    if (!raf) raf = requestAnimationFrame(updateWhilePlaying);
  });
  for (const event of ["pause", "seeking", "seeked", "timeupdate", "ended"]) {
    audio.addEventListener(event, refresh);
  }
  selectTrack("combined");
</script>
</body>
</html>
'''
