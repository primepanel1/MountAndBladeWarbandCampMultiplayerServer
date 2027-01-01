import { Renderer, Camera, mat } from "./gl.js";

const WORDS = {
  tr: {
    items: "Eşyalar", troops: "Askerler", buildings: "Binalar", props: "Objeler", plants: "Bitkiler", icons: "Harita simgeleri", actions: "Animasyonlar", meshes: "Tüm modeller",
    all: "Hepsi", search: "Ara: isim veya kimlik", found: n => `${n} sonuç`, none: "Bu aramaya uyan bir şey yok.", loading: "Yükleniyor…", empty: "Bu modelin çizilecek bir parçası yok.",
    horse: "Binek", onehand: "Tek el", twohand: "Çift el", polearm: "Mızrak", arrows: "Ok", bolts: "Arbalet oku", shield: "Kalkan", bow: "Yay", crossbow: "Arbalet", thrown: "Fırlatma", goods: "Mal", head: "Kask", body: "Zırh", foot: "Çizme", hand: "Eldiven", book: "Kitap", other: "Diğer", animal: "Hayvan", pistol: "Tabanca", musket: "Tüfek", bullets: "Mermi",
    hero: "Karakter", soldier: "Asker", woman: "Kadın", castle: "Kale", town: "Şehir", village: "Köy", inside: "İç mekân", banner: "Sancak", siege: "Kuşatma", furniture: "Eşya", nature: "Doğa",
    grass: "Ot", bush: "Çalı", tree: "Ağaç", rock: "Kaya", place: "Yerleşim", figure: "Figür", life: "Günlük", walk: "Yürüme", attack: "Saldırı", defend: "Savunma", death: "Ölüm", ride: "Binicilik", mod: "Modun", game: "Oyunun",
    alone: "Tek başına", man: "Erkekte", female: "Kadında", turn: "Kendi dönsün", wire: "Tel kafes", textures: "Kaplama", grid: "Izgara", back: "Arka plan", fit: "Ortala", save: "Resmi kaydet", play: "Oynat", pause: "Durdur", rest: "Hareketsiz", sides: "Bütün taraflar", language: "Dil: Türkçe",
    stats: "Özellikler", worn: "Giydikleri", again: "Başka kıyafet dene", used: "Kullananlar", parts: "Parçalar", info: "Bilgi", faction: "Taraf", level: "Seviye", points: "nokta", faces: "üçgen", package: "Paket", more: n => `${n} tane daha göster`,
    charge: "Çarpma", turning: "Manevra", size: "Boy", price: "Fiyat", weight: "Ağırlık", abundance: "Bulunurluk", headarmor: "Kafa zırhı", bodyarmor: "Gövde zırhı", legarmor: "Bacak zırhı", difficulty: "Gereken", hp: "Dayanıklılık", speed: "Hız", missile_speed: "Atış hızı", reach: "Uzunluk", ammo: "Adet", thrust: "Saplama", swing: "Savurma", cut: "kesme", pierce: "delme", blunt: "ezme",
  },
  en: {
    items: "Items", troops: "Troops", buildings: "Buildings", props: "Props", plants: "Plants", icons: "Map icons", actions: "Animations", meshes: "All models",
    all: "All", search: "Search by name or id", found: n => `${n} found`, none: "Nothing matches this search.", loading: "Loading…", empty: "This model has nothing to draw.",
    horse: "Horse", onehand: "One-handed", twohand: "Two-handed", polearm: "Polearm", arrows: "Arrows", bolts: "Bolts", shield: "Shield", bow: "Bow", crossbow: "Crossbow", thrown: "Thrown", goods: "Goods", head: "Helmet", body: "Armour", foot: "Boots", hand: "Gloves", book: "Book", other: "Other", animal: "Animal", pistol: "Pistol", musket: "Musket", bullets: "Bullets",
    hero: "Character", soldier: "Soldier", woman: "Woman", castle: "Castle", town: "Town", village: "Village", inside: "Interior", banner: "Banner", siege: "Siege", furniture: "Furniture", nature: "Nature",
    grass: "Grass", bush: "Bush", tree: "Tree", rock: "Rock", place: "Settlement", figure: "Figure", life: "Daily life", walk: "Movement", attack: "Attack", defend: "Defence", death: "Death", ride: "Riding", mod: "Of the mod", game: "Of the game",
    alone: "Alone", man: "On a man", female: "On a woman", turn: "Turn by itself", wire: "Wireframe", textures: "Textures", grid: "Grid", back: "Background", fit: "Centre", save: "Save picture", play: "Play", pause: "Pause", rest: "Still", sides: "All factions", language: "Language: English",
    stats: "Stats", worn: "Equipment", again: "Try another outfit", used: "Used by", parts: "Parts", info: "About", faction: "Faction", level: "Level", points: "points", faces: "triangles", package: "Package", more: n => `Show ${n} more`,
    charge: "Charge", turning: "Manoeuvre", size: "Size", price: "Price", weight: "Weight", abundance: "Abundance", headarmor: "Head armour", bodyarmor: "Body armour", legarmor: "Leg armour", difficulty: "Needs", hp: "Hit points", speed: "Speed", missile_speed: "Shot speed", reach: "Reach", ammo: "Amount", thrust: "Thrust", swing: "Swing", cut: "cut", pierce: "pierce", blunt: "blunt",
  },
};
const ICONS = {
  turn: "M20 12a8 8 0 11-3-6.2M20 3v4h-4", wire: "M12 3l9 16H3zM12 3v16M7.5 11h9", textures: "M4 4h16v16H4zM4 15l5-5 5 5 2-2 4 4M15 8h.1", grid: "M3 9h18M3 15h18M9 3v18M15 3v18", back: "M12 3a9 9 0 100 18zM12 3a9 9 0 010 18",
  fit: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", save: "M12 4v11M7 11l5 5 5-5M4 20h16", play: "M8 5l11 7-11 7z", pause: "M8 5v14M16 5v14",
};
const STATS = { head: ["headarmor", 80], body: ["bodyarmor", 80], leg: ["legarmor", 50], swing: ["swing", 70], thrust: ["thrust", 60], speed: ["speed", 130], reach: ["reach", 250], missile_speed: ["missile_speed", 100], hp: ["hp", 700] };
const HORSE = { thrust: "charge", missile_speed: "turning", reach: "size" };
const $ = id => document.getElementById(id);
const el = (tag, more = {}, ...inside) => { const e = Object.assign(document.createElement(tag), more); e.append(...inside.filter(Boolean)); return e; };
const icon = name => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.innerHTML = `<path d="${ICONS[name]}"/>`; return s; };
const store = { get: (k, d) => { try { return JSON.parse(localStorage.getItem("assets." + k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem("assets." + k, JSON.stringify(v)); } catch { } } };

let lang = store.get("lang", "tr"), module = "", lists = {}, kind = "items", type = "", side = "", current = null, scene = null, asked = 0;
const look = { textured: true, grid: true, floor: true, shadow: true, wire: false, turn: false, back: "light", ...store.get("view", {}) };
const motion = { on: true, at: 0, speed: 1, clip: null, action: null, variant: 0 };
const t = w => WORDS[lang][w] ?? w;
const title = row => (lang === "tr" && row[2]) || row[1] || row[0];
const rowOf = (k, id) => lists[k]?.index.get(id);

// ---- the server
const query = o => new URLSearchParams({ m: module, ...o }).toString();
async function json(path, o = {}) { const r = await fetch(`/api/${path}?${query(o)}`); if (!r.ok) throw new Error(await r.text()); return r.json(); }
async function bytes(path, o) { const r = await fetch(`/${path}?${query(o)}`); if (!r.ok) throw new Error(await r.text()); return r.arrayBuffer(); }

const render = new Renderer($("view")), camera = new Camera();
// Things on the graphics card, the long unused ones thrown away.
class Shelf {
  constructor(limit, make) { this.limit = limit; this.make = make; this.things = new Map(); }
  get(key) {
    let p = this.things.get(key);
    this.things.delete(key);
    if (!p) { p = this.make(JSON.parse(key)); p.catch(() => this.things.delete(key)); }
    this.things.set(key, p);
    return p;
  }
  tidy(keep) {
    for (const [key, p] of this.things) {
      if (this.things.size <= this.limit) break;
      if (keep.has(key)) continue;
      this.things.delete(key); p.then(x => x.free?.(), () => { });
    }
  }
  clear() { for (const p of this.things.values()) p.then(x => x.free?.(), () => { }); this.things.clear(); }
}
const shapes = new Shelf(500, async o => render.geometry(await bytes("geometry", o)));
const images = new Shelf(260, async o => render.texture(await bytes("texture", o)));
const clips = new Shelf(60, async o => {
  const raw = await bytes("motion", o), h = new DataView(raw), frames = h.getUint32(0, true), bones = h.getUint32(4, true);
  return { frames, bones, data: new Float32Array(raw, 8) };
});
const skeletons = new Shelf(8, async o => { const s = await json("skeleton", o); s.rest = s.rest.map(m => new Float32Array(m)); s.back = s.back.map(m => new Float32Array(m)); return s; });

async function build(model, limit = 0) {
  const keys = [];
  const shelf = (s, o) => { const k = JSON.stringify(o); keys.push(k); return s.get(k).catch(() => null); };
  const s = { parts: model.parts, up: model.up, keys, skeleton: model.skeleton };
  const waits = model.parts.map(async p => {
    const [shape, image, relief] = await Promise.all([
      shelf(shapes, { mesh: p.mesh, frame: p.frame ?? -1, face: p.face ?? "" }),
      p.texture && shelf(images, { name: p.texture, limit }), p.bump && !limit && shelf(images, { name: p.bump, limit })]);
    Object.assign(p, { shape, image, relief });
  });
  if (model.skeleton) waits.push(skeletons.get(JSON.stringify({ name: model.skeleton })).then(k => { s.rest = k.rest; s.back = k.back; s.bones = k.rest; }));
  await Promise.all(waits);
  return s;
}
function pose(s, clip, at) {
  const f = Math.max(0, Math.min(clip.frames - 1, at)), a = Math.floor(f), b = Math.min(clip.frames - 1, a + 1), k = f - a, n = clip.bones * 16;
  s.bones = Array.from({ length: clip.bones }, (_, i) => {
    const m = new Float32Array(16);
    for (let j = 0; j < 16; j++) m[j] = clip.data[a * n + i * 16 + j] * (1 - k) + clip.data[b * n + i * 16 + j] * k;
    return m;
  });
}
function frame(s) { s.box = render.box(s); s.ground = s.skeleton && s.bones && s.parts.some(p => p.rigged) ? Math.min(0, s.box[0][2]) : s.box[0][2]; }

// ---- small pictures, one after the other and only for what is in sight
const pictures = new Map(), waiting = [];
let busy = false;
const SIDE = 192;
async function picture(k, id) {
  const model = await json("model", { kind: k, id });
  const s = await build(model, 256), cam = new Camera();
  if (model.action) {
    const part = lists.actions.parts?.[model.action] ?? model.info.parts?.[0] ?? null, clip = part && await motionOf(part).catch(() => null);
    if (clip) pose(s, clip, k === "actions" ? clip.frames * .5 : 0);
  }
  s.lean = true; frame(s);
  if (k === "items" && model.skeleton !== "skel_horse") { cam.turn = model.up ? -1.25 : 1.05; cam.tilt = .12; }
  if (k === "buildings" || k === "icons") { cam.turn = -.95; cam.tilt = .35; }
  if (k === "troops") { const [low, high] = s.box; low[2] = high[2] - (high[2] - low[2]) * .62; }
  cam.fit(s.box, 1, 1.05);
  const data = render.picture(s, cam, { textured: true, shadow: false }, SIDE);
  for (const shelf of [shapes, images]) shelf.tidy(new Set([...(scene?.keys ?? []), ...s.keys]));
  return data;
}
const motionOf = part => clips.get(JSON.stringify({ name: part[0], first: part[1], last: part[2] }));
async function work() {
  if (busy) return;
  busy = true;
  while (waiting.length) {
    const job = waiting.pop(), key = module + "|" + job.key;
    if (!job.canvas.isConnected) { job.canvas.asked = false; continue; }
    try {
      if (!pictures.has(key)) { const made = await picture(job.kind, job.id); if (!key.startsWith(module + "|")) continue; pictures.set(key, made); if (pictures.size > 2500) pictures.delete(pictures.keys().next().value); }
      const c = job.canvas.getContext("2d");
      c.canvas.width = c.canvas.height = SIDE; c.putImageData(pictures.get(key), 0, 0);
    } catch (e) { console.warn("picture", job.key, e.message); }
    await new Promise(r => setTimeout(r));
  }
  busy = false;
}
const sight = new IntersectionObserver(seen => {
  for (const s of seen) if (s.isIntersecting && !s.target.asked) { s.target.asked = true; waiting.unshift({ canvas: s.target, kind: s.target.dataset.kind, id: s.target.dataset.id, key: s.target.dataset.kind + "|" + s.target.dataset.id }); }
  work();
}, { rootMargin: "200px" });
function small(k, id) { const c = el("canvas", { width: 1, height: 1 }); c.dataset.kind = k; c.dataset.id = id; sight.observe(c); return c; }

// ---- the list
function drawRail() {
  $("kinds").replaceChildren(...Object.keys(WORDS.tr).slice(0, 8).map(k => {
    const b = el("button", { title: t(k), onclick: () => { kind = k; type = side = ""; $("search").value = ""; drawRail(); drawList(); } }, el("span", { textContent: t(k) }), el("small", { textContent: lists[k]?.length ?? "" }));
    b.setAttribute("aria-pressed", k === kind); return b;
  }));
  $("kinds").querySelector("[aria-pressed=true]").scrollIntoView({ block: "nearest", inline: "nearest" });
  $("lang").textContent = lang.toUpperCase(); $("lang").title = t("language"); $("lang").setAttribute("aria-label", t("language"));
  $("search").placeholder = t("search"); document.documentElement.lang = lang;
}
const plain = s => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ı/g, "i");
function drawList() {
  const rows = lists[kind] ?? [], kinds = [...new Set(rows.map(r => r[3]))];
  // troops are also chosen by faction
  const factions = kind === "troops" ? [...new Set(rows.map(r => r[4]))].filter(f => f && rows.filter(r => r[4] === f).length > 5) : [];
  const chip = (value, name) => { const b = el("button", { textContent: name, onclick: () => { type = value; drawList(); } }); b.setAttribute("aria-pressed", type === value); return b; };
  $("chips").replaceChildren(...(kinds.length > 1 ? [chip("", t("all")), ...kinds.map(k => chip(k, t(k)))] : []));
  $("faction").hidden = !factions.length; $("faction").setAttribute("aria-label", t("faction"));
  $("faction").replaceChildren(el("option", { value: "", textContent: t("sides") }), ...factions.map(f => el("option", { value: f, textContent: rows.find(r => r[4] === f).sides[lang === "tr" ? 1 : 0] }))); $("faction").value = side;
  const words = plain($("search").value.trim()).split(/\s+/).filter(Boolean);
  const shown = rows.filter(r => (!type || r[3] === type) && (!side || r[4] === side) && words.every(w => r.text.includes(w)));
  $("count").textContent = t("found")(shown.length);
  waiting.length = 0;
  $("grid").replaceChildren(...shown.map(r => {
    const b = el("button", { className: "card", title: r[0], onclick: () => show(kind, r[0]) }, small(kind, r[0]), el("span", { textContent: title(r) }));
    b.dataset.id = r[0]; if (current?.kind === kind && current.id === r[0]) b.setAttribute("aria-current", "true"); return b;
  }), ...(shown.length ? [] : [el("p", { textContent: t("none") })]));
  $("grid").scrollTop = 0;
}

// ---- the thing in the middle
function note(text) { $("note").hidden = !text; $("note").textContent = text || ""; }
async function show(k, id, more = {}) {
  const mine = ++asked, fresh = !current || current.kind !== k || current.id !== id, row = rowOf(k, id);
  current = { kind: k, id, worn: 0, skin: 0, dice: 0, ...(fresh ? {} : current), ...more };
  for (const c of $("grid").children) c.toggleAttribute("aria-current", false), c.dataset.id === id && k === kind && c.setAttribute("aria-current", "true");
  $("title").firstElementChild.textContent = row ? title(row) : id; $("title").firstElementChild.lang = lang === "tr" && row?.[2] ? "tr" : "en"; $("title").lastElementChild.textContent = id;
  const slow = setTimeout(() => note(t("loading")), 250);
  try {
    const model = await json("model", { kind: k, id, worn: current.worn, skin: current.skin, dice: current.dice }), next = await build(model);
    if (mine !== asked) return;
    const keepMotion = !fresh && scene?.skeleton === next.skeleton && motion.action;
    Object.assign(next, { model }); frame(next);
    scene = next;
    if (!keepMotion) { motion.action = model.action || ""; motion.variant = 0; motion.at = 0; }
    await setMotion(keepMotion);
    if (mine !== asked) return;
    drawDetails(model); drawWear(model); note(model.parts.some(p => p.shape?.corners) ? "" : t("empty"));
    if (fresh || more.worn !== undefined) { aim(k, model); }
    for (const shelf of [shapes, images]) shelf.tidy(new Set(scene.keys));
    store.set("last", [k, id]);
  } catch (e) { if (mine === asked) note(e.message); } finally { clearTimeout(slow); }
}
function aim(k, model) {
  const house = k === "buildings" || k === "icons" || k === "props";
  camera.turn = model.up ? -1.25 : house ? -.95 : 1.15; camera.tilt = house ? .32 : .12; fit();
}
function fit() { if (scene) { frame(scene); const c = $("view"); camera.fit(scene.box, c.clientWidth / c.clientHeight, motion.clip || !$("timeline").hidden ? 1.12 : 1.15); } }
async function setMotion() {
  const moving = scene.skeleton && scene.parts.some(p => p.rigged), all = lists.actions.parts, horse = scene.skeleton === "skel_horse";
  $("timeline").hidden = !moving;
  motion.clip = null; scene.bones = scene.rest;
  if (moving) {
    const names = lists.actions.filter(r => (r[3] === "horse") === horse);
    $("action").replaceChildren(el("option", { value: "", textContent: t("rest") }), ...names.map(r => el("option", { value: r[0], textContent: r[1] })));
    if (motion.action && !all[motion.action]) motion.action = names[0]?.[0] ?? "";
    $("action").value = motion.action;
    const parts = all[motion.action + "|all"] ?? [];
    $("variant").hidden = parts.length < 2;
    $("variant").replaceChildren(...parts.map((_, i) => el("option", { value: i, textContent: `${i + 1}/${parts.length}` })));
    motion.variant = Math.min(motion.variant, Math.max(0, parts.length - 1)); $("variant").value = motion.variant;
    const part = parts[motion.variant], s = scene;
    if (part) { const clip = await motionOf(part); if (s === scene) { motion.clip = clip; motion.seconds = part[3]; pose(scene, clip, motion.at * (clip.frames - 1)); } }
  }
  frame(scene); drawPlay();
}
function drawPlay() { $("play").replaceChildren(icon(motion.on ? "pause" : "play")); $("play").title = t(motion.on ? "pause" : "play"); $("play").setAttribute("aria-label", $("play").title); }
function drawWear(model) {
  $("wear").hidden = !model.info.wearable;
  const choice = (name, worn, skin) => { const b = el("button", { textContent: t(name), onclick: () => show(current.kind, current.id, { worn, skin }) }); b.setAttribute("aria-pressed", current.worn === worn && (!worn || current.skin === skin)); return b; };
  $("wear").replaceChildren(choice("alone", 0, 0), choice("man", 1, 0), choice("female", 1, 1));
}
function drawDetails(model) {
  const box = $("details"), info = model.info, out = [];
  const head = w => out.push(el("h3", { textContent: t(w) }));
  const go = (k, id, on) => { const r = rowOf(k, id); return el("button", { className: on ? "on" : "", onclick: () => show(k, id) }, small(k, id), el("span", { textContent: r ? title(r) : id })); };
  if (info.faction) { head("info"); out.push(el("dl", {}, el("dt", { textContent: t("faction") }), el("dd", { textContent: (lang === "tr" && info.faction[1]) || info.faction[0] || "–" }), el("dt", { textContent: t("level") }), el("dd", { textContent: info.level }))); }
  if (info.items?.length) {
    head("worn"); out.push(el("div", { className: "links" }, ...info.items.map(i => go("items", i, info.picked.includes(i)))));
    out.push(el("button", { className: "wide", textContent: t("again"), onclick: () => show(current.kind, current.id, { dice: current.dice + 1 }) }));
  }
  if (info.stats) {
    head("stats"); const dl = el("dl");
    for (const [k, [name, most]] of Object.entries(STATS)) {
      let v = info.stats[k]; if (!v) continue;
      let text = Math.round(v), called = name;
      if (rowOf(current.kind, current.id)?.[3] === "horse" && HORSE[k]) called = HORSE[k]; else
      if (k === "swing" || k === "thrust") { text = `${v & 255} ${t(["cut", "pierce", "blunt"][v >> 8] ?? "cut")}`; v &= 255; }
      const i = el("i"); i.style.setProperty("--to", Math.min(100, v / most * 100) + "%");
      dl.append(el("div", { className: "bar" }, el("dt", { textContent: t(called) }), i, el("dd", { textContent: text })));
    }
    for (const k of ["price", "weight", "difficulty", "ammo", "abundance"]) if (info.stats[k]) dl.append(el("dt", { textContent: t(k) }), el("dd", { textContent: info.stats[k].toLocaleString(lang) }));
    out.push(dl);
  }
  if (info.used_by?.length) {
    head("used"); const links = el("div", { className: "links" }), rest = info.used_by.slice(8);
    links.append(...info.used_by.slice(0, 8).map(i => go("troops", i))); out.push(links);
    if (rest.length) out.push(el("button", { className: "wide", textContent: t("more")(rest.length), onclick: e => { links.append(...rest.map(i => go("troops", i))); e.target.remove(); } }));
  }
  head("parts");
  for (const p of model.parts) {
    const c = el("input", { type: "checkbox", checked: true, onchange: () => { p.hidden = !c.checked; } });
    out.push(el("div", { className: "part" }, el("label", {}, c, el("b", { textContent: p.mesh })),
      el("small", { textContent: `${p.points} ${t("points")}, ${p.faces} ${t("faces")}` }), el("small", { textContent: `${p.material}${p.texture ? " · " + p.texture + ".dds" : ""}${p.image ? ` · ${p.image.size.join("×")}` : ""}` }), el("small", { textContent: p.package })));
  }
  box.replaceChildren(...out); box.scrollTop = 0;
}
function drawTools() {
  const b = (name, on, act) => { const e = el("button", { className: "dot", title: t(name), onclick: () => { act(); store.set("view", look); drawTools(); } }, icon(name)); e.setAttribute("aria-label", t(name)); if (on !== null) e.setAttribute("aria-pressed", on); return e; };
  $("tools").replaceChildren(b("fit", null, fit), b("turn", look.turn, () => look.turn = !look.turn), b("textures", look.textured, () => look.textured = !look.textured), b("wire", look.wire, () => look.wire = !look.wire),
    b("grid", look.grid, () => look.grid = !look.grid), b("back", null, () => look.back = { light: "dark", dark: "sky", sky: "light" }[look.back]), b("save", null, save));
  $("stage").dataset.back = look.back; look.line = look.back === "dark" ? [.85, .75, .55] : [.15, .12, .1];
}
function save() {
  const c = $("view"), out = el("canvas", { width: c.width, height: c.height }), g = out.getContext("2d");
  const colour = { light: ["#F7F1E3", "#E4D7BB"], dark: ["#5A5044", "#201C18"], sky: ["#D5DCDA", "#8FABC4"] }[look.back], r = g.createRadialGradient(c.width / 2, c.height * .45, 0, c.width / 2, c.height * .45, Math.hypot(c.width, c.height) * .5);
  r.addColorStop(0, colour[0]); r.addColorStop(1, colour[1]); g.fillStyle = r; g.fillRect(0, 0, c.width, c.height); g.drawImage(c, 0, 0);
  out.toBlob(b => { const a = el("a", { href: URL.createObjectURL(b), download: (current?.id ?? "asset") + ".png" }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); });
}

// ---- mouse and keys
const view = $("view");
view.addEventListener("pointerdown", e => { view.setPointerCapture(e.pointerId); view.hold = e.button === 0 && !e.shiftKey ? "turn" : "slide"; });
view.addEventListener("pointerup", () => view.hold = null);
view.addEventListener("pointercancel", () => view.hold = null);
view.addEventListener("contextmenu", e => e.preventDefault());
view.addEventListener("pointermove", e => {
  if (view.hold === "turn") { camera.turn -= e.movementX * .008; camera.tilt = Math.max(-1.5, Math.min(1.5, camera.tilt + e.movementY * .006)); }
  if (view.hold === "slide") camera.slide(-e.movementX / view.clientHeight, e.movementY / view.clientHeight);
});
view.addEventListener("wheel", e => { e.preventDefault(); camera.far *= Math.exp(Math.sign(e.deltaY) * Math.min(.2, Math.abs(e.deltaY) * .0012)); }, { passive: false });
view.addEventListener("dblclick", fit);
addEventListener("keydown", e => {
  if (/INPUT|SELECT/.test(e.target.tagName)) { if (e.key === "Escape") e.target.blur(); return; }
  if (e.key === "/" ) { e.preventDefault(); $("search").focus(); }
  else if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); $("play").click(); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    const cards = [...$("grid").querySelectorAll(".card")], i = cards.findIndex(c => c.dataset.id === current?.id), next = cards[Math.max(0, Math.min(cards.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
    if (next) { e.preventDefault(); next.click(); next.scrollIntoView({ block: "nearest" }); }
  }
});
let typing;
$("search").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(drawList, 120); });
$("play").onclick = () => { motion.on = !motion.on; drawPlay(); };
$("action").onchange = e => { motion.action = e.target.value; motion.variant = 0; motion.at = 0; motion.on = true; setMotion(); };
$("variant").onchange = e => { motion.variant = +e.target.value; motion.at = 0; setMotion(); };
$("speed").onchange = e => motion.speed = +e.target.value;
$("time").oninput = e => { motion.on = false; motion.at = +e.target.value; drawPlay(); };
$("module").onchange = e => load(e.target.value);
$("faction").onchange = e => { side = e.target.value; drawList(); };
$("lang").onclick = () => { lang = lang === "tr" ? "en" : "tr"; store.set("lang", lang); drawRail(); drawList(); drawTools(); if (current) show(current.kind, current.id); };

