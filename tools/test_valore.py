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

print("5. nomi leggibili")
for t, n in [("(Lotto n.2) - Autovettura marca JEEP modello COMPASS , immatricolata il 18.01.2021", "JEEP COMPASS"),
             ("Volkswagen Tiguan - vendita telematica sulla piattaforma www.gobid.it n.34704", "Volkswagen Tiguan"),
             ("Motociclo - Honda Forza 350 - FP 95782", "Honda Forza 350"), ("Lotto unico", ""),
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
ok(ids("moto") == ["moto"] and ids("vicino") == ["buona"] and ids("tiguan") == ["buona"] and ids("case") == [], "filtri moto, vicino, parola, case")

print("\nTUTTO OK" if not ERR[0] else f"\n{ERR[0]} CONTROLLI FALLITI")
sys.exit(1 if ERR[0] else 0)
