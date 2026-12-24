#!/usr/bin/env python3
"""Prova dell'ESITO delle aste seguite (esiti.py): aggiudicata (quando e a quanto) o deserta.

Esegue il codice vero di esiti.py, del bot e del giro del monitor, IN MEMORIA:
  - lettura della pagina del gestore (Fallco Aste, ricostruita dalla scheda reale della vendita
    PVP 4600001, aggiudicata a € 5.000 il 20/07/2026) e di frasi di altri portali;
  - frasi delle condizioni di vendita che NON devono sembrare un esito;
  - controlli ciclici con un orologio finto: niente prima della fine, ricontrolli, messaggio una volta sola;
  - deserta riconosciuta dal nuovo tentativo dello stesso lotto, rinvio, pausa, 60 giorni senza esito;
  - comandi /esiti e /esito del bot;
  - un giro completo di monitor.py con i portali finti (nessuna rete, nessun messaggio vero).
Non scrive nulla nel repository. Uso: python tools/test_esiti.py"""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.update(TELEGRAM_BOT_TOKEN="x", TELEGRAM_CHAT_ID="1", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import esiti  # noqa: E402
import extra  # noqa: E402

ERR = [0]


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


euro = lambda v: f"€ {v:,.0f}".replace(",", ".")   # noqa: E731

# pagina del gestore, com'era il 18/12/2026 (struttura e testi della scheda Fallco reale, ridotta)
FALLCO_AGG = """<html><head><title>Arredi Ufficio - Vendita - Fallco Aste</title><script>var s='Gara deserta';</script></head><body>
<h1>Arredi Ufficio, piccole Attrezzature per Ristorazione - L.G. Sari Spazio Srl</h1><p>Trib. Milano - Proc. n.159/2026</p>
<p>Fasi della gara:</p><ul role="tablist"><li><span>Attesa avvio gara</span></li><li><span>Gara in corso</span></li><li><span>Gara terminata</span></li></ul>
<table><tr><th>Stato asta:</th><td><h2>Gara chiusa</h2><em>Gara aggiudicata</em></td></tr>
<tr><th>Prezzo di aggiudicazione</th><td><strong><span title="Miglior offerta €: 5.000,00"><strong>5.000,00</strong><em>Totale con oneri €: <a href="#">6.832,00</a></em></span></strong></td></tr>
<tr><th>Prezzo base</th><td><strong>5.000,00</strong></td></tr></table>
<p><strong>N.B.:</strong> Trattasi di beni che dovranno essere ritirati <em><strong>entro e non oltre 7 giorni dalla data di aggiudicazione.</strong></em>
Eventuali ritardi comporteranno un'indennità diaria pari ad € 500,00 oltre IVA</p>
<table><tr><th>Offerente</th><th>Provenienza</th><th>Data offerta</th><th>Importo (€)</th></tr>
<tr><td>********</td><td>Online</td><td>17/07/2026 16:49:34</td><td>5.000,00</td></tr></table>
<table><tr><th>Inizio presentazione offerte:</th><td>10/07/2026 <em>00:01</em></td></tr>
<tr><th>Data vendita:</th><td>10/07/2026 <em>00:01</em></td></tr>
<tr><th>Termine vendita:</th><td>20/07/2026 <em>15:00</em></td></tr>
<tr><th>ID inserzione PVP:</th><td>4600001</td></tr></table></body></html>"""
FALLCO_APERTA = FALLCO_AGG.replace("<h2>Gara chiusa</h2><em>Gara aggiudicata</em>", "<h2>Gara in corso</h2>") \
    .replace("<tr><th>Prezzo di aggiudicazione</th><td><strong><span title=\"Miglior offerta €: 5.000,00\"><strong>5.000,00</strong><em>Totale con oneri €: <a href=\"#\">6.832,00</a></em></span></strong></td></tr>", "")
FALLCO_CHIUSA = FALLCO_APERTA.replace("<h2>Gara in corso</h2>", "<h2>Gara chiusa</h2><em>In attesa di esito</em>")

print("1. lettura della pagina")
e = esiti.leggi_esito(esiti.testo_html(FALLCO_AGG))
ok(e == {"stato": "aggiudicata", "prezzo": 5000.0, "data": "2026-07-20T15:00", "provvisoria": False},
   f"Fallco: aggiudicata a € 5.000 il 20/07/2026 alle 15:00 ({e})")
ok((esiti.leggi_esito(esiti.testo_html(FALLCO_APERTA)) or {}).get("stato") not in ("aggiudicata", "deserta", "sospesa"),
   "Fallco a gara aperta: nessun esito (le fasi della gara e il N.B. non contano)")
ok((esiti.leggi_esito(esiti.testo_html(FALLCO_CHIUSA)) or {}).get("stato") == "chiusa", "Fallco chiusa senza esito: 'chiusa', si aspetta")
casi = [
    ("Esito: Aggiudicato", "aggiudicata", None),
    ("Esito vendita: Aggiudicata per € 85.000,00 il 12/11/2026 ore 11:00", "aggiudicata", 85000),
    ("Lotto venduto\nPrezzo finale: € 1.250", "aggiudicata", 1250),
    ("Aggiudicato a € 12.345,67", "aggiudicata", 12345.67),
    ("Stato asta:\nAsta deserta", "deserta", None),
    ("Esito: non aggiudicato", "deserta", None),
    ("Vendita sospesa", "sospesa", None),
]
for testo, st, p in casi:
    r = esiti.leggi_esito(testo) or {}
    ok(r.get("stato") == st and r.get("prezzo") == p, f"{testo[:45]!r} -> {st}{' ' + str(p) if p else ''}")
r = esiti.leggi_esito("Aggiudicata in via provvisoria\nPrezzo di aggiudicazione provvisoria € 12.500,00\nData aggiudicazione: 03/12/2026 ore 10:30")
ok(r == {"stato": "aggiudicata", "prezzo": 12500.0, "data": "2026-12-03T10:30", "provvisoria": True}, "aggiudicazione provvisoria con data e ora")
for testo in ["In caso di asta deserta il prezzo sarà ribassato del 25%.\nGara in corso",
              "Il saldo del prezzo di aggiudicazione entro 120 giorni dall'aggiudicazione",
              "Il lotto aggiudicato dovrà essere ritirato entro 10 giorni",
              "Prezzo di aggiudicazione: € 0,00", "Nessuna offerta pervenuta", "L'aggiudicatario dovrà versare il 10%",
              "l'asta potrà essere sospesa dal delegato in caso di istanza"]:
    ok(esiti.leggi_esito(testo) is None, f"condizioni di vendita, nessun esito: {testo[:55]!r}")
ok(esiti.importo("5.000,00") == 5000 and esiti.importo("5000,5") == 5000.5 and esiti.importo("5,000.00") == 5000
   and esiti.importo("12.500") == 12500, "importi all'italiana e all'inglese")

print("2. pagine dove cercare")
a_pvp = {"id": "pvp-1", "fonte": "PVP", "url": "https://pvp.giustizia.it/pvp/it/detail_annuncio.page?idAnnuncio=1",
         "portali": [{"tipo": "P", "nome": "astegiudiziarie.it", "url": "https://www.astegiudiziarie.it/vendita-x"},
                     {"tipo": "V", "nome": "fallcoaste.it", "url": "https://sivag.fallcoaste.it/vendita/x-1.html"},
                     {"tipo": "A", "nome": "immobiliare.it", "url": "https://www.immobiliare.it", "generico": True},
                     {"tipo": "P", "nome": "sito.it", "url": "https://www.sito.it/", "generico": True}]}
ok(esiti.pagine_esito(a_pvp) == ["https://www.fallcoaste.it/vendita/x-1.html", "https://www.astegiudiziarie.it/vendita-x"],
   "PVP: prima il gestore (Fallco: su www, che consente la lettura), poi la pubblicità con link preciso; niente home page né PVP")
ok(esiti.pagine_esito({"id": "id-5", "fonte": "Industrial Discount", "url": "https://www.industrialdiscount.it/lotto/5"})
   == ["https://www.industrialdiscount.it/lotto/5"], "altre fonti: la scheda del portale stesso")

print("3. controlli ciclici (orologio finto)")
PAGINE = {}
LETTE = []


def get(url):
    LETTE.append(url)
    v = PAGINE.get(url)
    if isinstance(v, Exception):
        raise v
    return esiti.testo_html(v or "<p>niente</p>")


inviati = []


def invia(testo, reply_markup=None):
    inviati.append((testo, json.loads(reply_markup) if reply_markup else None))
    return True


def bottoni(kb):
    return [b for r in (kb or {}).get("inline_keyboard", []) for b in r]


chiave = lambda a: "|".join(str(a.get(k) or "") for k in ("tribunale", "procedura", "lotto")) if a.get("procedura") else None  # noqa: E731
G1 = "https://www.fallcoaste.it/vendita/maserati-1.html"     # il gestore milano.fallcoaste.it vieta la lettura: si usa www
asta1 = {"id": "pvp-1", "fonte": "PVP", "titolo": "Maserati Quattroporte <V8>", "url": "https://pvp/1", "prezzo_base": 9000,
         "stima": 12000, "scadenza": "2026-12-10T12:00",
         "portali": [{"tipo": "V", "nome": "fallcoaste.it", "url": "https://milano.fallcoaste.it/vendita/maserati-1.html"}],
         "tribunale": "Milano", "procedura": "10/2025", "lotto": "1"}
ts = 1764500000000
ut = {"fav": {"pvp-1": {"v": True, "ts": ts}}, "stati": {"pvp-1": {"s": "offerta", "ts": ts}}, "max": {"pvp-1": {"n": 9500, "ts": ts}}}
reg, notifiche = {}, extra.Registro({})


def giro(quando, aste=None, aperte=None, traccia=frozenset({"pvp-1"}), utente=ut, invia_=invia, giorni=60):
    return esiti.aggiorna(reg, aste if aste is not None else [asta1], aperte or [], None if traccia is None else set(traccia),
                          utente, quando, invia_, euro, notifiche, chiave, giorni=giorni, get=get, attesa=0, log=lambda *x: None)


PAGINE[G1] = FALLCO_APERTA
giro(dt.datetime(2026, 12, 9, 10, 0))
ok("pvp-1" in reg and reg["pvp-1"]["pagine"] == [G1] and not LETTE, "asta aperta: scheda creata, nessuna pagina letta")
giro(dt.datetime(2026, 12, 10, 12, 20))
ok(not LETTE, "20 minuti dopo la fine: ancora niente (si aspetta mezz'ora)")
PAGINE[G1] = FALLCO_CHIUSA
c = giro(dt.datetime(2026, 12, 10, 13, 0))
ok(LETTE == [G1] and c["controlli"] == 1 and reg["pvp-1"]["esito"]["stato"] == "chiusa" and not inviati,
   "un'ora dopo: letta, gara chiusa ma esito non pubblicato -> nessun messaggio")
ok(reg["pvp-1"]["prossimo"] == "2026-12-10T13:50", "prossimo controllo al giro dopo")
giro(dt.datetime(2026, 12, 10, 13, 30))
ok(len(LETTE) == 1, "prima del prossimo controllo non si rilegge")
PAGINE[G1] = FALLCO_AGG.replace("5.000,00", "10.250,00")
c = giro(dt.datetime(2026, 12, 10, 14, 0))
t, kb = inviati[-1]
ok(c["trovati"] == 1 and c["avvisi"] == 1 and "Asta aggiudicata" in t and "Aggiudicata a <b>€ 10.250</b>" in t,
   "esito pubblicato: messaggio 'Asta aggiudicata a € 10.250'")
ok("+14% sul prezzo base € 9.000" in t and "−15% sulla stima € 12.000" in t, "confronto con prezzo base e stima del perito")
ok("Aggiudicata il 20/07/2026 alle 15:00" in t, "data di aggiudicazione (fine gara) dalla pagina")
ok("Il tuo massimo era € 9.500: aggiudicata € 750 sopra" in t, "confronto con il tuo massimo")
ok("Maserati Quattroporte &lt;V8&gt;" in t and "Letto su fallcoaste.it" in t, "titolo protetto (HTML) e sito da cui è letto")
cb = [b["callback_data"] for b in bottoni(kb) if "callback_data" in b]
ok(bottoni(kb)[0] == {"text": "Apri l'esito", "url": G1} and "com'è andata" in t, "pulsante 'Apri l'esito' e domanda sull'offerta")
import bot  # noqa: E402
ok(bot.leggi_callback(cb[0]) == ("stato", "pvp-1", "vinta") and bot.leggi_callback(cb[1]) == ("stato", "pvp-1", "scartata"),
   "pulsanti 🏆 Vinta / ❌ Persa letti dal bot")
n_lette = len(LETTE)
giro(dt.datetime(2026, 12, 11, 14, 0))
giro(dt.datetime(2026, 12, 20, 14, 0))
ok(len(inviati) == 1 and len(LETTE) == n_lette and reg["pvp-1"]["chiusa"], "esito definitivo: nessun altro controllo né messaggio")
reg["pvp-1"]["avvisato"] = None        # stato del monitor tornato indietro
giro(dt.datetime(2026, 12, 20, 15, 0))
ok(len(inviati) == 1, "stato tornato indietro: il Registro evita il doppione")
d = esiti.per_dashboard(reg["pvp-1"])
ok(d["s"] == "aggiudicata" and d["p"] == 10250 and d["u"] == G1 and d["d"] == "2026-07-20T15:00", "riassunto per la dashboard")
arch = [{"id": "pvp-1", "e": "?"}, {"id": "pvp-x", "e": "?"}]
esiti.applica_archivio(arch, reg)
ok(arch == [{"id": "pvp-1", "e": "aggiudicata", "pa": 10250}, {"id": "pvp-x", "e": "?"}], "archivio: esito e prezzo di aggiudicazione")

print("4. deserta: lo stesso lotto torna all'asta")
reg.clear(); inviati.clear(); LETTE.clear()
asta2 = {**asta1, "id": "pvp-2", "titolo": "Barca", "prezzo_base": 20000, "scadenza": "2026-12-01T10:00",
         "portali": [{"tipo": "V", "nome": "x.it", "url": "https://x.it/2"}]}
nuova = {**asta2, "id": "pvp-9", "prezzo_base": 15000, "scadenza": "2027-02-15T10:00",
         "portali": [{"tipo": "V", "nome": "x.it", "url": "https://x.it/9"}]}
PAGINE["https://x.it/2"] = "<p>Gara chiusa</p>"
giro(dt.datetime(2026, 12, 1, 12, 0), aste=[asta2], traccia={"pvp-2"})
ok(not inviati and reg["pvp-2"]["esito"]["stato"] == "chiusa", "prima: nessun esito")
c = giro(dt.datetime(2026, 12, 20, 9, 0), aste=[asta2, nuova], aperte=[nuova], traccia={"pvp-2"})
t, kb = inviati[-1]
ok("Asta deserta" in t and "nuovo tentativo il 15/02/2027 alle 10:00" in t and "€ 15.000" in t and "(−25%)" in t,
   "deserta + nuovo tentativo con data e prezzo (−25%)")
ok(bottoni(kb)[0] == {"text": "Apri il nuovo tentativo", "url": "https://x.it/9"}
   and bot.leggi_callback(bottoni(kb)[1]["callback_data"]) == ("segui", "pvp-9", True), "pulsanti: apri e ☆ Segui il nuovo tentativo")
ok(reg["pvp-2"]["chiusa"] and len(LETTE) == 1, "riconosciuta senza rileggere la pagina")

print("5. aggiudicata senza prezzo, poi il prezzo")
reg.clear(); inviati.clear()
asta3 = {**asta1, "id": "pvp-3", "titolo": "Rolex", "scadenza": "2026-12-05T10:00", "portali": [{"tipo": "V", "nome": "y.it", "url": "https://y.it/3"}]}
PAGINE["https://y.it/3"] = "<p>Esito: Aggiudicato</p>"
giro(dt.datetime(2026, 12, 5, 11, 0), aste=[asta3], traccia={"pvp-3"}, utente={})
ok("non indica ancora il prezzo" in inviati[-1][0] and not reg["pvp-3"].get("chiusa"), "primo messaggio: aggiudicata, prezzo non indicato; si continua")
PAGINE["https://y.it/3"] = "<p>Esito: Aggiudicato</p><p>Prezzo di aggiudicazione: € 3.100,00</p>"
giro(dt.datetime(2026, 12, 5, 12, 0), aste=[asta3], traccia={"pvp-3"}, utente={})
ok(len(inviati) == 2 and "€ 3.100" in inviati[-1][0] and reg["pvp-3"]["chiusa"], "secondo messaggio con il prezzo, poi basta")

print("6. chi seguire, rinvio, pausa, errori, 60 giorni")
reg.clear(); inviati.clear()
giro(dt.datetime(2026, 12, 9, 10, 0), aste=[asta1], traccia={"pvp-1"})
giro(dt.datetime(2026, 12, 9, 11, 0), aste=[asta1], traccia=set())
ok("pvp-1" not in reg, "smessa di seguire prima della chiusura: scheda tolta")
giro(dt.datetime(2026, 12, 9, 10, 0), aste=[asta1], traccia={"pvp-1"})
giro(dt.datetime(2026, 12, 9, 11, 0), aste=[asta1], traccia=None)
ok("pvp-1" in reg, "utente.enc illeggibile: nessuna scheda tolta")
PAGINE[G1] = FALLCO_CHIUSA
giro(dt.datetime(2026, 12, 10, 13, 0), aste=[asta1], traccia={"pvp-1"})
giro(dt.datetime(2026, 12, 10, 14, 0), aste=[asta1], traccia={"pvp-1"}, utente={"stati": {"pvp-1": {"s": "scartata", "ts": ts}}})
ok("pvp-1" in reg, "segnata Persa/Scartata DOPO la chiusura: l'esito si cerca lo stesso (vuoi sapere a quanto è andata)")
rinviata = {**asta1, "scadenza": "2027-01-20T12:00"}
giro(dt.datetime(2026, 12, 10, 15, 0), aste=[rinviata], traccia={"pvp-1"})
ok(reg["pvp-1"]["scadenza"] == "2027-01-20T12:00" and reg["pvp-1"]["controlli"] == 0 and reg["pvp-1"]["esito"] is None,
   "asta rinviata: nuova data, controlli ripartono")
reg.clear(); inviati.clear()
PAGINE[G1] = FALLCO_AGG
giro(dt.datetime(2026, 12, 10, 13, 0), invia_=None)
ok(not inviati and reg["pvp-1"]["esito"]["stato"] == "aggiudicata", "avvisi in pausa: esito salvato, nessun messaggio")
giro(dt.datetime(2026, 12, 10, 14, 0))
ok(len(inviati) == 1 and "Aggiudicata a <b>€ 5.000</b>" in inviati[-1][0], "ripresi gli avvisi: il messaggio parte")
reg.clear(); inviati.clear(); LETTE.clear()
G4 = "https://lento.it/4"
PAGINE[G4] = TimeoutError("non risponde")
a4 = {**asta1, "id": "pvp-4", "portali": [{"tipo": "V", "nome": "lento.it", "url": G4}]}
a5 = {**asta1, "id": "pvp-5", "portali": [{"tipo": "V", "nome": "lento.it", "url": "https://lento.it/5"}]}
c = giro(dt.datetime(2026, 12, 10, 13, 0), aste=[a4, a5], traccia={"pvp-4", "pvp-5"})
ok(LETTE == [G4] and c["errori"] == 2 and "lento.it" in reg["pvp-5"]["errore"], "sito che non risponde: provato una volta sola per giro")
ok(reg["pvp-4"]["prossimo"] == "2026-12-10T13:50" and not inviati, "si riprova più tardi, nessun messaggio")
c = giro(dt.datetime(2027, 2, 9, 13, 0), aste=[a4], traccia={"pvp-4", "pvp-5"})
ok(sum("Esito non pubblicato" in t for t, _ in inviati) == 2 and all(reg[k]["chiusa"] for k in ("pvp-4", "pvp-5")),
   "dopo 60 giorni: un ultimo messaggio 'Esito non pubblicato', poi basta")
c = giro(dt.datetime(2027, 4, 15, 13, 0), aste=[], traccia=set())
ok(not reg, "schede finite da molto: tolte")
reg.clear(); inviati.clear()
G6 = "https://www.vietato.it/6"
PAGINE[G6] = PermissionError("robots")
a6 = {**asta1, "id": "pvp-6", "portali": [{"tipo": "V", "nome": "vietato.it", "url": G6}]}
giro(dt.datetime(2026, 12, 10, 13, 0), aste=[a6], traccia={"pvp-6"})
giro(dt.datetime(2026, 12, 10, 14, 0), aste=[a6], traccia={"pvp-6"})
ok(len(inviati) == 1 and "non posso leggerlo da solo" in inviati[0][0] and "vietato.it" in inviati[0][0],
   "sito che vieta la lettura (robots.txt): lo dico una volta sola")
ok(esiti.per_dashboard(reg["pvp-6"]).get("b") is True, "dashboard: 'esito da guardare sulla scheda'")
giro(dt.datetime(2027, 2, 9, 13, 0), aste=[a6], traccia={"pvp-6"})
ok(len(inviati) == 1 and reg["pvp-6"]["chiusa"], "dopo 60 giorni: nessun secondo messaggio")
ok([esiti.passo(dt.timedelta(hours=h)).total_seconds() / 3600 for h in (1, 30, 100, 400)] == [50 / 60, 3, 12, 24],
   "intervalli: ogni giro, 3 ore, 12 ore, 1 giorno")

print("7. comandi del bot /esiti e /esito")
reg.clear(); inviati.clear()
PAGINE[G1] = FALLCO_CHIUSA
giro(dt.datetime(2026, 12, 10, 13, 0))
inv_bot = []
bot.tg = lambda m, **k: inv_bot.append((m, k)) or {"ok": True, "result": {"message_id": 5}}
bot._DASH["d"] = {"aste": [], "stato": {"esiti": reg}}
bot.ora_italia = lambda: dt.datetime(2026, 12, 10, 14, 0)


class Ut:
    vista = ut
    def r(self, i): return i


r = bot.esegui("esiti", "", None, {}, Ut(), {})
ok("Esito delle aste seguite</b> (1)" in r and "in attesa dell'esito (1 controlli" in r and "Maserati" in r, "/esiti: elenco con lo stato")
esiti.scarica = lambda u, timeout=20: esiti.testo_html(FALLCO_AGG)
r = bot.esegui("esito", "1", None, {}, Ut(), {})
m, k = inv_bot[-1]
ok(r == "" and m == "sendMessage" and "Aggiudicata a <b>€ 5.000</b>" in k["text"] and "inline_keyboard" in k["reply_markup"],
   "/esito 1: legge subito la pagina e risponde con l'esito e i pulsanti")
esiti.scarica = lambda u, timeout=20: esiti.testo_html(FALLCO_CHIUSA)
r = bot.esegui("esito", "pvp-1", None, {}, Ut(), {})
ok("l'esito non c'è ancora" in r and "continua a controllare da solo" in r, "/esito senza esito: lo dice, il monitor continua")
r = bot.esegui("esito", "", None, {}, Ut(), {})
ok("Di quale asta" in r, "/esito senza asta: spiega come usarlo")

print("8. un giro completo di monitor.py (portali e Telegram finti)")
import monitor  # noqa: E402
tmp = Path(tempfile.mkdtemp())
monitor.DATI_DIR = tmp
oggi = dt.date.today()
ieri2 = (oggi - dt.timedelta(days=2)).isoformat() + "T10:00"
futura = (oggi + dt.timedelta(days=20)).isoformat() + "T10:00"
seguita_chiusa = {"id": "pvp-77", "fonte": "PVP", "titolo": "Ducati Monster 796", "descrizione": "", "categoria": "auto_moto",
                  "prezzo_base": 4000, "scadenza": ieri2, "url": "https://pvp/77", "tribunale": "Trib. Pescara", "procedura": "5/2025",
                  "lotto": "1", "citta": "Pescara", "regione": "Abruzzo", "chiusa": True,
                  "portali": [{"tipo": "V", "nome": "fallcoaste.it", "url": "https://pe.fallcoaste.it/vendita/ducati-77.html"}]}
aperta = {**seguita_chiusa, "id": "pvp-78", "titolo": "Vespa", "scadenza": futura, "chiusa": None, "procedura": "6/2025"}
(tmp / "aste.json").write_text(json.dumps({"aggiornato": (oggi - dt.timedelta(days=1)).isoformat() + "T10:00",
                                           "aste": [seguita_chiusa, aperta], "stato": {"fonti_inizializzate": ["PVP"]}}))
(tmp / "archivio.json").write_text(json.dumps([{"id": "pvp-77", "k": "x", "t": "Ducati", "c": "auto_moto", "p": 4000,
                                                "d": ieri2[:10], "f": "PVP", "r": "Abruzzo", "luogo": "Pescara", "e": "?"}]))
ut_m = {"fav": {"pvp-77": {"v": True, "ts": ts}, "pvp-78": {"v": True, "ts": ts}}}
tg_m = []
monitor.telegram_invia = lambda testo, reply_markup=None: tg_m.append(testo) or True
monitor.carica_utente = lambda: ut_m
monitor.pvp_mappa_regioni = lambda s: {}
monitor.pvp_scarica = lambda *a, **k: iter(())
monitor.demanio_scarica = lambda *a, **k: iter(())
monitor.inddisc_scarica = lambda *a, **k: iter(())
monitor.astebusiness_scarica = lambda *a, **k: []
monitor.pvp_arricchisci = lambda *a, **k: None
monitor.cerca_foto = lambda *a, **k: None
monitor.calcola_dintorni = lambda *a, **k: 0
extra.prezzi_metalli = lambda cfg, stato: {}
esiti.scarica = lambda u, timeout=20: esiti.testo_html(FALLCO_AGG.replace("5.000,00", "4.400,00"))
cfg_orig = lambda: monitor.yaml.safe_load(monitor.CONFIG_FILE.read_text(encoding="utf-8"))  # noqa: E731  (niente impostazioni private)
monitor.carica_impostazioni = lambda: {**cfg_orig(), "fonti": {"pvp": True, "demanio": False, "industrial_discount": False,
                                                                "astebusiness": False, "gobid": False, "affide": False, "prontopegno": False}, "riepilogo_ora": None}
monitor.log = lambda *a: None
try:
    monitor.main()
    giro_ok = True
except SystemExit as ex:
    giro_ok = not ex.code
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    giro_ok = False
ok(giro_ok, "il giro del monitor arriva in fondo senza errori")
dati = json.loads((tmp / "aste.json").read_text())
per = {a["id"]: a for a in dati["aste"]}
ok(any("Asta aggiudicata" in t and "€ 4.400" in t and "Ducati" in t for t in tg_m), "Telegram: 'Asta aggiudicata' a € 4.400 per la Ducati seguita")
ok(per["pvp-77"].get("esito", {}).get("s") == "aggiudicata" and per["pvp-77"]["esito"].get("p") == 4400, "dashboard: esito sulla card della chiusa")
ok("esito" not in per["pvp-78"] and "pvp-78" in dati["stato"]["esiti"], "asta ancora aperta: scheda pronta, nessun esito in dashboard")
arch = json.loads((tmp / "archivio.json").read_text())
ok(arch[0].get("e") == "aggiudicata" and arch[0].get("pa") == 4400, "archivio: aggiudicata a € 4.400")
n = len(tg_m)
monitor.main()
ok(sum("Asta aggiudicata" in t for t in tg_m[n:]) == 0, "giro successivo: nessun messaggio ripetuto")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
