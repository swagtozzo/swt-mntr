#!/usr/bin/env node
// Prova della dashboard per il Passo 4 (alias dei doppioni, filtro seguite, Chiuse di recente).
// Esegue le funzioni vere di docs/index.html su dati inventati. Uso: node tools/test_dashboard.mjs
import fs from 'node:fs'; import vm from 'node:vm'; import path from 'node:path'; import { fileURLToPath } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(ROOT, 'docs', 'index.html'), 'utf8');
const js = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1];
function fn(name){ const i = js.indexOf('function '+name+'('); let d=0,j=js.indexOf('{',i); for(let k=j;k<js.length;k++){ if(js[k]==='{')d++; else if(js[k]==='}'){d--; if(!d) return js.slice(i,k+1);} } }
function linea(start){ const i=js.indexOf(start); return js.slice(i, js.indexOf('\n',i)); }
const code = [linea('const tutte ='), linea('const trova ='), fn('risolviId'), linea('const seguitaD ='), fn('applicaAlias'), fn('filtered'), linea('const isNew')].join('\n');
const ctx = vm.createContext({console, Date, Set, Object, Math, String, parseFloat, isNaN, JSON,
  favs:{'astebus-1':1764000000000}, stati:{'astebus-1':'offerta','pvp-9':'vinta'}, notes:{'astebus-1':'nota vecchia'}, maxv:{}, 
  TS:{'fav:astebus-1':100,'stato:astebus-1':100,'nota:astebus-1':100,'stato:pvp-9':5},
  ASTE:[], CHIUSE:[], ALIAS:{'astebus-1':'pvp-5'}, TOKEN:'', syncTmr:null, salvaLocale(){ctx.salvato=(ctx.salvato||0)+1}, sincronizza(){}, setTimeout, clearTimeout,
  st:{q:'',pmin:'',pmax:'',cats:[],srcs:[],regione:'',km:'',noprice:false,quick:[],lista:[],stati:[],day:''},
  parseD: s => s ? new Date(s) : null});
vm.runInContext(code + ';globalThis.F={applicaAlias,filtered,seguitaD,risolviId,trova}', ctx);
const F = ctx.F; let err = 0; const ok=(c,t)=>{ console.log((c?'  ok  ':'  NO  ')+t); if(!c) err++; };
ok(F.risolviId('astebus-1')==='pvp-5' && F.risolviId('x')==='x', 'risolviId');
const n = F.applicaAlias();
ok(n===3 && ctx.favs['pvp-5'] && ctx.stati['pvp-5']==='offerta' && ctx.notes['pvp-5']==='nota vecchia' && ctx.TS['fav:pvp-5']===100, 'stella/stato/nota copiati sull\'ID PVP con lo stesso ts');
ok(ctx.favs['astebus-1'] && ctx.notes['astebus-1']==='nota vecchia', 'voci sul vecchio ID lasciate com\'erano');
ok(F.applicaAlias()===0, 'seconda volta: niente da copiare');
ctx.notes['pvp-5']='nota nuova'; ctx.TS['nota:pvp-5']=200; ok(F.applicaAlias()===0 && ctx.notes['pvp-5']==='nota nuova', 'nota più recente sul PVP non sovrascritta');
ctx.ASTE.push({id:'pvp-5',categoria:'x',fonte:'PVP',_t:'maserati',prezzo_base:1,scadenza:'2026-12-10T10:00',_d:'x'},{id:'pvp-6',categoria:'x',fonte:'PVP',_t:'fiat',prezzo_base:1,scadenza:'2026-12-10T10:00'});
ctx.CHIUSE.push({id:'pvp-9',categoria:'x',fonte:'PVP',_t:'barca',prezzo_base:1,scadenza:'2026-11-20T10:00',chiusa:true});
ctx.st.quick=['preferiti']; ok(F.filtered().map(a=>a.id).join()==='pvp-5', 'filtro ★ seguite usa la regola unica');
ctx.st.quick=['chiuse']; ok(F.filtered().map(a=>a.id).join()==='pvp-9', 'Chiuse di recente: solo le chiuse, anche con stato Vinta');
ctx.st.quick=[]; ok(F.filtered().length===2, 'lista normale: le chiuse non ci sono');
{ // filtri rimasti salvati (24/12/2026: "AsteBusiness" + "chiude dom 6 dic" lasciavano la pagina vuota)
  const c = vm.createContext({st:{srcs:['AsteBusiness','Sparita'], day:'2020-12-06'}, tutte:() => [{fonte:'AsteBusiness'},{fonte:'PVP'}], Set, Date, String});
  vm.runInContext([linea('const dayKey'), fn('pulisciFiltri'), 'pulisciFiltri()'].join('\n'), c);
  ok(c.st.day === '' && c.st.srcs.join() === 'AsteBusiness', 'giorno passato e portale sparito: tolti dai filtri');
  ok(/st\.day = ''; st\.srcs = \[\];/.test(js), 'giorno e portale non restano salvati da una visita all\'altra');
}
ok(F.trova('pvp-9').chiusa, 'trova() cerca anche tra le chiuse (scheda apribile)');
// termine per le offerte, ritirate, conto alla rovescia (3.0)
const c2 = vm.createContext({Date, Object, Math, String, Infinity});
vm.runInContext([linea('const parseD ='), fn('countdown'), linea('const limite ='), linea('const ritirata ='), fn('conto')].join('\n') + ';globalThis.G={limite,conto}', c2);
const G = c2.G, iso = h => { const d = new Date(Date.now() + h*36e5); return new Date(d - d.getTimezoneOffset()*6e4).toISOString().slice(0,16); };
ok(G.limite({termine:'2027-02-22T12:00', scadenza:'2027-02-23T09:00'})==='2027-02-22T12:00' && G.limite({scadenza:'2027-02-23'})==='2027-02-23', 'limite: termine per le offerte, altrimenti la vendita');
ok(G.conto({termine:iso(10), scadenza:iso(40)}).big===10, 'conto alla rovescia sul termine per le offerte');
ok(G.conto({termine:iso(-5), scadenza:iso(20)}).unit==='offerte chiuse', 'termine passato ma vendita ancora da fare: "offerte chiuse"');
ok(G.conto({scadenza:iso(90), ritiro:{n:2}}).unit==='ritirata', 'annuncio ritirato');
console.log(err ? `\nERRORI: ${err}` : '\nTUTTO OK'); process.exit(err ? 1 : 0);
