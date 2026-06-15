import React, { useEffect, useState } from 'react'
import { Row, Col, Card, Statistic, Tag, Typography, Alert, Badge, Button, Popconfirm, message } from 'antd'
import {
  ArrowUpOutlined, ArrowDownOutlined, ExperimentOutlined,
  ThunderboltOutlined, FireOutlined, ArrowRightOutlined, WarningOutlined,
} from '@ant-design/icons'
import { NavLink } from 'react-router-dom'
import { getStats, forceCloseAll } from '../api'

const { Title, Text } = Typography

// 交易所品牌色（与 Opportunities 页保持一致）
const EX_COLORS = {
  binance: { text: '#F3BA2F', label: 'Binance' },
  okx:     { text: '#4096ff', label: 'OKX' },
  bybit:   { text: '#FF8C42', label: 'Bybit' },
}
const exLabel = (id) => EX_COLORS[id]?.label ?? id
const exColor = (id) => EX_COLORS[id]?.text ?? '#aaa'

const BREAK_EVEN = 0.10
const spreadColor = (pct) => {
  if (pct < BREAK_EVEN) return '#555'
  if (pct < 0.20) return '#faad14'
  if (pct < 0.50) return '#52c41a'
  return '#ff7a00'
}

// 迷你机会行
function MiniOppRow({ opp, rank }) {
  const sym = opp.symbol.replace(':USDT', '').replace(':USD', '')
  const color = spreadColor(opp.spread_pct)
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 8,
      padding: '6px 0',
      borderBottom: '1px solid #1a1a1a',
    }}>
      <Text style={{ color: '#555', fontSize: 11, width: 16, textAlign: 'right' }}>{rank}</Text>
      <Text style={{ color: '#ddd', fontSize: 12, fontWeight: 600, minWidth: 80 }}>{sym}</Text>
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flex: 1 }}>
        <Text style={{ color: exColor(opp.buy_exchange), fontSize: 11 }}>{exLabel(opp.buy_exchange)}</Text>
        <ArrowRightOutlined style={{ color: '#444', fontSize: 9 }} />
        <Text style={{ color: exColor(opp.sell_exchange), fontSize: 11 }}>{exLabel(opp.sell_exchange)}</Text>
      </div>
      <Text style={{ color, fontWeight: 700, fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
        {opp.spread_pct >= 0 ? '+' : ''}{opp.spread_pct.toFixed(3)}%
      </Text>
      {opp.profitable && <ThunderboltOutlined style={{ color: '#52c41a', fontSize: 10 }} />}
    </div>
  )
}

