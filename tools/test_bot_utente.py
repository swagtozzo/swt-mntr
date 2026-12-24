#!/usr/bin/env python3
"""
Prova di sicurezza del bot (Passo 3): stelle, stati, note e offerta massima da Telegram.

Esegue il codice vero di bot.py e utente.py IN MEMORIA, senza Telegram e senza GitHub:
  - parte dal tuo utente.enc (oppure da dati inventati con --finto);
  - simula tocchi sui pulsanti e comandi (/nota, /max, /stato, /seguite, /smetti, /conferme),
    con una scrittura "concorrente" della dashboard nel mezzo;
  - controlla che le voci che c'erano restino intatte e che i nuovi campi siano giusti.
NON scrive utente.enc e non manda messaggi.

Uso, dalla cartella del repository:
  python tools/test_bot_utente.py            (chiede la password CHIAVE_DATI, usa ./utente.enc)
  python tools/test_bot_utente.py --finto    (dati inventati)
"""
import getpass
import sys, os, json, copy
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FINTO = "--finto" in sys.argv
REALE = None if FINTO else (ROOT / "utente.enc")
PW_REALE = None if FINTO else (os.environ.get("CHIAVE_DATI") or getpass.getpass("Password dei dati (CHIAVE_DATI): "))
os.environ.update(TELEGRAM_BOT_TOKEN="x", TELEGRAM_CHAT_ID="1", CHIAVE_DATI="pw-prova-1234", GH_TOKEN="", GITHUB_REPOSITORY="")
import bot, utente as U, cifra
PW = "pw-prova-1234"
LUNGO = "demanio-" + "via-roma-" * 14 + "x"
ASTE = [{"id": "pvp-4661020", "titolo": "MASERATI QUATTROPORTE", "fonte": "PVP", "url": "https://pvp/1", "scadenza": "2026-12-02T12:00", "prezzo_base": 9500},
        {"id": LUNGO, "titolo": "Terreno demaniale", "fonte": "Demanio", "url": "https://dem/2", "scadenza": "2026-12-05T10:00"}]
bot._DASH["d"] = {"aste": ASTE}
# archivio in memoria, con un "intruso" (la dashboard) che scrive tra lettura e scrittura
class FintoArchivio(U.Archivio):
    def __init__(s):
        super().__init__(PW)
        base = {"fav": {}, "note": {}, "stati": {}}
        if REALE is not None:
            try:
                base = U.apri(REALE.read_text(encoding="utf-8"), PW_REALE)
            except Exception:
                print("Non riesco a decifrare utente.enc: password sbagliata?"); sys.exit(2)
            print(f"utente.enc: {len(base.get('fav') or {})} stelle, {len(base.get('stati') or {})} stati, {len(base.get('note') or {})} note")
        global ORIGINALE
        ORIGINALE = copy.deepcopy(base)
        base.setdefault("fav", {})["pvp-1"] = {"v": False, "ts": 5}
        base["futuro"] = {"x": 1}
        s.file = cifra.cifra(base, PW); s.sha = 1; s.intrusi = 0; s.scritture = 0
    def leggi(s): return U.apri(s.file, PW), str(s.sha)
    def _scrivi(s, dati, sha, m):
        if s.intrusi:
            s.intrusi -= 1; d = U.apri(s.file, PW); d["fav"]["DASH"] = {"v": True, "ts": 10, "da": "dash"}; s.file = cifra.cifra(d, PW); s.sha += 1
            raise U.Conflitto()
        assert sha == str(s.sha); s.file = cifra.cifra(dati, PW); s.sha += 1; s.scritture += 1
ARCH = FintoArchivio()
U.da_ambiente = lambda chiave=None: ARCH
U.time.sleep = lambda x: None
inviati = []
bot.tg = lambda m, **k: inviati.append((m, k)) or {"ok": True, "result": {"message_id": 77}}
bot.Impostazioni.__init__ = lambda self: (setattr(self, "pref", {}), setattr(self, "cambiato", False), setattr(self, "base", {}), setattr(self, "cifrato", True), setattr(self, "sha", None))[0]
bot.Impostazioni.salva = lambda self: None
def avviso(id_, kb=None):
    return {"message_id": 9, "chat": {"id": 1}, "text": "avviso", "reply_markup": {"inline_keyboard": kb or [[{"text": "Scheda PVP", "url": "https://pvp/1"}, {"text": "☆ Segui", "callback_data": bot.dato_cb("s:", "h:", id_)}]]}}
