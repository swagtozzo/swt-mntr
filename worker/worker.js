/**
 * Monitor Aste — "campanello" per il bot Telegram (Cloudflare Worker, piano gratuito).
 *
 * Ogni minuto (Cron Trigger) guarda se su Telegram ci sono messaggi o tocchi di pulsanti
 * non ancora letti dal bot. Se ci sono, e il bot non sta già girando, avvia subito
 * il workflow bot.yml su GitHub (workflow_dispatch). Il bot poi resta in ascolto 4 minuti.
 *
 * Non legge né conferma i messaggi (getUpdates senza offset): la coda resta a Telegram,
 * quindi non si perde nulla anche se il Worker o GitHub hanno un problema.
 *
 * In più (dalla 2.10): se dalla dashboard arriva una modifica a utente.enc (stella, stato, nota, massimo)
 * più recente dell'ultimo giro del monitor, avvia subito anche monitor.yml, così conferme, promemoria e
 * aggiornamenti partono in pochi minuti invece che al giro orario. Niente stato da ricordare: confronta
 * la data dell'ultimo commit su utente.enc con quella dell'ultimo giro del monitor.
 *   - attende ATTESA_MODIFICHE secondi dall'ultima modifica (più tocchi di fila = un solo giro);
 *   - non avvia se un giro del monitor è in corso o in coda, né prima di DISTANZA_MINIMA minuti dall'ultimo.
 *
 * Segreti (wrangler secret put …):
 *   TELEGRAM_BOT_TOKEN  token del bot
 *   GITHUB_TOKEN        token "fine-grained" limitato al repository: Actions: Read and write
 *                       + Contents: Read-only (per leggere la data dei commit su utente.enc)
 * Variabili: REPO = "swagtozzo/swt-mntr", RAMO = "main", WORKFLOW = "bot.yml"
 *   facoltative: MONITOR = "monitor.yml", MONITOR_SU = "dashboard" (solo modifiche dalla dashboard)
 *                oppure "tutti" (anche quelle del bot)
 */
const GH = "https://api.github.com";

async function gh(env, metodo, percorso, corpo) {
  return fetch(`${GH}/repos/${env.REPO}/${percorso}`, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "monitor-aste-campanello",
    },
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
}

async function botGiaAttivo(env) {
  for (const stato of ["in_progress", "queued"]) {
    const r = await gh(env, "GET", `actions/workflows/${env.WORKFLOW}/runs?status=${stato}&per_page=1`);
    if (!r.ok) throw new Error(`GitHub runs ${r.status}`);
    if ((await r.json()).total_count > 0) return true;
  }
  return false;
}

async function cisonoMessaggi(env) {
  // senza offset: guarda il primo non letto SENZA confermarlo
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/getUpdates?timeout=0&limit=1`);
  const j = await r.json();
  if (!j.ok) return false;          // es. 409 se il bot è in ascolto proprio adesso: ci pensa lui
  return (j.result || []).length > 0;
}

async function controlla(env) {
  if (await botGiaAttivo(env)) return "bot già attivo";
  if (!(await cisonoMessaggi(env))) return "nessun messaggio";
  const r = await gh(env, "POST", `actions/workflows/${env.WORKFLOW}/dispatches`, { ref: env.RAMO || "main" });
  if (r.status !== 204) throw new Error(`dispatch ${r.status} ${await r.text()}`);
  return "bot avviato";
}

const ATTESA_MODIFICHE = 60;   // secondi di calma dopo l'ultima modifica prima di avviare il monitor
const DISTANZA_MINIMA = 5;     // minuti minimi tra due giri del monitor avviati da qui

async function controllaMonitor(env) {
  const monitor = env.MONITOR || "monitor.yml", ramo = env.RAMO || "main";
  const soloDash = (env.MONITOR_SU || "dashboard") !== "tutti";
  const c = await gh(env, "GET", `commits?path=utente.enc&sha=${ramo}&per_page=10`);
  if (!c.ok) return `monitor: commit non leggibili (${c.status}: al token serve Contents: Read-only)`;
  const commit = (await c.json()).find(x => !soloDash || /dashboard/i.test(x.commit.message));
  if (!commit) return "monitor: nessuna modifica dalla dashboard";
  const quando = Date.parse(commit.commit.committer.date), ora = Date.now();
  const g = await gh(env, "GET", `actions/workflows/${monitor}/runs?per_page=1&branch=${ramo}`);
  if (!g.ok) throw new Error(`GitHub runs monitor ${g.status}`);
  const ultimo = (await g.json()).workflow_runs?.[0];
  if (ultimo && ultimo.status !== "completed") return "monitor già in corso o in coda";
  const ultimoGiro = ultimo ? Date.parse(ultimo.created_at) : 0;
  if (ultimoGiro >= quando) return "monitor: modifica già vista";
  if (ora - quando < ATTESA_MODIFICHE * 1000) return "monitor: aspetto che finiscano le modifiche";
  if (ora - ultimoGiro < DISTANZA_MINIMA * 60000) return "monitor: ultimo giro troppo recente, riprovo tra poco";
  const r = await gh(env, "POST", `actions/workflows/${monitor}/dispatches`, { ref: ramo });
  if (r.status !== 204) throw new Error(`dispatch monitor ${r.status} ${await r.text()}`);
  return "monitor avviato (modifica dalla dashboard)";
}

async function tutto(env) {
  const esiti = await Promise.allSettled([controlla(env), controllaMonitor(env)]);
  return esiti.map(e => e.status === "fulfilled" ? e.value : "errore: " + e.reason).join(" · ");
}

export default {
  async scheduled(_evento, env, ctx) {
    ctx.waitUntil(tutto(env).then(x => console.log(x)));
  },
  // utile per una prova a mano dal browser: https://<worker>.workers.dev/?chiave=<PROVA>
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!env.PROVA || u.searchParams.get("chiave") !== env.PROVA) return new Response("ok");
    try { return new Response(await tutto(env)); }
    catch (e) { return new Response(String(e), { status: 500 }); }
  },
};
