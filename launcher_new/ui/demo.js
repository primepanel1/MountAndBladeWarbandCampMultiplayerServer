"use strict";
// Only for looking at the screens in a browser: made-up answers and a bar to
// jump between the screens. The real launcher never uses it.
if (!window.__TAURI__) window.demo = (() => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const zero = keys => Object.fromEntries(keys.split(" ").map(k => [k, 0]));
  const base = { version: "0.11.1", update: "", server: "sunucu.ornek.com", account: "Baldur", lastName: "", lang: "tr", music: false, volume: 38, newHero: true,
    character: { gender: 0, attrs: { str: 4, agi: 4, int: 4, cha: 4 }, profs: { one_handed: 15, two_handed: 15, polearms: 15, archery: 15, crossbows: 15, throwing: 15 },
      skills: zero("ironflesh power_strike power_throw power_draw weapon_master shield athletics riding horse_archery looting trainer tracking tactics pathfinding spotting inventory_management wound_treatment surgery first_aid engineer persuasion prisoner_management leadership trade") } };
  let now = structuredClone(base), fail = {};
  base.profile = { level: 14, gold: 15835, prisoners: 9, attrs: { str: 15, agi: 12, int: 9, cha: 11 }, profs: { one_handed: 142, two_handed: 88, polearms: 120, archery: 64, crossbows: 40, throwing: 35 },
    skills: { ...base.character.skills, ironflesh: 4, power_strike: 5, weapon_master: 3, shield: 3, athletics: 3, riding: 4, tactics: 2, leadership: 3, trade: 1 },
    army: [["Swadya Şövalyesi", 42, 3], ["Swadya Çavuşu", 38, 0], ["Swadya Keskin Nişancısı", 25, 6], ["Swadya Piyadesi", 31, 0], ["Paralı Süvari", 12, 1], ["Marnid", 1, 0], ["Borcha", 1, 0]].map(([name, n, wounded]) => ({ name, n, wounded })),
    items: [["Şövalye kılıcı", 1, 1], ["Ağır mızrak", 1, 1], ["Çelik kalkan", 1, 1], ["Zırhlı savaş atı", 1, 1], ["Plaka zırh", 1, 1], ["Tolga", 1, 1], ["Ekmek", 2], ["Tütsülenmiş balık", 3], ["Kadife", 4], ["Baharat", 2]].map(([name, n, worn]) => ({ name, n, worn: !!worn })) };
  Object.assign(base, { newHero: false, here: "Calradia 1" }); now = structuredClone(base);
  const SERVERS = [{ id: "a", name: "Calradia 1", last: true, up: true, players: 12, max: 32, ms: 24 }, { id: "b", name: "Calradia 2", up: true, players: 31, max: 32, ms: 41 }, { id: "c", name: "Deneme sunucusu", up: false }, { id: "d", name: "Eski sunucu", up: true, players: 3, max: 32, ms: 60, misfit: "old_server" }];
  const answers = {
    enter: async () => { await wait(400); return structuredClone(now); },
    servers: async () => { await wait(500); return structuredClone(fail.ping ? SERVERS.map(s => ({ ...s, up: false })) : SERVERS); },
    status: async () => { await wait(300); return fail.ping ? { online: false, players: null } : { online: true, players: 1248 }; },
    start: async () => structuredClone(now),
    ping: async () => { await wait(400); if (fail.ping) throw { code: "unreachable" }; return 24; },
    login: async ({ data }) => { await wait(600); if (fail.login && !data.trust) throw fail.login; now = { ...now, account: data.name, server: data.server }; return structuredClone(now); },
    logout: async () => { now = { ...now, lastName: now.account, account: "" }; return structuredClone(now); },
    play: async () => { for (let i = 0; i < 4; i++) { onStep(i); await wait(900); if (fail.play && i === 2) throw fail.play; } },
    save_settings: async ({ settings }) => { Object.assign(now, settings); },
    save_character: async ({ character }) => { now.character = character; },
  };
  const set = (change, errors = {}) => { now = { ...structuredClone(base), ...change }; fail = errors; return start(); };
  const VIEWS = {
    "1 Giriş": () => set({ account: "" }),
    "Giriş, sunucu kapalı": () => set({ account: "" }, { ping: true }),
    "İlk giriş": async () => { await set({ account: "" }); first(true); },
    "2 Oyuncu": () => { book = "sheet"; return set({}); },
    "Ordu": () => { book = "army"; return set({}); },
    "Envanter": () => { book = "bag"; return set({}); },
    "3 Sunucular": async () => { await set({}); show("servers"); },
    "Sunucular kapalı": async () => { await set({}, { ping: true }); show("servers"); },
    "Yeni oyuncu": () => set({ newHero: true, profile: null }),
    "Yeni sürüm var": () => set({ update: "0.12.0" }),
    "Yanlış şifre": async () => { await set({ account: "", lastName: "Baldur" }, { login: { code: "wrong" } }); login({ name: "Baldur" }); },
    "Sürüm eski": async () => { await set({ account: "" }, { login: { code: "old_client" } }); login({ name: "Baldur" }); },
    "Yeni sunucu": async () => { await set({ account: "" }, { login: { code: "unknown", seen: "ABCD-2345-EFGH" } }); login({ name: "Baldur", server: base.server }); },
    "Karakter oluştur": async () => { await set({ newHero: true, profile: null }); show("character"); },
    "Ayarlar": async () => { await set({}); show("settings"); },
    "Oyun açılıyor": async () => { await set({}); play(); },
    "Oyun açılmadı": async () => { await set({}, { play: { code: "no_steam" } }); play(); },
  };
  addEventListener("DOMContentLoaded", () => {
    const css = document.createElement("style");
    css.textContent = "@media(min-width:1100px){#window{height:calc(100vh - 63px)}}#demo{background:#1b1b1d;display:flex;flex-wrap:wrap;gap:6px;padding:6px;justify-content:center;font-size:11px}#demo button{padding:2px 8px;border:1px solid #666;border-radius:4px;color:#ddd}#demo button:hover{background:#333}#demo span{color:#aaa;align-self:center}";
    const bar = document.createElement("div"); bar.id = "demo"; bar.append(Object.assign(document.createElement("span"), { textContent: "Önizleme (launcher'da olmayacak):" }));
    for (const [name, go] of Object.entries(VIEWS)) bar.append(Object.assign(document.createElement("button"), { textContent: name, onclick: go }));
    document.head.append(css); document.body.prepend(bar);
  });
  return { call: (name, args) => answers[name] ? answers[name](args) : Promise.resolve(null), views: VIEWS };
})();
