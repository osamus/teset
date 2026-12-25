#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯布林带均值回归 + RSI6策略；仅历史研究和模拟，不连接券商。"""
from __future__ import annotations
import numpy as np
import pandas as pd

REQ={"date","open","high","low","close","volume"}

def prepare(frame):
    miss=REQ-set(frame.columns)
    if miss: raise ValueError(f"缺少字段: {sorted(miss)}")
    d=frame.copy()
    d["date"]=pd.to_datetime(d.date)
    for c in REQ-{"date"}: d[c]=pd.to_numeric(d[c],errors="coerce")
    return d.dropna(subset=list(REQ)).sort_values("date").drop_duplicates("date").reset_index(drop=True)

def indicators(frame):
    d=prepare(frame); c=d.close
    mid=c.rolling(20).mean()
    sd=c.rolling(20).std(ddof=0)
    d["boll_mid"]=mid
    d["boll_up"]=mid+2*sd
    d["boll_low"]=mid-2*sd
    width=(d.boll_up-d.boll_low).replace(0,np.nan)
    d["percent_b"]=(c-d.boll_low)/width
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/6,adjust=False,min_periods=6).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/6,adjust=False,min_periods=6).mean()
    rs=gain/loss.replace(0,np.nan)
    d["rsi6"]=100-100/(1+rs)
    d.loc[(loss==0)&(gain>0),"rsi6"]=100
    d.loc[(loss==0)&(gain==0),"rsi6"]=50
    return d

def signal_at(frame,i):
    if i<20: return False,False,""
    d=indicators(frame.iloc[:i+1])
    cur=d.iloc[-1]; prev=d.iloc[-2]
    buy=bool(pd.notna(cur.percent_b) and pd.notna(cur.rsi6) and
             prev.percent_b<=0<cur.percent_b and 35<=cur.rsi6<=60 and cur.rsi6>prev.rsi6)
    # 纯指标退出：回到中轨先卖半仓；上轨或RSI6过热退出剩余仓位
    exit_all=bool((pd.notna(cur.percent_b) and cur.percent_b>=1) or
                  (pd.notna(cur.rsi6) and cur.rsi6>=70))
    return buy,exit_all,"%B由下向上收复0且RSI6为35-60并上升"

def backtest(frame,initial_cash=100000,order_value=10000,commission=.00025,
             min_commission=5,slippage=.001):
    d=indicators(frame)
    cash=float(initial_cash); qty=0; entry=0.; entry_i=-1; half=False
    pending_buy=False; pending_sell=False; trades=[]; curve=[]
    def fee(value,sell=False,day=None):
        tax=(.001 if sell and day<pd.Timestamp("2023-08-28") else .0005) if sell else 0
        return max(min_commission,value*commission)+value*tax
    def sell(n,raw,day,reason):
        nonlocal cash,qty
        px=raw*(1-slippage); val=n*px
        cash+=val-fee(val,True,day); qty-=n
        trades.append({"date":str(day.date()),"side":"SELL","shares":n,"price":round(px,4),
                       "entry_price":round(entry,4),"reason":reason})
    for i,r in d.iterrows():
        day=r.date
        if pending_sell and qty:
            sell(qty,float(r.open),day,"次日开盘：布林上轨/RSI6过热")
            pending_sell=False; half=False
        if pending_buy and qty==0:
            px=float(r.open)*(1+slippage)
            n=int(min(order_value,cash*.30)/px//100)*100
            val=n*px
            while n>=100 and val+fee(val)>cash: n-=100; val=n*px
            if n>=100:
                cash-=val+fee(val); qty=n; entry=px; entry_i=i; half=False
                trades.append({"date":str(day.date()),"side":"BUY","shares":n,"price":round(px,4),
                               "entry_price":round(px,4),"reason":"%B上穿0 + RSI6上行"})
            pending_buy=False
        if qty and i>entry_i:
            # 固定5%价格止损，不引入ATR/均线等其他指标
            if float(r.low)<=entry*.95:
                sell(qty,min(float(r.open),entry*.95),day,"固定5%止损")
                qty=0; half=False
            else:
                if not half and float(r.high)>=float(r.boll_mid):
                    n=(qty//2//100)*100
                    if n>=100:
                        sell(n,float(r.boll_mid),day,"回归布林中轨：卖出半仓")
                        half=True
                if qty and (float(r.high)>=float(r.boll_up) or
                            (pd.notna(r.rsi6) and float(r.rsi6)>=70)):
                    sell(qty,float(r.boll_up) if float(r.high)>=float(r.boll_up) else float(r.close),
                         day,"触及布林上轨/RSI6>=70")
                    half=False
        if i<len(d)-1:
            buy_sig,exit_sig,_=signal_at(d,i)
            if qty and exit_sig: pending_sell=True
            elif qty==0 and not pending_buy and buy_sig: pending_buy=True
        curve.append({"date":str(day.date()),"equity":cash+qty*float(r.close),"close":float(r.close)})
    eq=pd.DataFrame(curve); s=eq.equity; peak=s.cummax(); final=float(s.iloc[-1])
    years=max((d.date.iloc[-1]-d.date.iloc[0]).days/365.25,1/365.25)
    sells=[x for x in trades if x["side"]=="SELL"]
    return {"strategy":"bollinger_rsi6","start_date":str(d.date.iloc[0].date()),
      "end_date":str(d.date.iloc[-1].date()),"bars":len(d),"initial_cash":initial_cash,
      "final_equity":round(final,2),"total_return":round(final/initial_cash-1,6),
      "cagr":round((final/initial_cash)**(1/years)-1,6) if final>0 else -1,
      "max_drawdown":round(float((s/peak-1).min()),6),
      "buy_count":sum(x["side"]=="BUY" for x in trades),"sell_count":len(sells),
      "open_shares":qty,"open_position_value":round(qty*float(d.close.iloc[-1]),2),
      "trades":trades,"equity_curve":curve}

def main():
    import argparse
    p=argparse.ArgumentParser(); p.add_argument("--csv",required=True); p.add_argument("--out",default="reports")
    a=p.parse_args(); import json
    from pathlib import Path
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    d=pd.read_csv(a.csv); r=backtest(d)
    pd.DataFrame(r.pop("trades")).to_csv(out/"bollinger_rsi6_trades.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(r.pop("equity_curve")).to_csv(out/"bollinger_rsi6_equity.csv",index=False,encoding="utf-8-sig")
    (out/"bollinger_rsi6_summary.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