let before = 0;
function tick(now) {
  const passed = Math.min(.1, (now - before) / 1000); before = now;
  const c = view, scale = Math.min(2, devicePixelRatio || 1), w = Math.round(c.clientWidth * scale), h = Math.round(c.clientHeight * scale);
  if (w && h && scene) {
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    if (look.turn && !view.hold) camera.turn += passed * .5;
    if (motion.clip) {
      if (motion.on) { motion.at = (motion.at + passed * motion.speed / motion.seconds) % 1; $("time").value = motion.at; }
      pose(scene, motion.clip, motion.at * (motion.clip.frames - 1));
      $("clock").textContent = `${(motion.at * motion.seconds).toFixed(2)} / ${motion.seconds.toFixed(2)} s`;
    } else $("clock").textContent = "";
    render.draw(scene, camera, look);
  }
  requestAnimationFrame(tick);
}

async function load(name) {
  module = name; store.set("module", name); scene = null; current = null; note(t("loading")); $("details").replaceChildren();
  for (const s of [shapes, images, clips, skeletons]) s.clear();
  try {
    const got = await json("list");
    lists = got.lists;
    for (const rows of Object.values(lists)) { rows.index = new Map(rows.map(r => [r[0], r])); for (const r of rows) r.text = plain([r[0], r[1], r[2], r[4]].flat().join(" ")); }
    lists.actions.parts = {};
    for (const [id, parts] of Object.entries(got.actions)) { lists.actions.parts[id] = parts[0]; lists.actions.parts[id + "|all"] = parts; }
    for (const r of lists.troops) { r.sides = r[4]; r[4] = r.sides[0]; }
    const last = store.get("last", []), first = rowOf(...last) ? last : ["troops", lists.troops.find(r => r[0] === "trp_swadian_knight")?.[0] ?? lists.troops[1][0]];
    kind = first[0]; type = side = ""; $("search").value = ""; note(""); drawRail(); drawList(); drawTools(); drawPlay();
    await show(...first);
  } catch (e) { note(e.message); }
}
const names = await json("modules");
$("module").replaceChildren(...names.map(n => el("option", { value: n, textContent: n })));
const wanted = store.get("module", ""); $("module").value = names.includes(wanted) ? wanted : names[0];
window.assets = { show, render, camera, look, motion, pictures, waiting, get scene() { return scene; }, get lists() { return lists; } };
requestAnimationFrame(tick);
load($("module").value);
