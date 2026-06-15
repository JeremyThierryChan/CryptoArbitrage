import React, { useState, useEffect, useRef } from 'react'
import {
  Card, Form, Input, InputNumber, Select, Button, Typography,
  Row, Col, Statistic, Table, message, Switch, Tag, Tooltip, Divider, Alert,
  Progress, Space,
} from 'antd'
import { InfoCircleOutlined, ThunderboltOutlined, DownloadOutlined, StopOutlined, DatabaseOutlined } from '@ant-design/icons'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip as RTooltip, ResponsiveContainer, ReferenceLine } from 'recharts'
import axios from 'axios'

const { Title, Text } = Typography

// ── 历史回填面板 ──────────────────────────────────────────────────────────
function BackfillPanel() {
  const [status, setStatus]     = useState(null)
  const [days, setDays]         = useState(90)
  const [loading, setLoading]   = useState(false)
  const pollRef = useRef(null)

  const fetchStatus = async () => {
    try {
      const r = await axios.get('/api/opportunities/backfill/status')
      setStatus(r.data)
      if (r.data.state !== 'running') {
        clearInterval(pollRef.current)
        pollRef.current = null
      }
    } catch (_) {}
  }

  useEffect(() => {
    fetchStatus()
    return () => clearInterval(pollRef.current)
  }, [])

  const startPoll = () => {
    if (pollRef.current) return
    pollRef.current = setInterval(fetchStatus, 2000)
  }

  const handleStart = async () => {
    setLoading(true)
    try {
      await axios.post('/api/opportunities/backfill/start', { days })
      message.success(`已启动回填任务，拉取最近 ${days} 天历史数据`)
      await fetchStatus()
      startPoll()
    } catch (e) {
      message.error(e.response?.data?.detail || '启动失败')
    } finally {
      setLoading(false)
    }
  }

  const handleStop = async () => {
    try {
      await axios.post('/api/opportunities/backfill/stop')
      message.info('已停止回填任务')
      clearInterval(pollRef.current)
      pollRef.current = null
      await fetchStatus()
    } catch (e) {
      message.error(e.response?.data?.detail || '停止失败')
    }
  }

  const stateColor = { idle: '#888', running: '#1677ff', done: '#52c41a', error: '#ff4d4f' }
  const stateLabel = { idle: '未运行', running: '运行中', done: '已完成', error: '出错' }
  const running = status?.state === 'running'
  const done    = status?.state === 'done'

  return (
    <Card
      title={<span><DatabaseOutlined style={{ marginRight: 8 }} />历史行情回填</span>}
      style={{ marginBottom: 16 }}
      extra={
        <Text style={{ color: '#555', fontSize: 12 }}>
          从 Binance / OKX / Bybit 下载历史 1h K 线，写入 price_snapshots，为动态阈值提供历史基础
        </Text>
      }
    >
      <Row gutter={16} align="middle">
        <Col>
          <Space>
            <Text style={{ color: '#aaa' }}>回填天数：</Text>
            <InputNumber
              min={7} max={365} value={days}
              onChange={setDays} disabled={running}
              style={{ width: 80 }}
              addonAfter="天"
            />
            <Button
              type="primary" icon={<DownloadOutlined />}
              loading={loading} disabled={running}
              onClick={handleStart}
            >
              开始回填
            </Button>
            {running && (
              <Button danger icon={<StopOutlined />} onClick={handleStop}>
                停止
              </Button>
            )}
          </Space>
        </Col>
        {status && (
          <Col flex="auto">
            <Space direction="vertical" style={{ width: '100%' }}>
              <Space>
                <Tag color={stateColor[status.state]}>{stateLabel[status.state]}</Tag>
                {status.state !== 'idle' && (
                  <Text style={{ color: '#888', fontSize: 12 }}>
                    {status.completed} / {status.total} 个交易对
                    {status.errors > 0 && <span style={{ color: '#ff7875', marginLeft: 8 }}>失败 {status.errors}</span>}
                    {status.skipped > 0 && <span style={{ color: '#888', marginLeft: 8 }}>跳过 {status.skipped} 条</span>}
                  </Text>
                )}
                {running && status.current && (
                  <Text style={{ color: '#555', fontSize: 11 }}>正在处理：{status.current}</Text>
                )}
                {done && status.finished_at && (
                  <Text style={{ color: '#52c41a', fontSize: 12 }}>
                    完成于 {new Date(status.finished_at).toLocaleString()}
                  </Text>
                )}
              </Space>
              {running && (
                <Progress
                  percent={status.progress_pct}
                  size="small"
                  status="active"
                  style={{ marginBottom: 0 }}
                />
              )}
              {done && (
                <Progress percent={100} size="small" style={{ marginBottom: 0 }} />
              )}
            </Space>
          </Col>
        )}
      </Row>
    </Card>
  )
}

