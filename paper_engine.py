# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Deterministic long-only paper broker. Never connects to a brokerage."""
import copy, datetime as dt, math, uuid
from zoneinfo import ZoneInfo

MODELS={'codex':'gpt-6-astra','claude':'claude-fable-5-1'}
UNIVERSE=['AAPL','MSFT','NVDA','AMZN','GOOGL','META','AVGO','TSLA','JPM','V','MA','XOM','COST','WMT','HD','PG','JNJ','ORCL','NFLX','AMD']
DEFAULT_CONFIG={'universe':UNIVERSE,'candidates':4,'poll_seconds':60,'plan_minutes':30,'order_minutes':60,'max_positions':4,'risk_per_trade_pct':0.5,'daily_loss_pct':2,'max_drawdown_pct':8,'min_reward_risk':1.5,'max_hold_hours':48,'max_quote_age':180,'decision_mode':'ai','strategy':'trend_breakout','max_hold_sessions':10}

def timestamp():return dt.datetime.now(dt.timezone.utc).timestamp()
def iso(t=None):return dt.datetime.fromtimestamp(timestamp() if t is None else t,dt.timezone.utc).isoformat()
def epoch(v):return dt.datetime.fromisoformat(v).timestamp()
def day(t):return dt.datetime.fromtimestamp(t,ZoneInfo('America/New_York')).date().isoformat()
def fresh(q,config,t):
    try:return q['price']>0 and math.isfinite(q['price']) and -5<=t-epoch(q['asof'])<=config['max_quote_age']
    except (KeyError,TypeError,ValueError):return False

def market_open(q,t):return q.get('regular_start',0)<=t<q.get('regular_end',0)
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def state():
    return {'enabled':False,'config':copy.deepcopy(DEFAULT_CONFIG),'status':'Paused','quotes':{},'orders':[],'events':[],'equity_history':[],'last_tick':None,'next_tick_at':0,'next_plan_at':0,'last_plan_id':None,'selected':[],'risk':{'day':None,'day_start_equity':None,'peak_equity':None,'daily_halt':False,'drawdown_halt':False},'last_errors':{},'planning_error':None}

def event(engine,kind,message,t=None):
    engine['events'].append({'time':iso(t),'kind':kind,'message':message});engine['events']=engine['events'][-200:]

def rank_candidates(quotes,count,holdings):
    scores=[]
    for symbol,q in quotes.items():
        closes=[b['close'] for b in q.get('bars',[])]
        returns=[(b/a-1) for a,b in zip(closes,closes[1:]) if a>0]
        vol=math.sqrt(sum(r*r for r in returns[-20:])/max(1,len(returns[-20:]))) *100
        score=(q.get('change_20d_pct') or 0)-vol+(2 if q['price']>(q.get('sma20') or q['price']) else 0)
        if not q.get('stale',True):scores.append((score,symbol))
    scores.sort(reverse=True)
    # Holdings are always reviewed; screening only ranks candidates, not trades.
    return list(dict.fromkeys(list(holdings)+[s for _,s in scores[:count]]))

PLAN_ITEM={'type':'object','additionalProperties':False,'properties':{'symbol':{'type':'string'},'action':{'type':'string','enum':['ENTER','EXIT','HOLD']},'target_pct':{'type':'number'},'entry_low':{'type':'number'},'entry_high':{'type':'number'},'stop_loss':{'type':'number'},'take_profit':{'type':'number'},'reason':{'type':'string'},'risks':{'type':'array','items':{'type':'string'}}},'required':['symbol','action','target_pct','entry_low','entry_high','stop_loss','take_profit','reason','risks']}
PLAN_SCHEMA={'type':'object','additionalProperties':False,'properties':{'summary':{'type':'string'},'proposals':{'type':'array','items':PLAN_ITEM}},'required':['summary','proposals']}

def validate_plan(answer,symbols):
    if not isinstance(answer,dict) or not isinstance(answer.get('summary'),str):raise ValueError('Invalid plan format')
    plans=answer.get('proposals')
    if not isinstance(plans,list) or len(plans)!=len(symbols):raise ValueError('Plan does not cover every candidate')
    seen=set()
    for p in plans:
        if p.get('symbol') not in symbols or p['symbol'] in seen:raise ValueError('Plan contains duplicate or unrequested symbols')
        seen.add(p['symbol'])
        if p.get('action') not in ['ENTER','EXIT','HOLD']:raise ValueError('Unknown plan action')
        for k in ['target_pct','entry_low','entry_high','stop_loss','take_profit']:
            if not finite(p.get(k)) or p[k]<0:raise ValueError('Invalid plan price or allocation')
        if p['target_pct']>100:raise ValueError('Target allocation exceeds 100%')
        if not isinstance(p.get('reason'),str) or not isinstance(p.get('risks'),list) or any(not isinstance(x,str) for x in p['risks']):raise ValueError('Invalid plan reasoning')
    return answer

