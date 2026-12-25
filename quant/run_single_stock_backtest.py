#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""002092历史对照：V3.0基准、V3.0-RSI实验策略、买入持有。"""
from __future__ import annotations
import json, os
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import akshare as ak
from strategy_v3 import run_backtest
from strategy_v3_rsi import run_backtest_rsi

SYMBOL=os.getenv("TARGET_SYMBOL","002092")
LOOKBACK_DAYS=int(os.getenv("BACKTEST_LOOKBACK_DAYS","1825"))
OUT=Path(os.getenv("REPORT_DIR","reports")); OUT.mkdir(parents=True,exist_ok=True)

def fetch_history(start,end):
    prefix="sh" if SYMBOL.startswith(("6","9")) else "sz"; ts=prefix+SYMBOL
    sources=[("腾讯证券",lambda:ak.stock_zh_a_hist_tx(symbol=ts,start_date=start,end_date=end,adjust="qfq")),
             ("新浪财经",lambda:ak.stock_zh_a_daily(symbol=ts,start_date=start,end_date=end,adjust="qfq"))]
    errors=[]; aliases={"日期":"date","开盘":"open","最高":"high","最低":"low","收盘":"close","成交量":"volume","成交额":"amount","换手率":"turnover"}
    required={"date","open","high","low","close","volume"}
    for name,load in sources:
        try:
            raw=load()
            if raw is None or raw.empty: errors.append(f"{name}:空数据"); continue
            d=raw.rename(columns=aliases).copy()
            if required-set(d.columns): errors.append(f"{name}:字段不完整"); continue
            d=d[[x for x in ("date","open","high","low","close","volume","amount","turnover") if x in d.columns]]
            d.date=pd.to_datetime(d.date,errors="coerce")
            for col in d.columns:
                if col!="date": d[col]=pd.to_numeric(d[col],errors="coerce")
            d=d.dropna(subset=list(required)).sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if len(d)<300: errors.append(f"{name}:仅{len(d)}根日K"); continue
            return d,name
        except Exception as e: errors.append(f"{name}:{type(e).__name__}:{e}")
    raise RuntimeError("真实行情获取失败，停止回测；"+"；".join(errors))

