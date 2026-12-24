/**
 * Monitor Aste — sportello Telegram e orologio (Cloudflare Worker, piano gratuito). Versione 3.1
 *
 * 1. SPORTELLO. Telegram manda qui ogni tocco e ogni messaggio nell'istante in cui li fai (webhook).
 *    Il Worker risponde subito: il pulsante cambia in circa un secondo (☆ Segui → ★ Seguita, menu degli stati).
 *    Poi avvia bot.yml su GitHub passandogli il tocco, e il bot lo salva in utente.enc (20-40 secondi).
 *    Se GitHub non accetta l'avvio, il Worker risponde "errore" a Telegram, che riprova da solo.
 * 2. OROLOGIO. Ogni minuto controlla che il monitor sia partito da meno di OGNI minuti, altrimenti lo avvia
 *    (GitHub salta gran parte dei giri programmati). Lo avvia anche dopo una modifica fatta in dashboard.
 * 3. RETE DI SICUREZZA. Il collegamento si attiva aprendo UNA volta la pagina di prova. Finché non lo fai (o se si
 *    stacca) funziona come campanello: se c'è un messaggio non letto avvia bot.yml, che lo legge lui.
 *    Se il Worker si guasta, bot.yml se ne accorge e legge i messaggi rimasti in coda.
 *
 * Il Worker non vede né la password dei dati né utente.enc: sa solo quale pulsante hai toccato.
 *
 * Segreti:   TELEGRAM_BOT_TOKEN  token attuale del bot
 *            GITHUB_TOKEN        "fine-grained" sul solo repository: Actions: Read and write + Contents: Read-only
 *            PROVA               parola per la pagina di prova
 * Variabili: REPO, RAMO, WORKFLOW ("bot.yml"); facoltative: INDIRIZZO (https://… di questo Worker), OGNI ("60", 0 = spento),
 *            MONITOR ("monitor.yml"), MONITOR_SU ("dashboard" oppure "tutti")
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

async function avvia(env, workflow, ramo, inputs) {
  const r = await gh(env, "POST", `actions/workflows/${workflow}/dispatches`, inputs ? { ref: ramo, inputs } : { ref: ramo });
  if (!r.ok) throw new Error(`GitHub non avvia ${workflow}: ${r.status} ${(await r.text()).slice(0, 200)}`);
}

async function tg(env, metodo, corpo) {
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${metodo}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo || {}),
  });
  return r.json();
}

/* ---------- pulsanti: stesse regole di utente.py e bot.py ---------- */
const CODICI = { v: "Da valutare", s: "Sopralluogo", o: "Offerta fatta", w: "Vinta", x: "Scartata", 0: null };
const esa = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
const byte = s => new TextEncoder().encode(s);

// callback_data al massimo 64 byte: "<corto><id>" oppure "<lungo><sha1 20 caratteri>"
async function dato(corto, lungo, id) {
  if (id.sha) return lungo + id.sha;
  if (byte(corto + id.testo).length <= 64) return corto + id.testo;
  return lungo + esa(await crypto.subtle.digest("SHA-1", byte(id.testo))).slice(0, 20);
}

function leggi(d) {
  let m;
  if ((m = d.match(/^([su]):([\s\S]+)$/))) return { cosa: "segui", on: m[1] === "s", id: { testo: m[2] } };
  if ((m = d.match(/^([hk]):([\s\S]+)$/))) return { cosa: "segui", on: m[1] === "h", id: { sha: m[2] } };
  if ((m = d.match(/^([tT]):([vsowx0]):([\s\S]+)$/))) return { cosa: "stato", stato: CODICI[m[2]], id: m[1] === "t" ? { testo: m[3] } : { sha: m[3] } };
  if ((m = d.match(/^([mMbB]):([\s\S]+)$/))) return { cosa: /m/i.test(m[1]) ? "menu" : "indietro", id: /[mb]/.test(m[1]) ? { testo: m[2] } : { sha: m[2] } };
  return null;
}

// com'è adesso il lotto, letto dalla tastiera che si vede sul messaggio
function adesso(tastiera) {
  const b = (tastiera || []).flat().filter(x => x.callback_data);
  const segue = b.some(x => x.text.startsWith("★") || (/^[bB]:/.test(x.callback_data) && x.text.includes("★")));
  const nomi = Object.values(CODICI).filter(Boolean);
  const spunta = b.find(x => x.text.startsWith("✓ ")), scritto = b.find(x => x.text.startsWith("📋 "));
  const stato = nomi.find(n => (spunta && spunta.text === "✓ " + n) || (scritto && scritto.text === "📋 " + n)) || null;
  return { segue, stato };
}

