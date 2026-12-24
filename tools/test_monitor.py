#!/usr/bin/env python3
"""Prove del monitor 3.0 su dati inventati: schede PVP, annunci ritirati, termine per le offerte, promemoria,
avvisi non recapitati, chiavi dei lotti, stato illeggibile, e tre giri completi con portali e Telegram finti.
Non contatta nessun portale e non manda messaggi. Uso: python tools/test_monitor.py"""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.update(TELEGRAM_BOT_TOKEN="123:SEGRETO", TELEGRAM_CHAT_ID="111,222", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import extra  # noqa: E402
import monitor as M  # noqa: E402
import requests  # noqa: E402

ERR = [0]
M.time.sleep = lambda s: None
righe_log = []
M.log = lambda *a: righe_log.append(" ".join(str(x) for x in a))


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


class R:
    def __init__(self, codice=200, j=None, testo=""):
        self.status_code, self._j, self.text = codice, j, testo or json.dumps(j or {})
        self.ok = codice < 400

    def json(self):
        if self._j is None:
            raise ValueError("non è JSON")
        return self._j

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"{self.status_code}")


ORA = extra.ora_italia().replace(second=0, microsecond=0)
g = lambda n, ora="10:00": (ORA + dt.timedelta(days=n)).strftime("%Y-%m-%dT") + ora  # noqa: E731
it = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"  # noqa: E731


def scheda(vendita, termine=None, prezzo=1000, **k):
    b = {"impoBaseAsta": prezzo, "dataVendita": it(vendita), "oraVendita": vendita[11:16], "siti": [], "beni": []}
    if termine:
        b.update(dataTermPresOff=it(termine), oraTermPresOff=termine[11:16])
    return {**b, **k}


SCHEDE, CHIESTE = {}, []


class Sess:
    headers = {}

    def get(self, url, **k):
        id_ = url.split("/vendite/")[1].split("/")[0]
        CHIESTE.append(id_)
        x = SCHEDE.get(id_)
        if x is None:
            return R(403, {"messaggio": "Operazione non consentita", "body": None, "error": None})
        return x if isinstance(x, R) else R(200, {"messaggio": "Ok", "body": x})


def lotto(n, **k):
    return {**M.vuoto("PVP", f"pvp-{n}", f"Lotto di prova numero {n}", f"https://pvp/{n}"), "scadenza": g(20), "visto_il": g(-3),
            "regione": "Abruzzo", "categoria": "auto_moto", **k}


print("1. coda delle schede PVP")
aste = [lotto(i, scadenza=g(1)) for i in range(1, 21)] + [lotto(i) for i in range(100, 130)]
SCHEDE = {str(i): scheda(g(20), g(19, "12:00"), impoStima=5000) for i in range(100, 130)}
c = M.pvp_arricchisci(aste, 600, set(), ORA, 0, Sess())
ok(c["lette"] == 30 and c["ritirate"] == 20, "20 annunci ritirati in testa alla coda non bloccano più gli altri 30")
ok(aste[25]["stima"] == 5000 and aste[25]["termine"] == g(19, "12:00") and aste[25]["_stima_nuova"], "stima e termine per le offerte presi dalla scheda")
ok(not extra.ritirata(aste[0]), "un solo controllo negativo non basta per dire 'ritirata'")
CHIESTE.clear()
M.pvp_arricchisci(aste, 600, set(), ORA + dt.timedelta(hours=1), 0, Sess())
ok(not CHIESTE, "un'ora dopo: né le ritirate né le schede già lette vengono richieste di nuovo")
M.pvp_arricchisci(aste, 600, set(), ORA + dt.timedelta(hours=6), 0, Sess())
ok(all(extra.ritirata(a) for a in aste[:20]), "secondo controllo dopo 5 ore: ritirate per davvero")
CHIESTE.clear()
SCHEDE = {str(i): R(429, None, "slow down") for i in range(1, 50)}
c = M.pvp_arricchisci([lotto(i) for i in range(1, 50)], 600, set(), ORA, 0, Sess())
ok(len(CHIESTE) == 1, "se il PVP chiede di rallentare (429) ci si ferma subito")
CHIESTE.clear()
SCHEDE = {str(i): R(403, None, "<html>blocked") for i in range(1, 50)}
x = [lotto(i) for i in range(1, 50)]
M.pvp_arricchisci(x, 600, set(), ORA, 0, Sess())
ok(len(CHIESTE) == 1 and not x[0].get("ritiro"), "un 403 che non viene dal PVP non fa passare le aste per ritirate")
seg = lotto(7, portali=[], portali_v=M.PORTALI_V, letta=g(-1), prezzo_base=1000)
SCHEDE = {"7": scheda(g(30, "09:00"), g(29, "12:00"), 700)}
M.pvp_arricchisci([seg], 600, {"pvp-7"}, ORA, 0, Sess())
ok(seg["prezzo_base"] == 700 and seg["scadenza"] == g(30, "09:00"), "asta seguita già letta: prezzo e data riletti a ogni giro")
a = lotto(8, scadenza=g(20, "09:00") + ":00")
M.pvp_applica(a, scheda(g(20, "09:00"), g(21)), ORA)
ok(a["scadenza"].endswith("09:00:00") and "termine" not in a, "stessa data scritta diversa: non cambia; termine dopo la vendita: ignorato")
b = scheda(g(5), beni=[{"allegati": [{"linkAllegato": "/allegati/x.pdf"}, {"linkAllegato": "/immagini-beni/1/2/foto 1.JPG?versionId=9"}]}],
           siti=[{"flagTipoSito": "V", "link": "www.gestore.it", "urlInserizione": "www.gestore.it/lotto/5"},
                 {"flagTipoSito": "P", "link": "javascript:alert(1)", "urlInserizione": ""}])
