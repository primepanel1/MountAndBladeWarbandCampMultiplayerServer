"use strict";
// The window. Everything that touches files, the server or the game goes
// through call(): the Rust side in the real launcher, demo.js in a browser.
const $ = (q, from = document) => from.querySelector(q), $$ = (q, from = document) => [...from.querySelectorAll(q)];
const tauri = window.__TAURI__;
const OWN = ["music", "minimize", "close"];          // done by the window itself, the rest by helper.py
const call = (name, args = {}) => !tauri ? window.demo.call(name, args)
  : OWN.includes(name) ? tauri.core.invoke(name) : tauri.core.invoke("ask", { name, args });
const el = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), { textContent: text, className: cls });

const TEXT = {
  wrong: "Ad veya şifre yanlış.",
  wait: "Çok fazla yanlış deneme oldu. On dakika sonra yine dene.",
  banned: "Bu hesap sunucudan yasaklandı.",
  bad_invite: "Davet kodu geçersiz veya kullanılmış. Sunucu sahibinden yeni kod iste.",
  bad_name: "Ad 3 ile 24 karakter arasında olmalı. Harf, rakam, boşluk, nokta, tire ve alt çizgi kullanabilirsin.",
  weak_password: "Şifre en az 8 karakter olmalı.",
  name_taken: "Bu ad alınmış.",
  full: "Sunucuda boş oyuncu yeri yok.",
  session: "Oturumun bitti. Yeniden giriş yap.",
  old_client: "Oyunun sürümü sunucununkinden eski. Yeni kurulum dosyasını indirip çalıştır.",
  old_server: "Sunucunun sürümü seninkinden eski. Sunucu sahibi sunucuyu güncellemeli.",
  unreachable: "Sunucuya ulaşılamadı. Adresi ve sunucunun açık olduğunu kontrol et.",
  bad_address: "Sunucu adresi yanlış yazılmış. Örnek: sunucu.alanadi.com",
  twice: "Bu klasörün launcher'ı zaten açık. Önce onu kapat.",
  helper: "Launcher'ın yardımcı programı çalışmıyor. Launcher'ı kapatıp aç; düzelmezse oyunu yeniden kur.",
  running: "Oyun zaten açık.",
  points: "Dağıtılan puanlar fazla.",
  no_steam: "Steam kapalı. Steam'i açıp giriş yap, sonra tekrar dene.",
  crashed: "Oyun açılırken kapandı. Tekrar dene; yine olursa logs klasörünü sunucu sahibine gönder.",
};
const why = e => TEXT[e && e.code] || (e && e.text) || "Beklenmeyen bir hata oldu.";
let LANGS = { en: "English", tr: "Türkçe", de: "Deutsch", fr: "Français", es: "Español", pl: "Polski", cz: "Čeština", hu: "Magyar", cnt: "中文 (繁體)", cns: "中文 (简体)" };
const FLAGS = {
  en: '<svg class="flag" viewBox="0 0 30 30"><path fill="#012169" d="M0 0h30v30H0z"/><path stroke="#fff" stroke-width="6" d="M0 0l30 30M30 0L0 30"/><path stroke="#c8102e" stroke-width="2.4" d="M0 0l30 30M30 0L0 30"/><path stroke="#fff" stroke-width="9" d="M15 0v30M0 15h30"/><path stroke="#c8102e" stroke-width="5" d="M15 0v30M0 15h30"/></svg>',
  tr: '<svg class="flag" viewBox="0 0 30 30"><path fill="#e30a17" d="M0 0h30v30H0z"/><circle cx="12.5" cy="15" r="7" fill="#fff"/><circle cx="14.3" cy="15" r="5.6" fill="#e30a17"/><path fill="#fff" d="M23.5 15l-4.6 1.5 2.8-3.9v4.8l-2.8-3.9z"/></svg>',
};
const SPEAKER = '<svg viewBox="0 0 24 24"><path d="M4 10v4h3l4 4V6L7 10z"/>';
let state = {}, busy = 0;

