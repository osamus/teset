#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V3.0-RSI实验策略：保留V3.0框架，强化RSI入场与退出确认。"""
from __future__ import annotations
import pandas as pd
from strategy_v3 import _clean, _rsi, signal_at as v30_signal_at, run_backtest as _run_backtest

def signal_at_rsi(frame:pd.DataFrame,i:int)->tuple[bool,bool,str]:
    """历史时点只使用第i根及之前的数据；不读取未来K线。"""
    if i<249: return False,False,""
    d=_clean(frame.iloc[:i+1])
    base_buy,base_exit,base_reason=v30_signal_at(d,i)
    r14=_rsi(d.close,14); r7=_rsi(d.close,7)
    if len(d)<3: return False,False,""
    ma10=d.close.rolling(10).mean()
    r14_now,r14_prev,r14_prev2=map(float,(r14.iloc[-1],r14.iloc[-2],r14.iloc[-3]))
    r7_now,r7_prev=map(float,(r7.iloc[-1],r7.iloc[-2]))
    rsi_entry=(40<=r14_now<=62 and r14_now>r14_prev>r14_prev2 and r7_now>r14_now)
    rsi_weak=(r14_now<45 and r14_now<r14_prev<r14_prev2)
    rsi_cross_down=(r7_prev>=float(r14.iloc[-2]) and r7_now<r14_now)
    rsi_exit=(rsi_weak or rsi_cross_down) and float(d.close.iloc[-1])<float(ma10.iloc[-1])
    return bool(base_buy and rsi_entry),bool(base_exit or rsi_exit),(
      "V3.0条件通过 + RSI14连续两日上行且RSI7>RSI14" if base_buy and rsi_entry else
      "RSI动能转弱退出" if rsi_exit else base_reason)

def run_backtest_rsi(frame:pd.DataFrame,**kwargs)->dict:
    result=_run_backtest(frame,signal_function=signal_at_rsi,**kwargs)
    result["strategy"]="v30_rsi"
    return result
