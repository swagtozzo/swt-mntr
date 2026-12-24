#!/usr/bin/env python3
"""Prove del bot 3.0 (importi, messaggi lunghi, rete, pulsanti rotti, elenchi). Dati inventati, nessun messaggio.
Uso: python tools/test_bot.py"""
import datetime as dt
import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(TELEGRAM_BOT_TOKEN="123:SEGRETO", TELEGRAM_CHAT_ID="111,222", CHIAVE_DATI="", GH_TOKEN="", GITHUB_REPOSITORY="")
import bot  # noqa: E402
import extra  # noqa: E402
import requests  # noqa: E402

ERR = [0]
bot.time.sleep = lambda s: None


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1


print("1. importi")
for s, v in (("12000", 12000), ("12.000", 12000), ("12.000,50", 12000), ("12000.50", 12000), ("12k", 12000), ("12 mila", 12000),
             ("€ 1.500", 1500), ("1,5k", 1500), ("0", 0), ("0 €", 0), ("350", 350)):
    ok(bot.leggi_importo(s) == v, f"/max {s} -> {v}")
try:
    bot.leggi_importo("boh")
    ok(False, "testo senza numero rifiutato")
except ValueError:
    ok(True, "testo senza numero rifiutato")

print("2. messaggi lunghi")
testo = "\n".join(f"{i}. <a href=\"https://x/{i}\">Asta <b>numero</b> {i} &amp; altro</a>" for i in range(300))
pezzi = bot.a_pezzi(testo)
ok(len(pezzi) > 1 and all(len(p) <= 3800 for p in pezzi) and "\n".join(pezzi) == testo, "divisi tra una riga e l'altra, nulla perso")
ok(all(p.count("<a ") == p.count("</a>") and p.count("<b>") == p.count("</b>") for p in pezzi), "nessun tag spezzato")
lunga = "<b>" + "à&amp;" * 3000 + "</b>"
ok(all(len(p) <= 3800 for p in bot.a_pezzi(lunga)) and "".join(html.unescape(p) for p in bot.a_pezzi(lunga)) == "à&" * 3000,
   "una riga sola lunghissima: spezzata senza formattazione")

print("3. rete")
CH = []
class R:
    def __init__(self, j): self.j = j
    def json(self): return self.j
def post(url, data=None, timeout=None):
    CH.append((url.rsplit("/", 1)[1], data))
    if len(CH) == 1:
        raise requests.ConnectionError("reset")
    return R({"ok": True, "result": {}})
bot.requests.post = post
ok(bot.tg("sendMessage", chat_id="111", text="x")["ok"] and len(CH) == 2, "rete caduta: riprova")

print("4. elenchi")
ora = extra.ora_italia()
g = lambda n, o="10:00": (ora + dt.timedelta(days=n)).strftime("%Y-%m-%dT") + o  # noqa: E731
base = {"fonte": "PVP", "descrizione": None, "citta": None, "regione": "Abruzzo", "prezzo_base": 1000, "url": "https://p", "portali": []}
aste = [{**base, "id": "pvp-1", "titolo": "Rolex uno", "scadenza": g(5), "termine": g(4, "12:00")},
        {**base, "id": "pvp-2", "titolo": "Rolex chiuso", "scadenza": g(-3), "chiusa": True},
        {**base, "id": "pvp-3", "titolo": "Rolex ritirato", "scadenza": g(9), "ritiro": {"n": 2}}]
bot._DASH["d"] = {"aste": aste, "aggiornato": g(-1)}
bot.dati_dashboard = lambda: bot._DASH["d"]
bot.DATI_URL = "x"
class Imp:
    cambiato = False
    def get(self, k, d=None): return d
