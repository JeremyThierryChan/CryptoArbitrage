import React from 'react'
import {
  Typography, Tag, Table, Card, Divider, Alert,
  Timeline, Badge, Row, Col, Anchor
} from 'antd'
import {
  CheckCircleOutlined, ApiOutlined, ExperimentOutlined,
  SwapOutlined, FundOutlined, BellOutlined, DatabaseOutlined,
  RocketOutlined, SafetyOutlined, CodeOutlined, WarningOutlined,
  ThunderboltOutlined, GlobalOutlined, SearchOutlined,
  CloudServerOutlined, LineChartOutlined,
} from '@ant-design/icons'

const { Title, Paragraph, Text, Link } = Typography

const S = {
  section: { marginBottom: 40 },
  card: { marginBottom: 16, background: '#141414', border: '1px solid #303030' },
  code: {
    background: '#1a1a1a', border: '1px solid #303030', borderRadius: 6,
    padding: '12px 16px', fontFamily: 'monospace', fontSize: 13,
    display: 'block', whiteSpace: 'pre', overflowX: 'auto', color: '#d4d4d4',
    margin: '8px 0',
  },
}

const Section = ({ id, icon, title, children }) => (
  <div id={id} style={S.section}>
    <Title level={3} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>{icon} {title}</Title>
    <Divider style={{ marginTop: 8, borderColor: '#303030' }} />
    {children}
  </div>
)

const Code = ({ children }) => <code style={S.code}>{children}</code>

