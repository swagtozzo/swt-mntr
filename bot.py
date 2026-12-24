#!/usr/bin/env python3
"""
Monitor Aste — comandi Telegram.

Gira su GitHub Actions: avviato dal Cloudflare Worker (worker/) a ogni tocco o messaggio, che gli arriva
come input; e dallo schedule come rete di sicurezza.
Legge i messaggi arrivati al bot dalle chat autorizzate (TELEGRAM_CHAT_ID), esegue i comandi,
salva le modifiche e risponde. Poi resta "in ascolto" per BOT_FINESTRA secondi (long polling):
i tocchi successivi ricevono risposta in 1-2 secondi.

Salvataggio: utente.enc e privato.enc vengono scritti con l'API Contents di GitHub, con il
controllo dello sha (come fa la dashboard). Niente git commit/pull/push: se il file è cambiato
nel frattempo, si rilegge, si uniscono le modifiche e si riprova. Solo DOPO il salvataggio
riuscito i messaggi vengono segnati come letti su Telegram: se qualcosa va storto vengono
rielaborati, e l'elaborazione è idempotente (il pulsante dice "segui" o "non seguire", non "inverti").
"""
from __future__ import annotations

import copy
import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path

import requests
import yaml

import base64
import hashlib
import time

from cifra import cifra, decifra
import esiti
import extra
import utente as U

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.yaml"
PREF = ROOT / "preferenze.json"
PRIV = ROOT / "privato.enc"
UTENTE = ROOT / "utente.enc"   # stelle, stati e note (gli stessi della dashboard)
CHIAVE = os.environ.get("CHIAVE_DATI", "").strip()
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
# TELEGRAM_CHAT_ID può contenere più ID separati da virgola: i comandi sono accettati da tutti,
# la risposta va a chi ha scritto e, se le impostazioni cambiano, gli altri ricevono un avviso.
CHATS = [c.strip() for c in str(os.environ.get("TELEGRAM_CHAT_ID", "")).replace(";", ",").split(",") if c.strip()]
CHAT = CHATS[0] if CHATS else ""  # chat a cui rispondere (cambia per ogni messaggio letto)
API = f"https://api.telegram.org/bot{TOKEN}"
DATI_URL = os.environ.get("DATI_URL", "")   # cartella dei dati della dashboard (…/data)
DATI_LOCALE = os.environ.get("DATI_LOCALE", "")   # aste.enc preso dal ramo "stato" (più aggiornato di Pages)
GH_TOKEN = os.environ.get("GH_TOKEN", "")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
RAMO = os.environ.get("GITHUB_REF_NAME", "main")
FINESTRA = int(os.environ.get("BOT_FINESTRA", "0") or 0)   # secondi di ascolto dopo il primo giro


# ---------------------------------------------------------------- file del repository via API (con controllo sha)

class Conflitto(Exception):
    pass


def _gh(metodo, percorso, **kw):
    return requests.request(metodo, f"https://api.github.com/repos/{REPO}/{percorso}", timeout=30,
                            headers={"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json",
                                     "X-GitHub-Api-Version": "2022-11-28"}, **kw)


def leggi_file(nome: str):
    """(testo, sha) della versione ATTUALE su GitHub; senza token, il file della copia locale."""
    if GH_TOKEN and REPO:
        r = _gh("GET", f"contents/{nome}", params={"ref": RAMO, "t": int(time.time())})
        if r.status_code == 404:
            return None, None
        r.raise_for_status()
        j = r.json()
        return base64.b64decode(j["content"]).decode("utf-8"), j["sha"]
    f = ROOT / nome
    return (f.read_text(encoding="utf-8"), None) if f.exists() else (None, None)


def scrivi_file(nome: str, testo: str, sha, messaggio: str):
    """Scrive solo se su GitHub c'è ancora la versione `sha` (altrimenti Conflitto)."""
    if not (GH_TOKEN and REPO):
        (ROOT / nome).write_text(testo, encoding="utf-8")
        return
    corpo = {"message": messaggio, "branch": RAMO, "content": base64.b64encode(testo.encode()).decode(),
             "committer": {"name": "monitor-aste-bot", "email": "41898282+github-actions[bot]@users.noreply.github.com"}}
    if sha:
        corpo["sha"] = sha
    r = _gh("PUT", f"contents/{nome}", json=corpo)
    if r.status_code in (409, 422):
        raise Conflitto(nome)
    r.raise_for_status()
    (ROOT / nome).write_text(testo, encoding="utf-8")   # tiene allineata anche la copia locale


def rilancia_monitor():
    if GH_TOKEN and REPO:
        r = _gh("POST", "actions/workflows/monitor.yml/dispatches", json={"ref": RAMO})
        print("Monitor rilanciato" if r.status_code == 204 else f"Rilancio monitor fallito: {r.status_code} {r.text[:200]}")


def monitor_fermo(minuti: int = 75) -> bool:
    """True se l'ultimo giro del monitor è partito da più di `minuti`: GitHub salta spesso i giri programmati."""
    if not (GH_TOKEN and REPO):
        return False
    try:
        r = _gh("GET", "actions/workflows/monitor.yml/runs", params={"per_page": 1, "branch": RAMO})
        giri = r.json().get("workflow_runs") or []
        if not r.ok or not giri or giri[0].get("status") != "completed":
            return False
        quando = dt.datetime.fromisoformat(giri[0]["created_at"].replace("Z", "+00:00"))
        return (dt.datetime.now(dt.timezone.utc) - quando).total_seconds() > minuti * 60
    except (requests.RequestException, ValueError, KeyError, AttributeError):
        return False


def dati_dashboard() -> dict:
    """Dati della dashboard: prima lo stato appena salvato dal monitor (ramo "stato"), poi Pages."""
    if DATI_LOCALE and Path(DATI_LOCALE).exists() and CHIAVE:
        try:
            return decifra(Path(DATI_LOCALE).read_text(encoding="utf-8"), CHIAVE)
        except Exception:  # noqa: BLE001
            pass
    base = DATI_URL.rsplit("/", 1)[0] if DATI_URL.endswith(".json") else DATI_URL.rstrip("/")
    if CHIAVE:
        r = requests.get(base + "/aste.enc", timeout=90)
        if r.status_code == 200:
            return decifra(r.text, CHIAVE)
    return requests.get(base + "/aste.json", timeout=90).json()

def url_dashboard() -> str:
    return DATI_URL.rstrip("/").rsplit("/data", 1)[0] + "/" if DATI_URL else ""


