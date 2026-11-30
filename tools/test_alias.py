#!/usr/bin/env python3
"""Prova del Passo 4 (alias dei doppioni e regole di sicurezza, Gobid compreso), su dati inventati.
Esegue le funzioni vere di extra.py e utente.py. Uso: python tools/test_alias.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import extra, utente as U  # noqa: E402

ERR = [0]
def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += 0 if c else 1
reg={}
ok(extra.registra_alias(reg,"astebus-1","pvp-5",{"fonte":"AsteBusiness"},"2026-11-30"), "alias AsteBusiness -> PVP")
ok(not extra.registra_alias(reg,"astebus-1","pvp-7",{"fonte":"AsteBusiness"},"2026-11-30") and reg["astebus-1"]["a"]=="pvp-5", "il primo abbinamento resta (nessun salto tra lotti)")
ok(not extra.registra_alias(reg,"pvp-1","pvp-2",{},"2026-11-30"), "mai alias da un PVP")
ok(not extra.registra_alias(reg,"inddisc-3","astebus-4",{},"2026-11-30"), "mai alias verso un lotto non PVP")
ok(extra.registra_alias(reg,"gobid-123","pvp-8",{"fonte":"Gobid","lotto":None},"2026-11-30"), "Gobid con un solo lotto: alias")
ok(not extra.registra_alias(reg,"gobid-124","pvp-8",{"fonte":"Gobid","lotto":"3 lotti"},"2026-11-30"), "Gobid con 3 lotti: nessun alias")
ok(not extra.registra_alias(reg,"gobid-abc-x","pvp-8",{"fonte":"Gobid"},"2026-11-30"), "Gobid con ID non numerico: nessun alias")
reg["inddisc-9"]={"a":"pvp-3","d":"2025-11-01"}
m=extra.pota_alias(reg,"2026-11-30",{"gobid-123"})
ok(m=={"astebus-1":"pvp-5"}, "potatura: alias oltre 365 giorni e lotti tornati in dashboard tolti")
u={"fav":{"astebus-1":{"v":True,"ts":100}},"stati":{"astebus-1":{"s":"offerta","ts":100},"pvp-5":{"s":"sopralluogo","ts":50}},"note":{}}
v=U.rimappa(u,m)
ok(v["fav"]=={"pvp-5":{"v":True,"ts":100}} and v["stati"]["pvp-5"]["s"]=="offerta" and u["fav"].get("astebus-1"), "rimappa: valgono per pvp-5, vince il ts più alto, dati originali intatti")
inv=[]
foto={"astebus-1":{"t":"Maserati","u":"x","scadenza":"2026-12-10T10:00","prezzo_base":9000}}
aste=[{"id":"pvp-5","titolo":"Maserati","url":"y","scadenza":"2026-12-10T10:00","prezzo_base":9500,"offerta_minima":None,"ribasso_pct":None}]
n=extra.variazioni_seguite(aste,v,foto,lambda t: inv.append(t) or True,str,extra.Registro({}))
ok(n==0 and not inv and "pvp-5" in foto and "astebus-1" not in foto, "doppione diventato PVP: nessun falso avviso, foto spostata su pvp-5")
a1={"id":"pvp-5","fonte":"PVP","titolo":"Maserati Quattroporte grigia","descrizione":"","scadenza":"2026-12-10T10:00","regione":"Abruzzo","url":"p"}
a2={"id":"astebus-1","fonte":"AsteBusiness","titolo":"Maserati Quattroporte grigia","descrizione":"","scadenza":"2026-12-10T10:00","regione":"Abruzzo","url":"q"}
t,nd,c=extra.togli_doppioni([a1,a2])
ok(nd==1 and c[0][0]["id"]=="astebus-1" and c[0][1]=="pvp-5", "togli_doppioni restituisce la coppia (doppione, ID PVP)")
print("\n" + ("ERRORI: %d" % ERR[0] if ERR[0] else "TUTTO OK"))
sys.exit(1 if ERR[0] else 0)
