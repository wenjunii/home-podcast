"""Browser code for the no-server listening library. No external dependencies."""

from scripts.story_library_41_curator import CURATOR

LOGIC = r'''
"use strict";
''' + CURATOR + r'''

function fold(text) {
  return text.normalize("NFKD").toLowerCase().replace(/\p{M}/gu, "")
    .replace(/[’']/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

function searchable(story, themes) {
  const labels = [story.title, ...story.places, ...story.theme_slugs.map(key => themes[key])];
  let speech = "";
  const offsets = story.captions.map(cue => {
    const start = speech.length;
    speech += fold(cue.text) + " ";
    return start;
  });
  return {labels: labels.map(fold), speech, offsets};
}

function findStory(entry, term) {
  if (!term) return {hit: true, cue: -1};
  const at = entry.speech.indexOf(term);
  if (at === -1) return {hit: entry.labels.some(label => label.includes(term)), cue: -1};
  // A phrase can span caption lines, including a change of sentence.
  return {hit: true, cue: entry.offsets.filter(p => p <= at).length - 1};
}

function activeCues(story, ms) {
  const caption = story.captions.findIndex(c => c.start <= ms && ms < c.end);
  const next = story.scenes.findIndex(scene => scene.start > ms);
  const scene = (next === -1 ? story.scenes.length : next) - 1;
  return {caption, scene, held: ms >= story.scenes[scene].end && ms < story.duration_ms};
}

function setTime(stories, gap) {
  return stories.reduce((ms, story, i) => ms + story.duration_ms + (i ? gap : 0), 0);
}

function draftState(data, raw) {
  const byID = new Map(data.stories.map(s => [s.id, s]));
  const fail = () => { throw new Error("Invalid local selection"); };
  if (raw.format !== data.format || raw.playlist_sha256 !== data.playlist_sha256 ||
      typeof raw.sampler?.title !== "string" || raw.sampler.title.length > 160 ||
      /[\x00-\x1f]/.test(raw.sampler.title) || !Array.isArray(raw.sampler.cues) ||
      raw.sampler.cues.length > byID.size || !Array.isArray(raw.bookmarks) ||
      new Set(raw.bookmarks).size !== raw.bookmarks.length ||
      raw.bookmarks.some(id => !byID.has(id))) fail();
  const sources = new Set();
  const selected = raw.sampler.cues.map(cue => {
    const s = byID.get(cue.id);
    if (!s || sources.has(s.source_story_id)) fail();
    sources.add(s.source_story_id);
    return s;
  });
  // Never restore file names, approval flags, notes or timing from imported JSON.
  const recipe = raw.sampler.suggestion === undefined ? null : checkRecipe(data, raw.sampler.suggestion);
  if (recipe?.minutes !== raw.sampler.target_minutes) fail();
  return {name: raw.sampler.title, saved: new Set(raw.bookmarks), selected, recipe};
}

function draftData(data, name, saved, selected, includeAssignments, recipe = null) {
  const draft = {
    format: data.format, playlist_sha256: data.playlist_sha256, bookmarks: [...saved],
    sampler: {title: name.trim() || "My playlist", status: "awaiting cue-sheet review",
              cues: selected.map(s => ({id: s.id, program_note: s.title}))}
  };
  if (recipe) {
    draft.sampler.suggestion = checkRecipe(data, recipe);
    draft.sampler.target_minutes = recipe.minutes;
  }
  if (includeAssignments) {
    draft.stories = data.stories.map(({id, theme_slugs, source_job_digest, adaptation_digest}) =>
      ({id, theme_slugs, source_job_digest, adaptation_digest}));
  }
  return draft;
}

function clock(ms, precise = false) {
  const seconds = Math.floor(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  const time = minutes + ":" + String(seconds % 60).padStart(2, "0");
  return precise ? time + "." + String(ms % 1000).padStart(3, "0") : time;
}
'''