def consensus(a,b,symbols,settings,config):
    decisions=[]
    for symbol in symbols:
        x=next(p for p in a['proposals'] if p['symbol']==symbol);y=next(p for p in b['proposals'] if p['symbol']==symbol)
        d={'symbol':symbol,'action':'HOLD','reason':'Analysts disagree; no new order','codex_action':x['action'],'claude_action':y['action']}
        if x['action']==y['action']=='ENTER':
            low=max(x['entry_low'],y['entry_low']);high=min(x['entry_high'],y['entry_high']);stop=max(x['stop_loss'],y['stop_loss']);take=min(x['take_profit'],y['take_profit']);target=min(x['target_pct'],y['target_pct'],settings['max_position_pct'])
            rr=(take-high)/(high-stop) if high>stop else 0
            if 0<stop<low<=high<take and target>0 and rr>=config['min_reward_risk']:
                d.update(action='ENTER',entry_low=low,entry_high=high,stop_loss=stop,take_profit=take,target_pct=target,reward_risk=round(rr,2),reason='Both agree to enter; use the overlapping range and smaller allocation')
            else:d['reason']='No overlapping range, invalid protective levels or insufficient reward/risk'
        elif x['action']==y['action']=='EXIT':d.update(action='EXIT',reason='Both agree to exit the existing position')
        elif x['action']==y['action']=='HOLD':d['reason']='Both choose to hold'
        decisions.append(d)
    return decisions

def single_plan(answer,symbols,settings,config,role='codex'):
    """Apply entry constraints to one real analyst response, without consensus."""
    if role not in ('codex','claude'):raise ValueError('Unknown analyst role')
    validate_plan(answer,symbols)
    decisions=[]
    for symbol in symbols:
        proposal=next(p for p in answer['proposals'] if p['symbol']==symbol)
        decision={'symbol':symbol,'action':'HOLD','reason':'Selected analyst chooses to hold',role+'_action':proposal['action']}
        if proposal['action']=='ENTER':
            low=proposal['entry_low'];high=proposal['entry_high'];stop=proposal['stop_loss'];take=proposal['take_profit']
            target=min(proposal['target_pct'],settings['max_position_pct'])
            rr=(take-high)/(high-stop) if high>stop else 0
            if 0<stop<low<=high<take and target>0 and rr>=config['min_reward_risk']:
                decision.update(action='ENTER',entry_low=low,entry_high=high,stop_loss=stop,take_profit=take,target_pct=target,reward_risk=round(rr,2),reason='Selected analyst proposes entry; price, allocation and reward/risk rules passed')
            else:decision['reason']='Invalid entry or protective levels, zero allocation or insufficient reward/risk'
        elif proposal['action']=='EXIT':decision.update(action='EXIT',reason='Selected analyst proposes exiting the existing position')
        decisions.append(decision)
    return decisions

def install_plan(engine,decisions,run_id,ledger,t):
    quantitative=engine['config'].get('decision_mode')=='quant'
    changed={d['symbol'] for d in decisions}
    for order in engine['orders']:
        if order['status']=='pending' and (not quantitative or order['symbol'] in changed):order.update(status='cancelled',status_reason='Pending order replaced by a new plan',updated_at=iso(t))
    added=0
    for d in decisions:
        if d['action']=='HOLD':continue
        held=d['symbol'] in ledger['positions']
        if d['action']=='ENTER' and held:continue
        if d['action']=='EXIT' and not held:continue
        expiry=engine.get('market_close_at',0) if quantitative else t+engine['config']['order_minutes']*60
        if expiry<=t:continue
        order={**copy.deepcopy(d),'id':str(uuid.uuid4()),'run_id':run_id,'status':'pending','created_at':iso(t),'expires_at':iso(expiry),'last_quote_at':None}
        if quantitative:order['decision_mode']='quant'
        engine['orders'].append(order);added+=1
    engine['last_plan_id']=run_id
    # Retain all live orders and a bounded closed-order audit. Trades are never pruned.
    pending=[o for o in engine['orders'] if o['status']=='pending'];closed=[o for o in engine['orders'] if o['status']!='pending']
    engine['orders']=closed[-500:]+pending
    event(engine,'plan',f'Plan updated; {added} paper orders created',t)

