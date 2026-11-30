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
 * Segreti (wrangler secret put …):
 *   TELEGRAM_BOT_TOKEN  token del bot
 *   GITHUB_TOKEN        token "fine-grained" limitato al repository, permesso Actions: Read and write
 * Variabili (wrangler.toml): REPO = "swagtozzo/swt-mntr", RAMO = "main", WORKFLOW = "bot.yml"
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

export default {
  async scheduled(_evento, env, ctx) {
    ctx.waitUntil(controlla(env).then(x => console.log(x)));
  },
  // utile per una prova a mano dal browser: https://<worker>.workers.dev/?chiave=<PROVA>
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!env.PROVA || u.searchParams.get("chiave") !== env.PROVA) return new Response("ok");
    try { return new Response(await controlla(env)); }
    catch (e) { return new Response(String(e), { status: 500 }); }
  },
};
