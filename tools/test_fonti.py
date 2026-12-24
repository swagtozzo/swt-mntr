#!/usr/bin/env python3
"""Prove delle fonti aggiuntive e dei segnali della 3.1 (AsteBusiness, Affide, email, tipi PVP, auto a prezzo basso, titoli).
Pagine ricostruite sul modello di quelle vere, nessuna rete. Uso: python tools/test_fonti.py"""
import datetime as dt
import email.message
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(TELEGRAM_BOT_TOKEN="123:SEGRETO", TELEGRAM_CHAT_ID="111", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import extra  # noqa: E402
import fonti  # noqa: E402
import monitor as M  # noqa: E402

ERR = [0]
fonti.time.sleep = M.time.sleep = lambda s: None
M.log = lambda *a: None


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


class R:
    def __init__(self, testo="", j=None, codice=200):
        self.text, self._j, self.status_code, self.ok = testo, j, codice, codice < 400
    def json(self): return self._j
    def raise_for_status(self):
        if not self.ok:
            raise M.requests.HTTPError(str(self.status_code))


ORA = extra.ora_italia().replace(second=0, microsecond=0)
g = lambda n, o="14:00": (ORA + dt.timedelta(days=n)).strftime("%Y-%m-%dT") + o  # noqa: E731
it = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"  # noqa: E731

print("1. AsteBusiness: lotti, non aste")
def carta(id_, titolo, prezzo, n, etichetta="attuale"):
    return f"""<div class="row"><div style="background: url('https://img/{id_} a.jpg')"></div><div class="col"><span>Lotto {n}</span>
    <h3 class="auction-title-al"><a href="https://ab.it/it/scheda-lotto/x/{id_}-bene"><div>{titolo}</div></a></h3>
    <div class="auction-card-description">Descrizione di {titolo}</div>
    <p><i class="magro-placeholder"></i> Ostra Vetere, Ancona, Marche</p>
    <h5>Prezzo {etichetta}:</h5><h4>{prezzo} €</h4><h5>Termine</h5><strong><h4>{it(g(20))}</h4><h4>14:00</h4></strong></div></div>"""
ASTA = {"id": 3354, "auctionName": "Autovetture e attrezzature", "auctionNumber": "12", "experimentReducedPrice": "50", "experimentNumber": "3",
        "auctionLotNumber": 3, "auctionMunicipality": "Più località", "auctionProvince": "Ancona", "auctionRegion": "Marche",
        "experimentDateStopFull": g(20).replace("T", " ") + ":00", "category": "Beni mobili", "url": "https://ab.it/asta/3354"}
REGOLA = "<p>Cauzione: 1.000,00 € + <a>Depositi Specifici</a></p><p>Tutti i lotti prevedono la possibilità di formulare offerte minime a partire dal 75% del prezzo base.</p>"
PAG = "<html><body>" + REGOLA + carta(1, "LOTTO COSTITUITO DA TUTTI I LOTTI", "32.500,00", 1) + carta(2, "Audi Q3 35 TDI S tronic anno 2023", "11.500,00", 2) \
    + carta(3, "Scooter SYM Joymax Z+ 300 anno 2024", "1.500,00", 3) + "</body></html>"
class SessAB:
    headers = {}
    def get(self, url, **k):
        if url.endswith("online-auction"):
            return R(j={"last_page": 1, "data": [ASTA, {**ASTA, "id": 9, "auctionName": "3452-4677002", "idInserzioneEspVendita": 777},
                                                 {**ASTA, "id": 10, "auctionName": "Alfa Romeo Stelvio", "url": "https://ab.it/asta/10"}]})
        return R(PAG if url.endswith("3354") else "<html><body><p>Cauzione: 2.000,00 € Saldo</p>" + REGOLA.split("</a></p>")[1] + carta(5, "Alfa Romeo Stelvio 2.2 anno 2020", "10.000,00", 1, "base") + "</body></html>")
u = list(M.astebusiness_scarica(SessAB()))
per = {a["id"]: a for a in u}
ok({"astebus-3354", "astebus-3354-2", "astebus-3354-3", "astebus-10"} <= set(per), "3 lotti da un'asta, e un ID che non cambia per le aste con un solo lotto")
a = per["astebus-3354-2"]
ok(a["prezzo_base"] == 11500 and a["ribasso_pct"] == 50 and a["scadenza"] == g(20) and a["categoria"] == "auto_moto" and a["citta"] == "Ostra Vetere"
   and a["immagine"] == "https://img/2%20a.jpg", "Audi Q3: € 11.500, −50%, termine, luogo e foto")
ok(per["astebus-10"]["prezzo_base"] == 10000 and per["astebus-10"]["ribasso_pct"] == 50, "Stelvio: € 10.000 (non € 50) e −50%")
ok(per["astebus-3354"]["prezzo_base"] == 32500 and per["astebus-3354"]["titolo"].startswith("Asta completa"), "lotto unico con tutto: riconosciuto")
ok(all((x["prezzo_base"] or 1000) > 100 for x in u), "nessuna percentuale scambiata per un prezzo")
ok(per["astebus-10"]["cauzione"] == 2000 and per["astebus-10"]["offerta_minima"] == 7500 and not a.get("cauzione") and not a.get("offerta_minima")
   and a["descrizione"].startswith("Ammesse offerte dal 75%"), "cauzione e offerta minima solo quando sono certe")
ok(M.vuoto("x", "y", "z", "w").get("citta") == per["astebus-3354"]["citta"] or per["astebus-3354"]["citta"] == "Ostra Vetere", "\"Più località\" non è un comune")
v = fonti.astebusiness_lotti("<html>cambiata</html>", ASTA, M.vuoto, M.regione_canonica)
ok(len(v) == 1 and v[0]["prezzo_base"] is None, "pagina non leggibile: l'asta resta, senza prezzo inventato")

print("2. Affide (pegni)")
def pagina_affide(i, desc, prezzo, fine):
    j = {"@context": "https://schema.org", "@type": "Product", "name": f"Lotto {i}", "description": desc, "image": ["https://img/a.jpg"],
         "offers": {"@type": "Offer", "validThrough": fine + ":00+01:00", "priceSpecification": {"price": prezzo}, "seller": {"name": "Roma, Piazza"}}}
    return f'<html><script type="application/ld+json">{json.dumps(j)}</script></html>'
tra = lambda ore: (ORA + dt.timedelta(hours=ore)).strftime("%Y-%m-%dT%H:%M")  # noqa: E731
LOTTI = {"501": pagina_affide(501, "Collana oro giallo 18 kt, difetti - Grammi 21,5 (#of16,1g)", 1200, tra(2)),
         "502": pagina_affide(502, "Orologio Rolex Datejust acciaio - Grammi 60", 2500, tra(30)),
         "503": pagina_affide(503, "Bracciale oro bianco - Grammi 10 (#of7,5g)", 560, tra(2))}
APERTE = []
class SessAf:
    headers = {}
    def get(self, url, params=None, **k):
        if "aste-online" in url:
            return R('<a href="/c/auction-228/9640/">')
        if "auction-228" in url:
            return R("".join(f'<a href="/c/lot-229/{i}/">' for i in LOTTI))
        if "lot-status" in url:
            return R(j=[{"uid": 501, "gebot": {"value": 1250}}, {"uid": 503, "gebot": {"value": 740}}])
        i = url.rstrip("/").rsplit("/", 1)[1]
        APERTE.append(i)
        return R(LOTTI[i])
mem = {}
u = {a["id"]: a for a in fonti.affide_scarica(SessAf(), M.vuoto, mem, ORA, log=M.log)}
a = u["affide-501"]
ok(a["oro_fino"] == 16.1 and a["grammi"] == 21.5 and a["prezzo_base"] == 1200 and a["scadenza"] == tra(2) and "#of" not in a["titolo"], "grammi di oro fino, prezzo e chiusura dalla scheda")
list(fonti.affide_scarica(SessAf(), M.vuoto, mem, ORA, log=M.log))
ok(len(APERTE) == 3, "ogni scheda si apre una volta sola")
off = fonti.affide_offerte(SessAf(), ["501", "502", "503"], M.log)
uc = fonti.ultima_chiamata(list(u.values()), off, 115.0, ORA, 3, 0.8)
ok([x[3]["id"] for x in uc] == ["affide-501"], "in chiusura: solo quello che con l'offerta attuale resta sotto l'80% dell'oro (67% sì, 86% no)")
F = M.Filtri({"categorie": {"orologi_gioielli": True}, "lista": [{"nome": "Oro", "parole": ["oro giallo", "oro 18 kt", "sterlina"]}, {"nome": "Orologi", "parole": ["rolex"]}]})
for x in u.values():
    x["categoria"] = "orologi_gioielli"
    F.tieni(x)
ok(not u["affide-501"]["lista"] and u["affide-502"]["lista"] == ["Orologi"], "\"oro giallo\" della tua lista non scatta su ogni pegno; il Rolex sì")
ok(F.lista.trova({**M.vuoto("PVP", "pvp-1", "Collana in oro giallo", "x")}) == ["Oro"], "sul PVP la voce \"oro giallo\" vale come prima")
TG = []
M.telegram_invia = lambda t, k=None: TG.append(t) or True
M.session = SessAf
reg = extra.Registro({})
n1 = M.pegni_in_chiusura({}, list(u.values()), set(), 115.0, ORA, {}, reg)
n2 = M.pegni_in_chiusura({}, list(u.values()), set(), 115.0, ORA, {}, reg)
ok((n1, n2) == (1, 0) and "€ 1.250" in TG[0] and "(68%)" in TG[0] and "diritti d'asta esclusi" in TG[0], "messaggio unico per lotto, con prezzo attuale e avvertenza")

print("3. email dei portali")
HTML = """<html><body><a href="https://www.gobid.it/privacy">Privacy</a><table>
<tr><td><a href="https://www.gobid.it/it/lotto/111?utm_source=mail"><img src="https://cdn/x.jpg" alt=""></a>
<h3><a href="https://www.gobid.it/it/lotto/111?utm_source=mail">BMW 320d Touring anno 2019</a></h3><p>Prezzo € 6.500,00 - scade il 15/01/2027 ore 15:30</p></td></tr>
<tr><td><a href="https://www.gobid.it/it/lotto/112">Dettagli</a><b>Stampante 3D Bambu Lab X1</b><p>Offerta attuale 300 €</p></td></tr></table>
<a href="https://www.gobid.it/disiscriviti">Disiscriviti</a></body></html>"""
u = fonti.lotti_da_email(HTML, "Nuovi lotti", "Gobid", M.vuoto)
ok(len(u) == 2 and u[0]["titolo"] == "BMW 320d Touring anno 2019" and u[0]["prezzo_base"] == 6500 and u[0]["scadenza"] == "2027-01-15T15:30", "titolo, prezzo e data di ogni lotto")
ok(u[1]["titolo"] == "Stampante 3D Bambu Lab X1" and u[1]["prezzo_base"] == 300, "\"Dettagli\" non diventa il titolo")
def posta(uid, da, corpo=HTML):
    m = email.message.EmailMessage()
    m["From"], m["Subject"] = da, "Avviso"
    m.set_content("testo"); m.add_alternative(corpo, subtype="html")
    return uid, m.as_bytes()
class Imap:
    CASELLA, COMANDI = [posta(1, "Gobid <news@mail.gobid.it>"), posta(2, "Truffa <x@gobid.it.evil.com>"), posta(3, "Amico <a@gmail.com>")], []
    def __init__(self, server): pass
    def login(self, u, p): pass
    def select(self, c, readonly=False): Imap.COMANDI.append(("select", readonly))
    def response(self, c): return c, [b"77"]
    def uid(self, cmd, *a):
        Imap.COMANDI.append((cmd,))
        if cmd == "search":
            return "OK", [b" ".join(str(n).encode() for n, _ in self.CASELLA)]
        return "OK", [(b"x", dict(self.CASELLA)[int(a[0])]), b")"]
    def logout(self): pass
mem = {}
leggi = lambda: list(fonti.posta_scarica("u", "p", "", mem, M.vuoto, log=M.log, imap=Imap))  # noqa: E731
u, v = leggi(), leggi()
ok(len(u) == 2 and not v and mem["uid"] == 3, "solo i portali conosciuti, ogni email una volta sola")
ok(("select", True) in Imap.COMANDI and {c[0] for c in Imap.COMANDI} == {"select", "search", "fetch"}, "casella in sola lettura")
x = {**u[0], "categoria": "altro", "visto_il": g(0)}
ok(M.Filtri({"categorie": {}}).tieni(x) and M.regola_che_scatta(x, []) == "Da Gobid (avviso email)", "tenuto e avvisato sempre: la ricerca l'hai scelta tu")
senza = {**u[1], "categoria": "altro"}
ok("Bambu Lab" in M.messaggio(senza, "Avviso"), "avviso senza data di chiusura: il messaggio parte lo stesso")

print("4. auto a prezzo basso per l'anno")
def auto(t, p, **k): return {**M.vuoto("PVP", "pvp-1", t, "x"), "categoria": "auto_moto", "prezzo_base": p, **k}
for t, p, si in (("Peugeot 208 immatricolata 2022", 4500, True), ("Fiat Panda anno 2022", 12000, False), ("Vespa Primavera 125 IMMATRICOLAZIONE: 06/2024", 2560, True),
                 ("Audi A4 anno 2019 incidentata", 3000, False), ("Quota di 1/2 di Fiat 500 anno 2020", 1000, False), ("Fiat Punto anno 2006", 500, False),
                 ("Ford Transit anno 2020", None, False), ("Semirimorchio Cardi anno 2020", 3000, False)):
    ok(bool(M.auto_sottoprezzo(auto(t, p))) == si, f"{t} a {p}: {'sì' if si else 'no'}")
a = auto("Dacia Sandero anno 2018", 1800)
M.valuta_occasione(a, {}, {"punti_min": 3}, g(0)[:10])
ok(a["occasione"] and a["occasione"]["punti"] == 3, "basta da solo per l'avviso Occasione")

print("5. titoli")
for t, atteso in (("LOTTO 83A - MOTOCICLO APRILIA TG. AM75625PROVVISTA DI CHIAVE,SPROVVISTA DI DOCUMENTI", "Motociclo Aprilia tg. AM75625 Provvista di Chiave, Sprovvista di Documenti"),
                  ("Lotto 3: BMW 320d Touring", "BMW 320d Touring"), ("Lotto unico", "Lotto unico"), ("Lotto di abbigliamento donna", "Lotto di abbigliamento donna"),
                  ("Audi Q3 35 TDI S tronic", "Audi Q3 35 TDI S tronic"),
                  ("Lotto moto BMW", "Lotto moto BMW"), ("LOTTO N. 12 – Autocarro Iveco", "Autocarro Iveco")):
    r = M.titolo_breve(t)
    ok(r == atteso, f"{t[:45]!r} -> {r!r}")

print("6. PVP: tipi mai letti e lotti dal titolo generico")
cfg = {"categorie": {"auto_moto": True}, "lista": [{"nome": "Orologi", "parole": ["rolex"]}],
       "fonti": {"demanio": False, "industrial_discount": False, "astebusiness": False, "gobid": False, "affide": False},
       "avvisi": [{"nome": "Auto", "categorie": ["auto_moto"]}], "occasioni": {"punti_min": 3}, "riepilogo_ora": None}
def annuncio(n, t, tipo="MOBILI", cat="ALTRA_CATEGORIA"):
    return {"id": n, "tipoLotto": tipo, "categoriaLotto": cat, "descLotto": t, "dataPubblicazione": g(0)[:10], "dataOraVendita": g(25), "prezzoBaseAsta": 1000,
            "indirizzo": {"citta": "Milano", "provincia": "Milano"}, "tribunale": "T", "procedura": str(n), "numeroLotto": "1"}
DATI = {"MOBILI": [annuncio(1, "Beni vari come da perizia"), annuncio(2, "Arredi e altro"), annuncio(3, "VENDITA DI TEST autovettura")],
        "ALTRO": [annuncio(4, "Volkswagen Up", "ALTRO")], "AZIENDE": [annuncio(5, "Marchio Rolexina e avviamento", "AZIENDE")]}
CHIESTI = []
def scarica(s, tipo, dal, c=None):
    CHIESTI.append((tipo, dal))
    if tipo == "VALORI/CREDITI":
        raise M.requests.ConnectionError("giù")
    yield from DATI.get(tipo, [])
class SessPVP:
    headers = {}
    def get(self, url, **k):
        n = int(url.split("/vendite/")[1].split("/")[0])
        beni = {1: [{"descrizione": "Orologio Rolex Submariner con scatola"}], 2: [{"descrizione": "Arredi e altro"}]}.get(n, [])
        APERTE.append(n)
        return R(j={"messaggio": "Ok", "body": {"impoBaseAsta": 1000, "dataVendita": it(g(25)), "oraVendita": "14:00", "siti": [], "beni": beni}})
tmp = Path(tempfile.mkdtemp())
M.DATI_DIR, M.pvp_scarica, M.session = tmp, scarica, SessPVP
M.carica_impostazioni = lambda: json.loads(json.dumps(cfg))
M.carica_utente = lambda: {"fav": {}, "stati": {}, "note": {}}
M.pvp_mappa_regioni = lambda s: {"milano": "Lombardia"}
M.cerca_foto = lambda *a, **k: None
M.calcola_dintorni = lambda *a, **k: 0
extra.prezzi_metalli = lambda cfg, stato: {}
AVV = []
M.telegram_avviso = lambda a, r, c=None: AVV.append((a["id"], r)) or []
vecchie = [{**M.vuoto("PVP", f"pvp-{100 + i}", f"Fiat Panda anno 2022 numero {i}", "https://p"), "categoria": "auto_moto", "prezzo_base": 3000, "scadenza": g(9),
            "visto_il": g(-3), "regione": "Lombardia", "portali": [], "portali_v": M.PORTALI_V, "letta": g(0)} for i in range(15)]
(tmp / "aste.json").write_text(json.dumps({"aggiornato": g(-1), "aste": vecchie, "stato": {"fonti_inizializzate": ["PVP"], "pvp_recupero_fatto": True}}))
(tmp / "archivio.json").write_text("[]")
def giro():
    AVV.clear(); TG.clear(); APERTE.clear(); CHIESTI.clear()
    M.main()
    d = json.loads((tmp / "aste.json").read_text())
    return d, {a["id"]: a for a in d["aste"]}
d, per = giro()
ok(dict(AVV).get("pvp-1") == "Nella tua lista: Orologi" and "Rolex" in per["pvp-1"]["beni"], "\"Beni vari\" con dentro un Rolex: trovato e avvisato")
ok("pvp-2" not in per and "pvp-3" not in per, "arredi generici e vendite di prova: fuori")
ok(dict(AVV).get("pvp-4") == "Auto" and "pvp-5" not in per, "Volkswagen Up in \"Altro\": avvisata; cessioni d'azienda lontane: fuori")
ok(d["fonti"]["PVP"]["ok"] and "VALORI/CREDITI" not in d["stato"]["pvp_tipi"] and "ALTRO" in d["stato"]["pvp_tipi"], "un tipo secondario giù non ferma il PVP e si ritenta")
dig = [t for t in TG if "occasioni già aperte" in t]
ok(len(dig) == 1 and "15 occasioni" in dig[0] and len(dig[0]) < 4000 and not any(i.startswith("pvp-10") for i, _ in AVV), "15 occasioni già aperte: un messaggio solo, non 15")
d, per = giro()
ok(not AVV and not TG and 2 not in APERTE and "pvp-1" in per, "giro dopo: niente ripetuto, il lotto generico non si riapre")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
