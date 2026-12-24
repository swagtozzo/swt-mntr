"""
Monitor Aste — fonti aggiuntive (dalla 3.1):

  AsteBusiness   lotto per lotto: l'elenco del sito dà le ASTE (una riga anche per 14 lotti) e il campo
                 "experimentReducedPrice" è la PERCENTUALE di ribasso, non il prezzo. Il prezzo vero è nella
                 pagina dell'asta, che elenca i singoli lotti.
  Affide         aste dei pegni (gioielli, oro, orologi): non passano dal PVP. Ogni lotto dichiara i grammi
                 di oro fino ("#of16,1g"), quindi il valore del metallo si calcola con precisione.
  ProntoPegno    aste dei pegni a Napoli, Milano, Torino, Firenze…: legge l'elenco ufficiale dei lotti (PDF)
                 pubblicato nel calendario. L'elenco dichiara che al prezzo non si aggiungono spese.
  Email          avvisi che TI mandano i portali che non consentono la lettura automatica (Gobid,
                 Astagiudiziaria, Spazio Aste, Troostwijk, Surplex…): li leggi tu come utente registrato,
                 il monitor li prende da una casella dedicata e li tratta come tutti gli altri lotti.

Si rispetta il robots.txt di ogni sito e un ritmo tranquillo (una richiesta alla volta).
"""
from __future__ import annotations

import datetime as dt
import email
import email.policy
import hashlib
import html
import imaplib
import json
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

UA = "MonitorAste/1.0 (uso personale; indice con link alla fonte)"


def _spazi(t) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("\xa0", " ")).strip()


