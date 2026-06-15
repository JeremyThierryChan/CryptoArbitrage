import React, { useState, useEffect, useRef } from 'react'
import {
  Card, Table, Tag, Typography, Statistic, Row, Col,
  Badge, Tooltip, Switch, Input, Empty,
  Modal, Spin, Alert, Segmented, InputNumber,
} from 'antd'
import {
  ThunderboltOutlined, ArrowRightOutlined, FireOutlined,
  DollarOutlined, WarningOutlined, SafetyOutlined, QuestionCircleOutlined,
  InfoCircleOutlined, LockOutlined, UnlockOutlined,
} from '@ant-design/icons'
import axios from 'axios'

const { Text, Title } = Typography

// ── 滑点估算 ─────────────────────────────────────────────────────────────────
// mode='bid_ask'：用两所盘口宽度的均值代理执行滑点
//   逻辑：你看到 bid/ask 后发出订单，在信号传播的几十-几百毫秒内价格可能移动
//         流动性越差（盘口越宽）→ 价格抖动越大 → 预期滑点越大
//         估算公式：单所滑点 ≈ (ask - bid) / mid × 50%（保守，实际通常更小）
//         两腿之和作为总滑点代理
// mode='fixed'：直接用固定系数，适合对延迟有了解的用户手动校准
function calcSlippage(r, mode, fixedPct) {
  if (mode === 'fixed') return fixedPct

  const buyPrices  = r.all_prices?.[r.buy_exchange]
  const sellPrices = r.all_prices?.[r.sell_exchange]
  if (!buyPrices || !sellPrices) return 0

  const buyMid  = (buyPrices.bid  + buyPrices.ask)  / 2
  const sellMid = (sellPrices.bid + sellPrices.ask) / 2
  if (!buyMid || !sellMid) return 0

  const buySpread  = (buyPrices.ask  - buyPrices.bid)  / buyMid  * 100
  const sellSpread = (sellPrices.ask - sellPrices.bid) / sellMid * 100
  // 取两腿盘口宽度均值的 50% 作为保守估计（实际滑点 < 全幅 bid-ask spread）
  return Math.max(0, (buySpread + sellSpread) / 2 * 0.5)
}

// ── 交易所品牌色 ─────────────────────────────────────────────────────────
const EX_COLORS = {
  binance: { bg: '#F3BA2F22', border: '#F3BA2F', text: '#F3BA2F', label: 'Binance' },
  okx:     { bg: '#1677ff22', border: '#1677ff', text: '#4096ff', label: 'OKX' },
  bybit:   { bg: '#FF6B1A22', border: '#FF6B1A', text: '#FF8C42', label: 'Bybit' },
  gate:    { bg: '#00B49722', border: '#00B497', text: '#00C9A7', label: 'Gate.io' },
  bitget:  { bg: '#00CDD722', border: '#00CDD7', text: '#00E5F0', label: 'Bitget' },
  mexc:    { bg: '#2CAAFF22', border: '#2CAAFF', text: '#5BBFFF', label: 'MEXC' },
  htx:     { bg: '#347AF022', border: '#347AF0', text: '#5B96F5', label: 'HTX' },
  kucoin:  { bg: '#00A47822', border: '#00A478', text: '#00C48C', label: 'KuCoin' },
  kraken:  { bg: '#5741D922', border: '#5741D9', text: '#7B68EE', label: 'Kraken' },
  dydx:    { bg: '#6966FF22', border: '#6966FF', text: '#8B88FF', label: 'dYdX' },
}
const exColor = (id) => EX_COLORS[id] ?? { bg: '#ffffff11', border: '#666', text: '#aaa', label: id }

// ── 颜色规则 ──────────────────────────────────────────────────────────────
// 往返手续费基准 0.20%（4腿 taker × 0.05%），净利润由后端按资金费动态计算
const ROUND_TRIP_FEE = 0.20

const spreadColor = (pct) => {
  if (pct <= 0)            return '#555'
  if (pct < ROUND_TRIP_FEE) return '#666'
  if (pct < 0.40)          return '#faad14'
  if (pct < 0.80)          return '#52c41a'
  return '#ff7a00'
}
const spreadBg = (pct) => {
  if (pct < ROUND_TRIP_FEE) return 'transparent'
  if (pct < 0.40)           return '#faad1408'
  if (pct < 0.80)           return '#52c41a08'
  return '#ff7a0008'
}

