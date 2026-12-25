#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中泰化学 A 股量化研究报告生成器。数据来自 AKShare 东方财富公开行情接口。"""
from __future__ import annotations
import os, time, warnings
from threading import Lock
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import akshare as ak

warnings.filterwarnings("ignore")
TARGET = os.getenv("TARGET_SYMBOL", "002092")
LOOKBACK_DAYS = int(os.getenv("LOOKBACK_DAYS", "420"))
MAX_SYMBOLS = int(os.getenv("MAX_SYMBOLS", "0"))  # 0=尽可能覆盖全部 A 股
WORKERS = int(os.getenv("FETCH_WORKERS", "1"))
MIN_REQUEST_INTERVAL = float(os.getenv("MIN_REQUEST_INTERVAL", "0.5"))
_REQUEST_LOCK = Lock()
_LAST_REQUEST = 0.0
OUT = Path(os.getenv("REPORT_DIR", "reports"))
OUT.mkdir(parents=True, exist_ok=True)

def clean_code(x):
    s = str(x).strip()
    return s.zfill(6) if s.isdigit() else s

UNIVERSE_FALLBACK = False

def get_universe():
    global UNIVERSE_FALLBACK
    last_error = None
    for attempt in range(3):
        try:
            df = ak.stock_info_a_code_name()
            code_col = next((c for c in df.columns if "代码" in str(c)), df.columns[0])
            name_col = next((c for c in df.columns if "名称" in str(c)), df.columns[1])
            rows = df[[code_col, name_col]].copy()
            rows.columns = ["code", "name"]
            rows["code"] = rows["code"].map(clean_code)
            rows = rows[rows["code"].str.match(r"^(000|001|002|003|300|301|600|601|603|605|688|689)")]
            rows = rows.drop_duplicates("code")
            break
        except Exception as exc:
            last_error = exc
            print(f"股票代码列表接口第 {attempt+1}/3 次失败：{exc}")
            time.sleep(4 * (attempt + 1))
    else:
        # 备用观察池：接口不可用时只扫描一组流动性较高的代表性股票，并在报告中明确披露
        UNIVERSE_FALLBACK = True
        fallback = {
          "000001":"平安银行","000333":"美的集团","000651":"格力电器","000858":"五粮液",
          "002415":"海康威视","002594":"比亚迪","002714":"牧原股份","002920":"德赛西威",
          "300059":"东方财富","300124":"汇川技术","300750":"宁德时代","300760":"迈瑞医疗",
          "600000":"浦发银行","600036":"招商银行","600030":"中信证券","600031":"三一重工",
          "600276":"恒瑞医药","600309":"万华化学","600519":"贵州茅台","600887":"伊利股份",
          "601012":"隆基绿能","601088":"中国神华","601318":"中国平安","601398":"工商银行",
          "601899":"紫金矿业","603259":"药明康德","603288":"海天味业","688981":"中芯国际",
          "002092":"中泰化学"
        }
        rows = pd.DataFrame([{"code":k,"name":v} for k,v in fallback.items()])
        print(f"警告：使用备用观察池（{len(rows)}只），全市场代码列表接口不可用：{last_error}")
    if MAX_SYMBOLS > 0:
        rows = rows.head(MAX_SYMBOLS)
        if TARGET not in set(rows.code):
            rows = pd.concat([rows, pd.DataFrame([{"code": TARGET, "name": "中泰化学"}])], ignore_index=True)
    return rows