M.pvp_applica(a, b, ORA)
ok(a["immagine"] == "https://resource-pvp.giustizia.it/immagini-beni/1/2/foto%201.JPG?versionId=9", "foto del bene presa dal PVP")
ok(a["portali"] == [{"tipo": "V", "nome": "gestore.it", "url": "https://www.gestore.it/lotto/5"}],
   "link senza https:// corretto, link non validi scartati")

print("2. stesso bene o beni diversi?")
base = dict(tribunale="Trib. Tempio Pausania", procedura="100", lotto="LOTTO UNICO", citta="Olbia")
v1 = lotto(1, **base, titolo="Appartamento in Olbia via Roma piano terra con giardino", prezzo_base=100000)
v2 = lotto(2, **base, titolo="Posto auto scoperto in Olbia località Pittulongu", prezzo_base=5000)
v3 = lotto(3, **base, titolo="Appartamento in Olbia via Roma piano terra con giardino", prezzo_base=75000)
ok(M.chiave_storico(v1) != M.chiave_storico(v2), "due 'LOTTO UNICO' della stessa procedura con beni diversi: chiavi diverse")
ok(M.chiave_storico(v1) == M.chiave_storico(v3), "stesso bene al tentativo dopo: stessa chiave")
st = {}
for v in (v1, v2):
    M.valuta_occasione(v, st, {"punti_min": 1}, g(0)[:10])
ok(not v2["occasione"], "il posto auto non risulta 'prezzo sceso del 95%'")
M.valuta_occasione(v3, st, {"punti_min": 1}, g(0)[:10])
ok(v3["occasione"] and "sceso del 25%" in v3["occasione"]["motivi"][0], "l'appartamento ribassato sì: −25%")
k = "trib|100|lotto unico|olbia"
arch = [{"id": "a", "k": k, "t": v1["titolo"], "p": 100000, "d": "2026-11-01", "e": "deserta"},
        {"id": "b", "k": k, "t": v2["titolo"], "p": 5000, "d": "2026-11-02", "e": "?"},
        {"id": "c", "k": k, "t": v1["titolo"], "p": 75000, "d": "2026-12-01", "e": "?"}]
sto = {k: [100000, "2026-11-01"]}
extra.aggiorna_chiavi(arch, sto)
extra.segna_deserte(arch, [], M.chiave_storico)
ok([x["e"] for x in arch] == ["deserta", "?", "?"] and len(sto) == 2 and all("#" in x["k"] for x in arch),
   "archivio vecchio convertito: 'deserta' solo dove il bene è tornato davvero all'asta")

print("3. classificazione")
for t, voluta in (("Impianto audio e casse", "macchinari"), ("Merce varia da impresa edile compressa", "altro"),
                  ("Autovettura Audi A3", "auto_moto"), ("Ford Transit", "auto_moto"), ("Pressa idraulica", "macchinari")):
    ok(M.classifica_testo(t, mobile=True) == voluta, f"{t!r} -> {voluta}")

print("4. promemoria e novità")
msg = []
risposta = [True]
def invia(testo, reply_markup=None):
    msg.append(testo)
    return risposta[0]