class Utente:
    """utente.enc (stelle, stati, note, offerta massima, scheda) con le regole di utente.py.
    Le modifiche di questo giro stanno in `mod` ({sezione: {id: voce}}) e vengono unite al file
    attuale su GitHub solo al salvataggio: niente sovrascritture di quello che arriva dalla dashboard."""

    def __init__(self):
        self.arch = U.da_ambiente(CHIAVE)
        self.dati, _ = self.arch.leggi()
        self.mod = {}
        # alias dei doppioni (lotto di un altro portale riconosciuto come asta PVP): dal monitor, in aste.enc
        self.alias = dash().get("alias") or {}

    def r(self, id_):
        """ID risolto: un'azione su un doppione vale per l'asta PVP che lo sostituisce."""
        return U.risolvi(id_, self.alias) if id_ else id_

    @property
    def vista(self) -> dict:
        return U.rimappa(self.dati, self.alias)

    @property
    def cambiato(self) -> bool:
        return bool(self.mod)

    ts = None        # istante del tocco (dal Worker): ogni tocco è un giro a sé e possono arrivare in disordine

    def _imposta(self, sez: str, id_: str, valori: dict):
        id_ = self.r(id_)
        x = U.voce(self.vista, sez, id_, valori, "bot")
        if self.ts:
            if U.ts_di((self.vista.get(sez) or {}).get(id_)) >= self.ts:
                return                     # c'è già una scelta più recente di questo tocco: vince quella
            x["ts"] = self.ts
        self.dati.setdefault(sez, {})[id_] = x
        self.mod.setdefault(sez, {})[id_] = x

    def _scheda(self, id_: str):
        a = next((a for a in dash().get("aste", []) if a["id"] == id_), None)
        if a:
            self._imposta("scheda", id_, {"t": (a.get("titolo") or "")[:150], "f": a.get("fonte") or "",
                                          "u": a.get("url") or "", "sc": a.get("scadenza")})
        elif id_ in DAL_MESSAGGIO:
            # avviso appena arrivato: il monitor non ha ancora finito il giro e salvato i dati
            t, u = DAL_MESSAGGIO[id_]
            self._imposta("scheda", id_, {"t": t[:150], "f": id_.split("-")[0].upper(), "u": u, "sc": None})

    # lettura
    def seguite(self) -> list:
        return U.elenco_seguite(self.vista)

    def segue(self, id_) -> bool:
        return U.stella(self.vista, self.r(id_))

    def stato(self, id_):
        return U.stato(self.vista, self.r(id_))

    def nota(self, id_) -> str:
        return U.nota(self.vista, self.r(id_))

    def massimo(self, id_):
        return U.massimo(self.vista, self.r(id_))

    # scrittura (sempre "imposta", mai "inverti": ripetere la stessa operazione dà lo stesso risultato)
    def segui(self, id_, on=True):
        self._imposta("fav", id_, {"v": bool(on)})
        if on:
            self._scheda(self.r(id_))

    def imposta_stato(self, id_, s):
        self._imposta("stati", id_, {"s": s or None})
        if s:
            self._scheda(self.r(id_))

    def imposta_nota(self, id_, t: str):
        self._imposta("note", id_, {"t": (t or "").strip()[:1000]})

    def imposta_max(self, id_, n):
        self._imposta("max", id_, {"n": n})

    def salva(self):
        """Unisce e scrive con controllo dello sha (fino a 6 tentativi). Se fallisce solleva:
        i messaggi NON vengono segnati come letti e verranno rielaborati (le operazioni sono idempotenti)."""
        if not self.mod:
            return None
        self.dati = self.arch.salva(self.mod, "Aste seguite aggiornate dal bot Telegram")
        self.mod = {}
        return U.NOME


_DASH = {}


def dash() -> dict:
    if "d" not in _DASH:
        try:
            _DASH["d"] = dati_dashboard()
        except Exception:  # noqa: BLE001
            _DASH["d"] = {}
    return _DASH["d"]


def _codice_id(id_: str) -> str:
    return hashlib.sha1(id_.encode()).hexdigest()[:20]


dato_cb = U.dato_cb        # una sola implementazione (utente.py), usata anche dagli avvisi del monitor


def id_da_codice(cod: str):
    for a in dash().get("aste", []):
        if _codice_id(a["id"]) == cod:
            return a["id"]
    return None


def leggi_callback(dato: str):
    """(azione, id, valore). Azioni: "segui" (True/False), "stato" (codice), "menu", "indietro"."""
    if dato[:2] in ("s:", "u:"):
        return "segui", dato[2:], dato[0] == "s"
    if dato[:2] in ("h:", "k:"):
        return "segui", id_da_codice(dato[2:]), dato[0] == "h"
    m = re.match(r"^([tT]):([vsowx0]):(.+)$", dato)
    if m:
        return "stato", (m.group(3) if m.group(1) == "t" else id_da_codice(m.group(3))), U.CODICI[m.group(2)]
    m = re.match(r"^([mMbB]):(.+)$", dato)
    if m:
        piccolo = m.group(1).islower()
        return ("menu" if m.group(1) in "mM" else "indietro"), (m.group(2) if piccolo else id_da_codice(m.group(2))), None
    return None, None, None


def id_da_callback(dato: str):
    return leggi_callback(dato)[1]


def intento_callback(dato: str, msg: dict):
    """True = segui, False = non seguire più. Per i pulsanti vecchi ("s:"/"h:" usati come interruttore)
    decide l'etichetta attualmente mostrata: "★ Seguita" vuol dire che il tocco chiede di smettere."""
    if dato[:2] in ("u:", "k:"):
        return False
    for r in ((msg.get("reply_markup") or {}).get("inline_keyboard")) or []:
        for b in r:
            if b.get("callback_data") == dato:
                return not (b.get("text") or "").startswith("★")
    return True


# titolo e link letti dall'avviso stesso, per i lotti appena avvisati che non sono ancora nei dati del monitor
# (il monitor manda gli avvisi a metà giro e salva i dati solo alla fine: 2-5 minuti dopo)
DAL_MESSAGGIO = {}


def ricorda_messaggio(id_: str, msg: dict):
    if not id_ or not msg:
        return
    righe = [r.strip() for r in (msg.get("text") or msg.get("caption") or "").splitlines() if r.strip()]
    if not righe:
        return
    titolo = re.sub(r"^[^\w(]+", "", righe[0]).strip()       # via l'emoji iniziale
    url = next((b["url"] for r in ((msg.get("reply_markup") or {}).get("inline_keyboard") or []) for b in r
                if b.get("url", "").startswith("http") and "Scheda" in (b.get("text") or "")), "")
    DAL_MESSAGGIO[id_] = (titolo or id_, url)


def id_da_messaggio(msg: dict):
    """L'asta di un avviso: dal pulsante "Segui" (avvisi nuovi) o dai link dei pulsanti (avvisi vecchi)."""
    id_ = _id_da_messaggio(msg)
    ricorda_messaggio(id_, msg)
    return id_


def _id_da_messaggio(msg: dict):
    righe = ((msg.get("reply_markup") or {}).get("inline_keyboard")) or []
    bottoni = [b for r in righe for b in r]
    for b in bottoni:
        if b.get("callback_data"):
            id_ = id_da_callback(b["callback_data"])
            if id_:
                return id_
    urls = {b["url"] for b in bottoni if b.get("url")}
    urls |= {x.get("url") for x in (msg.get("entities") or []) + (msg.get("caption_entities") or []) if x.get("url")}
    if urls:
        for a in dash().get("aste", []):
            if a.get("url") in urls or any(p.get("url") in urls for p in a.get("portali") or []):
                return a["id"]
    return None


def id_da_testo(arg: str):
    arg = (arg or "").strip()
    if not arg:
        return None
    aste = dash().get("aste", [])
    for cand in (arg, f"pvp-{arg}"):
        if any(a["id"] == cand for a in aste):
            return cand
    return None


def titolo_asta(id_: str, ut: "Utente" = None) -> str:
    a = next((a for a in dash().get("aste", []) if a["id"] == id_), None)
    sch = ((ut.vista.get("scheda") or {}).get(id_) or {}) if ut else {}
    dal_msg = (DAL_MESSAGGIO.get(id_) or ("", ""))[0]
    if not a and not sch.get("t") and not dal_msg:
        return id_
    t = re.sub(r"\s+", " ", (a or {}).get("titolo") or sch.get("t") or dal_msg or id_)
    return t[:80] + ("…" if len(t) > 80 else "")


def tastiera(msg: dict, id_: str, segue: bool, stato, menu: bool = False) -> str:
    """Tastiera di un messaggio con un lotto: restano i pulsanti-link dell'avviso, poi i nostri.
    Compatta: [☆ Segui / ★ Seguita] [📋 Stato]. Menu: i 5 stati (✓ su quello attuale), Togli, Indietro.
    Ogni pulsante dice cosa FARE (segui / non seguire / stato X), mai "inverti"."""
    righe = []
    for r in ((msg.get("reply_markup") or {}).get("inline_keyboard")) or []:
        tieni = [copy.deepcopy(b) for b in r if not b.get("callback_data")]
        if tieni:
            righe.append(tieni)
    if menu:
        def b(cod):
            st = U.CODICI[cod]
            nome = U.STATI[st]
            return {"text": ("✓ " if st == stato else "") + nome, "callback_data": dato_cb(f"t:{cod}:", f"T:{cod}:", id_)}
        righe += [[b("v"), b("s"), b("o")], [b("w"), b("x"),
                   {"text": "Togli stato", "callback_data": dato_cb("t:0:", "T:0:", id_)}],
                  [{"text": "↩ Indietro" + (" ★" if segue else ""), "callback_data": dato_cb("b:", "B:", id_)}]]
    else:
        segui = ({"text": "★ Seguita", "callback_data": dato_cb("u:", "k:", id_)} if segue
                 else {"text": "☆ Segui", "callback_data": dato_cb("s:", "h:", id_)})
        etichetta = "📋 " + (U.STATI.get(stato) or "Stato")
        righe.append([segui, {"text": etichetta, "callback_data": dato_cb("m:", "M:", id_)}])
    return json.dumps({"inline_keyboard": righe})