async function tastiera(vecchia, id, segue, stato, menu) {
  const righe = (vecchia || []).map(r => r.filter(b => !b.callback_data)).filter(r => r.length);
  if (menu) {
    const b = async c => ({ text: (CODICI[c] === stato ? "✓ " : "") + CODICI[c], callback_data: await dato(`t:${c}:`, `T:${c}:`, id) });
    righe.push([await b("v"), await b("s"), await b("o")],
      [await b("w"), await b("x"), { text: "Togli stato", callback_data: await dato("t:0:", "T:0:", id) }],
      [{ text: "↩ Indietro" + (segue ? " ★" : ""), callback_data: await dato("b:", "B:", id) }]);
  } else {
    righe.push([
      segue ? { text: "★ Seguita", callback_data: await dato("u:", "k:", id) } : { text: "☆ Segui", callback_data: await dato("s:", "h:", id) },
      { text: "📋 " + (stato || "Stato"), callback_data: await dato("m:", "M:", id) }]);
  }
  return { inline_keyboard: righe };
}

// Il repository è pubblico: il tocco viaggia cifrato (AES-GCM, chiave ricavata dal token del bot, che ha anche bot.py).
// Così nessuno legge chat e messaggi, e bot.py scarta tutto ciò che non arriva da qui.
async function cifra(env, testo) {
  const k = await crypto.subtle.importKey("raw", await crypto.subtle.digest("SHA-256", byte("tocco:" + env.TELEGRAM_BOT_TOKEN)), "AES-GCM", false, ["encrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const c = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, k, byte(testo)));
  let x = ""; for (const b of [...iv, ...c]) x += String.fromCharCode(b);
  return btoa(x);
}

async function affidaAlBot(env, u) {
  await avvia(env, env.WORKFLOW || "bot.yml", env.RAMO || "main", { update: await cifra(env, JSON.stringify({ ...u, _ts: Date.now() })) });
}

async function ricevi(env, u) {
  const cb = u.callback_query;
  if (cb) {
    const x = leggi(cb.data || ""), msg = cb.message, kb = msg?.reply_markup?.inline_keyboard;
    if (!x) { await tg(env, "answerCallbackQuery", { callback_query_id: cb.id }); return; }
    let { segue, stato } = adesso(kb), testo, salva = false;
    if (x.cosa === "segui") {
      // pulsanti vecchi: "s:" con scritto "★ Seguita" voleva dire "smetti"
      const premuto = (kb || []).flat().find(b => b.callback_data === cb.data);
      segue = x.on && !(premuto && premuto.text.startsWith("★"));
      testo = segue ? "⭐ La segui" : "Non la segui più"; salva = true;
    } else if (x.cosa === "stato") { stato = x.stato; testo = stato ? "📋 " + stato : "Stato tolto"; salva = true; }
    const nuova = await tastiera(kb, x.id, segue, stato, x.cosa === "menu");
    // il salvataggio per primo: se GitHub rifiuta, si solleva e Telegram rimanda il tocco (niente finti "fatto")
    if (salva) await affidaAlBot(env, u);
    await Promise.allSettled([
      tg(env, "answerCallbackQuery", { callback_query_id: cb.id, ...(testo ? { text: testo } : {}) }),
      msg ? tg(env, "editMessageReplyMarkup", { chat_id: msg.chat.id, message_id: msg.message_id, reply_markup: nuova }) : null,
    ]);
    return;
  }
  const m = u.message;
  if (m && m.text) {
    await affidaAlBot(env, u);
    // 👀 = ricevuto, la risposta arriva tra poco
    await Promise.allSettled([tg(env, "setMessageReaction", { chat_id: m.chat.id, message_id: m.message_id, reaction: [{ type: "emoji", emoji: "👀" }] })]);
  }
}

/* ---------- webhook ---------- */
async function segreto(env) { return esa(await crypto.subtle.digest("SHA-256", byte("webhook:" + env.TELEGRAM_BOT_TOKEN))); }

async function assicuraWebhook(env, origine) {
  const base = (env.INDIRIZZO || origine || "").replace(/\/+$/, "");
  const i = await tg(env, "getWebhookInfo");
  if (!i.ok) throw new Error(`Telegram ${i.error_code} ${i.description || ""}: il segreto TELEGRAM_BOT_TOKEN del Worker è quello attuale?`);
  const w = i.result || {}, coda = w.pending_update_count || 0;
  // dalla pagina di prova si reimposta sempre: ripara anche un collegamento fatto con un token vecchio
  if (w.url && !origine && (!base || w.url === base + "/telegram")) {
    const guasto = w.last_error_date && Date.now() / 1000 - w.last_error_date < 300 ? ` (ultimo errore: ${w.last_error_message})` : "";
    return `tasti: collegati${coda ? `, ${coda} in coda` : ""}${guasto}`;
  }
  if (base) {
    const r = await tg(env, "setWebhook", { url: base + "/telegram", secret_token: await segreto(env), allowed_updates: ["message", "callback_query"], max_connections: 10 });
    if (!r.ok) throw new Error(`Telegram non accetta l'indirizzo ${base}/telegram: ${r.description}`);
    return "tasti: collegati";
  }
  const nota = "tasti: NON collegati, apri la pagina di prova";
  if (!coda) return nota;
  const wf = env.WORKFLOW || "bot.yml";
  for (const s of ["in_progress", "queued"]) {
    const r = await gh(env, "GET", `actions/workflows/${wf}/runs?status=${s}&per_page=1`);
    if (r.ok && (await r.json()).total_count > 0) return nota + " (bot già attivo)";
  }
  await avvia(env, wf, env.RAMO || "main");
  return nota + " (messaggio non letto: bot avviato)";
}

/* ---------- orologio del monitor ---------- */
const ATTESA_MODIFICHE = 60;   // secondi di calma dopo l'ultima modifica prima di avviare il monitor
const DISTANZA_MINIMA = 5;     // minuti minimi tra due giri del monitor avviati da qui

async function controllaMonitor(env) {
  const monitor = env.MONITOR || "monitor.yml", ramo = env.RAMO || "main";
  const soloDash = (env.MONITOR_SU || "dashboard") !== "tutti";
  const c = await gh(env, "GET", `commits?path=utente.enc&sha=${ramo}&per_page=10`);
  // senza il permesso Contents il controllo sulla dashboard non si può fare, ma l'orologio deve andare lo stesso
  const nota = c.ok ? "" : ` (commit non leggibili, ${c.status}: al token serve Contents: Read-only)`;
  const commit = !c.ok ? null : (await c.json()).find(x => !soloDash || /dashboard/i.test(x.commit.message));
  const quando = commit ? Date.parse(commit.commit.committer.date) : 0, ora = Date.now();
  const g = await gh(env, "GET", `actions/workflows/${monitor}/runs?per_page=1&branch=${ramo}`);
  if (!g.ok) throw new Error(`GitHub runs monitor ${g.status}`);
  const ultimo = (await g.json()).workflow_runs?.[0];
  if (ultimo && ultimo.status !== "completed") return "monitor già in corso o in coda";
  const ultimoGiro = ultimo ? Date.parse(ultimo.created_at) : 0;
  const ogni = Number(env.OGNI ?? 60);
  if (ogni > 0 && ora - ultimoGiro >= ogni * 60000) {
    await avvia(env, monitor, ramo);
    return `monitor avviato (ultimo giro ${ultimo ? Math.round((ora - ultimoGiro) / 60000) + " minuti fa" : "mai"})` + nota;
  }
  if (ultimoGiro >= quando) return `monitor: a posto, ultimo giro ${Math.round((ora - ultimoGiro) / 60000)} minuti fa` + nota;
  if (ora - quando < ATTESA_MODIFICHE * 1000) return "monitor: aspetto che finiscano le modifiche";
  if (ora - ultimoGiro < DISTANZA_MINIMA * 60000) return "monitor: ultimo giro troppo recente, riprovo tra poco";
  await avvia(env, monitor, ramo);
  return "monitor avviato (modifica dalla dashboard)";
}

async function tutto(env, origine) {
  const esiti = await Promise.allSettled([assicuraWebhook(env, origine), controllaMonitor(env)]);
  return esiti.map(e => e.status === "fulfilled" ? e.value : "errore: " + e.reason).join(" · ");
}

export default {
  async scheduled(_evento, env, ctx) {
    ctx.waitUntil(tutto(env).then(x => console.log(x)));
  },
  async fetch(req, env, ctx) {
    const u = new URL(req.url);
    if (req.method === "POST") {
      // solo Telegram conosce questo segreto: le altre richieste si scartano
      if (req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== await segreto(env)) return new Response("no", { status: 403 });
      try { await ricevi(env, await req.json()); }
      catch (e) { console.error(String(e)); return new Response("riprova", { status: 500 }); }
      ctx?.waitUntil?.(controllaMonitor(env).catch(e => console.error(String(e))));
      return new Response("ok");
    }
    // Pagina di prova: https://<worker>.workers.dev/?chiave=<PROVA>. Fa subito quello che fa il cron (e collega i tasti).
    if (!env.PROVA || u.searchParams.get("chiave") !== env.PROVA) return new Response("ok");
    return new Response(await tutto(env, u.origin));
  },
};
