#!/usr/bin/env node
/*
 * Prova di sicurezza della sincronizzazione della dashboard (utente.enc).
 *
 * Esegue IL CODICE VERO di docs/index.html (cifratura + merge), non una copia:
 *   1. decifra utente.enc con la password (la stessa del secret CHIAVE_DATI);
 *   2. aggiunge al file letto una sezione e un campo sconosciuti e una voce senza ts;
 *   3. simula un telefono che fa modifiche finte e unisce come fa la dashboard;
 *   4. controlla che nulla di quello che c'era sia andato perso o cambiato per sbaglio;
 *   5. ricifra e ridecifra (anche con cifra.py, se Python è disponibile).
 * NON scrive mai utente.enc: lavora solo in memoria.
 *
 * Uso (dalla cartella del repository):
 *   node tools/test_utente.mjs                 -> chiede la password, usa ./utente.enc
 *   node tools/test_utente.mjs percorso.enc    -> un altro file
 *   node tools/test_utente.mjs --finto         -> dati inventati, nessuna password (prova del codice)
 * La password si può anche passare con la variabile CHIAVE_DATI.
 */
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import readline from 'node:readline';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(ROOT, 'docs', 'index.html'), 'utf8');
const tra = (da, a) => { const i = html.indexOf(da), j = html.indexOf(a, i); if (i < 0 || j < 0) throw new Error('Blocco non trovato in index.html: ' + da); return html.slice(i, j); };
const codice = tra('/* ---------- cifratura', 'async function scaricaDati') + '\n' + tra('/* ---- merge utente.enc', '/* ---- fine merge ---- */') +
  '\n;globalThis.API = {decifra, cifraJS, unisciRemoto, componiUscita, tsDi};';
const ctx = vm.createContext({crypto: globalThis.crypto, TextEncoder, TextDecoder, Blob, Response, CompressionStream, DecompressionStream, atob, btoa, Uint8Array, JSON, Object, Number, Math, String});
vm.runInContext(codice, ctx);
const { decifra, cifraJS, unisciRemoto, componiUscita, tsDi } = ctx.API;

let errori = 0, prove = 0;
const ok = (cond, msg) => { prove++; if (cond) console.log('  ok   ' + msg); else { errori++; console.log('  NO   ' + msg); } };
const uguale = (a, b) => JSON.stringify(ordina(a)) === JSON.stringify(ordina(b));
function ordina(x){ if (Array.isArray(x)) return x.map(ordina); if (x && typeof x === 'object') return Object.fromEntries(Object.keys(x).sort().map(k => [k, ordina(x[k])])); return x; }
function chiedi(q){ return new Promise(res => { const rl = readline.createInterface({input: process.stdin, output: process.stdout, terminal: true}); rl._writeToOutput = s => { if (s.startsWith(q)) process.stdout.write(s); }; rl.question(q, r => { rl.close(); process.stdout.write('\n'); res(r); }); }); }

const finto = process.argv.includes('--finto');
let PW, involucro, file;
if (finto) {
  PW = 'password-di-prova-123';
  const dati = {fav: {'pvp-1': {v: true, ts: 1764000000000}, 'pvp-2': {v: false, ts: 1764000001000}, 'astebus-9': {v: true, ts: 1764000002000, da: 'bot'}},
                stati: {'pvp-1': {s: 'offerta', ts: 1764000003000}, 'pvp-3': {s: null, ts: 1764000004000}},
                note: {'pvp-1': {t: 'custode Rossi', ts: 1764000005000}, 'pvp-4': {t: '', ts: 1764000006000}}};
  involucro = JSON.parse(await cifraJS(dati, PW));
  file = '(dati inventati)';
} else {
  file = path.resolve(process.argv.slice(2).find(a => !a.startsWith('--')) || path.join(ROOT, 'utente.enc'));
  involucro = JSON.parse(fs.readFileSync(file, 'utf8'));
  PW = (process.env.CHIAVE_DATI || '').trim() || await chiedi('Password dei dati (CHIAVE_DATI): ');
}

