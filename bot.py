#!/usr/bin/env python3
"""
Monitor Aste — comandi Telegram.

Gira su GitHub Actions: dallo schedule (rete di sicurezza) e, appena arriva un messaggio o si
preme un pulsante, avviato subito dal Cloudflare Worker in worker/ (workflow_dispatch).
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

from cifra import cifra, decifra, e_cifrato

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
    """utente.enc: stelle, stati e note, nello stesso formato della dashboard ({"fav": {id: {"v", "ts"}}, ...})."""

    def __init__(self):
        self.dati = {"fav": {}, "stati": {}, "note": {}}
        self.cambiato = False
        self.mie = {}            # le stelle cambiate in questo giro: {id: {"v", "ts"}}
        t, self.sha = leggi_file(UTENTE.name)
        if t:
            self.dati = self._apri(t)

    @staticmethod
    def _apri(t):
        return decifra(t, CHIAVE) if (CHIAVE and e_cifrato(t)) else json.loads(t)

    def seguite(self) -> list:
        fav = [(k, v.get("ts", 0)) for k, v in (self.dati.get("fav") or {}).items() if isinstance(v, dict) and v.get("v")]
        return [k for k, _ in sorted(fav, key=lambda x: x[1])]

    def segue(self, id_) -> bool:
        v = (self.dati.get("fav") or {}).get(id_)
        return bool(v.get("v")) if isinstance(v, dict) else bool(v)

    def segui(self, id_, on=True):
        """Imposta (non inverte) lo stato: ripetere la stessa operazione non cambia il risultato."""
        x = {"v": bool(on), "ts": int(time.time() * 1000)}
        self.dati.setdefault("fav", {})[id_] = x
        self.mie[id_] = x
        self.cambiato = True

    def salva(self, tentativi: int = 6):
        """Unisce le mie stelle a quelle attuali su GitHub (vince la più recente, come la dashboard)
        e scrive con il controllo dello sha. Se nel frattempo qualcuno ha scritto, rilegge e riprova."""
        if not self.cambiato:
            return None
        for i in range(tentativi):
            if i:
                t, self.sha = leggi_file(UTENTE.name)
                self.dati = self._apri(t) if t else {"fav": {}, "stati": {}, "note": {}}
            fav = self.dati.setdefault("fav", {})
            for id_, x in self.mie.items():
                ora = fav.get(id_)
                if not isinstance(ora, dict) or int(ora.get("ts") or 0) <= x["ts"]:
                    fav[id_] = x
            testo = cifra(self.dati, CHIAVE) if CHIAVE else json.dumps(self.dati, ensure_ascii=False)
            try:
                scrivi_file(UTENTE.name, testo, self.sha, "Aste seguite aggiornate dal bot Telegram")
                self.cambiato, self.mie = False, {}
                return UTENTE.name
            except Conflitto:
                time.sleep(1 + i)
        raise RuntimeError("utente.enc: troppi conflitti di scrittura")


_DASH = {}


def dash() -> dict:
    if "d" not in _DASH:
        try:
            _DASH["d"] = dati_dashboard()
        except Exception:  # noqa: BLE001
            _DASH["d"] = {}
    return _DASH["d"]


def id_da_callback(dato: str):
    if dato[:2] in ("s:", "u:"):
        return dato[2:]
    if dato[:2] in ("h:", "k:"):
        for a in dash().get("aste", []):
            if hashlib.sha1(a["id"].encode()).hexdigest()[:20] == dato[2:]:
                return a["id"]
    return None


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


def id_da_messaggio(msg: dict):
    """L'asta di un avviso: dal pulsante "Segui" (avvisi nuovi) o dai link dei pulsanti (avvisi vecchi)."""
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


def titolo_asta(id_: str) -> str:
    a = next((a for a in dash().get("aste", []) if a["id"] == id_), None)
    if not a:
        return id_
    t = re.sub(r"\s+", " ", a.get("titolo") or id_)
    return t[:80] + ("…" if len(t) > 80 else "")


