// 📡 Signals → https://194-242-56-10.sslip.io/m/gh
'use strict';
const t=(key,params)=>SDI18n.t(key,params);
const tx=value=>SDI18n.systemText(value);
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>Number.isFinite(v)?new Intl.NumberFormat(SDI18n.locale,{style:'currency',currency:'USD',maximumFractionDigits:2}).format(v):'—';
const when=v=>v?new Date(typeof v==='number'?v*1000:v).toLocaleString(SDI18n.locale,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const actions={ENTER:'Entry pending',EXIT:'Exit position',BUY:'Buy candidate',SELL:'Reduce candidate',HOLD:'Hold'};
const statuses={queued:'Waiting',running:'Analyzing',complete:'Complete',error:'Incomplete',interrupted:'Interrupted',cancelled:'Stopped'};
const orderStatuses={pending:'Pending',filled:'Filled',cancelled:'Cancelled',expired:'Expired'};
let providerDirty=false,providerLoaded=false,providerSaving=false,analysisDirty=false,analysisSaving=false,dataDirty=false,dataSaving=false,dataLoading=false;
let strategyDirty=false,strategySaving=false,backtestLoading=false,lastBacktest=null,lastBacktestError='';
let configDirty=false,configSaving=false,serviceDisconnected=false;
const providerDirtyRoles=new Set();
let state=null,selected=null,loaded=false,renderKey='',connectionKey='',ledgerKey='',engineKey='',historyKey='',busy=false;
const fields=[['initial_cash','Initial paper cash · USD',100,10000000,100],['candidates','AI candidates per scan',1,6,1],['plan_minutes','AI plan interval · minutes',5,240,1],['poll_seconds','Quote interval · seconds',30,600,1],['max_positions','Maximum positions',1,10,1],['max_position_pct','Position limit · %',1,30,1],['max_exposure_pct','Exposure limit · %',1,100,1],['risk_per_trade_pct','Planned risk per trade · %',.1,2,.1],['daily_loss_pct','Daily loss threshold · %',.5,10,.5],['max_drawdown_pct','Drawdown threshold · %',1,50,1]];
const advanced=[['min_reward_risk','Minimum reward / risk',1,5,.1],['order_minutes','AI order expiry · minutes',5,240,1],['max_hold_hours','AI maximum hold · hours',1,240,1],['max_quote_age','Maximum quote age · seconds',30,300,1],['fee_usd','Fee per trade · USD',0,100,.01],['slippage_bps','Slippage · basis points',0,500,1]];
const shared=new Set(['initial_cash','max_position_pct','max_exposure_pct','fee_usd','slippage_bps']);
const strategyFields=new Set(['candidates','plan_minutes','max_hold_hours','min_reward_risk','order_minutes']);
const inputs=items=>'<div class="grid2">'+items.map(([key,label,min,max,step])=>'<label><span data-i18n="'+esc(label)+'">'+esc(t(label))+'</span><input id="'+key+'" form="config" type="number" required min="'+min+'" max="'+max+'" step="'+step+'"></label>').join('')+'</div>';
$('auto-fields').innerHTML=inputs(fields.filter(([key])=>!strategyFields.has(key)&&key!=='poll_seconds'));
$('advanced-fields').innerHTML=inputs(advanced.filter(([key])=>!strategyFields.has(key)).concat(fields.filter(([key])=>key==='poll_seconds')));
$('strategy-fields').innerHTML=inputs([...fields,...advanced].filter(([key])=>strategyFields.has(key)));
const pages={trading:'Trading',strategy:'Strategy',backtest:'Backtest',research:'Research',settings:'Settings'};
let currentPage=null,pendingFocus=null;
const pageScroll={};
function showPage(){
 const raw=location.hash.slice(1),page=Object.hasOwn(pages,raw)?raw:'trading';
 if(raw!==page)history.replaceState(null,'','#'+page);
 if(currentPage&&currentPage!==page)pageScroll[currentPage]=window.scrollY;
 const changed=currentPage!==page;currentPage=page;
 for(const section of document.querySelectorAll('[data-page]'))section.hidden=section.dataset.page!==page;
 for(const link of document.querySelectorAll('nav [data-route]')){
  if(link.dataset.route===page)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
 }
 document.title=t(pages[page])+' · SignalDesk';
 if(changed){$('page-title-'+page).focus({preventScroll:true});window.scrollTo(0,pageScroll[page]||0);}
 if(pendingFocus){const target=$(pendingFocus);pendingFocus=null;if(target){
  for(let parent=target;parent&&parent!==document.body;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;
  target.scrollIntoView({block:'start'});if(!target.hasAttribute('tabindex'))target.setAttribute('tabindex','-1');target.focus({preventScroll:true});
 }}
}
function goPage(page,target=null){pendingFocus=target;if(location.hash==='#'+page)showPage();else location.hash=page;}
window.addEventListener('hashchange',showPage);
document.addEventListener('click',event=>{
 const skip=event.target.closest('.skip-link');if(skip){event.preventDefault();$('main-content').focus();return;}
 const link=event.target.closest('a[href^="#"]');if(!link||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
 const page=link.getAttribute('href').slice(1);if(!Object.hasOwn(pages,page))return;
 event.preventDefault();
 if(link.dataset.viewRun&&state){selected=link.dataset.viewRun;renderKey='';renderRun(state.runs.find(r=>r.id===selected));}
 goPage(page,link.dataset.focus||null);
});
function toast(text){$('toast').textContent=tx(text);$('toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.display='none',7000);}
async function api(path,body={}){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Desk-Token':state?.token||''},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(value.error||'Operation failed');return value;}
async function operate(path,body){try{if(['/api/engine/start','/api/engine/plan','/api/simulate'].includes(path)&&(analysisDirty||analysisSaving||providerSaving||dataDirty||dataSaving||dataLoading||strategyDirty||strategySaving||configDirty||configSaving||backtestLoading||state?.backtesting))throw Error('Save or revert your settings and wait for the data preview before trading');const result=await api(path,body);await refresh();return result;}catch(error){toast(error.message);throw error;}}
function fillConfig(){for(const [key] of [...fields,...advanced])$(key).value=shared.has(key)?state.settings[key]:state.engine.config[key];$('universe').value=state.engine.config.universe.join(', ');configDirty=false;}
function fill(){fillConfig();for(const key of ['question','notes'])$(key).value=state.settings[key];$('symbols').value=state.settings.symbols.join(', ');$('backtest-strategy').value=state.engine.config.strategy||'trend_breakout';}
function updateConfigStatus(){
 if(!state)return;
 const symbols=[...new Set($('universe').value.toUpperCase().split(/[\s,，]+/).filter(Boolean))];
 configDirty=JSON.stringify(symbols)!==JSON.stringify(state.engine.config.universe)||[...fields,...advanced].some(([key])=>$(key).value===''||Number($(key).value)!==(shared.has(key)?state.settings[key]:state.engine.config[key]));
 const message=configSaving?'Saving parameters…':configDirty?'Unsaved parameters. Save or revert before trading, research or backtesting. Changes on Strategy and Settings are saved together.':'Parameters saved. Changes on Strategy and Settings are saved together.';
 $('config-status').textContent=t(message);$('strategy-parameters-status').textContent=t(message);
}
$('config').noValidate=true;
$('config').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||!configDirty)return;
 for(const field of $('config').elements)if(!field.disabled&&!field.checkValidity()){
  goPage(field.closest('[data-page]').dataset.page,field.id);setTimeout(()=>field.reportValidity(),0);return;
 }
 const config={...state.engine.config,universe:$('universe').value},settings={};
 for(const [key] of [...fields,...advanced])(shared.has(key)?settings:config)[key]=Number($(key).value);
 configSaving=true;syncWorkControls();
 try{await api('/api/engine/config',{config,settings});await refresh();if(!serviceDisconnected)fillConfig();toast('Parameters saved');}
 catch(error){toast(error.message);}
 finally{configSaving=false;syncWorkControls();}
};
for(const id of ['revert-config','revert-strategy-parameters'])$(id).onclick=()=>{fillConfig();syncWorkControls();};
for(const type of ['input','change'])document.addEventListener(type,event=>{if(event.target.form===$('config')){updateConfigStatus();syncWorkControls();}});
for(const key of ['start','stop','plan'])$(key).onclick=async()=>{try{await operate('/api/engine/'+key);}catch{}};
$('reset-risk').onclick=async()=>{if(!confirm(t('Reset risk baselines using account equity after resuming? Trade history will be retained.')))return;try{await operate('/api/engine/reset-risk');}catch{}};
$('latest').onclick=()=>{selected=null;renderKey='';goPage('research','progress');refresh();};
$('manual').onsubmit=async event=>{event.preventDefault();if(!state||state.engine.enabled||state.active||checkingConnections()||analysisDirty||analysisSaving||providerSaving||providerDirty||dataDirty||dataSaving||dataLoading||strategyDirty||strategySaving||configDirty||configSaving||backtestLoading||state.backtesting||!connectionsReady()){toast('Save your settings, finish the data preview and test the active connections before starting research');return;}try{await api('/api/settings',{...state.settings,symbols:$('symbols').value,question:$('question').value,notes:$('notes').value});const run=await api('/api/run');selected=run.id;await refresh();}catch(error){toast(error.message);}};
function table(head,rows){return '<div class="table-wrap"><table><thead><tr>'+head.map(h=>'<th>'+esc(t(h))+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';}
function secLink(url,label){try{const u=new URL(url);if(u.protocol==='https:'&&['sec.gov','www.sec.gov','data.sec.gov'].includes(u.hostname)&&!u.username&&!u.password&&!u.port)return '<a href="'+esc(u.href)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>';}catch{}return esc(label);}
function financialFilingTitle(title){
 return String(title||'').split(': ').map((part,index)=>index===0?tx(part):part.split('; ').map(item=>item.replace(/^Item (\d+\.\d+) — (.*)$/,(_,code,label)=>t('Item {code} — {label}',{code,label:tx(label)}))).join('; ')).join(': ');
}
function renderFinancialSnapshot(snapshot){
 const s=snapshot||{},report=s.latest_report,labels={ok:'Available',partial:'Partial coverage',unavailable:'Unavailable',not_configured:'Contact email required',unsupported:'No supported company data',disabled:'Disabled'},periods={quarter:'Quarter',annual:'Full year',year_to_date:'Year to date',instant:'At period end'};
 let html='<article class="card financial-snapshot"><header><h3>'+esc(s.symbol)+(s.company_name?' · '+esc(s.company_name):'')+'</h3><span class="badge">'+esc(t(labels[s.status]||s.status||'Unavailable'))+'</span></header>';
 html+='<p class="hint">SEC EDGAR'+(s.fetched_at?' · '+esc(t('Retrieved {time}',{time:when(s.fetched_at)})):'')+'</p>';
 if(report)html+='<p><b>'+esc(report.form)+' · '+esc(t('Period ended {date}',{date:report.report_date}))+'</b><br>'+esc(t('Filed {date}',{date:report.filed}))+' · '+secLink(report.url,t('Official report'))+'</p>';
 if(s.metrics?.length)html+=table(['Reported metric','Value','Reporting period','Source'],s.metrics.map(m=>[esc(tx(m.label)),Number.isFinite(m.value)?esc(new Intl.NumberFormat(SDI18n.locale,{maximumFractionDigits:4}).format(m.value))+' <small>'+esc(m.unit)+'</small>':'—',esc(t(periods[m.period_type]||m.period_type))+'<br><small>'+esc(m.period_start?m.period_start+' → '+m.period_end:m.period_end)+'</small>',secLink(m.source_url,m.form+' · '+m.filed)]));
 else html+='<p class="hint">'+esc(t('No matching standard financial metrics available for this snapshot. Missing values are not zero.'))+'</p>';
 if(s.filings?.length)html+='<details open><summary>'+esc(t('Recent filings · {count}',{count:s.filings.length}))+'</summary><ul class="filings-list">'+s.filings.map(f=>'<li><b>'+secLink(f.url,f.form+' · '+f.filed)+'</b>'+(f.title?'<span>'+esc(financialFilingTitle(f.title))+'</span>':'')+(f.items?.length?'<small>'+esc(t('Reported item codes: {codes}',{codes:Array.isArray(f.items)?f.items.join(', '):f.items}))+'</small>':'')+(f.excerpt?'<details><summary>'+esc(t('Primary document excerpt · partial reading'))+'</summary><p class="filing-excerpt">'+esc(f.excerpt)+'</p><p class="hint">'+esc((f.excerpt_truncated?t('Text was truncated. '):'')+t('Attached exhibits are not included.'))+'</p></details>':'')+'</li>').join('')+'</ul></details>';
 if(s.warnings?.length)html+='<ul class="source-warnings">'+s.warnings.map(w=>'<li>'+esc(tx(w))+'</li>').join('')+'</ul>';
 return html+'</article>';
}
function prices(p){return p.action==='ENTER'?esc(t('Entry {low}–{high} · Stop {stop} · Target {target}',{low:money(p.entry_low),high:money(p.entry_high),stop:money(p.stop_loss),target:money(p.take_profit)})):'';}
function renderMessage(message,analysis){return '<details class="card"><summary><b>'+esc(message.model||t('{analyst} (legacy model not recorded)',{analyst:analysis.mode==='single'?'AI':roleLabel(message.agent)}))+'</b> · '+esc(t(message.round===0?'Independent analysis':'Cross-review'))+' · '+(message.duration_seconds?esc(t('{seconds} seconds',{seconds:message.duration_seconds})):when(message.finished_at))+'</summary><p>'+esc(message.answer.summary)+'</p>'+message.answer.proposals.map(p=>'<div class="proposal"><h3>'+esc(p.symbol)+' · '+esc(t(actions[p.action]))+'</h3><p>'+esc(p.reason||p.thesis)+'</p><p>'+prices(p)+'</p><small>'+esc(t('Target allocation {percent}%',{percent:p.target_pct}))+'</small><ul>'+(p.risks||[]).map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>'+(p.evidence?'<p>'+esc(t('Evidence: '))+p.evidence.map(esc).join('; ')+'</p>':'')+(p.missing_data?.length?'<p>'+esc(t('Missing: '))+p.missing_data.map(esc).join('; ')+'</p>':'')+'</div>').join('')+'</details>';}
function renderRun(run){
 if(!run){$('progress').innerHTML='';$('results').innerHTML='<p class="empty">'+esc(t('No plans yet. Choose a strategy, review your parameters, then start paper trading. AI trade plans also require tested connections.'))+'</p>';return;}
 const automatic=run.mode==='auto',isQuant=run.decision_mode==='quant',analysis=run.analysis||{mode:'dual',single_role:'codex'},single=analysis.mode==='single';
 $('progress').innerHTML='<div class="progress-row">'+esc(tx(run.stage))+'<br><small>'+when(run.created_at)+' · '+(isQuant?esc(t('Quant rules'))+' · '+esc(strategyName(run.strategy?.id||run.engine_config?.strategy)):esc(t(automatic?'Automatic scan':'Manual research'))+' · '+esc(analysisLabel(analysis)))+' · '+esc(run.settings.symbols.join(' / '))+'</small></div>';
 let html=run.error?'<div class="error"><b>'+esc(t('This past plan did not complete'))+'</b><br>'+esc(tx(run.error))+'</div><p class="hint">'+esc(t('Current engine status is on Trading; connection details are in Settings. This failed record is retained for review.'))+'</p>':'';
 if(Object.keys(run.data_errors||{}).length)html+='<div class="error">'+Object.entries(run.data_errors).map(([symbol,error])=>'<p><b>'+esc(symbol)+'</b> · '+esc(tx(error))+'</p>').join('')+'</div>';
 if(run.status==='complete')html+=run.decisions.map(d=>'<article class="card"><header><h3>'+esc(d.symbol)+'</h3><span class="badge">'+esc(t(isQuant&&d.action==='HOLD'?(['no_data','invalid','insufficient_data'].includes(d.status)?'Insufficient data':'No new order'):actions[d.action]))+'</span></header><p>'+esc(tx(d.reason))+'</p><p>'+prices(d)+'</p><small>'+(isQuant?esc(t('Signal session {date}',{date:d.signal_date||t('unavailable')}))+' · '+esc(strategyName(d.strategy||run.engine_config?.strategy)):decisionAnalysts(d,analysis))+(d.target_pct?' · '+esc(t('Target {percent}%',{percent:d.target_pct})):'')+'</small>'+(isQuant?renderSignalChecks(d):'')+'</article>').join('')+'<p class="hint">'+esc(t(isQuant?'Rules use completed daily bars. A signal still needs a subsequent valid quote, the entry range and account risk limits to fill. No new signal is a normal strategy outcome.':automatic?(single?'Orders require subsequent fresh quotes. The selected analyst’s plan must pass the same schema, price, allocation and risk checks.':'Orders require subsequent fresh quotes. Disagreement, non-overlapping entry ranges or insufficient reward/risk result in HOLD.'):'Manual research can be applied as a paper snapshot fill at its reference quote.'))+'</p>';
 if(run.messages.length)html+='<h3 class="transcript-title">'+esc(t(single?'AI research':'Analyst discussion'))+'</h3>'+[...run.messages].sort((a,b)=>a.round-b.round||a.agent.localeCompare(b.agent)).map(message=>renderMessage(message,analysis)).join('');
 const quoteRows=Object.values(run.quotes||{}).filter(q=>run.settings.symbols.includes(q.symbol)).map(q=>[esc(q.symbol),money(q.price),when(q.asof),esc(q.change_20d_pct)+'%']);
 if(quoteRows.length)html+='<details><summary>'+esc(t('Data snapshot for this plan'))+'</summary>'+table(['Symbol','Reference price','Quote time','20-day change'],quoteRows)+'</details>';
 if(run.research_data)html+='<details class="research-sources"><summary>'+esc(t('Financial reports and company filings used for this plan'))+'</summary><p class="hint">'+esc(tx(run.data_scope||'Frozen source snapshot supplied to this plan’s analyst(s).'))+'</p>'+Object.values(run.research_data).map(renderFinancialSnapshot).join('')+'</details>';
 if(run.status==='complete')html+='<div class="actions"><button id="export">'+esc(t('Export plan'))+'</button>'+(!automatic?'<button id="paper" '+(state.engine.enabled||state.active||analysisDirty||analysisSaving||providerSaving||dataDirty||dataSaving||dataLoading||state.data_preview||state.ledger.applied_runs.includes(run.id)?'disabled':'')+'>'+esc(t('Apply paper snapshot'))+'</button>':'')+'</div>';
 if(state.active===run.id&&!automatic)html+='<button id="cancel">'+esc(t('Cancel this research'))+'</button>';
 $('results').innerHTML=html;
 if($('paper'))$('paper').onclick=async()=>{try{const result=await operate('/api/simulate',{id:run.id});toast(t('Recorded {count} paper fills',{count:result.trades}));}catch{}};
 if($('cancel'))$('cancel').onclick=()=>operate('/api/cancel').catch(()=>{});
 if($('export'))$('export').onclick=()=>{const content=JSON.stringify(run,null,2),filename='plan-'+run.created_at.slice(0,10)+'.json';if(window.webkit?.messageHandlers.exportResearch){window.webkit.messageHandlers.exportResearch.postMessage({filename,content});return;}const url=URL.createObjectURL(new Blob([content],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
}
function renderEngine(){
 const e=state.engine,activeRun=state.runs.find(r=>r.id===state.active);
 const updating=activeRun?.mode==='auto'&&['queued','running'].includes(activeRun.status);
 const latestAuto=state.runs.find(r=>r.mode==='auto');
 const failedRuns=state.runs.filter(r=>r.mode==='auto'&&r.status==='error');
 const failedRun=failedRuns.find(r=>r.error&&e.planning_error&&r.error.startsWith(e.planning_error))||failedRuns[0];
 const errorTime=e.planning_error_at||failedRun?.finished_at;
 const key=JSON.stringify([SDI18n.language,e,state.active,activeRun&&[activeRun.id,activeRun.status,activeRun.stage],latestAuto&&[latestAuto.id,latestAuto.status,latestAuto.created_at],errorTime]);
 if(key===engineKey)return;engineKey=key;
 const closed=e.market_state==='closed',marketBlocked=['closed','stale','unavailable'].includes(e.market_state);
 const riskHalted=e.risk.daily_halt||e.risk.drawdown_halt;
 $('engine-status').textContent=tx(updating&&e.enabled&&!marketBlocked&&!riskHalted&&e.status==='Running; waiting for a price trigger'?'Generating a new trade plan':e.status);
 const lastStart=[...(e.events||[])].reverse().find(event=>event.kind==='start');
 const afterFailure=value=>errorTime&&value&&Date.parse(value)>Date.parse(errorTime);
 const historical=updating||afterFailure(latestAuto?.created_at)||afterFailure(lastStart?.time);
 const next=!e.enabled?t('Paused'):updating?t('Updating'):closed?t('After market opens with fresh quotes'):e.next_plan_at?when(e.next_plan_at):t('Waiting for fresh quotes');
 const errorNote=historical?(updating?'A new plan is being generated. This message belongs to an earlier attempt.':'This message belongs to an earlier attempt. Check the current plan and engine status above.'):
  e.enabled?(closed?'Retry with fresh quotes after market open.':e.retry_note||'Quotes will be refreshed next planning cycle.'):'Retry with fresh quotes after starting.';
 $('engine-info').innerHTML=esc(t('Last quote check: {time} · Next plan: {next}',{time:when(e.last_tick),next}))+'<br>'+esc(t('Candidates: {symbols}',{symbols:e.selected.join(' / ')||t('Waiting for scan')}))+
  (updating?'<p class="hint">'+esc(t('Current plan: {stage}.',{stage:tx(activeRun.stage)}))+'</p>':'')+
  (closed?'<p class="hint">'+esc(t('The quote source reports that regular trading hours have ended{time}. No plans or paper fills are produced while the market is closed.',{time:e.market_close_at?' ('+when(e.market_close_at)+')':''}))+'</p>':'')+
  (e.recovery_note?'<p class="hint">'+esc(tx(e.recovery_note))+'</p>':'')+
  (e.planning_error?'<details class="'+(historical||closed?'hint':'error')+'"><summary>'+esc(t(historical?'Previous plan issue (history)':'Latest plan failed'))+' · '+when(errorTime)+'</summary><p>'+esc(tx(e.planning_error))+'</p><p>'+esc(tx(errorNote))+'</p></details>':'')+
  (Object.keys(e.last_errors).length?'<p class="hint">'+esc(t('Missing quotes: {symbols}. These quotes will not be used for fills.',{symbols:Object.keys(e.last_errors).join(' / ')}))+'</p>':'');
 const orders=[...e.orders].reverse();const live=orders.filter(o=>o.status==='pending');
 const orderRows=list=>list.map(o=>[esc(o.symbol),esc(t(actions[o.action])),esc(t(orderStatuses[o.status])),o.action==='ENTER'?money(o.entry_low)+'–'+money(o.entry_high):esc(t('Subsequent valid quote')),o.action==='ENTER'?money(o.stop_loss)+' / '+money(o.take_profit):'—',when(o.expires_at),esc(tx(o.status_reason||''))]);
 const heads=['Symbol','Plan','Status','Entry range','Stop / target','Expires','Notes'];
 $('orders').innerHTML=(live.length?table(heads,orderRows(live)):'<p class="muted">'+esc(t('No pending orders. A plan may choose HOLD.'))+'</p>')+(orders.length>live.length?'<details><summary>'+esc(t('Recently closed orders'))+'</summary>'+table(heads,orderRows(orders.filter(o=>o.status!=='pending').slice(0,20)))+'</details>':'');
 $('events').innerHTML=table(['Time','Event'],[...e.events].reverse().slice(0,30).map(v=>[when(v.time),esc(tx(v.message))]));
 $('reset-risk').hidden=!e.risk.drawdown_halt&&!e.risk.daily_halt;
}
function renderLedger(){const key=JSON.stringify([SDI18n.language,state.ledger,state.engine.quotes]);if(key===ledgerKey)return;ledgerKey=key;
 const ledger=state.ledger,quotes={};for(const run of [...state.runs].reverse())Object.assign(quotes,run.quotes||{});Object.assign(quotes,state.engine.quotes);
 const rows=Object.entries(ledger.positions),missing=rows.some(([symbol])=>!quotes[symbol]);const equity=ledger.cash+rows.reduce((sum,[symbol,p])=>sum+p.shares*(quotes[symbol]?.price||0),0);const pnl=equity-ledger.initial_cash;
 const stale=q=>!q||Date.now()-new Date(q.asof).getTime()>state.engine.config.max_quote_age*1000;
 const old=rows.some(([symbol])=>stale(quotes[symbol]));
 $('metrics').innerHTML=[[t('Paper equity')+(old?' · '+t('Stale quotes'):''),missing?'—':money(equity)],[t('Paper cash'),money(ledger.cash)],[t('Paper P&L · after fees'),missing?'—':money(pnl)+' <span>'+(pnl/ledger.initial_cash*100).toFixed(2)+'%</span>']].map(([label,value])=>'<article><span>'+esc(label)+'</span><strong>'+value+'</strong></article>').join('');
 $('ledger').innerHTML='<p class="hint">'+esc(t('Initial paper cash {cash}. Equity uses latest reference quotes; a stop is not a guaranteed fill price. Daily loss uses the first valid valuation of the day; drawdown uses recorded peak equity.',{cash:money(ledger.initial_cash)}))+'</p>'+(rows.length?table(['Symbol','Shares','Cost / share incl. fees','Reference value','Stop / target','Quote time'],rows.map(([symbol,p])=>[esc(symbol),p.shares,money(p.cost_basis),quotes[symbol]?money(p.shares*quotes[symbol].price):'—',money(p.stop_loss)+' / '+money(p.take_profit),when(quotes[symbol]?.asof)+(stale(quotes[symbol])?' · '+esc(t('Stale')):'')])):'<p class="muted">'+esc(t('No paper positions yet.'))+'</p>')+(ledger.trades.length?'<details open><summary>'+esc(t('Paper fills · {count} fills',{count:ledger.trades.length}))+'</summary>'+table(['Time','Symbol','Side','Shares','Paper fill price','Fee','Reason'],[...ledger.trades].reverse().slice(0,50).map(trade=>[when(trade.created_at),esc(trade.symbol),esc(t(trade.side==='BUY'?'Buy':'Sell')),trade.shares,money(trade.fill_price),money(trade.fee_usd),esc(tx(trade.reason||'Manual research snapshot'))]))+'</details>':'');
}
const quantMode=()=>state?.engine?.config?.decision_mode==='quant';
const strategyName=id=>tx(state?.strategy_catalog?.[id]?.name||({trend_breakout:'Trend breakout',mean_reversion:'Mean reversion'}[id])||id||'Daily strategy');
const strategyDraft=()=>({decision_mode:$('decision-mode').value,strategy:$('quant-strategy').value,max_hold_sessions:Number($('max-hold-sessions').value)});
function fillStrategy(){const c=state.engine.config;$('decision-mode').value=c.decision_mode||'ai';$('quant-strategy').value=c.strategy||'trend_breakout';$('max-hold-sessions').value=c.max_hold_sessions||10;strategyDirty=false;updateStrategyStatus();}
function updateStrategyStatus(){
 if(!state)return;
 const draft=strategyDraft(),saved=state.engine.config,locked=configurationLocked();
 strategyDirty=draft.decision_mode!==(saved.decision_mode||'ai')||draft.strategy!==(saved.strategy||'trend_breakout')||draft.max_hold_sessions!==(saved.max_hold_sessions||10);
 for(const id of ['decision-mode','quant-strategy','max-hold-sessions'])$(id).disabled=locked||(id!=='decision-mode'&&draft.decision_mode!=='quant');
 $('quant-rule-controls').hidden=draft.decision_mode!=='quant';
 const analysisSlot=$(draft.decision_mode==='quant'?'research-analysis-slot':'strategy-analysis-slot');
 if($('ai-mode-controls').parentElement!==analysisSlot)analysisSlot.append($('ai-mode-controls'));
 $('ai-mode-controls').hidden=false;
 $('save-strategy').disabled=locked||!strategyDirty;$('revert-strategy').disabled=locked||!strategyDirty;
 $('run-backtest').disabled=locked||strategyDirty||analysisDirty||dataDirty||configDirty;$('backtest-symbol').disabled=locked;$('backtest-strategy').disabled=locked;
 $('run-backtest').textContent=t(backtestLoading?'Backtesting…':'Run historical backtest');
 const spec=state.strategy_catalog?.[draft.strategy];
 $('strategy-rules').innerHTML=(spec?'<b>'+esc(tx(spec.name))+'</b><p>'+esc(tx(spec.description))+'</p><ul>'+spec.rules.map(r=>'<li>'+esc(tx(r))+'</li>').join('')+'</ul>':'')+'<p>'+esc(t('Quant rules use completed daily OHLC bars. Signals and protective levels come from code; AI does not approve or veto these orders. Cash, allocation and risk limits still apply. These fixed rules are experimental baselines, not optimized strategies.'))+'</p>';
 $('strategy-status').textContent=strategySaving?t('Saving strategy…'):backtestLoading||state.backtesting?t('Running a historical test; your paper account is unchanged.'):strategyDirty?t('Unsaved strategy selection. Save or revert before starting or backtesting.'):quantMode()?t('Saved: {strategy} · {sessions} trading-session holding limit. No AI connection is required.',{strategy:strategyName(saved.strategy),sessions:saved.max_hold_sessions}):t('Saved: AI trade plans. Test the connections required by your analysis mode before starting.');
 if(state.engine.enabled||state.active)$('strategy-status').textContent+=' '+t('Pause and wait for active work before changing strategy.');
}
function syncWorkControls(){updateConfigStatus();updateStrategyStatus();updateAnalysisStatus();updateDataStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();}
$('strategy-form').addEventListener('input',()=>{syncWorkControls();});
$('strategy-form').addEventListener('change',()=>{syncWorkControls();});
$('revert-strategy').onclick=()=>{fillStrategy();syncWorkControls();};
$('strategy-form').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||!strategyDirty)return;
 const config={...state.engine.config,...strategyDraft()};strategySaving=true;syncWorkControls();
 try{await api('/api/engine/config',{config});state.engine.config=config;fillStrategy();$('backtest-strategy').value=config.strategy;toast(t('Trading strategy saved'));await refresh();}
 catch(error){toast(tx(error.message));}
 finally{strategySaving=false;syncWorkControls();}
};
function renderSignalChecks(d){
 const checks=(d.checks||[]).map(c=>'<li class="'+(c.passed?'check-passed':'check-wait')+'">'+(c.passed?'✓ ':'○ ')+esc(tx(c.label))+(c.value!==undefined?' · '+(Number.isFinite(c.value)?Number(c.value).toFixed(3):esc(c.value??t('Unavailable'))):'')+'</li>').join('');
 const i=d.indicators||{},format=n=>Number.isFinite(n)?Number(n).toFixed(2):t('Unavailable');
 return '<details open><summary>'+esc(t('Rule conditions and indicators'))+'</summary><ul class="signal-checks">'+checks+'</ul>'+table(['SMA 20','SMA 50','ATR 14','RSI 14','Daily volatility · 20 returns'],[[format(i.sma20),format(i.sma50),format(i.atr14),format(i.rsi14),Number.isFinite(i.realized_vol20_pct)?format(i.realized_vol20_pct)+'%':t('Unavailable')]])+'</details>';
}
const pct=n=>Number.isFinite(n)?n.toFixed(2)+'%':'—';
function equityChart(result){
 const a=result.equity_curve||[],b=result.benchmark?.equity_curve||[],points=[...a,...b].map(p=>p.equity).filter(Number.isFinite);if(a.length<2||!points.length)return '';
 const low=Math.min(...points),high=Math.max(...points),span=high-low||1,width=680,height=170;
 const line=items=>items.filter(p=>Number.isFinite(p.equity)).map((p,i)=>((i/Math.max(1,items.length-1))*width+10).toFixed(1)+','+(height-(p.equity-low)/span*height+20).toFixed(1)).join(' ');
 return '<div class="equity-chart"><p class="hint"><span class="strategy-line">● '+esc(t('Strategy'))+'</span> · <span class="benchmark-line">● '+esc(t('Buy & hold'))+'</span> · '+esc(t('Portfolio equity after trading costs'))+'</p><svg viewBox="0 0 700 210" role="img" aria-label="'+esc(t('Historical strategy and buy-and-hold equity curves'))+'"><line x1="10" y1="190" x2="690" y2="190" stroke="#ddd"/><polyline points="'+line(b)+'" fill="none" stroke="#8997aa" stroke-width="2"/><polyline points="'+line(a)+'" fill="none" stroke="#286746" stroke-width="2"/></svg><p class="hint chart-dates"><span>'+esc(a[0]?.date)+'</span><span>'+esc(t('Range {low}–{high}',{low:money(low),high:money(high)}))+'</span><span>'+esc(a.at(-1)?.date)+'</span></p></div>';
}
function saveJson(value,filename){const content=JSON.stringify(value,null,2);if(window.webkit?.messageHandlers.exportResearch){window.webkit.messageHandlers.exportResearch.postMessage({filename,content});return;}const url=URL.createObjectURL(new Blob([content],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function renderBacktest(result){
 const s=result.summary||{},b=result.benchmark||{};
 let html='<article class="card"><header><h3>'+esc(result.symbol)+' · '+esc(strategyName(result.strategy))+'</h3><span class="badge">'+esc(t('Historical simulation'))+'</span></header><p class="hint">'+esc(t('Tested {start} → {end} · {bars} source bars including indicator warmup',{start:result.data?.first_trade_session,end:result.data?.end,bars:result.data?.bars}))+'</p>';
 html+='<div class="backtest-metrics">'+[['Strategy return',pct(s.total_return_pct)],['Buy & hold return',pct(b.total_return_pct)],['Max drawdown',pct(s.max_drawdown_pct)],['Closed trades',esc(s.closed_trades??0)],['Win rate',pct(s.win_rate_pct)],['Fees',money(s.total_fees)]].map(([label,value])=>'<div><small>'+esc(t(label))+'</small><strong>'+value+'</strong></div>').join('')+'</div>'+equityChart(result);
 html+='<p class="hint">'+esc(t('Initial cash {initial} · Final equity {final} · Sessions exposed {exposure}. Return includes cash left uninvested; the buy-and-hold benchmark can have substantially more exposure. Open positions are marked to the final close.',{initial:money(s.initial_cash),final:money(s.final_equity),exposure:pct(s.exposure_pct)}))+'</p>';
 if(result.splits)html+='<h3>'+esc(t('Chronological split · fixed parameters'))+'</h3><p class="hint">'+esc(t('Each segment starts with fresh cash. Earlier bars warm up indicators only. No parameter search was performed; the later segment is a holdout for inspection.'))+'</p>'+table(['Segment','Dates','Return','Max drawdown','Closed trades'],Object.entries(result.splits).map(([key,v])=>[esc(t(key==='in_sample'?'Earlier 70%':'Later 30%')),esc(v.start)+' → '+esc(v.end),pct(v.summary?.total_return_pct),pct(v.summary?.max_drawdown_pct),esc(v.summary?.closed_trades??0)]));
 if(result.trades?.length)html+='<details><summary>'+esc(t('Simulated fills · {count}',{count:result.trades.length}))+'</summary>'+table(['Date','Side','Shares','Fill','Fee','Reason'],result.trades.slice(-100).map(trade=>[esc(trade.date),esc(t(trade.side==='BUY'?'Buy':trade.side==='SELL'?'Sell':trade.side)),esc(trade.shares),money(trade.fill_price),money(trade.fee),esc(tx(trade.reason))]))+'</details>';
 else html+='<p class="hint">'+esc(t('No fills occurred under these rules and constraints during this period. No trade was forced.'))+'</p>';
 if(result.skipped_entries)html+='<p class="hint">'+esc(t('Skipped entry attempts: '))+Object.entries(result.skipped_entries).map(([key,value])=>esc(t(key.replaceAll('_',' ')))+': '+esc(value)).join(' · ')+'.</p>';
 html+='<details open><summary>'+esc(t('Data and execution assumptions'))+'</summary><p class="hint">'+esc(tx(result.source?.source||'Provided daily bars'))+(result.source?.fetched_at?' · '+esc(t('Retrieved {time}',{time:when(result.source.fetched_at)})):'')+'</p><ul>'+[...(result.source?.warnings||[]),...(result.assumptions||[])].map(x=>'<li>'+esc(tx(x))+'</li>').join('')+'</ul></details><div class="actions"><button id="export-backtest">'+esc(t('Export backtest'))+'</button></div></article>';
 $('backtest-results').innerHTML=html;$('export-backtest').onclick=()=>saveJson(result,'backtest-'+result.symbol+'-'+result.strategy+'.json');
}
$('backtest-form').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||strategyDirty||analysisDirty||dataDirty||configDirty)return;
 const symbol=$('backtest-symbol').value.trim().toUpperCase(),strategy=$('backtest-strategy').value;
 backtestLoading=true;lastBacktestError='';syncWorkControls();$('backtest-results').innerHTML='<p class="hint">'+esc(t('Loading historical daily bars and replaying the rules…'))+'</p>';
 try{lastBacktest=await api('/api/backtest',{symbol,strategy});renderBacktest(lastBacktest);await refresh();}
 catch(error){lastBacktestError=error.message;$('backtest-results').innerHTML='<p class="error">'+esc(tx(error.message))+'</p>';}
 finally{backtestLoading=false;syncWorkControls();}
};
const ROLES=['codex','claude'];
let lastFilingsSnapshot=null,lastFilingsError='';
function rerenderFilingsPreview(){
 $('filings-preview').innerHTML=dataLoading?'<p class="hint">'+t('Fetching official company data…')+'</p>':lastFilingsSnapshot?renderFinancialSnapshot(lastFilingsSnapshot):lastFilingsError?'<p class="error">'+esc(tx(lastFilingsError))+'</p>':'';
}
const roleLabel=role=>role==='codex'?t("Analyst A"):t("Analyst B");
const savedAnalysis=()=>state?.analysis||{mode:'dual',single_role:'codex'};
const requiredRoles=()=>state?.required_roles||rolesFor(savedAnalysis());
const rolesFor=analysis=>analysis.mode==='single'?[analysis.single_role]:ROLES;
const analysisLabel=analysis=>analysis.mode==='single'?t("Single agent"):t("Dual agents");
const modeDraft=()=>({mode:$('analysis-mode').value,single_role:$('single-role').value});
const connectionLabel=(role,analysis=modeDraft())=>analysis.mode==='single'?t("AI connection"):roleLabel(role);
const checkingConnections=()=>Object.values(state?.connections||{}).some(c=>c.status==='checking');
const connectionsReady=()=>requiredRoles().every(role=>state.connections[role]?.status==='ready'&&state.connections[role]?.model===state.models[role]);
const configurationLocked=()=>!state||serviceDisconnected||configSaving||providerSaving||analysisSaving||dataSaving||dataLoading||strategySaving||backtestLoading||state.backtesting||state.data_preview||!!state.active||state.engine.enabled||checkingConnections();
const dataDraft=()=>({enabled:$('sec-enabled').checked,contact_email:$('sec-email').value.trim()});
function fillDataSources(){const c=state.data_sources||{enabled:true,contact_email:''};$('sec-enabled').checked=c.enabled;$('sec-email').value=c.contact_email||'';dataDirty=false;updateDataStatus();}
function updateDataStatus(){
 if(!state)return;
 const saved=state.data_sources||{},draft=dataDraft(),locked=configurationLocked();
 dataDirty=draft.enabled!==saved.enabled||draft.contact_email!==(saved.contact_email||'');
 $('sec-enabled').disabled=locked;$('sec-email').disabled=locked;
 $('save-data-sources').disabled=locked||!dataDirty;$('revert-data-sources').disabled=locked||!dataDirty;
 $('filings-symbol').disabled=locked;$('load-filings').disabled=locked||dataDirty||!saved.enabled||!saved.configured;
 $('load-filings').textContent=dataLoading?t("Loading SEC data…"):t("Load latest filings");
 $('data-sources-status').textContent=dataSaving?t("Saving data settings…"):dataLoading||state.data_preview?t("Loading SEC data. Cached responses are reused when still valid."):dataDirty?t("Unsaved data settings. Save or revert before starting research."):!saved.enabled?t("SEC data is disabled. New research will identify financial reports as unavailable."):!saved.configured?t("Add a contact email to enable SEC requests. Until then, research uses prices and marks financial data as missing."):t("SEC requests configured. New research will include available reports and filings; missing data will be labelled.");
 if(state.engine.enabled||state.active)$('data-sources-status').textContent+=t(" Pause and wait for any active research before editing or previewing.");
 if(quantMode())$('data-sources-status').textContent+=t(" SEC data is used for optional AI research; quant signals use daily price rules only.");
}
function dataControlsChanged(){updateDataStatus();updateAnalysisStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();}
$('data-sources-form').addEventListener('input',dataControlsChanged);
$('revert-data-sources').onclick=()=>{fillDataSources();dataControlsChanged();};
$('data-sources-form').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||!dataDirty)return;
 const draft=dataDraft();dataSaving=true;dataControlsChanged();
 try{const result=await api('/api/data-sources',draft);state.data_sources=result.data_sources;fillDataSources();lastFilingsSnapshot=null;lastFilingsError='';rerenderFilingsPreview();toast(t("Data settings saved"));await refresh();}
 catch(error){toast(tx(error.message));}
 finally{dataSaving=false;dataControlsChanged();}
};
$('filings-form').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||dataDirty)return;
 const symbol=$('filings-symbol').value.trim().toUpperCase();if(!symbol){toast(t("Enter a company ticker"));return;}
 dataLoading=true;lastFilingsSnapshot=null;lastFilingsError='';dataControlsChanged();rerenderFilingsPreview();
 try{lastFilingsSnapshot=await api('/api/filings',{symbol});await refresh();}
 catch(error){lastFilingsError=error.message;}
 finally{dataLoading=false;dataControlsChanged();rerenderFilingsPreview();}
};
function decisionAnalysts(decision,analysis){
 return rolesFor(analysis).filter(role=>Object.hasOwn(decision,role+'_action')).map(role=>esc(analysis.mode==='single'?t("AI recommendation"):roleLabel(role))+': '+esc(t(actions[decision[role+'_action']]||decision[role+'_action']))).join(' · ');
}
function fillAnalysis(){
 const analysis=savedAnalysis();$('analysis-mode').value=analysis.mode;$('single-role').value=analysis.single_role;
 analysisDirty=false;updateAnalysisStatus();
}
function updateAnalysisStatus(){
 if(!state)return;
 const draft=modeDraft(),saved=savedAnalysis(),locked=configurationLocked();
 analysisDirty=draft.mode!==saved.mode||draft.single_role!==saved.single_role;
 $('analysis-mode').disabled=locked;
 $('save-analysis').disabled=locked||!analysisDirty;$('revert-analysis').disabled=locked||!analysisDirty;
 $('analysis-save-status').textContent=analysisSaving?t("Saving mode…"):analysisDirty?t("Unsaved mode selection. Save or revert it before saving connections, testing or starting research."):t("Saved mode: ")+analysisLabel(saved)+'. '+(saved.mode==='single'?t("Configure your AI connection in Settings."):t("Configure both analysts in Settings."));
}
function modeChanged(){if(!state)return;updateAnalysisStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();renderKey='';renderRun(state.runs.find(r=>r.id===selected)||state.runs[0]);}
$('analysis-mode').onchange=modeChanged;
$('revert-analysis').onclick=()=>{fillAnalysis();modeChanged();};
$('analysis-form').onsubmit=async event=>{
 event.preventDefault();if(configurationLocked()||!analysisDirty)return;
 const draft=modeDraft();analysisSaving=true;updateAnalysisStatus();updateProviderStatus();updateActionAvailability();
 try{await api('/api/analysis',draft);state.analysis=draft;state.required_roles=rolesFor(draft);analysisDirty=false;toast(t("Analysis mode saved"));await refresh();}
 catch(error){toast(tx(error.message));}
 finally{analysisSaving=false;updateAnalysisStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();}
};
function updateActionAvailability(){
 if(!state)return;
 providerDirty=requiredRoles().some(role=>providerDirtyRoles.has(role));
 const enabled=state.engine.enabled,active=!!state.active,checking=checkingConnections(),pending=analysisDirty||analysisSaving||providerSaving||dataDirty||dataSaving||dataLoading||strategyDirty||strategySaving||configDirty||configSaving||serviceDisconnected||backtestLoading||state.backtesting||state.data_preview;
 $('start').disabled=enabled||active||(!quantMode()&&(!connectionsReady()||providerDirty))||checking||pending;
 $('stop').disabled=!enabled;
 $('plan').disabled=!enabled||active||pending;
 $('plan').textContent=state.engine.market_state==='closed'?t("Check after market opens"):quantMode()?t("Check daily signals"):t("Update plan now");
 for(const id of ['max_hold_hours','candidates','plan_minutes','order_minutes'])$(id).closest('label').hidden=$('decision-mode').value==='quant'&&$(id).value!==''&&Number($(id).value)===state.engine.config[id];
 for(const el of $('config').elements)el.disabled=configurationLocked();
 for(const id of ['save-config','save-strategy-parameters','revert-config','revert-strategy-parameters'])$(id).disabled=configurationLocked()||!configDirty;
 $('initial_cash').disabled=configurationLocked()||state.ledger.trades.length>0;
 for(const el of $('manual').elements)el.disabled=enabled||active||checking||analysisSaving||dataLoading;
 $('run').disabled=enabled||active||checking||!connectionsReady()||providerDirty||pending;
 $('reset-risk').disabled=enabled||active||dataLoading||state.data_preview||backtestLoading||state.backtesting||strategySaving;
 if($('paper'))$('paper').disabled=enabled||active||pending||state.ledger.applied_runs.includes((state.runs.find(r=>r.id===selected)||state.runs[0])?.id);
 renderWorkspaceStatus();
}
function updateConnectionStatus(){
 if(!state)return;
 const draft=modeDraft(),roles=rolesFor(draft),ready=connectionsReady(),checking=checkingConnections(),locked=configurationLocked()||analysisDirty;
 $('onboarding-status').textContent=quantMode()?(strategyDirty?t("Save your strategy selection before starting."):t("Quant rules are ready without an AI connection. Backtest the selected rules, review risk limits, then start paper trading.")):analysisDirty?t("Save your analysis mode selection before connecting or starting."):dataDirty?t("Save or revert your data settings before starting."):providerDirty?t("Save and test the connection changes before starting."):ready?(draft.mode==='single'?t("Your AI is connected."):t("Both analysts are connected."))+t(" Review your parameters, then start when ready."):checking?t("Testing structured output with your provider…"):t("Connect and test ")+(roles.length===1?t("your AI"):t("both analysts"))+t(" to enable paper trading. The offline demo is always available.");
 const ck=JSON.stringify([SDI18n.language,draft,state.connections,quantMode(),state.engine.enabled]);if(ck===connectionKey)return;connectionKey=ck;
 $('connection').innerHTML='<span class="mode-chip">'+(quantMode()?t("Quant rules"):t("AI trade plans"))+'</span><span>'+(state.engine.enabled?t("Monitoring active"):t("Paused"))+'</span><a href="#settings" data-focus="ai-settings">'+(checking?t("Testing AI…"):ready?t("AI connected"):t("AI settings"))+'</a>';
}
let workspaceKey='';
function renderWorkspaceStatus(){
 if(!state)return;
 const cfg=state.engine.config,analysisPage=$('decision-mode').value==='quant'?'research':'strategy';
 const link=(page,label,focus)=>'<a href="#'+page+'"'+(focus?' data-focus="'+focus+'"':'')+'>'+label+' →</a>';
 const notices=[];
 if(serviceDisconnected)notices.push(t("Local service disconnected. Reconnect before changing settings or starting work."));
 if(strategyDirty)notices.push(t("Strategy selection is not saved. ")+link('strategy',t("Review strategy"),'strategy-form'));
 if(configDirty)notices.push(t("Parameters are not saved. ")+link('strategy',t("Strategy parameters"),'universe')+' · '+link('settings',t("Account settings"),'config'));
 if(analysisDirty)notices.push(t("AI analysis mode is not saved. ")+link(analysisPage,t("Review mode"),'analysis-form'));
 if(dataDirty)notices.push(t("Data source settings are not saved. ")+link('settings',t("Review data settings"),'research-data-settings'));
 if(providerDirty)notices.push((quantMode()?t("Optional AI connection changes are not saved. "):t("AI connection changes are not saved. "))+link('settings',t("Review connections"),'ai-settings'));
 if(configSaving||strategySaving||analysisSaving||dataSaving||providerSaving)notices.push(t("Saving your changes…"));
 if(backtestLoading||state.backtesting)notices.push(t("Historical backtest running. You can browse other pages; account changes are locked until it finishes. ")+link('backtest',t("View backtest")));
 if(dataLoading||state.data_preview)notices.push(t("SEC preview loading. ")+link('research',t("View filings"),'filings-form'));
 if(checkingConnections())notices.push(t("Testing AI connections. ")+link('settings',t("View connection status"),'ai-settings'));
 if(!quantMode()&&!connectionsReady()&&!checkingConnections()&&!state.engine.enabled)notices.push(t("AI trading needs tested connections. ")+link('settings',t("Connect your AI"),'ai-settings'));
 const run=state.runs.find(r=>r.mode==='auto'&&(r.decision_mode||'ai')===(quantMode()?'quant':'ai')&&(!quantMode()||(r.strategy?.id||r.engine_config?.strategy)===cfg.strategy));
 const key=JSON.stringify([SDI18n.language,notices,cfg,state.settings,savedAnalysis(),state.connections,run,state.active,state.engine.enabled,lastBacktest?.strategy,analysisPage]);
 if(key===workspaceKey)return;workspaceKey=key;
 $('workspace-notice').hidden=!notices.length;$('workspace-notice').innerHTML=notices.map(text=>'<p>'+text+'</p>').join('');
 $('trading-summary').innerHTML='<div class="summary-grid">'+[[t("Strategy"),quantMode()?strategyName(cfg.strategy):'AI · '+analysisLabel(savedAnalysis())],[t("Universe"),cfg.universe.join(' · ')],[t("Position / exposure cap"),state.settings.max_position_pct+'% / '+state.settings.max_exposure_pct+'%'],[t("Risk per trade"),cfg.risk_per_trade_pct+'%']].map(([label,value])=>'<div><small>'+label+'</small><strong>'+esc(value)+'</strong></div>').join('')+'</div><p class="hint">'+t('Saved configuration')+' · '+link('strategy',t("Strategy"))+' · '+link('settings',t("Risk limits"),'config')+'</p>';
 let signals='';
 if(!run)signals='<p class="empty">'+t('No check recorded for this strategy yet. Start paper trading to evaluate the next eligible daily signal.')+'</p>';
 else{
  signals='<p class="hint">'+t('Last recorded check')+' · '+when(run.created_at)+' · '+esc(t(statuses[run.status]||run.status))+'</p>';
  if(run.status==='complete')signals+=(run.decisions||[]).slice(0,6).map(d=>'<div class="signal-row"><div class="signal-summary"><b>'+esc(d.symbol)+'</b><span class="badge">'+esc(d.action==='HOLD'?(['no_data','invalid','insufficient_data'].includes(d.status)?t("Data unavailable"):t("Waiting for signal")):t(actions[d.action]))+'</span></div><p>'+esc(tx(d.reason))+'</p></div>').join('');
  else signals+='<p class="hint">'+esc(tx(run.error||run.stage||t("Waiting for the plan to finish.")))+'</p>';
  signals+='<p class="hint">'+t('This is a saved plan, not an executed trade.')+' '+link('research',t("Inspect the full report"),'progress').replace('data-focus="progress"','data-focus="progress" data-view-run="'+esc(run.id)+'"')+'</p>';
 }
 $('trading-signals').innerHTML=signals;
 const reportLink=$('page-trading').querySelector('a[href="#research"]');
 if(reportLink){reportLink.hidden=!run;if(run){reportLink.dataset.viewRun=run.id;reportLink.dataset.focus='progress';}}
 $('backtest-context').innerHTML='<p><b>'+t('Saved trading strategy: ')+esc(quantMode()?strategyName(cfg.strategy):t("AI trade plans"))+'</b></p><p class="hint">'+t('Historical tests use fixed quant rules. Choose either rule below without changing your trading strategy.')+'</p><p class="hint">'+t('Cash ')+money(state.settings.initial_cash)+t(" · Position cap ")+esc(state.settings.max_position_pct)+t("% · Fee ")+money(state.settings.fee_usd)+t(" · Slippage ")+esc(state.settings.slippage_bps)+t(" bps · ")+link('settings',t("Adjust saved limits"),'config')+'</p>';
 $('research-readiness').innerHTML='<b>'+esc(analysisLabel(savedAnalysis()))+' · '+(connectionsReady()?t("AI connections ready"):t("AI connection required"))+'</b><p class="hint">'+(state.engine.enabled?t("Pause paper trading before starting research. "):state.active?t("An analysis is in progress. "):'')+t("AI research is optional for quant trading. ")+link(analysisPage,t("Analysis mode"),'analysis-form')+' · '+link('settings',t("AI connections"),'ai-settings')+'</p>';
 for(const modeLink of document.querySelectorAll('[data-analysis-link]')){modeLink.href='#'+analysisPage;modeLink.textContent=t(pages[analysisPage]);modeLink.dataset.focus='analysis-form';}
}
function runRenderKey(run){return JSON.stringify([SDI18n.language,SDI18n.language,run,state.active,state.ledger.applied_runs,state.engine.enabled,analysisDirty,analysisSaving,providerSaving,dataDirty,dataSaving,dataLoading,state.data_preview,strategyDirty,strategySaving,configDirty,configSaving,backtestLoading,state.backtesting]);}
function renderHistory(){
  const hk=JSON.stringify([SDI18n.language,state.runs.map(r=>[r.id,r.status,r.settings.symbols,r.analysis,r.decision_mode,r.strategy])]);
  if(hk!==historyKey){historyKey=hk;$('history').innerHTML=state.runs.slice(0,50).map(r=>'<div class="history-row"><div><b>'+esc(r.decision_mode==='quant'?t("Quant strategy"):r.mode==='auto'?t("Automatic plan"):t("Manual research"))+' · '+esc(r.settings.symbols.join(' / ')||t("Scanning"))+'</b><small>'+when(r.created_at)+' · '+esc(r.decision_mode==='quant'?strategyName(r.strategy?.id||r.engine_config?.strategy):analysisLabel(r.analysis||{mode:'dual',single_role:'codex'}))+'</small></div><div>'+esc(t(statuses[r.status]))+' <button data-run="'+esc(r.id)+'">'+t('View')+'</button></div></div>').join('');for(const button of $('history').querySelectorAll('button'))button.onclick=()=>{selected=button.dataset.run;renderKey='';goPage('research','progress');refresh();};}
}
const refreshWaiters=[];
async function refresh(){
 if(busy)return new Promise(resolve=>refreshWaiters.push(resolve));busy=true;
 try{
  const response=await fetch('/api/state');if(!response.ok)throw Error(t("Connection failed"));state=await response.json();serviceDisconnected=false;
  if(!state.engine)throw Error(t("Close and reopen the updated app"));
  if(!loaded){fill();fillAnalysis();fillStrategy();$('getting-started').open=false;loaded=true;}
  if(!providerLoaded){renderProviders();providerLoaded=true;}
  if(!configDirty&&!configSaving)fillConfig();updateConfigStatus();
  // Polling never replaces provider inputs, keys or an unsaved mode selection.
  if(!analysisDirty&&!analysisSaving)fillAnalysis();else updateAnalysisStatus();
  if(!dataDirty&&!dataSaving)fillDataSources();else updateDataStatus();
  if(!strategyDirty&&!strategySaving)fillStrategy();else updateStrategyStatus();
  updateProviderStatus();updateConnectionStatus();updateActionAvailability();
  renderEngine();renderLedger();
  const run=state.runs.find(r=>r.id===selected)||state.runs[0];
  const rk=runRenderKey(run);
  if(rk!==renderKey){renderKey=rk;renderRun(run);}updateActionAvailability();
  renderHistory();
 }catch(error){
  serviceDisconnected=true;connectionKey='';$('connection').textContent=t("Local service disconnected · ")+tx(error.message);
  if(state){updateActionAvailability();renderWorkspaceStatus();}
  for(const id of ['start','plan','run','save-config','save-providers','save-analysis','revert-analysis','save-data-sources','revert-data-sources','load-filings','sec-email','sec-enabled','decision-mode','quant-strategy','max-hold-sessions','save-strategy','revert-strategy','run-backtest','backtest-strategy','save-strategy-parameters','revert-config','revert-strategy-parameters'])$(id).disabled=true;
  for(const role of ROLES)if($('card-'+role))$('card-'+role).disabled=true;
  $('analysis-mode').disabled=true;
 }finally{busy=false;const waiting=refreshWaiters.splice(0);if(waiting.length)refresh().finally(()=>waiting.forEach(resolve=>resolve()));}
}
function renderProviders(){
 const label=key=>'<span data-i18n="'+esc(key)+'">'+esc(t(key))+'</span>';
 const option=(value,key)=>'<option value="'+value+'" data-i18n="'+esc(key)+'">'+esc(t(key))+'</option>';
 $('provider-cards').innerHTML=ROLES.map(role=>{
  const c=state.providers[role];
  return '<fieldset class="provider-card" id="card-'+role+'"><legend><span id="connection-label-'+role+'">'+roleLabel(role)+'</span></legend><label>'+label('Provider')+'<select id="provider-'+role+'">'+Object.entries(state.provider_catalog).map(([id,p])=>'<option value="'+id+'" data-i18n="'+esc(p.label)+'" '+(id===c.provider?'selected':'')+'>'+esc(t(p.label))+'</option>').join('')+'</select></label>'+
  '<label>'+label('Model ID')+'<input id="model-'+role+'" value="'+esc(c.model)+'" required spellcheck="false" data-i18n-placeholder="Model ID available to your account" placeholder="'+esc(t('Model ID available to your account'))+'"></label>'+
  '<label id="base-label-'+role+'">'+label('API base URL')+'<input id="base-'+role+'" value="'+esc(c.base_url)+'" placeholder="https://example.com/v1" spellcheck="false"></label>'+
  '<label id="key-label-'+role+'">'+label('API Key')+'<input id="key-'+role+'" type="password" autocomplete="new-password" spellcheck="false" placeholder="'+esc(t(c.has_key?'Set for this session; leave blank to keep':'Stored only for this session'))+'"></label>'+
  '<label class="key-clear" id="clear-label-'+role+'"><input type="checkbox" id="clear-'+role+'">'+label('Clear the key for this session')+'</label>'+
  '<label id="mode-label-'+role+'">'+label('Structured output')+'<select id="mode-'+role+'">'+option('schema','JSON Schema (preferred)')+option('json','JSON object')+option('prompt','Prompt only')+'</select></label>'+
  '<p class="hint provider-help" id="help-'+role+'"></p><div class="actions"><button type="button" id="test-'+role+'">'+t('Save and test analyst')+'</button></div><p class="connection-result" id="result-'+role+'" role="status"></p></fieldset>';
 }).join('');
 for(const role of ROLES){
  $('mode-'+role).value=state.providers[role].json_mode;
  $('provider-'+role).onchange=()=>{const provider=$('provider-'+role).value;$('model-'+role).value='';$('key-'+role).value='';$('clear-'+role).checked=false;$('base-'+role).value=state.provider_catalog[provider].base_url||'';providerFields(role);markProviderDirty(role);};
  $('test-'+role).onclick=async()=>{try{await saveProviders([role]);await operate('/api/check',{role});}catch{}};
  providerFields(role);
 }
 SDI18n.applyStatic($('provider-cards'));
}
function providerFields(role){
 const provider=$('provider-'+role).value,cli=provider.endsWith('_cli'),custom=provider==='compatible';
 $('base-label-'+role).hidden=!custom;$('mode-label-'+role).hidden=!custom;$('key-label-'+role).hidden=cli;$('clear-label-'+role).hidden=cli;
 $('base-'+role).required=custom;
 const help={codex_cli:t("Uses your local Codex login. Install Codex, run codex login in a terminal, then enter a model ID available to your account."),claude_cli:t("Uses your local Claude Code login. Install Claude Code, run claude auth login in a terminal, then enter an available model ID."),openai:t("Uses an OpenAI Platform API key and API billing, separate from ChatGPT login."),anthropic:t("Uses a Claude Console API key and API billing, separate from Claude Code login."),compatible:t("Enter an OpenAI-compatible base URL (usually ending in /v1). Remote HTTPS and loopback HTTP are supported. If JSON Schema is unsupported, choose another output mode; every result is still validated.")};
 $('help-'+role).textContent=help[provider];
}
function markProviderDirty(role){
 providerDirtyRoles.add(role);updateProviderStatus();updateConnectionStatus();updateActionAvailability();
}
function providerInputChanged(event){const card=event.target.closest('.provider-card');if(card)markProviderDirty(card.id.slice(5));}
$('providers-form').addEventListener('input',providerInputChanged);
$('providers-form').addEventListener('change',providerInputChanged);
$('providers-form').onsubmit=async event=>{event.preventDefault();try{await saveProviders();toast(savedAnalysis().mode==='single'?t("Connection saved"):t("Connections saved"));}catch{}};
async function saveProviders(roles=requiredRoles()){
 if(configurationLocked()||analysisDirty)throw Error(t("Save or revert your mode selection before changing connections"));
 if(roles.some(role=>!requiredRoles().includes(role)))throw Error(t("This connection is not used in the saved mode"));
 for(const role of roles)for(const field of $('card-'+role).elements)if(!field.checkValidity()){field.reportValidity();throw Error(t("Complete the active model connection settings"));}
 const body={};
 for(const role of roles)body[role]={provider:$('provider-'+role).value,model:$('model-'+role).value,base_url:$('base-'+role).value,api_key:$('key-'+role).value,clear_key:$('clear-'+role).checked,json_mode:$('mode-'+role).value};
 providerSaving=true;updateAnalysisStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();
 try{
  await api('/api/providers',body);
  for(const role of roles){providerDirtyRoles.delete(role);$('key-'+role).value='';$('clear-'+role).checked=false;}
  await refresh();
 }catch(error){toast(tx(error.message));throw error;}
 finally{providerSaving=false;updateAnalysisStatus();updateProviderStatus();updateConnectionStatus();updateActionAvailability();}
}
function updateProviderStatus(){
 if(!state||!providerLoaded)return;
 const locked=configurationLocked(),draft=modeDraft(),displayedRoles=rolesFor(draft),single=draft.mode==='single';
 providerDirty=requiredRoles().some(role=>providerDirtyRoles.has(role));
 $('provider-cards').classList.toggle('single-provider',single);
 for(const role of ROLES){
  const visible=displayedRoles.includes(role),dirty=providerDirtyRoles.has(role),c=state.connections[role]||{};
  const labels={ready:t("Connected · structured output validated"),untested:t("Not tested"),checking:t("Testing…"),error:t("Connection failed")};
  // Hide the unused card without replacing its inputs or discarding a draft key.
  $('card-'+role).hidden=!visible;
  $('card-'+role).disabled=locked||!visible;
  $('connection-label-'+role).textContent=connectionLabel(role,draft);
  $('test-'+role).textContent=single?t("Save and test connection"):t("Save and test analyst");
  $('test-'+role).disabled=locked||!visible||analysisDirty;
  $('result-'+role).textContent=dirty?t("Unsaved changes; save and test this connection"):(labels[c.status]||t("Not tested"))+(c.detail&&c.status==='error'?': '+tx(c.detail):'')+(c.status==='ready'?' · '+c.model:'');
  $('result-'+role).classList.toggle('connection-error',visible&&!dirty&&c.status==='error');
  $('key-'+role).placeholder=state.providers[role].has_key?t("Set for this session; leave blank to keep"):t("Stored only for this session");
 }
 $('save-providers').disabled=locked||analysisDirty;
 $('save-providers').textContent=single?t("Save connection"):t("Save connections");
 const displayedDirty=displayedRoles.some(role=>providerDirtyRoles.has(role));
 const hiddenDrafts=ROLES.some(role=>!displayedRoles.includes(role)&&providerDirtyRoles.has(role));
 $('provider-save-status').textContent=providerSaving?t("Saving…"):analysisDirty?t("Save or revert the mode selection first."):(displayedDirty?t("Unsaved connection changes. "):t("Connection settings saved. "))+(hiddenDrafts?t("Your other connection draft is retained for dual agent mode."):'');
}
function renderLanguage(){
 document.title=t(pages[currentPage||'trading'])+' · SignalDesk';
 if(!state)return;
 const scroll=window.scrollY;
 syncWorkControls();
 if(providerLoaded)for(const role of ROLES)providerFields(role);
 renderEngine();renderLedger();renderHistory();
 const run=state.runs.find(r=>r.id===selected)||state.runs[0];
 renderKey=runRenderKey(run);renderRun(run);rerenderFilingsPreview();
 if(backtestLoading)$('backtest-results').innerHTML='<p class="hint">'+esc(t('Loading historical daily bars and replaying the rules…'))+'</p>';
 else if(lastBacktestError)$('backtest-results').innerHTML='<p class="error">'+esc(tx(lastBacktestError))+'</p>';
 else if(lastBacktest)renderBacktest(lastBacktest);
 updateActionAvailability();
 window.scrollTo(0,scroll);
}
SDI18n.onChange(renderLanguage);
SDI18n.applyStatic();showPage();refresh();setInterval(refresh,2500);