def get_hist(code, start, end):
    global _LAST_REQUEST
    for attempt in range(3):
        try:
            # 对东方财富接口做全局串行节流，避免并发请求触发IP限流。
            with _REQUEST_LOCK:
                wait = MIN_REQUEST_INTERVAL - (time.monotonic() - _LAST_REQUEST)
                if wait > 0: time.sleep(wait)
                _LAST_REQUEST = time.monotonic()
                df = ak.stock_zh_a_hist_em(symbol=code, period="daily", start_date=start, end_date=end, adjust="qfq")
            if df is None or df.empty: return None
            colmap = {"日期":"date", "开盘":"open", "最高":"high", "最低":"low",
                      "收盘":"close", "成交量":"volume", "成交额":"amount", "换手率":"turnover"}
            keep = [c for c in colmap if c in df.columns]
            df = df[keep].rename(columns=colmap)
            required = {"date", "open", "high", "low", "close", "volume"}
            if not required.issubset(df.columns):
                raise ValueError(f"OHLCV字段不完整，实际字段：{list(df.columns)}")
            df["date"] = pd.to_datetime(df["date"])
            for col in required - {"date"}:
                df[col] = pd.to_numeric(df[col], errors="coerce")
            for col in ("amount", "turnover"):
                if col in df.columns: df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=list(required)).drop_duplicates("date").sort_values("date").set_index("date")
            return df if len(df) >= 80 else None
        except Exception as exc:
            message = str(exc)
            if any(token in message for token in ("限流", "断开了连接", "访问频率")):
                print(f"{code} 行情接口疑似限流，停止对该股票重试：{message}")
                return None
            if attempt == 2:
                print(f"{code} 行情获取失败：{exc}")
            else:
                time.sleep(5 * (attempt + 1))
    return None

