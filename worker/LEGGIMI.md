# Campanello del bot (Cloudflare Worker, gratis)

Serve a far rispondere il bot Telegram in ~1 minuto invece che in 1-2 ore.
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
   deve dire "bot avviato" (o "bot già attivo" se il cron l'ha preceduto).

Il bot **non** usa webhook: la coda dei messaggi resta a Telegram (getUpdates), quindi se il
Worker si ferma il bot continua a funzionare lo stesso dal cron di GitHub, solo più lento.

## Aggiornare il Worker (es. versione 2.10)

1. Cloudflare → Workers & Pages → `monitor-aste-campanello` → **Edit code**.
2. Ctrl+A, incolla il nuovo `worker/worker.js`, **Deploy**.
3. Token GitHub del Worker: github.com → Settings → Developer settings → Fine-grained tokens →
   il token del Worker → **Edit** → Add permissions → **Contents: Read-only** → Update.
   (Il valore del token non cambia: su Cloudflare non serve toccare niente.)
4. Prova: `https://monitor-aste-campanello.<account>.workers.dev/?chiave=<PROVA>` risponde con due parti,
   es. "nessun messaggio · monitor: modifica già vista".

Facoltativo: variabile `MONITOR_SU` = `tutti` per avviare il monitor anche quando cambia una stella dal bot
(di default solo per le modifiche dalla dashboard).