// ---- screens ----
function show(name) {
  for (const s of $$("main > section")) s.hidden = s.id !== "s-" + name;
  const first = $("#s-" + name + " input:not([type=checkbox])");
  if (name === "login" && first) (first.value ? $("[name=name]").value ? $("[name=password]") : $("[name=name]") : first).focus();
  if (name === "home") ping();
  if (name === "settings") fillSettings();
  if (name === "character") drawCharacter();
}
const say = text => { $("#status").textContent = text; };
function error(box, text) { box.hidden = !text; box.textContent = text || ""; }
function chrome() {
  $("#music").innerHTML = SPEAKER + (state.music ? '<path d="M14.5 9a4 4 0 010 6M17 6.5a8 8 0 010 11"/></svg>' : '<path d="M15 10l5 5M20 10l-5 5"/></svg>');
  $("#lang").innerHTML = FLAGS[state.lang] || state.lang.toUpperCase();
  $("#lang").title = "Oyun dili: " + (LANGS[state.lang] || state.lang);
  $("#who").hidden = !state.account;
  $("#who").replaceChildren(el("b", state.account || ""), " olarak girdin");
  $("#version").textContent = "Sürüm " + state.version;
  $("#update").hidden = !state.update;
  $("#update").textContent = "Yeni sürüm var: " + state.update + " · İndir";
}
async function ping() {
  const line = $("#server"), text = $("span", line), turn = ++busy;
  line.className = "server"; text.textContent = "Sunucuya bakılıyor…";
  try {
    const ms = await call("ping");
    if (turn !== busy) return;
    line.className = "server up"; text.textContent = "Sunucu açık · " + ms + " ms";
  } catch {
    if (turn !== busy) return;
    line.className = "server down"; text.textContent = "Sunucu kapalı veya ulaşılamıyor";
  }
}

// ---- login ----
let pending = null;
function loginError(e) { error($("#login-error"), e ? why(e) : ""); $("#login-update").hidden = !e || e.code !== "old_client"; }
function first(on) {
  $("#login").classList.toggle("first", on);
  $("#t-old").setAttribute("aria-selected", !on); $("#t-new").setAttribute("aria-selected", on);
  $("#enter").textContent = on ? "Hesap aç ve bağlan" : "Bağlan";
  loginError();
}
async function login(data) {
  const go = $("#enter");
  go.disabled = true; say("Bağlanıyor…"); loginError();
  try {
    state = await call("login", { data });
    for (const n of ["password", "again", "invite"]) $("#login").elements[n].value = "";
    pending = null; chrome(); say("Hazır"); show("home");
  } catch (e) {
    say("Giriş yapılmadı");
    if (e.code === "unknown" || e.code === "changed") {
      pending = data; $("#trust-code").textContent = e.seen;
      $("#trust-title").textContent = e.code === "unknown" ? "YENİ SUNUCU" : "DİKKAT";
      $("#trust-text").textContent = e.code === "unknown"
        ? "Bu sunucuya bu bilgisayardan ilk kez bağlanıyorsun. Şifren henüz gönderilmedi. Sunucunun kodu aşağıda. Davet kodunun son üç grubuyla aynıysa devam et, farklıysa bağlanma."
        : "Bu adresteki sunucunun kimliği tanıdığımızdan farklı. Araya giren biri olabilir. Şifren gönderilmedi. Sunucu sahibine sor: sunucuyu yeniden kurduysa ve sana söylediği kod aşağıdakiyle aynıysa devam et.";
      $("#trust-ok").checked = false; $("#trust-yes").disabled = true;
      show("trust");
    } else { show("login"); loginError(e); }
  } finally { go.disabled = false; }
}
$("#t-old").onclick = () => first(false);
$("#t-new").onclick = () => first(true);
$("#login").onsubmit = ev => {
  ev.preventDefault();
  const f = ev.target.elements, isNew = ev.target.classList.contains("first");
  const data = { server: f.server.value.trim(), name: f.name.value.trim(), password: f.password.value, invite: isNew ? f.invite.value.trim() : "", remember: f.remember.checked };
  const wrong = !data.server || !data.name || !data.password ? "Sunucu adresi, ad ve şifre gerekli."
    : isNew && data.password !== f.again.value ? "İki şifre aynı değil." : isNew && !data.invite ? "Davet kodunu yaz." : "";
  wrong ? error($("#login-error"), wrong) : login(data);
};
$("#trust-ok").onchange = ev => { $("#trust-yes").disabled = !ev.target.checked; };
$("#trust-no").onclick = () => { pending = null; show("login"); };
$("#trust-yes").onclick = () => login({ ...pending, trust: true });

