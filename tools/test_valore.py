#!/usr/bin/env python3
"""Prove della stima: valore dei mezzi, targhe che smentiscono l'anno, chilometri, costo vero, tetto. Lotti presi da annunci veri."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import extra  # noqa: E402
import valore as V  # noqa: E402

OGGI, ERR = dt.date(2026, 12, 24), [0]


def ok(c, t):
    print(("  ok  " if c else "  NO  ") + t)
    ERR[0] += not c


print("1. valore entro il 20% dei prezzi chiesti negli annunci (dicembre 2026)")
for testo, anno, basso, alto in [
        ("Honda Forza 350 KM: 1664", 2025, 5000, 5900), ("Motociclo Benelli TRK 702 X, 6.509 km", 2024, 5600, 6500),
        ("Toyota Aygo X KM RILEVATI AL 3-12-25: 12.570", 2024, 13900, 15900), ("Kymco AK 550 Premium, KM SEGNATI: 1.436 KM", 2024, 7700, 9150),
        ("Toyota C-HR ibrido KM RILEVATI 44.213", 2022, 19000, 21950), ("Volkswagen Tiguan 2.0 TDI", 2024, 30850, 39990)]:
    r = V.stima(testo, anno, 2000, OGGI)
    ok(r and basso * 0.8 <= r["v"] <= alto * 1.2, f"{testo[:40]}: {r and r['v']} (annunci {basso}-{alto})")

print("2. targa contro anno dichiarato")
ok((V.anno_targa("FIAT PANDA IMMATRICOLAZIONE: 09/2024 TARGA: EW599BX") or 9999) <= 2015, "Panda 09/2024 con targa EW: è del 2014")
ok((V.anno_targa("FORD ECOSPORT 01/2026, TARGA: FC760NF") or 9999) <= 2017, "EcoSport 01/2026 con targa FC: è del 2016")
ok(not V.anno_targa("senza targa"), "nessuna targa: nessun anno")

print("3. chilometri")
for t, k in [("FP 95782. KM: 1664.", 1664), ("km rilevato 6.509 km.", 6509), ("KM RILEVATI AL 3-12-25: 12.570", 12570), ("ANNO 2024 KM RILEVATI 12.570", 12570),
             ("KM NON RILEVABILI, CILINDRATA: 998", None), ("Km segnati 83.854 circa", 83854)]:
    ok(V.km_nel_testo(t) == k, f"{t!r} -> {V.km_nel_testo(t)}")

print("4. avvertenze, IVA, falsi amici")
r = V.stima("LAND ROVER RANGE ROVER SPORT IMMATRICOLATA NEL 2019 POTENZA 110,00 KW KM RILEVATI 151.797", 2019, 5625, OGGI)
ok(r["v"] < 25000 and any("Evoque" in n for n in r["note"]), "Range Rover Sport da 110 kW: valutata come Evoque")
a, b = V.stima("Honda Forza 350 in esenzione IVA km 1664", 2025, 2350, OGGI), V.stima("Honda Forza 350 km 1664", 2025, 2350, OGGI)
ok(a["iva"] is False and a["costo"] < b["costo"] and a["tetto"] > b["tetto"], "esente IVA: costa meno e il tetto sale")
r = V.stima("Ford Transit Connect sprovvisto di chiavi, sprovvisto di carta di circolazione", 2022, 3375, OGGI)
ok(any("chiavi" in n for n in r["note"]) and any("documenti" in n for n in r["note"]), "senza chiavi e documenti: lo dice")
ok("gravami" not in str(V.stima("Kymco AK 550 gravami con cancellazione a carico della procedura", 2021, 1054, OGGI)["note"]), "gravami a carico della procedura: nessun allarme")
ok("gravami" in str(V.stima("Toyota C-HR gravame la cui cancellazione è a cura e spese dell'aggiudicatario", 2022, 8500, OGGI)["note"]), "gravami a carico tuo: lo dice")
t = V.stima("Volkswagen Tiguan", 2024, 9500, OGGI)
al_tetto = V.stima("Volkswagen Tiguan", 2024, t["tetto"], OGGI)
ok(24 <= al_tetto["pct"] <= 27, f"offrendo il tetto resta il 25%: {al_tetto['pct']}%")

print("4b. frasi vere che ingannavano (PVP, 24 dicembre 2026)")
S = lambda testo, anno=None, off=1000: V.stima(testo, anno, off, OGGI)
no = [("Autocarro Peugeot Expert TG FM099SL, imm. 11/2022, km non rilevabili a causa del motore dichiaratamente fuso", "motore dichiaratamente fuso"),
      ("cessione del contratto di locazione finanziaria con subentro, Mercedes-Benz GLC 250 d anno 2017", "contratto di leasing"),
      ("Lotto 1: MOTOCICLO CAGIVA, MOTOCICLO KAWASAKI, AUTOVEICOLO PEUGEOT 208 anno 2016", "tre mezzi insieme"),
      ("Autocarro Fiat Ducato targa FH197YK anno 2017 e Autocarro Fiat Doblo targa FM164SG", "due targhe"),
      ("Autoveicolo Fiat Panda anno 2020 nuda proprietà", "nuda proprietà"), ("Autovettura Audi A4 anno 2018 distrutta da incidente", "distrutta")]
for testo, cosa in no:
    ok(S(testo) is None, f"non stimato: {cosa}")
r = S("Autovettura marca Volkswagen modello Golf immatricolata il 27/06/2019. Se possibile procedere a radiazione per esportazione o radiazione per demolizione prima del trasferimento.")
ok(r and not r["note"][1:], "la frase di rito sulla demolizione non scarta un'auto sana")
ok(any("fermo" in n for n in S("LOTTO 2: Autovettura Toyota Aygo X, immatricolazione 20/10/2023, km. 73.400, gravata da n.2 fermi amministrativi")["note"]), "fermo amministrativo: stimata, con avviso")
ok(S("Autocarro Ford Transit targa FR979VR del 2018 con 201605 Km Autocarro Ford Transit targa FR979VR del 2018", 2018)["km"] == 201605, "i chilometri non sono i numeri della targa")
ok(S("Autoveicolo, marca Volkswagen, modello golf, immatricolata 27/06/2016, cilindrata 1.598 cc, Kw 81, K.m 243.825, alimentazione gasolio")["km"] == 243825, "K.m 243.825")
ok(S("PEUGEOT 3008 ANNO IMMATRICOLAZIONE 2017 SEGNA 109.732 KMSONO A CARICO DELL'ACQUIRENTE EURO 170")["km"] == 109732, "109.732 KMSONO: parole incollate")
r = S("AUDI Q2 Marca AudiModello Q2Anno 2020Km 205.172Carburante DieselCilindrata 1598. Rilevati danni nella zona anteriore")
ok(r and r["anno"] == 2020 and r["km"] == 205172 and any("danni" in n for n in r["note"]), "campi incollati: anno, km e danni letti")
r = S("AUTOVETTURA AUDI A1; IMMATRICOLATA NEL 2017 ALL'ESTERO; PRIMA IMMATRICOLAZIONE IN ITALIA NEL 2021; KM RILEVATI CIRCA 229387 DIRITTI 6% PIU' IVAIVA SU AGGIUDICAZIONE NO", 2021)
ok(r["anno"] == 2017 and r["dir"] == 6 and r["iva"] is False, "immatricolata all'estero: vale il primo anno; diritti e IVA letti nell'annuncio")
ok(S("Autocarro Renault Master dci80 targato EP892YD, data immatricolazione 27 dicembre 2002") is None, "ritargata: vale il 2002, non l'anno della targa")
ok(S("Ford Fiesta, 2016, km 221.052, Benzina")["anno"] == 2016 and S("MOTOVEICOLO PIAGGIO BEVERLY 300, IMM. 7/21")["anno"] == 2021, "\"Fiesta, 2016,\" e \"IMM. 7/21\"")
a, b = S("Jeep Compass anno 2022, km 32.013", 2022), S("Jeep Compass anno 2022, km 32.013, IL VEICOLO RISULTA GRANDINATO", 2022)
ok(b["v"] < a["v"] and S("Jeep Compass anno 2022, km 32.013, senza danni", 2022)["v"] == a["v"], "grandinato: vale meno; \"senza danni\": no")
ok(any("chiavi" in n for n in S("Volvo XC90 anno 2013 km 362.812, non presenti chiavi e documenti")["note"]), "non presenti chiavi e documenti")
for testo, anno, basso, alto in [("Audi RS6 Avant quattro km 46.379", 2023, 88000, 115000), ("AUTOVETTURA AUDI RS3 KM SEGNATI: 134.269", 2017, 28000, 33000), ("Porsche Macan 2.0, km 98.000", 2019, 41000, 49000)]:
    r = S(testo, anno)
    ok(basso * 0.85 <= r["v"] <= alto * 1.15, f"sportive: {testo[:24]} {r['v']} (annunci {basso}-{alto})")
P = lambda cat, titolo: V.affare({"categoria": cat, "prezzo_base": 500, "stima": 50000, "titolo": titolo}, titolo, None, OGGI)
ok(P("macchinari", "Componenti elettronici") is None and P("altro", "Terreni agricoli") is None and P("nautica", "Gommone")["da"] == "perizia", "la perizia di arredi, scorte e terreni non fa un affare")

M_ = lambda t: (V.modello(V.pulisci(t)) or (0, 0))[1]
ok(M_("Furgone Opel Combo 1.5 DCI targa FT720LL. Si inviano gli interessati a richiedere informazioni") == M_("Opel Combo"), "\"si inviano gli interessati\" non è una Mercedes Viano")
ok(M_("Autovettura Volkswagen Passat tg AB123CD altezza 208 cm") == M_("Volkswagen Passat") and M_("Volvo XC40") != M_("Volvo C40") and M_("Fiat 500 L") != M_("Fiat 500"), "vince il modello scritto per primo, e tra due vicini il più specifico")

print("5. nomi leggibili")
for t, n in [("(Lotto n.2) - Autovettura marca JEEP modello COMPASS , immatricolata il 18.01.2021", "JEEP COMPASS"),
             ("Volkswagen Tiguan - vendita telematica sulla piattaforma www.gobid.it n.34704", "Volkswagen Tiguan"),
             ("Motociclo - Honda Forza 350 - FP 95782", "Honda Forza 350"), ("Lotto unico", ""),
             ("LOTTO 4.4 - Autovettura diesel - Renault Captur - GD 492 SW", "Renault Captur"), ("Autovettura BMW – MINI ONE targata FV704DC", "MINI ONE"),
             ("Autovettura Fiat Tipo targata GE453FR, immatricolata il 26/02/2021", "Fiat Tipo"), ("Liquidazione - AUTOCARRO PER TRASPORTO COSE - USO PROPRIO FIAT DUCATO TARGATO GC023JV", "FIAT DUCATO"),
             ("N 1 AUTOVETTURA FORD KUGA TARGATA GX046GX, IMMATRICOLAZIONE 18/11/2024", "FORD KUGA")]:
    ok(V.nome_mezzo(t) == n, f"{t[:50]!r} -> {V.nome_mezzo(t)!r}")

print("6. classifica")
L = lambda i, tit, pr, anno, **k: {"id": i, "titolo": tit, "url": "u", "categoria": "auto_moto", "prezzo_base": pr, "termine": "2027-01-20T12:00", "_y": anno, **k}
aste = [L("buona", "Volkswagen Tiguan", 9500, 2024, km=99), L("cara", "Volkswagen Tiguan", 30000, 2024), L("chiusa", "Volkswagen Tiguan", 5000, 2024, chiusa=True),
        L("passata", "Volkswagen Tiguan", 5000, 2024, termine="2026-12-01T12:00"), L("moto", "Honda Forza 350", 1500, 2025, km=500)]
for a in aste:
    a["affare"] = V.affare(a, a["titolo"], a["_y"], OGGI)
ids = lambda c="": [a["id"] for a in extra.classifica(aste, dt.datetime(2026, 12, 24), c)]
ok(set(ids()) == {"buona", "moto"}, "solo aperti e davvero sotto il valore")
due = [L("d1", "Autocarro Ford Transit targa FN544PA", 2500, 2018), L("d2", "Lotto 1 Ford Transit furgone FN544PA", 2000, 2018)]
for a in due:
    a["affare"] = V.affare(a, a["titolo"], 2018, OGGI)
extra.segna_doppioni(due)
ok([a["id"] for a in extra.classifica(due, dt.datetime(2026, 12, 24))] == ["d2"] and due[0]["affare"].get("dup") and not due[1]["affare"].get("dup"), "stesso mezzo in due annunci: resta il migliore")
ok(ids("moto") == ["moto"] and ids("vicino") == ["buona"] and ids("tiguan") == ["buona"] and ids("case") == [], "filtri moto, vicino, parola, case")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