ut = {"fav": {"pvp-1": {"v": True, "ts": 1}}}
A = lotto(1, scadenza=g(2, "09:00"), termine=g(1, "12:00"), prezzo_base=1000, cauzione=200)
adesso = extra.momento(g(1, "12:00")) - dt.timedelta(hours=20)
inv, reg = {}, extra.Registro({})
extra.promemoria([A], ut, inv, adesso, invia, M.euro, reg)
ok(len(msg) == 1 and "Mancano 20 ore</b> al termine per le offerte" in msg[0] and "Cauzione" in msg[0],
   "il promemoria conta fino al termine per le offerte, non fino alla vendita")
msg.clear()
risposta[0] = False
extra.promemoria([A], ut, inv, adesso + dt.timedelta(hours=18.5), invia, M.euro, reg)
risposta[0] = True
extra.promemoria([A], ut, inv, adesso + dt.timedelta(hours=19), invia, M.euro, reg)
ok(len(msg) == 2 and "60 minuti" in msg[1], "se Telegram non risponde, il promemoria riparte al giro dopo")
extra.promemoria([A], ut, inv, adesso + dt.timedelta(hours=19.2), invia, M.euro, reg)
ok(len(msg) == 2, "e una volta partito non si ripete")
rinviata = {**A, "scadenza": g(12, "09:00"), "termine": g(11, "12:00")}
extra.promemoria([rinviata], ut, inv, extra.momento(g(11, "12:00")) - dt.timedelta(hours=20), invia, M.euro, reg)
ok(len(msg) == 3, "asta rinviata: i promemoria ripartono sulla nuova data")
inv2 = {"pvp-1": [24, 48]}
vecchia = lotto(1, scadenza=g(1, "09:00"))
extra.promemoria([vecchia], ut, inv2, extra.momento(g(1, "09:00")) - dt.timedelta(hours=20), invia, M.euro, extra.Registro({}))
ok(len(msg) == 3, "stato salvato dalla versione vecchia: nessun doppione")

msg.clear()
foto, reg = {}, extra.Registro({})
v = lambda a, quando: extra.variazioni_seguite([a] if a else [], ut, foto, invia, M.euro, reg, quando)  # noqa: E731
v(lotto(1, scadenza=g(2, "09:00"), prezzo_base=1000), ORA)
v(A, ORA)
ok(not msg, "il termine letto per la prima volta non è una 'novità'")
risposta[0] = False
v({**A, "prezzo_base": 800}, ORA)
risposta[0] = True
v({**A, "prezzo_base": 800}, ORA)
ok(len(msg) == 2 and "€ 1.000 → <b>€ 800" in msg[1], "ribasso non recapitato: si riprova al giro dopo")
v({**A, "prezzo_base": 800, "ritiro": {"n": 2}}, ORA)
ok("ritirato dal PVP" in msg[-1], "annuncio ritirato: avviso")
v({**A, "prezzo_base": 800, "ritiro": {"n": 3}}, ORA)
v({**A, "prezzo_base": 800}, ORA)
ok(len(msg) == 4 and "di nuovo pubblico" in msg[-1], "una volta sola, e un messaggio se torna pubblico")
v({**A, "prezzo_base": 800}, extra.momento(g(2, "09:30")))
ok("Asta chiusa" in msg[-1] and len(msg) == 5, "'Asta chiusa' arriva mezz'ora dopo la vendita, non due giorni dopo")
v({**A, "prezzo_base": 800}, extra.momento(g(2, "12:00")))
v(None, extra.momento(g(4, "12:00")))
ok(len(msg) == 5 and not foto, "e non si ripete quando il lotto esce dalla dashboard")

print("5. Telegram")
TG, REGOLA = [], [lambda metodo, dati: R(200, {"ok": True})]
def finto_post(url, data=None, timeout=None, **k):
    metodo = url.rsplit("/", 1)[1]
    TG.append((metodo, data))
    r = REGOLA[0](metodo, data)
    if isinstance(r, Exception):
        raise r
    return r
M.requests.post = finto_post
guasto = requests.ConnectionError("HTTPSConnectionPool: /bot123:SEGRETO/sendMessage per 111 reset by peer")
REGOLA[0] = lambda m, d: guasto if d["chat_id"] == "111" else R(200, {"ok": True})
righe_log.clear()
manc = M.telegram_avviso(A, "Occasione")
ok(manc == ["111"], "rete caduta per uno dei due: si sa a chi non è arrivato")
ok(not any("SEGRETO" in r or "111" in r or "222" in r for r in righe_log) and righe_log, "nei log pubblici né token né ID delle chat")
volte = [0]
def limite429(m, d):
    volte[0] += 1
    return R(429, {"ok": False, "parameters": {"retry_after": 1}}) if volte[0] == 1 else R(200, {"ok": True})
