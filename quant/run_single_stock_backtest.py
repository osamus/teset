#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载002092历史日线并运行三策略单股对照回测。数据源优先腾讯，备用新浪。"""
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

def fetch_history(start, end):
    """优先腾讯历史行情，失败再尝试新浪；避开已被限流的东方财富接口。"""
    prefix = "sh" if SYMBOL.startswith(("6","9")) else "sz"
    tx_symbol = prefix + SYMBOL
    sources = [
        ("腾讯证券", lambda: ak.stock_zh_a_hist_tx(symbol=tx_symbol, start_date=start, end_date=end, adjust="qfq")),
        ("新浪财经", lambda: ak.stock_zh_a_daily(symbol=tx_symbol, start_date=start, end_date=end, adjust="qfq")),
    ]
    errors = []
    aliases = {"日期":"date","开盘":"open","最高":"high","最低":"low","收盘":"close","成交量":"volume","成交额":"amount","换手率":"turnover"}
    required={"date","open","high","low","close","volume"}
    for source_name, loader in sources:
        try:
            raw=loader()
            if raw is None or raw.empty:
                errors.append(f"{source_name}: 空数据")
                continue
            frame=raw.rename(columns=aliases).copy()
            missing=required-set(frame.columns)
            if missing:
                errors.append(f"{source_name}: 缺少字段 {sorted(missing)}")
                continue
            frame=frame[[col for col in ("date","open","high","low","close","volume","amount","turnover") if col in frame.columns]]
            frame["date"]=pd.to_datetime(frame["date"],errors="coerce")
            for col in ("open","high","low","close","volume","amount","turnover"):
                if col in frame.columns: frame[col]=pd.to_numeric(frame[col],errors="coerce")
            frame=frame.dropna(subset=list(required)).sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if len(frame)<300:
                errors.append(f"{source_name}: 仅返回{len(frame)}根有效日K")
                continue
            return frame, source_name
        except Exception as exc:
            errors.append(f"{source_name}: {type(exc).__name__}: {exc}")
    raise RuntimeError("所有真实行情源均未成功，停止回测；"+"；".join(errors))

def main():
    end=datetime.now().strftime("%Y%m%d")
    start=(datetime.now()-timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    frame, source_name = fetch_history(start, end)
    frame.to_csv(OUT/"002092_history_qfq.csv",index=False,encoding="utf-8-sig")
    results=[]
    for strategy in ("bollinger_original","v30","v31"):
        result=run_backtest(frame,strategy)
        pd.DataFrame(result.pop("trades")).to_csv(OUT/f"backtest_{strategy}_trades.csv",index=False,encoding="utf-8-sig")
        pd.DataFrame(result.pop("equity_curve")).to_csv(OUT/f"backtest_{strategy}_equity.csv",index=False,encoding="utf-8-sig")
        results.append(result)
    pd.DataFrame(results).to_csv(OUT/"backtest_002092_comparison.csv",index=False,encoding="utf-8-sig")
    meta={"symbol":SYMBOL,"name":"中泰化学","source":f"AKShare {source_name}历史日线接口","adjustment":"前复权(qfq)",
      "data_start":str(frame.date.min().date()),"data_end":str(frame.date.max().date()),"bars":len(frame),
      "assumptions":{"initial_cash":100000,"base_order_value":10000,"max_position_pct":0.30,"risk_budget_pct":0.008,
       "commission_rate":0.00025,"min_commission":5,"sell_stamp_duty_current":0.0005,"historical_sell_stamp_duty":"0.1% before 2023-08-28; 0.05% from 2023-08-28","slippage_each_side":0.001,
       "execution":"收盘确认、下一交易日开盘执行","lot_size":100,"t_plus_one":True}}
    (OUT/"backtest_002092_metadata.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
    labels={"bollinger_original":"DeepSeek量化3原版布林","v30":"V3.0低位反转多因子","v31":"V3.1低位+布林融合"}
    lines=["# 中泰化学002092三策略单股回测","",f"- 数据区间：{meta['data_start']} 至 {meta['data_end']}（{len(frame)}根日K）",
      f"- 数据来源：{meta['source']}；前复权(qfq)。","- 成交：收盘后确认信号，下一交易日开盘执行；T+1、100股整数手。",
      "- 费用假设：佣金0.025%（最低5元）；卖出印花税按历史政策，2023-08-28前0.1%、此后0.05%；买卖各滑点0.1%。",
      "- 资金：初始10万元，单笔目标1万元，单股仓位上限30%，单笔风险预算0.8%。",
      "- 同一日K同时触及止损和止盈时，按止损优先的保守假设；原版布林策略保留原始规则，不额外添加止损。","",
      "| 策略 | 期末权益 | 总收益 | 年化收益 | 最大回撤 | 买入次数 | 卖出次数 | 未平仓股数 |","|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in results:
        lines.append(f"| {labels[row['strategy']]} | {row['final_equity']:.2f} | {row['total_return']:.2%} | {row['cagr']:.2%} | {row['max_drawdown']:.2%} | {row['buy_count']} | {row['sell_count']} | {row['open_shares']} |")
    lines += ["","## 文件","- backtest_002092_comparison.csv：指标汇总。","- backtest_*_trades.csv：逐笔成交。","- backtest_*_equity.csv：净值曲线。","- backtest_002092_metadata.json：数据和参数元信息。","",
      "> 单股票历史模拟，不是实盘结果。当前引擎未完整模拟涨跌停无法成交、停牌、退市、分红现金流及公司行为；原版布林策略无止损，风险可能显著高于改进策略。策略参数未经样本外验证，不构成投资建议。"]
    (OUT/"backtest_002092_comparison.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines))

if __name__=="__main__": main()