def buy_hold(d,initial=100000,order=10000,commission=.00025,min_fee=5,slippage=.001):
    cash=float(initial); px=float(d.open.iloc[0])*(1+slippage)
    shares=int((min(order,initial*.30)/px)//100)*100; value=shares*px
    cash-=value+max(min_fee,value*commission)
    curve=[{"date":str(r.date.date()),"equity":cash+shares*float(r.close),"close":float(r.close)} for r in d.itertuples()]
    s=pd.Series([x["equity"] for x in curve]); peak=s.cummax(); final=float(s.iloc[-1])
    years=max((d.date.iloc[-1]-d.date.iloc[0]).days/365.25,1/365.25)
    return {"strategy":"buy_and_hold_10k","start_date":str(d.date.iloc[0].date()),"end_date":str(d.date.iloc[-1].date()),
      "bars":len(d),"initial_cash":initial,"final_equity":round(final,2),"total_return":round(final/initial-1,6),
      "cagr":round((final/initial)**(1/years)-1,6),"max_drawdown":round(float((s/peak-1).min()),6),
      "buy_count":1,"sell_count":0,"sell_leg_win_rate":None,"open_shares":shares,
      "open_position_value":round(shares*float(d.close.iloc[-1]),2),
      "trades":[{"date":str(d.date.iloc[0].date()),"side":"BUY","shares":shares,"price":round(px,4),"reason":"首日开盘买入并持有"}],
      "equity_curve":curve}

def main():
    end=datetime.now().strftime("%Y%m%d"); start=(datetime.now()-timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    frame,source=fetch_history(start,end)
    frame.to_csv(OUT/"002092_history_qfq.csv",index=False,encoding="utf-8-sig")
    v30=run_backtest(frame)
    v30_rsi=run_backtest_rsi(frame)
    benchmark=buy_hold(frame)
    results=[v30,v30_rsi,benchmark]
    for result in results:
        key=result["strategy"]
        pd.DataFrame(result.pop("trades")).to_csv(OUT/f"backtest_{key}_trades.csv",index=False,encoding="utf-8-sig")
        pd.DataFrame(result.pop("equity_curve")).to_csv(OUT/f"backtest_{key}_equity.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(results).to_csv(OUT/"backtest_002092_v30_rsi_comparison.csv",index=False,encoding="utf-8-sig")
    meta={"symbol":SYMBOL,"name":"中泰化学","source":f"AKShare {source}历史日线","adjustment":"前复权(qfq)",
      "data_start":str(frame.date.min().date()),"data_end":str(frame.date.max().date()),"bars":len(frame),
      "strategies":["V3.0 baseline","V3.0-RSI experimental"],"assumptions":{"initial_cash":100000,"base_order_value":10000,
      "max_position_pct":.30,"risk_budget_pct":.008,"commission_rate":.00025,"minimum_commission":5,
      "sell_stamp_duty":"0.1% before 2023-08-28; 0.05% from 2023-08-28","slippage_each_side":.001,
      "execution":"收盘信号、下一交易日开盘成交","lot_size":100,"t_plus_one":True}}
    (OUT/"backtest_002092_metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
    labels={"v30":"V3.0低位反转多因子","v30_rsi":"V3.0-RSI增强策略","buy_and_hold_10k":"买入并持有（1万元基准）"}
    lines=["# 中泰化学002092：V3.0与V3.0-RSI历史回测对比","",
      f"- 数据区间：{meta['data_start']} 至 {meta['data_end']}，{len(frame)}根日K",
      f"- 数据源：{meta['source']}；前复权(qfq)。","- 信号：收盘确认，下一交易日开盘执行；T+1、100股整数手。",
      "- 成本：佣金0.025%（最低5元）；卖出印花税按历史税率；买卖各滑点0.1%。",
      "- 资金：10万元；单笔目标1万元；单股上限30%；风险预算0.8%。",
      "- RSI增强入场：RSI14处于40–62，连续两日上升，且RSI7高于RSI14；必须同时通过V3.0全部条件。",
      "- RSI增强退出：RSI14低于45并连续两日走弱，或RSI7下穿RSI14；且收盘低于MA10。V3.0原有MACD/MA20退出、ATR止损及分批止盈仍保留。","",
      "| 策略 | 期末权益 | 总收益 | 年化收益 | 最大回撤 | 买入 | 卖出 | 未平仓股数 |",
      "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in results:
        lines.append(f"| {labels[r['strategy']]} | {r['final_equity']:.2f} | {r['total_return']:.2%} | {r['cagr']:.2%} | {r['max_drawdown']:.2%} | {r['buy_count']} | {r['sell_count']} | {r['open_shares']} |")
    eq=pd.read_csv(OUT/"backtest_v30_equity.csv")
    eq["year"]=pd.to_datetime(eq.date).dt.year
    annual=eq.groupby("year").equity.agg(["first","last"])
    lines += ["","## V3.0年度账户权益变化","| 年份 | 年初权益 | 年末权益 | 年度变化 |","|---:|---:|---:|---:|"]
    for y,r in annual.iterrows(): lines.append(f"| {y} | {r['first']:.2f} | {r['last']:.2f} | {r['last']/r['first']-1:.2%} |")
    lines += ["","## 文件","- backtest_002092_v30_rsi_comparison.csv：V3.0、V3.0-RSI和买入持有对照。",
      "- backtest_v30_trades.csv / backtest_v30_equity.csv：V3.0基准成交与净值。",
      "- backtest_v30_rsi_trades.csv / backtest_v30_rsi_equity.csv：RSI实验策略成交与净值。",
      "- 002092_history_qfq.csv：原始行情。",
      "","注意：历史回测不是未来收益承诺；未完整模拟涨跌停排队、停牌、退市、分红现金流及公司行为，佣金/滑点为研究假设。需继续做样本外验证。"]
    (OUT/"backtest_002092_v30_rsi.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines))
if __name__=="__main__": main()
