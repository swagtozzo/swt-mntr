#!/usr/bin/env python3
"""Prova del Passo 5 (avvisi con stato/nota/massimo e pulsanti, conferme dalla dashboard), su dati inventati.
Esegue le funzioni vere di extra.py e utente.py e controlla che il bot sappia leggere ogni pulsante.
Non manda messaggi. Uso: python tools/test_avvisi.py"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(TELEGRAM_BOT_TOKEN="x", TELEGRAM_CHAT_ID="1", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import extra  # noqa: E402
import utente as U  # noqa: E402
import bot  # noqa: E402

ERR = [0]


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


inviati = []
def invia(testo, reply_markup=None):
    inviati.append((testo, json.loads(reply_markup) if reply_markup else None))
    return True
euro = lambda v: f"€ {v:,.0f}".replace(",", ".")
def bottoni(kb):
    return [b for r in (kb or {}).get("inline_keyboard", []) for b in r]

LUNGO = "demanio-" + "via-roma-" * 14 + "x"
ts = 1764500000000
ut = {"fav": {"pvp-1": {"v": True, "ts": ts}},
      "stati": {"pvp-1": {"s": "sopralluogo", "ts": ts}, "pvp-2": {"s": "offerta", "ts": ts}, LUNGO: {"s": "offerta", "ts": ts}},
      "note": {"pvp-1": {"t": "custode <Rossi>", "ts": ts}}, "max": {"pvp-1": {"n": 12000, "ts": ts}}}
bot._DASH["d"] = {"aste": [{"id": LUNGO, "titolo": "Terreno", "url": "https://d"}]}

# 1. variazione: righe stato/massimo/nota + pulsanti Segui e Stato
reg = extra.Registro({})
foto = {"pvp-1": {"t": "Maserati", "u": "https://p/1", "scadenza": "2026-12-10T10:00", "prezzo_base": 9000,
                  "offerta_minima": None, "ribasso_pct": None}}
aste = [{"id": "pvp-1", "titolo": "Maserati", "url": "https://p/1", "scadenza": "2026-12-10T10:00", "prezzo_base": 8000,
         "offerta_minima": None, "ribasso_pct": None}]
extra.variazioni_seguite(aste, ut, foto, invia, euro, reg, dt.datetime(2026, 12, 9, 10, 0))
t, kb = inviati[-1]
ok("Prezzo base" in t and "📋 Stato: Sopralluogo" in t and "💶 Il tuo massimo: € 12.000" in t and "custode &lt;Rossi&gt;" in t,
   "variazione: prezzo + stato + massimo + nota (HTML protetto)")
ok([b["text"] for b in bottoni(kb)] == ["Apri l'asta", "★ Seguita", "📋 Sopralluogo"], "variazione: pulsanti link, ★ Seguita, 📋 Stato")
# 2. chiusura con offerta fatta: Vinta / Persa
foto = {"pvp-2": {"t": "Barca", "u": "https://p/2", "scadenza": (dt.date.today() - dt.timedelta(days=1)).isoformat() + "T10:00"}}
extra.variazioni_seguite([], ut, foto, invia, euro, reg)
t, kb = inviati[-1]
cb = [b["callback_data"] for b in bottoni(kb) if "callback_data" in b]
ok("Asta chiusa" in t and "com'è andata" in t, "chiusura con Offerta fatta: chiede l'esito")
ok(bot.leggi_callback(cb[0]) == ("stato", "pvp-2", "vinta") and bot.leggi_callback(cb[1]) == ("stato", "pvp-2", "scartata"),
   "pulsanti 🏆 Vinta / ❌ Scartata letti dal bot")
# 3. promemoria: massimo + Offerta fatta / Scartata (anche con ID lungo)
adesso = dt.datetime(2026, 12, 9, 10, 0)
aste = [{"id": "pvp-1", "titolo": "Maserati", "url": "https://p/1", "scadenza": "2026-12-10T09:00", "prezzo_base": 8000},
        {"id": LUNGO, "titolo": "Terreno", "url": "https://d", "scadenza": "2026-12-10T09:00"}]
inviati.clear()
extra.promemoria(aste, ut, {}, adesso, invia, euro, reg)
t1, kb1 = next(x for x in inviati if "Maserati" in x[0])
ok("💶 Il tuo massimo: € 12.000" in t1 and "📋 Stato: Sopralluogo" in t1, "promemoria: stato e massimo")
r = [bot.leggi_callback(b["callback_data"]) for b in bottoni(kb1) if "callback_data" in b]
ok(r[:2] == [("stato", "pvp-1", "offerta"), ("stato", "pvp-1", "scartata")], "promemoria: pulsanti Offerta fatta / Scartata")
t2, kb2 = next(x for x in inviati if "Terreno" in x[0])
cds = [b["callback_data"] for b in bottoni(kb2) if "callback_data" in b]
ok(all(len(c.encode()) <= 64 for c in cds) and bot.leggi_callback(cds[0])[1] == LUNGO, "ID lungo: callback entro 64 byte e risolto dal bot")
n = len(inviati); extra.promemoria(aste, ut, {}, adesso, invia, euro, reg)
ok(len(inviati) == n, "promemoria ripetuto: non riparte (Registro)")
# 4. conferme dalla dashboard
stato = {}
u2 = {"fav": {"pvp-9": {"v": True, "ts": 100, "da": "dash"}}, "stati": {}}
inviati.clear()
ok(extra.conferme_dashboard([], u2, stato, invia, euro, reg) == 0 and stato["conferme_ts"] == 100, "primo giro: nessuna conferma, ricorda il punto di partenza")
u2["fav"]["pvp-7"] = {"v": True, "ts": 200, "da": "dash"}
u2["stati"]["pvp-7"] = {"s": "valutare", "ts": 201, "da": "dash"}
u2["fav"]["pvp-8"] = {"v": True, "ts": 300, "da": "bot"}
u2["fav"]["pvp-6"] = {"v": False, "ts": 250, "da": "dash"}
u2["scheda"] = {"pvp-7": {"t": "Rolex", "u": "https://r"}}
k = extra.conferme_dashboard([], u2, stato, invia, euro, reg)
ok(k == 1 and "Dalla dashboard" in inviati[-1][0] and "ora la segui" in inviati[-1][0] and "Da valutare" in inviati[-1][0] and "Rolex" in inviati[-1][0],
   "stella + stato dalla dashboard: un solo messaggio con titolo dalla scheda")
ok([b["text"] for b in bottoni(inviati[-1][1])] == ["Apri la scheda", "★ Seguita", "📋 Da valutare"], "conferma: pulsanti per gestire il lotto")
ok(extra.conferme_dashboard([], u2, {"conferme_ts": 100}, invia, euro, reg) == 0, "stato del monitor tornato indietro: il Registro evita il doppione")
u2["stati"]["pvp-5"] = {"s": "offerta", "ts": 400, "da": "dash"}
ok(extra.conferme_dashboard([], u2, stato, invia, euro, reg, attive=False) == 0 and stato["conferme_ts"] == 400, "/conferme off: niente messaggi, ma il punto avanza")
print("\n" + ("ERRORI: %d" % ERR[0] if ERR[0] else "TUTTO OK"))
sys.exit(1 if ERR[0] else 0)
