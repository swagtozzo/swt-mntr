#!/usr/bin/env node
// Prova del Worker (sportello Telegram + orologio) con GitHub e Telegram finti. Uso: node tools/test_worker.mjs
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import crypto from 'node:crypto'; import { fileURLToPath, pathToFileURL } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'w-')), 'worker.mjs');
fs.copyFileSync(path.join(ROOT, 'worker', 'worker.js'), tmp);
const worker = (await import(pathToFileURL(tmp).href)).default;
let err = 0; const ok = (c, t) => { console.log((c ? '  ok  ' : '  NO  ') + t); if (!c) err++; };
const fa = min => new Date(Date.now() - min * 60000).toISOString();
let S, avvii, TG, input;
const J = (o, status = 200) => new Response(status === 204 ? null : JSON.stringify(o), {status});
globalThis.fetch = async (url, o = {}) => {
  url = String(url);
  if (url.includes('api.telegram.org')) {
    const m = url.split('/').pop(); TG.push([m, JSON.parse(o.body)]);
    return J(S.tg || {ok: true, result: m === 'getWebhookInfo' ? S.web : true});
  }
  if (url.includes('/dispatches')) { avvii.push(url.match(/workflows\/([^/]+)/)[1]); input = JSON.parse(o.body).inputs; return S.dispatch || J(null, 204); }
  if (url.includes('/commits?')) return S.commits;
  if (url.includes('bot.yml/runs')) return J({total_count: S.botAttivo ? 1 : 0});
  if (url.includes('monitor.yml/runs')) return S.runs || J({workflow_runs: [S.giro]});
  throw new Error('chiamata inattesa ' + url);
};
const env = {REPO: 'a/b', RAMO: 'main', WORKFLOW: 'bot.yml', TELEGRAM_BOT_TOKEN: 't', GITHUB_TOKEN: 'g', PROVA: 'p'};
const COLLEGATO = {url: 'https://w/telegram', pending_update_count: 0};
const prepara = s => { S = {web: COLLEGATO, commits: J([]), giro: {status: 'completed', created_at: fa(10)}, ...s}; avvii = []; TG = []; input = null; };
async function prova(s, e = {}) { prepara(s); return (await worker.fetch(new Request('https://w/?chiave=p'), {...env, ...e})).text(); }
async function cron(s, e = {}) {
  prepara(s); let p; const log = console.log, r = []; console.log = x => r.push(x);
  try { worker.scheduled({}, {...env, ...e}, {waitUntil: x => { p = x; }}); await p; } finally { console.log = log; }
  return r.join('');
}

console.log('1. orologio');
let t = await prova({}); ok(!avvii.length && t.includes('a posto, ultimo giro 10 minuti fa'), 'tutto a posto: non avvia niente');
t = await prova({giro: {status: 'completed', created_at: fa(480)}}); ok(avvii.join() === 'monitor.yml' && t.includes('480 minuti fa'), 'ultimo giro 8 ore fa: avvia il monitor');
t = await prova({giro: {status: 'in_progress', created_at: fa(480)}}); ok(!avvii.length, 'giro in corso: non ne avvia un altro');
t = await prova({giro: {status: 'completed', created_at: fa(480)}}, {OGNI: '0'}); ok(!avvii.length, 'OGNI=0: orologio spento');
t = await prova({tg: {ok: false, error_code: 401, description: 'Unauthorized'}, giro: {status: 'completed', created_at: fa(90)}});
ok(t.includes('Telegram 401') && avvii.join() === 'monitor.yml', 'token Telegram vecchio: lo dice, e l\'orologio va lo stesso');
t = await prova({commits: J({}, 403), giro: {status: 'completed', created_at: fa(90)}}); ok(avvii.join() === 'monitor.yml' && t.includes('Contents'), 'manca il permesso Contents: l\'orologio va lo stesso');
const c = min => J([{commit: {message: 'Stelle, stati e note dalla dashboard', committer: {date: fa(min)}}}]);
t = await prova({commits: c(3), giro: {status: 'completed', created_at: fa(20)}}); ok(avvii.join() === 'monitor.yml', 'modifica dalla dashboard: avvia il monitor');
t = await prova({commits: c(30), giro: {status: 'completed', created_at: fa(20)}}); ok(!avvii.length, 'modifica già vista: niente');
t = await prova({giro: {status: 'completed', created_at: fa(90)}, dispatch: J({message: 'no'}, 403)}); ok(t.includes('403'), 'GitHub rifiuta l\'avvio: lo dice');
prepara({}); ok(await (await worker.fetch(new Request('https://w/?chiave=x'), env)).text() === 'ok' && !TG.length, 'senza la parola di prova: niente');

