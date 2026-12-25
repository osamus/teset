#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载002092历史日线并运行三策略单股对照回测。"""
from __future__ import annotations
import json, os
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import akshare as ak
from strategy_v31 import run_backtest

SYMBOL=os.getenv("TARGET_SYMBOL","002092")
LOOKBACK_DAYS=int(os.getenv("BACKTEST_LOOKBACK_DAYS","1825"))
OUT=Path(os.getenv("REPORT_DIR","reports")); OUT.mkdir(parents=True,exist_ok=True)

def main():
    end=datetime.now().strftime("%Y%m%d")
    start=(datetime.now()-timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    raw=ak.stock_zh_a_hist_em(symbol=SYMBOL,period="daily",start_date=start,end_date=end,adjust="qfq")
    if raw is None or raw.empty: raise RuntimeError(f"行情接口未返回{SYMBOL}历史行情，停止回测，不生成虚假结果")
    cols={"日期":"date","开盘":"open","最高":"high","最低":"low","收盘":"close","成交量":"volume","成交额":"amount","换手率":"turnover"}
    frame=raw[[c for c in cols if c in raw.columns]].rename(columns=cols)
    required={"date","open","high","low","close","volume"}
    if not required.issubset(frame.columns): raise RuntimeError(f"行情字段不完整：{list(frame.columns)}")
    frame["date"]=pd.to_datetime(frame.date)
    for c in ("open","high","low","close","volume","amount","turnover"):
        if c in frame.columns: frame[c]=pd.to_numeric(frame[c],errors="coerce")
    frame=frame.dropna().sort_values("date").reset_index(drop=True)
    if len(frame)<300: raise RuntimeError(f"历史数据不足300个交易日：{len(frame)}")
    frame.to_csv(OUT/"002092_history_qfq.csv",index=False,encoding="utf-8-sig")
    results=[]
    for strategy in ("bollinger_original","v30","v31"):
        result=run_backtest(frame,strategy)
        pd.DataFrame(result.pop("trades")).to_csv(OUT/f"backtest_{strategy}_trades.csv",index=False,encoding="utf-8-sig")
        pd.DataFrame(result.pop("equity_curve")).to_csv(OUT/f"backtest_{strategy}_equity.csv",index=False,encoding="utf-8-sig")
        results.append(result)
    summary=pd.DataFrame(results)
    summary.to_csv(OUT/"backtest_002092_comparison.csv",index=False,encoding="utf-8-sig")
    meta={"symbol":SYMBOL,"name":"中泰化学","source":"AKShare 东方财富日线接口",
      "adjustment":"前复权(qfq)","data_start":str(frame.date.min().date()),
      "data_end":str(frame.date.max().date()),"bars":len(frame),
      "assumptions":{"initial_cash":100000,"base_order_value":10000,"max_position_pct":0.30,
       "risk_budget_pct":0.008,"commission_rate":0.00025,"min_commission":5,
       "sell_stamp_duty":0.0005,"slippage_each_side":0.001,
       "execution":"收盘确认、下一交易日开盘执行","lot_size":100,"t_plus_one":True}}
    (OUT/"backtest_002092_metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# 中泰化学002092三策略单股回测","",
      f"- 数据区间：{meta['data_start']} 至 {meta['data_end']}（{len(frame)}根日K）",
      "- 数据来源：AKShare东方财富日线接口；前复权(qfq)。",
      "- 成交：收盘后生成信号，下一交易日开盘成交；T+1、100股整数手。",
      "- 费用假设：佣金0.025%（最低5元），卖出印花税0.05%，买卖各滑点0.1%。",
      "- 资金：初始10万元，单笔目标1万元，单股仓位上限30%，单笔风险预算0.8%。",
      "- 日K同日同时触及止损和止盈时，按止损优先的保守假设。原版布林策略保留%B上下轨规则，不额外添加止损。","",
      "| 策略 | 期末权益 | 总收益 | 年化收益 | 最大回撤 | 买入次数 | 卖出次数 | 未平仓股数 |",
      "|---|---:|---:|---:|---:|---:|---:|---:|"]
    labels={"bollinger_original":"DeepSeek量化3原版布林","v30":"V3.0低位反转多因子","v31":"V3.1低位+布林融合"}
    for r in results:
        lines.append(f"| {labels[r['strategy']]} | {r['final_equity']:.2f} | {r['total_return']:.2%} | {r['cagr']:.2%} | {r['max_drawdown']:.2%} | {r['buy_count']} | {r['sell_count']} | {r['open_shares']} |")
    lines += ["","## 文件","- backtest_002092_comparison.csv：指标汇总。","- backtest_*_trades.csv：逐笔成交。","- backtest_*_equity.csv：净值曲线。","- backtest_002092_metadata.json：数据和参数元信息。","",
      "> 这是单股票历史模拟，不是实盘结果。模型未完整模拟涨跌停无法成交、停牌、退市、分红现金流及公司行为；原版布林策略无止损，风险可能显著高于改进策略。策略参数未经样本外验证，不构成投资建议。"]
    (OUT/"backtest_002092_comparison.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines))

if __name__=="__main__": main()