def numero(s: str) -> float | None:
    """"10.000,00" / "1 340,00" / "11500" -> float positivo."""
    s = re.sub(r"[\s\xa0€]", "", s or "")
    if not re.fullmatch(r"\d[\d.,]*", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v > 0 else None


def _data(g: str, ora: str | None = None) -> str | None:
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", (g or "").strip())
    if not m:
        return None
    try:
        d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return None
    o = re.match(r"(\d{1,2})[:.](\d{2})", ora or "")
    return d + (f"T{int(o.group(1)):02d}:{o.group(2)}" if o and int(o.group(1)) < 24 else "")


# ---------------------------------------------------------------- AsteBusiness

RX_CODICE = re.compile(r"^\d+-\d{6,}$")      # "3452-4677002": aste importate dal PVP senza titolo


def astebusiness_lotti(pagina: str, asta: dict, vuoto, regione) -> list:
    """I lotti dentro la pagina di un'asta. `asta` = riga dell'elenco del sito (nome, descrizione, date, zona)."""
    D = BeautifulSoup(pagina, "html.parser")
    ribasso = numero(str(asta.get("experimentReducedPrice") or ""))
    n_esp = int(asta["experimentNumber"]) if str(asta.get("experimentNumber") or "").isdigit() else 0
    fine_asta = (asta.get("experimentDateStopFull") or "").replace(" ", "T")[:16] or None
    out, visti = [], set()
    intera = _spazi(D.get_text(" "))
    # "Cauzione: 2.000,00 €" vale per ogni lotto; con "+ Depositi Specifici" no
    cz = re.search(r"Cauzione\s*:\s*([\d.,]+)\s*€(?!\s*\+)", intera)
    # "Tutti i lotti prevedono la possibilità di formulare offerte minime a partire dal 75% del prezzo base"
    mn = re.search(r"offert[ae] minim[ae][^.%]{0,40}?(\d{2})\s*% del prezzo base", intera, re.I)

    def comune(c):
        return "" if re.match(r"pi[uù] localit", c or "", re.I) else (c or "")

    def base(id_, titolo, url):
        a = vuoto("AsteBusiness", id_, titolo[:300], url)
        a.update(citta=comune(asta.get("auctionMunicipality")), provincia=asta.get("auctionProvince") or "",
                 regione=regione(asta.get("auctionRegion") or "") or (asta.get("auctionRegion") or ""),
                 scadenza=fine_asta, tribunale=asta.get("salesTypeName") or "", categoria_portale=asta.get("category") or "",
                 ribasso_pct=int(ribasso) if ribasso and 0 < ribasso < 100 else None)
        if 0 < n_esp <= 30:               # il sito mette numeri interni (es. 161968) nelle aste importate dal PVP
            a["esperimento"] = n_esp
        if cz and numero(cz.group(1)):
            a["cauzione"] = numero(cz.group(1))
        return a

    for h3 in D.select("h3.auction-title-al"):
        link = h3.find("a", href=re.compile("scheda-lotto"))
        if not link:
            continue
        m = re.search(r"/(\d+)-[^/]*$", link["href"])
        if not m or m.group(1) in visti:
            continue
        visti.add(m.group(1))
        # la scheda del lotto: il contenitore più piccolo che ha anche il prezzo
        c = h3
        for _ in range(8):
            if c.parent is None or re.search(r"Prezzo (?:base|attuale)", c.get_text(" ")):
                break
            c = c.parent
        testo = _spazi(c.get_text(" "))
        primo = link.find("div")
        titolo = _spazi((primo or link).get_text(" "))
        completo = bool(re.match(r"lotto costituito da tutti i lotti", titolo, re.I))
        id_ = f"astebus-{asta['id']}" if completo else f"astebus-{asta['id']}-{m.group(1)}"
        if completo:
            titolo = f"Asta completa: {html.unescape(asta.get('auctionName') or titolo)}"
        a = base(id_, titolo, link["href"])
        desc = c.select_one(".auction-card-description")
        a["descrizione"] = _spazi(desc.get_text(" "))[:600] if desc else ""
        p = re.search(r"Prezzo (base|attuale)\s*:?\s*([\d.,]+)\s*€", testo)
        a["prezzo_base"] = numero(p.group(2)) if p else None
        if mn and a["prezzo_base"]:
            if p.group(1) == "base":
                a["offerta_minima"] = round(a["prezzo_base"] * int(mn.group(1)) / 100, 2)
            else:              # "prezzo attuale" potrebbe già comprendere un'offerta: si dice la regola, non la cifra
                a["descrizione"] = f"Ammesse offerte dal {mn.group(1)}% del prezzo base. " + a["descrizione"]
        t = re.search(r"Termine\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})\s*(\d{1,2}:\d{2})?", testo)
        if t:
            a["scadenza"] = _data(t.group(1), t.group(2)) or a["scadenza"]
        luogo = c.find("i", class_="magro-placeholder")
        if luogo and luogo.parent:
            parti = [x.strip() for x in _spazi(luogo.parent.get_text(" ")).split(",") if x.strip()]
            if len(parti) >= 3:
                a.update(citta=comune(parti[0]), provincia=parti[1], regione=regione(parti[2]) or parti[2])
        img = c.find(style=re.compile(r"background\s*:\s*url"))
        im = re.search(r"url\(['\"]?(https?://[^'\")]+)", img["style"]) if img else None
        # l'immagine sta nella colonna accanto: si risale di un paio di livelli
        su = c
        while im is None and su.parent is not None and len(su.parent.select("h3.auction-title-al")) == 1:
            su = su.parent
            x = su.find(style=re.compile(r"background\s*:\s*url"))
            im = re.search(r"url\(['\"]?(https?://[^'\")]+)", x["style"]) if x else None
        a["immagine"] = im.group(1).replace(" ", "%20") if im else None
        nl = re.search(r"\bLotto\s+(\d+)\b", _spazi(su.get_text(" ")))
        a["lotto"] = f"Asta {asta.get('auctionNumber')}" + (f" · lotto {nl.group(1)}" if nl and not completo else "")
        out.append(a)
    # asta con un solo lotto: resta l'ID di sempre (stelle, stati e note già messi restano al loro posto)
    singoli = [a for a in out if a["id"].count("-") == 2]
    if len(out) == 1 and singoli:
        out[0]["id"] = f"astebus-{asta['id']}"
        if len(out[0]["titolo"]) < 12:
            out[0]["titolo"] = html.unescape(asta.get("auctionName") or out[0]["titolo"])
    if not out:                            # pagina cambiata o non leggibile: almeno l'asta, SENZA prezzo inventato
        a = base(f"astebus-{asta['id']}", html.unescape(asta.get("auctionName") or ""), asta.get("url") or "")
        a["descrizione"] = html.unescape(asta.get("auctionDescription") or "")[:600]
        p = re.search(r"Prezzo (?:base|attuale)\s*:?\s*([\d.,]+)\s*€", intera)
        a["prezzo_base"] = numero(p.group(1)) if p and int(asta.get("auctionLotNumber") or 1) == 1 else None
        a["lotto"] = f"Asta {asta.get('auctionNumber')}"
        out = [a]
    return out


# ---------------------------------------------------------------- Affide (aste dei pegni)

AFFIDE = "https://affide.it"
RX_FINO = re.compile(r"#\s*of\s*(\d+(?:[.,]\d+)?)\s*g", re.I)


def oro_fino(testo: str) -> float | None:
    """Grammi di oro fino dichiarati da Affide: "(#of16,1g)" -> 16.1. Se sono più d'uno si sommano."""
    v = [float(x.replace(",", ".")) for x in RX_FINO.findall(testo or "")]
    return round(sum(v), 2) if v else None


def affide_lotto(pagina: str, id_lotto: str, vuoto) -> dict | None:
    """Un lotto dal JSON-LD (schema.org Product) della sua pagina."""
    prod = None
    for blocco in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', pagina, re.S):
        try:
            j = json.loads(blocco)
        except ValueError:
            continue
        for x in (j.get("@graph") or [j]) if isinstance(j, dict) else []:
            if isinstance(x, dict) and x.get("@type") == "Product" and x.get("description"):
                prod = x
    if not prod:
        return None
    off = prod.get("offers") or {}
    desc = _spazi(html.unescape(prod["description"]))
    pulita = _spazi(re.sub(r"\(?\s*#\s*of[^)]*\)?", " ", desc))
    grammi = re.search(r"Grammi\s*([\d.,]+)", desc)
    titolo = _spazi(re.sub(r"\s*-\s*Grammi.*$", "", pulita))
    titolo = _spazi(re.sub(r",?\s*(?:parti\s+)?(?:difetti|ammaccat\w*|graffiat\w*|imperfezioni|incis\w*)\b(?:\s*e\s*\w+)?", "", titolo)).strip(" ,-") or pulita
    a = vuoto("Affide", f"affide-{id_lotto}", titolo[:200], f"{AFFIDE}/c/lot-229/{id_lotto}/")
    fine = (off.get("validThrough") or "")[:16]
    fino = oro_fino(desc)
    a.update(descrizione=pulita[:600], categoria_portale=prod.get("category") or "", tribunale="Affide · asta dei pegni online",
             prezzo_base=numero(str((off.get("priceSpecification") or {}).get("price") or "")),
             scadenza=fine if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", fine) else None,
             lotto=prod.get("name"), immagine=(prod.get("image") or [None])[0] if isinstance(prod.get("image"), list) else prod.get("image"))
    sede = str(off.get("seller") or "") if not isinstance(off.get("seller"), dict) else str(off["seller"].get("name") or "")
    a["citta"] = sede.split(",")[0].strip()
    a["spedibile"] = True                  # Affide spedisce: la distanza da casa non conta
    if fino:
        a["oro_fino"] = fino
    if grammi:
        a["grammi"] = numero(grammi.group(1))
    return a


def affide_scarica(s, vuoto, memoria: dict, adesso: dt.datetime, max_lotti: int = 500, pausa: float = 0.35, log=print):
    """Aste online aperte e i loro lotti. memoria (nello stato) = {id_asta: {"titolo", "lotti": [id...]}} e
    memoria["_lotti"] = {id_lotto: lotto già letto}: ogni pagina di lotto si apre una volta sola."""
    r = s.get(f"{AFFIDE}/c/prossime-aste/aste-online/", timeout=40)
    r.raise_for_status()
    aste = list(dict.fromkeys(re.findall(r"/c/auction-228/(\d+)/", r.text)))
    noti = memoria.setdefault("_lotti", {})
    visti, letti, elenco = set(), 0, []
    for id_asta in aste[:12]:
        time.sleep(pausa)
        p = s.get(f"{AFFIDE}/c/auction-228/{id_asta}/", timeout=60)
        p.raise_for_status()
        elenco += [i for i in dict.fromkeys(re.findall(r"/c/lot-229/(\d+)/", p.text))]
    log(f"  Affide: {len(aste)} aste online, {len(elenco)} lotti, {sum(1 for i in elenco if i not in noti)} nuovi")
    errori = 0
    for i in elenco:
        visti.add(i)
        if i not in noti and letti < max_lotti and errori < 5:
            try:
                p = s.get(f"{AFFIDE}/c/lot-229/{i}/", timeout=40)
                if p.status_code in (403, 429, 503):
                    errori = 5
                    log(f"  Affide: il sito chiede di rallentare ({p.status_code}), continuo al prossimo giro")
                    continue
                p.raise_for_status()
                a = affide_lotto(p.text, i, vuoto)
                letti, errori = letti + 1, 0
                if a:
                    noti[i] = a
            except Exception as e:  # noqa: BLE001
                errori += 1
                log("   lotto Affide saltato", i, type(e).__name__)
            time.sleep(pausa)
        if i in noti:
            yield dict(noti[i])
    # i lotti chiusi da più di un giorno escono dalla memoria
    ieri = (adesso - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    for i in [i for i, a in noti.items() if i not in visti and (a.get("scadenza") or "") < ieri]:
        del noti[i]


def affide_offerte(s, ids: list, log=print) -> dict:
    """Offerta corrente dei lotti: {id_lotto: (prezzo attuale o None, chiuso)}."""
    out = {}
    for k in range(0, len(ids), 100):
        try:
            r = s.get(f"{AFFIDE}/rest/dor_auktion-lot-status", params={"lotList": ",".join(ids[k:k + 100])}, timeout=40)
            r.raise_for_status()
            for x in r.json():
                g = x.get("gebot") or {}
                out[str(x.get("uid"))] = (numero(str(g.get("value") or "")), bool(x.get("isClosed") or x.get("verkauft")))
        except Exception as e:  # noqa: BLE001
            log("  Affide: offerte correnti non lette", type(e).__name__)
        time.sleep(0.4)
    return out


def ultima_chiamata(aste: list, offerte: dict, prezzo_oro: float | None, adesso: dt.datetime, ore: float = 3.0,
                    soglia: float = 0.80, massimo: int = 10) -> list:
    """Lotti Affide che chiudono entro `ore` e costano ANCORA meno di soglia × valore dell'oro fino.
    Torna [(rapporto, prezzo attuale, valore metallo, lotto)] dal più conveniente."""
    if not prezzo_oro:
        return []
    entro = (adesso + dt.timedelta(hours=ore)).strftime("%Y-%m-%dT%H:%M")
    ora = adesso.strftime("%Y-%m-%dT%H:%M")
    out = []
    for a in aste:
        if a.get("fonte") != "Affide" or not a.get("oro_fino") or not ora < (a.get("scadenza") or "") <= entro:
            continue
        attuale, chiuso = offerte.get(a["id"].split("-", 1)[1], (None, False))
        prezzo = attuale or a.get("prezzo_base")
        valore = a["oro_fino"] * prezzo_oro
        if chiuso or not prezzo or valore <= 0:
            continue
        if prezzo / valore <= soglia:
            out.append((prezzo / valore, prezzo, valore, a))
    return sorted(out, key=lambda x: x[0])[:massimo]


# ---------------------------------------------------------------- ProntoPegno (aste dei pegni, elenchi in PDF)

PRONTOPEGNO = "https://www.prontopegno.it/aste/calendario-aste"
SEDI_PEGNO = {"Napoli": "Campania", "Milano": "Lombardia", "Torino": "Piemonte", "Firenze": "Toscana", "Roma": "Lazio", "Palermo": "Sicilia",
              "Parma": "Emilia-Romagna", "Rimini": "Emilia-Romagna", "Brescia": "Lombardia", "Asti": "Piemonte", "Alessandria": "Piemonte",
              "Pisa": "Toscana", "Livorno": "Toscana", "Civitavecchia": "Lazio", "Mestre": "Veneto", "Sanremo": "Liguria", "Bari": "Puglia"}
# "1 | 2726582 | 1 | 2.600,00 € | spilla oro diamanti pietre g 43": numero, polizza, progressivo, base
_RIGA = r"(\d{1,4})\s+(\d{7})\s+(\d{1,3})\s+(\d{1,3}(?:\.\d{3})*,\d\d)\s*[^\w\s]?"
RX_LOTTO_PEGNO = re.compile(r"(?<![\d.,])" + _RIGA + r"\s*(.*?)(?=\s" + _RIGA.replace("(\\d", "(?:\\d") + r"|Numero\s+Lotto|IL PRESENTE ELENCO|RILANCI FISSI|KrusoKapital|Con riserva di errori|Euro\s+\d+\s+per offerte|Sede asta|La vendita all|$)", re.S)
RX_NON_ORO_PIENO = re.compile(r"bass[oi]\b|baso\b|metall|argent|acciai|orolog|cronogr|fuori peso|corall|legno|cuoio|pelle|parte\b|parti in|titolo|smalt|caucci|"
                              r"pietr|perl|diamant|brillant|smerald|rubin|zaffir|turches|camme|composiz", re.I)


def pegno_elenco(testo: str, url: str, vuoto) -> tuple:
    """Dal testo del PDF: (data e ora della vendita, città, [lotti])."""
    t = _spazi(testo)
    m = re.search(r"ASTA DEL (\d{1,2}/\d{1,2}/\d{4})(?:\s*DALLE ORE\s*(\d{1,2}[:.]\d{2}))?", t, re.I)
    quando = _data(m.group(1), m.group(2)) if m else None
    s = re.search(r"Sede asta\s*:?\s*(.{5,160}?)(?:ELENCO|Numero|$)", t, re.I)
    zona = s.group(1) if s else url.rsplit("/", 1)[-1]
    citta = next((c for c in SEDI_PEGNO if re.search(rf"(?<![a-z]){c}(?![a-z])", zona.replace("_", " "), re.I)), "")
    lotti = {}
    if quando:
        for n, polizza, prog, prezzo, desc in RX_LOTTO_PEGNO.findall(t):
            desc = _spazi(desc).strip(" -")
            a = vuoto("ProntoPegno", f"pegno-{polizza}-{prog}-{quando[:10].replace('-', '')}", (desc[:1].upper() + desc[1:])[:200] or f"Lotto {n}", url)
            a.update(descrizione=f"Lotto {n} dell'elenco. Offerte in sala oppure online con l'app KrusoK Aste. {desc}"[:600], prezzo_base=numero(prezzo), scadenza=quando,
                     # l'app chiude le offerte online alle 12:30 dello stesso giorno (così in tutte le aste di settembre e dicembre 2026)
                     termine=quando[:10] + "T12:30" if quando[11:] > "12:30" else None,
                     citta=citta, provincia=citta, regione=SEDI_PEGNO.get(citta, ""), tribunale=f"ProntoPegno {citta} · asta dei pegni".replace("  ", " "),
                     procedura=f"polizza {polizza}/{prog}", lotto=f"Lotto {n}", categoria_portale="Preziosi")
            lotti[a["id"]] = a
    return quando, citta, list(lotti.values())


def oro_pieno(a: dict) -> bool:
    """True se dal testo il lotto è tutto oro (niente orologi, argento, oro basso, metallo) e senza pietre, che pesano
    ma non sono oro: solo lì il conto a peso ha senso."""
    t = a.get("titolo") or ""
    return bool(re.search(r"\boro\b", t, re.I)) and not RX_NON_ORO_PIENO.search(t)


def _testo_pdf(dati: bytes) -> str:
    import io
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(dati)).pages)