// ---- play ----
const STEPS = ["Sunucuya bağlanıyor", "Oyun dosyaları hazırlanıyor", "Warband açılıyor", "Haritaya giriliyor"];
let run = 0, opened = false, onStep = () => {};
function step(n, bad) {
  $("#steps").replaceChildren(...STEPS.map((t, i) => el("li", t, i < n ? "done" : i > n ? "" : bad ? "bad" : "now")));
}
async function play() {
  const mine = ++run;
  let at = 0;
  opened = false; quietMusic();
  onStep = n => { if (mine === run) { at = n; step(n); } };
  show("start"); step(0); error($("#start-error")); $("#start-again").hidden = true; $("#start-back").textContent = "← Vazgeç"; say("Oyun açılıyor…");
  try {
    await call("play");
    opened = true;
    if (mine === run) { step(STEPS.length); say("Oyun açık. İyi oyunlar!"); $("#start-back").textContent = "← Ana ekran"; }
  } catch (e) {
    if (mine !== run) return;
    playMusic();
    if (e.code === "session") { state.account = ""; chrome(); show("login"); return loginError(e); }
    step(at, true); error($("#start-error"), why(e)); $("#start-again").hidden = false; $("#start-back").textContent = "← Ana ekran"; say("Oyun açılmadı");
  }
}
$("#play").onclick = $("#start-again").onclick = play;
$("#start-back").onclick = () => { if (!opened) { run++; call("cancel"); say("Hazır"); playMusic(); } show("home"); };
function over() { opened = false; run++; state.newHero = false; say("Oyun kapandı"); show("home"); playMusic(); }
if (tauri) tauri.event.listen("helper", ({ payload: m }) => { if (m.event === "step") onStep(m.n); if (m.event === "over") over(); });

// ---- music ----
let song = null;
async function playMusic() {
  if (!state.music || opened) return quietMusic();
  if (!song) {
    const bytes = await call("music").catch(() => null);
    if (!bytes || !bytes.byteLength || song) return;
    song = new Audio(URL.createObjectURL(new Blob([bytes], { type: "audio/mpeg" }))); song.loop = true;
  }
  song.volume = state.volume / 100; song.play().catch(() => {});
}
function quietMusic() { if (song) song.pause(); }

// ---- character (the rules of game/menu/character.py) ----
const ATTR = { str: "Güç", agi: "Çeviklik", int: "Zekâ", cha: "Karizma" };
const PROF = { one_handed: "Tek el silah", two_handed: "Çift el silah", polearms: "Mızrak", archery: "Yay", crossbows: "Arbalet", throwing: "Fırlatma" };
const SKILL = { ironflesh: ["Demir Vücut", "str"], power_strike: ["Güçlü Vuruş", "str"], power_throw: ["Güçlü Atış", "str"], power_draw: ["Güçlü Çekiş", "str"],
  weapon_master: ["Silah Ustalığı", "agi"], shield: ["Kalkan", "agi"], athletics: ["Atletizm", "agi"], riding: ["Binicilik", "agi"], horse_archery: ["Atlı Okçuluk", "agi"], looting: ["Yağma", "agi"],
  trainer: ["Eğitmen", "int"], tracking: ["İz Sürme", "int"], tactics: ["Taktik", "int"], pathfinding: ["Yol Bulma", "int"], spotting: ["Gözcülük", "int"], inventory_management: ["Envanter", "int"],
  wound_treatment: ["Yara Bakımı", "int"], surgery: ["Cerrahlık", "int"], first_aid: ["İlk Yardım", "int"], engineer: ["Mühendis", "int"], persuasion: ["İkna", "int"],
  prisoner_management: ["Esir Yönetimi", "cha"], leadership: ["Liderlik", "cha"], trade: ["Ticaret", "cha"] };
