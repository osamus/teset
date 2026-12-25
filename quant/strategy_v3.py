#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股低位反转多因子策略 V3.0；仅研究/模拟，不连接券商。"""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

REQUIRED={"date","open","high","low","close","volume"}
WEIGHTS={"low":30,"trend":25,"momentum":20,"liquidity":15,"risk":10}
MIN_SCORE=75

def _rsi(c,n=14):
    d=c.diff(); up=d.clip(lower=0).ewm(alpha=1/n,adjust=False).mean()
    dn=(-d.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+up/dn.replace(0,np.nan))

def _atr(d,n=14):
    p=d.close.shift(1)
    tr=pd.concat([d.high-d.low,(d.high-p).abs(),(d.low-p).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False).mean()

def _clean(frame):
    missing=REQUIRED-set(frame.columns)
    if missing: raise ValueError(f"缺少行情字段: {sorted(missing)}")
    d=frame.copy(); d["date"]=pd.to_datetime(d.date)
    for col in REQUIRED-{"date"}: d[col]=pd.to_numeric(d[col],errors="coerce")
    d=d.dropna(subset=list(REQUIRED)).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    if len(d)<250: raise ValueError(f"至少需要250个交易日，当前只有{len(d)}")
    return d

def calculate_signal(frame:pd.DataFrame,symbol:str="",name:str="")->dict:
    """只使用输入截止日及之前的数据，输出最新日评分。"""
    d=_clean(frame); c=d.close
    ma5=c.rolling(5).mean(); ma10=c.rolling(10).mean(); ma20=c.rolling(20).mean()
    e12=c.ewm(span=12,adjust=False).mean(); e26=c.ewm(span=26,adjust=False).mean()
    dif=e12-e26; dea=dif.ewm(span=9,adjust=False).mean()
    rsi=_rsi(c); atr=_atr(d)
    mid=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0)
    pct_b=(c-(mid-2*sd))/(4*sd).replace(0,np.nan)
    volma=d.volume.rolling(20).mean()
    i=len(d)-1; close=float(c.iloc[i]); high250=float(d.high.iloc[i-249:i+1].max())
    low250=float(d.low.iloc[i-249:i+1].min())
    rank=(close-low250)/(high250-low250) if high250>low250 else np.nan
    dd=close/high250-1 if high250 else np.nan
    slope=ma20.iloc[i]/ma20.iloc[i-5]-1 if pd.notna(ma20.iloc[i-5]) and ma20.iloc[i-5] else np.nan
    rv=float(rsi.iloc[i]); volratio=float(d.volume.iloc[i]/volma.iloc[i]) if pd.notna(volma.iloc[i]) and volma.iloc[i]>0 else np.nan
    a=float(atr.iloc[i]); b=float(pct_b.iloc[i]) if pd.notna(pct_b.iloc[i]) else np.nan
    cross=dif.iloc[i]>dea.iloc[i] and dif.iloc[i-1]<=dea.iloc[i-1]
    dif_up=dif.iloc[i]>dif.iloc[i-1]>dif.iloc[i-2]
    rsi_up=rv>float(rsi.iloc[i-1])
    ret20=close/float(c.iloc[i-20])-1
    prev20=float(c.iloc[i-20])/float(c.iloc[i-40])-1 if c.iloc[i-40]>0 else np.nan
    low_score=15 if .20<=rank<=.40 else (10 if .15<=rank<=.50 else 0)
    if -.45<=dd<=-.15: low_score+=10
    if -0.10<=b<=.25: low_score+=5
    trend_score=(10 if pd.notna(slope) and slope>=0 else 0)+(8 if close>ma20.iloc[i] else 0)+(7 if ma5.iloc[i]>ma10.iloc[i] else 0)
    momentum_score=(8 if cross or dif_up else 0)+(6 if 35<=rv<=60 and rsi_up else 0)+(6 if pd.notna(prev20) and ret20>prev20 else 0)
    liquidity_score=(6 if pd.notna(volratio) and volratio>=1.2 else 0)
    turnover=float(d.turnover.iloc[i]) if "turnover" in d and pd.notna(d.turnover.iloc[i]) else np.nan
    if pd.notna(turnover) and turnover<=0.3: turnover*=100.0  # 腾讯接口常用小数比例，统一换算为百分数
    amount=float(d.amount.iloc[i]) if "amount" in d and pd.notna(d.amount.iloc[i]) else np.nan
    if pd.notna(turnover) and .5<=turnover<=15: liquidity_score+=4
    if pd.notna(amount) and amount>=2e7: liquidity_score+=5
    stop=close-2*a; stop_pct=(close-stop)/close if close>0 else np.inf
    room=high250-close; required_room=4*a
    risk_score=(4 if 0<stop<close and stop_pct<=.08 else (2 if 0<stop<close and stop_pct<=.10 else 0))
    risk_score+=(4 if required_room>0 and room>=required_room else (2 if required_room>0 and room>=3*a else 0))
    risk_score+=(2 if pd.notna(volratio) and volratio>=.8 else 0)
    score=int(low_score+trend_score+momentum_score+liquidity_score+risk_score)
    checks={
      "low_zone":bool(.20<=rank<=.50),
      "trend_stabilizing":bool(pd.notna(slope) and slope>=-.005),
      "above_ma20":bool(close>ma20.iloc[i]),
      "momentum_confirmed":bool(cross or dif_up or (rv>=35 and rsi_up)),
      "liquidity_ok":bool(pd.notna(volratio) and volratio>=.8),
      "valid_stop":bool(0<stop<close and stop_pct<=.10),
      "two_r_room":bool(room>=required_room),
    }
    eligible=score>=MIN_SCORE and all(checks.values())
    return {"symbol":symbol,"name":name,"date":d.date.iloc[i].strftime("%Y-%m-%d"),
      "close":round(close,3),"score":score,"eligible":eligible,"price_rank":round(float(rank),4),
      "drawdown_from_250d_high":round(float(dd),4),"ma20":round(float(ma20.iloc[i]),3),
      "ma20_slope_5d":round(float(slope),5),"rsi14":round(rv,2),
      "volume_ratio20":round(float(volratio),3),"macd_dif":round(float(dif.iloc[i]),4),
      "macd_dea":round(float(dea.iloc[i]),4),"atr14":round(a,4),"initial_stop":round(stop,3),
      "two_r_target":round(close+4*a,3),"scores":{"low":low_score,"trend":trend_score,
      "momentum":momentum_score,"liquidity":liquidity_score,"risk":risk_score},
      "checks":checks,"status":"模拟买入候选" if eligible else "观察/不买入"}