console.log('2. collegamento');
const segreto = crypto.createHash('sha256').update('webhook:t').digest('hex');
t = await prova({web: {url: ''}}); let w = TG.find(x => x[0] === 'setWebhook')?.[1];
ok(w?.url === 'https://w/telegram' && w.secret_token === segreto && t.includes('tasti: collegati'), 'la pagina di prova collega i tasti');
t = await cron({}); ok(!TG.some(x => x[0] === 'setWebhook') && t.includes('tasti: collegati'), 'il cron non tocca un collegamento che va');
t = await cron({web: {url: '', pending_update_count: 1}}); ok(avvii.join() === 'bot.yml' && !input && t.includes('NON collegati'), 'mai collegato: fa da campanello come prima');
t = await cron({web: {url: '', pending_update_count: 1}, botAttivo: true}); ok(!avvii.length, 'bot già in ascolto: non ne avvia un altro');

console.log('3. tocchi');
const L = 'pvp-4654625', url = {text: '🔗 Apri', url: 'https://pvp'};
const base = [[url], [{text: '☆ Segui', callback_data: 's:' + L}, {text: '📋 Stato', callback_data: 'm:' + L}]];
const invia = async (u, s = {}, h = segreto) => { prepara(s); const l = console.error; console.error = () => {}; try { return await worker.fetch(new Request('https://w/telegram', {method: 'POST', body: JSON.stringify(u), headers: {'X-Telegram-Bot-Api-Secret-Token': h}}), env, {waitUntil() {}}); } finally { console.error = l; } };
const tocca = (kb, data, s) => invia({update_id: 1, callback_query: {id: 'q', data, message: {message_id: 5, chat: {id: 111}, reply_markup: {inline_keyboard: kb}}}}, s);
const kb = () => TG.find(x => x[0] === 'editMessageReplyMarkup')?.[1].reply_markup.inline_keyboard;
const nomi = k => k.flat().map(b => b.text).join('|');
const apri = s => { const d = Buffer.from(s, 'base64'), k = crypto.createHash('sha256').update('tocco:t').digest(), x = crypto.createDecipheriv('aes-256-gcm', k, d.subarray(0, 12)); x.setAuthTag(d.subarray(-16)); return JSON.parse(Buffer.concat([x.update(d.subarray(12, -16)), x.final()])); };
await tocca(base, 's:' + L); let k1 = kb();
ok(nomi(k1) === '🔗 Apri|★ Seguita|📋 Stato' && k1[1][0].callback_data === 'u:' + L, '☆ Segui → ★ Seguita, subito');
ok(TG.some(x => x[0] === 'answerCallbackQuery' && x[1].text === '⭐ La segui') && avvii.join() === 'bot.yml', 'conferma e salvataggio affidato al bot');
let u = apri(input.update); ok(u.callback_query.data === 's:' + L && u._ts > 0 && !input.update.includes('111'), 'il tocco viaggia cifrato, con l\'ora');
await tocca(k1, 'm:' + L); let k2 = kb(); ok(nomi(k2).includes('Sopralluogo') && nomi(k2).endsWith('↩ Indietro ★') && !avvii.length, 'menu degli stati: si apre senza aspettare GitHub');
await tocca(k2, 't:s:' + L); let k3 = kb(); ok(nomi(k3) === '🔗 Apri|★ Seguita|📋 Sopralluogo', 'stato scelto, la stella resta');
await tocca(k3, 'm:' + L); ok(nomi(kb()).includes('✓ Sopralluogo'), 'riaprendo il menu lo stato attuale è spuntato');
await tocca(kb(), 'b:' + L); ok(nomi(kb()) === nomi(k3), 'Indietro: tutto com\'era');
await tocca(k3, 'u:' + L); ok(nomi(kb()) === '🔗 Apri|☆ Segui|📋 Sopralluogo', '★ Seguita → ☆ Segui, lo stato resta');
await tocca([[{text: '★ Seguita', callback_data: 's:' + L}]], 's:' + L); ok(nomi(kb()).startsWith('☆ Segui'), 'pulsante vecchio "★ Seguita": smette');
const sha = 'a'.repeat(20); await tocca([[{text: '☆ Segui', callback_data: 'h:' + sha}]], 'h:' + sha); ok(kb()[0][0].callback_data === 'k:' + sha, 'ID lunghi (abbreviati) riconosciuti');
let r = await tocca(base, 's:' + L, {dispatch: J({}, 500)}); ok(r.status === 500 && !TG.length, 'GitHub giù: nessun finto "fatto", Telegram rimanda il tocco');
r = await invia({callback_query: {id: 'q', data: 's:x'}}, {}, 'sbagliato'); ok(r.status === 403 && !avvii.length && !TG.length, 'richieste che non vengono da Telegram: respinte');
await invia({message: {message_id: 9, chat: {id: 111}, text: '/segui'}}); ok(avvii.join() === 'bot.yml' && TG[0][0] === 'setMessageReaction', 'comando scritto: 👀 subito, poi il bot');
if (process.argv[2]) fs.writeFileSync(process.argv[2], input.update);      // per test_bot.py: Python deve saper leggere ciò che cifra il Worker
console.log(err ? `\nERRORI: ${err}` : '\nTUTTO OK'); process.exit(err ? 1 : 0);
