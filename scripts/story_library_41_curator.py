"""Seeded, offline playlist design for the private .41 library."""

CURATOR = r'''
function checkRecipe(data, recipe) {
  const {minutes, theme, fill, seed} = recipe;
  if (!Number.isInteger(minutes) || minutes < data.maximum / 60000 || minutes > data.maxMinutes ||
      typeof theme !== "string" || (theme !== "" && !Object.hasOwn(data.themes, theme)) ||
      typeof fill !== "boolean" || !Number.isInteger(seed) || seed < 0 || seed > 999999999) {
    throw new Error("Invalid playlist options");
  }
  return {minutes, theme, fill, seed};
}

function seeded(seed) {
  // Mulberry32. No browser state or current playback position enters the draw.
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let x = Math.imul(seed ^ seed >>> 15, 1 | seed);
    x ^= x + Math.imul(x ^ x >>> 7, 61 | x);
    return ((x ^ x >>> 14) >>> 0) / 4294967296;
  };
}

function shuffled(items, random) {
  const copy = items.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

// Bit n is set if this prefix can fill exactly n clock ticks. Each source
// contributes zero or ONE of its recordings: alternatives read the same prefix.
function fitStories(pool, budget, gap) {
  if (!pool.length || budget <= 0) return [];
  const groups = new Map();
  const gcd = (a, b) => b ? gcd(b, a % b) : a;
  let tick = 0;
  for (const s of pool) {
    if (!groups.has(s.source_story_id)) groups.set(s.source_story_id, []);
    groups.get(s.source_story_id).push(s);
    tick = gcd(tick, s.duration_ms + gap);
  }
  // Charge one gap per story, credit the final gap just once at the call site.
  const cost = s => (s.duration_ms + gap) / tick;
  const cap = Math.floor(budget / tick);
  const mask = (1n << BigInt(cap + 1)) - 1n;
  const options = [...groups.values()];
  const reachable = [1n];
  for (const group of options) {
    const before = reachable[reachable.length - 1];
    let after = before;
    for (const s of group) after |= before << BigInt(cost(s));
    reachable.push(after & mask);
  }
  let left = reachable[options.length].toString(2).length - 1;
  const result = [];
  for (let i = options.length - 1; i >= 0 && left; i--) {
    const possible = n => n >= 0 && (reachable[i] & (1n << BigInt(n))) !== 0n;
    if (possible(left)) continue;
    const pick = options[i].find(s => possible(left - cost(s)));
    result.push(pick);
    left -= cost(pick);
  }
  return result;
}

function variety(s, last) {
  if (!last) return 0;
  const a = s.performance, b = last.performance;
  const cadence = x => x.duration_ms / x.scenes.length;
  const speechRate = x => x.captions.reduce((n, c) => n + c.text.split(/\s+/).length, 0) * 60000 / x.duration_ms;
  return (s.theme_slugs[0] !== last.theme_slugs[0] ? 1 : 0)
    - (s.places.some(p => last.places.includes(p)) ? 3 : 0)
    + (a.energy !== b.energy ? 1 : 0) + (a.pace !== b.pace ? 0.5 : 0)
    + Math.min(1, Math.abs(a.intensity - b.intensity) / 10)
    + Math.min(1, Math.abs(speechRate(s) - speechRate(last)) / 40)
    + Math.min(1, Math.abs(cadence(s) - cadence(last)) / 10000);
}

function curate(data, options) {
  const {minutes, theme, fill, seed} = checkRecipe(data, options);
  const random = seeded(seed);
  const pool = shuffled(data.stories, random);
  const matches = s => !theme || s.theme_slugs.includes(theme);
  const limit = minutes * 60000;
  const focus = fitStories(pool.filter(matches), limit + data.gap, data.gap);
  const others = [];
  if (focus.length && theme && fill) {
    const used = new Set(focus.map(s => s.source_story_id));
    const related = new Set(focus.flatMap(s => s.theme_slugs));
    const rest = pool.filter(s => !matches(s) && !used.has(s.source_story_id));
    const rank = s => Number(s.theme_slugs.some(t => related.has(t)));
    rest.sort((a, b) => rank(b) - rank(a));
    others.push(...fitStories(rest, limit - setTime(focus, data.gap), data.gap));
  }
  // Space the theme anchors across the program, starting with a direct match.
  const result = [], count = focus.length + others.length, anchors = focus.length;
  for (let i = 0; i < count; i++) {
    const group = (anchors - focus.length) * count <= i * anchors ? focus : others;
    const last = result[result.length - 1];
    let best = -Infinity, pick = 0;
    group.forEach((s, j) => {
      const score = variety(s, last) + 2 * random();
      if (score > best) { best = score; pick = j; }
    });
    result.push(group.splice(pick, 1)[0]);
  }
  return result;
}
'''
