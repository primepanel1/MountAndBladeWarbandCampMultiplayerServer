"use strict";
// The window's words in English. The page itself is written in Turkish; each
// key is the Turkish text exactly as index.html has it ({0}, {1}: what is filled in).
// Turkish shows when the game's language is Turkish, English with every other one.
const ENGLISH = {
  // around
  "Müzik": "Music", "Dil: {0}": "Language: {0}", "Küçült": "Minimise", "Kapat": "Close", "Hazır": "Ready", "Sürüm {0}": "Version {0}",
  "{0} olarak girdin": "Logged in as {0}",
  "Güncelleme {0} Yayında": "Update {0} Is Out", "Güncelleme şimdi hazır": "Update now available",
  "Hafta Sonu Etkinliği": "Weekend Event", "Hafta sonunu kutla": "Celebrate the weekend",
  "← Geri": "← Back", "← Vazgeç": "← Cancel", "Bağlan": "Connect", "Kaydet": "Save",
  // login
  "Giriş yap": "Log in", "İlk kez giriyorum": "I'm new here", "AD": "NAME", "DAVET KODU": "INVITE CODE", "ŞİFRE": "PASSWORD", "ŞİFRE TEKRAR": "PASSWORD AGAIN",
  "ANA SUNUCU ADRESİ": "MAIN SERVER ADDRESS", "Örn. sunucu.alanadi.com": "E.g. server.domain.com", "Beni hatırla": "Remember me", "Yeni sürümü indir": "Download the new version",
  "Hesap Oluştur": "Create Account", "Giriş yapılıyor…": "Logging in…", "Giriş yapılmadı": "Not logged in",
  "Ad ve şifre gerekli.": "Name and password are needed.", "İki şifre aynı değil.": "The two passwords are not the same.", "Davet kodunu yaz.": "Enter your invite code.",
  "Sunucuya bakılıyor…": "Checking the server…", "Sunucu Çevrimiçi": "Server Online", "Sunucu Çevrimdışı": "Server Offline", "Oyuncu: {0}": "Players: {0}",
  // the player
  "Karakter": "Character", "Ordu": "Army", "Envanter": "Inventory", "Ayarlar": "Settings", "Oturumu kapat": "Log out", "Oturum kapandı": "Logged out", "Sunucu seç": "Choose a server",
  "Seviye {0} · {1}": "Level {0} · {1}", "Altın": "Gold", "Asker": "Soldiers", "Esir": "Prisoners", "{0} yaralı": "{0} wounded", "üzerinde": "worn",
  "Bilgilerin alınıyor…": "Getting your details…",
  "Son oynadığın sunucuya ulaşılamadı, bilgilerin şu an gösterilemiyor.": "The server you played on last cannot be reached, so your details cannot be shown right now.",
  "{0} sunucusunda henüz karakterin yok.": "You have no character on {0} yet.", "Henüz bir karakterin yok.": "You have no character yet.",
  "Bir sunucu seç, karakterini orada oluşturursun. Her sunucuda ayrı bir karakterin olur.": "Choose a server and create your character there. You have a separate character on every server.",
  // the servers
  "SUNUCULAR": "SERVERS", "SUNUCU": "SERVER", "OYUNCU": "PLAYERS", "GECİKME": "PING", "Sunucular": "Servers", "Yenile": "Refresh",
  "Kapalı veya ulaşılamıyor": "Closed or cannot be reached", "Son oynadığın sunucu": "You played here last", "Sunucu listesi alınamadı.": "The server list could not be loaded.",
  "Sunuculara bakılıyor…": "Checking the servers…", "Sunucuya giriliyor…": "Entering the server…",
  // a new or changed server
  "YENİ SUNUCU": "NEW SERVER", "DİKKAT": "WARNING", "Kod aynı, bu sunucuya güveniyorum": "The code is the same, I trust this server",
  "Bu sunucuya bu bilgisayardan ilk kez bağlanıyorsun. Şifren henüz gönderilmedi. Sunucunun kodu aşağıda. Davet kodunun son üç grubuyla aynıysa devam et, farklıysa bağlanma.":
    "This PC connects to this server for the first time. Your password has not been sent yet. The server's code is below. Go on if it is the same as the last three groups of your invite code; if it is different, do not connect.",
  "Bu adresteki sunucunun kimliği tanıdığımızdan farklı. Araya giren biri olabilir. Şifren gönderilmedi. Sunucu sahibine sor: sunucuyu yeniden kurduysa ve sana söylediği kod aşağıdakiyle aynıysa devam et.":
    "The server at this address is not the one we know. Somebody may be in between. Your password has not been sent. Ask the server's owner: go on only if the server was set up again and the code you are told is the one below.",
  // the game starts
  "Sunucuya bağlanıyor": "Connecting to the server", "Oyun dosyaları hazırlanıyor": "Preparing the game files", "Warband açılıyor": "Starting Warband", "Haritaya giriliyor": "Entering the map",
  "Tekrar dene": "Try again", "Oyun açılıyor…": "The game is starting…", "Oyun açık. İyi oyunlar!": "The game is running. Have fun!", "← Sunucular": "← Servers",
  "Oyun açılmadı": "The game did not start", "Oyun kapandı": "The game was closed",
  // character
  "KARAKTER": "CHARACTER", "ÖZELLİKLER": "ATTRIBUTES", "SİLAHLAR": "WEAPONS", "YETENEKLER": "SKILLS", "Erkek": "Male", "Kadın": "Female", "Kaydet ve başla": "Save and start",
  "{0} puan": "{0} points", "{0} artır": "More {0}", "{0} azalt": "Less {0}", "Karakter kaydedildi": "Character saved",
  "Yetenek en fazla, bağlı olduğu özelliğin üçte biri olabilir. Haritaya ilk girişinden sonra karakterin oyunda gelişir.": "A skill can be at most a third of the attribute it belongs to. Once you have entered the map, your character grows in the game.",
  "Karakterin sunucuda kayıtlı. Puanlarını oyunun içinde dağıtırsın.": "Your character is kept on the server. You spend your points in the game.",
  "Güç": "Strength", "Çeviklik": "Agility", "Zekâ": "Intelligence", "Karizma": "Charisma",
  "Tek el silah": "One Handed", "Çift el silah": "Two Handed", "Mızrak": "Polearms", "Yay": "Archery", "Arbalet": "Crossbows", "Fırlatma": "Throwing",
  "Demir Vücut": "Ironflesh", "Güçlü Vuruş": "Power Strike", "Güçlü Atış": "Power Throw", "Güçlü Çekiş": "Power Draw", "Silah Ustalığı": "Weapon Master", "Kalkan": "Shield",
  "Atletizm": "Athletics", "Binicilik": "Riding", "Atlı Okçuluk": "Horse Archery", "Yağma": "Looting", "Eğitmen": "Trainer", "İz Sürme": "Tracking", "Taktik": "Tactics",
  "Yol Bulma": "Path-finding", "Gözcülük": "Spotting", "Yara Bakımı": "Wound Treatment", "Cerrahlık": "Surgery", "İlk Yardım": "First Aid", "Mühendis": "Engineer",
  "İkna": "Persuasion", "Esir Yönetimi": "Prisoner Management", "Liderlik": "Leadership", "Ticaret": "Trade",
  // settings
  "AYARLAR": "SETTINGS", "HESAP": "ACCOUNT", "DİL": "LANGUAGE", "SES": "SOUND", "Launcher müziği": "Launcher music", "Müzik sesi": "Music volume",
  "{0} · ana sunucu: {1}": "{0} · main server: {1}", "Ayarlar kaydedildi": "Settings saved",
  // what can go wrong
  "Ad veya şifre yanlış.": "Wrong name or password.",
  "Çok fazla yanlış deneme oldu. On dakika sonra yine dene.": "Too many wrong attempts. Try again in ten minutes.",
  "Bu hesap sunucudan yasaklandı.": "This account is banned from the server.",
  "Davet kodu geçersiz veya kullanılmış. Sunucu sahibinden yeni kod iste.": "The invite code is not valid or was already used. Ask the server's owner for a new one.",
  "Ad 3 ile 24 karakter arasında olmalı. Harf, rakam, boşluk, nokta, tire ve alt çizgi kullanabilirsin.": "The name must have 3 to 24 characters. Letters, digits, spaces, dots, hyphens and underscores are allowed.",
  "Şifre en az 8 karakter olmalı.": "The password must have at least 8 characters.",
  "Bu ad alınmış.": "This name is taken.",
  "Bu sunucuda aynı adı kullanan başka bir hesap var. Sunucu sahibine sor.": "Another account on this server has the same name. Ask the server's owner.",
  "Sunucu ana sunucunun gönderdiği girişi kabul etmedi. Tekrar dene; yine olursa sunucu sahibine haber ver.": "The server did not accept the login from the main server. Try again; if it happens again, tell the server's owner.",
  "Bu sunucu artık listede yok. Listeyi yenile.": "This server is no longer on the list. Refresh the list.",
  "Sunucuda boş oyuncu yeri yok.": "The server is full.",
  "Oturumun bitti. Yeniden giriş yap.": "Your login has ended. Log in again.",
  "Oyunun sürümü sunucununkinden eski. Yeni kurulum dosyasını indirip çalıştır.": "Your game is older than the server. Download the new setup file and run it.",
  "Sunucunun sürümü seninkinden eski. Sunucu sahibi sunucuyu güncellemeli.": "The server is older than your game. Its owner has to update it.",
  "Sunucuya ulaşılamadı. Kapalı olabilir; biraz sonra tekrar dene.": "The server cannot be reached. It may be closed; try again in a while.",
  "Sunucu adresi yanlış yazılmış. Örnek: sunucu.alanadi.com": "The server address is not right. Example: server.domain.com",
  "Bu klasörün launcher'ı zaten açık. Önce onu kapat.": "The launcher of this folder is already open. Close that one first.",
  "Launcher'ın yardımcı programı çalışmıyor. Launcher'ı kapatıp aç; düzelmezse oyunu yeniden kur.": "The launcher's helper program is not running. Close and open the launcher; if that does not help, install the game again.",
  "Oyun zaten açık.": "The game is already running.",
  "Dağıtılan puanlar fazla.": "Too many points were spent.",
  "Steam kapalı. Steam'i açıp giriş yap, sonra tekrar dene.": "Steam is not running. Start Steam, log in, and try again.",
  "Oyun açılırken kapandı. Tekrar dene; yine olursa logs klasörünü sunucu sahibine gönder.": "The game closed while starting. Try again; if it happens again, send the logs folder to the server's owner.",
  "Beklenmeyen bir hata oldu.": "Something unexpected went wrong.",
};