r = bot.esegui("cerca", "rolex", Imp(), {})
ok("<b>1</b> aste" in r and "offerte entro" in r and "vendita" in r, "/cerca: solo aperte, con il termine per le offerte (e senza errori sui campi vuoti)")
_dati = bot.dati_dashboard
_fra = lambda g: (bot.ora_italia() + __import__("datetime").timedelta(days=g)).strftime("%Y-%m-%dT12:00")
_af = lambda i, t, tipo, sc, **k: {"id": i, "titolo": t, "url": "https://p/" + i, "prezzo_base": 1000, "termine": _fra(5), "citta": "Teramo", "km": 40, "categoria": "auto_moto",
                                   "affare": {"v": 5000, "costo": 2000, "tetto": 2500, "pct": 60, "margine": 3000, "da": "usato", "tipo": tipo, "anno": 2022, "km": 30000, "note": ["mancano le chiavi"], "score": sc}, **k}
bot.dati_dashboard = lambda: {"aste": [_af("a", "Fiat Panda <1>", "a", 10), _af("m", "Honda SH", "m", 90), _af("x", "Vecchia", "a", 99, chiusa=True), {"id": "n", "titolo": "Senza stima", "url": "u"}]}
r = bot.esegui("affari", "", Imp(), {})
ok("<b>2 affari aperti</b>" in r and r.index("Honda SH") < r.index("Panda &lt;1&gt;") and "fermati a € 2.500" in r and "mancano le chiavi" in r, "/affari: solo aperti, il migliore primo, con tetto e avvertenze")
ok("Honda" not in bot.esegui("affari", "auto", Imp(), {}) and "Panda" not in bot.esegui("affari", "moto", Imp(), {}) and "Honda" in bot.esegui("affari", "honda", Imp(), {}) and "Nessun affare" in bot.esegui("affari", "ferrari", Imp(), {}), "/affari auto, moto, parola, niente")
bot.dati_dashboard = _dati
r = bot.esegui("info", "", Imp(), {})
ok("ore fa" in r and "campanello" in r and "Aste in dashboard: <b>2</b>" in r, "/info: dice da quanto è fermo il monitor")
class Ut:
    vista = {"scheda": {}}
    def seguite(self): return ["pvp-1", "pvp-2", "pvp-3"]
    def stato(self, i): return None
    def nota(self, i): return ""
    def massimo(self, i): return None
r = bot.esegui("seguite", "", Imp(), {}, Ut())
ok("offerte entro" in r and "chiusa il" in r and "ritirato dal PVP" in r, "/seguite: termine, chiuse e ritirate")

print("5. un pulsante illeggibile non blocca gli altri")
CH.clear(); CH.append(None)
fatti = []
class Ut2(Ut):
    def r(self, i): return i
    def segue(self, i): return True
    def segui(self, i, on=True): fatti.append((i, on))
    def salva(self): fatti.append("salvato")
class Imp2(Imp):
    def salva(self): return None
UT_VERO = bot.Utente
bot.Utente, bot.Impostazioni = Ut2, Imp2
msg = {"chat": {"id": 111}, "message_id": 5, "text": "Avviso\nMoto"}
bot.elabora([{"callback_query": {"id": "a", "message": msg, "data": "t:v:pvp-1"}},          # Ut2 non ha imposta_stato: errore
             {"callback_query": {"id": "b", "message": msg, "data": "s:pvp-1"}},
             {"callback_query": {"id": "c", "message": {**msg, "chat": {"id": 999}}, "data": "s:pvp-9"}}], {})
ok(fatti == [("pvp-1", True), "salvato"], "quello rotto si salta, quello buono si salva, le chat estranee si ignorano")

print("5b. tocchi passati dal Worker")
import base64, hashlib, json, shutil, subprocess, tempfile  # noqa: E401,E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
def evento(testo, token="123:SEGRETO"):
    f = tempfile.mktemp()
    Path(f).write_text(json.dumps({"inputs": {"update": testo}}))
    os.environ["GITHUB_EVENT_PATH"] = f
    vecchio, bot.TOKEN = bot.TOKEN, token
    try:
        return bot.tocco_dal_worker()
    finally:
        bot.TOKEN = vecchio
