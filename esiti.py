"""
Monitor Aste — ESITO delle aste che segui: aggiudicata (quando e a quanto) oppure deserta.

Il PVP non pubblica il prezzo di aggiudicazione: lo pubblica il portale del GESTORE della vendita
(il sito dove si fa l'offerta, tipo "V" tra i portali del lotto: Fallco Aste, Aste Telematiche…),
da poche ore a qualche settimana dopo la gara. Per questo, per ogni asta che segui, il monitor tiene
una scheda in stato["esiti"] (chiave = ID dell'asta, es. "pvp-4600001") e, dopo la chiusura,
rilegge la pagina del gestore a intervalli via via più lunghi:

    prime 6 ore dalla chiusura   a ogni giro (circa ogni ora)
    fino a 3 giorni              ogni 3 ore
    fino a 14 giorni             ogni 12 ore
    poi                          una volta al giorno, fino a `esiti_giorni` (60) dalla chiusura

Ci si ferma quando l'esito è chiaro:
  - "aggiudicata" con il prezzo (se il prezzo manca si insiste ancora fino a 15 giorni);
  - "deserta": scritto sulla pagina, oppure lo stesso lotto (tribunale + procedura + lotto + città)
    è tornato all'asta con una data successiva, cioè il tentativo precedente non è stato venduto;
  - "sospesa" (sospesa, revocata, annullata, ritirata) scritto sulla pagina;
  - nulla dopo `esiti_giorni`: un ultimo messaggio lo dice, con il link alla scheda.

La lettura della pagina è prudente: "aggiudicata" solo se è lo STATO della gara (una riga a sé,
o "Esito: …", "Stato asta: …") oppure se c'è un importo accanto a "prezzo di aggiudicazione";
le frasi delle condizioni di vendita ("in caso di asta deserta…", "entro 7 giorni dalla data di
aggiudicazione") non contano. Si rispetta il robots.txt di ogni sito.

Solo requests e la libreria standard: lo usa anche bot.py (comando /esito), che non ha BeautifulSoup.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import time
from html.parser import HTMLParser
from urllib import robotparser
from urllib.parse import urlsplit

import requests

UA = "MonitorAste/1.0 (uso personale; esito delle aste seguite)"
SALTA = ("pvp.giustizia.it",)          # app JavaScript: l'esito non è nella pagina
RITARDO = dt.timedelta(minutes=30)     # primo controllo: mezz'ora dopo la fine della gara
GIORNI = 60                            # dopo tanti giorni dalla chiusura si smette di cercare
GIORNI_PREZZO = 15                     # "aggiudicata" senza prezzo: si insiste fino a qui
MAX_PAGINE = 3                         # pagine lette per asta a ogni controllo (gestore per primo)
DEFINITIVI = ("aggiudicata", "deserta", "sospesa", "non_trovato")
ETICHETTE = {"aggiudicata": "Aggiudicata", "deserta": "Deserta", "sospesa": "Sospesa o revocata",
             "chiusa": "Chiusa, esito non ancora pubblicato", "non_trovato": "Esito non pubblicato", None: "In attesa"}


# ---------------------------------------------------------------- dalla pagina al testo

class _Testo(HTMLParser):
    """Testo visibile di una pagina, una riga per blocco (celle, paragrafi, voci di elenco…)."""
    BLOCCHI = {"p", "div", "br", "tr", "td", "th", "li", "ul", "ol", "dt", "dd", "dl", "table", "tbody", "thead",
               "section", "article", "header", "footer", "aside", "main", "nav", "h1", "h2", "h3", "h4", "h5", "h6",
               "label", "button", "option", "select", "form", "fieldset", "legend", "figure", "figcaption", "hr",
               "blockquote", "pre"}
    SALTA = {"script", "style", "noscript", "template", "svg", "head", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pezzi, self.dentro = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SALTA:
            self.dentro += 1
        else:
            # i tag in linea diventano uno spazio: "<b>5.000,00</b><em>Totale</em>" non si incolla
            self.pezzi.append("\n" if tag in self.BLOCCHI else " ")

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCCHI:
            self.pezzi.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SALTA:
            self.dentro = max(0, self.dentro - 1)
        else:
            self.pezzi.append("\n" if tag in self.BLOCCHI else " ")

    def handle_data(self, data):
        if not self.dentro:
            self.pezzi.append(data)


def testo_html(h: str) -> str:
    p = _Testo()
    try:
        p.feed(h or "")
        p.close()
    except Exception:  # noqa: BLE001  (HTML rotto: si usa quello che si è letto)
        pass
    return pulisci("".join(p.pezzi))


def pulisci(t: str) -> str:
    t = html.unescape(t or "").replace("\xa0", " ").replace("’", "'").replace("\u200b", "")
    righe = (re.sub(r"[ \t\r\f\v]+", " ", r).strip() for r in t.split("\n"))
    return "\n".join(r for r in righe if r)


# ---------------------------------------------------------------- lettura dell'esito dal testo

NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+\.\d{2}|\d+(?:[,.]\d{1,2})?)"
_NON_PREZZO = r"(?!\d|[.,]\d)(?!\s*(?:%|per\s*cento|giorn|gg\b|mes[ei]|ann[oi]\b|ore\b|minut|rate|/))"
_DATA = r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})"
_ORA = r"(?:\s*(?:ore|h\.?|alle(?:\s+ore)?|-|,)?\s*(\d{1,2})\s*[:.]\s*(\d{2}))?"

_STATO = r"(?:(?:stato|esito)(?:\s+(?:della\s+|dell')?(?:gara|asta|vendita|lotto|esperimento|procedura))?\s*[:\-–]?\s*)?"
_SOGG = r"(?:(?:la\s+|il\s+)?(?:gara|asta|vendita|lotto|bene|esperimento)\s+)?"
_CHIUSA = r"(?:(?:chius[ao]|terminat[ao]|conclus[ao])\s*[-–,:/]?\s*(?:e\s+)?)?"
R_RIGA_AGG = re.compile(r"^" + _STATO + _SOGG + _CHIUSA + _SOGG +
                        r"(?:aggiudicat[aoi]|vendut[aoi])(?:\s+(?:in\s+via\s+)?(?:provvisori\w*|definitiv\w*))?$")
R_RIGA_DES = re.compile(r"^" + _STATO + _SOGG + _CHIUSA + _SOGG +
                        r"(?:(?:andat[ao]\s+)?desert[ao]|non\s+(?:aggiudicat[aoi]|vendut[aoi])|invendut[aoi])$")
R_RIGA_SOS = re.compile(r"^" + _STATO + _SOGG + r"(?:sospes[ao]|revocat[ao]|annullat[ao]|ritirat[ao]|rinviat[ao])"
                        r"(?:\s+(?:dal|dalla|su|per)\b.{0,40})?$")
R_RIGA_CHIUSA = re.compile(r"^" + _STATO + r"(?:(?:gara|asta|vendita)\s+(?:chiusa|terminata|conclusa)|"
                           r"in\s+attesa\s+(?:di|dell[a'])\s*(?:esito|aggiudicazione|verbale))$")

R_PREZZO_AGG = re.compile(
    r"(?:prezzo|importo|valore|somma|offerta)\s+(?:di\s+|dell'\s*|della\s+)?aggiudicazione"
    r"(?:\s+(?:provvisoria|definitiva))?\s*(?:\(?\s*(?:€|euro|eur)\s*\)?)?\s*[:=]?\s*(?:€|euro|eur\.?)?\s*:?\s*"
    + NUM + _NON_PREZZO, re.I)
R_AGG_A = re.compile(
    r"(?:aggiudicat|vendut)[aoi]\w*\s+(?:(?:in\s+via\s+)?(?:provvisori\w*|definitiv\w*)\s+)?"
    r"(?:a|per|al\s+prezzo\s+di|per\s+il\s+prezzo\s+di|per\s+l'importo\s+di|all'importo\s+di|con\s+(?:un'?\s*)?offerta\s+di)"
    r"\s*(?:€|euro|eur\.?)\s*:?\s*" + NUM + _NON_PREZZO, re.I)
R_MIGLIORE = re.compile(
    r"(?:miglior[ea]?\s+offerta|offerta\s+(?:più\s+alta|massima|vincente|migliore|aggiudicataria)|"
    r"prezzo\s+(?:finale|raggiunto|di\s+vendita|di\s+chiusura))\s*(?:\(?\s*€\s*\)?)?\s*:?\s*(?:€|euro)?\s*:?\s*" + NUM + _NON_PREZZO, re.I)
R_DATA_AGG = re.compile(
    r"(?:data\s+(?:di\s+|della\s+|dell'\s*)?aggiudicazione|aggiudicat[aoi]\w*(?:\s+(?:provvisori\w*|definitiv\w*))?\s+(?:il|in\s+data)|"
    r"data\s+(?:dell'\s*)?esito)\s*:?\s*" + _DATA + _ORA, re.I)
R_DOPO_FRASE = re.compile(r"\s*,?\s*(?:il|in\s+data|del|in\s+data\s+del)\s+" + _DATA + _ORA, re.I)
R_DATA_FINE = re.compile(
    r"(?:termine\s+(?:della\s+)?(?:vendita|gara|asta)|fine\s+(?:della\s+)?(?:gara|asta|vendita)|"
    r"chiusura\s+(?:della\s+)?(?:gara|asta)|data\s+(?:di\s+)?(?:fine|chiusura)\s+(?:della\s+)?(?:gara|asta|vendita)|"
    r"scadenza\s+(?:della\s+)?(?:gara|asta))\s*:?\s*" + _DATA + _ORA, re.I)


def importo(s: str) -> float | None:
    """'5.000,00' / '5000,00' / '5,000.00' / '5.000' -> float."""
    s = (s or "").strip().rstrip(".,")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v > 0 else None


def _data(m) -> str | None:
    g, mm, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        d = dt.datetime(a, mm, g)
    except ValueError:
        return None
    if m.lastindex and m.lastindex >= 5 and m.group(4):
        try:
            d = d.replace(hour=int(m.group(4)), minute=int(m.group(5)))
            return d.strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            pass
    return d.strftime("%Y-%m-%d")


def leggi_esito(testo: str) -> dict | None:
    """Esito scritto nel testo di una pagina d'asta. None se non c'è nulla di riconoscibile.
    {"stato": aggiudicata|deserta|sospesa|chiusa, "prezzo": float|None, "data": iso|None, "provvisoria": bool}"""
    t = pulisci(testo)
    if not t:
        return None
    righe = [re.sub(r"[\s.;!]+$", "", r.lower()) for r in t.split("\n")]
    agg = [r for r in righe if len(r) <= 80 and R_RIGA_AGG.match(r)]
    des = any(len(r) <= 80 and R_RIGA_DES.match(r) for r in righe)
    sos = any(len(r) <= 120 and R_RIGA_SOS.match(r) for r in righe)
    chi = any(len(r) <= 80 and R_RIGA_CHIUSA.match(r) for r in righe)
    prezzo = None
    for rx in (R_PREZZO_AGG, R_AGG_A):
        for m in rx.finditer(t):
            v = importo(m.group(1))
            if v:
                prezzo = v
                break
        if prezzo:
            break
    frase = R_AGG_A.search(t)
    if agg or frase or (prezzo and not des):
        if not prezzo and (agg or frase):
            m = R_MIGLIORE.search(t)
            prezzo = importo(m.group(1)) if m else None
        # "aggiudicata per € 85.000,00 il 12/11/2026": la data subito dopo la frase
        m = (R_DATA_AGG.search(t) or (R_DOPO_FRASE.match(t, frase.end()) if frase else None)
             or R_DATA_FINE.search(t))
        return {"stato": "aggiudicata", "prezzo": prezzo, "data": _data(m) if m else None,
                "provvisoria": any("provvisori" in r for r in agg) or bool(re.search(r"aggiudicat\w*\s+(?:in\s+via\s+)?provvisori", t, re.I))}
    if des:
        m = R_DATA_FINE.search(t)
        return {"stato": "deserta", "prezzo": None, "data": _data(m) if m else None, "provvisoria": False}
    if sos:
        return {"stato": "sospesa", "prezzo": None, "data": None, "provvisoria": False}
    if chi:
        return {"stato": "chiusa", "prezzo": None, "data": None, "provvisoria": False}
    return None


def _peso(e: dict | None) -> int:
    if not e:
        return -1
    return {"aggiudicata": 3, "deserta": 2, "sospesa": 1, "chiusa": 0}.get(e.get("stato"), -1) + (1 if e.get("prezzo") else 0)


# ---------------------------------------------------------------- lettura delle pagine (robots.txt rispettato)

_ROBOTS: dict = {}


def robots_ok(url: str) -> bool:
    u = urlsplit(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _ROBOTS:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", timeout=15, headers={"User-Agent": UA})
            # 401/403 sul robots.txt = accesso negato, 5xx = non si sa: in entrambi i casi non si legge
            vietato = r.status_code in (401, 403) or r.status_code >= 500
            rp.parse(["User-agent: *", "Disallow: /"] if vietato else r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException as e:
            raise ConnectionError("robots.txt non raggiungibile") from e      # non è un divieto: si riprova al prossimo giro
        _ROBOTS[base] = rp
    return _ROBOTS[base].can_fetch(UA, url)


def scarica(url: str, timeout: int = 20) -> str:
    """Testo della pagina. Solleva se il sito non risponde o se il robots.txt non lo consente."""
    if not robots_ok(url):
        raise PermissionError("robots.txt non consente la lettura")
    r = requests.get(url, timeout=timeout, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    r.raise_for_status()
    return testo_html(r.text)


def dominio(url: str) -> str:
    return re.sub(r"^www\.", "", urlsplit(url or "").netloc.lower())


def pagine_esito(a: dict) -> list:
    """Dove cercare l'esito: il portale del gestore (V) per primo, poi i siti di pubblicità (P) con un link
    preciso all'inserzione. Per le aste non PVP (Industrial Discount, AsteBusiness, Gobid…) la loro scheda."""
    out = []
    if a.get("fonte") != "PVP" and a.get("url") and not a["url"].lower().endswith(".pdf"):      # un elenco PDF non dice com'è finita
        out.append(a["url"])
    for p in sorted(a.get("portali") or [], key=lambda p: 0 if p.get("tipo") == "V" else 1):
        if p.get("tipo") in ("V", "P") and p.get("url") and not p.get("generico"):
            out.append(p["url"])
    visti, buone = set(), []
    for u in map(sito_leggibile, out):
        if u.startswith("http") and u not in visti and not any(d in u for d in SALTA):
            visti.add(u)
            buone.append(u)
    return buone[:MAX_PAGINE]