REGOLA[0] = limite429
ok(M.telegram_avviso(A, "Occasione", ["111"]) == [] and volte[0] == 2, "429: aspetta e rimanda per intero")
REGOLA[0] = lambda m, d: R(400, {"ok": False, "description": "BUTTON_URL_INVALID"}) if d.get("reply_markup") else R(200, {"ok": True})
ok(M.telegram_avviso(A, "Occasione") == [] and "<b>" not in TG[-1][1]["text"], "pulsante rifiutato: arriva almeno il testo semplice")
REGOLA[0] = lambda m, d: R(200, {"ok": True})

print("6. stato e impostazioni illeggibili")
tmp = Path(tempfile.mkdtemp())
M.DATI_DIR = tmp
from cifra import cifra  # noqa: E402
(tmp / "aste.enc").write_text(cifra({"aste": []}, "password-giusta"))
M.CHIAVE = "password-sbagliata"
try:
    M.leggi_dato("aste", {})
    fermo = False
except M.DatiIllegibili:
    fermo = True
ok(fermo, "password cambiata: il giro si ferma invece di ripartire da zero e cancellare lo storico")
M.CHIAVE = ""
(tmp / "aste.enc").unlink()

print("7. Industrial Discount")
class SessID:
    def __init__(self, rotti=()):
        self.rotti = rotti

    def get(self, url, **k):
        if url.endswith("/sitemap/"):
            return R(200, None, "".join(f"<loc>https://x/lotti/bene-{i}</loc>" for i in range(1, 401)))
        i = int(url.rsplit("-", 1)[1])
        if i in self.rotti:
            raise requests.ConnectionError("giù")
        return R(200, None, f'<meta property="og:title" content="Bene {i}"><span id="expiry_date_1_{i}">{it(g(9))}</span>')
M.INDDISC_STATO.clear()
u = list(M.inddisc_scarica(SessID(), 100, False, 250))
ok(len(u) == 250 and M.INDDISC_STATO["max_id"] == 350, "300 lotti nuovi: 250 adesso, gli altri 50 al giro dopo (prima si perdevano)")
M.INDDISC_STATO.clear()
u = list(M.inddisc_scarica(SessID(range(120, 400)), 100, False, 250))
ok(len(u) == 19 and M.INDDISC_STATO["max_id"] == 119, "sito giù a metà: si riprende da dove si era arrivati")

print("8. tre giri completi")
cfg = {"categorie": {"auto_moto": True}, "fonti": {"demanio": False, "industrial_discount": False, "astebusiness": False, "gobid": False, "affide": False, "prontopegno": False},
       "avvisi": [{"nome": "Occasione", "solo_occasioni": True}, {"nome": "Auto", "categorie": ["auto_moto"]}],
       "occasioni": {"punti_min": 1, "sconto_stima_min": 40}, "max_avvisi_per_giro": 2, "riepilogo_ora": None, "pvp_portali_per_giro": 600}
M.traceback.print_exc = lambda: None
M.carica_impostazioni = lambda: json.loads(json.dumps(cfg))
UT = {"fav": {"pvp-501": {"v": True, "ts": 1}}, "stati": {}, "note": {}}
M.carica_utente = lambda: json.loads(json.dumps(UT))
M.session = Sess
M.pvp_mappa_regioni = lambda s: {"pescara": "Abruzzo"}
M.cerca_foto = lambda *a, **k: None
M.calcola_dintorni = lambda *a, **k: 0
extra.prezzi_metalli = lambda cfg, stato: {}
def annuncio(n, quando, prezzo=1000):
    return {"id": n, "tipoLotto": "MOBILI", "categoriaLotto": "AUTOVEICOLI_E_CICLI", "descLotto": f"Autovettura di prova {n} colore blu",
            "dataPubblicazione": g(0)[:10], "dataOraVendita": quando, "prezzoBaseAsta": prezzo, "indirizzo": {"citta": "Pescara", "provincia": "Pescara"},
            "tribunale": "Tribunale di PESCARA", "procedura": str(n), "numeroLotto": "LOTTO UNICO"}
ELENCO, DAL, ALTRO = [], [], []
def pvp_scarica(s, tipo, dal, c=None):
    DAL.append(dal)
    if isinstance(ELENCO, Exception):
        raise ELENCO
    yield from (ELENCO if tipo == "MOBILI" else ALTRO if tipo == "ALTRO" else [])