let hero = null;
function drawCharacter() {
  hero ||= structuredClone(state.character);
  const sum = (o, base) => Object.values(o).reduce((a, v) => a + v - base, 0);
  const left = { attr: 4 - sum(hero.attrs, 4), skill: 4 - sum(hero.skills, 0), prof: 10 - sum(hero.profs, 15) };
  const cap = a => Math.floor(hero.attrs[a] / 3);
  const line = (name, box, key, base, more, less) => {
    const li = el("li"), btn = (sign, by, ok) => {
      const b = el("button", sign); b.type = "button"; b.disabled = !ok; b.setAttribute("aria-label", name + " " + (by > 0 ? "artır" : "azalt"));
      b.onclick = () => { box[key] += by; drawCharacter(); }; return b;
    };
    li.append(el("span", name), btn("−", -1, box[key] > base && less), el("b", box[key]), btn("+", 1, more)); return li;
  };
  const keeps = a => Object.entries(SKILL).every(([s, d]) => d[1] !== a || hero.skills[s] <= Math.floor((hero.attrs[a] - 1) / 3));
  $("#attrs").replaceChildren(...Object.entries(ATTR).map(([k, n]) => line(n, hero.attrs, k, 4, left.attr > 0, keeps(k))));
  $("#profs").replaceChildren(...Object.entries(PROF).map(([k, n]) => line(n, hero.profs, k, 15, left.prof > 0, true)));
  $("#skills").replaceChildren(...Object.entries(SKILL).map(([k, [n, a]]) => line(n, hero.skills, k, 0, left.skill > 0 && hero.skills[k] < cap(a), true)));
  for (const k in left) $("#p-" + k).textContent = state.newHero ? left[k] + " puan" : "";
  $("#s-character").classList.toggle("locked", !state.newHero);
  $("#char-hint").textContent = state.newHero ? "Yetenek en fazla, bağlı olduğu özelliğin üçte biri olabilir. Haritaya ilk girişinden sonra karakterin oyunda gelişir."
    : "Karakterin sunucuda kayıtlı. Puanlarını oyunun içinde dağıtırsın.";
  $("#char-save").hidden = !state.newHero; $("#gender").hidden = !state.newHero;
  for (const b of $$("#gender button")) { b.setAttribute("aria-selected", +b.dataset.g === hero.gender); b.onclick = () => { hero.gender = +b.dataset.g; drawCharacter(); }; }
}
$("#char-save").onclick = async () => {
  try { await call("save_character", { character: hero }); state.character = structuredClone(hero); say("Karakter kaydedildi"); show("home"); } catch (e) { say(why(e)); }
};