// ── Sparkline ─────────────────────────────────────────────────────────────
function Sparkline({ data, width = 72, height = 24 }) {
  if (!data || data.length < 2) return <span style={{ color: '#444', fontSize: 10 }}>—</span>
  const vals = data.map(d => d.pct)
  const min = Math.min(...vals)
  const max = Math.max(...vals)
  const range = max - min || 0.0001
  const pad = 2
  const pts = vals.map((v, i) => {
    const x = pad + (i / (vals.length - 1)) * (width - pad * 2)
    const y = pad + (1 - (v - min) / range) * (height - pad * 2)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
  const color = spreadColor(vals[vals.length - 1])
  const lastPt = pts.split(' ').at(-1).split(',')
  return (
    <svg width={width} height={height} style={{ display: 'block', overflow: 'visible' }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5"
        strokeLinecap="round" strokeLinejoin="round" opacity="0.9" />
      <circle cx={lastPt[0]} cy={lastPt[1]} r="2.5" fill={color} />
    </svg>
  )
}

// ── 交易所徽章 ────────────────────────────────────────────────────────────
function ExBadge({ id, size = 'sm' }) {
  const c = exColor(id)
  return (
    <span style={{
      display: 'inline-block',
      padding: size === 'sm' ? '1px 7px' : '3px 10px',
      borderRadius: 4,
      border: `1px solid ${c.border}`,
      background: c.bg,
      color: c.text,
      fontSize: size === 'sm' ? 11 : 13,
      fontWeight: 600,
      letterSpacing: 0.3,
      whiteSpace: 'nowrap',
    }}>
      {c.label}
    </span>
  )
}

// ── 7 天价差历史统计 ──────────────────────────────────────────────────────
function SpreadStatsPanel({ r }) {
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    axios.get('/api/opportunities/spread-stats', {
      params: { symbol: r.symbol, exchange_a: r.buy_exchange, exchange_b: r.sell_exchange }
    })
      .then(res => setStats(res.data))
      .catch(() => setStats(null))
      .finally(() => setLoading(false))
  }, [r.symbol, r.buy_exchange, r.sell_exchange])

  if (loading) return <div style={{ color: '#555', fontSize: 12, padding: '8px 0' }}>加载历史统计...</div>
  if (!stats)  return <div style={{ color: '#555', fontSize: 12, padding: '8px 0' }}>统计数据请求失败</div>

  // 新版 API 返回 realtime / historical 两份，兼容旧格式
  const rt   = stats.realtime   ?? (stats.source === 'realtime'   ? stats : null)
  const hist_data = stats.historical ?? (stats.source === 'historical' ? stats : null)
  const active = stats.active_source ?? (stats.sufficient ? stats.source : 'none')

  if (active === 'none' && !stats.sufficient) {
    const rtMsg   = rt?.message   ?? `实时数据：${rt?.n_samples ?? 0} 个快照`
    const histMsg = hist_data?.message ?? `历史数据：${hist_data?.n_samples ?? 0} 条K线`
    return (
      <div style={{ color: '#555', fontSize: 12, padding: '8px 0' }}>
        <div>📊 两份数据源均不足以计算动态阈值</div>
        <div style={{ color: '#333', fontSize: 11, marginTop: 4 }}>{rtMsg}</div>
        <div style={{ color: '#333', fontSize: 11 }}>{histMsg}</div>
        <div style={{ color: '#333', fontSize: 11, marginTop: 4 }}>
          实时快照满 24 个（约 6h）或历史 K 线回填后自动启用
        </div>
      </div>
    )
  }

  const activeStats = active === 'realtime' ? rt : hist_data ?? stats
  const z = stats.z_score
  const zColor = z == null ? '#555' : z > OPEN_Z_DISPLAY ? '#52c41a' : z > 1 ? '#faad14' : '#888'
  const zLabel = z == null ? '—' : z > OPEN_Z_DISPLAY ? '建议开仓区间' : z > 1 ? '偏高，继续观察' : '正常范围'

  const chartHist = (activeStats?.history ?? []).slice(-400)

  const SourceBadge = ({ src, s }) => {
    if (!s) return null
    const ok = s.sufficient
    const color = ok ? (src === 'realtime' ? '#4096ff' : '#722ed1') : '#555'
    const label = src === 'realtime' ? '实时' : '历史K线'
    const activeFlag = active === src
    return (
      <span style={{
        display: 'inline-flex', alignItems: 'center', gap: 4,
        padding: '2px 8px', borderRadius: 10, fontSize: 11,
        background: activeFlag ? `${color}20` : 'transparent',
        border: `1px solid ${activeFlag ? color : '#333'}`,
        color: activeFlag ? color : '#555',
      }}>
        <span style={{ width: 6, height: 6, borderRadius: '50%', background: ok ? color : '#444', display: 'inline-block' }} />
        {label} {ok ? `${s.n_samples}条` : `${s.n_samples ?? 0}/${24}条`}
        {activeFlag && <span style={{ fontWeight: 700, marginLeft: 2 }}>●</span>}
      </span>
    )
  }

  return (
    <div>
      {/* 数据源状态行 */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 10, alignItems: 'center' }}>
        <span style={{ color: '#444', fontSize: 11 }}>数据源：</span>
        <SourceBadge src="realtime"   s={rt} />
        <SourceBadge src="historical" s={hist_data} />
        {active !== 'none' && (
          <span style={{ color: '#444', fontSize: 10, marginLeft: 4 }}>
            当前使用 {active === 'realtime' ? '实时快照' : '历史K线'} 计算阈值
          </span>
        )}
      </div>

      {/* 统计数值行 */}
      <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap', marginBottom: 10 }}>
        {[
          { label: '均值 μ',      val: `${activeStats?.mean?.toFixed(4)}%`,  color: '#888' },
          { label: '标准差 σ',    val: `${activeStats?.std?.toFixed(4)}%`,   color: '#888' },
          { label: 'p50（中位）', val: `${activeStats?.p50?.toFixed(4)}%`,   color: '#888' },
          { label: 'p75',         val: `${activeStats?.p75?.toFixed(4)}%`,   color: '#faad14' },
          { label: 'p90',         val: `${activeStats?.p90?.toFixed(4)}%`,   color: '#ff7a00' },
          { label: '样本',        val: `${activeStats?.n_samples} 个（${activeStats?.window_days}天）`, color: '#555' },
        ].map(({ label, val, color }) => (
          <div key={label} style={{ textAlign: 'center' }}>
            <div style={{ color: '#444', fontSize: 10 }}>{label}</div>
            <div style={{ color, fontSize: 13, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{val}</div>
          </div>
        ))}
      </div>

      {/* 动态阈值 + z-score */}
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
        <div style={{ padding: '5px 12px', borderRadius: 6, background: '#52c41a12', border: '1px solid #52c41a33' }}>
          <span style={{ color: '#555', fontSize: 11 }}>动态开仓阈值（μ+2σ）</span>
          <span style={{ color: '#52c41a', fontWeight: 700, marginLeft: 8, fontVariantNumeric: 'tabular-nums' }}>
            {activeStats?.open_threshold?.toFixed(4)}%
          </span>
        </div>
        <div style={{ padding: '5px 12px', borderRadius: 6, background: '#faad1412', border: '1px solid #faad1433' }}>
          <span style={{ color: '#555', fontSize: 11 }}>动态平仓阈值（μ+0.5σ）</span>
          <span style={{ color: '#faad14', fontWeight: 700, marginLeft: 8, fontVariantNumeric: 'tabular-nums' }}>
            {activeStats?.close_threshold?.toFixed(4)}%
          </span>
        </div>
        {z != null && (
          <div style={{ padding: '5px 12px', borderRadius: 6, background: `${zColor}12`, border: `1px solid ${zColor}44` }}>
            <span style={{ color: '#555', fontSize: 11 }}>当前 z-score</span>
            <span style={{ color: zColor, fontWeight: 700, marginLeft: 8 }}>
              {z > 0 ? '+' : ''}{z}  <span style={{ fontWeight: 400, fontSize: 11 }}>{zLabel}</span>
            </span>
          </div>
        )}
      </div>

      {/* 走势迷你图（来自激活数据源） */}
      {chartHist.length >= 2 && (
        <SpreadHistoryChart
          history={chartHist}
          openThreshold={activeStats?.open_threshold}
          closeThreshold={activeStats?.close_threshold}
          label={active === 'realtime' ? '实时快照价差走势' : '历史K线价差走势'}
        />
      )}
    </div>
  )
}

const OPEN_Z_DISPLAY = 2.0
const SUSPICIOUS_SPREAD_PCT = 5.0  // 价差 ≥5% 显示警告图标（可能是 symbol 碰撞）

function SpreadHistoryChart({ history, openThreshold, closeThreshold, label }) {
  const vals  = history.map(d => d.pct)
  const times = history.map(d => d.ts)
  const min   = Math.min(...vals, 0)
  const max   = Math.max(...vals, openThreshold * 1.2)
  const range = max - min || 0.001
  const W = 520, H = 70, PAD = { t: 6, b: 6, l: 4, r: 4 }
  const IW = W - PAD.l - PAD.r, IH = H - PAD.t - PAD.b

  const toX = i  => PAD.l + (i / (vals.length - 1)) * IW
  const toY = v  => PAD.t + (1 - (v - min) / range) * IH
  const pts = vals.map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(' ')

  const openY  = toY(openThreshold)
  const closeY = toY(closeThreshold)

  return (
    <div>
      <div style={{ color: '#444', fontSize: 10, marginBottom: 3 }}>
        {label ?? '价差走势'}（{history.length} 个数据点）
      </div>
      <svg width={W} height={H} style={{ display: 'block', overflow: 'visible' }}>
        {/* 平仓阈值线 */}
        <line x1={PAD.l} y1={closeY} x2={W - PAD.r} y2={closeY}
          stroke="#faad14" strokeWidth="1" strokeDasharray="3,3" opacity="0.6" />
        {/* 开仓阈值线 */}
        <line x1={PAD.l} y1={openY} x2={W - PAD.r} y2={openY}
          stroke="#52c41a" strokeWidth="1" strokeDasharray="3,3" opacity="0.6" />
        {/* 价差折线 */}
        <polyline points={pts} fill="none" stroke="#4096ff" strokeWidth="1.5"
          strokeLinecap="round" strokeLinejoin="round" />
        {/* 标签 */}
        <text x={W - PAD.r + 2} y={openY + 4}  fontSize="9" fill="#52c41a" opacity="0.8">开仓</text>
        <text x={W - PAD.r + 2} y={closeY + 4} fontSize="9" fill="#faad14" opacity="0.8">平仓</text>
      </svg>
    </div>
  )
}

// ── 展开行：价格详情 ──────────────────────────────────────────────────────
function ExpandedDetail({ r }) {
  const allEx = Object.keys(r.all_prices)

  return (
    <div style={{ padding: '12px 16px', background: '#0a0a0a', display: 'flex', gap: 20, flexWrap: 'wrap' }}>
      {/* 各所报价 */}
      <div>
        <Text style={{ color: '#555', fontSize: 11, display: 'block', marginBottom: 6 }}>全平台报价</Text>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {allEx.map(ex => {
            const p = r.all_prices[ex]
            const c = exColor(ex)
            const isBuy  = ex === r.buy_exchange
            const isSell = ex === r.sell_exchange
            const hl = isBuy ? '#52c41a' : isSell ? '#ff4d4f' : null
            return (
              <div key={ex} style={{
                padding: '6px 10px', borderRadius: 6, minWidth: 110,
                border: `1px solid ${hl ?? '#282828'}`,
                background: hl ? `${hl}10` : '#141414',
              }}>
                <div style={{ color: c.text, fontSize: 10, fontWeight: 600, marginBottom: 3 }}>
                  {c.label}
                  {isBuy  && <Tag color="green" style={{ marginLeft: 4, fontSize: 9, padding: '0 3px', lineHeight: '14px' }}>买入</Tag>}
                  {isSell && <Tag color="red"   style={{ marginLeft: 4, fontSize: 9, padding: '0 3px', lineHeight: '14px' }}>卖出</Tag>}
                </div>
                <div style={{ fontSize: 11, color: '#ccc', fontVariantNumeric: 'tabular-nums' }}>
                  <span style={{ color: '#ff7875' }}>B </span>{p.bid?.toPrecision(6)}
                </div>
                <div style={{ fontSize: 11, color: '#ccc', fontVariantNumeric: 'tabular-nums' }}>
                  <span style={{ color: '#73d13d' }}>A </span>{p.ask?.toPrecision(6)}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* 7 天历史统计 */}
      <div style={{ width: '100%', marginTop: 12, paddingTop: 10, borderTop: '1px solid #1a1a1a' }}>
        <Text style={{ color: '#555', fontSize: 11, display: 'block', marginBottom: 6 }}>
          历史价差统计（{exColor(r.buy_exchange).label} → {exColor(r.sell_exchange).label}）
        </Text>
        <SpreadStatsPanel r={r} />
      </div>

      {/* 方向说明 */}
      <div style={{ width: '100%', marginTop: 4, color: '#444', fontSize: 11 }}>
        在 <Text code style={{ fontSize: 11 }}>{exColor(r.buy_exchange).label}</Text> 做多（买入 ask {r.buy_price?.toPrecision(6)}）
        &nbsp;/&nbsp;
        在 <Text code style={{ fontSize: 11 }}>{exColor(r.sell_exchange).label}</Text> 做空（卖出 bid {r.sell_price?.toPrecision(6)}）
        &nbsp;·&nbsp;
        价差 <Text style={{ color: spreadColor(r.spread_pct) }}>{r.spread_pct.toFixed(4)}%</Text>
        &nbsp;·&nbsp;
        有效成本 <Text style={{ color: '#888' }}>{(r.effective_cost_pct ?? 0.20).toFixed(4)}%</Text>
        &nbsp;·&nbsp;
        净利润 <Text style={{ color: r.profitable ? '#52c41a' : '#ff4d4f' }}>{r.net_profit_pct.toFixed(4)}%</Text>
      </div>
    </div>
  )
}

// ── 合约身份核验弹窗 ─────────────────────────────────────────────────────
const RISK_CFG = {
  high:    { color: '#ff4d4f', icon: <WarningOutlined />,       label: '高风险碰撞' },
  medium:  { color: '#faad14', icon: <WarningOutlined />,       label: '中风险' },
  low:     { color: '#52c41a', icon: <SafetyOutlined />,        label: '低风险' },
  none:    { color: '#52c41a', icon: <SafetyOutlined />,        label: '无碰撞' },
  unknown: { color: '#888',   icon: <QuestionCircleOutlined />, label: '未知' },
}

function InspectModal({ symbol, open, onClose }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!open || !symbol) return
    setData(null)
    setLoading(true)
    axios.get(`/api/exchanges/inspect/${encodeURIComponent(symbol)}`)
      .then(r => setData(r.data))
      .catch(() => setData({ error: '请求失败' }))
      .finally(() => setLoading(false))
  }, [open, symbol])

  const display = symbol?.replace(':USDT', '').replace(':USD', '') ?? ''
  const verdict = data?.verdict ?? {}
  const risk = verdict.collision_risk ?? 'unknown'
  const cfg = RISK_CFG[risk] ?? RISK_CFG.unknown

  return (
    <Modal
      title={<span>🔍 合约身份核验 — <Text code>{display}</Text></span>}
      open={open}
      onCancel={onClose}
      footer={null}
      width={620}
      styles={{ body: { background: '#111', padding: '16px 20px' } }}
      style={{ top: 80 }}
    >
      {loading && <div style={{ textAlign: 'center', padding: 40 }}><Spin tip="查询各交易所合约信息…" /></div>}
      {!loading && data?.error && <Alert type="error" message={data.error} />}
      {!loading && data && !data.error && (
        <>
          <Alert
            type={risk === 'high' ? 'error' : risk === 'medium' ? 'warning' : 'success'}
            showIcon icon={cfg.icon}
            message={
              <span>
                <Text strong style={{ color: cfg.color }}>{cfg.label}</Text>
                {verdict.price_ratio && (
                  <Text style={{ marginLeft: 10, color: '#888', fontSize: 12 }}>
                    价格比值 {verdict.price_ratio}x（价差 {verdict.spread_pct}%）
                  </Text>
                )}
              </span>
            }
            description={
              <div>
                <div>{verdict.reason}</div>
                <div style={{ marginTop: 4, fontWeight: 600 }}>{verdict.recommendation}</div>
                {verdict.id_mismatch && (
                  <div style={{ marginTop: 4, color: '#faad14', fontSize: 12 }}>
                    ⚠️ 各交易所内部合约 ID 完全不同，进一步证实是 symbol 碰撞
                  </div>
                )}
              </div>
            }
            style={{ marginBottom: 16 }}
          />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {data.exchanges.map(ex => {
              const c = exColor(ex.exchange)
              return (
                <div key={ex.exchange} style={{
                  border: `1px solid ${c.border}44`, borderRadius: 8,
                  padding: '10px 14px', background: '#1a1a1a',
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                    <ExBadge id={ex.exchange} size="lg" />
                    <div style={{ display: 'flex', gap: 6 }}>
                      {ex.exchange === verdict.highest_exchange && <Tag color="red"   style={{ fontSize: 10 }}>价格最高</Tag>}
                      {ex.exchange === verdict.lowest_exchange  && <Tag color="green" style={{ fontSize: 10 }}>价格最低</Tag>}
                    </div>
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '4px 16px', fontSize: 12, color: '#aaa' }}>
                    <div><Text style={{ color: '#555' }}>内部合约 ID：</Text>
                      <Text code style={{ fontSize: 11, color: '#e0e0e0' }}>{ex.internal_id}</Text></div>
                    <div><Text style={{ color: '#555' }}>底层标的：</Text><Text style={{ color: '#e0e0e0' }}>{ex.underlying}</Text></div>
                    <div><Text style={{ color: '#555' }}>Base ID：</Text><Text style={{ color: '#e0e0e0' }}>{ex.base_id}</Text></div>
                    <div><Text style={{ color: '#555' }}>合约面值：</Text><Text style={{ color: '#e0e0e0' }}>{ex.contract_size ?? '—'}</Text></div>
                    <div><Text style={{ color: '#555' }}>结算货币：</Text><Text style={{ color: '#e0e0e0' }}>{ex.settle}</Text></div>
                    <div><Text style={{ color: '#555' }}>实时报价：</Text>
                      {ex.bid && ex.ask
                        ? <Text style={{ color: '#73d13d' }}>{ex.bid?.toPrecision(6)} / {ex.ask?.toPrecision(6)}</Text>
                        : <Text style={{ color: '#555' }}>—</Text>}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
          <div style={{ marginTop: 12, color: '#555', fontSize: 11 }}>
            💡 内部合约 ID 相同 + 价格接近 = 同一资产，可执行。内部 ID 不同 + 价格差异大 = symbol 碰撞，不可执行。
          </div>
        </>
      )}
    </Modal>
  )
}

// ── 主组件 ────────────────────────────────────────────────────────────────
export default function Opportunities({ snapshot }) {
  const [search, setSearch] = useState('')
  const [displayFilter, setDisplayFilter] = useState('all')  // 'all' | 'positive' | 'profit'
  const [spreadMode, setSpreadMode] = useState('pct')         // 'pct' | 'usd'
  const [slippageMode, setSlippageMode] = useState('bid_ask') // 'bid_ask' | 'fixed'
  const [slippageFixed, setSlippageFixed] = useState(0.05)    // 固定系数时的百分比值
  const [expandedRow, setExpandedRow] = useState(null)
  const [inspectSymbol, setInspectSymbol] = useState(null)
  const [locked, setLocked] = useState(false)
  const lockedOrder = useRef(null)   // symbol[] — 锁定时的行顺序
  const prevSpreads = useRef({})
  const [flashRows, setFlashRows] = useState({})
  const [selectedExchanges, setSelectedExchanges] = useState(null)  // null = 全选（未初始化）

  const raw = snapshot?.opportunities ?? []
  const oppStats = snapshot?.opp_stats ?? {}

  // 从 snapshot 获取已连接的交易所列表
  const connectedExchanges = (snapshot?.exchanges ?? [])
    .filter(e => e.connected)
    .map(e => e.id)

  // 首次有数据时初始化为全选
  useEffect(() => {
    if (selectedExchanges === null && connectedExchanges.length > 0) {
      setSelectedExchanges(new Set(connectedExchanges))
    }
  }, [connectedExchanges, selectedExchanges])

  const activeExchanges = selectedExchanges ?? new Set(connectedExchanges)

  const toggleExchange = (id) => {
    setSelectedExchanges(prev => {
      const next = new Set(prev ?? connectedExchanges)
      if (next.has(id)) {
        if (next.size === 1) return next  // 至少保留一个
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  useEffect(() => {
    const newFlash = {}
    raw.forEach(o => {
      const prev = prevSpreads.current[o.symbol]
      if (prev !== undefined && Math.abs(o.spread_pct - prev) > 0.02) {
        newFlash[o.symbol] = o.spread_pct > prev ? 'up' : 'down'
      }
      prevSpreads.current[o.symbol] = o.spread_pct
    })
    if (Object.keys(newFlash).length > 0) {
      setFlashRows(newFlash)
      setTimeout(() => setFlashRows({}), 800)
    }
  }, [raw])

  const handleLockToggle = () => {
    if (!locked) {
      // 锁定：记录当前顺序
      lockedOrder.current = raw.map(o => o.symbol)
      setLocked(true)
    } else {
      lockedOrder.current = null
      setLocked(false)
    }
  }

  const filtered = raw
    .filter(o => {
      if (!activeExchanges.has(o.buy_exchange) || !activeExchanges.has(o.sell_exchange)) return false
      if (displayFilter === 'positive' && o.spread_pct <= 0) return false
      if (displayFilter === 'profit'   && !o.profitable)     return false
      if (search && !o.symbol.toLowerCase().includes(search.toLowerCase())) return false
      return true
    })
    .sort((a, b) => {
      if (!locked || !lockedOrder.current) return 0  // 保持后端下发顺序（已降序）
      const ia = lockedOrder.current.indexOf(a.symbol)
      const ib = lockedOrder.current.indexOf(b.symbol)
      // 锁定时不在原列表的新品种排到末尾
      if (ia === -1 && ib === -1) return 0
      if (ia === -1) return 1
      if (ib === -1) return -1
      return ia - ib
    })

  const columns = [
    {
      title: '合约',
      dataIndex: 'symbol',
      key: 'symbol',
      width: 200,
      sorter: (a, b) => a.symbol.localeCompare(b.symbol),
      render: (sym, r) => {
        const display = sym.replace(':USDT', '').replace(':USD', '')
        const flash = flashRows[sym]
        const suspicious = r.price_collision || r.spread_pct >= SUSPICIOUS_SPREAD_PCT
        const collisionTip = r.price_collision
          ? `价格比超过 2 倍（价差 ${r.spread_pct.toFixed(1)}%）— 疑似同名不同资产，点击核验`
          : `价差 ${r.spread_pct.toFixed(2)}% — 点击核验是否同名不同资产`
        return (
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap' }}>
            <div style={{
              transition: 'background 0.3s',
              background: flash === 'up' ? '#52c41a22' : flash === 'down' ? '#ff4d4f22' : 'transparent',
              borderRadius: 4, padding: '2px 4px', display: 'inline-flex', alignItems: 'center', gap: 4,
            }}>
              <Text strong style={{ fontSize: 13, color: r.price_collision ? '#ff7a00' : undefined }}>{display}</Text>
              {r.profitable && !r.price_collision && <ThunderboltOutlined style={{ color: '#52c41a', fontSize: 10 }} />}
            </div>
            {suspicious && (
              <Tooltip title={collisionTip}>
                <WarningOutlined
                  style={{ color: r.price_collision ? '#ff4d4f' : '#faad14', fontSize: 13, cursor: 'pointer', flexShrink: 0 }}
                  onClick={e => { e.stopPropagation(); setInspectSymbol(sym) }}
                />
              </Tooltip>
            )}
          </div>
        )
      },
    },
    {
      title: '方向',
      key: 'direction',
      width: 195,
      render: (_, r) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <ExBadge id={r.buy_exchange} />
          <ArrowRightOutlined style={{ color: '#555', fontSize: 10 }} />
          <ExBadge id={r.sell_exchange} />
        </div>
      ),
    },
    {
      title: spreadMode === 'pct' ? '价差 %' : '价差 $',
      dataIndex: 'spread_pct',
      key: 'spread_pct',
      width: 130,
      sorter: (a, b) => a.spread_pct - b.spread_pct,
      defaultSortOrder: 'descend',
      render: (pct, r) => {
        const color = spreadColor(pct)
        const barW = Math.min(pct / 0.5 * 100, 100)
        const usd = r.spread_usd
        return (
          <div>
            <Text style={{ color, fontWeight: 700, fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>
              {spreadMode === 'pct'
                ? `${pct >= 0 ? '+' : ''}${pct.toFixed(4)}%`
                : `$${usd >= 0.01 ? usd.toFixed(4) : usd.toPrecision(4)}`}
            </Text>
            {spreadMode === 'pct' && (
              <div style={{ height: 3, background: '#1e1e1e', borderRadius: 2, marginTop: 3, width: 90 }}>
                <div style={{ height: '100%', width: `${barW}%`, background: color, borderRadius: 2, transition: 'width 0.5s ease' }} />
              </div>
            )}
          </div>
        )
      },
    },
    {
      title: (
        <span>
          净利润 %
          <Tooltip title={slippageMode === 'bid_ask'
            ? '已扣除：手续费 + 资金费调整 + 滑点估算（盘口宽度代理）'
            : `已扣除：手续费 + 资金费调整 + 固定滑点 ${slippageFixed}%`}>
            <InfoCircleOutlined style={{ marginLeft: 4, color: '#444', fontSize: 11 }} />
          </Tooltip>
        </span>
      ),
      dataIndex: 'net_profit_pct',
      key: 'net_profit_pct',
      width: 140,
      render: (pct, r) => {
        const cost    = r.effective_cost_pct ?? ROUND_TRIP_FEE
        const slip    = calcSlippage(r, slippageMode, slippageFixed)
        const netAfterSlip = r.spread_pct - cost - slip
        const buyPrices  = r.all_prices?.[r.buy_exchange]
        const sellPrices = r.all_prices?.[r.sell_exchange]
        const buyBa  = buyPrices  ? ((buyPrices.ask  - buyPrices.bid)  / ((buyPrices.ask  + buyPrices.bid)  / 2) * 100).toFixed(4) : null
        const sellBa = sellPrices ? ((sellPrices.ask - sellPrices.bid) / ((sellPrices.ask + sellPrices.bid) / 2) * 100).toFixed(4) : null

        const tip = (
          <div style={{ fontSize: 12, lineHeight: '22px', minWidth: 220 }}>
            <div style={{ color: '#aaa', marginBottom: 4 }}>成本拆解</div>
            <div>价差：<b style={{ color: '#fff' }}>+{r.spread_pct?.toFixed(4)}%</b></div>
            <div style={{ color: '#888' }}>− 往返手续费（4腿）：<b>−{ROUND_TRIP_FEE.toFixed(2)}%</b></div>
            <div style={{ color: '#888' }}>
              − 滑点估算（
              {slippageMode === 'bid_ask' ? '盘口代理' : '固定系数'}
              ）：<b style={{ color: '#faad14' }}>−{slip.toFixed(4)}%</b>
            </div>
            {slippageMode === 'bid_ask' && buyBa && sellBa && (
              <div style={{ color: '#555', fontSize: 11, marginTop: 2 }}>
                买入所盘口宽 {buyBa}% · 卖出所盘口宽 {sellBa}%
              </div>
            )}
            <div style={{ borderTop: '1px solid #333', marginTop: 6, paddingTop: 6 }}>
              预期净利润：
              <b style={{ color: netAfterSlip > 0 ? '#52c41a' : '#ff4d4f', fontSize: 13 }}>
                {netAfterSlip > 0 ? '+' : ''}{netAfterSlip.toFixed(4)}%
              </b>
            </div>
          </div>
        )

        const profitable = netAfterSlip > 0
        return (
          <Tooltip title={tip} placement="left">
            <div>
              {profitable
                ? <Text style={{ color: '#52c41a', fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
                    +{netAfterSlip.toFixed(4)}%
                  </Text>
                : <Text style={{ color: '#555', fontVariantNumeric: 'tabular-nums' }}>
                    {netAfterSlip.toFixed(4)}%
                  </Text>}
              {slip > 0 && (
                <div style={{ fontSize: 10, color: '#faad14', opacity: 0.7 }}>
                  滑点 −{slip.toFixed(3)}%
                </div>
              )}
            </div>
          </Tooltip>
        )
      },
    },
    {
      title: '买入价',
      dataIndex: 'buy_price',
      key: 'buy_price',
      width: 110,
      render: (v, r) => (
        <div>
          <Text style={{ color: '#73d13d', fontVariantNumeric: 'tabular-nums', fontSize: 12 }}>{v?.toPrecision(6)}</Text>
          <div style={{ fontSize: 10, color: '#444' }}>{exColor(r.buy_exchange).label}</div>
        </div>
      ),
    },
    {
      title: '卖出价',
      dataIndex: 'sell_price',
      key: 'sell_price',
      width: 110,
      render: (v, r) => (
        <div>
          <Text style={{ color: '#ff7875', fontVariantNumeric: 'tabular-nums', fontSize: 12 }}>{v?.toPrecision(6)}</Text>
          <div style={{ fontSize: 10, color: '#444' }}>{exColor(r.sell_exchange).label}</div>
        </div>
      ),
    },
    {
      title: '趋势',
      key: 'sparkline',
      width: 90,
      render: (_, r) => <Sparkline data={r.history} />,
    },
    {
      title: '24h 量',
      dataIndex: 'volume_24h',
      key: 'volume_24h',
      width: 90,
      sorter: (a, b) => a.volume_24h - b.volume_24h,
      render: v => {
        if (!v) return <Text style={{ color: '#333' }}>—</Text>
        if (v >= 1e9) return <Text style={{ color: '#888', fontSize: 12 }}>{(v / 1e9).toFixed(1)}B</Text>
        if (v >= 1e6) return <Text style={{ color: '#888', fontSize: 12 }}>{(v / 1e6).toFixed(1)}M</Text>
        return <Text style={{ color: '#888', fontSize: 12 }}>{(v / 1e3).toFixed(0)}K</Text>
      },
    },
  ]

  return (
    <div>
      {/* ── 顶部统计 ── */}
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        {[
          { label: '监控合约', value: raw.length, suffix: '个', color: '#fff', border: '#2a2a2a' },
          { label: '盈利机会', value: oppStats.profitable ?? 0, suffix: '个', color: '#52c41a', border: '#52c41a44', prefix: <ThunderboltOutlined /> },
          { label: '最大价差', value: oppStats.max_spread ?? 0, suffix: '%', color: '#ff7a00', border: '#ff7a0044', precision: 4, prefix: <FireOutlined /> },
          { label: '平均价差', value: oppStats.avg_spread ?? 0, suffix: '%', color: '#4096ff', border: '#1677ff44', precision: 4, prefix: <DollarOutlined /> },
        ].map(s => (
          <Col xs={12} sm={6} key={s.label}>
            <Card size="small" style={{ background: '#141414', border: `1px solid ${s.border}` }}>
              <Statistic
                title={<span style={{ color: '#888', fontSize: 12 }}>{s.label}</span>}
                value={s.value}
                precision={s.precision ?? 0}
                suffix={s.suffix}
                prefix={s.prefix}
                valueStyle={{ color: s.color, fontSize: 22 }}
              />
            </Card>
          </Col>
        ))}
      </Row>

      {/* ── 过滤栏 ── */}
      <Card size="small" style={{ marginBottom: 12, background: '#141414', border: '1px solid #2a2a2a' }}>
        {/* 交易所选择器 */}
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 10, flexWrap: 'wrap' }}>
          <span style={{ color: '#555', fontSize: 11, marginRight: 2 }}>交易所</span>
          {connectedExchanges.map(id => {
            const c = exColor(id)
            const on = activeExchanges.has(id)
            return (
              <div
                key={id}
                onClick={() => toggleExchange(id)}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 5,
                  padding: '3px 10px', borderRadius: 6, cursor: 'pointer',
                  userSelect: 'none', transition: 'all 0.15s',
                  background: on ? c.bg : '#111',
                  border: `1px solid ${on ? c.border : '#2a2a2a'}`,
                  color: on ? c.text : '#444',
                  fontWeight: on ? 600 : 400,
                  fontSize: 12,
                  opacity: on ? 1 : 0.5,
                }}
              >
                <span style={{
                  width: 7, height: 7, borderRadius: '50%',
                  background: on ? c.border : '#333',
                  boxShadow: on ? `0 0 5px ${c.border}` : 'none',
                  flexShrink: 0,
                }} />
                {c.label}
              </div>
            )
          })}
          {connectedExchanges.length > 1 && (
            <span
              onClick={() => setSelectedExchanges(new Set(connectedExchanges))}
              style={{ color: '#444', fontSize: 11, cursor: 'pointer', marginLeft: 4 }}
            >
              全选
            </span>
          )}
        </div>

        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <Input.Search
            placeholder="搜索合约，如 BTC ETH SOL"
            value={search}
            onChange={e => setSearch(e.target.value)}
            style={{ width: 220 }} size="small" allowClear
          />
          <Segmented
            size="small"
            value={displayFilter}
            onChange={setDisplayFilter}
            options={[
              { label: '全部', value: 'all' },
              { label: '有价差', value: 'positive' },
              { label: '盈利', value: 'profit' },
            ]}
          />
          <Segmented
            size="small"
            value={spreadMode}
            onChange={setSpreadMode}
            options={[
              { label: '百分比 %', value: 'pct' },
              { label: '绝对值 $', value: 'usd' },
            ]}
          />

          {/* 滑点估算模式 */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 8,
            padding: '3px 10px', borderRadius: 6,
            background: '#1a1a1a', border: '1px solid #2a2a2a',
          }}>
            <Tooltip title={
              <div style={{ fontSize: 12, lineHeight: '20px', maxWidth: 300 }}>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>滑点估算模式</div>
                <div style={{ marginBottom: 8 }}>
                  <b style={{ color: '#4096ff' }}>盘口宽度代理</b>
                  <br />从信号产生到订单成交之间，价格可能已经变动。
                  流动性差的品种盘口更宽，价格抖动也更大。
                  用 (ask−bid)/mid 的 50% 作为单所滑点保守估算。
                  <br /><span style={{ color: '#555' }}>两腿均值 = 总预估滑点</span>
                </div>
                <div>
                  <b style={{ color: '#722ed1' }}>固定系数</b>
                  <br />根据你的实际延迟经验手动设定。
                  延迟越高或品种流动性越差，应设置越大的值。
                  <br /><span style={{ color: '#555' }}>参考：主流币 0.02–0.05%，小币 0.05–0.15%</span>
                </div>
              </div>
            } placement="bottomLeft">
              <InfoCircleOutlined style={{ color: '#555', cursor: 'help' }} />
            </Tooltip>
            <Text style={{ color: '#666', fontSize: 11 }}>滑点：</Text>
            <Segmented
              size="small"
              value={slippageMode}
              onChange={setSlippageMode}
              options={[
                { label: '盘口代理', value: 'bid_ask' },
                { label: '固定系数', value: 'fixed'   },
              ]}
            />
            {slippageMode === 'fixed' && (
              <InputNumber
                size="small"
                value={slippageFixed}
                onChange={v => setSlippageFixed(v ?? 0.05)}
                min={0} max={2} step={0.01} precision={2}
                addonAfter="%"
                style={{ width: 95 }}
              />
            )}
            {slippageMode === 'bid_ask' && (
              <Text style={{ color: '#555', fontSize: 11 }}>
                （实时估算）
              </Text>
            )}
          </div>

          <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
            <Tooltip title={locked ? '当前排列已锁定，价差数值仍实时更新，点击解锁恢复动态排序' : '锁定当前排列顺序，防止行跳动'}>
              <button
                onClick={handleLockToggle}
                style={{
                  display: 'flex', alignItems: 'center', gap: 5,
                  padding: '3px 10px', borderRadius: 6, cursor: 'pointer',
                  fontSize: 12, fontWeight: locked ? 600 : 400,
                  background: locked ? '#faad1418' : '#1a1a1a',
                  border: `1px solid ${locked ? '#faad14aa' : '#333'}`,
                  color: locked ? '#faad14' : '#666',
                  transition: 'all 0.2s',
                }}
              >
                {locked ? <LockOutlined /> : <UnlockOutlined />}
                {locked ? '已锁定' : '锁定排列'}
              </button>
            </Tooltip>
            <Badge status="processing" color="#52c41a" />
            <Text style={{ color: '#555', fontSize: 11 }}>实时 / 1s</Text>
          </div>
        </div>

        {/* 成本说明条 */}
        <div style={{ marginTop: 8, color: '#444', fontSize: 11, display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          <span>手续费 <b style={{ color: '#666' }}>{ROUND_TRIP_FEE}%</b>（4腿 taker×0.05%）</span>
          <span>+ 资金费调整（动态）</span>
          <span>+ 滑点估算（
            {slippageMode === 'bid_ask'
              ? <span style={{ color: '#4096ff' }}>盘口宽度×50%</span>
              : <span style={{ color: '#722ed1' }}>固定 {slippageFixed}%</span>}
          ）</span>
          <span style={{ color: '#333' }}>= 净利润列已全部扣除</span>
        </div>
      </Card>

      {/* ── 图例 ── */}
      <div style={{ marginBottom: 8, display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center' }}>
        {[
          { color: '#666',    label: `< ${ROUND_TRIP_FEE}% 低于往返手续费` },
          { color: '#faad14', label: `${ROUND_TRIP_FEE}–0.40% 边际` },
          { color: '#52c41a', label: '0.40–0.80% 良好' },
          { color: '#ff7a00', label: '> 0.80% 极佳' },
        ].map(({ color, label }) => (
          <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
            <div style={{ width: 10, height: 10, borderRadius: 2, background: color }} />
            <Text style={{ color: '#666', fontSize: 11 }}>{label}</Text>
          </div>
        ))}
        <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
          <WarningOutlined style={{ color: '#faad14', fontSize: 11 }} />
          <Text style={{ color: '#555', fontSize: 11 }}>≥{SUSPICIOUS_SPREAD_PCT}% 点击核验 symbol 碰撞</Text>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
          <WarningOutlined style={{ color: '#ff4d4f', fontSize: 11 }} />
          <Text style={{ color: '#555', fontSize: 11 }}>价格比 &gt;2× 疑似同名不同资产，合约名橙色高亮</Text>
        </div>
      </div>

      {/* ── 主表格（无分页，长列表） ── */}
      <Card style={{ background: '#0d0d0d', border: '1px solid #1a1a1a', padding: 0 }} bodyStyle={{ padding: 0 }}>
        {filtered.length === 0 ? (
          <Empty
            description={<span style={{ color: '#555' }}>{raw.length === 0 ? '等待行情数据...' : '无匹配结果'}</span>}
            style={{ padding: 40 }}
          />
        ) : (
          <Table
            dataSource={filtered}
            rowKey="symbol"
            columns={columns}
            pagination={false}
            size="small"
            scroll={{ x: 1050 }}
            onRow={r => ({
              onClick: () => setExpandedRow(expandedRow === r.symbol ? null : r.symbol),
              style: { cursor: 'pointer', background: spreadBg(r.spread_pct), transition: 'background 0.3s' },
            })}
            expandable={{
              expandedRowKeys: expandedRow ? [expandedRow] : [],
              showExpandColumn: false,
              expandedRowRender: r => <ExpandedDetail r={r} />,
            }}
          />
        )}
      </Card>

      <InspectModal symbol={inspectSymbol} open={!!inspectSymbol} onClose={() => setInspectSymbol(null)} />
    </div>
  )
}