def mark_equity(ledger,quotes):
    if any(s not in quotes for s in ledger['positions']):return None
    return ledger['cash']+sum(p['shares']*quotes[s]['price'] for s,p in ledger['positions'].items())

def fill_sell(ledger,engine,symbol,q,settings,t,reason,order=None):
    pos=ledger['positions'][symbol];shares=pos['shares'];fill=q['price']*(1-settings['slippage_bps']/10000);fee=settings['fee_usd']
    if shares*fill<fee:return False
    pnl=shares*(fill-pos['cost_basis'])-fee
    ledger['cash']=round(ledger['cash']+shares*fill-fee,6);del ledger['positions'][symbol]
    trade={'id':str(uuid.uuid4()),'run_id':order['run_id'] if order else pos.get('plan_run_id'),'created_at':iso(t),'symbol':symbol,'side':'SELL','shares':shares,'reference_price':q['price'],'fill_price':round(fill,6),'fee_usd':fee,'realized_pnl':pnl,'quote_asof':q['asof'],'kind':'AUTO_PAPER_FILL','reason':reason}
    trade.update({key:pos[key] for key in ('decision_mode','strategy','signal_date','max_hold_sessions') if key in pos})
    ledger['trades'].append(trade)
    for o in engine['orders']:
        if o['status']=='pending' and o['symbol']==symbol:o.update(status='cancelled',status_reason='Position exited',updated_at=iso(t))
    if order:order.update(status='filled',trade_id=trade['id'],updated_at=iso(t))
    event(engine,'fill',f'Paper SELL {symbol}: {shares} shares @ {fill:.2f}; {reason}',t)
    return True

def fill_buy(ledger,engine,order,q,quotes,settings,t):
    cfg=engine['config'];symbol=order['symbol'];price=q['price'];fill=price*(1+settings['slippage_bps']/10000);fee=settings['fee_usd']
    if not order['entry_low']<=price<=order['entry_high'] or fill>order['entry_high']:return False
    if symbol in ledger['positions']:order.update(status='cancelled',status_reason='Position already held; no additional entry');return False
    if len(ledger['positions'])>=cfg['max_positions']:order['status_reason']='Waiting for a free position slot';return False
    equity=mark_equity(ledger,quotes)
    if equity is None or equity<=0:return False
    invested=equity-ledger['cash'];slip=settings['slippage_bps']/10000
    risk_per_share=fill-order['stop_loss']*(1-slip)
    risk_budget=max(0,equity*cfg['risk_per_trade_pct']/100-2*fee)
    total_room=max(0,equity*settings['max_exposure_pct']/100-invested)
    budget=min(equity*min(order['target_pct'],settings['max_position_pct'])/100,total_room,max(0,ledger['cash']-fee))
    shares=max(0,min(math.floor(budget/fill),math.floor(risk_budget/risk_per_share)))
    while shares:
        neweq=equity-fee-shares*(fill-price)
        if shares*price<=neweq*settings['max_position_pct']/100 and invested+shares*price<=neweq*settings['max_exposure_pct']/100:break
        shares-=1
    if not shares:order['status_reason']='Cash, risk budget or whole-share constraint';return False
    ledger['cash']=round(ledger['cash']-shares*fill-fee,6)
    ledger['positions'][symbol]={'shares':shares,'cost_basis':(shares*fill+fee)/shares,'entry_price':fill,'entry_at':iso(t),'entry_quote_at':q['asof'],'stop_loss':order['stop_loss'],'take_profit':order['take_profit'],'plan_run_id':order['run_id'],'last_quote_at':q['asof']}
    metadata={key:order[key] for key in ('decision_mode','strategy','signal_date','max_hold_sessions') if key in order}
    ledger['positions'][symbol].update(metadata)
    trade={'id':str(uuid.uuid4()),'run_id':order['run_id'],'created_at':iso(t),'symbol':symbol,'side':'BUY','shares':shares,'reference_price':price,'fill_price':round(fill,6),'fee_usd':fee,'realized_pnl':None,'quote_asof':q['asof'],'kind':'AUTO_PAPER_FILL','reason':'Price entered the planned entry range'}
    trade.update(metadata)
    ledger['trades'].append(trade);order.update(status='filled',trade_id=trade['id'],updated_at=iso(t))
    event(engine,'fill',f'Paper BUY {symbol}: {shares} shares @ {fill:.2f}',t);return True

