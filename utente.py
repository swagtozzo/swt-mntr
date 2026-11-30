"""
Monitor Aste — dati dell'utente (utente.enc): stelle, stati di lavoro, note, offerta massima, scheda.

Un'unica implementazione condivisa da bot.py, monitor.py ed extra.py, con le stesse regole della
dashboard (docs/index.html, funzioni unisciRemoto / componiUscita):

  {"_v": 2,
   "fav":    {id: {"v": bool, "ts": ms, "da": "dash"|"bot"}},
   "stati":  {id: {"s": "valutare"|"sopralluogo"|"offerta"|"vinta"|"scartata"|None, "ts", "da"}},
   "note":   {id: {"t": str, "ts", "da"}},
   "max":    {id: {"n": euro|None, "ts", "da"}},
   "scheda": {id: {"t": titolo, "f": fonte, "u": link, "sc": scadenza, "ts", "da"}},
   ...qualsiasi altra sezione: conservata così com'è}

Merge per SEZIONE + ID: vince il ts più alto, a parità il valore remoto; ts mancante o 0 = 1.
Le voci vuote (v:false, s:null, t:"", n:null) sono cancellazioni e restano nel file.
La cifratura è quella di cifra.py (AES-256-GCM, PBKDF2-SHA256), invariata.
"""
from __future__ import annotations

import base64
import copy
import json
import os
import time

import requests

from cifra import cifra, decifra, e_cifrato

NOME = "utente.enc"
SEZIONI = ("fav", "stati", "note", "max", "scheda")
SEGUITE = {"valutare", "sopralluogo", "offerta"}
STATI = {"valutare": "Da valutare", "sopralluogo": "Sopralluogo", "offerta": "Offerta fatta",
         "vinta": "Vinta", "scartata": "Scartata"}
# codici di una lettera per i pulsanti Telegram (callback_data al massimo 64 byte)
CODICI = {"v": "valutare", "s": "sopralluogo", "o": "offerta", "w": "vinta", "x": "scartata", "0": None}
CODICE_DI = {v: k for k, v in CODICI.items()}


class Conflitto(Exception):
    """Su GitHub c'è una versione diversa da quella letta (sha cambiato)."""


# ---------------------------------------------------------------- regole

def ts_di(x) -> int:
    try:
        n = int((x or {}).get("ts") or 0) if isinstance(x, dict) else 0
    except (TypeError, ValueError):
        n = 0
    return n if n > 0 else 1


def vuoto() -> dict:
    return {"fav": {}, "stati": {}, "note": {}}


def unisci(remoto: dict | None, locale: dict | None) -> dict:
    """Parte dal remoto e ci applica le voci locali più recenti, sezione per sezione e ID per ID.
    I campi sconosciuti di una voce remota restano anche quando la voce locale vince."""
    out = copy.deepcopy(remoto) if isinstance(remoto, dict) else {}
    for sez, voci in (locale or {}).items():
        if sez.startswith("_") or not isinstance(voci, dict):
            continue
        dest = out.get(sez)
        if not isinstance(dest, dict):
            dest = out[sez] = {}
        for id_, x in voci.items():
            if not isinstance(x, dict):
                continue
            prima = dest.get(id_)
            if isinstance(prima, dict) and ts_di(x) <= ts_di(prima):
                continue            # il remoto è più recente o uguale: vince il remoto
            dest[id_] = {**(prima if isinstance(prima, dict) else {}), **x}
    for sez in ("fav", "stati", "note"):
        out.setdefault(sez, {})
    out["_v"] = max(int(out.get("_v") or 0), 2) if str(out.get("_v") or 0).isdigit() else 2
    return out


def stella(dati: dict, id_: str) -> bool:
    v = (dati.get("fav") or {}).get(id_)
    return bool(v.get("v")) if isinstance(v, dict) else bool(v)


def stato(dati: dict, id_: str):
    v = (dati.get("stati") or {}).get(id_)
    return v.get("s") if isinstance(v, dict) else None


def nota(dati: dict, id_: str) -> str:
    v = (dati.get("note") or {}).get(id_)
    return (v.get("t") or "") if isinstance(v, dict) else ""


