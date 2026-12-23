#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股低位反转多因子策略 V3.0（研究/模拟信号，不连接券商）。"""
from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd
import numpy as np

REQUIRED = {"date", "open", "high", "low", "close", "volume"}
WEIGHTS = {"low": 30, "trend": 25, "momentum": 20, "liquidity": 15, "risk": 10}


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def _atr(frame: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = frame["close"].shift(1)
    tr = pd.concat([
        frame["high"] - frame["low"],
        (frame["high"] - prev).abs(),
        (frame["low"] - prev).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def calculate_signal(frame: pd.DataFrame, symbol: str = "", name: str = "") -> dict:
    """输入单只股票至少250个交易日OHLCV；返回最新一日评分与可执行条件。"""
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"缺少行情字段: {sorted(missing)}")
    df = frame.copy()
    df["date"] = pd.to_datetime(df["date"])
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["date", "open", "high", "low", "close", "volume"])
    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    if len(df) < 250:
        raise ValueError(f"至少需要250个交易日，当前只有{len(df)}")
    c = df.close
    ma5, ma10, ma20, ma60 = (c.rolling(n).mean() for n in (5, 10, 20, 60))
    e12, e26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    dif = e12 - e26
    dea = dif.ewm(span=9, adjust=False).mean()
    rsi = _rsi(c)
    atr = _atr(df)
    mid = c.rolling(20).mean()
    std = c.rolling(20).std(ddof=0)
    lower, upper = mid - 2 * std, mid + 2 * std
    pct_b = (c - lower) / (upper - lower).replace(0, np.nan)
    vol_ma20 = df.volume.rolling(20).mean()

    i = len(df) - 1
    close = float(c.iloc[i])
    high250 = float(df.high.iloc[-250:].max())
    low250 = float(df.low.iloc[-250:].min())
    price_rank = (close - low250) / (high250 - low250) if high250 > low250 else np.nan
    drawdown = close / high250 - 1 if high250 else np.nan
    ma20_slope = ma20.iloc[i] / ma20.iloc[i - 5] - 1 if pd.notna(ma20.iloc[i-5]) and ma20.iloc[i-5] else np.nan
    rsi_now = float(rsi.iloc[i]) if pd.notna(rsi.iloc[i]) else np.nan
    volume_ratio = float(df.volume.iloc[i] / vol_ma20.iloc[i]) if pd.notna(vol_ma20.iloc[i]) and vol_ma20.iloc[i] else np.nan
    dif_now, dea_now = float(dif.iloc[i]), float(dea.iloc[i])
    dif_prev, dea_prev = float(dif.iloc[i-1]), float(dea.iloc[i-1])
    atr_now = float(atr.iloc[i])
    bbp = float(pct_b.iloc[i]) if pd.notna(pct_b.iloc[i]) else np.nan

    low_score = 0
    if 0.20 <= price_rank <= 0.40: low_score += 15
    elif 0.15 <= price_rank <= 0.50: low_score += 10
    if -0.45 <= drawdown <= -0.15: low_score += 10
    if pd.notna(bbp) and -0.10 <= bbp <= 0.25: low_score += 5

    trend_score = 0
    if pd.notna(ma20_slope) and ma20_slope >= 0: trend_score += 10
    if close > float(ma20.iloc[i]): trend_score += 8
    if ma5.iloc[i] > ma10.iloc[i]: trend_score += 7

    momentum_score = 0
    macd_cross = dif_now > dea_now and dif_prev <= dea_prev
    dif_improving = dif.iloc[-3:].is_monotonic_increasing
    if macd_cross or dif_improving: momentum_score += 8
    if 35 <= rsi_now <= 60 and rsi_now > float(rsi.iloc[i-1]): momentum_score += 6
    ret20 = close / float(c.iloc[i-20]) - 1
    if ret20 > float(c.iloc[i-21]) / float(c.iloc[i-41]) - 1: momentum_score += 6

    liquidity_score = 0
    if pd.notna(volume_ratio) and volume_ratio >= 1.2: liquidity_score += 6
    if "turnover" in df and pd.notna(df.turnover.iloc[i]) and 0.5 <= float(df.turnover.iloc[i]) <= 15: liquidity_score += 4
    if "amount" in df and pd.notna(df.amount.iloc[i]) and float(df.amount.iloc[i]) >= 2e7: liquidity_score += 5

    risk_score = 0
    stop = close - 2 * atr_now
    risk_per_share = close - stop
    target = close + 2 * risk_per_share
    if atr_now > 0 and stop > 0: risk_score += 4
    # 风险收益比以至少2R作为最低门槛；目标价按2R构造，仅表示空间约束，不是预测。
    risk_score += 4
    if close > 0 and volume_ratio > 0.3: risk_score += 2

    score = low_score + trend_score + momentum_score + liquidity_score + risk_score
    hard_checks = {
        "low_zone": bool(0.20 <= price_rank <= 0.50),
        "trend_stabilizing": bool(pd.notna(ma20_slope) and ma20_slope >= -0.005),
        "above_ma20": bool(close > float(ma20.iloc[i])),
        "momentum_confirmed": bool(macd_cross or dif_improving or (rsi_now >= 35 and rsi_now > float(rsi.iloc[i-1]))),
        "liquidity_ok": bool(pd.notna(volume_ratio) and volume_ratio >= 0.8),
        "valid_stop": bool(0 < stop < close),
    }
    eligible = score >= 75 and all(hard_checks.values())
    return {
        "symbol": symbol, "name": name, "date": df.date.iloc[i].strftime("%Y-%m-%d"),
        "close": round(close, 3), "score": int(score), "eligible": eligible,
        "price_rank": round(float(price_rank), 4), "drawdown_from_250d_high": round(float(drawdown), 4),
        "ma20": round(float(ma20.iloc[i]), 3), "ma20_slope_5d": round(float(ma20_slope), 5),
        "rsi14": round(rsi_now, 2), "volume_ratio20": round(float(volume_ratio), 3),
        "macd_dif": round(dif_now, 4), "macd_dea": round(dea_now, 4),
        "atr14": round(atr_now, 3), "initial_stop": round(stop, 3),
        "two_r_reference": round(target, 3), "scores": {
            "low": low_score, "trend": trend_score, "momentum": momentum_score,
            "liquidity": liquidity_score, "risk": risk_score,
        }, "checks": hard_checks,
        "status": "模拟买入候选" if eligible else "观察/不买入",
    }


def scan_csv(path: Path) -> pd.DataFrame:
    """CSV格式：symbol,name,date,open,high,low,close,volume；可选amount、turnover。"""
    raw = pd.read_csv(path)
    if "symbol" not in raw:
        raw["symbol"] = path.stem
    if "name" not in raw:
        raw["name"] = ""
    rows = []
    for (symbol, name), group in raw.groupby(["symbol", "name"], dropna=False):
        try:
            rows.append(calculate_signal(group, str(symbol), str(name)))
        except (ValueError, TypeError) as exc:
            rows.append({"symbol": str(symbol), "name": str(name), "eligible": False, "status": f"数据不足/错误: {exc}"})
    return pd.DataFrame(rows).sort_values(["eligible", "score"], ascending=[False, False], na_position="last")


def main() -> None:
    parser = argparse.ArgumentParser(description="A股低位反转多因子策略V3.0")
    parser.add_argument("--csv", required=True, help="含一只或多只股票OHLCV历史数据的CSV")
    parser.add_argument("--out", default="reports/strategy_v3_scan.csv")
    args = parser.parse_args()
    result = scan_csv(Path(args.csv))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False, encoding="utf-8-sig")
    print(result[["symbol", "name", "date", "close", "score", "eligible", "status"]].to_string(index=False))
    print(f"结果已写入: {out}")


if __name__ == "__main__":
    main()
