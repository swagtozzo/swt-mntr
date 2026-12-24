#!/usr/bin/env node
// Prova del Worker (campanello + orologio) con GitHub e Telegram finti. Uso: node tools/test_worker.mjs
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import { fileURLToPath, pathToFileURL } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'w-')), 'worker.mjs');
fs.copyFileSync(path.join(ROOT, 'worker', 'worker.js'), tmp);
const worker = (await import(pathToFileURL(tmp).href)).default;
let err = 0; const ok = (c, t) => { console.log((c ? '  ok  ' : '  NO  ') + t); if (!c) err++; };
const fa = min => new Date(Date.now() - min * 60000).toISOString();
let S, avvii;
const J = (o, status = 200) => new Response(status === 204 ? null : JSON.stringify(o), {status});
globalThis.fetch = async (url, o = {}) => {
  url = String(url);
  if (url.includes('api.telegram.org')) return J(S.tg);
  if (url.includes('/dispatches')) { avvii.push(url.match(/workflows\/([^/]+)/)[1]); return S.dispatch || J(null, 204); }
  if (url.includes('/commits?')) return S.commits;
  if (url.includes('bot.yml/runs')) return J({total_count: S.botAttivo ? 1 : 0});
  if (url.includes('monitor.yml/runs')) return S.runs || J({workflow_runs: [S.giro]});
  throw new Error('chiamata inattesa ' + url);
};
const env = {REPO: 'a/b', RAMO: 'main', WORKFLOW: 'bot.yml', TELEGRAM_BOT_TOKEN: 't', GITHUB_TOKEN: 'g', PROVA: 'p'};
async function prova(s, e = {}) {
  S = {tg: {ok: true, result: []}, commits: J([]), giro: {status: 'completed', created_at: fa(10)}, ...s}; avvii = [];
  return (await worker.fetch(new Request('https://w/?chiave=p'), {...env, ...e})).text();
}
let t = await prova({});
ok(!avvii.length && t.includes('nessun messaggio') && t.includes('a posto, ultimo giro 10 minuti fa'), 'tutto a posto: non avvia niente');
t = await prova({giro: {status: 'completed', created_at: fa(480)}});
ok(avvii.join() === 'monitor.yml' && t.includes('480 minuti fa'), 'ultimo giro 8 ore fa: avvia il monitor');
t = await prova({giro: {status: 'in_progress', created_at: fa(480)}}); ok(!avvii.length, 'giro in corso: non ne avvia un altro');
t = await prova({giro: {status: 'completed', created_at: fa(480)}}, {OGNI: '0'}); ok(!avvii.length, 'OGNI=0: orologio spento');
t = await prova({tg: {ok: true, result: [{update_id: 1}]}}); ok(avvii.join() === 'bot.yml', 'messaggio non letto: avvia il bot');
t = await prova({tg: {ok: false, error_code: 409}}); ok(!t.includes('errore'), 'bot in ascolto (409): normale');
t = await prova({tg: {ok: false, error_code: 401, description: 'Unauthorized'}, giro: {status: 'completed', created_at: fa(90)}});
ok(t.includes('Telegram 401') && avvii.join() === 'monitor.yml', 'token Telegram vecchio: lo dice (prima taceva) e l\'orologio va lo stesso');
t = await prova({commits: J({}, 403), giro: {status: 'completed', created_at: fa(90)}});
ok(avvii.join() === 'monitor.yml' && t.includes('Contents'), 'manca il permesso Contents: l\'orologio va lo stesso');
const c = min => J([{commit: {message: 'Stelle, stati e note dalla dashboard', committer: {date: fa(min)}}}]);
t = await prova({commits: c(3), giro: {status: 'completed', created_at: fa(20)}}); ok(avvii.join() === 'monitor.yml', 'modifica dalla dashboard: avvia il monitor');
t = await prova({commits: c(30), giro: {status: 'completed', created_at: fa(20)}}); ok(!avvii.length, 'modifica già vista: niente');
t = await prova({giro: {status: 'completed', created_at: fa(90)}, dispatch: J({message: 'no'}, 403)}); ok(t.includes('403'), 'GitHub rifiuta l\'avvio: lo dice');
const r = await (await worker.fetch(new Request('https://w/?chiave=x'), env)).text(); ok(r === 'ok', 'senza la parola di prova non risponde nulla di utile');
console.log(err ? `\nERRORI: ${err}` : '\nTUTTO OK'); process.exit(err ? 1 : 0);