CLIENT = LOGIC + r'''
const get = id => document.getElementById(id);
const data = JSON.parse(get("library-data").textContent);
const library = data.stories;
const searchIndex = new Map(library.map(s => [s, searchable(s, data.themes)]));
const key = "recovered-homes-library-v1:" + data.playlist_sha256;
const narrow = () => matchMedia("(max-width: 900px)").matches;
let saved = new Set(), selected = [], results = [], current = library[0], recipe = null;
let savedOnly = false, follow = true, toastTimer, memoryOnly = false;
let mode = "combined", visual = "balanced";
let position = 0, active = -1, scene = -1, run = null;
let audio = null, ready = false, playing = false, waiting = null, raf = 0, failed = false;

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}
function icon(id) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"), use = document.createElementNS(ns, "use");
  svg.setAttribute("class", "ico" + (id === "mark" ? " bookmark" : ""));
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + id);
  svg.append(use);
  return svg;
}
function label(btn, text) {
  btn.title = text;
  btn.setAttribute("aria-label", text);
}
function button(cls, text, fn, image) {
  const b = el("button", cls);
  if (image) b.append(icon(image));
  label(b, text);
  b.onclick = fn;
  return b;
}
function press(b, value) { b.setAttribute("aria-pressed", String(value)); }
function toast(text) {
  clearTimeout(toastTimer);
  get("toast").textContent = text;
  get("toast").hidden = false;
  toastTimer = setTimeout(() => get("toast").hidden = true, 4200);
}
function center(parent, child, force = false) {
  if (!child) return;
  const delta = child.getBoundingClientRect().top - parent.getBoundingClientRect().top;
  if (force || delta < 0 || delta + child.offsetHeight > parent.clientHeight)
    parent.scrollTop += delta - (parent.clientHeight - child.offsetHeight) / 2;
}
function updateNavigation() {
  const list = run || results;
  const i = list.indexOf(current);
  get("prev").disabled = i < 1;
  get("next").disabled = !list.length || i === list.length - 1;
  get("run-line").hidden = !run;
  if (run) get("run-text").textContent = "Playlist · " + (i + 1) + " of " + run.length;
}
function showMark(s, b) {
  press(b, saved.has(s.id));
  label(b, (saved.has(s.id) ? "Remove bookmark: " : "Bookmark: ") + s.title);
}
function mark(s, b) {
  if (!saved.delete(s.id)) saved.add(s.id);
  showMark(s, b);
  persist();
  if (savedOnly) renderList(false);
  else get("saved-count").textContent = saved.size;
}

function rowLabel(s, duration = true) {
  const copy = el("span", "item-copy"), sub = el("span", "item-sub");
  if (duration) sub.append(el("span", "mono", clock(s.duration_ms)), "·");
  sub.append(el("span", "ellipsis", data.themes[s.theme_slugs[0]]));
  copy.append(el("span", "item-title", s.title), sub);
  return copy;
}
function rowNumber(s, n) {
  const no = el("span", "number");
  if (s === current) no.append(icon("wave"));
  else no.textContent = String(n).padStart(3, "0");
  return no;
}
function renderList(resetScroll = true) {
  const term = fold(get("search").value), tag = get("theme").value, place = get("places").value;
  const list = get("results"), previous = list.scrollTop;
  const items = document.createDocumentFragment();
  results = [];
  for (const s of library) {
    if ((savedOnly && !saved.has(s.id)) || (tag && !s.theme_slugs.includes(tag)) ||
        (place && !s.places.includes(place))) continue;
    const {hit, cue} = findStory(searchIndex.get(s), term);
    if (!hit) continue;
    results.push(s);
    const item = el("div", "item" + (s === current ? " active" : ""));
    const ms = cue < 0 ? 0 : s.captions[cue].start;
    const open = button("item-open", s.title + (cue < 0 ? "" : " at " + clock(ms)), () => {
      selectStory(s, ms, playing);
      if (narrow()) get("title").closest(".cover").scrollIntoView({block: "start"});
    });
    if (s === current) open.setAttribute("aria-current", "true");
    const copy = rowLabel(s);
    if (cue >= 0) {
      const snippet = el("span", "match");
      const line = s.captions[cue].text;
      const rawTerm = get("search").value.trim();
      const offset = line.toLowerCase().indexOf(rawTerm.toLowerCase());
      snippet.append(el("span", "mono", clock(ms) + " "));
      if (offset >= 0) snippet.append(line.slice(0, offset),
        el("mark", "", line.slice(offset, offset + rawTerm.length)), line.slice(offset + rawTerm.length));
      else snippet.append(line);
      copy.append(snippet);
    }
    open.append(rowNumber(s, s.number), copy);
    const bookmark = button("icon-btn", "", () => mark(s, bookmark), "mark");
    showMark(s, bookmark);
    item.append(open, bookmark);
    items.append(item);
  }
  if (!results.length) {
    const empty = el("div", "empty", savedOnly && !saved.size ?
      "No bookmarks yet. Save a story using the bookmark beside its title." :
      "No matches. Try another word or remove a filter.");
    items.append(empty);
  }
  list.replaceChildren(items);
  list.scrollTop = resetScroll ? 0 : previous;
  get("count").textContent = results.length + " " + (results.length === 1 ? "story" : "stories");
  get("saved-count").textContent = saved.size;
  press(get("saved"), savedOnly);
  get("places").classList.toggle("active", !!place);
  get("theme").classList.toggle("active", !!tag);
  get("filterbar").hidden = !(savedOnly || place || tag || get("search").value);
  get("filtername").textContent = savedOnly ? "Bookmarks" : "Filtered stories";
  updateNavigation();
}

function resetFilters() {
  savedOnly = false;
  for (const name of ["search", "places", "theme"]) get(name).value = "";
  renderList();
}
function browse() {
  if (narrow()) get("catalog").scrollIntoView({block: "start"});
  get("search").focus({preventScroll: true});
}

function renderWave() {
  const wave = current.waves[mode].map((n,i) => {
    const h = Math.max(5, n * .92);
    return 'M' + (4*i) + ' ' + ((100-h)/2) + 'h2.55v' + h + 'h-2.55Z';
  }).join("");
  get("bars").setAttribute("d", wave);
  get("past").setAttribute("d", wave);
}
function displayScene(i) {
  scene = i;
  const c = current.scenes[i];
  get("prompt").textContent = c.prompts[visual];
  get("prompt").parentElement.scrollTop = 0;
  get("interval").textContent = clock(c.start) + " – " + clock(c.end);
  get("interval").title = clock(c.start, true) + " – " + clock(c.end, true);
  get("scene-counter").textContent = (i + 1) + " / " + current.scenes.length;
  get("back").disabled = !i;
  get("forward").disabled = i === current.scenes.length - 1;
  [...get("scenes").children].forEach((b, j) => b.setAttribute("aria-current", String(i === j)));
}
function followCue(force = true) {
  if (follow && active >= 0) center(get("transcript"), get("transcript").children[active], force);
}
function draw(ms) {
  const duration = current.duration_ms;
  position = Math.min(duration, Math.max(0, Math.floor(ms + .0001)));
  get("elapsed").textContent = clock(position);
  get("seek").value = position;
  get("seek").setAttribute("aria-valuetext", clock(position) + " of " + clock(duration));
  const x = 704 * position / duration;
  get("progress").setAttribute("width", x);
  get("needle").setAttribute("x", Math.min(702, x));
  const cues = activeCues(current, position);
  if (active !== cues.caption) {
    const rows = get("transcript").children;
    rows[active]?.removeAttribute("aria-current");
    active = cues.caption;
    rows[active]?.setAttribute("aria-current", "true");
    followCue(false);
  }
  if (scene !== cues.scene) displayScene(cues.scene);
  get("held").hidden = !cues.held;
}
function controls(on) {
  playing = on;
  get("play").replaceChildren(icon(on ? "pause" : "play"));
  label(get("play"), on ? "Pause" : "Play");
}
function cancelWait() {
  clearTimeout(waiting);
  waiting = null;
}
function halt() {
  cancelWait();
  cancelAnimationFrame(raf);
  controls(false);
  if (audio) audio.pause();
}
function fail(text) {
  halt();
  failed = true;
  get("message").hidden = false;
  get("message").textContent = text;
}
function finish() {
  if (!playing || waiting !== null) return;
  cancelAnimationFrame(raf);
  audio.pause();
  draw(current.duration_ms);
  const next = run?.[run.indexOf(current) + 1];
  if (!next) {
    halt();
    run = null;
    updateNavigation();
    return;
  }
  waiting = setTimeout(() => selectStory(next, 0, true, run), data.gap);
}
function tick() {
  cancelAnimationFrame(raf);
  if (!playing || !ready || waiting !== null) return;
  if (!audio.seeking) {
    const ms = audio.currentTime * 1000 - current.in_ms;
    if (ms >= current.duration_ms - .05) return finish();
    draw(ms);
  }
  raf = requestAnimationFrame(tick);
}
function begin() {
  if (failed) return loadTrack(position, true);
  if (position === current.duration_ms) {
    if (waiting !== null) return;
    seek(0);
  }
  controls(true);
  if (!ready) return;
  const a = audio;
  a.play().then(() => {
    if (a === audio && playing) tick();
  }).catch(() => {
    if (a !== audio || !playing || waiting !== null) return;
    halt();
    toast("Playback paused. Press Play to continue.");
  });
}
function seek(ms) {
  const at = Math.min(current.duration_ms, Math.max(ms, 0));
  const gap = waiting !== null;
  cancelWait();
  draw(at);
  if (at === current.duration_ms) {
    if (playing) finish();
    return;
  }
  if (ready) audio.currentTime = (current.in_ms + at) / 1000;
  if (gap && playing) begin();
}
function loadTrack(ms, resume) {
  halt();
  const old = audio;
  const a = audio = new Audio();
  if (old) {
    old.removeAttribute("src");
    old.load();
  }
  ready = failed = false;
  get("message").hidden = true;
  renderWave();
  draw(ms);
  controls(resume);
  a.preload = "metadata";
  updateVolume();
  a.onloadedmetadata = () => {
    if (audio !== a) return;
    if (!Number.isFinite(a.duration) || Math.abs(1000 * a.duration - data.duration) > 20)
      return fail("This audio does not match the .41 clock. Check the approved local files.");
    ready = true;
    a.currentTime = (current.in_ms + position) / 1000;
    if (playing) begin();
  };
  a.ontimeupdate = () => { if (audio === a && playing) tick(); };
  a.onended = () => { if (audio === a) finish(); };
  a.onpause = () => {
    if (a !== audio || !playing || !ready || !a.paused || waiting !== null) return;
    if (a.currentTime * 1000 >= current.in_ms + current.duration_ms - 30) finish();
    else halt();
  };
  a.onerror = () => {
    if (a === audio) fail("Audio unavailable. Keep the library in its original folder with the approved .41 WAVs.");
  };
  // End the media fragment at the narration boundary, independently of UI timers.
  a.src = data.tracks[mode] + "#t=" + current.in_ms / 1000 + "," +
      (current.in_ms + current.duration_ms) / 1000;
  a.load();
}
function updateVolume() {
  const quiet = get("mute").getAttribute("aria-pressed") === "true";
  audio.volume = Number(get("volume").value);
  audio.muted = quiet;
  get("mute").replaceChildren(icon(quiet || !audio.volume ? "muted" : "audio"));
  label(get("mute"), quiet || !audio.volume ? "Unmute" : "Mute");
}
function selectStory(s, ms = 0, resume = false, sequence = null) {
  run = sequence;
  current = s;
  scene = active = -1;
  get("title").textContent = s.title;
  get("story-no").textContent = "Story " + String(s.number).padStart(3, "0");
  get("location").hidden = !s.places.length;
  get("place").textContent = s.places.join(" · ");
  get("place").title = get("place").textContent;
  get("length").textContent = clock(s.duration_ms);
  get("seek").max = s.duration_ms;
  get("tags").replaceChildren(...s.theme_slugs.map(slug => {
    const b = button("tag", "Browse " + data.themes[slug], () => {
      resetFilters();
      get("theme").value = slug;
      renderList();
      if (narrow()) browse();
    });
    b.textContent = data.themes[slug];
    return b;
  }));
  get("transcript").replaceChildren(...s.captions.map(c => {
    const b = button("cue", clock(c.start, true) + " " + c.text, () => seek(c.start));
    b.append(el("span", "mono", clock(c.start)), el("span", "", c.text));
    return b;
  }));
  get("transcript").scrollTop = 0;
  get("scenes").replaceChildren(...s.scenes.map((c, i) => {
    const b = button("", "Scene " + (i + 1) + " · " + clock(c.start, true), () => seek(c.start));
    b.style.flexGrow = (s.scenes[i+1]?.start ?? s.duration_ms) - c.start;
    return b;
  }));
  renderList(false);
  center(get("results"),get("results").querySelector(".active"));
  updateSet();
  loadTrack(ms, resume);
  followCue();
}
function step(dir) {
  const list = run || results;
  const next = list[list.indexOf(current) + dir];
  if (next) selectStory(next, 0, playing, run);
}
function choose(id, callback) {
  const buttons = [...get(id).children];
  buttons.forEach(b => b.onclick = () => {
    if (b.getAttribute("aria-pressed") === "true") return;
    buttons.forEach(n => press(n, n === b));
    callback(b.dataset.mode);
  });
}

// Store IDs only in browser storage. Portable drafts carry the existing index
// assignments so the offline review builder can independently re-check them.
function persist() {
  try {
    localStorage.setItem(key, JSON.stringify(draftData(data, get("set-name").value, saved, selected, false, recipe)));
    memoryOnly = false;
  } catch {
    if (!memoryOnly) toast("Browser storage unavailable. Save a draft before closing.");
    memoryOnly = true;
  }
}
function restore(raw) {
  const state = draftState(data, raw);
  saved = state.saved;
  selected = state.selected;
  recipe = state.recipe;
  get("set-name").value = state.name;
}
function updateSet() {
  get("set-count").textContent = selected.length;
  const found = selected.find(s => s.source_story_id === current.source_story_id);
  const included = found === current;
  const btn = get("add");
  press(btn, included);
  const conflict = found && !included;
  btn.disabled = !!conflict;
  const action = conflict ? "Source in playlist" : included ? "In playlist" : "Add to playlist";
  btn.replaceChildren(icon(found ? "tick" : "add"), el("span", "play-label", action));
  label(btn, conflict ? "Same archive source as " + found.title :
        included ? "Remove from playlist" : "Add to playlist");
}
function queueView() {
  const total = setTime(selected, data.gap);
  const maximum = recipe ? recipe.minutes * 60000 : data.maximum;
  get("set-total").textContent = selected.length + (selected.length === 1 ? " story" : " stories") +
    " · " + clock(total, true);
  get("set-status").textContent = !selected.length ? "Choose stories to build a set." :
    total < data.minimum ? clock(data.minimum - total, true) + " short of the 10-minute sampler minimum." :
    total > maximum ? clock(total - maximum, true) + " over the " + maximum / 60000 + "-minute limit." :
    "Within the 10–" + maximum / 60000 + " minute range. Ready for cue-sheet review.";
  get("recipe-label").textContent = recipe ? "Starting mix: " + (data.themes[recipe.theme] || "All themes") +
    " · " + recipe.minutes + " min · seed " + recipe.seed : "";
  get("start-set").disabled = !selected.length;
  const queue = get("queue");
  queue.replaceChildren(...selected.map((s, i) => {
    const row = el("div", "queue-row flex" + (s === current ? " active" : ""));
    const jump = button("item-open", "Cue " + s.title, () => {
      get("drawer").close();
      selectStory(s, 0, false);
    });
    jump.append(rowNumber(s, i+1), rowLabel(s));
    const move = step => {
      const other = i + step;
      [selected[i], selected[other]] = [selected[other], selected[i]];
      editSet();
      queue.children[other].querySelector(".item-open").focus();
    };
    const up = button("icon-btn", "Move up: " + s.title, () => move(-1), "up");
    up.disabled = !i;
    const down = button("icon-btn", "Move down: " + s.title, () => move(1), "down");
    down.disabled = i === selected.length - 1;
    const remove = button("icon-btn", "Remove: " + s.title, () => {
      selected.splice(i, 1);
      editSet();
    }, "close");
    row.append(jump, up, down, remove);
    return row;
  }));
  if (!selected.length) queue.append(el("p", "empty",
    "Use the + button on a story to add it here. You can save a draft of just your bookmarks, too."));
  get("notice").textContent = memoryOnly ? "This browser is not storing changes. Save a draft." : "";
}
function editSet() {
  if (run) { halt(); run = null; updateNavigation(); }
  updateSet();
  persist();
  if (get("drawer").open) queueView();
}
function saveDraft() {
  const draft = draftData(data, get("set-name").value, saved, selected, true, recipe);
  const blob = new Blob([JSON.stringify(draft, null, 2)], {type:"application/json"});
  const url = URL.createObjectURL(blob);
  const link = el("a");
  link.href = url;
  link.download = "recovered-homes-" + fold(draft.sampler.title).replace(/ /g, "-").slice(0,64) + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  get("notice").textContent = "Private JSON draft requested. No audio, prompts or approvals are exported.";
}
async function loadDraft() {
  const input = get("load-file"), file = input.files[0];
  input.value = "";
  if (!file) return;
  try {
    if (file.size > 1048576) throw new Error();
    restore(JSON.parse(await file.text()));
    resetFilters();
    editSet();
    get("notice").textContent = "Loaded playlist and bookmarks for this edition.";
  } catch {
    get("notice").textContent = "Invalid draft, duplicate source or wrong edition. No selection changed.";
  }
}

let proposed = [], suggestion = null;
function previewMix() {
  const theme = get("mix-theme").value, fill = get("mix-fill");
  const minutes = get("minutes").valueAsNumber, seed = get("mix-seed").valueAsNumber;
  const use = get("use-mix"), list = get("mix-list");
  fill.disabled = !theme;
  if (!theme) fill.checked = false;
  for (const b of get("length-options").children) press(b, Number(b.textContent) === minutes);
  use.disabled = true;
  list.replaceChildren();
  proposed = [];
  suggestion = null;
  if (!get("minutes").validity.valid || !get("mix-seed").validity.valid) {
    get("mix-total").textContent = "Check the settings";
    get("mix-detail").textContent = "Use 15–180 whole minutes and a seed from 0 to 999999999.";
    return;
  }
  suggestion = {minutes, theme, seed, fill: fill.checked};
  proposed = curate(data, suggestion);
  const total = setTime(proposed, data.gap), spare = minutes * 60000 - total;
  const matched = proposed.filter(s => s.theme_slugs.includes(theme)).length;
  const summary = theme ? matched + " on theme · " + (proposed.length - matched) + " other" :
    new Set(proposed.flatMap(s => s.theme_slugs)).size + " themes";
  get("mix-total").textContent = proposed.length + (proposed.length === 1 ? " story" : " stories") +
    " · " + clock(total, true);
  get("mix-detail").textContent = summary + " · " + (spare ? clock(spare, true) + " unfilled" : "Exact fit") +
    (total < data.minimum ? ". Listening only: rehearsal needs 10 minutes." : "");
  use.disabled = !proposed.length;
  let at = 0;
  for (const story of proposed) {
    const row = el("li", "flex");
    const copy = rowLabel(story, false);
    copy.querySelector(".ellipsis").textContent = story.theme_slugs.map(k => data.themes[k]).join(" · ");
    row.append(el("span", "mono muted", clock(at)), copy, el("span", "mono", clock(story.duration_ms)));
    list.append(row);
    at += story.duration_ms + data.gap;
  }
  list.scrollTop = 0;
}

for (const [slug, name] of Object.entries(data.themes).sort((a,b) => a[1].localeCompare(b[1]))) {
  get("theme").add(new Option(name, slug));
  const count = library.filter(s => s.theme_slugs.includes(slug)).length;
  if (count) get("mix-theme").add(new Option(name + " (" + count + ")", slug));
}
for (const place of [...new Set(library.flatMap(s => s.places))].sort((a,b) => a.localeCompare(b))) {
  get("places").add(new Option(place, place));
}
get("library-runtime").textContent = Math.floor(data.duration / 3600000) + "h " +
  Math.floor(data.duration / 60000) % 60 + "m of audio";
get("browse").onclick = browse;
get("saved").onclick = () => {
  savedOnly = !savedOnly;
  renderList();
  if (narrow()) get("catalog").scrollIntoView();
};
get("search").oninput = () => renderList();
get("theme").onchange = get("places").onchange = () => renderList();
get("reset").onclick = resetFilters;
get("play").onclick = () => playing ? halt() : begin();
get("seek").oninput = event => seek(Number(event.target.value));
get("prev").onclick = () => step(-1);
get("next").onclick = () => step(1);
get("back").onclick = () => seek(current.scenes[scene-1].start);
get("forward").onclick = () => seek(current.scenes[scene+1].start);
get("scene-replay").onclick = () => seek(current.scenes[scene].start);
get("follow").onclick = () => {
  follow = !follow;
  press(get("follow"), follow);
  followCue();
};
choose("mix", next => {
  mode = next;
  if (waiting === null) loadTrack(position, playing);
  else renderWave();
});
choose("path", next => { visual = next; displayScene(scene); });
get("mute").onclick = () => {
  if (!Number(get("volume").value)) {
    get("volume").value = 1;
    press(get("mute"), false);
  } else press(get("mute"), !audio.muted);
  updateVolume();
};
get("volume").oninput = () => { press(get("mute"), false); updateVolume(); };
get("playlist").onclick = () => { queueView(); get("drawer").showModal(); };
function freshSeed() {
  return Math.floor(Math.random() * 1000000000);
}
function openCurator() {
  get("minutes").max = data.maxMinutes;
  get("minutes").value = recipe?.minutes ?? 15;
  get("mix-theme").value = recipe?.theme ?? get("theme").value;
  get("mix-fill").checked = recipe?.fill ?? false;
  get("mix-seed").value = recipe?.seed ?? freshSeed();
  get("mix-note").textContent = selected.length ?
    "Using this mix replaces the current playlist. Save your draft first to keep it." :
    "Preview only. You can reorder stories and save a private draft after choosing a mix.";
  get("use-mix").textContent = selected.length ? "Replace playlist" : "Use this playlist";
  previewMix();
  get("curator").showModal();
  get("mix-theme").focus();
}
get("curate").onclick = get("remix").onclick = openCurator;
get("mix-close").onclick = () => get("curator").close();
get("minutes").oninput = get("mix-seed").oninput = previewMix;
get("mix-theme").onchange = get("mix-fill").onchange = previewMix;
for (const b of get("length-options").children) b.onclick = () => {
  get("minutes").value = b.textContent;
  previewMix();
};
get("another").onclick = () => {
  get("mix-seed").value = freshSeed();
  previewMix();
};
get("use-mix").onclick = () => {
  if (!suggestion || !proposed.length) return;
  selected = proposed.slice();
  recipe = suggestion;
  get("set-name").value = (data.themes[recipe.theme] || "Recovered Homes") + " · " +
    recipe.minutes + " min · " + recipe.seed;
  get("curator").close();
  editSet();
  if (!get("drawer").open) get("playlist").click();
  get("queue").scrollTop = 0;
};
get("close").onclick = () => get("drawer").close();
get("set-name").oninput = persist;
get("start-set").onclick = () => {
  get("drawer").close();
  selectStory(selected[0], 0, true, selected.slice());
  if (narrow()) get("title").closest(".cover").scrollIntoView();
};
get("end-set").onclick = () => { halt(); run = null; updateNavigation(); };
get("add").onclick = () => {
  const i = selected.indexOf(current);
  if (i >= 0) selected.splice(i, 1);
  else if (!selected.some(s => s.source_story_id === current.source_story_id)) selected.push(current);
  editSet();
};
get("export").onclick = saveDraft;
get("import").onclick = () => get("load-file").click();
get("load-file").onchange = loadDraft;
document.addEventListener("keydown", event => {
  if (get("curator").open) return;
  if (event.ctrlKey || event.metaKey || event.altKey || get("drawer").open ||
      event.target.matches("input,select,textarea")) return;
  if (event.key === "/") { event.preventDefault(); browse(); }
  if (event.key === " " && !event.target.closest("button")) {
    event.preventDefault();
    if (!event.repeat) get("play").click();
  }
});
get("seek").onkeydown = event => {
  if (["ArrowLeft","ArrowRight"].includes(event.key)) {
    event.preventDefault();
    seek(position + (event.key === "ArrowRight" ? 5000 : -5000));
  }
};
try {
  const stored = localStorage.getItem(key);
  if (stored) restore(JSON.parse(stored));
} catch {
  toast("Saved choices unavailable. You can still load a private draft.");
}
selectStory(library[0]);
'''