export default function Backtest() {
  const [form] = Form.useForm()
  const [loading, setLoading]   = useState(false)
  const [result, setResult]     = useState(null)
  const [useDynamic, setDynamic] = useState(false)

  const handleRun = async (values) => {
    setLoading(true)
    setResult(null)
    try {
      const payload = {
        ...values,
        use_dynamic_thresholds: useDynamic,
        min_spread_pct:   values.min_spread_pct   / 100,
        close_spread_pct: values.close_spread_pct / 100,
      }
      const r = await axios.post('/api/backtest/run', payload)
      setResult(r.data)
      message.success('回测完成')
    } catch (e) {
      message.error(e.response?.data?.detail || '回测失败')
    } finally {
      setLoading(false)
    }
  }

  const metrics     = result?.metrics
  const tStats      = result?.threshold_stats
  const equityCurve = (result?.equity_curve || []).map((v, i) => ({ i, equity: parseFloat(v?.toFixed(4)) }))

  const tradeColumns = [
    { title: '开仓时间',   dataIndex: 'entry_time',         key: 'entry_time',        render: v => v?.slice(0, 16) },
    { title: '平仓时间',   dataIndex: 'exit_time',          key: 'exit_time',         render: v => v?.slice(0, 16) },
    { title: '多腿入场',   dataIndex: 'entry_price_long',   key: 'entry_price_long',  render: v => v?.toPrecision(6) },
    { title: '空腿入场',   dataIndex: 'entry_price_short',  key: 'entry_price_short', render: v => v?.toPrecision(6) },
    { title: '盈亏(USD)',  dataIndex: 'pnl_usd',            key: 'pnl_usd',
      render: v => <span style={{ color: v >= 0 ? '#52c41a' : '#ff4d4f', fontVariantNumeric: 'tabular-nums' }}>{v?.toFixed(4)}</span> },
    { title: '盈亏%',      dataIndex: 'pnl_pct',            key: 'pnl_pct',
      render: v => <span style={{ color: v >= 0 ? '#52c41a' : '#ff4d4f', fontVariantNumeric: 'tabular-nums' }}>{v?.toFixed(3)}%</span> },
    { title: '开仓阈值',   dataIndex: 'open_threshold',     key: 'open_threshold',
      render: (v, r) => (
        <span style={{ fontVariantNumeric: 'tabular-nums' }}>
          {v?.toFixed(4)}%
          <Tag color={r.threshold_mode === 'dynamic' ? 'blue' : 'default'} style={{ marginLeft: 4, fontSize: 10 }}>
            {r.threshold_mode === 'dynamic' ? '动态' : '固定'}
          </Tag>
        </span>
      )},
    { title: '平仓原因',   dataIndex: 'stop_reason',        key: 'stop_reason' },
  ]

  return (
    <div>
      <Title level={4} style={{ marginBottom: 16 }}>策略回测</Title>

      <BackfillPanel />

      <Card style={{ marginBottom: 16 }}>
        {/* 阈值模式切换 */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16,
          padding: '10px 14px', borderRadius: 8,
          background: useDynamic ? '#1677ff10' : '#1a1a1a',
          border: `1px solid ${useDynamic ? '#1677ff44' : '#303030'}`,
        }}>
          <Switch checked={useDynamic} onChange={setDynamic}
            checkedChildren={<ThunderboltOutlined />} unCheckedChildren="固定" />
          <div>
            <Text strong style={{ color: useDynamic ? '#4096ff' : '#888' }}>
              {useDynamic ? '动态阈值模式（μ + z·σ）' : '固定阈值模式'}
            </Text>
            <br />
            <Text style={{ color: '#555', fontSize: 12 }}>
              {useDynamic
                ? '在每根 K 线处，用过去 7 天数据滚动计算均值+标准差作为开平仓阈值，与实盘策略逻辑完全一致'
                : '手动填写固定的开仓/平仓价差百分比，不依赖历史统计'}
            </Text>
          </div>
        </div>

        <Form
          form={form}
          layout="inline"
          onFinish={handleRun}
          initialValues={{
            strategy: 'spread', symbol: 'BTC/USDT:USDT',
            exchange_a: 'binance', exchange_b: 'okx',
            timeframe: '1h', since: '2024-01-01T00:00:00',
            budget_usd: 10, max_loss_pct: 10,
            min_spread_pct: 0.3, close_spread_pct: 0.1,
            open_z: 2.0, close_z: 0.5,
          }}
        >
          <Form.Item name="strategy" label="策略">
            <Select style={{ width: 110 }}>
              <Select.Option value="spread">价差套利</Select.Option>
            </Select>
          </Form.Item>
          <Form.Item name="symbol" label="交易对">
            <Input style={{ width: 160 }} placeholder="BTC/USDT:USDT" />
          </Form.Item>
          <Form.Item name="exchange_a" label="交易所A">
            <Input style={{ width: 90 }} />
          </Form.Item>
          <Form.Item name="exchange_b" label="交易所B">
            <Input style={{ width: 90 }} />
          </Form.Item>
          <Form.Item name="timeframe" label="K线周期">
            <Select style={{ width: 80 }}>
              {['1m','5m','15m','1h','4h','1d'].map(v => (
                <Select.Option key={v} value={v}>{v}</Select.Option>
              ))}
            </Select>
          </Form.Item>
          <Form.Item name="since" label="起始时间">
            <Input style={{ width: 175 }} placeholder="2024-01-01T00:00:00" />
          </Form.Item>
          <Form.Item name="budget_usd" label="预算(USD)">
            <InputNumber min={1} precision={2} style={{ width: 85 }} />
          </Form.Item>
          <Form.Item name="max_loss_pct" label="止损%">
            <InputNumber min={1} max={100} precision={1} style={{ width: 70 }}
              formatter={v => `${v}%`} parser={v => v.replace('%', '')} />
          </Form.Item>

          {/* 固定阈值参数 */}
          {!useDynamic && (<>
            <Form.Item name="min_spread_pct" label="开仓价差%">
              <InputNumber min={0} step={0.05} precision={3} style={{ width: 90 }} />
            </Form.Item>
            <Form.Item name="close_spread_pct" label="平仓价差%">
              <InputNumber min={0} step={0.05} precision={3} style={{ width: 90 }} />
            </Form.Item>
          </>)}

          {/* 动态阈值参数 */}
          {useDynamic && (<>
            <Form.Item name="open_z" label={
              <Tooltip title="开仓条件：当前价差 > 历史均值 + open_z × 标准差">
                开仓 z <InfoCircleOutlined style={{ color: '#555' }} />
              </Tooltip>
            }>
              <InputNumber min={0.5} max={5} step={0.5} precision={1} style={{ width: 75 }} />
            </Form.Item>
            <Form.Item name="close_z" label={
              <Tooltip title="平仓条件：当前价差 < 历史均值 + close_z × 标准差">
                平仓 z <InfoCircleOutlined style={{ color: '#555' }} />
              </Tooltip>
            }>
              <InputNumber min={0} max={3} step={0.25} precision={2} style={{ width: 75 }} />
            </Form.Item>
          </>)}

          <Form.Item>
            <Button type="primary" htmlType="submit" loading={loading}
              icon={useDynamic ? <ThunderboltOutlined /> : null}>
              运行回测
            </Button>
          </Form.Item>
        </Form>
      </Card>

      {metrics && (
        <>
          {/* 阈值统计 */}
          {tStats && (
            <Alert
              style={{ marginBottom: 12 }}
              type={tStats.mode === 'dynamic' ? 'info' : 'warning'}
              showIcon
              message={
                tStats.mode === 'dynamic'
                  ? `动态阈值模式  ·  开仓 μ+${tStats.open_z}σ  ·  平仓 μ+${tStats.close_z}σ  ·  预热 ${tStats.warmup_candles} 根K线  ·  平均开仓阈值 ${tStats.avg_open_threshold_pct?.toFixed(4)}%  ·  平均平仓阈值 ${tStats.avg_close_threshold_pct?.toFixed(4)}%`
                  : `固定阈值模式  ·  开仓 ${tStats.open_threshold_pct?.toFixed(3)}%  ·  平仓 ${tStats.close_threshold_pct?.toFixed(3)}%`
              }
            />
          )}

          {/* 指标卡片 */}
          <Row gutter={[10, 10]} style={{ marginBottom: 16 }}>
            {[
              ['总交易',   metrics.total_trades,      '',    undefined],
              ['胜率',     metrics.win_rate,           '%',   undefined],
              ['净盈亏',   metrics.net_pnl_usd,        'USD', metrics.net_pnl_usd],
              ['总收益率', metrics.total_return_pct,   '%',   metrics.total_return_pct],
              ['最大回撤', metrics.max_drawdown_pct,   '%',   -1],
              ['夏普比率', metrics.sharpe_ratio,       '',    undefined],
              ['盈亏比',   metrics.profit_factor,      '',    undefined],
              ['累计手续费',metrics.total_fee_usd,     'USD', undefined],
            ].map(([label, val, suffix, colorVal]) => (
              <Col xs={12} sm={6} md={3} key={label}>
                <Card size="small" style={{ background: '#141414', border: '1px solid #2a2a2a' }}>
                  <Statistic
                    title={<span style={{ color: '#888', fontSize: 11 }}>{label}</span>}
                    value={typeof val === 'number' ? parseFloat(val.toFixed(4)) : val}
                    suffix={suffix}
                    valueStyle={{
                      fontSize: 15,
                      color: colorVal === undefined ? undefined
                        : colorVal === -1 ? '#ff4d4f'
                        : colorVal >= 0 ? '#52c41a' : '#ff4d4f',
                    }}
                  />
                </Card>
              </Col>
            ))}
          </Row>

          {/* 权益曲线 */}
          {equityCurve.length > 0 && (
            <Card title="权益曲线" style={{ marginBottom: 16, background: '#0d0d0d' }}>
              <ResponsiveContainer width="100%" height={240}>
                <LineChart data={equityCurve}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e1e1e" />
                  <XAxis dataKey="i" hide />
                  <YAxis domain={['auto', 'auto']} tick={{ fill: '#555', fontSize: 11 }} />
                  <ReferenceLine y={equityCurve[0]?.equity} stroke="#333" strokeDasharray="4 4" />
                  <RTooltip
                    contentStyle={{ background: '#1a1a1a', border: '1px solid #333', fontSize: 12 }}
                    formatter={v => [`$${v}`, '净值']}
                  />
                  <Line type="monotone" dataKey="equity" stroke="#1677ff" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
          )}

          {/* 逐笔明细 */}
          <Card
            title={
              <span>
                逐笔交易（{result.trades.length} 笔）
                {metrics.dynamic_trades > 0 && (
                  <Tag color="blue" style={{ marginLeft: 8 }}>动态阈值 {metrics.dynamic_trades} 笔</Tag>
                )}
              </span>
            }
            style={{ background: '#0d0d0d' }}
          >
            <Table
              dataSource={result.trades}
              rowKey={(_, i) => i}
              columns={tradeColumns}
              size="small"
              pagination={{ pageSize: 20 }}
              scroll={{ x: 900 }}
            />
          </Card>
        </>
      )}
    </div>
  )
}