M.pvp_scarica = pvp_scarica
prima = [lotto(501, titolo="Moto seguita", prezzo_base=3000, portali=[], portali_v=3), lotto(502, titolo="Autovettura ritirata"),
         lotto(503, titolo="Autovettura senza stima ancora", prezzo_base=1000), lotto(504, titolo="Autovettura senza data", scadenza=None, visto_il=g(-200))]
(tmp / "aste.json").write_text(json.dumps({"aggiornato": g(-1), "aste": prima, "stato": {"fonti_inizializzate": ["PVP"], "pvp_recupero_fatto": True}}))
(tmp / "archivio.json").write_text("[]")
ELENCO = [annuncio(n, g(25)) for n in (601, 602, 603)]
SCHEDE = {"501": scheda(g(20), g(19), 3000), "503": scheda(g(20), g(19), 1000, impoStima=9000),
          **{str(n): scheda(g(25), g(24, "12:00")) for n in (601, 602, 603)}}
def giro():
    TG.clear()
    try:
        M.main()
    except SystemExit:          # con tutte le fonti giù il giro finisce "rosso", ma dopo aver salvato lo stato
        pass
    d = json.loads((tmp / "aste.json").read_text())
    return d, {a["id"]: a for a in d["aste"]}, [x[1].get("text") or x[1].get("caption") for x in TG if x[1]["chat_id"] == "222"]
REGOLA[0] = lambda m, d: guasto if d["chat_id"] == "111" and "601" in str(d.get("text")) else R(200, {"ok": True})
d, per, testi = giro()
ok(sum("Autovettura di prova" in t for t in testi) == 2 and any("Altri <b>2</b>" in t for t in testi), "giro 1: due avvisi (il massimo) e il conto degli altri")
coda = d["stato"]["coda_avvisi"]
ok({c["id"] for c in coda} == {"pvp-601", "pvp-603", "pvp-503"} and next(c for c in coda if c["id"] == "pvp-601")["chat"] == ["111"],
   "in coda: il terzo lotto, l'occasione scoperta dopo e la copia non arrivata a uno dei due")
ok("pvp-504" not in per and "pvp-502" in per, "lotto senza data da oltre sei mesi: tolto; ritirata al primo controllo: resta")
ok(per["pvp-601"]["termine"] == g(24, "12:00") and any("offerte entro" in t and "vendita" in t for t in testi), "l'avviso dice entro quando offrire")
REGOLA[0] = lambda m, d: R(200, {"ok": True})
ELENCO = RuntimeError("PVP giù")
SCHEDE["501"] = scheda(g(20), g(19), 2000)
stato_f = tmp / "aste.json"
s_ = json.loads(stato_f.read_text())
for a in s_["aste"]:
    if a.get("ritiro"):
        a["ritiro"]["ultimo"] = g(-1)
    a["letta"] = g(-1)
stato_f.write_text(json.dumps(s_))
d, per, testi = giro()
a111 = [x[1]["text"] for x in TG if x[1]["chat_id"] == "111"]
ok(sum("601" in t for t in a111) == 1 and not any("601" in t for t in testi), "giro 2: la copia mancata arriva solo a chi non l'aveva avuta")
s_ = json.loads(stato_f.read_text())
s_["aggiornato"], s_["stato"]["ultimo_ok"]["PVP"] = g(0), g(-6)
stato_f.write_text(json.dumps(s_))
ELENCO = []
DAL.clear()
d, per, testi = giro()
ok(DAL[0] == (ORA - dt.timedelta(days=8)).date(), "PVP fermo da 6 giorni: al ritorno si rilegge da allora, non dagli ultimi 2 giorni")
ok("pvp-502" not in per, "giro 3: l'annuncio ritirato (due controlli) esce dalla dashboard")
ok(any("€ 3.000 → <b>€ 2.000" in t for t in testi), "asta seguita: il ribasso si vede anche se l'annuncio è vecchio")
ok(not d["stato"]["coda_avvisi"], "coda degli avvisi svuotata")
d, per, testi = giro()
ok(not testi, "giro 4 senza novità: nessun messaggio")

M.manda_avvisi(cfg, {}, [lotto(900, termine=g(-1), titolo="Autovettura tardi")], [lotto(900)], [], M.regole_avviso(cfg), extra.Registro({}), "subito", ORA)
ok(not any("tardi" in str(x) for x in TG), "termine per le offerte già passato: niente avviso")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
