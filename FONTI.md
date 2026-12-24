# Quali portali sono coperti

| Portale | Come |
|---|---|
| **PVP** (tutte le vendite giudiziarie) | letto direttamente. Dalla 3.1 anche i tipi "Altro", "Aziende" e "Valori/Crediti", e il contenuto dei lotti dal titolo generico ("beni vari") |
| **AsteBusiness** | letto direttamente, lotto per lotto |
| **Affide** (aste dei pegni: oro, gioielli, orologi) | letto direttamente |
| **Industrial Discount, Agenzia del Demanio** | letti direttamente |
| **Gobid, Astagiudiziaria, Spazio Aste, Troostwijk, Surplex, Agenzia Dogane** | non consentono la lettura automatica o la bloccano: si coprono con i loro **avvisi email** (qui sotto) |

Le vendite giudiziarie che quei portali gestiscono di norma sono anche sul PVP. Restano fuori le loro aste private: per quelle servono le email.

## Avvisi email: come attivarli

Ti registri tu sui portali e attivi i loro avvisi; il monitor legge la casella e ti manda ogni lotto su Telegram.

1. **Crea una casella Gmail nuova**, solo per questo. Non usare la tua: il monitor deve poter leggere la casella.
2. In quella casella attiva la **verifica in due passaggi**, poi crea una **password per le app**
   (myaccount.google.com/apppasswords): 16 lettere.
3. Su **GitHub** → repository → **Settings → Secrets and variables → Actions → New repository secret**:
   - `POSTA_UTENTE` = l'indirizzo della casella
   - `POSTA_PASSWORD` = le 16 lettere (non la password normale)
   - `POSTA_SERVER` = solo se non è Gmail (per esempio `imap.libero.it`)
4. Su ogni portale registrati con quell'indirizzo e attiva newsletter, ricerche salvate o avvisi per le categorie che ti interessano.

La casella si legge in sola lettura: niente viene cancellato o segnato come letto. Contano solo le email dei portali conosciuti
(elenco `PORTALI_EMAIL` in `fonti.py`); le altre si ignorano. Per spegnere: `/fonte email off`.

## Pegni Affide

La base d'asta è quasi sempre intorno al 75% del valore dell'oro e poi sale, quindi il monitor non avvisa per ogni lotto. Avvisa:
- se c'è una marca o una parola della tua lista (Rolex, Omega, sterline…);
- nelle ultime 3 ore, se con l'offerta del momento il lotto costa ancora meno del 70% dell'oro che contiene.

Prima di offrire leggi sul sito i **diritti d'asta**: non sono compresi nelle cifre.
Soglie in `config.yaml`: `pegni_ore`, `pegni_soglia`.