def prontopegno_scarica(s, vuoto, memoria: dict, esistenti: dict, adesso: dt.datetime, pausa: float = 0.5, log=print):
    """Lotti degli elenchi in calendario non ancora passati. Ogni PDF si scarica una volta: memoria = {url: {"fine", "ids"}},
    i lotti già letti si riprendono da `esistenti`. Il calendario resta collegato al PDF dell'asta precedente finché
    non esce quello nuovo: conta la data scritta nell'elenco, non quella della pagina."""
    r = s.get(PRONTOPEGNO, timeout=40)
    r.raise_for_status()
    url = [u for u in dict.fromkeys(html.unescape(x) for x in re.findall(r"https://[^\"'\s<>]+?\.pdf", r.text)) if "asta" in u.rsplit("/", 1)[-1].lower()]
    ora, letti, rotti = adesso.strftime("%Y-%m-%dT%H:%M"), 0, []
    for u in url[:15]:
        rec = memoria.get(u)
        if rec is None:
            time.sleep(pausa)
            try:
                p = s.get(u, timeout=60)
                p.raise_for_status()
                quando, citta, lotti = pegno_elenco(_testo_pdf(p.content), u, vuoto)
                if not quando or not lotti:
                    raise ValueError("elenco non riconosciuto")
            except Exception as e:  # noqa: BLE001
                rotti.append(f"{u.rsplit('/', 1)[-1]}: {type(e).__name__}")
                continue
            rec = memoria[u] = {"fine": quando, "citta": citta, "ids": [a["id"] for a in lotti] if quando > ora else []}
            letti += 1
            if quando > ora:
                log(f"  ProntoPegno: nuovo elenco {citta} {quando}: {len(lotti)} lotti")
                yield from lotti
        elif rec["fine"] > ora:
            yield from (dict(esistenti[i]) for i in rec["ids"] if i in esistenti)
    for u in [u for u in memoria if u not in url]:
        del memoria[u]
    aperti = sum(1 for x in memoria.values() if x["fine"] > ora)
    log(f"  ProntoPegno: {len(url)} elenchi in calendario, {letti} letti adesso, {aperti} aste ancora da fare")
    if rotti:
        raise RuntimeError("elenchi non letti: " + ", ".join(rotti[:4]))