console.log(`\nFile: ${file}`);
let originale;
try { originale = involucro.ct ? await decifra(involucro, PW) : involucro; }
catch (e) { console.log('Non riesco a decifrare: password sbagliata o file danneggiato.'); process.exit(2); }
const conta = s => Object.keys(originale[s] || {}).length;
console.log(`Contenuto: ${conta('fav')} stelle, ${conta('stati')} stati, ${conta('note')} note, sezioni: ${Object.keys(originale).join(', ')}\n`);

// --- 1. il file remoto, con in più cose che la dashboard NON conosce
const remoto = JSON.parse(JSON.stringify(originale));
remoto.sezione_futura = {qualcosa: {x: 1, ts: 5}};
remoto.fav = remoto.fav || {};
const primaStella = Object.keys(remoto.fav)[0];
if (primaStella) remoto.fav[primaStella].campo_futuro = 'da conservare';
remoto.note = remoto.note || {};
remoto.note['senza-ts'] = {t: 'voce scritta senza ts'};
const remotoIntatto = JSON.parse(JSON.stringify(remoto));

// --- 2. un telefono "nuovo" (localStorage vuoto) legge il file
const loc = {fav: {}, stato: {}, nota: {}, max: {}, scheda: {}}, TS = {};
const imposta = (tipo, id, x) => {
  if (tipo === 'fav') { if (x.v) loc.fav[id] = 1; else delete loc.fav[id]; }
  else if (tipo === 'stato') { if (x.s) loc.stato[id] = x.s; else delete loc.stato[id]; }
  else if (tipo === 'nota') { if (x.t) loc.nota[id] = x.t; else delete loc.nota[id]; }
  else if (tipo === 'max') { if (x.n != null) loc.max[id] = x.n; else delete loc.max[id]; }
  else if (tipo === 'scheda') { const {ts, da, ...r} = x; loc.scheda[id] = r; }
};
const vocePer = (tipo, id) => tipo === 'fav' ? {v: !!loc.fav[id]} : tipo === 'stato' ? {s: loc.stato[id] || null}
  : tipo === 'nota' ? {t: loc.nota[id] || ''} : tipo === 'max' ? {n: loc.max[id] ?? null} : tipo === 'scheda' ? (loc.scheda[id] || null) : null;
const arrivate = unisciRemoto(remoto, TS, imposta);
ok(remoto && uguale(remoto, remotoIntatto), 'la lettura non modifica il file remoto');
ok(TS['nota:senza-ts'] === 1, 'voce senza ts letta con ts = 1 (non scartata)');

// --- 3. modifiche finte sul telefono
const ora = Date.now();
const segna = (k) => { TS[k] = Math.max(ora, (TS[k] || 0) + 1); };
loc.fav['test-finto-1'] = 1; segna('fav:test-finto-1');
loc.nota['test-finto-1'] = 'nota finta'; segna('nota:test-finto-1');
loc.max['test-finto-1'] = 12000; segna('max:test-finto-1');
loc.scheda['test-finto-1'] = {t: 'Lotto finto', f: 'PVP', u: 'https://example.invalid', sc: null}; segna('scheda:test-finto-1');
// una modifica "vecchia" fatta con l'orologio indietro su una voce che il remoto ha già, più recente: deve perdere
const unaNota = Object.keys(remoto.note).find(k => k !== 'senza-ts');
if (unaNota) { loc.nota[unaNota] = 'VALORE VECCHIO CHE DEVE PERDERE'; TS['nota:' + unaNota] = 2; }
// orologio indietro di un'ora ma modifica fatta DOPO aver letto il remoto: con il ts monotono deve vincere
const unoStato = Object.keys(remoto.stati || {})[0];
if (unoStato) { const prima = TS['stato:' + unoStato]; loc.stato[unoStato] = 'scartata'; TS['stato:' + unoStato] = Math.max(ora - 36e5, (prima || 0) + 1); }

const { out, scritte } = componiUscita(remoto, TS, vocePer);

