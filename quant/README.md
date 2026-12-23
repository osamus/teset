# 中泰化学 A 股量化研究系统

每个工作日北京时间 18:15 自动运行全市场行情扫描及V3.0低位反转评分；同时生成中泰化学研究报告并归档到 `reports/`。

## 研究内容
- 重点标的：中泰化学（002092）
- 通过 AKShare 获取 A 股日线行情，前复权（qfq）
- 计算 MA20/MA60、RSI14、MACD、短中期涨跌幅
- 对比日收益率序列及复合周收益率，分别筛选相似股票
- 披露行情截止日期、数据源、复权口径、成功覆盖数量及方法局限

## V3.0低位反转策略
- 策略代码：`quant/strategy_v3.py`
- 规则说明：`quant/STRATEGY_V3.md`
- 单元测试：`quant/test_strategy_v3.py`
- 评分维度：相对低位30分、趋势改善25分、动能反转20分、成交/流动性15分、风险条件10分。
- 评分至少75分且全部硬性条件通过，才标记为模拟买入候选。
- 输入需为带 `date,open,high,low,close,volume` 的OHLCV CSV；可选 `symbol,name,amount,turnover`。
- 运行：`python quant/strategy_v3.py --csv data/ohlcv.csv --out reports/strategy_v3_scan.csv`
- `quant/quant_report.py` 已接入完整OHLCV字段，并在行情获取后调用V3.0评分引擎；输出 `reports/strategy_v3_scan.csv` 与 `reports/strategy_v3_candidates.csv`。

## 自动运行
工作流：`.github/workflows/quant-report.yml`
- 定时：每个工作日 10:15 UTC（北京时间 18:15）
- 支持 GitHub Actions 页面手动触发
- 自动将报告提交到 `reports/` 并保留 Actions 日志
- 每次工作流先运行 V3.0策略单元测试，再抓取完整OHLCV并生成全市场评分、候选CSV及研究报告

## 首次运行
进入仓库 Actions，启用工作流后可手动运行一次。无需配置行情 API 密钥。GitHub Actions 使用仓库内置的 `GITHUB_TOKEN` 提交报告。

## 可调参数
在工作流环境变量中：
- `MAX_SYMBOLS=0`：尽可能扫描全部 A 股代码；设置正整数则限制扫描数量（用于调试，报告会注明非全市场）
- `FETCH_WORKERS=3`：并发请求数，避免对公开行情接口施加过大压力
- `LOOKBACK_DAYS=420`：历史行情回看天数

## 注意
AKShare/东方财富公开接口可能限流、变更或暂时不可用；全市场逐股历史数据下载耗时较长，失败的股票不会进入相似度排名。系统当前为研究与观察工具，不自动下单、不提供个性化买卖信号，也不构成投资建议。