# ---------------------------------------------------------------- email di avviso dei portali

# dominio del mittente -> nome del portale. Le email di altri mittenti si ignorano.
PORTALI_EMAIL = {
    "gobid.it": "Gobid", "gobidgroup.com": "Gobid", "gobidreal.it": "Gobid Real", "gobid.com": "Gobid",
    "astagiudiziaria.com": "Astagiudiziaria", "spazioaste.it": "Spazio Aste", "astalegale.net": "Astalegale",
    "portaleaste.com": "Portale Aste", "astegiudiziarie.it": "Aste Giudiziarie", "fallcoaste.it": "Fallco Aste",
    "troostwijkauctions.com": "Troostwijk", "tbauctions.com": "Troostwijk", "surplex.com": "Surplex",
    "ivgitalia.it": "IVG", "adm.gov.it": "Agenzia Dogane", "affide.it": "Affide", "prontopegno.it": "ProntoPegno",
    "catawiki.com": "Catawiki", "netbid.com": "Netbid", "ritchiebros.com": "Ritchie Bros", "quimmo.it": "Quimmo",
    "industrialdiscount.it": "Industrial Discount", "realestatediscount.it": "Real Estate Discount",
}
RX_INUTILI = re.compile(r"disiscriv|cancell|unsubscribe|privacy|preferenz|newsletter|facebook|instagram|linkedin|youtube|twitter|whatsapp|"
                        r"apri nel browser|visualizza (?:nel|questa)|view in browser|assistenza|contatt|termini|condizioni|accedi|login|"
                        r"password|app store|google play|cookie|mailto:|tel:", re.I)
