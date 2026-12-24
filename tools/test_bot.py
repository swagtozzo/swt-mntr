#!/usr/bin/env python3
"""Prove del bot 3.0 (importi, messaggi lunghi, rete, pulsanti rotti, elenchi). Dati inventati, nessun messaggio.
Uso: python tools/test_bot.py"""
import datetime as dt
import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(TELEGRAM_BOT_TOKEN="123:SEGRETO", TELEGRAM_CHAT_ID="111,222", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import bot  # noqa: E402
import extra  # noqa: E402
import requests  # noqa: E402

ERR = [0]
bot.time.sleep = lambda s: None


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


print("1. importi")
for s, v in (("12000", 12000), ("12.000", 12000), ("12.000,50", 12000), ("12000.50", 12000), ("12k", 12000), ("12 mila", 12000),
             ("€ 1.500", 1500), ("1,5k", 1500), ("0", 0), ("0 €", 0), ("350", 350)):
    ok(bot.leggi_importo(s) == v, f"/max {s} -> {v}")
try:
    bot.leggi_importo("boh")
    ok(False, "testo senza numero rifiutato")
except ValueError:
    ok(True, "testo senza numero rifiutato")

print("2. messaggi lunghi")
testo = "\n".join(f"{i}. <a href=\"https://x/{i}\">Asta <b>numero</b> {i} &amp; altro</a>" for i in range(300))
pezzi = bot.a_pezzi(testo)
ok(len(pezzi) > 1 and all(len(p) <= 3800 for p in pezzi) and "\n".join(pezzi) == testo, "divisi tra una riga e l'altra, nulla perso")
ok(all(p.count("<a ") == p.count("</a>") and p.count("<b>") == p.count("</b>") for p in pezzi), "nessun tag spezzato")
lunga = "<b>" + "à&amp;" * 3000 + "</b>"
ok(all(len(p) <= 3800 for p in bot.a_pezzi(lunga)) and "".join(html.unescape(p) for p in bot.a_pezzi(lunga)) == "à&" * 3000,
   "una riga sola lunghissima: spezzata senza formattazione")

print("3. rete")
CH = []
class R:
    def __init__(self, j): self.j = j
    def json(self): return self.j
def post(url, data=None, timeout=None):
    CH.append((url.rsplit("/", 1)[1], data))
    if len(CH) == 1:
        raise requests.ConnectionError("reset")
    return R({"ok": True, "result": {}})
bot.requests.post = post
ok(bot.tg("sendMessage", chat_id="111", text="x")["ok"] and len(CH) == 2, "rete caduta: riprova")

print("4. elenchi")
ora = extra.ora_italia()
g = lambda n, o="10:00": (ora + dt.timedelta(days=n)).strftime("%Y-%m-%dT") + o  # noqa: E731
base = {"fonte": "PVP", "descrizione": None, "citta": None, "regione": "Abruzzo", "prezzo_base": 1000, "url": "https://p", "portali": []}
aste = [{**base, "id": "pvp-1", "titolo": "Rolex uno", "scadenza": g(5), "termine": g(4, "12:00")},
        {**base, "id": "pvp-2", "titolo": "Rolex chiuso", "scadenza": g(-3), "chiusa": True},
        {**base, "id": "pvp-3", "titolo": "Rolex ritirato", "scadenza": g(9), "ritiro": {"n": 2}}]
bot._DASH["d"] = {"aste": aste, "aggiornato": g(-1)}
bot.dati_dashboard = lambda: bot._DASH["d"]
bot.DATI_URL = "x"
class Imp:
    cambiato = False
    def get(self, k, d=None): return d
r = bot.esegui("cerca", "rolex", Imp(), {})
ok("<b>1</b> aste" in r and "offerte entro" in r and "vendita" in r, "/cerca: solo aperte, con il termine per le offerte (e senza errori sui campi vuoti)")
r = bot.esegui("info", "", Imp(), {})
ok("ore fa" in r and "campanello" in r and "Aste in dashboard: <b>2</b>" in r, "/info: dice da quanto è fermo il monitor")
class Ut:
    vista = {"scheda": {}}
    def seguite(self): return ["pvp-1", "pvp-2", "pvp-3"]
    def stato(self, i): return None
    def nota(self, i): return ""
    def massimo(self, i): return None
r = bot.esegui("seguite", "", Imp(), {}, Ut())
ok("offerte entro" in r and "chiusa il" in r and "ritirato dal PVP" in r, "/seguite: termine, chiuse e ritirate")

print("5. un pulsante illeggibile non blocca gli altri")
CH.clear(); CH.append(None)
fatti = []
class Ut2(Ut):
    def r(self, i): return i
    def segue(self, i): return True
    def segui(self, i, on=True): fatti.append((i, on))
    def salva(self): fatti.append("salvato")
class Imp2(Imp):
    def salva(self): return None
bot.Utente, bot.Impostazioni = Ut2, Imp2
msg = {"chat": {"id": 111}, "message_id": 5, "text": "Avviso\nMoto"}
bot.elabora([{"callback_query": {"id": "a", "message": msg, "data": "t:v:pvp-1"}},          # Ut2 non ha imposta_stato: errore
             {"callback_query": {"id": "b", "message": msg, "data": "s:pvp-1"}},
             {"callback_query": {"id": "c", "message": {**msg, "chat": {"id": 999}}, "data": "s:pvp-9"}}], {})
ok(fatti == [("pvp-1", True), "salvato"], "quello rotto si salta, quello buono si salva, le chat estranee si ignorano")

print("6. monitor fermo")
def runs(minuti, stato="completed"):
    quando = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minuti)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = R({"workflow_runs": [{"status": stato, "created_at": quando}]}); r.ok = True
    return lambda *a, **k: r
bot.GH_TOKEN, bot.REPO = "x", "a/b"
bot._gh = runs(200); a = bot.monitor_fermo()
bot._gh = runs(20); b = bot.monitor_fermo()
bot._gh = runs(200, "in_progress"); c = bot.monitor_fermo()
ok((a, b, c) == (True, False, False), "il bot rilancia il monitor solo se è fermo da più di 75 minuti")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
