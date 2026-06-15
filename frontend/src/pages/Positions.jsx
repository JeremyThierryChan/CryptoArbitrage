import React, { useEffect, useState } from 'react'
import { Card, Table, Typography, Statistic, Row, Col, Tag, Progress, Button, Popconfirm, message, Space, Empty } from 'antd'
import { WarningOutlined, CloseCircleOutlined } from '@ant-design/icons'
import {
  LineChart, Line, XAxis, YAxis, Tooltip as RTooltip,
  CartesianGrid, ResponsiveContainer, ReferenceLine,
} from 'recharts'
import { getPositionHistory, getStats, forceClosePosition, forceCloseAll, getPnlHistory, clearHistory } from '../api'
import dayjs from 'dayjs'

const { Title, Text } = Typography

export default function Positions({ snapshot }) {
  const [history, setHistory]   = useState([])
  const [stats, setStats]       = useState(null)
  const [pnlData, setPnlData]   = useState([])
  const [closing, setClosing]   = useState({})   // trade_id -> bool
  const [closingAll, setClosingAll] = useState(false)

  const reload = () => {
    getPositionHistory(50).then(r => setHistory(r.data)).catch(() => {})
    getStats().then(r => setStats(r.data)).catch(() => {})
    getPnlHistory().then(r => setPnlData(r.data)).catch(() => {})
  }

  useEffect(() => { reload() }, [])

  const positions = snapshot?.positions ?? []
  const maxLossPct = snapshot?.runner?.max_loss_pct ?? 0.10   // 读取配置，默认 10%

  const handleForceCloseAll = async () => {
    setClosingAll(true)
    try {
      const r = await forceCloseAll()
      const d = r.data
      message.success(`已平仓 ${d.closed}/${d.total} 笔`, 5)
      reload()
    } catch (e) {
      message.error(e?.response?.data?.detail || '全部平仓失败')
    } finally {
      setClosingAll(false)
    }
  }

  const handleForceClose = async (trade_id) => {
    setClosing(prev => ({ ...prev, [trade_id]: true }))
    try {
      const r = await forceClosePosition(trade_id)
      const d = r.data
      const warn = (!d.long_ok || !d.short_ok) ? '（部分腿失败，请手动核查）' : ''
      message.success(`强制平仓完成  盈亏 ${d.pnl_pct > 0 ? '+' : ''}${d.pnl_pct}%${warn}`, 6)
      reload()
    } catch (e) {
      message.error(e?.response?.data?.detail || '强制平仓失败，请手动到交易所平仓')
    } finally {
      setClosing(prev => ({ ...prev, [trade_id]: false }))
    }
  }

  const columns = [
    { title: '策略', dataIndex: 'strategy', key: 'strategy', width: 110,
      render: (v, row) => (
        <Space size={4}>
          {{ spread: '价差' }[v] || v}
          {row.is_paper && <Tag color="gold" style={{ fontSize: 10, padding: '0 4px' }}>模拟</Tag>}
        </Space>
      )},
    { title: '交易对', dataIndex: 'symbol', key: 'symbol' },
    { title: '多腿', dataIndex: 'exchange_long', key: 'exchange_long' },
    { title: '空腿', dataIndex: 'exchange_short', key: 'exchange_short' },
    {
      title: '盈亏',
      key: 'pnl',
      render: (_, r) => (
        <span style={{ color: (r.pnl_usd ?? 0) >= 0 ? '#52c41a' : '#ff4d4f' }}>
          {(r.pnl_usd ?? 0) >= 0 ? '+' : ''}{r.pnl_usd?.toFixed(4)} USD
          <span style={{ marginLeft: 6, fontSize: 11, opacity: 0.7 }}>
            ({(r.pnl_pct ?? 0) >= 0 ? '+' : ''}{r.pnl_pct?.toFixed(3)}%)
          </span>
        </span>
      ),
    },
    { title: '手续费', dataIndex: 'fee_usd', key: 'fee_usd', render: v => `$${v?.toFixed(4)}` },
    { title: '平仓原因', dataIndex: 'stop_reason', key: 'stop_reason' },
    {
      title: '关闭时间',
      dataIndex: 'closed_at',
      key: 'closed_at',
      render: v => v ? dayjs(v).format('MM-DD HH:mm') : '-',
    },
  ]

  const lastCumulative = pnlData.length > 0 ? pnlData[pnlData.length - 1].cumulative : 0

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', marginBottom: 16, gap: 12 }}>
        <Title level={4} style={{ margin: 0 }}>仓位管理</Title>
        <Popconfirm
          title="确认全部平仓？"
          description={`将以市价单平掉所有 ${positions.length} 笔活跃仓位，此操作不可撤销。`}
          onConfirm={handleForceCloseAll}
          okText="全部平仓"
          cancelText="取消"
          okButtonProps={{ danger: true }}
          icon={<WarningOutlined style={{ color: '#ff4d4f' }} />}
          disabled={positions.length === 0}
        >
          <Button
            danger
            size="small"
            icon={<CloseCircleOutlined />}
            loading={closingAll}
            disabled={positions.length === 0}
          >
            全部平仓
          </Button>
        </Popconfirm>
      </div>

      {/* 活跃仓位（支持多个） */}
      {positions.length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
            活跃仓位（{positions.length} 笔）
          </Text>
          {positions.map(pos => {
            const lossPct = Math.abs(Math.min(0, pos.pnl_pct))
            const lossProgress = Math.min(100, (lossPct / (maxLossPct * 100)) * 100)
            return (
              <Card
                key={pos.trade_id}
                style={{ marginBottom: 12, borderColor: pos.is_paper ? '#faad14' : '#1677ff' }}
                extra={
                  <Space>
                    {pos.is_paper && <Tag color="gold">模拟</Tag>}
                    <Popconfirm
                      title="确认强制平仓？"
                      description={
                        <span>
                          将以市价单立即平掉 <b>{pos.symbol}</b> 的全部持仓。<br />
                          此操作不可撤销，请确认两侧交易所均可访问。
                        </span>
                      }
                      onConfirm={() => handleForceClose(pos.trade_id)}
                      okText="确认平仓"
                      cancelText="取消"
                      okButtonProps={{ danger: true }}
                      icon={<WarningOutlined style={{ color: '#ff4d4f' }} />}
                    >
                      <Button danger loading={!!closing[pos.trade_id]} size="small">
                        强制平仓
                      </Button>
                    </Popconfirm>
                  </Space>
                }
              >
                <Row gutter={16}>
                  <Col span={4}><Statistic title="交易对" value={pos.symbol} /></Col>
                  <Col span={3}><Statistic title="多腿所" value={pos.exchange_long} /></Col>
                  <Col span={3}><Statistic title="空腿所" value={pos.exchange_short} /></Col>
                  <Col span={3}>
                    <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>持仓量</div>
                    <div style={{ fontSize: 16, fontWeight: 600 }}>
                      {pos.position_size != null ? pos.position_size.toFixed(4) : '—'}
                    </div>
                    {pos.position_size != null && pos.current_price_long != null && (
                      <div style={{ fontSize: 12, color: '#888' }}>
                        ≈ ${(pos.position_size * pos.current_price_long).toFixed(2)}
                      </div>
                    )}
                  </Col>
                  <Col span={4}>
                    {pos.pnl_pct != null ? (
                      <div>
                        <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>实时盈亏</div>
                        <div style={{
                          fontSize: 20, fontWeight: 600,
                          color: pos.pnl_pct >= 0 ? '#52c41a' : '#ff4d4f',
                        }}>
                          {pos.pnl_pct >= 0 ? '+' : ''}{pos.pnl_pct?.toFixed(3)}%
                        </div>
                        <div style={{
                          fontSize: 13,
                          color: (pos.pnl_usd ?? 0) >= 0 ? '#52c41a' : '#ff4d4f',
                          opacity: 0.85,
                        }}>
                          {(pos.pnl_usd ?? 0) >= 0 ? '+' : ''}{pos.pnl_usd?.toFixed(3)} USD
                        </div>
                      </div>
                    ) : (
                      <div>
                        <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>实时盈亏</div>
                        <div style={{ fontSize: 18, color: '#555' }}>— （行情暂缺）</div>
                      </div>
                    )}
                  </Col>
                  <Col span={4}>
                    <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>实时价差</div>
                    {pos.current_spread_pct != null ? (
                      <>
                        <div style={{
                          fontSize: 20, fontWeight: 600,
                          color: pos.current_spread_pct >= 0 ? '#52c41a' : '#ff4d4f',
                        }}>
                          {pos.current_spread_pct >= 0 ? '+' : ''}{pos.current_spread_pct.toFixed(3)}%
                        </div>
                        {pos.entry_spread_pct != null && (
                          <div style={{ fontSize: 12, color: '#888' }}>
                            入场 {pos.entry_spread_pct >= 0 ? '+' : ''}{pos.entry_spread_pct.toFixed(3)}%
                          </div>
                        )}
                      </>
                    ) : (
                      <div style={{ fontSize: 18, color: '#555' }}>—</div>
                    )}
                  </Col>
                  <Col span={3}>
                    <div style={{ marginBottom: 4 }}>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        止损进度（上限 {(maxLossPct * 100).toFixed(0)}%）
                      </Typography.Text>
                    </div>
                    <Progress
                      percent={pos.pnl_pct != null ? lossProgress : 0}
                      strokeColor={lossProgress > 70 ? '#ff4d4f' : '#faad14'}
                      showInfo={false}
                    />
                  </Col>
                </Row>
              </Card>
            )
          })}
        </div>
      )}

      {/* 统计卡片 */}
      {stats && (
        <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
          <Col xs={12} sm={6}><Card><Statistic title="总交易" value={stats.total_trades} /></Card></Col>
          <Col xs={12} sm={6}><Card><Statistic title="胜率" value={stats.win_rate} suffix="%" precision={2} /></Card></Col>
          <Col xs={12} sm={6}><Card><Statistic title="净盈亏" value={stats.net_pnl_usd} suffix="USD" precision={4} valueStyle={{ color: stats.net_pnl_usd >= 0 ? '#52c41a' : '#ff4d4f' }} /></Card></Col>
          <Col xs={12} sm={6}><Card><Statistic title="累计手续费" value={stats.total_fee_usd} suffix="USD" precision={4} /></Card></Col>
        </Row>
      )}

      {/* 累计盈亏折线图 */}
      <Card
        title="累计净盈亏走势"
        style={{ marginBottom: 16 }}
        extra={
          pnlData.length > 0 && (
            <Text style={{ color: lastCumulative >= 0 ? '#52c41a' : '#ff4d4f', fontWeight: 600 }}>
              {lastCumulative >= 0 ? '+' : ''}{lastCumulative.toFixed(4)} USD
            </Text>
          )
        }
      >
        {pnlData.length === 0 ? (
          <Empty description="暂无已平仓记录" style={{ padding: 32 }} />
        ) : (
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={pnlData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e1e1e" />
              <XAxis
                dataKey="label"
                tick={{ fill: '#666', fontSize: 10 }}
                interval="preserveStartEnd"
              />
              <YAxis
                tick={{ fill: '#666', fontSize: 10 }}
                tickFormatter={v => `$${v}`}
                width={55}
              />
              <RTooltip
                contentStyle={{ background: '#1a1a1a', border: '1px solid #333', fontSize: 12 }}
                formatter={(v, name) => [`$${v}`, name === 'cumulative' ? '累计盈亏' : '单笔净盈亏']}
                labelFormatter={label => `时间: ${label}`}
              />
              <ReferenceLine y={0} stroke="#333" strokeDasharray="4 2" />
              <Line
                type="monotone"
                dataKey="cumulative"
                stroke="#1677ff"
                strokeWidth={2}
                dot={pnlData.length <= 30}
                name="cumulative"
              />
            </LineChart>
          </ResponsiveContainer>
        )}
      </Card>

      <Card
        title="历史记录"
        extra={
          <Popconfirm
            title="确认清空所有历史？"
            description="将删除所有已平仓记录，此操作不可恢复。"
            onConfirm={async () => {
              try {
                const r = await clearHistory()
                message.success(`已清空 ${r.data.cleared} 条历史记录`)
                reload()
              } catch {
                message.error('清空失败')
              }
            }}
            okText="确认清空"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            icon={<WarningOutlined style={{ color: '#ff4d4f' }} />}
            disabled={history.length === 0}
          >
            <Button danger size="small" disabled={history.length === 0}>清空历史</Button>
          </Popconfirm>
        }
      >
        <Table
          dataSource={history}
          rowKey="id"
          columns={columns}
          size="small"
          pagination={{ pageSize: 20 }}
          scroll={{ x: 800 }}
        />
      </Card>
    </div>
  )
}