RX_GENERICI = re.compile(r"^(?:clicca qui|qui|vedi|vai|scopri|apri|dettagl\w*|leggi|offri|fai un'offerta|mostra|view|more|partecipa|scheda|"
                         r"maggiori informazioni|scopri di pi[uù]|vedi (?:lotto|asta|annuncio|dettagli)|vai all.asta)\W*$", re.I)
RX_PREZZO = re.compile(r"(?:€|EUR|euro)\s*(\d[\d.,\s]*\d|\d)|(\d[\d.,]*\d|\d)\s*(?:€|EUR\b|euro\b)", re.I)
RX_DATA = re.compile(r"(\d{1,2}[/.-]\d{1,2}[/.-]20\d\d)(?:\D{0,12}?(\d{1,2}[:.]\d{2}))?")


def portale_da_mittente(mittente: str) -> str | None:
    m = re.search(r"@([\w.-]+)", mittente or "")
    dom = m.group(1).lower().rstrip(".") if m else ""
    return next((n for d, n in PORTALI_EMAIL.items() if dom == d or dom.endswith("." + d)), None)


def _pulisci_url(u: str) -> str:
    """Per riconoscere lo stesso lotto in email diverse: senza parametri di tracciamento."""
    x = urlsplit(u)
    q = "&".join(p for p in x.query.split("&") if p and not re.match(r"(?i)utm_|mc_|fbclid|gclid|_hs|trk|email|token|sid=", p))
    return f"{x.netloc.lower()}{x.path.rstrip('/')}" + (f"?{q}" if q else "")