def massimo(dati: dict, id_: str):
    v = (dati.get("max") or {}).get(id_)
    return v.get("n") if isinstance(v, dict) else None


def seguita(dati: dict, id_: str) -> bool:
    """Regola unica: stella accesa, oppure stato Da valutare / Sopralluogo / Offerta fatta."""
    return stella(dati, id_) or stato(dati, id_) in SEGUITE


def seguite(dati: dict) -> set:
    dati = dati or {}
    ids = set(dati.get("fav") or {}) | set(dati.get("stati") or {})
    return {i for i in ids if seguita(dati, i)}


def elenco_seguite(dati: dict) -> list:
    """Le seguite in ordine stabile: dalla più vecchia alla più recente (stella o stato)."""
    def quando(i):
        return max(ts_di((dati.get("fav") or {}).get(i)), ts_di((dati.get("stati") or {}).get(i)))
    return sorted(seguite(dati), key=lambda i: (quando(i), i))


def risolvi(id_: str, alias: dict | None, salti: int = 3) -> str:
    """Segue gli alias (lotto riconosciuto come doppione di un altro) fino a `salti` passaggi."""
    alias = alias or {}
    visti = {id_}
    for _ in range(salti):
        nuovo = alias.get(id_)
        if not nuovo or nuovo in visti:
            break
        visti.add(nuovo)
        id_ = nuovo
    return id_


def rimappa(dati: dict | None, alias: dict | None) -> dict:
    """Vista di utente.enc con gli ID risolti tramite gli alias: una stella, uno stato, una nota o un
    massimo messi su un lotto poi riconosciuto come doppione valgono per il lotto PVP che lo sostituisce.
    Se entrambi gli ID hanno una voce, vince il ts più alto. Il file vero non viene toccato."""
    out = copy.deepcopy(dati) if isinstance(dati, dict) else vuoto()
    if not alias:
        return out
    for sez, voci in list(out.items()):
        if sez.startswith("_") or not isinstance(voci, dict):
            continue
        nuove = {}
        for id_, x in voci.items():
            r = risolvi(id_, alias)
            prima = nuove.get(r)
            if prima is None or (isinstance(x, dict) and isinstance(prima, dict) and ts_di(x) > ts_di(prima)):
                nuove[r] = x
        out[sez] = nuove
    return out


def voce(dati: dict, sez: str, id_: str, valori: dict, da: str) -> dict:
    """Voce nuova con ts monotono: più recente sia dell'orologio sia della voce attuale."""
    prima = (dati.get(sez) or {}).get(id_)
    ts = max(int(time.time() * 1000), ts_di(prima) + 1 if isinstance(prima, dict) else 0)
    return {**valori, "ts": ts, "da": da}


# ---------------------------------------------------------------- pulsanti Telegram (bot e monitor)

def dato_cb(corto: str, lungo: str, id_: str) -> str:
    """callback_data entro i 64 byte di Telegram: "<corto><id>" oppure "<lungo><sha1 20 caratteri>"."""
    import hashlib
    d = corto + id_
    return d if len(d.encode()) <= 64 else lungo + hashlib.sha1(id_.encode()).hexdigest()[:20]


def bottone_stato(id_: str, stato_nome, etichetta: str) -> dict:
    cod = CODICE_DI.get(stato_nome, "0")
    return {"text": etichetta, "callback_data": dato_cb(f"t:{cod}:", f"T:{cod}:", id_)}


def tastiera_lotto(id_: str, segue: bool, stato_attuale=None, link: str | None = None,
                   nome_link: str = "Apri la scheda", rapidi: list | None = None) -> str:
    """Tastiera di un messaggio sul lotto (avvisi del monitor e conferme):
    [link] / [pulsanti rapidi di stato] / [☆ Segui | ★ Seguita] [📋 Stato].
    `rapidi` = [(stato, etichetta), ...]. Ogni pulsante IMPOSTA un valore (mai "inverti"): il bot li gestisce."""
    righe = []
    if link and link.startswith("http"):
        righe.append([{"text": nome_link, "url": link}])
    if rapidi:
        righe.append([bottone_stato(id_, st, et) for st, et in rapidi])
    segui = ({"text": "★ Seguita", "callback_data": dato_cb("u:", "k:", id_)} if segue
             else {"text": "☆ Segui", "callback_data": dato_cb("s:", "h:", id_)})
    righe.append([segui, {"text": "📋 " + (STATI.get(stato_attuale) or "Stato"), "callback_data": dato_cb("m:", "M:", id_)}])
    return json.dumps({"inline_keyboard": righe})