def sito_leggibile(url: str) -> str:
    """Stessa pagina su un indirizzo che consente la lettura automatica. Fallco Aste: i siti dei singoli
    gestori (es. sivag.fallcoaste.it) vietano tutto nel robots.txt, www.fallcoaste.it mostra la stessa
    vendita (stesso percorso /vendita/…, con lo stato della gara e il prezzo di aggiudicazione) e la consente."""
    u = urlsplit(url or "")
    if u.netloc.endswith(".fallcoaste.it") and u.netloc != "www.fallcoaste.it" and u.path.startswith("/vendita/"):
        return f"https://www.fallcoaste.it{u.path}"
    return url


def controlla_pagine(pagine: list, get=None, falliti: set | None = None, attesa: float = 0.0) -> tuple:
    """Legge le pagine (gestore per primo) e torna (miglior esito o None, pagina, errori).
    Si ferma alla prima pagina con un esito definitivo e il prezzo. `falliti`: domini da saltare
    (non hanno risposto in questo giro: inutile riprovarli per ogni asta)."""
    get = get or scarica
    falliti = falliti if falliti is not None else set()
    meglio, da, errori = None, None, []
    for u in pagine:
        d = dominio(u)
        if d in falliti:
            errori.append(f"{d}: non risponde in questo giro")
            continue
        try:
            e = leggi_esito(get(u))
        except PermissionError:
            errori.append(f"{d}: il sito non consente la lettura automatica (robots.txt)")
            continue
        except Exception as ex:  # noqa: BLE001
            errori.append(f"{d}: {type(ex).__name__}")
            falliti.add(d)
            continue
        finally:
            if attesa:
                time.sleep(attesa)
        if _peso(e) > _peso(meglio):
            meglio, da = e, u
        if meglio and meglio["stato"] in ("aggiudicata", "deserta") and (meglio.get("prezzo") or meglio["stato"] == "deserta"):
            break
    return meglio, da, errori


