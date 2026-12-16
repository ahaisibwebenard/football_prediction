import {api} from '../services/api.js';
import {state} from '../hooks/state.js';
import {empty,esc,heading,pct,date} from '../components/ui.js';

const todayUtc=()=>new Date().toISOString().slice(0,10);
function shiftDay(value,amount){const day=new Date(`${value}T00:00:00Z`);day.setUTCDate(day.getUTCDate()+amount);return day.toISOString().slice(0,10);}

export async function topPredictionsPage(root){
 let selectedDate='';
 root.innerHTML=heading('MATCHDAY','10 games to watch','A short list of upcoming matches, with recent form and a clear breakdown of the numbers.','<a href="#dashboard" class="button secondary">All matches</a>')+
 `<section class="hot-intro"><div><span class="pill">A QUICK READ</span><p>Pick a day and compare the strongest statistical angles. Each match appears once, with the full breakdown beside it.</p></div><div class="hot-count"><strong id="hot-count">0</strong><span>matches on this date</span></div></section><form id="hot-date-form" class="hot-date-form"><button class="button secondary" type="button" id="hot-prev" aria-label="Previous day">← Previous day</button><label for="hot-date">Match date (UTC)</label><input id="hot-date" name="date" type="date" value="${todayUtc()}" required><button class="button" type="submit">Show matches</button><button class="button secondary" type="button" id="hot-next" aria-label="Next day">Next day →</button></form><section class="hot-stake-panel"><label for="hot-stake">Stake amount</label><input id="hot-stake" type="number" min="0.01" step="0.01" value="1.00" inputmode="decimal"><p>Estimated fair odds are based on the match probabilities, not bookmaker prices. Any return shown is only an illustration.</p></section><p id="hot-summary" class="muted"></p><div id="hot-list"></div><p class="hot-disclaimer">These numbers are estimates, not certainties or betting advice. Corner markets are not shown because the fixture provider does not supply the historical data needed to estimate them.</p>`;

 const list=document.querySelector('#hot-list');
 const summary=document.querySelector('#hot-summary');
 const count=document.querySelector('#hot-count');
 const dateInput=document.querySelector('#hot-date');
 const stakeInput=document.querySelector('#hot-stake');
 const amount=value=>new Intl.NumberFormat(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}).format(value);

 function renderFixture(item){
  const prediction=item.prediction||{};
  const markets=item.markets||{};
  const result=markets.result||prediction.probabilities||{};
  const goals=markets.goals||prediction.goal_lines||{};
  const btts=markets.both_teams_to_score||{yes:prediction.btts,no:1-(prediction.btts||0)};
  const odds=markets.fair_odds||{};
  const quote=(market,key,label,probability)=>{
   const odd=Number(odds[market]?.[key]);
   return `${label} ${pct(probability)} · ${Number.isFinite(odd)&&odd>0?odd.toFixed(2):'—'}`;
  };
  const line=(label,overKey,underKey)=>`<div class="hot-line"><span>${label}</span><b>${quote('goals',overKey,'Over',goals[overKey])}</b><b>${quote('goals',underKey,'Under',goals[underKey])}</b></div>`;
  const fairOdds=Number(item.best_market_fair_odds||0);
  const stake=Number(stakeInput.value);
  const validStake=Number.isFinite(stake)&&stake>0;
  const payout=validStake?amount(stake*fairOdds):'—';
  const gain=validStake?amount(stake*(fairOdds-1)):'—';
  return `<article class="hot-row"><div class="hot-rank">${String(item.rank).padStart(2,'0')}</div><div class="hot-fixture"><div class="hot-meta">${esc(item.country||'International')} · ${esc(item.league)} <span>${date(item.kickoff)}</span></div><a href="#match/${item.id}" class="hot-teams"><strong>${esc(item.home)}</strong><span>vs</span><strong>${esc(item.away)}</strong></a><p class="hot-score">Likely score <b>${esc(prediction.scoreline||'—')}</b> (${pct(markets.most_likely_score_probability??prediction.scoreline_probability)}) · Goals: ${Number(prediction.expected_goals?.home||0).toFixed(2)}–${Number(prediction.expected_goals?.away||0).toFixed(2)}</p><div class="hot-markets"><div class="hot-line"><span>Match result</span><b>${quote('result','Home','Home',result.Home)}</b><b>${quote('result','Draw','Draw',result.Draw)}</b><b>${quote('result','Away','Away',result.Away)}</b></div>${line('Total goals 1.5','over_1_5','under_1_5')}${line('Total goals 2.5','over_2_5','under_2_5')}${line('Total goals 3.5','over_3_5','under_3_5')}<div class="hot-line"><span>Both teams score</span><b>${quote('both_teams_to_score','yes','Yes',btts.yes)}</b><b>${quote('both_teams_to_score','no','No',btts.no)}</b></div></div></div><div class="hot-pick" data-odds="${fairOdds}"><small>MOST LIKELY ANGLE · FAIR ODDS</small><strong>${esc(item.best_market)}</strong><b>${fairOdds.toFixed(2)}</b><div class="hot-meter"><span style="width:${Math.max(0,Math.min(100,item.best_market_probability*100))}%"></span></div><span class="hot-payout">Return if correct <strong data-payout>${payout}</strong></span><span class="hot-payout">Possible gain <strong data-gain>${gain}</strong></span><a href="#match/${item.id}">Match details ↗</a></div></article>`;
 }

 async function load(){
  list.innerHTML='<div class="skeleton"></div>';
  const result=await api('/predictions/top'+(selectedDate?'?date='+encodeURIComponent(selectedDate):''));
  selectedDate=result.date;
  dateInput.value=selectedDate;
  count.textContent=String(result.items.length);
  summary.textContent=`${result.items.length} ${result.items.length===1?'match':'matches'} · ${result.eligible_live_fixtures} available on ${selectedDate} UTC`;
  if(result.items.length){list.innerHTML=`<div class="hot-list">${result.items.map(renderFixture).join('')}</div>`;return;}
  const unavailable=!state.liveDataConfigured
   ?'Live fixtures are not connected. An administrator needs to add the football-data.org key in Site settings.'
   :state.syncStatus?.source==='unavailable'
    ?'The last fixture check failed. Ask an administrator to check the provider key and competition access.'
    :'Nothing is scheduled on this date. Try another day, or check back after the next fixture update.';
  const adminAction=state.user?.role==='ADMIN'&&(!state.liveDataConfigured||state.syncStatus?.source==='unavailable')
   ?`<div class="empty-actions"><a class="button secondary" href="#admin">Check fixture sync</a></div>`:'';
  list.innerHTML=empty('No matches to show',unavailable)+adminAction;
 }

 stakeInput.addEventListener('input',()=>{
  const stake=Number(stakeInput.value);
  list.querySelectorAll('.hot-pick').forEach(pick=>{
   const payout=pick.querySelector('[data-payout]');
   const gain=pick.querySelector('[data-gain]');
   const odds=Number(pick.dataset.odds);
   const valid=Number.isFinite(stake)&&stake>0;
   payout.textContent=valid?amount(stake*odds):'—';
   gain.textContent=valid?amount(stake*(odds-1)):'—';
  });
 });

 document.querySelector('#hot-date-form').addEventListener('submit',async event=>{event.preventDefault();selectedDate=dateInput.value;try{await load();}catch(error){window.showError(error);}});
 document.querySelector('#hot-prev').onclick=async()=>{selectedDate=shiftDay(selectedDate,-1);dateInput.value=selectedDate;try{await load();}catch(error){window.showError(error);}};
 document.querySelector('#hot-next').onclick=async()=>{selectedDate=shiftDay(selectedDate,1);dateInput.value=selectedDate;try{await load();}catch(error){window.showError(error);}};
 await load();
}