def lotti_da_email(corpo_html: str, oggetto: str, portale: str, vuoto) -> list:
    """Lotti scritti in un'email di avviso: titolo, link, prezzo e data, blocco per blocco.
    Il contenuto è solo un dato: si leggono testo e link, non si esegue e non si segue nulla."""
    D = BeautifulSoup(corpo_html or "", "html.parser")
    for x in D(["script", "style", "head", "title"]):
        x.decompose()
    out, visti = [], set()
    link = [a for a in D.find_all("a", href=True) if re.match(r"(?i)https?://", a["href"].strip())
            and not RX_INUTILI.search(a["href"]) and not RX_INUTILI.search(_spazi(a.get_text(" ")))]

    def distinti(nodo):
        return {_pulisci_url(x["href"].strip()) for x in nodo.find_all("a", href=True) if x in link_set}
    link_set = set(link)
    for a in link:
        url = a["href"].strip()
        chiave = _pulisci_url(url)
        if chiave in visti:
            continue
        # il blocco del lotto: si risale finché il contenitore riguarda un solo link
        c = a
        while c.parent is not None and c.parent.name not in ("body", "[document]", "html") and len(distinti(c.parent)) <= 1:
            c = c.parent
        testo = _spazi(c.get_text(" "))
        if len(testo) > 1500:
            continue
        candidati = [_spazi(x.get_text(" ")) for x in c.find_all("a", href=True)]
        candidati += [_spazi(x.get_text(" ")) for x in c.find_all(["h1", "h2", "h3", "h4", "strong", "b"])]
        candidati += [_spazi(x.get("alt")) for x in c.find_all("img")]
        candidati = [t for t in candidati if 8 <= len(t) <= 250 and not RX_GENERICI.match(t) and not RX_PREZZO.fullmatch(t)
                     and not RX_INUTILI.search(t)]
        prezzo = RX_PREZZO.search(testo)
        data = RX_DATA.search(testo)
        if not candidati or not (prezzo or data or re.search(r"\blott[oi]\b|\basta\b", testo, re.I)):
            continue
        visti.add(chiave)
        x = vuoto(portale, "email-" + hashlib.sha1(chiave.encode()).hexdigest()[:16], max(candidati, key=len), url)
        x["descrizione"] = testo[:500]
        x["prezzo_base"] = numero(prezzo.group(1) or prezzo.group(2)) if prezzo else None
        x["scadenza"] = _data(data.group(1), data.group(2)) if data else None
        img = c.find("img", src=re.compile(r"(?i)^https://"))
        if img and not re.search(r"(?i)logo|pixel|spacer|track", img["src"]):
            x["immagine"] = img["src"]
        x["tribunale"] = f"Avviso email di {portale}"
        x["email"] = True
        out.append(x)
    if not out and link:                    # formato non riconosciuto: l'email non si perde, arriva con il suo oggetto
        u = link[0]["href"].strip()
        x = vuoto(portale, "email-" + hashlib.sha1((oggetto + _pulisci_url(u)).encode()).hexdigest()[:16], _spazi(oggetto)[:200] or portale, u)
        x.update(descrizione=_spazi(D.get_text(" "))[:500], tribunale=f"Avviso email di {portale}", email=True)
        out.append(x)
    return out[:60]


