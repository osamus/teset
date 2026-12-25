# 中泰化学 A 股量化研究系统

系统只保留V3.0低位反转多因子策略；每个工作日北京时间18:15自动运行全市场行情扫描和V3.0评分，并生成中泰化学研究报告。

## 研究重点
- 中泰化学（002092）及A股市场日线/周线相似性观察。
- 使用AKShare公开行情，优先腾讯/新浪历史日线，前复权(qfq)。
- 输出V3.0全市场评分与候选观察表：`reports/strategy_v3_scan.csv`、`reports/strategy_v3_candidates.csv`。
- 策略不连接券商，不自动买卖真实证券。

## V3.0策略
- 代码：`quant/strategy_v3.py`
- 规则：`quant/STRATEGY_V3.md`
- 测试：`quant/test_strategy_v3.py`
- 评分至少75分，且所有硬条件通过才标记为模拟候选。
- 历史校准重点：取消风险收益机械送分；以2ATR止损幅度和250日高点空间验证至少2R目标；统一换手率单位。
- 历史回测只保留V3.0和买入持有基准，不再运行V3.1或独立布林策略。

## 自动运行
工作流：`.github/workflows/quant-report.yml`
- 每个工作日10:15 UTC（北京时间18:15）。
- 先运行V3.0测试，再执行002092五年单策略回测和全市场评分。
- 自动提交报告到`reports/`。

## V3.0-RSI实验分支\n- 代码：`quant/strategy_v3_rsi.py`；规则：`quant/STRATEGY_V3_RSI.md`。\n- 该分支仅用于与V3.0做历史对照，不替代V3.0，也不进入每日全市场生产扫描。\n- 历史回测工作流同时比较V3.0、V3.0-RSI和买入持有基准。\n\n## 本地运行
```bash
pip install -r quant/requirements.txt
cd quant
python -m unittest -v test_strategy_v3.py
python strategy_v3.py --csv data/ohlcv.csv
```

## 注意
公开行情接口可能限流；扫描报告必须披露实际成功覆盖数量。历史回测不是未来收益承诺，当前模拟仍未完整处理涨跌停排队、停牌、退市和分红现金流。