export default function Docs() {
  return (
    <Row gutter={[24, 0]}>
      {/* 右侧锚点导航 */}
      <Col xs={0} lg={4}>
        <div style={{ position: 'sticky', top: 24 }}>
          <Anchor
            items={[
              { key: 'overview',   href: '#overview',   title: '项目概览' },
              { key: 'arch',       href: '#arch',       title: '系统架构' },
              { key: 'exchanges',  href: '#exchanges',  title: '交易所支持' },
              { key: 'marketdata', href: '#marketdata', title: '行情数据模式' },
              { key: 'strategies', href: '#strategies', title: '套利策略' },
              { key: 'risk',       href: '#risk',       title: '风险控制' },
              { key: 'testnet',    href: '#testnet',    title: '测试网配置' },
              { key: 'docker',     href: '#docker',     title: 'Docker 部署' },
              { key: 'nas',        href: '#nas',        title: 'NAS 历史数据' },
              { key: 'pages',      href: '#pages',      title: '控制台页面' },
              { key: 'api',        href: '#api',        title: 'API 接口' },
              { key: 'notify',     href: '#notify',     title: '通知配置' },
              { key: 'backtest',   href: '#backtest',   title: '回测使用' },
              { key: 'changelog',  href: '#changelog',  title: '开发记录' },
            ]}
            style={{ background: 'transparent' }}
          />
        </div>
      </Col>

      <Col xs={24} lg={20}>
        <Typography>

          {/* ── 项目概览 ── */}
          <Section id="overview" icon={<RocketOutlined style={{ color: '#1677ff' }} />} title="项目概览">
            <Alert
              type="info" showIcon
              message="CryptoArbitrage — 加密货币跨平台永续合约套利系统"
              description="自动在多个交易所之间发现并执行套利机会，无方向性市场风险，通过价差/资金费/期现基差获利。支持真实行情展示（无需下单）与测试网安全测试。"
              style={{ marginBottom: 16 }}
            />
            <Row gutter={[12, 12]}>
              {[
                ['项目路径', '~/Library/Mobile Documents/…/Projects/CryptoArbitrage'],
                ['后端框架', 'Python 3.12 + FastAPI + SQLite（aiosqlite）'],
                ['前端框架', 'React 18 + Ant Design 5'],
                ['部署方式', 'Docker Compose（2 个容器）'],
                ['已连接交易所', 'Binance Testnet · Bybit Testnet · OKX Demo'],
                ['公共监控合约', '226 个（三所永续合约交集，不限数量）'],
              ].map(([k, v]) => (
                <Col xs={24} sm={12} key={k}>
                  <Card size="small" style={S.card}>
                    <Text type="secondary">{k}</Text><br />
                    <Text>{v}</Text>
                  </Card>
                </Col>
              ))}
            </Row>
          </Section>

          {/* ── 系统架构 ── */}
          <Section id="arch" icon={<CodeOutlined style={{ color: '#52c41a' }} />} title="系统架构">
            <Code>{`CryptoArbitrage/
├── backend/
│   ├── config/          # settings.py · exchanges.yaml
│   ├── core/
│   │   ├── exchange_manager.py   # 连接管理 + 真实行情实例 + 测试网切换
│   │   ├── market_data.py        # REST 轮询（0.5s） · 价差计算
│   │   ├── scanner.py            # 公共合约扫描 · 成交量过滤
│   │   ├── order_executor.py     # Maker/Taker 自适应下单
│   │   ├── risk_manager.py       # 止损 · 资金平衡监控
│   │   ├── spread_stats.py       # 动态阈值 · 实时/历史双数据源 · hist_cache
│   │   ├── nas_storage.py        # NAS CSV 读写辅助（增量 · 采样 · 可用性检测）
│   │   └── history_backfill.py   # 1m K 线下载（7 所 · 增量 · NAS CSV）
│   ├── strategies/      # spread · runner
│   ├── notifications/   # telegram_bot · bark · notifier
│   ├── backtesting/     # data_fetcher · engine · metrics
│   ├── api/
│   │   ├── routes/      # exchanges · strategies · positions · orders · backtest · settings · opportunities
│   │   └── websocket.py # 每秒广播 snapshot（机会 + 统计 + 仓位 + 交易所状态）
│   └── main.py          # FastAPI 入口 + lifespan
├── frontend/src/pages/
│   ├── Dashboard.jsx     # 总览
│   ├── Opportunities.jsx # 实时套利机会 + 合约核验
│   ├── SpreadAnalysis.jsx # 价差统计曲线 + 动态阈值 + NAS 回填控制
│   ├── Exchanges.jsx     # 交易所管理
│   ├── Strategies.jsx    # 策略控制
│   ├── Positions.jsx     # 仓位管理
│   ├── Orders.jsx        # 订单记录
│   ├── Backtest.jsx      # 回测
│   ├── Settings.jsx      # API Key 管理 + 行情模式切换
│   └── Docs.jsx          # 本文档
├── Dockerfile            # backend（python:3.12-slim）
├── Dockerfile.frontend   # frontend（node:20 → nginx:alpine）
├── docker-compose.yml    # 2 容器 + 本地卷挂载
├── docker-compose.nas.yml # NAS 卷挂载覆盖（与 docker-start.sh 配合使用）
├── docker-start.sh       # Docker 启动入口（自动检测 NAS）
├── start.sh              # 直接启动入口（Python + Node，无 Docker）
└── .env                  # API Key（不进 Git）`}</Code>
            <Paragraph style={{ marginTop: 12 }}>
              <Text type="secondary">数据流：</Text>
              行情通过 REST 轮询（0.5s / 全量 fetch_tickers 后本地过滤）拉入内存缓存 →
              策略运行器每 10s 扫描最优机会 →
              下单引擎自适应 Maker/Taker 双腿同时开仓 →
              WebSocket 每秒将 snapshot 广播给前端。
            </Paragraph>
          </Section>

          {/* ── 交易所支持 ── */}
          <Section id="exchanges" icon={<ApiOutlined style={{ color: '#faad14' }} />} title="交易所支持">
            <Table
              size="small" pagination={false} style={{ marginBottom: 12 }}
              dataSource={[
                { name: 'Binance', status: '已启用', testnet: '✅ ccxt sandbox_mode → testnet.binancefuture.com', note: '2127 市场；fetch_bids_asks() 获取真实 bid/ask' },
                { name: 'OKX',     status: '已启用', testnet: '✅ x-simulated-trading 请求头（Demo 模拟盘）',         note: '1627 市场；Demo 行情用独立主网公开实例' },
                { name: 'Bybit',   status: '已启用', testnet: '✅ ccxt sandbox_mode → api-testnet.bybit.com',       note: '2813 市场' },
                { name: 'Gate.io', status: '关闭',   testnet: '—', note: '' },
                { name: 'Bitget',  status: '关闭',   testnet: '—', note: '' },
                { name: 'MEXC',    status: '关闭',   testnet: '—', note: '' },
                { name: 'HTX',     status: '关闭',   testnet: '—', note: '' },
                { name: 'KuCoin',  status: '关闭',   testnet: '—', note: '' },
                { name: 'Kraken',  status: '关闭',   testnet: '—', note: '' },
                { name: 'dYdX',    status: '关闭',   testnet: '—', note: '' },
              ]}
              columns={[
                { title: '交易所', dataIndex: 'name', width: 90 },
                { title: '状态',   dataIndex: 'status', width: 80,
                  render: v => <Tag color={v === '已启用' ? 'green' : 'default'}>{v}</Tag> },
                { title: '测试网支持', dataIndex: 'testnet', width: 280 },
                { title: '备注',   dataIndex: 'note' },
              ]}
              rowKey="name"
            />
            <Paragraph>
              合约类型：统一使用<Text strong>永续合约（swap）</Text>。
              扫描器取所有启用交易所的<Text strong>公共合约交集</Text>，
              成交量 &gt; $100 万过滤（测试网无成交量则保留全部）。
              当前监控 <Text strong>226 个</Text>公共合约，不设数量上限。
            </Paragraph>
          </Section>

          {/* ── 行情数据模式 ── */}
          <Section id="marketdata" icon={<GlobalOutlined style={{ color: '#52c41a' }} />} title="行情数据模式">
            <Alert
              type="info" showIcon
              message="两种行情来源，可在「设置」页面随时切换，切换后下一轮轮询自动生效，无需重启"
              style={{ marginBottom: 16 }}
            />
            <Row gutter={[12, 12]}>
              <Col xs={24} sm={12}>
                <Card size="small" style={{ ...S.card, borderLeft: '3px solid #faad14' }}>
                  <Tag color="gold" icon={<ExperimentOutlined />}>测试行情模式（默认）</Tag>
                  <Paragraph style={{ marginTop: 8, color: '#aaa', marginBottom: 0 }}>
                    行情来自 Binance Testnet / Bybit Testnet / OKX Demo。
                    价格为模拟值，与真实市场无关。
                    Binance Testnet 的 bid/ask 始终为 null，有效报价仅 OKX + Bybit。
                  </Paragraph>
                </Card>
              </Col>
              <Col xs={24} sm={12}>
                <Card size="small" style={{ ...S.card, borderLeft: '3px solid #52c41a' }}>
                  <Tag color="success" icon={<GlobalOutlined />}>真实行情模式</Tag>
                  <Paragraph style={{ marginTop: 8, color: '#aaa', marginBottom: 0 }}>
                    为所有活跃交易所创建无 API Key 的主网公开实例，行情来自真实市场。
                    OKX Demo 已有主网公开实例，不重复创建。
                    Binance 期货 fetch_tickers() 无 bid/ask，自动切换为 fetch_bids_asks()。
                    <Text strong style={{ color: '#52c41a' }}>所有下单仍走测试网，完全安全。</Text>
                  </Paragraph>
                </Card>
              </Col>
            </Row>
            <Paragraph style={{ marginTop: 8 }}>
              <Text strong>Symbol 碰撞过滤：</Text>
              两所同名合约的价格比值 &gt; 5x 时自动跳过（不同资产恰好同名）。
              5% 以上的价差行旁显示 ⚠️ 图标，点击可调用<Text strong>合约身份核验工具</Text>
              查看各所内部合约 ID、底层标的、合约面值，一键判断是否为 symbol 碰撞。
            </Paragraph>
          </Section>

          {/* ── 套利策略 ── */}
          <Section id="strategies" icon={<SwapOutlined style={{ color: '#1677ff' }} />} title="套利策略">
            <Alert type="warning" showIcon message="每次只运行一个套利（非并行），两腿严格等量开仓" style={{ marginBottom: 16 }} />
            <Card size="small" style={{ ...S.card, marginBottom: 12, borderLeft: `3px solid #52c41a` }}>
              <Title level={5} style={{ color: '#52c41a', marginBottom: 8 }}>跨所价差套利</Title>
              <Row gutter={16}>
                <Col span={8}><Text type="secondary">开仓条件：</Text><br /><Text>同一合约两所价差 &gt; 0.3%</Text></Col>
                <Col span={8}><Text type="secondary">平仓条件：</Text><br /><Text>价差收窄至 0.1% 以下</Text></Col>
                <Col span={8}><Text type="secondary">评分公式：</Text><br /><Text code>价差 × 1000</Text></Col>
              </Row>
              <Paragraph style={{ marginTop: 8, marginBottom: 0, color: '#999' }}>
                在价格高的所做空，价格低的所做多，等价差回归均值后获利平仓。
              </Paragraph>
            </Card>
            <Paragraph>
              <Text strong>自适应下单：</Text>
              价差 &lt; 0.2% 挂 Maker 限价单；≥ 0.2% 直接 Taker 市价单。
              订单超时 30s 自动撤单。任一腿失败立刻紧急平仓另一腿。
            </Paragraph>
          </Section>

          {/* ── 风险控制 ── */}
          <Section id="risk" icon={<SafetyOutlined style={{ color: '#ff4d4f' }} />} title="风险控制">
            <Row gutter={[12, 12]}>
              {[
                { icon: '🛑', label: '单笔止损',    value: '亏损 > 10%',  desc: '触发时立即市价双腿平仓，写入 stop_reason' },
                { icon: '⚖️', label: '账户资金平衡', value: '偏差 > 20%',  desc: '推送告警通知，不自动转账（需人工操作）' },
                { icon: '📏', label: '两腿等量',    value: '严格 1:1',    desc: '开仓时按入场价和预算计算等值数量' },
                { icon: '💧', label: '流动性过滤',   value: '24h 量 > $100万', desc: '扫描器自动过滤；测试网无成交量时跳过' },
                { icon: '⏱️', label: '订单超时',    value: '30 秒',       desc: '超时自动撤单，防止单腿悬空' },
                { icon: '🔁', label: '紧急平仓',    value: '任一腿失败',   desc: '立即反向市价单平掉已成交的另一腿' },
                { icon: '🔍', label: 'Symbol 碰撞', value: '价格比值 > 5x', desc: '自动跳过同名不同资产的虚假套利机会' },
              ].map(r => (
                <Col xs={24} sm={12} md={8} key={r.label}>
                  <Card size="small" style={S.card}>
                    <div style={{ fontSize: 20 }}>{r.icon}</div>
                    <Text strong>{r.label}</Text>
                    <Tag color="red" style={{ marginLeft: 8 }}>{r.value}</Tag><br />
                    <Text type="secondary" style={{ fontSize: 12 }}>{r.desc}</Text>
                  </Card>
                </Col>
              ))}
            </Row>
          </Section>

          {/* ── 测试网配置 ── */}
          <Section id="testnet" icon={<ExperimentOutlined style={{ color: '#faad14' }} />} title="测试网 / Demo 配置">
            <Alert
              type="warning" showIcon icon={<ExperimentOutlined />}
              message="测试网模式下所有交易均不动用真实资金"
              style={{ marginBottom: 16 }}
            />
            <Table
              size="small" pagination={false}
              dataSource={[
                { ex: 'Binance', method: 'ccxt sandbox_mode → testnet.binancefuture.com',
                  step: '1. 访问 testnet.binancefuture.com\n2. GitHub 登录\n3. 顶部点 API Key 自动生成\n4. 在「设置」页录入', env: 'BINANCE_TESTNET_API_KEY\nBINANCE_TESTNET_API_SECRET' },
                { ex: 'Bybit',   method: 'ccxt sandbox_mode → api-testnet.bybit.com',
                  step: '1. 访问 testnet.bybit.com\n2. 注册测试网账号\n3. API 管理 → 创建 Key（勾选合约交易）\n4. 在「设置」页录入', env: 'BYBIT_TESTNET_API_KEY\nBYBIT_TESTNET_API_SECRET' },
                { ex: 'OKX',     method: 'HTTP Header: x-simulated-trading: 1',
                  step: '1. OKX App → 头像 → 模拟盘 → 开启\n2. API 管理 → 创建 Key（正式账号）\n3. 在「设置」页录入（需填 Passphrase）', env: 'OKX_API_KEY\nOKX_API_SECRET\nOKX_PASSPHRASE' },
              ]}
              columns={[
                { title: '交易所', dataIndex: 'ex', width: 80 },
                { title: '切换方式', dataIndex: 'method', width: 250 },
                { title: '.env 变量', dataIndex: 'env', render: v => <pre style={{ margin: 0, fontSize: 12 }}>{v}</pre> },
              ]}
              rowKey="ex"
              style={{ marginBottom: 12 }}
              expandable={{
                expandedRowRender: r => <pre style={{ margin: 0, color: '#aaa', fontSize: 12 }}>{r.step}</pre>,
                rowExpandable: () => true,
                columnTitle: '操作步骤',
              }}
            />
            <Paragraph>
              「设置」页面录入 API Key 后可对每个所单独切换测试网/正式盘，切换后自动重连，无需重启容器。
            </Paragraph>
          </Section>

          {/* ── Docker 部署 ── */}
          <Section id="docker" icon={<DatabaseOutlined style={{ color: '#1677ff' }} />} title="Docker 部署">
            <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
              {[
                { name: 'CryptoArbitrage',          image: 'cryptoarbitrage-backend\n(python:3.12-slim)',              port: '8000', desc: 'FastAPI 后端 + 策略引擎' },
                { name: 'CryptoArbitrage-frontend',  image: 'cryptoarbitrage-frontend\n(node:20 → nginx:alpine)',       port: '5173', desc: '多阶段构建，nginx 托管静态文件 + 反代' },
              ].map(c => (
                <Col xs={24} sm={12} key={c.name}>
                  <Card size="small" style={S.card}>
                    <Tag color="blue">{c.name}</Tag><br />
                    <Text type="secondary">镜像：</Text><pre style={{ margin: '4px 0', fontSize: 12 }}>{c.image}</pre>
                    <Text type="secondary">端口：</Text><Text> :{c.port}</Text><br />
                    <Text type="secondary">{c.desc}</Text>
                  </Card>
                </Col>
              ))}
            </Row>
            <Paragraph><Text strong>两个 Docker 命名卷：</Text></Paragraph>
            <Code>{`cryptoarbitrage-data    # SQLite 数据库（API Key + 仓位 + 订单 + 回测历史）
cryptoarbitrage-logs    # 运行日志`}</Code>
            <Alert
              type="info" showIcon
              message="推荐使用 ./docker-start.sh 替代 docker compose up -d"
              description="该脚本自动检测 NAS 是否挂载（/Volumes/Projects/行情历史数据），在线时追加 docker-compose.nas.yml 挂载覆盖，让容器内历史数据目录直接指向 NAS；离线时仅用基础配置启动，不影响实时功能。"
              style={{ marginBottom: 16 }}
            />
            <Paragraph style={{ marginTop: 8 }}><Text strong>常用命令：</Text></Paragraph>
            <Code>{`# 推荐启动方式（自动检测 NAS）
./docker-start.sh

# 代码更新后重建并启动（NAS 检测同样生效）
./docker-start.sh --build

# 查看运行状态
docker ps --filter "name=CryptoArbitrage"

# 实时查看后端日志
docker logs CryptoArbitrage -f

# 停止所有服务
docker compose down

# 直接启动（不检测 NAS，适合 NAS 未挂载时）
docker compose up -d`}</Code>
          </Section>

          {/* ── NAS 历史数据 ── */}
          <Section id="nas" icon={<CloudServerOutlined style={{ color: '#52c41a' }} />} title="NAS 历史数据">
            <Alert
              type="success" showIcon
              message="家庭 NAS（内网 IP：192.168.1.10）用于存储全量 1m OHLCV 历史 K 线"
              description="NAS 存在时提供高精度统计和图表数据；断连时系统自动降级，使用内存中最后一次缓存的阈值，不中断实时套利策略。"
              style={{ marginBottom: 16 }}
            />

            <Title level={5}>存储结构</Title>
            <Code>{`/Volumes/Projects/行情历史数据/   ← macOS 通过 SMB/NFS 挂载的 NAS 共享目录
├── binance/
│   ├── BTC_USDT_USDT_1m.csv
│   ├── ETH_USDT_USDT_1m.csv
│   └── ...（所有监控品种）
├── okx/
│   └── ...
├── bybit/
│   └── ...
├── gateio/
│   └── ...
├── bitget/
│   └── ...
├── mexc/
│   └── ...
└── htx/
    └── ...

CSV 格式（每文件一行 header）：
ts,open,high,low,close,volume
1704067200000,42000.5,42100.0,41900.0,42050.0,125.5
...`}</Code>

            <Title level={5} style={{ marginTop: 16 }}>Docker 挂载方式</Title>
            <Paragraph>
              <Text code>docker-start.sh</Text> 检测到 NAS 挂载后，追加 <Text code>docker-compose.nas.yml</Text>：
            </Paragraph>
            <Code>{`# docker-compose.nas.yml 内容
services:
  backend:
    volumes:
      - /Volumes/Projects/行情历史数据:/app/data/historical`}</Code>
            <Paragraph style={{ marginTop: 8 }}>
              容器内所有历史数据操作统一通过 <Text code>/app/data/historical</Text>（对应 <Text code>settings.historical_data_dir</Text>）。
              Docker 不能检测 NAS 的中途断连，但代码层的 I/O 异常会被捕获，不影响实时功能。
            </Paragraph>

            <Title level={5} style={{ marginTop: 16 }}>NAS 挂载方法（macOS）</Title>
            <Code>{`# SMB 挂载（最常用）
open smb://192.168.1.10/Projects

# 或在 Finder → 前往 → 连接服务器 → 输入：
smb://192.168.1.10/Projects

# 挂载后路径即为：
/Volumes/Projects/行情历史数据`}</Code>

            <Title level={5} style={{ marginTop: 16 }}>支持下载的交易所</Title>
            <Table
              size="small" pagination={false}
              style={{ marginBottom: 12 }}
              dataSource={[
                { ex: 'Binance', type: 'USD-M 永续', hist: '数年', note: 'defaultType: future' },
                { ex: 'OKX',    type: 'USDT 永续',  hist: '≈90 天', note: 'API 最多可查约 3 个月' },
                { ex: 'Bybit',  type: 'USDT 永续',  hist: '≈2 年', note: '' },
                { ex: 'Gate.io',type: 'USDT 永续',  hist: '≈1 年', note: '' },
                { ex: 'Bitget', type: 'USDT 永续',  hist: '≈3 月', note: '' },
                { ex: 'MEXC',   type: 'USDT 永续',  hist: '≈3 月', note: '' },
                { ex: 'HTX',    type: 'USDT 永续',  hist: '≈6 月', note: '原 Huobi' },
              ]}
              columns={[
                { title: '交易所', dataIndex: 'ex',   width: 80 },
                { title: '合约类型', dataIndex: 'type', width: 110 },
                { title: '可拉历史', dataIndex: 'hist', width: 100 },
                { title: '备注', dataIndex: 'note' },
              ]}
              rowKey="ex"
            />
            <Paragraph>
              下载任务<Text strong>无需 API Key</Text>，均使用主网公开接口。
              默认追溯 <Text strong>365 天</Text>（各所实际可用历史以 API 返回为准，不会报错，只是数据较短）。
              下载为<Text strong>增量模式</Text>：读取 CSV 最后时间戳，只拉取更新部分，可随时重新运行补数据。
            </Paragraph>

            <Title level={5} style={{ marginTop: 16 }}>阈值数据流</Title>
            <Code>{`数据优先级（spread_stats.py → get_thresholds）：

1. 自定义手动阈值    → _custom dict（API 设置，重启失效）
2. 实时快照统计      → _cache（每 15 分钟更新，price_snapshots SQLite）
3. NAS 历史 K 线统计 → _hist_cache（API 请求时按需计算，1 小时 TTL）
4. None              → 策略 fallback 到 settings.min_spread_pct 固定阈值

图表显示（SpreadAnalysis 页面）：
- 历史 K 线：从 NAS CSV 读取，step=15（15 分钟一点），90 天 ≈ 8640 点
- 实时快照：从 price_snapshots SQLite，15 分钟一点，保留 7 天

后台统计刷新（_refresh_cache，每 15 分钟）：
- 实时：全量刷新（快，SQLite query）
- 历史：NAS CSV step=60（逐小时），4 分钟预算，随机排序保证长期均匀覆盖`}</Code>

            <Title level={5} style={{ marginTop: 16 }}>有向价差说明</Title>
            <Paragraph>
              历史 K 线价差采用<Text strong>字母序固定方向</Text>的有向价差，确保统计不失真：
            </Paragraph>
            <Code>{`spread = (price_second_alpha - price_first_alpha) / price_first_alpha × 100

示例：binance=10, okx=9  → spread = (9 - 10) / 10 × 100 = -1.0%
      binance=7,  okx=8  → spread = (8 - 7)  / 7  × 100 = +1.43%

若取绝对值：两条数据均为 1，范围 = 0（错误）
保留符号：范围从 -1.0% 到 +1.43%（正确），μ/σ 反映真实波动`}</Code>
            <Paragraph style={{ marginTop: 8 }}>
              <Text type="secondary">
                此方向固定在 <Text code>spread_stats.py</Text> 的 <Text code>_compute_stats</Text> 函数中，
                回测引擎（<Text code>backtesting/engine.py</Text>）和实时策略（<Text code>strategies/spread.py</Text>）均遵循相同约定。
              </Text>
            </Paragraph>
          </Section>

          {/* ── 控制台页面 ── */}
          <Section id="pages" icon={<FundOutlined style={{ color: '#52c41a' }} />} title="控制台页面说明">
            {[
              {
                title: '总览 Dashboard',
                desc: '实时展示系统核心指标：交易所连接数、策略状态、盈利机会数、最大价差、累计净盈亏、总交易次数。顶部显示前 5 套利机会方向，右侧展示交易所状态标签和当前活跃仓位实时盈亏。数据通过 WebSocket 每秒更新。',
              },
              {
                title: '套利机会',
                desc: '实时展示所有监控合约的跨所价差机会，按价差降序排列，无分页（长列表）。每行显示合约名、方向、价差%、净利润%、买入/卖出价、近 30s 价差趋势（Sparkline）、24h 成交量。点击行展开全平台报价对比。价差 ≥ 5% 显示 ⚠️ 图标，点击触发合约身份核验弹窗（内部合约 ID / 底层标的 / 合约面值对比 + 碰撞风险评估）。',
              },
              {
                title: '价差分析',
                desc: '选择品种 + 交易所对，展示历史价差统计曲线。顶部显示 NAS 连接状态和各交易所已下载品种数，支持一键启动全量 1m K 线下载（进度实时更新）。数据源可切换：历史 K 线（NAS CSV，step=15，约 8640 点/90天）、实时快照（SQLite，7天）、两者叠加。图表上叠加均值（μ）和开平仓阈值（μ±2σ 开仓、μ±0.5σ 平仓）参考线。统计卡片显示 μ/σ/样本数/窗口天数/p10~p90/当前价差与 z-score。阈值卡片可切换自动（统计）/ 手动（固定百分比），手动阈值保存后立即被策略使用。',
              },
              {
                title: '交易所管理',
                desc: '列出全部 10 个交易所的连接状态。每个所可独立启用/禁用，可切换测试网/正式盘（切换后自动重连）。支持查询各所 USDT 余额。',
              },
              {
                title: '策略控制',
                desc: '一键启动/停止策略运行器。风控参数：可设置单笔止损上限（默认 10%）和最大持仓时间（默认 24h），保存后立即生效且重启后保留。开仓比例：每笔名义价值占余额百分比、余额失衡告警阈值、单笔最大名义价值上限。平仓模式：保守（价差收敛即平）/ 激进（等待穿越均值）。模拟盘开关：开启后不下真实订单，使用虚拟余额模拟交易。',
              },
              {
                title: '仓位管理',
                desc: '支持多个交易所对同时持仓（每对最多一笔，多对并行）。活跃仓位区：每笔仓位独立卡片，显示多/空腿交易所、实时盈亏%、止损进度条（相对配置止损上限动态计算），独立"强制平仓"按钮。累计净盈亏折线图：按平仓时间序列展示历史走势。历史记录：含平仓原因、盈亏、手续费，模拟盘记录显示"模拟"标签。',
              },
              {
                title: '订单记录',
                desc: '展示每一笔原始订单（开/平仓两腿分开），含交易所、方向、成交均价、手续费、状态等字段。模拟盘订单在交易对列显示金色"模拟"标签，与实盘订单视觉区分。',
              },
              {
                title: '回测',
                desc: '参数表单填写策略/交易对/时间范围/预算，一键运行回测，展示权益曲线折线图、8 项绩效指标（夏普比率/最大回撤/胜率/总收益率等）和逐笔交易明细。支持固定阈值模式和动态阈值模式（open_z/close_z）。',
              },
              {
                title: '设置（API Keys & 通知）',
                desc: '行情数据来源开关（测试行情 ↔ 真实主网行情）；消息通知配置：可在界面填写 Telegram Bot Token/Chat ID 和 Bark Device Key，保存后立即生效，无需重启容器；全部交易所的 API Key 管理（录入/修改/删除），Key 存储在 SQLite 数据库，Secret 不明文返回，优先级高于 .env。',
              },
              {
                title: '文档（本页）',
                desc: '项目全量操作记录和功能说明，包含架构、策略、风控、部署、API 等完整参考。',
              },
            ].map((p, i) => (
              <Card key={i} size="small" style={{ ...S.card, marginBottom: 8 }}>
                <Text strong style={{ color: '#1677ff' }}>{p.title}</Text>
                <Paragraph style={{ marginBottom: 0, marginTop: 4, color: '#ccc' }}>{p.desc}</Paragraph>
              </Card>
            ))}
          </Section>

          {/* ── API 接口 ── */}
          <Section id="api" icon={<CodeOutlined style={{ color: '#faad14' }} />} title="API 接口参考">
            <Paragraph>完整交互文档：<Link href="http://localhost:8000/docs" target="_blank">http://localhost:8000/docs</Link></Paragraph>
            {[
              { group: '交易所', color: '#1677ff', apis: [
                ['GET',  '/api/exchanges',                    '列出所有交易所状态（含 using_real_market_data）'],
                ['POST', '/api/exchanges/{id}/toggle',        '启用/禁用交易所  body: {enabled}'],
                ['POST', '/api/exchanges/{id}/testnet',       '切换测试网模式  body: {testnet}'],
                ['GET',  '/api/exchanges/{id}/balance',       '查询 USDT 余额'],
                ['GET',  '/api/exchanges/inspect/{symbol}',   '合约身份核验（内部ID/底层标的/碰撞风险）'],
                ['GET',  '/api/exchanges/debug/tickers',      '调试：查看行情缓存状态 + top5 机会'],
              ]},
              { group: '设置', color: '#52c41a', apis: [
                ['GET',  '/api/settings/apikeys',             '列出所有 API Key（脱敏）'],
                ['POST', '/api/settings/apikeys/{id}',        '录入/更新 API Key  body: {api_key,api_secret,...}'],
                ['DEL',  '/api/settings/apikeys/{id}',        '删除 API Key'],
                ['GET',  '/api/settings/market-data-mode',    '获取当前行情模式'],
                ['POST', '/api/settings/market-data-mode',    '切换行情模式  body: {enabled}'],
                ['GET',  '/api/settings/notifications',       '获取通知配置（Token 脱敏）'],
                ['POST', '/api/settings/notifications',       '保存通知配置并即时生效  body: {telegram_bot_token,...}'],
                ['POST', '/api/settings/notifications/test',  '发送测试通知'],
              ]},
              { group: '策略', color: '#faad14', apis: [
                ['GET',  '/api/strategies/status',            '查看运行器状态（含 max_loss_pct / max_hold_hours）'],
                ['POST', '/api/strategies/start',             '启动策略运行器'],
                ['POST', '/api/strategies/stop',              '停止策略运行器'],
                ['POST', '/api/strategies/position-size',     '设置开仓比例  body: {position_size_pct, balance_imbalance_threshold, max_notional_usd}'],
                ['POST', '/api/strategies/risk-params',       '设置风控参数  body: {max_loss_pct, max_hold_hours}'],
                ['POST', '/api/strategies/paper-mode',        '开关模拟盘  body: {enabled, initial_balance_usd, reset_balances}'],
                ['POST', '/api/strategies/paper-reset',       '重置虚拟余额  body: {initial_balance_usd?}'],
                ['GET',  '/api/strategies/spread-close-mode', '获取平仓模式'],
                ['POST', '/api/strategies/spread-close-mode', '设置平仓模式  body: {mode: conservative|aggressive}'],
                ['POST', '/api/strategies/{name}/toggle',     '开关单个策略  body: {enabled}'],
              ]},
              { group: '仓位 & 订单', color: '#ff7a00', apis: [
                ['GET',  '/api/positions/active',             '当前所有活跃仓位列表 + 实时盈亏'],
                ['POST', '/api/positions/close',              '强制平仓  body: {trade_id}'],
                ['GET',  '/api/positions/history',            '历史交易记录  ?limit=50'],
                ['GET',  '/api/positions/stats',              '胜率 / 净盈亏统计'],
                ['GET',  '/api/positions/pnl-history',        '逐笔+累计净盈亏序列（折线图数据）'],
                ['GET',  '/api/orders',                       '原始订单列表（含 is_paper 字段）?limit=100&trade_id='],
              ]},
              { group: '套利机会 & 价差统计', color: '#52c41a', apis: [
                ['GET',  '/api/opportunities/spread-stats',           '价差统计（μ/σ/百分位/历史序列）?symbol&exchange_a&exchange_b&days'],
                ['POST', '/api/opportunities/custom-threshold',       '设置手动阈值  body: {symbol,exchange_a,exchange_b,open_thr,close_thr}'],
                ['DEL',  '/api/opportunities/custom-threshold',       '清除手动阈值  ?symbol&exchange_a&exchange_b'],
                ['GET',  '/api/opportunities/custom-thresholds',      '列出所有手动阈值'],
                ['POST', '/api/opportunities/backfill/start',         '启动 1m K 线回填  body: {days,exchanges}'],
                ['POST', '/api/opportunities/backfill/stop',          '停止回填任务'],
                ['GET',  '/api/opportunities/backfill/status',        '查询回填进度（state/completed/written/current）'],
                ['GET',  '/api/opportunities/backfill/nas-status',    '查询 NAS 可用性及各所已下载品种数'],
              ]},
              { group: '回测', color: '#ff4d4f', apis: [
                ['POST', '/api/backtest/run',                 '运行回测（权益曲线 + 绩效指标）'],
              ]},
              { group: '系统', color: '#999', apis: [
                ['GET',  '/api/health',                       '系统健康检查'],
                ['WS',   '/ws',                               'WebSocket 实时快照（每秒推送 opportunities + opp_stats + ...）'],
              ]},
            ].map(g => (
              <div key={g.group} style={{ marginBottom: 12 }}>
                <Text strong style={{ color: g.color }}>{g.group}</Text>
                <Code>{g.apis.map(([m, p, d]) => `${m.padEnd(5)} ${p.padEnd(44)} # ${d}`).join('\n')}</Code>
              </div>
            ))}
          </Section>

          {/* ── 通知配置 ── */}
          <Section id="notify" icon={<BellOutlined style={{ color: '#faad14' }} />} title="通知配置">
            <Row gutter={[12, 12]}>
              <Col xs={24} sm={12}>
                <Card size="small" style={S.card} title="Telegram Bot">
                  <Code>{`# 1. 向 @BotFather 发送 /newbot
# 2. 获取 Bot Token
# 3. 向 Bot 发送任意消息后访问：
# https://api.telegram.org/bot<TOKEN>/getUpdates

TELEGRAM_BOT_TOKEN=你的Token
TELEGRAM_CHAT_ID=你的ChatID`}</Code>
                </Card>
              </Col>
              <Col xs={24} sm={12}>
                <Card size="small" style={S.card} title="Bark（iOS 推送）">
                  <Code>{`# 1. App Store 下载 Bark
# 2. 打开 App 复制设备 Key

BARK_DEVICE_KEY=你的设备Key
BARK_SERVER_URL=https://api.day.app`}</Code>
                </Card>
              </Col>
            </Row>
            <Alert
              type="success" showIcon style={{ marginBottom: 12 }}
              message="推荐：在「设置」页面直接配置通知，保存后立即生效，无需重启容器"
              description="设置页面 → 消息通知配置 → 填写 Token / Chat ID / Device Key → 保存 → 发送测试通知验证"
            />
            <Paragraph>
              也可在 .env 文件中配置（优先级低于数据库，修改后需 <Text code>docker compose restart backend</Text> 生效）。
              触发时机：开仓、平仓、止损、资金失衡（偏差 &gt;20%）。
            </Paragraph>
          </Section>

          {/* ── 回测使用 ── */}
          <Section id="backtest" icon={<ExperimentOutlined style={{ color: '#52c41a' }} />} title="回测使用说明">
            <Paragraph>回测引擎使用交易所<Text strong>免费历史 K 线</Text>，首次拉取后缓存到本地 Docker 卷。</Paragraph>
            <Table
              size="small" pagination={false}
              dataSource={[
                { param: 'symbol',         default: 'BTC/USDT:USDT', desc: '永续合约交易对' },
                { param: 'exchange_a / b', default: 'binance / okx', desc: '对比的两个交易所' },
                { param: 'timeframe',      default: '1h',            desc: 'K 线周期（1m/5m/15m/1h/4h/1d）' },
                { param: 'since',          default: '2024-01-01T00:00:00', desc: '回测起始时间（ISO 格式）' },
                { param: 'budget_usd',     default: '10',            desc: '每笔预算（美元）' },
                { param: 'min_spread_pct', default: '0.003',         desc: '最小价差开仓阈值（0.3%）' },
                { param: 'close_spread_pct', default: '0.001',       desc: '价差收敛平仓阈值（0.1%）' },
                { param: 'max_loss_pct',   default: '0.10',          desc: '单笔最大亏损止损（10%）' },
              ]}
              columns={[
                { title: '参数', dataIndex: 'param', width: 150 },
                { title: '默认值', dataIndex: 'default', width: 160 },
                { title: '说明', dataIndex: 'desc' },
              ]}
              rowKey="param"
            />
          </Section>

          {/* ── 开发记录 ── */}
          <Section id="changelog" icon={<CheckCircleOutlined style={{ color: '#52c41a' }} />} title="开发记录">
            <Timeline
              items={[
                {
                  color: 'blue',
                  children: (<><Text strong>需求确认</Text><br />
                    <Text type="secondary">交易所尽量多 / 永续合约 / 价差套利策略 / 百毫秒级延迟 / 自适应下单 / 止损保护 / 仓位平衡 / Python / 局域网访问 / 回测</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>项目骨架搭建</Text><br />
                    <Text type="secondary">完整目录结构 · 配置层 · 数据库层 · 核心层（5 模块）· 策略层（价差套利 + Runner）· 通知层 · 回测层 · FastAPI 路由 · React 前端</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>依赖验证 + Docker 化</Text><br />
                    <Text type="secondary">Python 3.12（排除 3.14）· 补 greenlet 依赖 · 解决 iCloud Drive 路径无法挂载 SQLite（改用 Docker 命名卷）· Dockerfile + docker-compose.yml 编排 2 容器</Text></>),
                },
                {
                  color: 'orange',
                  children: (<><Text strong>测试网 / Demo 支持</Text><br />
                    <Text type="secondary">Binance / Bybit ccxt sandbox_mode · OKX x-simulated-trading 请求头 · 前端测试网切换开关</Text></>),
                },
                {
                  color: 'blue',
                  children: (<><Text strong>API Key 管理 + 设置页面</Text><br />
                    <Text type="secondary">SQLite 存储 Key（优先级高于 .env）· Secret 脱敏返回 · 保存后自动重连 · Settings.jsx 支持 Passphrase 和测试网 Key 标记</Text></>),
                },
                {
                  color: 'blue',
                  children: (<><Text strong>OKX Demo 双实例架构</Text><br />
                    <Text type="secondary">OKX demo 行情接口拒绝 x-simulated-trading 头（错误 50038） → 分离公开实例（无 Demo 头）用于 ticker / 市场数据，Demo 实例仅用于下单。ccxt 4.4.20 OKX OPTION base=None bug → fetchMarkets 限定 swap+spot</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>套利机会可视化</Text><br />
                    <Text type="secondary">Opportunities.jsx：Sparkline 趋势图 · ExBadge 品牌色 · Flash 动画 · PriceGrid 展开对比 · 实时统计卡片 · 颜色图例</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>真实行情模式</Text><br />
                    <Text type="secondary">enable/disable_real_market_data()：为所有活跃交易所创建主网公开实例存入 _public_market_exchanges，get_market_data_exchange() 优先返回此实例。Binance 期货 fetch_tickers() 无 bid/ask → 自动切换 fetch_bids_asks()。Settings 页面行情模式开关（切换后下一轮轮询即生效，无需重启）</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>品种全覆盖 + Symbol 碰撞过滤</Text><br />
                    <Text type="secondary">移除 symbols[:100] 硬限制，改由成交量过滤器决定（测试网无量则保留全部 226 个）。价格比值 &gt; 5x 自动跳过（同名不同资产）。合约身份核验工具（/api/exchanges/inspect/{'{symbol}'}）展示内部合约 ID / 底层标的 / 面值 + 碰撞风险评级</Text></>),
                },
                {
                  color: 'blue',
                  children: (<><Text strong>有向价差统计 + 动态阈值系统</Text><br />
                    <Text type="secondary">spread_stats.py 重构：字母序固定方向有向价差（保留符号，μ/σ 不因正负对消失真）。get_thresholds() 方向感知（正向：μ+2σ；负向：−(μ−2σ)），统一返回正值。_refresh_cache 改为单条 sorted key，消除双向重复缓存。backtesting/engine.py 同步改为字母序对齐 + 双向入场逻辑。strategies/spread.py 修复 *100 单位 bug（0.30% vs 30.0% 比较导致从不触发）。自定义手动阈值 API + 前端 SpreadAnalysis 框架。</Text></>),
                },
                {
                  color: 'green',
                  children: (<><Text strong>NAS 历史数据系统 + 价差分析页面</Text><br />
                    <Text type="secondary">
                      家庭 NAS（192.168.1.10）存储全量 1m OHLCV CSV 文件。
                      nas_storage.py：可用性检测 · 增量最后时间戳 · step 采样读取 · 追加写入。
                      history_backfill.py 重写：7 所（+gateio/bitget/mexc/htx）· 1m 时间框 · 增量 · NAS CSV · 365 天默认。
                      spread_stats.py：get_spread_stats_historical 优先读 NAS CSV（step=15 图表 / step=60 后台），fallback SQLite，_hist_cache 1h TTL；get_thresholds() 第三优先级 historical_nas；_refresh_cache 加 4 分钟预算 + 随机排序。
                      docker-start.sh 自动检测 NAS，追加 docker-compose.nas.yml 挂载 /Volumes/Projects/行情历史数据。
                      SpreadAnalysis.jsx：NAS 状态 + 各所已下载品种数 + 一键回填 + 进度实时轮询 + 图表 + 阈值控制卡片。
                    </Text></>),
                },
                {
                  color: 'blue',
                  children: (<><Text strong>策略精简：移除资金费率套利与期现套利</Text><br />
                    <Text type="secondary">
                      删除 funding_rate.py / spot_futures.py 策略文件及相关前端页面。
                      ArbitrageTrade.strategy 列从 Enum 改为 String(30)，老数据不崩溃。
                      移除 market_data.py 资金费率轮询、Opportunity 资金费率字段、settings.min_funding_rate 配置项。
                      清理 Opportunities.jsx / Docs.jsx / App.jsx / Strategies.jsx 中所有相关 UI。
                      保留 SQLite 历史数据（"funding_rate" 字符串记录不报错）。
                    </Text></>),
                },
                {
                  color: 'green',
                  dot: <CheckCircleOutlined style={{ color: '#52c41a' }} />,
                  children: (<><Text strong>多仓位支持 + 全面功能完善</Text>  <Tag color="green">最新</Tag><br />
                    <Text type="secondary">
                      多仓位重构：_active_trade → _active_trades dict（key = sorted 交易所对），每对最多一笔，多对并行。
                      Runner 新增 _pair_key() / _monitor_all() / _check_and_close_one() / force_close(trade_id)。
                      WebSocket snapshot 改为 positions 数组；Positions.jsx 渲染多仓位卡片，各自独立强制平仓。
                      新增：风控参数 UI（止损比例 + 最大持仓时间可调，持久化）；通知配置 UI（Telegram/Bark 在线配置，无需重启）；
                      累计 P&L 折线图（Recharts LineChart）；订单页模拟标签；Dashboard 多仓位展示 + 监控状态。
                      Bug 修复：_save_trade_open 补 is_paper 字段；_recover_active_trades 补 is_paper；Telegram notifier 改为属性动态读取。
                    </Text></>),
                },
              ]}
            />
          </Section>

        </Typography>
      </Col>
    </Row>
  )
}
