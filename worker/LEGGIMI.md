# Campanello e orologio (Cloudflare Worker, gratis)

Fa due cose, entrambe importanti:
- **campanello**: fa rispondere il bot Telegram in ~1 minuto invece che in ore;
- **orologio** (dalla 3.0): fa partire il monitor ogni ora. GitHub salta gran parte dei giri programmati:
  a dicembre 2026 ne faceva 2-5 al giorno invece di 24, e i promemoria arrivavano tardi o mai.

Ogni minuto controlla se su Telegram c'è un messaggio o un tocco non letto e, se il bot
non sta già girando, avvia subito `bot.yml` su GitHub. Il bot poi resta in ascolto 4 minuti:
i tocchi successivi hanno risposta in 1-2 secondi.

## Installazione (una volta sola, ~10 minuti)

1. **Token GitHub per il Worker** – github.com → Settings → Developer settings →
   Personal access tokens → *Fine-grained tokens* → Generate new token
   - Repository access: *Only select repositories* → `swt-mntr`
   - Permissions → Repository → **Actions: Read and write** e **Contents: Read-only**
     (Contents in sola lettura serve dalla 2.10 per vedere quando la dashboard cambia utente.enc)
   - Scadenza: 1 anno (segnati di rinnovarlo)
2. **Account Cloudflare** gratuito su dash.cloudflare.com.
3. Dal PC, nella cartella `worker/`:
   ```
   npx wrangler login
   npx wrangler secret put TELEGRAM_BOT_TOKEN     (incolla il token del bot)
   npx wrangler secret put GITHUB_TOKEN           (incolla il token del punto 1)
   npx wrangler secret put PROVA                  (una parola a caso, serve solo per la prova)
   npx wrangler deploy
   ```
   In alternativa senza terminale: Cloudflare → Workers & Pages → Create → incolla `worker.js`,
   aggiungi le variabili `REPO`, `RAMO`, `WORKFLOW` e i segreti, poi Settings → Triggers → Cron `* * * * *`.
4. **Prova**: scrivi /stato al bot, poi apri `https://monitor-aste-campanello.<tuo-account>.workers.dev/?chiave=<PROVA>`:
   deve dire "bot avviato" (o "bot già attivo" se il cron l'ha preceduto), poi lo stato del monitor.

Il bot **non** usa webhook: la coda dei messaggi resta a Telegram (getUpdates), quindi se il
Worker si ferma il bot continua a funzionare lo stesso dal cron di GitHub, solo più lento.

## Aggiornare il Worker alla 3.0

1. dash.cloudflare.com → Workers & Pages → `monitor-aste-campanello` → **Edit code**.
2. Ctrl+A, incolla il nuovo `worker/worker.js`, **Deploy**.
3. **Settings → Trigger Events**: deve esserci un **Cron Trigger** `* * * * *`. Se manca: **+ Add → Cron Triggers →**
   `* * * * *` **→ Add**. Senza questo il Worker non parte mai da solo.
4. **Settings → Variables and Secrets**: `TELEGRAM_BOT_TOKEN` dev'essere il token attuale del bot
   (se è stato rigenerato con BotFather va cambiato anche qui).
5. Prova: apri `https://monitor-aste-campanello.<account>.workers.dev/?chiave=<PROVA>`.

| Risposta | Significato |
|---|---|
| `nessun messaggio · monitor: a posto, ultimo giro 12 minuti fa` | funziona tutto |
| `monitor avviato (ultimo giro 480 minuti fa)` | funziona, e ha appena fatto partire un giro |
| `errore: Telegram 401 Unauthorized…` | token del bot vecchio: punto 4 |
| `errore: GitHub runs 401` | token GitHub scaduto o sbagliato: rifallo e aggiorna `GITHUB_TOKEN` |
| `errore: GitHub non avvia … 403` | al token GitHub manca **Actions: Read and write** |
| `commit non leggibili…` | al token GitHub manca **Contents: Read-only** (serve solo per reagire subito alla dashboard) |
| `ok` e basta | la parola di PROVA nell'indirizzo è sbagliata |

Controllo finale: in GitHub → Actions i giri di "Monitor aste" devono comparire ogni ora con evento **workflow_dispatch**.

Facoltativo: `MONITOR_SU` = `tutti` avvia il monitor anche quando cambia una stella dal bot;
`OGNI` = minuti tra un giro e l'altro (60 se non c'è, 0 = orologio spento).