n = [0]
def cb(data, msg):
    n[0] += 1; return {"update_id": n[0], "callback_query": {"id": f"c{n[0]}", "data": data, "message": msg}}
def cmd(testo, reply=None):
    n[0] += 1; m = {"message_id": 100 + n[0], "chat": {"id": 1}, "text": testo, "from": {"first_name": "A"}}
    if reply: m["reply_to_message"] = reply
    return {"update_id": n[0], "message": m}
def stato_file(): return U.apri(ARCH.file, PW)
def ultimo(metodo): return [k for m, k in inviati if m == metodo][-1]
def risposte(): return [k["text"] for m, k in inviati if m == "sendMessage"]
f = {"aggiorna": False}
ERR = [0]
def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    if not c: ERR[0] += 1

# 1. segui da pulsante, con conflitto con la dashboard
ARCH.intrusi = 1
m1 = avviso("pvp-4661020")
bot.elabora([cb(m1["reply_markup"]["inline_keyboard"][0][1]["callback_data"], m1)], f)
d = stato_file()
ok(d["fav"]["pvp-4661020"]["v"] is True and d["fav"]["pvp-4661020"]["da"] == "bot", "segui da pulsante salvato con da:bot")
ok(d["fav"]["DASH"]["v"] and d["futuro"] == {"x": 1} and d["fav"]["pvp-1"] == {"v": False, "ts": 5}, "conflitto: stella della dashboard, sezione sconosciuta e voce vuota conservate")
ok(d["scheda"]["pvp-4661020"]["t"] == "MASERATI QUATTROPORTE", "scheda scritta")
kb = json.loads(ultimo("editMessageReplyMarkup")["reply_markup"])["inline_keyboard"]
ok(kb[0] == [{"text": "Scheda PVP", "url": "https://pvp/1"}] and kb[1][0]["text"] == "★ Seguita" and kb[1][1]["text"] == "📋 Stato", "tastiera compatta aggiornata: link + ★ Seguita + 📋 Stato")
# 2. stesso tocco rielaborato: idempotente
scr = ARCH.scritture
bot.elabora([cb(m1["reply_markup"]["inline_keyboard"][0][1]["callback_data"], m1)], f)
ok(stato_file()["fav"]["pvp-4661020"]["v"] is True, "tocco ripetuto (pulsante vecchio ☆): resta seguita")
# 3. menu stato, scelta, ripetizione
m2 = {"message_id": 9, "chat": {"id": 1}, "reply_markup": {"inline_keyboard": kb}}
bot.elabora([cb(kb[1][1]["callback_data"], m2)], f)
menu = json.loads(ultimo("editMessageReplyMarkup")["reply_markup"])["inline_keyboard"]
ok([b["text"] for b in menu[1]] == ["Da valutare", "Sopralluogo", "Offerta fatta"] and menu[-1][0]["text"].startswith("↩ Indietro"), "menu: 5 stati + Togli + Indietro")
ok(all(len(b["callback_data"].encode()) <= 64 for r in menu for b in r if "callback_data" in b), "callback_data entro 64 byte")
m3 = {"message_id": 9, "chat": {"id": 1}, "reply_markup": {"inline_keyboard": menu}}
offerta = menu[1][2]["callback_data"]
bot.elabora([cb(offerta, m3), cb(offerta, m3)], f)
ok(stato_file()["stati"]["pvp-4661020"]["s"] == "offerta", "stato Offerta fatta salvato (anche premuto due volte)")
kb2 = json.loads(ultimo("editMessageReplyMarkup")["reply_markup"])["inline_keyboard"]
ok(kb2[-1][1]["text"] == "📋 Offerta fatta", "etichetta aggiornata: 📋 Offerta fatta")
ok(ultimo("answerCallbackQuery")["text"] == "📋 Offerta fatta", "risposta al tocco")
# 4. id lungo (Demanio): T: con hash
m4 = avviso(LUNGO)
dato = m4["reply_markup"]["inline_keyboard"][0][1]["callback_data"]
ok(dato.startswith("h:") and len(dato) == 22, f"ID lungo {len(LUNGO)} byte -> {dato[:6]}… ({len(dato)} byte)")
bot.elabora([cb(dato, m4)], f)
menu4 = json.loads(bot.tastiera(m4, LUNGO, True, None, menu=True))["inline_keyboard"]
td = menu4[1][1]["callback_data"]
ok(td.startswith("T:s:") and len(td) == 24, f"stato su ID lungo: {td[:8]}… ({len(td)} byte)")
bot.elabora([cb(td, {"message_id": 9, "chat": {"id": 1}, "reply_markup": {"inline_keyboard": menu4}})], f)
ok(stato_file()["stati"][LUNGO]["s"] == "sopralluogo", "stato via T: risolto con l'hash")
# 5. comandi
bot.elabora([cmd("/nota custode Rossi, cauzione 10%", reply=avviso("pvp-4661020"))], f)
ok(stato_file()["note"]["pvp-4661020"]["t"] == "custode Rossi, cauzione 10%", "/nota in risposta")
bot.elabora([cmd("nota: chiamare martedì", reply=avviso("pvp-4661020"))], f)
ok(stato_file()["note"]["pvp-4661020"]["t"] == "chiamare martedì", "risposta 'nota: …' senza slash")
bot.elabora([cmd("/max 12.000", reply=avviso("pvp-4661020"))], f)
ok(stato_file()["max"]["pvp-4661020"]["n"] == 12000, "/max 12.000")
inviati.clear(); bot.elabora([cmd("/seguite")], f)
t = risposte()[-1]
ok("MASERATI" in t and "📋 Offerta fatta" in t and "max € 12.000" in t and "chiamare martedì" in t, "/seguite mostra stato, massimo e nota")
inviati.clear(); bot.elabora([cmd("/stato", reply=avviso("pvp-4661020"))], f)
ok(any("Stato attuale: Offerta fatta" in r for r in risposte()), "/stato in risposta: messaggio con menu")
bot.elabora([cmd("/stato sopr", reply=avviso("pvp-4661020"))], f)
ok(stato_file()["stati"]["pvp-4661020"]["s"] == "sopralluogo", "/stato sopr in risposta")
inviati.clear(); bot.elabora([cmd("/stato")], f)
ok(any("Avvisi:" in r for r in risposte()), "/stato senza risposta = /info")
inviati.clear(); bot.elabora([cmd("/info")], f)
ok(any("Avvisi:" in r for r in risposte()), "/info")
ids = U.elenco_seguite(stato_file()); i = ids.index("pvp-4661020") + 1
inviati.clear(); bot.elabora([cmd(f"/smetti {i}")], f)
d = stato_file()
ok(d["fav"]["pvp-4661020"]["v"] is False and d["stati"]["pvp-4661020"]["s"] is None and "pvp-4661020" not in U.seguite(d), "/smetti N: tolta stella e stato, non più seguita")
ok(d["note"]["pvp-4661020"]["t"] == "chiamare martedì", "la nota resta")
imp = bot.Impostazioni(); bot.esegui("conferme", "off", imp, f, bot.Utente(), {})
ok(imp.pref.get("conferme_dashboard") is False, "/conferme off")
ok(d["fav"]["DASH"]["v"] and d["futuro"] == {"x": 1} and d["fav"]["pvp-1"] == {"v": False, "ts": 5} and d["_v"] == 2, "a fine prova: voci altrui, sezione sconosciuta, voce vuota intatte; _v=2")

TOCCATI = {"pvp-4661020", LUNGO, "pvp-1", "DASH"}
intatte = all(d.get(sez, {}).get(i) == v for sez, voci in ORIGINALE.items() if isinstance(voci, dict)
              for i, v in voci.items() if i not in TOCCATI)
ok(intatte, f"tutte le voci originali del file ({sum(len(v) for v in ORIGINALE.values() if isinstance(v, dict))}) intatte")
print("\n" + ("ERRORI: %d" % ERR[0] if ERR[0] else "TUTTO OK") + ". utente.enc non è stato modificato, nessun messaggio inviato.")
sys.exit(1 if ERR[0] else 0)