def tastiera_segui(msg: dict, id_: str, on: bool) -> str:
    """Stessi pulsanti dell'avviso; il pulsante "Segui" cambia etichetta e AZIONE (resta al suo posto):
    "★ Seguita" porta il comando "non seguire più", "☆ Segui" il comando "segui"."""
    from extra import dati_segui
    righe = copy.deepcopy(((msg.get("reply_markup") or {}).get("inline_keyboard")) or [[]])
    testo, dato = ("★ Seguita", dati_segui(id_, False)) if on else ("☆ Segui", dati_segui(id_, True))
    trovato = False
    for r in righe:
        for b in r:
            if b.get("callback_data"):
                b["text"], b["callback_data"], trovato = testo, dato, True
    if not trovato:
        righe[-1].append({"text": testo, "callback_data": dato})
    return json.dumps({"inline_keyboard": righe})


CATEGORIE = ["auto_moto", "immobili", "macchinari", "orologi_gioielli", "collezionismo", "tech", "moda_lusso", "sport_outdoor", "nautica", "arte"]
COMANDI = [
    ("dashboard", "Apri la dashboard (e la fisso in cima alla chat)"),
    ("seguite", "Le aste che segui"),
    ("segui", "Segui un'asta: rispondi a un avviso con /segui"),
    ("smetti", "Smetti di seguire: /smetti 2 (o rispondi a un avviso)"),
    ("aiuto", "Elenco dei comandi"),
    ("stato", "Ultimo controllo, fonti e impostazioni principali"),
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
    r = requests.post(f"{API}/{metodo}", data=dati, timeout=30)
    try:
        return r.json()
    except ValueError:
        return {"ok": False}


def rispondi(testo):
    for i in range(0, len(testo), 3800):
        tg("sendMessage", chat_id=CHAT, text=testo[i:i + 3800], parse_mode="HTML", disable_web_page_preview="true")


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
        id_ = None
        if msg.get("reply_to_message"):
            id_ = id_da_messaggio(msg["reply_to_message"])
            if not id_:
                return "Non riesco a capire di quale asta si tratta (forse è già chiusa e non è più in dashboard)."
        elif cmd == "smetti" and (arg or "").strip().isdigit() and 1 <= int(arg) <= len(ut.seguite()):
            id_ = ut.seguite()[int(arg) - 1]
        else:
            id_ = id_da_testo(arg)
        if not id_:
            return ("Rispondi (tieni premuto › Rispondi) a un avviso e scrivi /" + cmd + ".\n"
                    "Oppure: /segui 4654625 (numero PVP) · /smetti 2 (numero di /seguite).\n"
                    "Sugli avvisi nuovi c'è anche il pulsante ☆ Segui.")
        if on and ut.segue(id_):
            return f"La segui già: {e(titolo_asta(id_))}"
        ut.segui(id_, on)
        return (f"⭐ Ora segui: <b>{e(titolo_asta(id_))}</b>\nTi avviso se cambiano prezzo o data, e a 48 h, 24 h e 2 h dalla chiusura."
                if on else f"Non segui più: {e(titolo_asta(id_))}")

    if cmd == "seguite":
        ids = ut.seguite()
        if not ids:
            return "Non segui ancora nessuna asta. Tocca ☆ Segui sotto un avviso, oppure rispondi a un avviso con /segui."
        per_id = {a["id"]: a for a in dash().get("aste", [])}
        out = [f"⭐ <b>Aste che segui</b> ({len(ids)})"]
        for i, id_ in enumerate(ids, 1):
            a = per_id.get(id_)
            if not a:
                out.append(f"\n{i}. <i>{e(id_)}</i> – chiusa o non più in dashboard")
                continue
            g = next((p for p in a.get("portali") or [] if p.get("tipo") == "V"), None)
            prezzo = euro(a["prezzo_base"]) if a.get("prezzo_base") else "prezzo nella scheda"
            out.append(f"\n{i}. <a href=\"{e((g or {}).get('url') or a['url'])}\">{e(titolo_asta(id_))}</a>\n"
                       f"   {e(prezzo)} · chiude {e((a.get('scadenza') or '?').replace('T', ' '))}")
        out.append("\nPer toglierne una: /smetti numero")
        return "\n".join(out)

    if cmd in ("start", "aiuto", "help"):
        return "<b>Comandi del monitor aste</b>\n" + "\n".join(f"/{c} – {e(d)}" for c, d in COMANDI) + \
               "\n\nLe modifiche valgono dal prossimo controllo dei portali (o subito con /aggiorna)."

    if cmd == "stato":
        righe = []
        try:
            d = dati_dashboard() if DATI_URL else {}
            righe.append(f"Ultimo controllo: <b>{e(d.get('aggiornato', '?').replace('T', ' '))}</b>")
            righe.append(f"Aste in dashboard: <b>{len(d.get('aste', []))}</b>")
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

    if cmd == "cerca":
        if not arg:
            return "Scrivi cosa cercare, per esempio: /cerca rolex"
        try:
            d = dati_dashboard()
        except Exception:  # noqa: BLE001
            return "Dati della dashboard non raggiungibili in questo momento."
        parole = arg.lower().split()
        trov = [a for a in d.get("aste", []) if all(p in (a.get("titolo", "") + " " + a.get("descrizione", "") + " " +
                                                          a.get("citta", "") + " " + a.get("regione", "")).lower() for p in parole)]
        trov.sort(key=lambda a: a.get("scadenza") or "9999")
        if not trov:
            return f"Nessuna asta attiva con «{e(arg)}»."
        out = [f"<b>{len(trov)}</b> aste con «{e(arg)}» (le prime 8 per chiusura):"]
        for a in trov[:8]:
            g = next((p for p in a.get("portali") or [] if p.get("tipo") == "V"), None)
            prezzo = euro(a["prezzo_base"]) if a.get("prezzo_base") else (f"ribasso {a['ribasso_pct']}%" if a.get("ribasso_pct") else "prezzo nella scheda")
            out.append(f"\n• <a href=\"{e(g['url'] if g else a['url'])}\">{e(a['titolo'][:90])}</a>\n  {e(prezzo)} · chiude {e((a.get('scadenza') or '?').replace('T', ' '))} · {e(a.get('citta') or a.get('regione') or '')}")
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
                voce["prezzo_max"] = int(float(re.sub(r"[^\d.,]", "", parti[2]).replace(".", "").replace(",", ".")))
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
                n = int(float(re.sub(r"[^\d.,]", "", val).replace(".", "").replace(",", "."))) if val else 0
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
        fonti = imp.get("fonti") or {}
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


def output(k, v):
    f = os.environ.get("GITHUB_OUTPUT")
    if f:
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(f"{k}={v}\n")
    print(f"{k}={v}")


def elabora(upd: list, flag: dict):
    """Esegue un blocco di aggiornamenti Telegram e salva. Torna solo se il salvataggio è riuscito."""
    global CHAT
    imp = Impostazioni()
    ut = Utente()
    pulsanti = []       # (callback, chat, msg, id_, on): la risposta definitiva parte dopo il salvataggio
    for u in upd:
        cb = u.get("callback_query")
        if cb:
            # pulsante "☆ Segui" / "★ Seguita" sotto un avviso
            msg = cb.get("message") or {}
            chat = str((msg.get("chat") or {}).get("id") or (cb.get("from") or {}).get("id"))
            if chat not in CHATS:
                continue
            dato = cb.get("data") or ""
            id_ = id_da_callback(dato)
            if not id_:
                tg("answerCallbackQuery", callback_query_id=cb["id"], text="Asta non trovata (forse è già chiusa).")
                continue
            on = intento_callback(dato, msg)
            ut.segui(id_, on)
            pulsanti.append((cb, chat, msg, id_, on))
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

    for cb, chat, msg, id_, on in pulsanti:
        tg("answerCallbackQuery", callback_query_id=cb["id"], text="⭐ La segui" if on else "Non la segui più")
        if msg.get("message_id"):
            tg("editMessageReplyMarkup", chat_id=chat, message_id=msg["message_id"], reply_markup=tastiera_segui(msg, id_, on))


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


def main():
    if not TOKEN or not CHATS:
        print("TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID mancanti")
        sys.exit(0)
    flag = {"aggiorna": False}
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
        requests.post(f"{API}/getUpdates", data={"offset": offset, "timeout": 0, "limit": 1}, timeout=20)


if __name__ == "__main__":
    main()