def tastiera_segui(msg: dict, id_: str, on: bool) -> str:
    """Compatibilità: tastiera compatta con la stella indicata."""
    return tastiera(msg, id_, on, None)


def bersaglio(msg: dict, arg: str, ut: "Utente"):
    """L'asta di un comando: in risposta a un avviso, oppure "N" (numero di /seguite) o numero PVP / ID
    all'inizio dell'argomento. Torna (id, resto dell'argomento)."""
    if msg.get("reply_to_message"):
        return id_da_messaggio(msg["reply_to_message"]), arg
    primo, _, resto = (arg or "").strip().partition(" ")
    if primo.isdigit() and 1 <= int(primo) <= len(ut.seguite()) and len(primo) <= 3:
        return ut.seguite()[int(primo) - 1], resto.strip()
    id_ = id_da_testo(primo)
    return (id_, resto.strip()) if id_ else (None, arg)


CATEGORIE = ["auto_moto", "immobili", "macchinari", "orologi_gioielli", "collezionismo", "tech", "moda_lusso", "sport_outdoor", "nautica", "arte"]
COMANDI = [
    ("dashboard", "Apri la dashboard (e la fisso in cima alla chat)"),
    ("affari", "I migliori affari aperti adesso: /affari (o /affari moto, auto, furgoni, case, vicino, tiguan)"),
    ("seguite", "Le aste che segui"),
    ("esiti", "Esito delle aste seguite già chiuse: aggiudicata, quando e a quanto, o deserta"),
    ("esito", "Controlla adesso l'esito: rispondi a un avviso con /esito (o /esito 2, /esito 4600001)"),
    ("segui", "Segui un'asta: rispondi a un avviso con /segui"),
    ("smetti", "Smetti di seguire: /smetti 2 (o rispondi a un avviso)"),
    ("stato", "Stato di lavoro: rispondi a un avviso con /stato (senza risposta: come /info)"),
    ("nota", "Nota su un'asta: rispondi a un avviso con /nota testo (o /nota 2 testo)"),
    ("max", "Offerta massima: rispondi a un avviso con /max 12000 (0 = togli)"),
    ("conferme", "Conferme su Telegram per stelle e stati messi dalla dashboard: /conferme on|off"),
    ("aiuto", "Elenco dei comandi"),
    ("info", "Ultimo controllo, fonti e impostazioni principali"),
    ("cerca", "Cerca tra le aste attive: /cerca rolex"),
    ("lista", "La tua lista desideri"),
    ("aggiungi", "Nuova voce: /aggiungi Nome | parole | prezzo | regioni"),
    ("togli", "Togli una voce: /togli 3"),
    ("prezzo", "Prezzo massimo di una voce: /prezzo 3 5000"),
    ("zona", "Regioni di una voce: /zona 3 Abruzzo, Marche"),
    ("parole", "Le parole chiave"),
    ("parola", "Aggiungi parole chiave: /parola omega, tudor"),
    ("toglparola", "Togli parole chiave: /toglparola tudor"),
    ("escludi", "Parole che escludono un lotto: /escludi rottame"),
    ("includi", "Togli un'esclusione: /includi rottame"),
    ("casa", "Regioni vicino a casa: /casa Abruzzo, Marche"),
    ("punti", "Segnali minimi per un'Occasione: /punti 3"),
    ("raggio", "Km da casa per 'vicino a casa': /raggio 80"),
    ("modalita", "Avvisi subito o nel riepilogo del mattino: /modalita riepilogo"),
    ("fonti", "Fonti attive"),
    ("fonte", "Accendi o spegni una fonte: /fonte demanio off"),
    ("pausa", "Sospendi gli avvisi"),
    ("riprendi", "Riattiva gli avvisi"),
    ("aggiorna", "Controlla i portali adesso"),
    ("reset", "Torna alle impostazioni di config.yaml"),
    ("riparti", "Svuota dashboard e avvisi e riparti da zero: /riparti si"),
]


def tg(metodo, **dati):
    """Una chiamata a Telegram che non solleva: riprova su rete caduta, 429 e 5xx (senza scrivere token o ID nei log)."""
    j = {"ok": False}
    for i in range(3):
        try:
            r = requests.post(f"{API}/{metodo}", data=dati, timeout=30)
            j = r.json()
        except requests.RequestException as ex:
            print(f"Telegram {metodo}: {type(ex).__name__}, riprovo")
            time.sleep(1 + 2 * i)
            continue
        except ValueError:
            time.sleep(1 + 2 * i)
            continue
        if j.get("ok"):
            return j
        cod = j.get("error_code")
        if cod == 429:
            time.sleep(min(int((j.get("parameters") or {}).get("retry_after", 3)), 30) + 1)
        elif not isinstance(cod, int) or cod < 500:
            descr = str(j.get("description") or "")
            if "not modified" not in descr:         # stessa tastiera di prima: non è un errore
                print(f"Telegram {metodo}: {cod} {descr[:150]}")
            return j
    return j


def a_pezzi(testo: str, massimo: int = 3800) -> list:
    """Divide un messaggio lungo tra una riga e l'altra: tagliandolo a metà di un tag (<b>, <a href…>)
    Telegram rifiutava il pezzo e quella parte della risposta non arrivava."""
    pezzi, cur = [], ""
    for riga in testo.split("\n"):
        while len(riga) > massimo:                   # una riga sola più lunga del limite: senza formattazione
            nuda = html.unescape(re.sub(r"<[^>]+>", "", riga))
            if cur:
                pezzi.append(cur)
                cur = ""
            taglio = massimo // 6                # "&" diventa "&amp;": così resta sempre sotto il limite
            pezzi.append(e(nuda[:taglio]))
            riga = e(nuda[taglio:])
        if cur and len(cur) + 1 + len(riga) > massimo:
            pezzi.append(cur)
            cur = riga
        else:
            cur = cur + "\n" + riga if cur else riga
    if cur.strip():
        pezzi.append(cur)
    return pezzi


def rispondi(testo):
    for p in a_pezzi(testo):
        r = tg("sendMessage", chat_id=CHAT, text=p, parse_mode="HTML", disable_web_page_preview="true")
        if r.get("error_code") == 400:               # formato rifiutato: meglio il testo semplice che niente
            tg("sendMessage", chat_id=CHAT, text=html.unescape(re.sub(r"<[^>]+>", "", p)), disable_web_page_preview="true")


def leggi_importo(s: str) -> int:
    """"12000", "12.000", "12.000,50", "12000.50", "12k", "12mila", "€ 1.500" -> euro interi.
    ValueError se non c'è un numero. (Prima "12000.50" diventava 1.200.050.)"""
    s = (s or "").strip().lower()
    if re.fullmatch(r"[€\s]*0+(?:[.,]0+)?[€\s]*", s):
        return 0
    m = re.search(r"\d[\d.,\s]*", s)
    v = esiti.importo(re.sub(r"\s", "", m.group(0))) if m else None
    if v is None:
        raise ValueError(s)
    if re.match(r"\s*(?:k\b|mila\b)", s[m.end():]):
        v *= 1000
    return int(v)


def e(s):
    return html.escape(str(s))


def lista_parole(s):
    return [x.strip() for x in re.split(r"[,;\n]", s or "") if x.strip()]


def euro(v):
    return "nessun limite" if not v else "€ " + f"{float(v):,.0f}".replace(",", ".")