def cifra_tocco(o, token="123:SEGRETO"):
    return base64.b64encode(b"0" * 12 + AESGCM(hashlib.sha256(("tocco:" + token).encode()).digest()).encrypt(b"0" * 12, json.dumps(o).encode(), None)).decode()
ok(evento(cifra_tocco({"a": 1})) == {"a": 1}, "tocco cifrato letto")
ok(evento(cifra_tocco({"a": 1}, "altro")) is None and evento("") is None and evento(base64.b64encode(b'{"a":1}').decode()) is None, "tocchi falsi o vuoti: ignorati")
if shutil.which("node"):
    f = tempfile.mktemp()
    subprocess.run(["node", str(Path(__file__).with_name("test_worker.mjs")), f], capture_output=True, timeout=60)
    ok((evento(Path(f).read_text(), "t") or {}).get("message", {}).get("text") == "/segui", "quello che cifra il Worker, Python lo legge")
CH.clear(); CH.append(None); fatti.clear()
bot.elabora([{"callback_query": {"id": "b", "message": msg, "data": "s:pvp-1"}}], {}, 1700000000000)
ok(fatti == [("pvp-1", True), "salvato"] and len(CH) == 1, "salvato senza ritoccare la tastiera (l'ha già fatto il Worker)")
arch = {"fav": {"pvp-1": {"v": False, "ts": 2000, "da": "bot"}}}
class UtVero(UT_VERO):
    def __init__(self): self.dati, self.mod, self.alias = json.loads(json.dumps(arch)), {}, {}
x = UtVero(); x.ts = 1000; x._imposta("fav", "pvp-1", {"v": True})
y = UtVero(); y.ts = 3000; y._imposta("fav", "pvp-1", {"v": True})
ok(not x.mod and y.mod["fav"]["pvp-1"] == {"v": True, "ts": 3000, "da": "bot"}, "tocchi arrivati in disordine: vince l'ultimo fatto, non l'ultimo arrivato")
INFO = {}
def tg_finto(m, **k):
    CH.append((m, k))
    return {"ok": True, "result": INFO if m == "getWebhookInfo" else {}}
vero_tg, bot.tg = bot.tg, tg_finto
ascolti = []
vero_ascolta, bot.ascolta = bot.ascolta, lambda: ascolti.append(1)
bot.monitor_fermo = (lambda f: lambda *a: False)(MF := bot.monitor_fermo)
os.environ.pop("GITHUB_EVENT_PATH")
def giro_main(**info):
    INFO.clear(); INFO.update(info); CH.clear(); ascolti.clear(); bot.main()
    return [c[0] for c in CH]
ok(giro_main(url="") == ["getWebhookInfo"] and ascolti, "Worker mai collegato: il bot legge i messaggi come prima")
ok(giro_main(url="https://w/telegram", pending_update_count=0) == ["getWebhookInfo"] and not ascolti, "Worker collegato: non li legge due volte")
m = giro_main(url="https://w/telegram", pending_update_count=3, last_error_date=bot.time.time() - 60)
ok(m == ["getWebhookInfo", "deleteWebhook", "setWebhook"] and ascolti and CH[-1][1]["url"] == "https://w/telegram"
   and CH[-1][1]["secret_token"] == hashlib.sha256(b"webhook:123:SEGRETO").hexdigest(), "Worker guasto: legge la coda e poi lo ricollega")
bot.tg, bot.ascolta, bot.monitor_fermo = vero_tg, vero_ascolta, MF

print("6. monitor fermo")
def runs(minuti, stato="completed"):
    quando = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minuti)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = R({"workflow_runs": [{"status": stato, "created_at": quando}]}); r.ok = True
    return lambda *a, **k: r
bot.GH_TOKEN, bot.REPO = "x", "a/b"
bot._gh = runs(200); a = bot.monitor_fermo()
bot._gh = runs(20); b = bot.monitor_fermo()
bot._gh = runs(200, "in_progress"); c = bot.monitor_fermo()
ok((a, b, c) == (True, False, False), "il bot rilancia il monitor solo se è fermo da più di 75 minuti")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
