#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V3.1：低位反转 + 布林带均值回归。仅用于研究和模拟，不连接券商。回测规则经真实样本信号覆盖检查。"""
from __future__ import annotations
import numpy as np
import pandas as pd

REQUIRED={"date","open","high","low","close","volume"}

def indicators(frame: pd.DataFrame) -> pd.DataFrame:
    missing=REQUIRED-set(frame.columns)
    if missing: raise ValueError(f"缺少字段: {sorted(missing)}")
    d=frame.copy()
    d["date"]=pd.to_datetime(d["date"])
    for c in ("open","high","low","close","volume"): d[c]=pd.to_numeric(d[c],errors="coerce")
    d=d.dropna(subset=list(REQUIRED)).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    if len(d)<250: raise ValueError(f"至少需要250个交易日，当前{len(d)}")
    c=d.close
    d["ma5"]=c.rolling(5).mean(); d["ma10"]=c.rolling(10).mean()
    d["ma20"]=c.rolling(20).mean(); d["ma60"]=c.rolling(60).mean()
    mid=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0)
    d["bb_mid"]=mid; d["bb_upper"]=mid+2*sd; d["bb_lower"]=mid-2*sd
    d["percent_b"]=(c-d.bb_lower)/(d.bb_upper-d.bb_lower).replace(0,np.nan)
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    d["rsi14"]=100-100/(1+gain/loss.replace(0,np.nan))
    e12=c.ewm(span=12,adjust=False).mean(); e26=c.ewm(span=26,adjust=False).mean()
    d["dif"]=e12-e26; d["dea"]=d.dif.ewm(span=9,adjust=False).mean()
    prev=c.shift(1)
    tr=pd.concat([(d.high-d.low),(d.high-prev).abs(),(d.low-prev).abs()],axis=1).max(axis=1)
    d["atr14"]=tr.ewm(alpha=1/14,adjust=False).mean()
    d["volume_ratio"]=d.volume/d.volume.rolling(20).mean()
    roll_hi=d.high.rolling(250,min_periods=250).max()
    roll_lo=d.low.rolling(250,min_periods=250).min()
    d["price_rank"]=(c-roll_lo)/(roll_hi-roll_lo).replace(0,np.nan)
    d["ma20_slope5"]=d.ma20/d.ma20.shift(5)-1
    return d

def signal_at(d: pd.DataFrame, i: int, strategy: str) -> tuple[bool,bool,str]:
    """返回入场、出场、入场说明；信号只使用第i日及之前的数据。"""
    r=d.iloc[i]
    if i<250 or pd.isna(r.percent_b) or pd.isna(r.atr14): return False,False,""
    prev_b=d.percent_b.iloc[i-1]
    if strategy=="bollinger_original":
        return bool(r.percent_b<=0),bool(r.percent_b>=1),"原版%B<=0"
    if strategy=="v31":
        recent_oversold = d.percent_b.iloc[max(0,i-10):i].min() <= 0.5
        entry=(
            recent_oversold and pd.notna(prev_b) and r.percent_b>prev_b and r.percent_b<=0.9
            and 0.20<=r.price_rank<=0.50
            and r.ma20_slope5>=-0.005 and r.close>r.ma20
            and 35<=r.rsi14<=60 and r.rsi14>d.rsi14.iloc[i-1]
            and r.volume_ratio>=0.8
        )
        exit_signal=(r.percent_b>=1) or (
            d.dif.iloc[i-1]>=d.dea.iloc[i-1] and r.dif<r.dea and r.close<r.ma20
        )
        return bool(entry),bool(exit_signal),"近10日%B曾低于0.5后回升+低位趋势过滤"
    if strategy=="v30":
        # 与仓库既有V3.0评分函数保持一致，按每个历史时点截断数据，避免未来函数。
        from strategy_v3 import calculate_signal
        try: eligible=calculate_signal(d.iloc[:i+1].rename(columns={"date":"date"}))["eligible"]
        except Exception: eligible=False
        exit_signal=(r.percent_b>=1) or (
            d.dif.iloc[i-1]>=d.dea.iloc[i-1] and r.dif<r.dea and r.close<r.ma20
        )
        return bool(eligible),bool(exit_signal),"V3.0评分达到门槛"
    raise ValueError(f"未知策略: {strategy}")

