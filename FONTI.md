# Quali portali sono coperti

| Portale | Come |
|---|---|
| **PVP** (tutte le vendite giudiziarie) | letto direttamente. Dalla 3.1 anche i tipi "Altro", "Aziende" e "Valori/Crediti", e il contenuto dei lotti dal titolo generico ("beni vari") |
| **AsteBusiness** | letto direttamente, lotto per lotto |
| **ProntoPegno** (aste dei pegni a Napoli, Milano, Torino, Firenze…: oro, gioielli, orologi) | elenchi ufficiali dei lotti (PDF) pubblicati nel calendario delle aste |
| **Affide** (aste dei pegni) | spento: rifiuta le richieste dai server di GitHub. Si può coprire con gli avvisi email |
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

## Aste dei pegni ProntoPegno

Quando esce l'elenco di una nuova asta arriva **un messaggio solo**, con:
- i lotti della tua lista (Rolex, Omega, Cartier…), dal prezzo base più basso;
- l'oro con la base più bassa rispetto al suo valore: solo lotti tutti d'oro e senza pietre, con base sotto l'80%.

Gli altri lotti sono in dashboard. Gli elenchi di novembre e dicembre 2026 portano una data di stampa di 6-8 giorni prima della vendita.

Da sapere prima di offrire:
- negli elenchi c'è scritto che al prezzo di aggiudicazione non si aggiungono spese; controlla comunque il regolamento su prontopegno.it/trasparenza;
- si offre in sala oppure online con l'app KrusoK Aste. Online di norma si chiude alle 12:30 del giorno della vendita, prima dell'inizio in sala;
- la percentuale sull'oro presume 18 kt quando il titolo non è scritto;
- le offerte in corso e i prezzi finali si vedono solo nell'app: il monitor non li legge.

## Come viene stimato un affare (dalla 3.3)
Per auto, moto e furgoni il monitor riconosce il modello, legge anno e chilometri e stima quanto vale un usato simile.

- **Valore**: prezzo da nuovo × età × chilometri. È indicativo (±20%): non vede danni né allestimento. Il pulsante "Confronta gli annunci veri" nella scheda apre i prezzi chiesti oggi.
- **Parti da**: offerta minima + IVA 22% (se il testo non dice che è esente) + diritti d'asta 10% con IVA + pratiche. I diritti si cambiano in `config.yaml`, voce `occasioni: diritti_pct`.
- **Fermati a**: l'offerta più alta che ti lascia ancora il 25% sotto il valore.
- **Letti nell'annuncio**: se il testo dice diritti d'asta o IVA ("diritti 6%", "IVA su aggiudicazione no") valgono quelli; danni, fermi amministrativi, leasing, motore fuso e quote sono riconosciuti.
- **Controlli**: la targa smentisce l'anno dichiarato; avvisa se mancano chiavi, documenti o chilometri, o se le cancellazioni sono a carico tuo.

Classifica: nella dashboard "Gli affari migliori adesso", nel bot `/affari` (anche `/affari moto`, `auto`, `furgoni`, `case`, `vicino`, o una parola).
