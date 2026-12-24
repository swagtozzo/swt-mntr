# Sportello Telegram e orologio (Cloudflare Worker, gratis)

Dalla 3.1 fa tre cose:

- **sportello**: Telegram gli consegna ogni tocco nell'istante in cui lo fai. Il pulsante cambia subito, poi `bot.yml` salva
  (di solito in meno di un minuto). Prima un controllo ogni minuto avviava il bot, e se si fermava la conferma arrivava dopo ore;
- **orologio**: fa partire il monitor ogni ora (GitHub salta gran parte dei giri programmati);
- **rete di sicurezza**: finché i tasti non sono collegati avvia il bot quando c'è un messaggio non letto, come prima.

Se il Worker si guasta, `bot.yml` se ne accorge al suo giro, legge i messaggi rimasti in coda e poi lo ricollega.

## Passare alla 3.1 (5 minuti, DOPO aver fatto il push)

Il push va fatto prima: il Worker nuovo passa il tocco a `bot.yml` in un modo che la versione vecchia non accetta.

1. dash.cloudflare.com → **Workers & Pages** → `monitor-aste-campanello` → **Edit code**.
2. Ctrl+A, incolla tutto `worker/worker.js`, **Deploy**.
3. **Settings → Variables and Secrets**: `TELEGRAM_BOT_TOKEN` dev'essere il token attuale del bot (se l'hai rigenerato con
   BotFather va cambiato anche qui). Servono anche `GITHUB_TOKEN` e `PROVA`.
4. **Settings → Trigger Events**: deve esserci il **Cron Trigger** `* * * * *`. Se manca: **+ Add → Cron Triggers**.
5. **Apri la pagina di prova**: `https://<nome-del-worker>.<tuo-account>.workers.dev/?chiave=<PROVA>`.
   È questo passaggio che collega i tasti: basta farlo una volta.

| Risposta | Significato |
|---|---|
| `tasti: collegati · monitor: a posto, ultimo giro 12 minuti fa` | funziona tutto |
| `… monitor avviato (ultimo giro 480 minuti fa)` | funziona, e ha appena fatto partire un giro |
| `errore: Telegram 401…` | token del bot vecchio: punto 3 |
| `errore: GitHub runs … 401` | token GitHub scaduto: rifallo e aggiorna `GITHUB_TOKEN` |
| `errore: GitHub non avvia … 403` | al token GitHub manca **Actions: Read and write** |
| `errore: GitHub non avvia bot.yml: 422` | il push della 3.1 non è ancora stato fatto |
| `commit non leggibili…` | al token GitHub manca **Contents: Read-only** (serve solo per reagire subito alla dashboard) |
| `ok` e basta | la parola di PROVA nell'indirizzo è sbagliata |

Controllo finale: tocca ☆ Segui sotto un avviso. Deve diventare ★ Seguita subito.
Se scrivi un comando, il bot mette 👀 al messaggio appena lo riceve e risponde quando ha finito.

## Installazione da zero

1. **Token GitHub** – github.com → Settings → Developer settings → *Fine-grained tokens* → Generate new token:
   *Only select repositories* → `swt-mntr`; permessi **Actions: Read and write** e **Contents: Read-only**; scadenza 1 anno.
2. **Account Cloudflare** gratuito. Workers & Pages → Create → incolla `worker.js`.
3. Variabili `REPO`, `RAMO`, `WORKFLOW` (valori in `wrangler.toml`) e segreti `TELEGRAM_BOT_TOKEN`, `GITHUB_TOKEN`, `PROVA`.
4. Poi i punti 4 e 5 qui sopra. In alternativa, dal PC nella cartella `worker/`: `npx wrangler login`,
   `npx wrangler secret put …` per i tre segreti, `npx wrangler deploy`.

Il repository è pubblico: i tocchi viaggiano verso GitHub cifrati, con una chiave ricavata dal token del bot.

Facoltativi: `OGNI` = minuti tra un giro e l'altro (60 se non c'è, 0 = orologio spento); `MONITOR_SU` = `tutti` avvia il
monitor anche quando cambia una stella dal bot; `INDIRIZZO` = `https://…` del Worker, per ricollegarsi da solo anche se il
collegamento viene tolto a mano.