class Impostazioni:
    """config.yaml + impostazioni personali (privato.enc cifrato, oppure preferenze.json in chiaro)."""

    def __init__(self):
        self.base = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}
        self.cifrato = bool(CHIAVE and PRIV.exists())
        if self.cifrato:
            t, self.sha = leggi_file(PRIV.name)
            self.pref = decifra(t, CHIAVE) if t else {}
        else:
            t, self.sha = leggi_file(PREF.name)
            self.pref = json.loads(t) if t else {}
        self.cambiato = False

    def get(self, k, default=None):
        if k in self.pref:
            return copy.deepcopy(self.pref[k])
        return copy.deepcopy(self.base.get(k, default))

    def set(self, k, v):
        self.pref[k] = v
        self.cambiato = True

    def salva(self):
        """Scrive solo se nessuno ha cambiato le impostazioni nel frattempo (dal PC): altrimenti Conflitto."""
        if not self.cambiato:
            return None
        nome = PRIV.name if self.cifrato else PREF.name
        testo = cifra(self.pref, CHIAVE) if self.cifrato else json.dumps(self.pref, ensure_ascii=False, indent=1)
        scrivi_file(nome, testo, self.sha, "Impostazioni aggiornate dal bot Telegram")
        self.cambiato = False
        return nome


def voce_txt(i, v):
    righe = [f"<b>{i}. {e(v.get('nome'))}</b>", "   " + e(", ".join(v.get("parole") or []))]
    extra = []
    if v.get("prezzo_max"):
        extra.append("max " + euro(v["prezzo_max"]))
    if v.get("regioni"):
        extra.append(", ".join(v["regioni"]))
    if v.get("escludi"):
        extra.append("escludi: " + ", ".join(v["escludi"]))
    if extra:
        righe.append("   <i>" + e(" · ".join(extra)) + "</i>")
    return "\n".join(righe)


def trova_voce(lista, rif):
    rif = (rif or "").strip()
    if rif.isdigit() and 1 <= int(rif) <= len(lista):
        return int(rif) - 1
    for i, v in enumerate(lista):
        if (v.get("nome") or "").lower() == rif.lower():
            return i
    for i, v in enumerate(lista):
        if rif and rif.lower() in (v.get("nome") or "").lower():
            return i
    return None


def separa_voce(lista, arg):
    """'3 5000' oppure 'Seiko SKX Abruzzo, Marche' -> (indice, resto). Col nome vince la corrispondenza più lunga."""
    arg = (arg or "").strip()
    m = re.match(r"(\d+)\s*(.*)$", arg, re.S)
    if m and 1 <= int(m.group(1)) <= len(lista):
        return int(m.group(1)) - 1, m.group(2).strip()
    low = arg.lower()
    migliore = None
    for i, v in enumerate(lista):
        n = (v.get("nome") or "").lower()
        if n and (low == n or low.startswith(n + " ") or low.startswith(n + ",")) and (migliore is None or len(n) > migliore[1]):
            migliore = (i, len(n))
    if migliore:
        return migliore[0], arg[migliore[1]:].lstrip(" ,").strip()
    return None, arg