# ---------------------------------------------------------------- schede e tempi dei controlli

def _adesso() -> dt.datetime:
    import extra
    return extra.ora_italia()


def _iso(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M")


def fine_gara(sc: str | None) -> dt.datetime | None:
    if not sc:
        return None
    try:
        return dt.datetime.fromisoformat(sc if len(sc) > 10 else sc + "T12:00")
    except ValueError:
        return None


def passo(eta: dt.timedelta) -> dt.timedelta:
    """Quanto aspettare prima del prossimo controllo, in base a quanto tempo è passato dalla chiusura."""
    if eta < dt.timedelta(hours=6):
        return dt.timedelta(minutes=50)          # il monitor gira ogni ora: in pratica a ogni giro
    if eta < dt.timedelta(days=3):
        return dt.timedelta(hours=3)
    if eta < dt.timedelta(days=14):
        return dt.timedelta(hours=12)
    return dt.timedelta(hours=24)


def aggiorna_scheda(registro: dict, a: dict, chiave_fn=None) -> dict:
    """Crea o aggiorna la scheda di un'asta seguita con i dati di questo giro (titolo, pagine, data…).
    Se la data cambia (asta rinviata) i controlli ripartono da capo: l'esito vecchio era di un'altra gara."""
    rec = registro.setdefault(a["id"], {"controlli": 0, "esito": None, "avvisato": None, "chiusa": False})
    rec.update(titolo=(a.get("titolo") or rec.get("titolo") or a["id"])[:160], fonte=a.get("fonte") or rec.get("fonte"),
               url=a.get("url") or rec.get("url"), prezzo_base=a.get("prezzo_base"), stima=a.get("stima") or rec.get("stima"))
    pg = pagine_esito(a)
    if pg:
        rec["pagine"] = pg
    if chiave_fn:
        try:
            rec["chiave"] = chiave_fn(a)
        except Exception:  # noqa: BLE001
            pass
    sc = a.get("scadenza")
    if sc and sc != rec.get("scadenza"):
        prima = rec.get("scadenza")
        rec["scadenza"] = sc
        if prima:
            # rinvio: nuova data, si ricomincia (l'esito vecchio, se c'era, era di un'altra gara)
            rec.update(controlli=0, prossimo=None, esito=None, avvisato=None, chiusa=False)
            for k in ("nuovo", "bloccata", "avviso_bloccata", "errore"):
                rec.pop(k, None)
    return rec


def nuovo_tentativo(rec: dict, id_: str, aperte: list, chiave_fn) -> dict | None:
    """Lo stesso lotto di nuovo all'asta, con una data successiva: il tentativo seguito è andato deserto."""
    k, fine = rec.get("chiave"), (rec.get("scadenza") or "")[:10]
    if not k or not chiave_fn or not fine:
        return None
    cand = []
    for a in aperte:
        try:
            if a["id"] != id_ and chiave_fn(a) == k and (a.get("scadenza") or "")[:10] > fine:
                cand.append(a)
        except Exception:  # noqa: BLE001
            continue
    if not cand:
        return None
    a = min(cand, key=lambda x: x.get("scadenza") or "9999")
    g = next((p for p in a.get("portali") or [] if p.get("tipo") == "V" and not p.get("generico")), None)
    return {"id": a["id"], "titolo": (a.get("titolo") or "")[:160], "url": (g or {}).get("url") or a.get("url"),
            "scadenza": a.get("scadenza"), "prezzo_base": a.get("prezzo_base")}


def per_dashboard(rec: dict) -> dict:
    """Riassunto compatto per la dashboard (campo "esito" dell'asta)."""
    e = rec.get("esito") or {}
    out = {"s": e.get("stato") or "attesa", "n": rec.get("controlli", 0)}
    for k_out, k_in in (("p", "prezzo"), ("d", "data"), ("u", "pagina"), ("f", "sito"), ("il", "rilevato")):
        if e.get(k_in):
            out[k_out] = e[k_in]
    if e.get("provvisoria"):
        out["prov"] = True
    if rec.get("bloccata"):
        out["b"] = True
    if rec.get("nuovo"):
        out["nuovo"] = rec["nuovo"]
    if not rec.get("chiusa") and rec.get("prossimo"):
        out["pr"] = rec["prossimo"]
    return out


def applica_archivio(archivio: list, registro: dict):
    """Nell'archivio dei lotti chiusi: esito e prezzo di aggiudicazione quando il monitor li ha letti."""
    for x in archivio:
        rec = registro.get(x.get("id"))
        e = (rec or {}).get("esito") or {}
        if e.get("stato") == "aggiudicata":
            x["e"] = "aggiudicata"
            if e.get("prezzo"):
                x["pa"] = e["prezzo"]
        elif e.get("stato") == "deserta":
            x["e"] = "deserta"


# ---------------------------------------------------------------- messaggi

def _data_it(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        d = dt.datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return d.strftime("%d/%m/%Y") + (d.strftime(" alle %H:%M") if len(iso) > 10 and (d.hour or d.minute) else "")


def _pct(a: float, b: float) -> str:
    p = round((a / b - 1) * 100)
    return ("+" if p > 0 else "−" if p < 0 else "±") + f"{abs(p)}%"


def messaggio(id_: str, rec: dict, utente: dict | None, euro) -> tuple:
    """(testo HTML, tastiera) del messaggio sull'esito."""
    import utente as _ut
    utente = utente or {}
    e = rec.get("esito") or {}
    st = e.get("stato")
    titolo = html.escape((rec.get("titolo") or id_)[:150])
    pb, stima = rec.get("prezzo_base"), rec.get("stima")
    link, nome_link, rapidi, domanda = e.get("pagina") or rec.get("url"), "Apri l'esito", None, None
    if st == "aggiudicata":
        p = e.get("prezzo")
        righe = ["🔨 <b>Asta aggiudicata</b>" + (" (in via provvisoria)" if e.get("provvisoria") else ""), f"<b>{titolo}</b>"]
        if p:
            confr = []
            if pb:
                confr.append(f"{_pct(p, pb)} sul prezzo base {euro(pb)}")
            if stima and stima > 0:
                confr.append(f"{_pct(p, stima)} sulla stima {euro(stima)}")
            righe.append(f"💰 Aggiudicata a <b>{euro(p)}</b>" + (f"\n   {' · '.join(confr)}" if confr else ""))
        else:
            righe.append("💰 Il portale non indica ancora il prezzo: ti riscrivo se compare."
                         + (f" (Prezzo base era {euro(pb)})" if pb else ""))
        quando = _data_it(e.get("data") or rec.get("scadenza"))
        if quando:
            righe.append(f"📅 {'Aggiudicata il' if e.get('data') else 'Gara chiusa il'} {quando}")
        mx = _ut.massimo(utente, id_)
        if mx and p:
            righe.append(f"💶 Il tuo massimo era {euro(mx)}: " + (f"aggiudicata {euro(p - mx)} sopra" if p > mx
                         else "aggiudicata entro il tuo massimo" if p < mx else "aggiudicata esattamente al tuo massimo"))
        if _ut.stato(utente, id_) == "offerta":
            domanda = "\nAvevi fatto un'offerta: com'è andata?"
            rapidi = [("vinta", "🏆 Vinta"), ("scartata", "❌ Persa")]
    elif st == "deserta":
        n = rec.get("nuovo")
        righe = ["🚫 <b>Asta deserta</b>: non è stata aggiudicata", f"<b>{titolo}</b>"]
        fine = _data_it(rec.get("scadenza"))
        righe.append(" · ".join(x for x in (f"Prezzo base {euro(pb)}" if pb else "", f"chiusa il {fine}" if fine else "") if x))
        if n:
            riga = f"🔁 <b>Torna all'asta</b>: nuovo tentativo il {_data_it(n.get('scadenza')) or 'data da definire'}"
            if n.get("prezzo_base"):
                riga += f", prezzo base <b>{euro(n['prezzo_base'])}</b>" + (f" ({_pct(n['prezzo_base'], pb)})" if pb else "")
            righe.append(riga)
            link, nome_link = n.get("url"), "Apri il nuovo tentativo"
    elif st == "sospesa":
        righe = ["⏸ <b>Asta sospesa, revocata o rinviata</b> secondo il portale del gestore", f"<b>{titolo}</b>",
                 "Se torna all'asta con una nuova data te lo segnalo."]
    else:  # non_trovato
        righe = [f"❔ <b>Esito non pubblicato</b> dopo {e.get('giorni') or GIORNI} giorni", f"<b>{titolo}</b>",
                 "Il portale del gestore non ha pubblicato l'esito. Puoi chiederlo al delegato o al curatore "
                 "indicato nella scheda."]
        link, nome_link = rec.get("url") or link, "Apri la scheda"
    if e.get("sito") and st in ("aggiudicata", "deserta", "sospesa") and not rec.get("nuovo"):
        righe.append(f"🔎 Letto su {html.escape(e['sito'])}" + (f" il {_data_it(e['rilevato'])}" if e.get("rilevato") else ""))
    elif st == "deserta" and rec.get("nuovo"):
        righe.append("🔎 Riconosciuta dal nuovo tentativo pubblicato sul PVP")
    if st != "aggiudicata":
        righe += [r for r in _righe_utente(utente, id_, euro) if not r.startswith("📋")]
    if domanda:
        righe.append(domanda)
    kb_id = (rec.get("nuovo") or {}).get("id") if st == "deserta" and rec.get("nuovo") else id_
    kb = _ut.tastiera_lotto(kb_id, _ut.stella(utente, kb_id), _ut.stato(utente, kb_id), link, nome_link, rapidi=rapidi)
    return "\n".join(r for r in righe if r), kb


def messaggio_bloccata(id_: str, rec: dict, utente: dict | None) -> tuple:
    import utente as _ut
    utente = utente or {}
    siti = ", ".join(sorted({dominio(u) for u in rec.get("pagine") or []})) or "il gestore"
    testo = "\n".join([
        "ℹ️ <b>Esito: non posso leggerlo da solo</b>", f"<b>{html.escape((rec.get('titolo') or id_)[:150])}</b>",
        f"Il sito del gestore ({html.escape(siti)}) non consente la lettura automatica delle pagine.",
        "Ti avviso comunque se il lotto torna all'asta (vuol dire che è andato deserto); "
        "l'aggiudicazione e il prezzo vanno guardati sulla scheda."])
    link = (rec.get("pagine") or [rec.get("url")])[0]
    return testo, _ut.tastiera_lotto(id_, _ut.stella(utente, id_), _ut.stato(utente, id_), link, "Apri la scheda del gestore")


def _righe_utente(utente, id_, euro):
    import extra
    return extra._righe_utente(utente, id_, euro)


def firma(rec: dict) -> str | None:
    e = rec.get("esito") or {}
    if e.get("stato") not in DEFINITIVI:
        return None
    return f"{e['stato']}:{int(e['prezzo']) if e.get('prezzo') else ''}:{(rec.get('nuovo') or {}).get('id', '')}"


# ---------------------------------------------------------------- il giro

def _manda(notifiche, chiave: str, invia, testo: str, kb: str, conta: dict) -> bool:
    """True se il messaggio è partito adesso o era già partito (Registro): in entrambi i casi è "avvisato"."""
    if notifiche is not None:
        if notifiche.gia(chiave):
            return True
        ok = notifiche.invia(chiave, invia, testo, kb)
    else:
        try:
            ok = invia(testo, reply_markup=kb)
        except TypeError:
            ok = invia(testo)
    if ok:
        conta["avvisi"] += 1
    return bool(ok)


def aggiorna(registro: dict, aste: list, aperte: list, traccia: set | None, utente: dict | None, adesso: dt.datetime,
             invia, euro, notifiche=None, chiave_fn=None, giorni: int = GIORNI, massimo: int = 40,
             budget_s: float = 150, get=None, attesa: float = 0.5, log=print) -> dict:
    """Un giro sugli esiti.
    registro  stato["esiti"] (modificato qui)
    aste      aste in dashboard con i dati di questo giro (aperte + chiuse di recente)
    aperte    solo le aperte (per riconoscere un nuovo tentativo dello stesso lotto)
    traccia   ID seguiti (stella, Da valutare, Sopralluogo, Offerta fatta, Vinta); None = utente.enc illeggibile
    invia     funzione Telegram (None = avvisi in pausa: gli esiti trovati partono quando si riprende)
    notifiche extra.Registro delle notifiche già partite (niente doppioni anche se lo stato tornasse indietro)
    Torna i conteggi del giro."""
    conta = {"schede": 0, "controlli": 0, "trovati": 0, "avvisi": 0, "errori": 0}
    per_id = {a["id"]: a for a in aste}
    # 1. schede: nuove per le aste che segui, aggiornate per quelle già note
    for id_, a in per_id.items():
        if (traccia is not None and id_ in traccia) or id_ in registro:
            aggiorna_scheda(registro, a, chiave_fn)
    if traccia is not None:
        for id_ in list(registro):
            fine = fine_gara(registro[id_].get("scadenza"))
            if id_ not in traccia and (not fine or fine > adesso):
                del registro[id_]                  # smessa di seguire prima della chiusura
    # 2. controlli dovuti: prima le chiuse più di recente (è lì che l'esito arriva)
    da_fare = []
    for id_, rec in registro.items():
        fine = fine_gara(rec.get("scadenza"))
        if not fine or fine + RITARDO > adesso:
            continue
        st_ora = (rec.get("esito") or {}).get("stato")
        # lo stesso lotto è tornato all'asta: questo tentativo non è stato venduto (anche se la pagina
        # del gestore aveva già detto "deserta": così arriva anche la data e il prezzo del nuovo tentativo)
        if not rec.get("nuovo") and st_ora not in ("aggiudicata", "sospesa") and adesso - fine <= dt.timedelta(days=giorni):
            n = nuovo_tentativo(rec, id_, aperte, chiave_fn)
            if n:
                rec["nuovo"] = n
                if st_ora != "deserta":
                    rec["esito"] = {"stato": "deserta", "prezzo": None, "data": None, "pagina": n.get("url"),
                                    "sito": "PVP (nuovo tentativo)", "rilevato": _iso(adesso)}
                    conta["trovati"] += 1
                rec["chiusa"] = True
                rec.pop("prossimo", None)
                continue
        if rec.get("chiusa"):
            continue
        if adesso - fine > dt.timedelta(days=giorni):
            if (rec.get("esito") or {}).get("stato") not in ("aggiudicata", "deserta", "sospesa"):
                rec["esito"] = {**(rec.get("esito") or {}), "stato": "non_trovato", "giorni": giorni, "rilevato": _iso(adesso)}
                if rec.get("bloccata"):
                    rec["avvisato"] = firma(rec)   # te l'avevo già detto: niente messaggio "non pubblicato"
            rec["chiusa"] = True
            continue
        if not rec.get("prossimo") or rec["prossimo"] <= _iso(adesso):
            da_fare.append((fine, id_, rec))
    da_fare.sort(key=lambda x: x[0], reverse=True)
    inizio, falliti = time.monotonic(), set()
    for fine, id_, rec in da_fare[:massimo]:
        if time.monotonic() - inizio > budget_s:
            log(f"  Esiti: tempo esaurito, {len(da_fare) - conta['controlli']} controlli rimandati al prossimo giro")
            break
        pagine = rec.get("pagine") or []
        rec["controlli"] = rec.get("controlli", 0) + 1
        rec["ultimo"] = _iso(adesso)
        conta["controlli"] += 1
        e, pagina, errori = controlla_pagine(pagine, get, falliti, attesa) if pagine else (None, None, ["nessuna pagina"])
        if errori:
            conta["errori"] += 1
            rec["errore"] = "; ".join(errori)[:200]
        else:
            rec.pop("errore", None)
        # nessuna pagina leggibile per scelta dei siti (robots.txt): lo si dice una volta sola
        rec["bloccata"] = bool(pagine) and not e and len(errori) == len(pagine) and all("robots" in x for x in errori)
        prima = rec.get("esito") or {}
        if e and _peso(e) > _peso(prima):
            rec["esito"] = {**e, "pagina": pagina, "sito": dominio(pagina), "rilevato": _iso(adesso)}
            if e["stato"] in DEFINITIVI:
                conta["trovati"] += 1
        st = (rec.get("esito") or {}).get("stato")
        eta = adesso - fine
        if (st == "aggiudicata" and (rec["esito"].get("prezzo") or eta > dt.timedelta(days=GIORNI_PREZZO))) \
                or st in ("deserta", "sospesa"):
            rec["chiusa"] = True
            rec.pop("prossimo", None)
        else:
            rec["prossimo"] = _iso(adesso + passo(eta))
    # 3. messaggi sugli esiti nuovi (e, una volta, "questo gestore non si può leggere")
    for id_, rec in registro.items():
        if rec.get("bloccata") and not rec.get("avviso_bloccata") and invia is not None and not rec.get("chiusa"):
            testo, kb = messaggio_bloccata(id_, rec, utente)
            if _manda(notifiche, "esito-bloccata:" + id_, invia, testo, kb, conta):
                rec["avviso_bloccata"] = True
        f = firma(rec)
        if not f or rec.get("avvisato") == f or invia is None:
            continue
        testo, kb = messaggio(id_, rec, utente, euro)
        if _manda(notifiche, "esito:" + id_ + ":" + hashlib.sha1(f.encode()).hexdigest()[:12], invia, testo, kb, conta):
            rec["avvisato"] = f
    # 4. pulizia: schede finite da molto tempo
    limite = adesso - dt.timedelta(days=giorni + 30)
    for id_ in [k for k, r in registro.items() if r.get("chiusa") and (fine_gara(r.get("scadenza")) or adesso) < limite]:
        del registro[id_]
    conta["schede"] = len(registro)
    return conta


# ---------------------------------------------------------------- testo per il bot (/esiti)

def riga_elenco(id_: str, rec: dict, euro, adesso: dt.datetime | None = None) -> str:
    e = rec.get("esito") or {}
    st = e.get("stato")
    t = html.escape((rec.get("titolo") or id_)[:70])
    link = e.get("pagina") or rec.get("url")
    nome = f"<a href=\"{html.escape(link)}\">{t}</a>" if link else t
    fine = _data_it(rec.get("scadenza"))
    if st == "aggiudicata":
        s = "🔨 aggiudicata" + (f" a <b>{euro(e['prezzo'])}</b>" if e.get("prezzo") else ", prezzo non ancora indicato")
    elif st == "deserta":
        n = rec.get("nuovo")
        s = "🚫 deserta" + (f" · nuovo tentativo il {_data_it(n.get('scadenza'))}" if n and n.get("scadenza") else "")
    elif st == "sospesa":
        s = "⏸ sospesa o revocata"
    elif st == "non_trovato":
        s = "❔ esito non pubblicato"
    elif fine_gara(rec.get("scadenza")) and fine_gara(rec["scadenza"]) > (adesso or _adesso()):
        s = "⏳ chiude il " + fine
        fine = ""
    else:
        s = f"⏳ in attesa dell'esito ({rec.get('controlli', 0)} controlli" + \
            (f", prossimo {_data_it(rec['prossimo'])}" if rec.get("prossimo") else "") + ")"
        if rec.get("errore"):
            s += "\n   ⚠️ " + html.escape(rec["errore"][:120])
    return f"{nome}\n   {s}" + (f" · chiusa il {fine}" if fine and st != "deserta" else "")
