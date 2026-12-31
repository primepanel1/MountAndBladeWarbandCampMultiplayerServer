"use strict";
// Only for looking at the screens in a browser: made-up answers and a bar to
// jump between the screens. The real launcher never uses it.
if (!window.__TAURI__) window.demo = (() => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const zero = keys => Object.fromEntries(keys.split(" ").map(k => [k, 0]));
  const base = { version: "0.11.0", update: "", server: "sunucu.ornek.com", account: "Baldur", lastName: "", lang: "tr", music: false, volume: 38, newHero: true,
    game: "C:\\Program Files (x86)\\Steam\\steamapps\\common\\MountBlade Warband",
    character: { gender: 0, attrs: { str: 4, agi: 4, int: 4, cha: 4 }, profs: { one_handed: 15, two_handed: 15, polearms: 15, archery: 15, crossbows: 15, throwing: 15 },
      skills: zero("ironflesh power_strike power_throw power_draw weapon_master shield athletics riding horse_archery looting trainer tracking tactics pathfinding spotting inventory_management wound_treatment surgery first_aid engineer persuasion prisoner_management leadership trade") } };
  let now = structuredClone(base), fail = {};
  const answers = {
    start: async () => structuredClone(now),
    ping: async () => { await wait(400); if (fail.ping) throw { code: "unreachable" }; return 24; },
    login: async ({ data }) => { await wait(600); if (fail.login && !data.trust) throw fail.login; now = { ...now, account: data.name, server: data.server }; return structuredClone(now); },
    logout: async () => { now = { ...now, lastName: now.account, account: "" }; return structuredClone(now); },
    play: async ({ onStep }) => { for (let i = 0; i < 4; i++) { onStep(i); await wait(900); if (fail.play && i === 2) throw fail.play; } },
    save_settings: async ({ settings }) => { Object.assign(now, settings); },
    save_character: async ({ character }) => { now.character = character; },
    browse: async () => "D:\\Oyunlar\\MountBlade Warband",
  };
  const set = (change, errors = {}) => { now = { ...structuredClone(base), ...change }; fail = errors; return start(); };
  const VIEWS = {
    "Ana ekran": () => set({}),
    "Yeni sürüm var": () => set({ update: "0.12.0" }),
    "Sunucu kapalı": () => set({}, { ping: true }),
    "Giriş": () => set({ account: "" }),
    "İlk giriş": async () => { await set({ account: "" }); first(true); },
    "Yanlış şifre": async () => { await set({ account: "", lastName: "Baldur" }, { login: { code: "wrong" } }); login({ name: "Baldur" }); },
    "Sürüm eski": async () => { await set({ account: "" }, { login: { code: "old_client" } }); login({ name: "Baldur" }); },
    "Yeni sunucu": async () => { await set({ account: "" }, { login: { code: "unknown", seen: "ABCD-2345-EFGH" } }); login({ name: "Baldur", server: base.server }); },
    "Karakter": async () => { await set({}); show("character"); },
    "Kayıtlı karakter": async () => { await set({ newHero: false }); show("character"); },
    "Ayarlar": async () => { await set({}); show("settings"); },
    "Oyun açılıyor": async () => { await set({}); play(); },
    "Oyun açılmadı": async () => { await set({}, { play: { code: "no_steam" } }); play(); },
  };
  addEventListener("DOMContentLoaded", () => {
    const css = document.createElement("style");
    css.textContent = "#window{width:1080px;height:680px;margin:0 auto}body{background:#1b1b1d;overflow:auto}#demo{display:flex;flex-wrap:wrap;gap:6px;padding:10px;justify-content:center;font-size:12px}#demo button{padding:4px 10px;border:1px solid #666;border-radius:4px;color:#ddd}#demo button:hover{background:#333}#demo span{color:#aaa;align-self:center}";
    const bar = document.createElement("div"); bar.id = "demo"; bar.append(Object.assign(document.createElement("span"), { textContent: "Önizleme (launcher'da olmayacak):" }));
    for (const [name, go] of Object.entries(VIEWS)) bar.append(Object.assign(document.createElement("button"), { textContent: name, onclick: go }));
    document.head.append(css); document.body.prepend(bar);
  });
  return { call: (name, args) => answers[name] ? answers[name](args) : Promise.resolve(null), views: VIEWS };
})();