def posta_scarica(utente: str, password: str, server: str, memoria: dict, vuoto, giorni: int = 14, massimo: int = 60, log=print, imap=None):
    """Legge le email nuove dalla casella dedicata (sola lettura: non segna, non sposta, non cancella)."""
    box = (imap or imaplib.IMAP4_SSL)(server or "imap.gmail.com")
    try:
        box.login(utente, password)
        box.select("INBOX", readonly=True)
        val = (box.response("UIDVALIDITY")[1] or [b""])[0]
        val = val.decode() if isinstance(val, bytes) else str(val)
        if memoria.get("validita") != val:
            memoria.update(validita=val, uid=0)
        dal = (dt.date.today() - dt.timedelta(days=giorni)).strftime("%d-%b-%Y")
        _, d = box.uid("search", None, f"(SINCE {dal})")
        uid = sorted(int(x) for x in (d[0] or b"").split() if int(x) > int(memoria.get("uid") or 0))
        lette = ignorate = 0
        for u in uid[:massimo]:
            _, dati = box.uid("fetch", str(u), "(BODY.PEEK[])")
            grezzo = next((x[1] for x in dati or [] if isinstance(x, tuple)), None)
            memoria["uid"] = u
            if not grezzo:
                continue
            m = email.message_from_bytes(grezzo, policy=email.policy.default)
            portale = portale_da_mittente(str(m.get("From") or ""))
            if not portale:                 # inoltri automatici: il mittente vero è nelle altre intestazioni
                portale = next((p for h in ("X-Forwarded-For", "Reply-To", "Return-Path", "Sender") for p in [portale_da_mittente(str(m.get(h) or ""))] if p), None)
            if not portale:
                ignorate += 1
                continue
            parte = m.get_body(preferencelist=("html", "plain"))
            corpo = parte.get_content() if parte else ""
            if parte is not None and parte.get_content_type() == "text/plain":
                corpo = "<p>" + re.sub(r"(https?://\S+)", r'<a href="\1">\1</a>', html.escape(corpo)).replace("\n\n", "</p><p>") + "</p>"
            lette += 1
            yield from lotti_da_email(corpo, str(m.get("Subject") or ""), portale, vuoto)
        log(f"  Email: {lette} avvisi letti, {ignorate} email di altri mittenti ignorate")
    finally:
        try:
            box.logout()
        except Exception:  # noqa: BLE001
            pass