def rsi(s, n=14):
    d=s.diff(); up=d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn=(-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    rs=up/dn.replace(0,np.nan)
    return 100-100/(1+rs)

def indicators(df):
    c=df.close
    ma20=c.rolling(20).mean().iloc[-1]; ma60=c.rolling(60).mean().iloc[-1]
    e12=c.ewm(span=12,adjust=False).mean(); e26=c.ewm(span=26,adjust=False).mean()
    dif=e12-e26; dea=dif.ewm(span=9,adjust=False).mean()
    ret5=(c.iloc[-1]/c.iloc[-6]-1)*100
    ret20=(c.iloc[-1]/c.iloc[-21]-1)*100
    return {"收盘价":c.iloc[-1],"MA20":ma20,"MA60":ma60,"RSI14":rsi(c).iloc[-1],
            "MACD_DIF":dif.iloc[-1],"MACD_DEA":dea.iloc[-1],"近5日涨跌幅%":ret5,"近20日涨跌幅%":ret20}

def similarity(target_df, other_df, periods=120, weekly=False):
    a=target_df.close.pct_change().dropna()
    b=other_df.close.pct_change().dropna()
    if weekly:
        a=a.resample("W-FRI").apply(lambda x: (1+x).prod()-1).dropna()
        b=b.resample("W-FRI").apply(lambda x: (1+x).prod()-1).dropna()
        periods=min(26, len(a), len(b))
    joined=pd.concat([a.rename("a"),b.rename("b")],axis=1).dropna().tail(periods)
    if len(joined)<max(12, periods//2): return np.nan
    corr=joined.a.corr(joined.b)
    vol_a=joined.a.std(); vol_b=joined.b.std()
    vol_penalty=abs(np.log((vol_b+1e-8)/(vol_a+1e-8)))
    return float(corr - 0.08*vol_penalty) if pd.notna(corr) else np.nan

def fmt(v, digits=2):
    return "—" if pd.isna(v) else f"{v:.{digits}f}"

def main():
    now=datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8)))
    end=now.strftime("%Y%m%d"); start=(now-timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")
    universe=get_universe()
    names=dict(zip(universe.code, universe.name))
    if TARGET not in names: names[TARGET]="中泰化学"
    print(f"获取行情：{len(names)} 只股票，{start} 至 {end}")
    data={}
    # 先单独取得核心标的，避免全市场扫描触发数据源限流后连002092都没有。
    print(f"优先获取核心标的 {TARGET}")
    target_cache = OUT/"002092_history_qfq.csv"
    if TARGET == "002092" and target_cache.exists():
        cached = pd.read_csv(target_cache)
        cached["date"] = pd.to_datetime(cached["date"])
        cached = cached.set_index("date").sort_index()
        target_cols = ["open","high","low","close","volume"] + [col for col in ("amount","turnover") if col in cached.columns]
        target_hist = cached[target_cols].copy()
        print(f"核心标的使用本次回测已下载缓存：{len(target_hist)} 根日K")
    else:
        target_hist = get_hist(TARGET, start, end)
    if target_hist is None or target_hist.empty:
        raise RuntimeError(f"未能取得目标股票 {TARGET} 行情；已停止扫描，避免输出无效报告。")
    data[TARGET] = target_hist
    scan_names = {code:name for code,name in names.items() if code != TARGET}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs={pool.submit(get_hist, code, start, end):code for code in scan_names}
        for i,f in enumerate(as_completed(futs),1):
            code=futs[f]
            try:
                d=f.result()
                if d is not None: data[code]=d
            except Exception: pass
            if i%200==0: print(f"进度 {i}/{len(futs)}，有效数据 {len(data)}")
            time.sleep(0.005)
    if TARGET not in data:
        raise RuntimeError(f"未能取得目标股票 {TARGET} 行情；请检查 AKShare 数据源或稍后重试。")
    t=data[TARGET]; ind=indicators(t)

    # V3.0全市场低位反转评分（要求至少250个交易日）
    from strategy_v3 import calculate_signal
    v3_rows=[]
    for code, hist in data.items():
        try:
            frame=hist.reset_index().rename(columns={"index":"date"})
            v3_rows.append(calculate_signal(frame, code, names.get(code, "")))
        except Exception as exc:
            print(f"{code} V3.0评分跳过：{exc}")
    v3=pd.DataFrame(v3_rows)
    if not v3.empty:
        v3=v3.sort_values(["eligible","score"], ascending=[False,False], na_position="last")
        v3.to_csv(OUT/"strategy_v3_scan.csv", index=False, encoding="utf-8-sig")
        v3[v3["eligible"]==True].to_csv(OUT/"strategy_v3_candidates.csv", index=False, encoding="utf-8-sig")
        print(f"V3.0评分完成：有效评分 {len(v3)} 只，模拟候选 {int(v3['eligible'].sum())} 只")
    else:
        print("V3.0评分无有效结果")

    rows=[]
    for code,df in data.items():
        if code==TARGET: continue
        rows.append({"代码":code,"名称":names.get(code,""),"日线相似度":similarity(t,df,120,False),
                     "周线相似度":similarity(t,df,120,True),"最新收盘":df.close.iloc[-1]})
    sim=pd.DataFrame(rows)
    daily=sim.sort_values("日线相似度",ascending=False).head(15) if not sim.empty else sim
    weekly=sim.sort_values("周线相似度",ascending=False).head(15) if not sim.empty else sim
    full=(MAX_SYMBOLS==0)
    scope=f"股票代码池 {len(universe)} 只；成功取得日线数据 {len(data)} 只"
    if UNIVERSE_FALLBACK: scope += "；全市场列表接口失败，已切换备用观察池（非全市场扫描）"
    if not full: scope+=f"；受 MAX_SYMBOLS={MAX_SYMBOLS} 限制，非全市场扫描"
    lines=[
      "# A股量化研究报告",
      f"\n- 生成时间：{now.strftime('%Y-%m-%d %H:%M')}（北京时间）",
      f"- 行情数据截止：{t.index.max().strftime('%Y-%m-%d')}",
      "- 数据来源：AKShare（东方财富公开行情接口）",
      "- 复权口径：前复权（qfq）；日线数据按交易日对齐",
      f"- 扫描范围：{scope}",
      f"- 研究标的：{TARGET}（中泰化学）",
      "\n> 本报告用于量化研究与风险观察。走势相似仅表示历史收益序列的统计相似，不代表基本面相同，也不构成买卖建议。行情接口可能延迟、缺失或调整；结果需结合公告、财报及其他数据源复核。",
      "\n## 一、目标股票技术概览",
      "| 指标 | 数值 |","|---|---:|"
    ]
    for k,v in ind.items(): lines.append(f"| {k} | {fmt(v)} |")
    lines += ["\n## 二、日线走势相似股票（收益率相关性评分）",
              "| 排名 | 代码 | 名称 | 相似度 | 最新收盘 |","|---:|---|---|---:|---:|"]
    for i,r in enumerate(daily.itertuples(index=False),1):
        lines.append(f"| {i} | {r[0]} | {r[1]} | {fmt(r[2],4)} | {fmt(r[4])} |")
    lines += ["\n## 三、周线走势相似股票（近似26周）",
              "| 排名 | 代码 | 名称 | 相似度 | 最新收盘 |","|---:|---|---|---:|---:|"]
    for i,r in enumerate(weekly.itertuples(index=False),1):
        lines.append(f"| {i} | {r[0]} | {r[1]} | {fmt(r[3],4)} | {fmt(r[4])} |")
    lines += ["\n## 四、V3.0低位反转多因子扫描",
      f"- 完成评分股票：{len(v3) if not v3.empty else 0} 只；满足75分及硬条件候选：{int(v3['eligible'].sum()) if not v3.empty else 0} 只。",
      "- 完整评分见 reports/strategy_v3_scan.csv；候选明细见 reports/strategy_v3_candidates.csv。",
      "- 本扫描为研究观察，不代表已成交或已验证盈利；组合级历史回测尚未完成。"]
    if not v3.empty:
        lines += ["| 代码 | 名称 | 日期 | 收盘价 | 评分 | 状态 |","|---|---|---|---:|---:|---|"]
        for _,r in v3.head(20).iterrows():
            lines.append(f"| {r.get('symbol','')} | {r.get('name','')} | {r.get('date','')} | {fmt(r.get('close',np.nan))} | {r.get('score','—')} | {r.get('status','')} |")
    # 若单股对照回测已完成，将其真实输出写入研究报告。
    backtest_file = OUT/"backtest_002092_comparison.csv"
    if backtest_file.exists():
        bt = pd.read_csv(backtest_file)
        labels = {"bollinger_original":"DeepSeek量化3原版布林","v30":"V3.0低位反转多因子","v31":"V3.1低位+布林融合"}
        lines += ["\n## 五、002092三策略单股回测对照",
                  "- 详细参数、数据截止日、逐笔成交和净值曲线见 reports/backtest_002092_* 文件。",
                  "| 策略 | 期末权益 | 总收益 | 年化收益 | 最大回撤 | 买入次数 | 卖出次数 |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for _, row in bt.iterrows():
            lines.append(f"| {labels.get(row.get('strategy'), row.get('strategy'))} | {fmt(row.get('final_equity'))} | {fmt(row.get('total_return')*100)}% | {fmt(row.get('cagr')*100)}% | {fmt(row.get('max_drawdown')*100)}% | {int(row.get('buy_count',0))} | {int(row.get('sell_count',0))} |")
    lines += ["\n## 五、方法与局限",
      "- 日线相似度：最近最多120个交易日的日收益率 Pearson 相关系数，并对波动率差异作轻微惩罚。",
      "- 周线相似度：将日收益率复合为周收益率，比较最近最多26周。",
      "- 指标包含 MA20、MA60、RSI14、MACD（DIF/DEA）及近5/20日涨跌幅。",
      "- 当前版本不包含财务质量、行业周期、估值、停复牌及风险警示股专项过滤；相似度不应用于直接选股。",
      "- 若部分股票行情获取失败，会从本次相似度排名中缺失；成功覆盖数量已在报告头部披露。股票列表接口异常时使用备用观察池，报告会明确标注，不能视为全市场扫描。",
      "\n## 七、风险提示",
      "历史表现不预示未来。前复权价格会随分红送转等公司行为变化；跨股票行业、流动性、股本结构和重大事件差异可能使统计相似失效。请勿仅凭相似度进行交易。"
    ]
    report="\n".join(lines)+"\n"
    path=OUT/"A股量化研究报告_"+now.strftime("%Y%m%d")+".md"
    path.write_text(report,encoding="utf-8")
    (OUT/"latest.md").write_text(report,encoding="utf-8")
    print(f"报告已生成：{path}")

if __name__=="__main__":
    main()
