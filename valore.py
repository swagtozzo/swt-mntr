"""
Monitor Aste — quanto vale, quanto costa, dove fermarsi (dalla 3.3).

Per auto, moto e furgoni:
  valore    prezzo a cui si trova lo stesso mezzo usato negli annunci dei privati: prezzo da nuovo del modello
            × svalutazione per età × chilometri. È INDICATIVO (±20%): non conosce allestimento, danni e optional.
  costo     offerta minima + IVA 22% + diritti d'asta + pratiche. Prudente: se l'annuncio dice "esente IVA" non la conta.
  tetto     l'offerta più alta che ti lascia almeno il 25% sotto il valore, spese comprese.

Prima di tutto controlla la TARGA: in Italia le lettere iniziali dicono l'anno. Una Panda "del 2024" con targa EW è
del 2014: senza questo controllo sembrerebbe l'affare dell'anno.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

# --------------------------------------------------------------- targa -> anno (autoveicoli)
# ultima coppia di lettere assegnata in ogni anno; ricavata da 300 veicoli veri del PVP (dicembre 2026) e dalle serie note
_FINE_ANNO = [("AL", 1996), ("AS", 1997), ("AZ", 1998), ("BH", 1999), ("BP", 2000), ("BV", 2001), ("CD", 2002), ("CK", 2003), ("CR", 2004),
              ("CX", 2005), ("DE", 2006), ("DL", 2007), ("DT", 2008), ("DZ", 2009), ("EE", 2010), ("EK", 2011), ("EP", 2012), ("ES", 2013),
              ("EX", 2014), ("FB", 2015), ("FF", 2016), ("FM", 2017), ("FT", 2018), ("FY", 2019), ("GC", 2020), ("GG", 2021), ("GL", 2022),
              ("GR", 2023), ("GX", 2024), ("HB", 2025), ("HK", 2026)]
# AB123CD oppure oscurata (GJ*****, GH..., FW---LH). Le moto hanno un'altra serie (AB12345): non c'entrano
RX_TARGA = re.compile(r"\b([A-HJ-NPR-TV-Z]{2})\s?-?(?:\d{3}\s?-?[A-HJ-NPR-TV-Z]{2}\b|\d{0,3}[*X.…_-]{2,})")


def anno_targa(testo: str) -> int | None:
    """Anno di prima targatura italiana. Solo se la targa è introdotta come tale (targa, tg, targata…) ed è una sola."""
    trovate = set()
    for m in re.finditer(r"(?:targ(?:a|at[oa])|\btg)\b[\s.:/]*(?:n[.°]?\s*)?", testo or "", re.I):
        t = RX_TARGA.match((testo[m.end():m.end() + 14]).upper())
        if t:
            trovate.add(t.group(1))
    if len(trovate) != 1:
        return None
    k = trovate.pop()
    if not "AA" <= k <= "HK":
        return None
    return next((a for fine, a in _FINE_ANNO if k <= fine), None)


RX_RITO = re.compile(r"[^.;]*radiazione per (?:esportazione|demolizione)[^.;]*[.;]?", re.I)


def pulisci(testo: str) -> str:
    """Testo dell'annuncio pronto da leggere: senza accenti, parole incollate divise ("Marca AudiModello Q2Anno 2020Km 205.172"),
    senza la frase di rito sulla radiazione "per demolizione", che compare anche su auto sane."""
    t = "".join(c for c in unicodedata.normalize("NFKD", testo or "") if not unicodedata.combining(c))
    t = re.sub(r"\s+", " ", t).replace("’", "'").replace("`", "'")
    t = re.sub(r"(?<=[a-z]{2})(?=[A-Z][a-z])|(?<=\w)(?=Anno \d{4})|(?<=\d)(?=(?:Km|Cilindrata|Carburante|Cambio|Targa|Kw|CV)\b)", " ", t)
    t = re.sub(r"(?i)(?<=km)(?=(?:sono|spese|con|il|la|provvist|vari)\b)|(?<=iva)(?=iva\b)|(?<=[a-z])(?=\d+ ?% (?:piu|oltre))", " ", t)
    return RX_RITO.sub(" ", t)


_MESI = r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
RX_ANNO = (re.compile(r"\b(?:immatricola\w*|immatr\.?|imm\.?(?:ne)?|anno|costruzione|fabbricazione|produzione)\b[^\d]{0,34}?(?:\d{1,2}°?\s*(?:[/.-]|(?=" + _MESI + r"))\s*)?(?:(?:\d{1,2}|"
                      + _MESI + r")\s*(?:[/.-]|del)?\s*)?((?:19[5-9]|20[0-3])\d)\b", re.I),
           re.compile(r"[,(]\s*((?:19[5-9]|20[0-3])\d)\s*[,)]", re.I))
RX_ANNO_CORTO = re.compile(r"\bimm\w*\.?\s*:?\s*(?:\d{1,2}[/.])?(\d{1,2})[/.](\d{2})\b(?![/.\d])", re.I)


def anno_nel_testo(testo: str, oggi_a: int) -> int | None:
    """Anno di immatricolazione scritto nei modi che sfuggono alla lettura generica: "Ford Fiesta, 2016, km…", "imm. 7/21"."""
    for rx in RX_ANNO:
        n = [int(m.group(1)) for m in rx.finditer(testo) if 1950 <= int(m.group(1)) <= oggi_a]
        if n:
            return min(n) if re.search(r"\bester[oa]\b|importat|reimmatricol|gia targat", testo, re.I) else n[0]
    m = RX_ANNO_CORTO.search(testo)
    return 2000 + int(m.group(2)) if m and 1 <= int(m.group(1)) <= 12 and 2000 + int(m.group(2)) <= oggi_a else None


_NUM = r"(?<![A-Za-z\d*])(\d{1,3}(?:[.\s'’]\d{3})+|\d{3,6})(?!\d)"
# fra "km" e il numero non ci devono essere altri dati (targa, cilindrata…): "201605 Km Autocarro targa FR979VR" non sono 979 km
_VUOTO = r"(?:(?!targ|\btg\b|cilind|\bcc\b|\bkw\b|\banno\b|telaio|immatr|euro\b|€|prezzo|sprovv|provv|carburant)[^\d,;]){0,60}?"
RX_KM = (re.compile(r"(?:\bk\.?m\b\.?|chilometr\w*|kilometr\w*|percorrenza)" + _VUOTO + r"(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\s*:?\s*|\d{4}\s+)?" + _NUM, re.I),   # "KM rilevati 12.570"
         re.compile(_NUM + r"(?:,\d+)?\s*(?:km(?!\s*/\s*h)|chilometri)", re.I))                                                         # "66.795 km"


def km_nel_testo(testo: str) -> int | None:
    trovati = []
    for rx in RX_KM:
        n = [int(re.sub(r"\D", "", m.group(1))) for m in rx.finditer(testo or "")]
        trovati.append([v for v in n if 200 <= v <= 900000 and not 1950 <= v <= 2035])
    etichettati, semplici = trovati
    if etichettati and semplici and max(etichettati) < 2000 < max(semplici):
        return max(semplici)
    return max(etichettati or semplici, default=None)


# --------------------------------------------------------------- modelli: prezzo da nuovo (€, allestimento medio)
# tipo: a = auto, v = furgone/veicolo commerciale, m = moto o scooter. Il primo che combacia vince: prima i più specifici.
_M = r"""
s|\brs\s?6\b|140000
s|\brs\s?3\b|63000
s|\brs\s?q?[4578]\b|100000
s|macan.{0,24}(?:gts|turbo)|102000
s|macan|78000
s|cayenne|85000
s|panamera|100000
s|cayman|boxster|70000
s|porsche 9(?:11|9[12])|\b911\b|130000
s|\bg\s?-?63\b|210000
a|\bgle\b|88000
a|jaguar.{0,10}\bxe\b|45000
a|jaguar.{0,10}\bxf\b|54000
a|f-?pace|62000
a|\bx4\b|63000
a|\bx6\b|92000
a|\bc40\b|58000
a|torres\b|34000
a|\bs60\b|42000
a|\bs-? ?max\b|36000
a|c-? ?max\b|26000
a|insign[i]?a|32000
a|lodgy|17500
a|freemont|29000
a|sedici\b|19500
a|\bdodge\b.{0,10}ram|\bram 1500|70000
v|viano|45000
v|porter\b|16500
v|nt\s?[45]00|34000
a|abarth|28000
a|panda.{0,14}4\s?x\s?4|20000
v|panda.{0,12}van|14500
a|panda|15500
a|500\s?x|25000
a|500\s?l|21000
a|(?:fiat|nuova) 500|18000
a|fiat tipo|\btipo\b.{0,20}targ|21500
a|grande punto|punto evo|fiat punto|15000
a|qubo|16000
v|fiorino|17500
v|dobl[oòó]|22000
v|ducato|33000
v|scudo|27000
v|talento|28000
a|ypsilon|18500
a|musa|18000
a|lancia delta|24000
a|\bmito\b|21000
a|giulietta|27000
a|giulia\b|46000
a|stelvio|53000
a|tonale|40000
a|avenger|25000
a|renegade|27000
a|compass.{0,14}4\s?xe|45000
a|compass|34000
a|cherokee|55000
a|wrangler|60000
a|ghibli|78000
a|levante|85000
a|\bclio\b|19500
a|captur|25000
a|megane|27000
a|kadjar|29000
a|austral|37000
a|arkana|32000
a|twingo|14500
a|scenic|29000
v|kangoo|21000
v|(?:renault )?express|19000
v|traff?ic|29000
v|master\b|34000
a|sandero|14500
a|duster|21000
a|jogger|20000
v|dokker|14500
a|spring\b|20000
a|peugeot 108|13500
a|\b208\b|20500
a|\b2008\b.{0,60}(?:peugeot|cil|imm|targ)|peu\w+.{0,30}\b2008\b|26000
a|\b308\b|27500
a|\b3008\b|36000
a|\b5008\b|40000
v|partner|20500
v|boxer|33000
v|(?:peugeot )?expert|28000
a|citro\w+ ami\b|modello ami\b|8000
a|c3 aircross|24500
a|\bc ?3\b|18500
a|cactus|21000
a|\bc4\b|27000
a|c5 aircross|35000
v|berlingo|21000
v|jumpy|28500
v|j[ua]mper|33000
a|corsa|19500
a|\bkarl\b|12500
a|mokka|26000
a|crossland|24000
a|grandland|33000
a|\bastra\b|26000
v|combo|21000
v|vivaro|28500
v|movano|33000
a|\bka\b\+?|13000
v|fiesta.{0,14}van|15500
a|fiesta|19000
a|puma|27000
a|ecosport|22500
a|kuga|37000
a|focus|27000
a|mustang|56000
v|transit courier|ford courier|20500
v|transit connect|25000
v|transit custom|ford custom|\bcustom\b.{0,30}(?:imm|tg|targ)|33000
v|transit|35000
a|ranger|38000
a|volkswagen up|\bup!?\b.{0,14}targ|15500
a|t-?cross|25500
a|t-?roc|31000
a|taigo|26000
a|tiguan|42000
a|\bpolo\b|21500
a|\bgolf\b|30000
a|passat|40000
a|touran|34000
v|caddy|25000
v|crafter|39000
v|transporter|36000
a|ibiza|19500
a|arona|24500
a|\bleon\b|27000
a|ateca|32000
a|formentor|38000
a|fabia|19500
a|kamiq|25500
a|octavia|30000
a|karoq|32000
a|kodiaq|40000
a|superb|40000
a|audi a1|27000
a|audi a3|35000
a|audi a4|46000
a|audi a5|52000
a|audi a6|60000
a|audi q2|34000
a|audi q3|43000
a|audi q5|58000
a|audi q7|80000
a|audi s5|75000
a|\bx1\b|44000
a|\bx2\b|46000
a|\bx3\b|60000
a|\bx5\b|85000
a|bmw.{0,24}\b1(?:16|18|20)[di]?\b|34000
a|\b2(?:14|16|18|20|25)\s?[dix]\w*|active tourer|37000
a|bmw.{0,24}\b3(?:16|18|20|30)\w*|48000
a|bmw.{0,24}\b5(?:20|25|30|35)\w*|64000
a|mini cooper|cooper|\bmini\b.{0,14}(?:one|countryman|clubman)|28000
a|classe a\b|\ba\s?1(?:60|80)\b|36000
a|classe b\b|36000
a|\bgla\b|43000
a|\bglc\b|62000
a|classe c\b|\bc\s?(?:180|200|220|250|300)\b|49000
a|classe e\b|\be\s?(?:200|220)\b|64000
v|sprinter|42000
v|\bvito\b|38000
v|citan|24000
a|fortwo|\bsmart\b|17500
a|aygo x|19500
a|aygo|13500
a|yaris cross|28000
a|yaris|21500
a|c-?hr\b|31000
a|corolla|30000
a|rav\s?-?4|41000
v|proace city|22500
v|proace|29500
a|lexus nx|58000
a|lexus ux|42000
a|juke|25000
a|qashqai|33000
a|micra|18000
a|x-?trail|39000
v|nv200|22000
v|nv400|34000
a|stonic|22000
a|picanto|14500
a|sportage|34000
a|\bceed\b|26000
a|\bniro\b|32000
a|kia rio|17500
a|\bi10\b|14500
a|\bi20\b|19500
a|\bi30\b|25000
a|\bix20\b|19500
a|tucson|34000
a|kona|28000
a|swift|18000
a|ignis|18000
a|vitara|27000
a|sx4|24000
a|jimny|26000
a|space star|13500
a|asx\b|26000
a|outlander|38000
a|cx-?3\b|25000
a|cx-?30\b|31000
a|cx-?5\b|37000
a|mazda\s?2|20000
a|mazda\s?3|28000
a|\bv40\b|32000
a|\bv60\b|46000
a|xc40|44000
a|xc60|59000
a|xc90|80000
a|evoque|51000
a|discovery sport|49000
a|range rover sport|95000
a|velar|68000
a|defender|75000
a|mg zs|\bzs\b.{0,20}(?:col|targ|imm|mod)|mg,? modello zs|21000
a|\bmg\s?4\b|31000
a|tivoli|23500
a|korando|29500
a|\bdr\s?[34567]|20000
a|model 3|45000
a|model y|50000
v|iveco daily|\bdaily\b|iveco.{0,16}\b35[ /.]?[a-z0-9]|42000
v|fuso canter|38000
m|forza 750|11900
m|forza 350|6490
m|forza 300|5500
m|x-?adv|13000
m|\bsh\s?125|4300
m|\bsh\s?150|4500
m|\bsh\s?350|6300
m|\bsh\s?300|5600
m|\bfsh\s?125|4300
m|\badv\s?350|7000
m|africa twin|16000
m|transalp|10500
m|hornet|7800
m|nc\s?750|8800
m|t-?max|13000
m|x-?max\s?125|5000
m|x-?max|7000
m|n-?max|4000
m|tracer\s?7|9500
m|tracer|13500
m|tenere|11000
m|mt-?125|5500
m|mt-?07|7800
m|mt-?09|10800
m|yzf.{0,6}125|r125|5700
m|burgman.{0,8}650|11500
m|burgman|7500
m|v-?strom|9500
m|gsx|10000
m|\bak\s?550|11500
m|downtown|5800
m|x-?town|4700
m|agility|2500
m|people s|3300
m|joymax.{0,6}z|5500
m|symphony|2700
m|\bjet\s?14|2600
m|sym\b.{0,14}(?:hd|cruisym)|4500
m|trk\s?702|7490
m|trk\s?502|6300
m|leoncino|6000
m|tnt\s?125|2800
m|vespa.{0,20}primavera.{0,12}(?:125|150)|5400
m|vespa.{0,20}primavera|3900
m|vespa.{0,20}sprint|5500
m|vespa.{0,20}gts|7400
m|beverly|5900
m|liberty|3000
m|medley|3900
m|\bmp3\b|9500
m|r\s?1250\s?gs|20000
m|r\s?1200\s?gs|17500
m|r\s?1300\s?gs|22000
m|f\s?850\s?gs|13500
m|f\s?800\s?gs|11500
m|r\s?1[12][05]0\s?rt|20000
m|nine ?t\b|15500
m|panigale|20000
m|shadow|8500
m|r\s?12\b|14500
m|\bc\s?400|8000
m|multistrada|19000
m|monster|11500
m|scrambler|10500
m|1290 super adventure|19500
m|890 (?:adventure|duke)|13000
m|390 duke|6000
m|\bte\s?300|10500
m|ninja|9000
m|versys|9500
m|\bz\s?900|9900
m|\bz\s?750|7500
m|\bz\s?650|7600
m|meteor\s?350|4700
m|himalayan|5900
m|classic 350|4900
m|interceptor|7200
m|voge\s?\w{0,4}\s?500|5900
m|tiger|13500
m|bonneville|11500
m|sportster|12500
"""
MODELLI = [(t, re.compile(r"(?<![A-Za-z])(?:" + rx + ")", re.I), int(p)) for t, rx, p in (r.split("|", 1)[0:1] + r.split("|", 1)[1].rsplit("|", 1) for r in _M.strip().splitlines())]
# quota del prezzo da nuovo che resta (annunci, km nella media) per età in anni
_CURVA = {"a": [(0, .92), (1, .84), (2, .74), (3, .68), (4, .62), (5, .55), (6, .48), (7, .42), (8, .36), (9, .31), (10, .26), (12, .19), (15, .115), (20, .07)],
          "v": [(0, .86), (1, .77), (2, .68), (3, .61), (4, .55), (5, .49), (6, .43), (7, .38), (8, .33), (9, .29), (10, .25), (12, .19), (15, .125), (20, .08)],
          "s": [(0, .94), (1, .85), (2, .78), (3, .73), (4, .69), (6, .63), (8, .54), (10, .45), (13, .34), (20, .20)],
          "m": [(0, .90), (1, .85), (2, .77), (3, .70), (4, .64), (5, .58), (6, .52), (7, .47), (8, .43), (10, .35), (12, .29), (15, .21), (20, .15)]}
_KM_ANNO = {"a": 14000, "s": 13000, "v": 21000, "m": 4500}
_KM_PESO = {"a": 0.0021, "s": 0.0016, "v": 0.0016, "m": 0.0055}       # quota di valore persa ogni 1.000 km oltre la media

RX_ESCLUDI = re.compile(r"quota (?:di|pari|del|\d)|\b1/\d\b|nuda propriet|ricambi|recupero parti|(?<!non )(?<!mai )incident|sinistrat|demoli|rottam|distrutt|non (?:e )?(?:marciant|funzionant)|carcass|"
                        r"semirimorch|\brimorchi|carrell[oi] elev|trattore stradale|trattric|motrice|bruciat|priv\w+ di motore|senza motore|"
                        r"motore[^.;,]{0,30}(?:fuso|rotto|grippat|avari|guast|non funzion|smontat|da sostituire|da revisionare)|solo per parti|cambio (?:rotto|guasto)|"
                        r"leasing|locazione finanziaria|cessione del contratto|subentro|non rilevat[oa] (?:il )?funzionamento|elettric[oa] .{0,20}(?:vespa|ciclomotore)|"
                        r"(?:vespa|ciclomotore|scooter)[^.]{0,24}elettric|minicar|quadriciclo|scuola guida|doppi comandi", re.I)
_NO = r"(?<!senza )(?<!nessun )(?<!nessuna )(?<!assenza di )(?<!privo di )(?<!priva di )(?<!non presenta )(?<!non presenta evidenti )"
RX_GRAVI = re.compile(_NO + r"(?:gravi (?:problemi|danni)|problem[ai] meccanic\w*|pessim\w+ (?:condizion\w*|stato)|cattiv\w+ (?:condizion\w*|stato)|parti (?:interne )?da riparare|"
                      r"non si (?:avvia|accende)|impossibile (?:accendere|avviare)|spia (?:motore|avaria)|segnalato non in uso|parti mancanti|avanzato stato d'uso|allagat\w*|frizione da)", re.I)
RX_DANNI = re.compile(_NO + r"(?:grandin\w*|ammaccat\w*|danneggiat\w*|dann[oi]\b|crepat\w*|\brott[oa]\b|ruggine|corros\w*|(?<!pneumatici )(?<!gomme )(?<!batteria )da sostituire|paraurti[^.;]{0,20}mancant\w*)", re.I)
RX_FERMO = re.compile(r"ferm[oi] amministrativ[oi]", re.I)
RX_DIRITTI = re.compile(r"(?:diritti|commissioni|compenso|buyer'?s? premium)[^%.]{0,46}?(\d{1,2}(?:[.,]\d{1,2})?)\s*%", re.I)
RX_NO_IVA = re.compile(r"esen(?:te|zione)[^.]{0,20}\biva\b|\biva\b[^.]{0,12}esente|non (?:è )?sogge\w+ (?:ad |a )?iva|fuori campo iva|senza iva|iva non dovuta|iva compresa|iva inclusa|iva su aggiudicazione:? no\b|iva:? no\b", re.I)
RX_DOC = re.compile(r"\bno libretto|non present\w*[^.;]{0,24}(?:libretto|document)|(?:libretto|carta di circolazione)[^.;,]{0,16}(?:assente|mancante|smarrit)|sprovvist\w*[^.;]{0,30}(?:libretto|carta di circolazione|document)|senza (?:libretto|document|carta di circ)|mancante[^.;]{0,20}(?:libretto|carta)|priv\w+ (?:di|del\w*) (?:libretto|carta di circolazione|document)", re.I)
RX_CHIAVI = re.compile(r"(?:sprov\w*\.?|senza|priv\w+|\bno\b|non present\w*)[^.;,\d]{0,16}chiav(?!e dannegg)", re.I)
RX_GRAVAME = re.compile(r"(?:gravam|pignorament|ipotec|cancellazion)[^.]{0,90}(?:a cura|a spese|a carico|aggiudicatari)", re.I)
RX_TANTI = re.compile(r"\bn\.?\s?[2-9]\d*\s+(?:auto|veicol|mezzi|motocicl|furgon)|\blott[oi] (?:di|composto da) (?:auto|veicoli|mezzi)", re.I)


def piu_mezzi(t: str) -> bool:
    """Due targhe diverse o più veicoli elencati: il prezzo è del gruppo, la stima di uno solo ingannerebbe."""
    if RX_TANTI.search(t):
        return True
    targhe = {re.sub(r"\W", "", m.group(0)) for m in re.finditer(r"\b[A-HJ-NPR-TV-Z]{2} ?\d{3} ?[A-HJ-NPR-TV-Z]{2}\b", t)
              if not re.search(r"(?:gia|ex|precedente|prima)[^.;]{0,14}$", t[max(0, m.start() - 26):m.start()], re.I)}
    if len(targhe) >= 2:
        return True
    nomi = re.findall(r"\b(?:autovettura|autoveicolo|autocarro|motociclo|motoveicolo|furgone|automezzo)\b[^.;]{0,14}?\b(" + _MARCHE + r")\b", t, re.I)
    return len({n.lower() for n in nomi}) >= 2


def _curva(tipo: str, anni: float) -> float:
    c = _CURVA[tipo]
    for (x0, y0), (x1, y1) in zip(c, c[1:]):
        if anni <= x1:
            return y0 + (y1 - y0) * max(0.0, anni - x0) / (x1 - x0)
    return c[-1][1]


_MARCHE = (r"abarth|alfa ?romeo|audi|aprilia|benelli|bmw|byd|citroen|cupra|dacia|dodge|dr|ducati|fiat|ford|harley[- ]davidson|honda|husqvarna|hyundai|isuzu|iveco|jaguar|jeep|kawasaki|"
           r"kia|kimco|kymco|ktm|lamborghini|lancia|land ?rover|lexus|lynk ?& ?co|maserati|mazda|mercedes(?:[- ]benz)?|mg|mini|mitsubishi|moto guzzi|nissan|opel|peugeot|piaggio|porsche|"
           r"renault|royal enfield|seat|skoda|smart|ssangyong|subaru|suzuk[iy]|sym|tesla|toyota|triumph|vespa|voge|volkswagen|volvo|yamaha")
RX_MARCA = re.compile(r"\b(?:" + _MARCHE + r")\b", re.I)


def modello(testo: str):
    """(tipo, prezzo da nuovo) del primo modello riconosciuto, oppure None."""
    t = re.sub(r"\s+", " ", testo or "")
    moto = bool(re.search(r"motocicl|motoveicol|scooter|ciclomotor|\bmoto\b", t, re.I))
    # vince il modello scritto per primo: più avanti ci sono numeri e frasi di rito ("si inviano gli interessati" non è una Viano).
    # A pari posizione vince il più specifico, cioè il primo della tabella ("500 L" prima di "500")
    trovati = [(m.start(), tipo, prezzo) for tipo, rx, prezzo in MODELLI if (tipo == "m") == moto and (m := rx.search(t))]
    if trovati:
        primo = min(p for p, _, _ in trovati)
        return next((tipo, prezzo) for p, tipo, prezzo in trovati if p <= primo + 14)
    if not moto:                # "Honda Forza 350" senza la parola moto
        for tipo, rx, prezzo in MODELLI:
            if tipo == "m" and re.search(r"honda|yamaha|kymco|\bsym\b|benelli|piaggio|vespa|ktm|kawasaki|ducati|royal enfield|voge|triumph|suzuki", t, re.I) and rx.search(t):
                return tipo, prezzo
    return None


def _corretto(testo: str, m):
    """Annunci col modello sbagliato: una "Range Rover Sport" da 110 kW non esiste, è una Evoque (vista in foto il 24/12/2026)."""
    if m and re.search(r"range rover sport", testo, re.I):
        kw = re.search(r"(?:potenza\s*:?\s*|kw\s*:?\s*)(\d{2,3})(?:[.,]\d+)?\b|\b(\d{2,3})(?:[.,]\d+)?\s*kw", testo, re.I)
        n = int(next(x for x in kw.groups() if x)) if kw else None
        if n and n < 150:
            return ("a", 51000), "potenza da Evoque, non da Range Rover Sport: guarda le foto"
    return m, None


def tondo(v: float, a: int = 50) -> int:
    return int(round(v / a) * a)


def stima(testo: str, anno: int | None, offerta: float | None, oggi: dt.date | None = None, diritti: float = 10.0) -> dict | None:
    """Stima di un veicolo. None se non si riconosce il modello o il testo dice che è rotto, a pezzi, in quota, in leasing…"""
    testo = pulisci(testo)
    if not testo or RX_ESCLUDI.search(testo) or piu_mezzi(testo):
        return None
    oggi = oggi or dt.date.today()
    m, avviso = _corretto(testo, modello(testo))
    if not m:
        return None
    classe, nuovo = m
    tipo = "a" if classe == "s" else classe
    targa, note = anno_targa(testo) if tipo != "m" else None, [avviso] if avviso else []
    scritto = anno_nel_testo(testo, oggi.year)
    anno = min(anno, scritto) if anno and scritto else anno or scritto
    if targa and anno and anno > targa + 1:
        note.append(f"l'annuncio dice {anno}, ma la targa è del {targa}")
        anno = targa
    anno = anno or targa
    if not anno or anno < oggi.year - 16:
        return None
    eta = max(0.3, oggi.year + (oggi.month - 1) / 12 - (anno + 0.5))
    km, atteso = km_nel_testo(testo), max(eta, 0.7) * _KM_ANNO[classe]
    km0 = bool(re.search(r"\bkm ?(?:0|zero)\b", testo, re.I))
    if km is None and km0:
        km = 100
    k = km if km is not None else atteso * 1.25          # km ignoti: si suppongono sopra la media
    # chi ha pochi anni e pochissimi km vale di più, ma non più del nuovo
    fattore = min(1.10, max(0.45, 1 - (k - atteso) / 1000 * _KM_PESO[classe]))
    if tipo != "m" and k > 250000:                        # oltre i 250.000 km il mercato si restringe in fretta
        fattore *= 0.88 if k <= 350000 else 0.76 if k <= 450000 else 0.62
    if km is None:
        note.append("chilometri non indicati")
    valore = nuovo * min(0.95, _curva(classe, eta) * fattore)
    if tipo == "a" and re.search(r"(?:alimentazione|motore|trazione)[^.;,]{0,14}elettric|full electric", testo, re.I) and not re.search(r"ibrid|benzina|gasolio|diesel|hybrid", testo, re.I):
        valore *= 0.80
        note.append("elettrica: si svaluta più in fretta")
    grave, danno = RX_GRAVI.search(testo), RX_DANNI.search(testo)
    if grave or danno:
        valore *= 0.65 if grave else 0.87
        note.append(f"l'annuncio segnala: «{(grave or danno).group(0).lower()}»")
    iva = 0.0 if RX_NO_IVA.search(testo) else 0.22
    d = RX_DIRITTI.search(testo)
    d = float(d.group(1).replace(",", ".")) if d else None
    letti = d is not None and 1 <= d <= 25
    diritti = d if letti else diritti
    fisse = 350 if tipo == "m" else 700
    if RX_DOC.search(testo):
        fisse += 200
        note.append("mancano i documenti: duplicato da pagare")
    if RX_CHIAVI.search(testo):
        fisse += 300
        note.append("mancano le chiavi")
    if RX_GRAVAME.search(testo) and not re.search(r"carico della procedura", testo, re.I):
        fisse += 250
        note.append("cancellazione dei gravami a tuo carico")
    elif RX_FERMO.search(testo) and not re.search(r"carico della procedura", testo, re.I):
        note.append("fermo amministrativo: chiedi chi lo cancella")
    molt = 1 + iva + diritti / 100 * 1.22
    out = {"v": tondo(valore, 100), "nuovo": nuovo, "anno": anno, "km": km, "tipo": tipo, "note": note, "iva": bool(iva),
           "dir": diritti if letti else None,
           "tetto": max(0, int((valore * 0.75 - fisse) / molt // 50 * 50)), "fid": "media" if km is not None and not grave else "bassa"}
    if offerta and offerta > 0:
        costo = offerta * molt + fisse
        out.update(costo=tondo(costo, 50), margine=tondo(valore - costo, 50), pct=round(100 * (1 - costo / valore)))
    return out


# --------------------------------------------------------------- affare: un numero solo per confrontare lotti diversi

RX_QUOTA = re.compile(r"quota (?:di|pari|del|\d)|\b1/\d+\b|\b\d+/\d+ (?:di|della)|nuda propriet|usufrutt|superficie|occupat[oa] da terzi", re.I)


# la perizia dice qualcosa solo su beni che si rivendono uno per uno: su arredi, scorte e macchinari resta un numero sulla carta
CON_PERIZIA = {"immobili", "auto_moto", "nautica", "orologi_gioielli", "arte", "collezionismo", "sport_outdoor"}


def affare(a: dict, testo: str, anno: int | None, oggi: dt.date, diritti: float = 10.0) -> dict | None:
    """Valore, costo di partenza e margine di un lotto. Il valore viene dal modello (veicoli), dal peso (oro) o dalla perizia.
    `score` ordina i lotti: conta la percentuale sotto il valore, il margine in euro, la distanza e quanto ci si può fidare."""
    paghi, cat = a.get("offerta_minima") or a.get("prezzo_base"), a.get("categoria")
    if not paghi or paghi <= 0:
        return None
    perito, so = a.get("stima"), a.get("stima_oro")
    if cat == "auto_moto":
        r = stima(testo, anno, paghi, oggi, diritti)
        if not r:
            return None
        r["da"] = "usato"
        # una "stima" uguale al prezzo base non è una perizia: è la base ricopiata
        if perito and perito > (a.get("prezzo_base") or 0) * 1.02 and perito < r["v"] * 0.45:
            r["note"].append(f"il perito lo stima solo € {perito:,.0f}: controlla lo stato".replace(",", "."))
            r["fid"] = "bassa"
    elif so and so.get("valore"):
        molt = 1.0 if a.get("fonte") == "ProntoPegno" else 1 + diritti / 100 * 1.22
        r = {"v": so["valore"], "costo": tondo(paghi * molt, 10), "tetto": int(so["valore"] * 0.85 / molt // 10 * 10), "note": [], "fid": "media", "da": "oro"}
    elif perito and perito > paghi * 1.2 and cat in CON_PERIZIA and not RX_QUOTA.search(testo or "") and not re.search(r"\barred", testo or "", re.I):
        casa = cat == "immobili"
        molt, fisse = (1.10, 3000) if casa else (1.22 + diritti / 100 * 1.22, 100)
        r = {"v": int(perito), "costo": tondo(paghi * molt + fisse), "tetto": max(0, int((perito * 0.75 - fisse) / molt // 50 * 50)), "note": [], "fid": "media", "da": "perizia"}
    else:
        return None
    r["margine"], r["pct"] = tondo(r["v"] - r["costo"], 10), round(100 * (1 - r["costo"] / r["v"]))
    km = a.get("km")
    s = r["pct"] + min(max(r["margine"], 0), 12000) / 300 - min((km if km is not None else 300) / 40, 15) \
        - (10 if r["fid"] == "bassa" else 0) - 4 * len(r["note"])
    r["score"] = round(s, 1)
    return r


def buono(r: dict | None) -> bool:
    """Affare da segnalare: almeno il 35% sotto il valore e 1.000 € di margine, spese comprese."""
    return bool(r and r["pct"] >= 35 and r["margine"] >= 1000)


RX_TOGLI = re.compile(r"(?i)\b(?:autovett\w+|autoveicol\w*|autocarr\w*|motocicl\w*|motoveicol\w*|automezzo|veicolo|furgone|marca|modello|mod\.|(?<!fiat )tipo|di proprietà|usat[oa]|n\.? ?1)(?=[\s:,.-]|$)|per trasporto (?:di )?\w+|uso (?:proprio|privato)")
RX_TAGLIA = re.compile(r"(?i)[\s,;(–-]*(?:\btarg\w*|\btg\b|\bimm(?:atr\w*|\.)|\btelaio|\bn\.? ?telaio|\bcil(?:indrata)?\b|\bkw\b|\bkm\b|\banno\b|\bdata di|\bdel \d|\balimenta\w*|\bcolore\b|\bprovenient\w*|\bvendita telematica|\bbenzina\b|\bgasolio\b|\bdiesel\b|\bcc\b| - [a-z]{2} ?\d{3,5}).*$")


def nome_mezzo(titolo: str, testo: str = "") -> str:
    """"Lotto 2: Autovettura marca JEEP modello COMPASS, immatricolata il…" -> "JEEP COMPASS". Se il titolo non nomina
    la marca ("Asta di un autocarro"), la si cerca nel testo."""
    def togli(t):
        return re.sub(r"\s+", " ", RX_TOGLI.sub(" ", RX_TAGLIA.sub("", RX_TOGLI.sub(" ", t, count=1)))).strip(" -–:,.()\"'")
    solo_marca = ""
    for t in (pulisci(titolo), pulisci(testo)):
        m = RX_MARCA.search(t)
        if m:
            t = re.sub(r"(?i)\bbmw\s*[-–]\s*(?=mini)", "", t)
            m = RX_MARCA.search(t)
            n = re.sub(r"(?i)\blimited\b|\bmodello\w*|,? (?:di|con|km|tg|da|e|del)$", "", togli(re.sub(r"(?i)^(\S+)\s+modello\w*:?\s+", r"\1 ", t[m.start():m.start() + 90]))).strip(" -–:,.")
            n = re.split(r"\s[-–]\s|\s?\(|[;:]", n)[0].replace(",", "")
            n = " ".join(re.sub(r"\s+", " ", n).split()[:7])
            if len(n.split()) > 1:
                return n
            solo_marca = solo_marca or n
    if solo_marca:
        return solo_marca
    t = re.sub(r"(?i)^\W*(?:(?:lotto|rif|id)\.?\s*(?:unico|(?:n[.°]?\s*)?[\w./]{1,8})?\s*[-:–).]*\s*)+", "", re.sub(r"\s+", " ", titolo or ""))
    t = togli(t)
    return t if len(t) >= 5 and re.search(r"[A-Za-z]{3}", t) else ""


def cerca_usato(a: dict) -> str:
    """Parole per confrontare i prezzi negli annunci: marca, modello e anno."""
    nome = " ".join(re.findall(r"[\w.-]+", nome_mezzo(a.get("titolo"), f"{a.get('descrizione') or ''} {a.get('beni') or ''}") or a.get("titolo") or "")[:5])
    return re.sub(r"\s+", " ", f"{nome} {(a.get('affare') or {}).get('anno') or ''} usato prezzo").strip()
