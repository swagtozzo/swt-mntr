#!/usr/bin/env python3
"""
Monitor Aste — raccoglie aste da più portali, le filtra secondo config.yaml,
aggiorna docs/data/aste.json (letto dalla dashboard) e invia avvisi Telegram
per i lotti nuovi che rispettano le regole.

Fonti:
  - PVP  (Portale Vendite Pubbliche, Ministero della Giustizia) — API JSON pubblica
  - Gobid (gobid.it) — letto dal PC di casa (cartella pc/), caricato in gobid/gobid.json
  - Agenzia del Demanio, Industrial Discount
  - AsteBusiness (lotto per lotto), Affide e ProntoPegno (aste dei pegni), email di avviso dei portali: fonti.py

Variabili d'ambiente (segreti GitHub):
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID  (se mancano, gli avvisi vengono saltati)
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import unicodedata
import sys
import time
import traceback
from pathlib import Path

import requests
import yaml
from bs4 import BeautifulSoup

import esiti
import extra
import fonti
import utente as U
import valore
from cifra import cifra, decifra, e_cifrato

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.yaml"

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
TZ = extra.TZ   # Europe/Rome, ora legale compresa
VERSIONE = "3.4"

CATEGORIE_LABEL = {
    "auto_moto": "Auto e moto",
    "immobili": "Immobili",
    "macchinari": "Macchinari e attrezzature",
    "orologi_gioielli": "Orologi, gioielli e preziosi",
    "collezionismo": "Collezionismo e retrogaming",
    "tech": "Tech, foto e musica",
    "moda_lusso": "Moda, sneakers e lusso",
    "sport_outdoor": "Sport e outdoor",
    "nautica": "Nautica",
    "arte": "Quadri, statue e antiquariato",
    "altro": "Altro",
}

# Mappatura categorie PVP -> categorie del monitor
PVP_CAT = {
    "AUTOVEICOLI_E_CICLI": "auto_moto",
    "NAUTICA": "nautica",
    "ARTE_OREF_OROL_ANTIQ": "orologi_gioielli",
    "ABBIGLIAMENTO_E_CALZATURE": "moda_lusso",
    "MACCHINARI_UT_MAT_PRIME": "macchinari",
}

# Parole che classificano il testo libero (usate per Gobid e per lotti PVP generici)
CLASSIFICA = [
    ("orologi_gioielli", r"orolog|rolex|\bomega\b|seiko|\btudor\b|cartier|patek|audemars|panerai|breitling|gioiell|preziosi|\boro\b|diamant|brillant|sterlin[ae]|marengh|krugerrand|lingott|\bcarati\b|\b18\s?kt?\b"),
    ("collezionismo", r"figurin|album panini|pok[eé]mon|magic:? the gathering|yu-?gi-?oh|carte collezionabil|trading card|\btcg\b|\blego\b|action figure|funko|hot wheels|modellin[oi]|modellismo|trenin[oi] elettric|m[äa]rklin|retro-?gaming|videogioch|\bnintendo|game ?boy|super nintendo|\bsnes\b|\bn64\b|gamecube|sega (?:mega|master|saturn|dreamcast|game)|mega ?drive|dreamcast|\batari\b|neo ?geo|cabinato arcade|\barcade\b|flipper|juke-?box|vinil[ei]|dischi in vinile|33 giri|45 giri|fumett|\bmanga\b|numismatic|monete da collezione|francobolli|filatel|giocattoli d.epoca|playstation (?:1|one|2)\b|\bpsx\b|\bps1\b|\bps2\b|console (?:per |di )?(?:video)?giochi"),
    ("tech", r"\biphone|\bipad|macbook|\bimac\b|mac (?:mini|studio|pro)|apple watch|airpods|fotocamer|macchin[ae] fotografic|\breflex\b|mirrorless|\bleica\b|hasselblad|fujifilm|obiettiv[oi] (?:fotografic|canon|nikon|sony|sigma|zeiss|tamron)|\bdron[ie]\b|\bdji\b|gopro|playstation ?5|\bps5\b|xbox|nintendo switch|scheda video|\brtx ?\d|stampant[ei] 3d|bambu ?lab|\bprusa\b|chitarr|\bfender\b|\bgibson\b|\bmarshall\b|sintetizzator|\bsynth|pianoforte digitale|giradischi|\bhi-?fi\b|mcintosh|marantz|bang ?& ?olufsen|\bsonos\b"),
    ("moda_lusso", r"borse?\b|louis vuitton|\bgucci\b|\bprada\b|\bherm[eè]s\b|\bchanel\b|\bdior\b|balenciaga|moncler|abbigliament|calzatur|scarpe|sneaker|\bjordan\b|yeezy|nike dunk|off-white|pellett|capi d"),
    ("nautica", r"\bbarca|\bbarche|gommon|natante|imbarcazion|motoscaf|fuoribordo|veliero|yacht|\bgozzo|cabinato"),
    ("sport_outdoor", r"\bsurf|\bsup\b|kitesurf|windsurf|\bbici|biciclett|e-?bike|casco moto|tuta moto|dainese|alpinestars|palestra|fitness|tapis|attrezzatura sportiv|\bski\b|\bsci\b|snowboard|colnago|pinarello|cinelli"),
    ("auto_moto", r"\bauto\b|autovettur|automobil|\bmoto\b|motocicl|motoveicol|scooter|ciclomotor|furgon|\bfiat\b|\bbmw\b|\baudi\b|mercedes|volkswagen|\bvw\b|\bford\b|toyota|renault|peugeot|alfa romeo|porsche|ferrari|lamborghini|maserati|jeep|land rover|ducati|yamaha|honda|kawasaki|harley|vespa|piaggio|quad\b|\blancia (?:y|ypsilon|delta|thema|musa|fulvia|flavia|phedra|voyager)|citro[eë]n|\bopel\b|[sš]koda|\bseat (?:ibiza|leon|arona|ateca|alhambra|tarraco)|nissan|suzuki|hyundai|\bkia\b|\bdacia\b|subaru|\bmazda\b|mitsubishi|\biveco\b|\bsmart (?:for|brabus)|\bmini (?:cooper|one|countryman|clubman)|volvo|lexus|jaguar|\btesla\b|abarth|triumph|\bktm\b|aprilia|guzzi|benelli|\bsym\b|kymco|husqvarna motorcycles|royal enfield|lambretta|autocaravan|\bcamper\b|motorhome|tg\. ?[a-z]{2} ?\d{3} ?[a-z]{2}\b"),
    ("macchinari", r"macchinar|macchine|attrezzatur|tornio|fresatric|centr[oi] di lavoro|escavator|muletto|carrell[oi] elevator|\bgru\b|compressor|\bpress[ae]\b|impianto|utensil|trattor|rimorchi|semirimorchi|camion"),
    ("immobili", r"immobil|appartament|villa\b|villino|terreno|capannon|negozio|abitazion|fabbricat|box auto|garage"),
]
# Quadri, statue e antiquariato: non interessano, finiscono in una categoria a parte (spenta)
RX_ARTE = re.compile(r"dipint|\bquadr[oi]\b(?! elettric| comandi| di comando)|olio su (?:tela|tavola)|acquerell|litografi|serigrafi|incision[ei]|\bstamp[ae] antic|scultur|\bstatu[ae]|bronzett|opere? d.arte|antiquariat|mobil[ei] (?:antic|d.epoca)|\bpittor|tappet[oi] persian|icona sacra", re.I)
CLASSIFICA = [(c, re.compile(p, re.I)) for c, p in CLASSIFICA]
_CL = dict(CLASSIFICA)
# se il testo parla anche di questi, non è "solo arte" (es. "orologio e quadro", "carte Pokémon e stampe")
RX_NON_ARTE = re.compile("|".join(_CL[c].pattern for c in ("orologi_gioielli", "collezionismo", "tech")), re.I)
NUOVE_CATEGORIE = {"collezionismo", "tech", "arte"}


def testo_di(a) -> str:
    """Tutto quello che si sa del bene: titolo, descrizione e testo dei singoli beni letto nella scheda."""
    return " ".join(x for x in (a.get("titolo"), a.get("descrizione"), a.get("beni")) if x)


PEGNI = ("Affide", "ProntoPegno")
RX_METALLO = re.compile(r"\b(?:in |d['’])?(?:oro|argento|platino)\b(?:\s+(?:giallo|bianco|rosa|rosso|e|\d+\s*(?:kt?|carati)?\b|kt|carati))*", re.I)


def testo_ricerca(a) -> str:
    """Testo su cui si cercano la tua lista e le parole chiave. Nelle aste dei pegni OGNI lotto è "oro giallo 18 kt":
    lì il metallo non fa scattare la lista (ci pensa l'avviso sui pegni in chiusura), marche e monete sì."""
    t = testo_di(a)
    return RX_METALLO.sub(" ", t) if a.get("fonte") in PEGNI else t


def categoria_pvp(cat_pvp: str, testo: str, tipo: str = "MOBILI") -> str:
    """Categoria per un lotto non immobiliare del PVP: la categoria del portale, corretta col testo.
    Aziende, quote, crediti, marchi e brevetti restano "altro": passano solo in Abruzzo o con le tue parole."""
    if tipo in ("AZIENDE", "VALORI/CREDITI") or cat_pvp in ("MARCHI", "BREVETTI"):
        return "altro"
    dal_testo = classifica_testo(testo, mobile=True)
    if dal_testo in NUOVE_CATEGORIE:
        return dal_testo
    if cat_pvp == "ARTE_OREF_OROL_ANTIQ" and dal_testo not in ("orologi_gioielli", "altro"):
        return dal_testo
    return PVP_CAT.get(cat_pvp) or dal_testo


def riclassifica(a):
    """Lotti già in dashboard, classificati con le regole vecchie: li sposta nelle categorie nuove."""
    if a.get("categoria") == "immobili":
        return
    if a.get("fonte") in PEGNI or a.get("tipo_pvp"):
        return
    nuova = classifica_testo(testo_di(a), mobile=True)
    if nuova in NUOVE_CATEGORIE:
        a["categoria"] = nuova


# ---------------------------------------------------------------- utilità

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def oggi() -> dt.date:
    return extra.oggi()


def pulisci_errore(e) -> str:
    """Testo di un errore da scrivere nei log (che sono PUBBLICI) o in dashboard: senza token né ID delle chat."""
    s = re.sub(r"/bot[^/\s]+/", "/bot***/", str(e))
    for c in telegram_chat():
        s = s.replace(c, "***")
    return s


def errore_breve(e) -> str:
    """Errore di una fonte detto in modo comprensibile (finisce in dashboard)."""
    if isinstance(e, (requests.ConnectionError, requests.Timeout)):
        return "il sito non risponde: riprovo al prossimo giro, senza perdere aste"
    return pulisci_errore(e)[:300]


def norm_luogo(s: str) -> str:
    """'L'Aquila' / 'L AQUILA' / 'Forlì' -> 'l aquila' / 'forli'."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]+", " ", s).strip()


def kw_regex(parole):
    parole = [p.strip() for p in parole or [] if p and p.strip()]
    if not parole:
        return None
    pat = "|".join(r"(?<!\w)" + re.escape(p) + r"(?!\w)" for p in sorted(parole, key=len, reverse=True))
    return re.compile(pat, re.I)


def classifica_testo(testo: str, mobile: bool = False) -> str:
    """mobile=True: il bene è sicuramente mobile, quindi mai 'immobili'."""
    if RX_ARTE.search(testo or "") and not RX_NON_ARTE.search(testo or "") \
            and (mobile or not _CL["immobili"].search(testo or "")):
        return "arte"
    for cat, rx in CLASSIFICA:
        if mobile and cat == "immobili":
            continue
        if rx.search(testo or ""):
            return cat
    return "altro"


class _Svelto(requests.adapters.HTTPAdapter):
    """Un sito che non apre nemmeno la connessione si scopre in 12 secondi, non in 90: l'attesa lunga resta per le risposte."""
    def send(self, request, timeout=None, **k):  # noqa: D102
        return super().send(request, timeout=(12, timeout) if isinstance(timeout, (int, float)) else timeout, **k)


def session() -> requests.Session:
    s = requests.Session()
    for p in ("https://", "http://"):
        s.mount(p, _Svelto())
    s.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    return s


def get_retry(fn, tentativi=3, attesa=4):
    for i in range(tentativi):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if i == tentativi - 1:
                raise
            log("  errore, riprovo:", pulisci_errore(e)[:200])
            time.sleep(attesa * (i + 1))


# ---------------------------------------------------------------- PVP

PVP_BASE = "https://pvp.giustizia.it"
PVP_API = PVP_BASE + "/ric-496b258c-986a1b71/ric-ms/ricerca/vendite"
PVP_FILTRI = PVP_BASE + "/bo-5897bc47-986a1b71/bo-ms/filtriRicercaVendite"
PVP_DETTAGLIO = PVP_BASE + "/pvp/it/detail_annuncio.page?idAnnuncio={id}"
PVP_VENDITA = PVP_BASE + "/ve-3f723b85-986a1b71/ve-ms/vendite/{id}/restricted"


PVP_IMMAGINI = "https://resource-pvp.giustizia.it"


PORTALI_V = 4   # versione dei dati letti dalla scheda PVP: se cambia, le schede già lette vengono rilette
#                 4: termine per le offerte, cauzione e foto pubblicate sul PVP


class NonPubblica(Exception):
    """Il PVP risponde "Operazione non consentita": l'annuncio è stato ritirato o non è più pubblico."""


class PvpFermo(Exception):
    """Il PVP non risponde o ci chiede di rallentare: per questo giro si smette."""


def url_web(u: str) -> str:
    """Link http(s) valido oppure "". Alcuni gestori scrivono "www.sito.it/…" senza https://:
    in dashboard sarebbe un link rotto e Telegram rifiuterebbe l'intero avviso."""
    u = (u or "").strip().replace(" ", "%20")
    if re.match(r"(?i)^https?://[^/\s.]+\.[^/\s]+", u):
        return u
    if re.match(r"(?i)^(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:[/?#]|$)", u):
        return "https://" + u
    return ""


def link_specifico(url: str) -> bool:
    """True se il link porta a una pagina precisa e non alla home del sito (https://www.sito.it/ o /it/)."""
    resto = re.sub(r"^https?://[^/]+", "", url or "").strip("/")
    return bool(resto) and resto.lower() not in ("it", "index.php", "home", "it/home", "index.html")


def pvp_scheda(s, pvp_id: str) -> dict:
    """La scheda completa di un annuncio PVP (JSON pubblico usato dalla pagina del portale)."""
    try:
        r = s.get(PVP_VENDITA.format(id=pvp_id), timeout=30, headers={"Accept": "application/json"})
    except (requests.ConnectionError, requests.Timeout) as e:
        raise PvpFermo(str(e)) from e
    if r.status_code in (403, 404):
        try:
            messaggio_pvp = str(r.json().get("messaggio") or "")
        except (ValueError, AttributeError):
            messaggio_pvp = ""
        if r.status_code == 404 or "non consentita" in messaggio_pvp.lower():
            raise NonPubblica(pvp_id)
        raise PvpFermo(f"HTTP {r.status_code}")            # 403 senza il messaggio del PVP: è un blocco, ci si ferma
    if r.status_code in (429, 503):
        raise PvpFermo(f"HTTP {r.status_code}")
    r.raise_for_status()
    j = r.json()
    b = j.get("body", j) if isinstance(j, dict) else None
    if not isinstance(b, dict):
        raise ValueError("scheda PVP vuota")
    return b


def _positivo(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _data_pvp(g: str | None, ora: str | None) -> str | None:
    """"22/02/2027", "12:00" -> "2027-02-22T12:00"."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", (g or "").strip())
    if not m:
        return None
    d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    try:
        dt.date.fromisoformat(d)
    except ValueError:
        return None
    o = re.match(r"(\d{1,2}):(\d{2})", (ora or "").strip())
    return d + (f"T{int(o.group(1)):02d}:{o.group(2)}" if o else "")


def pvp_portali(b: dict, pvp_id: str) -> list:
    """Portali di un'asta PVP: V = dove si fa l'offerta (gestore), P = pubblicità, A = altri siti.
    Molti gestori non indicano l'indirizzo dell'inserzione ma solo la home del sito: in quel caso si usa
    il modello di ricerca che ogni sito registra sul PVP (urlRicerca con ${idInserzione}); se manca anche
    quello il link viene segnato come 'generico' e la dashboard e Telegram aprono la scheda PVP."""
    out, visti = [], set()
    for x in sorted(b.get("siti") or [], key=lambda x: 0 if x.get("flagTipoSito") == "V" else 1):
        url = url_web((x.get("urlInserizione") or "").replace("//it/", "/it/"))
        if not link_specifico(url) and "${idInserzione}" in (x.get("urlRicerca") or ""):
            url = url_web(x["urlRicerca"].replace("${idInserzione}", str(pvp_id)))
        if not url:
            url = url_web(x.get("link"))
        tipo = "V" if x.get("flagTipoSito") == "V" else "P"
        dom = re.sub(r"^https?://(www\.)?", "", url_web(x.get("link")) or url).split("/")[0]
        if url and (tipo, dom) not in visti:
            visti.add((tipo, dom))
            p = {"tipo": tipo, "nome": dom, "url": url}
            if not link_specifico(url):
                p["generico"] = True
            out.append(p)
    for x in b.get("altriSiti") or []:
        url = url_web(x.get("urlSito"))
        dom = re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
        if url and not any(o["nome"] == dom for o in out):
            out.append({"tipo": "A", "nome": dom, "url": url, "generico": not link_specifico(url)})
    return out


def pvp_foto(b: dict) -> str | None:
    """La prima foto del bene pubblicata sul PVP."""
    for bene in b.get("beni") or []:
        for x in (bene or {}).get("allegati") or []:
            l = x.get("linkAllegato") or ""
            if l.startswith("/immagini-beni/") and re.search(r"\.(?:jpe?g|png|webp)(?:\?|$)", l, re.I):
                return PVP_IMMAGINI + l.replace(" ", "%20")
    return None


def pvp_testo_beni(b: dict, titolo: str = "", massimo: int = 500) -> str:
    """Descrizione dei singoli beni, se dice qualcosa in più del titolo ("beni vari" fuori, un Rolex dentro)."""
    gia, pezzi = extra._parole(titolo), []
    for bene in b.get("beni") or []:
        t = re.sub(r"\s+", " ", (bene or {}).get("descrizione") or "").strip()
        nuove = extra._parole(t) - gia
        if len(nuove) >= 2:
            pezzi.append(t)
            gia |= nuove
    return " · ".join(pezzi)[:massimo]


def pvp_applica(a: dict, b: dict, adesso: dt.datetime):
    """Mette nel lotto quello che dice la scheda PVP: portali, stima, termine per le offerte, cauzione, foto
    e i valori che possono cambiare dopo la pubblicazione (prezzo, offerta minima, data della vendita)."""
    a["portali"] = pvp_portali(b, a["id"].split("-", 1)[1])
    a["portali_v"] = PORTALI_V
    a["letta"] = adesso.strftime("%Y-%m-%dT%H:%M")
    a.pop("ritiro", None)
    if a.get("categoria") != "immobili":
        # per i mezzi serve più testo: chilometri, danni, IVA e diritti d'asta spesso sono in fondo
        mezzo = a.get("categoria") == "auto_moto"
        beni = pvp_testo_beni(b, f"{a.get('titolo', '')} {a.get('descrizione', '')}", 1000 if mezzo else 500)
        if mezzo:
            a["beni_v"] = 2
        if beni:
            a["beni"] = beni
    stima = _positivo(b.get("impoStima"))
    if stima:
        a["stima"] = stima
    for campo, k in (("prezzo_base", "impoBaseAsta"), ("offerta_minima", "impoOffertaMinima"),
                     ("rialzo_minimo", "impoOffertaAumento"), ("cauzione", "importoCauzione")):
        v = _positivo(b.get(k))
        if v:
            a[campo] = v
    vendita = _data_pvp(b.get("dataVendita"), b.get("oraVendita"))
    if vendita and vendita[:16] != (a.get("scadenza") or "")[:len(vendita)]:
        a["scadenza"] = vendita
    termine = _data_pvp(b.get("dataTermPresOff"), b.get("oraTermPresOff"))
    if termine and (not a.get("scadenza") or termine <= a["scadenza"]):
        a["termine"] = termine
    else:
        a.pop("termine", None)
    if not a.get("immagine"):
        foto = pvp_foto(b)
        if foto:
            a["immagine"] = foto


def gestore_link(a):
    """Il portale dove si fa l'offerta, solo se il link porta all'inserzione (non alla home del sito)."""
    return next((p for p in a.get("portali") or [] if p.get("tipo") == "V" and not p.get("generico")), None)


# ---------------------------------------------------------------- foto di anteprima dai portali

FOTO_HOST = ("fallcoaste.it", "astegiudiziarie.it")   # portali che ammettono la lettura e hanno og:image
UA_FOTO = "MonitorAste/1.0 (uso personale; anteprime)"
_robots: dict = {}


def robots_ok(url: str) -> bool:
    from urllib import robotparser
    from urllib.parse import urlsplit
    u = urlsplit(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", timeout=15, headers={"User-Agent": UA_FOTO})
            # 401/403 sul robots.txt = accesso negato, 5xx = non si sa: in entrambi i casi non si legge
            vietato = r.status_code in (401, 403) or r.status_code >= 500
            rp.parse(["User-agent: *", "Disallow: /"] if vietato else r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse(["User-agent: *", "Disallow: /"])
        _robots[base] = rp
    return _robots[base].can_fetch(UA_FOTO, url)


def foto_portale(a) -> str | None:
    cand = [p["url"] for p in sorted(a.get("portali") or [], key=lambda p: 0 if p["tipo"] == "V" else 1)
            if any(p["nome"].endswith(h) for h in FOTO_HOST) and "/" in p["url"].split("://", 1)[-1].strip("/")]
    for url in cand[:2]:
        if not robots_ok(url):
            continue
        try:
            r = requests.get(url, timeout=25, headers={"User-Agent": UA_FOTO, "Accept-Language": "it-IT"})
        except requests.RequestException:
            continue
        if r.status_code != 200:
            continue
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', r.text) or \
            re.search(r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"', r.text)
        if m and not re.search(r"logo|default|placeholder", m.group(1), re.I):
            return html.unescape(m.group(1))
    return None


def cerca_foto(aste: list, massimo: int = 600):
    from concurrent.futures import ThreadPoolExecutor
    oggi_iso = oggi().isoformat()
    da_fare = [a for a in aste if a["fonte"] == "PVP" and a.get("portali") and not extra.ritirata(a) and not a.get("immagine")
               and not a.get("foto_cercata") and (a.get("scadenza") or "9999")[:10] >= oggi_iso]
    da_fare.sort(key=lambda a: (0 if (a.get("lista") or a.get("occasione") or a.get("parole")) else 1, a.get("scadenza") or "9999"))
    da_fare = da_fare[:massimo]
    trovate = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for a, img in zip(da_fare, ex.map(foto_portale, da_fare)):
            a["foto_cercata"] = True
            if img:
                a["immagine"] = img
                trovate += 1
    log(f"  Foto: cercate {len(da_fare)}, trovate {trovate}")


def pvp_arricchisci(aste: list, max_richieste: int = 600, seguite: set | None = None, adesso: dt.datetime | None = None,
                    pausa: float = 0.3, s=None) -> dict:
    """Legge le schede PVP che servono, in quest'ordine:
      1. le aste che segui, a ogni giro: così prezzo, date e ritiri si vedono anche settimane dopo la pubblicazione;
      2. le nuove; 3. lista e occasioni; 4. mezzi, orologi e gioielli; 5. tutte le altre mai lette, da quella che chiude prima.
    Un annuncio ritirato (risposta "non consentita") si segna e si salta: prima ne bastavano 15 in testa alla coda
    per bloccare la lettura di tutte le altre, a ogni giro."""
    adesso = adesso or extra.ora_italia()
    oggi_iso, seguite = adesso.date().isoformat(), seguite or set()
    conta = {"lette": 0, "ritirate": 0, "errori": 0, "restano": 0}
    aperte = [a for a in aste if a["fonte"] == "PVP" and not a.get("chiusa") and (a.get("scadenza") or "9999")[:10] >= oggi_iso
              and extra.da_ricontrollare(a, adesso)]
    recente = (adesso - dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")

    def ordine(a):
        gruppo = 0 if a["id"] in seguite else 1 if a.get("_nuova") else 2 if (a.get("lista") or a.get("occasione") or a.get("parole")) \
            else 3 if a.get("categoria") in ("auto_moto", "orologi_gioielli") else 4
        return gruppo, a.get("scadenza") or "9999"
    da_fare = sorted((a for a in aperte if ("portali" not in a or a.get("portali_v") != PORTALI_V)
                      or (a.get("categoria") == "auto_moto" and a.get("beni_v") != 2)
                      or (a["id"] in seguite and (a.get("letta") or "") < recente)), key=ordine)
    s = s or session()
    di_fila = 0
    for a in da_fare[:max_richieste]:
        senza_stima = not a.get("stima")
        try:
            pvp_applica(a, pvp_scheda(s, a["id"].split("-", 1)[1]), adesso)
            conta["lette"] += 1
            di_fila = 0
            if senza_stima and a.get("stima") and not a.get("_nuova"):
                a["_stima_nuova"] = True       # potrebbe diventare un'occasione adesso: vedi main()
        except NonPubblica:
            extra.segna_ritirata(a, adesso)
            conta["ritirate"] += 1
            di_fila = 0
        except PvpFermo as e:
            conta["errori"] += 1
            log("  PVP schede: il portale non risponde o chiede di rallentare, continuo al prossimo giro:", pulisci_errore(e)[:120])
            break
        except Exception as e:  # noqa: BLE001
            conta["errori"] += 1
            di_fila += 1
            if di_fila >= 8:
                log("  PVP schede: troppi errori di fila, continuo al prossimo giro:", pulisci_errore(e)[:120])
                break
        if pausa:
            time.sleep(pausa)
    conta["restano"] = max(0, len(da_fare) - conta["lette"] - conta["ritirate"])
    log(f"  PVP schede: lette {conta['lette']}, non più pubbliche {conta['ritirate']}, errori {conta['errori']}, "
        f"da leggere nei prossimi giri {conta['restano']}")
    return conta


def pvp_sbircia(scartati: list, gia: list, filtri, massimo: int, adesso: dt.datetime, pausa: float = 0.3, s=None) -> list:
    """Lotti mobili scartati perché il titolo non dice niente ("beni vari", "arredi e altro"): si apre la scheda UNA
    volta e si guarda che cosa c'è dentro. Torna quelli che, letti per intero, interessano.
    `gia` = ID già sbirciati (nello stato)."""
    visti, s, salvati, lette, errori = set(gia), s or session(), [], 0, 0
    for a in scartati:
        if a["id"] in visti or a.get("tipo_pvp") or a.get("categoria") == "immobili":
            continue
        if lette >= massimo or errori >= 5:
            break
        try:
            pvp_applica(a, pvp_scheda(s, a["id"].split("-", 1)[1]), adesso)
            errori = 0
        except NonPubblica:
            pass
        except PvpFermo:
            break
        except Exception:  # noqa: BLE001
            errori += 1
            continue
        lette += 1
        visti.add(a["id"])
        gia.append(a["id"])
        if a.get("beni"):
            nuova = classifica_testo(testo_di(a), mobile=True)
            if nuova not in ("altro", "macchinari"):       # "attrezzatura" c'è in metà degli arredi: non basta
                a["categoria"] = nuova
            if filtri.tieni(a):
                salvati.append(a)
        if pausa:
            time.sleep(pausa)
    del gia[:-6000]
    if lette:
        log(f"  Lotti con titolo generico aperti: {lette}, recuperati {len(salvati)}")
    return salvati


# provincia -> regione, se il PVP non risponde alla richiesta dell'elenco (433 KB, spesso in timeout)
_REGIONE_SIGLE = {
    "Abruzzo": "AQ CH PE TE", "Basilicata": "MT PZ", "Calabria": "CS CZ KR RC VV", "Campania": "AV BN CE NA SA",
    "Emilia Romagna": "BO FC FE MO PC PR RA RE RN", "Friuli Venezia Giulia": "GO PN TS UD", "Lazio": "FR LT RI RM VT",
    "Liguria": "GE IM SP SV", "Lombardia": "BG BS CO CR LC LO MB MI MN PV SO VA", "Marche": "AN AP FM MC PU",
    "Molise": "CB IS", "Piemonte": "AL AT BI CN NO TO VB VC", "Puglia": "BA BR BT FG LE TA", "Sardegna": "CA NU OR SS SU",
    "Sicilia": "AG CL CT EN ME PA RG SR TP", "Toscana": "AR FI GR LI LU MS PI PO PT SI", "Trentino Alto Adige": "BZ TN",
    "Umbria": "PG TR", "Valle d'Aosta": "AO", "Veneto": "BL PD RO TV VE VI VR"}


def regioni_di_riserva() -> dict:
    m = {extra.SIGLA_NOME[s].lower(): r for r, ss in _REGIONE_SIGLE.items() for s in ss.split()}
    m.update({"reggio di calabria": "Calabria", "reggio nell'emilia": "Emilia Romagna", "monza e della brianza": "Lombardia",
              "bolzano/bozen": "Trentino Alto Adige", "forli'-cesena": "Emilia Romagna", "valle d'aosta": "Valle d'Aosta"})
    return m


def pvp_regioni(s, stato: dict, oggi_iso: str) -> dict:
    """Mappa provincia -> regione, tenuta nello stato e riletta una volta al mese."""
    m = stato.get("pvp_regioni") or {}
    if m.get("mappa") and (m.get("il") or "") >= (dt.date.fromisoformat(oggi_iso) - dt.timedelta(days=30)).isoformat():
        return m["mappa"]
    try:
        mappa = pvp_mappa_regioni(s)
        if mappa:
            stato["pvp_regioni"] = {"il": oggi_iso, "mappa": mappa}
            return mappa
    except Exception as e:  # noqa: BLE001
        log("  PVP: elenco delle regioni non disponibile, uso quello salvato:", pulisci_errore(e)[:120])
    return {**regioni_di_riserva(), **(m.get("mappa") or {})}


def pvp_mappa_regioni(s) -> dict:
    """provincia (descrizione) -> regione."""
    r = get_retry(lambda: s.get(PVP_FILTRI, timeout=40), tentativi=2)
    r.raise_for_status()
    mappa = {}
    for naz in r.json()["body"]["nazioni"]:
        for reg in naz.get("regioni", []):
            for prov in reg.get("province", []):
                mappa[prov["descProvincia"].strip().lower()] = reg["descRegione"]
    return mappa


def pvp_scarica(s, tipo: str, dal: dt.date, categoria: str | None = None):
    """Scarica lotti PVP pubblicati da `dal` in poi (ordinati per pubblicazione decrescente)."""
    body = {"tipoLotto": tipo, "nazione": "ITA"}
    if categoria:
        body["categoriaLotto"] = categoria
    page, size = 0, 500
    while True:
        url = f"{PVP_API}?language=it&page={page}&size={size}&sort=dataPubblicazione,desc"
        r = get_retry(lambda: s.post(url, json=body, timeout=90,
                                     headers={"Accept": "application/json"}))
        r.raise_for_status()
        b = r.json()["body"]
        contenuto = b.get("content") or []
        vecchi = False
        for x in contenuto:
            pub = x.get("dataPubblicazione")
            if pub and dt.date.fromisoformat(pub) < dal:
                vecchi = True
                continue
            yield x
        log(f"  PVP {tipo}{'/' + categoria if categoria else ''} pagina {page}: {len(contenuto)} lotti")
        if vecchi or b.get("last") or not contenuto:
            break
        page += 1
        time.sleep(0.5)


def pvp_normalizza(x: dict, regioni: dict) -> dict:
    ind = x.get("indirizzo") or {}
    prov = (ind.get("provincia") or "").strip()
    cat_pvp = x.get("categoriaLotto") or ""
    testo = x.get("descLotto") or ""
    if x.get("tipoLotto") == "IMMOBILI":
        cat = "immobili"
    else:
        cat = categoria_pvp(cat_pvp, testo, x.get("tipoLotto") or "MOBILI")
    vendita = x.get("dataOraVendita") or x.get("dataVendita")
    return {
        "id": f"pvp-{x['id']}",
        "fonte": "PVP",
        "titolo": (testo[:140] + "…") if len(testo) > 140 else testo,
        "descrizione": testo[:400] if len(testo) > 140 else "",
        "categoria": cat,
        "categoria_portale": cat_pvp.replace("_", " ").title(),
        "prezzo_base": x.get("prezzoBaseAsta") or None,
        "offerta_minima": x.get("offertaMinima") or None,
        "rialzo_minimo": x.get("rialzoMinimo") or None,
        "ribasso_pct": None,
        "citta": ind.get("citta") or "",
        "provincia": prov,
        "regione": regioni.get(prov.lower(), ""),
        "lat": (ind.get("coordinate") or {}).get("latitudine"),
        "lon": (ind.get("coordinate") or {}).get("longitudine"),
        "scadenza": vendita,
        "vendita_lista": vendita,
        "pubblicata": x.get("dataPubblicazione"),
        "tribunale": (x.get("tribunale") or "").replace("Tribunale di ", "Trib. ").title(),
        "procedura": x.get("procedura"),
        "lotto": x.get("numeroLotto"),
        "immagine": None,
        "url": PVP_DETTAGLIO.format(id=x["id"]),
        **({"tipo_pvp": x["tipoLotto"]} if x.get("tipoLotto") in ("AZIENDE", "VALORI/CREDITI") else {}),
    }


GOBID = "https://www.gobid.it"


def vuoto(fonte: str, id_: str, titolo: str, url: str) -> dict:
    """Scheletro di un lotto con tutti i campi."""
    return {
        "id": id_, "fonte": fonte, "titolo": titolo, "descrizione": "", "categoria": "altro",
        "categoria_portale": "", "prezzo_base": None, "offerta_minima": None, "rialzo_minimo": None,
        "ribasso_pct": None, "citta": "", "provincia": "", "regione": "", "lat": None, "lon": None,
        "scadenza": None, "pubblicata": None, "tribunale": "", "procedura": None, "lotto": None,
        "immagine": None, "url": url,
    }


MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
                                    "agosto", "settembre", "ottobre", "novembre", "dicembre"], 1)}
REGIONI = ["Abruzzo", "Basilicata", "Calabria", "Campania", "Emilia Romagna", "Friuli Venezia Giulia", "Lazio",
           "Liguria", "Lombardia", "Marche", "Molise", "Piemonte", "Puglia", "Sardegna", "Sicilia", "Toscana",
           "Trentino Alto Adige", "Umbria", "Valle d'Aosta", "Veneto"]


def regione_canonica(testo: str) -> str:
    t = (testo or "").lower().replace("-", " ")
    for r in REGIONI:
        if r.lower() in t:
            return r
    return ""


def data_it(s: str):
    """'22 ottobre 2026 16:00' o '22/10/2026' -> ISO."""
    s = (s or "").strip().lower()
    m = re.search(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})(?:\s+(\d{1,2}:\d{2}))?", s)
    if m and m.group(2) in MESI:
        d = dt.date(int(m.group(3)), MESI[m.group(2)], int(m.group(1))).isoformat()
        return d + ("T" + m.group(4).zfill(5) if m.group(4) else "")
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})(?:\D+(\d{1,2}:\d{2}))?", s)
    if m:
        d = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        return d + ("T" + m.group(4).zfill(5) if m.group(4) else "")
    return None


# ---------------------------------------------------------------- Agenzia del Demanio (veicoli e beni confiscati)

DEMANIO = "https://www.agenziademanio.it"
DEMANIO_LISTA = DEMANIO + "/it/gare-aste/beni-mobili-e-veicoli-confiscati/"


def demanio_bando(s, url_gara: str) -> dict:
    """Apre la pagina della gara, scarica il bando PDF più recente e lo legge."""
    r = get_retry(lambda: s.get(url_gara, timeout=60))
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    pdf = []
    for l in soup.select("main a[href$='.pdf'], a[href$='.pdf']"):
        etich = l.get_text(" ", strip=True)
        if re.search(r"bando|avviso", etich, re.I) and not re.search(r"annullament|rinvio|revoca|determin|esito|graduatori", etich, re.I):
            pdf.append((1 if re.search(r"aggiornat|rettific", etich, re.I) else 0, etich, l["href"]))
    if not pdf:
        return {"pdf": None}
    pdf.sort(key=lambda x: x[0], reverse=True)
    url = pdf[0][2] if pdf[0][2].startswith("http") else DEMANIO + pdf[0][2]
    b = get_retry(lambda: s.get(url, timeout=120)).content
    try:
        testo = extra.testo_pdf(b)
    except Exception:  # noqa: BLE001
        testo = ""
    if len(testo.strip()) < 200:
        return {"pdf": url, "scansione": True}
    info = extra.leggi_bando(testo)
    info["pdf"] = url
    return info


def demanio_scarica(s, dal: dt.date, cache: dict, max_pagine=15):
    oggi_iso = oggi().isoformat()
    for p in range(1, max_pagine + 1):
        r = get_retry(lambda: s.get(DEMANIO_LISTA, params={"p": p}, timeout=60))
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        cards = soup.select("div.card-body")
        cards = [c for c in cards if c.select_one("h2.card-title") and c.select_one("a[href*='/gara/']")]
        log(f"  Demanio pagina {p}: {len(cards)} gare")
        if not cards:
            break
        vecchie = 0
        for c in cards:
            campi = {}
            for par in c.select("p.color_text_gare"):
                testo = par.get_text(" ", strip=True)
                if ":" in testo:
                    k, v = testo.split(":", 1)
                    campi[k.strip().lower()] = v.strip()
            pub = data_it(campi.get("data pubblicazione bando", ""))
            scad = data_it(campi.get("termine per partecipare", ""))
            if pub and pub[:10] < dal.isoformat():
                vecchie += 1
                continue
            if scad and scad[:10] < oggi_iso:
                continue
            titolo = c.select_one("h2.card-title").get_text(" ", strip=True)
            desc = campi.get("descrizione", "")
            if re.search(r"selezione di operatori|servizio triennale|demolizione e radiazione", titolo + desc, re.I) \
                    and not re.search(r"vendita", titolo, re.I):
                continue  # gare di servizi, non vendite
            href = c.select_one("a[href*='/gara/']")["href"]
            a = vuoto("Demanio", "demanio-" + re.sub(r"[^a-z0-9]+", "-", href.split("/gara/")[-1].lower())[:120],
                      titolo, DEMANIO + href if href.startswith("/") else href)
            a["descrizione"] = desc[:400]
            a["pubblicata"] = pub[:10] if pub else None
            a["scadenza"] = scad
            a["tribunale"] = "Agenzia del Demanio"
            a["categoria_portale"] = campi.get("tipo procedura", "")
            testo = titolo + " " + desc
            a["regione"] = regione_canonica(testo)
            m = re.search(r"provincia di ([A-Z][\w' ]+?)(?:[,.;]| ed | e |$)", testo)
            if m:
                a["provincia"] = m.group(1).strip()
            cat = classifica_testo(testo)
            a["categoria"] = cat if cat != "altro" else ("auto_moto" if re.search(r"veicol|autovett", testo, re.I) else "altro")
            if href not in cache:
                try:
                    cache[href] = demanio_bando(s, a["url"])
                    log(f"   bando letto: {len(cache[href].get('lotti') or [])} lotti")
                except Exception as e:  # noqa: BLE001
                    log("   bando non leggibile:", e)
                    cache[href] = {"pdf": None}
            info = {k: v for k, v in cache[href].items() if k != "lotti"}
            a["bando"] = info
            lotti = [x for x in cache[href].get("lotti") or [] if not x.get("revocato") and x.get("prezzo")]
            if not lotti:
                yield a
                continue
            for x in lotti:
                b = dict(a)
                b["id"] = f"{a['id']}-l{x['n']}"
                b["titolo"] = x["titolo"] + (f" ({x['anno']})" if x.get("anno") else "")
                det = [f"Lotto {x['n']}"] + [v for v in (x.get("tipo"), x.get("condizioni") and "condizioni " + x["condizioni"].lower(),
                                                         x.get("anno") and "immatricolazione " + x["anno"]) if v]
                if x.get("dettagli_nel_bando"):
                    det.append("dettagli del veicolo nel bando PDF")
                b["descrizione"] = " · ".join(det) + " — " + titolo
                b["prezzo_base"] = x["prezzo"]
                b["lotto"] = f"Lotto {x['n']}"
                if x.get("sigla"):
                    b["provincia"] = x["sigla"]
                tb = b["titolo"] + " " + (x.get("tipo") or "")
                cat = classifica_testo(tb, mobile=True)
                b["categoria"] = cat if cat != "altro" else a["categoria"]
                yield b
        if vecchie == len(cards):
            break
        time.sleep(0.5)


# ---------------------------------------------------------------- Industrial Discount (vendite giudiziarie e da aziende)

INDDISC = "https://www.industrialdiscount.it"
INDDISC_STATO = {}


def inddisc_scarica(s, ultimo_id: int, primo_avvio: bool, max_schede=250):
    """Legge la mappa del sito, prende i lotti con ID più alto di quelli già visti, apre le loro schede.
    Si va dal più vecchio al più nuovo e INDDISC_STATO["max_id"] avanza solo fin dove si è letto davvero:
    se il sito si ferma o i nuovi sono più di max_schede, il resto si riprende al giro dopo (prima andava perso)."""
    r = get_retry(lambda: s.get(INDDISC + "/sitemap/", timeout=90))
    r.raise_for_status()
    lotti = {}
    for u in re.findall(r"<loc>([^<]*/lotti/[^<]+)</loc>", r.text):
        m = re.search(r"-(\d+)/?$", u)
        if m:
            lotti[int(m.group(1))] = u
    ids = sorted(lotti)
    nuovi = ids[-max_schede:] if primo_avvio else [i for i in ids if i > ultimo_id][:max_schede]
    log(f"  Industrial Discount: {len(lotti)} lotti in mappa, {len(nuovi)} da aprire")
    oggi_iso, falliti = oggi().isoformat(), 0
    for i in nuovi:
        try:
            p = get_retry(lambda: s.get(lotti[i], timeout=45), tentativi=2)
            if p.status_code in (403, 429) or p.status_code >= 500:
                raise RuntimeError(f"HTTP {p.status_code}")
            a = inddisc_normalizza(i, lotti[i], p.text) if p.status_code == 200 else None
        except Exception as e:  # noqa: BLE001
            falliti += 1
            log("   scheda saltata", i, pulisci_errore(e)[:120])
            if falliti >= 5:
                log("   Industrial Discount: troppi errori di fila, riprendo da qui al prossimo giro")
                break
            continue
        falliti = 0
        INDDISC_STATO["max_id"] = i
        if a and a["scadenza"] and a["scadenza"][:10] >= oggi_iso:
            yield a
        time.sleep(0.4)


def inddisc_normalizza(lid: int, url: str, h: str):
    def meta(prop):
        m = re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % re.escape(prop), h)
        return html.unescape(m.group(1)).strip() if m else ""
    titolo = meta("og:title")
    if not titolo:
        return None
    a = vuoto("Industrial Discount", f"inddisc-{lid}", titolo, url)
    a["descrizione"] = meta("description")[:400]
    a["immagine"] = meta("og:image") or None
    m = re.search(r'itemprop="price"\s+content="([\d.]+)"', h)
    a["prezzo_base"] = float(m.group(1)) if m else None
    m = re.search(r'id="expiry_date_\d+_%d"[^>]*>\s*(\d{2}/\d{2}/\d{4})\s*</span>\s*</div>\s*'
                  r'<div class="expiry_time"><div class="hours">(\d{1,2}:\d{2})' % lid, h)
    if m:
        a["scadenza"] = data_it(f"{m.group(1)} {m.group(2)}")
    else:
        m = re.search(r'id="expiry_date_\d+_%d"[^>]*>\s*(\d{2}/\d{2}/\d{4})' % lid, h)
        a["scadenza"] = data_it(m.group(1)) if m else None
    seo = dict(re.findall(r'(macroCategoria|microCategoria|regione|provincia|comune|codiceAsta|codiceLotto):"([^"]*)"', h))
    a["regione"] = regione_canonica(seo.get("regione", ""))
    a["provincia"] = seo.get("provincia", "").title()
    a["citta"] = seo.get("comune", "").title()
    a["categoria_portale"] = " / ".join(x for x in [seo.get("macroCategoria", ""), seo.get("microCategoria", "")] if x).title()
    a["lotto"] = f"Asta {seo.get('codiceAsta')} · lotto {seo.get('codiceLotto')}" if seo.get("codiceAsta") else None
    a["tribunale"] = "Vendita da azienda" if re.search(r"VENDITA DA AZIENDA", h[:200000]) else "Industrial Discount"
    macro = seo.get("macroCategoria", "").lower()
    if macro == "nautico":
        a["categoria"] = "nautica"
    elif macro in ("trasporti",) and re.search(r"automobil|motocicl", seo.get("microCategoria", ""), re.I):
        a["categoria"] = "auto_moto"
    else:
        cat = classifica_testo(titolo + " " + a["descrizione"])
        a["categoria"] = cat if cat != "altro" else ("macchinari" if macro not in ("complesso aziendale", "quote societarie", "proprieta intellettuali") else "altro")
    return a


# ---------------------------------------------------------------- AsteBusiness

ASTEBUS = "https://www.astebusiness.it"


def astebusiness_scarica(s):
    """Ogni lotto, non ogni asta: si apre la pagina di ciascuna asta aperta (una quindicina) e si leggono i lotti."""
    p, ultima, n_lotti = 1, 1, 0
    while p <= ultima:
        r = get_retry(lambda: s.get(ASTEBUS + "/it/online-auction", timeout=60, params={
            "page": p, "onlyAuctions": "true", "status": 1, "reservePrice": 0, "fromPrice": 0, "toPrice": 0},
            headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}))
        r.raise_for_status()
        j = r.json()
        j = j[0] if isinstance(j, list) else j
        ultima = int(j.get("last_page") or 1)
        dati = j.get("data") or []
        log(f"  AsteBusiness pagina {p}/{ultima}: {len(dati)} aste")
        for x in dati:
            if x.get("idInserzioneEspVendita"):          # è un annuncio del PVP: lo leggiamo già da lì
                yield astebusiness_normalizza(x)
                continue
            url = url_web(x.get("url"))
            if not url:
                continue
            q = get_retry(lambda: s.get(url, timeout=60))
            q.raise_for_status()                         # se una pagina manca la fonte risulta "in errore": niente finte chiusure
            for a in fonti.astebusiness_lotti(q.text, x, vuoto, regione_canonica):
                cat = (x.get("category") or "").lower()
                testo = a["titolo"] + " " + a["descrizione"]
                a["categoria"] = "immobili" if "immobili" in cat else "nautica" if "nautica" in cat else classifica_testo(testo, mobile=True)
                n_lotti += 1
                yield a
            time.sleep(0.4)
        p += 1
        time.sleep(0.5)
    log(f"  AsteBusiness: {n_lotti} lotti singoli")


def astebusiness_normalizza(x: dict) -> dict:
    a = vuoto("AsteBusiness", f"astebus-{x['id']}", html.unescape(x.get("auctionName") or ""), x.get("url") or ASTEBUS)
    a["descrizione"] = html.unescape(x.get("auctionDescription") or "")[:400]
    a["citta"] = x.get("auctionMunicipality") or ""
    a["provincia"] = x.get("auctionProvince") or ""
    a["regione"] = regione_canonica(x.get("auctionRegion") or "") or (x.get("auctionRegion") or "")
    a["scadenza"] = (x.get("experimentDateStopFull") or "").replace(" ", "T")[:16] or None
    a["categoria_portale"] = x.get("category") or ""
    a["tribunale"] = x.get("salesTypeName") or ""
    a["lotto"] = f"Asta {x.get('auctionNumber')}"
    # "experimentReducedPrice" è la PERCENTUALE di ribasso (50 = -50%), non un prezzo
    ribasso = fonti.numero(str(x.get("experimentReducedPrice") or ""))
    if ribasso and ribasso < 100:
        a["ribasso_pct"] = int(ribasso)
    a["immagine"] = ASTEBUS + x["imagePath"] if x.get("imagePath") else None
    a["pvp_id"] = x.get("idInserzioneEspVendita")
    try:
        n = int(x.get("experimentNumber") or 0)
        a["esperimento"] = n if 0 < n <= 30 else None      # nelle aste importate dal PVP è un numero interno
    except (TypeError, ValueError):
        pass
    cat = (x.get("category") or "").lower()
    a["categoria"] = ("immobili" if "immobili" in cat else "nautica" if "nautica" in cat
                      else "orologi_gioielli" if "oreficeria" in cat
                      else classifica_testo(a["titolo"] + " " + a["descrizione"]))
    return a


# ---------------------------------------------------------------- filtri e avvisi

_DATA = r"\D{0,25}?(?:\d{1,2}\s*[/.-]\s*(?:\d{1,2}\s*[/.-]\s*)?)?((?:19[5-9]|20[0-3])\d)\b"
RX_ANNO_FORTE = re.compile(r"\b(?:immatricolat\w*|immatr\.?|imm\.|anno(?: di)?(?: costruzione| fabbricazione| immatricolazione| modello)?|prima volta nel|costruit\w*)" + _DATA, re.I)
RX_ANNO_DEBOLE = re.compile(r"\b(?:del|dal)\s+((?:19[5-9]|20[0-3])\d)\b", re.I)
RX_PROCEDURA = re.compile(r"(?:r\.?\s?g\.?|n\.|nr\.?|numero|procedura|esecuzione|fallimento|liquidazione|lotto)\s*[\w./-]{0,12}\s+(?:del|dal)\s+(?:19|20)\d\d", re.I)


def anno_bene(testo: str) -> int | None:
    """Anno di immatricolazione/costruzione (es. 'immatricolata per la prima volta nel 2019').
    Le parole sicure (immatricolata, anno…) vincono sul semplice 'del 2019', che può essere l'anno della procedura."""
    oggi_a = oggi().year
    forti = [int(m.group(1)) for m in RX_ANNO_FORTE.finditer(testo or "") if 1950 <= int(m.group(1)) <= oggi_a]
    if forti:
        return max(forti)
    pulito = RX_PROCEDURA.sub(" ", testo or "")
    deboli = [int(m.group(1)) for m in RX_ANNO_DEBOLE.finditer(pulito) if 1950 <= int(m.group(1)) <= oggi_a]
    return min(deboli) if deboli else None


class Lista:
    """Lista desideri: oggetti precisi da cercare, ognuno con parole, esclusioni, prezzo e zona."""
    def __init__(self, voci):
        self.voci = []
        for v in voci or []:
            if not v or not v.get("parole"):
                continue
            self.voci.append({
                "nome": v.get("nome") or v["parole"][0],
                "parole": kw_regex(v["parole"]),
                "anche": kw_regex(v.get("anche")),          # se presente, serve anche una di queste
                "escludi": kw_regex(v.get("escludi")),
                "categorie": set(v.get("categorie") or []),
                "immobili": bool(v.get("immobili")),
                "prezzo_max": v.get("prezzo_max"),
                "regioni": {r.lower() for r in v.get("regioni") or []},
                "anno_min": int(v["anno_min"]) if v.get("anno_min") else None,
            })

    def trova(self, a) -> list[str]:
        testo = testo_ricerca(a)
        out = []
        for v in self.voci:
            if not v["parole"].search(testo):
                continue
            if v["anche"] and not v["anche"].search(testo):
                continue
            if v["escludi"] and v["escludi"].search(testo):
                continue
            if v["categorie"] and a.get("categoria") not in v["categorie"]:
                continue
            if a.get("categoria") == "immobili" and not v["immobili"] and "immobili" not in v["categorie"]:
                continue
            if v["prezzo_max"] and a.get("prezzo_base") and a["prezzo_base"] > v["prezzo_max"]:
                continue
            if v["anno_min"]:
                anno = anno_bene(testo)
                if anno and anno < v["anno_min"]:
                    continue   # anno sconosciuto: meglio avvisare che perdere l'asta
            if v["regioni"] and (a.get("regione") or "").lower() not in v["regioni"]:
                continue   # se la voce ha delle regioni, un lotto senza regione nota non passa
            out.append(v["nome"])
        return out


class Filtri:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lista = Lista(cfg.get("lista"))
        self.cat_attive = {k for k, v in (cfg.get("categorie") or {}).items() if v}
        self.kw = kw_regex(cfg.get("parole_chiave"))
        self.escluse = [p.lower() for p in cfg.get("parole_escluse") or []]
        imm = cfg.get("immobili") or {}
        self.imm_max = imm.get("prezzo_max")
        self.imm_regioni = {r.lower() for r in imm.get("regioni") or []}
        self.imm_citta = {norm_luogo(c) for c in imm.get("citta") or []}
        loc = imm.get("localita_turistiche") or {}
        self.turistiche = {}
        for tipo, etichetta in (("mare", "località di mare"), ("montagna", "località sciistica"), ("lago", "località di lago")):
            for c in loc.get(tipo) or []:
                self.turistiche[norm_luogo(c)] = etichetta
        self.imm_citta |= set(self.turistiche)
        self.imm_escludi = kw_regex(imm.get("escludi"))
        # regioni dove si tiene (quasi) tutto, qualunque categoria
        tutto = cfg.get("regioni_tutto") or {}
        self.tutto_regioni = {r.lower() for r in tutto.get("regioni") or []}
        self.tutto_escludi = kw_regex(tutto.get("escludi"))

    def parole_trovate(self, a) -> list[str]:
        if not self.kw:
            return []
        testo = testo_ricerca(a)
        return sorted({m.group(0).lower() for m in self.kw.finditer(testo)})

    def tieni(self, a) -> bool:
        testo = f"{a['titolo']} {a['descrizione']}".lower()
        if a.get("categoria") == "immobili":
            a["localita_turistica"] = self.turistiche.get(norm_luogo(a.get("citta"))) or None
        if any(p in testo for p in self.escluse):
            return False
        a["parole"] = self.parole_trovate(a)
        a["lista"] = self.lista.trova(a) or None
        if a["lista"] or a.get("email"):          # le email arrivano da ricerche che hai scelto tu sul portale
            return True
        if self.tutto_regioni and (a.get("regione") or "").lower() in self.tutto_regioni \
                and not (self.tutto_escludi and self.tutto_escludi.search(f"{a['titolo']} {a['descrizione']}")):
            return True
        if a["categoria"] == "immobili":
            if "immobili" not in self.cat_attive and not a["parole"]:
                return False
            if self.imm_max and a["prezzo_base"] and a["prezzo_base"] > self.imm_max:
                return False
            if self.imm_escludi and self.imm_escludi.search(f"{a['titolo']} {a['descrizione']}"):
                return False
            if self.imm_regioni or self.imm_citta:
                # passa se è in una delle regioni OPPURE in una delle città scelte
                in_regione = a["regione"].lower() in self.imm_regioni
                in_citta = norm_luogo(a.get("citta")) in self.imm_citta
                if not (in_regione or in_citta):
                    return False
            return True
        return a["categoria"] in self.cat_attive or bool(a["parole"])


# ---------------------------------------------------------------- occasioni

ORDINALI = {"secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4, "quinto": 5, "quinta": 5,
            "sesto": 6, "sesta": 6, "settimo": 7, "settima": 7, "ottavo": 8, "ottava": 8, "nono": 9, "nona": 9,
            "decimo": 10, "decima": 10}
RX_TENT = re.compile(r"\b(?:vendita|esperimento|tentativo)\s*(?:n\.?|nr\.?|numero|n°)?\s*(\d{1,2})\b", re.I)
RX_TENT_ORD = re.compile(r"\b(%s)\s+(?:esperimento|tentativo|vendita|asta|incanto)\b" % "|".join(ORDINALI), re.I)


def tentativo(a) -> int | None:
    if a.get("esperimento") and a["esperimento"] <= 30:
        return a["esperimento"]
    testo = f"{a.get('titolo', '')} {a.get('descrizione', '')} {a.get('tribunale', '')}"
    n = [int(m.group(1)) for m in RX_TENT.finditer(testo) if 1 < int(m.group(1)) < 30]
    n += [ORDINALI[m.group(1).lower()] for m in RX_TENT_ORD.finditer(testo)]
    return max(n) if n else None


def chiave_storico(a) -> str | None:
    """Riconosce lo stesso bene da un tentativo di vendita all'altro: tribunale, procedura, lotto, città e
    impronta del testo ("LOTTO UNICO" da solo si ripete su beni diversi della stessa procedura)."""
    if a["fonte"] != "PVP" or not a.get("procedura"):
        return None
    base = "|".join(str(x or "").lower() for x in (a.get("tribunale"), a.get("procedura"), a.get("lotto"), a.get("citta")))
    return base + "#" + extra.firma_testo(a.get("titolo"))


RX_AUTO_NO = re.compile(r"quota (?:di|pari)|\b1/\d\b|ricambi|incident|sinistrat|demoli|rottam|non marciant|carcass|semirimorch|\brimorchi|"
                        r"carrell|trattore stradale|priv[oa] di (?:targa|documenti)|senza documenti|fermo amministrativo|motore fuso|fus[oa]\b", re.I)
SOGLIE_AUTO = ((2022, 9000), (2019, 6500), (2016, 4000), (2013, 2500))


def auto_sottoprezzo(a, soglie=SOGLIE_AUTO) -> str | None:
    """Veicolo recente a un prezzo basso per il suo anno. È un segnale grezzo (non conosce km né stato), serve a
    non lasciarsi sfuggire i mezzi recenti in tutta Italia: prima si avvisava solo vicino casa."""
    if a.get("categoria") != "auto_moto":
        return None
    testo, paghi = testo_di(a), a.get("offerta_minima") or a.get("prezzo_base")
    anno = anno_bene(testo)
    if not anno or not paghi or paghi < 50 or RX_AUTO_NO.search(testo):
        return None
    targa = valore.anno_targa(testo)
    if targa and anno > targa + 1:
        return None                    # anno scritto male: lo smentisce la targa
    limite = next((p for y, p in soglie if anno >= int(y)), 0)
    return f"mezzo del {anno} a {euro(paghi)}: prezzo basso per l'anno" if paghi <= limite else None


def valuta_occasione(a, storico: dict, occ_cfg: dict, oggi_iso: str):
    """Assegna a["occasione"] = {"punti", "motivi"} e aggiorna lo storico prezzi."""
    motivi = []
    t = tentativo(a)
    if t and t >= int(occ_cfg.get("tentativi_min", 3)):
        motivi.append(f"{t}° tentativo di vendita: le precedenti sono andate deserte")
    if a.get("ribasso_pct") and a["ribasso_pct"] >= int(occ_cfg.get("ribasso_min", 40)):
        motivi.append(f"ribasso del {a['ribasso_pct']}% sul prezzo iniziale")
    k = chiave_storico(a)
    if k and a.get("prezzo_base"):
        h = storico.get(k)
        if h and h[0] and a["prezzo_base"] < h[0] * (1 - float(occ_cfg.get("calo_min_pct", 20)) / 100):
            calo = round(100 * (1 - a["prezzo_base"] / h[0]))
            motivi.append(f"prezzo sceso del {calo}% (era {euro(h[0])} il {h[1][8:10]}/{h[1][5:7]}/{h[1][:4]})")
        if not h or a["prezzo_base"] > h[0]:
            storico[k] = [a["prezzo_base"], oggi_iso] if not h else [max(h[0], a["prezzo_base"]), h[1]]
    so = a.get("stima_oro")
    # nelle aste dei pegni la base è quasi sempre al 75% del metallo: lì "occasione" è solo ciò che sta ben sotto
    soglia_oro = float(occ_cfg.get("sotto_valore_oro_pegni", 0.60) if a["fonte"] in PEGNI else occ_cfg.get("sotto_valore_oro", 0.85))
    sotto_oro = bool(so and a.get("prezzo_base") and a["prezzo_base"] <= so["valore"] * soglia_oro)
    if sotto_oro:
        motivi.append(f"prezzo base sotto il valore del metallo (≈ {euro(so['valore'])})")
    # prezzo rispetto al valore di stima del perito (PVP): conta quanto puoi pagare davvero (offerta minima)
    sconto_forte = False
    stima = a.get("stima")
    paghi = a.get("offerta_minima") or a.get("prezzo_base")
    if stima and paghi and stima > 0:
        sconto = round(100 * (1 - paghi / stima))
        a["sconto_stima"] = sconto
        if sconto >= int(occ_cfg.get("sconto_stima_min", 40)):
            cosa = "offerta minima" if a.get("offerta_minima") else "prezzo base"
            motivi.append(f"{cosa} −{sconto}% sul valore di stima ({euro(stima)})")
            sconto_forte = sconto >= int(occ_cfg.get("sconto_stima_forte", 60))
    else:
        a.pop("sconto_stima", None)
    testo = testo_di(a)
    a["affare"] = valore.affare(a, testo, anno_bene(testo) if a.get("categoria") == "auto_moto" else None, dt.date.fromisoformat(oggi_iso),
                                float(occ_cfg.get("diritti_pct", 10)))
    if a["affare"] and a["affare"]["da"] == "usato":
        # modello riconosciuto: decide la stima (valore, spese, chilometri), non la soglia grezza
        r = a["affare"]
        auto = f"vale circa {euro(r['v'])}: spese e IVA comprese parti da {euro(r['costo'])} (−{r['pct']}%)" if valore.buono(r) else None
    else:
        auto = auto_sottoprezzo(a, [tuple(x) for x in occ_cfg.get("auto_prezzi") or SOGLIE_AUTO]) if occ_cfg.get("auto_sottoprezzo", True) else None
    if auto:
        motivi.append(auto)
    raggio = occ_cfg.get("raggio_casa_km")
    casa = {r.lower() for r in occ_cfg.get("regioni_casa") or []}
    if raggio and a.get("km") is not None:
        if a["km"] <= float(raggio):
            motivi.append(f"a {a['km']} km da casa")
    elif casa and a.get("regione", "").lower() in casa:
        motivi.append(f"vicino a casa ({a['regione']})")
    if a.get("parole"):
        motivi.append("contiene: " + ", ".join(a["parole"][:4]))
    punti = len(motivi) + (2 if sotto_oro else 0) + (2 if sconto_forte else 0) + (2 if auto else 0)   # sconto forte sulla stima basta da solo   # comprare oro sotto il suo valore basta da solo
    a["occasione"] = {"punti": punti, "motivi": motivi} if punti >= int(occ_cfg.get("punti_min", 2)) else None


def regole_avviso(cfg):
    regole = []
    for r in cfg.get("avvisi") or []:
        regole.append({
            "nome": r.get("nome", "Avviso"),
            "categorie": set(r.get("categorie") or []),
            "parole": kw_regex(r.get("parole")),
            "regioni": {x.lower() for x in r.get("regioni") or []},
            "prezzo_max": r.get("prezzo_max"),
            "solo_occasioni": bool(r.get("solo_occasioni")),
            "citta": {norm_luogo(c) for c in r.get("citta") or []},
            "turistiche": bool(r.get("localita_turistiche")),
            "escludi": kw_regex(r.get("escludi")),
            "anno_min": int(r["anno_min"]) if r.get("anno_min") else None,
        })
    return regole


def regola_che_scatta(a, regole):
    if a.get("lista"):
        return "Nella tua lista: " + ", ".join(a["lista"])
    if a.get("email"):
        return f"Da {a['fonte']} (avviso email)"
    testo = testo_ricerca(a)
    for r in regole:
        if r["categorie"] and a["categoria"] not in r["categorie"]:
            continue
        if r["parole"] and not r["parole"].search(testo):
            continue
        if r["regioni"] or r["citta"] or r["turistiche"]:
            if a["regione"].lower() not in r["regioni"] and norm_luogo(a.get("citta")) not in r["citta"] \
                    and not (r["turistiche"] and a.get("localita_turistica")):
                continue
        if r["escludi"] and r["escludi"].search(testo):
            continue
        if r["anno_min"]:
            anno = anno_bene(testo)
            if anno and anno < r["anno_min"]:
                continue
        if r.get("solo_occasioni") and not a.get("occasione"):
            continue
        if r["prezzo_max"] and (a["prezzo_base"] or 0) > r["prezzo_max"]:
            continue
        return r["nome"]
    return None


def euro(v):
    if v is None:
        return "—"
    return "€ " + f"{v:,.0f}".replace(",", ".")


def telegram_chat():
    """TELEGRAM_CHAT_ID può contenere più ID separati da virgola: l'avviso arriva a tutti."""
    return [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").replace(";", ",").split(",") if c.strip()]


def di_notte() -> bool:
    """Dalle 23 alle 7 gli avvisi sui lotti arrivano senza suono (i promemoria sulle aste seguite suonano sempre)."""
    return not 7 <= extra.ora_italia().hour < 23


def _tg(metodo: str, dati: dict, tentativi: int = 3):
    """Una chiamata a Telegram che non solleva mai: riprova su rete caduta, 429 e 5xx. Torna (ok, codice, testo).
    Nei log non finiscono né il token né gli ID delle chat: i log di un repository pubblico li vede chiunque."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    codice, testo = 0, ""
    for i in range(tentativi):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", timeout=30, data=dati)
        except requests.RequestException as e:
            codice, testo = 0, pulisci_errore(e)
            if i < tentativi - 1:
                time.sleep(2 * (i + 1))
            continue
        if r.ok:
            return True, r.status_code, ""
        codice, testo = r.status_code, pulisci_errore(r.text)[:200]
        if codice == 429:
            try:
                attesa = int(r.json().get("parameters", {}).get("retry_after", 5))
            except (ValueError, AttributeError, TypeError):
                attesa = 5
            time.sleep(min(attesa, 60) + 1)
        elif codice >= 500:
            time.sleep(2 * (i + 1))
        else:
            break                              # 400, 403…: riprovare uguale non serve
    return False, codice, testo


def telegram_invia(testo: str, reply_markup: str | None = None):
    if not os.environ.get("TELEGRAM_BOT_TOKEN") or not telegram_chat():
        return False
    esiti_invio = [_telegram_invia_a(chat, testo, reply_markup, n) for n, chat in enumerate(telegram_chat(), 1)]
    return any(esiti_invio)


def _senza_html(t: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", t))


def _telegram_invia_a(chat, testo, reply_markup=None, n=1, muto="false") -> bool:
    dati = {"chat_id": chat, "text": testo, "parse_mode": "HTML", "disable_web_page_preview": "true", "disable_notification": muto}
    if reply_markup:
        dati["reply_markup"] = reply_markup
    ok, codice, err = _tg("sendMessage", dati)
    if not ok and codice == 400:
        # testo o pulsante rifiutato (es. link non valido): meglio un messaggio semplice che nessun messaggio
        log(f"  Telegram ha rifiutato il formato (destinatario {n}), rimando senza: {err}")
        dati = {"chat_id": chat, "text": _senza_html(testo)[:4000], "disable_web_page_preview": "true"}
        ok, codice, err = _tg("sendMessage", dati)
    if not ok:
        log(f"  Telegram errore (destinatario {n}):", codice, err)
    return ok


GG_IT = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MM_IT = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


def quando_it(sc):
    if not sc:
        return "—"
    try:
        d = dt.datetime.fromisoformat(sc if len(sc) > 10 else sc + "T00:00")
    except ValueError:
        return sc
    return f"{GG_IT[d.weekday()]} {d.day} {MM_IT[d.month - 1]}" + (f" ore {sc[11:16]}" if len(sc) > 10 else "")


def calcola_dintorni(aste: list, massimo: int) -> int:
    """Distanze reali (mare, impianti, università, stazione) per gli immobili con coordinate, da OpenStreetMap."""
    fatti = 0
    for a in aste:
        if fatti >= massimo:
            break
        if a.get("categoria") != "immobili" or "dintorni" in a or not (a.get("lat") and a.get("lon")):
            continue
        try:
            d = extra.dintorni(float(a["lat"]), float(a["lon"]))
        except Exception:  # noqa: BLE001
            d = None
        if d is None:
            break          # Overpass non risponde: riprovo al prossimo giro
        a["dintorni"] = d
        fatti += 1
        time.sleep(1.5)    # uso cortese del servizio pubblico
    return fatti


def nome_breve(a):
    """"Lotto 2: Autovettura marca JEEP modello COMPASS, immatricolata…" -> a["breve"] = "Jeep Compass"."""
    breve = titolo_breve(a["titolo"])
    if a.get("categoria") == "auto_moto" and (a.get("affare") or {}).get("da") == "usato":
        breve = re.sub(r"\b[A-ZÀ-Ú]{4,}\b", lambda m: m.group(0) if m.group(0) in SIGLE_MAIUSCOLE else m.group(0).capitalize(), valore.nome_mezzo(a["titolo"], f"{a.get('descrizione') or ''} {a.get('beni') or ''}")) or breve
    a["breve"] = breve if breve != a["titolo"] else None


def aggiorna_perche(a):
    testo = testo_di(a)
    anno = anno_bene(testo) if a.get("categoria") in ("auto_moto", "nautica") else None
    a["perche"] = extra.perche_interessa(a, anno) or None
    nome_breve(a)
    if a.get("affare") and a["affare"]["da"] == "usato":
        a["affare"]["cerca"] = valore.cerca_usato(a)


def tra_quanto(sc):
    try:
        d = dt.datetime.fromisoformat(sc if len(sc) > 10 else sc + "T12:00")
    except (TypeError, ValueError):
        return ""
    ore = (d - dt.datetime.now(TZ).replace(tzinfo=None)).total_seconds() / 3600
    if ore < 0:
        return ""
    if ore < 24:
        return f"tra {max(1, round(ore))} ore"
    giorni = round(ore / 24)
    return "domani" if giorni == 1 else f"tra {giorni} giorni"


ABBREVIAZIONI = {"nr", "num", "mod", "art", "matr", "tel", "rif", "cod", "tip", "sig", "lt", "ecc", "fg", "part", "sub", "cat", "rep", "mapp", "foglio", "kw", "cil", "imm", "targa", "tg", "telaio"}


RX_LOTTO_INIZIO = re.compile(r"^\W*(?:\(?\s*(?:rif\.?|lotto)\s*(?:unico|(?:n\.?|nr\.?|n°|numero)?\s*(?:\d[\w/]{0,7}|[a-z]\b))\s*\)?\s*(?:[:)\-–.,]\s*|\s+(?=[A-Z]{3})))+", re.I)
SIGLE_MAIUSCOLE = {"BMW", "VW", "KTM", "SUV", "GPL", "TDI", "TSI", "CNC", "USA", "LED", "SYM", "AMG", "DAF", "MAN", "IVECO", "KTM", "JCB", "CDTI",
                   "GTI", "HP", "KW", "PC", "TV", "DVD", "HDI", "JTD", "DCI", "CRDI", "STI", "GT", "RS", "MT", "TG", "ABS", "LG", "RTX", "IVG"}


def _minuscole(t: str) -> str:
    """"MOTOCICLO APRILIA TG. AM75625" -> "Motociclo Aprilia tg. AM75625": gli annunci urlati si leggono male."""
    lettere = [c for c in t if c.isalpha()]
    if len(lettere) < 12 or sum(c.isupper() for c in lettere) / len(lettere) < 0.7:
        return t
    piccole = {"DI", "DA", "DEL", "DELLA", "DELLE", "DEI", "CON", "E", "IN", "A", "AL", "PER", "SU", "TG", "ED", "UNA", "UN", "KM", "CC", "ANNO", "TARGA", "TARGATO", "TARGATA"}

    def f(m):
        p = m.group(0)
        if any(c.isdigit() for c in p) or p in SIGLE_MAIUSCOLE - {"TG"}:
            return p
        return p.lower() if p in piccole else p.capitalize()
    r = re.sub(r"[^\W_][\w']*", f, t)
    return r[:1].upper() + r[1:]


def titolo_breve(t: str, n: int = 90) -> str:
    """Prima frase del titolo, accorciata e ripulita: gli annunci del PVP sono spesso paragrafi interi."""
    t = re.sub(r"\s+", " ", t or "").strip()
    # parole incollate: "TG. AM75625PROVVISTA DI CHIAVE,SPROVVISTA" -> spazi dove mancano
    t = re.sub(r"(?<=\d)(?=(?:PROVVIST|SPROVVIST|ALIMENTAZ|IMMATRICOL|CILINDR|TELAIO|COLORE|CHILOMETR)[A-Z])", " ", t)
    t = re.sub(r",(?=[A-Za-zÀ-ù]{3})", ", ", t)
    senza = RX_LOTTO_INIZIO.sub("", t)
    t = senza if len(senza) >= 6 else t
    t = re.sub(r"^(?:diritti? pari alla\s*)?"
               r"piena propriet[aà]\s*(?:\(?1/1\)?\s*)?(?:di|del|della|dell.|su)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*-?\s*vendita telematica sulla piattaforma\s*(?:www\.)?\S+(?:\s*n\.?\s*[\d.]+)?", "", t, flags=re.I).strip()
    t = _minuscole(t)
    t = t[:1].upper() + t[1:]
    frase = t
    for m in re.finditer(r"(?<=[a-z0-9àèéìòù)])[.;](?:\s|$)", t):
        parola = re.search(r"(\w+)$", t[:m.start()])
        # "n. 1", "gr. 1,66", "mod. X", "matr. 123": abbreviazioni, non fine frase
        if m.group(0)[0] == "." and parola and (len(parola.group(1)) <= 2 or parola.group(1).lower() in ABBREVIAZIONI):
            continue
        frase = t[:m.start()]
        break
    t = frase if len(frase) >= 25 else t
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def motivo_breve(m: str) -> str:
    m = re.sub(r"^prezzo base sotto € [\d.]+ per .*$", "prezzo basso per la categoria", m)
    m = re.sub(r"\s*\((?:era |≈ |€ ).*?\)", "", m).replace("sul valore di stima", "sulla stima").replace("prezzo base sotto il valore del metallo", "sotto il valore del metallo")
    m = m.replace("° tentativo di vendita: le precedenti sono andate deserte", "° tentativo, le altre deserte")
    return m


def messaggio(a, regola):
    """Avviso compatto: titolo, prezzo, dove, quando. I link vanno nei pulsanti (vedi bottoni_avviso)."""
    e = html.escape
    icona = "⭐" if regola.startswith("Nella tua lista") else "⚡" if regola == "Occasione" else "🔔"
    regola = regola.replace("Nella tua lista: ", "")
    luogo = a.get("citta") or a.get("provincia") or a.get("regione") or a.get("tribunale") or ""
    if a.get("provincia") and a.get("citta") and a["provincia"].lower() != a["citta"].lower():
        luogo += f" ({a['provincia']})"
    if a.get("km") is not None:
        luogo += f" · {a['km']} km"
    prezzo = f"💶 <b>{euro(a['prezzo_base'])}</b>" if a.get("prezzo_base") else "💶 prezzo nella scheda"
    if a.get("offerta_minima") and a["offerta_minima"] != a.get("prezzo_base"):
        prezzo += f" · min {euro(a['offerta_minima'])}"
    if a.get("ribasso_pct"):
        prezzo += f" · −{a['ribasso_pct']}%"
    if a.get("stima") and a["stima"] != a.get("prezzo_base"):
        prezzo += f" · stima {euro(a['stima'])}"
    af = a.get("affare") or {}
    conto = None
    if af and af["da"] == "usato":
        conto = f"📊 usato ≈ {euro(af['v'])} · parti da {euro(af['costo'])} tutto compreso" + (f"\n🛑 fermati a <b>{euro(af['tetto'])}</b>" if af["tetto"] > 0 else "")
    avvisi = "⚠️ " + e("; ".join(af["note"])) if af.get("note") else None
    lim = extra.limite(a)
    quando = quando_it(lim).replace(" ore ", ", ")
    tq = tra_quanto(lim)
    if lim and lim == a.get("termine"):
        quando = "offerte entro " + quando
    righe = [
        f"{icona} <i>{e(regola)}</i>",
        f"<b>{e(a.get('breve') or titolo_breve(a['titolo']))}</b>",
        (f"💡 {e(' · '.join(a['perche']))}" if a.get("perche") else None),
        "",
        prezzo,
        (f"🪙 oro/argento ≈ {euro(a['stima_oro']['valore'])}"
         + (f" · la base è il {round(100 * a['prezzo_base'] / a['stima_oro']['valore'])}%" if a.get("prezzo_base") and a["stima_oro"]["valore"] else ""))
        if a.get("stima_oro") else None,
        conto, avvisi,
        f"📍 {e(luogo)}" if luogo else None,
        f"⏰ {e(quando)}" + (f" · {tq}" if tq else ""),
        f"🔨 vendita {e(quando_it(a['scadenza']).replace(' ore ', ', '))}" if lim and lim == a.get("termine") else None,
    ]
    if a.get("occasione"):
        motivi = [motivo_breve(m) for m in a["occasione"]["motivi"] if not m.startswith(("contiene", "a ", "vicino", "vale circa"))]
        if motivi:
            righe += ["", "⚡ " + e(" · ".join(motivi[:2]))]
    return "\n".join(r for r in righe if r is not None)


def bottoni_avviso(a) -> list:
    g = gestore_link(a)
    riga = []
    if g:
        nome = re.sub(r"\.(it|com|net|eu)$", "", g["nome"])
        riga.append({"text": f"Fai l'offerta su {nome}", "url": g["url"]})
    if (a.get("url") or "").startswith("http"):
        riga.append({"text": f"Scheda {a['fonte']}", "url": a["url"]})
    # "Segui": il bot lo legge, mette la stella in dashboard e da lì partono promemoria e aggiornamenti
    riga.append({"text": "☆ Segui", "callback_data": extra.dati_segui(a["id"])})
    return [riga]


def telegram_avviso(a, regola, chats: list | None = None) -> list:
    """Avviso con la foto se c'è (il testo diventa la didascalia), altrimenti messaggio normale. Link nei pulsanti.
    Torna le chat a cui NON è arrivato: il monitor le rimette in coda per il giro dopo."""
    tutte = telegram_chat()
    chats = tutte if chats is None else [c for c in chats if c in tutte]
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return list(chats)
    testo, muto = messaggio(a, regola), "true" if di_notte() else "false"
    tastiera = json.dumps({"inline_keyboard": bottoni_avviso(a)})
    mancati = []
    for chat in chats:
        ok = False
        if a.get("immagine") and len(testo) <= 1024:
            ok, _, _ = _tg("sendPhoto", {"chat_id": chat, "photo": a["immagine"], "caption": testo, "parse_mode": "HTML",
                                         "reply_markup": tastiera, "disable_notification": muto})
        if not ok:   # niente foto, o Telegram non riesce a scaricarla
            ok = _telegram_invia_a(chat, testo, tastiera, tutte.index(chat) + 1, muto)
        if not ok:
            mancati.append(chat)
    return mancati


# ---------------------------------------------------------------- main

class _Spenta(Exception):
    pass


RX_PROVA = re.compile(r"^\W*(?:vendita|asta|lotto) di (?:test|prova)\b", re.I)


class DatiIllegibili(Exception):
    """Stato o impostazioni cifrati che non si aprono: il giro si ferma senza toccare nulla."""


def carica_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


# ---------------------------------------------------------------- dati e impostazioni private (cifrati)

CHIAVE = os.environ.get("CHIAVE_DATI", "").strip()
DATI_DIR = ROOT / "docs" / "data"


def leggi_dato(nome: str, default):
    """docs/data/<nome>.enc (cifrato) oppure <nome>.json."""
    enc, js = DATI_DIR / f"{nome}.enc", DATI_DIR / f"{nome}.json"
    if CHIAVE and enc.exists() and enc.stat().st_size > 0:
        try:
            return decifra(enc.read_text(encoding="utf-8"), CHIAVE)
        except Exception as e:  # noqa: BLE001
            # NON si riparte da zero: si perderebbero storico e registro degli avvisi, e il giro li sovrascriverebbe
            raise DatiIllegibili(f"{nome}.enc non si decifra ({e.__class__.__name__}): il secret CHIAVE_DATI è cambiato?") from e
    if enc.exists() and enc.stat().st_size > 0 and not CHIAVE:
        raise DatiIllegibili(f"{nome}.enc è cifrato ma manca il secret CHIAVE_DATI")
    return carica_json(js, default)


def scrivi_dato(nome: str, dati):
    DATI_DIR.mkdir(parents=True, exist_ok=True)
    enc, js = DATI_DIR / f"{nome}.enc", DATI_DIR / f"{nome}.json"
    if CHIAVE:
        enc.write_text(cifra(dati, CHIAVE), encoding="utf-8")
        js.unlink(missing_ok=True)       # in chiaro non deve finire online
    else:
        js.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def carica_impostazioni() -> dict:
    """config.yaml (pubblico) + impostazioni personali: privato.enc se c'è la password,
    altrimenti privato_iniziale.yaml e preferenze.json (vecchio formato, in chiaro)."""
    cfg = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
    priv_enc = ROOT / "privato.enc"
    if CHIAVE and priv_enc.exists():
        try:
            cfg.update(decifra(priv_enc.read_text(encoding="utf-8"), CHIAVE))
            return cfg
        except Exception as e:  # noqa: BLE001
            # senza le impostazioni i filtri sarebbero vuoti e il giro svuoterebbe la dashboard
            raise DatiIllegibili(f"privato.enc non si decifra ({e.__class__.__name__}): il secret CHIAVE_DATI è quello giusto?") from e
    if priv_enc.exists() and not CHIAVE:
        raise DatiIllegibili("privato.enc c'è ma manca il secret CHIAVE_DATI")
    ini = ROOT / "privato_iniziale.yaml"
    if ini.exists():
        cfg.update(yaml.safe_load(ini.read_text(encoding="utf-8")) or {})
    pref = ROOT / "preferenze.json"
    if pref.exists():
        cfg.update(carica_json(pref, {}))
    return cfg


def _apri_utente(t: str) -> dict:
    return decifra(t, CHIAVE) if (CHIAVE and e_cifrato(t)) else json.loads(t)


def carica_utente() -> dict | None:
    """Stelle, stati e note sincronizzati da dashboard e bot (utente.enc).

    Prima la versione ATTUALE su GitHub (API, con il GITHUB_TOKEN del workflow): così una stella messa
    dal telefono mentre il giro è in corso vale già per questo giro. Se l'API non risponde, la copia
    presa a inizio giro. Torna {} se il file non esiste, None se non si riesce a leggerlo:
    in quel caso chi chiama NON deve trattarlo come "nessuna asta seguita"."""
    token, repo = os.environ.get("GH_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", "")
    if token and repo:
        try:
            r = requests.get(f"https://api.github.com/repos/{repo}/contents/utente.enc",
                             params={"ref": os.environ.get("GITHUB_REF_NAME") or "main", "t": int(time.time())},
                             headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json",
                                      "X-GitHub-Api-Version": "2022-11-28"}, timeout=30)
            if r.status_code == 404:
                log("  utente.enc: non c'è ancora su GitHub")
                return {}
            r.raise_for_status()
            u = _apri_utente(r.text)
            log(f"  utente.enc letto da GitHub: {_riassunto_utente(u)}")
            return u
        except Exception as e:  # noqa: BLE001
            log(f"  utente.enc: lettura da GitHub non riuscita ({type(e).__name__}: {str(e)[:120]}), uso la copia locale")
    f = ROOT / "utente.enc"
    if not f.exists():
        return {}
    try:
        u = _apri_utente(f.read_text(encoding="utf-8"))
        log(f"  utente.enc letto dalla copia locale: {_riassunto_utente(u)}")
        return u
    except Exception as e:  # noqa: BLE001
        log(f"  utente.enc: illeggibile ({type(e).__name__}, password CHIAVE_DATI giusta?)")
        return None


def _riassunto_utente(u: dict) -> str:
    stelle = sum(1 for v in (u.get("fav") or {}).values() if (v.get("v") if isinstance(v, dict) else v))
    stati = sum(1 for v in (u.get("stati") or {}).values() if isinstance(v, dict) and v.get("s"))
    return f"{stelle} stelle, {stati} stati, {len(extra.aste_seguite(u))} aste seguite"


def ultimo_ok(stato: dict, fonte: str, ultimo: str | None) -> str | None:
    """Quando la fonte ha risposto l'ultima volta. Conta quella data, non quella dell'ultimo giro: se il PVP resta
    fermo tre giorni, al ritorno si rileggono anche gli annunci pubblicati in quei tre giorni."""
    return (stato.get("ultimo_ok") or {}).get(fonte) or ultimo


def affide(stato: dict, adesso, cfg, esistenti: dict):
    s = session()
    s.headers["User-Agent"] = fonti.UA
    # i lotti già in dashboard non si riaprono; nella memoria a parte restano solo quelli che i filtri scartano
    memoria = stato.setdefault("affide", {})
    memoria["_lotti"] = {**memoria.get("_lotti", {}), **{k.split("-", 1)[1]: a for k, a in esistenti.items() if a["fonte"] == "Affide" and not a.get("email")}}
    for a in fonti.affide_scarica(s, vuoto, memoria, adesso, int(cfg.get("affide_per_giro", 350)), log=log):
        a["categoria"] = "orologi_gioielli"
        yield a


def pegni_in_chiusura(stato, tenute, seguite, prezzo_oro, adesso, cfg, registro) -> int:
    """Offerta corrente sui pegni Affide che chiudono presto (o che segui) e, una volta per lotto, i più convenienti
    rispetto all'oro che contengono. Il prezzo può ancora salire: il messaggio lo dice."""
    entro = (adesso + dt.timedelta(hours=26)).strftime("%Y-%m-%dT%H:%M")
    miei = [a for a in tenute if a["fonte"] == "Affide" and (a.get("scadenza") or "9999") <= entro]
    if not miei:
        return 0
    s = session()
    s.headers["User-Agent"] = fonti.UA
    off = fonti.affide_offerte(s, [a["id"].split("-", 1)[1] for a in miei], log)
    for a in miei:
        v = off.get(a["id"].split("-", 1)[1])
        if v and v[0]:
            a["offerta_attuale"] = v[0]
    ore, soglia = float(cfg.get("pegni_ore", 3)), float(cfg.get("pegni_soglia", 0.70))
    buoni = [x for x in fonti.ultima_chiamata(miei, off, prezzo_oro, adesso, ore, soglia, 40)
             if not registro.gia(extra.Registro.chiave("pegno", x[3]["id"]))][:10]
    if not buoni:
        return 0
    righe = [f"⏳ <b>Pegni Affide in chiusura sotto il valore dell'oro</b> (oro {prezzo_oro:.0f} €/g)"]
    for rapporto, prezzo, val, a in buoni:
        righe.append(f"\n• <a href=\"{html.escape(a['url'])}\">{html.escape(titolo_breve(a['titolo'], 60))}</a>\n"
                     f"   {euro(prezzo)} adesso · oro ≈ {euro(val)} ({round(rapporto * 100)}%) · {a['oro_fino']:g} g fini · chiude {a['scadenza'][11:16]}")
    righe.append("\nPrezzi ancora in salita e diritti d'asta esclusi: decidi prima il tuo massimo.")
    if telegram_invia("\n".join(righe)):
        for x in buoni:
            registro.segna(extra.Registro.chiave("pegno", x[3]["id"]))
    log(f"  Pegni in chiusura segnalati: {len(buoni)}")
    return len(buoni)


def prontopegno(stato: dict, adesso, esistenti: dict):
    s = session()
    s.headers["User-Agent"] = fonti.UA
    for a in fonti.prontopegno_scarica(s, vuoto, stato.setdefault("prontopegno", {}), esistenti, adesso, log=log):
        a["categoria"] = "orologi_gioielli"
        yield a


def elenchi_pegni(stato, tenute, prezzo_oro, adesso, registro) -> int:
    """Un messaggio per ogni nuovo elenco ProntoPegno (circa 300 lotti): le tue marche e l'oro con la base più bassa
    rispetto al suo valore. I singoli lotti non mandano avvisi: sarebbero decine per asta."""
    n, ora = 0, adesso.strftime("%Y-%m-%dT%H:%M")
    for url, rec in (stato.get("prontopegno") or {}).items():
        chiave = extra.Registro.chiave("elenco", url.rsplit("/", 1)[-1])
        ids = set(rec.get("ids") or [])
        lotti = [a for a in tenute if a["id"] in ids]
        if not lotti or rec["fine"] <= ora or registro.gia(chiave):
            continue

        def riga(a, coda=""):
            return f"• {html.escape(a.get('lotto') or '')} · <b>{euro(a['prezzo_base'])}</b> · {html.escape(titolo_breve(a['titolo'], 70))}{coda}"
        miei = sorted((a for a in lotti if a.get("lista") and a.get("prezzo_base")), key=lambda a: a["prezzo_base"])
        oro = sorted((a["prezzo_base"] / a["stima_oro"]["valore"], a["id"], a) for a in lotti
                     if a.get("prezzo_base") and a.get("stima_oro") and a["stima_oro"]["valore"] > 0 and fonti.oro_pieno(a))
        # sotto metà del valore quasi sempre il conto è sbagliato (pietre pesanti, peso scritto male): non si propone
        oro = [x for x in oro if 0.5 <= x[0] <= 0.80][:8]
        quando = f"{rec['fine'][8:10]}/{rec['fine'][5:7]} ore {rec['fine'][11:16]}"
        righe = [f"💍 <b>ProntoPegno {html.escape(rec.get('citta') or '')} · asta del {quando}</b>",
                 f"È uscito l'elenco: <b>{len(lotti)}</b> lotti. Online di norma si offre fino alle 12:30 con l'app KrusoK Aste."]
        if miei:
            righe += ["", f"⌚ <b>Nella tua lista ({len(miei)})</b>"] + [riga(a) for a in miei[:20]]
            if len(miei) > 20:
                righe.append(f"…e altri {len(miei) - 20} in dashboard")
        if oro:
            righe += ["", f"🪙 <b>Oro con la base più bassa</b> (oro {prezzo_oro:.0f} €/g, se è 18 kt)"] + [riga(a, f" · {round(r * 100)}% dell'oro") for r, _, a in oro]
        while len("\n".join(righe)) > 3600:
            righe.pop()
        righe += ["", f"<a href=\"{html.escape(url)}\">Elenco completo (PDF)</a>"]
        if telegram_invia("\n".join(righe)):
            registro.segna(chiave)
            n += 1
    if n:
        log(f"  Elenchi ProntoPegno segnalati: {n}")
    return n


def affari_aperti(affari, primo: bool = True, massimo: int = 12) -> bool:
    """Molti affari in un messaggio solo: valore stimato, costo vero e tetto."""
    righe = [f"💰 <b>{len(affari)} affari aperti adesso</b>" if primo else f"💰 <b>Altri {len(affari)} affari aperti</b>, riconosciuti in questo giro",
             f"I {min(massimo, len(affari))} migliori (valori indicativi, ±20%). Con /affari hai sempre la classifica aggiornata.", ""]
    righe += [extra.riga_affare(a, euro, titolo_breve) for a in affari[:massimo]]
    # Telegram accetta 4096 caratteri: si tolgono le ultime voci intere, mai un pezzo di riga
    while len("\n".join(righe)) > 3900:
        righe.pop()
    return bool(telegram_invia("\n".join(righe)))


def manda_avvisi(cfg, stato, tenute, nuovi, tardive, regole, registro, modalita, adesso, viste=()) -> int:
    """Avvisi sui lotti: lista, arretrati della lista, coda del giro prima, nuovi, occasioni scoperte dopo.
    Quelli oltre il massimo e quelli che Telegram non ha accettato vanno in stato["coda_avvisi"] e partono
    al giro dopo (prima si perdevano). La coda scade dopo 3 giorni o quando l'asta non è più in dashboard."""
    # i lotti ProntoPegno arrivano insieme, in un messaggio per asta (elenchi_pegni)
    nuovi, tardive = ([a for a in x if a["fonte"] != "ProntoPegno"] for x in (nuovi, tardive))
    per_id = {a["id"]: a for a in tenute}
    gia_lista = set(stato.get("lista_avvisati") or [])
    id_nuovi = {a["id"] for a in nuovi}
    scade = (adesso - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    coda = [c for c in stato.get("coda_avvisi") or [] if c.get("id") in per_id and (c.get("il") or "") >= scade]
    # lotti della lista mai segnalati (anche se pubblicati prima dell'avvio o prima di aggiungere la voce)
    arretrati = [a for a in tenute if a.get("lista") and a["id"] not in gia_lista and a["id"] not in id_nuovi and a["fonte"] != "ProntoPegno"]
    freschi = [per_id[a["id"]] for a in nuovi if a["id"] in per_id]
    if modalita == "riepilogo":
        freschi = [a for a in freschi if a.get("lista")]       # il resto arriva nel riepilogo del mattino
        tardive = []
    tardive = sorted(tardive, key=lambda a: (-a["occasione"]["punti"], -(a.get("sconto_stima") or 0), a.get("km") or 9999))
    # tanti affari insieme (il monitor ha imparato a valutare altri modelli, o ha letto molte schede) stanno in UN messaggio
    primo = stato.get("occ_v") != 2
    id_tardive = {a["id"] for a in tardive}
    affari = [a for a in extra.classifica(tenute, adesso) if primo or a["id"] in id_tardive]
    if len(affari) > int(cfg.get("occasioni_tardive_per_giro", 10)):
        inviato = affari_aperti(affari, primo)
        log(f"  Messaggio con {len(affari)} affari aperti: {'inviato' if inviato else 'NON inviato, riprovo al prossimo giro'}")
        if inviato:
            viste = set(viste) | {a["id"] for a in affari}
            stato["occ_v"] = 2
        # fuori dagli avvisi singoli anche i doppioni degli stessi mezzi
        gia = {extra.stesso_mezzo(a) for a in affari}
        viste = set(viste) | ({a["id"] for a in tardive if extra.stesso_mezzo(a) in gia} if inviato else set())
        tardive = [a for a in tardive if extra.stesso_mezzo(a) not in gia]
    else:
        stato["occ_v"] = 2
    tardive = tardive[:int(cfg.get("occasioni_tardive_per_giro", 10))]
    # da qui in poi queste sono "viste"; le altre restano per i giri successivi
    con_occ = {a["id"] for a in tenute if a.get("occasione")}
    stato["occ_viste"] = sorted((set(viste) | {a["id"] for a in tardive} | id_nuovi) & con_occ)
    stato["lista_avvisati"] = sorted((gia_lista | {a["id"] for a in tenute if a.get("lista")}) & set(per_id))

    voci, visti = [], set()

    def aggiungi(a, regola, chats=None, il=None):
        lim = extra.momento(extra.limite(a), fine_giornata=True)
        if lim and lim <= adesso:
            return                     # offerte già chiuse: l'avviso non servirebbe più a niente
        if regola and a["id"] not in visti and not extra.ritirata(a) \
                and (chats or not registro.gia(extra.Registro.chiave("nuovo", a["id"]))):
            visti.add(a["id"])
            voci.append({"a": a, "r": regola, "chat": chats, "il": il or adesso.strftime("%Y-%m-%dT%H:%M")})
    for a in [x for x in freschi if x.get("lista")] + arretrati:
        aggiungi(a, regola_che_scatta(a, regole))
    for c in coda:
        aggiungi(per_id[c["id"]], c.get("r") or "Avviso", c.get("chat"), c.get("il"))
    for a in [x for x in freschi if not x.get("lista")]:
        aggiungi(a, regola_che_scatta(a, regole))
    for a in tardive:
        aggiungi(a, "Occasione")

    massimo = int(cfg.get("max_avvisi_per_giro", 25))
    # una scheda che il PVP non ha voluto mostrare (primo controllo negativo) aspetta la conferma del giro dopo
    pronte = [v for v in voci if not v["a"].get("ritiro")]
    adesso_, dopo = pronte[:massimo], pronte[massimo:] + [v for v in voci if v["a"].get("ritiro")]
    in_piu = [v for v in pronte[massimo:] if v["a"]["id"] not in {c["id"] for c in coda}]
    try:
        calcola_dintorni([v["a"] for v in adesso_], massimo)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    inviati, falliti = 0, []
    for v in adesso_:
        a = v["a"]
        aggiorna_perche(a)
        mancati = telegram_avviso(a, v["r"], v["chat"])
        arrivato = len(mancati) < len(v["chat"] or telegram_chat())
        if arrivato:
            registro.segna(extra.Registro.chiave("nuovo", a["id"]))
            inviati += 1
        if mancati:
            falliti.append({**v, "chat": mancati if arrivato or v["chat"] else None})
        time.sleep(1.1)
    stato["coda_avvisi"] = [{"id": v["a"]["id"], "r": v["r"], "chat": v["chat"], "il": v["il"]} for v in falliti + dopo][:300]
    if in_piu:
        telegram_invia(f"➕ Altri <b>{len(pronte) - massimo}</b> lotti corrispondono ai tuoi avvisi: "
                       "li trovi già in dashboard e te li mando con i prossimi controlli.")
    if stato["coda_avvisi"]:
        log(f"  Avvisi in coda per il prossimo giro: {len(stato['coda_avvisi'])}")
    return inviati


def main():
    log(f"Monitor Aste {VERSIONE}")
    cfg = carica_impostazioni()
    filtri = Filtri(cfg)
    regole = regole_avviso(cfg)
    dati = leggi_dato("aste", {"aste": []})
    # Ripartenza da zero (comando /riparti del bot): dashboard e avvisi ricominciano come al primo avvio.
    # Si tengono solo le cache che non cambiano nulla (coordinate, bandi del Demanio, prezzi dei metalli).
    rip = str(cfg.get("ripartenza") or "")
    stato_prec = dati.get("stato") or {}
    ripartenza = bool(rip and stato_prec.get("ripartenza") != rip)
    if ripartenza:
        log(f"RIPARTENZA DA ZERO ({rip})")
        dati = {"aste": [], "stato": {"ripartenza": rip, **{k: stato_prec[k] for k in
                ("coordinate", "demanio_bandi", "prezzi_metalli", "notifiche", "alias", "esiti", "pvp_regioni") if k in stato_prec}}}
    esistenti = {a["id"]: a for a in dati.get("aste", [])}
    ultimo = dati.get("aggiornato")
    primo_avvio = not ultimo

    oggi_d = oggi()
    adesso_dt = dt.datetime.now(TZ).replace(tzinfo=None)
    s = session()
    raccolti, esito_fonti = [], {}
    stato = dati.get("stato") or {}
    if ultimo:
        ore = (adesso_dt - (extra.momento(ultimo) or adesso_dt)).total_seconds() / 3600
        log(f"  Giro precedente: {ultimo.replace('T', ' ')} ({ore:.1f} ore fa)")

    def dal_giorno(fonte):
        if primo_avvio:
            return oggi_d - dt.timedelta(days=int(cfg.get("backfill_giorni", 30)))
        return dt.date.fromisoformat(ultimo_ok(stato, fonte, ultimo)[:10]) - dt.timedelta(days=2)
    dal = dal_giorno("PVP")

    attive = {k.lower(): bool(v) for k, v in (cfg.get("fonti") or {}).items()}

    def attiva(nome):
        return attive.get(nome.lower(), True)

    # --- PVP. Se non risponde si riprova in fondo, dopo le altre fonti: un intoppo di un minuto non costa un'ora
    def leggi_pvp() -> bool:
        """Aggiunge i lotti a `raccolti`. True se conviene riprovare (il sito non rispondeva)."""
        try:
            if not attiva("pvp"):
                raise _Spenta()
            regioni = pvp_regioni(s, stato, oggi_d.isoformat())
            n = 0
            cat_mobili = None if (filtri.kw or filtri.lista.voci or "sport_outdoor" in filtri.cat_attive) else list(PVP_CAT)
            # Recupero profondo (una volta sola): aste pubblicate molti mesi fa ma ancora aperte.
            # Al primo avvio si guardavano solo gli ultimi `backfill_giorni`: così se ne perdevano.
            recupero = not stato.get("pvp_recupero_fatto")
            dal_pvp = min(dal, oggi_d - dt.timedelta(days=int(cfg.get("recupero_giorni", 240)))) if recupero else dal
            tipi_noti = set(stato.get("pvp_tipi") or ["MOBILI", "IMMOBILI"])
            tipi_letti = {"MOBILI", "IMMOBILI"}
            for tipo in ["MOBILI", "IMMOBILI", "ALTRO", "AZIENDE", "VALORI/CREDITI"]:
                if tipo == "IMMOBILI" and "immobili" not in filtri.cat_attive:
                    continue
                sottocat = cat_mobili if tipo == "MOBILI" and cat_mobili else [None]
                # tipo mai letto prima (dalla 3.1): si recuperano anche i suoi annunci vecchi ancora aperti
                dal_tipo = dal_pvp if tipo in tipi_noti else min(dal_pvp, oggi_d - dt.timedelta(days=int(cfg.get("recupero_giorni", 240))))
                if tipo not in ("MOBILI", "IMMOBILI"):
                    # tipi secondari: se uno non risponde si riprova al giro dopo, senza dare per guasto tutto il PVP
                    try:
                        letti = list(pvp_scarica(s, tipo, dal_tipo))
                    except Exception as e:  # noqa: BLE001
                        log(f"  PVP {tipo}: non letto ({type(e).__name__})")
                        continue
                    tipi_letti.add(tipo)
                for c in sottocat:
                    for x in (pvp_scarica(s, tipo, dal_tipo, c) if tipo in ("MOBILI", "IMMOBILI") else letti):
                        if RX_PROVA.search(x.get("descLotto") or ""):
                            continue
                        a = pvp_normalizza(x, regioni)
                        if tipo not in tipi_noti:
                            if (a.get("scadenza") or "9999")[:10] < oggi_d.isoformat():
                                continue
                            a["_recupero"] = tipo != "ALTRO"      # in "Altro" ci sono anche auto e furgoni: quelli si avvisano
                            raccolti.append(a)
                            n += 1
                            continue
                        pub = x.get("dataPubblicazione")
                        if recupero and pub and dt.date.fromisoformat(pub[:10]) < dal:
                            if (a.get("scadenza") or "9999")[:10] < oggi_d.isoformat():
                                continue            # già chiusa: nel recupero interessano solo le aste ancora aperte
                            a["_recupero"] = True   # niente avviso "nuovo" (la tua lista arriva col recupero avvisi)
                        raccolti.append(a)
                        n += 1
            stato["pvp_tipi"] = sorted(tipi_noti | tipi_letti)
            if recupero:
                stato["pvp_recupero_fatto"] = True
                log(f"  PVP: recupero profondo dal {dal_pvp}")
            esito_fonti["PVP"] = {"ok": True, "letti": n}
        except _Spenta:
            pass
        except Exception as e:  # noqa: BLE001
            muto = isinstance(e, (requests.ConnectionError, requests.Timeout))
            log("  PVP non letto:", pulisci_errore(e)[:160]) if muto else traceback.print_exc()
            esito_fonti["PVP"] = {"ok": False, "errore": errore_breve(e)}
            return muto
        return False

    prima_del_pvp = len(raccolti)
    riprova_pvp = leggi_pvp()
    if riprova_pvp:
        del raccolti[prima_del_pvp:]

    # --- Gobid: si legge solo se il PC di casa carica gobid/gobid.json (Gobid non consente la lettura dai server)
    gobid_visti = set()
    if attiva("gobid"):
        f = ROOT / "gobid" / "gobid.json"
        if f.exists():
            try:
                g = json.loads(f.read_text(encoding="utf-8"))
                for a in g.get("aste", []):
                    a["categoria"] = classifica_testo(a["titolo"] + " " + a.get("descrizione", ""))
                    raccolti.append(a)
                    gobid_visti.add(a["id"])
                eta = (adesso_dt - dt.datetime.fromisoformat(g["aggiornato"])).total_seconds() / 3600
                esito_fonti["Gobid"] = {"ok": True, "letti": len(gobid_visti), "dal_pc": g["aggiornato"]}
                if eta > 30:
                    esito_fonti["Gobid"] = {"ok": False, "errore": f"il PC non aggiorna Gobid da {int(eta)} ore (acceso?). Restano le aste già raccolte."}
                    gobid_visti = set()
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                esito_fonti["Gobid"] = {"ok": False, "errore": str(e)[:300]}
        else:
            # prima questo caso non si vedeva da nessuna parte: la fonte sembrava accesa ma non è mai arrivato nulla
            esito_fonti["Gobid"] = {"ok": False, "errore": "nessun dato ricevuto dal PC di casa (si spegne con /fonte gobid off)"}

    # --- fonti aggiuntive. Una fonte al suo primo giro non manda avvisi (caricherebbe tutto lo storico).
    inizializzate = set(stato.get("fonti_inizializzate") or (["PVP"] if not primo_avvio else []))
    if not stato.get("gobid_ricevuto"):
        inizializzate.discard("Gobid")
    if esito_fonti.get("Gobid", {}).get("ok"):
        stato["gobid_ricevuto"] = True
    elenco_completo = {}

    def raccogli(nome, generatore, completo=False):
        if not attiva(nome.replace(" ", "_")) or not attiva(nome):
            return
        visti, n = set(), 0
        try:
            for a in generatore:
                raccolti.append(a)
                visti.add(a["id"])
                n += 1
            esito_fonti[nome] = {"ok": True, "letti": n}
            if completo:
                elenco_completo[nome] = visti
        except Exception as e:  # noqa: BLE001
            if isinstance(e, (requests.ConnectionError, requests.Timeout)):
                log(f"  {nome} non letto:", pulisci_errore(e)[:160])
            else:
                traceback.print_exc()
            esito_fonti[nome] = {"ok": False, "errore": errore_breve(e)}

    cache_bandi = stato.setdefault("demanio_bandi", {})
    raccogli("Demanio", demanio_scarica(session(), dal_giorno("Demanio") if "Demanio" in inizializzate
                                        else oggi_d - dt.timedelta(days=120), cache_bandi))
    ultimo_id = int(stato.get("inddisc_ultimo_id") or 0)
    raccogli("Industrial Discount", inddisc_scarica(session(), ultimo_id, "Industrial Discount" not in inizializzate))
    raccogli("AsteBusiness", astebusiness_scarica(session()), completo=True)
    raccogli("Affide", affide(stato, adesso_dt, cfg, esistenti), completo=True)
    raccogli("ProntoPegno", prontopegno(stato, adesso_dt, esistenti), completo=True)
    posta_u, posta_p = os.environ.get("POSTA_UTENTE", "").strip(), os.environ.get("POSTA_PASSWORD", "").strip()
    if posta_u and posta_p and attiva("email"):
        inizializzate.add("Email")
        try:
            da_posta = list(fonti.posta_scarica(posta_u, posta_p, os.environ.get("POSTA_SERVER", "").strip(), stato.setdefault("posta", {}),
                                                vuoto, log=log))
            for a in da_posta:
                a["categoria"] = classifica_testo(testo_di(a))
                inizializzate.add(a["fonte"])
            raccolti += da_posta
            esito_fonti["Email"] = {"ok": True, "letti": len(da_posta)}
        except Exception as e:  # noqa: BLE001
            esito_fonti["Email"] = {"ok": False, "errore": f"casella non leggibile ({type(e).__name__}): controlla POSTA_UTENTE e POSTA_PASSWORD"}
    if riprova_pvp:
        time.sleep(float(cfg.get("pausa_riprova_pvp", 60)))
        log("  PVP: secondo tentativo")
        quanti = len(raccolti)
        if leggi_pvp():
            del raccolti[quanti:]
    if gobid_visti and esito_fonti.get("Gobid", {}).get("ok"):
        elenco_completo["Gobid"] = gobid_visti
    if INDDISC_STATO.get("max_id"):
        stato["inddisc_ultimo_id"] = max(INDDISC_STATO["max_id"], ultimo_id)

    for nome, x in esito_fonti.items():
        if x.get("ok"):
            stato.setdefault("ultimo_ok", {})[nome] = adesso_dt.strftime("%Y-%m-%dT%H:%M")

    if ripartenza and not esito_fonti.get("PVP", {}).get("ok"):
        # senza il PVP la ripartenza sarebbe a metà e al giro dopo arriverebbero centinaia di avvisi: riprovo
        log("Ripartenza rimandata: il PVP non ha risposto. Riprovo al prossimo giro.")
        sys.exit(1)

    # --- doppioni dichiarati (AsteBusiness indica il numero PVP)
    pvp_ids = {a["id"] for a in raccolti if a["fonte"] == "PVP"} | {k for k in esistenti if k.startswith("pvp-")}
    # alias: {vecchio_id: {"a": id_pvp, "d": data}} — stelle, stati e note sul doppione seguono l'asta PVP
    alias_reg = stato.setdefault("alias", {})
    alias_prima = {k: v["a"] for k, v in alias_reg.items() if isinstance(v, dict) and v.get("a")}
    for a in raccolti:
        if a.get("pvp_id") and f"pvp-{a['pvp_id']}" in pvp_ids:
            extra.registra_alias(alias_reg, a["id"], f"pvp-{a['pvp_id']}", a, oggi_d.isoformat())
    raccolti = [a for a in raccolti if not (a.get("pvp_id") and (f"pvp-{a['pvp_id']}" in pvp_ids or fonti.RX_CODICE.match(a["titolo"])))]

    # --- filtra, unisci, individua i nuovi
    nuovi, scartati = [], []
    adesso = adesso_dt.strftime("%Y-%m-%dT%H:%M")
    for a in raccolti:
        da_recupero = a.pop("_recupero", False)
        if not filtri.tieni(a):
            if a["fonte"] == "PVP" and not da_recupero and a["id"] not in esistenti:
                scartati.append(a)
            continue
        prec = esistenti.get(a["id"])
        if prec:
            a["visto_il"] = prec.get("visto_il", adesso)
            for k in ("portali", "portali_v", "stima", "immagine", "foto_cercata", "bando", "dintorni",
                      "termine", "cauzione", "letta", "ritiro", "beni", "beni_v"):
                # anche "portali": [] va tenuto (scheda letta, nessun portale): perdendolo si rileggeva la scheda a ogni giro
                if prec.get(k) is not None and not a.get(k):
                    a[k] = prec[k]
            if a["fonte"] == "PVP" and (prec.get("vendita_lista") or "")[:16] == (a.get("vendita_lista") or "")[:16]:
                a["scadenza"] = prec.get("scadenza") or a["scadenza"]      # vale l'ora della scheda, che può differire da quella in elenco
            elif (prec.get("scadenza") or "")[:16] != (a.get("scadenza") or "")[:16]:
                a.pop("termine", None)          # nuova data di vendita: il termine vecchio non vale più, si rilegge la scheda
                a.pop("portali_v", None)
        else:
            a["visto_il"] = adesso
            a["_nuova"] = True
            if a["fonte"] in inizializzate and not da_recupero:
                nuovi.append(a)
        esistenti[a["id"]] = a

    # regola unica di "seguita" (extra.aste_seguite): stella accesa, oppure stato Da valutare /
    # Sopralluogo / Offerta fatta. Le stelle tolte e gli stati Vinta / Scartata non tengono più il lotto.
    utente = carica_utente()
    if utente is None:
        seguite = set(stato.get("seguite_ultime") or [])
        log(f"  Aste seguite: uso l'elenco del giro precedente ({len(seguite)})")
    else:
        utente = U.rimappa(utente, alias_prima)       # ID dei doppioni già noti -> ID PVP
        seguite = extra.aste_seguite(utente)
        stato["seguite_ultime"] = sorted(seguite)

    if attiva("pvp") and esito_fonti.get("PVP", {}).get("ok"):
        try:
            for a in pvp_sbircia(scartati, stato.setdefault("sbirciati", []), filtri, int(cfg.get("sbircia_per_giro", 200)), adesso_dt):
                a["visto_il"] = adesso
                esistenti[a["id"]] = a
                if not primo_avvio:
                    nuovi.append(a)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        try:
            pvp_arricchisci(list(esistenti.values()), int(cfg.get("pvp_portali_per_giro", 600)), seguite, adesso_dt)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    try:
        cerca_foto(list(esistenti.values()), int(cfg.get("foto_per_giro", 600)))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    for a in esistenti.values():
        a.pop("_nuova", None)

    storico = stato.get("storico_prezzi") or {}
    archivio = leggi_dato("archivio", [])
    if stato.get("chiavi_v") != 3:
        extra.aggiorna_chiavi(archivio, storico)      # una volta sola: chiavi con l'impronta del testo
        stato["chiavi_v"] = 3
        log(f"  Storico prezzi ricostruito dall'archivio con le chiavi nuove: {len(storico)} voci")
    occ_cfg = cfg.get("occasioni") or {}
    casa = cfg.get("casa") or {}
    casa_xy = (float(casa["lat"]), float(casa["lon"])) if casa.get("lat") and casa.get("lon") else None

    # --- separa attive e chiuse
    soglia = (oggi_d - dt.timedelta(days=1)).isoformat()
    soglia_chiuse = (oggi_d - dt.timedelta(days=30)).isoformat()
    soglia_senza_data = (oggi_d - dt.timedelta(days=180)).isoformat()
    soglia_email = (oggi_d - dt.timedelta(days=30)).isoformat()
    n_ritirate = 0
    tenute, chiuse, chiuse_recenti = [], [], []
    # chiuse da tenere in dashboard 30 giorni ("Chiuse di recente"): seguite, oppure Offerta fatta / Vinta
    da_tenere_chiuse = seguite | {k for k in (utente or {}).get("stati") or {} if U.stato(utente, k) in ("offerta", "vinta")}
    for a in esistenti.values():
        if a["scadenza"] and a["scadenza"][:10] < soglia:
            chiuse.append(a)
            if a["id"] in da_tenere_chiuse and a["scadenza"][:10] >= soglia_chiuse:
                a["chiusa"] = True
                chiuse_recenti.append(a)
            continue
        a.pop("chiusa", None)          # riaperta o rinviata: torna tra le attive
        if not a["scadenza"] and (a.get("visto_il") or "9999")[:10] < (soglia_email if a.get("email") else soglia_senza_data) and a["id"] not in seguite:
            continue                   # senza data di chiusura: dopo sei mesi si toglie (prima restava per sempre)
        if extra.ritirata(a) and a["id"] not in seguite:
            n_ritirate += 1
            continue                   # annuncio ritirato dal PVP: non è un'asta a cui si può partecipare
        # i lotti già in dashboard ripassano dai filtri attuali (categorie nuove, città, esclusioni);
        # quelli che segui (stella o stato) restano comunque
        riclassifica(a)
        if not filtri.tieni(a) and a["id"] not in seguite:
            continue
        if a["fonte"] in elenco_completo and not a.get("email") and a["id"] not in elenco_completo[a["fonte"]]:
            continue
        if a.get("pvp_id") and f"pvp-{a['pvp_id']}" in pvp_ids:
            extra.registra_alias(alias_reg, a["id"], f"pvp-{a['pvp_id']}", a, oggi_d.isoformat())
            continue
        tenute.append(a)

    if stato.get("affide"):
        in_dash = {a["id"] for a in tenute}
        stato["affide"]["_lotti"] = {i: a for i, a in (stato["affide"].get("_lotti") or {}).items() if f"affide-{i}" not in in_dash}

    if n_ritirate:
        log(f"  Annunci ritirati dal PVP tolti dalla dashboard: {n_ritirate}")
    tenute, n_doppi, coppie = extra.togli_doppioni(tenute)
    if n_doppi:
        log(f"  Doppioni tra portali tolti: {n_doppi}")
    for a, id_pvp in coppie:
        extra.registra_alias(alias_reg, a["id"], id_pvp, a, oggi_d.isoformat())
    alias = extra.pota_alias(alias_reg, oggi_d.isoformat(), {a["id"] for a in tenute})
    nuovi_alias = set(alias) - set(alias_prima)
    if nuovi_alias:
        log(f"  Alias nuovi (doppione -> PVP): {len(nuovi_alias)} · totale {len(alias)}")
    extra.assegna_km(tenute, casa_xy, stato.setdefault("coordinate", {}))
    try:
        prezzi_met = extra.prezzi_metalli(cfg, stato)
        log(f"  Prezzi metalli €/g: {prezzi_met}")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        prezzi_met = {}
    for a in tenute:
        a.pop("stima_oro", None)
        if a.get("oro_fino"):
            if prezzi_met.get("oro"):
                a["stima_oro"] = {"valore": round(a["oro_fino"] * prezzi_met["oro"]), "grammi_fini": a["oro_fino"], "metallo": "oro",
                                  "dettaglio": f"{a['oro_fino']:g} g di oro fino (dichiarati) a € {prezzi_met['oro']:.2f}/g".replace(".", ",")}
            continue
        if a["fonte"] == "ProntoPegno" and not fonti.oro_pieno(a):
            continue
        if a["categoria"] in ("orologi_gioielli", "collezionismo", "altro") and prezzi_met:
            st = extra.stima_preziosi(a["titolo"] if a["fonte"] == "ProntoPegno" else testo_di(a), prezzi_met)
            if st:
                a["stima_oro"] = st
    for a in tenute:
        a["parole"] = filtri.parole_trovate(a)
        a["lista"] = filtri.lista.trova(a) or None
        valuta_occasione(a, storico, occ_cfg, oggi_d.isoformat())
        nome_breve(a)
    extra.segna_doppioni([a for a in tenute if (extra.limite(a) or "9999") > adesso])
    # occasioni scoperte dopo la pubblicazione (è arrivata la stima, è cambiato il prezzo, o il monitor ha imparato
    # un segnale nuovo): si segnalano poche per giro, le migliori prima, finché non sono state viste tutte
    viste = stato.get("occ_viste")
    if viste is None:
        viste = [a["id"] for a in tenute if a.get("occasione") and not a.get("_stima_nuova")
                 and not any("prezzo basso per l'anno" in m or m.startswith("vale circa") for m in a["occasione"]["motivi"])]
    viste, id_nuovi = set(viste), {a["id"] for a in nuovi}
    tardive = [a for a in tenute if a.get("occasione") and a["id"] not in viste and a["id"] not in id_nuovi]
    for a in tenute + chiuse_recenti:
        a.pop("_stima_nuova", None)
    tenute.sort(key=lambda a: (extra.limite(a) or "9999"))

    # --- archivio dei lotti chiusi (per vedere cosa è già passato e a che prezzo)
    extra.archivia(archivio, chiuse, chiave_storico, oggi_d.isoformat())
    extra.segna_deserte(archivio, tenute, chiave_storico)
    if chiuse_recenti:
        log(f"  Chiuse di recente tenute in dashboard: {len(chiuse_recenti)}")

    # --- salvataggio (usato anche come "checkpoint" subito dopo gli invii Telegram)
    def salva():
        out = {
            "aggiornato": adesso,
            "versione": VERSIONE,
            "fonti": esito_fonti,
            "categorie": CATEGORIE_LABEL,
            "nuovi_ultimo_giro": len(nuovi),
            "casa": bool(casa_xy),
            "diritti": cfg.get("diritti_portali") or {},
            "stato": {**stato, "storico_prezzi": {k: v for k, v in storico.items()
                                                  if v[1] >= (oggi_d - dt.timedelta(days=730)).isoformat()},
                      "demanio_bandi": dict(list(cache_bandi.items())[-300:]),
                      "fonti_inizializzate": sorted(inizializzate | {k for k, v in esito_fonti.items() if v.get("ok")})},
            "aste": tenute + chiuse_recenti,     # le chiuse hanno "chiusa": true
            "alias": alias,
        }
        scrivi_dato("aste", out)
        scrivi_dato("archivio", archivio)
        # segnale per il workflow: lo stato di questo giro è su disco e va salvato nel ramo "stato"
        (DATI_DIR / ".stato_scritto").write_text(adesso, encoding="utf-8")

    # registro delle notifiche già partite: impedisce i doppioni anche se un giro rilegge uno stato vecchio
    registro = extra.Registro(stato.setdefault("notifiche", {}))

    # --- avvisi Telegram
    inviati = 0
    modalita = cfg.get("avvisi_modalita", "subito")
    if cfg.get("avvisi_in_pausa"):
        log("Avvisi in pausa (comando /pausa)")
    elif not primo_avvio:
        inviati = manda_avvisi(cfg, stato, tenute, nuovi, tardive, regole, registro, modalita, adesso_dt, viste)
    elif os.environ.get("TELEGRAM_BOT_TOKEN"):
        n_lista = sum(1 for a in tenute if a.get("lista"))
        n_occ = sum(1 for a in tenute if a.get("occasione"))
        telegram_invia(("🔄 <b>Monitor ripartito da zero.</b>\n" if ripartenza else "✅ <b>Monitor aste attivo.</b>\n")
                       + f"In dashboard: <b>{len(tenute)}</b> aste aperte · ⭐ {n_lista} nella tua lista · ⚡ {n_occ} occasioni.\n"
                       "Al prossimo giro ti mando i lotti della tua lista; poi solo le aste nuove che rispettano i tuoi avvisi.")

    utente_ora = None
    if not cfg.get("avvisi_in_pausa") and not primo_avvio:
        # utente.enc riletto ADESSO da GitHub: valgono anche le stelle messe durante questo giro
        utente_ora = carica_utente()
        if utente_ora is not None:
            utente_ora = U.rimappa(utente_ora, alias)   # stella sul doppione = stella sull'asta PVP
        if utente_ora is None:
            log("  utente.enc illeggibile: promemoria e aggiornamenti sulle aste seguite rimandati al prossimo giro")
        else:
            # promemoria sulle aste che segui
            try:
                n = extra.promemoria(tenute, utente_ora, stato.setdefault("promemoria", {}), adesso_dt, telegram_invia, euro, registro)
                if n:
                    log(f"  Promemoria inviati: {n}")
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            # novità sulle aste che segui (prezzo, data, ribasso, chiusura)
            try:
                n = extra.variazioni_seguite(tenute, utente_ora, stato.setdefault("seguite_foto", {}), telegram_invia, euro, registro, adesso_dt)
                if n:
                    log(f"  Aggiornamenti su aste seguite: {n}")
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            # conferme su Telegram per stelle e stati messi dalla dashboard (/conferme on|off dal bot)
            try:
                n = extra.conferme_dashboard(tenute + chiuse_recenti, utente_ora, stato, telegram_invia, euro, registro,
                                             attive=cfg.get("conferme_dashboard", True) is not False)
                if n:
                    log(f"  Conferme di azioni dalla dashboard: {n}")
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        # riepilogo del mattino: al primo giro DOPO l'ora scelta (GitHub salta spesso dei giri: con
        # "esattamente alle 8" il riepilogo non partiva quasi mai), ma non oltre 6 ore dopo
        ora_riep = cfg.get("riepilogo_ora", 8)
        if ora_riep is not None and int(ora_riep) <= adesso_dt.hour < int(ora_riep) + 6 \
                and stato.get("ultimo_riepilogo") != oggi_d.isoformat():
            if telegram_invia(extra.riepilogo(tenute, adesso_dt, euro, titolo_breve, stato.setdefault("affari_detti", []))):
                stato["ultimo_riepilogo"] = oggi_d.isoformat()
        try:
            elenchi_pegni(stato, tenute, prezzi_met.get("oro") or 0, adesso_dt, registro)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        # pegni in chiusura che costano ancora meno dell'oro che contengono
        try:
            pegni_in_chiusura(stato, tenute, seguite, prezzi_met.get("oro"), adesso_dt, cfg, registro)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    # --- esito delle aste seguite già chiuse: aggiudicata (quando e a quanto) oppure deserta (esiti.py).
    # Il PVP non pubblica il prezzo: lo si legge sul portale del gestore, ricontrollando a intervalli
    # via via più lunghi finché l'esito compare (al massimo `esiti_giorni` dalla chiusura).
    reg_esiti = stato.setdefault("esiti", {})
    if cfg.get("esiti", True) is not False and not primo_avvio:
        try:
            u_es = utente_ora if utente_ora is not None else utente
            traccia = None                     # utente.enc illeggibile: si aggiornano solo le schede già aperte
            if u_es is not None:
                u_es = U.rimappa(u_es, alias)
                traccia = extra.aste_seguite(u_es) | {k for k in (u_es.get("stati") or {}) if U.stato(u_es, k) in ("offerta", "vinta")}
            conta = esiti.aggiorna(reg_esiti, tenute + chiuse_recenti, tenute, traccia, u_es, adesso_dt,
                                   None if cfg.get("avvisi_in_pausa") else telegram_invia, euro, registro, chiave_storico,
                                   giorni=int(cfg.get("esiti_giorni", esiti.GIORNI)),
                                   massimo=int(cfg.get("esiti_per_giro", 40)), log=log)
            log(f"  Esiti delle aste seguite: {conta['schede']} schede · {conta['controlli']} pagine controllate · "
                f"{conta['trovati']} esiti nuovi · {conta['avvisi']} messaggi")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    # per la dashboard: l'esito sulle aste seguite già chiuse e, nell'archivio, il prezzo di aggiudicazione
    for a in tenute + chiuse_recenti:
        a.pop("esito", None)
        rec = reg_esiti.get(a["id"])
        fine = esiti.fine_gara((rec or {}).get("scadenza"))
        if rec and fine and fine <= adesso_dt:
            a["esito"] = esiti.per_dashboard(rec)
    esiti.applica_archivio(archivio, reg_esiti)

    # allarme se una fonte smette di funzionare
    extra.controlla_fonti(esito_fonti, stato.setdefault("errori_fonti", {}), telegram_invia)

    # checkpoint: lo stato con le notifiche appena partite va su disco SUBITO, così se il resto del giro
    # si blocca il workflow salva comunque questo stato e al giro dopo non si rimanda nulla
    try:
        salva()
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    # --- dintorni degli altri immobili in dashboard (pochi per giro) e motivi per la dashboard
    try:
        n = calcola_dintorni(tenute, int(cfg.get("dintorni_per_giro", 30)))
        if n:
            log(f"  Dintorni calcolati per {n} immobili")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    for a in tenute:
        aggiorna_perche(a)

    # --- salva
    salva()

    log(f"Fatto. In dashboard: {len(tenute)} · nuovi: {len(nuovi)} · avvisi inviati: {inviati} · archivio: {len(archivio)} · fonti: {esito_fonti}")
    if not any(f.get("ok") for f in esito_fonti.values()):
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except DatiIllegibili as ex:
        log(f"::error::{ex}. Giro annullato senza toccare dashboard, storico e avvisi.")
        sys.exit(1)
