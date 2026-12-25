#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""获取002092真实前复权行情，执行纯BOLL+RSI6回测。"""
import os
from datetime import datetime,timedelta
from pathlib import Path
import pandas as pd
import akshare as ak
from strategy_bollinger_rsi6 import backtest

SYMBOL=os.getenv("TARGET_SYMBOL","002092")
DAYS=int(os.getenv("BACKTEST_LOOKBACK_DAYS","1825"))
OUT=Path("reports"); OUT.mkdir(exist_ok=True)

def fetch(start,end):
    ts=("sh" if SYMBOL.startswith(("6","9")) else "sz")+SYMBOL
    sources=[("腾讯证券",lambda:ak.stock_zh_a_hist_tx(symbol=ts,start_date=start,end_date=end,adjust="qfq")),
             ("新浪财经",lambda:ak.stock_zh_a_daily(symbol=ts,start_date=start,end_date=end,adjust="qfq"))]
    aliases={"日期":"date","开盘":"open","最高":"high","最低":"low","收盘":"close","成交量":"volume"}
    errors=[]
    for name,fn in sources:
        try:
            d=fn()
            if d is None or d.empty: raise ValueError("空数据")
            d=d.rename(columns=aliases)
            req=["date","open","high","low","close","volume"]
            if not set(req).issubset(d.columns): raise ValueError("字段不全")
            d=d[req].copy(); d.date=pd.to_datetime(d.date,errors="coerce")
            for c in req[1:]: d[c]=pd.to_numeric(d[c],errors="coerce")
            d=d.dropna().sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if len(d)<300: raise ValueError(f"数据不足: {len(d)}")
            return d,name
        except Exception as e: errors.append(f"{name}: {e}")
    raise RuntimeError("无法获取真实历史行情；"+"; ".join(errors))

def main():
    end=datetime.now().strftime("%Y%m%d"); start=(datetime.now()-timedelta(days=DAYS)).strftime("%Y%m%d")
    d,source=fetch(start,end); d.to_csv(OUT/"002092_history_qfq.csv",index=False,encoding="utf-8-sig")
    r=backtest(d)
    trades=r.pop("trades"); curve=r.pop("equity_curve")
    pd.DataFrame(trades).to_csv(OUT/"bollinger_rsi6_trades.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(curve).to_csv(OUT/"bollinger_rsi6_equity.csv",index=False,encoding="utf-8-sig")
    r.update({"symbol":SYMBOL,"name":"中泰化学","source":f"AKShare {source}","adjustment":"前复权(qfq)",
      "bollinger":"20日均线，±2倍总体标准差","rsi":"Wilder RSI6",
      "entry":"前一日%B<=0且当日%B>0；RSI6为35-60且较前一日上升；收盘确认、次日开盘买入",
      "exit":"回到中轨卖半仓；触及上轨或RSI6>=70退出剩余；收盘止损价下方5%后次日开盘退出",
      "execution":"收盘确认、下一交易日开盘成交；T+1；100股整数手",
      "costs":"佣金0.025%最低5元；卖出印花税2023-08-28前0.1%、之后0.05%；双边滑点0.1%",
      "capital":"初始资金100000元；单笔目标10000元；单股资金上限30%"})
    import json
    (OUT/"bollinger_rsi6_summary.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# 中泰化学002092：布林带均值回归 + RSI6 回测","",
      f"- 数据：{r['start_date']} 至 {r['end_date']}，{r['bars']}根日K；来源：{r['source']}；前复权。",
      "- 指标仅使用布林带(20,2)和Wilder RSI6，不使用MACD、均线过滤、成交量过滤、ATR或V3评分。",
      f"- 入场：{r['entry']}。","- 退出：回到布林中轨卖出半仓；触及上轨或RSI6>=70退出剩余；固定5%止损。",
      "- 资金：10万元；单笔1万元；单股上限30%。","- 成本："+r["costs"],"",
      "| 指标 | 结果 |","|---|---:|",
      f"| 期末权益 | {r['final_equity']:.2f}元 |",f"| 总收益 | {r['total_return']:.2%} |",
      f"| 年化收益 | {r['cagr']:.2%} |",f"| 最大回撤 | {r['max_drawdown']:.2%} |",
      f"| 买入次数 | {r['buy_count']} |",f"| 卖出次数 | {r['sell_count']} |",
      f"| 未平仓股数 | {r['open_shares']} |","",
      "注意：收盘信号次日开盘成交；固定5%止损以日内最低价触发，遇跳空按开盘价执行。未完整模拟停牌、涨跌停排队、退市及分红现金流。回测不代表未来收益。"]
    (OUT/"bollinger_rsi6_summary.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines))
if __name__=="__main__": main()