// ---- settings ----
function fillSettings() {
  const f = $("#settings").elements;
  f.music.checked = state.music; f.volume.value = state.volume; f.volume.nextElementSibling.value = state.volume;
  f.lang.replaceChildren(...Object.entries(LANGS).map(([k, n]) => new Option(n, k, false, k === state.lang)));
  $("#account").textContent = state.account + " · " + state.server;
}
const keep = async change => { Object.assign(state, change); chrome(); playMusic(); await call("save_settings", { settings: { lang: state.lang, music: state.music, volume: state.volume } }); };
$("#settings").onsubmit = ev => { ev.preventDefault(); $("#save").click(); };
$("[name=volume]").oninput = ev => { ev.target.nextElementSibling.value = ev.target.value; };
$("#save").onclick = async () => {
  const f = $("#settings").elements;
  try { await keep({ lang: f.lang.value, music: f.music.checked, volume: +f.volume.value }); say("Ayarlar kaydedildi"); show("home"); } catch (e) { say(why(e)); }
};
$("#logout").onclick = async () => { state = await call("logout"); hero = null; chrome(); say("Oturum kapandı"); show("login"); };
$("#music").onclick = () => keep({ music: !state.music }).catch(e => say(why(e)));
$("#lang").onclick = () => { if (state.account) show("settings"); else keep({ lang: state.lang === "en" ? "tr" : "en" }).catch(e => say(why(e))); };
$("#update").onclick = $("#login-update").onclick = () => call("open_update");
$("#min").onclick = () => call("minimize");
$("#close").onclick = $("#quit").onclick = () => call("close");
for (const b of $$("[data-go]")) b.addEventListener("click", () => { hero = null; show(b.dataset.go); });

// ---- looks ----
const CORNER = '<path d="M0 23C0 5 5 0 23 0M3 16Q9 7.5 17.6 3.4M7.6 20L20 7.6"/><circle cx="11.8" cy="11.8" r="1.8"/>';
for (const p of $$(".panel")) for (let i = 0; i < 4; i++) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", "corner"); s.setAttribute("viewBox", "0 0 42 42"); s.setAttribute("aria-hidden", "true"); s.innerHTML = CORNER; p.append(s);
}
const layers = $$("#back i"); let picture = 0;
function nextPicture() {
  const on = layers[picture % 2], off = layers[(picture + 1) % 2];
  on.style.backgroundImage = "url(img/back" + ((picture + 1) % 3 + 1) + ".jpg)"; on.classList.add("on"); off.classList.remove("on"); picture++;
}
nextPicture(); setInterval(nextPicture, 45000);
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const c = $("#dust"), g = c.getContext("2d"), bits = Array.from({ length: 34 }, () => ({ x: Math.random(), y: Math.random(), r: .5 + Math.random(), v: .00012 + Math.random() * .0003, p: Math.random() * 6 }));
  const draw = t => {
    if (!document.hidden) {
      if (c.width !== c.clientWidth || c.height !== c.clientHeight) { c.width = c.clientWidth; c.height = c.clientHeight; }
      g.clearRect(0, 0, c.width, c.height);
      for (const b of bits) {
        b.y = b.y < 0 ? 1 : b.y - b.v;
        g.fillStyle = "rgba(230,200,120," + (.25 + .2 * Math.sin(t / 900 + b.p)) + ")"; g.beginPath(); g.arc((b.x + Math.sin(t / 4000 + b.p) * .01) * c.width, b.y * c.height, b.r, 0, 7); g.fill();
      }
    }
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);
}

async function start() {
  try { state = await call("start"); } catch (e) { show("login"); $("#enter").disabled = true; return loginError(e); }
  if (state.languages) LANGS = state.languages; hero = null; chrome(); say("Hazır");
  const f = $("#login").elements; f.server.value = state.server; f.name.value = state.account || state.lastName; first(false);
  show(state.account ? "home" : "login"); playMusic();
  call("update").then(v => { state.update = v || state.update; chrome(); }).catch(() => {});
  if (!state.account) return;
  // The window is up; whether the remembered login still counts comes after.
  try {
    const { newHero } = await call("session") || {};
    if (newHero !== undefined) state.newHero = newHero;
    if (!$("#s-character").hidden) drawCharacter();
  } catch (e) {
    if (e.code === "unreachable" || opened || !$("#s-start").hidden) return;
    state.account = ""; chrome(); show("login"); loginError(e);
  }
}
start();