def run_backtest(frame: pd.DataFrame, strategy: str, initial_cash: float=100000,
                 base_order_value: float=10000, max_position_pct: float=0.30,
                 risk_budget_pct: float=0.008, commission_rate: float=0.00025,
                 min_commission: float=5.0, stamp_duty: float=0.0005,
                 slippage: float=0.001) -> dict:
    """单股、单仓位回测。信号次日开盘执行；T+1；A股100股整数手。"""
    d=indicators(frame)
    cash=float(initial_cash); qty=0; entry_price=0.0; entry_atr=0.0
    stop=target2=target3=0.0; entry_idx=-1; partial_done=False
    pending_entry=None; pending_exit=False; trades=[]; equity_curve=[]
    def fee(value, sell=False, day=None):
        # A股证券交易印花税：2023-08-28起卖出税率由1‰减半至0.5‰。
        historical_stamp = 0.001 if sell and day is not None and pd.Timestamp(day) < pd.Timestamp("2023-08-28") else stamp_duty
        return max(min_commission,value*commission_rate)+(value*historical_stamp if sell else 0.0)
    def sell_shares(shares, raw_price, day, reason):
        nonlocal cash,qty
        if shares<=0: return
        px=raw_price*(1-slippage); value=shares*px
        cash+=value-fee(value,True,day); qty-=shares
        trades.append({"date":str(day.date()),"side":"SELL","shares":shares,"price":round(px,4),"entry_price":round(entry_price,4),"reason":reason})
    for i in range(len(d)):
        r=d.iloc[i]; day=r.date
        # 前一交易日收盘信号在今天开盘执行
        if pending_exit and qty>0:
            sell_shares(qty,float(r.open),day,"次日开盘信号退出")
            qty=0; pending_exit=False; pending_entry=None
        if pending_entry is not None and qty==0:
            atr_signal=pending_entry["atr"]
            raw=float(r.open); px=raw*(1+slippage)
            stop_candidate=px-2*atr_signal
            risk_per_share=max(px-stop_candidate,px*0.001)
            risk_qty=int((cash*risk_budget_pct/risk_per_share)//100)*100
            cap_qty=int((min(base_order_value,cash*max_position_pct)/px)//100)*100
            buy_qty=max(0,min(risk_qty,cap_qty))
            cost=buy_qty*px
            while buy_qty>=100 and cost+fee(cost)>cash:
                buy_qty-=100; cost=buy_qty*px
            if buy_qty>=100:
                cash-=cost+fee(cost); qty=buy_qty; entry_price=px; entry_atr=atr_signal
                stop=entry_price-2*entry_atr; target2=entry_price+4*entry_atr; target3=entry_price+6*entry_atr
                entry_idx=i; partial_done=False
                trades.append({"date":str(day.date()),"side":"BUY","shares":qty,"price":round(px,4),"reason":pending_entry["reason"]})
            pending_entry=None
        # T+1：买入当天不触发止损/止盈；日线同日同时触及止损与目标时按止损优先（保守假设）
        if qty>0 and i>entry_idx:
            if float(r.low)<=stop:
                fill=min(float(r.open),stop)
                sell_shares(qty,fill,day,"ATR止损"); qty=0
            elif strategy!="bollinger_original" and not partial_done and float(r.high)>=target2:
                half=(qty//2//100)*100
                if half>=100:
                    sell_shares(half,target2,day,"达到2R，部分止盈"); partial_done=True
            if qty>0 and strategy!="bollinger_original" and float(r.high)>=target3:
                sell_shares(qty,target3,day,"达到3R，全部止盈"); qty=0
        # 收盘后计算信号，下一交易日才执行
        if i<len(d)-1:
            buy_sig,exit_sig,reason=signal_at(d,i,strategy)
            if qty>0 and exit_sig: pending_exit=True
            elif qty==0 and pending_entry is None and buy_sig:
                pending_entry={"atr":float(r.atr14),"reason":reason}
        equity=cash+(qty*float(r.close) if qty else 0.0)
        equity_curve.append({"date":str(day.date()),"equity":equity,"close":float(r.close)})
    # 期末按最后收盘价估值，不强行制造最后一天成交
    final_equity=equity_curve[-1]["equity"] if equity_curve else initial_cash
    curve=pd.DataFrame(equity_curve)
    peak=curve.equity.cummax() if not curve.empty else pd.Series(dtype=float)
    max_dd=float((curve.equity/peak-1).min()) if not curve.empty else 0.0
    total_return=final_equity/initial_cash-1
    years=max((d.date.iloc[-1]-d.date.iloc[0]).days/365.25,1/365.25)
    cagr=(final_equity/initial_cash)**(1/years)-1 if final_equity>0 else -1.0
    sells=[t for t in trades if t["side"]=="SELL"]
    # 用现金流/已实现单笔配对估算胜率，分批退出按交易段统计
    wins=sum(1 for t in sells if t.get("price",0)>t.get("entry_price",0))
    closed=len(sells)
    return {"strategy":strategy,"start_date":str(d.date.iloc[0].date()),"end_date":str(d.date.iloc[-1].date()),
            "bars":len(d),"initial_cash":initial_cash,"final_equity":round(final_equity,2),
            "total_return":round(total_return,6),"cagr":round(cagr,6),"max_drawdown":round(max_dd,6),
            "buy_count":sum(t["side"]=="BUY" for t in trades),"sell_count":len(sells),
            "sell_leg_win_rate":round(wins/closed,4) if closed else None,
            "open_shares":qty,"open_position_value":round(qty*float(d.close.iloc[-1]),2) if qty else 0,
            "trades":trades,"equity_curve":equity_curve}