# ---------------------------------------------------------------- file: cifratura

def apri(testo: str | None, chiave: str) -> dict:
    if not testo:
        return vuoto()
    return decifra(testo, chiave) if (chiave and e_cifrato(testo)) else json.loads(testo)


def chiudi(dati: dict, chiave: str) -> str:
    return cifra(dati, chiave) if chiave else json.dumps(dati, ensure_ascii=False)


# ---------------------------------------------------------------- file: GitHub API con controllo sha

class Archivio:
    """utente.enc su GitHub (API Contents). Senza token lavora sul file locale (prove sul PC)."""

    def __init__(self, chiave: str, token: str = "", repo: str = "", ramo: str = "main", cartella=None):
        self.chiave, self.token, self.repo, self.ramo = chiave, token, repo, ramo or "main"
        self.cartella = cartella

    def _gh(self, metodo, **kw):
        return requests.request(metodo, f"https://api.github.com/repos/{self.repo}/contents/{NOME}", timeout=30,
                                headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                                         "X-GitHub-Api-Version": "2022-11-28"}, **kw)

    @property
    def remoto(self) -> bool:
        return bool(self.token and self.repo)

    def leggi(self):
        """(dati, sha) della versione attuale. sha None se il file non esiste."""
        if self.remoto:
            r = self._gh("GET", params={"ref": self.ramo, "t": int(time.time())})
            if r.status_code == 404:
                return vuoto(), None
            r.raise_for_status()
            j = r.json()
            return apri(base64.b64decode(j["content"]).decode("utf-8"), self.chiave), j["sha"]
        f = self._file()
        return (apri(f.read_text(encoding="utf-8"), self.chiave), None) if f.exists() else (vuoto(), None)

    def _scrivi(self, dati: dict, sha, messaggio: str):
        testo = chiudi(dati, self.chiave)
        if not self.remoto:
            self._file().write_text(testo, encoding="utf-8")
            return
        corpo = {"message": messaggio, "branch": self.ramo, "content": base64.b64encode(testo.encode()).decode(),
                 "committer": {"name": "monitor-aste-bot", "email": "41898282+github-actions[bot]@users.noreply.github.com"}}
        if sha:
            corpo["sha"] = sha
        r = self._gh("PUT", json=corpo)
        if r.status_code in (409, 422):
            raise Conflitto(NOME)
        r.raise_for_status()
        f = self._file()
        if f.parent.exists():
            f.write_text(testo, encoding="utf-8")     # copia locale allineata

    def _file(self):
        from pathlib import Path
        return Path(self.cartella or Path(__file__).resolve().parent) / NOME

    def salva(self, modifiche: dict, messaggio: str, tentativi: int = 6, attesa=time.sleep) -> dict:
        """Ciclo leggi → unisci → scrivi con sha. Se qualcuno ha scritto nel frattempo (409/422)
        rilegge e riprova, con attesa crescente. Torna il file come è stato salvato.
        Se le modifiche non cambiano nulla non scrive (nessun commit inutile)."""
        for i in range(tentativi):
            dati, sha = self.leggi()
            nuovi = unisci(dati, modifiche)
            if nuovi == dati and sha:
                return dati
            try:
                self._scrivi(nuovi, sha, messaggio)
                return nuovi
            except Conflitto:
                attesa(1 + i)
        raise Conflitto(f"{NOME}: {tentativi} conflitti di scrittura di fila")


def da_ambiente(chiave: str | None = None) -> Archivio:
    return Archivio(chiave if chiave is not None else os.environ.get("CHIAVE_DATI", "").strip(),
                    os.environ.get("GH_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", ""),
                    os.environ.get("GITHUB_REF_NAME") or "main")