def tick(engine,ledger,new_quotes,settings,t):
    """Must be called under the application's state lock. No I/O or model calls."""
    engine['last_tick']=iso(t)
    # Failed downloads never fall back to cached quotes for execution.
    engine['quotes'].update(copy.deepcopy(new_quotes))
    for o in engine['orders']:
        if o['status']=='pending' and epoch(o['expires_at'])<=t:o.update(status='expired',status_reason='Plan expired',updated_at=iso(t))
    cfg=engine['config'];usable={s:q for s,q in new_quotes.items() if fresh(q,cfg,t) and market_open(q,t)}
    if not usable:engine['status']='Market closed or quotes stale; fills paused';return
    all_held=all(s in usable for s in ledger['positions'])
    equity=mark_equity(ledger,usable) if all_held else None
    risk=engine['risk']
    if equity is not None:
        today=day(t)
        if today!=risk['day']:risk.update(day=today,day_start_equity=equity,daily_halt=False)
        risk['peak_equity']=max(equity,risk['peak_equity'] or equity)
        loss=100*(1-equity/risk['day_start_equity']) if risk['day_start_equity'] else 0
        dd=100*(1-equity/risk['peak_equity']) if risk['peak_equity'] else 0
        if loss>=cfg['daily_loss_pct'] and not risk['daily_halt']:risk['daily_halt']=True;event(engine,'risk','Daily loss limit reached: stop entries and exit at subsequent valid reference quotes',t)
        if dd>=cfg['max_drawdown_pct'] and not risk['drawdown_halt']:risk['drawdown_halt']=True;event(engine,'risk','Drawdown limit reached: stop entries and exit positions; review the strategy before resetting',t)
    halted=risk['daily_halt'] or risk['drawdown_halt']
    if halted:
        for o in engine['orders']:
            if o['status']=='pending' and o['action']=='ENTER':o.update(status='cancelled',status_reason='Risk limit blocks new entries',updated_at=iso(t))
    # Protective exits are evaluated even when some other holdings lack quotes.
    for symbol,pos in list(ledger['positions'].items()):
        q=usable.get(symbol)
        if not q:continue
        if pos.get('decision_mode')=='quant' and pos.get('entry_at') and q.get('bars'):
            entry_day=day(epoch(pos['entry_at']))
            pos['hold_sessions']=sum(entry_day<b.get('session','')<day(t) for b in q['bars'])
            pos['hold_session_checked']=day(t)
        if pos.get('last_quote_at') and epoch(q['asof'])<=epoch(pos['last_quote_at']):continue
        if pos.get('entry_quote_at') and epoch(q['asof'])<=epoch(pos['entry_quote_at']):continue
        pos['last_quote_at']=q['asof'];reason=None
        if halted:reason='Account risk limit'
        elif pos.get('stop_loss') and q['price']<=pos['stop_loss']:reason='Stop triggered (current reference price with slippage)'
        elif pos.get('take_profit') and q['price']*(1-settings['slippage_bps']/10000)>=pos['take_profit']:reason='Take-profit triggered'
        elif pos.get('decision_mode')=='quant' and pos.get('hold_sessions',0)>=pos.get('max_hold_sessions',10):reason='Maximum completed trading sessions reached'
        elif pos.get('decision_mode')!='quant' and pos.get('entry_at') and t-epoch(pos['entry_at'])>=cfg['max_hold_hours']*3600:reason='Maximum holding time reached'
        if reason:fill_sell(ledger,engine,symbol,q,settings,t,reason)
    for o in engine['orders']:
        if o['status']!='pending':continue
        q=usable.get(o['symbol'])
        if not q:continue
        if epoch(q['asof'])<=epoch(o['created_at']):continue
        if o.get('last_quote_at') and epoch(q['asof'])<=epoch(o['last_quote_at']):continue
        o['last_quote_at']=q['asof']
        if o['action']=='EXIT':
            if o['symbol'] in ledger['positions']:fill_sell(ledger,engine,o['symbol'],q,settings,t,'Planned position exit',o)
            else:o.update(status='cancelled',status_reason='No position remains')
        elif not halted and all_held:fill_buy(ledger,engine,o,q,usable,settings,t)
    final_equity=mark_equity(ledger,usable)
    if final_equity is not None:
        engine['equity_history'].append({'time':iso(t),'equity':round(final_equity,2),'cash':ledger['cash']});engine['equity_history']=engine['equity_history'][-1000:]
    engine['status']='Risk limit: exits only' if halted else ('Some position quotes unavailable: entries paused' if not all_held else 'Running; waiting for a price trigger')