def signal_at(frame:pd.DataFrame,i:int)->tuple[bool,bool,str]:
    """历史时点信号：只截取第i日及之前的数据，严格避免未来函数。"""
    if i<249: return False,False,""
    try: s=calculate_signal(frame.iloc[:i+1])
    except (ValueError,TypeError): return False,False,""
    row=frame.iloc[i]; prev=frame.iloc[i-1]
    e12=frame.close.iloc[:i+1].ewm(span=12,adjust=False).mean()
    e26=frame.close.iloc[:i+1].ewm(span=26,adjust=False).mean()
    dif=e12-e26; dea=dif.ewm(span=9,adjust=False).mean()
    exit_sig=bool(dif.iloc[-2]>=dea.iloc[-2] and dif.iloc[-1]<dea.iloc[-1] and row.close<frame.close.iloc[:i+1].rolling(20).mean().iloc[-1])
    return bool(s["eligible"]),exit_sig,"V3.0评分达标且硬条件通过"

def run_backtest(frame:pd.DataFrame,initial_cash=100000,base_order_value=10000,
                 max_position_pct=.30,risk_budget_pct=.008,commission_rate=.00025,
                 min_commission=5,stamp_duty=.0005,slippage=.001,signal_function=None)->dict:
    """单股单仓位；收盘信号次日开盘成交；T+1、100股整数手。"""
    d=_clean(frame); signal_function=signal_function or signal_at; cash=float(initial_cash); qty=0; entry=0.; entry_atr=0.; stop=0.; t2=0.; t3=0.
    entry_i=-1; half_done=False; pending=None; pending_exit=False; trades=[]; curve=[]
    def fee(v,sell=False,day=None):
        tax=(.001 if sell and day is not None and pd.Timestamp(day)<pd.Timestamp("2023-08-28") else stamp_duty) if sell else 0
        return max(min_commission,v*commission_rate)+v*tax
    def sell(shares,raw,day,reason):
        nonlocal cash,qty
        px=raw*(1-slippage); value=shares*px
        cash+=value-fee(value,True,day); qty-=shares
        trades.append({"date":str(pd.Timestamp(day).date()),"side":"SELL","shares":shares,"price":round(px,4),"entry_price":round(entry,4),"reason":reason})
    for i,r in d.iterrows():
        day=r.date
        if pending_exit and qty:
            sell(qty,float(r.open),day,"次日开盘趋势退出"); qty=0; pending_exit=False
        if pending is not None and qty==0:
            px=float(r.open)*(1+slippage); a=pending["atr"]
            risk=max(2*a,px*.001); risk_qty=int((cash*risk_budget_pct/risk)//100)*100
            cap=int((min(base_order_value,cash*max_position_pct)/px)//100)*100
            buy=max(0,min(risk_qty,cap)); cost=buy*px
            while buy>=100 and cost+fee(cost)>cash: buy-=100; cost=buy*px
            if buy>=100:
                cash-=cost+fee(cost); qty=buy; entry=px; entry_atr=a; stop=entry-2*a
                t2=entry+4*a; t3=entry+6*a; entry_i=i; half_done=False
                trades.append({"date":str(pd.Timestamp(day).date()),"side":"BUY","shares":qty,"price":round(px,4),"reason":pending["reason"]})
            pending=None
        if qty and i>entry_i:
            if float(r.low)<=stop:
                sell(qty,min(float(r.open),stop),day,"2ATR止损"); qty=0
            elif not half_done and float(r.high)>=t2:
                half=(qty//2//100)*100
                if half>=100: sell(half,t2,day,"达到2R，部分止盈"); half_done=True
            if qty and float(r.high)>=t3: sell(qty,t3,day,"达到3R，全部止盈"); qty=0
        if i<len(d)-1:
            buy_sig,exit_sig,reason=signal_function(d,i)
            if qty and exit_sig: pending_exit=True
            elif qty==0 and pending is None and buy_sig: pending={"atr":float(_atr(d.iloc[:i+1]).iloc[-1]),"reason":reason}
        curve.append({"date":str(pd.Timestamp(day).date()),"equity":cash+qty*float(r.close),"close":float(r.close)})
    eq=pd.DataFrame(curve); final=float(eq.equity.iloc[-1]); peak=eq.equity.cummax()
    sells=[x for x in trades if x["side"]=="SELL"]
    wins=sum(x["price"]>x["entry_price"] for x in sells)
    years=max((d.date.iloc[-1]-d.date.iloc[0]).days/365.25,1/365.25)
    return {"strategy":"v30","start_date":str(d.date.iloc[0].date()),"end_date":str(d.date.iloc[-1].date()),
      "bars":len(d),"initial_cash":initial_cash,"final_equity":round(final,2),
      "total_return":round(final/initial_cash-1,6),"cagr":round((final/initial_cash)**(1/years)-1,6) if final>0 else -1,
      "max_drawdown":round(float((eq.equity/peak-1).min()),6),
      "buy_count":sum(x["side"]=="BUY" for x in trades),"sell_count":len(sells),
      "sell_leg_win_rate":round(wins/len(sells),4) if sells else None,"open_shares":qty,
      "open_position_value":round(qty*float(d.close.iloc[-1]),2),"trades":trades,"equity_curve":curve}

def scan_csv(path:Path)->pd.DataFrame:
    raw=pd.read_csv(path)
    if "symbol" not in raw: raw["symbol"]=path.stem
    if "name" not in raw: raw["name"]=""
    rows=[]
    for (symbol,name),g in raw.groupby(["symbol","name"],dropna=False):
        try: rows.append(calculate_signal(g,str(symbol),str(name)))
        except (ValueError,TypeError) as e: rows.append({"symbol":str(symbol),"name":str(name),"eligible":False,"status":f"数据不足/错误: {e}"})
    return pd.DataFrame(rows).sort_values(["eligible","score"],ascending=[False,False],na_position="last")

def main():
    p=argparse.ArgumentParser(description="A股低位反转多因子策略V3.0")
    p.add_argument("--csv",required=True); p.add_argument("--out",default="reports/strategy_v3_scan.csv")
    a=p.parse_args(); out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    result=scan_csv(Path(a.csv)); result.to_csv(out,index=False,encoding="utf-8-sig")
    print(result[["symbol","name","date","close","score","eligible","status"]].to_string(index=False))
if __name__=="__main__": main()
