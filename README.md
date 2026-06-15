# CryptoArbitrage

加密货币跨平台永续合约套利系统。

## 功能

- **三种策略**：资金费率套利 / 跨所价差套利 / 期现套利
- **10+ 交易所**：Binance、OKX、Bybit 默认启用，其余可控制台开关
- **自动扫描**：扫描所有启用交易所的公共永续合约
- **自适应下单**：价差小用 Maker，价差大用 Taker
- **风控**：单笔最大亏损 10%，账户资金失衡告警
- **通知**：Telegram Bot + Bark 实时推送
- **Web 控制台**：React + Ant Design 暗色主题，WebSocket 实时更新
- **回测**：使用交易所免费历史 K 线，输出夏普比率、最大回撤等指标

## 快速启动

```bash
# 1. 配置 API Key
cp .env.example .env
# 编辑 .env，填写各交易所 API Key

# 2. 一键启动
./start.sh
```

启动后访问：
- **控制台**：http://局域网IP:5173
- **API 文档**：http://局域网IP:8000/docs

## 项目结构

```
CryptoArbitrage/
├── backend/
│   ├── config/          # settings.py + exchanges.yaml（交易所开关）
│   ├── core/            # 交易所管理、行情、扫描、下单、风控
│   ├── strategies/      # 三种套利策略 + 运行器
│   ├── notifications/   # Telegram + Bark
│   ├── backtesting/     # 回测引擎
│   ├── api/             # FastAPI 路由 + WebSocket
│   └── main.py
├── frontend/            # React + Ant Design 控制台
├── data/historical/     # 回测历史数据缓存
├── logs/                # 运行日志
├── .env.example         # API Key 模板
└── start.sh             # 一键启动脚本
```

## 策略说明

| 策略 | 开仓条件 | 平仓条件 |
|------|---------|---------|
| 资金费率 | 两所费率差 > 0.01%，且在结算 1 小时内 | 资金费结算后 |
| 价差套利 | 跨所价差 > 0.3% | 价差收敛至 0.1% 以下 |
| 期现套利 | 合约与现货基差 > 0.3% | 基差收敛至 0.1% 以下 |

所有策略两腿等量开仓，任一腿失败自动撤销另一腿。

## 风控参数（可在 .env 调整）

| 参数 | 默认值 | 说明 |
|------|-------|------|
| `MAX_LOSS_PCT` | 10% | 单笔最大亏损触发止损 |
| `FUND_IMBALANCE_THRESHOLD` | 20% | 账户资金偏差触发告警 |
| `MIN_SPREAD_PCT` | 0.3% | 最小价差开仓阈值 |
| `MIN_VOLUME_USD` | 1,000,000 | 合约最小 24h 交易量过滤 |