export default function Dashboard({ snapshot }) {
  const [stats, setStats]           = useState(null)
  const [closingAll, setClosingAll] = useState(false)

  useEffect(() => {
    getStats().then(r => setStats(r.data)).catch(() => {})
    const t = setInterval(() => {
      getStats().then(r => setStats(r.data)).catch(() => {})
    }, 10000)
    return () => clearInterval(t)
  }, [])

  const runner = snapshot?.runner
  const positions = snapshot?.positions ?? []
  const tradingMode = runner?.trading_mode ?? 'paper'
  const liveArmed = runner?.live_trading_armed ?? false
  const exchanges = snapshot?.exchanges || []
  const opportunities = snapshot?.opportunities ?? []
  const oppStats = snapshot?.opp_stats ?? {}

  const connectedCount = exchanges.filter(e => e.connected).length
  const top5 = opportunities.slice(0, 5)

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>系统总览</Title>

      {tradingMode === 'paper' && (
        <Alert
          type="warning" showIcon icon={<ExperimentOutlined />}
          message="模拟盘模式 — 真实行情，不下真实订单，使用虚拟余额"
          style={{ marginBottom: 16 }} banner
        />
      )}
      {tradingMode === 'testnet' && (
        <Alert
          type="info" showIcon icon={<ExperimentOutlined />}
          message="测试网 / Demo 模式 — 在交易所测试网下真实测试单，不动用真实资金"
          style={{ marginBottom: 16 }} banner
        />
      )}
      {tradingMode === 'live' && (
        <Alert
          type="error" showIcon icon={<WarningOutlined />}
          message={liveArmed
            ? '🔴 实盘模式 · 下单已开启 — 策略正在主网下达真实订单，动用真实资金'
            : '🔴 实盘模式 · 下单总开关未开启 — 仅扫描，不会下真实单（在策略页开启）'}
          style={{ marginBottom: 16 }} banner
        />
      )}

      {/* ── 核心指标 ── */}
      <Row gutter={[12, 12]}>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>交易所</span>}
              value={connectedCount}
              suffix={`/ ${exchanges.length}`}
              valueStyle={{ color: connectedCount >= 3 ? '#52c41a' : connectedCount > 0 ? '#faad14' : '#ff4d4f', fontSize: 20 }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>策略</span>}
              value={
                runner?.status === 'trading'
                  ? `交易中${runner.active_trade_count > 1 ? `(${runner.active_trade_count}笔)` : ''}`
                  : runner?.status === 'monitoring'
                  ? `监控${runner.active_trade_count}笔`
                  : runner?.status === 'scanning'
                  ? '扫描中'
                  : '停止'
              }
              valueStyle={{
                fontSize: runner?.active_trade_count > 1 ? 14 : 16,
                color: runner?.status === 'trading'    ? '#1677ff'
                     : runner?.status === 'monitoring' ? '#faad14'
                     : runner?.status === 'scanning'   ? '#52c41a'
                     : '#555'
              }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #52c41a33' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>盈利机会</span>}
              value={oppStats.profitable ?? '—'}
              suffix="个"
              valueStyle={{ color: '#52c41a', fontSize: 20 }}
              prefix={<ThunderboltOutlined style={{ fontSize: 14 }} />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #ff7a0033' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>最大价差</span>}
              value={oppStats.max_spread ?? 0}
              precision={3}
              suffix="%"
              valueStyle={{ color: '#ff7a00', fontSize: 20 }}
              prefix={<FireOutlined style={{ fontSize: 14 }} />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>累计盈亏</span>}
              value={stats?.net_pnl_usd ?? '--'}
              precision={2}
              suffix="U"
              valueStyle={{ color: (stats?.net_pnl_usd ?? 0) >= 0 ? '#52c41a' : '#ff4d4f', fontSize: 18 }}
              prefix={(stats?.net_pnl_usd ?? 0) >= 0 ? <ArrowUpOutlined /> : <ArrowDownOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} sm={8} lg={4}>
          <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
            <Statistic
              title={<span style={{ color: '#888', fontSize: 11 }}>总交易次数</span>}
              value={stats?.total_trades ?? '--'}
              valueStyle={{ fontSize: 20 }}
            />
          </Card>
        </Col>
      </Row>

      {/* ── 中间区域：机会 + 当前仓位 ── */}
      <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
        {/* 实时机会 Top 5 */}
        <Col xs={24} lg={12}>
          <Card
            size="small"
            title={
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Badge status="processing" color="#52c41a" />
                <span>实时套利机会 Top 5</span>
                <Text style={{ color: '#555', fontSize: 11, marginLeft: 4 }}>
                  共 {opportunities.length} 个
                </Text>
              </div>
            }
            extra={
              <NavLink to="/opportunities">
                <Text style={{ color: '#1677ff', fontSize: 12 }}>查看全部 →</Text>
              </NavLink>
            }
            style={{ background: '#141414', border: '1px solid #2a2a2a' }}
          >
            {top5.length === 0 ? (
              <Text style={{ color: '#555', fontSize: 12 }}>等待行情数据...</Text>
            ) : (
              top5.map((o, i) => <MiniOppRow key={o.symbol} opp={o} rank={i + 1} />)
            )}
          </Card>
        </Col>

        {/* 交易所状态 + 当前仓位 */}
        <Col xs={24} lg={12}>
          <Card
            size="small"
            title="交易所状态"
            style={{ background: '#141414', border: '1px solid #2a2a2a', marginBottom: 12 }}
          >
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {exchanges.map(ex => (
                <Tag
                  key={ex.id}
                  color={ex.connected ? 'green' : ex.enabled ? 'orange' : 'default'}
                  style={{ marginBottom: 4 }}
                >
                  {ex.label}
                  {ex.testnet && ex.connected && (
                    <ExperimentOutlined style={{ marginLeft: 4, fontSize: 10 }} />
                  )}
                </Tag>
              ))}
            </div>
          </Card>

          {positions.length > 0 ? (
            <>
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 8 }}>
                <Popconfirm
                  title="确认全部平仓？"
                  description={`将以市价单平掉所有 ${positions.length} 笔活跃仓位。`}
                  onConfirm={async () => {
                    setClosingAll(true)
                    try {
                      const r = await forceCloseAll()
                      message.success(`已平仓 ${r.data.closed}/${r.data.total} 笔`)
                    } catch {
                      message.error('全部平仓失败')
                    } finally {
                      setClosingAll(false)
                    }
                  }}
                  okText="确认平仓"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  icon={<WarningOutlined style={{ color: '#ff4d4f' }} />}
                >
                  <Button danger size="small" loading={closingAll}>
                    全部平仓
                  </Button>
                </Popconfirm>
              </div>
              {positions.map(pos => (
                <Card
                  key={pos.trade_id}
                  size="small"
                  title={
                    <span style={{ color: pos.is_paper ? '#faad14' : '#1677ff', fontSize: 12 }}>
                      ⚡ {pos.symbol?.replace(':USDT', '')}
                      {pos.is_paper && <span style={{ marginLeft: 6, fontSize: 10, color: '#faad14' }}>模拟</span>}
                    </span>
                  }
                  style={{
                    background: '#141414',
                    border: `1px solid ${pos.is_paper ? '#faad1444' : '#1677ff44'}`,
                    marginBottom: 8,
                  }}
                >
                  <Row gutter={[8, 4]}>
                    <Col span={12}>
                      <Text style={{ color: '#888', fontSize: 11 }}>实时盈亏</Text>
                      <div>
                        <Text style={{ color: (pos.pnl_pct ?? 0) >= 0 ? '#52c41a' : '#ff4d4f', fontSize: 16, fontWeight: 700 }}>
                          {pos.pnl_pct != null
                            ? `${pos.pnl_pct >= 0 ? '+' : ''}${pos.pnl_pct.toFixed(3)}%`
                            : '—'}
                        </Text>
                        {pos.pnl_usd != null && (
                          <Text style={{ color: pos.pnl_usd >= 0 ? '#52c41a' : '#ff4d4f', fontSize: 11, display: 'block' }}>
                            {pos.pnl_usd >= 0 ? '+' : ''}{pos.pnl_usd.toFixed(3)} USD
                          </Text>
                        )}
                      </div>
                    </Col>
                    <Col span={12}>
                      <Text style={{ color: '#888', fontSize: 11 }}>多 / 空</Text>
                      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                        <Text style={{ color: exColor(pos.exchange_long), fontSize: 11 }}>{exLabel(pos.exchange_long)}</Text>
                        <Text style={{ color: '#444', fontSize: 11 }}>/</Text>
                        <Text style={{ color: exColor(pos.exchange_short), fontSize: 11 }}>{exLabel(pos.exchange_short)}</Text>
                      </div>
                    </Col>
                  </Row>
                </Card>
              ))}
            </>
          ) : (
            <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
              <Text style={{ color: '#555', fontSize: 12 }}>当前无持仓</Text>
            </Card>
          )}
        </Col>
      </Row>
    </div>
  )
}
