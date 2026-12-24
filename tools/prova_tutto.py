#!/usr/bin/env python3
"""Esegue tutte le prove su dati finti. Nessun messaggio inviato, nessun portale contattato, nessun file cambiato.
Uso: python tools/prova_tutto.py   (le prove .mjs servono Node.js; senza, si saltano)"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
PROVE = [("test_alias.py",), ("test_valore.py",), ("test_avvisi.py",), ("test_bot_utente.py", "--finto"), ("test_esiti.py",), ("test_monitor.py",), ("test_fonti.py",),
         ("test_bot.py",), ("test_utente.mjs", "--finto"), ("test_dashboard.mjs",), ("test_worker.mjs",)]
amb = {k: v for k, v in os.environ.items() if k not in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "CHIAVE_DATI", "GH_TOKEN")}
amb["PYTHONIOENCODING"] = "utf-8"
male = []
for nome, *arg in PROVE:
    prog = shutil.which("node") if nome.endswith(".mjs") else sys.executable
    if not prog:
        print(f"SALTATA  {nome} (manca Node.js)")
        continue
    r = subprocess.run([prog, str(QUI / nome), *arg], cwd=QUI.parent, env=amb, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=240)
    print(("OK       " if r.returncode == 0 else "ERRORE   ") + nome)
    if r.returncode:
        male.append(nome)
        print((r.stdout + r.stderr)[-3000:])
print("\nTUTTO OK" if not male else "\nNON SUPERATE: " + ", ".join(male))
sys.exit(1 if male else 0)