// --- 4. controlli
console.log('Controlli:');
const cambiateApposta = new Set(['fav:test-finto-1', 'note:test-finto-1', 'max:test-finto-1', 'scheda:test-finto-1', unoStato ? 'stati:' + unoStato : '']);
let perse = 0, alterate = 0;
for (const [sez, voci] of Object.entries(remotoIntatto)) {
  if (!voci || typeof voci !== 'object' || Array.isArray(voci)) { if (!uguale(out[sez], voci)) alterate++; continue; }
  for (const [id, x] of Object.entries(voci)) {
    if (!(out[sez] && id in out[sez])) { perse++; continue; }
    if (!cambiateApposta.has(sez + ':' + id) && !uguale(out[sez][id], x)) { alterate++; console.log('       alterata:', sez, id); }
  }
}
ok(perse === 0, `nessuna voce originale persa (${perse})`);
ok(alterate === 0, `nessuna voce originale alterata, oltre a quelle cambiate apposta (${alterate})`);
const vuote = [];
for (const [id, x] of Object.entries(remotoIntatto.fav || {})) if (x.v === false) vuote.push(['fav', id]);
for (const [id, x] of Object.entries(remotoIntatto.stati || {})) if (x.s == null) vuote.push(['stati', id]);
for (const [id, x] of Object.entries(remotoIntatto.note || {})) if (x.t === '') vuote.push(['note', id]);
ok(vuote.every(([s, id]) => out[s] && out[s][id] && uguale(out[s][id], remotoIntatto[s][id])), `voci vuote (v:false, s:null, t:"") conservate: ${vuote.length}`);
ok(uguale(out.sezione_futura, remotoIntatto.sezione_futura), 'sezione sconosciuta conservata');
if (primaStella) ok(out.fav[primaStella].campo_futuro === 'da conservare', 'campo sconosciuto dentro una voce conservato');
ok(uguale(out.note['senza-ts'], {t: 'voce scritta senza ts'}), 'voce senza ts conservata com\'era');
ok(out.fav['test-finto-1']?.v === true && out.fav['test-finto-1'].da === 'dash', 'stella finta scritta con da:"dash"');
ok(out.note['test-finto-1']?.t === 'nota finta', 'nota finta scritta');
ok(out.max?.['test-finto-1']?.n === 12000, 'sezione nuova max scritta');
ok(out.scheda?.['test-finto-1']?.t === 'Lotto finto' && !('ts' in loc.scheda['test-finto-1']), 'sezione nuova scheda scritta');
if (unaNota) ok(uguale(out.note[unaNota], remotoIntatto.note[unaNota]), 'una modifica più vecchia del remoto perde');
if (unoStato) ok(out.stati[unoStato].s === 'scartata', 'una modifica fatta dopo aver letto il remoto vince anche con l\'orologio indietro');
ok(out._v === 2 || out._v > 2, `versione dello schema: _v = ${out._v}`);
ok(scritte === 4 + (unoStato ? 1 : 0), `voci scritte dalla dashboard: ${scritte}`);

// idempotenza: rifare il merge sul risultato non cambia nulla
const di_nuovo = componiUscita(out, TS, vocePer);
ok(di_nuovo.scritte === 0 && uguale(di_nuovo.out, out), 'rifare la sincronizzazione non cambia nulla (nessun commit inutile)');

// --- 5. cifratura: andata e ritorno
const cifrato = await cifraJS(out, PW);
const letto = await decifra(JSON.parse(cifrato), PW);
ok(uguale(letto, out), 'ricifrato e ridecifrato dalla dashboard: identico');
try {
  const py = process.platform === 'win32' ? 'python' : 'python3';
  const r = execFileSync(py, ['-c', 'import sys,json;sys.path.insert(0,sys.argv[1]);from cifra import decifra;print(json.dumps(decifra(sys.stdin.read(),sys.argv[2]),sort_keys=True))', ROOT, PW], {input: cifrato, stdio: ['pipe', 'pipe', 'ignore']}).toString();
  ok(uguale(JSON.parse(r), out), 'ridecifrato anche da cifra.py (bot e monitor lo leggono)');
} catch { console.log('  --   cifra.py non provato (Python o il pacchetto cryptography non disponibili)'); }

console.log(`\n${errori ? 'ERRORI: ' + errori : 'TUTTO OK'} (${prove} controlli). utente.enc non è stato modificato.`);
process.exit(errori ? 1 : 0);