def esegui(cmd, arg, imp: Impostazioni, flag: dict, ut: "Utente" = None, msg: dict = None) -> str:
    msg = msg or {}
    if cmd == "dashboard":
        u = url_dashboard()
        if not u:
            return "Indirizzo della dashboard non disponibile."
        r = tg("sendMessage", chat_id=CHAT, parse_mode="HTML",
               text=f"📊 <b>Dashboard aste</b>\n{e(u)}",
               reply_markup=json.dumps({"inline_keyboard": [[{"text": "📊 Apri qui in Telegram", "web_app": {"url": u}}],
                                                            [{"text": "🌐 Apri nel browser", "url": u}]]}))
        mid = ((r or {}).get("result") or {}).get("message_id")
        if mid:
            tg("pinChatMessage", chat_id=CHAT, message_id=mid, disable_notification="true")
        return ""

    if cmd in ("segui", "smetti"):
        on = cmd == "segui"
        if msg.get("reply_to_message"):
            id_ = id_da_messaggio(msg["reply_to_message"])
            if not id_:
                return "Non riesco a capire di quale asta si tratta (forse è già chiusa e non è più in dashboard)."
        else:
            id_, _ = bersaglio(msg, arg, ut)
        if not id_:
            return ("Rispondi (tieni premuto › Rispondi) a un avviso e scrivi /" + cmd + ".\n"
                    "Oppure: /segui 4654625 (numero PVP) · /smetti 2 (numero di /seguite).\n"
                    "Sotto gli avvisi c'è anche il pulsante ☆ Segui.")
        titolo = e(titolo_asta(id_, ut))
        if on:
            if ut.segue(id_):
                return f"La segui già: {titolo}"
            ut.segui(id_, True)
            return (f"⭐ Ora segui: <b>{titolo}</b>\nTi avviso se cambiano prezzo o data, e a 48 h, 24 h e 2 h dalla chiusura.")
        st = ut.stato(id_)
        if not U.seguita(ut.vista, ut.r(id_)):
            return f"Non la seguivi già: {titolo}"
        ut.segui(id_, False)
        extra_txt = ""
        if st in U.SEGUITE:         # con la regola unica lo stato la terrebbe "seguita": lo tolgo
            ut.imposta_stato(id_, None)
            extra_txt = f" (tolto anche lo stato «{U.STATI[st]}»)"
        return f"Non segui più: {titolo}{extra_txt}"

    if cmd == "seguite":
        ids = ut.seguite()
        if not ids:
            return "Non segui ancora nessuna asta. Tocca ☆ Segui sotto un avviso, oppure rispondi a un avviso con /segui."
        per_id = {a["id"]: a for a in dash().get("aste", [])}
        out = [f"⭐ <b>Aste che segui</b> ({len(ids)})"]
        for i, id_ in enumerate(ids, 1):
            a = per_id.get(id_)
            sch = (ut.vista.get("scheda") or {}).get(id_) or {}
            st, nt, mx = ut.stato(id_), ut.nota(id_), ut.massimo(id_)
            dettagli = []
            if st:
                dettagli.append("📋 " + U.STATI.get(st, st))
            if mx:
                dettagli.append("max " + euro(mx))
            if not a:
                link = sch.get("u")
                nome = e(titolo_asta(id_, ut))
                out.append(f"\n{i}. " + (f"<a href=\"{e(link)}\">{nome}</a>" if link else f"<i>{nome}</i>") + " – chiusa o non più in dashboard")
            else:
                g = next((p for p in a.get("portali") or [] if p.get("tipo") == "V" and not p.get("generico")), None)
                prezzo = euro(a["prezzo_base"]) if a.get("prezzo_base") else "prezzo nella scheda"
                fine = extra.momento(a.get("scadenza"), fine_giornata=True)
                quando = ("⛔ annuncio ritirato dal PVP" if extra.ritirata(a) else
                          "🏁 chiusa il " + extra.data_breve(a.get("scadenza")) if a.get("chiusa") or (fine and fine <= ora_italia())
                          else quando_chiude(a))
                out.append(f"\n{i}. <a href=\"{e((g or {}).get('url') or a['url'])}\">{e(titolo_asta(id_, ut))}</a>\n"
                           f"   {e(prezzo)} · {e(quando)}")
            if dettagli:
                out.append("   " + e(" · ".join(dettagli)))
            if nt:
                out.append("   📝 " + e(nt[:120] + ("…" if len(nt) > 120 else "")))
        out.append("\nPer toglierne una: /smetti numero · stato, nota, massimo: rispondi a un avviso con /stato, /nota, /max")
        return "\n".join(out)

    if cmd == "esiti":
        ora, chiuse = ora_italia(), elenco_esiti()
        if not chiuse:
            return ("Nessuna delle aste che segui è ancora chiusa.\nQuando una chiude controllo il portale del gestore "
                    "finché esce l'esito e ti scrivo: aggiudicata (quando e a quanto) oppure deserta.")
        out = [f"🔨 <b>Esito delle aste seguite</b> ({len(chiuse)})"]
        for i, (id_, rec) in enumerate(chiuse[:15], 1):
            out.append(f"\n{i}. " + esiti.riga_elenco(id_, rec, euro, ora))
        if len(chiuse) > 15:
            out.append(f"\n…e altre {len(chiuse) - 15}.")
        out.append("\nPer controllare subito: /esito numero (di questo elenco), /esito numero PVP, "
                   "oppure rispondi a un avviso con /esito.")
        return "\n".join(out)

    if cmd == "esito":
        return esito_adesso(arg, msg, ut)

    if cmd == "stato" and (msg.get("reply_to_message") or (arg and bersaglio(msg, arg, ut)[0])):
        id_, resto = bersaglio(msg, arg, ut)
        if not id_:
            return "Non riesco a capire di quale asta si tratta (forse è già chiusa e non è più in dashboard)."
        voluto = (resto or "").strip().lower()
        if voluto:
            scelto = next((k for k, v in U.STATI.items() if v.lower().startswith(voluto) or k.startswith(voluto)), None)
            if voluto in ("togli", "nessuno", "0", "-"):
                ut.imposta_stato(id_, None)
                return f"Stato tolto: {e(titolo_asta(id_, ut))}"
            if not scelto:
                return "Stati possibili: " + ", ".join(U.STATI.values()) + " (oppure «togli»)."
            ut.imposta_stato(id_, scelto)
            return f"📋 <b>{e(U.STATI[scelto])}</b>: {e(titolo_asta(id_, ut))}"
        attuale = ut.stato(id_)
        tg("sendMessage", chat_id=CHAT, parse_mode="HTML", disable_web_page_preview="true",
           text=f"📋 <b>{e(titolo_asta(id_, ut))}</b>\nStato attuale: {e(U.STATI.get(attuale, 'nessuno'))}",
           reply_markup=tastiera({}, id_, ut.segue(id_), attuale, menu=True))
        return ""

    if cmd == "nota":
        id_, testo = bersaglio(msg, arg, ut)
        if not id_:
            return "Rispondi a un avviso con /nota testo, oppure /nota 2 testo (numero di /seguite)."
        if not testo:
            attuale = ut.nota(id_)
            return (f"📝 Nota su {e(titolo_asta(id_, ut))}:\n{e(attuale)}\n\nPer cambiarla: /nota nuovo testo · per toglierla: /nota -"
                    if attuale else "Nessuna nota. Scrivi /nota seguito dal testo.")
        if testo.strip() in ("-", "togli", "cancella"):
            ut.imposta_nota(id_, "")
            return f"Nota tolta: {e(titolo_asta(id_, ut))}"
        ut.imposta_nota(id_, testo)
        return f"📝 Nota salvata su <b>{e(titolo_asta(id_, ut))}</b> (la vedi anche in dashboard e nei promemoria)."

    if cmd == "max":
        id_, testo = bersaglio(msg, arg, ut)
        if not id_:
            return "Rispondi a un avviso con /max 12000, oppure /max 2 12000 (numero di /seguite). /max 0 lo toglie."
        if not testo:
            mx = ut.massimo(id_)
            return f"Offerta massima su {e(titolo_asta(id_, ut))}: {e(euro(mx)) if mx else 'non impostata'}"
        try:
            n = leggi_importo(testo)
        except ValueError:
            return "Scrivi un numero, per esempio /max 12000 (0 = togli)."
        ut.imposta_max(id_, n or None)
        return (f"💶 Offerta massima {e(euro(n))} su <b>{e(titolo_asta(id_, ut))}</b>" if n
                else f"Offerta massima tolta: {e(titolo_asta(id_, ut))}")

    if cmd == "conferme":
        v = (arg or "").strip().lower()
        if v not in ("on", "off", "si", "sì", "no"):
            ora = imp.get("conferme_dashboard")
            return ("Conferme dalla dashboard: " + ("<b>attive</b>" if ora is not False else "<b>spente</b>") +
                    "\nScrivi /conferme on oppure /conferme off.")
        imp.set("conferme_dashboard", v in ("on", "si", "sì"))
        return "Conferme dalla dashboard " + ("attivate." if v in ("on", "si", "sì") else "spente.")

    if cmd in ("start", "aiuto", "help"):
        return "<b>Comandi del monitor aste</b>\n" + "\n".join(f"/{c} – {e(d)}" for c, d in COMANDI) + \
               "\n\nLe modifiche valgono dal prossimo controllo dei portali (o subito con /aggiorna)."

    if cmd in ("stato", "info"):
        righe = []
        try:
            d = dati_dashboard() if DATI_URL else {}
            agg = extra.momento(d.get("aggiornato"))
            ore = (ora_italia() - agg).total_seconds() / 3600 if agg else None
            fa = "" if ore is None else f" ({round(ore * 60)} minuti fa)" if ore < 1.5 else f" ({round(ore)} ore fa)"
            righe.append(f"Ultimo controllo: <b>{e((d.get('aggiornato') or '?').replace('T', ' '))}</b>{fa}")
            if ore is not None and ore > 3:
                righe.append("⚠️ I controlli dovrebbero partire ogni ora: verifica il campanello su Cloudflare (worker/LEGGIMI.md). "
                             "Intanto /aggiorna ne avvia uno adesso.")
            righe.append(f"Aste in dashboard: <b>{sum(1 for a in d.get('aste', []) if not a.get('chiusa'))}</b>")
            coda = len((d.get("stato") or {}).get("coda_avvisi") or [])
            if coda:
                righe.append(f"Avvisi in coda per il prossimo controllo: <b>{coda}</b>")
            n_occ = sum(1 for a in d.get("aste", []) if a.get("occasione"))
            n_lis = sum(1 for a in d.get("aste", []) if a.get("lista"))
            righe.append(f"Occasioni: <b>{n_occ}</b> · nella tua lista: <b>{n_lis}</b>")
            for k, v in (d.get("fonti") or {}).items():
                righe.append(("🟢 " if v.get("ok") else "🔴 ") + e(k) + ("" if v.get("ok") else " – " + e(v.get("errore", ""))))
        except Exception:  # noqa: BLE001
            righe.append("Dati della dashboard non raggiungibili in questo momento.")
        righe.append("")
        righe.append("Avvisi: " + ("<b>in pausa</b>" if imp.get("avvisi_in_pausa") else "attivi"))
        righe.append(f"Voci in lista: {len(imp.get('lista') or [])} · parole chiave: {len(imp.get('parole_chiave') or [])}")
        occ = imp.get("occasioni") or {}
        righe.append(f"Occasione da {occ.get('punti_min', 2)} segnali · casa: {', '.join(occ.get('regioni_casa') or []) or '—'}")
        return "\n".join(righe)

    if cmd in ("affari", "affare"):
        try:
            d = dati_dashboard()
        except Exception:  # noqa: BLE001
            return "Dati della dashboard non raggiungibili in questo momento."
        trov = extra.classifica(d.get("aste", []), ora_italia(), arg)
        if not trov:
            return ("Nessun affare aperto" + (f" per «{e(arg)}»" if arg else "") + " in questo momento.\n"
                    "Prova /affari moto, /affari auto, /affari furgoni, /affari case, /affari vicino.")
        n = 10
        return (f"💰 <b>{len(trov)} affari aperti</b>" + (f" · {e(arg)}" if arg else "") + (f" (i primi {n})" if len(trov) > n else "") + "\n\n"
                + "\n".join(extra.riga_affare(a, euro, lambda t, k: t if len(t) <= k else t[:k].rsplit(" ", 1)[0] + "…") for a in trov[:n])
                + "\n\n<i>Il valore è una stima (±20%) su modello, anno e km: non vede danni e allestimento. La base sale con i rilanci.</i>")

    if cmd == "cerca":
        if not arg:
            return "Scrivi cosa cercare, per esempio: /cerca rolex"
        try:
            d = dati_dashboard()
        except Exception:  # noqa: BLE001
            return "Dati della dashboard non raggiungibili in questo momento."
        parole = arg.lower().split()
        adesso = ora_italia()

        def aperta(a):
            fine = extra.momento(a.get("scadenza"), fine_giornata=True)
            return not a.get("chiusa") and not extra.ritirata(a) and (not fine or fine > adesso)
        trov = [a for a in d.get("aste", []) if aperta(a) and
                all(p in " ".join(str(a.get(k) or "") for k in ("titolo", "descrizione", "citta", "provincia", "regione")).lower() for p in parole)]
        trov.sort(key=lambda a: extra.limite(a) or "9999")
        if not trov:
            return f"Nessuna asta attiva con «{e(arg)}»."
        out = [f"<b>{len(trov)}</b> aste con «{e(arg)}» (le prime 8 per chiusura):"]
        for a in trov[:8]:
            g = next((p for p in a.get("portali") or [] if p.get("tipo") == "V" and not p.get("generico")), None)
            prezzo = euro(a["prezzo_base"]) if a.get("prezzo_base") else (f"ribasso {a['ribasso_pct']}%" if a.get("ribasso_pct") else "prezzo nella scheda")
            out.append(f"\n• <a href=\"{e(g['url'] if g else a['url'])}\">{e(a['titolo'][:90])}</a>\n  {e(prezzo)} · {e(quando_chiude(a))} · {e(a.get('citta') or a.get('regione') or '')}")
        return "\n".join(out)

    if cmd == "lista":
        lista = imp.get("lista") or []
        if not lista:
            return "La lista è vuota. Aggiungi con /aggiungi Nome | parole | prezzo | regioni"
        return "<b>La tua lista</b>\n\n" + "\n".join(voce_txt(i + 1, v) for i, v in enumerate(lista)) + \
               "\n\nModifica con /prezzo, /zona, /togli e il numero della voce."

    if cmd == "aggiungi":
        parti = [p.strip() for p in arg.split("|")]
        if not parti or not parti[0]:
            return ("Formato: /aggiungi Nome | parole separate da virgola | prezzo massimo | regioni\n"
                    "Esempio: /aggiungi Seiko SKX | skx007, skx009, skx 007 | 350 | \n"
                    "Solo il nome è obbligatorio: se non scrivi parole, uso il nome.")
        nome = parti[0]
        parole = lista_parole(parti[1]) if len(parti) > 1 and parti[1] else [nome]
        voce = {"nome": nome, "parole": parole}
        if len(parti) > 2 and parti[2]:
            try:
                voce["prezzo_max"] = leggi_importo(parti[2])
            except ValueError:
                return "Il prezzo massimo deve essere un numero, per esempio 5000."
        if len(parti) > 3 and parti[3]:
            voce["regioni"] = lista_parole(parti[3])
        lista = imp.get("lista") or []
        if trova_voce(lista, nome) is not None and lista[trova_voce(lista, nome)]["nome"].lower() == nome.lower():
            return f"«{e(nome)}» è già nella lista. Usa /prezzo o /zona per modificarla."
        lista.append(voce)
        imp.set("lista", lista)
        return "Aggiunta alla lista:\n" + voce_txt(len(lista), voce)

    if cmd == "togli":
        lista = imp.get("lista") or []
        i = trova_voce(lista, arg)
        if i is None:
            return "Non trovo quella voce. Scrivi /lista per vedere i numeri."
        v = lista.pop(i)
        imp.set("lista", lista)
        return f"Tolta dalla lista: <b>{e(v['nome'])}</b>"

    if cmd in ("prezzo", "zona"):
        lista = imp.get("lista") or []
        i, val = separa_voce(lista, arg)
        if i is None:
            return f"Non trovo quella voce. Formato: /{cmd} numero_voce valore (scrivi /lista per i numeri)."
        if cmd == "prezzo":
            try:
                n = leggi_importo(val) if val else 0
            except ValueError:
                return "Il prezzo deve essere un numero, per esempio /prezzo 3 5000 (0 = nessun limite)."
            if n:
                lista[i]["prezzo_max"] = n
            else:
                lista[i].pop("prezzo_max", None)
        else:
            reg = lista_parole(val)
            if reg:
                lista[i]["regioni"] = reg
            else:
                lista[i].pop("regioni", None)
        imp.set("lista", lista)
        return "Aggiornata:\n" + voce_txt(i + 1, lista[i])

    if cmd == "parole":
        p = imp.get("parole_chiave") or []
        return "<b>Parole chiave</b> (" + str(len(p)) + ")\n" + e(", ".join(p)) + "\n\nAggiungi con /parola, togli con /toglparola."

    if cmd in ("parola", "toglparola", "escludi", "includi"):
        chiave = "parole_chiave" if cmd in ("parola", "toglparola") else "parole_escluse"
        nuove = lista_parole(arg)
        if not nuove:
            return f"Scrivi le parole dopo il comando, separate da virgola: /{cmd} omega, tudor"
        cur = imp.get(chiave) or []
        low = [x.lower() for x in cur]
        if cmd in ("parola", "escludi"):
            agg = [w for w in nuove if w.lower() not in low]
            cur += agg
            imp.set(chiave, cur)
            fatto = "Aggiunte" if cmd == "parola" else "Ora escludo"
            return f"{fatto}: {e(', '.join(agg)) or 'nessuna (c’erano già)'}"
        tolte = [w for w in nuove if w.lower() in low]
        cur = [x for x in cur if x.lower() not in {w.lower() for w in nuove}]
        imp.set(chiave, cur)
        return f"Tolte: {e(', '.join(tolte)) or 'nessuna (non c’erano)'}"

    if cmd == "raggio":
        if not (arg or "").strip().isdigit():
            return "Scrivi i km, per esempio /raggio 80"
        occ = imp.get("occasioni") or {}
        occ["raggio_casa_km"] = int(arg.strip())
        imp.set("occasioni", occ)
        return f"Ora «vicino a casa» vuol dire entro <b>{occ['raggio_casa_km']} km</b>."

    if cmd == "modalita":
        v = (arg or "").strip().lower()
        if v not in ("subito", "riepilogo"):
            return ("Scrivi /modalita subito (ogni lotto nuovo ti arriva appena esce) oppure "
                    "/modalita riepilogo (subito solo la tua lista, il resto nel riepilogo del mattino).")
        imp.set("avvisi_modalita", v)
        return "Avvisi: " + ("subito, appena esce un lotto." if v == "subito" else "subito solo la tua lista, il resto nel riepilogo del mattino.")

    if cmd in ("casa", "punti"):
        occ = imp.get("occasioni") or {}
        if cmd == "casa":
            occ["regioni_casa"] = lista_parole(arg)
            imp.set("occasioni", occ)
            return "Regioni vicino a casa: " + (e(", ".join(occ["regioni_casa"])) or "nessuna")
        if not (arg or "").strip().isdigit():
            return "Scrivi un numero, per esempio /punti 3"
        occ["punti_min"] = int(arg.strip())
        imp.set("occasioni", occ)
        return f"Ora un lotto è un'Occasione con almeno <b>{occ['punti_min']}</b> segnali."

    if cmd in ("fonti", "fonte"):
        # le fonti nuove di config.yaml si vedono anche se avevi già salvato un elenco tuo
        fonti = {**((getattr(imp, "base", None) or {}).get("fonti") or {}), **(imp.get("fonti") or {})}
        if cmd == "fonti" or not arg:
            return "<b>Fonti</b>\n" + "\n".join(("🟢 " if v else "⚪ ") + e(k) for k, v in fonti.items()) + \
                   "\n\nAccendi o spegni con /fonte nome on oppure off"
        m = re.match(r"\s*(.+?)\s+(on|off|si|sì|no|accesa|spenta)\s*$", arg, re.I)
        if not m:
            return "Formato: /fonte demanio off"
        nome = m.group(1).lower().replace(" ", "_")
        if nome not in fonti:
            return "Fonte sconosciuta. Quelle disponibili: " + e(", ".join(fonti))
        fonti[nome] = m.group(2).lower() in ("on", "si", "sì", "accesa")
        imp.set("fonti", fonti)
        return f"{e(nome)}: {'accesa' if fonti[nome] else 'spenta'}"

    if cmd == "pausa":
        imp.set("avvisi_in_pausa", True)
        return "Avvisi in pausa. La dashboard continua ad aggiornarsi. /riprendi per riattivarli."
    if cmd == "riprendi":
        imp.set("avvisi_in_pausa", False)
        return "Avvisi riattivati."

    if cmd == "aggiorna":
        flag["aggiorna"] = True
        return "Avvio un controllo dei portali adesso: ci vogliono alcuni minuti."

    if cmd == "riparti":
        if arg.strip().lower() not in ("si", "sì", "ok", "conferma"):
            return ("🔄 <b>Ripartenza da zero</b>\n"
                    "Svuoto la dashboard e ricarico tutte le aste aperte con i filtri attuali. Il primo giro non manda avvisi "
                    "(solo un riepilogo), al secondo arrivano i lotti della tua lista, poi solo le aste nuove.\n"
                    "Stelle, stati e note che hai messo nella dashboard restano.\n\n"
                    "Per confermare scrivi: <code>/riparti si</code>")
        imp.set("ripartenza", dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        flag["aggiorna"] = True
        return "🔄 Ok, riparto da zero. Il giro parte adesso: tra qualche minuto ti arriva il riepilogo."
    if cmd == "reset":
        if imp.cifrato:
            return ("Le impostazioni sono cifrate: per riportarle a una versione precedente usa "
                    "«Apri impostazioni.bat» sul PC, modifica privato.yaml e poi «Cifra impostazioni.bat».")
        if not imp.pref:
            return "Stai già usando le impostazioni di config.yaml."
        imp.pref = {}
        imp.cambiato = True
        return "Fatto: tutte le modifiche fatte dal bot sono state tolte, valgono di nuovo quelle di config.yaml."

    return "Comando sconosciuto. Scrivi /aiuto per l'elenco."


def ora_italia() -> dt.datetime:
    """Ora italiana senza fuso (come le date delle aste), ora legale compresa."""
    return extra.ora_italia()


def quando_chiude(a: dict) -> str:
    """"offerte entro 22/02 ore 12:00 · vendita 23/02 ore 09:00", oppure solo la vendita."""
    lim, sc = extra.limite(a), a.get("scadenza")
    if lim and lim == a.get("termine"):
        return f"offerte entro {extra.data_breve(lim)} · vendita {extra.data_breve(sc)}"
    return "vendita " + (extra.data_breve(sc) if sc else "in data da verificare")


def elenco_esiti() -> list:
    """Schede degli esiti (dallo stato del monitor) delle aste seguite già chiuse, le più recenti prima."""
    reg = (dash().get("stato") or {}).get("esiti") or {}
    ora = ora_italia()
    out = [(k, r) for k, r in reg.items() if (esiti.fine_gara(r.get("scadenza")) or ora) <= ora]
    return sorted(out, key=lambda kr: kr[1].get("scadenza") or "", reverse=True)


def esito_adesso(arg: str, msg: dict, ut: "Utente") -> str:
    """/esito: legge SUBITO la pagina del gestore (senza aspettare il giro del monitor) e risponde."""
    reg = (dash().get("stato") or {}).get("esiti") or {}
    id_ = None
    if msg.get("reply_to_message"):
        id_ = id_da_messaggio(msg["reply_to_message"])
    else:
        primo = (arg or "").strip().split(" ")[0]
        chiuse = elenco_esiti()
        if primo.isdigit() and len(primo) <= 3 and 1 <= int(primo) <= len(chiuse):
            id_ = chiuse[int(primo) - 1][0]
        elif primo:
            id_ = id_da_testo(primo) or next((c for c in (primo, f"pvp-{primo}") if c in reg), None)
    if not id_:
        return ("Di quale asta? Rispondi a un avviso con /esito, oppure /esito 2 (numero di /esiti) "
                "o /esito 4600001 (numero PVP).")
    id_ = ut.r(id_)
    a = next((x for x in dash().get("aste", []) if x["id"] == id_), None)
    rec = dict(reg.get(id_) or {})
    if a:
        rec.update(titolo=a.get("titolo"), url=a.get("url"), prezzo_base=a.get("prezzo_base"),
                   stima=a.get("stima") or rec.get("stima"), scadenza=a.get("scadenza") or rec.get("scadenza"))
        rec["pagine"] = esiti.pagine_esito(a) or rec.get("pagine")
    titolo = e(titolo_asta(id_, ut) if not rec.get("titolo") else rec["titolo"][:80])
    fine = esiti.fine_gara(rec.get("scadenza"))
    if fine and fine > ora_italia():
        return f"⏳ <b>{titolo}</b>\nChiude il {e(esiti._data_it(rec['scadenza']))}: l'esito arriva dopo la gara."
    if not rec.get("pagine"):
        return (f"<b>{titolo}</b>\nNon conosco una pagina del gestore con l'esito di quest'asta "
                "(il gestore non indica il link all'inserzione): controlla la scheda sul portale.")
    trovato, pagina, errori = esiti.controlla_pagine(rec["pagine"])
    if trovato and trovato["stato"] in ("aggiudicata", "deserta", "sospesa"):
        rec["esito"] = {**trovato, "pagina": pagina, "sito": esiti.dominio(pagina), "rilevato": esiti._iso(ora_italia())}
        testo, kb = esiti.messaggio(id_, rec, ut.vista, euro)
        tg("sendMessage", chat_id=CHAT, text=testo, parse_mode="HTML", disable_web_page_preview="true", reply_markup=kb)
        return ""
    lette = ", ".join(sorted({esiti.dominio(u) for u in rec["pagine"]}))
    righe = [f"⏳ <b>{titolo}</b>", f"Sul portale ({e(lette)}) l'esito non c'è ancora."]
    if errori:
        righe.append("⚠️ Non ho potuto leggere: " + e("; ".join(errori)))
    righe.append("Il monitor continua a controllare da solo e ti scrive appena compare." if id_ in reg
                 else "Se segui l'asta, il monitor la controlla da solo dopo la chiusura e ti scrive appena compare.")
    return "\n".join(righe)


def output(k, v):
    f = os.environ.get("GITHUB_OUTPUT")
    if f:
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(f"{k}={v}\n")
    print(f"{k}={v}")


def tocco(cb: dict, ut: "Utente"):
    """Un pulsante sotto un avviso: ☆ Segui / ★ Seguita, 📋 Stato (menu), stati, Indietro.
    Torna (callback, chat, messaggio, id, testo) se c'è qualcosa da salvare, altrimenti None."""
    msg = cb.get("message") or {}
    chat = str((msg.get("chat") or {}).get("id") or (cb.get("from") or {}).get("id"))
    if chat not in CHATS:
        return None
    dato = cb.get("data") or ""
    azione, id_, valore = leggi_callback(dato)
    id_ = ut.r(id_)
    ricorda_messaggio(id_, msg)
    if not id_:
        tg("answerCallbackQuery", callback_query_id=cb["id"], text="Asta non trovata (forse è già chiusa).")
        return None
    if azione in ("menu", "indietro"):
        # solo la tastiera cambia: nessun dato da salvare, risposta subito
        tg("answerCallbackQuery", callback_query_id=cb["id"])
        if msg.get("message_id"):
            tg("editMessageReplyMarkup", chat_id=chat, message_id=msg["message_id"],
               reply_markup=tastiera(msg, id_, ut.segue(id_), ut.stato(id_), menu=azione == "menu"))
        return None
    if azione == "segui":
        on = intento_callback(dato, msg) if dato[:2] in ("s:", "h:") else bool(valore)
        ut.segui(id_, on)
        testo = "⭐ La segui" if on else "Non la segui più"
    else:                                   # stato (valore = nome dello stato o None)
        ut.imposta_stato(id_, valore)
        testo = ("📋 " + U.STATI[valore]) if valore else "Stato tolto"
    return cb, chat, msg, id_, testo


def elabora(upd: list, flag: dict, ts: int | None = None):
    """Esegue un blocco di aggiornamenti Telegram e salva. Torna solo se il salvataggio è riuscito."""
    global CHAT
    imp = Impostazioni()
    ut = Utente()
    ut.ts = ts
    pulsanti = []       # (callback, chat, msg, id_, testo): la risposta definitiva parte dopo il salvataggio
    for u in upd:
        if u.get("callback_query"):
            try:
                fatto = tocco(u["callback_query"], ut)
                if fatto:
                    pulsanti.append(fatto)
            except Exception as ex:  # noqa: BLE001
                # un tocco che non si riesce a leggere si salta: prima avrebbe bloccato tutti i comandi successivi
                print("Pulsante non elaborato:", type(ex).__name__)
            continue
        msg = u.get("message") or {}
        mittente = str((msg.get("chat") or {}).get("id"))
        if mittente not in CHATS:
            continue  # messaggi da chat non autorizzate: ignorati
        CHAT = mittente
        testo = (msg.get("text") or "").strip()
        m = re.match(r"^/([A-Za-zàèéìòù_]+)(?:@\w+)?\s*(.*)$", testo, re.S)
        if not m and msg.get("reply_to_message") and testo.lower() in ("segui", "smetti", "⭐", "★"):
            m = re.match(r"(\w+)()", "smetti" if testo.lower() == "smetti" else "segui")
        if not m and msg.get("reply_to_message") and re.match(r"^nota\s*:", testo, re.I):
            m = re.match(r"^(nota)\s*:\s*(.*)$", testo, re.I | re.S)
        if not m:
            rispondi("Usa i comandi: scrivi /aiuto per l'elenco.")
            continue
        prima = imp.cambiato
        imp.cambiato = False
        try:
            risposta = esegui(m.group(1).lower(), m.group(2).strip(), imp, flag, ut, msg)
        except Exception as ex:  # noqa: BLE001
            risposta = "Errore nell'eseguire il comando: " + e(ex)
        if risposta:
            rispondi(risposta)
        if imp.cambiato:
            chi = (msg.get("from") or {}).get("first_name") or mittente
            for altro in CHATS:
                if altro != mittente:
                    tg("sendMessage", chat_id=altro, parse_mode="HTML",
                       text=f"ℹ️ <b>{e(chi)}</b> ha cambiato le impostazioni: <code>{e(testo[:200])}</code>")
        imp.cambiato = imp.cambiato or prima

    # --- salvataggio (prima di dire "fatto" ai pulsanti e di segnare i messaggi come letti)
    try:
        if imp.salva():
            flag["aggiorna"] = True
    except Conflitto:
        rispondi("⚠️ Le impostazioni sono state cambiate altrove nello stesso momento (dal PC?): "
                 "la tua ultima modifica non è stata salvata. Ripeti il comando.")
    ut.salva()          # se fallisce solleva: i messaggi NON vengono segnati come letti e verranno rielaborati

    if ts:
        return          # il Worker ha già risposto e aggiornato la tastiera: rifarlo adesso chiuderebbe un menu aperto nel frattempo
    for cb, chat, msg, id_, testo in pulsanti:
        tg("answerCallbackQuery", callback_query_id=cb["id"], text=testo)
        if msg.get("message_id"):
            # tastiera compatta con i valori DOPO il salvataggio (quelli finali, anche se la dashboard ha scritto)
            tg("editMessageReplyMarkup", chat_id=chat, message_id=msg["message_id"],
               reply_markup=tastiera(msg, id_, ut.segue(id_), ut.stato(id_)))


def leggi_aggiornamenti(offset=None, attesa=0) -> list:
    dati = {"timeout": attesa, "allowed_updates": json.dumps(["message", "callback_query"])}
    if offset:
        dati["offset"] = offset
    try:
        r = requests.post(f"{API}/getUpdates", data=dati, timeout=attesa + 15).json()
    except (requests.RequestException, ValueError):
        return []
    if not r.get("ok"):
        # 409 = un'altra richiesta getUpdates in corso (es. il Worker che controlla): si riprova al giro dopo
        print("getUpdates:", r.get("error_code"), r.get("description"))
        time.sleep(2)
        return []
    return r.get("result") or []


def tocco_dal_worker() -> dict | None:
    """Il tocco o il messaggio che il Worker passa avviando questo workflow (input "update", cifrato con una chiave ricavata dal token).
    Si legge dal file dell'evento e non da una variabile, così non compare nei log pubblici."""
    f = os.environ.get("GITHUB_EVENT_PATH", "")
    try:
        grezzo = ((json.loads(Path(f).read_text(encoding="utf-8")) or {}).get("inputs") or {}).get("update") if f else None
        if not grezzo:
            return None
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        d = base64.b64decode(grezzo)
        u = json.loads(AESGCM(hashlib.sha256(("tocco:" + TOKEN).encode()).digest()).decrypt(d[:12], d[12:], None))
        return u if isinstance(u, dict) else None
    except Exception:  # noqa: BLE001 - mai il contenuto nei log: sono pubblici
        print("Tocco dal Worker illeggibile (il Worker usa il token attuale del bot?)")
        return None


def webhook_attivo() -> str:
    """"" = i messaggi li legge questo giro. "ok" = arrivano al Worker e il Worker funziona.
    Altrimenti l'indirizzo del Worker guasto: va staccato, si legge la coda da qui e poi si ricollega."""
    w = tg("getWebhookInfo").get("result") or {}
    if not w.get("url"):
        return ""
    guasto = w.get("pending_update_count") and time.time() - (w.get("last_error_date") or 0) < 1800
    return w["url"] if guasto else "ok"


def ricollega(url: str):
    """Rimette il webhook com'era, con lo stesso segreto calcolato dal Worker."""
    tg("setWebhook", url=url, secret_token=hashlib.sha256(("webhook:" + TOKEN).encode()).hexdigest(),
       allowed_updates=json.dumps(["message", "callback_query"]), max_connections=10)


def main():
    if not TOKEN or not CHATS:
        print("TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID mancanti")
        sys.exit(0)
    u = tocco_dal_worker()
    if u:
        flag = {"aggiorna": False}
        ts = u.pop("_ts", None)
        elabora([u], flag, int(ts) if isinstance(ts, (int, float)) and ts > 0 else None)
        if flag["aggiorna"]:
            rilancia_monitor()
        return
    web = webhook_attivo()
    if web == "ok":
        if monitor_fermo():
            rilancia_monitor()
        print("I messaggi arrivano al Worker: niente da leggere")
        return
    if web:
        print("Il Worker non riceve i messaggi: li leggo da qui")
        tg("deleteWebhook", drop_pending_updates="false")
        try:
            ascolta()
        finally:
            ricollega(web)
        return
    ascolta()


def ascolta():
    flag = {"aggiorna": monitor_fermo()}     # seconda sicurezza, oltre al campanello su Cloudflare
    if flag["aggiorna"]:
        rilancia_monitor()
        flag["aggiorna"] = False
    fine = time.time() + FINESTRA
    offset, comandi_ok, giri = None, False, 0
    while True:
        attesa = 0 if giri == 0 else max(0, min(25, int(fine - time.time())))
        upd = leggi_aggiornamenti(offset, attesa)
        giri += 1
        if upd:
            if not comandi_ok:   # menù dei comandi (una volta ogni tanto non fa male)
                tg("setMyCommands", commands=json.dumps([{"command": c, "description": d[:250]} for c, d in COMANDI]))
                comandi_ok = True
            elabora(upd, flag)
            # salvataggio riuscito: la prossima getUpdates con questo offset li segna come letti
            offset = upd[-1]["update_id"] + 1
            if flag["aggiorna"]:
                rilancia_monitor()
                flag["aggiorna"] = False
        if time.time() >= fine:
            break
    if offset:   # conferma finale a Telegram: questi aggiornamenti non torneranno più
        tg("getUpdates", offset=offset, timeout=0, limit=1)


if __name__ == "__main__":
    main()
